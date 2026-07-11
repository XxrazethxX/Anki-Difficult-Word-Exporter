from __future__ import annotations

import unittest

from difficult_word_exporter.models import (
    EntryMetrics,
    EntrySource,
    RATING_HARD,
    ResultEntry,
    STATUS_STILL_DIFFICULT,
)
from difficult_word_exporter.presets import PRESET_FORGOTTEN_AGAIN, apply_preset


class PresetTests(unittest.TestCase):
    def test_forgotten_again_preset_matches_previous_success(self) -> None:
        row = ResultEntry(
            source=EntrySource((1,), (10,), "Basic", ("Card 1",), "word"),
            metrics=EntryMetrics(
                window_again=0,
                window_hard=1,
                window_total=5,
                lifetime_total=5,
                latest_rating=RATING_HARD,
                last_difficulty_timestamp=1000,
                latest_difficulty_timestamp=1000,
                previous_success_streak=3,
                previous_success_days=2,
                status=STATUS_STILL_DIFFICULT,
            ),
        )
        self.assertEqual(apply_preset([row], PRESET_FORGOTTEN_AGAIN), [row])


if __name__ == "__main__":
    unittest.main()

