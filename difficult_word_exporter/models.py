from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


RATING_AGAIN = 1
RATING_HARD = 2
RATING_GOOD = 3
RATING_EASY = 4

RATING_LABELS = {
    RATING_AGAIN: "Again",
    RATING_HARD: "Hard",
    RATING_GOOD: "Good",
    RATING_EASY: "Easy",
}

REVIEW_TYPE_LABELS = {
    0: "Learning",
    1: "Review",
    2: "Relearning",
    3: "Filtered/Cram",
}

STATUS_NO_DIFFICULTY = "No Difficulty Evidence"
STATUS_STILL_DIFFICULT = "Still Difficult"
STATUS_IMPROVING = "Improving"
STATUS_RECOVERED = "Recovered"
STATUS_STABLE = "Stable"

STATUSES = [
    STATUS_STILL_DIFFICULT,
    STATUS_IMPROVING,
    STATUS_RECOVERED,
    STATUS_STABLE,
]


@dataclass(frozen=True)
class ReviewEvent:
    timestamp_ms: int
    card_id: int
    note_id: int
    template_name: str
    rating: int
    interval: int
    previous_interval: int
    response_time_ms: int
    review_type: int


@dataclass(frozen=True)
class EntrySource:
    note_ids: tuple[int, ...]
    card_ids: tuple[int, ...]
    note_type: str
    template_names: tuple[str, ...]
    word: str
    meaning: str = ""
    deck_names: tuple[str, ...] = ()

    @property
    def note_id_display(self) -> str:
        return ", ".join(str(x) for x in self.note_ids)

    @property
    def card_id_display(self) -> str:
        return ", ".join(str(x) for x in self.card_ids)

    @property
    def template_display(self) -> str:
        return ", ".join(self.template_names)

    @property
    def deck_display(self) -> str:
        return ", ".join(self.deck_names)

    @property
    def card_count(self) -> int:
        return len(self.card_ids)


@dataclass(frozen=True)
class SourceField:
    name: str
    value: str


@dataclass(frozen=True)
class SourceNote:
    note_id: int
    deck_names: tuple[str, ...]
    note_type_id: int
    note_type_name: str
    fields: tuple[SourceField, ...]
    card_ids: tuple[int, ...]
    template_names: tuple[str, ...]
    created_timestamp_ms: int | None = None
    modified_timestamp_ms: int | None = None

    @property
    def deck_display(self) -> str:
        return ", ".join(self.deck_names)

    @property
    def card_id_display(self) -> str:
        return ", ".join(str(card_id) for card_id in self.card_ids)

    @property
    def template_display(self) -> str:
        return ", ".join(self.template_names)


@dataclass(frozen=True)
class SourceCard:
    card_id: int
    note_id: int
    deck_id: int
    deck_name: str
    note_type_id: int
    note_type_name: str
    template_name: str
    interval: int = 0
    queue: int = 0
    card_type: int = 0

    @property
    def state_label(self) -> str:
        return CARD_QUEUE_LABELS.get(self.queue, f"Queue {self.queue}")


@dataclass(frozen=True)
class TemplateMetrics:
    template_name: str
    window_again: int = 0
    window_hard: int = 0
    window_good: int = 0
    window_easy: int = 0
    window_total: int = 0
    lifetime_total: int = 0
    difficulty_rate: float = 0.0
    current_success_streak: int = 0
    latest_rating: int | None = None
    latest_again_timestamp: int | None = None
    latest_hard_timestamp: int | None = None
    latest_difficulty_timestamp: int | None = None

    @property
    def difficulty_count(self) -> int:
        return self.window_again + self.window_hard


@dataclass(frozen=True)
class EntryMetrics:
    window_again: int = 0
    window_hard: int = 0
    window_good: int = 0
    window_easy: int = 0
    window_total: int = 0
    window_review_days: int = 0
    lifetime_total: int = 0
    difficulty_rate: float = 0.0
    current_success_streak: int = 0
    recovery_days: int = 0
    latest_rating: int | None = None
    last_difficulty_timestamp: int | None = None
    days_since_difficulty: int | None = None
    previous_success_streak: int = 0
    previous_success_days: int = 0
    status: str = STATUS_NO_DIFFICULTY
    latest_again_timestamp: int | None = None
    latest_difficulty_timestamp: int | None = None

    @property
    def difficulty_count(self) -> int:
        return self.window_again + self.window_hard


@dataclass
class ResultEntry:
    source: EntrySource
    metrics: EntryMetrics
    events: list[ReviewEvent] = field(default_factory=list)
    included: bool = True
    permanently_excluded: bool = False
    exclusion_key: str = ""
    source_notes: tuple[SourceNote, ...] = ()
    source_cards: tuple[SourceCard, ...] = ()
    short_match_reason: str = ""
    detailed_match_reason: str = ""
    template_breakdown: tuple[TemplateMetrics, ...] = ()
    weakest_direction: str = ""

    def sort_value(self, name: str) -> Any:
        m = self.metrics
        if name == "status_rank":
            return {
                STATUS_STILL_DIFFICULT: 0,
                STATUS_IMPROVING: 1,
                STATUS_RECOVERED: 2,
                STATUS_STABLE: 3,
                STATUS_NO_DIFFICULTY: 4,
            }.get(m.status, 9)
        return getattr(m, name)


@dataclass(frozen=True)
class RawEntry:
    source: EntrySource
    events: tuple[ReviewEvent, ...]
    exclusion_key: str = ""
    permanently_excluded: bool = False
    source_notes: tuple[SourceNote, ...] = ()
    source_cards: tuple[SourceCard, ...] = ()


CARD_QUEUE_LABELS = {
    -3: "User buried",
    -2: "Scheduler buried",
    -1: "Suspended",
    0: "New",
    1: "Learning",
    2: "Review",
    3: "Day learning",
    4: "Preview",
}


@dataclass(frozen=True)
class WindowBounds:
    start_ms: int | None
    end_ms: int | None
    label: str = "All time"

    def contains(self, timestamp_ms: int) -> bool:
        if self.start_ms is not None and timestamp_ms < self.start_ms:
            return False
        if self.end_ms is not None and timestamp_ms > self.end_ms:
            return False
        return True


@dataclass(frozen=True)
class AnalysisSummary:
    skipped_unmapped_notes: int = 0
    skipped_empty_words: int = 0
    cards_in_scope: int = 0
    raw_entries: int = 0
    matching_before_limit: int = 0
    shown_results: int = 0
    stale_exclusions: int = 0


@dataclass(frozen=True)
class AnalysisOutput:
    results: tuple[ResultEntry, ...]
    summary: AnalysisSummary
    warning: str = ""
