from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Iterable
from zoneinfo import ZoneInfo

from .models import (
    AnalysisOutput,
    AnalysisSummary,
    EntryMetrics,
    RATING_AGAIN,
    RATING_EASY,
    RATING_GOOD,
    RATING_HARD,
    RawEntry,
    ResultEntry,
    ReviewEvent,
    TemplateMetrics,
    STATUS_IMPROVING,
    STATUS_NO_DIFFICULTY,
    STATUS_RECOVERED,
    STATUS_STABLE,
    STATUS_STILL_DIFFICULT,
    WindowBounds,
)


SUCCESS_RATINGS = {RATING_GOOD, RATING_EASY}
DIFFICULTY_RATINGS = {RATING_AGAIN, RATING_HARD}


@dataclass(frozen=True)
class Threshold:
    enabled: bool = False
    value: float = 0


@dataclass(frozen=True)
class FilterSettings:
    min_again: Threshold = Threshold()
    min_hard: Threshold = Threshold()
    min_difficulty: Threshold = Threshold()
    min_good: Threshold = Threshold()
    min_easy: Threshold = Threshold()
    min_total: Threshold = Threshold()
    min_review_days: Threshold = Threshold()
    min_difficulty_rate: Threshold = Threshold()
    match_any_count_condition: bool = False
    statuses: frozenset[str] = frozenset()
    latest_ratings: frozenset[int] = frozenset()
    min_current_streak: Threshold = Threshold()
    max_current_streak: Threshold = Threshold()
    min_recovery_days: Threshold = Threshold()
    min_days_since_difficulty: Threshold = Threshold()
    max_days_since_difficulty: Threshold = Threshold()
    min_previous_streak: Threshold = Threshold()
    min_previous_success_days: Threshold = Threshold()


@dataclass(frozen=True)
class AnalysisOptions:
    window: WindowBounds
    review_types: frozenset[int] = frozenset({0, 1, 2, 3})
    filters: FilterSettings = FilterSettings()
    result_limit: int = 500
    today: date | None = None
    timezone_name: str | None = None
    omit_permanently_excluded: bool = True

    @property
    def tzinfo(self):
        if self.timezone_name:
            return ZoneInfo(self.timezone_name)
        return datetime.now().astimezone().tzinfo

    @property
    def today_date(self) -> date:
        return self.today or datetime.now(self.tzinfo).date()


def local_date(timestamp_ms: int, tzinfo=None) -> date:
    return datetime.fromtimestamp(timestamp_ms / 1000, tz=tzinfo).date()


def ms_from_local_datetime(value: datetime, tzinfo=None) -> int:
    if value.tzinfo is None:
        value = value.replace(tzinfo=tzinfo)
    return int(value.timestamp() * 1000)


def bounds_for_last_days(days: int, today: date | None = None, tzinfo=None) -> WindowBounds:
    today = today or datetime.now(tzinfo).date()
    start = datetime.combine(today - timedelta(days=days - 1), time.min, tzinfo=tzinfo)
    end = datetime.combine(today, time.max, tzinfo=tzinfo)
    return WindowBounds(
        start_ms=ms_from_local_datetime(start, tzinfo),
        end_ms=ms_from_local_datetime(end, tzinfo),
        label=f"Last {days} days",
    )


def bounds_for_custom(start_date: date, end_date: date, tzinfo=None) -> WindowBounds:
    start = datetime.combine(start_date, time.min, tzinfo=tzinfo)
    end = datetime.combine(end_date, time.max, tzinfo=tzinfo)
    return WindowBounds(
        start_ms=ms_from_local_datetime(start, tzinfo),
        end_ms=ms_from_local_datetime(end, tzinfo),
        label=f"{start_date.isoformat()} to {end_date.isoformat()}",
    )


def all_time_bounds() -> WindowBounds:
    return WindowBounds(None, None, "All time")


