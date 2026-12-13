"""Preheat control switch (FR-16): command the heater entity on
during the computed preheat window, off outside it, following the
auto-calibrated model when one exists (FR-18)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)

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
    DOMAIN,
)
from .core import RoomModel, preheat_window, should_heat
from .sensor import LEARNED_MODEL_KEY, _next_target


class PreheatControlSwitch(SwitchEntity):
    """Turn the heater on for the window that reaches comfort at
    the target hour, recomputed on temperature changes and every
    minute, on the learned model when the sensor has calibrated
    one (FR-18)."""

    _attr_name = "Preheat control"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry) -> None:
        """Store the model parameters and entities from the entry."""
        data = entry.options or entry.data
        self._model = RoomModel(
            c_j_per_k=float(data[CONF_CAPACITY_J_PER_K]),
            g_w_per_k=float(data[CONF_LOSS_W_PER_K]),
            power_w=float(data[CONF_POWER_W]),
        )
        self._comfort_c = float(data[CONF_COMFORT_C])
        self._heater_entity = data[CONF_HEATER_ENTITY]
        self._temp_entity = data[CONF_TEMP_SENSOR]
        self._ext_entity = data[CONF_EXT_SENSOR]
        self._target_hour = int(data[CONF_TARGET_HOUR])
        self._target_minute = int(data.get(CONF_TARGET_MINUTE, 15))
        self._margin_s = 60.0 * int(data.get(CONF_MARGIN_MIN, 10))
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_control"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Preheat Optimizer",
        )
        self._attr_is_on = False

    async def async_added_to_hass(self) -> None:
        """Track temperatures and time."""
        self.async_on_remove(
            async_track_state_change_event(
                self.hass,
                [self._temp_entity, self._ext_entity],
                self._on_change,
            )
        )
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._on_tick, timedelta(minutes=1)
            )
        )
        self._apply()

    @callback
    def _on_change(self, event: Event) -> None:
        """Recompute on any tracked temperature change."""
        self._apply()
        self.async_write_ha_state()

    @callback
    def _on_tick(self, now: datetime) -> None:
        """Recompute on the minute tick."""
        self._apply()
        self.async_write_ha_state()

    def _state_c(self, entity_id: str) -> float | None:
        """Numeric temperature of an entity, None when unavailable."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        try:
            return float(state.state)
        except ValueError:
            return None

    def _learned_model(self) -> RoomModel | None:
        """The auto-calibrated model when one exists (FR-18)."""
        store = self.hass.data.get(DOMAIN, {}).get(self._entry_id)
        if not store:
            return None
        return store.get(LEARNED_MODEL_KEY)

    def _apply(self) -> None:
        """Command the heater to follow the preheat window."""
        temp = self._state_c(self._temp_entity)
        ext = self._state_c(self._ext_entity)
        now = datetime.now()
        if temp is None or ext is None:
            self._attr_is_on = False
            return
        model = self._learned_model() or self._model
        target = _next_target(
            now, self._target_hour, self._target_minute
        )
        window = preheat_window(
            model, target, self._comfort_c, temp, ext,
            self._margin_s,
        )
        active = should_heat(window, now)
        self._attr_is_on = active
        heater = self.hass.states.get(self._heater_entity)
        heater_on = heater is not None and heater.state == "on"
        if active and not heater_on:
            self.hass.async_create_task(self._async_call("turn_on"))
        elif heater_on and not active:
            self.hass.async_create_task(self._async_call("turn_off"))

    async def _async_call(self, service: str) -> None:
        """Forward a homeassistant turn_on/turn_off to the heater."""
        await self.hass.services.async_call(
            "homeassistant",
            service,
            {"entity_id": self._heater_entity},
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Manual override: turn the heater on immediately."""
        await self._async_call("turn_on")
        self._attr_is_on = True

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Manual override: turn the heater off immediately."""
        await self._async_call("turn_off")
        self._attr_is_on = False


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create the preheat control switch for this entry."""
    async_add_entities([PreheatControlSwitch(entry)])
