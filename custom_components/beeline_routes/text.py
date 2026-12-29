"""Destination, waypoints, start and departure as text entities."""
from homeassistant.components.text import TextEntity

from .const import DOMAIN, TEXTS
from .entity import BeelineEntity

ICONS = {"destination": "mdi:map-marker", "via": "mdi:map-marker-path", "start": "mdi:home-map-marker", "depart": "mdi:clock-start"}


async def async_setup_entry(hass, entry, async_add_entities):
    mgr = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(BeelineText(mgr, k) for k in TEXTS)


class BeelineText(BeelineEntity, TextEntity):
    _attr_native_max = 255

    def __init__(self, mgr, key):
        super().__init__(mgr, key)
        self._attr_icon = ICONS[key]

    @property
    def native_value(self):
        return self.mgr.settings.get(self.key) or ""

    async def async_set_value(self, value: str) -> None:
        await self.mgr.async_set(self.key, value.strip())
