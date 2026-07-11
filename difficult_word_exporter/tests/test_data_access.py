from __future__ import annotations

import pathlib
import unittest
from datetime import date, datetime, timezone

from difficult_word_exporter.analysis import AnalysisOptions, all_time_bounds, analyze_raw_entries
from difficult_word_exporter.config import add_exclusion
from difficult_word_exporter.data_access import CardRecord, _raw_entries_from_cards
from difficult_word_exporter.models import (
    RATING_AGAIN,
    RATING_EASY,
    RATING_GOOD,
    RATING_HARD,
    ReviewEvent,
)


def ts(day: int) -> int:
    return int(datetime(2026, 7, day, 12, tzinfo=timezone.utc).timestamp() * 1000)


def card(card_id: int, note_id: int = 100, ordinal: int = 0) -> CardRecord:
    return CardRecord(
        card_id=card_id,
        note_id=note_id,
        deck_id=1,
        ordinal=ordinal,
        note_type_id=200,
        raw_fields="word\x1fmeaning",
        note_type_name="Basic",
        field_names=("Front", "Back"),
        template_name=f"Card {ordinal + 1}",
        template_key=f"200:{ordinal}",
        deck_name="Default",
    )


def event(day: int, rating: int, card_id: int) -> ReviewEvent:
    return ReviewEvent(
        timestamp_ms=ts(day),
        card_id=card_id,
        note_id=100,
        template_name="Card",
        rating=rating,
        interval=1,
        previous_interval=0,
        response_time_ms=1000,
        review_type=1,
    )


class DataAccessTests(unittest.TestCase):
    def test_note_aggregation(self) -> None:
        cards = [card(1, ordinal=0), card(2, ordinal=1)]
        events = {
            1: [event(1, RATING_AGAIN, 1), event(2, RATING_GOOD, 1)],
            2: [
                event(3, RATING_HARD, 2),
                event(4, RATING_GOOD, 2),
                event(5, RATING_EASY, 2),
            ],
        }
        raw, _, _ = _raw_entries_from_cards(
            selected_cards=cards,
            events_by_card=events,
            field_mappings={},
            aggregation_mode="note",
            config={},
            profile="default",
        )
        output = analyze_raw_entries(
            raw,
            AnalysisOptions(
                window=all_time_bounds(), today=date(2026, 7, 10), timezone_name="UTC"
            ),
        )
        self.assertEqual(len(output.results), 1)
        metrics = output.results[0].metrics
        self.assertEqual(metrics.window_again, 1)
        self.assertEqual(metrics.window_hard, 1)
        self.assertEqual(metrics.window_good, 2)
        self.assertEqual(metrics.window_easy, 1)

    def test_card_aggregation(self) -> None:
        cards = [card(1, ordinal=0), card(2, ordinal=1)]
        raw, _, _ = _raw_entries_from_cards(
            selected_cards=cards,
            events_by_card={1: [], 2: []},
            field_mappings={},
            aggregation_mode="card",
            config={},
            profile="default",
        )
        self.assertEqual(len(raw), 2)

    def test_raw_entry_includes_source_metadata(self) -> None:
        raw, _, _ = _raw_entries_from_cards(
            selected_cards=[card(1)],
            events_by_card={1: []},
            field_mappings={},
            aggregation_mode="note",
            config={},
            profile="default",
        )
        self.assertEqual(raw[0].source.deck_display, "Default")
        self.assertEqual(raw[0].source_notes[0].fields[0].value, "word")
        self.assertEqual(raw[0].source_cards[0].deck_name, "Default")

    def test_persistent_exclusion(self) -> None:
        config = {}
        add_exclusion(config, "default", "note", 100, "word")
        raw, _, _ = _raw_entries_from_cards(
            selected_cards=[card(1)],
            events_by_card={1: [event(1, RATING_AGAIN, 1)]},
            field_mappings={},
            aggregation_mode="note",
            config=config,
            profile="default",
        )
        output = analyze_raw_entries(
            raw,
            AnalysisOptions(
                window=all_time_bounds(), today=date(2026, 7, 10), timezone_name="UTC"
            ),
        )
        self.assertEqual(len(output.results), 0)
        output_restored = analyze_raw_entries(
            raw,
            AnalysisOptions(
                window=all_time_bounds(),
                today=date(2026, 7, 10),
                timezone_name="UTC",
                omit_permanently_excluded=False,
            ),
        )
        self.assertEqual(len(output_restored.results), 1)

    def test_data_access_has_no_collection_write_sql(self) -> None:
        path = pathlib.Path(__file__).resolve().parents[1] / "data_access.py"
        text = path.read_text(encoding="utf-8").casefold()
        self.assertNotIn("insert into", text)
        self.assertNotIn("update ", text)
        self.assertNotIn("delete from", text)
        self.assertNotIn("alter table", text)
        self.assertNotIn("drop table", text)


if __name__ == "__main__":
    unittest.main()
