from __future__ import annotations

from .analysis import FilterSettings, Threshold
from .models import RATING_LABELS, ResultEntry
from .presets import (
    PRESET_CUSTOM,
    PRESET_FORGOTTEN_AGAIN,
    PRESET_NEEDS_PRACTICE,
    PRESET_RECENT_AGAIN,
    PRESET_RECOVERED,
    PRESET_REPEATEDLY_DIFFICULT,
    PRESET_STABLE_AFTER_STRUGGLE,
)


def apply_match_reasons(
    entries: list[ResultEntry],
    preset_key: str,
    filters: FilterSettings,
    window_label: str,
    preset_label: str | None = None,
) -> None:
    for entry in entries:
        short, detailed = match_reason(
            entry,
            preset_key=preset_key,
            filters=filters,
            window_label=window_label,
            preset_label=preset_label,
        )
        entry.short_match_reason = short
        entry.detailed_match_reason = detailed


def match_reason(
    entry: ResultEntry,
    *,
    preset_key: str,
    filters: FilterSettings,
    window_label: str,
    preset_label: str | None = None,
) -> tuple[str, str]:
    metrics = entry.metrics
    latest = RATING_LABELS.get(metrics.latest_rating, "none")
    stats = (
        f"{metrics.window_again} Again, {metrics.window_hard} Hard, "
        f"{metrics.window_good} Good, {metrics.window_easy} Easy in {window_label}"
    )
    suffix = (
        f"Status: {metrics.status}. Latest rating: {latest}. "
        f"Weakest direction: {entry.weakest_direction or 'not available'}."
    )

    if preset_key == PRESET_NEEDS_PRACTICE:
        short = f"{metrics.difficulty_count} difficult ratings; {metrics.status}"
        detailed = (
            f"Matched Needs Practice because it has {stats}, "
            f"{metrics.window_total} window reviews, and current status {metrics.status}. {suffix}"
        )
    elif preset_key == PRESET_RECENT_AGAIN:
        short = f"{metrics.window_again} Again in {window_label}"
        detailed = f"Matched Recent Again because it has {metrics.window_again} Again rating(s) in {window_label}. {suffix}"
    elif preset_key == PRESET_REPEATEDLY_DIFFICULT:
        short = f"{metrics.difficulty_count} difficult ratings over {metrics.window_total} reviews"
        detailed = (
            f"Matched Repeatedly Difficult because it has {stats}; "
            f"difficulty rate is {metrics.difficulty_rate:.0%}. {suffix}"
        )
    elif preset_key == PRESET_RECOVERED:
        short = f"Recovered after {metrics.difficulty_count} difficult ratings"
        detailed = (
            f"Matched Recovered because it previously had {stats} and now has "
            f"a {metrics.current_success_streak} Good/Easy streak across "
            f"{metrics.recovery_days} recovery day(s). {suffix}"
        )
    elif preset_key == PRESET_STABLE_AFTER_STRUGGLE:
        short = f"Stable after {metrics.difficulty_count} difficult ratings"
        detailed = (
            f"Matched Stable After Struggle because it had {stats} and is now Stable "
            f"with {metrics.days_since_difficulty or 0} day(s) since difficulty. {suffix}"
        )
    elif preset_key == PRESET_FORGOTTEN_AGAIN:
        short = (
            f"Forgotten after {metrics.previous_success_streak} prior Good/Easy ratings"
        )
        detailed = (
            f"Matched Forgotten Again because the latest difficult rating followed "
            f"{metrics.previous_success_streak} successful rating(s) over "
            f"{metrics.previous_success_days} day(s). {suffix}"
        )
    elif preset_key == PRESET_CUSTOM:
        short = _custom_short_reason(filters, window_label)
        detailed = (
            f"Matched Custom filters: {_custom_filter_summary(filters) or 'no advanced filters'}. "
            f"Observed {stats}. {suffix}"
        )
    else:
        label = preset_label or "Saved preset"
        short = f"Matched {label}"
        detailed = (
            f"Matched {label}. Observed {stats}. {_custom_filter_summary(filters)} {suffix}"
        ).strip()

    return short, detailed


def _custom_short_reason(filters: FilterSettings, window_label: str) -> str:
    parts = _enabled_filter_phrases(filters)
    if not parts:
        return f"Matched custom scope in {window_label}"
    return "; ".join(parts[:2])


def _custom_filter_summary(filters: FilterSettings) -> str:
    return "; ".join(_enabled_filter_phrases(filters))


def _enabled_filter_phrases(filters: FilterSettings) -> list[str]:
    phrases: list[str] = []
    for name, label in [
        ("min_again", "minimum Again"),
        ("min_hard", "minimum Hard"),
        ("min_difficulty", "minimum Again + Hard"),
        ("min_good", "minimum Good"),
        ("min_easy", "minimum Easy"),
        ("min_total", "minimum total reviews"),
        ("min_review_days", "minimum review days"),
        ("min_difficulty_rate", "minimum difficulty rate"),
        ("min_current_streak", "minimum Good/Easy streak"),
        ("max_current_streak", "maximum Good/Easy streak"),
        ("min_recovery_days", "minimum recovery days"),
        ("min_days_since_difficulty", "minimum days since difficulty"),
        ("max_days_since_difficulty", "maximum days since difficulty"),
        ("min_previous_streak", "minimum previous Good/Easy streak"),
        ("min_previous_success_days", "minimum previous success days"),
    ]:
        phrase = _threshold_phrase(getattr(filters, name), label)
        if phrase:
            phrases.append(phrase)
    if filters.statuses:
        phrases.append("status in " + ", ".join(sorted(filters.statuses)))
    if filters.latest_ratings:
        ratings = ", ".join(RATING_LABELS.get(rating, str(rating)) for rating in sorted(filters.latest_ratings))
        phrases.append("latest rating in " + ratings)
    if filters.match_any_count_condition:
        phrases.append("count thresholds use OR")
    return phrases


def _threshold_phrase(threshold: Threshold, label: str) -> str:
    if not threshold.enabled:
        return ""
    value = threshold.value
    if isinstance(value, float) and not value.is_integer():
        value_text = f"{value:.2f}"
    else:
        value_text = str(int(value))
    return f"{label} {value_text}"
