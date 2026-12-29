"""Base entity: one device per account, refreshed when the shared state changes."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, SIGNAL
from .manager import RouteManager


class BeelineEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, mgr: RouteManager, key: str) -> None:
        self.mgr, self.key = mgr, key
        self._attr_translation_key = key
        self._attr_unique_id = f"{mgr.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, mgr.entry.entry_id)}, name="Beeline Routes", manufacturer="ha-beeline-routes",
            model="Route planner (unofficial)", entry_type=DeviceEntryType.SERVICE)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(
            self.hass, SIGNAL.format(self.mgr.entry.entry_id), self.async_write_ha_state))
