from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from aqt.qt import (
    QAbstractTableModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
)

from .models import RATING_LABELS, ResultEntry
from .text_cleaning import is_rtl_text


SORT_ROLE = Qt.ItemDataRole.UserRole + 1


@dataclass(frozen=True)
class Column:
    key: str
    title: str
    default_visible: bool = True
    numeric: bool = False
    default_width: int = 100


COLUMNS = [
    Column("include", "Include", default_width=70),
    Column("word", "Word", default_width=180),
    Column("meaning", "Meaning", default_width=220),
    Column("why_included", "Why Included", default_width=220),
    Column("weakest_direction", "Weakest Direction", default_width=150),
    Column("deck", "Deck", False, False, 160),
    Column("source", "Source", False, False, 180),
    Column("status", "Status", default_width=110),
    Column("again", "Again", numeric=True, default_width=70),
    Column("hard", "Hard", numeric=True, default_width=70),
    Column("good", "Good", numeric=True, default_width=70),
    Column("easy", "Easy", numeric=True, default_width=70),
    Column("window_reviews", "Window Reviews", False, True, 125),
    Column("lifetime_reviews", "Lifetime Reviews", False, True, 125),
    Column("difficulty_rate", "Difficulty %", False, True, 105),
    Column("current_streak", "Good/Easy Streak", numeric=True, default_width=125),
    Column("recovery_days", "Recovery Days", False, True, 115),
    Column("latest_rating", "Last Rating", False, False, 105),
    Column("last_difficulty", "Last Difficulty", numeric=True, default_width=130),
    Column("days_since_difficulty", "Days Since Difficulty", False, True, 150),
    Column("window_review_days", "Window Review Days", False, True, 150),
    Column("note_type", "Note Type", False, False, 150),
    Column("card_template", "Card Template", False, False, 180),
    Column("card_count", "Card Count", False, True, 95),
    Column("note_id", "Note ID", False, True, 110),
    Column("card_id", "Card ID", False, True, 130),
]


class ResultsModel(QAbstractTableModel):
    def __init__(self, entries: list[ResultEntry] | None = None, parent=None) -> None:
        super().__init__(parent)
        self.entries: list[ResultEntry] = entries or []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.entries)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section].title
        return str(section + 1)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        entry = self.entries[index.row()]
        column = COLUMNS[index.column()]

        if column.key == "include":
            if role == Qt.ItemDataRole.CheckStateRole:
                return Qt.CheckState.Checked if entry.included else Qt.CheckState.Unchecked
            if role == SORT_ROLE:
                return int(entry.included)
            return None

        value = self._value(entry, column.key)
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return self._display_value(column.key, value)
        if role == SORT_ROLE:
            return self._sort_value(column.key, value)
        if role == Qt.ItemDataRole.ToolTipRole:
            if column.key in {"status", "why_included"} and entry.detailed_match_reason:
                return entry.detailed_match_reason
            return str(value)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if column.numeric:
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if column.key == "word" and is_rtl_text(str(value)):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        return None

    def setData(self, index: QModelIndex, value, role=Qt.ItemDataRole.EditRole) -> bool:
        if not index.isValid() or COLUMNS[index.column()].key != "include":
            return False
        if role == Qt.ItemDataRole.CheckStateRole:
            actual = getattr(value, "value", value)
            checked = getattr(Qt.CheckState.Checked, "value", Qt.CheckState.Checked)
            self.entries[index.row()].included = actual == checked
            self.dataChanged.emit(index, index, [role])
            return True
        return False

    def flags(self, index: QModelIndex):
        flags = super().flags(index)
        if index.isValid() and COLUMNS[index.column()].key == "include":
            flags |= Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable
        return flags

    def set_entries(self, entries: list[ResultEntry]) -> None:
        self.beginResetModel()
        self.entries = entries
        self.endResetModel()

    def entry_at(self, row: int) -> ResultEntry | None:
        if 0 <= row < len(self.entries):
            return self.entries[row]
        return None

    def remove_entry(self, entry: ResultEntry) -> None:
        try:
            row = self.entries.index(entry)
        except ValueError:
            return
        self.beginRemoveRows(QModelIndex(), row, row)
        self.entries.pop(row)
        self.endRemoveRows()

    def _value(self, entry: ResultEntry, key: str) -> Any:
        source = entry.source
        metrics = entry.metrics
        values = {
            "word": source.word,
            "meaning": source.meaning,
            "why_included": entry.short_match_reason,
            "weakest_direction": entry.weakest_direction,
            "deck": source.deck_display,
            "source": _source_display(entry),
            "status": metrics.status,
            "again": metrics.window_again,
            "hard": metrics.window_hard,
            "good": metrics.window_good,
            "easy": metrics.window_easy,
            "window_reviews": metrics.window_total,
            "lifetime_reviews": metrics.lifetime_total,
            "difficulty_rate": metrics.difficulty_rate,
            "current_streak": metrics.current_success_streak,
            "recovery_days": metrics.recovery_days,
            "latest_rating": metrics.latest_rating,
            "last_difficulty": metrics.last_difficulty_timestamp,
            "days_since_difficulty": metrics.days_since_difficulty,
            "window_review_days": metrics.window_review_days,
            "note_type": source.note_type,
            "card_template": source.template_display,
            "card_count": source.card_count,
            "note_id": source.note_id_display,
            "card_id": source.card_id_display,
        }
        return values[key]

    def _display_value(self, key: str, value: Any) -> str:
        if value is None:
            return ""
        if key == "difficulty_rate":
            return f"{value * 100:.0f}%"
        if key == "latest_rating":
            return RATING_LABELS.get(value, "")
        if key == "last_difficulty":
            return _date_label(value)
        return str(value)

    def _sort_value(self, key: str, value: Any) -> Any:
        if value is None:
            return -1
        if key == "latest_rating":
            return int(value)
        if key == "status":
            return entry_status_rank(str(value))
        return value


class ResultsFilterProxy(QSortFilterProxyModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.search_text = ""
        self.setSortRole(SORT_ROLE)

    def set_search_text(self, text: str) -> None:
        self.search_text = text.casefold().strip()
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        if not self.search_text:
            return True
        model = self.sourceModel()
        if model is None:
            return True
        entry = model.entry_at(source_row)
        if entry is None:
            return False
        haystack = " ".join(
            [
                entry.source.word,
                entry.source.meaning,
                entry.short_match_reason,
                entry.detailed_match_reason,
                entry.weakest_direction,
                entry.source.deck_display,
                entry.metrics.status,
                entry.source.note_type,
                entry.source.template_display,
                entry.source.note_id_display,
                entry.source.card_id_display,
            ]
        ).casefold()
        return self.search_text in haystack

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        left_value = left.data(SORT_ROLE)
        right_value = right.data(SORT_ROLE)
        return left_value < right_value


def entry_status_rank(status: str) -> int:
    return {
        "Still Difficult": 0,
        "Improving": 1,
        "Recovered": 2,
        "Stable": 3,
        "No Difficulty Evidence": 4,
    }.get(status, 9)


def _date_label(timestamp_ms: int | None) -> str:
    if timestamp_ms is None:
        return ""
    return datetime.fromtimestamp(timestamp_ms / 1000).strftime("%Y-%m-%d")


def _source_display(entry: ResultEntry) -> str:
    if entry.source_notes and entry.source_cards:
        return f"{len(entry.source_notes)} note(s), {len(entry.source_cards)} card(s)"
    return f"{entry.source.note_id_display} / {entry.source.card_id_display}"
