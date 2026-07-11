from __future__ import annotations

from datetime import datetime

from aqt.qt import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .models import REVIEW_TYPE_LABELS, RATING_LABELS, ResultEntry, WindowBounds


class HistoryDialog(QDialog):
    def __init__(self, parent, entry: ResultEntry, window: WindowBounds) -> None:
        super().__init__(parent)
        self.entry = entry
        self.window = window
        self.setWindowTitle(f"Review History - {entry.source.word}")
        self.resize(900, 520)

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Show all history", "Show only difficulty-window history"])
        self.copy_button = QPushButton("Copy History")
        controls.addWidget(self.mode_combo)
        controls.addStretch(1)
        controls.addWidget(self.copy_button)
        layout.addLayout(controls)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            [
                "Date and time",
                "Rating",
                "Card Template",
                "Review Type",
                "Previous Interval",
                "New Interval",
                "Response Time",
            ]
        )
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table, 1)

        self.mode_combo.currentIndexChanged.connect(self.populate)
        self.copy_button.clicked.connect(self.copy_history)
        self.reason_text = QPlainTextEdit()
        self.reason_text.setReadOnly(True)
        self.reason_text.setMaximumHeight(92)
        self.reason_text.setPlainText(
            entry.detailed_match_reason or entry.short_match_reason
        )
        layout.addWidget(self.reason_text)

        self.populate()

        self.breakdown_label = QLabel("Template Breakdown")
        layout.addWidget(self.breakdown_label)
        self.breakdown_table = QTableWidget(0, 7)
        self.breakdown_table.setHorizontalHeaderLabels(
            [
                "Template",
                "Again",
                "Hard",
                "Good",
                "Easy",
                "Window Reviews",
                "Difficulty %",
            ]
        )
        self.breakdown_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.breakdown_table)
        self.populate_breakdown()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def visible_events(self):
        if self.mode_combo.currentIndex() == 0:
            return list(self.entry.events)
        return [event for event in self.entry.events if self.window.contains(event.timestamp_ms)]

    def populate(self) -> None:
        events = self.visible_events()
        self.table.setRowCount(len(events))
        for row, event in enumerate(events):
            values = [
                datetime.fromtimestamp(event.timestamp_ms / 1000).strftime("%Y-%m-%d %H:%M"),
                RATING_LABELS.get(event.rating, str(event.rating)),
                event.template_name,
                REVIEW_TYPE_LABELS.get(event.review_type, str(event.review_type)),
                _format_interval(event.previous_interval),
                _format_interval(event.interval),
                _format_response_time(event.response_time_ms),
            ]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()

    def copy_history(self) -> None:
        lines = []
        for event in self.visible_events():
            values = [
                datetime.fromtimestamp(event.timestamp_ms / 1000).strftime("%Y-%m-%d %H:%M"),
                RATING_LABELS.get(event.rating, str(event.rating)),
                event.template_name,
                REVIEW_TYPE_LABELS.get(event.review_type, str(event.review_type)),
                _format_interval(event.previous_interval),
                _format_interval(event.interval),
                _format_response_time(event.response_time_ms),
            ]
            lines.append(" | ".join(values))
        QApplication.clipboard().setText("\n".join(lines))

    def populate_breakdown(self) -> None:
        self.breakdown_table.setRowCount(len(self.entry.template_breakdown))
        for row, item in enumerate(self.entry.template_breakdown):
            values = [
                item.template_name,
                str(item.window_again),
                str(item.window_hard),
                str(item.window_good),
                str(item.window_easy),
                str(item.window_total),
                f"{item.difficulty_rate:.0%}",
            ]
            for column, value in enumerate(values):
                self.breakdown_table.setItem(row, column, QTableWidgetItem(value))
        self.breakdown_table.resizeColumnsToContents()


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


def _format_response_time(ms: int) -> str:
    return f"{ms / 1000:.1f}s"
