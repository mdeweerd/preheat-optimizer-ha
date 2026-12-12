"""Config flow for preheat_optimizer (FR-14)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import callback

from .const import (
    CONF_CAPACITY_J_PER_K,
    CONF_COMFORT_C,
    CONF_EXT_SENSOR,
    CONF_HEATER_ENTITY,
    CONF_LOSS_W_PER_K,
    CONF_MARGIN_MIN,
    CONF_POWER_W,
    CONF_TARGET_HOUR,
    CONF_TARGET_MINUTE,
    CONF_TEMP_SENSOR,
    DEFAULT_CAPACITY_J_PER_K,
    DEFAULT_COMFORT_C,
    DEFAULT_LOSS_W_PER_K,
    DEFAULT_MARGIN_MIN,
    DEFAULT_POWER_W,
    DEFAULT_TARGET_HOUR,
    DEFAULT_TARGET_MINUTE,
    DOMAIN,
)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HEATER_ENTITY): str,
        vol.Required(CONF_TEMP_SENSOR): str,
        vol.Required(CONF_EXT_SENSOR): str,
        vol.Required(CONF_TARGET_HOUR, default=DEFAULT_TARGET_HOUR): int,
        vol.Optional(
            CONF_TARGET_MINUTE, default=DEFAULT_TARGET_MINUTE
        ): int,
        vol.Optional(CONF_COMFORT_C, default=DEFAULT_COMFORT_C): float,
        vol.Optional(CONF_POWER_W, default=DEFAULT_POWER_W): float,
        vol.Optional(
            CONF_CAPACITY_J_PER_K, default=DEFAULT_CAPACITY_J_PER_K
        ): float,
        vol.Optional(CONF_LOSS_W_PER_K, default=DEFAULT_LOSS_W_PER_K): float,
        vol.Optional(CONF_MARGIN_MIN, default=DEFAULT_MARGIN_MIN): int,
    }
)


class PreheatOptimizerConfigFlow(
    config_entries.ConfigFlow, domain=DOMAIN
):
    """Handle the preheat_optimizer config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> PreheatOptimizerOptionsFlow:
        """Return the options flow for this entry."""
        return PreheatOptimizerOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the single user configuration step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            return self.async_create_entry(
                title="Preheat Optimizer", data=user_input
            )
        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_SCHEMA,
            errors=errors,
        )


class PreheatOptimizerOptionsFlow(config_entries.OptionsFlow):
    """Options flow: same fields, stored as options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        entry = self.config_entry
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_TARGET_HOUR,
                    default=entry.data.get(CONF_TARGET_HOUR, DEFAULT_TARGET_HOUR),
                ): int,
                vol.Optional(
                    CONF_TARGET_MINUTE,
                    default=entry.data.get(
                        CONF_TARGET_MINUTE, DEFAULT_TARGET_MINUTE
                    ),
                ): int,
                vol.Optional(
                    CONF_COMFORT_C,
                    default=entry.data.get(
                        CONF_COMFORT_C, DEFAULT_COMFORT_C
                    ),
                ): float,
                vol.Optional(
                    CONF_POWER_W,
                    default=entry.data.get(CONF_POWER_W, DEFAULT_POWER_W),
                ): float,
                vol.Optional(
                    CONF_CAPACITY_J_PER_K,
                    default=entry.data.get(
                        CONF_CAPACITY_J_PER_K, DEFAULT_CAPACITY_J_PER_K
                    ),
                ): float,
                vol.Optional(
                    CONF_LOSS_W_PER_K,
                    default=entry.data.get(
                        CONF_LOSS_W_PER_K, DEFAULT_LOSS_W_PER_K
                    ),
                ): float,
                vol.Optional(
                    CONF_MARGIN_MIN,
                    default=entry.data.get(
                        CONF_MARGIN_MIN, DEFAULT_MARGIN_MIN
                    ),
                ): int,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
