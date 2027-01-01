# Current behavior and calculation reference

This describes the [current LookThrough build](app/version.py). It is a reference for understanding and
changing the application, not a permanent product specification. New features can
revise these choices with clear behavior, data migration and verification.

## Portfolio sources

One portfolio per SQLite database; several local files can be deliberately selected.
Transaction-tracked positions use quantities and dated prices. Statement-valued
positions use dated value observations, without invented units or cash events.
A position is never counted in both modes. Fully sold positions remain in history.

Separate cash uses the latest eligible end-of-day confirmation plus later cash
effects. A same-date confirmation includes that day's activities. Confirmations
create no postings; corrections are not income, spending or performance. Accounts
whose cash is included in an aggregate value have no separate cash sleeve. Custody
and a linked cash-settlement account remain distinct; each effect is counted once.

Native currency amounts remain authoritative. Apply ownership share and withdrawal
access separately. Restricted included capital still contributes to net worth;
access affects available withdrawals. Source values expose their effective dates,
valuation mode, completeness and freshness. Missing means unknown, never zero.

Buys, sells, dividends and deposit events save related rows atomically. Posted
activities are reversed rather than rewritten. Corrections to dated prices/values,
FX and cash retain explicit confirmation/audit behavior. Source value changes alone
are not measured investment returns. Frozen snapshots/comparisons are audit records,
not editable holdings or sources for subsequent portfolio facts.

Setup and Add holding share one opening-position command. It reserves the
database writer, rechecks the active account and instrument, and prevents
a second registration of the same instrument in the same account. New
instrument details, the position and either a posted opening quantity or a
statement observation commit together. Neither opening moves cash. Existing
fixed deposits use the statement path for principal. Recording contract
terms remains a separate step. A failed save leaves the form available for
review and retry.

When rolling over a fixed deposit, the renewal form starts with the maturing
deposit’s name and bank reference. Both are editable. The renewed term gets its
own position and inherits the deposit’s FIRE bucket, including an unset bucket.
The confirmed principal funds the renewed term and confirmed interest goes to the
selected cash account.

## Exact quantities and storage

All financial services use Decimal. Source columns use checked signed 64-bit scaled
integers: three storage decimals for money, six for units/prices/entered FX, eight
for dimensionless fractions. Currency validation restricts money to its minor unit
(normally two; supported zero/three-place currencies differ). Four-place monetary
currencies remain unsupported. Percent inputs accept up to six decimal places.

Excess input precision and overflow are errors. Calculated settlements use half-up
rounding; intermediate conversions/projections retain Decimal precision. Portfolio
quantities are replayed with exact values, rather than SQLite floating-point SUM.

Schema head `f2b47d39ac61` retains the decimal-conversion evidence introduced by
`e8f2a6b0c4d7`. Older data upgrades
round according to these rules in a staged copy, retain before/after records and
validate source history before replacement. Original immutable snapshots and FX
provider evidence remain unchanged. Lossy schema downgrade is refused; a preserved
pre-upgrade SQLite copy is the recovery path. JSON format 12 includes conversion
records and saved Monte Carlo analyses. Restore accepts formats 1–12.

## FX

Reporting currency is a view. Saved dated EUR reference sets provide coherent
inverses and cross rates; only rates from the same eligible set are combined.
Prior individual-pair records remain available before the first saved reference
set. A missing leg never silently inherits an older date. Effective dates and
staleness remain visible.

Settings can manually request Banca d'Italia's public JSON exchange-rate table.
The request carries no portfolio contents or requested holding identifiers. Review
before saving; repeated identical data is a no-op. A changed same-date edition
requires explicit replacement and retains the previous edition. Historical dates
are not polled. Manual entry/correction and offline use remain supported. Large
manual changes require acknowledgement. Public indicative FX is not a trade quote.
Provider format/address changes can require application maintenance.

Manual and downloaded FX reviews use the same SQLite write reservation as
ledger edits. The download finishes before any save begins. While holding
the reservation, the app rechecks the saved editions and the portfolio’s
required currencies. A busy database leaves the review available to retry
without another download. If another edit changed the rates, start a new
review. If a required currency is missing, complete the set before saving.

