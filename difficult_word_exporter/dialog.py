from __future__ import annotations

from datetime import date
from pathlib import Path
import traceback
from typing import Any

from aqt.operations import QueryOp
from aqt.qt import *
from aqt.utils import showInfo, showWarning, tooltip

from .analysis import (
    AnalysisOptions,
    FilterSettings,
    Threshold,
    all_time_bounds,
    bounds_for_custom,
    bounds_for_last_days,
)
from .config import (
    ADDON_NAME,
    add_exclusion,
    clear_exclusions,
    merged_config,
    profile_exclusions,
    profile_name,
    remove_exclusion,
)
from .custom_presets import (
    custom_presets,
    delete_custom_preset,
    is_custom_preset_key,
    label_for_custom_preset,
    save_custom_preset,
    settings_for_custom_preset,
)
from .data_access import (
    ALL_DECKS,
    CURRENT_DECK,
    AnalysisRequest,
    analyze_collection,
    deck_choices,
    remove_stale_exclusions,
    scope_field_mappings,
    scope_templates,
)
from .exporters import (
    ChatGPTExportContext,
    chatgpt_text,
    copy_words,
    csv_text,
    default_csv_filename,
    default_txt_filename,
    detailed_tsv,
    source_information,
)
from .field_mapping import mapping_to_config
from .history_dialog import HistoryDialog
from .models import (
    AnalysisOutput,
    RATING_AGAIN,
    RATING_EASY,
    RATING_GOOD,
    RATING_HARD,
    REVIEW_TYPE_LABELS,
    STATUS_IMPROVING,
    STATUS_RECOVERED,
    STATUS_STABLE,
    STATUS_STILL_DIFFICULT,
    ResultEntry,
)
from .match_reasons import apply_match_reasons
from .presets import (
    PRESET_CUSTOM,
    PRESET_NEEDS_PRACTICE,
    PRESET_ORDER,
    PRESETS,
    apply_preset,
    key_for_label,
    label_for_key,
    preset_window_key,
)
from .results_model import COLUMNS, ResultsFilterProxy, ResultsModel
from .source_dialog import SourceNoteDialog


WINDOW_KEYS = {
    "Last 7 days": "last_7",
    "Last 30 days": "last_30",
    "Last 90 days": "last_90",
    "Last 180 days": "last_180",
    "All time": "all_time",
    "Custom dates": "custom",
}
WINDOW_LABELS = {value: key for key, value in WINDOW_KEYS.items()}

MIN_LEFT_WIDTH = 340
PREFERRED_LEFT_WIDTH = 375
MAX_LEFT_WIDTH = 500
MIN_RIGHT_WIDTH = 650
MIN_DIALOG_WIDTH = 1050
MIN_DIALOG_HEIGHT = 650
MAX_DIALOG_WIDTH = 1450
MAX_DIALOG_HEIGHT = 900


