"""Overview and temporary retirement-age comparisons, in today's money.

These always use a single projection at the assumed average returns.
The detailed charts retain their independent run mode and money basis.
"""

from copy import replace
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from glidepath.app.charts import ChartBand
from glidepath.app.outlook import (
    _balance_deflator,
    _retirement_reading,
    _state_pension_quote,
)
from glidepath.app.plan import replanned_state
from glidepath.core import (
    AssumptionKey,
    DecisionTarget,
    Override,
    Scenario,
    age_on,
    int_assumption_value,
    resolve_scenario,
)

if TYPE_CHECKING:
    from glidepath.app.plan import PlanState
    from glidepath.core import Household, PeriodSnapshot, ProjectionResult

START_PLAN = "Start my plan"
EXPLORE = "Explore example"
EXAMPLE = "Example plan"
_AGE_DIGITS = 3
EDIT_PLAN = "Edit your plan"
TRY_AGE = "Try another age"
AGE_LABEL = "Your retirement age"
COMPARE = "Compare"
DETAILS = "Charts and simulations"
SCENARIOS = "Named scenarios"
BACK = "Back to overview"
BACK_TO_AGES = "Back to retirement ages"
ASSUMPTIONS = "View assumptions"
TOOLS = "Retirement tools and backtesting"
SAVINGS = "Savings by tax year"
BASIS = "One projection using average returns. Actual returns will vary."
TODAY = "in today's money"
BASE = "Your plan"
TRIAL = "New age"
AXIS_FORMAT = "£%.0f"
LEGEND = "Solid line — new retirement age      ·      Dashed line — current plan"
EMPTY = "Enter your details in Your plan to see a projection."
INVALID_AGE = "Enter a whole retirement age within the planning period."
NO_SPENDING = "Add retirement spending in Your plan to check how long your money lasts."


@dataclass(frozen=True)
class Overview:
    """A headline and one total per tax year, with an optional comparison."""

    title: str = ""
    amount: str = ""
    at_retirement: Decimal | None = None
    spending: str = ""
    pensions: str = ""
    age: str = ""
    years: tuple[str, ...] = ()
    balances: tuple[Decimal, ...] = ()
    baseline: tuple[Decimal, ...] = ()
    difference: str = ""
    message: str = ""

    def series(self, *, base: bool) -> ChartBand:
        """The selected timeline's legend and tooltip values."""
        if base:
            return ChartBand(BASE, self.baseline)
        return ChartBand(TRIAL if self.baseline else SAVINGS, self.balances)


def _savings(snapshot: PeriodSnapshot) -> Decimal:
    """Use the outlook's closing price level for every household balance."""
    total = sum(
        (w.closing_balance.amount for p in snapshot.persons for w in p.wrappers),
        start=Decimal(0),
    )
    return total / _balance_deflator(snapshot)


def _spending(household: Household, result: ProjectionResult, horizon: int) -> str:
    """Surface the first actual shortfall, even with money still invested."""
    for snapshot in result.snapshots:
        if any(p.shortfall.amount > 0 for p in snapshot.persons):
            year = snapshot.period.start.year
            return f"First projected shortfall in the tax year starting {year}."
    if household.spending is None:
        return NO_SPENDING
    if not any(p.spending_need.amount > 0 for s in result.snapshots for p in s.persons):
        return "No retirement spending falls within this projection."
    target = household.spending.annual_spending_real.value.amount
    need = (
        "your planned spending"
        if household.spending.stage_multipliers
        else f"£{target:,.0f} a year in retirement spending"
    )
    end = (
        f"age {horizon}"
        if len(household.persons) == 1
        else f"the younger partner's age {horizon}"
    )
    return f"This projection covers {need} up to {end}."


def _pensions(household: Household, result: ProjectionResult) -> str:
    """Keep forecast and assumed State Pensions distinct in the summary."""
    lines = []
    for person, owner in zip(
        household.persons, ("Your", "Your partner's"), strict=False
    ):
        quote = _state_pension_quote(person, result.provenance)
        if quote is not None:
            lines.append(f"{owner} {quote.source} starts at {quote.start}.")
    return " ".join(lines)


def build_overview(state: PlanState) -> Overview:
    """Present the base projection, including already-retired households."""
    household, result = state.household, state.result
    if household is None or result is None:
        return Overview(message=state.run_error or EMPTY)
    reading = _retirement_reading(result, household.persons)
    if reading is None:
        return Overview(message="Retirement is outside this projection.")
    balances = tuple(_savings(s) for s in result.snapshots)
    if reading.ages is None:
        title = "Estimated savings at the end of this tax year"
    elif len(reading.ages) == 1:
        title = f"Estimated savings at {reading.ages[0]}"
    else:
        title = f"Household savings at ages {reading.ages[0]} and {reading.ages[1]}"
    return Overview(
        title=title,
        amount=f"£{balances[reading.index]:,.0f}",
        at_retirement=balances[reading.index] if reading.ages else None,
        spending=_spending(
            household,
            result,
            int_assumption_value(
                state.assumptions.get(AssumptionKey.HORIZON_PLANNING_AGE)
            ),
        ),
        pensions=_pensions(household, result),
        age=str(household.persons[0].target_retirement_age.value),
        years=tuple(str(s.period.start.year) for s in result.snapshots),
        balances=balances,
    )


def preview_age(state: PlanState, text: str) -> Overview:
    """Change only the first person's age in a disposable scenario.

    Anchor the run to the displayed projection's date, even across midnight.
    The temporary scenario never joins the user's saved alternatives.
    """
    base = build_overview(state)
    household, result = state.household, state.result
    if not base.balances or household is None or result is None:
        return base
    raw = text.strip()
    age = int(raw) if len(raw) <= _AGE_DIGITS and raw.isdecimal() else 0
    if age == int(base.age):
        return base
    person = household.persons[0]
    birth = person.date_of_birth.value
    if (
        not age_on(birth, result.config.today)
        <= age
        <= age_on(birth, result.snapshots[-1].period.end)
    ):
        return replace(base, message=INVALID_AGE)
    target = DecisionTarget(entity_id=person.id, field_path="target_retirement_age")
    scenario = Scenario(name=TRIAL, overrides=(Override(target=target, value=age),))
    try:
        inputs = resolve_scenario(household, state.assumptions, scenario)
        preview = replanned_state(
            inputs.assumptions,
            inputs.household,
            (),
            today=result.config.today,
            modified=False,
        )
    except ValueError as exc:
        return replace(base, message=str(exc))
    trial = build_overview(preview)
    if trial.message:
        return replace(base, message=trial.message)
    return replace(trial, baseline=base.balances, difference=_difference(base, trial))


def _difference(base: Overview, trial: Overview) -> str:
    """Compare at each retirement, or at the horizon if already retired."""
    if trial.at_retirement is not None and base.at_retirement is not None:
        delta = trial.at_retirement - base.at_retirement
        when = "savings at retirement"
    else:
        delta = trial.balances[-1] - base.balances[-1]
        when = "final savings"
    difference = f"Compared with retiring at {base.age}, {when} are "
    if round(delta) == 0:
        difference += "unchanged."
    else:
        direction = "higher" if delta > 0 else "lower"
        difference += f"£{abs(delta):,.0f} {direction}."
    return difference
