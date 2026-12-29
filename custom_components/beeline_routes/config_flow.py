"""Config and options flow for Beeline Routes."""
from __future__ import annotations

import tempfile
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector, NumberSelectorConfig, NumberSelectorMode, SelectSelector, SelectSelectorConfig,
    SelectSelectorMode, TextSelector, TextSelectorConfig, TextSelectorType,
)

from .const import CONF_PREFIX, CONF_TOMTOM, CURVY, DEFAULT_OPTIONS, DOMAIN, VARIETY
from .lib.beeline import Beeline, BeelineError


def _check(email: str, password: str) -> dict:
    with tempfile.TemporaryDirectory() as d:
        return Beeline(email, password, data_dir=d).status()


class BeelineRoutesConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_EMAIL].strip().lower())
            self._abort_if_unique_id_configured()
            try:
                st = await self.hass.async_add_executor_job(_check, user_input[CONF_EMAIL].strip(), user_input[CONF_PASSWORD])
            except BeelineError as e:
                errors["base"] = "invalid_auth" if "login failed" in str(e) else "cannot_connect"
            else:
                if not st.get("supported"):
                    errors["base"] = "unsupported_account"
                else:
                    tomtom = user_input.pop(CONF_TOMTOM, "") or ""
                    return self.async_create_entry(
                        title="Beeline Routes",
                        data={CONF_EMAIL: user_input[CONF_EMAIL].strip(), CONF_PASSWORD: user_input[CONF_PASSWORD]},
                        options={**DEFAULT_OPTIONS, CONF_TOMTOM: tomtom},
                    )
        schema = vol.Schema({
            vol.Required(CONF_EMAIL): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)),
            vol.Required(CONF_PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            vol.Optional(CONF_TOMTOM, default=""): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BeelineRoutesOptionsFlow()


class BeelineRoutesOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input["default_curvy"] = CURVY.index(user_input["default_curvy"])
            user_input["default_variety"] = VARIETY.index(user_input["default_variety"])
            user_input["moto_speed_kmh"] = int(user_input["moto_speed_kmh"])
            return self.async_create_entry(data={**DEFAULT_OPTIONS, **user_input})
        o = {**DEFAULT_OPTIONS, **self.config_entry.options}
        schema = vol.Schema({
            vol.Optional("default_curvy", default=CURVY[int(o["default_curvy"])]): SelectSelector(
                SelectSelectorConfig(options=CURVY, translation_key="curvy", mode=SelectSelectorMode.DROPDOWN)),
            vol.Optional("default_variety", default=VARIETY[int(o["default_variety"])]): SelectSelector(
                SelectSelectorConfig(options=VARIETY, translation_key="variety", mode=SelectSelectorMode.DROPDOWN)),
            vol.Optional("default_avoid_motorways", default=o["default_avoid_motorways"]): bool,
            vol.Optional("default_avoid_tolls", default=o["default_avoid_tolls"]): bool,
            vol.Optional("default_avoid_unpaved", default=o["default_avoid_unpaved"]): bool,
            vol.Optional("default_avoid_ferries", default=o["default_avoid_ferries"]): bool,
            vol.Optional("moto_speed_kmh", default=o["moto_speed_kmh"]): NumberSelector(
                NumberSelectorConfig(min=25, max=100, step=5, mode=NumberSelectorMode.BOX, unit_of_measurement="km/h")),
            vol.Optional(CONF_PREFIX, default=o[CONF_PREFIX]): TextSelector(),
            vol.Optional(CONF_TOMTOM, default=o[CONF_TOMTOM]): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        })
        return self.async_show_form(step_id="init", data_schema=schema)
