"""Async client for the EnBW e-mobility public API (+ PDOK geocoder).

Traffic control, per client instance:

- **Pacing:** every HTTP request, automatic or manual, waits its turn so requests are at least
  ``spacing`` seconds apart. A refresh of all stations becomes a calm queue, never a burst.
- **Rate limit:** after an HTTP 429 *every* request is refused until ``Retry-After`` (seconds or an
  HTTP date) has passed. A manual refresh cannot bypass it, and a success does not clear it.
- **Circuit breaker:** after ``max_errors`` consecutive errors, or as many errors within the last
  ``2 × max_errors`` requests (an API that keeps flapping), automatic calls pause with an increasing
  delay. A manual call may still go through to check whether the API is back; a success closes the
  breaker.

The config flow uses its own instance without spacing, so searching stays fast.

Two more things the client keeps an eye on:

- **Vanished station or moved API:** a 404 for one station can mean that the station is gone (EnBW gave it
  a new number) or that EnBW moved the whole API. ``async_check_alive`` tells them apart with one area
  search, shared by all stations for a few minutes; ``api_moved`` and ``on_moved_change`` report it.
- **Clusters:** in a busy area the station list may hold grouped entries instead of stations. They are
  split by searching smaller areas, so no station is silently missing from the search result.
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from math import atan2, cos, degrees, radians, sin, sqrt
from typing import Any

import aiohttp

from .const import (
    ALIVE_CHECK_CACHE_S,
    ALIVE_CHECK_RADIUS_M,
    API_BACKOFF_BASE,
    API_BACKOFF_MAX,
    API_BASE,
    API_ORIGIN,
    MAX_SPLIT_DEPTH,
    MAX_SPLIT_REQUESTS,
    PDOK_SUGGEST_URL,
    PDOK_URL,
    RATE_LIMIT_DEFAULT_WAIT,
    REQUEST_TIMEOUT,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)

DEG_PER_M = 1 / 111_000


class EnbwApiError(Exception):
    """Generic error talking to the EnBW API."""


class EnbwAuthError(EnbwApiError):
    """API key rejected (401/403)."""


class EnbwNotFound(EnbwApiError):
    """Unknown station (404)."""


class EnbwBlocked(EnbwApiError):
    """Call skipped because the API is paused (rate limit, circuit open or key rejected)."""


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Seconds to wait from a ``Retry-After`` header: delay in seconds or an HTTP date; None when unusable."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max((moment - (now or datetime.now(UTC))).total_seconds(), 0.0)


class AddressNotFound(Exception):
    """PDOK found no address."""


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lon2 - lon1) / 2) ** 2
    return 6_371_000.0 * 2 * atan2(sqrt(a), sqrt(1 - a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial bearing from point 1 to point 2, 0-360 (0 = north)."""
    p1, p2, dl = radians(lat1), radians(lat2), radians(lon2 - lon1)
    x = sin(dl) * cos(p2)
    y = cos(p1) * sin(p2) - sin(p1) * cos(p2) * cos(dl)
    return (degrees(atan2(x, y)) + 360) % 360