## Allocation and buckets

Economic roles are Equity, Income, Liquidity and Alternatives. Dated instrument
weights total 100% subject to the existing validation tolerance. Cash is Liquidity.
Role allocation differs from a spending bucket; one does not imply the other.
Instrument-wide metadata omitted from current forms is retained in stored records.

Current buckets are Now, Bridge, Growth and Projects, one per instrument. Projects
contribute to net worth/allocation but are excluded from retirement funding. Legacy
stored role/bucket mappings are implemented in the classification service; changing
labels must not reinterpret those records accidentally.

Overview calculates each role’s share of classified included holdings plus
included cash. This includes classified Projects holdings. Its allocation
card explains why retirement percentages can differ.

Allocation targets are user-entered. Edit target ranges is available in Overview’s
Asset allocation card and Settings’ Portfolio settings section; both links retain
the selected database. Target comparisons and chart bands are withheld when
included values are missing or unclassified.

Overview orders included value, optional Attention, asset allocation and
source currency. The position and cash counts expand the gross breakdown.
It opens by default for partial, missing or stale totals and for nonzero
share exclusions, restrictions or term liquidity. Attention is omitted
when there are no actionable items. Otherwise it starts collapsed and
shows counts for missing and stale data,
classification, deposits, accounts and retirement as applicable. Opening
it exposes the existing corrective actions. The shared spending inputs
provide retirement alerts without running the reserve waterfall here.
The currency table shows a status column only for exceptions. Calculation
notes explain the denominators and the distinction between valuation
currency and underlying exposure. Unclassified amounts and unavailable target
comparisons remain visible alongside allocation.

Accounts shows Value by institution between the account list and
relationship minimums, using the same header date/currency controls,
exception-only status column, lighter dividers and collapsed Calculation
notes as Overview. Percentages use the known included total and
portfolio shares. Missing amounts and undefined percentages stay explicit.
Commercial minimums continue to use full eligible balances. Reporting
currency selections on Accounts, Overview and Funding & buckets affect
the current view only. Overview's related links preserve the date and
currency. The planner keeps its own plan inputs and review requirements.

Holdings, Account detail and Instruments place the date beside the title on
wide screens. Holdings keeps the date selector available even before the first
holding existed. Update values is the primary action when positions or cash
exist. Holdings omits same-currency FX labels and hides the Status column
when there are no exceptions or fixed deposit details to show.

Account links preserve the selected date when opening an account and returning
to Accounts. Partial and Stale badges appear beside affected amounts in both
views. Account detail leads with the included amount and expands the gross
value and access breakdown for partial, stale or missing values, share and
access restrictions, access notes or term liquidity. The institution table
remains available when the chart cannot load.

The classification editor labels the current classification's effective date
and puts definitions in the Role & bucket guide. These pages use the system
font with tabular figures for amounts and monospace for identifiers and
account references.

Retirement → Funding & buckets contains FIRE buckets and the ten-year
reserve assessment at `/retirement/funding`. The assessment compares
Now with three years of Core and Bridge with seven years of Core, held constant in
the selected date's purchasing power (zero real return). Without an adopted plan,
the unsplit annual spending budget is identified explicitly. Negative sourced cash
adds to Now's requirement. This reserve check is not a full retirement projection.

Cash is assigned once through the Now/Bridge waterfall. Account access and deposit
maturity independently govern eligibility. Current bucket placement is shown before
cross-bucket applications; the sequential waterfall determines total coverage,
Growth reliance and shortfalls. Show uncapped surpluses/gaps and distinct unused
reserves. Percentage charts use the same positive eligible starting capital as the
reserve service, including Growth. Unknown/zero denominators withhold percentages.

### Rebalancing preview

Overview → Asset allocation → Simulate rebalancing opens a read-only
what-if form for the displayed portfolio date and reporting currency.
It accepts one source and up to three distinct destinations. The source
is either fresh money or an existing holding or cash balance. The total
of destination amounts is the contribution or amount moved. Keeping
proceeds in cash requires a separate cash destination. Transfers use
included reporting values, capped at the source's accessible amount.
Each destination applies its account's current access fraction to the
increment. Existing investments keep their recorded role weights and bucket.
One hypothetical investment may take a single role and bucket and borrow
an existing account, institution and valuation currency.

