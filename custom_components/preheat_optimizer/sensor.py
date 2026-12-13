"""Preheat lead-time sensor (FR-14) with auto-calibration
(FR-18).

Reads the room and exterior temperatures from the configured
entities and recomputes the lead time and heater start time
whenever either changes. Every minute it records one history
sample (time, room, exterior, heater duty) and once per day it
refits the capacity and loss from that history (guarded), the
learned model replacing the configured one for the sensor and
the switch.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.sensor import (
    SensorEntity,
    SensorStateClass,
)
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
from .core import RoomModel, lead_time_s, learn_model

HISTORY_MAX_SAMPLES = 7 * 1440
CALIBRATION_HOUR = 23
LEARNED_MODEL_KEY = "learned_model"


def _next_target(now: datetime, hour: int, minute: int) -> datetime:
    """Next occurrence of hour:minute at or after now."""
    target = now.replace(hour=hour, minute=minute,
                         second=0, microsecond=0)
    if target < now:
        target += timedelta(days=1)
    return target


class PreheatLeadTimeSensor(SensorEntity):
    """Lead time in minutes until comfort, recomputed on changes,
    auto-calibrated daily from the recorded history (FR-18)."""

    _attr_name = "Preheat lead time"
    _attr_native_unit_of_measurement = "min"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: ConfigEntry) -> None:
        """Store the model parameters from the entry."""
        data = entry.options or entry.data
        self._model = RoomModel(
            c_j_per_k=float(data[CONF_CAPACITY_J_PER_K]),
            g_w_per_k=float(data[CONF_LOSS_W_PER_K]),
            power_w=float(data[CONF_POWER_W]),
        )
        self._comfort_c = float(data[CONF_COMFORT_C])
        self._temp_entity = data[CONF_TEMP_SENSOR]
        self._ext_entity = data[CONF_EXT_SENSOR]
        self._heater_entity = data[CONF_HEATER_ENTITY]
        self._target_hour = int(data[CONF_TARGET_HOUR])
        self._target_minute = int(data.get(CONF_TARGET_MINUTE, 15))
        self._margin_s = 60.0 * int(data.get(CONF_MARGIN_MIN, 10))
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_lead_time"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Preheat Optimizer",
        )
        self._lead_s: float | None = None
        self._samples: list[tuple[float, float, float, float]] = []
        self._last_calib_date: date | None = None

    async def async_added_to_hass(self) -> None:
        """Subscribe to the temperature entities and the clock."""
        self.async_on_remove(
            async_track_state_change_event(
                self.hass,
                [self._temp_entity, self._ext_entity],
                self._on_state_change,
            )
        )
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._on_minute, timedelta(minutes=1)
            )
        )
        self.update_lead()

    @callback
    def _on_state_change(self, event: Event) -> None:
        """Recompute on any tracked change."""
        self.update_lead()
        self.async_write_ha_state()

    @callback
    def _on_minute(self, now: datetime) -> None:
        """Record one history sample; recalibrate once per day
        (FR-18)."""
        self._record_sample(now)
        if (now.hour == CALIBRATION_HOUR
                and self._last_calib_date != now.date()):
            self._recalibrate(now)
        self.update_lead()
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

    def _record_sample(self, now: datetime) -> None:
        """One sample per minute: time, room, exterior, duty."""
        temp = self._state_c(self._temp_entity)
        ext = self._state_c(self._ext_entity)
        heater = self.hass.states.get(self._heater_entity)
        if temp is None or ext is None or heater is None:
            return
        duty = 1.0 if heater.state == "on" else 0.0
        self._samples.append((now.timestamp(), temp, ext, duty))
        if len(self._samples) > HISTORY_MAX_SAMPLES:
            del self._samples[:len(self._samples)
                              - HISTORY_MAX_SAMPLES]

    def _recalibrate(self, now: datetime) -> None:
        """Refit C and G from the history, guarded (FR-18): a
        failed fit keeps the previous model and each parameter
        moves at most by a factor 2 per day. The learned model
        lands in hass.data for the switch."""
        self._last_calib_date = now.date()
        self._model = learn_model(
            self._samples, self._model.power_w, self._model
        )
        store = self.hass.data.setdefault(DOMAIN, {}).setdefault(
            self._entry_id, {}
        )
        store[LEARNED_MODEL_KEY] = self._model

    def update_lead(self) -> None:
        """Recompute the lead time from current temperatures."""
        temp = self._state_c(self._temp_entity)
        ext = self._state_c(self._ext_entity)
        if temp is None or ext is None:
            self._lead_s = None
            return
        self._lead_s = lead_time_s(
            self._model, temp, self._comfort_c, ext
        )

    @property
    def native_value(self) -> float | None:
        """Lead time in minutes, None when unreachable or missing."""
        if self._lead_s is None:
            return None
        return round(self._lead_s / 60.0, 1)

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """Start and target datetimes for the next preheat."""
        attrs: dict[str, str | None] = {
            "start_at": None, "target_at": None
        }
        if self._lead_s is None:
            return attrs
        now = datetime.now()
        target = _next_target(
            now, self._target_hour, self._target_minute
        )
        start = target - timedelta(
            seconds=self._lead_s + self._margin_s
        )
        attrs["start_at"] = start.isoformat(timespec="minutes")
        attrs["target_at"] = target.isoformat(timespec="minutes")
        return attrs


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create the lead-time sensor for this entry."""
    async_add_entities([PreheatLeadTimeSensor(entry)])
