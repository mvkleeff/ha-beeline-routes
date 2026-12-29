"""Preview map of the last route."""
from homeassistant.components.image import ImageEntity

from .const import DOMAIN
from .entity import BeelineEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([RouteMap(hass, hass.data[DOMAIN][entry.entry_id])])


class RouteMap(BeelineEntity, ImageEntity):
    _attr_content_type = "image/png"

    def __init__(self, hass, mgr):
        BeelineEntity.__init__(self, mgr, "map")
        ImageEntity.__init__(self, hass)

    @property
    def image_last_updated(self):
        return self.mgr.image_updated

    async def async_image(self):
        if not self.mgr.image_updated:
            return None

        def read():
            with open(self.mgr.image_path, "rb") as f:
                return f.read()
        try:
            return await self.hass.async_add_executor_job(read)
        except OSError:
            return None