def sort_events(events: Iterable[ReviewEvent]) -> list[ReviewEvent]:
    return sorted(events, key=lambda event: (event.timestamp_ms, event.card_id))


def filter_review_types(
    events: Iterable[ReviewEvent], review_types: frozenset[int]
) -> list[ReviewEvent]:
    return [event for event in events if event.review_type in review_types]


def calculate_metrics(events: Iterable[ReviewEvent], options: AnalysisOptions) -> EntryMetrics:
    tzinfo = options.tzinfo
    selected = sort_events(filter_review_types(events, options.review_types))
    window_events = [event for event in selected if options.window.contains(event.timestamp_ms)]

    window_again = sum(1 for event in window_events if event.rating == RATING_AGAIN)
    window_hard = sum(1 for event in window_events if event.rating == RATING_HARD)
    window_good = sum(1 for event in window_events if event.rating == RATING_GOOD)
    window_easy = sum(1 for event in window_events if event.rating == RATING_EASY)
    window_total = len(window_events)
    window_days = len({local_date(event.timestamp_ms, tzinfo) for event in window_events})
    difficulty_rate = (
        (window_again + window_hard) / window_total if window_total else 0.0
    )

    latest = selected[-1] if selected else None
    latest_rating = latest.rating if latest else None

    current_streak_events: list[ReviewEvent] = []
    for event in reversed(selected):
        if event.rating in SUCCESS_RATINGS:
            current_streak_events.append(event)
        else:
            break
    current_success_streak = len(current_streak_events)
    recovery_days = len(
        {local_date(event.timestamp_ms, tzinfo) for event in current_streak_events}
    )

    difficulty_events = [event for event in selected if event.rating in DIFFICULTY_RATINGS]
    last_difficulty = difficulty_events[-1] if difficulty_events else None
    last_again = next(
        (event for event in reversed(selected) if event.rating == RATING_AGAIN), None
    )
    days_since_difficulty = None
    if last_difficulty:
        days_since_difficulty = (
            options.today_date - local_date(last_difficulty.timestamp_ms, tzinfo)
        ).days

    previous_streak, previous_days = _previous_success_before_latest_difficulty(
        selected, tzinfo
    )

    status = classify_status(
        latest_rating=latest_rating,
        has_difficulty=bool(difficulty_events),
        current_success_streak=current_success_streak,
        recovery_days=recovery_days,
        days_since_difficulty=days_since_difficulty,
    )

    return EntryMetrics(
        window_again=window_again,
        window_hard=window_hard,
        window_good=window_good,
        window_easy=window_easy,
        window_total=window_total,
        window_review_days=window_days,
        lifetime_total=len(selected),
        difficulty_rate=difficulty_rate,
        current_success_streak=current_success_streak,
        recovery_days=recovery_days,
        latest_rating=latest_rating,
        last_difficulty_timestamp=last_difficulty.timestamp_ms
        if last_difficulty
        else None,
        days_since_difficulty=days_since_difficulty,
        previous_success_streak=previous_streak,
        previous_success_days=previous_days,
        status=status,
        latest_again_timestamp=last_again.timestamp_ms if last_again else None,
        latest_difficulty_timestamp=last_difficulty.timestamp_ms
        if last_difficulty
        else None,
    )


