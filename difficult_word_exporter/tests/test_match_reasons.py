from __future__ import annotations

import unittest

from difficult_word_exporter.analysis import FilterSettings, Threshold
from difficult_word_exporter.match_reasons import apply_match_reasons
from difficult_word_exporter.models import (
    EntryMetrics,
    EntrySource,
    RATING_AGAIN,
    ResultEntry,
    STATUS_STILL_DIFFICULT,
)
from difficult_word_exporter.presets import PRESET_RECENT_AGAIN, PRESET_CUSTOM


class MatchReasonTests(unittest.TestCase):
    def test_builtin_reason_mentions_preset_and_window(self) -> None:
        entry = ResultEntry(
            source=EntrySource((1,), (10,), "Basic", ("Card 1",), "word"),
            metrics=EntryMetrics(
                window_again=1,
                window_total=2,
                latest_rating=RATING_AGAIN,
                status=STATUS_STILL_DIFFICULT,
            ),
            weakest_direction="Card 1",
        )
        apply_match_reasons([entry], PRESET_RECENT_AGAIN, FilterSettings(), "Last 30 days")
        self.assertIn("Again", entry.short_match_reason)
        self.assertIn("Recent Again", entry.detailed_match_reason)
        self.assertIn("Last 30 days", entry.detailed_match_reason)

    def test_custom_reason_summarizes_enabled_filters(self) -> None:
        entry = ResultEntry(
            source=EntrySource((1,), (10,), "Basic", ("Card 1",), "word"),
            metrics=EntryMetrics(window_again=2, window_total=2),
        )
        filters = FilterSettings(min_again=Threshold(True, 2))
        apply_match_reasons([entry], PRESET_CUSTOM, filters, "All time")
        self.assertIn("minimum Again 2", entry.short_match_reason)
        self.assertIn("Matched Custom filters", entry.detailed_match_reason)


if __name__ == "__main__":
    unittest.main()
