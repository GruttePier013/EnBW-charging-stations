"""Diagnostics download: configuration, health state and the raw EnBW responses.

Diagnostics are often attached to public GitHub issues, so the API key, the tracked persons, all
coordinates and everything that pins down a station (name, address, station and EVSE ids, distance from
home) are redacted: the stations a user picks lie around where they live. Stations are shown as
``station_1``, ``station_2``, … and persons in the zone as ``person_1``, ``person_2``, … so the zone
logic can still be followed.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from .const import CONF_API_KEY, CONF_LAT_OVERRIDE, CONF_LON_OVERRIDE, CONF_PERSONS, CONF_STATIONS, DOMAIN
from .coordinator import EnbwConfigEntry, StationCoordinator
from .parser import unrecognized_statuses

TO_REDACT = {
    CONF_API_KEY,
    CONF_PERSONS,
    CONF_LAT_OVERRIDE,
    CONF_LON_OVERRIDE,
    "lat",
    "lon",
    "latitude",
    "longitude",
    # what pins down a station (and so the area where the user lives)
    "address",
    "shortAddress",
    "street",
    "streetName",
    "houseNumber",
    "city",
    "postalCode",
    "zipCode",
    "stationId",
    "station_id",
    "locationId",
    "evse",
    "evseId",
    "distance",
    "distance_m",
}
# Only at the top level of a station (config, view, raw response): charge points keep their 'name'
STATION_TOP_LEVEL = {"id", "name"}


def _anonymize(entity_ids: list[str]) -> dict[str, str]:
    """Stable placeholders for person entity ids (sorted, so the same person gets the same label)."""
    return {entity_id: f"person_{i}" for i, entity_id in enumerate(sorted(set(entity_ids)), 1)}


def _redact_station(data: Any) -> Any:
    """Redact the station-identifying keys at the top level, then the shared keys everywhere."""
    if isinstance(data, dict):
        data = {k: ("**REDACTED**" if k in STATION_TOP_LEVEL else v) for k, v in data.items()}
    return async_redact_data(data, TO_REDACT)


def _station_diagnostics(c: StationCoordinator) -> dict[str, Any]:
    alias = _anonymize([*c.nearby, *c.approach_until, *([c.nearest_entity] if c.nearest_entity else [])])
    data = {
        "config": _redact_station(c.station),
        "health": {
            "last_update_success": c.last_update_success,
            "consecutive_errors": c.consecutive_errors,
            "max_errors": c.max_errors,
            "paused": c.paused,
            "gone": c.gone,
            "data_age_min": c.age_minutes(),
        },
        "settings": {
            "schedule": c.schedule,
            "refresh_on_approach": c.refresh_on_approach,
            "approach_only": c.approach_only,
            "zone_interval_min": c.zone_interval_min,
            "zone_stop_after_min": c.zone_stop_after_min,
            "zone_cooldown_min": c.zone_cooldown_min,
            "proximity_radius": c.proximity_radius,
        },
        "proximity": {
            "nearby": {alias[e]: m for e, m in c.nearby.items()},
            "nearest_m": c.nearest_m,
            "nearest_entity": alias.get(c.nearest_entity) if c.nearest_entity else None,
            "approaching": c.approaching,
            "visit_started": c.visit_started.isoformat() if c.visit_started else None,
            "window_expired": c.window_expired,
            "approach_pending": c.approach_pending,
            "backoff_s": c.backoff_remaining,
        },
        "view": _redact_station(c.view),
        "raw_response": _redact_station(c.data["raw"]) if c.data else None,
    }
    return async_redact_data(data, TO_REDACT)


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: EnbwConfigEntry) -> dict[str, Any]:
    data = entry.runtime_data
    station_alias = {key: f"station_{i}" for i, key in enumerate(data.coordinators, 1)}
    stored = {"data": dict(entry.data), "options": dict(entry.options)}
    for part in stored.values():
        if isinstance(part.get(CONF_STATIONS), list):
            part[CONF_STATIONS] = [_redact_station(s) for s in part[CONF_STATIONS]]
    return {
        "entry": async_redact_data(stored, TO_REDACT),
        "api": {
            "consecutive_errors": data.api.consecutive_errors,
            "recent_errors": data.api.recent_errors,
            "outage": data.api.outage,
            "rate_limited": data.api.rate_limited,
            "paused_for_s": round(data.api.blocked_for),
            "auth_failed": data.api.auth_failed,
            "api_moved": data.api.api_moved,
        },
        "unrecognized_statuses": unrecognized_statuses(),
        "stations": {station_alias[key]: _station_diagnostics(c) for key, c in data.coordinators.items()},
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: EnbwConfigEntry, device: DeviceEntry
) -> dict[str, Any]:
    coordinators = entry.runtime_data.coordinators
    for domain, key in device.identifiers:
        if domain == DOMAIN and key in coordinators:
            return _station_diagnostics(coordinators[key])
    return {}
