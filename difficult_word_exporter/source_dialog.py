from __future__ import annotations

from datetime import datetime
from typing import Callable

from aqt.qt import *

from .exporters import source_information
from .models import ResultEntry, SourceNote


class SourceNoteDialog(QDialog):
    def __init__(
        self,
        parent,
        entry: ResultEntry,
        *,
        open_browser_callback: Callable[[ResultEntry, SourceNote | None], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.entry = entry
        self.open_browser_callback = open_browser_callback
        self.setWindowTitle(f"Source Note - {entry.source.word}")
        self.resize(920, 680)

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.note_combo = QComboBox()
        for note in entry.source_notes:
            label = f"{note.note_type_name} | {note.deck_display} | {note.note_id}"
            self.note_combo.addItem(label, note.note_id)
        if not entry.source_notes:
            self.note_combo.addItem("No source note metadata available", None)
        top.addWidget(QLabel("Source note"))
        top.addWidget(self.note_combo, 1)
        layout.addLayout(top)

        self.summary = QPlainTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setMaximumHeight(120)
        layout.addWidget(self.summary)

        splitter = QSplitter(Qt.Orientation.Vertical)
        layout.addWidget(splitter, 1)

        fields_widget = QWidget()
        fields_layout = QVBoxLayout(fields_widget)
        fields_layout.setContentsMargins(0, 0, 0, 0)
        fields_layout.addWidget(QLabel("Fields"))
        self.fields_table = QTableWidget(0, 2)
        self.fields_table.setHorizontalHeaderLabels(["Field", "Value"])
        self.fields_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.fields_table.setWordWrap(True)
        self.fields_table.horizontalHeader().setStretchLastSection(True)
        fields_layout.addWidget(self.fields_table, 1)
        splitter.addWidget(fields_widget)

        lower = QWidget()
        lower_layout = QVBoxLayout(lower)
        lower_layout.setContentsMargins(0, 0, 0, 0)
        lower_layout.addWidget(QLabel("Cards"))
        self.cards_table = QTableWidget(0, 7)
        self.cards_table.setHorizontalHeaderLabels(
            ["Card ID", "Template", "Deck", "State", "Interval", "Note Type", "Note ID"]
        )
        self.cards_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.cards_table.horizontalHeader().setStretchLastSection(True)
        lower_layout.addWidget(self.cards_table, 1)

        lower_layout.addWidget(QLabel("Template Breakdown"))
        self.breakdown_table = QTableWidget(0, 8)
        self.breakdown_table.setHorizontalHeaderLabels(
            [
                "Template",
                "Again",
                "Hard",
                "Good",
                "Easy",
                "Window Reviews",
                "Lifetime Reviews",
                "Difficulty %",
            ]
        )
        self.breakdown_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lower_layout.addWidget(self.breakdown_table, 1)
        splitter.addWidget(lower)
        splitter.setSizes([300, 300])

        button_row = QHBoxLayout()
        self.browser_button = QPushButton("Open Source in Anki Browser")
        self.browser_button.clicked.connect(self._open_browser)
        self.copy_button = QPushButton("Copy Source Information")
        self.copy_button.clicked.connect(self._copy_source)
        button_row.addWidget(self.browser_button)
        button_row.addWidget(self.copy_button)
        button_row.addStretch(1)
        layout.addLayout(button_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.note_combo.currentIndexChanged.connect(self._populate)
        self._populate()

    def current_note(self) -> SourceNote | None:
        note_id = self.note_combo.currentData()
        for note in self.entry.source_notes:
            if note.note_id == note_id:
                return note
        return self.entry.source_notes[0] if self.entry.source_notes else None

    def _populate(self) -> None:
        note = self.current_note()
        self.summary.setPlainText(self._summary_text(note))
        self._populate_fields(note)
        self._populate_cards(note)
        self._populate_breakdown()

    def _summary_text(self, note: SourceNote | None) -> str:
        lines = [
            f"Word: {self.entry.source.word}",
            f"Meaning: {self.entry.source.meaning}",
            f"Why included: {self.entry.detailed_match_reason or self.entry.short_match_reason}",
            f"Weakest direction: {self.entry.weakest_direction}",
        ]
        if note:
            lines.extend(
                [
                    f"Deck: {note.deck_display}",
                    f"Note type: {note.note_type_name}",
                    f"Templates: {note.template_display}",
                    f"Created: {_date_label(note.created_timestamp_ms)}",
                    f"Modified: {_date_label(note.modified_timestamp_ms)}",
                ]
            )
        return "\n".join(lines)

    def _populate_fields(self, note: SourceNote | None) -> None:
        fields = note.fields if note else ()
        self.fields_table.setRowCount(len(fields))
        for row, field in enumerate(fields):
            self.fields_table.setItem(row, 0, QTableWidgetItem(field.name))
            self.fields_table.setItem(row, 1, QTableWidgetItem(field.value))
        self.fields_table.resizeRowsToContents()
        self.fields_table.resizeColumnsToContents()

    def _populate_cards(self, note: SourceNote | None) -> None:
        cards = [
            card
            for card in self.entry.source_cards
            if note is None or card.note_id == note.note_id
        ]
        self.cards_table.setRowCount(len(cards))
        for row, card in enumerate(cards):
            values = [
                str(card.card_id),
                card.template_name,
                card.deck_name,
                card.state_label,
                _format_interval(card.interval),
                card.note_type_name,
                str(card.note_id),
            ]
            for column, value in enumerate(values):
                self.cards_table.setItem(row, column, QTableWidgetItem(value))
        self.cards_table.resizeColumnsToContents()

    def _populate_breakdown(self) -> None:
        self.breakdown_table.setRowCount(len(self.entry.template_breakdown))
        for row, item in enumerate(self.entry.template_breakdown):
            values = [
                item.template_name,
                str(item.window_again),
                str(item.window_hard),
                str(item.window_good),
                str(item.window_easy),
                str(item.window_total),
                str(item.lifetime_total),
                f"{item.difficulty_rate:.0%}",
            ]
            for column, value in enumerate(values):
                self.breakdown_table.setItem(row, column, QTableWidgetItem(value))
        self.breakdown_table.resizeColumnsToContents()

    def _open_browser(self) -> None:
        if self.open_browser_callback:
            self.open_browser_callback(self.entry, self.current_note())

    def _copy_source(self) -> None:
        QApplication.clipboard().setText(source_information(self.entry, include_ids=True))


def _date_label(timestamp_ms: int | None) -> str:
    if timestamp_ms is None:
        return ""
    return datetime.fromtimestamp(timestamp_ms / 1000).strftime("%Y-%m-%d %H:%M")


def _format_interval(interval: int) -> str:
    if interval == 0:
        return "0"
    if interval < 0:
        seconds = abs(interval)
        if seconds < 60:
            return f"{seconds}s"
        minutes = seconds // 60
        if minutes < 60:
            return f"{minutes}m"
        return f"{minutes // 60}h"
    return f"{interval}d"
