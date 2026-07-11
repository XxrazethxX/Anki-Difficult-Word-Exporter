from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from .analysis import AnalysisOptions, analyze_raw_entries
from .config import is_excluded, profile_exclusions
from .field_mapping import (
    NoteTypeFieldMapping,
    field_value,
    mapping_from_config,
)
from .models import (
    AnalysisOutput,
    AnalysisSummary,
    EntrySource,
    RawEntry,
    ReviewEvent,
    SourceCard,
    SourceField,
    SourceNote,
)
from .text_cleaning import clean_field


CURRENT_DECK = "Current Deck"
ALL_DECKS = "All Decks"


@dataclass(frozen=True)
class DeckChoice:
    label: str
    deck_id: int | None = None


@dataclass(frozen=True)
class TemplateChoice:
    key: str
    note_type_id: int
    note_type_name: str
    ordinal: int
    template_name: str
    card_count: int

    @property
    def label(self) -> str:
        return f"{self.note_type_name} - {self.template_name} ({self.card_count})"


@dataclass(frozen=True)
class FieldMappingChoice:
    note_type_id: int
    note_type_name: str
    field_names: tuple[str, ...]
    mapping: NoteTypeFieldMapping
    note_count: int


@dataclass(frozen=True)
class AnalysisRequest:
    deck_label: str = CURRENT_DECK
    include_subdecks: bool = True
    aggregation_mode: str = "note"
    selected_templates: dict[str, bool] | None = None
    field_mappings: dict[str, Any] | None = None
    options: AnalysisOptions | None = None
    profile: str = "default"
    config: dict[str, Any] | None = None


@dataclass(frozen=True)
class CardRecord:
    card_id: int
    note_id: int
    deck_id: int
    ordinal: int
    note_type_id: int
    raw_fields: str
    note_type_name: str
    field_names: tuple[str, ...]
    template_name: str
    template_key: str
    deck_name: str = ""
    interval: int = 0
    queue: int = 0
    card_type: int = 0
    note_modified_timestamp_ms: int | None = None


def deck_choices(col) -> list[DeckChoice]:
    choices = [DeckChoice(CURRENT_DECK), DeckChoice(ALL_DECKS)]
    for deck in col.decks.all_names_and_ids(include_filtered=False):
        choices.append(DeckChoice(deck.name, int(deck.id)))
    return choices


def resolve_deck_ids(col, deck_label: str, include_subdecks: bool) -> tuple[int, ...] | None:
    decks = list(col.decks.all_names_and_ids(include_filtered=False))
    if deck_label == ALL_DECKS:
        return tuple(int(deck.id) for deck in decks)

    if deck_label == CURRENT_DECK:
        current = col.decks.current()
        selected_name = str(current["name"])
    else:
        selected_name = deck_label

    selected_ids: list[int] = []
    prefix = selected_name + "::"
    for deck in decks:
        name = str(deck.name)
        if name == selected_name or (include_subdecks and name.startswith(prefix)):
            selected_ids.append(int(deck.id))
    return tuple(selected_ids)


def template_key(note_type_id: int, ordinal: int) -> str:
    return f"{note_type_id}:{ordinal}"


def scope_templates(
    col, deck_label: str, include_subdecks: bool
) -> list[TemplateChoice]:
    rows = _card_rows(col, deck_label, include_subdecks)
    counts: dict[str, int] = {}
    details: dict[str, TemplateChoice] = {}
    model_cache: dict[int, Any] = {}
    for row in rows:
        card = _card_record_from_row(col, row, model_cache)
        if not card:
            continue
        counts[card.template_key] = counts.get(card.template_key, 0) + 1
        details[card.template_key] = TemplateChoice(
            key=card.template_key,
            note_type_id=card.note_type_id,
            note_type_name=card.note_type_name,
            ordinal=card.ordinal,
            template_name=card.template_name,
            card_count=0,
        )
    return sorted(
        [
            TemplateChoice(
                key=choice.key,
                note_type_id=choice.note_type_id,
                note_type_name=choice.note_type_name,
                ordinal=choice.ordinal,
                template_name=choice.template_name,
                card_count=counts[choice.key],
            )
            for choice in details.values()
        ],
        key=lambda item: (item.note_type_name.casefold(), item.ordinal),
    )