def calculate_template_breakdown(
    events: Iterable[ReviewEvent], options: AnalysisOptions
) -> tuple[TemplateMetrics, ...]:
    grouped: dict[str, list[ReviewEvent]] = {}
    for event in events:
        grouped.setdefault(event.template_name, []).append(event)

    breakdown: list[TemplateMetrics] = []
    for template_name in sorted(grouped, key=str.casefold):
        selected = sort_events(filter_review_types(grouped[template_name], options.review_types))
        window_events = [
            event for event in selected if options.window.contains(event.timestamp_ms)
        ]
        latest_again = next(
            (event for event in reversed(selected) if event.rating == RATING_AGAIN), None
        )
        latest_hard = next(
            (event for event in reversed(selected) if event.rating == RATING_HARD), None
        )
        metrics = calculate_metrics(selected, options)
        breakdown.append(
            TemplateMetrics(
                template_name=template_name,
                window_again=sum(1 for event in window_events if event.rating == RATING_AGAIN),
                window_hard=sum(1 for event in window_events if event.rating == RATING_HARD),
                window_good=sum(1 for event in window_events if event.rating == RATING_GOOD),
                window_easy=sum(1 for event in window_events if event.rating == RATING_EASY),
                window_total=len(window_events),
                lifetime_total=len(selected),
                difficulty_rate=metrics.difficulty_rate,
                current_success_streak=metrics.current_success_streak,
                latest_rating=metrics.latest_rating,
                latest_again_timestamp=latest_again.timestamp_ms if latest_again else None,
                latest_hard_timestamp=latest_hard.timestamp_ms if latest_hard else None,
                latest_difficulty_timestamp=metrics.latest_difficulty_timestamp,
            )
        )
    return tuple(breakdown)


def select_weakest_direction(breakdown: Iterable[TemplateMetrics]) -> str:
    metrics = sorted(breakdown, key=lambda item: item.template_name.casefold())
    if not metrics:
        return ""

    with_again = [item for item in metrics if item.latest_again_timestamp is not None]
    if with_again:
        return max(with_again, key=lambda item: item.latest_again_timestamp or 0).template_name

    with_hard = [item for item in metrics if item.latest_hard_timestamp is not None]
    if with_hard:
        return max(with_hard, key=lambda item: item.latest_hard_timestamp or 0).template_name

    with_window_again = [item for item in metrics if item.window_again > 0]
    if with_window_again:
        return max(with_window_again, key=lambda item: item.window_again).template_name

    with_difficulty_count = [item for item in metrics if item.difficulty_count > 0]
    if with_difficulty_count:
        return max(
            with_difficulty_count, key=lambda item: item.difficulty_count
        ).template_name

    with_window_reviews = [item for item in metrics if item.window_total > 0]
    if with_window_reviews:
        return max(with_window_reviews, key=lambda item: item.difficulty_rate).template_name

    with_lifetime_difficulty = [
        item for item in metrics if item.latest_difficulty_timestamp is not None
    ]
    if with_lifetime_difficulty:
        return max(
            with_lifetime_difficulty, key=lambda item: item.latest_difficulty_timestamp or 0
        ).template_name

    return metrics[0].template_name


def classify_status(
    *,
    latest_rating: int | None,
    has_difficulty: bool,
    current_success_streak: int,
    recovery_days: int,
    days_since_difficulty: int | None,
) -> str:
    if not has_difficulty:
        return STATUS_NO_DIFFICULTY
    if latest_rating in DIFFICULTY_RATINGS:
        return STATUS_STILL_DIFFICULT
    if latest_rating in SUCCESS_RATINGS:
        stable = (
            current_success_streak >= 5
            and recovery_days >= 3
            and days_since_difficulty is not None
            and days_since_difficulty >= 7
        )
        if stable:
            return STATUS_STABLE
        recovered = current_success_streak >= 3 and recovery_days >= 2
        if recovered:
            return STATUS_RECOVERED
        return STATUS_IMPROVING
    return STATUS_NO_DIFFICULTY


def _previous_success_before_latest_difficulty(
    selected_events: list[ReviewEvent], tzinfo=None
) -> tuple[int, int]:
    latest_difficulty_index = None
    for index in range(len(selected_events) - 1, -1, -1):
        if selected_events[index].rating in DIFFICULTY_RATINGS:
            latest_difficulty_index = index
            break
    if latest_difficulty_index is None:
        return 0, 0

    streak_events: list[ReviewEvent] = []
    for event in reversed(selected_events[:latest_difficulty_index]):
        if event.rating in SUCCESS_RATINGS:
            streak_events.append(event)
        else:
            break
    return len(streak_events), len(
        {local_date(event.timestamp_ms, tzinfo) for event in streak_events}
    )