class DifficultWordExporterDialog(QDialog):
    def __init__(self, mw) -> None:
        super().__init__(mw)
        self.mw = mw
        self.profile = profile_name(mw)
        self.config = merged_config(mw.addonManager.getConfig(__package__))
        self._applying_preset = False
        self._last_window = all_time_bounds()
        self._last_output: AnalysisOutput | None = None
        self._active_custom_preset_key: str | None = None

        self.setWindowTitle(ADDON_NAME)
        self.setMinimumSize(MIN_DIALOG_WIDTH, MIN_DIALOG_HEIGHT)
        self._build_ui()
        self._load_config_into_ui()
        self._restore_window_state()
        self._update_selection_summary()

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(self.splitter, 1)

        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_scroll.setMinimumWidth(MIN_LEFT_WIDTH)
        left_scroll.setMaximumWidth(MAX_LEFT_WIDTH)
        left_scroll.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding
        )
        self.left_scroll = left_scroll
        left_panel = QWidget()
        left_panel.setMinimumWidth(MIN_LEFT_WIDTH)
        self.left_layout = QVBoxLayout(left_panel)
        self.left_layout.setContentsMargins(10, 10, 10, 10)
        self.left_layout.setSpacing(10)
        left_scroll.setWidget(left_panel)
        self.splitter.addWidget(left_scroll)

        self._build_scope_section()
        self._build_field_section()
        self._build_preset_section()
        self._build_window_section()
        self._build_review_type_section()
        self._build_advanced_section()

        self.analyze_button = QPushButton("Analyze")
        self.analyze_button.setShortcut("Alt+A")
        self.analyze_button.setToolTip("Analyze the selected deck scope. Shortcut: Alt+A")
        self.analyze_button.setMinimumHeight(34)
        self.analyze_button.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.analyze_button.clicked.connect(self._run_analysis)
        self.left_layout.addWidget(self.analyze_button)
        self.left_layout.addStretch(1)

        right_panel = QWidget()
        right_panel.setMinimumWidth(MIN_RIGHT_WIDTH)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(10, 8, 0, 8)
        right_layout.setSpacing(8)
        self.splitter.addWidget(right_panel)

        toolbar_layout = QHBoxLayout()
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Filter displayed results...")
        self.search_box.setAccessibleName("Filter displayed results")
        self.search_box.setToolTip("Filter the displayed rows without rerunning analysis. Shortcut: Ctrl+F")
        self.search_box.textChanged.connect(self._filter_results)
        toolbar_layout.addWidget(self.search_box, 1)

        self.columns_button = QPushButton("Columns")
        self.columns_button.setToolTip("Choose which result columns are visible.")
        self.columns_button.clicked.connect(self._show_column_menu_from_button)
        toolbar_layout.addWidget(self.columns_button)

        self.reset_layout_button = QPushButton("Reset Layout")
        self.reset_layout_button.setToolTip(
            "Restore a readable window size, panel width, and default columns."
        )
        self.reset_layout_button.clicked.connect(self._reset_layout)
        toolbar_layout.addWidget(self.reset_layout_button)
        right_layout.addLayout(toolbar_layout)

        selection_outer = QVBoxLayout()
        selection_outer.setSpacing(4)
        selection_rows = [QHBoxLayout(), QHBoxLayout()]
        selection_specs = [
            ("Select Visible", self._select_all_visible, "Select only rows currently visible after search filtering."),
            ("Clear Visible", self._deselect_all_visible, "Clear only rows currently visible after search filtering."),
            ("Invert Visible", self._invert_visible, "Invert Include for rows currently visible after search filtering."),
            ("Select All", self._select_all_results, "Select every result, including rows hidden by search."),
            ("Clear All", self._deselect_all_results, "Clear every result, including rows hidden by search."),
        ]
        for item_index, (label, slot, tip) in enumerate(selection_specs):
            button = QPushButton(label)
            button.setToolTip(tip)
            button.setMinimumWidth(110)
            button.clicked.connect(slot)
            selection_rows[0 if item_index < 3 else 1].addWidget(button)
        for row in selection_rows:
            row.addStretch(1)
            selection_outer.addLayout(row)
        right_layout.addLayout(selection_outer)

        self.model = ResultsModel([])
        self.proxy = ResultsFilterProxy(self)
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setWordWrap(False)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.setAccessibleName("Difficult word results")
        self.table.doubleClicked.connect(self._view_history)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_result_context_menu)
        header = self.table.horizontalHeader()
        header.setSectionsMovable(True)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(48)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.horizontalHeader().setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.table.horizontalHeader().customContextMenuRequested.connect(
            self._show_column_menu
        )
        right_layout.addWidget(self.table, 1)

        self.empty_state = QWidget()
        empty_layout = QVBoxLayout(self.empty_state)
        self.empty_label = QLabel("No words matched the current filters.")
        self.empty_label.setWordWrap(True)
        empty_layout.addWidget(self.empty_label, 1)
        empty_buttons = QHBoxLayout()
        for label, slot in [
            ("Use Needs Practice Preset", lambda: self._set_preset(PRESET_NEEDS_PRACTICE)),
            ("Use Recent Again Preset", lambda: self._set_preset("recent_again")),
            ("Reset Filters", self._reset_filters),
        ]:
            button = QPushButton(label)
            button.clicked.connect(slot)
            empty_buttons.addWidget(button)
        empty_buttons.addStretch(1)
        empty_layout.addLayout(empty_buttons)
        self.empty_state.hide()
        right_layout.addWidget(self.empty_state)

        self.summary_label = QLabel("0 of 0 results selected")
        self.summary_label.setWordWrap(True)
        self.summary_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        right_layout.addWidget(self.summary_label)

        self.details_toggle = QToolButton()
        self.details_toggle.setText("Selected Result Details")
        self.details_toggle.setCheckable(True)
        self.details_toggle.setChecked(False)
        self.details_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.details_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.details_toggle.toggled.connect(self._toggle_details_panel)
        right_layout.addWidget(self.details_toggle)

        self.details_text = QPlainTextEdit()
        self.details_text.setReadOnly(True)
        self.details_text.setMaximumHeight(150)
        self.details_text.hide()
        right_layout.addWidget(self.details_text)
        self.table.selectionModel().selectionChanged.connect(
            lambda *_: self._update_details_panel()
        )

        management_layout = QHBoxLayout()
        for label, slot in [
            ("View History", self._view_history),
            ("Source...", self._show_source_menu_from_button),
            ("Manage Exclusions...", self._manage_exclusions),
        ]:
            button = QPushButton(label)
            button.clicked.connect(slot)
            management_layout.addWidget(button)
            if label == "Source...":
                self.source_button = button
        management_layout.addStretch(1)
        right_layout.addLayout(management_layout)

        export_layout = QHBoxLayout()
        export_layout.addWidget(QLabel("Export Detail"))
        self.export_detail_combo = QComboBox()
        self.export_detail_combo.addItem("Words Only", "words")
        self.export_detail_combo.addItem("Standard", "standard")
        self.export_detail_combo.addItem("Full Context", "full")
        self.export_detail_combo.setToolTip("Choose how much context Copy for ChatGPT includes.")
        export_layout.addWidget(self.export_detail_combo)
        self.include_source_ids_check = QCheckBox("Include source IDs")
        self.include_source_ids_check.setToolTip("Include note IDs and card IDs in full context exports.")
        export_layout.addWidget(self.include_source_ids_check)
        for label, slot in [
            ("Copy Words", self._copy_words),
            ("Copy Detailed", self._copy_detailed),
            ("Copy for ChatGPT", self._copy_chatgpt),
            ("Export TXT", self._export_txt),
            ("Export CSV", self._export_csv),
        ]:
            button = QPushButton(label)
            button.clicked.connect(slot)
            export_layout.addWidget(button)
        export_layout.addStretch(1)
        right_layout.addLayout(export_layout)

        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([PREFERRED_LEFT_WIDTH, 900])
        self.splitter.splitterMoved.connect(lambda *_: self._enforce_splitter_limits())

        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.search_box.setFocus)
        QShortcut(QKeySequence("Ctrl+Shift+C"), self, activated=self._copy_chatgpt)
        QShortcut(QKeySequence("Ctrl+E"), self, activated=self._export_csv)
        QShortcut(QKeySequence("Ctrl+C"), self.table, activated=self._copy_words)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._open_source_in_browser)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self._open_source_in_browser)

    def _build_scope_section(self) -> None:
        section, layout = self._section("Scope")
        self.deck_combo = QComboBox()
        self.deck_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.deck_combo.setMinimumContentsLength(18)
        self.deck_combo.setAccessibleName("Deck scope")
        for choice in deck_choices(self.mw.col):
            self.deck_combo.addItem(choice.label, choice.deck_id)
        self.include_subdecks = QCheckBox("Include subdecks")
        self.include_subdecks.setChecked(True)
        self.include_subdecks.setToolTip("Include decks nested under the selected deck.")

        self.by_note = QRadioButton("By note")
        self.by_note.setToolTip(
            "Combine review histories from all selected cards belonging to the same note."
        )
        self.by_card = QRadioButton("By card")
        self.by_card.setToolTip("Analyze each selected card independently.")
        self.by_note.setChecked(True)
        mode_group = QButtonGroup(self)
        mode_group.addButton(self.by_note)
        mode_group.addButton(self.by_card)

        self.template_button = QPushButton("Configure Card Templates...")
        self.template_button.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.template_button.setToolTip("Choose which card templates contribute reviews.")
        self.template_button.clicked.connect(self._configure_templates)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.addRow("Deck", self.deck_combo)
        form.addRow("", self.include_subdecks)
        form.addRow("", self.by_note)
        form.addRow("", self.by_card)
        form.addRow("", self.template_button)
        layout.addLayout(form)
        self.left_layout.addWidget(section)

    def _build_field_section(self) -> None:
        section, layout = self._section("Field Mapping")
        self.field_button = QPushButton("Configure Fields...")
        self.field_button.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.field_button.setToolTip("Map each note type to its Persian word field.")
        self.field_button.clicked.connect(self._configure_fields)
        self.field_warning = QLabel("Open Configure Fields to review word mappings.")
        self.field_warning.setWordWrap(True)
        layout.addWidget(self.field_button)
        layout.addWidget(self.field_warning)
        self.deck_combo.currentIndexChanged.connect(lambda *_: self._refresh_field_summary())
        self.include_subdecks.toggled.connect(lambda *_: self._refresh_field_summary())
        self.left_layout.addWidget(section)

    def _build_preset_section(self) -> None:
        section, layout = self._section("Preset")
        self.preset_combo = QComboBox()
        self.preset_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.preset_combo.setMinimumContentsLength(18)
        self._populate_preset_combo()
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        layout.addWidget(self.preset_combo)
        preset_buttons = QHBoxLayout()
        for label, slot, tip in [
            ("Save", self._save_custom_preset, "Save the current controls as a reusable preset."),
            ("Update", self._update_custom_preset, "Overwrite the last selected saved custom preset."),
            ("Delete", self._delete_custom_preset, "Delete the selected saved custom preset."),
            ("Manage...", self._manage_custom_presets, "Manage saved custom presets."),
        ]:
            button = QPushButton(label)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            preset_buttons.addWidget(button)
        layout.addLayout(preset_buttons)
        self.left_layout.addWidget(section)

    def _populate_preset_combo(self, selected_key: str | None = None) -> None:
        current = selected_key
        if hasattr(self, "preset_combo") and current is None:
            current = self.preset_combo.currentData()
        if not hasattr(self, "preset_combo"):
            return
        blocked = self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        for key in PRESET_ORDER:
            self.preset_combo.addItem(label_for_key(key), key)
        saved = custom_presets(self.config)
        if saved:
            self.preset_combo.insertSeparator(self.preset_combo.count())
            for key, payload in sorted(
                saved.items(), key=lambda item: str(item[1].get("label", "")).casefold()
            ):
                if is_custom_preset_key(key):
                    self.preset_combo.addItem(str(payload.get("label") or "Custom Preset"), key)
        if current:
            index = self.preset_combo.findData(current)
            if index >= 0:
                self.preset_combo.setCurrentIndex(index)
        self.preset_combo.blockSignals(blocked)

    def _build_window_section(self) -> None:
        section, layout = self._section("Difficulty Window")
        self.window_combo = QComboBox()
        self.window_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        for label, key in WINDOW_KEYS.items():
            self.window_combo.addItem(label, key)
        self.window_combo.currentIndexChanged.connect(self._on_window_changed)
        self.custom_start = QDateEdit()
        self.custom_start.setCalendarPopup(True)
        self.custom_start.setDate(QDate.currentDate().addDays(-29))
        self.custom_end = QDateEdit()
        self.custom_end.setCalendarPopup(True)
        self.custom_end.setDate(QDate.currentDate())
        self.custom_start.dateChanged.connect(self._mark_custom)
        self.custom_end.dateChanged.connect(self._mark_custom)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.addRow("Window", self.window_combo)
        form.addRow("Start", self.custom_start)
        form.addRow("End", self.custom_end)
        layout.addLayout(form)
        self.left_layout.addWidget(section)

    def _build_review_type_section(self) -> None:
        section, layout = self._section("Review Types")
        self.review_type_checks: dict[int, QCheckBox] = {}
        for review_type, label in REVIEW_TYPE_LABELS.items():
            box = QCheckBox(label)
            box.setChecked(True)
            box.setToolTip(
                "Unchecked review types do not contribute to counts, streaks, status, or qualification."
            )
            box.toggled.connect(self._mark_custom)
            self.review_type_checks[review_type] = box
            layout.addWidget(box)
        self.left_layout.addWidget(section)

    def _build_advanced_section(self) -> None:
        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("Advanced Filters")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setChecked(False)
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        self.left_layout.addWidget(self.advanced_toggle)

        self.advanced_body = QWidget()
        body = QVBoxLayout(self.advanced_body)
        self.threshold_controls: dict[str, tuple[QCheckBox, QAbstractSpinBox]] = {}
        count_box, count_form = self._form_section("Window thresholds")
        for key, label, maximum, decimals in [
            ("min_again", "Minimum Again", 5000, False),
            ("min_hard", "Minimum Hard", 5000, False),
            ("min_difficulty", "Minimum Again + Hard", 5000, False),
            ("min_good", "Minimum Good", 5000, False),
            ("min_easy", "Minimum Easy", 5000, False),
            ("min_total", "Minimum total reviews", 5000, False),
            ("min_review_days", "Minimum distinct review days", 5000, False),
            ("min_difficulty_rate", "Minimum difficulty rate", 1, True),
        ]:
            count_form.addRow(label, self._threshold_widget(key, maximum, decimals))
        self.match_all_radio = QRadioButton("Match all enabled count conditions")
        self.match_any_radio = QRadioButton("Match any enabled count condition")
        self.match_all_radio.setChecked(True)
        self.match_all_radio.toggled.connect(self._mark_custom)
        self.match_any_radio.toggled.connect(self._mark_custom)
        count_form.addRow("", self.match_all_radio)
        count_form.addRow("", self.match_any_radio)
        body.addWidget(count_box)

        status_box, status_layout = self._section("Current-status filters")
        self.status_checks: dict[str, QCheckBox] = {}
        for status in [
            STATUS_STILL_DIFFICULT,
            STATUS_IMPROVING,
            STATUS_RECOVERED,
            STATUS_STABLE,
        ]:
            box = QCheckBox(status)
            box.setChecked(True)
            box.toggled.connect(self._mark_custom)
            self.status_checks[status] = box
            status_layout.addWidget(box)
        body.addWidget(status_box)

        rating_box, rating_layout = self._section("Latest-rating filters")
        self.rating_checks: dict[int, QCheckBox] = {}
        for rating, label in [
            (RATING_AGAIN, "Again"),
            (RATING_HARD, "Hard"),
            (RATING_GOOD, "Good"),
            (RATING_EASY, "Easy"),
        ]:
            box = QCheckBox(label)
            box.setChecked(True)
            box.toggled.connect(self._mark_custom)
            self.rating_checks[rating] = box
            rating_layout.addWidget(box)
        body.addWidget(rating_box)

        recovery_box, recovery_form = self._form_section("Recovery filters")
        for key, label, maximum in [
            ("min_current_streak", "Minimum current Good/Easy streak", 5000),
            ("max_current_streak", "Maximum current Good/Easy streak", 5000),
            ("min_recovery_days", "Minimum recovery days", 5000),
            ("min_days_since_difficulty", "Minimum days since difficulty", 100000),
            ("max_days_since_difficulty", "Maximum days since difficulty", 100000),
            ("min_previous_streak", "Minimum previous Good/Easy streak", 5000),
            (
                "min_previous_success_days",
                "Minimum previous successful review days",
                5000,
            ),
        ]:
            recovery_form.addRow(label, self._threshold_widget(key, maximum, False))
        body.addWidget(recovery_box)

        limit_box, limit_form = self._form_section("Result limit")
        self.result_limit = QSpinBox()
        self.result_limit.setRange(1, 5000)
        self.result_limit.setValue(500)
        self.result_limit.valueChanged.connect(self._mark_custom)
        limit_form.addRow("Limit", self.result_limit)
        body.addWidget(limit_box)
        self.advanced_body.hide()
        self.left_layout.addWidget(self.advanced_body)

    def _section(self, title: str):
        section = QGroupBox(title)
        layout = QVBoxLayout(section)
        return section, layout

    def _form_section(self, title: str):
        section = QGroupBox(title)
        layout = QFormLayout(section)
        return section, layout

    def _threshold_widget(self, key: str, maximum: int, decimals: bool) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        enabled = QCheckBox()
        if decimals:
            spin = QDoubleSpinBox()
            spin.setRange(0, maximum)
            spin.setSingleStep(0.05)
            spin.setDecimals(2)
        else:
            spin = QSpinBox()
            spin.setRange(0, maximum)
        spin.setEnabled(False)
        enabled.toggled.connect(spin.setEnabled)
        enabled.toggled.connect(self._mark_custom)
        spin.valueChanged.connect(self._mark_custom)
        layout.addWidget(enabled)
        layout.addWidget(spin, 1)
        self.threshold_controls[key] = (enabled, spin)
        return row

    def _load_config_into_ui(self) -> None:
        self._applying_preset = True
        deck = self.config.get("last_selected_deck", CURRENT_DECK)
        index = self.deck_combo.findText(deck)
        if index >= 0:
            self.deck_combo.setCurrentIndex(index)
        self.include_subdecks.setChecked(bool(self.config.get("include_subdecks", True)))
        if self.config.get("aggregation_mode") == "card":
            self.by_card.setChecked(True)
        else:
            self.by_note.setChecked(True)

        preset = str(self.config.get("last_selected_preset", PRESET_NEEDS_PRACTICE))
        if preset not in PRESET_ORDER and not is_custom_preset_key(preset):
            preset = PRESET_NEEDS_PRACTICE
        self._applying_preset = False
        self._set_preset(preset, mark=False)
        self._applying_preset = True
        if preset == PRESET_CUSTOM:
            self._set_window_key(str(self.config.get("difficulty_window", "last_30")))
            self._load_advanced_filter_config(self.config.get("advanced_filters", {}))
        start = self.config.get("custom_start_date")
        end = self.config.get("custom_end_date")
        if start:
            self.custom_start.setDate(QDate.fromString(start, "yyyy-MM-dd"))
        if end:
            self.custom_end.setDate(QDate.fromString(end, "yyyy-MM-dd"))
        for review_type, box in self.review_type_checks.items():
            box.setChecked(bool(self.config.get("review_types", {}).get(str(review_type), True)))
        self.result_limit.setValue(int(self.config.get("result_limit", 500)))
        if is_custom_preset_key(preset):
            self._apply_saved_custom_preset(preset)
        self._set_combo_data(
            self.export_detail_combo,
            str(self.config.get("chatgpt_export_detail", "standard")),
        )
        self.include_source_ids_check.setChecked(
            bool(self.config.get("chatgpt_include_source_ids", False))
        )
        self._applying_preset = False
        self.advanced_toggle.setChecked(
            bool(self.config.get("advanced_filters_expanded", False))
        )
        self._on_window_changed()
        self._refresh_field_summary()
        self._restore_header_state()
        self._apply_column_visibility()
        self._apply_column_widths()

    def _restore_window_state(self) -> None:
        restored = False
        geometry = self.config.get("window_geometry")
        if geometry:
            try:
                restored = self.restoreGeometry(
                    QByteArray.fromBase64(geometry.encode("ascii"))
                )
            except Exception:
                restored = False
        if not restored or not self._window_geometry_is_usable():
            self._apply_default_window_geometry()
        else:
            self._clamp_to_available_screen()
        splitter_state = self.config.get("splitter_state")
        splitter_restored = False
        if splitter_state:
            try:
                splitter_restored = self.splitter.restoreState(
                    QByteArray.fromBase64(splitter_state.encode("ascii"))
                )
            except Exception:
                splitter_restored = False
        if not splitter_restored or not self._splitter_state_is_usable():
            self._reset_splitter_sizes()
        self._enforce_splitter_limits()

    def _save_config(self) -> None:
        self.config["responsive_ui_applied"] = True
        self.config["ui_layout_version"] = 2
        self.config["last_selected_deck"] = self.deck_combo.currentText()
        self.config["include_subdecks"] = self.include_subdecks.isChecked()
        self.config["aggregation_mode"] = "card" if self.by_card.isChecked() else "note"
        self.config["last_selected_preset"] = self.preset_combo.currentData()
        self.config["difficulty_window"] = self.window_combo.currentData() or WINDOW_KEYS[
            self.window_combo.currentText()
        ]
        self.config["custom_start_date"] = self.custom_start.date().toString("yyyy-MM-dd")
        self.config["custom_end_date"] = self.custom_end.date().toString("yyyy-MM-dd")
        self.config["review_types"] = {
            str(key): box.isChecked() for key, box in self.review_type_checks.items()
        }
        self.config["advanced_filters"] = self._advanced_filter_config()
        self.config["result_limit"] = self.result_limit.value()
        self.config["chatgpt_export_detail"] = self.export_detail_combo.currentData()
        self.config["chatgpt_include_source_ids"] = self.include_source_ids_check.isChecked()
        self.config["table_column_visibility"] = {
            column.key: not self.table.isColumnHidden(index)
            for index, column in enumerate(COLUMNS)
        }
        self.config["table_column_widths"] = {
            column.key: self.table.columnWidth(index)
            for index, column in enumerate(COLUMNS)
        }
        self.config["table_header_state"] = bytes(
            self.table.horizontalHeader().saveState().toBase64()
        ).decode("ascii")
        self.config["advanced_filters_expanded"] = self.advanced_toggle.isChecked()
        self.config["window_geometry"] = bytes(self.saveGeometry().toBase64()).decode("ascii")
        self.config["splitter_state"] = bytes(self.splitter.saveState().toBase64()).decode(
            "ascii"
        )
        self.mw.addonManager.writeConfig(__package__, self.config)

    def closeEvent(self, event) -> None:
        self._save_config()
        super().closeEvent(event)

    def accept(self) -> None:
        self._save_config()
        super().accept()

    def reject(self) -> None:
        self._save_config()
        super().reject()

    def _available_geometry(self) -> QRect:
        screen = self.screen() or QApplication.primaryScreen()
        if screen:
            return screen.availableGeometry()
        return QRect(0, 0, MAX_DIALOG_WIDTH, MAX_DIALOG_HEIGHT)

    def _apply_default_window_geometry(self) -> None:
        available = self._available_geometry()
        max_width = min(MAX_DIALOG_WIDTH, available.width())
        max_height = min(MAX_DIALOG_HEIGHT, available.height())
        min_width = min(MIN_DIALOG_WIDTH, max_width)
        min_height = min(MIN_DIALOG_HEIGHT, max_height)
        width = min(max_width, max(min_width, int(available.width() * 0.9)))
        height = min(max_height, max(min_height, int(available.height() * 0.9)))
        x = available.x() + max(0, (available.width() - width) // 2)
        y = available.y() + max(0, (available.height() - height) // 2)
        self.setGeometry(x, y, width, height)

    def _window_geometry_is_usable(self) -> bool:
        frame = self.frameGeometry()
        available = self._available_geometry()
        if frame.width() < MIN_DIALOG_WIDTH or frame.height() < MIN_DIALOG_HEIGHT:
            return False
        if frame.width() > available.width() * 1.15 or frame.height() > available.height() * 1.15:
            return False
        return available.intersects(frame)

    def _clamp_to_available_screen(self) -> None:
        available = self._available_geometry()
        width = min(max(self.width(), min(MIN_DIALOG_WIDTH, available.width())), available.width())
        height = min(max(self.height(), min(MIN_DIALOG_HEIGHT, available.height())), available.height())
        x = min(max(self.x(), available.left()), available.right() - width + 1)
        y = min(max(self.y(), available.top()), available.bottom() - height + 1)
        self.setGeometry(x, y, width, height)

    def _reset_splitter_sizes(self) -> None:
        right_width = max(MIN_RIGHT_WIDTH, self.width() - PREFERRED_LEFT_WIDTH - 32)
        self.splitter.setSizes([PREFERRED_LEFT_WIDTH, right_width])

    def _splitter_state_is_usable(self) -> bool:
        sizes = self.splitter.sizes()
        return len(sizes) >= 2 and sizes[0] >= MIN_LEFT_WIDTH and sizes[1] >= 400

    def _enforce_splitter_limits(self) -> None:
        sizes = self.splitter.sizes()
        if len(sizes) < 2:
            return
        left = sizes[0]
        right = sizes[1]
        if left < MIN_LEFT_WIDTH:
            delta = MIN_LEFT_WIDTH - left
            self.splitter.setSizes([MIN_LEFT_WIDTH, max(MIN_RIGHT_WIDTH, right - delta)])
        elif left > MAX_LEFT_WIDTH:
            delta = left - MAX_LEFT_WIDTH
            self.splitter.setSizes([MAX_LEFT_WIDTH, max(MIN_RIGHT_WIDTH, right + delta)])

    def _reset_layout(self) -> None:
        self.config["window_geometry"] = ""
        self.config["splitter_state"] = ""
        self.config["table_column_visibility"] = {}
        self.config["table_column_widths"] = {}
        self.config["table_header_state"] = ""
        self.config["advanced_filters_expanded"] = False
        self._apply_default_window_geometry()
        self._reset_splitter_sizes()
        self.advanced_toggle.setChecked(False)
        self._apply_default_columns()
        self._save_config()
        tooltip("Layout reset")

    def _toggle_advanced(self, checked: bool) -> None:
        self.advanced_toggle.setArrowType(
            Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow
        )
        self.advanced_body.setVisible(checked)

    def _on_preset_changed(self) -> None:
        if self._applying_preset:
            return
        key = self.preset_combo.currentData()
        if key in PRESETS:
            self._active_custom_preset_key = None
            self._apply_preset_controls(key)
        elif is_custom_preset_key(key):
            self._active_custom_preset_key = key
            self._apply_saved_custom_preset(key)

    def _set_preset(self, key: str, mark: bool = True) -> None:
        self._applying_preset = True
        index = self.preset_combo.findData(key)
        if index >= 0:
            self.preset_combo.setCurrentIndex(index)
        self._applying_preset = False
        if key in PRESETS:
            self._active_custom_preset_key = None
            self._apply_preset_controls(key)
        elif is_custom_preset_key(key):
            self._active_custom_preset_key = key
            self._apply_saved_custom_preset(key)
        if mark:
            self._save_config()

    def _apply_preset_controls(self, key: str) -> None:
        self._applying_preset = True
        window_key = preset_window_key(key)
        self._set_window_key(window_key)
        self._reset_thresholds()
        self._set_all_statuses(True)
        self._set_all_ratings(True)
        self.match_all_radio.setChecked(True)
        if key == "needs_practice":
            self._set_threshold("min_total", True, 2)
            self._set_statuses({STATUS_STILL_DIFFICULT, STATUS_IMPROVING})
        elif key == "recent_again":
            self._set_threshold("min_again", True, 1)
        elif key == "repeatedly_difficult":
            self._set_threshold("min_total", True, 5)
        elif key == "recovered":
            self._set_statuses({STATUS_RECOVERED, STATUS_STABLE})
        elif key == "stable_after_struggle":
            self._set_statuses({STATUS_STABLE})
        elif key == "forgotten_again":
            self._set_ratings({RATING_AGAIN, RATING_HARD})
            self._set_threshold("min_previous_streak", True, 3)
            self._set_threshold("min_previous_success_days", True, 2)
        self._applying_preset = False

    def _apply_saved_custom_preset(self, key: str) -> None:
        settings = settings_for_custom_preset(self.config, key)
        if not settings:
            return
        self._applying_preset = True
        deck = settings.get("deck")
        if deck:
            index = self.deck_combo.findText(str(deck))
            if index >= 0:
                self.deck_combo.setCurrentIndex(index)
        self.include_subdecks.setChecked(bool(settings.get("include_subdecks", True)))
        if settings.get("aggregation_mode") == "card":
            self.by_card.setChecked(True)
        else:
            self.by_note.setChecked(True)
        self._set_window_key(str(settings.get("difficulty_window", "last_30")))
        start = settings.get("custom_start_date")
        end = settings.get("custom_end_date")
        if start:
            self.custom_start.setDate(QDate.fromString(str(start), "yyyy-MM-dd"))
        if end:
            self.custom_end.setDate(QDate.fromString(str(end), "yyyy-MM-dd"))
        for review_type, box in self.review_type_checks.items():
            review_types = settings.get("review_types", {})
            box.setChecked(bool(review_types.get(str(review_type), True)))
        self._load_advanced_filter_config(settings.get("advanced_filters", {}))
        try:
            self.result_limit.setValue(int(settings.get("result_limit", 500)))
        except (TypeError, ValueError):
            self.result_limit.setValue(500)
        self.config["card_template_selections"] = dict(
            settings.get("card_template_selections", self.config.get("card_template_selections", {}))
        )
        self._applying_preset = False
        self._on_window_changed()

    def _current_preset_settings(self) -> dict[str, Any]:
        return {
            "deck": self.deck_combo.currentText(),
            "include_subdecks": self.include_subdecks.isChecked(),
            "aggregation_mode": "card" if self.by_card.isChecked() else "note",
            "card_template_selections": dict(self.config.get("card_template_selections", {})),
            "difficulty_window": self.window_combo.currentData()
            or WINDOW_KEYS[self.window_combo.currentText()],
            "custom_start_date": self.custom_start.date().toString("yyyy-MM-dd"),
            "custom_end_date": self.custom_end.date().toString("yyyy-MM-dd"),
            "review_types": {
                str(key): box.isChecked() for key, box in self.review_type_checks.items()
            },
            "advanced_filters": self._advanced_filter_config(),
            "result_limit": self.result_limit.value(),
        }

    def _advanced_filter_config(self) -> dict[str, Any]:
        thresholds: dict[str, Any] = {}
        for key, (enabled, spin) in self.threshold_controls.items():
            thresholds[key] = {
                "enabled": enabled.isChecked(),
                "value": spin.value(),
            }
        return {
            "thresholds": thresholds,
            "match_any_count_condition": self.match_any_radio.isChecked(),
            "statuses": [
                status for status, box in self.status_checks.items() if box.isChecked()
            ],
            "latest_ratings": [
                rating for rating, box in self.rating_checks.items() if box.isChecked()
            ],
        }

    def _load_advanced_filter_config(self, data: Any) -> None:
        if not isinstance(data, dict):
            data = {}
        thresholds = data.get("thresholds", {})
        for key, (enabled, spin) in self.threshold_controls.items():
            payload = thresholds.get(key, {}) if isinstance(thresholds, dict) else {}
            enabled.setChecked(bool(payload.get("enabled", False)))
            try:
                spin.setValue(payload.get("value", 0))
            except (TypeError, ValueError):
                spin.setValue(0)
        if data.get("match_any_count_condition"):
            self.match_any_radio.setChecked(True)
        else:
            self.match_all_radio.setChecked(True)
        statuses = data.get("statuses")
        if isinstance(statuses, list):
            selected_statuses = set(str(status) for status in statuses)
            for status, box in self.status_checks.items():
                box.setChecked(status in selected_statuses)
        ratings = data.get("latest_ratings")
        if isinstance(ratings, list):
            selected_ratings = {int(rating) for rating in ratings}
            for rating, box in self.rating_checks.items():
                box.setChecked(rating in selected_ratings)

    def _save_custom_preset(self) -> None:
        label, ok = QInputDialog.getText(self, "Save Custom Preset", "Preset name")
        if not ok:
            return
        label = label.strip()
        if not label:
            showWarning("Enter a preset name.", parent=self)
            return
        key = save_custom_preset(self.config, label, self._current_preset_settings())
        self._populate_preset_combo(key)
        self._active_custom_preset_key = key
        self._save_config()
        tooltip("Custom preset saved")

    def _update_custom_preset(self) -> None:
        key = self.preset_combo.currentData()
        if not is_custom_preset_key(key):
            key = self._active_custom_preset_key
        if not is_custom_preset_key(key):
            showInfo("Select a saved custom preset before updating.", parent=self)
            return
        label = label_for_custom_preset(self.config, key)
        save_custom_preset(self.config, label, self._current_preset_settings(), key=key)
        self._populate_preset_combo(key)
        self._save_config()
        tooltip("Custom preset updated")

    def _delete_custom_preset(self) -> None:
        key = self.preset_combo.currentData()
        if not is_custom_preset_key(key):
            key = self._active_custom_preset_key
        if not is_custom_preset_key(key):
            showInfo("Select a saved custom preset before deleting.", parent=self)
            return
        label = label_for_custom_preset(self.config, key)
        result = QMessageBox.question(
            self,
            "Delete Custom Preset",
            f"Delete '{label}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        delete_custom_preset(self.config, key)
        self._active_custom_preset_key = None
        self._populate_preset_combo(PRESET_CUSTOM)
        self._save_config()
        tooltip("Custom preset deleted")

    def _manage_custom_presets(self) -> None:
        dialog = CustomPresetsDialog(self, self.config)
        if dialog.exec():
            selected = self.preset_combo.currentData()
            if is_custom_preset_key(selected) and selected not in custom_presets(self.config):
                selected = PRESET_CUSTOM
                self._active_custom_preset_key = None
            self._populate_preset_combo(selected)
            self._save_config()

    def _mark_custom(self, *args) -> None:
        if self._applying_preset:
            return
        current = self.preset_combo.currentData()
        if is_custom_preset_key(current):
            self._active_custom_preset_key = current
        index = self.preset_combo.findData(PRESET_CUSTOM)
        if index >= 0 and self.preset_combo.currentData() != PRESET_CUSTOM:
            self._applying_preset = True
            self.preset_combo.setCurrentIndex(index)
            self._applying_preset = False

    def _on_window_changed(self) -> None:
        custom = self.window_combo.currentData() == "custom"
        self.custom_start.setEnabled(custom)
        self.custom_end.setEnabled(custom)
        self._mark_custom()

    def _set_window_key(self, key: str) -> None:
        index = self.window_combo.findData(key)
        if index >= 0:
            self.window_combo.setCurrentIndex(index)

    def _set_combo_data(self, combo: QComboBox, data: str) -> None:
        index = combo.findData(data)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _reset_filters(self) -> None:
        self._set_preset(PRESET_NEEDS_PRACTICE)
        self.search_box.clear()

    def _reset_thresholds(self) -> None:
        for enabled, spin in self.threshold_controls.values():
            enabled.setChecked(False)
            spin.setValue(0)

    def _set_threshold(self, key: str, enabled: bool, value: float) -> None:
        checkbox, spin = self.threshold_controls[key]
        checkbox.setChecked(enabled)
        spin.setValue(value)

    def _set_all_statuses(self, checked: bool) -> None:
        for box in self.status_checks.values():
            box.setChecked(checked)

    def _set_statuses(self, statuses: set[str]) -> None:
        for status, box in self.status_checks.items():
            box.setChecked(status in statuses)

    def _set_all_ratings(self, checked: bool) -> None:
        for box in self.rating_checks.values():
            box.setChecked(checked)

    def _set_ratings(self, ratings: set[int]) -> None:
        for rating, box in self.rating_checks.items():
            box.setChecked(rating in ratings)

    def _window_bounds(self):
        key = self.window_combo.currentData() or WINDOW_KEYS[self.window_combo.currentText()]
        if key == "last_7":
            return bounds_for_last_days(7)
        if key == "last_30":
            return bounds_for_last_days(30)
        if key == "last_90":
            return bounds_for_last_days(90)
        if key == "last_180":
            return bounds_for_last_days(180)
        if key == "custom":
            start = self._qdate_to_date(self.custom_start.date())
            end = self._qdate_to_date(self.custom_end.date())
            if end < start:
                start, end = end, start
            return bounds_for_custom(start, end)
        return all_time_bounds()

    def _qdate_to_date(self, qdate: QDate) -> date:
        return date(qdate.year(), qdate.month(), qdate.day())

    def _filters_from_controls(self) -> FilterSettings:
        threshold_values = {
            key: Threshold(enabled.isChecked(), spin.value())
            for key, (enabled, spin) in self.threshold_controls.items()
        }
        selected_statuses = {
            status for status, box in self.status_checks.items() if box.isChecked()
        }
        if len(selected_statuses) == len(self.status_checks):
            selected_statuses = set()
        selected_ratings = {
            rating for rating, box in self.rating_checks.items() if box.isChecked()
        }
        if len(selected_ratings) == len(self.rating_checks):
            selected_ratings = set()
        return FilterSettings(
            min_again=threshold_values["min_again"],
            min_hard=threshold_values["min_hard"],
            min_difficulty=threshold_values["min_difficulty"],
            min_good=threshold_values["min_good"],
            min_easy=threshold_values["min_easy"],
            min_total=threshold_values["min_total"],
            min_review_days=threshold_values["min_review_days"],
            min_difficulty_rate=threshold_values["min_difficulty_rate"],
            match_any_count_condition=self.match_any_radio.isChecked(),
            statuses=frozenset(selected_statuses),
            latest_ratings=frozenset(selected_ratings),
            min_current_streak=threshold_values["min_current_streak"],
            max_current_streak=threshold_values["max_current_streak"],
            min_recovery_days=threshold_values["min_recovery_days"],
            min_days_since_difficulty=threshold_values["min_days_since_difficulty"],
            max_days_since_difficulty=threshold_values["max_days_since_difficulty"],
            min_previous_streak=threshold_values["min_previous_streak"],
            min_previous_success_days=threshold_values["min_previous_success_days"],
        )

    def _review_types(self) -> frozenset[int]:
        selected = {
            review_type
            for review_type, box in self.review_type_checks.items()
            if box.isChecked()
        }
        return frozenset(selected)

    def _run_analysis(self) -> None:
        if not self.mw.col:
            showInfo("Open an Anki profile and collection before using Difficult Word Exporter.")
            return
        self._save_config()
        preset_key = self.preset_combo.currentData()
        custom_like = preset_key == PRESET_CUSTOM or is_custom_preset_key(preset_key)
        limit = self.result_limit.value()
        filters = self._filters_from_controls()
        options = AnalysisOptions(
            window=self._window_bounds(),
            review_types=self._review_types(),
            filters=filters if custom_like else FilterSettings(),
            result_limit=limit if custom_like else 5000,
        )
        self._last_window = options.window
        request = AnalysisRequest(
            deck_label=self.deck_combo.currentText(),
            include_subdecks=self.include_subdecks.isChecked(),
            aggregation_mode="card" if self.by_card.isChecked() else "note",
            selected_templates=self.config.get("card_template_selections", {}),
            field_mappings=self.config.get("field_mappings", {}),
            options=options,
            profile=self.profile,
            config=self.config,
        )

        def success(output: AnalysisOutput) -> None:
            self._analysis_success(output, preset_key, limit, filters)

        QueryOp(parent=self, op=lambda col: analyze_collection(col, request), success=success).failure(
            self._analysis_failure
        ).with_progress("Analyzing review history...").run_in_background()

    def _analysis_success(
        self,
        output: AnalysisOutput,
        preset_key: str,
        limit: int,
        filters: FilterSettings,
    ) -> None:
        self._last_output = output
        results = list(output.results)
        warning = output.warning
        matching_before_limit = output.summary.matching_before_limit
        if preset_key != PRESET_CUSTOM and preset_key in PRESETS:
            qualified = apply_preset(results, preset_key)
            matching_before_limit = len(qualified)
            results = qualified[:limit]
            if len(qualified) > len(results):
                warning = (
                    f"Showing the first {len(results)} of {len(qualified)} matching entries. "
                    "Increase the result limit to show more."
                )
        preset_label = (
            label_for_custom_preset(self.config, preset_key)
            if is_custom_preset_key(preset_key)
            else label_for_key(preset_key)
            if preset_key in PRESET_ORDER
            else "Custom"
        )
        apply_match_reasons(
            results,
            preset_key,
            filters,
            self._last_window.label,
            preset_label=preset_label,
        )
        self.model.set_entries(results)
        self.proxy.invalidate()
        self._apply_column_visibility()
        self._apply_column_widths()
        if results:
            self.table.sortByColumn(self._column_index("again"), Qt.SortOrder.DescendingOrder)
        self.empty_state.setVisible(not results)
        self.empty_label.setText(output.warning or "No words matched the current filters.")
        messages = []
        if output.summary.skipped_unmapped_notes:
            messages.append(
                f"{output.summary.skipped_unmapped_notes} notes were skipped because their note type did not have a mapped Word field."
            )
        if output.summary.skipped_empty_words:
            messages.append(f"{output.summary.skipped_empty_words} notes had empty Word fields.")
        if warning:
            messages.append(warning)
        self._update_selection_summary(extra=" ".join(messages))
        if output.warning and not results:
            showWarning(output.warning, parent=self)
        elif messages:
            tooltip("Analysis complete")

    def _analysis_failure(self, exception: Exception) -> None:
        traceback.print_exception(type(exception), exception, exception.__traceback__)
        showWarning(
            "Difficult Word Exporter could not complete the query. The full traceback has been logged in Anki.",
            parent=self,
        )

    def _filter_results(self, text: str) -> None:
        self.proxy.set_search_text(text)
        self._update_selection_summary()

    def _visible_entries(self) -> list[ResultEntry]:
        entries: list[ResultEntry] = []
        for row in range(self.proxy.rowCount()):
            source_index = self.proxy.mapToSource(self.proxy.index(row, 0))
            entry = self.model.entry_at(source_index.row())
            if entry:
                entries.append(entry)
        return entries

    def _selected_entries(self) -> list[ResultEntry]:
        return [entry for entry in self.model.entries if entry.included]

    def _set_entries_included(self, entries: list[ResultEntry], included: bool | None) -> None:
        for entry in entries:
            entry.included = (not entry.included) if included is None else included
        if self.model.rowCount():
            top = self.model.index(0, 0)
            bottom = self.model.index(self.model.rowCount() - 1, 0)
            self.model.dataChanged.emit(top, bottom, [Qt.ItemDataRole.CheckStateRole])
        self._update_selection_summary()

    def _select_all_visible(self) -> None:
        self._set_entries_included(self._visible_entries(), True)

    def _deselect_all_visible(self) -> None:
        self._set_entries_included(self._visible_entries(), False)

    def _invert_visible(self) -> None:
        self._set_entries_included(self._visible_entries(), None)

    def _select_all_results(self) -> None:
        self._set_entries_included(self.model.entries, True)

    def _deselect_all_results(self) -> None:
        self._set_entries_included(self.model.entries, False)

    def _update_selection_summary(self, extra: str = "") -> None:
        selected = len(self._selected_entries())
        total = len(self.model.entries)
        text = f"{selected} of {total} results selected"
        if extra:
            text += f"  {extra}"
        self.summary_label.setText(text)
        self._update_details_panel()

    def _toggle_details_panel(self, checked: bool) -> None:
        self.details_toggle.setArrowType(
            Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow
        )
        self.details_text.setVisible(checked)
        self._update_details_panel()

    def _update_details_panel(self) -> None:
        if not hasattr(self, "details_text") or not self.details_toggle.isChecked():
            return
        entry = self._current_entry()
        if not entry:
            self.details_text.setPlainText("")
            return
        self.details_text.setPlainText(source_information(entry, include_ids=False))

    def _current_entry(self) -> ResultEntry | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            current = self.table.currentIndex()
            if not current.isValid():
                return None
            rows = [current]
        source_index = self.proxy.mapToSource(rows[0])
        return self.model.entry_at(source_index.row())

    def _view_history(self) -> None:
        entry = self._current_entry()
        if not entry:
            showInfo("Select a result first.", parent=self)
            return
        dialog = HistoryDialog(self, entry, self._last_window)
        dialog.exec()

    def _show_source_menu_from_button(self) -> None:
        if not self._current_entry():
            showInfo("Select a result first.", parent=self)
            return
        self._show_source_menu(self.source_button.rect().bottomLeft(), self.source_button)

    def _show_source_menu(self, point, owner=None) -> None:
        entry = self._current_entry()
        if not entry:
            return
        owner = owner or self.table
        menu = QMenu(self)
        view_action = menu.addAction("View Source Note")
        browser_action = menu.addAction("Open Source in Anki Browser")
        copy_action = menu.addAction("Copy Source Information")
        chosen = menu.exec(owner.mapToGlobal(point))
        if chosen == view_action:
            self._view_source_note(entry)
        elif chosen == browser_action:
            self._open_source_entry_in_browser(entry)
        elif chosen == copy_action:
            self._copy_source_information(entry)

    def _view_source_note(self, entry: ResultEntry | None = None) -> None:
        entry = entry or self._current_entry()
        if not entry:
            showInfo("Select a result first.", parent=self)
            return
        dialog = SourceNoteDialog(
            self,
            entry,
            open_browser_callback=self._open_source_entry_in_browser,
        )
        dialog.exec()

    def _copy_source_information(self, entry: ResultEntry | None = None) -> None:
        entry = entry or self._current_entry()
        if not entry:
            showInfo("Select a result first.", parent=self)
            return
        QApplication.clipboard().setText(source_information(entry, include_ids=True))
        tooltip("Source information copied")

    def _open_source_in_browser(self) -> None:
        entry = self._current_entry()
        if not entry:
            showInfo("Select a result first.", parent=self)
            return
        self._open_source_entry_in_browser(entry)

    def _open_source_entry_in_browser(self, entry: ResultEntry, note=None) -> None:
        selected_note = note or self._choose_source_note(entry)
        note_id = selected_note.note_id if selected_note else (
            entry.source.note_ids[0] if entry.source.note_ids else None
        )
        if note_id is None:
            showWarning("No source note is available for this result.", parent=self)
            return
        if not self.mw.col.db.scalar("select 1 from notes where id = ?", int(note_id)):
            showWarning("The source note no longer exists in this collection.", parent=self)
            return
        card = None
        matching_cards = [
            card.card_id
            for card in entry.source_cards
            if int(card.note_id) == int(note_id)
        ]
        if matching_cards:
            candidate = matching_cards[0]
            if self.mw.col.db.scalar("select 1 from cards where id = ?", int(candidate)):
                try:
                    card = self.mw.col.get_card(int(candidate))
                except Exception:
                    card = None
        try:
            from aqt import dialogs

            dialogs.open("Browser", self.mw, search=(f"nid:{int(note_id)}",), card=card)
        except Exception as exc:
            showWarning(f"Could not open the Anki Browser for this source note: {exc}", parent=self)

    def _choose_source_note(self, entry: ResultEntry):
        notes = list(entry.source_notes)
        if len(notes) <= 1:
            return notes[0] if notes else None
        labels = [
            f"{note.note_type_name} | {note.deck_display} | {note.note_id}"
            for note in notes
        ]
        label, ok = QInputDialog.getItem(
            self,
            "Choose Source Note",
            "Open source note",
            labels,
            0,
            False,
        )
        if not ok:
            return None
        try:
            return notes[labels.index(label)]
        except ValueError:
            return notes[0]

    def _show_result_context_menu(self, point) -> None:
        index = self.table.indexAt(point)
        if not index.isValid():
            return
        source_index = self.proxy.mapToSource(index)
        entry = self.model.entry_at(source_index.row())
        if not entry:
            return
        menu = QMenu(self)
        history_action = menu.addAction("View History")
        source_action = menu.addAction("View Source Note")
        browser_action = menu.addAction("Open Source in Anki Browser")
        copy_source_action = menu.addAction("Copy Source Information")
        menu.addSeparator()
        copy_word_action = menu.addAction("Copy Word")
        copy_row_action = menu.addAction("Copy Detailed Row")
        include_action = menu.addAction(
            "Clear Include for Export" if entry.included else "Include for Export"
        )
        menu.addSeparator()
        exclude_action = menu.addAction("Exclude from future results")
        chosen = menu.exec(self.table.viewport().mapToGlobal(point))
        if chosen == history_action:
            self._view_history()
        elif chosen == source_action:
            self._view_source_note(entry)
        elif chosen == browser_action:
            self._open_source_entry_in_browser(entry)
        elif chosen == copy_source_action:
            self._copy_source_information(entry)
        elif chosen == copy_word_action:
            QApplication.clipboard().setText(entry.source.word)
            tooltip("Word copied")
        elif chosen == copy_row_action:
            QApplication.clipboard().setText(detailed_tsv([entry]))
            tooltip("Detailed row copied")
        elif chosen == include_action:
            entry.included = not entry.included
            self.model.dataChanged.emit(source_index, source_index, [Qt.ItemDataRole.CheckStateRole])
            self._update_selection_summary()
        elif chosen == exclude_action:
            self._exclude_entry(entry)

    def _exclude_entry(self, entry: ResultEntry) -> None:
        mode = "card" if self.by_card.isChecked() else "note"
        entry_id = entry.source.card_ids[0] if mode == "card" else entry.source.note_ids[0]
        add_exclusion(self.config, self.profile, mode, entry_id, entry.source.word)
        self._save_config()
        self.model.remove_entry(entry)
        self._update_selection_summary()
        tooltip("Entry excluded from future results")

    def _copy_words(self) -> None:
        QApplication.clipboard().setText(copy_words(self.model.entries))
        tooltip("Words copied")

    def _copy_detailed(self) -> None:
        QApplication.clipboard().setText(detailed_tsv(self.model.entries))
        tooltip("Detailed results copied")

    def _copy_chatgpt(self) -> None:
        self._save_config()
        QApplication.clipboard().setText(
            chatgpt_text(self.model.entries, self._chatgpt_context())
        )
        tooltip("ChatGPT-ready results copied")

    def _chatgpt_context(self) -> ChatGPTExportContext:
        templates = tuple(
            sorted(
                {
                    template
                    for entry in self.model.entries
                    for template in entry.source.template_names
                },
                key=str.casefold,
            )
        )
        preset_key = self.preset_combo.currentData()
        preset_label = (
            label_for_custom_preset(self.config, preset_key)
            if is_custom_preset_key(preset_key)
            else label_for_key(preset_key)
            if preset_key in PRESET_ORDER
            else "Custom"
        )
        return ChatGPTExportContext(
            deck_scope=self.deck_combo.currentText(),
            include_subdecks=self.include_subdecks.isChecked(),
            aggregation_mode="card" if self.by_card.isChecked() else "note",
            card_templates=templates,
            preset_label=preset_label,
            difficulty_window=self._last_window.label,
            review_types=tuple(sorted(self._review_types())),
            selected_count=len(self._selected_entries()),
            total_count=len(self.model.entries),
            detail_level=self.export_detail_combo.currentData() or "standard",
            include_source_ids=self.include_source_ids_check.isChecked(),
        )

    def _export_txt(self) -> None:
        path = self._save_path(default_txt_filename(), "Text files (*.txt)")
        if not path:
            return
        Path(path).write_text(copy_words(self.model.entries), encoding="utf-8")
        tooltip("TXT exported")

    def _export_csv(self) -> None:
        path = self._save_path(default_csv_filename(), "CSV files (*.csv)")
        if not path:
            return
        Path(path).write_text(csv_text(self.model.entries, bom=True), encoding="utf-8")
        tooltip("CSV exported")

    def _save_path(self, filename: str, file_filter: str) -> str:
        directory = self.config.get("last_export_directory") or str(Path.home())
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Difficult Words",
            str(Path(directory) / filename),
            file_filter,
        )
        if path:
            self.config["last_export_directory"] = str(Path(path).parent)
            self._save_config()
        return path

    def _configure_templates(self) -> None:
        choices = scope_templates(
            self.mw.col, self.deck_combo.currentText(), self.include_subdecks.isChecked()
        )
        dialog = TemplateConfigDialog(
            self, choices, self.config.get("card_template_selections", {})
        )
        if dialog.exec():
            self.config["card_template_selections"] = dialog.selections()
            self._save_config()

    def _configure_fields(self) -> None:
        choices = scope_field_mappings(
            self.mw.col,
            self.deck_combo.currentText(),
            self.include_subdecks.isChecked(),
            self.config.get("field_mappings", {}),
        )
        dialog = FieldMappingDialog(self, choices)
        if dialog.exec():
            mappings = self.config.setdefault("field_mappings", {})
            for mapping in dialog.mappings():
                mappings[str(mapping.note_type_id)] = mapping_to_config(mapping)
            self._save_config()
            unmapped = [mapping for mapping in dialog.mappings() if mapping.include and not mapping.word_field]
            self.field_warning.setText(
                "Some included note types have no Word field."
                if unmapped
                else ""
            )

    def _manage_exclusions(self) -> None:
        dialog = ExclusionsDialog(self, self.mw.col, self.config, self.profile)
        if dialog.exec():
            self._save_config()

    def _show_column_menu_from_button(self) -> None:
        self._show_column_menu(self.columns_button.rect().bottomLeft(), self.columns_button)

    def _show_column_menu(self, point, owner=None) -> None:
        owner = owner or self.table.horizontalHeader()
        menu = QMenu(self)
        for index, column in enumerate(COLUMNS):
            action = menu.addAction(column.title)
            action.setCheckable(True)
            action.setChecked(not self.table.isColumnHidden(index))
            action.setData(index)
        menu.addSeparator()
        restore_action = menu.addAction("Restore Default Columns")
        restore_action.setData("restore")
        chosen = menu.exec(owner.mapToGlobal(point))
        if chosen:
            if chosen.data() == "restore":
                self._apply_default_columns()
            else:
                index = int(chosen.data())
                self.table.setColumnHidden(index, not chosen.isChecked())
            self._save_config()

    def _apply_column_visibility(self) -> None:
        visibility = self.config.get("table_column_visibility", {})
        known_keys = {column.key for column in COLUMNS}
        if not isinstance(visibility, dict):
            visibility = {}
        visibility = {key: value for key, value in visibility.items() if key in known_keys}
        for index, column in enumerate(COLUMNS):
            visible = visibility.get(column.key, column.default_visible)
            self.table.setColumnHidden(index, not bool(visible))

    def _apply_column_widths(self) -> None:
        widths = self.config.get("table_column_widths", {})
        if not isinstance(widths, dict):
            widths = {}
        for index, column in enumerate(COLUMNS):
            width = self._validated_column_width(widths.get(column.key), column.default_width)
            self.table.setColumnWidth(index, width)

    def _restore_header_state(self) -> None:
        state = self.config.get("table_header_state")
        if not state:
            return
        try:
            self.table.horizontalHeader().restoreState(
                QByteArray.fromBase64(state.encode("ascii"))
            )
        except Exception:
            self.config["table_header_state"] = ""

    def _validated_column_width(self, value, default: int) -> int:
        try:
            width = int(value)
        except (TypeError, ValueError):
            width = default
        if width < 48 or width > 600:
            width = default
        return width

    def _apply_default_columns(self) -> None:
        header = self.table.horizontalHeader()
        for logical_index, column in enumerate(COLUMNS):
            self.table.setColumnHidden(logical_index, not column.default_visible)
            self.table.setColumnWidth(logical_index, column.default_width)
            header.moveSection(header.visualIndex(logical_index), logical_index)

    def _column_index(self, key: str) -> int:
        for index, column in enumerate(COLUMNS):
            if column.key == key:
                return index
        return 0

    def _refresh_field_summary(self) -> None:
        try:
            choices = scope_field_mappings(
                self.mw.col,
                self.deck_combo.currentText(),
                self.include_subdecks.isChecked(),
                self.config.get("field_mappings", {}),
            )
        except Exception:
            return
        if not choices:
            self.field_warning.setText("No note types found in the current scope.")
            return
        mapped = sum(1 for choice in choices if choice.mapping.word_field)
        total = len(choices)
        if mapped == total:
            self.field_warning.setText(f"Word fields mapped: {mapped} of {total} note types")
        else:
            self.field_warning.setText("Some note types require field mapping")


class TemplateConfigDialog(QDialog):
    def __init__(self, parent, choices, saved: dict[str, bool]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Configure Card Templates")
        self.resize(600, 500)
        layout = QVBoxLayout(self)
        self.list_widget = QListWidget()
        for choice in choices:
            item = QListWidgetItem(choice.label)
            item.setData(Qt.ItemDataRole.UserRole, choice.key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked
                if saved.get(choice.key, True)
                else Qt.CheckState.Unchecked
            )
            self.list_widget.addItem(item)
        layout.addWidget(self.list_widget)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selections(self) -> dict[str, bool]:
        data: dict[str, bool] = {}
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            data[str(item.data(Qt.ItemDataRole.UserRole))] = (
                item.checkState() == Qt.CheckState.Checked
            )
        return data


class FieldMappingDialog(QDialog):
    def __init__(self, parent, choices) -> None:
        super().__init__(parent)
        self.choices = choices
        self.setWindowTitle("Configure Fields")
        self.resize(760, 520)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(len(choices), 4)
        self.table.setHorizontalHeaderLabels(
            ["Include", "Note Type", "Word Field", "Meaning Field"]
        )
        for row, choice in enumerate(choices):
            include = QTableWidgetItem("")
            include.setFlags(include.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            include.setCheckState(
                Qt.CheckState.Checked
                if choice.mapping.include
                else Qt.CheckState.Unchecked
            )
            self.table.setItem(row, 0, include)
            self.table.setItem(row, 1, QTableWidgetItem(choice.note_type_name))
            word_combo = QComboBox()
            word_combo.addItem("")
            word_combo.addItems(list(choice.field_names))
            if choice.mapping.word_field:
                word_combo.setCurrentText(choice.mapping.word_field)
            meaning_combo = QComboBox()
            meaning_combo.addItem("")
            meaning_combo.addItems(list(choice.field_names))
            if choice.mapping.meaning_field:
                meaning_combo.setCurrentText(choice.mapping.meaning_field)
            self.table.setCellWidget(row, 2, word_combo)
            self.table.setCellWidget(row, 3, meaning_combo)
        self.table.resizeColumnsToContents()
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def mappings(self):
        from .field_mapping import NoteTypeFieldMapping

        mappings = []
        for row, choice in enumerate(self.choices):
            include_item = self.table.item(row, 0)
            word_combo = self.table.cellWidget(row, 2)
            meaning_combo = self.table.cellWidget(row, 3)
            mappings.append(
                NoteTypeFieldMapping(
                    note_type_id=choice.note_type_id,
                    note_type_name=choice.note_type_name,
                    include=include_item.checkState() == Qt.CheckState.Checked,
                    word_field=word_combo.currentText(),
                    meaning_field=meaning_combo.currentText(),
                )
            )
        return mappings


class CustomPresetsDialog(QDialog):
    def __init__(self, parent, config: dict[str, Any]) -> None:
        super().__init__(parent)
        self.config = config
        self.changed = False
        self.setWindowTitle("Manage Custom Presets")
        self.resize(520, 360)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Preset", "Key"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)

        button_layout = QHBoxLayout()
        self.delete_button = QPushButton("Delete Selected")
        self.delete_button.clicked.connect(self.delete_selected)
        button_layout.addWidget(self.delete_button)
        button_layout.addStretch(1)
        layout.addLayout(button_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        layout.addWidget(buttons)
        self.populate()

    def populate(self) -> None:
        presets = [
            (key, payload)
            for key, payload in custom_presets(self.config).items()
            if is_custom_preset_key(key)
        ]
        presets.sort(key=lambda item: str(item[1].get("label", "")).casefold())
        self.table.setRowCount(len(presets))
        for row, (key, payload) in enumerate(presets):
            label_item = QTableWidgetItem(str(payload.get("label") or "Custom Preset"))
            label_item.setData(Qt.ItemDataRole.UserRole, key)
            self.table.setItem(row, 0, label_item)
            self.table.setItem(row, 1, QTableWidgetItem(key))
        self.table.resizeColumnsToContents()

    def delete_selected(self) -> None:
        rows = sorted({index.row() for index in self.table.selectedIndexes()}, reverse=True)
        for row in rows:
            item = self.table.item(row, 0)
            if item:
                delete_custom_preset(self.config, str(item.data(Qt.ItemDataRole.UserRole)))
                self.changed = True
        self.populate()

    def accept(self) -> None:
        super().accept()


class ExclusionsDialog(QDialog):
    def __init__(self, parent, col, config: dict[str, Any], profile: str) -> None:
        super().__init__(parent)
        self.col = col
        self.config = config
        self.profile = profile
        self.setWindowTitle("Manage Exclusions")
        self.resize(720, 500)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Type", "ID", "Word", "Date excluded"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table, 1)
        button_layout = QHBoxLayout()
        for label, slot in [
            ("Restore Selected", self.restore_selected),
            ("Restore All", self.restore_all),
            ("Remove stale entries", self.remove_stale),
        ]:
            button = QPushButton(label)
            button.clicked.connect(slot)
            button_layout.addWidget(button)
        button_layout.addStretch(1)
        layout.addLayout(button_layout)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        layout.addWidget(buttons)
        self.populate()

    def populate(self) -> None:
        data = profile_exclusions(self.config, self.profile)
        rows = []
        for bucket, label in [("notes", "Note"), ("cards", "Card")]:
            for raw_id, payload in data.get(bucket, {}).items():
                rows.append((bucket, label, raw_id, payload))
        self.table.setRowCount(len(rows))
        for row, (bucket, label, raw_id, payload) in enumerate(rows):
            type_item = QTableWidgetItem(label)
            type_item.setData(Qt.ItemDataRole.UserRole, bucket)
            id_item = QTableWidgetItem(str(raw_id))
            id_item.setData(Qt.ItemDataRole.UserRole, int(raw_id))
            self.table.setItem(row, 0, type_item)
            self.table.setItem(row, 1, id_item)
            self.table.setItem(row, 2, QTableWidgetItem(str(payload.get("word", ""))))
            self.table.setItem(
                row, 3, QTableWidgetItem(str(payload.get("excluded_at", "")))
            )
        self.table.resizeColumnsToContents()

    def restore_selected(self) -> None:
        rows = sorted({index.row() for index in self.table.selectedIndexes()}, reverse=True)
        data = profile_exclusions(self.config, self.profile)
        for row in rows:
            bucket = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            entry_id = str(self.table.item(row, 1).data(Qt.ItemDataRole.UserRole))
            data.get(bucket, {}).pop(entry_id, None)
        self.populate()

    def restore_all(self) -> None:
        clear_exclusions(self.config, self.profile)
        self.populate()

    def remove_stale(self) -> None:
        count = remove_stale_exclusions(self.col, self.config, self.profile)
        self.populate()
        tooltip(f"Removed {count} stale exclusion entries")
