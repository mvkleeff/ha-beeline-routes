"""Plan route with the current settings."""
from homeassistant.components.button import ButtonEntity

from .const import DOMAIN
from .entity import BeelineEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([PlanButton(hass.data[DOMAIN][entry.entry_id], "plan")])


class PlanButton(BeelineEntity, ButtonEntity):
    _attr_icon = "mdi:motorbike"

    async def async_press(self) -> None:
        mgr = self.mgr
        self.hass.async_create_background_task(mgr.async_plan(mgr.request_from_settings()), "beeline_routes_plan")
