"""Time local Mac startup, HTTP edits, ZIP rotation and a same-disk mirror.

Only generated portfolios are accepted. JSON is printed after each case.
A run fails on a missed edit, a stale mirror, an invalid ZIP, extra rotation
slots, an unexpected HTTP response or a change during a read-only reopen.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from html import unescape
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sqlite3
import sys
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from urllib.parse import parse_qs, urlencode, urlsplit

from sqlalchemy import insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_portfolio_app
from app.extensions import db
from app.models import Instrument, InstrumentClassification, PositionRegistration, Posting, Price, Transaction
from app.services.local_databases import create_database, fingerprint
from app.version import BUILD, DISPLAY_VERSION
from desktop.backups import Backups, metadata
from desktop.samples import DAY, populate
from desktop.server import exclusive, serve
from test_retirement_monte_carlo import _entry
from web_preview_e2e import BUNDLE, child, health, listener


def add_history():
    """Add 200 holdings, each with 500 daily prices, to the four-fund sample."""
    first = DAY - timedelta(days=499)
    for index in range(200):
        fund = Instrument(portfolio_id=1, name=f"Sample fund {index:03}", instrument_type="fund",
                          valuation_currency_code="USD", fire_bucket_code="growth")
        db.session.add(fund)
        db.session.flush()
        db.session.add_all([
            InstrumentClassification(instrument_id=fund.id, economic_role_code="equity",
                                     weight_decimal=Decimal(1), effective_date=first),
            PositionRegistration(account_id=1, instrument_id=fund.id, tracking_mode="transaction_tracked",
                                 opening_date=first),
            Transaction(portfolio_id=1, transaction_type="opening_balance", effective_date=first,
                        postings=[Posting(account_id=1, posting_kind="instrument", instrument_id=fund.id,
                                          currency_code="USD", quantity_delta=Decimal(10))]),
        ])
        db.session.execute(insert(Price), [
            dict(instrument_id=fund.id, effective_date=first + timedelta(days=n), currency_code="USD",
                 price_amount=Decimal(10000 + index + n).scaleb(-2)) for n in range(500)])
    db.session.commit()


def fixtures(root):
    source = root / create_database(root, "Sample")
    app = create_portfolio_app(dict(INSTANCE_PATH=str(root), TESTING=True, WTF_CSRF_ENABLED=False,
                                    CURRENT_DATE_PROVIDER=lambda: DAY,
                                    SQLALCHEMY_DATABASE_URI=f"sqlite:///{source}"))
    with app.app_context():
        populate(False)
    client = app.test_client()

    def copy(label):
        folder = root / label
        folder.mkdir()
        target = folder / source.name
        with closing(sqlite3.connect(source)) as old, closing(sqlite3.connect(target)) as new:
            old.backup(new)
        return target

    yield copy("baseline")
    _, _, fields = _entry(client, current_age_years=50, withdrawal_start_age_years=52, final_age_years=93,
                          core_amount=Decimal("42000"), terminal_legacy_target_amount=Decimal("100000"),
                          inflation_decimal=Decimal(".025"))
    fields.update(resilience="legacy", flexible_amount="31455.75", equity_percent="50", income_percent="30",
                  liquidity_percent="10", alternatives_percent="10")
    url = client.post("/retirement/monte-carlo", data=fields).location
    assert client.get(url).status_code == 200
    token = parse_qs(urlsplit(url).query)["run"][0]
    for slot in range(1, 11):
        saved = client.post("/retirement/monte-carlo/saved", data=dict(run=token, slot=slot, name=f"Run {slot}"))
        assert saved.status_code == 302
        if slot in (1, 10):
            yield copy(f"archive-{slot}")
    with app.app_context():
        db.engine.dispose()
    wide = root / "history"
    wide.mkdir()
    target = wide / create_database(wide, "Sample")
    app = create_portfolio_app(dict(INSTANCE_PATH=str(wide), SQLALCHEMY_DATABASE_URI=f"sqlite:///{target}"))
    with app.app_context():
        populate(False)
        add_history()
        db.session.remove()
        db.engine.dispose()
    yield target


def elapsed(start):
    return round((perf_counter() - start) * 1000, 2)


def launch(path):
    # The disposable packaged process stays at the chooser. No database is selected.
    with TemporaryDirectory(dir=path.parent.parent) as directory:
        home = Path(directory)
        data = home / "Library/Application Support/LookThrough"
        data.mkdir(parents=True)
        shutil.copyfile(path, data / path.name)
        env = dict(os.environ, HOME=directory, PATH="/usr/bin:/bin:/usr/sbin:/sbin")
        start = perf_counter()
        with child([BUNDLE / "Contents/MacOS/LookThrough"], home, home / "launch.log", env=env) as proc:
            while perf_counter() - start < 20:
                assert proc.poll() is None
                port = listener(proc)
                if port and health(port):
                    assert (data / ".running").is_file()
                    return elapsed(start)
                sleep(.03)
            raise TimeoutError("No packaged health response")


class TimedBackups(Backups):
    def check(self, path, *, verify=False):
        start = perf_counter()
        super().check(path, verify=verify)
        self.worker_ms = elapsed(start)


@contextmanager
def session(path):
    with exclusive(path.parent), closing(TimedBackups(path.parent, str(BUILD))) as manager:
        manager.clock = lambda: datetime(2026, 9, 1)
        with serve(path.parent, manager) as (origin, token), closing(HTTPConnection(
                "127.0.0.1", urlsplit(origin).port, timeout=90)) as connection:
            cookies = SimpleCookie()

            def request(url, data=None, status=200):
                headers = {"Cookie": "; ".join(f"{k}={v.coded_value}" for k, v in cookies.items())}
                if url == "/_launch":
                    headers["X-LookThrough"] = token
                if data is not None:
                    headers["Content-Type"] = "application/x-www-form-urlencoded"
                connection.request("POST" if data is not None else "GET", url,
                                   None if data is None else urlencode(data), headers)
                response = connection.getresponse()
                body = response.read().decode()
                for name, value in response.getheaders():
                    if name.lower() == "set-cookie":
                        cookies.load(value)
                assert response.status == status, (url, response.status)
                return response.getheader("Location") if status != 200 else body

            request("/_launch", status=303)
            yield manager, request


def field(html, name):
    return unescape(re.search(fr'name="{name}"[^>]*value="([^"]+)"', html)[1])


def open_portfolio(request, manager, result, label):
    start = perf_counter()
    chooser = request("/")
    result[label + "_chooser_ms"] = elapsed(start)
    start = perf_counter()
    url = request("/databases/open", {key: field(chooser, key) for key in ("database", "csrf_token")}, 303)
    assert url.startswith("/d/")
    overview = request(url, status=302)
    page = request(overview)
    result[label + "_overview_ms"] = elapsed(start)
    result[label + "_backup_ms"] = manager.worker_ms
    assert "headline" in page and not manager.errors
    return url, field(request(url + "values"), "csrf_token")


def benchmark(path):
    result = {"case": path.parent.name, "build": DISPLAY_VERSION, "database_bytes": path.stat().st_size}
    with closing(sqlite3.connect(path)) as dbfile:
        for table in ("position_registrations", "prices", "monte_carlo_snapshots"):
            result[table] = dbfile.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    result["launch_to_health_ms"] = launch(path)
    with session(path) as (manager, request):
        open_portfolio(request, manager, result, "first")
        slots = manager.folder(path)
        assert (slots / "build").read_text() == str(BUILD)
        assert not (slots / "before.zip").exists()
    before = fingerprint(path)
    with session(path) as (manager, request):
        url, csrf = open_portfolio(request, manager, result, "reopen")
        assert fingerprint(path) == before
        # Simulate a prior build and force an opening check, as in native acceptance.
        (slots / "build").write_text(str(BUILD - 1))
        manager.seen.clear()
        manager.opening_check(path)
        assert fingerprint(slots / "before.zip") == fingerprint(slots / "latest.zip")
        original = fingerprint(slots / "before.zip")

        def update(i):
            data = dict(csrf_token=csrf, effective_date=f"2026-09-{i:02}", price_1=f"{100+i}.12")
            start = perf_counter()
            redirect = request(url + "values/routine/prices", data, 302)
            posted = elapsed(start)
            page = request(redirect.split("#")[0])
            rendered = elapsed(start)
            assert "Saved 1 price update" in page
            return dict(post_ms=posted, through_page_ms=rendered)

        updates = []
        for i, day in enumerate((1, 1, 1, 1, 2, 9), 1):
            if i == 2:
                drive = path.parent.parent / ("mirror-" + path.parent.name)
                drive.mkdir()
                start = perf_counter()
                assert manager.change_location(drive).result(timeout=90)
                result["enable_mirror_ms"] = elapsed(start)
            manager.clock = lambda day=day: datetime(2026, 9, day)
            timing = update(i)
            manager.flush()
            assert not manager.errors
            updates.append(dict(day=day, mirror=i >= 2, worker_ms=manager.worker_ms, **timing))
        result["updates"] = updates
        result["same_day_median_ms"] = {
            key: median(item[key] for item in updates[1:4])
            for key in ("post_ms", "through_page_ms", "worker_ms")
        }
        start = perf_counter()
        status = request(url + "settings?check_backups=1")
        result["settings_verify_ms"] = elapsed(start)
        assert "mirror-verified" in status and not manager.errors
        mirror = manager.destination() / (path.name + ".zip")
        # Exercise the desktop close order with several edits still in flight.
        result["burst"] = [update(i) for i in range(7, 10)]
        closing_at = perf_counter()
    result["shutdown_ms"] = elapsed(closing_at)
    assert not manager.errors
    assert fingerprint(mirror) == fingerprint(slots / "latest.zip")
    assert fingerprint(slots / "before.zip") == original
    result["mirror_bytes"] = mirror.stat().st_size
    result["zip_bytes"] = {p.stem: p.stat().st_size for p in slots.glob("*.zip")}
    result["local_backup_bytes"] = sum(result["zip_bytes"].values())
    result["total_bytes"] = path.stat().st_size + result["local_backup_bytes"] + result["mirror_bytes"]
    assert set(result["zip_bytes"]) == {"latest", "previous", "weekly", "before"}
    for name, day in (("latest", 9), ("previous", 2), ("weekly", 1), ("before", 1)):
        info = metadata(slots / (name + ".zip"), True)
        assert info["time"].startswith(f"2026-09-{day:02}")
    with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(drive / "verify.db")) as copy:
        source.backup(copy)
        assert copy.execute("SELECT count(*) FROM prices").fetchone()[0] == result["prices"] + 9
        prices = copy.execute("SELECT price_amount FROM prices WHERE instrument_id=1 "
                              "ORDER BY effective_date DESC LIMIT 9").fetchall()
        assert prices == [((100+i)*1_000_000 + 120_000,) for i in range(9, 0, -1)]
    assert fingerprint(drive / "verify.db") == metadata(slots / "latest.zip")["digest"]
    result["verified"] = True
    return result


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to keep verification enabled.")
    with (BUNDLE / "Contents/Info.plist").open("rb") as stream:
        assert plistlib.load(stream)["CFBundleVersion"] == str(BUILD)
    with TemporaryDirectory(prefix="lt-backup-bench-") as directory:
        for path in fixtures(Path(directory).resolve()):
            print(json.dumps(benchmark(path)), flush=True)
