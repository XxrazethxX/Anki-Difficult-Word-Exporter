from __future__ import annotations

import unittest

from difficult_word_exporter.exporters import (
    ChatGPTExportContext,
    chatgpt_text,
    copy_words,
    csv_text,
    detailed_tsv,
    source_information,
)
from difficult_word_exporter.models import (
    EntryMetrics,
    EntrySource,
    ResultEntry,
    SourceCard,
    SourceField,
    SourceNote,
    STATUS_IMPROVING,
    TemplateMetrics,
)


def result(word: str, included: bool = True, note_id: int = 1) -> ResultEntry:
    return ResultEntry(
        source=EntrySource(
            note_ids=(note_id,),
            card_ids=(note_id * 10,),
            note_type="Basic",
            template_names=("Card 1",),
            word=word,
            meaning="meaning",
            deck_names=("Default",),
        ),
        metrics=EntryMetrics(
            window_again=1,
            window_hard=0,
            window_good=1,
            window_easy=0,
            window_total=2,
            lifetime_total=2,
            status=STATUS_IMPROVING,
        ),
        included=included,
        short_match_reason="1 Again in Last 30 days",
        detailed_match_reason="Matched because it had one Again.",
        weakest_direction="Card 1",
        source_notes=(
            SourceNote(
                note_id=note_id,
                deck_names=("Default",),
                note_type_id=2,
                note_type_name="Basic",
                fields=(SourceField("Front", word), SourceField("Back", "meaning")),
                card_ids=(note_id * 10,),
                template_names=("Card 1",),
            ),
        ),
        source_cards=(
            SourceCard(
                card_id=note_id * 10,
                note_id=note_id,
                deck_id=1,
                deck_name="Default",
                note_type_id=2,
                note_type_name="Basic",
                template_name="Card 1",
            ),
        ),
        template_breakdown=(
            TemplateMetrics(template_name="Card 1", window_again=1, window_total=2),
        ),
    )


class ExportTests(unittest.TestCase):
    def test_export_selection(self) -> None:
        rows = [result("one"), result("two", included=False), result("three")]
        text = detailed_tsv(rows)
        self.assertIn("one", text)
        self.assertNotIn("two", text)
        self.assertIn("three", text)

    def test_word_only_deduplication(self) -> None:
        rows = [result("same", note_id=1), result("same", note_id=2)]
        self.assertEqual(copy_words(rows), "same")
        csv_result = csv_text(rows, bom=False)
        self.assertEqual(csv_result.count("same"), 2)

    def test_chatgpt_context_includes_reason_and_scope(self) -> None:
        rows = [result("one")]
        text = chatgpt_text(
            rows,
            ChatGPTExportContext(
                deck_scope="Default",
                preset_label="Needs Practice",
                difficulty_window="Last 30 days",
                selected_count=1,
                total_count=1,
                detail_level="full",
            ),
        )
        self.assertIn("Deck scope: Default", text)
        self.assertIn("Why Included", text)
        self.assertIn("Full Context", text)

    def test_source_information_can_omit_ids(self) -> None:
        text = source_information(result("one"), include_ids=False)
        self.assertIn("Front: one", text)
        self.assertNotIn("Note IDs:", text)


if __name__ == "__main__":
    unittest.main()
