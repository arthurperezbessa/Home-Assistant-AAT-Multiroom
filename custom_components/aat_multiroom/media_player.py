"""Media player platform for AAT Multiroom — one entity per zone plus optional group entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_platform
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    API_VOLUME_MAX,
    CONF_DISABLE_MUTE,
    CONF_GROUPS,
    CONF_INPUT_NAMES,
    CONF_NAME,
    CONF_ZONE_NAMES,
    DEFAULT_DISABLE_MUTE,
    DEFAULT_NAME,
    DOMAIN,
)
from .coordinator import AATCoordinator

_LOGGER = logging.getLogger(__name__)

SERVICE_MUTE_TOGGLE = "mute_toggle"

# Features common to all zone/group entities
_BASE_FEATURES = (
    MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.SELECT_SOURCE
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up zone and group media players from a config entry."""
    coordinator: AATCoordinator = hass.data[DOMAIN][entry.entry_id]

    device_name: str = entry.data.get(CONF_NAME, DEFAULT_NAME)
    zone_names: dict[str, str] = entry.options.get(CONF_ZONE_NAMES, {})
    input_names: dict[str, str] = entry.options.get(CONF_INPUT_NAMES, {})
    groups_cfg: dict[str, list[int]] = entry.options.get(CONF_GROUPS, {})
    disable_mute: bool = bool(
        entry.options.get(CONF_DISABLE_MUTE, DEFAULT_DISABLE_MUTE)
    )

    zone_count = len(coordinator.state.zones) or coordinator.model_info["zones"]

    # Build input list: ordered by input number
    input_list: list[tuple[int, str]] = []
    model_default = coordinator.model_info["default_inputs"]
    for idx in range(1, len(model_default) + 1):
        key = str(idx)
        if key in input_names:
            input_list.append((idx, input_names[key]))
        else:
            input_list.append((idx, model_default[idx - 1]))

    entities: list[MediaPlayerEntity] = []

    for zone in range(1, zone_count + 1):
        zone_friendly = zone_names.get(str(zone), f"Zona {zone}")
        entities.append(
            AATZoneMediaPlayer(
                coordinator=coordinator,
                entry_id=entry.entry_id,
                device_name=device_name,
                zone=zone,
                zone_name=zone_friendly,
                input_list=input_list,
                disable_mute=disable_mute,
            )
        )

    for group_name, zone_list in groups_cfg.items():
        valid_zones = [z for z in zone_list if 1 <= z <= zone_count]
        if not valid_zones:
            continue
        entities.append(
            AATGroupMediaPlayer(
                coordinator=coordinator,
                entry_id=entry.entry_id,
                device_name=device_name,
                group_name=group_name,
                zones=valid_zones,
                input_list=input_list,
                disable_mute=disable_mute,
            )
        )

    async_add_entities(entities)

    # Register the per-entity service.
    # Re-registering for each config entry is a no-op after the first call.
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_MUTE_TOGGLE,
        {},  # no payload — target is the only input
        "async_mute_toggle",
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _api_to_ha_volume(api_vol: float) -> float:
    """Convert API 0..87 to HA 0.0..1.0."""
    return max(0.0, min(1.0, api_vol / API_VOLUME_MAX))


def _ha_to_api_volume(ha_vol: float) -> int:
    """Convert HA 0.0..1.0 to API 0..87."""
    return max(0, min(API_VOLUME_MAX, round(ha_vol * API_VOLUME_MAX)))


# ---------------------------------------------------------------------------
# Zone entity
# ---------------------------------------------------------------------------


