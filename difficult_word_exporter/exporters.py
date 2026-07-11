from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import datetime

from .models import REVIEW_TYPE_LABELS, RATING_LABELS, ResultEntry


DETAILED_HEADER = [
    "Word",
    "Meaning",
    "Why Included",
    "Weakest Direction",
    "Deck",
    "Note Type",
    "Status",
    "Again",
    "Hard",
    "Good",
    "Easy",
    "Window Reviews",
    "Lifetime Reviews",
    "Good/Easy Streak",
    "Recovery Days",
    "Last Rating",
    "Last Difficulty",
]

CSV_HEADER = [
    "Word",
    "Meaning",
    "Why Included",
    "Why Included Detail",
    "Weakest Direction",
    "Deck",
    "Status",
    "Again",
    "Hard",
    "Good",
    "Easy",
    "Window Reviews",
    "Lifetime Reviews",
    "Difficulty Rate",
    "Window Review Days",
    "Good/Easy Streak",
    "Recovery Days",
    "Last Rating",
    "Last Difficulty",
    "Days Since Difficulty",
    "Note Type",
    "Card Template",
    "Note ID",
    "Card ID",
]

CHATGPT_INTRO = (
    "These Persian vocabulary items come from my Anki review history.\n\n"
    "Prioritize words with more Again and Hard ratings and shorter Good/Easy "
    "streaks. Pay attention to whether each word is Still Difficult, Improving, "
    "Recovered, or Stable.\n\n"
    "Use the list for the practice task I give you. Preserve the Persian spelling "
    "exactly.\n\n"
)


@dataclass(frozen=True)
class ChatGPTExportContext:
    deck_scope: str = ""
    include_subdecks: bool = True
    aggregation_mode: str = ""
    card_templates: tuple[str, ...] = ()
    preset_label: str = ""
    difficulty_window: str = ""
    review_types: tuple[int, ...] = ()
    selected_count: int = 0
    total_count: int = 0
    detail_level: str = "standard"
    include_source_ids: bool = False


def selected_entries(entries: list[ResultEntry] | tuple[ResultEntry, ...]) -> list[ResultEntry]:
    return [entry for entry in entries if entry.included]


def copy_words(entries: list[ResultEntry] | tuple[ResultEntry, ...]) -> str:
    seen: set[str] = set()
    words: list[str] = []
    for entry in selected_entries(entries):
        word = entry.source.word
        if word and word not in seen:
            seen.add(word)
            words.append(word)
    return "\n".join(words)


def detailed_tsv(entries: list[ResultEntry] | tuple[ResultEntry, ...]) -> str:
    lines = ["\t".join(DETAILED_HEADER)]
    for entry in selected_entries(entries):
        lines.append("\t".join(_detailed_row(entry)))
    return "\n".join(lines)


def chatgpt_text(
    entries: list[ResultEntry] | tuple[ResultEntry, ...],
    context: ChatGPTExportContext | None = None,
) -> str:
    if context and context.detail_level == "words":
        return _chatgpt_header(entries, context) + "\n\nWords\n" + copy_words(entries)

    if context is None:
        return CHATGPT_INTRO + detailed_tsv(entries)

    body = detailed_tsv(entries)
    if context.detail_level == "full":
        body += "\n\nFull Context\n" + _full_context_tsv(entries, context.include_source_ids)
    return _chatgpt_header(entries, context) + "\n\nResults\n" + body


def csv_text(entries: list[ResultEntry] | tuple[ResultEntry, ...], bom: bool = True) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(CSV_HEADER)
    for entry in selected_entries(entries):
        writer.writerow(_csv_row(entry))
    text = output.getvalue()
    return "\ufeff" + text if bom else text


def default_txt_filename(today=None) -> str:
    day = today or datetime.now().date()
    return f"anki_difficult_words_{day.isoformat()}.txt"


def default_csv_filename(today=None) -> str:
    day = today or datetime.now().date()
    return f"anki_difficult_words_{day.isoformat()}.csv"


def _detailed_row(entry: ResultEntry) -> list[str]:
    metrics = entry.metrics
    return [
        entry.source.word,
        entry.source.meaning,
        entry.short_match_reason,
        entry.weakest_direction,
        entry.source.deck_display,
        entry.source.note_type,
        metrics.status,
        str(metrics.window_again),
        str(metrics.window_hard),
        str(metrics.window_good),
        str(metrics.window_easy),
        str(metrics.window_total),
        str(metrics.lifetime_total),
        str(metrics.current_success_streak),
        str(metrics.recovery_days),
        _rating_label(metrics.latest_rating),
        _date_label(metrics.last_difficulty_timestamp),
    ]


def _csv_row(entry: ResultEntry) -> list[str]:
    metrics = entry.metrics
    return [
        entry.source.word,
        entry.source.meaning,
        entry.short_match_reason,
        entry.detailed_match_reason,
        entry.weakest_direction,
        entry.source.deck_display,
        metrics.status,
        str(metrics.window_again),
        str(metrics.window_hard),
        str(metrics.window_good),
        str(metrics.window_easy),
        str(metrics.window_total),
        str(metrics.lifetime_total),
        f"{metrics.difficulty_rate:.4f}",
        str(metrics.window_review_days),
        str(metrics.current_success_streak),
        str(metrics.recovery_days),
        _rating_label(metrics.latest_rating),
        _date_label(metrics.last_difficulty_timestamp),
        "" if metrics.days_since_difficulty is None else str(metrics.days_since_difficulty),
        entry.source.note_type,
        entry.source.template_display,
        entry.source.note_id_display,
        entry.source.card_id_display,
    ]


