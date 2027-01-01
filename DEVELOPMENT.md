# Development

## Current architecture

Python, Flask, server-rendered Jinja and SQLite. SQLAlchemy 2.x manages source
records; Alembic/Flask-Migrate manages schema upgrades. Waitress serves the app on
IPv4 loopback. The Mac app uses a system-assigned port and a private WKWebView
session. The optional browser launcher uses port 5001. Progressive JavaScript
improves interactions. Chart.js is bundled
locally. There is no separate frontend build or required network call during use.

The stack is the starting point, not a permanent veto on future design. Propose a
change when it solves an agreed problem; account for local deployment, data
compatibility, accessibility and maintenance cost. Do not add infrastructure merely
because it might be useful later.

- `app/__init__.py`: factories for the chooser or an explicitly configured dataset.
- `app/databases.py`: intentional selection, signed dataset links, per-file apps
  and idle eviction. Each app/engine stays bound to its file.
- `app/models/`: authoritative schemas and exact scaled-integer types.
- `app/services/`: valuation, posting, cash, classification, FX, backup and planning.
  Routes pass explicit portfolio/date inputs and handle forms/navigation.
- `app/templates/` and `app/static/`: presentation of service results; no alternate
  financial calculation path in JavaScript.
- `migrations/`: the complete revision chain. Preserve revision identifiers and
  compatibility code so existing databases can upgrade safely.
- `tests/`: numerical/route/UI regression tests and synthetic browser fixtures.

Persisted compatibility identifiers (including `core-flexible-0049`, Monte Carlo
model/draw versions and Alembic revisions) are data-format keys. Do not rename them
as documentation cleanup; changing them requires a compatibility plan.

Keep related source writes atomic. Reversals preserve posted history. Database
upgrade and restore validate staged copies before publication. Do not open the
user's database as part of test setup or a routine schema check.

## Run the browser version from source

