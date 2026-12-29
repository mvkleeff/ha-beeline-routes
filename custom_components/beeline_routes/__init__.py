"""Beeline Routes: plan motorcycle routes and save them to your Beeline account (unofficial)."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS
from .lib.beeline import BeelineError
from .manager import RouteManager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_PLACE = cv.string
PLAN_SCHEMA = vol.Schema({
    vol.Optional("config_entry_id"): cv.string,
    vol.Optional("start"): _PLACE,
    vol.Optional("destination"): _PLACE,
    vol.Optional("via"): vol.Any(cv.string, [cv.string]),
    vol.Optional("loop_minutes"): vol.All(vol.Coerce(int), vol.Range(min=20, max=600)),
    vol.Optional("curvy"): vol.All(vol.Coerce(int), vol.Range(min=0, max=3)),
    vol.Optional("variety"): vol.All(vol.Coerce(int), vol.Range(min=0, max=2)),
    vol.Optional("avoid_motorways"): cv.boolean,
    vol.Optional("avoid_tolls"): cv.boolean,
    vol.Optional("avoid_unpaved"): cv.boolean,
    vol.Optional("avoid_ferries"): cv.boolean,
    vol.Optional("avoid_rain"): cv.boolean,
    vol.Optional("avoid_traffic"): cv.boolean,
    vol.Optional("depart"): vol.Any(cv.string, cv.datetime, vol.Coerce(float)),
    vol.Optional("name"): cv.string,
    vol.Optional("save"): cv.boolean,
})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def plan(call: ServiceCall) -> ServiceResponse:
        managers: dict[str, RouteManager] = hass.data.get(DOMAIN, {})
        if not managers:
            raise HomeAssistantError("Beeline Routes is not set up")
        eid = call.data.get("config_entry_id")
        mgr = managers.get(eid) if eid else next(iter(managers.values()))
        if mgr is None:
            raise HomeAssistantError(f"unknown config entry {eid}")
        body = {k: v for k, v in call.data.items() if k != "config_entry_id"}
        res = await mgr.async_plan(body)
        if not res.get("ok") and not call.return_response:
            raise HomeAssistantError(res.get("error", "planning failed"))
        return res if call.return_response else None

    hass.services.async_register(DOMAIN, "plan", plan, schema=PLAN_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    mgr = RouteManager(hass, entry)
    await mgr.async_load()
    try:
        await mgr.async_check()
    except BeelineError as e:
        raise ConfigEntryNotReady(str(e)) from e
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = mgr
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return ok
