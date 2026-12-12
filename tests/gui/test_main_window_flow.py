"""Whole-shell flow, offscreen (issues 8.2 + 8.3, §4.7).

Facts entered in the first tab run a real projection through the UK
region; the stated-vs-assumed tab re-renders from the result's
provenance; an in-place override flows back through the app layer.
"""

from types import SimpleNamespace
from typing import TYPE_CHECKING

from glidepath.app import ENTITY_ID_KEY, build_shell_view_model
from glidepath.gui import inspector as inspector_module
from glidepath.gui.widgets import MainWindow
from glidepath.regions.uk import ISA_KIND, RUK_RESIDENCY

if TYPE_CHECKING:
    import pytest


def blank_window() -> MainWindow:
    """A window cleared back from the launch example to an empty form."""
    window = MainWindow(build_shell_view_model())
    window.facts_pane.clear_button.click()
    return window


def filled_window() -> MainWindow:
    """A window with a minimal projectable plan typed into the facts tab."""
    window = blank_window()
    facts = window.facts_pane
    facts.person_form.set_value("date_of_birth", "1991-02-01")
    facts.person_form.set_value("tax_residency", str(RUK_RESIDENCY))
    facts.person_form.set_value("target_retirement_age", "60")
    facts.spending_form.set_value("annual_spending_real", "18000")
    wrapper_form = facts.wrappers.add_entry()
    wrapper_form.set_value("kind", str(ISA_KIND))
    wrapper_form.set_value("balance", "25000")
    return window


class TestLaunchExample:
    """The window opens with the §4.9 example plan projected."""

    def test_opens_with_the_example_projected(self) -> None:
        """First launch shows a filled form, live output, and the note."""
        view_model = build_shell_view_model()
        window = MainWindow(view_model)
        facts = window.facts_pane
        assert facts.status_label.text() == view_model.facts_form.example_note
        assert facts.person_form.values()["date_of_birth"] != ""
        assert len(facts.wrappers.forms) == 2
        assert window.inspector_pane.facts_table.rowCount() > 0

    def test_about_dialog_carries_the_wordmark_and_disclaimer(self) -> None:
        """The About dialog heads the §1 disclaimer with the brand wordmark."""
        window = MainWindow(build_shell_view_model())
        dialog = window.about_dialog()
        wordmark = dialog.wordmark_label.pixmap()
        assert not wordmark.isNull()
        assert "glidepath" in dialog.body_label.text()

    def test_clear_button_resets_the_form_and_the_session(self) -> None:
        """One click back to a blank form and an empty projection."""
        view_model = build_shell_view_model()
        window = MainWindow(view_model)
        window.facts_pane.clear_button.click()
        facts = window.facts_pane
        assert facts.status_label.text() == view_model.facts_form.cleared_note
        assert facts.person_form.values()["date_of_birth"] == ""
        assert facts.wrappers.values_list() == ()
        assert facts.db_pensions.values_list() == ()
        assert window.inspector_pane.facts_table.rowCount() == 0


