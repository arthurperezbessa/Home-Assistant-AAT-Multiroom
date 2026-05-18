"""Master power switch for the AAT Multiroom amplifier."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_NAME, DEFAULT_NAME, DOMAIN
from .coordinator import AATCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: AATCoordinator = hass.data[DOMAIN][entry.entry_id]
    device_name = entry.data.get(CONF_NAME, DEFAULT_NAME)
    async_add_entities([AATPowerSwitch(coordinator, entry.entry_id, device_name)])


class AATPowerSwitch(CoordinatorEntity[AATCoordinator], SwitchEntity):
    """Switch that maps to the global PWRON/PWROFF command (standby/wake)."""

    _attr_has_entity_name = True
    _attr_name = "Aparelho"
    _attr_icon = "mdi:audio-video"

    def __init__(self, coordinator: AATCoordinator, entry_id: str, device_name: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_master_power"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=device_name,
            manufacturer="AAT",
            model=coordinator.state.model or "PMR Multiroom",
            sw_version=coordinator.state.firmware or None,
        )

    @property
    def is_on(self) -> bool:
        return self.coordinator.state.power

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_power_on()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_power_off()
        self.async_write_ha_state()
