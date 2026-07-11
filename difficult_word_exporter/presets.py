from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .analysis import FilterSettings, Threshold
from .models import (
    RATING_AGAIN,
    RATING_EASY,
    RATING_GOOD,
    RATING_HARD,
    ResultEntry,
    STATUS_IMPROVING,
    STATUS_RECOVERED,
    STATUS_STABLE,
    STATUS_STILL_DIFFICULT,
)


PRESET_NEEDS_PRACTICE = "needs_practice"
PRESET_RECENT_AGAIN = "recent_again"
PRESET_REPEATEDLY_DIFFICULT = "repeatedly_difficult"
PRESET_RECOVERED = "recovered"
PRESET_STABLE_AFTER_STRUGGLE = "stable_after_struggle"
PRESET_FORGOTTEN_AGAIN = "forgotten_again"
PRESET_CUSTOM = "custom"


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    window_key: str
    filters: FilterSettings
    qualifier: Callable[[ResultEntry], bool]
    sort_key: Callable[[ResultEntry], tuple]


def _negative_timestamp(value: int | None) -> int:
    return -(value or 0)


def _needs_practice(entry: ResultEntry) -> bool:
    m = entry.metrics
    return (
        m.window_total >= 2
        and (m.window_again >= 1 or m.difficulty_count >= 3)
        and m.status in {STATUS_STILL_DIFFICULT, STATUS_IMPROVING}
    )


def _recent_again(entry: ResultEntry) -> bool:
    return entry.metrics.window_again >= 1


def _repeatedly_difficult(entry: ResultEntry) -> bool:
    m = entry.metrics
    return m.window_total >= 5 and (m.window_again >= 2 or m.difficulty_count >= 5)


def _recovered(entry: ResultEntry) -> bool:
    m = entry.metrics
    return (
        m.window_again >= 1
        and m.difficulty_count >= 2
        and m.status in {STATUS_RECOVERED, STATUS_STABLE}
    )


def _stable_after_struggle(entry: ResultEntry) -> bool:
    m = entry.metrics
    return m.window_again >= 2 and m.difficulty_count >= 4 and m.status == STATUS_STABLE


def _forgotten_again(entry: ResultEntry) -> bool:
    m = entry.metrics
    latest_inside_window = (
        m.latest_difficulty_timestamp is not None
        and entry.metrics.latest_rating in {RATING_AGAIN, RATING_HARD}
    )
    return (
        latest_inside_window
        and m.previous_success_streak >= 3
        and m.previous_success_days >= 2
        and m.last_difficulty_timestamp is not None
    )


def _sort_needs_practice(entry: ResultEntry) -> tuple:
    m = entry.metrics
    status_rank = 0 if m.status == STATUS_STILL_DIFFICULT else 1
    return (status_rank, -m.window_again, -m.window_hard, _negative_timestamp(m.last_difficulty_timestamp))


def _sort_recent_again(entry: ResultEntry) -> tuple:
    m = entry.metrics
    return (_negative_timestamp(m.latest_again_timestamp), -m.window_again, -m.window_hard)


def _sort_repeatedly_difficult(entry: ResultEntry) -> tuple:
    m = entry.metrics
    return (-m.window_again, -m.window_hard, -m.difficulty_rate)


def _sort_recovered(entry: ResultEntry) -> tuple:
    m = entry.metrics
    return (-m.window_again, -m.window_hard, -m.current_success_streak)


def _sort_stable(entry: ResultEntry) -> tuple:
    m = entry.metrics
    return (-m.window_again, -m.window_hard, -(m.days_since_difficulty or -1))


def _sort_forgotten_again(entry: ResultEntry) -> tuple:
    m = entry.metrics
    return (
        _negative_timestamp(m.latest_difficulty_timestamp),
        -m.previous_success_streak,
        -m.window_again,
    )


PRESETS: dict[str, Preset] = {
    PRESET_NEEDS_PRACTICE: Preset(
        PRESET_NEEDS_PRACTICE,
        "Needs Practice",
        "last_30",
        FilterSettings(
            min_total=Threshold(True, 2),
            statuses=frozenset({STATUS_STILL_DIFFICULT, STATUS_IMPROVING}),
        ),
        _needs_practice,
        _sort_needs_practice,
    ),
    PRESET_RECENT_AGAIN: Preset(
        PRESET_RECENT_AGAIN,
        "Recent Again",
        "last_30",
        FilterSettings(min_again=Threshold(True, 1)),
        _recent_again,
        _sort_recent_again,
    ),
    PRESET_REPEATEDLY_DIFFICULT: Preset(
        PRESET_REPEATEDLY_DIFFICULT,
        "Repeatedly Difficult",
        "last_90",
        FilterSettings(min_total=Threshold(True, 5)),
        _repeatedly_difficult,
        _sort_repeatedly_difficult,
    ),
    PRESET_RECOVERED: Preset(
        PRESET_RECOVERED,
        "Recovered",
        "last_180",
        FilterSettings(statuses=frozenset({STATUS_RECOVERED, STATUS_STABLE})),
        _recovered,
        _sort_recovered,
    ),
    PRESET_STABLE_AFTER_STRUGGLE: Preset(
        PRESET_STABLE_AFTER_STRUGGLE,
        "Stable After Struggle",
        "all_time",
        FilterSettings(statuses=frozenset({STATUS_STABLE})),
        _stable_after_struggle,
        _sort_stable,
    ),
    PRESET_FORGOTTEN_AGAIN: Preset(
        PRESET_FORGOTTEN_AGAIN,
        "Forgotten Again",
        "last_30",
        FilterSettings(
            latest_ratings=frozenset({RATING_AGAIN, RATING_HARD}),
            min_previous_streak=Threshold(True, 3),
            min_previous_success_days=Threshold(True, 2),
        ),
        _forgotten_again,
        _sort_forgotten_again,
    ),
}

PRESET_LABELS = {preset.label: key for key, preset in PRESETS.items()}
PRESET_ORDER = [
    PRESET_NEEDS_PRACTICE,
    PRESET_RECENT_AGAIN,
    PRESET_REPEATEDLY_DIFFICULT,
    PRESET_RECOVERED,
    PRESET_STABLE_AFTER_STRUGGLE,
    PRESET_FORGOTTEN_AGAIN,
    PRESET_CUSTOM,
]


def label_for_key(key: str) -> str:
    if key == PRESET_CUSTOM:
        return "Custom"
    return PRESETS[key].label


def key_for_label(label: str) -> str:
    if label == "Custom":
        return PRESET_CUSTOM
    return PRESET_LABELS[label]


def apply_preset(results: list[ResultEntry], preset_key: str) -> list[ResultEntry]:
    if preset_key == PRESET_CUSTOM:
        return results
    preset = PRESETS[preset_key]
    qualified = [entry for entry in results if preset.qualifier(entry)]
    qualified.sort(key=preset.sort_key)
    return qualified


def preset_filters(preset_key: str) -> FilterSettings:
    if preset_key == PRESET_CUSTOM:
        return FilterSettings()
    return PRESETS[preset_key].filters


def preset_window_key(preset_key: str) -> str:
    if preset_key == PRESET_CUSTOM:
        return "last_30"
    return PRESETS[preset_key].window_key