class EnbwApi:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        api_key: str,
        *,
        spacing: float = 0.0,
        max_errors: int = 10,
    ) -> None:
        self.session = session
        self._api_key = api_key
        self._spacing = spacing
        self._max_errors = max_errors
        self._pace_lock = asyncio.Lock()
        self._last_call = 0.0
        self.consecutive_errors = 0
        self._recent: deque[bool] = deque(maxlen=2 * max(max_errors, 1))  # True = failed request
        self._trips = 0  # times the breaker opened without the API recovering in between
        self._blocked_until = 0.0  # circuit breaker (automatic calls only)
        self._rate_limited_until = 0.0  # HTTP 429 (all calls)
        self.auth_failed = False
        self._was_outage = False
        # called with True/False when the API outage state changes (used for repair issues)
        self.on_outage_change: Callable[[bool], None] | None = None
        # a 404 for a station together with a 404 for the area search: EnBW moved or changed the API
        self.api_moved = False
        self.on_moved_change: Callable[[bool], None] | None = None
        self._alive_lock = asyncio.Lock()
        self._alive_verdict: bool | None = None
        self._alive_at = 0.0

    # ---- health
    @property
    def rate_limited(self) -> bool:
        """True while EnBW's rate limit (HTTP 429) is in force: no request at all is made."""
        return time.monotonic() < self._rate_limited_until

    @property
    def outage(self) -> bool:
        """True while automatic calls are paused (repeated API errors or a rate limit)."""
        return time.monotonic() < max(self._blocked_until, self._rate_limited_until)

    @property
    def blocked(self) -> bool:
        """True when automatic calls must not be made (outage, rate limit or rejected key)."""
        return self.auth_failed or self.outage

    @property
    def blocked_for(self) -> float:
        return max(max(self._blocked_until, self._rate_limited_until) - time.monotonic(), 0.0)

    @property
    def recent_errors(self) -> int:
        """Failed requests within the sliding window of the last ``2 × max_errors`` requests."""
        return sum(self._recent)

    def _notify(self) -> None:
        outage = self.outage
        if outage != self._was_outage:
            self._was_outage = outage
            if self.on_outage_change:
                self.on_outage_change(outage)

    def _set_moved(self, moved: bool) -> None:
        if moved == self.api_moved:
            return
        self.api_moved = moved
        if moved:
            _LOGGER.warning(
                "EnBW seems to have moved or changed its API: stations and the area search both answer 'not "
                "found' (HTTP 404). The integration probably needs an update; see the repair notice"
            )
        else:
            _LOGGER.info("The EnBW API answers again")
        if self.on_moved_change:
            self.on_moved_change(moved)

    async def async_check_alive(self, lat: float, lon: float) -> bool | None:
        """After a 404 for a station: does the area search around it still work?

        ``True``: yes, so only that station is gone (EnBW probably gave it a new number). ``False``: the area
        search answers 404 too, so the API itself has moved or changed. ``None``: could not tell (error,
        rate limit). One verdict is shared by all stations for ``ALIVE_CHECK_CACHE_S`` seconds.
        """
        if self._alive_verdict is not None and time.monotonic() - self._alive_at < ALIVE_CHECK_CACHE_S:
            return self._alive_verdict
        async with self._alive_lock:
            if self._alive_verdict is not None and time.monotonic() - self._alive_at < ALIVE_CHECK_CACHE_S:
                return self._alive_verdict
            try:
                await self.async_list(lat, lon, ALIVE_CHECK_RADIUS_M, split=False)
            except EnbwNotFound:
                verdict: bool | None = False
            except EnbwApiError:
                return None  # not a verdict: try again next time
            else:
                verdict = True
            self._alive_verdict, self._alive_at = verdict, time.monotonic()
            self._set_moved(not verdict)
            return verdict

    def _record_success(self) -> None:
        """The API answered sensibly: close the breaker. A running rate limit stays in force."""
        self.consecutive_errors = 0
        self._recent.append(False)
        self._blocked_until = 0.0
        if self.recent_errors < self._max_errors:
            self._trips = 0
        self._notify()

    def _record_failure(self, retry_after: float | None = None) -> None:
        self.consecutive_errors += 1
        self._recent.append(True)
        now = time.monotonic()
        if retry_after is not None:
            wait = min(retry_after, API_BACKOFF_MAX)
            self._rate_limited_until = max(self._rate_limited_until, now + wait)
            _LOGGER.warning("EnBW rate limit (HTTP 429): all calls wait %d s", wait)
        elif self.consecutive_errors >= self._max_errors or self.recent_errors >= self._max_errors:
            self._trips += 1
            wait = min(API_BACKOFF_BASE * 2 ** (self._trips - 1), API_BACKOFF_MAX)
            wait *= random.uniform(1.0, 1.1)  # jitter: many installations do not resume in lockstep
            self._blocked_until = max(self._blocked_until, now + wait)
            _LOGGER.warning(
                "EnBW API paused for %d s (%d consecutive errors, %d of the last %d requests failed)",
                wait,
                self.consecutive_errors,
                self.recent_errors,
                len(self._recent),
            )
        self._notify()

    # ---- pacing
    async def _pace(self) -> None:
        if self._spacing <= 0:
            return
        async with self._pace_lock:  # FIFO: queued callers are released one by one
            wait = self._last_call + self._spacing - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_call = time.monotonic()

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Origin": API_ORIGIN,
            "Referer": f"{API_ORIGIN}/",
            "Ocp-Apim-Subscription-Key": self._api_key,
        }

    def _raise_if_blocked(self, auto: bool) -> None:
        if self.rate_limited:  # applies to manual calls too
            raise EnbwBlocked(f"Rate limited by EnBW for another {self._rate_limited_until - time.monotonic():.0f} s")
        if not auto:
            return
        if self.auth_failed:
            raise EnbwBlocked("API key rejected")
        if self.outage:
            raise EnbwBlocked(f"API paused for another {self.blocked_for:.0f} s")

    async def _get(self, path: str, params: dict[str, Any] | None = None, *, auto: bool = False) -> Any:
        """One GET request. Always paced and refused during a rate limit; ``auto`` also honours the breaker."""
        self._raise_if_blocked(auto)
        await self._pace()
        self._raise_if_blocked(auto)  # the state may have changed while waiting in the queue
        try:
            async with self.session.get(
                f"{API_BASE}/{path}",
                params=params,
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as r:
                if r.status in (401, 403):
                    self.auth_failed = True
                    raise EnbwAuthError(f"API key rejected (HTTP {r.status})")
                if r.status == 404:
                    self._record_success()  # a valid answer: the API itself is healthy
                    raise EnbwNotFound(path)
                if r.status == 429:
                    retry = parse_retry_after(r.headers.get("Retry-After"))
                    self._record_failure(RATE_LIMIT_DEFAULT_WAIT if retry is None else max(retry, 1.0))
                    raise EnbwApiError("Rate limited by EnBW (HTTP 429)")
                if r.status >= 500:
                    self._record_failure()
                    raise EnbwApiError(f"Server error (HTTP {r.status})")
                if r.status >= 400:
                    raise EnbwApiError(f"Unexpected response (HTTP {r.status})")
                data = await r.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            self._record_failure()
            raise EnbwApiError(f"Communication error with EnBW: {err}") from err
        self._record_success()
        self._alive_verdict = None  # a good answer overrides an earlier verdict
        self._set_moved(False)
        return data

    async def async_list(
        self, lat: float, lon: float, radius_m: float, *, auto: bool = False, split: bool = True
    ) -> list[dict[str, Any]]:
        """Stations in a bounding box around the point (never smaller than the radius).

        Entries without a ``stationId`` are clusters of stations (busy areas). With ``split`` the box is
        divided into four and searched again, repeatedly, with a limited number of extra requests; the
        position of a cluster is not trusted, so every part is searched.
        """
        half_lat = radius_m * DEG_PER_M
        half_lon = half_lat / max(cos(radians(lat)), 0.01)
        found: dict[str, dict[str, Any]] = {}
        budget = MAX_SPLIT_REQUESTS if split else 0
        # breadth first: every part with clusters is split into four, level by level, until the budget is used
        queue: deque[tuple[tuple[float, float, float, float], int]] = deque(
            [((lat - half_lat, lat + half_lat, lon - half_lon, lon + half_lon), 0)]
        )
        first = True
        while queue:
            (south, north, west, east), depth = queue.popleft()
            if not first:
                if budget <= 0:
                    _LOGGER.debug("Cluster splitting stopped: request budget used up")
                    break
                budget -= 1
            try:
                clusters = await self._collect((south, north, west, east), found, auto)
            except EnbwApiError as err:
                if first:
                    raise
                _LOGGER.debug("Splitting a cluster failed, keeping what was found: %s", err)
                break
            first = False
            if clusters and depth < MAX_SPLIT_DEPTH:
                mid_lat, mid_lon = (south + north) / 2, (west + east) / 2
                _LOGGER.debug("Splitting %d cluster(s) at depth %d", clusters, depth)
                queue.extend(
                    [
                        ((south, mid_lat, west, mid_lon), depth + 1),
                        ((south, mid_lat, mid_lon, east), depth + 1),
                        ((mid_lat, north, west, mid_lon), depth + 1),
                        ((mid_lat, north, mid_lon, east), depth + 1),
                    ]
                )
        return list(found.values())

    async def _collect(
        self, box: tuple[float, float, float, float], found: dict[str, dict[str, Any]], auto: bool
    ) -> int:
        """Search one box: add its stations to ``found`` and return the number of cluster entries."""
        south, north, west, east = box
        data = await self._get(
            "chargestations",
            {
                "fromLat": f"{south:.6f}",
                "toLat": f"{north:.6f}",
                "fromLon": f"{west:.6f}",
                "toLon": f"{east:.6f}",
                "grouping": "false",
                "groupingDivisor": "15",
            },
            auto=auto,
        )
        clusters = 0
        for item in data if isinstance(data, list) else []:
            if not isinstance(item, dict):
                continue
            if item.get("stationId") is None:
                clusters += 1
            else:
                found.setdefault(str(item["stationId"]), item)
        return clusters

    async def async_check_key(self, lat: float, lon: float) -> None:
        """Raise unless the key is accepted (small area search; there is no dedicated endpoint)."""
        await self.async_list(lat, lon, 5000)

    async def async_detail(self, station_id: str, *, auto: bool = False) -> dict[str, Any]:
        data = await self._get(f"chargestations/{station_id}", auto=auto)
        if not isinstance(data, dict):
            raise EnbwApiError("Unexpected response for station")
        return data

    async def async_details(self, ids: list[str]) -> dict[str, dict[str, Any] | BaseException]:
        """Fetch several stations (max 5 in parallel); errors are returned, not raised."""
        sem = asyncio.Semaphore(5)

        async def one(sid: str) -> Any:
            async with sem:
                return await self.async_detail(sid)

        results = await asyncio.gather(*(one(i) for i in ids), return_exceptions=True)
        return dict(zip(ids, results, strict=True))

    async def _pdok(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            async with self.session.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT},
                timeout=aiohttp.ClientTimeout(total=25),
            ) as r:
                r.raise_for_status()
                data = await r.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise EnbwApiError(str(err)) from err
        return data if isinstance(data, dict) else {}

    async def _geocode_docs(self, address: str) -> list[dict[str, Any]]:
        """PDOK search results for the text.

        A plain place name first searches populated places only; otherwise the municipality
        (with its centre in the woods) or a street elsewhere could win. With a house number or
        comma, all types are searched.
        """
        specific = any(ch.isdigit() for ch in address) or "," in address
        for fq in [None] if specific else ["type:woonplaats", None]:
            params: dict[str, Any] = {"q": address, "rows": 5, "fl": "weergavenaam,centroide_ll,type"}
            if fq:
                params["fq"] = fq
            docs = (await self._pdok(PDOK_URL, params)).get("response", {}).get("docs", [])
            if docs:
                return docs
        return []

    async def _spellcheck(self, address: str) -> list[str]:
        """Corrected versions of the text from the PDOK spellchecker (only answers when nothing matches)."""
        try:
            data = await self._pdok(PDOK_SUGGEST_URL, {"q": address, "rows": 1})
        except EnbwApiError:  # a correction is a bonus: never fail the search because of it
            return []
        return parse_spellcheck(data.get("spellcheck"), address)

    async def async_geocode(self, address: str) -> tuple[float, float, str]:
        """Place name/address -> (lat, lon, display name).

        Small typos in a street name are corrected: when nothing is found, or the best result does
        not look like what was typed, the PDOK spellchecker proposes corrections that are tried next.
        """
        docs = await self._geocode_docs(address)
        if not docs or not looks_like(address, docs[0].get("weergavenaam", "")):
            for corrected in (await self._spellcheck(address))[:3]:
                better = await self._geocode_docs(corrected)
                if better and looks_like(corrected, better[0].get("weergavenaam", "")):
                    docs = better
                    break
        if not docs:
            raise AddressNotFound(address)
        doc = docs[0]  # PDOK sorts by relevance
        point = doc.get("centroide_ll", "")
        if not point.startswith("POINT("):
            raise AddressNotFound(address)
        lon, lat = map(float, point[6:-1].split())
        return lat, lon, doc.get("weergavenaam", address)


