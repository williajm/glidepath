"""The stated-vs-assumed widgets (§4.7, roadmap 8.3).

Four read-only tables — facts, assumptions, decisions, and the
entity-level plan structure (issue #70) — bound to the app layer's
:class:`~glidepath.app.InspectorViewModel`. Double-clicking an
assumption row opens the in-place override prompt (multi-line for
table-valued rows, issue #71); the new raw text goes straight back to
the app layer.
"""

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from glidepath.gui.tableview import fill_table, read_only_table

if TYPE_CHECKING:
    from collections.abc import Callable

    from glidepath.app import AssumptionRow, InspectorViewModel


class InspectorPane(QWidget):
    """The stated-vs-assumed tab (roadmap 8.3)."""

    def __init__(
        self,
        on_override: Callable[[str, str], str | None],
        parent: QWidget | None = None,
    ) -> None:
        """Offer one full-width table at a time, starting on assumptions."""
        super().__init__(parent)
        self._on_override = on_override
        self._view_model: InspectorViewModel | None = None
        self.sections = QTabWidget(self)
        self.assumptions_table = read_only_table(self.sections)
        self.assumptions_table.cellDoubleClicked.connect(self._edit_assumption)
        self.facts_table = read_only_table(self.sections)
        self.decisions_table = read_only_table(self.sections)
        self.structure_table = read_only_table(self.sections)
        self.roll_forwards_table = read_only_table(self.sections)
        for table in (
            self.assumptions_table,
            self.facts_table,
            self.decisions_table,
            self.structure_table,
            self.roll_forwards_table,
        ):
            self.sections.addTab(table, "")

        self.source_note = QLabel()
        self.source_note.setWordWrap(True)
        self.edit_button = QPushButton()
        self.edit_button.clicked.connect(self._edit_selected)
        self.assumptions_table.currentCellChanged.connect(self._show_source)
        self.sections.currentChanged.connect(self._show_source)
        self.summary_label = QLabel("", self)
        self.summary_label.setWordWrap(True)
        self.status_label = QLabel("", self)
        self.status_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addWidget(self.sections)
        source = QHBoxLayout()
        source.addWidget(self.source_note, 1)
        source.addWidget(self.edit_button)
        layout.addLayout(source)
        layout.addWidget(self.summary_label)
        layout.addWidget(self.status_label)

    def refresh(self, view_model: InspectorViewModel) -> None:
        """Re-render every table from a fresh view model."""
        self._view_model = view_model
        for table, heading in (
            (self.assumptions_table, view_model.assumptions_heading),
            (self.facts_table, view_model.facts_heading),
            (self.decisions_table, view_model.decisions_heading),
            (self.structure_table, view_model.structure_heading),
            (self.roll_forwards_table, view_model.roll_forwards_heading),
        ):
            self.sections.setTabText(self.sections.indexOf(table), heading)
        self.sections.setTabVisible(
            self.sections.indexOf(self.roll_forwards_table),
            bool(view_model.roll_forwards),
        )
        fill_table(
            self.facts_table,
            view_model.facts_columns,
            [
                (row.label, row.value, row.as_of, row.recorded)
                for row in view_model.facts
            ],
        )
        fill_table(
            self.assumptions_table,
            view_model.assumptions_columns[:-2],
            [
                (
                    row.label,
                    row.rate or row.value,
                    row.default_rate or row.default_value,
                    row.status,
                    row.usage,
                )
                for row in view_model.assumptions
            ],
            # Joining id to description is layout, not copy — both
            # strings come from the app layer (§4.7).
            tooltips=[
                f"{row.description} ({row.key})" for row in view_model.assumptions
            ],
        )
        self.edit_button.setText(view_model.override_title)
        self.assumptions_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        if view_model.assumptions and self.assumptions_table.currentRow() < 0:
            self.assumptions_table.setCurrentCell(0, 0)
        self._show_source()
        fill_table(
            self.decisions_table,
            view_model.decisions_columns,
            [(row.label, row.value, row.recorded) for row in view_model.decisions],
        )
        fill_table(
            self.roll_forwards_table,
            view_model.roll_forwards_columns,
            [
                (row.label, row.stated, row.as_of, row.months, row.opening)
                for row in view_model.roll_forwards
            ],
        )
        fill_table(
            self.structure_table,
            view_model.structure_columns,
            [(row.entity, row.setting, row.value) for row in view_model.structure],
        )
        self.summary_label.setText(view_model.summary)
        self.summary_label.setToolTip(view_model.summary_detail)

    def _show_source(self) -> None:
        """Give the full source its own space outside the table."""
        row = self.assumptions_table.currentRow()
        active = self.sections.currentWidget() is self.assumptions_table
        self.source_note.setVisible(active)
        self.edit_button.setVisible(active)
        self.edit_button.setEnabled(row >= 0)
        self.source_note.setText(
            self.assumption_row(row).source_note if row >= 0 else ""
        )

    def _edit_selected(self) -> None:
        self._edit_assumption(self.assumptions_table.currentRow(), 0)

    def assumption_row(self, row_index: int) -> AssumptionRow:
        """The assumption row behind a table row (refresh must have run)."""
        if self._view_model is None:
            msg = "refresh() must run before rows can be read"
            raise RuntimeError(msg)
        return self._view_model.assumptions[row_index]

    def _edit_assumption(self, row_index: int, _column: int) -> None:
        """Open the in-place override prompt for a double-clicked row."""
        if self._view_model is None:  # pragma: no cover - tables imply a model
            return
        row = self.assumption_row(row_index)
        # Joining the row's label to the prompt is layout, not copy —
        # both strings come from the app layer (§4.7).
        if row.structured:
            text, accepted = QInputDialog.getMultiLineText(
                self,
                self._view_model.override_title,
                f"{row.label} — {self._view_model.table_override_prompt}",
                row.edit_text,
            )
        else:
            text, accepted = QInputDialog.getText(
                self,
                self._view_model.override_title,
                f"{row.label} — {self._view_model.override_prompt}",
                text=row.edit_text,
            )
        if not accepted:
            return
        error = self._on_override(row.key, text)
        self.status_label.setText(error or "")


__all__ = [
    "InspectorPane",
]
