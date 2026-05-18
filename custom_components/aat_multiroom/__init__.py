"""The AAT Multiroom integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import (
    CONF_CLEAN_ZONES_ON_POWEROFF,
    CONF_HOST,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    DEFAULT_CLEAN_ZONES_ON_POWEROFF,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import AATCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up AAT Multiroom from a config entry."""
    host = entry.data[CONF_HOST]
    port = entry.data.get(CONF_PORT, DEFAULT_PORT)
    scan_interval = entry.options.get(
        CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )

    coordinator = AATCoordinator(hass, host, port, scan_interval=scan_interval)
    # Apply behaviour flags from options
    coordinator.clean_zones_on_poweroff = bool(
        entry.options.get(CONF_CLEAN_ZONES_ON_POWEROFF, DEFAULT_CLEAN_ZONES_ON_POWEROFF)
    )

    # First refresh: also fetch zone standby states (not included in GETALL)
    await coordinator.async_config_entry_first_refresh()
    await coordinator.async_refresh_standby_states()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: AATCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_shutdown_protocol()
    return unload_ok


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options change (zone names, groups, etc.)."""
    await hass.config_entries.async_reload(entry.entry_id)