class AATZoneMediaPlayer(CoordinatorEntity[AATCoordinator], MediaPlayerEntity):
    """Represents a single output zone."""

    _attr_has_entity_name = True
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER

    def __init__(
        self,
        coordinator: AATCoordinator,
        entry_id: str,
        device_name: str,
        zone: int,
        zone_name: str,
        input_list: list[tuple[int, str]],
        disable_mute: bool = False,
    ) -> None:
        super().__init__(coordinator)
        self._zone = zone
        self._input_list = input_list
        self._disable_mute = disable_mute
        self._attr_name = zone_name
        self._attr_unique_id = f"{entry_id}_zone_{zone}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=device_name,
            manufacturer="AAT",
            model=coordinator.state.model or "PMR Multiroom",
            sw_version=coordinator.state.firmware or None,
        )
        self._attr_source_list = [name for _, name in input_list]

        features = _BASE_FEATURES
        if not disable_mute:
            features |= MediaPlayerEntityFeature.VOLUME_MUTE
        self._attr_supported_features = features

    # ----- state -----

    @property
    def _zone_state(self):
        return self.coordinator.state.zones.get(self._zone)

    @property
    def available(self) -> bool:
        return super().available and self._zone_state is not None

    @property
    def state(self) -> MediaPlayerState | None:
        zs = self._zone_state
        if zs is None:
            return None
        if zs.standby or not self.coordinator.state.power:
            return MediaPlayerState.OFF
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        zs = self._zone_state
        if zs is None:
            return None
        return _api_to_ha_volume(zs.volume)

    @property
    def is_volume_muted(self) -> bool | None:
        if self._disable_mute:
            return None
        zs = self._zone_state
        if zs is None:
            return None
        return zs.mute

    @property
    def source(self) -> str | None:
        zs = self._zone_state
        if zs is None:
            return None
        for num, name in self._input_list:
            if num == zs.input:
                return name
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        zs = self._zone_state
        if zs is None:
            return {}
        return {
            "zone": self._zone,
            "api_volume": zs.volume,
            "input_number": zs.input,
            "bass": zs.bass,
            "treble": zs.treble,
            "balance": zs.balance,
            "preamp_gain": zs.preamp,
        }

    # ----- commands -----

    async def async_turn_on(self) -> None:
        if not self.coordinator.state.power:
            await self.coordinator.async_power_on()
        await self.coordinator.async_zone_on(self._zone)

    async def async_turn_off(self) -> None:
        await self.coordinator.async_zone_off(self._zone)

    async def async_set_volume_level(self, volume: float) -> None:
        await self.coordinator.async_set_volume(self._zone, _ha_to_api_volume(volume))

    async def async_volume_up(self) -> None:
        await self.coordinator.async_volume_up(self._zone)

    async def async_volume_down(self) -> None:
        await self.coordinator.async_volume_down(self._zone)

    async def async_mute_volume(self, mute: bool) -> None:
        if self._disable_mute:
            _LOGGER.debug(
                "mute_volume ignored on zone %d (disable_mute is on)", self._zone
            )
            return
        await self.coordinator.async_set_mute(self._zone, mute)

    async def async_mute_toggle(self) -> None:
        """Flip mute (custom service: aat_multiroom.mute_toggle)."""
        if self._disable_mute:
            _LOGGER.debug(
                "mute_toggle ignored on zone %d (disable_mute is on)", self._zone
            )
            return
        zs = self._zone_state
        if zs is None:
            return
        await self.coordinator.async_set_mute(self._zone, not zs.mute)

    async def async_select_source(self, source: str) -> None:
        for num, name in self._input_list:
            if name == source:
                await self.coordinator.async_set_input(self._zone, num)
                return
        _LOGGER.warning("Unknown source %r for zone %d", source, self._zone)


# ---------------------------------------------------------------------------
# Group entity
# ---------------------------------------------------------------------------


