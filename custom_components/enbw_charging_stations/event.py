"""Event entities per station: charge point changes, and who enters or leaves the zone."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_PERSONS, EVENT_CHARGE_POINT_AVAILABLE, EVENT_CHARGE_POINT_OCCUPIED
from .coordinator import EnbwConfigEntry
from .sensor import EnbwEntity

EVENT_TYPES = {
    EVENT_CHARGE_POINT_AVAILABLE: "charge_point_available",
    EVENT_CHARGE_POINT_OCCUPIED: "charge_point_occupied",
}

ZONE_EVENT_TYPES = ["person_entered", "person_left", "visit_started", "visit_ended"]


async def async_setup_entry(
    hass: HomeAssistant, entry: EnbwConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    # The zone entity only exists when persons are selected (opt-in); otherwise there is nothing to report
    with_zone = bool(entry.options.get(CONF_PERSONS))
    entities: list[EventEntity] = []
    for c in entry.runtime_data.coordinators.values():
        entities.append(ChargePointEvent(c))
        if with_zone:
            entities.append(ZoneEvent(c))
    async_add_entities(entities)


class ChargePointEvent(EnbwEntity, EventEntity):
    """Mirrors the ``..._charge_point_available`` and ``..._charge_point_occupied`` bus events of this station.

    The bus events fire at every refresh that shows a change. Without a refresh schedule, data is only
    fetched when someone is in the zone (or at a manual refresh), so the entity is unavailable while
    nobody is inside the radius. With a schedule it stays available. The bus events fire either way.
    """

    _attr_event_types = list(EVENT_TYPES.values())
    _attr_icon = "mdi:ev-plug-type2"
    # keep the event type attribute in the recorder (the logbook needs it)
    _unrecorded_attributes = frozenset({"connectors"})

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "event")

    @property
    def available(self) -> bool:
        return bool(self.coordinator.nearby) or self.coordinator.refreshes_outside_zone

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        station_id = self.coordinator.station_id

        @callback
        def _matches(data: Any) -> bool:
            return data.get("station_id") == station_id

        for bus_event in EVENT_TYPES:
            self.async_on_remove(self.hass.bus.async_listen(bus_event, self._handle_event, event_filter=_matches))

    @callback
    def _handle_event(self, event: Event) -> None:
        self._trigger_event(EVENT_TYPES[event.event_type], dict(event.data))
        self.async_write_ha_state()


class ZoneEvent(EnbwEntity, EventEntity):
    """Fires when a tracked person enters or leaves the zone, and when a refresh visit starts or ends.

    Replaces the former 'Persons nearby' sensor, whose state history was a location history. The
    recorder only keeps the time and the event type; who, how far and the activity are attributes that
    stay in memory (usable in automations through the state trigger), never in the database. There is
    no bus event for this on purpose: the recorder stores bus events including their data.
    """

    _attr_event_types = ZONE_EVENT_TYPES
    _attr_icon = "mdi:map-marker-radius"
    _unrecorded_attributes = frozenset({"person", "entity_id", "activity", "distance_m", "in_zone"})

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "zone")

    @property
    def available(self) -> bool:
        return True  # independent of whether EnBW answers

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_zone_listener(self._handle_zone_event))

    @callback
    def _handle_zone_event(self, event_type: str, data: dict[str, Any]) -> None:
        self._trigger_event(event_type, data)
        self.async_write_ha_state()