def scope_field_mappings(
    col,
    deck_label: str,
    include_subdecks: bool,
    field_mappings: dict[str, Any] | None,
) -> list[FieldMappingChoice]:
    rows = _card_rows(col, deck_label, include_subdecks)
    note_counts: dict[int, set[int]] = {}
    model_cache: dict[int, Any] = {}
    for row in rows:
        card = _card_record_from_row(col, row, model_cache)
        if not card:
            continue
        note_counts.setdefault(card.note_type_id, set()).add(card.note_id)

    choices: list[FieldMappingChoice] = []
    for mid, note_ids in note_counts.items():
        model = model_cache.get(mid) or col.models.get(mid)
        if not model:
            continue
        field_names = tuple(field["name"] for field in model["flds"])
        mapping = mapping_from_config(
            mid, str(model["name"]), list(field_names), field_mappings or {}
        )
        choices.append(
            FieldMappingChoice(
                note_type_id=mid,
                note_type_name=str(model["name"]),
                field_names=field_names,
                mapping=mapping,
                note_count=len(note_ids),
            )
        )
    return sorted(choices, key=lambda item: item.note_type_name.casefold())


def analyze_collection(col, request: AnalysisRequest) -> AnalysisOutput:
    if request.options is None:
        raise ValueError("AnalysisOptions are required")

    rows = _card_rows(col, request.deck_label, request.include_subdecks)
    model_cache: dict[int, Any] = {}
    selected_cards = _selected_card_records(
        col, rows, model_cache, request.selected_templates or {}
    )
    if not selected_cards:
        return AnalysisOutput(
            tuple(),
            AnalysisSummary(cards_in_scope=0),
            "No cards were found in the selected deck and card-template scope.",
        )

    mappings = request.field_mappings or {}
    card_ids = [card.card_id for card in selected_cards]
    events_by_card = _review_events_by_card(col, card_ids, selected_cards)
    raw_entries, skipped_unmapped, skipped_empty = _raw_entries_from_cards(
        selected_cards=selected_cards,
        events_by_card=events_by_card,
        field_mappings=mappings,
        aggregation_mode=request.aggregation_mode,
        config=request.config or {},
        profile=request.profile,
    )
    if skipped_unmapped and not raw_entries:
        return AnalysisOutput(
            tuple(),
            AnalysisSummary(
                skipped_unmapped_notes=skipped_unmapped,
                skipped_empty_words=skipped_empty,
                cards_in_scope=len(selected_cards),
            ),
            "No usable Word field is configured for the note types in this scope. Open Configure Fields to select one.",
        )

    summary = AnalysisSummary(
        skipped_unmapped_notes=skipped_unmapped,
        skipped_empty_words=skipped_empty,
        cards_in_scope=len(selected_cards),
    )
    return analyze_raw_entries(raw_entries, request.options, summary)


def _selected_card_records(
    col,
    rows: Iterable[tuple],
    model_cache: dict[int, Any],
    selected_templates: dict[str, bool],
) -> list[CardRecord]:
    records: list[CardRecord] = []
    for row in rows:
        card = _card_record_from_row(col, row, model_cache)
        if not card:
            continue
        if selected_templates and selected_templates.get(card.template_key, True) is False:
            continue
        records.append(card)
    return records


def _card_rows(col, deck_label: str, include_subdecks: bool) -> list[tuple]:
    deck_ids = resolve_deck_ids(col, deck_label, include_subdecks)
    params: list[int] = []
    where = ""
    if deck_ids is not None:
        if not deck_ids:
            return []
        where = f"where c.did in ({_placeholders(deck_ids)})"
        params.extend(deck_ids)
    sql = (
        "select c.id, c.nid, c.did, c.ord, n.mid, n.flds, n.mod, c.ivl, c.queue, c.type "
        "from cards c join notes n on n.id = c.nid "
        f"{where} "
        "order by n.id, c.ord"
    )
    return list(col.db.all(sql, *params))


