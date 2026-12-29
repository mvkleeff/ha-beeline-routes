"""Curvy level and variety."""
from homeassistant.components.select import SelectEntity

from .const import CURVY, DOMAIN, VARIETY
from .entity import BeelineEntity


async def async_setup_entry(hass, entry, async_add_entities):
    mgr = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Choice(mgr, "curvy", CURVY, "mdi:sine-wave"), Choice(mgr, "variety", VARIETY, "mdi:shuffle-variant")])


class Choice(BeelineEntity, SelectEntity):
    def __init__(self, mgr, key, options, icon):
        super().__init__(mgr, key)
        self._attr_options, self._attr_icon = options, icon

    @property
    def current_option(self):
        return self.options[int(self.mgr.settings.get(self.key, 1))]

    async def async_select_option(self, option: str) -> None:
        await self.mgr.async_set(self.key, self.options.index(option))
