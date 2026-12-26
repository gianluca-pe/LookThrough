# LookThrough

A local, single-user portfolio monitor and retirement planner. Enter portfolio
facts manually, inspect consolidated values and allocation, and explore retirement
under explicit assumptions. The application runs on your computer; it is not a
broker connection or a hosted service.

The database chooser shows the [current release and build](app/version.py).
See the [beta release notes](RELEASE-NOTES.md) for verification and limitations.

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

Open **Overview** to check the included value. Expand **Attention** for
individual fixes, then review **Asset allocation** and **Value by currency**.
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

## LookThrough for Mac · Beta

This local Apple silicon build packages the web interface and Python runtime.
Open **LookThrough.app** from Applications. The first launch starts empty.
The earlier Web Preview and the browser launcher keep separate folders.
For build and verification instructions see [Development](DEVELOPMENT.md#mac-beta).

### Move a portfolio

1. In the old installation export a full JSON backup from Settings and keep
   it separately. Stop the browser server with Control-C and quit any other
   app using the database.
2. In the Mac app choose **File → Import Database…** (⌘I). Select the stopped
   installation's SQLite file in its instance folder. Review the source path,
   give the working copy a unique name and confirm. Repeat for each file.
   The original stays in place. A recovery copy goes into import-backups.
3. Open the new file in the chooser. If an upgrade is required, review and
   confirm it separately. Compare the same date, currency, holdings, cash
   and saved analyses with your previous records. Edit only one installation.
4. Use **File → Show Data Folder** to find your databases. Keep a separate
   backup off this Mac. Copies in the same folder share the same disk risk.

Use ⌘O for the chooser, ⌘P for printing, ⌘W to close a report and ⌘Q to quit.
The main window title shows the same release and build as the chooser.
Quit before replacing the app. Keep the prior app until you verify the update.

### Automatic Mac backups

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

The title-bar arrows navigate backward and forward. Opening Settings verifies
the additional copy again. Use **File → Show Additional Backup in Finder**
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

### Roll back

To undo an import or upgrade, import a file from import-backups or
upgrade-backups under a fresh name. Verify it before switching. To go back
to the previous browser installation, quit the Mac app and resume with
the untouched source. A rollback returns to the earlier state. Later edits
do not follow automatically. Preserve the latest working file and JSON
backup first. Never downgrade a database in place.

## Install and run the browser version

Python 3.12+ is required. macOS with Python 3.14.8 is the verified environment for
this baseline; other platforms/Python versions have not been newly certified.
From this folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -c requirements-verified.txt
./run.sh
```

`requirements.txt` expresses supported dependency ranges. The constraints file
pins the versions used for this release, including test dependencies. Recreate the
virtual environment after moving the project; do not copy someone else's .venv.
If `./run.sh` reports a missing or broken virtual environment (for example after
a system Python upgrade), it prints the commands to set up or recreate it.
The launcher runs Waitress through `.venv/bin/python -m waitress`, avoiding an
obsolete interpreter path in a generated `waitress-serve` script.

Open **http://127.0.0.1:5001/**. Waitress listens only on IPv4 loopback; localhost
also works. Other Host values are rejected. Normal output is a startup line;
errors and warnings remain visible. Press Control-C to stop.

On macOS, double-click **LookThrough.command** to start the server and open the
chooser in your default browser. Keep its Terminal window open. You can make a
Finder alias to this launcher. The shell launchers need executable permission if
an archive or web download removes it (`chmod +x run.sh LookThrough.command`).
Only one installation should listen on port 5001: the Finder launcher reuses an
already running server at that address. Stop another installation before testing
or switching to this one.
The Finder launcher allows up to 60 seconds for startup and prints progress every
ten seconds. Its local health checks ignore curl configuration and proxy settings.
If startup fails, it preserves the server output and reports an exit status or the
last readiness-check error. Run `./run.sh` from the project folder to diagnose
startup without the Finder launcher's time limit.

## Local data and recovery

The first launch creates an empty instance/ folder; no personal database is supplied.
Create a new database in the chooser. Each file contains one portfolio. Selection
is intentional even when there is only one file, and each tab retains its dataset.
Restarting the server expires old selections and forms.

The chooser discovers .sqlite3, .sqlite and .db files directly inside instance/.
Linked files and subfolders are excluded. Opening a compatible database does not
migrate it; older recognized files offer a review and explicit upgrade. The upgrade
keeps a recovery copy, verifies a disposable staged database and then publishes it.
A failure preserves the original. Newer, unrelated or corrupt files remain untouched.

Current schema: `f2b47d39ac61`. JSON backup format: **12**. Restore accepts **1–12**.
Upgrading from `e8f2a6b0c4d7` adds empty Monte Carlo slots without changing existing
financial records. Complete the chooser’s upgrade review to use an older database.
Saved analyses include compressed annual histories, so backups can grow substantially.
See [saved analyses](CURRENT-BEHAVIOR.md#saved-analyses) for limits and recovery.
Settings restore validates a disposable database, previews the change and requires
confirmation before atomic replacement. Recovery copies and JSON exports serve
different purposes. Keep backups separate from the code; a Git tag is not a data backup.

For a transfer from an existing installation, stop its server and retain a verified
SQLite backup before copying a database into this folder. Choose one working copy
and one daily-use launcher. Do not share the same database between installations or
continue editing both copies. A later schema upgrade may prevent use by older code;
use the preserved recovery copy if returning to that version.

## Precision and planning limits

Money uses currency minor units; units, prices and entered FX use up to six decimal
places. Excess precision is rejected, calculated settlements round half up, and
intermediate financial calculations retain Decimal precision. Legacy upgrades keep
recovery copies and before/after conversion records.

Saving a Monte Carlo analysis can require a fresh calculation. You can keep
editing in another window while it runs. If the reviewed inputs change,
review the projection again before saving.

Deterministic planning currently uses spending buckets. Monte Carlo uses proportional
withdrawals and annual rebalancing, but still starts from the classified retirement
sources. Bucket-free planning is a future idea, not an existing mode. Monte Carlo
uses illustrative USD risk assumptions, fixed inflation and unmodelled trading costs
and withdrawal taxes. These are conditional calculations, not recommendations or
performance measurements. See [current behavior](CURRENT-BEHAVIOR.md).

## Development and feedback

Read [AGENTS.md](AGENTS.md) and [DEVELOPMENT.md](DEVELOPMENT.md). Run:

```sh
.venv/bin/python -m pytest -q
```

Tests and demo fixtures use disposable data. Browser checks and reproducibility
instructions are in DEVELOPMENT.md. [ROADMAP.md](ROADMAP.md) contains unsequenced
possibilities. When reporting a problem, use synthetic examples and remove personal
values, account identifiers, database paths and screenshots of private records.

## Publication and licensing

LookThrough is licensed under the [BSD 3-Clause License](LICENSE), using the project
attribution "LookThrough contributors". Bundled libraries retain their separate
notices in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
