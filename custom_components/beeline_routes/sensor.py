"""Planner status and the last planned route."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity

from .const import DOMAIN, STATUS
from .entity import BeelineEntity


async def async_setup_entry(hass, entry, async_add_entities):
    mgr = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Status(mgr, "status"), LastRoute(mgr, "last_route")])


class Status(BeelineEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUS
    _attr_icon = "mdi:information-outline"

    @property
    def native_value(self):
        return self.mgr.status

    @property
    def extra_state_attributes(self):
        return {"error": self.mgr.error} if self.mgr.error else None


class LastRoute(BeelineEntity, SensorEntity):
    _attr_icon = "mdi:map-check"

    @property
    def native_value(self):
        last = self.mgr.last
        return last["summary"][:255] if last else None

    @property
    def extra_state_attributes(self):
        last = self.mgr.last
        return {k: v for k, v in last.items() if k not in ("summary", "ok")} if last else None