The [Mac app](#mac-app) bundles its runtime. For browser development or
comparison, use Python 3.12+ (verified here with 3.14.11 on macOS).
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

The browser chooser reads the project’s `instance/` directory. Each tab keeps
its selection until the server restarts. To move to the Mac app, export JSON
for safekeeping, stop the server with Control-C, then import the closed SQLite
file from `instance/` using **File → Import Database…** in the app. Keep the
original as a fallback. The two locations are independent.

## Install and verify

Use either the browser environment above or the [Mac environment](#mac-app).
Stop the browser server before the packaged comparison.

```sh
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
```

Pytest discovers the ordinary suite. Additional retained compatibility experiments:

```sh
.venv/bin/python -m pytest -q tests/decimal_storage_analysis.py tests/foundations_review_probes.py
```

These are explicit probes, not another mandatory full suite for every small edit.
Choose checks that cover the changed behavior. Schema work also needs historical
migration/backup coverage; frontend work needs a real browser where behavior or
layout matters. Use disposable databases and exact Decimal expectations.

Prefer browser E2E checks for complex behavior. Keep an isolated test only when it
detects a material failure the browser checks cannot observe, such as an exact
calculation, atomic rollback or historical migration. Define its failure cases
before implementation. For each E2E run, retain a repeatable verification record:
the synthetic fixture and commands, assertion output, and any useful screenshots or
exports. Keep generated artifacts outside the repository and exclude private data.

## Browser fixtures

The existing scripts use Node.js with built-in fetch/WebSocket (Node 22+), and
Google Chrome at its standard macOS application path. They are local verification
helpers, not a claim of cross-platform browser automation. They create temporary
Chrome profiles and synthetic SQLite files, and save synthetic screenshots under
/tmp. Run the fixture and its browser check in separate terminals, then stop the
fixture with Control-C. Do not run checks sharing a debug port simultaneously.

To verify the optional `LookThrough.command` browser launcher, run

```sh
.venv/bin/python tests/launcher_e2e.py
```

This macOS check copies the application into disposable directories, starts real
Waitress servers on temporary loopback ports, and records browser-open requests
instead of opening a browser. It exercises startup exceeding ten seconds, curl
configuration/proxy interference, repeat launch, early failure, the 60-second
timeout and shutdown cleanup. It uses no personal databases. The printed temporary
directory retains fixture copies, launcher logs and `assertions.json`; `--case`
selects `delayed`, `curl-config`, `failure` or `timeout` for a focused rerun.

Examples:

```sh
.venv/bin/python tests/databases_demo.py
node tests/databases_browser.cjs
```

```sh
.venv/bin/python tests/retirement_demo.py --state funded --port 5190
node tests/monte_carlo_browser.cjs
```

The funded demo includes a USD 70,000 Projects reserve. The browser check
verifies 65.0% equity on Overview and 67.24% in the retirement portfolio,
then checks the saved allocation targets. See `/tmp/lt-mc-setup-narrow.png`
and `/tmp/lt-mc-assumptions.png`.
The Monte Carlo browser check selects legacy protection by keyboard, exercises
the full streamed run, checks the annual policy counts against the path count,
compares the results and report, then selects Core only with a nonzero allowance
and verifies zero Flexible without JavaScript. The Mac test checks the default,
choice order and read-only amount, then runs Adaptive lifestyle. Keep its output and the synthetic `/tmp/lt-mc-*.png` captures
for verification. `tests/test_retirement_resilience.py` exercises priority,
recovery timing, access restrictions, cash flows, zero targets and signed reports.

The same browser check exercises the analysis sections and saves two results in
a fresh demo, including comparison without JavaScript. Start with empty slots.
For a save after cache eviction, run
`.venv/bin/python -m pytest -v tests/test_monte_carlo_archive.py -k cold_save`.
The test commits from another SQLite connection during a real comparison.
An unrelated write must succeed alongside the save. Changed cash evidence or
a replaced slot must return HTTP 409 and preserve the current slot.

For full-size storage verification run:

```sh
.venv/bin/python tests/monte_carlo_storage.py
```

Retain its JSON lines for sizes, times and the path comparison. The script fills
ten slots in a disposable database, starts a fresh app, deletes a saved run and
restores the exported backup through the validation and confirmation routes.
It checks that path 1,000 renders identically after restart and restore.
`tests/test_monte_carlo_archive.py` covers historical reads with the live engine
disabled, stale saves, slot replacement, CSRF, failed writes and damaged backups.

Snapshot format 1 uses typed JSON for frozen evidence and summary data. Each
newline-delimited annual history is a base64-encoded zlib block containing role
returns and both mixes in strategy order. Each strategy year stores closing
balance, Core gap, Flexible paid, level, supported level, Core paid and Flexible
budget. Money and returns are Decimal strings. Preserve these field meanings
when adding formats. JSON restore verifies the SHA-256 digest, portfolio identity,
structure and path blocks. The digest checks corruption, not authenticity.

For the 43-year Monte Carlo calculation benchmark, compare the same synthetic
portfolio with two sources and with each source split ten ways:

```sh
.venv/bin/python tests/monte_carlo_benchmark.py
.venv/bin/python tests/monte_carlo_benchmark.py --source-copies 10
```

Compare the exact outcome counts for each allocation across the two runs.
Both use the same 1,000 paired market paths. The regression in
`tests/test_retirement_monte_carlo.py` also checks the individual Core and Flexible
payments on paths 3 and 4, where a rounding residual previously triggered a shortfall.

For each pair below run `.venv/bin/python tests/<fixture>` and then
`node tests/<check>` in separate terminals. Start a fresh fixture for each
check. Substitute the path printed at startup for each placeholder.

| Fixture | Check |
| --- | --- |
| `retirement_demo.py --state funded --port 5187` | `retirement_affordability_browser.cjs` |
| `retirement_demo.py --state funded --port 5187` | `retirement_scenarios_browser.cjs` |
| `decimal_storage_demo.py` | `decimal_storage_browser.cjs` |
| `backup_safety_demo.py` | `backup_safety_browser.cjs <BACKUP_REVIEW_DIRECTORY>` |
| `fx_demo.py` | `fx_browser.cjs` |
| `ledger_safety_demo.py` | `ledger_safety_browser.cjs <LEDGER_REVIEW_DATABASE>` |

The [Mac acceptance check](#mac-app) also exercises Waitress and compares
the bundle with a disposable browser launch using `run.sh`.

The Flexible-target workflow has a self-contained synthetic browser check:

```sh
node tests/retirement_targets_browser.cjs
```

It starts the disposable three-year `targets` fixture on port 5189 and temporary
headless Chrome on debug port 9345, then stops both. It verifies exact annual
review/save/reopen, independent capacity, linked errors and keyboard focus,
unsupported-target acknowledgement, above-capacity Monte Carlo without adoption,
zero Flexible, no-JavaScript operation, narrow layout and reduced-motion charts.
It also verifies live alternative-allocation totals, six-decimal residuals,
incomplete inputs, debouncing, out-of-order responses, connection recovery and
server-rendered totals after no-JavaScript validation. The preview endpoint uses
the shared percentage form and Decimal sum without portfolio access or simulation;
exact invalid-input and CSRF failure paths are retained in
`tests/test_monte_carlo_allocation_feedback.py`.
The printed `/tmp/lt-retirement-targets-*` directory contains assertion JSON,
fixture logs, synthetic screenshots and a printable annual-path PDF. Exact
failure-path, stale-review, Core-reserve and backup/frozen-comparison checks are
in `tests/test_retirement_targets.py`.

## Presentation and changed behavior

Each page should explain the question, result and effect of changing an input.
Distinguish recorded facts, model assumptions and optional rules. Show dates,
coverage and missing values. Keep technical explanations in disclosures and state
money basis (nominal or purchasing power) explicitly. Larger values are not
inherently better; show gaps against the entered objective.

Preserve labels, keyboard operation, visible focus, linked errors, first-error
focus and no-JavaScript recovery. Charts need matching tables. Check narrow screens
and reduced motion when presentation changes. Render tests alone do not establish
usability. Prefer the existing reusable components when they fit the task.

When changing a current rule, explain its before/after behavior and migration needs,
update CURRENT-BEHAVIOR.md and test the new outcome. The current tests document
behavior; they are not a reason to reject an explicitly accepted product change.
Numerical/data-integrity protections must remain meaningful through that change.

## Local release procedure

Edit `app/version.py` only for the application identity. Set `RELEASE` for
a new release using DateVer (`YYYY.MM.DD`, with `-rc.1`, `-rc.2`, etc. for
release candidates). Increment `BUILD` for each new Mac build. Rebuilding an
unchanged build keeps its number. The app displays the full release.
PyInstaller uses the numeric date for `CFBundleShortVersionString` and the
decimal build number for `CFBundleVersion`. Two updates on the same day
can each trigger a pre-update backup. Leave schema, archive, model and
draw identifiers independent.

Use a clean checkout without private files. Review all files to be committed,
license notices and generic fixture data; run relevant verification and record
actual limitations in RELEASE-NOTES.md. Commit and tag an accepted release without
rewriting an existing tag. Public upload and any external network behavior require
explicit authorization. Never package .git history, .venv, instance/, backups or
exports into a source-only distribution by copying the entire working folder.

## Mac app

Local build for Apple silicon. Build from the worktree root on macOS
with Python 3.14 and the standard Mac developer tools. Use a fresh environment
for the release. Only build dependencies need a network connection.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r desktop/requirements.txt
.venv/bin/python -m pip check
desktop/build.sh
.venv/bin/python tests/web_preview_e2e.py
```

The build replaces only the generated Mac outputs in build/ and dist/.
PyInstaller bundles Python, the server and PyObjC. AppKit and WebKit come
from macOS. The spec explicitly includes templates, static files, Alembic
scripts and logging.config. The ad hoc signature is for local testing.
No distribution signing, notarization or clean-machine certification.

To run from source, use `.venv/bin/python -m desktop.main`. Source and
bundle use the same permanent folder. Add `--verify` for a fresh, disposable
run with native keyboard events and WKWebView screenshots. The full E2E
command above checks the generated assertions and process exit. It needs an
interactive Mac session, Chrome, Node 22+ and free loopback port 5001.
It starts run.sh in a temporary copy with independently generated samples.
It launches the bundle through Launch Services and compares both
Overview allocation charts and tables and both Holdings tables with headless Chrome.
Native checks verify Overview with and without alerts, keyboard access to
corrective actions and links to Funding & buckets, Planner and Accounts.
Inspect the numbered screenshots for current and incomplete portfolios,
including account details, holdings and instruments. Compare classification.png
with classification-narrow.png. At 440 points with page JavaScript disabled,
the test checks table access without a chart placeholder and submits a blank
classification date by keyboard. The error must link to the date field and
focus must return there. See `plain_classification_recovery` in checks.json.

For the weekly update and planner layout checks, review `values.png`,
`activity.png`, `settings.png`, `planner.png`, `mc-setup.png` and
`save-analysis.png` in the same evidence folder. The packaged run checks
the applied date, invalid activity filters, planner result position and
chart height, then opens the assumptions editor by keyboard.

For reserve checks, run `.venv/bin/python tests/funding_demo.py --state surplus --port 5191`
and `node tests/funding_browser.cjs 5191 surplus` in separate terminals.
Repeat with growth, partial or timing in both commands. The browser script
checks the Overview breakdown, keyboard access to Calculation notes,
reduced motion, chart/table agreement, 390px width and reporting currency
error recovery without JavaScript on both Overview and Funding & buckets. It writes
`/tmp/lt-funding-<state>-desktop.png` and the corresponding narrow capture.

The lifecycle checks launch additional bundle copies under a temporary HOME,
stop only those test processes, and measure time to HTTP health. The
replacement check uses two copies of the same build by default. To check
an upgrade, pass a trusted earlier LookThrough.app as the first argument
to tests/web_preview_e2e.py. It must use the same Mac data directory and
respect HOME. The test copies both bundles outside the checkout.

The build uses Swift and AppKit to render the icon. The native import
test supplies the file and confirmation responses, checks cancellation,
invalid files, pending journals and duplicate names, then verifies recovery
under a new name. Check interactive panels separately.

The test prints temporary artifact directories for the logs, JSON checks,
screenshots, CSV, backup, report PDF and synthetic files. It supplies file
URLs in place of interacting with the native panels and prints to PDF.
With page JavaScript disabled, the test checks native selects, follows the
Guide link by keyboard at narrow width and requests a backup check. See
`plain_mac_help` in checks.json. The reduced-motion check
uses Chrome emulation. For the Monte Carlo comparison use the reference
fixture's USD 100 goal and USD 33,037.16 annual Flexible input. The sample
splits the same capital across more sources and different spending buckets,
so its own deterministic maximum differs. The fixed strategy should still
match the benchmark under the same explicit spending and allocation inputs.

Mac backup verification runs inside the same packaged acceptance test.
Review the rotation dates in checks.json and the backups screenshot.
The test uses a simulated build change, dated price edits, an unavailable
destination followed by reconnection, ZIP recovery under a new name and
a truncated archive. The check compares the built plist, native title,
browser and Mac chooser labels, and the per-database build marker. It
simulates an earlier marker on disk, then checks that reopening the same
build after edits preserves the pre-update archive. Inspect `display_version`,
`backup_build` and `same_build_preserved` in checks.json and version-narrow.png.
Snapshot creation uses SQLite online backup,
validation and SHA-256 verification before atomic replacement. Allow
temporary space for an uncompressed database and staged archives.

In Mac acceptance, navigation_arrows covers Back and Forward in the main
window. unchanged_database_recovery exercises a removed and damaged extra
ZIP and an unavailable folder without edits. Inspect verified-copy.png.

The packaged simulation check moves USD 20,000 from global shares to bonds,
adds USD 25,000 of fresh money, and separately invests existing cash into a
hypothetical asset. Inspect switch.png and fresh-cash.png. Chart data must
agree with the allocation table. The second portfolio tests missing prices.
The browser comparison also tests validation and a fresh contribution with
JavaScript disabled at 390 px (rebalance-no-js.png). Run
`.venv/bin/python -m pytest -q tests/test_rebalance_ui.py` for the HTTP
scenarios, including mixed roles, deposit maturity, changed dates and limits.

The Mac acceptance test deliberately damages disposable archives. It blocks
the damaged folder, verifies the original bytes and mirror survive, then
retries through Settings. It corrupts Previous during rotation and changes
Latest's checksum before a real price update. Check
`repair_after_failed_preservation`, `local_backup_repair`, `rotation`
and `zip_recovery` in checks.json, plus backup-repair.png. The recovered
archive is imported under a new name and its database digest checked.

The Mac acceptance test pauses a real snapshot during folder selection and
checks that the native window and Settings respond. See background-check.png
and the background_configuration and plain_backup_check entries in checks.json.
A second pause holds an existing snapshot while another dated price is
committed. Command-Q starts with that edit outstanding. After process exit,
tests/web_preview_e2e.py verifies the ZIP and compares its SHA-256 with an
independent SQLite backup of the disposable database. The digest in
quit-check.json must differ from pending_at_quit in checks.json.

For FX write contention run
`.venv/bin/python -m pytest -v tests/test_fx_reference.py -k fx_save`.
A second SQLite writer blocks manual and synthetic downloaded reviews. Verify
that the review survives, retry adds exactly one edition, and no prior edition
changes. The other cases change the spending currency immediately before the
reservation and exercise a save inside an existing transaction. For keyboard
and narrow screens run `.venv/bin/python tests/fx_demo.py` and then
`node tests/fx_browser.cjs`. The demo uses local synthetic rates.

Opening-position checks use disposable portfolios. Run
`.venv/bin/python -m pytest -v tests/test_current_position_routes.py -k opening`
to force failures on the final posting or observation, then retry. The suite
also changes the account, instrument, currency or registration just before
the write reservation. For browser verification, start
`.venv/bin/python tests/ledger_safety_demo.py` and run
`node tests/ledger_safety_browser.cjs <printed-database-path>` in a second
terminal. Inspect `/tmp/lt-opening-busy-nojs.png` for the narrow keyboard
flow while another SQLite connection holds the writer.

### Mac startup, edit and backup benchmark

Build the current Mac app first. From the worktree root run the following
on an otherwise idle Mac. The script accepts no database path. It generates
all data locally and removes the temporary databases and ZIPs on exit.

```sh
report=$(mktemp /tmp/lt-mac-benchmark.XXXXXX)
.venv/bin/python -u tests/mac_backup_benchmark.py > "$report"
cat "$report"
```

Expect four JSON lines with `verified` true. They cover the four-holding
sample, one and ten saved copies of the same 43-year Monte Carlo comparison,
and a separate 204-holding sample with 100,004 prices. Timings use
milliseconds and sizes use bytes. Compare runs on the same machine.

- `launch_to_health_ms` measures the packaged executable until its local
  server responds under a temporary HOME. The test stops this process at
  the chooser. All subsequent timings exercise the matching checkout's
  desktop server with real HTTP requests, session cookies and CSRF checks.
- `first_overview_ms` and `reopen_overview_ms` run from choosing the portfolio
  through receipt of Overview HTML. They include the opening backup check.
  Chooser retrieval is timed separately. WebKit painting is outside the test.
- Each update saves one price. The first uses only local backups. The next
  three supply `same_day_median_ms` with an additional same-disk copy.
  The last two advance the simulated backup clock to rotate older copies.
  `post_ms` ends at the redirect. `through_page_ms` includes the follow-up
  HTML. The background worker overlaps the page request, so the timings
  should not be added together.
- `shutdown_ms` measures server and worker shutdown after three rapid saves
  without waiting between them. The test verifies all nine prices, all
  four ZIPs, preservation of the pre-update copy, mirror equality and a
  match between Latest and an independent SQLite snapshot after shutdown.
- `total_bytes` includes the live database, four local ZIPs and the extra
  ZIP. It excludes temporary files, manual exports, recovery copies and
  filesystem overhead. The mirror test does not measure cloud sync.
