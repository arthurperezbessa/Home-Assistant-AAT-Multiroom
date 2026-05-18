"""Config flow for the AAT Multiroom integration."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .const import (
    CONF_CLEAN_ZONES_ON_POWEROFF,
    CONF_DISABLE_MUTE,
    CONF_GROUPS,
    CONF_HOST,
    CONF_INPUT_NAMES,
    CONF_MODEL,
    CONF_NAME,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_ZONE_NAMES,
    DEFAULT_CLEAN_ZONES_ON_POWEROFF,
    DEFAULT_DISABLE_MUTE,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    get_model_info,
)
from .protocol import create_protocol

_LOGGER = logging.getLogger(__name__)


async def _probe_device(host: str, port: int) -> tuple[str, int]:
    """Probe the device: return (model_raw, zone_count) from GETALL."""
    protocol = await create_protocol(host, port)
    try:
        response = await protocol.send_command("GETALL", timeout=3.0, retries=2)
    finally:
        protocol.close()

    if response is None:
        raise RuntimeError("No response from device")

    cmd, params = response
    if cmd != "GETALL" or len(params) < 5:
        raise RuntimeError(f"Unexpected response: {cmd} {params}")

    model_raw = params[0]
    zone_data = params[5:]
    zone_count = len(zone_data) // 7
    if zone_count == 0:
        raise RuntimeError("Device reported zero zones")
    return model_raw, zone_count


# =============================================================================
# Config flow (initial setup)
# =============================================================================


class AATConfigFlow(ConfigFlow, domain=DOMAIN):
    """Initial setup wizard."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            name = user_input[CONF_NAME].strip() or DEFAULT_NAME

            await self.async_set_unique_id(f"{host}:{port}")
            self._abort_if_unique_id_configured()

            try:
                model_raw, zone_count = await asyncio.wait_for(
                    _probe_device(host, port), timeout=6.0
                )
            except asyncio.TimeoutError:
                errors["base"] = "cannot_connect"
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning("Probe failed for %s:%s — %s", host, port, exc)
                errors["base"] = "cannot_connect"
            else:
                model_info = get_model_info(model_raw)
                if model_info["zones"] != zone_count:
                    model_info = dict(model_info)
                    model_info["zones"] = zone_count

                return self.async_create_entry(
                    title=f"{name} ({model_raw})",
                    data={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_NAME: name,
                        CONF_MODEL: model_raw,
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
                    },
                    options={
                        CONF_ZONE_NAMES: {
                            str(i): f"Zona {i}" for i in range(1, zone_count + 1)
                        },
                        CONF_INPUT_NAMES: {
                            str(i + 1): n for i, n in enumerate(model_info["default_inputs"])
                        },
                        CONF_GROUPS: {},
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
                        CONF_DISABLE_MUTE: DEFAULT_DISABLE_MUTE,
                        CONF_CLEAN_ZONES_ON_POWEROFF: DEFAULT_CLEAN_ZONES_ON_POWEROFF,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
                vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "AATOptionsFlow":
        return AATOptionsFlow(config_entry)


# =============================================================================
# Options flow — fixed for HA 2024.11+
# =============================================================================


class AATOptionsFlow(OptionsFlow):
    """Options: rename zones, rename inputs, define groups, polling interval, behaviour.

    IMPORTANT — do NOT assign ``self.config_entry`` in __init__.
    Starting in Home Assistant 2024.11, ``config_entry`` is provided as a
    property by the framework and assigning it triggers a deprecation that,
    in several HA builds, surfaces in the frontend as
    ``500 Internal Server Error — Server got itself in trouble``.
    We keep our own private reference under ``_cfg`` instead.
    """

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._cfg = config_entry
        self._zone_names: dict[str, str] | None = None
        self._input_names: dict[str, str] | None = None
        self._groups: dict[str, list[int]] | None = None
        self._scan_interval: int | None = None
        self._disable_mute: bool | None = None
        self._clean_zones_on_poweroff: bool | None = None

    # ------------------------------------------------------------------ loading

    def _ensure_loaded(self) -> None:
        """Load current options into instance state. Idempotent."""
        if self._zone_names is not None:
            return

        opts = dict(self._cfg.options or {})

        self._zone_names = {
            str(k): str(v) for k, v in opts.get(CONF_ZONE_NAMES, {}).items()
        }
        self._input_names = {
            str(k): str(v) for k, v in opts.get(CONF_INPUT_NAMES, {}).items()
        }

        raw_groups = opts.get(CONF_GROUPS, {}) or {}
        groups: dict[str, list[int]] = {}
        for name, zones in raw_groups.items():
            try:
                groups[str(name)] = sorted({int(z) for z in zones})
            except (TypeError, ValueError):
                _LOGGER.warning("Skipping malformed group %r=%r", name, zones)
        self._groups = groups

        try:
            self._scan_interval = int(
                opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            )
        except (TypeError, ValueError):
            self._scan_interval = DEFAULT_SCAN_INTERVAL

        self._disable_mute = bool(opts.get(CONF_DISABLE_MUTE, DEFAULT_DISABLE_MUTE))
        self._clean_zones_on_poweroff = bool(
            opts.get(CONF_CLEAN_ZONES_ON_POWEROFF, DEFAULT_CLEAN_ZONES_ON_POWEROFF)
        )

        # Defensive defaults
        data = dict(self._cfg.data or {})
        model = data.get(CONF_MODEL, "")
        info = get_model_info(model)
        if not self._zone_names:
            self._zone_names = {
                str(i): f"Zona {i}" for i in range(1, info["zones"] + 1)
            }
        if not self._input_names:
            self._input_names = {
                str(i + 1): n for i, n in enumerate(info["default_inputs"])
            }

    # ------------------------------------------------------------------ steps

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        try:
            self._ensure_loaded()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Failed to load options for entry %s", self._cfg.entry_id)
            return self.async_abort(reason="cannot_load_options")

        lang = (self.hass.config.language or "en").lower()
        if lang.startswith("pt"):
            menu_options = {
                "zones": "Renomear zonas",
                "inputs": "Renomear entradas",
                "groups": "Definir grupos de volume",
                "polling": "Intervalo de atualização",
                "behavior": "Comportamento das entidades",
                "save": "Salvar e recarregar",
            }
        else:
            menu_options = {
                "zones": "Rename zones",
                "inputs": "Rename inputs",
                "groups": "Define volume groups",
                "polling": "Polling interval",
                "behavior": "Entity behaviour",
                "save": "Save and reload",
            }

        return self.async_show_menu(
            step_id="init",
            menu_options=menu_options,
        )

    async def async_step_zones(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        self._ensure_loaded()
        assert self._zone_names is not None

        if user_input is not None:
            self._zone_names = {
                str(k): str(v)
                for k, v in user_input.items()
                if v is not None and str(v) != ""
            }
            return await self.async_step_init()

        if not self._zone_names:
            return await self.async_step_init()

        schema_dict: dict[Any, Any] = {}
        for zone_key in sorted(self._zone_names.keys(), key=lambda k: int(k)):
            schema_dict[
                vol.Required(zone_key, default=self._zone_names[zone_key])
            ] = str
        return self.async_show_form(step_id="zones", data_schema=vol.Schema(schema_dict))

    async def async_step_inputs(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        self._ensure_loaded()
        assert self._input_names is not None

        if user_input is not None:
            self._input_names = {
                str(k): str(v)
                for k, v in user_input.items()
                if v is not None and str(v) != ""
            }
            return await self.async_step_init()

        if not self._input_names:
            return await self.async_step_init()

        schema_dict: dict[Any, Any] = {}
        for inp_key in sorted(self._input_names.keys(), key=lambda k: int(k)):
            schema_dict[
                vol.Required(inp_key, default=self._input_names[inp_key])
            ] = str
        return self.async_show_form(step_id="inputs", data_schema=vol.Schema(schema_dict))

    async def async_step_groups(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        self._ensure_loaded()
        assert self._groups is not None

        if user_input is not None:
            raw = (user_input.get("grupos") or "").strip()
            new_groups: dict[str, list[int]] = {}
            for line in raw.splitlines():
                line = line.strip()
                if not line or "=" not in line:
                    continue
                name, zones_str = line.split("=", 1)
                name = name.strip()
                try:
                    zone_list = sorted(
                        {int(z.strip()) for z in zones_str.split(",") if z.strip()}
                    )
                except ValueError:
                    continue
                if name and zone_list:
                    new_groups[name] = zone_list
            self._groups = new_groups
            return await self.async_step_init()

        default_text = "\n".join(
            f"{name}={','.join(str(z) for z in zones)}"
            for name, zones in self._groups.items()
        )

        lang = (self.hass.config.language or "en").lower()
        if lang.startswith("pt"):
            description = (
                "Defina grupos de volume proporcional. Uma linha por grupo, no formato "
                "**nome=zona1,zona2,zona3**. Exemplo:\n\n"
                "```\nInterna=1,2,3\nExterna=4,5,6\n```\n\n"
                "Ao mudar o volume de um grupo, todas as zonas membras sobem ou descem "
                "pelo mesmo delta, mantendo as diferenças relativas entre elas."
            )
        else:
            description = (
                "Define proportional volume groups. One line per group, format "
                "**name=zone1,zone2,zone3**. Example:\n\n"
                "```\nIndoor=1,2,3\nOutdoor=4,5,6\n```\n\n"
                "When you change a group's volume, every member zone shifts by the same "
                "delta, keeping relative differences intact."
            )

        schema = vol.Schema(
            {
                vol.Optional("grupos", default=default_text): TextSelector(
                    TextSelectorConfig(multiline=True)
                )
            }
        )
        return self.async_show_form(
            step_id="groups",
            data_schema=schema,
            description_placeholders={"info": description},
        )

    async def async_step_polling(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        self._ensure_loaded()

        if user_input is not None:
            # NumberSelector returns floats — coerce to int defensively
            try:
                self._scan_interval = int(
                    float(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
                )
            except (TypeError, ValueError):
                self._scan_interval = DEFAULT_SCAN_INTERVAL
            return await self.async_step_init()

        # Use an explicit NumberSelector. The plain ``vol.All(int, vol.Range(...))``
        # used to be rendered as a slider by HA's frontend but ignored the
        # ``default=`` value, leaving the thumb at the minimum — this fixes that.
        current = self._scan_interval if self._scan_interval else DEFAULT_SCAN_INTERVAL
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=current,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=2,
                        max=120,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.SLIDER,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="polling", data_schema=schema)

    async def async_step_behavior(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Entity behaviour options."""
        self._ensure_loaded()

        if user_input is not None:
            self._disable_mute = bool(user_input.get(CONF_DISABLE_MUTE, False))
            self._clean_zones_on_poweroff = bool(
                user_input.get(CONF_CLEAN_ZONES_ON_POWEROFF, False)
            )
            return await self.async_step_init()

        lang = (self.hass.config.language or "en").lower()
        if lang.startswith("pt"):
            description = (
                "**Desabilitar mudo nas entidades**: remove o botão de mudo das zonas e "
                "grupos. Útil se você prefere usar só o liga/desliga (stand-by) das zonas.\n\n"
                "**Limpar zonas ao desligar o aparelho**: ao desligar o aparelho via HA, "
                "coloca todas as zonas em stand-by antes do PWROFF. Sem isso, o "
                "amplificador AAT lembra quais zonas estavam tocando e as restaura no "
                "próximo ligamento — então ligar uma única zona depois também religaria "
                "todas as outras. _Funciona apenas quando o desligamento passa pelo HA._"
            )
        else:
            description = (
                "**Disable mute on entities**: removes the mute button from zones and "
                "groups. Useful if you'd rather use just the zone on/off (standby).\n\n"
                "**Clear zones when powering off**: when you turn the device off via HA, "
                "every zone is sent to standby before PWROFF. Without this, the AAT amp "
                "remembers which zones were playing and restores them on the next "
                "power-on — so turning a single zone on later would also wake the rest. "
                "_Only effective when the power-off goes through HA._"
            )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_DISABLE_MUTE,
                    default=bool(self._disable_mute),
                ): bool,
                vol.Optional(
                    CONF_CLEAN_ZONES_ON_POWEROFF,
                    default=bool(self._clean_zones_on_poweroff),
                ): bool,
            }
        )
        return self.async_show_form(
            step_id="behavior",
            data_schema=schema,
            description_placeholders={"info": description},
        )

    async def async_step_save(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        self._ensure_loaded()
        return self.async_create_entry(
            title="",
            data={
                CONF_ZONE_NAMES: self._zone_names or {},
                CONF_INPUT_NAMES: self._input_names or {},
                CONF_GROUPS: self._groups or {},
                CONF_SCAN_INTERVAL: self._scan_interval or DEFAULT_SCAN_INTERVAL,
                CONF_DISABLE_MUTE: bool(self._disable_mute),
                CONF_CLEAN_ZONES_ON_POWEROFF: bool(self._clean_zones_on_poweroff),
            },
        )
