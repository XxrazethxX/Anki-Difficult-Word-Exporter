from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


FIELD_SEPARATOR = "\x1f"

WORD_FIELD_PRIORITIES = [
    "Persian",
    "Farsi",
    "\u0641\u0627\u0631\u0633\u06cc",
    "Word",
    "Expression",
    "Term",
    "Vocabulary",
    "Front",
]

MEANING_FIELD_PRIORITIES = [
    "English",
    "Meaning",
    "Definition",
    "Translation",
    "Back",
]


@dataclass(frozen=True)
class NoteTypeFieldMapping:
    note_type_id: int
    note_type_name: str
    include: bool
    word_field: str
    meaning_field: str = ""


def auto_detect_word_field(field_names: Iterable[str]) -> str:
    return auto_detect_field(field_names, WORD_FIELD_PRIORITIES)


def auto_detect_meaning_field(field_names: Iterable[str]) -> str:
    return auto_detect_field(field_names, MEANING_FIELD_PRIORITIES)


def auto_detect_field(field_names: Iterable[str], priorities: Iterable[str]) -> str:
    names = list(field_names)
    lowered = {name.casefold(): name for name in names}
    for priority in priorities:
        key = priority.casefold()
        if key in lowered:
            return lowered[key]
    for priority in priorities:
        key = priority.casefold()
        matches = [name for name in names if key in name.casefold()]
        if len(matches) == 1:
            return matches[0]
    return ""


def split_fields(raw_fields: str) -> list[str]:
    return raw_fields.split(FIELD_SEPARATOR)


def field_value(raw_fields: str, field_names: list[str], field_name: str) -> str:
    if not field_name:
        return ""
    try:
        index = field_names.index(field_name)
    except ValueError:
        return ""
    values = split_fields(raw_fields)
    if index >= len(values):
        return ""
    return values[index]


def mapping_from_config(
    note_type_id: int,
    note_type_name: str,
    field_names: list[str],
    config_mappings: dict,
) -> NoteTypeFieldMapping:
    key = str(note_type_id)
    saved = config_mappings.get(key) or config_mappings.get(note_type_name) or {}
    include = bool(saved.get("include", True))
    word_field = str(saved.get("word_field") or auto_detect_word_field(field_names))
    meaning_field = str(
        saved.get("meaning_field") or auto_detect_meaning_field(field_names)
    )
    if word_field not in field_names:
        word_field = ""
    if meaning_field not in field_names:
        meaning_field = ""
    return NoteTypeFieldMapping(
        note_type_id=note_type_id,
        note_type_name=note_type_name,
        include=include,
        word_field=word_field,
        meaning_field=meaning_field,
    )


def mapping_to_config(mapping: NoteTypeFieldMapping) -> dict:
    return {
        "note_type_name": mapping.note_type_name,
        "include": mapping.include,
        "word_field": mapping.word_field,
        "meaning_field": mapping.meaning_field,
    }

