"""Facts entry forms (roadmap 8.2; planning §1, §4.7, §5.1).

The form a shell renders to capture every §5.1 fact — DOB, balances
with ``as_of`` dates, contributions, DB scheme parameters, the state
pension forecast, and the pre-existing access facts — plus the
decisions a projectable plan needs (retirement age,
contribution and commutation choices, planned annuity purchases). The
shell binds
:class:`FactsFormViewModel` to widgets and returns raw text via
:class:`FactsFormData`; parsing back into `Fact`/`Decision`-wrapped
domain objects happens here, so validation and messages stay
UI-agnostic.

The household is one or two persons (roadmap 9.31; planning §4.11):
the partner is strictly optional, entered through the partner section
specs, and every repeatable row names its owning person under
:data:`OWNER_KEY`. With no partner the form renders and parses exactly
as a single-person form always has.
"""

from dataclasses import dataclass, field, fields, is_dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum, auto
from functools import cache
from itertools import chain
from typing import TYPE_CHECKING, Any, Final

from glidepath.core import (
    AnnuityBasis,
    AnnuityPurchase,
    AnnuityType,
    AssetAllocation,
    AssumptionKey,
    ContributionSchedule,
    DBActiveMembership,
    DBPension,
    Decision,
    EntityId,
    Fact,
    FactorTable,
    Household,
    LifeStage,
    Money,
    Person,
    Rate,
    ReliefMechanic,
    RevaluationBasis,
    RevaluationReference,
    Sex,
    SpendingPlan,
    StatePensionRecord,
    TaxResidencyId,
    WithdrawalRule,
    WithdrawalRuleKind,
    Wrapper,
    WrapperKindId,
    new_entity_id,
)
from glidepath.regions.uk import (
    CASH_KIND,
    GIA_KIND,
    ISA_KIND,
    LISA_KIND,
    RUK_RESIDENCY,
    SCOTLAND_RESIDENCY,
    SIPP_KIND,
    WORKPLACE_DC_KIND,
    UkAgeError,
    UkAgeRules,
    UkWrapperRuleset,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence


class FieldKind(Enum):
    """How a shell should render one form field.

    The kind also tells a shell how wide the entry should be (roadmap
    11.3): amounts and short numbers are sized to what they hold rather
    than spanning the window.
    """

    TEXT = auto()
    """A free-text entry; parsing happens in the app layer."""
    MONEY = auto()
    """An amount in pounds: a short entry with a £ prefix, shown with
    thousands separators (:func:`money_display_text`); the parser
    accepts the symbol and separators."""
    NUMBER = auto()
    """A short number — an age, a rate, a fraction, a multiplier."""
    CHOICE = auto()
    """A pick-one list of :class:`ChoiceOption` entries."""
    DATE = auto()
    """A date entry. The raw value stays ISO text (``YYYY-MM-DD``) and
    blank keeps its meaning (today for ``as_of`` fields, none for
    optional facts), so shells must keep typing and blankness first-
    class — a calendar is an assist, never the only input."""


@dataclass(frozen=True)
class ChoiceOption:
    """One selectable option: the stable value and its display label."""

    value: str
    label: str


class FieldLevel(Enum):
    """Which view shows a field or section (planning §4.13, roadmap 11.1).

    Both views are the same form — one spec, one parser — and differ
    only in what they show; a field holding a value, or carrying a
    submission error, shows in every view regardless of its level.
    """

    ESSENTIAL = auto()
    """Shown in Simple and Detailed: who you are and what you have."""
    STANDARD = auto()
    """Shown in Detailed only."""
    ADVANCED = auto()
    """Detailed only, behind the section's "More options" (roadmap 10.1)."""


class FormView(Enum):
    """The facts form's two views (planning §4.13, roadmap 11.1)."""

    SIMPLE = "simple"
    DETAILED = "detailed"


@dataclass(frozen=True)
class FieldSpec:
    """One form field a shell renders and returns raw text for.

    ``required`` marks the fields a submission cannot omit — shells
    flag them visibly (roadmap 10.2). ``level`` says which view shows
    the field (§4.13): ``ADVANCED`` fields sit behind the section's
    "More options" disclosure (roadmap 10.1). ``essential_when`` makes
    a standard field essential while another field of the same
    section holds one of the named values — the tax relief method,
    needed in Simple only for a workplace pension. A field holding a
    value, or carrying a submission error, must be shown rather than
    stay hidden, whatever the view.
    """

    key: str
    label: str
    kind: FieldKind = FieldKind.TEXT
    hint: str = ""
    required: bool = False
    level: FieldLevel = FieldLevel.STANDARD
    choices: tuple[ChoiceOption, ...] = ()
    essential_when: tuple[str, frozenset[str]] | None = None

    @property
    def advanced(self) -> bool:
        """Whether the field sits behind "More options" (roadmap 10.1)."""
        return self.level is FieldLevel.ADVANCED


@dataclass(frozen=True)
class SectionSpec:
    """One titled group of fields; repeatable sections list entities.

    ``level`` says which view shows the section (§4.13): Simple shows
    only essential sections, plus any section holding a value.
    ``summary`` is the one line a shell shows under the title, with the
    full ``description`` behind a details toggle (roadmap 11.3); a
    section without a summary shows its description as it is.
    """

    key: str
    title: str
    description: str
    fields: tuple[FieldSpec, ...]
    repeatable: bool = False
    add_label: str = ""
    remove_label: str = ""
    level: FieldLevel = FieldLevel.STANDARD
    summary: str = ""


def simple_view_shows(
    section: SectionSpec, spec: FieldSpec, values: Mapping[str, str]
) -> bool:
    """Whether Simple shows ``spec`` for its own sake (planning §4.13).

    True for an essential field of an essential section, and for a
    field whose ``essential_when`` condition holds on the section's
    current ``values``. Shells show any other field too while it holds
    a value or carries an error — that invariant is theirs to apply,
    since only they know what the user has typed.
    """
    if section.level is not FieldLevel.ESSENTIAL:
        return False
    if spec.level is FieldLevel.ESSENTIAL:
        return True
    if spec.essential_when is None:
        return False
    controlling_key, values_shown_for = spec.essential_when
    return values.get(controlling_key, "") in values_shown_for


def form_view_from_token(token: str | None) -> FormView:
    """The stored view preference, Simple when absent or unknown (§4.13)."""
    for view in FormView:
        if view.value == token:
            return view
    return FormView.SIMPLE


@dataclass(frozen=True)
class FormStep:
    """One step of the facts form's side list (roadmap 11.2).

    ``sections`` names the :class:`SectionSpec` keys the step's page
    holds, in display order. Steps can be visited in any order; one
    save still submits every step.
    """

    key: str
    label: str
    sections: tuple[str, ...]


STEP_ERROR_SUFFIX: Final = " ⚠"
"""Appended to a step's label while a section on it shows an error."""


@dataclass(frozen=True)
class FactsFormViewModel:
    """The whole facts entry screen (roadmap 8.2, 9.31).

    The partner sections mirror the person/state-pension/repeatable
    sections under their own keys and copy ("About you" / "About your
    partner"); a shell shows them only while a partner is on the form
    (planning §4.11 — the partner is strictly optional).
    """

    title: str
    intro: str
    person: SectionSpec
    spending: SectionSpec
    retirement_income: SectionSpec
    """The household's income-preference and withdrawal-strategy
    section (roadmap 10.3)."""
    state_pension: SectionSpec
    wrapper: SectionSpec
    db_pension: SectionSpec
    annuity_purchase: SectionSpec
    partner: SectionSpec
    partner_state_pension: SectionSpec
    partner_wrapper: SectionSpec
    partner_db_pension: SectionSpec
    partner_annuity_purchase: SectionSpec
    submit_label: str
    clear_label: str
    """The button that empties the whole form (planning §4.9)."""
    example_note: str
    """Status shown while the launch example is on screen (§4.9)."""
    cleared_note: str
    """Status shown after the form is cleared (§4.9)."""
    add_partner_label: str
    """The one explicit action that puts a partner on the form (§4.11)."""
    remove_partner_label: str
    """The action that takes the partner off the form again (§4.11)."""
    remove_partner_confirm: str
    """The confirmation a shell must show before removing the partner —
    removal deletes every partner row (§4.11)."""
    drawdown_only_confirm: str
    """The confirmation a shell must show before switching the income
    preference back to drawdown-only while annuity purchases exist —
    the switch deletes every purchase row (roadmap 10.3)."""
    view_labels: Mapping[FormView, str] = field(default_factory=dict)
    """The view switch's labels, one per :class:`FormView` (§4.13)."""
    simple_view_note: str = ""
    """The one line Simple shows naming what Detailed adds (§4.13)."""
    steps: tuple[FormStep, ...] = ()
    """The side list's steps, each naming the sections on its page (11.2)."""

    @property
    def sections(self) -> tuple[SectionSpec, ...]:
        """Every section, singular and repeatable alike."""
        return (
            self.person,
            self.spending,
            self.retirement_income,
            self.state_pension,
            self.wrapper,
            self.db_pension,
            self.annuity_purchase,
            self.partner,
            self.partner_state_pension,
            self.partner_wrapper,
            self.partner_db_pension,
            self.partner_annuity_purchase,
        )


@dataclass(frozen=True)
class PersonFormData:
    """One person's raw section text: their facts and state pension."""

    person: Mapping[str, str] = field(default_factory=dict)
    state_pension: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class FactsFormData:
    """Raw text captured by a shell, keyed exactly like the specs.

    ``persons`` holds one entry per person on the form (1..2, roadmap
    9.31), first entry first person. Each repeatable-section row may
    additionally carry its entity id under :data:`ENTITY_ID_KEY` and
    its owning person under :data:`OWNER_KEY`, both opaque to the
    rendered fields.
    """

    persons: tuple[PersonFormData, ...] = (PersonFormData(),)
    spending: Mapping[str, str] = field(default_factory=dict)
    retirement_income: Mapping[str, str] = field(default_factory=dict)
    wrappers: tuple[Mapping[str, str], ...] = ()
    db_pensions: tuple[Mapping[str, str], ...] = ()
    annuity_purchases: tuple[Mapping[str, str], ...] = ()


ENTITY_ID_KEY: Final = "entity_id"
"""Reserved key of a repeatable-section row's entity id (§4.3).

Never a rendered field: shells carry it opaquely per section instance
so wrappers, DB pensions, and annuity purchases keep their stable ids
— and with them any scenario overrides targeting them — through
edits, reordering, and row deletion alike. Empty or absent means a
new entity; any other value is the id, verbatim — ids only ever
originate from a parsed household."""

OWNER_KEY: Final = "owner"
"""Reserved key of a repeatable-section row's owning person (§4.11).

Never a rendered field: the position ("0" or "1") of the owning person
in :attr:`FactsFormData.persons`. Empty or absent means the first
person, so a single-person submission needs no owner keys and parses
exactly as before the partner existed (roadmap 9.31)."""


@dataclass(frozen=True)
class FormError:
    """One rejected field (or section, when ``field_key`` is empty)."""

    section: str
    index: int | None
    field_key: str
    message: str


@dataclass(frozen=True)
class FactsFormResult:
    """A parsed household, or the errors preventing one."""

    household: Household | None
    errors: tuple[FormError, ...]


@dataclass(frozen=True)
class FactsSubmissionOutcome:
    """What a shell renders after a facts submission (roadmap 10.2).

    ``status`` is the status-line text (the saved message, or the
    errors formatted by :func:`format_form_errors`); ``errors`` carries
    the structured rejections so a shell can flag each field inline
    and scroll the first one into view — empty on success.
    """

    status: str
    errors: tuple[FormError, ...] = ()


_REQUIRED_MESSAGE = "this field is required"
_DATE_MESSAGE = "enter a date as YYYY-MM-DD"
_MONEY_MESSAGE = "enter an amount of money, e.g. 1250 or 1250.50"
_INT_MESSAGE = "enter a whole number"
_DECIMAL_MESSAGE = "enter a plain number, e.g. 0.05"
_CHOICE_MESSAGE = "pick one of the listed options"
_FACTORS_MESSAGE = "enter age:factor pairs separated by commas, e.g. 60:0.75, 65:1"
_CONTRIBUTIONS_NEED_EMPLOYEE = (
    "enter the employee contribution (0 is fine) to record contributions"
)
_JOINT_NEEDS_PARTNER_MESSAGE = (
    "a joint-life purchase needs a partner in the plan to receive the income"
)
_MEMBERSHIP_NEEDS_RATE = (
    "enter the accrual rate to record active membership; blank means deferred"
)
_MEMBERSHIP_NEEDS_SALARY = "active membership needs the pensionable salary"
_LEFT_OUT_WITH_DETAILS = (
    "leave the forecast and deferral blank to leave the State Pension out"
)
_RELIEF_NOT_PERMITTED = "this kind of account cannot take that tax relief method"
_FORECAST_DATE_WITHOUT_AMOUNT = (
    "a forecast date needs the forecast amount — enter it, or clear the date"
)
_RELIEF_NEEDED = (
    "choose how this pension gets tax relief — your payslip shows net "
    "pay or relief at source"
)
_PROTECTED_NEEDS_FORECAST = (
    "a protected payment is part of the DWP forecast — enter the forecast too"
)
_MULTIPLIERS_NEED_SPENDING = (
    "enter the annual spending need for the stage multipliers to scale"
)
_DUPLICATE_LABEL_MESSAGE = "another account already has this name"
_PERSON_COUNT_MESSAGE = "the form carries one or two persons"
_OWNER_MESSAGE = "this row's owner is not a person on the form"

_AS_OF_HINT = "YYYY-MM-DD; blank means today"

_PERSON_SECTIONS: Final = (
    ("person", "state_pension"),
    ("partner", "partner_state_pension"),
)
"""Per-person (person, state-pension) section keys, by form position."""
_WRAPPER_SECTIONS: Final = ("wrapper", "partner_wrapper")
_DB_PENSION_SECTIONS: Final = ("db_pension", "partner_db_pension")
_ANNUITY_PURCHASE_SECTIONS: Final = ("annuity_purchase", "partner_annuity_purchase")

_STAGE_MULTIPLIER_FIELDS: Final[tuple[tuple[str, LifeStage], ...]] = (
    ("go_go_multiplier", LifeStage.GO_GO),
    ("slow_go_multiplier", LifeStage.SLOW_GO),
    ("no_go_multiplier", LifeStage.NO_GO),
)
"""The retirement sub-stage multiplier fields the spending section offers.

The whole-retirement ``DECUMULATION`` key stays form-less — scaling all
of retirement is what the annual spending amount itself expresses — so
a plan carrying one still refuses the facts form (§4.5).
"""

_SELECT_OPTION = ChoiceOption(value="", label="Select…")
"""The blank first option of every required choice: a real value must
be picked, never pre-selected (planning §1 — facts are stated, not
guessed)."""

CLAIM_MARRIAGE_ALLOWANCE_KEY: Final = "claim_marriage_allowance"
"""The partner-section field carrying the household claim decision (9.32)."""

_CLAIM_OPTIONS: Final[Mapping[str, bool]] = {"yes": True, "no": False}
"""Domain values of the marriage-allowance claim choice; blank = default."""

INCOME_PREFERENCE_KEY: Final = "income_preference"
"""The retirement-income section's drawdown-vs-annuity preference (10.3).

A disclosure control, not a stored decision: the plan's actual annuity
preference *is* its annuity purchases (wholly decision records, §5.1),
so this field only tells a shell whether to offer the purchase
sections. Reloading a plan re-derives it from whether any purchases
exist."""

WITHDRAWAL_STRATEGY_KEY: Final = "withdrawal_strategy"
"""The retirement-income section's strategy choice field (10.3)."""

WITHDRAWAL_RATE_KEY: Final = "withdrawal_rate"
"""The fixed-percentage strategy's annual rate field, in percent (10.3)."""

INCOME_PREFERENCE_ANNUITY: Final = "annuity"
"""The preference token that reveals the annuity purchase sections."""

_INCOME_PREFERENCES: Final[Mapping[str, str]] = {
    INCOME_PREFERENCE_ANNUITY: INCOME_PREFERENCE_ANNUITY,
}
"""Valid non-blank income-preference tokens; blank = drawdown only."""

_WITHDRAWAL_STRATEGIES: Final[Mapping[str, WithdrawalRuleKind]] = {
    "fixed_real": WithdrawalRuleKind.FIXED_REAL,
    "fixed_percent": WithdrawalRuleKind.FIXED_PERCENT,
    "guardrails": WithdrawalRuleKind.GUARDRAILS,
    "natural_yield": WithdrawalRuleKind.NATURAL_YIELD,
}
"""Domain values of the withdrawal-strategy choice; blank = default."""

_WITHDRAWAL_STRATEGY_KEYS: Final[Mapping[WithdrawalRuleKind, str]] = {
    value: key for key, value in _WITHDRAWAL_STRATEGIES.items()
}

_WITHDRAWAL_RATE_REQUIRED = (
    "the fixed-percentage strategy needs its annual percentage of the pot"
)
PERCENT_OF_POT_KEY: Final = "percent_of_pot"
"""The annuity purchase's pot-share field, entered in percent (10.3)."""
_POT_PERCENT_MESSAGE = "enter a percentage over 0 up to 100, e.g. 50"
_WITHDRAWAL_RATE_UNUSED = (
    "only the fixed-percentage strategy takes a rate — leave blank"
)

SHOW_ADVANCED_LABEL: Final = "More options"
"""The disclosure that reveals a section's advanced fields (10.1)."""

HIDE_ADVANCED_LABEL: Final = "Fewer options"
"""The disclosure that tucks a section's advanced fields away (10.1)."""

SHOW_DETAILS_LABEL: Final = "More about this"
"""The toggle that reveals a section's full description (11.3)."""

HIDE_DETAILS_LABEL: Final = "Less"
"""The toggle that tucks a section's full description away (11.3)."""

EDIT_ROW_LABEL: Final = "Edit"
"""The action that opens a collapsed row's fields (roadmap 11.4)."""

DONE_ROW_LABEL: Final = "Done"
"""The action that collapses an open row back to its summary (11.4)."""


def _choice_label(section: SectionSpec, key: str, value: str) -> str:
    """The display label of ``value`` in ``section``'s ``key`` choice."""
    for spec in section.fields:
        if spec.key == key:
            for option in spec.choices:
                if option.value == value:
                    return option.label
    return value


def _amount_sum(*texts: str) -> Decimal | None:
    """The sum of the readable amounts among ``texts``; ``None`` if none."""
    total: Decimal | None = None
    for text in texts:
        cleaned = text.replace("£", "").replace(",", "").strip()
        if not cleaned:
            continue
        try:
            amount = Decimal(cleaned)
        except InvalidOperation:
            continue
        if amount.is_finite():
            total = amount if total is None else total + amount
    return total


def _account_summary(section: SectionSpec, values: Mapping[str, str]) -> list[str]:
    """An account row's summary parts: name, balance, money paid in."""
    kind = values.get("kind", "")
    name = values.get("label", "").strip()
    if not name and kind:
        name = _choice_label(section, "kind", kind)
    parts = [name or section.title]
    balance = _amount_sum(
        values.get("balance", ""), values.get("crystallised_balance", "")
    )
    if balance is not None:
        parts.append(f"£{money_display_text(str(balance))}")
    paid_in = _amount_sum(
        values.get("employee_contribution", ""),
        values.get("employer_contribution", ""),
    )
    if paid_in:
        parts.append(f"£{money_display_text(str(paid_in))} a year paid in")
    return parts


def _db_pension_summary(section: SectionSpec, values: Mapping[str, str]) -> list[str]:
    """A DB pension row's summary parts: the pension and when it starts.

    The amount is the accrued pension as stated, before any early or
    late factor or commutation; the age is the chosen claim age when
    one is set, else the normal pension age.
    """
    parts = [section.title]
    accrued = values.get("accrued_annual_pension", "").strip()
    if accrued:
        parts.append(f"£{money_display_text(accrued)} a year accrued")
    age = (
        values.get("taken_at_age", "").strip()
        or values.get("normal_pension_age", "").strip()
    )
    if age:
        parts.append(f"from age {age}")
    return parts


def _annuity_summary(section: SectionSpec, values: Mapping[str, str]) -> list[str]:
    """An annuity row's summary parts: when, how much, which kind."""
    parts = [section.title]
    age = values.get("at_age", "").strip()
    if age:
        parts.append(f"at age {age}")
    percent = values.get(PERCENT_OF_POT_KEY, "").strip()
    if percent:
        parts.append(f"{percent}% of the pension pot")
    kind = values.get("annuity_type", "")
    if kind:
        parts.append(_choice_label(section, "annuity_type", kind))
    return parts


def row_summary(section: SectionSpec, values: Mapping[str, str]) -> str:
    """One repeatable row as a single line for its card (roadmap 11.4).

    Built from the row's raw text — what will submit — so the card can
    never claim more than the fields hold: an account reads "Workplace
    DC pension · £48,000 · £7,350 a year paid in", a DB pension its
    annual amount and start age, an annuity purchase its age, share
    and type. Blank parts are left out.
    """
    base = section.key.removeprefix("partner_")
    builders: Mapping[str, Callable[[SectionSpec, Mapping[str, str]], list[str]]] = {
        "wrapper": _account_summary,
        "db_pension": _db_pension_summary,
        "annuity_purchase": _annuity_summary,
    }
    builder = builders.get(base)
    parts = [section.title] if builder is None else builder(section, values)
    return " · ".join(parts)


def money_display_text(text: str) -> str:
    """An amount as the form shows it: thousands separators (roadmap 11.3).

    ``48000`` shows as ``48,000`` and ``1234.5`` as ``1,234.5`` — the
    digits typed are kept, only separators are added, and the £ sign
    is the shell's prefix rather than part of the text. Anything that
    does not read as a plain amount is returned untouched so the parser
    can report it.
    """
    cleaned = text.replace("£", "").replace(",", "").strip()
    if not cleaned or "e" in cleaned.lower():
        return text
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return text
    if not amount.is_finite():
        return text
    return format(amount, ",")


REQUIRED_MARKER: Final = "*"
"""The marker a shell appends to a required field's label (10.2)."""

_SEXES: Mapping[str, Sex] = {"female": Sex.FEMALE, "male": Sex.MALE}
STATE_PENSION_INCLUDED_KEY: Final = "included"
"""The state pension section's include-or-leave-out choice (§4.13)."""
STATE_PENSION_LEFT_OUT: Final = "no"
"""The choice token that leaves the person's State Pension out."""
_STATE_PENSION_LEFT_OUT_OPTIONS: Mapping[str, bool] = {STATE_PENSION_LEFT_OUT: True}
_RESIDENCIES: Mapping[str, TaxResidencyId] = {
    str(RUK_RESIDENCY): RUK_RESIDENCY,
    str(SCOTLAND_RESIDENCY): SCOTLAND_RESIDENCY,
}
_WRAPPER_KINDS: Mapping[str, WrapperKindId] = {
    str(WORKPLACE_DC_KIND): WORKPLACE_DC_KIND,
    str(SIPP_KIND): SIPP_KIND,
    str(ISA_KIND): ISA_KIND,
    str(LISA_KIND): LISA_KIND,
    str(GIA_KIND): GIA_KIND,
    str(CASH_KIND): CASH_KIND,
}
_PENSION_KINDS = frozenset({WORKPLACE_DC_KIND, SIPP_KIND})
"""Kinds whose wrappers may carry a crystallised (drawdown) balance."""
_CASH_ALLOCATION = AssetAllocation(equity=Decimal(0), bonds=Decimal(0), cash=Decimal(1))
_HUNDRED = Decimal(100)
_CASH_EQUITY_MESSAGE = "Cash accounts always hold cash — leave blank."
_EQUITY_PERCENT_MESSAGE = "Enter a percentage from 0 to 100."
"""A cash account holds cash — never the glide path (roadmap 9.2)."""
_RELIEF_MECHANICS: Mapping[str, ReliefMechanic] = {
    "relief_at_source": ReliefMechanic.RELIEF_AT_SOURCE,
    "net_pay": ReliefMechanic.NET_PAY,
}
_ESCALATIONS: Mapping[str, AssumptionKey] = {
    "earnings": AssumptionKey.EARNINGS_GROWTH_REAL,
}
_FIXED_ESCALATION = "fixed"
"""The escalation choice for contributions fixed in nominal terms (#238)."""
_REVALUATION_REFERENCES: Mapping[str, RevaluationReference] = {
    "cpi": RevaluationReference.CPI,
    "fixed": RevaluationReference.FIXED,
    "none": RevaluationReference.NONE,
}
_ANNUITY_TYPES: Mapping[str, AnnuityType] = {
    "level": AnnuityType.LEVEL,
    "escalating": AnnuityType.ESCALATING,
    "inflation_linked": AnnuityType.INFLATION_LINKED,
}
_SURVIVOR_FRACTIONS: Mapping[str, Decimal] = {
    "50": Decimal("0.5"),
    "66": Decimal("0.66"),
    "100": Decimal(1),
}
"""The §6 joint-life survivor options as form tokens (roadmap 9.34)."""

_SEX_KEYS: Mapping[Sex, str] = {value: key for key, value in _SEXES.items()}
_RELIEF_KEYS: Mapping[ReliefMechanic, str] = {
    value: key for key, value in _RELIEF_MECHANICS.items()
}
_ESCALATION_KEYS: Mapping[AssumptionKey, str] = {
    value: key for key, value in _ESCALATIONS.items()
}
_REVALUATION_KEYS: Mapping[RevaluationReference, str] = {
    value: key for key, value in _REVALUATION_REFERENCES.items()
}
_ANNUITY_TYPE_KEYS: Mapping[AnnuityType, str] = {
    value: key for key, value in _ANNUITY_TYPES.items()
}
_SURVIVOR_FRACTION_KEYS: Mapping[Decimal, str] = {
    value: key for key, value in _SURVIVOR_FRACTIONS.items()
}


@dataclass
class _FormContext:
    """Shared parsing state for one submission."""

    recorded_on: datetime
    default_as_of: date
    errors: list[FormError]


class _SectionReader:
    """Parses one section instance's raw values, accumulating errors."""

    def __init__(
        self,
        context: _FormContext,
        section: str,
        values: Mapping[str, str],
        index: int | None = None,
    ) -> None:
        """Bind the reader to one section instance's raw values."""
        self._context = context
        self._section = section
        self._values = values
        self._index = index
        self._failed = False

    @property
    def ok(self) -> bool:
        """Whether every value read so far parsed cleanly."""
        return not self._failed

    @property
    def recorded_on(self) -> datetime:
        """The submission's provenance timestamp."""
        return self._context.recorded_on

    def error(self, field_key: str, message: str) -> None:
        """Record a parse failure against ``field_key``."""
        self._failed = True
        self._context.errors.append(
            FormError(self._section, self._index, field_key, message)
        )

    def raw(self, field_key: str) -> str:
        """The stripped raw text for ``field_key`` (empty when absent)."""
        return self._values.get(field_key, "").strip()

    def date_value(self, field_key: str, *, required: bool = False) -> date | None:
        """An ISO date, or ``None`` when blank or unparsable."""
        text = self.raw(field_key)
        if not text:
            if required:
                self.error(field_key, _REQUIRED_MESSAGE)
            return None
        try:
            return date.fromisoformat(text)
        except ValueError:
            self.error(field_key, _DATE_MESSAGE)
            return None

    def as_of(self, field_key: str) -> date:
        """An ``as_of`` date, defaulting to the submission day when blank."""
        parsed = self.date_value(field_key)
        return self._context.default_as_of if parsed is None else parsed

    def money(self, field_key: str, *, required: bool = False) -> Money | None:
        """A money amount, tolerating a currency symbol and separators."""
        text = self.raw(field_key)
        if not text:
            if required:
                self.error(field_key, _REQUIRED_MESSAGE)
            return None
        cleaned = text.replace("£", "").replace(",", "").strip()
        try:
            amount = Decimal(cleaned)
        except InvalidOperation:
            self.error(field_key, _MONEY_MESSAGE)
            return None
        if not amount.is_finite():
            self.error(field_key, _MONEY_MESSAGE)
            return None
        return Money(amount)

    def int_value(self, field_key: str, *, required: bool = False) -> int | None:
        """A whole number."""
        text = self.raw(field_key)
        if not text:
            if required:
                self.error(field_key, _REQUIRED_MESSAGE)
            return None
        try:
            return int(text, 10)
        except ValueError:
            self.error(field_key, _INT_MESSAGE)
            return None

    def decimal_value(
        self, field_key: str, *, required: bool = False
    ) -> Decimal | None:
        """A plain (finite) decimal number."""
        text = self.raw(field_key)
        if not text:
            if required:
                self.error(field_key, _REQUIRED_MESSAGE)
            return None
        try:
            value = Decimal(text)
        except InvalidOperation:
            self.error(field_key, _DECIMAL_MESSAGE)
            return None
        if not value.is_finite():
            self.error(field_key, _DECIMAL_MESSAGE)
            return None
        return value

    def choice[T](self, field_key: str, options: Mapping[str, T]) -> T | None:
        """The domain value behind a choice field, ``None`` when blank."""
        text = self.raw(field_key)
        if not text:
            return None
        if text not in options:
            self.error(field_key, _CHOICE_MESSAGE)
            return None
        return options[text]

    def factor_table(self, field_key: str) -> FactorTable | None:
        """An age→factor table from ``age:factor`` comma-separated pairs."""
        text = self.raw(field_key)
        if not text:
            return None
        factors: dict[int, Decimal] = {}
        for chunk in text.split(","):
            age_text, sep, factor_text = chunk.partition(":")
            if not sep:
                self.error(field_key, _FACTORS_MESSAGE)
                return None
            try:
                age = int(age_text.strip(), 10)
                factor = Decimal(factor_text.strip())
            except ValueError, InvalidOperation:
                self.error(field_key, _FACTORS_MESSAGE)
                return None
            if not factor.is_finite():
                self.error(field_key, _FACTORS_MESSAGE)
                return None
            factors[age] = factor
        try:
            return FactorTable(factors=factors)
        except ValueError as exc:
            self.error(field_key, str(exc))
            return None

    def fact_of[T](
        self, value: T | None, as_of_field: str | None = None
    ) -> Fact[T] | None:
        """Wrap a parsed value as a fact dated by ``as_of_field``.

        Only statement-dated facts (balances, the DWP forecast) offer
        an ``as_of`` field; every other fact passes no field and is
        dated the day it was entered.
        """
        if value is None:
            return None
        as_of = (
            self._context.default_as_of
            if as_of_field is None
            else self.as_of(as_of_field)
        )
        return Fact(value=value, as_of=as_of, recorded_on=self.recorded_on)

    def decision_of[T](self, value: T | None) -> Decision[T] | None:
        """Wrap a parsed value as a decision recorded at submission time."""
        if value is None:
            return None
        return Decision(value=value, recorded_on=self.recorded_on)


def _spending_from(reader: _SectionReader) -> SpendingPlan | None:
    """The spending plan, or ``None`` when the section is blank."""
    spending_fact = reader.fact_of(reader.money("annual_spending_real"))
    multipliers = {
        stage: value
        for field_key, stage in _STAGE_MULTIPLIER_FIELDS
        if (value := reader.decimal_value(field_key)) is not None
    }
    if spending_fact is None:
        # An unparsable amount already carries its own field error; only
        # a genuinely blank one needs the "enter the need" prompt.
        if multipliers and not reader.raw("annual_spending_real"):
            reader.error("annual_spending_real", _MULTIPLIERS_NEED_SPENDING)
        return None
    try:
        return SpendingPlan(
            annual_spending_real=spending_fact,
            stage_multipliers=multipliers or None,
        )
    except ValueError as exc:
        reader.error("", str(exc))
        return None


def _withdrawal_strategy_from(
    reader: _SectionReader,
) -> Decision[WithdrawalRule] | None:
    """The withdrawal-strategy decision, or ``None`` for the default.

    The strategy is a choice like any other (planning §5.1): blank
    keeps the fixed-real default with nothing recorded, an explicit
    pick records a decision. The fixed-percentage strategy needs its
    annual percentage; a rate entered under any other strategy is
    refused rather than silently ignored. The income-preference field
    is validated but never stored — it is a disclosure control
    (:data:`INCOME_PREFERENCE_KEY`).
    """
    reader.choice(INCOME_PREFERENCE_KEY, _INCOME_PREFERENCES)
    kind = reader.choice(WITHDRAWAL_STRATEGY_KEY, _WITHDRAWAL_STRATEGIES)
    rate_percent = reader.decimal_value(WITHDRAWAL_RATE_KEY)
    if kind is not WithdrawalRuleKind.FIXED_PERCENT:
        if rate_percent is not None:
            reader.error(WITHDRAWAL_RATE_KEY, _WITHDRAWAL_RATE_UNUSED)
            return None
        return None if kind is None else reader.decision_of(WithdrawalRule(kind=kind))
    if rate_percent is None:
        if not reader.raw(WITHDRAWAL_RATE_KEY):
            reader.error(WITHDRAWAL_RATE_KEY, _WITHDRAWAL_RATE_REQUIRED)
        return None
    if not Decimal(0) <= rate_percent <= _HUNDRED:
        reader.error(WITHDRAWAL_RATE_KEY, _EQUITY_PERCENT_MESSAGE)
        return None
    return reader.decision_of(
        WithdrawalRule(kind=kind, rate=Rate(rate_percent / _HUNDRED))
    )


def _state_pension_from(reader: _SectionReader) -> StatePensionRecord | None:
    """The state pension record, or ``None`` when left out (§4.13).

    A blank forecast is not a blank State Pension: the record then has
    no forecast and the engine assumes the full rate (planning §4.13).
    Only the explicit leave-out choice models none.
    """
    left_out = reader.choice(
        STATE_PENSION_INCLUDED_KEY, _STATE_PENSION_LEFT_OUT_OPTIONS
    )
    forecast = reader.fact_of(reader.money("forecast_weekly_amount"), "forecast_as_of")
    protected = reader.fact_of(reader.money("protected_payment"), "forecast_as_of")
    deferral = reader.decimal_value("deferral_years")
    if forecast is None and protected is None and reader.raw("forecast_as_of"):
        reader.error("forecast_as_of", _FORECAST_DATE_WITHOUT_AMOUNT)
    if not reader.ok:
        return None
    if left_out:
        if forecast is not None or protected is not None or deferral is not None:
            reader.error(STATE_PENSION_INCLUDED_KEY, _LEFT_OUT_WITH_DETAILS)
        return None
    if forecast is None and protected is not None:
        reader.error("protected_payment", _PROTECTED_NEEDS_FORECAST)
        return None
    try:
        return StatePensionRecord(
            forecast_weekly_amount=forecast,
            protected_payment=protected,
            deferral_years=Decision(
                value=Decimal(0) if deferral is None else deferral,
                recorded_on=reader.recorded_on,
            ),
        )
    except ValueError as exc:
        reader.error("", str(exc))
        return None


@cache
def _uk_age_rules() -> UkAgeRules:
    """The shipped UK age rules, for the State Pension age timetable."""
    return UkAgeRules.from_shipped_data()


def _validate_spa_coverage(reader: _SectionReader, person: Person) -> None:
    """Flag an included State Pension if the age timetable cannot place it.

    The State Pension age timetable starts at a shipped date of birth;
    earlier cohorts had phased, pre-2016 rules this planner does not
    model, so neither a forecast nor the assumed full rate can be placed
    in time — the user is asked to leave it out rather than the run
    failing.
    """
    if person.state_pension is None:
        return
    age_rules = _uk_age_rules()
    try:
        age_rules.state_pension_date(person.date_of_birth.value)
    except UkAgeError:
        first = age_rules.rules.spa_bands[0].dob_from
        start = "" if first is None else f" on or after {first.day} {first:%B %Y}"
        reader.error(
            STATE_PENSION_INCLUDED_KEY,
            f"the State Pension can only be modelled for people born{start}"
            " — choose \u201cNo — leave the State Pension out\u201d",
        )


@cache
def _uk_wrapper_rules() -> UkWrapperRuleset:
    """The shipped UK wrapper rules, for the relief mechanics each kind permits."""
    return UkWrapperRuleset.from_shipped_data()


def _sole_relief_mechanic(kind: WrapperKindId) -> ReliefMechanic | None:
    """The one relief mechanic ``kind`` permits, if it permits exactly one."""
    permitted = _uk_wrapper_rules().permitted_relief_mechanics(kind)
    return next(iter(permitted)) if len(permitted) == 1 else None


def _resolved_relief(
    reader: _SectionReader,
    kind: WrapperKindId | None,
    relief: ReliefMechanic | None,
) -> ReliefMechanic | None:
    """The relief mechanic contributions to ``kind`` run under (§4.13).

    A blank choice takes the kind's only permitted mechanic (a SIPP is
    always relief at source) — the one legal value, not a guess; a
    kind permitting several (a workplace pension) must be told which,
    and a chosen mechanic the kind does not permit (net pay on a SIPP
    or an ISA) is refused — both on the field rather than failing the
    run.
    """
    if kind is None:
        return relief
    permitted = _uk_wrapper_rules().permitted_relief_mechanics(kind)
    if relief is not None:
        if relief not in permitted:
            reader.error("relief_mechanic", _RELIEF_NOT_PERMITTED)
        return relief
    if len(permitted) == 1:
        return next(iter(permitted))
    if permitted:
        reader.error("relief_mechanic", _RELIEF_NEEDED)
    return None


def _default_escalation(kind: WrapperKindId | None) -> AssumptionKey | None:
    """What a blank escalation choice means for ``kind`` (§4.13, #238).

    A workplace pension's contributions grow with earnings: they are
    usually a percentage of pay, and the salary they come from grows by
    the same assumption. Any other account's stay a fixed amount.
    """
    return AssumptionKey.EARNINGS_GROWTH_REAL if kind == WORKPLACE_DC_KIND else None


def _resolved_escalation(
    reader: _SectionReader, kind: WrapperKindId | None
) -> AssumptionKey | None:
    """The assumption the contributions grow by; ``None`` keeps them fixed."""
    text = reader.raw("escalation")
    if text == _FIXED_ESCALATION:
        return None
    if not text:
        return _default_escalation(kind)
    return reader.choice("escalation", _ESCALATIONS)


def _escalation_choice(kind: WrapperKindId, escalation: AssumptionKey | None) -> str:
    """A schedule's escalation as the form's choice token.

    The kind's default renders blank, so it stays hidden in Simple; a
    workplace pension fixed in nominal terms renders as the explicit
    "Fixed amount", which keeps a saved plan's result (#238).
    """
    if escalation == _default_escalation(kind):
        return ""
    if escalation is None:
        return _FIXED_ESCALATION
    return _ESCALATION_KEYS[escalation]


def _contributions_from(
    reader: _SectionReader, kind: WrapperKindId | None
) -> ContributionSchedule | None:
    """A wrapper's contribution schedule, or ``None`` when untouched."""
    employee = reader.money("employee_contribution")
    employer = reader.fact_of(reader.money("employer_contribution"))
    relief = reader.choice("relief_mechanic", _RELIEF_MECHANICS)
    escalation = _resolved_escalation(reader, kind)
    if employee is None:
        if employer is not None or relief is not None or reader.raw("escalation"):
            reader.error("employee_contribution", _CONTRIBUTIONS_NEED_EMPLOYEE)
        return None
    relief = _resolved_relief(reader, kind, relief)
    try:
        return ContributionSchedule(
            employee_amount=Decision(value=employee, recorded_on=reader.recorded_on),
            employer_amount=employer,
            relief_mechanic=relief,
            escalation=escalation,
        )
    except ValueError as exc:
        reader.error("", str(exc))
        return None


def _wrapper_from(reader: _SectionReader, entity_id: EntityId) -> Wrapper | None:
    """One savings wrapper from its section values.

    A crystallised balance is a pension concept — funds already
    designated to drawdown — so any other kind rejects it here (the
    engine enforces the same invariant, planning §5.1): accepting one
    on an age-gated kind would let money bypass its access gate. A
    cash account holds cash: its allocation is fixed at 100% cash
    rather than following the glide path (roadmap 9.2).
    """
    label = reader.raw("label") or None
    kind = reader.choice("kind", _WRAPPER_KINDS)
    if kind is None:
        reader.error("kind", _REQUIRED_MESSAGE)
    balance = reader.fact_of(reader.money("balance", required=True), "balances_as_of")
    crystallised = reader.fact_of(
        reader.money("crystallised_balance"), "balances_as_of"
    )
    if kind is not None and kind not in _PENSION_KINDS and crystallised is not None:
        reader.error(
            "crystallised_balance",
            "Only pensions hold a crystallised balance — leave blank.",
        )
    contributions = _contributions_from(reader, kind)
    allocation = _allocation_from(reader, kind)
    if kind is None or balance is None or not reader.ok:
        return None
    try:
        return Wrapper(
            id=entity_id,
            kind=kind,
            balance=balance,
            label=label,
            crystallised_balance=crystallised,
            contributions=contributions,
            allocation=allocation,
        )
    except ValueError as exc:
        reader.error("", str(exc))
        return None


def _allocation_from(
    reader: _SectionReader, kind: WrapperKindId | None
) -> AssetAllocation | None:
    """A wrapper's stated allocation, or ``None`` to follow the glide path.

    The form takes one number — the equity share as a percentage, the
    remainder in bonds — because that is the decision the glide path
    itself models; a cash account is always 100% cash and rejects an
    entry rather than silently ignoring it (roadmap 9.2).
    """
    equity_percent = reader.decimal_value("equity_percent")
    if kind == CASH_KIND:
        if equity_percent is not None:
            reader.error("equity_percent", _CASH_EQUITY_MESSAGE)
        return _CASH_ALLOCATION
    if equity_percent is None:
        return None
    if not Decimal(0) <= equity_percent <= _HUNDRED:
        reader.error("equity_percent", _EQUITY_PERCENT_MESSAGE)
        return None
    equity = equity_percent / _HUNDRED
    return AssetAllocation(equity=equity, bonds=Decimal(1) - equity)


def _active_membership_from(
    reader: _SectionReader, statement: date | None
) -> DBActiveMembership | None:
    """A DB pension's active membership, or ``None`` when untouched.

    The accrual rate anchors the block (like the employee contribution
    anchors a contribution schedule): blank means deferred, and filling
    a sibling without it is an error rather than a silent guess.
    """
    rate = reader.decimal_value("accrual_rate")
    salary = reader.money("pensionable_salary")
    until = reader.int_value("active_until_age")
    if rate is None:
        if salary is not None or until is not None:
            reader.error("accrual_rate", _MEMBERSHIP_NEEDS_RATE)
        return None
    if salary is None:
        reader.error("pensionable_salary", _MEMBERSHIP_NEEDS_SALARY)
        return None
    if statement is None:
        return None
    recorded = reader.recorded_on
    try:
        return DBActiveMembership(
            accrual_rate=Fact(value=rate, as_of=statement, recorded_on=recorded),
            pensionable_salary=Fact(
                value=salary, as_of=statement, recorded_on=recorded
            ),
            active_until_age=reader.decision_of(until),
        )
    except ValueError as exc:
        reader.error("", str(exc))
        return None


def _db_pension_from(reader: _SectionReader, entity_id: EntityId) -> DBPension | None:
    """One DB entitlement from its section values.

    The statement date doubles as the ``as_of`` for the scheme facts it
    dates (planning §5.1: accrued pension is "at date of leaving /
    statement").
    """
    accrued = reader.money("accrued_annual_pension", required=True)
    statement = reader.date_value("statement_date", required=True)
    npa = reader.int_value("normal_pension_age", required=True)
    reference = reader.choice("revaluation_reference", _REVALUATION_REFERENCES)
    cap = reader.decimal_value("revaluation_cap")
    fixed_rate = reader.decimal_value("revaluation_fixed_rate")
    factors = reader.factor_table("early_late_factors")
    commutation = reader.decimal_value("commutation_factor")
    taken_at = reader.int_value("taken_at_age")
    fraction = reader.decimal_value("commuted_fraction")
    survivor = reader.decimal_value("survivor_fraction")
    membership = _active_membership_from(reader, statement)
    if reference is None:
        reader.error("revaluation_reference", _REQUIRED_MESSAGE)
        return None
    if accrued is None or statement is None or npa is None or not reader.ok:
        return None
    recorded = reader.recorded_on
    try:
        return DBPension(
            id=entity_id,
            accrued_annual_pension=Fact(
                value=accrued, as_of=statement, recorded_on=recorded
            ),
            statement_date=statement,
            normal_pension_age=Fact(value=npa, as_of=statement, recorded_on=recorded),
            revaluation_basis=RevaluationBasis(
                reference=reference,
                cap=None if cap is None else Rate(cap),
                fixed_rate=None if fixed_rate is None else Rate(fixed_rate),
            ),
            early_late_factors=(
                FactorTable(factors={}) if factors is None else factors
            ),
            commuted_fraction=Decision(
                value=Decimal(0) if fraction is None else fraction,
                recorded_on=recorded,
            ),
            commutation_factor=(
                None
                if commutation is None
                else Fact(value=commutation, as_of=statement, recorded_on=recorded)
            ),
            taken_at_age=reader.decision_of(taken_at),
            survivor_fraction=(
                None
                if survivor is None
                else Fact(value=survivor, as_of=statement, recorded_on=recorded)
            ),
            active_membership=membership,
        )
    except ValueError as exc:
        reader.error("", str(exc))
        return None


def _annuity_purchase_from(
    reader: _SectionReader, entity_id: EntityId, *, joint_life_offered: bool
) -> AnnuityPurchase | None:
    """One planned annuity purchase from its section values.

    The record is wholly a decision (planning §5.1): the age, pot
    share, product type, and survivor income are all choices, priced
    from the annuity-rate assumptions at run time. The pot share
    enters as a percentage — the form's percent convention (equity
    allocation, the withdrawal rate) — and records as the domain's
    (0, 1] fraction. The basis
    is implied by the survivor-income choice (roadmap 9.34): blank is
    a single-life purchase; a §6 fraction makes it joint-life — and
    needs a partner in the plan to receive the income, else the joint
    factor would price a benefit the model can never pay (§5).
    """
    at_age = reader.int_value("at_age", required=True)
    percent = reader.decimal_value(PERCENT_OF_POT_KEY, required=True)
    if percent is not None and not Decimal(0) < percent <= _HUNDRED:
        reader.error(PERCENT_OF_POT_KEY, _POT_PERCENT_MESSAGE)
        percent = None
    annuity_type = reader.choice("annuity_type", _ANNUITY_TYPES)
    if annuity_type is None and not reader.raw("annuity_type"):
        reader.error("annuity_type", _REQUIRED_MESSAGE)
    survivor = reader.choice("survivor_fraction", _SURVIVOR_FRACTIONS)
    if survivor is not None and not joint_life_offered:
        reader.error("survivor_fraction", _JOINT_NEEDS_PARTNER_MESSAGE)
    if at_age is None or percent is None or annuity_type is None or not reader.ok:
        return None
    recorded = reader.recorded_on
    try:
        return AnnuityPurchase(
            id=entity_id,
            at_age=Decision(value=at_age, recorded_on=recorded),
            fraction_of_pot=Decision(value=percent / _HUNDRED, recorded_on=recorded),
            annuity_type=annuity_type,
            basis=AnnuityBasis.SINGLE if survivor is None else AnnuityBasis.JOINT,
            survivor_fraction=(
                None
                if survivor is None
                else Decision(value=survivor, recorded_on=recorded)
            ),
        )
    except ValueError as exc:
        reader.error("", str(exc))
        return None


@dataclass(frozen=True)
class _PersonParts:
    """The parsed sub-entities the person section assembles around."""

    wrappers: tuple[Wrapper, ...]
    db_pensions: tuple[DBPension, ...]
    annuity_purchases: tuple[AnnuityPurchase, ...]
    state_pension: StatePensionRecord | None


def _person_from(
    reader: _SectionReader, parts: _PersonParts, entity_id: EntityId
) -> Person | None:
    """One person from their person section plus their sub-entities."""
    dob = reader.fact_of(reader.date_value("date_of_birth", required=True))
    sex_value = reader.choice("sex_for_longevity", _SEXES)
    residency = reader.choice("tax_residency", _RESIDENCIES)
    if residency is None:
        reader.error("tax_residency", _REQUIRED_MESSAGE)
    target = reader.int_value("target_retirement_age", required=True)
    employment = reader.fact_of(reader.money("employment_income"))
    mpaa = reader.fact_of(reader.date_value("mpaa_triggered_on"))
    lsa = reader.fact_of(reader.money("lsa_used"))
    death = reader.int_value("death_age")
    if dob is None or target is None or residency is None or not reader.ok:
        return None
    try:
        return Person(
            id=entity_id,
            date_of_birth=dob,
            target_retirement_age=Decision(
                value=target, recorded_on=reader.recorded_on
            ),
            tax_residency=residency,
            sex_for_longevity=reader.fact_of(sex_value),
            employment_income=employment,
            mpaa_triggered_on=mpaa,
            lsa_used=lsa,
            death_age=reader.decision_of(death),
            wrappers=parts.wrappers,
            db_pensions=parts.db_pensions,
            annuity_purchases=parts.annuity_purchases,
            state_pension=parts.state_pension,
        )
    except ValueError as exc:
        reader.error("", str(exc))
        return None


@dataclass(frozen=True)
class _OwnedRow:
    """One repeatable row bound to its owner-scoped error address."""

    values: Mapping[str, str]
    section: str
    index: int


def _row_owner(
    context: _FormContext, values: Mapping[str, str], person_count: int, section: str
) -> int | None:
    """The row's owning-person position, or ``None`` (with an error).

    Blank or absent means the first person (:data:`OWNER_KEY`), so
    single-person data needs no owner keys; a row owned by nobody on
    the form is refused rather than silently reassigned.
    """
    text = values.get(OWNER_KEY, "").strip()
    if not text:
        return 0
    if text.isdigit() and int(text, 10) < person_count:
        return int(text, 10)
    context.errors.append(FormError(section, None, OWNER_KEY, _OWNER_MESSAGE))
    return None


def _owned_rows(
    context: _FormContext,
    rows: Sequence[Mapping[str, str]],
    person_count: int,
    sections: tuple[str, str],
) -> tuple[tuple[_OwnedRow, ...], ...]:
    """The section's rows grouped per owning person, in row order.

    Each row keeps its owner's section key and its position within
    that owner's rows, so errors land on the section instance a shell
    actually shows (the partner's rows render under the partner
    sections, roadmap 9.31).
    """
    grouped: tuple[list[_OwnedRow], ...] = tuple([] for _ in range(person_count))
    for values in rows:
        owner = _row_owner(context, values, person_count, sections[0])
        if owner is None:
            continue
        bucket = grouped[owner]
        bucket.append(_OwnedRow(values, sections[owner], len(bucket)))
    return tuple(tuple(bucket) for bucket in grouped)


def _entities_from[T](
    context: _FormContext,
    grouped: tuple[tuple[_OwnedRow, ...], ...],
    parse: Callable[[_SectionReader, EntityId], T | None],
) -> tuple[tuple[T, ...], ...]:
    """Each owner's rows parsed through ``parse``, dropping failures.

    A failed row has already recorded its errors through the reader;
    the submission as a whole fails, so the dropped entity never
    reaches a household.
    """
    return tuple(
        tuple(
            entity
            for row in bucket
            if (
                entity := parse(
                    _SectionReader(context, row.section, row.values, index=row.index),
                    _row_entity_id(row.values),
                )
            )
            is not None
        )
        for bucket in grouped
    )


def _reject_duplicate_wrapper_labels(
    context: _FormContext, rows: Sequence[_OwnedRow]
) -> None:
    """Refuse two wrappers sharing one name (roadmap 9.28).

    A name exists to tell wrappers apart, so a repeat would defeat it —
    and the display layers would have to number the copies right back.
    Household-wide across both persons' rows, because names label the
    household's legends and exports (§4.11). Checked on the raw rows so
    the error lands even when another field on the row failed to
    parse; each repeated row errors, first seen keeps the name.
    """
    seen: set[str] = set()
    for row in rows:
        label = row.values.get("label", "").strip()
        if not label:
            continue
        if label in seen:
            context.errors.append(
                FormError(row.section, row.index, "label", _DUPLICATE_LABEL_MESSAGE)
            )
        seen.add(label)


def _row_entity_id(values: Mapping[str, str]) -> EntityId:
    """The row's carried entity id, or a fresh one when empty (§4.3).

    Preserved verbatim: persistence accepts any non-empty id, and
    scenario overrides target the exact stored string — normalising
    here (even stripping whitespace) would change the entity's
    identity and orphan its overrides on resave.
    """
    text = values.get(ENTITY_ID_KEY, "")
    return EntityId(text) if text else new_entity_id()


def parse_facts_form(
    data: FactsFormData,
    *,
    recorded_on: datetime,
    today: date,
    previous: Household | None = None,
) -> FactsFormResult:
    """Parse a submission into a household, or the errors preventing one.

    Every fact is stamped with the submission's ``recorded_on`` and an
    ``as_of`` date — the one the user entered for statement-dated
    facts, ``today`` otherwise (and when left blank) — so
    provenance is complete at entry time (planning §1). ``today`` is
    the caller's civil date — the same one the projection will run
    with, never derived from the UTC ``recorded_on`` timestamp: around
    midnight the two calendars disagree, and a blank ``as_of``
    defaulted to the UTC date could sit a day after the run's
    ``today``, which §4.8 rejects as future-dated.

    Each wrapper, DB pension, and annuity purchase row carries its own
    entity id under :data:`ENTITY_ID_KEY` (empty means a new entity),
    so scenario overrides targeting them by stable id (§4.3) survive a
    facts edit — row deletion and reordering included — instead of
    orphaning or silently retargeting; each row's owning person is
    named under :data:`OWNER_KEY` (roadmap 9.31). ``previous`` is the
    household a re-submission replaces: persons reuse its ids by form
    position, and unchanged undated facts keep their stored ``as_of``
    dates.
    """
    context = _FormContext(
        recorded_on=recorded_on,
        default_as_of=today,
        errors=[],
    )
    person_count = len(data.persons)
    if not 1 <= person_count <= len(_PERSON_SECTIONS):
        return FactsFormResult(
            household=None,
            errors=(FormError("person", None, "", _PERSON_COUNT_MESSAGE),),
        )
    spending = _spending_from(_SectionReader(context, "spending", data.spending))
    withdrawal_strategy = _withdrawal_strategy_from(
        _SectionReader(context, "retirement_income", data.retirement_income)
    )
    wrapper_rows = _owned_rows(context, data.wrappers, person_count, _WRAPPER_SECTIONS)
    db_pension_rows = _owned_rows(
        context, data.db_pensions, person_count, _DB_PENSION_SECTIONS
    )
    annuity_rows = _owned_rows(
        context, data.annuity_purchases, person_count, _ANNUITY_PURCHASE_SECTIONS
    )
    _reject_duplicate_wrapper_labels(
        context, [row for bucket in wrapper_rows for row in bucket]
    )
    wrappers = _entities_from(context, wrapper_rows, _wrapper_from)
    db_pensions = _entities_from(context, db_pension_rows, _db_pension_from)
    annuity_purchases = _entities_from(
        context,
        annuity_rows,
        lambda reader, entity_id: _annuity_purchase_from(
            reader,
            entity_id,
            joint_life_offered=person_count == len(_PERSON_SECTIONS),
        ),
    )
    priors = previous.persons if previous is not None else ()
    persons: list[Person] = []
    for position, person_data in enumerate(data.persons):
        person_section, pension_section = _PERSON_SECTIONS[position]
        pension_reader = _SectionReader(
            context, pension_section, person_data.state_pension
        )
        state_pension = _state_pension_from(pension_reader)
        person = _person_from(
            _SectionReader(context, person_section, person_data.person),
            _PersonParts(
                wrappers=wrappers[position],
                db_pensions=db_pensions[position],
                annuity_purchases=annuity_purchases[position],
                state_pension=state_pension,
            ),
            priors[position].id if position < len(priors) else new_entity_id(),
        )
        if person is not None:
            _validate_spa_coverage(pension_reader, person)
            persons.append(person)
    claim: Decision[bool] | None = None
    if person_count == len(_PERSON_SECTIONS):
        # The claim choice lives in the partner section (roadmap 9.32):
        # a household-level decision that only exists with a partner.
        partner_reader = _SectionReader(context, "partner", data.persons[1].person)
        claim = partner_reader.decision_of(
            partner_reader.choice(CLAIM_MARRIAGE_ALLOWANCE_KEY, _CLAIM_OPTIONS)
        )
    if context.errors or len(persons) != person_count:
        return FactsFormResult(household=None, errors=tuple(context.errors))
    try:
        household = Household(
            persons=tuple(persons),
            spending=spending,
            claim_marriage_allowance=claim,
            withdrawal_strategy=withdrawal_strategy,
        )
    except ValueError as exc:
        return FactsFormResult(
            household=None, errors=(FormError("person", None, "", str(exc)),)
        )
    return FactsFormResult(
        household=_with_carried_dates(household, previous), errors=()
    )


def _fact_dated_from[T](fact: Fact[T] | None, prior: Fact[T] | None) -> Fact[T] | None:
    """The fact re-dated from its prior statement when its value is unchanged."""
    if fact is None or prior is None or fact.value != prior.value:
        return fact
    if fact.as_of == prior.as_of:
        return fact
    return Fact(
        value=fact.value,
        as_of=prior.as_of,
        recorded_on=fact.recorded_on,
        note=fact.note,
    )


def _person_with_carried_dates(person: Person, prior: Person) -> Person:
    """The person with unchanged undated facts re-dated from ``prior``."""
    changes: dict[str, Any] = {}
    fact_pairs: dict[str, tuple[Fact[Any] | None, Fact[Any] | None]] = {
        "date_of_birth": (person.date_of_birth, prior.date_of_birth),
        "sex_for_longevity": (person.sex_for_longevity, prior.sex_for_longevity),
        "employment_income": (person.employment_income, prior.employment_income),
        "mpaa_triggered_on": (person.mpaa_triggered_on, prior.mpaa_triggered_on),
        "lsa_used": (person.lsa_used, prior.lsa_used),
    }
    for name, (fact, prior_fact) in fact_pairs.items():
        carried = _fact_dated_from(fact, prior_fact)
        if carried is not fact:
            changes[name] = carried
    return replace(person, **changes) if changes else person


def _wrapper_with_carried_dates(wrapper: Wrapper, prior: Wrapper | None) -> Wrapper:
    """The wrapper with an unchanged employer fact re-dated from ``prior``."""
    contributions = wrapper.contributions
    prior_contributions = prior.contributions if prior is not None else None
    changes: dict[str, Any] = {}
    if contributions is not None and prior_contributions is not None:
        employer = _fact_dated_from(
            contributions.employer_amount, prior_contributions.employer_amount
        )
        if employer is not contributions.employer_amount:
            changes["contributions"] = replace(contributions, employer_amount=employer)
    return replace(wrapper, **changes) if changes else wrapper


def _carried_person(
    person: Person,
    prior: Person | None,
    prior_wrappers: Mapping[EntityId, Wrapper],
) -> Person:
    """One person with unchanged undated facts re-dated from the prior plan."""
    carried = person if prior is None else _person_with_carried_dates(person, prior)
    wrappers = tuple(
        _wrapper_with_carried_dates(wrapper, prior_wrappers.get(wrapper.id))
        for wrapper in carried.wrappers
    )
    if wrappers != carried.wrappers:
        carried = replace(carried, wrappers=wrappers)
    return carried


def _with_carried_dates(household: Household, previous: Household | None) -> Household:
    """Unchanged undated facts keep the replaced plan's ``as_of`` (§4.5).

    The form offers no ``as_of`` input for facts that are not
    statement-dated, so a bare reparse dates them the submission day.
    When the submission replaces a loaded plan (``previous``) and the
    value is unchanged, that would silently rewrite persisted
    provenance — the prior date carries forward instead. An edited
    value is a fresh statement and keeps the submission day. Persons
    and wrappers pair up by entity id, exactly like the §4.3 id reuse.
    """
    if previous is None or not previous.persons or not household.persons:
        return household
    prior_persons = {person.id: person for person in previous.persons}
    prior_wrappers = {
        wrapper.id: wrapper
        for person in previous.persons
        for wrapper in person.wrappers
    }
    persons = tuple(
        _carried_person(person, prior_persons.get(person.id), prior_wrappers)
        for person in household.persons
    )
    changes: dict[str, Any] = {}
    if persons != household.persons:
        changes["persons"] = persons
    spending = household.spending
    if spending is not None and previous.spending is not None:
        carried = _fact_dated_from(
            spending.annual_spending_real, previous.spending.annual_spending_real
        )
        if carried is not None and carried is not spending.annual_spending_real:
            changes["spending"] = replace(spending, annual_spending_real=carried)
    return replace(household, **changes) if changes else household


def _person_values(person: Person) -> dict[str, str]:
    """The person section's raw text for ``person``."""
    sex = person.sex_for_longevity
    employment = person.employment_income
    mpaa = person.mpaa_triggered_on
    lsa = person.lsa_used
    death = person.death_age
    return {
        "date_of_birth": person.date_of_birth.value.isoformat(),
        "sex_for_longevity": "" if sex is None else _SEX_KEYS[sex.value],
        "tax_residency": str(person.tax_residency),
        "employment_income": (
            "" if employment is None else str(employment.value.amount)
        ),
        "target_retirement_age": str(person.target_retirement_age.value),
        "mpaa_triggered_on": "" if mpaa is None else mpaa.value.isoformat(),
        "lsa_used": "" if lsa is None else str(lsa.value.amount),
        "death_age": "" if death is None else str(death.value),
    }


def _claim_marriage_allowance_values(claim: Decision[bool] | None) -> dict[str, str]:
    """The partner section's raw text for the household claim decision."""
    if claim is None:
        return {CLAIM_MARRIAGE_ALLOWANCE_KEY: ""}
    return {CLAIM_MARRIAGE_ALLOWANCE_KEY: "yes" if claim.value else "no"}


def _spending_values(spending: SpendingPlan | None) -> dict[str, str]:
    """The spending section's raw text, empty when spending is unmodelled."""
    if spending is None:
        return {}
    fact = spending.annual_spending_real
    multipliers = spending.stage_multipliers or {}
    values = {"annual_spending_real": str(fact.value.amount)}
    for field_key, stage in _STAGE_MULTIPLIER_FIELDS:
        multiplier = multipliers.get(stage)
        values[field_key] = "" if multiplier is None else str(multiplier)
    return values


def _retirement_income_values(household: Household) -> dict[str, str]:
    """The retirement-income section's raw text (roadmap 10.3).

    The income preference re-derives from whether the plan actually
    holds annuity purchases — they are the stored preference
    (:data:`INCOME_PREFERENCE_KEY`); the strategy echoes the recorded
    decision, blank for the fixed-real default.
    """
    values = {
        INCOME_PREFERENCE_KEY: (
            INCOME_PREFERENCE_ANNUITY
            if any(person.annuity_purchases for person in household.persons)
            else ""
        ),
        WITHDRAWAL_STRATEGY_KEY: "",
        WITHDRAWAL_RATE_KEY: "",
    }
    decision = household.withdrawal_strategy
    if decision is not None:
        rule = decision.value
        values[WITHDRAWAL_STRATEGY_KEY] = _WITHDRAWAL_STRATEGY_KEYS[rule.kind]
        if rule.rate is not None:
            values[WITHDRAWAL_RATE_KEY] = _percent_text(rule.rate.value)
    return values


def _state_pension_values(record: StatePensionRecord | None) -> dict[str, str]:
    """The state pension section's raw text (§4.13).

    No record is the explicit leave-out choice; a record without a
    forecast (the assumed full rate) renders as a blank section. A zero
    deferral renders blank — its documented blank meaning — so a blank
    section stays blank after a save and reload.
    """
    if record is None:
        return {STATE_PENSION_INCLUDED_KEY: STATE_PENSION_LEFT_OUT}
    forecast = record.forecast_weekly_amount
    protected = record.protected_payment
    # The form dates the forecast pair from one shared as_of field, so
    # either member of the pair can carry it back.
    forecast_dated = forecast if forecast is not None else protected
    return {
        "forecast_weekly_amount": (
            "" if forecast is None else str(forecast.value.amount)
        ),
        "protected_payment": "" if protected is None else str(protected.value.amount),
        "forecast_as_of": (
            "" if forecast_dated is None else forecast_dated.as_of.isoformat()
        ),
        "deferral_years": (
            "" if record.deferral_years.value == 0 else str(record.deferral_years.value)
        ),
    }


def _wrapper_values(wrapper: Wrapper, owner: int) -> dict[str, str]:
    """One wrapper section instance's raw text."""
    crystallised = wrapper.crystallised_balance
    values = {
        ENTITY_ID_KEY: str(wrapper.id),
        OWNER_KEY: str(owner),
        "label": wrapper.label or "",
        "kind": str(wrapper.kind),
        "balance": str(wrapper.balance.value.amount),
        "crystallised_balance": (
            "" if crystallised is None else str(crystallised.value.amount)
        ),
        "balances_as_of": wrapper.balance.as_of.isoformat(),
        "equity_percent": _equity_percent_text(wrapper),
        "employee_contribution": "",
        "employer_contribution": "",
        "relief_mechanic": "",
        "escalation": "",
    }
    contributions = wrapper.contributions
    if contributions is not None:
        employer = contributions.employer_amount
        relief = contributions.relief_mechanic
        escalation = contributions.escalation
        values["employee_contribution"] = str(
            contributions.employee_amount.value.amount
        )
        values["employer_contribution"] = (
            "" if employer is None else str(employer.value.amount)
        )
        # The kind's only legal mechanic is the blank choice's meaning, so
        # it renders blank and stays hidden in Simple (§4.13).
        values["relief_mechanic"] = (
            ""
            if relief is None or relief == _sole_relief_mechanic(wrapper.kind)
            else _RELIEF_KEYS[relief]
        )
        values["escalation"] = _escalation_choice(wrapper.kind, escalation)
    return values


def _factor_table_text(table: FactorTable) -> str:
    """The factor table as the form's ``age:factor`` pair syntax."""
    return ", ".join(f"{age}:{factor}" for age, factor in sorted(table.factors.items()))


def _db_pension_values(pension: DBPension, owner: int) -> dict[str, str]:
    """One DB pension section instance's raw text."""
    basis = pension.revaluation_basis
    commutation = pension.commutation_factor
    taken = pension.taken_at_age
    values = {
        ENTITY_ID_KEY: str(pension.id),
        OWNER_KEY: str(owner),
        "accrued_annual_pension": str(pension.accrued_annual_pension.value.amount),
        "statement_date": pension.statement_date.isoformat(),
        "normal_pension_age": str(pension.normal_pension_age.value),
        "revaluation_reference": _REVALUATION_KEYS[basis.reference],
        "revaluation_cap": "" if basis.cap is None else str(basis.cap.value),
        "revaluation_fixed_rate": (
            "" if basis.fixed_rate is None else str(basis.fixed_rate.value)
        ),
        "early_late_factors": _factor_table_text(pension.early_late_factors),
        "commutation_factor": "" if commutation is None else str(commutation.value),
        "taken_at_age": "" if taken is None else str(taken.value),
        "commuted_fraction": str(pension.commuted_fraction.value),
        "survivor_fraction": (
            ""
            if pension.survivor_fraction is None
            else str(pension.survivor_fraction.value)
        ),
        "accrual_rate": "",
        "pensionable_salary": "",
        "active_until_age": "",
    }
    membership = pension.active_membership
    if membership is not None:
        until = membership.active_until_age
        values["accrual_rate"] = str(membership.accrual_rate.value)
        values["pensionable_salary"] = str(membership.pensionable_salary.value.amount)
        values["active_until_age"] = "" if until is None else str(until.value)
    return values


def _annuity_purchase_values(purchase: AnnuityPurchase, owner: int) -> dict[str, str]:
    """One annuity purchase section instance's raw text."""
    return {
        ENTITY_ID_KEY: str(purchase.id),
        OWNER_KEY: str(owner),
        "at_age": str(purchase.at_age.value),
        PERCENT_OF_POT_KEY: _percent_text(purchase.fraction_of_pot.value),
        "annuity_type": _ANNUITY_TYPE_KEYS[purchase.annuity_type],
        "survivor_fraction": (
            ""
            if purchase.survivor_fraction is None
            else _SURVIVOR_FRACTION_KEYS[purchase.survivor_fraction.value]
        ),
    }


def _equity_percent_text(wrapper: Wrapper) -> str:
    """The stated equity share as the percent text the form echoes.

    Blank for a glide-path follower and for cash accounts (whose
    pinned allocation is a rule, not an entry); trailing zeros are
    trimmed so a submitted "62.5" round-trips as "62.5".
    """
    allocation = wrapper.allocation
    if allocation is None or wrapper.kind == CASH_KIND:
        return ""
    return _percent_text(allocation.equity)


def _percent_text(fraction: Decimal) -> str:
    """A fraction as the percent text the form echoes, zeros trimmed."""
    text = format(fraction * _HUNDRED, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _allocation_cannot_represent(wrapper: Wrapper) -> str | None:
    """Why the equity-percent field cannot express ``wrapper.allocation``.

    The field states an equity share with the remainder in bonds, so a
    cash-bearing allocation (possible only in a hand-edited plan file)
    has no faithful text; a cash account must carry exactly its pinned
    all-cash allocation.
    """
    if wrapper.kind == CASH_KIND:
        if wrapper.allocation != _CASH_ALLOCATION:
            return "a non-cash allocation on a cash account"
        return None
    if wrapper.allocation is not None and wrapper.allocation.cash != Decimal(0):
        return "an asset allocation holding cash"
    return None


def _wrapper_cannot_represent(wrapper: Wrapper) -> str | None:
    """Why the form cannot faithfully edit ``wrapper``; ``None`` if it can."""
    if str(wrapper.kind) not in _WRAPPER_KINDS:
        return f"the wrapper kind {str(wrapper.kind)!r}"
    if wrapper.fees is not None:
        return "a wrapper fee schedule"
    allocation_reason = _allocation_cannot_represent(wrapper)
    if allocation_reason is not None:
        return allocation_reason
    crystallised = wrapper.crystallised_balance
    if crystallised is not None and crystallised.as_of != wrapper.balance.as_of:
        return "wrapper balances dated on different days"
    contributions = wrapper.contributions
    if (
        contributions is not None
        and contributions.escalation is not None
        and contributions.escalation not in _ESCALATION_KEYS
    ):
        return f"the contribution escalation {contributions.escalation.value!r}"
    return None


def _state_pension_cannot_represent(record: StatePensionRecord | None) -> str | None:
    """Why the form cannot faithfully edit ``record``; ``None`` if it can."""
    if record is None:
        return None
    forecast = record.forecast_weekly_amount
    protected = record.protected_payment
    if (
        forecast is not None
        and protected is not None
        and forecast.as_of != protected.as_of
    ):
        return "state pension forecast facts dated on different days"
    return None


def _db_pension_cannot_represent(pension: DBPension) -> str | None:
    """Why the form cannot faithfully edit ``pension``; ``None`` if it can."""
    dated = [pension.accrued_annual_pension.as_of, pension.normal_pension_age.as_of]
    if pension.commutation_factor is not None:
        dated.append(pension.commutation_factor.as_of)
    if pension.survivor_fraction is not None:
        dated.append(pension.survivor_fraction.as_of)
    membership = pension.active_membership
    if membership is not None:
        dated.append(membership.accrual_rate.as_of)
        dated.append(membership.pensionable_salary.as_of)
    if any(as_of != pension.statement_date for as_of in dated):
        return "DB scheme facts dated off the statement date"
    return None


def _carries_note(value: object) -> bool:
    """Whether any fact or decision inside ``value`` carries a note.

    A structural walk (dataclass fields and tuples) rather than a
    field-by-field enumeration, so a note on a fact the model grows
    tomorrow is still caught without this function changing.
    """
    if isinstance(value, Fact | Decision):
        return value.note is not None
    if isinstance(value, tuple):
        return any(_carries_note(item) for item in value)
    if is_dataclass(value) and not isinstance(value, type):
        return any(_carries_note(getattr(value, spec.name)) for spec in fields(value))
    return False


def _person_cannot_represent(person: Person) -> str | None:
    """Why the form cannot faithfully edit ``person``; ``None`` if it can."""
    if person.glide_path is not None:
        return "a personal glide path"
    if str(person.tax_residency) not in _RESIDENCIES:
        return f"the tax residency {str(person.tax_residency)!r}"
    reasons = chain(
        (_state_pension_cannot_represent(person.state_pension),),
        (_wrapper_cannot_represent(wrapper) for wrapper in person.wrappers),
        (_db_pension_cannot_represent(pension) for pension in person.db_pensions),
    )
    return next((reason for reason in reasons if reason is not None), None)


def form_cannot_represent(household: Household) -> str | None:
    """Why the facts form cannot faithfully edit ``household``.

    ``None`` when every stored detail lands in a form field. The domain
    model legitimately holds more than the form yet offers (planned
    outflows, personal glide paths, whole-retirement spending
    multipliers, wrapper allocations and fees, independently dated
    fact pairs, fact and decision notes) —
    resubmitting the populated form would silently rebuild a reduced
    household, so a shell must refuse to open such a plan rather than
    lose the data (§4.5).
    """
    if household.planned_outflows:
        return "planned outflows"
    if len(household.persons) == 1 and household.claim_marriage_allowance is not None:
        # The claim field renders in the partner section, so with no
        # partner a resubmission would silently drop the decision.
        return "a marriage allowance claim with no partner"
    if len(household.persons) == 1 and any(
        purchase.basis is not AnnuityBasis.SINGLE
        for purchase in household.persons[0].annuity_purchases
    ):
        # The form refuses a partnerless joint-life purchase on entry
        # (9.34), so a resubmission could never faithfully rebuild one.
        return "a joint-life annuity purchase with no partner"
    spending = household.spending
    if spending is not None and spending.stage_multipliers is not None:
        offered = {stage for _, stage in _STAGE_MULTIPLIER_FIELDS}
        if set(spending.stage_multipliers) - offered:
            return "spending stage multipliers beyond the go-go/slow-go/no-go fields"
    if _carries_note(household):
        return "notes on facts or decisions"
    reasons = (_person_cannot_represent(person) for person in household.persons)
    return next((reason for reason in reasons if reason is not None), None)


def facts_form_data_from_household(household: Household) -> FactsFormData:
    """The household re-rendered as raw form text (plan load, §4.7).

    The inverse of :func:`parse_facts_form`, used to repopulate the
    facts form from a loaded plan. Statement-dated facts (wrapper
    balances, the DWP forecast, DB scheme facts) emit
    their ``as_of`` date explicitly; the other facts offer no ``as_of``
    field, and on resubmission :func:`parse_facts_form` carries their
    stored dates forward from ``previous`` wherever the value is
    unchanged — so a plan-load round trip re-dates nothing silently
    either way. Provenance timestamps are not carried — a resubmission
    re-records its facts at submission time, exactly like any edit.
    Every repeatable row carries its entity id (:data:`ENTITY_ID_KEY`)
    and its owning person (:data:`OWNER_KEY`), so identity survives
    edits, reordering, and row deletion (§4.3), and each row lands
    under its owner's sections (roadmap 9.31). Rows are emitted first
    person's first, matching :func:`plan_entity_ids` order.
    """
    persons = tuple(
        PersonFormData(
            person=(
                _person_values(person)
                if position == 0
                else _person_values(person)
                | _claim_marriage_allowance_values(household.claim_marriage_allowance)
            ),
            state_pension=_state_pension_values(person.state_pension),
        )
        for position, person in enumerate(household.persons)
    )
    owned = tuple(enumerate(household.persons))
    return FactsFormData(
        persons=persons,
        spending=_spending_values(household.spending),
        retirement_income=_retirement_income_values(household),
        wrappers=tuple(
            _wrapper_values(entry, owner)
            for owner, person in owned
            for entry in person.wrappers
        ),
        db_pensions=tuple(
            _db_pension_values(entry, owner)
            for owner, person in owned
            for entry in person.db_pensions
        ),
        annuity_purchases=tuple(
            _annuity_purchase_values(entry, owner)
            for owner, person in owned
            for entry in person.annuity_purchases
        ),
    )


@dataclass(frozen=True)
class PlanEntityIds:
    """The plan's repeatable-entity ids, one per form row, in order."""

    wrappers: tuple[str, ...] = ()
    db_pensions: tuple[str, ...] = ()
    annuity_purchases: tuple[str, ...] = ()


def plan_entity_ids(household: Household) -> PlanEntityIds:
    """The ids a shell seeds back into the form after a successful save.

    A hand-typed row carries no id, so its entity is minted fresh at
    parse time; without this write-back the *next* submission would
    mint again, orphaning any scenario override created in between.
    On success the parsed household holds exactly one entity per form
    row, first person's rows first (the order
    :func:`facts_form_data_from_household` emits and a shell submits),
    so the ids line up positionally.
    """
    persons = household.persons
    return PlanEntityIds(
        wrappers=tuple(
            str(entry.id) for person in persons for entry in person.wrappers
        ),
        db_pensions=tuple(
            str(entry.id) for person in persons for entry in person.db_pensions
        ),
        annuity_purchases=tuple(
            str(entry.id) for person in persons for entry in person.annuity_purchases
        ),
    )


def format_form_errors(form: FactsFormViewModel, errors: Sequence[FormError]) -> str:
    """Render form errors as one line per problem, labelled for humans."""
    labels = {
        (section.key, spec.key): spec.label
        for section in form.sections
        for spec in section.fields
    }
    titles = {section.key: section.title for section in form.sections}
    lines = []
    for error in errors:
        where = titles.get(error.section, error.section)
        if error.index is not None:
            where = f"{where} {error.index + 1}"
        label = labels.get((error.section, error.field_key))
        if label is None:
            lines.append(f"{where}: {error.message}")
        else:
            lines.append(f"{where} — {label}: {error.message}")
    return "\n".join(lines)


def _as_of_field(key: str, label: str) -> FieldSpec:
    """A standard ``as_of`` companion field."""
    return FieldSpec(key=key, label=label, kind=FieldKind.DATE, hint=_AS_OF_HINT)


def _person_section() -> SectionSpec:
    """The person section: identity, income, and pre-existing access facts."""
    return SectionSpec(
        key="person",
        title="About you",
        summary="Who you are, and the age you plan to retire.",
        description=(
            "Facts you state about yourself, plus your target retirement "
            "age — a choice, and the anchor the whole projection swings on."
        ),
        level=FieldLevel.ESSENTIAL,
        fields=(
            FieldSpec(
                key="date_of_birth",
                label="Date of birth",
                kind=FieldKind.DATE,
                hint="YYYY-MM-DD, e.g. 1980-04-12",
                required=True,
                level=FieldLevel.ESSENTIAL,
            ),
            FieldSpec(
                key="sex_for_longevity",
                label="Sex (longevity default only)",
                kind=FieldKind.CHOICE,
                choices=(
                    ChoiceOption(value="", label="Not stated"),
                    ChoiceOption(value="female", label="Female"),
                    ChoiceOption(value="male", label="Male"),
                ),
            ),
            FieldSpec(
                key="tax_residency",
                label="Tax residency",
                kind=FieldKind.CHOICE,
                required=True,
                level=FieldLevel.ESSENTIAL,
                choices=(
                    _SELECT_OPTION,
                    ChoiceOption(
                        value=str(RUK_RESIDENCY),
                        label="England, Wales or Northern Ireland",
                    ),
                    ChoiceOption(
                        value=str(SCOTLAND_RESIDENCY),
                        label="Scotland",
                    ),
                ),
            ),
            FieldSpec(
                key="employment_income",
                kind=FieldKind.MONEY,
                label="Employment income (gross, per year)",
                hint="e.g. 52000",
                level=FieldLevel.ESSENTIAL,
            ),
            FieldSpec(
                key="target_retirement_age",
                kind=FieldKind.NUMBER,
                label="Target retirement age (your choice)",
                hint="e.g. 62",
                required=True,
                level=FieldLevel.ESSENTIAL,
            ),
            FieldSpec(
                key="mpaa_triggered_on",
                label="MPAA triggered on",
                kind=FieldKind.DATE,
                hint="YYYY-MM-DD; blank if you have never flexibly accessed a pension",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="lsa_used",
                kind=FieldKind.MONEY,
                label="Lump sum allowance already used",
                hint="blank if none",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="death_age",
                kind=FieldKind.NUMBER,
                label="Model death at age (optional, your choice)",
                hint="blank means alive to the horizon; e.g. 82",
                level=FieldLevel.ADVANCED,
            ),
        ),
    )


def _spending_section() -> SectionSpec:
    """The household spending section."""
    return SectionSpec(
        key="spending",
        title="Household spending",
        summary="What you'll need each year in retirement, after tax.",
        description=(
            "Your annual spending need in today's money, after tax. Blank "
            "means spending is not modelled yet. The optional stage "
            "multipliers scale that need across retirement's phases — "
            "the first decade (go-go), the second (slow-go), and beyond "
            "(no-go); blank means 1."
        ),
        fields=(
            FieldSpec(
                key="annual_spending_real",
                kind=FieldKind.MONEY,
                label="Annual spending (today's money, net)",
                hint="e.g. 28000",
            ),
            FieldSpec(
                key="go_go_multiplier",
                kind=FieldKind.NUMBER,
                label="Go-go multiplier (first decade retired)",
                hint="e.g. 1.2; blank means 1",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="slow_go_multiplier",
                kind=FieldKind.NUMBER,
                label="Slow-go multiplier (second decade retired)",
                hint="e.g. 0.9; blank means 1",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="no_go_multiplier",
                kind=FieldKind.NUMBER,
                label="No-go multiplier (beyond two decades retired)",
                hint="e.g. 0.8; blank means 1",
                level=FieldLevel.ADVANCED,
            ),
        ),
    )


def _retirement_income_section() -> SectionSpec:
    """The household retirement-income section (roadmap 10.3).

    One preference dropdown decides whether the annuity purchase
    sections are offered at all (a disclosure control — the purchases
    themselves are the stored decisions, §5.1), and the withdrawal
    strategy surfaces the §2 strategy set as an explicit choice.
    """
    return SectionSpec(
        key="retirement_income",
        title="Retirement income",
        summary="How your savings become income once you retire.",
        description=(
            "How your savings become income once you retire — your "
            "choices, changeable any time. Drawdown keeps your money "
            "invested and withdraws as needed; an annuity converts "
            "part of your pension into guaranteed lifetime income. "
            "Anything not annuitised stays invested in drawdown."
        ),
        fields=(
            FieldSpec(
                key=INCOME_PREFERENCE_KEY,
                label="Retirement income preference (your choice)",
                kind=FieldKind.CHOICE,
                hint=(
                    "Choosing annuity adds a section below to plan "
                    "purchases — the age, the share of the pot, and "
                    "the product are then your choices."
                ),
                choices=(
                    ChoiceOption(
                        value="", label="Drawdown only — stay invested (default)"
                    ),
                    ChoiceOption(
                        value=INCOME_PREFERENCE_ANNUITY,
                        label="Annuity or a mix — plan purchases below",
                    ),
                ),
            ),
            FieldSpec(
                key=WITHDRAWAL_STRATEGY_KEY,
                label="Drawdown withdrawal strategy (your choice)",
                kind=FieldKind.CHOICE,
                hint=(
                    "How retirement withdrawals are sized each year; "
                    "the projection, Monte Carlo, and backtest all "
                    "follow it."
                ),
                choices=(
                    ChoiceOption(value="", label="Fixed real spending (default)"),
                    ChoiceOption(value="fixed_real", label="Fixed real spending"),
                    ChoiceOption(
                        value="fixed_percent",
                        label="Fixed percentage of the pot each year",
                    ),
                    ChoiceOption(
                        value="guardrails",
                        label="Guardrails — cut or raise spending on crossings",
                    ),
                    ChoiceOption(
                        value="natural_yield",
                        label="Natural yield — spend income, never capital",
                    ),
                ),
            ),
            FieldSpec(
                key=WITHDRAWAL_RATE_KEY,
                kind=FieldKind.NUMBER,
                label="Fixed percentage, % of pot per year",
                hint="fixed-percentage strategy only, e.g. 4",
            ),
        ),
    )


def _state_pension_section() -> SectionSpec:
    """The state pension section (DWP forecast, else assumed full rate, §4.13)."""
    return SectionSpec(
        key="state_pension",
        title="State pension",
        summary="Your DWP forecast — or the full State Pension, assumed.",
        description=(
            "Your official DWP forecast is the fact — free and instant "
            "from gov.uk/check-state-pension. Leave it blank and the full "
            "new State Pension is assumed from State Pension age, shown "
            "as an assumption; enter the forecast to replace it, or "
            "choose to leave the State Pension out. A forecast dated a "
            "whole month or more before today is uprated to today at the "
            "assumed uprating policy."
        ),
        fields=(
            FieldSpec(
                key=STATE_PENSION_INCLUDED_KEY,
                label="Include a State Pension",
                kind=FieldKind.CHOICE,
                choices=(
                    ChoiceOption(
                        value="",
                        label="Yes — your forecast, or the full rate if blank",
                    ),
                    ChoiceOption(
                        value=STATE_PENSION_LEFT_OUT,
                        label="No — leave the State Pension out",
                    ),
                ),
            ),
            FieldSpec(
                key="forecast_weekly_amount",
                kind=FieldKind.MONEY,
                label="Forecast weekly amount",
                hint="from your DWP forecast, e.g. 230.25; blank assumes the full rate",
            ),
            FieldSpec(
                key="protected_payment",
                kind=FieldKind.MONEY,
                label="Protected payment (part of the forecast)",
                hint="blank if none; uprates by CPI only",
                level=FieldLevel.ADVANCED,
            ),
            _as_of_field("forecast_as_of", "Forecast as of"),
            FieldSpec(
                key="deferral_years",
                kind=FieldKind.NUMBER,
                label="Years you plan to defer claiming (your choice)",
                hint="whole months, e.g. 1.25; blank means none",
                level=FieldLevel.ADVANCED,
            ),
        ),
    )


def _wrapper_section() -> SectionSpec:
    """The repeatable account (savings-wrapper) section."""
    return SectionSpec(
        key="wrapper",
        title="Account",
        summary="A pension, ISA or other account: its balance and what goes in.",
        description=(
            "One pension, ISA, or taxable account. Balances are facts "
            "from a statement; contributions are your choices plus your "
            "employer's terms. A balance dated a whole month or more "
            "before today is rolled forward to today at the assumed "
            "return — contributions in the gap are not added, so "
            "restate the balance if your statement is old."
        ),
        repeatable=True,
        add_label="Add an account",
        remove_label="Remove this account",
        level=FieldLevel.ESSENTIAL,
        fields=(
            FieldSpec(
                key="label",
                label="Name (your own label for this account)",
                hint="e.g. Aviva SIPP; blank shows the kind",
            ),
            FieldSpec(
                key="kind",
                label="Kind",
                kind=FieldKind.CHOICE,
                required=True,
                level=FieldLevel.ESSENTIAL,
                choices=(
                    _SELECT_OPTION,
                    ChoiceOption(
                        value=str(WORKPLACE_DC_KIND), label="Workplace DC pension"
                    ),
                    ChoiceOption(value=str(SIPP_KIND), label="SIPP"),
                    ChoiceOption(value=str(ISA_KIND), label="Stocks & shares ISA"),
                    ChoiceOption(value=str(LISA_KIND), label="Lifetime ISA"),
                    ChoiceOption(
                        value=str(GIA_KIND), label="General investment account"
                    ),
                    ChoiceOption(value=str(CASH_KIND), label="Cash savings"),
                ),
            ),
            FieldSpec(
                key="balance",
                kind=FieldKind.MONEY,
                label="Balance (pensions: uncrystallised)",
                hint="e.g. 45000",
                required=True,
                level=FieldLevel.ESSENTIAL,
            ),
            FieldSpec(
                key="crystallised_balance",
                kind=FieldKind.MONEY,
                label="Crystallised balance (already in drawdown)",
                hint="pensions only; blank if none",
                level=FieldLevel.ADVANCED,
            ),
            _as_of_field("balances_as_of", "Balances as of"),
            FieldSpec(
                key="equity_percent",
                kind=FieldKind.NUMBER,
                label="Equity allocation, % (your choice)",
                hint=(
                    "e.g. 100 for all-equity; the rest is bonds. Blank "
                    "follows the de-risking glide path; cash accounts "
                    "are always cash"
                ),
            ),
            FieldSpec(
                key="employee_contribution",
                kind=FieldKind.MONEY,
                label="Your contribution (gross, per year — your choice)",
                hint="e.g. 6000; blank if none",
                level=FieldLevel.ESSENTIAL,
            ),
            FieldSpec(
                key="employer_contribution",
                kind=FieldKind.MONEY,
                label="Employer contribution (per year)",
                hint="from your employment terms; blank if none",
                level=FieldLevel.ESSENTIAL,
            ),
            FieldSpec(
                key="relief_mechanic",
                label="Tax relief mechanic",
                kind=FieldKind.CHOICE,
                essential_when=("kind", frozenset({str(WORKPLACE_DC_KIND)})),
                choices=(
                    ChoiceOption(
                        value="",
                        label=(
                            "Not set (a SIPP is always relief at source;"
                            " ISAs and cash have none)"
                        ),
                    ),
                    ChoiceOption(value="relief_at_source", label="Relief at source"),
                    ChoiceOption(value="net_pay", label="Net pay"),
                ),
            ),
            FieldSpec(
                key="escalation",
                label="Contribution escalation",
                kind=FieldKind.CHOICE,
                level=FieldLevel.ADVANCED,
                choices=(
                    ChoiceOption(
                        value="",
                        label=(
                            "Not set (a workplace pension grows with"
                            " earnings; other accounts stay fixed)"
                        ),
                    ),
                    ChoiceOption(value="earnings", label="Grows with earnings"),
                    ChoiceOption(
                        value=_FIXED_ESCALATION,
                        label="Fixed amount (the same cash each year)",
                    ),
                ),
            ),
        ),
    )


def _db_pension_section() -> SectionSpec:
    """The repeatable DB-pension section."""
    return SectionSpec(
        key="db_pension",
        title="Defined benefit pension",
        summary="A final-salary or career-average pension, from its statement.",
        description=(
            "Scheme parameters are facts from your benefit statement — "
            "schemes vary too much to guess. The statement date dates "
            "every scheme fact. Still accruing? Enter the accrual rate "
            "and pensionable salary; leave them blank for a deferred "
            "pension."
        ),
        repeatable=True,
        add_label="Add DB pension",
        remove_label="Remove this DB pension",
        fields=(
            FieldSpec(
                key="accrued_annual_pension",
                kind=FieldKind.MONEY,
                label="Accrued annual pension",
                hint="per year at the statement date, e.g. 8500",
                required=True,
            ),
            FieldSpec(
                key="statement_date",
                label="Statement date (dates the scheme facts)",
                kind=FieldKind.DATE,
                hint="YYYY-MM-DD",
                required=True,
            ),
            FieldSpec(
                key="normal_pension_age",
                kind=FieldKind.NUMBER,
                label="Normal pension age",
                hint="e.g. 65",
                required=True,
            ),
            FieldSpec(
                key="revaluation_reference",
                label="Revaluation basis",
                kind=FieldKind.CHOICE,
                required=True,
                choices=(
                    _SELECT_OPTION,
                    ChoiceOption(value="cpi", label="CPI (optionally capped)"),
                    ChoiceOption(value="fixed", label="Fixed annual rate"),
                    ChoiceOption(value="none", label="No revaluation"),
                ),
            ),
            FieldSpec(
                key="revaluation_cap",
                kind=FieldKind.NUMBER,
                label="CPI cap (annual, as a fraction)",
                hint="e.g. 0.05 for CPI capped at 5%; blank if uncapped",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="revaluation_fixed_rate",
                kind=FieldKind.NUMBER,
                label="Fixed rate (annual, as a fraction)",
                hint="fixed basis only, e.g. 0.03",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="early_late_factors",
                label="Early/late retirement factors",
                hint=_FACTORS_MESSAGE.removeprefix("enter "),
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="commutation_factor",
                kind=FieldKind.NUMBER,
                label="Commutation factor (£ lump sum per £1 pension)",
                hint="e.g. 12; blank if not commuting",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="taken_at_age",
                kind=FieldKind.NUMBER,
                label="Take benefits at age (your choice)",
                hint="blank means the normal pension age",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="commuted_fraction",
                kind=FieldKind.NUMBER,
                label="Fraction commuted to lump sum (your choice)",
                hint="0 to 1, e.g. 0.25; blank means none",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="survivor_fraction",
                kind=FieldKind.NUMBER,
                label="Survivor pension fraction (scheme fact)",
                hint="0 to 1, e.g. 0.5; blank means the shipped 50% assumption",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="accrual_rate",
                kind=FieldKind.NUMBER,
                label="Accrual rate (fraction of salary per year of service)",
                hint="e.g. 0.0166667 for a 1/60th scheme; blank if deferred",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="pensionable_salary",
                kind=FieldKind.MONEY,
                label="Pensionable salary (annual)",
                hint="active members only; often below total pay",
                level=FieldLevel.ADVANCED,
            ),
            FieldSpec(
                key="active_until_age",
                kind=FieldKind.NUMBER,
                label="Active until age (your choice)",
                hint="blank means until benefits start",
                level=FieldLevel.ADVANCED,
            ),
        ),
    )


def _annuity_purchase_section() -> SectionSpec:
    """The repeatable annuity-purchase section.

    Every field is a choice (planning §5.1): the record is wholly a
    decision, priced at run time from the annuity-rate assumptions in
    the inspector. The survivor-income choice implies the basis
    (roadmap 9.34): blank buys single-life, a §6 fraction joint-life.
    """
    return SectionSpec(
        key="annuity_purchase",
        title="Annuity purchase",
        summary="Turning part of your pension into guaranteed income.",
        description=(
            "A plan to convert part of your pension pot into guaranteed "
            "lifetime income at a chosen age. Anything not annuitised "
            "stays invested in drawdown; add several purchases at "
            "different ages to annuitise in stages. Everything here is "
            "your choice; the annuity rates applied are assumptions, "
            "shown in the stated-vs-assumed view."
        ),
        repeatable=True,
        add_label="Add annuity purchase",
        remove_label="Remove this annuity purchase",
        fields=(
            FieldSpec(
                key="at_age",
                kind=FieldKind.NUMBER,
                label="Buy at age (your choice)",
                hint="e.g. 68",
                required=True,
            ),
            FieldSpec(
                key=PERCENT_OF_POT_KEY,
                kind=FieldKind.NUMBER,
                label="Share of pension pot, % (your choice)",
                hint="over 0 up to 100, e.g. 50; 100 annuitises the whole pot",
                required=True,
            ),
            FieldSpec(
                key="annuity_type",
                label="Annuity type (your choice)",
                kind=FieldKind.CHOICE,
                required=True,
                choices=(
                    _SELECT_OPTION,
                    ChoiceOption(value="level", label="Level (constant income)"),
                    ChoiceOption(
                        value="escalating",
                        label="Escalating (fixed annual increases)",
                    ),
                    ChoiceOption(
                        value="inflation_linked",
                        label="Inflation-linked (tracks CPI)",
                    ),
                ),
            ),
            FieldSpec(
                key="survivor_fraction",
                label="Survivor income (your choice)",
                kind=FieldKind.CHOICE,
                level=FieldLevel.ADVANCED,
                hint=(
                    "A joint-life purchase continues income to the "
                    "surviving partner at this share after the buyer's "
                    "death, at a lower priced rate; single life stops "
                    "with the buyer."
                ),
                choices=(
                    ChoiceOption(value="", label="None — single life (default)"),
                    ChoiceOption(value="50", label="Joint life — survivor gets 50%"),
                    ChoiceOption(value="66", label="Joint life — survivor gets 66%"),
                    ChoiceOption(value="100", label="Joint life — survivor gets 100%"),
                ),
            ),
        ),
    )


def _partner_section() -> SectionSpec:
    """The partner's person section: same fields, partner copy (§4.11).

    It also carries the household's marriage-allowance claim decision
    (roadmap 9.32) — a choice that only exists with a partner on the
    form, so it lives with the partner's fields and leaves the
    single-person form untouched.
    """
    base = _person_section()
    changes: dict[str, Any] = {
        "key": "partner",
        "title": "About your partner",
        "summary": "Who your partner is, and the age they plan to retire.",
        "description": (
            "Facts about your partner, plus their target retirement age. "
            "Where a tax rule requires marriage or civil partnership, the "
            "plan assumes you qualify."
        ),
        "fields": (
            *base.fields,
            FieldSpec(
                key=CLAIM_MARRIAGE_ALLOWANCE_KEY,
                label="Claim marriage allowance when eligible (your choice)",
                kind=FieldKind.CHOICE,
                level=FieldLevel.ADVANCED,
                hint=(
                    "Checked each tax year: whoever's income sits inside "
                    "their personal allowance transfers it to the other, "
                    "reducing the household's tax."
                ),
                choices=(
                    ChoiceOption(value="", label="Yes — claim when eligible (default)"),
                    ChoiceOption(value="yes", label="Yes — claim when eligible"),
                    ChoiceOption(value="no", label="No — never claim"),
                ),
            ),
        ),
    }
    return replace(base, **changes) if changes else base


def _partner_state_pension_section() -> SectionSpec:
    """The partner's state pension section."""
    base = _state_pension_section()
    changes: dict[str, Any] = {
        "key": "partner_state_pension",
        "title": "Partner's state pension",
        "summary": "Their DWP forecast — or the full State Pension, assumed.",
        "description": base.description.replace(
            "Your official", "Your partner's official"
        ),
    }
    return replace(base, **changes) if changes else base


def _partner_wrapper_section() -> SectionSpec:
    """The partner's repeatable savings-wrapper section."""
    base = _wrapper_section()
    changes: dict[str, Any] = {
        "key": "partner_wrapper",
        "title": "Partner's account",
    }
    return replace(base, **changes) if changes else base


def _partner_db_pension_section() -> SectionSpec:
    """The partner's repeatable DB-pension section."""
    base = _db_pension_section()
    changes: dict[str, Any] = {
        "key": "partner_db_pension",
        "title": "Partner's defined benefit pension",
        "description": base.description.replace(
            "your benefit statement", "your partner's benefit statement"
        ),
    }
    return replace(base, **changes) if changes else base


def _partner_annuity_purchase_section() -> SectionSpec:
    """The partner's repeatable annuity-purchase section."""
    base = _annuity_purchase_section()
    changes: dict[str, Any] = {
        "key": "partner_annuity_purchase",
        "title": "Partner's annuity purchase",
        "description": base.description.replace(
            "your pension pot", "your partner's pension pot"
        ),
    }
    return replace(base, **changes) if changes else base


def build_facts_form_view_model() -> FactsFormViewModel:
    """Assemble the facts entry screen (roadmap 8.2, 9.31).

    The acceptance criterion is that every §5.1 fact is enterable with
    its ``as_of`` date; the guard is ``tests/test_app_forms.py``'s
    coverage sweep over the §5.1 fact list. The partner sections carry
    the same fields under partner keys and copy, shown only while a
    partner is on the form (planning §4.11).
    """
    return FactsFormViewModel(
        title="Your plan's facts",
        intro=(
            "Everything here is either a fact you state or a choice you "
            "make — never a guess. Balances and your state pension "
            'forecast carry an "as of" date that defaults to today '
            "when blank; estimates and defaults live in the "
            "assumptions inspector. Fields marked * are required; "
            'each section\'s "More options" reveals its rarely '
            "needed fields."
        ),
        person=_person_section(),
        spending=_spending_section(),
        retirement_income=_retirement_income_section(),
        state_pension=_state_pension_section(),
        wrapper=_wrapper_section(),
        db_pension=_db_pension_section(),
        annuity_purchase=_annuity_purchase_section(),
        partner=_partner_section(),
        partner_state_pension=_partner_state_pension_section(),
        partner_wrapper=_partner_wrapper_section(),
        partner_db_pension=_partner_db_pension_section(),
        partner_annuity_purchase=_partner_annuity_purchase_section(),
        submit_label="Save facts and project",
        clear_label="Clear the form",
        example_note=(
            "This is an example plan so you can see glidepath's output "
            "straight away — nothing here is your data. Replace the "
            "values with your own facts and save, or clear the form to "
            "start blank."
        ),
        cleared_note="Form cleared — enter your facts and save to project.",
        add_partner_label="Add a partner",
        remove_partner_label="Remove partner",
        remove_partner_confirm=(
            "Remove your partner from the plan? Their details and every "
            "entry under them — accounts, DB pensions, and annuity "
            "purchases — will be deleted from the form."
        ),
        drawdown_only_confirm=(
            "Switch to drawdown only? The annuity purchases on the form "
            "will be deleted."
        ),
        view_labels={FormView.SIMPLE: "Simple", FormView.DETAILED: "Detailed"},
        steps=(
            FormStep(key="you", label="You", sections=("person",)),
            FormStep(key="spending", label="Spending", sections=("spending",)),
            FormStep(
                key="retirement_income",
                label="Retirement income",
                sections=(
                    "retirement_income",
                    "annuity_purchase",
                    "partner_annuity_purchase",
                ),
            ),
            FormStep(
                key="state_pension", label="State Pension", sections=("state_pension",)
            ),
            FormStep(key="accounts", label="Accounts", sections=("wrapper",)),
            FormStep(key="db_pensions", label="DB pensions", sections=("db_pension",)),
            FormStep(
                key="partner",
                label="Partner",
                sections=(
                    "partner",
                    "partner_state_pension",
                    "partner_wrapper",
                    "partner_db_pension",
                ),
            ),
        ),
        simple_view_note=(
            "Simple asks only who you are and what you have. Switch to "
            "Detailed to add a spending need, your State Pension "
            "forecast (the full State Pension is assumed until you do), "
            "DB pensions, annuities, withdrawal strategies and "
            "statement dates."
        ),
    )
