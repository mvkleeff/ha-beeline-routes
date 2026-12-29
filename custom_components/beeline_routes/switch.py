"""Avoid options (each on its own) and save-to-Beeline."""
from homeassistant.components.switch import SwitchEntity

from .const import DOMAIN, SWITCHES
from .entity import BeelineEntity

ICONS = {"avoid_motorways": "mdi:highway", "avoid_tolls": "mdi:cash-remove", "avoid_unpaved": "mdi:road-variant",
         "avoid_ferries": "mdi:ferry", "avoid_rain": "mdi:weather-pouring", "avoid_traffic": "mdi:car-multiple",
         "save": "mdi:content-save"}


async def async_setup_entry(hass, entry, async_add_entities):
    mgr = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(Toggle(mgr, k) for k in SWITCHES)


class Toggle(BeelineEntity, SwitchEntity):
    def __init__(self, mgr, key):
        super().__init__(mgr, key)
        self._attr_icon = ICONS[key]

    @property
    def is_on(self):
        return bool(self.mgr.settings.get(self.key))

    async def async_turn_on(self, **kwargs) -> None:
        await self.mgr.async_set(self.key, True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.mgr.async_set(self.key, False)