def _card_record_from_row(col, row: tuple, model_cache: dict[int, Any]) -> CardRecord | None:
    (
        card_id,
        note_id,
        deck_id,
        ordinal,
        note_type_id,
        raw_fields,
        note_modified,
        interval,
        queue,
        card_type,
    ) = row
    note_type_id = int(note_type_id)
    model = model_cache.get(note_type_id)
    if model is None:
        model = col.models.get(note_type_id)
        model_cache[note_type_id] = model
    if not model:
        return None
    templates = model.get("tmpls", [])
    if int(ordinal) >= len(templates):
        return None
    template_name = str(templates[int(ordinal)].get("name", f"Card {int(ordinal) + 1}"))
    return CardRecord(
        card_id=int(card_id),
        note_id=int(note_id),
        deck_id=int(deck_id),
        ordinal=int(ordinal),
        note_type_id=note_type_id,
        raw_fields=str(raw_fields),
        note_type_name=str(model.get("name", "")),
        field_names=tuple(field["name"] for field in model.get("flds", [])),
        template_name=template_name,
        template_key=template_key(note_type_id, int(ordinal)),
        deck_name=_deck_name(col, int(deck_id)),
        interval=int(interval),
        queue=int(queue),
        card_type=int(card_type),
        note_modified_timestamp_ms=int(note_modified) * 1000
        if note_modified is not None
        else None,
    )


def _review_events_by_card(
    col, card_ids: list[int], selected_cards: list[CardRecord]
) -> dict[int, list[ReviewEvent]]:
    card_by_id = {card.card_id: card for card in selected_cards}
    events: dict[int, list[ReviewEvent]] = {card_id: [] for card_id in card_ids}
    for chunk in _chunks(card_ids, 900):
        sql = (
            "select r.id, r.cid, c.nid, r.ease, r.ivl, r.lastIvl, r.time, r.type "
            "from revlog r join cards c on c.id = r.cid "
            f"where r.cid in ({_placeholders(chunk)}) "
            "order by r.id"
        )
        for row in col.db.all(sql, *chunk):
            timestamp_ms, card_id, note_id, ease, interval, last_interval, response_time, review_type = row
            card = card_by_id.get(int(card_id))
            if not card:
                continue
            events.setdefault(int(card_id), []).append(
                ReviewEvent(
                    timestamp_ms=int(timestamp_ms),
                    card_id=int(card_id),
                    note_id=int(note_id),
                    template_name=card.template_name,
                    rating=int(ease),
                    interval=int(interval),
                    previous_interval=int(last_interval),
                    response_time_ms=int(response_time),
                    review_type=int(review_type),
                )
            )
    return events


def _raw_entries_from_cards(
    *,
    selected_cards: list[CardRecord],
    events_by_card: dict[int, list[ReviewEvent]],
    field_mappings: dict[str, Any],
    aggregation_mode: str,
    config: dict[str, Any],
    profile: str,
) -> tuple[list[RawEntry], int, int]:
    mapping_cache: dict[int, NoteTypeFieldMapping] = {}
    note_cards: dict[int, list[CardRecord]] = {}
    skipped_unmapped: set[int] = set()
    skipped_empty: set[int] = set()

    for card in selected_cards:
        mapping = mapping_cache.get(card.note_type_id)
        if mapping is None:
            mapping = mapping_from_config(
                card.note_type_id,
                card.note_type_name,
                list(card.field_names),
                field_mappings,
            )
            mapping_cache[card.note_type_id] = mapping
        if not mapping.include or not mapping.word_field:
            skipped_unmapped.add(card.note_id)
            continue
        raw_word = field_value(card.raw_fields, list(card.field_names), mapping.word_field)
        word = clean_field(raw_word)
        if not word:
            skipped_empty.add(card.note_id)
            continue
        note_cards.setdefault(card.note_id, []).append(card)

    raw_entries: list[RawEntry] = []
    if aggregation_mode == "card":
        for cards in note_cards.values():
            for card in cards:
                raw_entries.append(
                    _raw_entry_for_cards(
                        [card],
                        events_by_card,
                        field_mappings,
                        config,
                        profile,
                        "card",
                    )
                )
    else:
        for cards in note_cards.values():
            raw_entries.append(
                _raw_entry_for_cards(
                    cards,
                    events_by_card,
                    field_mappings,
                    config,
                    profile,
                    "note",
                )
            )

    return raw_entries, len(skipped_unmapped), len(skipped_empty)


