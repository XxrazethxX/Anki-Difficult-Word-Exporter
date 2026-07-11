from __future__ import annotations

from copy import deepcopy
from typing import Any


CUSTOM_PREFIX = "custom:"


def custom_preset_key(label: str, existing: dict[str, Any]) -> str:
    base = "".join(ch if ch.isalnum() else "_" for ch in label.strip().casefold())
    base = "_".join(part for part in base.split("_") if part) or "preset"
    key = CUSTOM_PREFIX + base
    index = 2
    while key in existing:
        key = f"{CUSTOM_PREFIX}{base}_{index}"
        index += 1
    return key


def is_custom_preset_key(key: str | None) -> bool:
    return isinstance(key, str) and key.startswith(CUSTOM_PREFIX)


def custom_presets(config: dict[str, Any]) -> dict[str, Any]:
    presets = config.setdefault("custom_presets", {})
    return presets if isinstance(presets, dict) else {}


def save_custom_preset(
    config: dict[str, Any],
    label: str,
    settings: dict[str, Any],
    key: str | None = None,
) -> str:
    presets = custom_presets(config)
    if key is None:
        key = custom_preset_key(label, presets)
    presets[key] = {
        "label": label.strip() or "Custom Preset",
        "settings": deepcopy(settings),
    }
    config["custom_presets"] = presets
    return key


def delete_custom_preset(config: dict[str, Any], key: str) -> bool:
    presets = custom_presets(config)
    existed = key in presets
    presets.pop(key, None)
    config["custom_presets"] = presets
    return existed


def label_for_custom_preset(config: dict[str, Any], key: str) -> str:
    preset = custom_presets(config).get(key, {})
    return str(preset.get("label") or "Custom Preset")


def settings_for_custom_preset(config: dict[str, Any], key: str) -> dict[str, Any]:
    preset = custom_presets(config).get(key, {})
    settings = preset.get("settings", {})
    return deepcopy(settings) if isinstance(settings, dict) else {}
