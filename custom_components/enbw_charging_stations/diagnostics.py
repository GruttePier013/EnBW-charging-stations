"""Diagnostics download: configuration, health state and the raw EnBW responses.

Diagnostics are often attached to public GitHub issues, so the API key, the tracked persons and all
coordinates (which reveal where the user lives or travels) are redacted. Persons in the zone are
replaced by ``person_1``, ``person_2``, … so the zone logic can still be followed.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from .const import CONF_API_KEY, CONF_LAT_OVERRIDE, CONF_LON_OVERRIDE, CONF_PERSONS, DOMAIN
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
}


def _anonymize(entity_ids: list[str]) -> dict[str, str]:
    """Stable placeholders for person entity ids (sorted, so the same person gets the same label)."""
    return {entity_id: f"person_{i}" for i, entity_id in enumerate(sorted(set(entity_ids)), 1)}


def _station_diagnostics(c: StationCoordinator) -> dict[str, Any]:
    alias = _anonymize([*c.nearby, *c.approach_until, *([c.nearest_entity] if c.nearest_entity else [])])
    data = {
        "config": c.station,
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
        "view": c.view,
        "raw_response": c.data["raw"] if c.data else None,
    }
    return async_redact_data(data, TO_REDACT)


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: EnbwConfigEntry) -> dict[str, Any]:
    data = entry.runtime_data
    return {
        "entry": async_redact_data({"data": dict(entry.data), "options": dict(entry.options)}, TO_REDACT),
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
        "stations": {key: _station_diagnostics(c) for key, c in data.coordinators.items()},
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: EnbwConfigEntry, device: DeviceEntry
) -> dict[str, Any]:
    coordinators = entry.runtime_data.coordinators
    for domain, key in device.identifiers:
        if domain == DOMAIN and key in coordinators:
            return _station_diagnostics(coordinators[key])
    return {}
