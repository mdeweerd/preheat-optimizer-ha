"""The preheat_optimizer integration: compute the radiator lead
time that reaches comfort exactly at the target hour (FR-14),
command the heater during the preheat window (FR-16) and learn
the room parameters from the recorded history (FR-18)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Set up preheat_optimizer from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Unload preheat_optimizer from a config entry."""
    return await hass.config_entries.async_unload_platforms(
        hass, entry, PLATFORMS
    )