class TestFactsToInspectorFlow:
    """The two tabs share one session state through the app layer."""

    def test_valid_submission_projects_and_fills_the_inspector(self) -> None:
        """Saving facts runs the projection and re-renders the inspector."""
        window = filled_window()
        window.facts_pane.submit_button.click()
        assert "Projection updated" in window.facts_pane.status_label.text()
        assert window.inspector_pane.facts_table.rowCount() > 0
        assert window.inspector_pane.decisions_table.rowCount() > 0
        assert "Projected" in window.inspector_pane.summary_label.text()
        assert "Run manifest" in window.inspector_pane.summary_label.toolTip()

    def test_successful_save_seeds_row_entity_ids(self) -> None:
        """A typed row adopts its minted id on save (§4.3).

        Without the write-back a resave would mint a fresh entity and
        orphan any scenario override created in between.
        """
        window = filled_window()
        window.facts_pane.submit_button.click()
        [values] = window.facts_pane.wrappers.values_list()
        minted_id = values[ENTITY_ID_KEY]
        assert minted_id != ""
        window.facts_pane.submit_button.click()
        [resubmitted] = window.facts_pane.wrappers.values_list()
        assert resubmitted[ENTITY_ID_KEY] == minted_id

    def test_invalid_submission_reports_field_errors(self) -> None:
        """An empty submission lists the missing required fields."""
        window = blank_window()
        window.facts_pane.submit_button.click()
        status = window.facts_pane.status_label.text()
        assert "required" in status
        assert "Date of birth" in status
        assert window.inspector_pane.facts_table.rowCount() == 0

    def test_override_through_the_inspector_re_stamps_the_row(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A double-click override lands in the session state (§1)."""
        window = MainWindow(build_shell_view_model())
        pane = window.inspector_pane
        target = next(
            index
            for index in range(pane.assumptions_table.rowCount())
            if pane.assumption_row(index).key == "inflation.cpi"
        )

        class AcceptingDialog:
            """Dialog double that accepts a scripted value."""

            @staticmethod
            def getText(  # noqa: N802 - Qt API name
                _parent: object, _title: str, _label: str, *, text: str = ""
            ) -> tuple[str, bool]:
                """Accept with the scripted override value."""
                del text
                return ("0.03", True)

        monkeypatch.setattr(inspector_module, "QInputDialog", AcceptingDialog)
        pane.assumptions_table.cellDoubleClicked.emit(target, 0)
        updated = next(
            pane.assumption_row(index)
            for index in range(pane.assumptions_table.rowCount())
            if pane.assumption_row(index).key == "inflation.cpi"
        )
        assert updated.status == "Your override"
        assert updated.value == "0.03"
        assert pane.status_label.text() == ""

    def test_a_rejected_override_lands_on_the_status_line(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An unparseable override value surfaces the app-layer rejection.

        The row keeps its previous value: a rejected override never
        reaches the session state (§1).
        """
        window = MainWindow(build_shell_view_model())
        pane = window.inspector_pane
        target = next(
            index
            for index in range(pane.assumptions_table.rowCount())
            if pane.assumption_row(index).key == "inflation.cpi"
        )
        before = pane.assumption_row(target)
        monkeypatch.setattr(
            inspector_module,
            "QInputDialog",
            SimpleNamespace(getText=lambda *_args, **_kwargs: ("not a rate", True)),
        )
        pane.assumptions_table.cellDoubleClicked.emit(target, 0)
        after = pane.assumption_row(target)
        assert pane.status_label.text() != ""
        assert after.value == before.value
        assert after.status == before.status


class TestOverviewNavigation:
    """The desktop entry points and controls take the user through real pages."""

    def test_example_and_start_actions(self) -> None:
        """The user can look around, then start free of the sample data."""
        window = MainWindow(build_shell_view_model())
        window.show()
        assert window.tabs.currentWidget() is window.home
        assert window.home.chart.isVisible()
        assert window.example_bar.isVisible()
        window.explore_button.click()
        assert not window.explore_button.isVisible()
        window.start_button.click()
        assert window.tabs.currentWidget() is window.facts_pane
        assert not window.example_bar.isVisible()
        assert window.facts_pane.step_listed("spending")
        assert not window.facts_pane.wrappers.forms
        assert window.home.message.text()
        window.facts_pane.submit_button.click()
        assert window.tabs.currentWidget() is window.facts_pane

    def test_age_comparison_then_edit(self) -> None:
        """Comparisons are temporary and edits clear an old comparison."""
        window = MainWindow(build_shell_view_model())
        window.show()
        original = window.home.amount.text()
        window.home.action.click()
        page = window.what_if
        assert window.tabs.currentWidget() is page
        assert page.age.text() == "62"
        page.age.setText("60")
        page.age.returnPressed.emit()
        assert page.amount.text() != original
        assert page.difference.text()
        assert page.legend.isVisible()
        assert window.home.amount.text() == original
        assert window.scenarios_pane.scenario_list.count() == 0
        assert len(page.chart.chart().series()) == 3
        page.age.setText("invalid")
        page.action.click()
        assert page.message.isVisible()
        assert page.amount.text() == original
        page.age.setText("65")
        page.action.click()
        assert not page.message.isVisible()
        page.edit.click()
        facts = window.facts_pane
        assert facts.isVisible()
        assert facts.person_form.values()["target_retirement_age"] == "62"
        facts.person_form.set_value("target_retirement_age", "61")
        facts.submit_button.click()
        assert window.tabs.currentWidget() is window.home
        assert page.age.text() == "61"
        assert page.amount.text() == window.home.amount.text()
        assert not page.difference.text()

    def test_tools_and_assumptions_remain_reachable(self) -> None:
        """The detail page, tools and provenance table are keyboard controls."""
        window = MainWindow(build_shell_view_model())
        window.show()
        window.home.more.click()
        assert window.charts_pane.isVisible()
        assert not window.charts_pane.retirement_button.isVisible()
        window.charts_pane.tools_button.click()
        assert window.charts_pane.retirement_button.isVisible()
        assert window.charts_pane.drawdown_button.isVisible()
        assert window.charts_pane.backtest_button.isVisible()
        window.home.back.click()
        assert window.home.chart.isVisible()
        window.home.assumptions.click()
        pane = window.inspector_pane
        assert pane.assumptions_table.isVisible()
        assert pane.source_note.text()
        pane.assumptions_table.setCurrentCell(1, 0)
        assert pane.assumption_row(1).source in pane.source_note.text()
        pane.sections.setCurrentWidget(pane.facts_table)
        assert not pane.source_note.isVisible()
