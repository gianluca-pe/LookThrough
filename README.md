# LookThrough

A local, single-user portfolio monitor and retirement planner for macOS. Record
holdings and cash manually, consolidate multi-currency valuations, test
allocation changes, and model retirement under explicit assumptions. Everything
runs locally on your computer with no broker connection or cloud account.

See [release notes](RELEASE-NOTES.md) for current verification and limitations,
or [app/version.py](app/version.py) for the release and build number.

## What it does

- **Portfolio & valuation** — Track accounts, holdings, trades, dividends, fixed
  deposits, cash confirmations, dated prices, and statement values with full
  reversal history and visible missing/stale data.
- **Allocation & rebalancing** — Compare multi-currency totals against target
  ranges, check ownership shares and withdrawal-access restrictions, and preview
  rebalancing or fresh-money moves without recording trades.
- **Retirement planning** — Solve deterministic Core + Flexible spending
  capacity with inflation, savings, planned income, ten-year reserves, and a
  final-age goal. Adopt a chosen lifestyle separately from the calculated maximum.
- **Monte Carlo resilience** — Compare current and alternative allocations
  across 1,000 repeatable market paths using Adaptive, Core-only, or Fixed
  spending. Save up to ten named analyses per portfolio and compare them side by
  side.
- **Local storage & FX** — One SQLite database per portfolio, staged schema
  upgrades, JSON backup/restore, and optional manual download of Banca d'Italia
  public EUR reference rates (no portfolio data is sent).

## Start on Mac

Open **LookThrough.app** in Applications (Apple silicon; Python is bundled).
To build or run from source, see [DEVELOPMENT.md](DEVELOPMENT.md#mac-beta).

- **New portfolio:** Choose **Create a new database** and complete setup.
- **Import existing data:** Use **File → Import Database…** (⌘I) to copy a
  closed SQLite file or restore a LookThrough backup ZIP under a new name. The
  original file stays untouched and a recovery copy is saved to `import-backups/`.
- **Updating:** Quit LookThrough before replacing the app, keep the previous
  copy until verified, and reopen your existing database.

Databases are stored in `~/Library/Application Support/LookThrough/` (**File →
Show Data Folder**). Shortcuts: ⌘O switch database, ⌘I import, ⌘P print, ⌘W
close report, ⌘Q quit.

## Backups and recovery

LookThrough keeps up to four rotating local ZIP backups per database (`Latest`,
`Previous`, `Weekly`, and `Before app update`), updated automatically in the
background. Check status and storage in **Settings & backup**, and quit normally
so pending copies finish.

- **Off-Mac copy (optional):** Choose **File → Choose Additional Backup
  Folder…** to keep one current ZIP per opened database on another drive or
  folder. Backup ZIPs are **unencrypted** — choose a private location.
- **Restore or roll back:**
  - From an automatic ZIP or SQLite copy in `automatic-backups/`,
    `import-backups/`, or `upgrade-backups/`: use **File → Import Database…**
    under a fresh name, verify it, and never downgrade a database in place.
  - From a manual JSON export: open the target (or a new empty) database and
    use **Settings & backup → Restore a backup**.

Full backup, recovery, and repair details are in
[CURRENT-BEHAVIOR.md](CURRENT-BEHAVIOR.md#automatic-mac-backups).

## Key principles and limits

- **Manual & offline:** Values and classifications are entered manually; only
  the explicit Banca d'Italia FX fetch uses the network.
- **Exact arithmetic:** All financial calculations use `Decimal` and checked
  scaled-integer storage; missing inputs are shown as unknown, never zero.
- **Conditional models:** Retirement and Monte Carlo projections use explicit
  assumptions and do not model taxes, trading fees, or guaranteed returns. The
  current Monte Carlo risk profile supports USD projections only. These are
  calculation tools, not financial advice.

## Documentation

- [CURRENT-BEHAVIOR.md](CURRENT-BEHAVIOR.md) — Calculation rules, storage
  formats, backup mechanics, and Mac app behavior.
- [DEVELOPMENT.md](DEVELOPMENT.md) — Source setup, Mac packaging, tests, and
  verification fixtures.
- [RELEASE-NOTES.md](RELEASE-NOTES.md) — Release verification and known limits.
- [ROADMAP.md](ROADMAP.md) — Unsequenced future ideas.
- [AGENTS.md](AGENTS.md) — Repository guidelines for contributors and agents.

When reporting an issue, use synthetic examples and omit personal figures,
account identifiers, paths, and screenshots of private data.

## License

Licensed under the [BSD 3-Clause License](LICENSE) ("LookThrough contributors").
Third-party notices are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