def looks_like(query: str, name: str) -> bool:
    """True when every longer word of the query occurs (nearly) in the result name: typo tolerance of 15 %."""
    words = re.findall(r"[^\W\d_]{4,}", query.lower())
    found = re.findall(r"[^\W\d_]+", name.lower())
    return all(any(f.startswith(w) or SequenceMatcher(None, w, f).ratio() >= 0.85 for f in found) for w in words)


def parse_spellcheck(spellcheck: Any, query: str) -> list[str]:
    """Corrections from a PDOK ``spellcheck`` block, best first (most hits).

    Format: ``collations`` is ``["collation", {"collationQuery": ..., "hits": ...}, ...]`` and
    ``suggestions`` is ``[term, {"suggestion": [...]}, ...]``. Anything unexpected gives an empty list.
    """
    if not isinstance(spellcheck, dict):
        return []
    collations = [c for c in spellcheck.get("collations") or [] if isinstance(c, dict) and c.get("collationQuery")]
    collations.sort(key=lambda c: -(c.get("hits") or 0))
    out = [str(c["collationQuery"]) for c in collations]
    suggestions = spellcheck.get("suggestions") or []
    for term, info in zip(suggestions[0::2], suggestions[1::2], strict=False):
        if isinstance(term, str) and isinstance(info, dict):
            for word in info.get("suggestion") or []:
                word = word.get("word") if isinstance(word, dict) else word
                if isinstance(word, str) and re.search(re.escape(term), query, re.IGNORECASE):
                    out.append(re.sub(re.escape(term), word, query, flags=re.IGNORECASE))
    return list(dict.fromkeys(q for q in out if q.strip().lower() != query.strip().lower()))
