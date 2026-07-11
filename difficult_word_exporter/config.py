from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any


ADDON_NAME = "Difficult Word Exporter"
PACKAGE_NAME = "difficult_word_exporter"
VERSION = "0.1.0"

DEFAULT_CONFIG: dict[str, Any] = {
    "version": VERSION,
    "ui_layout_version": 2,
    "responsive_ui_applied": False,
    "last_selected_deck": "Current Deck",
    "include_subdecks": True,
    "aggregation_mode": "note",
    "card_template_selections": {},
    "field_mappings": {},
    "last_selected_preset": "needs_practice",
    "difficulty_window": "last_30",
    "custom_start_date": "",
    "custom_end_date": "",
    "review_types": {
        "0": True,
        "1": True,
        "2": True,
        "3": True,
    },
    "advanced_filters": {},
    "result_limit": 500,
    "chatgpt_export_detail": "standard",
    "chatgpt_include_source_ids": False,
    "custom_presets": {},
    "table_column_visibility": {},
    "table_column_widths": {},
    "table_header_state": "",
    "advanced_filters_expanded": False,
    "window_geometry": "",
    "splitter_state": "",
    "last_export_directory": "",
    "profile_exclusions": {},
}


def merged_config(config: dict[str, Any] | None) -> dict[str, Any]:
    merged = deepcopy(DEFAULT_CONFIG)
    if isinstance(config, dict):
        _deep_update(merged, config)
        if (
            not bool(config.get("responsive_ui_applied", False))
            or _layout_version(config) < DEFAULT_CONFIG["ui_layout_version"]
        ):
            _reset_layout_config(merged)
    return merged


def _deep_update(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_update(target[key], value)
        else:
            target[key] = value


def _reset_layout_config(config: dict[str, Any]) -> None:
    config["ui_layout_version"] = DEFAULT_CONFIG["ui_layout_version"]
    config["responsive_ui_applied"] = True
    config["table_column_visibility"] = {}
    config["table_column_widths"] = {}
    config["table_header_state"] = ""
    config["advanced_filters_expanded"] = False
    config["window_geometry"] = ""
    config["splitter_state"] = ""


def _layout_version(config: dict[str, Any]) -> int:
    try:
        return int(config.get("ui_layout_version", 0) or 0)
    except (TypeError, ValueError):
        return 0


def profile_name(mw) -> str:
    pm = getattr(mw, "pm", None)
    name = getattr(pm, "name", None)
    if callable(name):
        try:
            return str(name())
        except Exception:
            pass
    if name:
        return str(name)
    return "default"


def profile_exclusions(config: dict[str, Any], profile: str) -> dict[str, dict[str, Any]]:
    exclusions = config.setdefault("profile_exclusions", {})
    profile_data = exclusions.setdefault(profile, {})
    profile_data.setdefault("notes", {})
    profile_data.setdefault("cards", {})
    return profile_data


def is_excluded(config: dict[str, Any], profile: str, mode: str, entry_id: int) -> bool:
    bucket = "notes" if mode == "note" else "cards"
    return str(entry_id) in profile_exclusions(config, profile).get(bucket, {})


def add_exclusion(
    config: dict[str, Any],
    profile: str,
    mode: str,
    entry_id: int,
    word: str,
) -> None:
    bucket = "notes" if mode == "note" else "cards"
    data = profile_exclusions(config, profile)
    data[bucket][str(entry_id)] = {
        "word": word,
        "excluded_at": datetime.now().isoformat(timespec="seconds"),
    }


def remove_exclusion(config: dict[str, Any], profile: str, mode: str, entry_id: int) -> None:
    bucket = "notes" if mode == "note" else "cards"
    profile_exclusions(config, profile).get(bucket, {}).pop(str(entry_id), None)


def clear_exclusions(config: dict[str, Any], profile: str, mode: str | None = None) -> None:
    data = profile_exclusions(config, profile)
    if mode is None:
        data["notes"] = {}
        data["cards"] = {}
    else:
        bucket = "notes" if mode == "note" else "cards"
        data[bucket] = {}