A locked deposit links to a preview at maturity. This changes the as-of
date for the entire portfolio, uses available dated values and never adds
projected interest. Missing terms keep a deposit locked. A deposit cannot
be a purchase destination. Missing values, unclassified amounts or
nonpositive totals prevent a comparison. Stale values remain flagged.
A changed portfolio basis requires a fresh form. No quantity, trade,
settlement, price, FX rate or fee is inferred. The result models exposure
changes, without testing order execution or account transfer permissions.

The after view uses the same allocation, target, institution, currency and
reserve calculations as the live pages. Incomplete funding data withholds
the reserve comparison. Simulations expire with the page and do not change
the ledger, saved snapshots, retirement assumptions or Monte Carlo inputs.

## Page layout and weekly updates

Financial amounts use the system font with tabular figures. Identifiers,
references and paths use monospace. Tables have sentence-case headings.
The top bar keeps Add activity available as a secondary action. Notes and
definitions expand on demand.

Activity history starts with filters collapsed. Active filters or invalid
entries open the panel. On Update values, apply the date in the header
before entering changes. The date shown above the sections is the date
each section will save. Sections save independently and leave blank rows
unchanged.

## Deterministic retirement

When a projection is available, calculated capacity and the planned
lifestyle precede the assumptions editor. The editor opens for initial
entry and validation errors. The capacity result states that the planner assumes
constant annual return rates and draws from available funds in Cash → Now →
Bridge → Growth order. The Monte Carlo card shows the reviewed Flexible budget
and explains that the simulation uses proportional withdrawals and annual
rebalancing instead of bucket order. Both explanations appear with notes closed.

Retirement is the current planner and the place to set planning inflation.
Settings does not display the older standalone inflation assumption. The former
funding-assumptions and projection URLs redirect to Retirement; submissions to
those retired forms do not change saved data. Existing budget-style plans expose
View existing budget plan from Retirement, while new and affordability plans use
the current planner. Stored historical assumptions remain preserved.

The planner solves a steady annual real maximum Flexible capacity alongside entered
Core spending, returns, inflation, working-year net savings, dated retirement income,
retirement age, final age and a real-money legacy goal. Calculations identify Core
shortfalls and unreachable legacy goals. Withdrawal amounts are before unmodelled
withdrawal taxes; planned income's contribution is shown when applicable.

Included non-Project capital remains modelled while restricted. Account access and
fixed-deposit maturity independently control withdrawal availability. Withdrawals
follow Cash → Now → Bridge → Growth, preserving source identity and proportional
mixed-role sales. Deposits follow the existing principal/quoted-terms model, not a
general accrual engine. Positive working savings enter at year-end in the starting
retirement mix and stop at retirement; working living costs are assumed salary-funded.

Calculated capacity and chosen spending are separate. The second card accepts an
exact annual Flexible target in portfolio-date purchasing power, with rounded
monthly equivalents. Review this lifestyle evaluates that target with the shared
annual engine; Use calculated maximum explicitly selects the solver's exact annual
result, never a reconstructed rounded monthly number. Both are unsaved exploration.
Targets can be zero or above calculated capacity, but Core plus Flexible must be
positive. Charts and annual tables describe the chosen reviewed lifestyle, not the
maximum. Core failures, Flexible failures, missed final-capital goals and unpaid
opening obligations are identified separately. Missing inputs retain the target
but withhold affordability and adoption.

Save as my plan explicitly adopts the reviewed Core + chosen Flexible budget.
An unsupported lifestyle requires acknowledgement; adoption records an objective,
not an affordability certification. Reopening defaults to that saved target while
recalculating capacity. New valuations, assumptions or capacity shortfalls never
automatically raise or clamp the saved target. Later-date review rebases Flexible
consistently with Core; it does not write the plan. A draft date change uses the
previous money basis's inflation. A currency change or a date before the target's
base date requires explicit Flexible entry, without implicit FX conversion.

