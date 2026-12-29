"""Round trip riding time."""
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTime

from .const import DOMAIN
from .entity import BeelineEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([LoopMinutes(hass.data[DOMAIN][entry.entry_id], "loop_minutes")])


class LoopMinutes(BeelineEntity, NumberEntity):
    _attr_icon = "mdi:timer-outline"
    _attr_native_min_value = 20
    _attr_native_max_value = 480
    _attr_native_step = 10
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    @property
    def native_value(self):
        return self.mgr.settings.get("loop_minutes", 90)

    async def async_set_native_value(self, value: float) -> None:
        await self.mgr.async_set("loop_minutes", int(value))
