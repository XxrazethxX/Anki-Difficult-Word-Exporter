from __future__ import annotations

import unittest
from datetime import date, datetime, time, timezone

from difficult_word_exporter.analysis import (
    AnalysisOptions,
    all_time_bounds,
    bounds_for_custom,
    calculate_metrics,
    calculate_template_breakdown,
    select_weakest_direction,
)
from difficult_word_exporter.models import (
    RATING_AGAIN,
    RATING_EASY,
    RATING_GOOD,
    RATING_HARD,
    STATUS_IMPROVING,
    STATUS_RECOVERED,
    STATUS_STABLE,
    STATUS_STILL_DIFFICULT,
    ReviewEvent,
)


def ts(day: int, hour: int = 12, minute: int = 0, ms: int = 0) -> int:
    dt = datetime(2026, 7, day, hour, minute, 0, ms * 1000, tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def event(day: int, rating: int, card_id: int = 1, review_type: int = 1) -> ReviewEvent:
    return ReviewEvent(
        timestamp_ms=ts(day),
        card_id=card_id,
        note_id=100,
        template_name="Persian -> English",
        rating=rating,
        interval=1,
        previous_interval=0,
        response_time_ms=1200,
        review_type=review_type,
    )


def options(today: date = date(2026, 7, 10), review_types=frozenset({0, 1, 2, 3})):
    return AnalysisOptions(
        window=all_time_bounds(),
        review_types=review_types,
        today=today,
        timezone_name="UTC",
    )


class AnalysisTests(unittest.TestCase):
    def test_recovered_sequence(self) -> None:
        metrics = calculate_metrics(
            [
                event(1, RATING_AGAIN),
                event(2, RATING_HARD),
                event(3, RATING_GOOD),
                event(4, RATING_GOOD),
                event(4, RATING_EASY),
            ],
            options(today=date(2026, 7, 5)),
        )
        self.assertEqual(metrics.current_success_streak, 3)
        self.assertEqual(metrics.status, STATUS_RECOVERED)

    def test_same_day_false_recovery_protection(self) -> None:
        metrics = calculate_metrics(
            [
                event(1, RATING_AGAIN),
                event(1, RATING_GOOD),
                event(1, RATING_GOOD),
                event(1, RATING_EASY),
            ],
            options(today=date(2026, 7, 2)),
        )
        self.assertEqual(metrics.current_success_streak, 3)
        self.assertEqual(metrics.recovery_days, 1)
        self.assertEqual(metrics.status, STATUS_IMPROVING)

    def test_still_difficult(self) -> None:
        metrics = calculate_metrics(
            [event(1, RATING_AGAIN), event(2, RATING_GOOD), event(3, RATING_HARD)],
            options(),
        )
        self.assertEqual(metrics.current_success_streak, 0)
        self.assertEqual(metrics.status, STATUS_STILL_DIFFICULT)

    def test_stable(self) -> None:
        metrics = calculate_metrics(
            [
                event(1, RATING_AGAIN),
                event(2, RATING_GOOD),
                event(4, RATING_GOOD),
                event(5, RATING_EASY),
                event(7, RATING_GOOD),
                event(9, RATING_EASY),
            ],
            options(today=date(2026, 7, 10)),
        )
        self.assertEqual(metrics.current_success_streak, 5)
        self.assertGreaterEqual(metrics.recovery_days, 3)
        self.assertEqual(metrics.status, STATUS_STABLE)

    def test_forgotten_again_previous_streak(self) -> None:
        metrics = calculate_metrics(
            [
                event(1, RATING_AGAIN),
                event(2, RATING_GOOD),
                event(3, RATING_GOOD),
                event(3, RATING_EASY),
                event(4, RATING_HARD),
            ],
            options(today=date(2026, 7, 5)),
        )
        self.assertEqual(metrics.status, STATUS_STILL_DIFFICULT)
        self.assertEqual(metrics.previous_success_streak, 3)
        self.assertEqual(metrics.previous_success_days, 2)

    def test_date_boundaries_are_inclusive(self) -> None:
        start_date = date(2026, 7, 3)
        end_date = date(2026, 7, 3)
        bounds = bounds_for_custom(start_date, end_date, timezone.utc)
        start_ms = int(datetime.combine(start_date, time.min, timezone.utc).timestamp() * 1000)
        end_ms = int(datetime.combine(end_date, time.max, timezone.utc).timestamp() * 1000)
        events = [
            event(1, RATING_AGAIN),
            event(1, RATING_GOOD),
            event(1, RATING_HARD),
            event(1, RATING_EASY),
        ]
        events[0] = events[0].__class__(**{**events[0].__dict__, "timestamp_ms": start_ms - 1})
        events[1] = events[1].__class__(**{**events[1].__dict__, "timestamp_ms": start_ms})
        events[2] = events[2].__class__(**{**events[2].__dict__, "timestamp_ms": end_ms})
        events[3] = events[3].__class__(**{**events[3].__dict__, "timestamp_ms": end_ms + 1})
        metrics = calculate_metrics(
            events,
            AnalysisOptions(window=bounds, today=date(2026, 7, 3), timezone_name="UTC"),
        )
        self.assertEqual(metrics.window_total, 2)
        self.assertEqual(metrics.window_good, 1)
        self.assertEqual(metrics.window_hard, 1)

    def test_review_type_filters_affect_counts_and_status(self) -> None:
        metrics = calculate_metrics(
            [
                event(1, RATING_AGAIN, review_type=0),
                event(2, RATING_GOOD, review_type=1),
            ],
            options(review_types=frozenset({1})),
        )
        self.assertEqual(metrics.window_again, 0)
        self.assertEqual(metrics.lifetime_total, 1)
        self.assertEqual(metrics.latest_rating, RATING_GOOD)

    def test_weakest_direction_prefers_latest_again_then_latest_hard(self) -> None:
        first = event(1, RATING_AGAIN).__class__(
            **{**event(1, RATING_AGAIN).__dict__, "template_name": "Forward"}
        )
        second = event(2, RATING_HARD).__class__(
            **{**event(2, RATING_HARD).__dict__, "template_name": "Reverse"}
        )
        breakdown = calculate_template_breakdown([first, second], options())
        self.assertEqual(select_weakest_direction(breakdown), "Forward")

    def test_weakest_direction_uses_latest_hard_without_again(self) -> None:
        first = event(1, RATING_HARD).__class__(
            **{**event(1, RATING_HARD).__dict__, "template_name": "Forward"}
        )
        second = event(3, RATING_HARD).__class__(
            **{**event(3, RATING_HARD).__dict__, "template_name": "Reverse"}
        )
        breakdown = calculate_template_breakdown([first, second], options())
        self.assertEqual(select_weakest_direction(breakdown), "Reverse")


if __name__ == "__main__":
    unittest.main()
