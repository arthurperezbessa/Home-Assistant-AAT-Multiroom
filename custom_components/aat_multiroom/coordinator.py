"""Data update coordinator for AAT Multiroom amplifiers."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    API_VOLUME_MAX,
    DEFAULT_CLEAN_ZONES_ON_POWEROFF,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    get_model_info,
)
from .protocol import AATProtocol, create_protocol

_LOGGER = logging.getLogger(__name__)


@dataclass
class ZoneState:
    """Snapshot of one zone's controls."""

    zone: int
    input: int = 1
    volume: int = 0          # 0..87 (API scale)
    mute: bool = False
    standby: bool = True     # True = zone in standby (off)
    bass: int = 7            # 0..14
    treble: int = 7          # 0..14
    balance: int = 10        # 0..20
    preamp: int = 0          # 0..7
    volume_limit: int = API_VOLUME_MAX  # 44..87


@dataclass
class DeviceState:
    """Top-level device state."""

    model: str = ""
    firmware: str = ""
    power: bool = False           # True = device is on, False = global standby
    tcp_port: int = 0
    tcp_timeout: int = 0
    zones: dict[int, ZoneState] = field(default_factory=dict)


class AATCoordinator(DataUpdateCoordinator[DeviceState]):
    """Coordinator that polls GETALL and keeps DeviceState fresh.

    All setter methods follow an OPTIMISTIC pattern:
      1. Mutate local state immediately
      2. Notify listeners so the UI updates instantly
      3. Fire-and-await the actual UDP command
      4. ``_cmd`` schedules a debounced GETALL refresh that reconciles
         the state with whatever the amplifier actually applied
         (handles VOLLIMIT clamping, rejected commands, drift, etc.)
    """

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        port: int,
        scan_interval: int = DEFAULT_SCAN_INTERVAL,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {host}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.host = host
        self.port = port
        self._protocol: AATProtocol | None = None
        self._connect_lock = asyncio.Lock()
        self.state = DeviceState()
        self.model_info: dict[str, Any] = get_model_info(None)
        # Cache last GETALL params count to be able to infer zones for unknown models
        self._zone_count: int = self.model_info["zones"]
        # Behaviour flags — set externally (from __init__.py based on options)
        self.clean_zones_on_poweroff: bool = DEFAULT_CLEAN_ZONES_ON_POWEROFF

    # ------------------------------------------------------------------ connection

    async def _ensure_connected(self) -> AATProtocol:
        async with self._connect_lock:
            if self._protocol is None or not self._protocol.is_connected:
                _LOGGER.debug("Opening UDP endpoint to %s:%s", self.host, self.port)
                self._protocol = await create_protocol(
                    self.host,
                    self.port,
                    on_unsolicited=self._on_unsolicited,
                )
            return self._protocol

    async def async_shutdown_protocol(self) -> None:
        if self._protocol is not None:
            self._protocol.close()
            self._protocol = None

    def _on_unsolicited(self, command: str, params: list[str]) -> None:
        """Handle 'n' notifications from the amplifier."""
        _LOGGER.debug("Unsolicited %s %s — scheduling refresh", command, params)
        self.hass.async_create_task(self.async_request_refresh())

    # ------------------------------------------------------------------ polling

    async def _async_update_data(self) -> DeviceState:
        protocol = await self._ensure_connected()
        try:
            response = await protocol.send_command("GETALL")
        except asyncio.TimeoutError as exc:
            raise UpdateFailed(f"Timeout talking to {self.host}") from exc
        except ConnectionError as exc:
            await self.async_shutdown_protocol()
            raise UpdateFailed(str(exc)) from exc

        if response is None:
            raise UpdateFailed("Empty response from GETALL")

        cmd, params = response
        if cmd != "GETALL":
            raise UpdateFailed(f"Unexpected response to GETALL: {cmd}")

        try:
            new_state = self._parse_getall(params)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.exception("Failed to parse GETALL response: %s", params)
            raise UpdateFailed(f"Parse error: {exc}") from exc

        self.state = new_state
        return new_state

    def _parse_getall(self, params: list[str]) -> DeviceState:
        """Parse the GETALL parameter list into a DeviceState.

        Layout (per API rev 12):
          0: model
          1: firmware version
          2: power (ON/OFF)
          3: tcp_port
          4: tcp_timeout
          5..: repeated per zone (7 fields each):
              input, volume, mute (ON/OFF), bass, treble, balance, preamp
        """
        if len(params) < 5:
            raise ValueError(f"GETALL too short: {params}")

        model_raw = params[0]
        firmware = params[1]
        power = params[2].upper() == "ON"

        try:
            tcp_port = int(params[3])
        except (ValueError, IndexError):
            tcp_port = 0
        try:
            tcp_timeout = int(params[4])
        except (ValueError, IndexError):
            tcp_timeout = 0

        zone_data = params[5:]
        zone_count = len(zone_data) // 7
        if zone_count == 0:
            raise ValueError("No zones reported by GETALL")

        if zone_count != self._zone_count or model_raw != self.state.model:
            info = get_model_info(model_raw)
            if info["zones"] != zone_count:
                info = dict(info)
                info["zones"] = zone_count
            self.model_info = info
            self._zone_count = zone_count

        zones: dict[int, ZoneState] = {}
        for i in range(zone_count):
            base = i * 7
            try:
                inp = int(zone_data[base])
                vol = int(zone_data[base + 1])
                mute = zone_data[base + 2].upper() == "ON"
                bass = int(zone_data[base + 3])
                treble = int(zone_data[base + 4])
                balance = int(zone_data[base + 5])
                preamp = int(zone_data[base + 6])
            except (ValueError, IndexError) as exc:
                _LOGGER.warning("Could not parse zone %d: %s", i + 1, exc)
                continue
            prev = self.state.zones.get(i + 1)
            zones[i + 1] = ZoneState(
                zone=i + 1,
                input=inp,
                volume=vol,
                mute=mute,
                standby=prev.standby if prev else not power,
                bass=bass,
                treble=treble,
                balance=balance,
                preamp=preamp,
                volume_limit=prev.volume_limit if prev else API_VOLUME_MAX,
            )

        return DeviceState(
            model=model_raw,
            firmware=firmware,
            power=power,
            tcp_port=tcp_port,
            tcp_timeout=tcp_timeout,
            zones=zones,
        )

    async def async_refresh_standby_states(self) -> None:
        """Poll ZSTDBYGET for each zone; GETALL doesn't include standby."""
        protocol = await self._ensure_connected()
        for zone_num in range(1, self._zone_count + 1):
            try:
                resp = await protocol.send_command("ZSTDBYGET", zone_num)
            except (asyncio.TimeoutError, ConnectionError) as exc:
                _LOGGER.debug("ZSTDBYGET zone %d failed: %s", zone_num, exc)
                continue
            if resp is None:
                continue
            _, params = resp
            if len(params) >= 2 and zone_num in self.state.zones:
                self.state.zones[zone_num].standby = params[1].upper() == "ON"

    # ------------------------------------------------------------------ commands

    async def _cmd(
        self,
        command: str,
        *params: Any,
        expect_response: bool = True,
    ) -> tuple[str, list[str]] | None:
        """Send a command and schedule a reconciling refresh."""
        protocol = await self._ensure_connected()
        try:
            result = await protocol.send_command(
                command, *params, expect_response=expect_response
            )
        except asyncio.TimeoutError:
            _LOGGER.warning("Timeout sending %s %s", command, params)
            self.hass.async_create_task(self.async_request_refresh())
            return None
        except ConnectionError as exc:
            _LOGGER.warning("Connection error sending %s: %s", command, exc)
            await self.async_shutdown_protocol()
            self.hass.async_create_task(self.async_request_refresh())
            return None
        self.hass.async_create_task(self.async_request_refresh())
        return result

    # --- master power ---

    async def async_power_on(self) -> None:
        self.state.power = True
        self.async_update_listeners()
        await self._cmd("PWRON")

    async def async_power_off(self) -> None:
        """Power the device off.

        If ``clean_zones_on_poweroff`` is True (default), all zones are sent
        to standby BEFORE the global PWROFF. This works around the AAT
        firmware behaviour where the amp remembers each zone's active state
        across PWROFF/PWRON cycles: without the cleanup, turning a single
        zone on after a power cycle also restores whatever zones were
        playing before the shutdown.
        """
        # Optimistic state update
        self.state.power = False
        if self.clean_zones_on_poweroff:
            for zs in self.state.zones.values():
                zs.standby = True
        self.async_update_listeners()

        if self.clean_zones_on_poweroff:
            # Send ZSTDBYALL first so the amp's per-zone memory is cleared
            # while it's still in a state that accepts the command. Then
            # PWROFF takes the whole device down.
            await self._cmd("ZSTDBYALL")
        await self._cmd("PWROFF")

    # --- zone standby ---

    async def async_zone_on(self, zone: int) -> None:
        if zone in self.state.zones:
            self.state.zones[zone].standby = False
            self.async_update_listeners()
        await self._cmd("ZSTDBYOFF", zone)  # OFF standby = zone ON

    async def async_zone_off(self, zone: int) -> None:
        if zone in self.state.zones:
            self.state.zones[zone].standby = True
            self.async_update_listeners()
        await self._cmd("ZSTDBYON", zone)  # ON standby = zone OFF

    async def async_zones_on(self, zones: list[int]) -> None:
        """Batch zone-on with a single optimistic notify and parallel UDP sends."""
        for zone in zones:
            if zone in self.state.zones:
                self.state.zones[zone].standby = False
        self.async_update_listeners()
        await asyncio.gather(
            *(self._cmd("ZSTDBYOFF", zone) for zone in zones),
            return_exceptions=True,
        )

    async def async_zones_off(self, zones: list[int]) -> None:
        for zone in zones:
            if zone in self.state.zones:
                self.state.zones[zone].standby = True
        self.async_update_listeners()
        await asyncio.gather(
            *(self._cmd("ZSTDBYON", zone) for zone in zones),
            return_exceptions=True,
        )

    async def async_all_zones_on(self) -> None:
        for zs in self.state.zones.values():
            zs.standby = False
        self.async_update_listeners()
        await self._cmd("ZTONALL")

    async def async_all_zones_off(self) -> None:
        for zs in self.state.zones.values():
            zs.standby = True
        self.async_update_listeners()
        await self._cmd("ZSTDBYALL")

    # --- volume / mute ---

    async def async_set_volume(self, zone: int, api_volume: int) -> None:
        api_volume = max(0, min(API_VOLUME_MAX, int(api_volume)))
        if zone in self.state.zones:
            self.state.zones[zone].volume = api_volume
            self.async_update_listeners()
        await self._cmd("VOLSET", zone, api_volume)

    async def async_set_volumes(self, targets: dict[int, int]) -> None:
        clamped = {
            zone: max(0, min(API_VOLUME_MAX, int(vol)))
            for zone, vol in targets.items()
        }
        for zone, vol in clamped.items():
            if zone in self.state.zones:
                self.state.zones[zone].volume = vol
        self.async_update_listeners()
        await asyncio.gather(
            *(self._cmd("VOLSET", zone, vol) for zone, vol in clamped.items()),
            return_exceptions=True,
        )

    async def async_volume_up(self, zone: int) -> None:
        if zone in self.state.zones:
            self.state.zones[zone].volume = min(
                API_VOLUME_MAX, self.state.zones[zone].volume + 1
            )
            self.async_update_listeners()
        await self._cmd("VOL+", zone)

    async def async_volume_down(self, zone: int) -> None:
        if zone in self.state.zones:
            self.state.zones[zone].volume = max(0, self.state.zones[zone].volume - 1)
            self.async_update_listeners()
        await self._cmd("VOL-", zone)

    async def async_set_mute(self, zone: int, mute: bool) -> None:
        if zone in self.state.zones:
            self.state.zones[zone].mute = mute
            self.async_update_listeners()
        cmd = "MUTEON" if mute else "MUTEOFF"
        await self._cmd(cmd, zone)

    async def async_set_mutes(self, targets: dict[int, bool]) -> None:
        for zone, mute in targets.items():
            if zone in self.state.zones:
                self.state.zones[zone].mute = mute
        self.async_update_listeners()
        await asyncio.gather(
            *(
                self._cmd("MUTEON" if mute else "MUTEOFF", zone)
                for zone, mute in targets.items()
            ),
            return_exceptions=True,
        )

    async def async_mute_all(self) -> None:
        for zs in self.state.zones.values():
            zs.mute = True
        self.async_update_listeners()
        await self._cmd("MUTEALL")

    async def async_unmute_all(self) -> None:
        for zs in self.state.zones.values():
            zs.mute = False
        self.async_update_listeners()
        await self._cmd("UNMUTEALL")

    # --- input select ---

    async def async_set_input(self, zone: int, input_num: int) -> None:
        if zone in self.state.zones:
            self.state.zones[zone].input = input_num
            self.async_update_listeners()
        await self._cmd("INPSET", zone, input_num)

    async def async_set_inputs(self, targets: dict[int, int]) -> None:
        for zone, inp in targets.items():
            if zone in self.state.zones:
                self.state.zones[zone].input = inp
        self.async_update_listeners()
        await asyncio.gather(
            *(self._cmd("INPSET", zone, inp) for zone, inp in targets.items()),
            return_exceptions=True,
        )
