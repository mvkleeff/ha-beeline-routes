"""State shared by the entities and the plan service of one config entry."""
from __future__ import annotations

import asyncio
import os
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DEFAULT_OPTIONS, DOMAIN, EVENT_PLANNED, SIGNAL, SWITCHES
from .lib import run
from .lib.beeline import Beeline
from .lib.planner import History


class RouteManager:
    """Settings (shared by all entities), the Beeline client and the last result."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass, self.entry = hass, entry
        self.data_dir = hass.config.path(".storage", DOMAIN, entry.entry_id)
        media = (hass.config.media_dirs or {}).get("local") or hass.config.path("media")
        self.image_path = os.path.join(media, DOMAIN, "route.png")
        self.client = Beeline(entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD], data_dir=self.data_dir)
        self.history: History | None = None
        self._store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.settings")
        self.settings: dict[str, Any] = {}
        self.status = "idle"
        self.error: str | None = None
        self.last: dict[str, Any] | None = None
        self.image_updated = None
        self._lock = asyncio.Lock()

    @property
    def opts(self) -> dict[str, Any]:
        return {**DEFAULT_OPTIONS, **self.entry.options}

    def _defaults(self) -> dict[str, Any]:
        o = self.opts
        return {
            "start": "", "destination": "", "via": "", "depart": "", "loop_minutes": 90,
            "curvy": int(o["default_curvy"]), "variety": int(o["default_variety"]),
            "avoid_motorways": bool(o["default_avoid_motorways"]), "avoid_tolls": bool(o["default_avoid_tolls"]),
            "avoid_unpaved": bool(o["default_avoid_unpaved"]), "avoid_ferries": bool(o["default_avoid_ferries"]),
            "avoid_rain": True, "avoid_traffic": bool(o.get("tomtom_api_key")), "save": True,
        }

    async def async_load(self) -> None:
        await self.hass.async_add_executor_job(os.makedirs, self.data_dir, 0o700, True)
        self.history = await self.hass.async_add_executor_job(History, os.path.join(self.data_dir, "history.json"))
        stored = await self._store.async_load() or {}
        self.settings = {**self._defaults(), **{k: v for k, v in stored.items() if k in self._defaults()}}

    async def async_check(self) -> dict:
        return await self.hass.async_add_executor_job(self.client.status)

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, SIGNAL.format(self.entry.entry_id))

    async def async_set(self, key: str, value: Any) -> None:
        self.settings[key] = value
        await self._store.async_save(self.settings)
        self._notify()

    def request_from_settings(self) -> dict[str, Any]:
        s = self.settings
        body = {k: s[k] for k in ("curvy", "variety", *SWITCHES)}
        body["start"] = s.get("start") or "home"
        if s.get("destination"):
            body["destination"] = s["destination"]
        else:
            body["loop_minutes"] = int(s.get("loop_minutes") or 90)
        if s.get("via"):
            body["via"] = s["via"]
        if s.get("depart"):
            body["depart"] = s["depart"]
        return body

    def _zones(self) -> dict:
        out = {}
        for st in self.hass.states.async_all("zone"):
            if "latitude" not in st.attributes:
                continue
            p = (st.attributes["latitude"], st.attributes["longitude"])
            name = st.attributes.get("friendly_name") or st.object_id
            for k in {st.entity_id, st.object_id, name.lower()}:
                out[k.lower()] = (p, name)
            if st.entity_id == "zone.home":
                for k in ("home", "thuis", "huis"):
                    out[k] = (p, name)
        return out

    async def async_plan(self, body: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            self.status, self.error = "planning", None
            self._notify()
            lang = "nl" if (self.hass.config.language or "").startswith("nl") else "en"
            zones = self._zones()
            res = await self.hass.async_add_executor_job(
                lambda: run.plan(self.client, self.history, self.opts, body, zones=zones,
                                 lang=lang, data_dir=self.data_dir, image_path=self.image_path))
            if res.get("ok"):
                self.status, self.last = "done", res
                if res.get("image"):
                    self.image_updated = dt_util.utcnow()
                self.hass.bus.async_fire(EVENT_PLANNED, {k: v for k, v in res.items() if k != "image"})
            else:
                self.status, self.error = "error", res.get("error")
            self._notify()
            return res
