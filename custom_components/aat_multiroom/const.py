"""Constants for the AAT Multiroom integration."""
from __future__ import annotations

DOMAIN = "aat_multiroom"

# Configuration keys
CONF_HOST = "host"
CONF_PORT = "port"
CONF_NAME = "name"
CONF_MODEL = "model"
CONF_ZONES = "zones"
CONF_ZONE_NAMES = "zone_names"
CONF_INPUT_NAMES = "input_names"
CONF_INPUT_COUNT = "input_count"
CONF_GROUPS = "groups"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_DISABLE_MUTE = "disable_mute"
CONF_CLEAN_ZONES_ON_POWEROFF = "clean_zones_on_poweroff"

# Defaults
DEFAULT_PORT = 5000
DEFAULT_NAME = "AAT Multiroom"
DEFAULT_SCAN_INTERVAL = 10  # seconds
DEFAULT_DISABLE_MUTE = False
# Default ON: when the device is powered off via HA, put every zone into
# standby first. This fixes the AAT firmware quirk where the amp remembers
# which zones were active and restores them on the next PWRON — meaning
# turning a single zone on later via HA would also light up everything
# that was playing before the shutdown.
DEFAULT_CLEAN_ZONES_ON_POWEROFF = True

# Protocol
PROTOCOL_TIMEOUT = 2.0  # seconds to wait for response
PROTOCOL_RETRIES = 2

# Volume mapping
# The PMR API uses 0..87 (0 = mute / -infinity, 87 = max / unity gain)
API_VOLUME_MAX = 87
API_VOLUME_MIN = 0

# AAT model database
# zones: number of stereo output zones
# inputs: number of selectable inputs (1..N)
# default_input_names: friendly source names for each input
#
# For PMR-14/15/16 G4 with HDMI ARC, inputs 5-6 are digital SPDIF/TOSLINK
# and 7-8 are HDMI ARC (as a per-AAT convention; can be re-mapped by user).
MODELS: dict[str, dict] = {
    "PMA1":   {"zones": 4, "inputs": 4, "preamp_only": True,  "default_inputs": ["Entrada 1", "Entrada 2", "Entrada 3", "Entrada 4"]},
    "PMA2":   {"zones": 6, "inputs": 4, "preamp_only": True,  "default_inputs": ["Entrada 1", "Entrada 2", "Entrada 3", "Entrada 4"]},
    "PMRH2":  {"zones": 2, "inputs": 6, "default_inputs": ["Entrada 1", "Entrada 2", "Entrada 3", "Entrada 4", "Entrada 5", "Entrada 6"]},
    "PMRH4":  {"zones": 4, "inputs": 6, "default_inputs": ["Entrada 1", "Entrada 2", "Entrada 3", "Entrada 4", "Entrada 5", "Entrada 6"]},
    "PMRH6":  {"zones": 6, "inputs": 6, "default_inputs": ["Entrada 1", "Entrada 2", "Entrada 3", "Entrada 4", "Entrada 5", "Entrada 6"]},
    "PMR4":   {"zones": 4, "inputs": 4, "default_inputs": ["Entrada 1", "Entrada 2", "Entrada 3", "Entrada 4"]},
    "PMR5":   {"zones": 6, "inputs": 4, "default_inputs": ["Entrada 1", "Entrada 2", "Entrada 3", "Entrada 4"]},
    "PMR6":   {"zones": 4, "inputs": 6, "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Digital 1", "Digital 2"]},
    "PMR7":   {"zones": 6, "inputs": 6, "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Digital 1", "Digital 2"]},
    "PMR8":   {"zones": 2, "inputs": 5, "default_inputs": ["Entrada 1", "Entrada 2", "Entrada 3", "Entrada 4", "Entrada 5"]},
    "PMR9":   {"zones": 4, "inputs": 6, "has_streamer": True,  "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Digital 1", "Streamer"]},
    "PMR10":  {"zones": 6, "inputs": 6, "has_streamer": True,  "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Digital 1", "Streamer"]},
    "PMR11":  {"zones": 4, "inputs": 6, "has_streamer": True,  "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Streamer 1", "Streamer 2"]},
    "PMR12":  {"zones": 6, "inputs": 6, "has_streamer": True,  "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Streamer 1", "Streamer 2"]},
    "PMR13":  {"zones": 2, "inputs": 5, "has_streamer": True,  "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Streamer"]},
    # PMR-14/15/16 G4 (HDMI ARC)
    "PMR14":  {"zones": 4, "inputs": 8, "has_hdmi": True, "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Digital 1", "Digital 2", "HDMI ARC 1", "HDMI ARC 2"]},
    "PMR15":  {"zones": 6, "inputs": 8, "has_hdmi": True, "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Digital 1", "Digital 2", "HDMI ARC 1", "HDMI ARC 2"]},
    "PMR16":  {"zones": 2, "inputs": 7, "has_hdmi": True, "default_inputs": ["Analógica 1", "Analógica 2", "Analógica 3", "Analógica 4", "Digital 1", "Digital 2", "HDMI ARC"]},
}

# Fallback when model is unknown: assume the maximum
DEFAULT_MODEL_INFO = {
    "zones": 6,
    "inputs": 8,
    "default_inputs": [f"Entrada {i}" for i in range(1, 9)],
}


def normalize_model(raw: str | None) -> str | None:
    """Normalize a model string from the device (e.g. 'PMR-15', 'PMR15 G4', 'pmr15') to lookup key."""
    if not raw:
        return None
    return (
        raw.upper()
        .replace("-", "")
        .replace(" ", "")
        .replace("G2", "")
        .replace("G3", "")
        .replace("G4", "")
    )


def get_model_info(model: str | None) -> dict:
    """Return model info dict for a model string, or DEFAULT_MODEL_INFO if unknown."""
    key = normalize_model(model)
    if key and key in MODELS:
        return MODELS[key]
    return DEFAULT_MODEL_INFO