def _raw_entry_for_cards(
    cards: list[CardRecord],
    events_by_card: dict[int, list[ReviewEvent]],
    field_mappings: dict[str, Any],
    config: dict[str, Any],
    profile: str,
    mode: str,
) -> RawEntry:
    first = cards[0]
    mapping = mapping_from_config(
        first.note_type_id,
        first.note_type_name,
        list(first.field_names),
        field_mappings,
    )
    word = clean_field(field_value(first.raw_fields, list(first.field_names), mapping.word_field))
    meaning = clean_field(
        field_value(first.raw_fields, list(first.field_names), mapping.meaning_field)
    )
    card_ids = tuple(card.card_id for card in cards)
    note_ids = tuple(sorted({card.note_id for card in cards}))
    template_names = tuple(dict.fromkeys(card.template_name for card in cards))
    deck_names = tuple(dict.fromkeys(card.deck_name for card in cards if card.deck_name))
    events: list[ReviewEvent] = []
    for card in cards:
        events.extend(events_by_card.get(card.card_id, []))

    entry_id = note_ids[0] if mode == "note" else card_ids[0]
    excluded = is_excluded(config, profile, mode, entry_id)
    key = f"{mode}:{entry_id}"
    return RawEntry(
        source=EntrySource(
            note_ids=note_ids,
            card_ids=card_ids,
            note_type=first.note_type_name,
            template_names=template_names,
            word=word,
            meaning=meaning,
            deck_names=deck_names,
        ),
        events=tuple(events),
        exclusion_key=key,
        permanently_excluded=excluded,
        source_notes=_source_notes_for_cards(cards),
        source_cards=_source_cards_for_cards(cards),
    )


def _source_notes_for_cards(cards: list[CardRecord]) -> tuple[SourceNote, ...]:
    by_note: dict[int, list[CardRecord]] = {}
    for card in cards:
        by_note.setdefault(card.note_id, []).append(card)

    notes: list[SourceNote] = []
    for note_id in sorted(by_note):
        note_cards = by_note[note_id]
        first = note_cards[0]
        values = str(first.raw_fields).split("\x1f")
        fields = tuple(
            SourceField(
                name=name,
                value=clean_field(values[index] if index < len(values) else ""),
            )
            for index, name in enumerate(first.field_names)
        )
        notes.append(
            SourceNote(
                note_id=note_id,
                deck_names=tuple(
                    dict.fromkeys(card.deck_name for card in note_cards if card.deck_name)
                ),
                note_type_id=first.note_type_id,
                note_type_name=first.note_type_name,
                fields=fields,
                card_ids=tuple(card.card_id for card in note_cards),
                template_names=tuple(dict.fromkeys(card.template_name for card in note_cards)),
                created_timestamp_ms=note_id,
                modified_timestamp_ms=first.note_modified_timestamp_ms,
            )
        )
    return tuple(notes)


def _source_cards_for_cards(cards: list[CardRecord]) -> tuple[SourceCard, ...]:
    return tuple(
        SourceCard(
            card_id=card.card_id,
            note_id=card.note_id,
            deck_id=card.deck_id,
            deck_name=card.deck_name,
            note_type_id=card.note_type_id,
            note_type_name=card.note_type_name,
            template_name=card.template_name,
            interval=card.interval,
            queue=card.queue,
            card_type=card.card_type,
        )
        for card in cards
    )


def _deck_name(col, deck_id: int) -> str:
    try:
        deck = col.decks.get(deck_id)
    except Exception:
        deck = None
    if isinstance(deck, dict):
        return str(deck.get("name", deck_id))
    name = getattr(deck, "name", "")
    return str(name or deck_id)


def stale_exclusion_ids(col, config: dict[str, Any], profile: str) -> dict[str, list[int]]:
    data = profile_exclusions(config, profile)
    stale: dict[str, list[int]] = {"notes": [], "cards": []}
    for bucket, table in [("notes", "notes"), ("cards", "cards")]:
        for raw_id in list(data.get(bucket, {})):
            exists = col.db.scalar(f"select 1 from {table} where id = ?", int(raw_id))
            if not exists:
                stale[bucket].append(int(raw_id))
    return stale


def remove_stale_exclusions(col, config: dict[str, Any], profile: str) -> int:
    stale = stale_exclusion_ids(col, config, profile)
    data = profile_exclusions(config, profile)
    count = 0
    for bucket, ids in stale.items():
        for entry_id in ids:
            if data.get(bucket, {}).pop(str(entry_id), None) is not None:
                count += 1
    return count


def _placeholders(values: Iterable[Any]) -> str:
    return ",".join("?" for _ in values)


def _chunks(values: list[int], size: int):
    for start in range(0, len(values), size):
        yield values[start : start + size]