Signed reviews pin the chosen target and portfolio evidence. Adoption checks both
source evidence and saved-plan state under a SQLite write reservation, so an older
tab cannot overwrite a newer adoption without fresh review. Old capacity-only
links can still be viewed/tested with their original maximum semantics, but must
be freshly reviewed before adoption. The existing flexible_amount column remains
adopted annual spending: previously saved amounts, inactive spending rules and
frozen comparisons are preserved. No schema or backup-format migration is needed;
there is no automatic-follow-capacity preference or new persistent plan archive.

Shared spending views use the adopted budget; the ten-year reserve card intentionally
uses only Core. Simulated income, spending changes and sales never post ledger
entries. Optional spending rules and named frozen return-path comparisons remain
read-only experiments unless an explicit adoption action applies. With JavaScript,
edited inputs mark displayed results as the previous review and disable adoption
and Monte Carlo entry until review. Without JavaScript, adoption still explicitly
identifies and saves only the signed reviewed annual target.

Actual-spending charts show nominal annual payments and a purchasing-power reference;
capital charts use today's money with nominal equivalents. The legacy target has
both bases at the final age. Printable reports expose corresponding annual tables.

## Monte Carlo

The USD experiment starts from a reviewed deterministic lifestyle, saved or unsaved,
and defaults to its chosen Flexible target. Any valid nonnegative annual amount can
be tested, including zero and amounts above deterministic capacity; this changes
only the experiment, never the reviewed target or adopted plan. Deterministic
capacity is shown as a reference, not a ceiling for different withdrawal/rebalancing
rules. Returning to the reviewed Retirement link preserves its target. It compares
current and one alternative allocation across 1,000 shared repeatable paths. Proportional withdrawals
and annual rebalancing replace bucket ordering in this experiment. Projects and real
access/maturity limits remain; source preparation still expects bucket classification.
Bucket-free portfolio planning is not an implemented mode.

The setup table shows the retirement assets used for both recorded and
model percentages and the value excluded for Projects. Restricted assets
count in the mix. Negative cash is a separate opening obligation and reduces
starting capital. The model treats fixed deposits as Liquidity while the
recorded column keeps their assigned roles. Assumptions shows the current
and alternative retirement mixes used as annual rebalancing targets.

The alternative allocation shows an exact total with the remaining or excess
percentage, and a distinct complete state at exactly 100%. With JavaScript,
debounced localhost-only requests validate just the four entered percentages using
the same Decimal fields and summation as submission. Blank or invalid fields
withhold the total rather than inventing zero. Delayed responses cannot replace
newer feedback; connection failure leaves ordinary submission available. These
checks do not run simulations, change a plan or normalize allocations. CSRF still
applies. Without JavaScript, the displayed total reflects the rendered fields and
Run comparison validates edits and returns updated totals with linked errors.

Comparison model v3 retains v2's user-entered nominal compound growth, fixed inflation, annual
independent correlated normal log-return shocks and no upper-return clipping.
Equity annual-return volatility is 16.3%, converted to log volatility consistently
with entered growth. Income and Alternatives use illustrative 6% and 16% log-return
volatility; Liquidity has zero simulated volatility. Equity/Income shock correlation
is +0.35; gold shocks have zero correlation with either, not a guaranteed hedge.

Exposure proxies are global equities, intermediate investment-grade bonds, cash/
deposits and gold. Deposits are mapped to Liquidity for the experiment and receive
its entered fixed return, including before maturity; recorded classifications stay
intact. The preset equity annual-return volatility of 16.3% is an illustrative
broad-market value; holding it constant throughout the user's horizon is this
application's modelling choice. Growth rates are user-entered; bond and gold
volatility settings are illustrative.

Preset risk parameters and any prepopulated example inputs are supplied to help
users explore and test the software's calculation logic. They are not recommended
investment assumptions, personalized investment advice, or recommendations to buy,
sell or hold any asset or adopt any allocation. Simulation results are conditional
illustrations, not forecasts or guarantees of future performance, and should not
be relied on alone for investment or retirement decisions. Users should assess
the suitability of all assumptions for their circumstances and seek qualified
professional advice where needed.