def analyze_raw_entries(
    raw_entries: Iterable[RawEntry],
    options: AnalysisOptions,
    summary: AnalysisSummary | None = None,
) -> AnalysisOutput:
    results: list[ResultEntry] = []
    raw_count = 0
    for raw in raw_entries:
        raw_count += 1
        if options.omit_permanently_excluded and raw.permanently_excluded:
            continue
        metrics = calculate_metrics(raw.events, options)
        entry = ResultEntry(
            source=raw.source,
            metrics=metrics,
            events=sort_events(filter_review_types(raw.events, options.review_types)),
            included=True,
            permanently_excluded=raw.permanently_excluded,
            exclusion_key=raw.exclusion_key,
            source_notes=raw.source_notes,
            source_cards=raw.source_cards,
            template_breakdown=calculate_template_breakdown(raw.events, options),
        )
        entry.weakest_direction = select_weakest_direction(entry.template_breakdown)
        if matches_filters(entry, options.filters):
            results.append(entry)

    limited = results[: max(0, min(options.result_limit, 5000))]
    base = summary or AnalysisSummary()
    merged_summary = replace(
        base,
        raw_entries=raw_count,
        matching_before_limit=len(results),
        shown_results=len(limited),
    )
    warning = ""
    if len(results) > len(limited):
        warning = (
            f"Showing the first {len(limited)} of {len(results)} matching entries. "
            "Increase the result limit to show more."
        )
    return AnalysisOutput(tuple(limited), merged_summary, warning)


def matches_filters(entry: ResultEntry, filters: FilterSettings) -> bool:
    metrics = entry.metrics

    count_checks = [
        _check_threshold(filters.min_again, metrics.window_again, minimum=True),
        _check_threshold(filters.min_hard, metrics.window_hard, minimum=True),
        _check_threshold(filters.min_difficulty, metrics.difficulty_count, minimum=True),
        _check_threshold(filters.min_good, metrics.window_good, minimum=True),
        _check_threshold(filters.min_easy, metrics.window_easy, minimum=True),
        _check_threshold(filters.min_total, metrics.window_total, minimum=True),
        _check_threshold(filters.min_review_days, metrics.window_review_days, minimum=True),
        _check_threshold(
            filters.min_difficulty_rate, metrics.difficulty_rate, minimum=True
        ),
    ]
    enabled_count_checks = [check for check in count_checks if check is not None]
    if enabled_count_checks:
        if filters.match_any_count_condition:
            if not any(enabled_count_checks):
                return False
        elif not all(enabled_count_checks):
            return False

    if filters.statuses and metrics.status not in filters.statuses:
        return False
    if filters.latest_ratings and metrics.latest_rating not in filters.latest_ratings:
        return False

    recovery_checks = [
        _check_threshold(
            filters.min_current_streak, metrics.current_success_streak, minimum=True
        ),
        _check_threshold(
            filters.max_current_streak, metrics.current_success_streak, minimum=False
        ),
        _check_threshold(filters.min_recovery_days, metrics.recovery_days, minimum=True),
        _check_threshold(
            filters.min_days_since_difficulty,
            metrics.days_since_difficulty,
            minimum=True,
        ),
        _check_threshold(
            filters.max_days_since_difficulty,
            metrics.days_since_difficulty,
            minimum=False,
        ),
        _check_threshold(
            filters.min_previous_streak, metrics.previous_success_streak, minimum=True
        ),
        _check_threshold(
            filters.min_previous_success_days,
            metrics.previous_success_days,
            minimum=True,
        ),
    ]
    return all(check for check in recovery_checks if check is not None)


def _check_threshold(
    threshold: Threshold, value: float | int | None, *, minimum: bool
) -> bool | None:
    if not threshold.enabled:
        return None
    if value is None:
        return False
    if minimum:
        return value >= threshold.value
    return value <= threshold.value
