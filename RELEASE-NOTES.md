# LookThrough 2027.01.01-rc.1

## Mac release candidate · Build 17 · 1 January 2027

Overview now explains that classified holdings in Projects count toward
asset allocation. Monte Carlo shows the retirement portfolio value and
the amount excluded for Projects above the allocation table. Assumptions
identifies the current and alternative retirement mixes as annual rebalancing
targets. The calculations, saved analyses and database format are unchanged.

This is the first DateVer release candidate. The separate Mac build number
continues from Build 16 to preserve automatic pre-update backups.

With disposable data, 898 regression tests and 17 compatibility probes
passed. Browser checks covered the Projects exclusion, 1,000 paired paths,
saved targets, keyboard navigation, narrow layouts and recovery without
JavaScript. The Apple silicon app passed the Build 16 replacement test,
browser comparison, backup, recovery, printing and signature checks.
Native file panels used test responses. The local build is ad hoc signed.
Distribution signing, notarization and clean-machine installation remain unverified.

## Previous Mac beta · 1.0.0-beta.2

See [the build number](app/version.py) and [Mac setup and recovery](README.md#start-on-mac).
Changes since the September source release include the self-contained Mac app,
verified SQLite and ZIP imports, rotating automatic backups and an optional
additional backup folder. Overview now includes a rebalancing preview. Retirement
includes Funding & buckets and saved Monte Carlo analyses. New simulations
default to Adaptive lifestyle.

The current schema is `f2b47d39ac61`. JSON exports use format 12 and restore
accepts formats 1–12. The chooser reviews older databases before upgrade.
The Mac build is ad hoc signed for local use. Distribution signing,
notarization and clean-machine installation remain unverified.

### Build 16 · Retirement and weekly updates

Retirement shows calculated capacity and the chosen lifestyle ahead of
editable assumptions. Monte Carlo groups the experiment inputs and saved
results more compactly. Update values shows the date each section will save.
Activity filters open when active or invalid. Settings, rebalancing and
other portfolio screens put secondary explanations in expandable notes.
Calculations, stored records and backup formats are unchanged.

### Build 15 · Holdings, Accounts and Instruments

Holdings puts Update values first for existing portfolios and keeps the
date selector available on empty historical views. Accounts preserves the
selected date when opening an account. Incomplete and stale balances are
flagged in the list and on the account page. The classification editor
shows the effective date and groups definitions in the Role & bucket guide.
Calculations and stored data are unchanged.

### Build 14 · Overview

The date and reporting currency sit beside the page title on wide screens.
The total expands into a gross breakdown, Attention appears only for
actionable items, and Calculation notes collect the methodology. Overview
uses the system font with tabular figures and lighter section dividers.
Portfolio calculations, stored data and backup formats are unchanged.

### Build 13 verification · 27 December 2026

Mac help now points to the native File menu and local data folder. Browser
setup lives in [Development](DEVELOPMENT.md#run-the-browser-version-from-source).
The affordability browser check now focuses the rendered save control and
verifies keyboard focus before submission.

On macOS with disposable data, 898 regression tests, 17 compatibility probes,
13 browser scenarios and four launcher cases passed. The packaged app passed
the Build 12 replacement check, browser comparisons, printing and recovery
checks. All four backup benchmark cases verified. The two Monte Carlo benchmarks
returned identical outcome counts and all ten saved slots survived the restore
check. Native file panels used test responses. FX tests used synthetic rates.

## Historical source release · 19 September 2026

The following versions, launcher details and test counts describe the
September source release only.

### Included

Manual portfolio records; dated values and FX; cash confirmations and auditable
activity/reversals; consolidated holdings/allocation; bucket reserve assessment;
deterministic Core/Flexible affordability; 1,000-path Monte Carlo comparisons;
named local databases; explicit upgrades and validated backup/restore.

The baseline includes exact financial storage, concurrent-write and backup-snapshot
safeguards, local Host validation, a quiet Waitress launcher and valid editable
Monte Carlo allocation defaults. Schema head is `e8f2a6b0c4d7`; backup format is 11.

### Source distribution

The source distribution includes application code, the complete migration chain,
current documentation and synthetic test fixtures. Private databases, backups,
exports and virtual environments are excluded.

LookThrough uses the BSD 3-Clause license with attribution to "LookThrough
contributors". Bundled dependency licenses remain separate. Release archives must
include LICENSE and THIRD-PARTY-NOTICES.md.

### Documentation maintenance

Comments and docstrings describe current behavior without external design-document
citations or development anecdotes. Setup prerequisites, quantity-entry fallback,
chart loading and display precision are documented against the implementation.
Application logic, rendered UI content, migration identifiers and stored formats
are unchanged.

Verification on 19 September 2026: **1,005 tests passed in 77.14 seconds**, plus
**17 precision/compatibility probes**. Python syntax-tree and comment-stripped
template/CSS/JavaScript comparisons confirmed no executable or presentation changes.
JavaScript syntax, local documentation links and diff whitespace checks passed.
Browser interaction checks were not repeated for these documentation-only edits.

### Launcher correction

The launcher starts Waitress with `.venv/bin/python -m waitress`. This avoids a
startup failure when the generated `waitress-serve` script retains an obsolete
interpreter path after a project-folder move. Binding remains 127.0.0.1:5001;
portfolio data and schema are unchanged.

Verification: **72 launcher, application-factory and local-Host tests passed**.
The new regression reproduced the failure before the correction. A disposable
application copy also passed actual launcher startup from another working directory
with spaces in its path, health/chooser/static requests, Host rejection and clean
interrupt shutdown. Dependency consistency and shell syntax checks passed.

### Verification

Verification on 19 September 2026 used an independent fresh virtual environment,
with exact dependency versions matching requirements-verified.txt and imports
resolved entirely within this repository. All data was disposable and synthetic.

- Ordinary regression: **1,005 passed in 80.87 seconds**.
- Explicit precision/compatibility probes: **17 passed**.
- Waitress chooser browser checks: creation, prior-schema upgrade, dataset switching,
  prefixed Overview/retirement/Monte Carlo entry, keyboard, linked-error focus,
  no-JavaScript recovery and 390px layout passed.
- Waitress Monte Carlo browser checks: streamed progress, a complete 1,000-path run,
  chart/table agreement, keyboard age/path selection, connection recovery,
  no-JavaScript comparison and reduced-motion/narrow-layout checks passed.
- Waitress backup browser checks: invalid upload, linked errors/focus, retry, preview,
  required confirmation, keyboard restore, no JavaScript and exact table round trip
  passed.
- Dependency consistency, shell syntax, documentation links and source-file review
  were checked. The full migration/backup chain is retained.

The actual run.sh launcher also passed in a disposable app copy: startup from
another working directory, loopback binding, health/chooser/static files, CSRF and
Host rejection, database creation/redirect, quiet request/migration logging, preserved
server warnings/application errors, no browser tracebacks and clean Control-C shutdown.

### Limits

- Verified runtime: macOS, Python 3.14.7 and requirements-verified.txt. Python 3.12+
  is declared; additional platforms/versions need separate verification.
- Current deterministic planning is bucket-based. Optional bucket-free planning
  and a consolidated portfolio factsheet remain future ideas.
- Monte Carlo is an illustrative USD model with fixed inflation and simplified
  costs/taxes/asset behavior. See CURRENT-BEHAVIOR.md and the in-app assumptions.
- FX downloads are manual public reference data with offline fallback; other
  portfolio data is manual. No broker feed, telemetry or cloud service is included.
- Source-ready local software is not an installer, hosted product or public release.