def source_information(entry: ResultEntry, include_ids: bool = True) -> str:
    lines = [
        f"Word: {entry.source.word}",
        f"Meaning: {entry.source.meaning}",
        f"Deck: {entry.source.deck_display}",
        f"Note Type: {entry.source.note_type}",
        f"Card Templates: {entry.source.template_display}",
        f"Why Included: {entry.detailed_match_reason or entry.short_match_reason}",
        f"Weakest Direction: {entry.weakest_direction}",
    ]
    if include_ids:
        lines.extend(
            [
                f"Note IDs: {entry.source.note_id_display}",
                f"Card IDs: {entry.source.card_id_display}",
            ]
        )

    if entry.template_breakdown:
        lines.append("")
        lines.append("Template Breakdown:")
        for item in entry.template_breakdown:
            lines.append(
                f"- {item.template_name}: Again {item.window_again}, Hard {item.window_hard}, "
                f"Good {item.window_good}, Easy {item.window_easy}, "
                f"lifetime reviews {item.lifetime_total}, difficulty rate {item.difficulty_rate:.0%}"
            )

    for note in entry.source_notes:
        lines.append("")
        lines.append(f"Source Note {note.note_id if include_ids else ''}".strip())
        lines.append(f"Deck: {note.deck_display}")
        lines.append(f"Note Type: {note.note_type_name}")
        lines.append(f"Templates: {note.template_display}")
        lines.append(f"Created: {_date_label(note.created_timestamp_ms)}")
        lines.append(f"Modified: {_date_label(note.modified_timestamp_ms)}")
        if include_ids:
            lines.append(f"Cards: {note.card_id_display}")
        for field in note.fields:
            lines.append(f"{field.name}: {field.value}")

    return "\n".join(line for line in lines if line is not None)


def _chatgpt_header(
    entries: list[ResultEntry] | tuple[ResultEntry, ...],
    context: ChatGPTExportContext,
) -> str:
    selected = selected_entries(entries)
    selected_count = context.selected_count or len(selected)
    total_count = context.total_count or len(entries)
    review_types = ", ".join(
        REVIEW_TYPE_LABELS.get(review_type, str(review_type))
        for review_type in context.review_types
    )
    templates = ", ".join(context.card_templates) or "All selected templates"
    lines = [
        "These Persian vocabulary items come from my Anki review history.",
        "",
        "Export Context:",
        f"- Deck scope: {context.deck_scope or 'Current scope'}",
        f"- Include subdecks: {'yes' if context.include_subdecks else 'no'}",
        f"- Aggregation: {context.aggregation_mode or 'note'}",
        f"- Card templates: {templates}",
        f"- Preset: {context.preset_label or 'Custom'}",
        f"- Difficulty window: {context.difficulty_window or 'All time'}",
        f"- Review types: {review_types or 'All'}",
        f"- Selected results: {selected_count} of {total_count}",
        f"- Export detail: {context.detail_level}",
        f"- Source IDs included: {'yes' if context.include_source_ids else 'no'}",
        "",
        "Status Definitions:",
        "- Still Difficult: the latest qualifying review is Again or Hard.",
        "- Improving: there is difficulty evidence, followed by some Good/Easy recovery.",
        "- Recovered: a stronger Good/Easy streak follows the difficulty.",
        "- Stable: the recovery streak is longer and older.",
        "",
        "Use the list for the practice task I give you. Preserve the Persian spelling exactly.",
    ]
    return "\n".join(lines)


def _full_context_tsv(
    entries: list[ResultEntry] | tuple[ResultEntry, ...],
    include_ids: bool,
) -> str:
    header = [
        "Word",
        "Source Notes",
        "Source Cards",
        "Template Breakdown",
        "Source Fields",
    ]
    lines = ["\t".join(header)]
    for entry in selected_entries(entries):
        source_notes = entry.source.note_id_display if include_ids else str(len(entry.source_notes))
        source_cards = entry.source.card_id_display if include_ids else str(len(entry.source_cards))
        lines.append(
            "\t".join(
                [
                    entry.source.word,
                    source_notes,
                    source_cards,
                    _template_breakdown_text(entry),
                    _source_fields_text(entry),
                ]
            )
        )
    return "\n".join(lines)


def _template_breakdown_text(entry: ResultEntry) -> str:
    return "; ".join(
        f"{item.template_name}: A{item.window_again} H{item.window_hard} G{item.window_good} E{item.window_easy}"
        for item in entry.template_breakdown
    )


def _source_fields_text(entry: ResultEntry) -> str:
    parts: list[str] = []
    for note in entry.source_notes:
        for field in note.fields:
            if field.value:
                parts.append(f"{field.name}: {field.value}")
    return " | ".join(parts)


def _rating_label(rating: int | None) -> str:
    if rating is None:
        return ""
    return RATING_LABELS.get(rating, str(rating))


def _date_label(timestamp_ms: int | None) -> str:
    if timestamp_ms is None:
        return ""
    return datetime.fromtimestamp(timestamp_ms / 1000).strftime("%Y-%m-%d")