class AATGroupMediaPlayer(CoordinatorEntity[AATCoordinator], MediaPlayerEntity):
    """Virtual media player that controls a group of zones with proportional volume."""

    _attr_has_entity_name = True
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_icon = "mdi:speaker-multiple"

    def __init__(
        self,
        coordinator: AATCoordinator,
        entry_id: str,
        device_name: str,
        group_name: str,
        zones: list[int],
        input_list: list[tuple[int, str]],
        disable_mute: bool = False,
    ) -> None:
        super().__init__(coordinator)
        self._zones = zones
        self._input_list = input_list
        self._disable_mute = disable_mute
        self._attr_name = f"Grupo {group_name}"
        slug = group_name.lower().replace(" ", "_")
        self._attr_unique_id = f"{entry_id}_group_{slug}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=device_name,
            manufacturer="AAT",
            model=coordinator.state.model or "PMR Multiroom",
            sw_version=coordinator.state.firmware or None,
        )
        self._attr_source_list = [name for _, name in input_list]

        features = _BASE_FEATURES
        if not disable_mute:
            features |= MediaPlayerEntityFeature.VOLUME_MUTE
        self._attr_supported_features = features

    # ----- helpers -----

    def _member_states(self) -> list:
        return [
            self.coordinator.state.zones[z]
            for z in self._zones
            if z in self.coordinator.state.zones
        ]

    # ----- state -----

    @property
    def available(self) -> bool:
        return super().available and bool(self._member_states())

    @property
    def state(self) -> MediaPlayerState | None:
        members = self._member_states()
        if not members:
            return None
        if not self.coordinator.state.power:
            return MediaPlayerState.OFF
        if any(not m.standby for m in members):
            return MediaPlayerState.ON
        return MediaPlayerState.OFF

    @property
    def volume_level(self) -> float | None:
        members = self._member_states()
        if not members:
            return None
        avg = sum(m.volume for m in members) / len(members)
        return _api_to_ha_volume(avg)

    @property
    def is_volume_muted(self) -> bool | None:
        if self._disable_mute:
            return None
        members = self._member_states()
        if not members:
            return None
        return all(m.mute for m in members)

    @property
    def source(self) -> str | None:
        members = self._member_states()
        if not members:
            return None
        inputs = {m.input for m in members}
        if len(inputs) != 1:
            return None
        chosen = next(iter(inputs))
        for num, name in self._input_list:
            if num == chosen:
                return name
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        members = self._member_states()
        return {
            "member_zones": self._zones,
            "member_volumes": {m.zone: m.volume for m in members},
            "member_inputs": {m.zone: m.input for m in members},
        }

    # ----- commands -----

    async def async_turn_on(self) -> None:
        if not self.coordinator.state.power:
            await self.coordinator.async_power_on()
        await self.coordinator.async_zones_on(self._zones)

    async def async_turn_off(self) -> None:
        await self.coordinator.async_zones_off(self._zones)

    async def async_set_volume_level(self, volume: float) -> None:
        members = self._member_states()
        if not members:
            return
        new_target_api = _ha_to_api_volume(volume)
        current_avg = sum(m.volume for m in members) / len(members)
        delta = new_target_api - current_avg

        if current_avg == 0 and delta > 0:
            targets = {m.zone: new_target_api for m in members}
        else:
            targets = {
                m.zone: max(0, min(API_VOLUME_MAX, round(m.volume + delta)))
                for m in members
            }
        await self.coordinator.async_set_volumes(targets)

    async def async_volume_up(self) -> None:
        targets = {m.zone: m.volume + 1 for m in self._member_states()}
        await self.coordinator.async_set_volumes(targets)

    async def async_volume_down(self) -> None:
        targets = {m.zone: m.volume - 1 for m in self._member_states()}
        await self.coordinator.async_set_volumes(targets)

    async def async_mute_volume(self, mute: bool) -> None:
        if self._disable_mute:
            _LOGGER.debug(
                "mute_volume ignored on group %s (disable_mute is on)",
                self._attr_name,
            )
            return
        targets = {z: mute for z in self._zones}
        await self.coordinator.async_set_mutes(targets)

    async def async_mute_toggle(self) -> None:
        """Flip group mute (custom service: aat_multiroom.mute_toggle)."""
        if self._disable_mute:
            _LOGGER.debug(
                "mute_toggle ignored on group %s (disable_mute is on)",
                self._attr_name,
            )
            return
        members = self._member_states()
        if not members:
            return
        all_muted = all(m.mute for m in members)
        new_state = not all_muted
        targets = {z: new_state for z in self._zones}
        await self.coordinator.async_set_mutes(targets)

    async def async_select_source(self, source: str) -> None:
        for num, name in self._input_list:
            if name == source:
                targets = {z: num for z in self._zones}
                await self.coordinator.async_set_inputs(targets)
                return
        _LOGGER.warning("Unknown source %r for group %s", source, self._attr_name)
