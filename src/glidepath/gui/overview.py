"""The Overview and What if? landing pages above the detailed workspaces."""

from typing import TYPE_CHECKING

from PySide6.QtCharts import (
    QAreaSeries,
    QCategoryAxis,
    QChart,
    QChartView,
    QLineSeries,
    QValueAxis,
)
from PySide6.QtCore import QLocale, QMargins, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from glidepath.app import overview as copy
from glidepath.gui.charts import _apply_chart_chrome, _band_hovered
from glidepath.gui.style import ACCENT, CHART_LABEL_INK, CHART_SURFACE

if TYPE_CHECKING:
    from glidepath.app.overview import Overview

_TICKS = 6


def _curve(model: Overview, chart: QChart, *, base: bool) -> QLineSeries:
    """A solid balance line or the dashed unchanged plan for comparison."""
    line = QLineSeries(chart)
    band = model.series(base=base)
    line.setName(band.label)
    for index, amount in enumerate(band.values):
        line.append(float(index), float(amount))
    pen = QPen(QColor(CHART_LABEL_INK if base else ACCENT), 2 if base else 3)
    if base:
        pen.setStyle(Qt.PenStyle.DashLine)
    line.setPen(pen)
    line.hovered.connect(
        lambda point, hovering: _band_hovered(
            band, model.years, point, hovering=hovering
        )
    )
    if len(band.values) == 1:
        line.setPointsVisible(True)
    return line


def _timeline(model: Overview) -> QChart:
    """Draw total savings with a sparse, horizontal tax-year axis."""
    chart = QChart()
    chart.setLocale(QLocale(QLocale.Language.English, QLocale.Country.UnitedKingdom))
    chart.setMargins(QMargins(0, 0, 24, 0))
    years = QCategoryAxis()
    years.setLabelsPosition(QCategoryAxis.AxisLabelsPosition.AxisLabelsPositionOnValue)
    years.setStartValue(-1)
    last = len(model.years) - 1
    stride = max(1, round(last / _TICKS))
    for index in range(0, last + 1, stride):
        years.append(model.years[index], float(index))
    years.setRange(0, max(1, last))
    chart.addAxis(years, Qt.AlignmentFlag.AlignBottom)
    amounts = QValueAxis()
    amounts.setRange(0, max(1.0, float(max((*model.balances, *model.baseline)))))
    amounts.applyNiceNumbers()
    chart.addAxis(amounts, Qt.AlignmentFlag.AlignLeft)
    _apply_chart_chrome(chart, years, amounts)
    amounts.setLabelFormat(copy.AXIS_FORMAT)

    if last:
        area = QAreaSeries(_curve(model, chart, base=False))
        colour = QColor(ACCENT)
        colour.setAlpha(34)
        area.setBrush(QBrush(colour))
        area.setPen(QPen(Qt.PenStyle.NoPen))
        chart.addSeries(area)
    if model.baseline:
        chart.addSeries(_curve(model, chart, base=True))
    chart.addSeries(_curve(model, chart, base=False))
    for series in chart.series():
        series.attachAxis(years)
        series.attachAxis(amounts)
    chart.legend().hide()
    return chart


