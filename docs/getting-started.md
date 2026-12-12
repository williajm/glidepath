# Getting started with glidepath

A step-by-step guide to installing glidepath, entering your plan, reading
the projection, and changing the assumptions behind it. Every screen
mentioned here is also described inside the app under Help → "How to use
glidepath".

> Glidepath is a personal modelling tool for exploring retirement
> scenarios. It is not financial advice and is not regulated; its
> outputs depend on assumptions that will not match reality. Do not make
> financial decisions based solely on this tool.

## Step 1 — Install

### Windows x64

1. Visit [Glidepath downloads](https://williajm.github.io/glidepath/#windows-download)
   and choose **Download for Windows**. Python is included.
2. From v1.4.0, open the file ending in `-setup.exe` and choose **Install**.
   It installs for your Windows account.
3. Open **Glidepath** from your Start menu. Continue to **Step 2** below.

To update, close Glidepath and run the new installer. To uninstall,
find Glidepath in **Settings → Apps → Installed apps**. Your saved
`.glidepath.json` files stay where you put them.

**Prefer a portable app?** Download the portable EXE, keep it in a
folder of your choice and double-click it to launch. Older releases
only have this option. To update, close the app and replace the EXE.
If you switch to the installer, open your existing plan from **File**.

Both downloads are unsigned. Windows may show **“Windows protected your PC”**
or an unknown publisher warning. Check that the file came from the
[official release](https://github.com/williajm/glidepath/releases/latest).

### Install with uv

You can also install Glidepath with [uv](https://docs.astral.sh/uv/), which
fetches the Python it needs — you do not need Python installed first.

1. **Install uv.** Open a terminal (Windows: PowerShell) and run one
   line.

   Windows:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

   macOS or Linux:

   ```sh
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Close and reopen the terminal, then check that `uv --version` prints
   a version.

2. **Install glidepath:**

   ```sh
   uv tool install --python 3.14 glidepath
   ```

   This downloads glidepath and everything it needs (including the
   Python it runs on) — allow a few minutes and a few hundred megabytes
   the first time.

3. **Launch it:**

   ```sh
   glidepath
   ```

If the terminal cannot find `glidepath`, run `uv tool update-shell`
once and reopen the terminal. To move to a newer release later, run
`uv tool upgrade glidepath`.

## Step 2 — First launch

Read and accept the disclaimer. **Overview** opens on a labelled
example. Choose **Explore example** to look around, **Start my plan**
to begin with a blank form, or **Open plan…** to load a file.
Glidepath reopens your last saved or opened plan on later launches.

Everything stays on your computer. Nothing is transmitted anywhere.

## Step 3 — Gather what you will enter

The projection is built from **facts** you state and **choices** you
make; the app never guesses either. Collecting these before you start
makes **Your plan** quicker to complete. Only the starred items are
required — leave anything else blank if it does not apply.

**About you**

- Date of birth \*
- Tax residency \* — England, Wales or Northern Ireland, or Scotland
  (they have different income-tax bands)
- Gross employment income per year (before tax; from your payslip or
  P60)
- Target retirement age \* — your choice; you can test others later

**Household spending**

- Annual spending in today's money, after tax — what you expect to
  need in retirement, not what you spend now with a mortgage and
  commute

**State pension**

- Your official forecast: the weekly amount from
  [gov.uk/check-state-pension](https://www.gov.uk/check-state-pension),
  and any "protected payment" it shows. The app uses DWP's figure as
  stated — it never re-derives it.
- No forecast to hand? Leave it blank: the full new State Pension is
  assumed from your State Pension age and shown as an assumption until
  you enter the forecast. If you won't get one, choose "No — leave the
  State Pension out".

**Each account** (a pension, ISA or other savings account) — one
entry per account

- Kind: workplace pension, SIPP, stocks & shares ISA, Lifetime ISA,
  general investment account, or cash savings
- Balance \* from your latest statement, and the statement date (for
  pensions, the uncrystallised balance; a separate field takes any
  amount already in drawdown)
- Your own contribution per year (gross) and, for a workplace pension,
  your employer's — from your payslip or scheme terms
- For pensions, how tax relief is given: **net pay** (contribution
  taken before tax) or **relief at source** (the provider adds basic
  rate relief) — your scheme booklet or payslip says which
- Optionally, the equity percentage you hold it in; left blank, the
  account follows the app's de-risking glide path

**Defined benefit pension** — if you have one, from its latest
statement

- Accrued annual pension and the statement date, and the scheme's
  normal pension age
- If you are still building it up: the accrual rate (e.g. 1/60th) and
  your pensionable salary

**A partner** — the same set of facts for them, entered in the partner
sections; the app then models the household together.

## Step 4 — Fill in Your plan

<p align="center">
  <img src="screenshots/facts.png" alt="Your plan with the example details in Simple view" width="700">
</p>

1. In **Simple**, choose **You** to enter your details, **Spending** for
   your optional annual retirement target and **Accounts** for each
   pension or savings account. Choose **Partner** to plan together.
   **Detailed** adds retirement income options, State Pension forecasts
   and defined benefit pensions. Both views share the same form.
2. Fields marked `*` are required. Hover any field for its guidance;
   in Detailed, each section's **More options** reveals the rarely
   needed fields. Dates can be typed as `YYYY-MM-DD` or picked from
   the calendar.
3. **Retirement income** holds two choices you can change any time:
   drawdown only (the default — everything stays invested and is drawn
   as needed) or an annuity/mix, and which drawdown withdrawal strategy
   to model. The defaults are fine to start with.
4. Press **Update projection**. Glidepath takes you to any fields that
   need correcting. A successful update opens **Overview**. Use
   **File → Save plan** to keep your plan on disk.

## Step 5 — Read the projection

<p align="center">
  <img src="screenshots/charts.png" alt="Overview with estimated retirement savings and the projected balance by tax year" width="700">
</p>

**Overview** shows total savings in today's money under one set of
average returns. It reads the last tax year end before retirement, or
the first projected year end if already retired or retiring this tax
year. For a couple it uses the later retirement date. The chart labels
each tax year by its start year. The first and last years may be partial.

If you enter spending, the summary shows whether the plan covers it.
A shortfall can also include tax the plan could not pay. If you leave
spending blank, the projection still shows savings but cannot tell you
whether your spending is affordable.

Choose **Charts and simulations** to see individual accounts, income
and tax. Hover over a bar for the figures, switch between **Chart**
and **Table**, or change the money basis. Choose **Simulate market
uncertainty (Monte Carlo)**, set the paths and seed, then select **Run
Monte Carlo** for the success rate, probability of ruin and fan chart.
The same inputs and seed reproduce the same result.

Expand **Retirement tools and backtesting** for three more questions.

- **When can I retire?** — set the percentage of gross pay (66%
  by default) and press **Find earliest age**.
- **How much can I draw down?** — pick a retirement age and press
  **Find sustainable income** for the highest net income, in today's
  money, the plan sustains from that age.
- **Historical backtest** — press **Run backtest** to replay the plan
  over every starting year of market history since 1900 and see the
  share of starting years it survives, plus the best and worst.

Runs execute in the background, and any change to the plan clears a
held result so the screen never shows a run that no longer matches
your inputs.

## Step 6 — Adjust the assumptions (growth rate, inflation, fees…)

<p align="center">
  <img src="screenshots/stated_vs_assumed.png" alt="Assumptions with the selected estimate’s source and date" width="700">
</p>

Everything the projection needed that you did not state is an
**assumption** the app supplied — investment growth, inflation, fees,
how long to plan for. The **Assumptions** tab lists every one
with its value, its source, the date it was recorded, and whether it is
the *Glidepath default* or *Your override*.

To change one:

1. Open the **Assumptions** tab and find the row in the
   assumptions table.
2. Check its source and date below the table. Choose **Edit assumption**
   or double-click the row. Enter a new value. The projection
   re-runs the moment you confirm, and the row's status changes to
   *Your override*.
3. To go back to the default, double-click again and leave the value
   **blank**.

Rates are entered as plain fractions per year — `0.04` means 4% — and
the return rates are **above inflation** (real), so the shipped 4%
equity return with 2% inflation is 6% in cash terms.

The assumptions most people want to look at first:

| Row on the tab | Glidepath default | What it does |
| --- | --- | --- |
| Equity return (above inflation) | `0.04` (4%/yr) | **The growth rate** — real return on the equity part of every account |
| Bond return (above inflation) | `0.005` (0.5%/yr) | Real return on the bond part |
| Cash return (above inflation) | `-0.005` (−0.5%/yr) | Real return on cash |
| Inflation (CPI) | `0.02` (2%/yr) | Turns today's money into future cash; also how tax thresholds move once the current freeze ends |
| Earnings growth (above inflation) | `0.005` (0.5%/yr) | How your salary — and contributions set to grow with it — rise |
| Platform fee | `0.0025` (0.25%/yr) | Charged on every invested account |
| Fund fee | `0.0015` (0.15%/yr) | Fund charges (OCF) on every invested account |
| Planning horizon age | `95` | The age the projection runs to — the money has to last this long |
| Default glide path shape | 80% equity, de-risking over the 15 years before retirement to 40%, then held | The asset mix of any account where you left the equity % blank |
| Equity / bond / cash volatility | `0.18` / `0.07` / `0.01` | How much returns vary — Monte Carlo only |
| State pension uprating policy | triple lock | How the state pension grows each year |

The other rows (correlations, yields, annuity rates, survivor
fractions) are documented with their sources in the **Default
assumptions** section of `docs/planning.md`, and each row's *Source*
column on the tab says where its figure came from.

A few rows are small tables rather than single numbers (the glide
path shape, the uprating and tax policies). Double-clicking one opens
a multi-line prompt showing the current `key = value` lines; edit the
values you want and keep the rest. For example, a more aggressive
glide path:

```text
equity_start = 0.9
derisk_years_before_retirement = 10
equity_at_retirement = 0.5
transition = linear
in_drawdown = hold
```

Your overrides are saved with the plan and shown as *Your override*
everywhere the plan is reported — so a projection can always answer
"which of these numbers did I state, and which did the app assume?"

## Step 7 — Compare retirement ages

Choose **Try another age** on Overview, or open **What if?**. Enter
a retirement age and select **Compare**. The dashed line shows the
current plan. Only your retirement age changes in the preview. For
couples, your partner keeps their planned age.

<p align="center">
  <img src="screenshots/what_if.png" alt="What if? comparing the example plan with retirement two years earlier" width="700">
</p>

The comparison is temporary. To save alternatives with your plan,
open **Named scenarios**.

1. Press **Add scenario…** and name it (say, "Retire at 60").
2. Press **Change a value…**, pick what to change — one of your choices
   (retirement age, a contribution, the withdrawal strategy) or an
   assumption (such as the equity return) — and enter the value.
3. The comparison table and chart show every scenario against the
   **Base plan** on the metric and money basis you pick.

A scenario never changes a stated fact; only choices and assumptions
can be overridden, which is the point of separating them.

## Step 8 — Save and export

- **File → Save plan** writes everything — facts, choices, overrides,
  scenarios — to a `.glidepath.json` file wherever you choose
  (**Save plan as…** picks a new file); **Open plan…** loads one back,
  and the last plan you used reopens on the next launch. Opening a
  plan, clearing the form or closing the app offers **Save**, **Discard**
  or **Cancel** if the current plan has unsaved changes. Cancelling or
  a failed save leaves your plan in place.
- **File → Export cash flow (CSV)** writes the per-year table exactly as
  charted, for a spreadsheet.
- **File → Export report (PDF)** prints the whole plan: your inputs
  with their stated-vs-assumed provenance, the charts, Monte Carlo
  metrics when a run is held, and the scenario comparison. Both
  exports carry the disclaimer.
