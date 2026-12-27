# LookThrough

A local, single-user portfolio monitor and retirement planner. Enter portfolio
facts manually, inspect consolidated values and allocation, and explore retirement
under explicit assumptions. The application runs on your computer; it is not a
broker connection or a hosted service.

The database chooser shows the [current release and build](app/version.py).
See the [beta release notes](RELEASE-NOTES.md) for verification and limitations.

## Start on Mac

Open **LookThrough.app** in your Applications folder. The Apple silicon beta
includes Python and opens its own window. You can start it without Terminal.
For a local build from source, follow the [Mac build guide](DEVELOPMENT.md#mac-beta).

- **First portfolio** — choose **Create a new database** and complete setup.
- **Existing portfolio** — choose **File → Import Database…** (⌘I). Select a
  SQLite file after closing the app that uses it, or select a LookThrough backup
  ZIP. Give the copy a unique name. The original stays in place and a separate
  recovery copy goes into `import-backups/`. Open the imported portfolio and
  compare the date, currency, holdings, cash and saved analyses. Edit one copy.
- **Returning or updating** — quit before replacing the app. Keep the previous
  app until you verify the update. Choose your existing database on launch.
  You only need to import once.

**File → Show Data Folder** opens `~/Library/Application Support/LookThrough/`.
Each database holds one portfolio. The working files stay local even when you
choose an [additional backup location](#automatic-mac-backups). Use ⌘O to
change databases, ⌘P to print, ⌘W to close a report and ⌘Q to quit. The
title-bar arrows navigate backward and forward.

## What it does

- Records accounts, investments, trades, dividends, cash confirmations, dated prices
  and statement values; preserves reversals and correction evidence.
- Consolidates values across currencies, with visible missing/stale source data,
  account ownership shares and withdrawal-access restrictions.
- Compares allocation with entered targets and assesses Now/Bridge reserves against
  three and seven years of Core spending in the selected date's purchasing power.
- Solves deterministic retirement affordability: steady real Flexible spending
  alongside Core spending, savings, income and a final-age capital goal.
- Separates calculated spending capacity from a chosen Flexible lifestyle; review
  and explicitly adopt a target without automatically following the maximum.
- Compares current and alternative allocations across 1,000 repeatable USD Monte
  Carlo paths, with streamed progress, printable reports and table equivalents.
- Starts new Monte Carlo runs with Adaptive lifestyle. Choose Core only for
  zero discretionary spending or Full fixed lifestyle for the full budget. Choose
  whether Flexible cuts should also protect the final-age goal. See how often
  Core stays covered, how much Flexible is paid and how long cuts last.
- Explores retirement spending, capital ranges, Core shortfall timing and individual
  market paths on a dedicated analysis page. Save up to ten named results per
  portfolio and compare two slots without rerunning a simulation.
- Offers named local databases, explicit backup-before-upgrade and JSON backup/restore.

Portfolio values and classifications are manual. Settings can explicitly download
Banca d'Italia public FX reference rates, review them and save them locally. No
portfolio details are sent with that request. Ordinary use works offline; manual FX
entry remains available. If another save is in progress, wait for it to
finish, check the proposed FX rates and retry on the review page. If the
saved rates changed, start a fresh review from Settings.

When adding a holding, LookThrough saves the position and its opening
quantity or statement value together. If another save is in progress, your
entries stay on the form. Review them and retry once the other save finishes.

## Weekly portfolio review

Open **Overview** and choose a date and reporting currency for this view.
Select the position and cash counts under the total to see the gross breakdown.
It opens automatically for incomplete or stale values, share exclusions,
restricted funds and term liquidity. **Attention** appears only when there
are items to review. Expand it for individual fixes.

Review **Asset allocation** and **Value by currency**. Expand **Calculation
notes** for the percentage bases, target gaps and currency treatment.
Currency groups use the valuation currency of each source. A global fund
can hold investments exposed to several different currencies.

Use **Retirement → Funding & buckets** for ten-year reserves and FIRE
buckets. **Accounts → Value by institution** shows each institution's share
of known included value. Links at the bottom of Overview carry the selected
date and reporting currency into both views.

### Try an allocation change

Choose **Overview → Asset allocation → Simulate rebalancing**. For example,
select an investment as the source, enter 15,000 for another investment and
5,000 for an existing cash balance. Preview shows the effect of moving 20,000.
Choose **Fresh money** to model a contribution instead. For a locked deposit,
use the maturity link to review the portfolio at that date. Amounts represent
your included share in the selected reporting currency.

The preview compares allocation, target gaps, currency, institutions,
buckets and ten-year reserves. It does not record transactions or model
fees, taxes or trade execution. Reset clears the scenario.

## Automatic Mac backups

Open **Settings & backup** for dates, sizes, total local storage and any
warnings. No account or iCloud setup is needed. The app keeps up to four
compressed ZIPs per database. Same-day edits refresh Latest. Older copies
cover the previous day with changes, a weekly point and the state before
a later app build first opens the file. Separate import and schema upgrade
recovery files remain available and count toward the displayed local total.

After an edit the app saves the database first and updates the ZIP in the
background. Settings shows “Checking backups…” while you continue working.
With JavaScript disabled, use **Check backups**. Wait for verification before
unplugging a drive. Quit normally and let the app finish pending copies.
Force Quit can interrupt them. Opening a database can still take a moment
while the app protects the pre-update copy.

Opening Settings verifies the additional copy again. Use **File → Show Additional Backup in Finder**
to check cloud upload status or locate a recovery ZIP.

If Latest is damaged, open **Settings & backup** to retry from the current
database. LookThrough verifies a fresh copy and keeps damaged ZIPs under
`automatic-backups/<database filename>/damaged/`. Settings shows their
count and size separately. These files occupy extra space until you remove
them. Check a working recovery copy before doing so. Rebuilding Latest
cannot restore an earlier point in time.

For protection if the Mac fails, choose **File → Choose Additional Backup
Folder…** on a separate drive. This optional location gets one current ZIP
per opened database. Files contain private data in unencrypted form.
Choosing a synced folder may upload them. Reconnect an unavailable drive
and reopen Settings to retry. Disabling or changing locations leaves
earlier copies in place.

To recover, choose **File → Show Data Folder**, then look under
`automatic-backups/<database filename>/`. Use **File → Import Database…**
to open a ZIP under a new name. Check the restored portfolio before switching.

### Restore or roll back

For a JSON export, select the destination database and use **Settings & backup**.
Restore replaces its contents after validation, review and confirmation. Create
an empty database first if you want to keep the current portfolio intact.

For a SQLite recovery file from `import-backups/` or `upgrade-backups/`, use
**File → Import Database…** under a fresh name. Verify the recovered portfolio
before switching. Later edits stay in the original database. Preserve the
latest working file and JSON export first. Never downgrade a database in place.

## Database compatibility

The chooser lists local `.sqlite3`, `.sqlite` and `.db` files. It skips links
and subfolders. If a file needs an upgrade, review the changes before confirming.
LookThrough keeps a recovery copy and checks a staged database before replacing
the original. Newer, unrelated or corrupt files stay untouched.

Current schema: `f2b47d39ac61`. JSON backup format: **12**. Restore accepts **1–12**.
Upgrading from `e8f2a6b0c4d7` adds empty Monte Carlo slots without changing existing
financial records. Complete the chooser’s upgrade review to use an older database.
Saved analyses include compressed annual histories, so backups can grow substantially.
See [saved analyses](CURRENT-BEHAVIOR.md#saved-analyses) for limits and recovery.

## Precision and planning limits

Money uses currency minor units; units, prices and entered FX use up to six decimal
places. Excess precision is rejected, calculated settlements round half up, and
intermediate financial calculations retain Decimal precision. Legacy upgrades keep
recovery copies and before/after conversion records.

Saving a Monte Carlo analysis can require a fresh calculation. If the reviewed
inputs change before the save completes, review the projection again.

Deterministic planning currently uses spending buckets. Monte Carlo uses proportional
withdrawals and annual rebalancing, but still starts from the classified retirement
sources. Bucket-free planning is a future idea, not an existing mode. Monte Carlo
uses illustrative USD risk assumptions, fixed inflation and unmodelled trading costs
and withdrawal taxes. These are conditional calculations, not recommendations or
performance measurements. See [current behavior](CURRENT-BEHAVIOR.md).

## Development and feedback

See [Development](DEVELOPMENT.md) for source setup, Mac packaging, browser
fixtures and verification commands. Read [AGENTS.md](AGENTS.md) before editing.
[ROADMAP.md](ROADMAP.md) contains unsequenced
possibilities. When reporting a problem, use synthetic examples and remove personal
values, account identifiers, database paths and screenshots of private records.

## Publication and licensing

LookThrough is licensed under the [BSD 3-Clause License](LICENSE), using the project
attribution "LookThrough contributors". Bundled libraries retain their separate
notices in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
