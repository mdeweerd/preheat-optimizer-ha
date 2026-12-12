"""Constants for the preheat_optimizer integration (FR-14)."""

from __future__ import annotations

DOMAIN = "preheat_optimizer"

CONF_HEATER_ENTITY = "heater_entity"
CONF_TEMP_SENSOR = "temperature_sensor"
CONF_EXT_SENSOR = "exterior_sensor"
CONF_TARGET_HOUR = "target_hour"
CONF_TARGET_MINUTE = "target_minute"
CONF_COMFORT_C = "comfort_c"
CONF_POWER_W = "power_w"
CONF_CAPACITY_J_PER_K = "capacity_j_per_k"
CONF_LOSS_W_PER_K = "loss_w_per_k"
CONF_MARGIN_MIN = "margin_min"

DEFAULT_COMFORT_C = 20.0
DEFAULT_TARGET_HOUR = 9
DEFAULT_TARGET_MINUTE = 15
DEFAULT_POWER_W = 1375.0
DEFAULT_CAPACITY_J_PER_K = 600_000.0
DEFAULT_LOSS_W_PER_K = 15.0
DEFAULT_MARGIN_MIN = 10