At the annual boundary, available assets pay net spending proportionally; remaining
available assets rebalance before returns. Locked holdings cannot be traded: deficits
are calculated against the total including locked holdings, and available money fills
them proportionally when the target is infeasible. Working savings enter at year-end.
The shared annual engine and exact tests define the detailed source/date boundaries.

For each proportional withdrawal, the engine first takes the lesser of the amount
needed and the capital available at that step. Only the uncovered remainder counts
as a shortfall, including any genuine sub-cent gap. Earlier comparisons could count
rounding residue from splitting a payment across sources as a failed path. Version 3
also retains a guard digit when needed to reconcile the last share. The market
draws and seed are unchanged. Run older comparisons again from Retirement to get
corrected frequencies. Earlier signed run links require a fresh comparison.
This change requires no database or backup migration.

Results separate full-lifestyle funding, Core shortfalls and the final-age goal;
percentile charts are distributions, not individual paths. Printable tables and paired
paths allow inspection. Persistent regimes, heavy tails, changing correlations,
separate FX paths, deposit default, variable inflation, withdrawal taxes and trading
costs are unmodelled. Results are conditional scenarios, not guarantees.

Signed links validate model version and current source evidence. A bounded four-run
process-local cache speeds repeated inspection; source changes require fresh review.
These checks apply to unsaved experiments. Saved analyses have independent
historical data and use no live portfolio or simulation cache.

### Retirement resilience

New Monte Carlo setups default to **Adaptive lifestyle**. It adjusts
Flexible spending to protect Core and includes both comparison strategies.
**Core only** tests zero Flexible regardless of the entered allowance.
**Full fixed lifestyle** attempts Core and the entire inflation-adjusted
Flexible budget every year. **Adaptive lifestyle + final-age goal** adds
the final capital target to the adaptive spending rule. Both adaptive
options take longer because they run all three strategies for each mix.

Adaptive results lead with adaptive Core coverage. Capital and Risk open
on the adaptive strategy unless a link selects a specific strategy.
The fixed baseline remains available for comparison. Core-only runs use
the existing fixed calculation with zero Flexible. Historical fixed runs
with zero Flexible are also shown as Core only. Saved results and signed
links retain their original calculations. Each strategy uses the same
1,000 market sequences. The adopted plan stays unchanged.

At the beginning of each withdrawal year, the adaptive rule considers 100%, 75%,
50%, 25% and zero of that year's original inflation-adjusted Flexible budget.
It tests holding each level for the remaining retirement, using the portfolio
at that boundary, access and maturity dates, outstanding obligations, scheduled
income and entered nominal role growth rates. Each mix uses its own weights.
Adaptive lifestyle allows a zero ending balance. The goal option requires the
entered final-age capital goal in the forecast. Both report actual simulated
goal attainment independently of any spending gaps.

For fully accessible capital the required opening balance is the year's Core
and candidate Flexible spending less income, plus the next nonnegative capital
requirement discounted by one year of rebalanced growth. The terminal requirement
is the selected reserve. While assets are locked the forecast rolls them forward
at entered role returns and rebalances only accessible capital until unlock.
Future simulated returns never enter the decision. Realized payments then use
the shared annual engine and that path's market returns.

Start at 100%. Cut immediately to the highest supported level, falling back to
zero if Core itself is underfunded or the reserve is unreachable. Restore one
25-point step after two consecutive reviews support at least the next level.
A cut, a restoration or a review without room to increase resets that count.
The policy can still leave Core short. Zero Flexible makes all strategies coincide.

Core coverage means every Core payment succeeded. A voluntary cut misses the
original lifestyle even if the reduced budget was paid. Average annual Flexible
is the mean share actually paid across all retirement years and paths times the
original real target. Recovery measures a return to the full budget at least
once after a cut. Its denominator and the median longest consecutive cut duration
use only paths with cuts. The age table counts policy levels, including years
with involuntary shortfalls. The report replays the selected path's decisions,
payments, gaps and balances. The original capital charts describe fixed spending.