class ProjectionPage(QWidget):
    """A single projection and an explicit way into the detailed workspace."""

    compare_requested = Signal(str)

    def __init__(self, details: QWidget, *, compare: bool = False) -> None:
        """Wrap the existing detailed pane without recreating its controls."""
        super().__init__()
        self._compare = compare
        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        scroll.setWidget(page)
        self._stack.addWidget(scroll)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 22)
        layout.setSpacing(12)
        self._build_heading(layout)
        self.message = QLabel()
        self.message.setObjectName("fieldErrorLabel")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.card = QFrame()
        self.card.setObjectName("savingsCard")
        layout.addWidget(self.card, 1)
        self._build_card()

        actions = QHBoxLayout()
        self.edit = QPushButton(copy.EDIT_PLAN)
        self.assumptions = QPushButton(copy.ASSUMPTIONS)
        self.more = QPushButton(copy.SCENARIOS if compare else copy.DETAILS)
        self.more.clicked.connect(self.show_details)
        actions.addWidget(self.edit)
        actions.addStretch()
        actions.addWidget(self.assumptions)
        actions.addWidget(self.more)
        layout.addLayout(actions)

        container = QWidget()
        self._stack.addWidget(container)
        workspace = QVBoxLayout(container)
        self.back = QPushButton(copy.BACK_TO_AGES if compare else copy.BACK)
        self.back.clicked.connect(self.show_summary)
        workspace.addWidget(self.back, 0, Qt.AlignmentFlag.AlignLeft)
        workspace.addWidget(details, 1)

    def _build_heading(self, layout: QVBoxLayout) -> None:
        """A legible amount paired with one primary action."""
        self.heading = QWidget()
        row = QHBoxLayout(self.heading)
        row.setContentsMargins(0, 0, 0, 0)
        intro = QVBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("summaryTitle")
        self.title.setWordWrap(True)
        intro.addWidget(self.title)
        money = QHBoxLayout()
        self.amount = QLabel()
        self.amount.setObjectName("savingsAmount")
        money.addWidget(self.amount)
        units = QLabel(copy.TODAY)
        units.setObjectName("sectionSummary")
        units.setContentsMargins(4, 0, 0, 6)
        money.addWidget(units, 0, Qt.AlignmentFlag.AlignBottom)
        money.addStretch()
        intro.addLayout(money)
        self.spending = QLabel()
        self.spending.setWordWrap(True)
        intro.addWidget(self.spending)
        self.difference = QLabel()
        self.difference.setObjectName("summaryTitle")
        self.difference.setWordWrap(True)
        intro.addWidget(self.difference)
        row.addLayout(intro, 1)
        self.action = QPushButton(copy.COMPARE if self._compare else copy.TRY_AGE)
        self.action.setObjectName("primaryButton")
        if self._compare:
            self.age = QLineEdit()
            self.age.setFixedWidth(75)
            label = QLabel(copy.AGE_LABEL)
            label.setBuddy(self.age)
            self.age.setAccessibleName(copy.AGE_LABEL)
            self.age.returnPressed.connect(self.action.click)
            self.action.clicked.connect(self._request_age)
            row.addWidget(label)
            row.addWidget(self.age)
        row.addWidget(self.action)
        layout.addWidget(self.heading)

    def _request_age(self) -> None:
        self.compare_requested.emit(self.age.text())

    def _build_card(self) -> None:
        """One chart with its basis and any pension assumption kept visible."""
        card = QVBoxLayout(self.card)
        card.setContentsMargins(20, 16, 20, 16)
        card.setSpacing(8)
        title = QLabel(copy.SAVINGS)
        title.setObjectName("summaryTitle")
        card.addWidget(title)
        self.legend = QLabel(copy.LEGEND)
        card.addWidget(self.legend)
        self.chart = QChartView()
        self.chart.setBackgroundBrush(QBrush(QColor(CHART_SURFACE)))
        self.chart.setAccessibleName(copy.SAVINGS)
        self.chart.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.chart.setMinimumHeight(235)
        card.addWidget(self.chart, 1)
        self.pensions = QLabel()
        self.pensions.setWordWrap(True)
        card.addWidget(self.pensions)
        basis = QLabel(copy.BASIS)
        basis.setObjectName("sectionSummary")
        basis.setWordWrap(True)
        card.addWidget(basis)

    def refresh(self, model: Overview) -> None:
        """Replace the summary without moving users out of detailed work."""
        self.heading.setVisible(bool(model.balances))
        self.card.setVisible(bool(model.balances))
        self.message.setText(model.message)
        self.message.setVisible(bool(model.message))
        self.title.setText(model.title)
        self.amount.setText(model.amount)
        self.spending.setText(model.spending)
        self.difference.setText(model.difference)
        self.difference.setVisible(bool(model.difference))
        self.pensions.setText(model.pensions)
        self.pensions.setVisible(bool(model.pensions))
        self.legend.setVisible(bool(model.baseline))
        if self._compare:
            self.age.setText(model.age)
        if model.balances:
            old = self.chart.chart()
            self.chart.setChart(_timeline(model))
            old.deleteLater()

    def show_details(self) -> None:
        """Open the existing analysis tools or named scenario manager."""
        self._stack.setCurrentIndex(1)

    def show_summary(self) -> None:
        """Return to the summary with its controls intact."""
        self._stack.setCurrentIndex(0)
