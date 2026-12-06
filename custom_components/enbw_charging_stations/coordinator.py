"""Per-station coordinator: fetching, error protection, zone refresh visits, charge point events."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later, async_track_time_change, async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import EnbwApi, EnbwApiError, EnbwAuthError, EnbwBlocked, EnbwNotFound
from .const import (
    CONF_LAT_OVERRIDE,
    CONF_LON_OVERRIDE,
    CONF_MAX_ERRORS,
    CONF_ZONE_COOLDOWN,
    DEFAULT_PROXIMITY_RADIUS,
    DEFAULT_ZONE_COOLDOWN,
    DOMAIN,
    EVENT_CHARGE_POINT_AVAILABLE,
    EVENT_CHARGE_POINT_OCCUPIED,
    MIN_APPROACH_REFRESH_GAP,
    STATION_BACKOFF_BASE,
    STATION_BACKOFF_MAX,
    STATION_PROBE_MIN,
)
from .defaults import get_protection
from .parser import build_view
from .schedules import (
    DEFAULT_SCHEDULE,
    DEFAULT_ZONE_INTERVAL,
    DEFAULT_ZONE_STOP_AFTER,
    SCHEDULES,
    ZONE_INTERVALS,
    ZONE_STOP_AFTER,
)
from .stations import station_key

_LOGGER = logging.getLogger(__name__)
STALE_AFTER = timedelta(days=1)  # data older than this is shown as unknown


@dataclass
class EnbwData:
    api: EnbwApi
    coordinators: dict[str, StationCoordinator]
    tracker: Any = None  # ProximityTracker


type EnbwConfigEntry = ConfigEntry[EnbwData]


def issue_id(key: str) -> str:
    return f"station_paused_{key}"


def gone_issue_id(key: str) -> str:
    return f"station_gone_{key}"


def coarse_distance(meters: int) -> int:
    """Rounded distance, so a moving person does not cause a state write per GPS fix and no exact position leaks."""
    if meters < 1000:
        return round(meters / 10) * 10
    if meters < 10_000:
        return round(meters / 100) * 100
    return round(meters / 1000) * 1000


class StationCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetches the status of one charging station."""

    def __init__(self, hass: HomeAssistant, entry: EnbwConfigEntry, api: EnbwApi, station: dict[str, Any]) -> None:
        self.entry = entry
        self.api = api
        self.station = station
        self.key = station_key(station)
        self.station_id: str = station["id"]
        self.plugs: list[str] = station["plugs"]
        self.min_power: float = station["min_power"]
        self.schedule = DEFAULT_SCHEDULE
        self._unsub_schedule: list[CALLBACK_TYPE] = []
        self._live_location: tuple[float, float] | None = None
        # error protection
        self.max_errors: int = get_protection(entry.options)[CONF_MAX_ERRORS]
        self.consecutive_errors = 0
        self.paused = False
        self.gone = False  # EnBW answers 404 for this station while the rest of the API works
        self._backoff_until = 0.0  # monotonic; automatic refreshes wait until then
        # single flight: concurrent refresh requests (schedule, zone, button, action) share one fetch
        self._refresh_task: asyncio.Task[None] | None = None
        self._manual_requested = False  # a manual request started or joined the running fetch
        self._unsub_probe: CALLBACK_TYPE | None = None  # hourly retry while the station is paused
        # proximity (set by the tracker and the entities)
        self.proximity_radius: int = DEFAULT_PROXIMITY_RADIUS
        self.refresh_on_approach: bool = True
        self.approach_only: bool = True
        self.zone_interval_min: int | None = ZONE_INTERVALS[DEFAULT_ZONE_INTERVAL]  # None = on entry only
        self.zone_stop_after_min: int | None = ZONE_STOP_AFTER[DEFAULT_ZONE_STOP_AFTER]  # None = unlimited
        self.zone_cooldown_min: int = int(entry.options.get(CONF_ZONE_COOLDOWN, DEFAULT_ZONE_COOLDOWN))
        self.nearby: dict[str, int] = {}
        self.nearest_m: int | None = None
        self.nearest_entity: str | None = None
        self.approach_until: dict[str, datetime] = {}
        self.approach_pending = False  # someone got closer since the last interval refresh
        # visit bookkeeping
        self._visit_start: datetime | None = None
        self._visit_announced = False  # visit_started was fired, so visit_ended fires too
        self._zone_listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self._window_expired = False
        self._unsub_zone: CALLBACK_TYPE | None = None
        self._unsub_window: CALLBACK_TYPE | None = None
        self._unsub_cooldown: CALLBACK_TYPE | None = None
        self.last_fetch_monotonic: float = 0.0
        # when a refresh first saw a charge point in its current status (per EVSE id or number)
        self._status_since: dict[str, datetime] = {}
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{self.key}",
            update_interval=None,  # refreshing is driven by the schedule (select entity), zone and button
        )
        ir.async_delete_issue(hass, DOMAIN, issue_id(self.key))  # fresh state after a reload
        ir.async_delete_issue(hass, DOMAIN, gone_issue_id(self.key))

    # ---- refresh entry points
    def raise_if_rate_limited(self) -> None:
        """For the button and the action: tell the user instead of silently doing nothing."""
        if self.api.rate_limited:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="rate_limited",
                translation_placeholders={"seconds": str(round(self.api.blocked_for))},
            )

    async def async_auto_refresh(self) -> None:
        """Automatic refresh (schedule, zone): honours pause, backoff and the API circuit breaker."""
        if self.paused or self.api.blocked or time.monotonic() < self._backoff_until:
            _LOGGER.debug(
                "Automatic refresh of %s skipped (paused=%s, api blocked=%s, backoff)",
                self.key,
                self.paused,
                self.api.blocked,
            )
            return
        await self._async_shared_refresh(manual=False)

    async def async_manual_refresh(self) -> None:
        """Manual refresh (button, action, startup): bypasses the station's pause and back-off.

        It is still paced by the API client and refused during an EnBW rate limit. Success resumes a
        paused station.
        """
        await self._async_shared_refresh(manual=True)

    async def _async_shared_refresh(self, *, manual: bool) -> None:
        """Start a fetch, or join the one that is already running (one API call for overlapping requests).

        A manual request that joins an automatic fetch upgrades it, so the 'charge point available'
        event still fires for it. The shared task is shielded: a cancelled caller does not cancel the
        fetch for the others. ``async_refresh`` handles errors itself, so the task always finishes.
        """
        task = self._refresh_task
        if task is None or task.done():
            self._manual_requested = manual
            task = self._refresh_task = self.hass.async_create_task(
                self.async_refresh(), f"{DOMAIN} refresh {self.key}"
            )
        elif manual:
            self._manual_requested = True
        await asyncio.shield(task)

    # ---- refresh schedule (set by the select entity)
    def set_schedule(self, key: str) -> None:
        self._cancel_schedule()
        self.schedule = key if key in SCHEDULES else DEFAULT_SCHEDULE
        for hours, minutes in SCHEDULES[self.schedule] or []:
            self._unsub_schedule.append(
                async_track_time_change(self.hass, self._async_scheduled_refresh, hour=hours, minute=minutes, second=0)
            )
        self.async_update_listeners()  # availability of the event entity depends on the schedule

    @property
    def refreshes_outside_zone(self) -> bool:
        """True when a refresh schedule is set: data is then fetched whether or not anyone is in the zone."""
        return SCHEDULES.get(self.schedule) is not None

    def _cancel_schedule(self) -> None:
        for unsub in self._unsub_schedule:
            unsub()
        self._unsub_schedule = []

    async def _async_scheduled_refresh(self, _now: datetime) -> None:
        await self.async_auto_refresh()

    # ---- refreshing in the zone: one 'visit' with a window
    #  - first person inside: refresh once (real entries only) + every X minutes
    #  - after 'stop after' minutes refreshing stops, even if you are still there
    #  - a new visit only starts once the zone was empty for the cooldown time
    #  - with 'approach only' the interval refreshes only while someone is getting closer
    def _cancel(self, *names: str) -> None:
        for name in names:
            unsub = getattr(self, name)
            if unsub:
                setattr(self, name, None)
                unsub()

    @property
    def visit_started(self) -> datetime | None:
        return self._visit_start

    @property
    def window_expired(self) -> bool:
        return self._window_expired

    @property
    def backoff_remaining(self) -> int:
        return max(round(self._backoff_until - time.monotonic()), 0)

    @property
    def approaching(self) -> bool:
        """True while a person inside the zone recently got closer to the station."""
        now = dt_util.utcnow()
        return any(until > now and entity in self.nearby for entity, until in self.approach_until.items())

    @callback
    def _start_window(self) -> None:
        self._cancel("_unsub_window")
        self._window_expired = False
        if self.zone_stop_after_min is None or self._visit_start is None:
            return
        remaining = self.zone_stop_after_min * 60 - (dt_util.utcnow() - self._visit_start).total_seconds()
        if remaining <= 0:
            self._window_expired = True
            return
        self._unsub_window = async_call_later(self.hass, remaining, self._window_end)

    @callback
    def _window_end(self, _now: datetime) -> None:
        self._unsub_window = None
        self._window_expired = True
        self._cancel("_unsub_zone")

    @callback
    def _start_interval(self) -> None:
        self._cancel("_unsub_zone")
        if self._visit_start is None or self._window_expired or not self.zone_interval_min:
            return
        self._unsub_zone = async_track_time_interval(
            self.hass, self._async_zone_tick, timedelta(minutes=self.zone_interval_min)
        )

    async def _async_zone_tick(self, _now: datetime) -> None:
        if not (self.refresh_on_approach and self.nearby and not self._window_expired):
            _LOGGER.debug(
                "Zone tick %s: nothing to do (in zone=%d, expired=%s)", self.key, len(self.nearby), self._window_expired
            )
            return
        if self.approach_only:
            if not self.approach_pending:
                _LOGGER.debug("Zone tick %s: nobody got closer, no refresh", self.key)
                return
            self.approach_pending = False
        _LOGGER.debug("Zone tick %s: refreshing", self.key)
        await self.async_auto_refresh()

    @callback
    def _visit_enter(self, trigger: bool) -> None:
        self._cancel("_unsub_cooldown")
        if self._visit_start is not None:  # back within the cooldown time: same visit, no new start
            return
        self._visit_start = dt_util.utcnow()
        self._visit_announced = trigger  # not when the visit is only picked up again after a restart
        if trigger:
            self._fire_zone_event("visit_started")
        self.approach_pending = False  # the entry refresh covers the approach so far
        recent = time.monotonic() - self.last_fetch_monotonic < MIN_APPROACH_REFRESH_GAP
        _LOGGER.debug(
            "Visit at %s starts (in zone=%d, entry refresh=%s)", self.key, len(self.nearby), trigger and not recent
        )
        if trigger and not recent:
            self.hass.async_create_task(self.async_auto_refresh())
        self._start_window()
        self._start_interval()

    @callback
    def _visit_leave(self) -> None:
        self._cancel("_unsub_cooldown")
        if self.zone_cooldown_min <= 0:
            self._visit_end()
            return
        self._unsub_cooldown = async_call_later(self.hass, self.zone_cooldown_min * 60, self._visit_end)

    @callback
    def _visit_end(self, _now: datetime | None = None, *, fire: bool = True) -> None:
        self._cancel("_unsub_zone", "_unsub_window", "_unsub_cooldown")
        if self._visit_start is not None and self._visit_announced and fire:
            self._fire_zone_event("visit_ended")
        self._visit_announced = False
        self._visit_start = None
        self._window_expired = False

    @callback
    def apply_zone_settings(self) -> None:
        """After a change of the switch or selects: set up the timers again."""
        if not self.refresh_on_approach:
            self._visit_end()
            return
        if self._visit_start is None:
            if self.nearby:
                self._visit_enter(trigger=False)
            return
        self._start_window()
        self._start_interval()

    async def async_shutdown(self) -> None:
        self._cancel_schedule()
        self._visit_end(fire=False)
        self._cancel("_unsub_probe")
        await super().async_shutdown()

    # ---- fetching
    async def _async_update_data(self) -> dict[str, Any]:
        self.last_fetch_monotonic = time.monotonic()
        previous = self.view
        try:
            detail = await self.api.async_detail(self.station_id, auto=not self._manual_requested)
        except EnbwAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EnbwBlocked as err:  # API paused or rate limited: not the station's fault
            if self.data:  # keep showing the last data instead of turning everything 'unknown'
                _LOGGER.debug("Refresh of %s skipped: %s", self.key, err)
                return self.data
            raise UpdateFailed(str(err)) from err
        except EnbwNotFound as err:
            await self._async_not_found()
            raise UpdateFailed(f"EnBW does not know this station ({err})") from err
        except EnbwApiError as err:
            self._register_error()
            raise UpdateFailed(f"Fetching EnBW data failed ({err})") from err
        self._register_success()
        view = build_view(detail, self.plugs, self.min_power)
        self._track_status_changes(previous, view, dt_util.utcnow())
        if view["lat"] is not None and view["lon"] is not None:
            self._live_location = (view["lat"], view["lon"])
        # read after the fetch: a manual request that joined meanwhile counts as well
        self._detect_changed_points(previous, view)
        return {
            "view": view,
            "raw": detail,
            "raw_points": len(detail.get("chargePoints") or []),
            "fetched": dt_util.utcnow(),
        }

    # ---- a 404 for this station
    async def _async_not_found(self) -> None:
        """EnBW answered 404 for the station: is the station gone, or did the whole API move?

        One extra area search around the station tells them apart (shared by all stations for a few
        minutes). Gone: a repair notice for this station. Moved: the API-level notice (see ``__init__``)
        explains it, so no notice per station. Not sure: handled like any other error.
        """
        location = self.location
        alive = await self.api.async_check_alive(*location) if location else None
        newly_gone = bool(alive) and not self.gone
        if alive:
            self.gone = True  # before the error is registered, so a pause does not add a second notice
        self._register_error()
        if newly_gone:
            _LOGGER.warning(
                "EnBW no longer knows station %s (%s, HTTP 404) while the rest of the API works; it was probably "
                "re-registered under a new number. Remove it and add it again through the search",
                self.station["name"],
                self.station_id,
            )
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                gone_issue_id(self.key),
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="station_gone",
                translation_placeholders={"name": self.station["name"], "station_id": self.station_id},
            )
        elif alive is False:
            _LOGGER.debug("Station %s: 404, but the whole API answers 404 (API moved?)", self.key)

    # ---- error protection
    def _register_error(self) -> None:
        self.consecutive_errors += 1
        backoff = min(STATION_BACKOFF_BASE * 2 ** (self.consecutive_errors - 1), STATION_BACKOFF_MAX)
        self._backoff_until = time.monotonic() + backoff
        if self.consecutive_errors >= self.max_errors and not self.paused:
            self.paused = True
            _LOGGER.warning(
                "Station %s paused after %d consecutive errors; retried every %d min, or press Refresh",
                self.key,
                self.consecutive_errors,
                STATION_PROBE_MIN,
            )
            # A vanished station or a moved API has its own, clearer repair notice
            if not (self.gone or self.api.api_moved):
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id(self.key),
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key="station_paused",
                    translation_placeholders={
                        "name": self.station["name"],
                        "errors": str(self.consecutive_errors),
                        "minutes": str(STATION_PROBE_MIN),
                    },
                )
            self._unsub_probe = async_track_time_interval(
                self.hass, self._async_probe, timedelta(minutes=STATION_PROBE_MIN)
            )
        # the base class only notifies listeners on a state change; the error counters changed too
        self.async_update_listeners()

    def _register_success(self) -> None:
        self.consecutive_errors = 0
        self._backoff_until = 0.0
        if self.gone:
            self.gone = False
            ir.async_delete_issue(self.hass, DOMAIN, gone_issue_id(self.key))
            _LOGGER.info("EnBW knows station %s again", self.key)
        if self.paused:
            self.paused = False
            self._cancel("_unsub_probe")
            ir.async_delete_issue(self.hass, DOMAIN, issue_id(self.key))
            _LOGGER.info("Station %s is working again", self.key)

    async def _async_probe(self, _now: datetime) -> None:
        """Hourly retry of a paused station, so it recovers by itself once the cause is gone.

        Counts as automatic (no 'charge point available' event) and is skipped while the whole API is
        paused. A failure keeps the station paused; a success resumes it.
        """
        if not self.paused or self.api.blocked:
            return
        _LOGGER.debug("Paused station %s: trying again", self.key)
        await self._async_shared_refresh(manual=False)

    # ---- status changes per charge point
    @staticmethod
    def point_key(point: dict[str, Any]) -> str:
        return str(point["evse"] or point["number"])

    def _track_status_changes(self, old: dict[str, Any] | None, new: dict[str, Any], now: datetime) -> None:
        """Remember when a refresh saw a charge point change status (the change itself happened sometime before)."""
        if old is None:
            return
        before = {self.point_key(p): p["status"] for p in old["all_points"]}
        for point in new["all_points"]:
            key = self.point_key(point)
            if key in before and before[key] != point["status"]:
                self._status_since[key] = now

    def status_changed_at(self, key: str) -> datetime | None:
        """When a refresh first saw the charge point in its current status; None if not seen to change yet."""
        return self._status_since.get(key)

    def restore_status_changed_at(self, key: str, status: str, since: datetime) -> None:
        """After a restart: keep the moment from before, as long as the status is still the same."""
        point = next((p for p in (self.view or {}).get("all_points", []) if self.point_key(p) == key), None)
        if point and point["status"] == status and key not in self._status_since:
            self._status_since[key] = since

    # ---- events
    def _detect_changed_points(self, old: dict[str, Any] | None, new: dict[str, Any]) -> None:
        """Fire an event for every charge point that became available or occupied since the previous refresh.

        Works at every refresh (manual and automatic); the first refresh after loading never fires.
        A point counts as changed when its status differs, or when EnBW's own change time (``status_since``)
        is newer while the status looks the same (it changed and changed back in between). Moves to or
        from unknown / out of service fire nothing for occupied. ``changed_at`` is EnBW's time, if sent.
        """
        if old is None:
            return
        before = {(p["evse"] or p["number"]): p for p in old["points"]}
        for point in new["points"]:
            prev = before.get(point["evse"] or point["number"])
            if prev is None or point["status"] not in ("available", "occupied"):
                continue
            newer = bool(point.get("status_since") and prev.get("status_since")) and (
                point["status_since"] > prev["status_since"]
            )
            if point["status"] == prev["status"] and not newer:
                continue
            if point["status"] == "occupied" and prev["status"] == "unknown":
                continue
            self.hass.bus.async_fire(
                EVENT_CHARGE_POINT_AVAILABLE if point["status"] == "available" else EVENT_CHARGE_POINT_OCCUPIED,
                {
                    "station_id": self.station_id,
                    "station_name": self.station["name"],
                    "charge_point": point["name"],
                    "number": point["number"],
                    "evse": point["evse"],
                    "power_kw": point["power_kw"],
                    "connectors": point["connectors"],
                    "available": new["free"],
                    "total": new["total"],
                    "changed_at": point.get("status_since"),
                    "previous_status": prev["status"],
                },
            )

    # ---- accessors
    @property
    def view(self) -> dict[str, Any] | None:
        return self.data["view"] if self.data else None

    @property
    def live_location(self) -> tuple[float, float] | None:
        """Position from the last EnBW response (None until a response with coordinates arrived)."""
        return self._live_location

    @property
    def location(self) -> tuple[float, float] | None:
        """Position of the station: the user's override, else the configuration, else the live response."""
        lat, lon = self.station.get(CONF_LAT_OVERRIDE), self.station.get(CONF_LON_OVERRIDE)
        if lat is not None and lon is not None:
            return float(lat), float(lon)
        lat, lon = self.station.get("lat"), self.station.get("lon")
        if lat is not None and lon is not None:
            return float(lat), float(lon)
        return self._live_location

    @callback
    def set_proximity(
        self,
        nearby: dict[str, int],
        nearest: int | None,
        trigger: bool = False,
        nearest_entity: str | None = None,
    ) -> None:
        if nearby == self.nearby and nearest == self.nearest_m and nearest_entity == self.nearest_entity:
            return
        was_empty = not self.nearby
        previous = self.nearby
        entered = set(nearby) - set(previous)
        left = set(previous) - set(nearby)
        self.nearby = nearby
        self.nearest_m = nearest
        self.nearest_entity = nearest_entity
        if trigger:
            for person in sorted(left):
                self._fire_zone_event("person_left", person, previous[person])
            for person in sorted(entered):
                self._fire_zone_event("person_entered", person, nearby[person])
        if self.refresh_on_approach:
            if nearby and was_empty:
                self._visit_enter(trigger)
            elif not nearby and not was_empty:
                self._visit_leave()
        self.async_update_listeners()

    @callback
    def async_add_zone_listener(self, listener: Callable[[str, dict[str, Any]], None]) -> CALLBACK_TYPE:
        """Called (in order) for every zone event; returns the function that removes the listener."""
        self._zone_listeners.append(listener)
        return lambda: self._zone_listeners.remove(listener)

    def _fire_zone_event(self, event_type: str, person: str | None = None, distance: int | None = None) -> None:
        """Hand a zone event to the event entity of this station.

        Deliberately not a bus event: the recorder stores bus events with all their data, which would build
        a location history. The event entity keeps these attributes out of the recorder.
        """
        data: dict[str, Any] = {"in_zone": len(self.nearby)}
        if person is not None:
            state = self.hass.states.get(person)
            tracker = self.entry.runtime_data.tracker
            data |= {
                "person": (state.attributes.get("friendly_name") if state else None) or person,
                "entity_id": person,
                "activity": tracker.current_activity(person) if tracker else None,
                "distance_m": coarse_distance(distance) if distance is not None else None,
            }
        for listener in list(self._zone_listeners):
            listener(event_type, data)

    @property
    def is_stale(self) -> bool:
        """True when there is no data or the last successful update is older than a day."""
        if not self.data:
            return True
        return dt_util.utcnow() - self.data["fetched"] > STALE_AFTER

    @property
    def fresh_view(self) -> dict[str, Any] | None:
        """The view when it is current (successful and not older than a day), otherwise None."""
        return self.view if self.last_update_success and self.data and not self.is_stale else None

    def age_minutes(self) -> int | None:
        if not self.data:
            return None
        return round((dt_util.utcnow() - self.data["fetched"]).total_seconds() / 60)