The signed run and cache include priority and rule version `quarters-v1`.
Existing v3 links without a priority use fixed spending. Changes to source evidence
can require a new review for an older unsaved link.

### Saved analyses

Follow **Retirement → Monte Carlo analysis** after reviewing a lifestyle. The
experiment opens separately. A run stays temporary until **Save snapshot**.
**Retirement → Saved analyses** works without a fresh projection. Each portfolio
has ten numbered slots, including multiple experiments on the same portfolio date.
The first empty slot is the default. Replacement requires explicit confirmation
against the displayed record. A newer save in that slot invalidates an older form.
Only names and notes are editable. Clearing a slot requires confirmation. Replacement
and deletion remove the previous snapshot from the active library. Keep backups
for recovery. No analysis changes the adopted plan, holdings or transaction history.

Saving prepares the comparison and encodes its histories before reserving
the database for writing. A missing cached result can still take time to
recalculate. The app then rechecks the signed projection, source evidence,
slot and available space under the same write reservation. A change to the
reviewed inputs or a conflicting replacement leaves the existing slot intact.
The model, seed, path count and archive format are unchanged.

Each snapshot stores the dated source evidence, access rules, income, reviewed
and tested spending, alternative allocation, model assumptions, versions, seed,
summaries and exact compressed annual histories for each simulated path.
Historical views read these records without rerunning the engine. A saved path
includes returns, ending capital, Core paid and missed, Flexible budget and paid
amounts and adaptive decisions. The live printable report also reconstructs
source-by-source trades and balances for one path. This more detailed transaction
breakdown is not stored for every path. Print it before leaving the live run if
needed. Source mapping and initial valuations remain available under Assumptions.

- Overview pairs the two mixes and reports Core coverage and the change in annual
  Flexible paid. The detailed strategy table separates lifestyle and goal success.
- Lifestyle totals use the actual retirement payments deflated at the opening of
  each year, averaged over all paths. Full and suspended years describe policy
  decisions. First cut uses only affected paths. Time to recovery is measured from
  first cut to first full budget among paths that returned to full. A later cut
  counts once per recovered path. Zero Flexible has no cut statistics.
- Capital includes all paths, with the 10th, 25th, 50th, 75th and 90th percentiles
  at each year-end, in nominal or base-date USD. The histogram groups ending
  balances into equal-width ranges, with one bin for a constant outcome.
- Risk counts the first Core shortfall once and accumulates those counts by age.
  Positive assets immediately after a first gap indicate capital still locked
  at withdrawal. Median shortfall years and total unpaid Core in base-date USD
  include only affected paths. The severity distribution uses that same subset.
- Explore paths compares actual strategies on one market sequence. Examples
  use the first qualifying path in simulation order. Assumptions preserves the
  dated inputs. All chart figures are available as tables without JavaScript.
- Compare slots shows recorded values side by side, including growth assumptions,
  mixes and strategy outcomes. A model or draw change is flagged. Amounts retain
  their own portfolio date’s purchasing power. Changes cannot be attributed to
  investment performance alone.

The upgrade from `e8f2a6b0c4d7` creates an empty table without converting amounts.
Backups before format 12 restore with empty slots. Restoring a backup replaces
the library alongside the other records. The JSON import limit is 256 MiB.
New saves reserve space for the rest of the backup by limiting combined snapshot
payloads and encoded paths to 192 MiB per database. Very long runs may reach
that limit before all ten slots are occupied. An unsuccessful replacement leaves
the original intact.

## Local boundary

Waitress listens on IPv4 loopback. Host validation runs before database
discovery or access. Writes require CSRF protection. LookThrough is a local
single-user app without telemetry or multi-user authentication. The manual FX
download sends no portfolio information. macOS or another sync provider can
upload backup ZIPs if you select a synced folder.

