"""Refresh buttons: one per station and one that refreshes all stations."""

from __future__ import annotations

import asyncio

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import ENTITY_PREFIX
from .coordinator import EnbwConfigEntry
from .sensor import EnbwEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: EnbwConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities: list[ButtonEntity] = [RefreshButton(c) for c in entry.runtime_data.coordinators.values()]
    entities.append(RefreshAllButton(entry))
    async_add_entities(entities)


class RefreshButton(EnbwEntity, ButtonEntity):
    """Fetches the current status right now (also resumes a station that paused after errors)."""

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "refresh")

    @property
    def available(self) -> bool:
        return True  # also usable to retry a failed or paused station

    async def async_press(self) -> None:
        self.coordinator.raise_if_rate_limited()
        await self.coordinator.async_manual_refresh()


class RefreshAllButton(ButtonEntity):
    """Refreshes every station of the integration (same as the ``enbw_charging_stations.refresh`` action without a target)."""

    _attr_has_entity_name = True
    _attr_translation_key = "refresh_all"
    _attr_icon = "mdi:refresh-circle"

    def __init__(self, entry: EnbwConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_refresh_all"
        self.entity_id = f"button.{ENTITY_PREFIX}_refresh_all"

    async def async_press(self) -> None:
        coordinators = list(self._entry.runtime_data.coordinators.values())
        if coordinators:
            coordinators[0].raise_if_rate_limited()  # all stations share one API client
        await asyncio.gather(*(c.async_manual_refresh() for c in coordinators))
