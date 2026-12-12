"""User-facing product copy (planning §1, §4.7).

The disclaimer is a product requirement: shown on first run and in
About, preserved in exports and the README. The wording here is the
canonical in-app copy and matches the README's Disclaimer section.
"""

from typing import Final

APP_NAME: Final = "glidepath"

DISCLAIMER_TITLE: Final = "Before you start"

DISCLAIMER_BODY: Final = (
    "Glidepath is a personal modelling tool for exploring retirement "
    "scenarios. It is not financial advice and is not regulated; its "
    "outputs depend on assumptions that will not match reality. Do not "
    "make financial decisions based solely on this tool."
)

DISCLAIMER_ACCEPT_LABEL: Final = "I understand — continue"

DISCLAIMER_DECLINE_LABEL: Final = "Quit"

ABOUT_TITLE: Final = f"About {APP_NAME}"

HELP_MENU_LABEL: Final = "Help"

HELP_GUIDE_TITLE: Final = f"How to use {APP_NAME}"

DATE_PICKER_TOOLTIP: Final = "Pick a date from the calendar"

HELP_GUIDE_INTRO: Final = (
    "Glidepath uses your facts and choices to project retirement savings. "
    "You can inspect and change the assumptions behind the figures."
)

HELP_GUIDE_SECTIONS: Final[tuple[tuple[str, str], ...]] = (
    (
        "Start from the example",
        (
            "Explore example keeps the sample figures on screen. Start my plan "
            "opens a blank form. Open plan loads a file from your computer. "
            "Glidepath reopens your last saved or opened plan on the next launch."
        ),
    ),
    (
        "Overview — see how long your savings could last",
        (
            "The estimate uses average returns and shows today's buying power. "
            "It uses the tax year end before retirement, or the first projected "
            "year end if already retired or retiring this tax year. For couples "
            "it uses the later retirement date. Add annual spending to see if "
            "the projection covers it. A shortfall can include unpaid tax."
        ),
    ),
    (
        "Your plan — enter what you know",
        (
            "Use Simple to enter personal details, retirement spending and "
            "accounts. Add a partner if planning together. Fields marked * are "
            "required. Use Detailed for a State Pension forecast, defined benefit "
            "pensions, annuities, withdrawal strategies and statement dates. "
            "Both views share the same data. Update projection applies all "
            "sections together. Use File → Save plan to write your changes to disk."
        ),
    ),
    (
        "Pensions and contributions",
        (
            "Glidepath assumes a full new State Pension unless you enter a "
            "forecast or exclude it. Get your forecast at gov.uk/check-state-pension. "
            "Balance and forecast dates default to today. Workplace pension "
            "contributions rise with earnings unless you choose Fixed amount."
        ),
    ),
    (
        "Charts and simulations",
        (
            "Open Charts and simulations in Overview for income, tax, savings "
            "and tables. Choose today's money or nominal amounts. To explore "
            "market uncertainty, select Monte Carlo, choose the number of paths "
            "and seed, then press Run Monte Carlo. The fan chart shows ranges "
            "across simulated paths. The same inputs and seed reproduce the run. "
            "Changing the plan clears earlier results."
        ),
    ),
    (
        "Retirement tools and backtesting",
        (
            "In Charts and simulations, expand Retirement tools and backtesting. "
            "Find earliest age tests a share of gross pay as an after-tax income "
            "target. Find sustainable income estimates net yearly spending for "
            "a chosen retirement age. Both use fixed real spending. Run backtest "
            "replays historical markets and shows the best and worst starting years."
        ),
    ),
    (
        "How spending is funded",
        (
            "Income in payment covers spending first, after tax. The projection "
            "then draws from general accounts and cash, ISAs and LISAs, "
            "crystallised pensions, then uncrystallised pensions. This order is "
            "fixed. Change the withdrawal strategy in Your plan under Retirement "
            "income to explore different ways to set the amount drawn."
        ),
    ),
    (
        "What if? — try a different retirement age",
        (
            "Enter your age at retirement and press Compare. The dashed line "
            "is your current plan. Your partner's target stays the same. "
            "This preview is temporary. Open Named scenarios to keep alternatives "
            "with the plan. Add a scenario and choose Change a value to vary one "
            "decision or assumption at a time."
        ),
    ),
    (
        "Assumptions — check every number",
        (
            "Choose a row to see its source and date. Double-click to change "
            "an assumption. Enter rates as fractions (0.04 means 4%). "
            "Leave the value blank to restore the default. The other sections "
            "show your stated facts, choices and plan structure."
        ),
    ),
    (
        "Save and reopen your plan",
        (
            "File → Save plan writes the updated plan, assumptions and named "
            "scenarios to a local file. Save plan as lets you choose another "
            "file. All your data stays on your computer."
        ),
    ),
    (
        "Export the plan",
        (
            "File → Export cash flow (CSV) writes the annual figures using "
            "the money basis selected in Charts and simulations. Export report "
            "(PDF) includes the plan inputs, assumptions, detailed projections "
            "and any named scenario comparisons."
        ),
    ),
    ("Not financial advice", DISCLAIMER_BODY),
)