See [browser setup](DEVELOPMENT.md#run-the-browser-version-from-source) for
the optional source launcher and its separate data directory.

## Mac app

The database chooser and Mac window title show the release and build from
`app/version.py`. The Mac bundle uses the numeric portion of the release
for its short version and the build number for its build identifier. Both
source and packaged Mac launches use that same build number for automatic
backups. A changed marker, including an older source-launch marker, triggers
the existing pre-update copy on opening. Reopening the same build preserves
that copy. Build numbers are independent of schema, backup and calculation versions.

The Mac app runs the same chooser and portfolio services in a private
WKWebView session. Waitress binds to a macOS-assigned port on 127.0.0.1.
A direct health check precedes the chooser. The initial native request sets
a random per-launch HTTP-only cookie in the ephemeral WebKit store. The
app requires it for portfolio access. The health check stays public on
loopback. Navigation and report windows stay on that exact origin.
Host validation, dataset links and CSRF checks remain in force.
Closing the main window or quitting stops the listener. Startup failures
offer retry or quit. One process holds a lock on the data directory.

The app stores its working databases in `~/Library/Application Support/LookThrough/`.
The chooser, per-file Flask apps, restore staging, upgrade copies and
temporary migrations use this tree. No preview or browser files are
discovered automatically. The native import command copies a selected
closed SQLite file or restores a verified LookThrough backup ZIP. It checks source identity and
content before and after copying, rejects pending SQLite journals and
validates the staged database through the chooser. It compares SHA-256
digests of the source, working copy and independent recovery copy.
It publishes the recovery file in import-backups before linking the new
working file without overwriting any existing name. Interrupted imports
may leave temporary files or an extra recovery copy. Older supported
versions still require explicit upgrade. See the README for rollback.

### Automatic Mac backups

On first opening a database and after POST requests, the Mac app checks
for changes. Settings also checks for pending work. A changed SQLite
snapshot replaces latest.zip. At the next changed local calendar day,
Latest becomes Previous. The outgoing Previous seeds Weekly and replaces
it when the two snapshot dates are at least seven days apart. Idle days
create no files. The first build records a marker. A subsequent build
change also preserves the opening snapshot in before.zip. The limit is
four ZIPs per database filename, excluding temporary workspace, manual
exports and separate import and schema upgrade recovery files.

The optional folder starts disabled. Choosing a folder creates a unique
subfolder for the latest copy of each database opened in this session
and on future opens. A failed copy warns the user and leaves committed
edits intact. Recovery verifies the ZIP contents and follows the existing
SQLite import process, including its independent recovery copy.

### Mac navigation and backup checks

Title-bar arrows follow the main window's WebKit history. WebKit requests
to resubmit form data are cancelled. Opening Settings rechecks the latest
local archive and compares the extra ZIP even when no edits have occurred.
A missing or different additional ZIP is replaced from the verified local
copy. Reconnect a missing folder and reopen Settings to retry. The displayed
verification time covers the file in the selected folder. Cloud upload
completion remains a separate Finder status.

### Repairing local backups

If the Latest ZIP fails archive, metadata or checksum validation, LookThrough
creates and validates a fresh SQLite snapshot from the current database.
It preserves the damaged file under `automatic-backups/<database>/damaged/`
before atomically replacing Latest. The additional copy is updated only
after local success. If preservation or snapshot creation fails, Settings
shows a warning and retries on the next check. File permissions and device
errors do not count as archive corruption.

A damaged historical ZIP is set aside when detected. A later rotation or
build change may refill the slot. The app never labels a current snapshot
as a recovered historical version. Damaged files stay outside the four
active slots, count toward local backup storage and are never auto-deleted.

### Background Mac backups

One worker processes local snapshots, additional copies, folder changes and
Settings checks in order. The opening check still completes before the first
edit is allowed. Each POST queues a fresh check of the database and WAL.
Edits already covered by an earlier job can share a snapshot. An edit made
during compression queues another check. A saved edit can therefore be newer
than Latest until the queue catches up.

Settings loads the backup panel separately. With JavaScript disabled, Check
backups loads the verified status on the server. Changing the additional
folder shows progress in the title bar. A normal quit stops the local server,
waits for active requests and queued work, then releases the data folder lock.
A slow drive can delay quit. Offline or failed copies can be retried in
Settings. Quit does not wait for a cloud provider to upload files.
