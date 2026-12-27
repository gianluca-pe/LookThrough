"""Drive the real Cocoa application with a fresh temporary data directory."""
from contextlib import closing
from http.client import HTTPConnection
import json
from time import monotonic, sleep
import traceback

import AppKit as Mac
from Foundation import NSOperationQueue, NSURL, NSURLRequest
from threading import Event, Thread


def exercise(delegate, evidence):
    def run():
        checks = {}

        def record(name, value=True):
            checks[name] = value
            print(name, value, flush=True)
            (evidence / "checks.json").write_text(json.dumps(checks, indent=2))

        def call(task):
            # All Cocoa calls and WebKit completions stay on the main thread.
            event = Event()
            results = []

            def complete(value=None, error=None):
                results.append((value, error))
                event.set()

            def start():
                try:
                    task(complete)
                except Exception as error:
                    complete(None, error)

            NSOperationQueue.mainQueue().addOperationWithBlock_(start)
            assert event.wait(15), "WebKit timeout"
            value, error = results[0]
            if error:
                raise RuntimeError(str(error))
            return value

        def native(fn):
            return call(lambda done: done(fn()))

        view = delegate.main

        def js(expression):
            return call(lambda done: view.evaluateJavaScript_completionHandler_(expression, done))

        def wait(expression, timeout=12):
            limit = monotonic() + timeout
            while monotonic() < limit:
                if js("document.readyState === 'complete' && !!(" + expression + ")"):
                    return
                sleep(.1)
            raise AssertionError(expression)

        def capture(name):
            def save(done):
                def convert(image, error):
                    if error:
                        return done(None, error)
                    bitmap = Mac.NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    png = bitmap.representationUsingType_properties_(Mac.NSBitmapImageFileTypePNG, {})
                    done(bytes(png))
                view.takeSnapshotWithConfiguration_completionHandler_(None, convert)
            (evidence / (name + ".png")).write_bytes(call(save))

        def open_sample(index):
            wait("document.querySelectorAll('.database-card button').length === 2")
            js(f"document.querySelectorAll('.database-card button')[{index}].click()")
            wait("document.querySelector('.headline') && window.Chart && Chart.getChart(document.querySelector('canvas'))")

        def navigate(path, selector):
            js(f"location.href={json.dumps(path)}")
            wait(f"document.querySelector({json.dumps(selector)})")

        def key(char, code, flags=0, *, asynchronous=False):
            def send():
                window = view.window()
                event = Mac.NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                    Mac.NSEventTypeKeyDown, (0, 0), flags, 0, window.windowNumber(), None,
                    char, char, False, code)
                if flags == Mac.NSEventModifierFlagCommand:
                    assert Mac.NSApp.mainMenu().performKeyEquivalent_(event)
                else:
                    Mac.NSApp.sendEvent_(event)
            if asynchronous:
                NSOperationQueue.mainQueue().addOperationWithBlock_(send)
            else:
                native(send)

        try:
            wait("document.querySelector('.database-card')")
            from app.version import BUILD, DISPLAY_VERSION
            assert native(lambda: view.window().title()) == f"LookThrough · {DISPLAY_VERSION}"
            assert js("document.querySelector('#app-version').textContent") == DISPLAY_VERSION
            record("display_version", DISPLAY_VERSION)
            record("origin", delegate.origin)
            assert js("document.body.innerText.includes('File → Import Database') && !document.body.innerText.includes('browser server')")
            record("chooser", js("document.querySelectorAll('.database-card').length"))
            capture("chooser")
            port = int(delegate.origin.rsplit(":", 1)[-1])
            for host, expected in (("invalid.test", 400), ("localhost", 200)):
                with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as conn:
                    conn.request("GET", "/health", headers={"Host": host})
                    assert conn.getresponse().status == expected
            with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as conn:
                conn.request("GET", "/")
                assert conn.getresponse().status == 403
            js("void fetch('/databases/open',{method:'POST'}).then(r=>window.csrfStatus=r.status)")
            wait("window.csrfStatus === 400")
            record("host_and_csrf")
            # Only target a second, disposable loopback listener.
            from socket import socket
            with socket() as other:
                other.bind(("127.0.0.1", 0))
                other.listen()
                other.settimeout(.5)
                js(f"location.href='http://127.0.0.1:{other.getsockname()[1]}/'")
                try:
                    other.accept()
                    raise AssertionError("Navigation left the app")
                except TimeoutError:
                    assert js("location.origin") == delegate.origin
            record("other_port_blocked")
            for i, appearance in enumerate((Mac.NSAppearanceNameAqua, Mac.NSAppearanceNameDarkAqua)):
                native(lambda: Mac.NSApp.setAppearance_(Mac.NSAppearance.appearanceNamed_(appearance)))
                open_sample(i)
                prefix = js("location.pathname.split('/').slice(0,3).join('/')")
                total = js("document.querySelector('.headline').innerText")
                record(f"total_{i}", str(total))
                assert total == ("USD 2,030,000.00", "USD 1,255,625.00")[i]
                allocation = js("""JSON.stringify({
                  table:document.querySelector('[data-chart=allocation]').parentNode.querySelector('table').innerText,
                  labels:Chart.getChart(document.querySelector('canvas')).data.labels,
                  series:Chart.getChart(document.querySelector('canvas')).data.datasets.map(d=>d.data)})""")
                (evidence / f"allocation-{i}.json").write_text(allocation)
                sleep(1.1)
                capture(f"overview-{i}")
                js("document.querySelector('#rebalance-link').click()")
                if i:
                    wait("document.querySelector('#rebalance-blocked')")
                else:
                    wait("document.querySelector('#source')")
                    js("""document.querySelector('#source').value='p1';
                        document.querySelector('#to1').value='p3';
                        document.querySelector('#amount1').value='20000';
                        document.querySelector('#preview-moves').click()""")
                    wait("document.querySelector('#after-equity')")
                    assert '1,345,000.00' in js("document.querySelector('#after-equity').innerText")
                    wait("window.Chart && Chart.getChart(document.querySelector('#simulation-result canvas'))")
                    assert js("""[...document.querySelectorAll('#allocation-preview tbody tr')].every((r,i)=>
                        ['before','after'].every((series,j)=>Number(r.dataset[series])===
                        Number(Chart.getChart(document.querySelector('#simulation-result canvas')).data.datasets[j].data[i])))""")
                    js("document.querySelector('#simulation-result').scrollIntoView()")
                    capture("switch")
                    js("""document.querySelector('#source').value='new';
                        document.querySelector('#amount1').value='25000';
                        document.querySelector('#preview-moves').click()""")
                    wait("document.querySelector('#after-total')?.innerText.includes('2,055,000.00')")
                    capture("fresh-cash")
                    js("""document.querySelector('#source').value='c1-USD';
                        document.querySelector('#to1').value='custom';
                        document.querySelector('#role').value='alternatives';
                        document.querySelector('#bucket').value='growth';
                        document.querySelector('#location').value='p3';
                        document.querySelector('#preview-moves').click()""")
                    wait("document.querySelector('#after-alternatives')?.innerText.includes('25,000.00')")
                    assert '2,030,000.00' in js("document.querySelector('#after-total').innerText")
                    record("simulation")
                js("document.querySelector('#return-overview').click()")
                wait("document.querySelector('.headline')")
                assert str(js("document.querySelector('.headline').innerText")) == str(total)
                expected = "total-heading," + ("attention-heading," if i else "") + "role-allocation-heading,currency-totals-heading"
                assert js("""[...document.querySelectorAll('main [id$="-heading"]')].map(e=>e.id)
                    .filter(id=>['total-heading','attention-heading','role-allocation-heading','currency-totals-heading','funding-heading','bucket-allocation-heading','institution-totals-heading'].includes(id)).join(',')""") == expected
                assert js("!document.querySelector('#overview-notes').open")
                assert js("document.querySelectorAll('.topbar .btn-primary').length === 0")
                if not i:
                    assert js("!document.querySelector('#value-breakdown').open")
                    assert js("!document.querySelector('[aria-labelledby=currency-totals-heading]').innerText.includes('Current')")
                else:
                    assert js("!document.querySelector('#attention-heading').open")
                    js("document.querySelector('#attention-heading summary').focus()")
                    key("\r", 36)
                    wait("document.querySelector('#attention-heading[open] .attention-list')")
                    capture("attention")
                js("document.querySelector('#funding-link').click()")
                wait("document.querySelector('#funding-heading') && document.querySelector('#bucket-allocation-heading')")
                capture(f"funding-{i}")
                if not i:
                    back, forward = delegate.arrows
                    assert native(lambda: back.isEnabled() and not forward.isEnabled())
                    native(lambda: back.performClick_(None))
                    wait("document.querySelector('#funding-link') && document.querySelector('.headline')")
                    assert native(lambda: forward.isEnabled())
                    native(lambda: forward.performClick_(None))
                    wait("document.querySelector('#funding-heading')")
                    record("navigation_arrows")
                js("document.querySelector('#planner-link').click()")
                wait("document.querySelector('#project')")
                js("document.querySelector('#funding-link').click()")
                wait("document.querySelector('#funding-heading')")
                js("document.querySelector('#overview-link').click()")
                wait("document.querySelector('#institutions-link')")
                js("document.querySelector('#institutions-link').click()")
                wait("document.querySelector('#institution-totals-heading') && document.querySelector('#relationship-minimums-heading')")
                assert js("!document.querySelector('#accounts-notes').open")
                assert js("document.querySelectorAll('.topbar .btn-primary').length === 0")
                if not i:
                    assert js("!document.querySelector('[aria-labelledby=institution-totals-heading]').innerText.includes('Current')")
                    assert js("!document.querySelector('[aria-label=\"Active accounts\"]').innerText.includes('Partial')")
                else:
                    assert js("document.querySelector('[aria-label=\"Active accounts\"]').innerText.includes('Partial')")
                # The institution deep link scrolls down. Capture the full header and finished chart.
                js("window.scrollTo(0, 0)")
                wait("Chart.getChart(document.querySelector('[data-chart=value-breakdown] canvas'))")
                sleep(1.1)
                capture(f"accounts-{i}")
                js("document.querySelector('tbody th a[href*=\"/accounts/\"]').click()")
                wait("document.querySelector('#value-heading') && document.querySelector('#account-value-breakdown')")
                assert js("document.querySelector('#as_of').value === '2026-08-30'")
                if not i:
                    assert js("!document.querySelector('#account-value-breakdown').open")
                else:
                    assert js("document.querySelector('#account-value-breakdown').open")
                    assert "Partial" in js("document.querySelector('[aria-labelledby=value-heading]').innerText")
                capture(f"account-detail-{i}")
                record(f"overview_navigation_{i}")
                js("document.querySelector('.sidebar a[href$=\"/holdings\"]').click()")
                wait("document.querySelector('#investments-heading')")
                assert js("!document.querySelector('#holdings-notes').open")
                assert js("document.querySelectorAll('.topbar .btn-primary').length === 0")
                assert js("document.querySelector('.page-toolbar .btn-primary').innerText.trim() === 'Update values'")
                table = js("document.querySelector('table').innerText")
                (evidence / f"holdings-{i}.txt").write_text(table)
                assert "Growth" in table and "Bridge" in table and "Equity" in table
                if i:
                    assert "Missing" in table and "FX 1 Aug 2026" in table and "stale" in table.lower()
                else:
                    assert "Missing" not in table
                    assert "Status" not in table
                capture(f"holdings-{i}")
                record(f"holdings_{i}")
                if not i:
                    first = prefix
                    navigate(prefix + "/holdings?as_of=2026-08-10", ".badge-missing")
                    assert js("document.querySelector('#as_of').value === '2026-08-10'")
                    navigate(prefix + "/holdings?as_of=2026-07-01", "#as_of[value='2026-07-01']")
                    assert js("document.querySelector('#as_of').value === '2026-07-01'")
                js("document.querySelector('.sidebar a[href$=\"/instruments\"]').click()")
                wait("document.querySelector('.catalogue-tabs')")
                assert js("!document.querySelector('#instruments-notes').open")
                assert js("document.querySelectorAll('.topbar .btn-primary').length === 0")
                capture(f"instruments-{i}")
                if not i:
                    js("document.querySelector('tbody a[href*=classification]').focus()")
                    key("\r", 36)
                    wait("document.querySelector('#classification-guide')")
                    assert js("!document.querySelector('#classification-guide').open")
                    capture("classification")
                native(lambda: delegate.choose_(None))
            second = prefix
            native(lambda: view.window().setContentSize_((440, 700)))
            wait("innerWidth <= 450")
            open_sample(0)
            assert js("document.documentElement.scrollWidth <= innerWidth")
            capture("narrow")
            record("narrow")
            js("document.querySelector('#rebalance-link').click()")
            wait("document.querySelector('#source')")
            assert js("document.documentElement.scrollWidth <= innerWidth")
            js("document.querySelector('#preview-moves').click()")
            wait("document.querySelector('.error-summary') && document.activeElement.id === 'to1'")
            capture("simulation-narrow")
            navigate(first + "/activity/new?type=buy", "input#instrument_id")
            assert js("!document.querySelector('.topbar a[href*=\"/activity/new\"]')")
            js("document.querySelector('#instrument_id').focus()")
            for char, code in zip("govb", [5, 31, 9, 11]):
                key(char, code)
            key("\t", 48)
            wait("document.querySelector('#instrument_id').value.includes('Government bonds')")
            assert js("document.querySelector('#instrument_id-native').selectedOptions[0].text.includes('GOVB')")
            js("""let f=document.querySelector('#instrument_id');f.value='shares';
                  f.dispatchEvent(new Event('change'))""")
            assert "Government bonds" in js("document.querySelector('#instrument_id').value")
            record("keyboard_and_ambiguous_ticker")
            js("document.querySelector('#quantity').form.requestSubmit()")
            wait("document.querySelector('.error-summary a[href=\"#quantity\"]') && document.activeElement.id === 'quantity'")
            assert "quantity-error" in js("document.activeElement.getAttribute('aria-describedby')")
            record("linked_error_focus")

            def download(selector, name):
                path = evidence / name
                delegate.save_url = lambda suggested: NSURL.fileURLWithPath_(str(path))
                js(f"document.querySelector({json.dumps(selector)}).click()")
                for _ in range(100):
                    if path.exists() and path.stat().st_size:
                        return path
                    sleep(.1)
                raise AssertionError(name)

            navigate(first + "/holdings", "#investments-heading")
            csv = download('a[href*="holdings.csv"]', "holdings.csv")
            assert "Government bonds" in csv.read_text()
            record("csv")
            navigate(first + "/values", "#values-notes")
            assert js("!document.querySelector('#values-notes').open && !!document.querySelector('.page-head #effective_date')")
            assert js("""[...document.querySelectorAll('input[type=hidden][name=effective_date]')].every(
                field => field.value === document.querySelector('#applied-update-date').dateTime)""")
            capture("values")
            navigate(first + "/activity", "#activity-filters")
            assert js("!document.querySelector('#activity-filters').open")
            assert js("!document.querySelector('.topbar a[href*=\"/activity/new\"]')")
            assert js("document.querySelectorAll('.page-toolbar .btn-primary').length === 1")
            capture("activity")
            js("document.querySelector('#activity-filters summary').focus()")
            key("\r", 36)
            wait("document.querySelector('#activity-filters[open]')")
            navigate(first + "/activity?date_from=2026-08-01&date_to=2026-07-01", "#activity-filters .error-summary")
            assert js("document.querySelector('#activity-filters').open")
            record("activity_filter_recovery")
            navigate(first + "/settings", "#backup_file")
            assert js("!document.querySelector('#settings-notes').open")
            capture("settings")
            backup = download('a[href$="/backup/export"]', "sample.json")
            assert json.loads(backup.read_bytes())["version"] == 12
            record("json")
            # Restore A over B only in this fresh test directory. Check cancel
            # preserves the prior records and confirmation really replaces them.
            navigate(second + "/settings", ".dataset-panel .database-filename")
            wait("document.querySelector('.dataset-panel .database-filename').textContent.startsWith('B -')")
            before = download('a[href$="/backup/export"]', "before.json")
            assert json.loads(before.read_bytes())["tables"] != json.loads(backup.read_bytes())["tables"]
            delegate.open_urls = lambda: [NSURL.fileURLWithPath_(str(backup))]
            staging = evidence / "Preview data" / "restore-staging"
            for cancel in (True, False):
                js("document.querySelector('#backup_file').click()")
                wait("document.querySelector('#backup_file').files.length")
                js("document.querySelector('#backup_file').form.requestSubmit()")
                wait("document.querySelector('#confirm_restore')")
                assert len(list(staging.glob('*/*.json'))) == 1
                if cancel:
                    js("document.querySelector('[name=cancel]').click()")
                    wait("document.body.innerText.includes('Restore cancelled')")
                    after = download('a[href$="/backup/export"]', "cancelled.json")
                    assert json.loads(after.read_bytes())["tables"] == json.loads(before.read_bytes())["tables"]
                else:
                    js("document.querySelector('#confirm_restore').click();document.querySelector('#confirm_restore').form.requestSubmit()")
                    wait("document.body.innerText.includes('Backup restored')")
                assert not list(staging.glob('*/*.json'))
            restored = download('a[href$="/backup/export"]', "restored.json")
            assert json.loads(restored.read_bytes())["tables"] == json.loads(backup.read_bytes())["tables"]
            record("cancel_restore_and_round_trip")
            native(lambda: view.window().setContentSize_((1100, 750)))
            navigate(first + "/retirement", "a[target=_blank]")
            assert js("document.querySelector('#answer-heading').getBoundingClientRect().top < innerHeight")
            assert js("!document.querySelector('.retirement-assumptions details').open")
            assert js("document.querySelector('[data-chart=affordability]').offsetHeight >= 300")
            capture("planner")
            js("document.querySelector('a[target=_blank]').click()")
            for _ in range(50):
                if native(lambda: len(delegate.windows)) == 2:
                    break
                sleep(.1)
            assert native(lambda: len(delegate.windows)) == 2
            view = native(lambda: delegate.windows[-1].contentView())
            wait("document.querySelector('table')")
            capture("report")
            pdf = evidence / "report.pdf"

            make_operation = delegate.print_operation

            def print_report(view):
                operation = make_operation(view)
                info = operation.printInfo()
                info.setJobDisposition_(Mac.NSPrintSaveJob)
                info.dictionary()[Mac.NSPrintJobSavingURL] = NSURL.fileURLWithPath_(str(pdf))
                operation.setShowsPrintPanel_(False)
                operation.setShowsProgressPanel_(False)

                return operation

            delegate.print_operation = print_report
            native(lambda: delegate.printPage_(None))
            for _ in range(100):
                if pdf.exists() and b"%%EOF" in pdf.read_bytes()[-512:]:
                    break
                sleep(.1)
            data = pdf.read_bytes()
            record("printed_bytes", len(data))
            assert data.startswith(b"%PDF") and b"%%EOF" in data[-512:] and len(data) > 30000
            native(lambda: view.window().close())
            view = delegate.main
            record("report")
            js("document.querySelector('.retirement-assumptions summary').focus()")
            key("\r", 36)
            wait("document.querySelector('.retirement-assumptions details[open]')")
            # Reproduce the benchmark's goal and calculated Flexible capacity.
            js("document.querySelector('#terminal_legacy_target_amount').value='100';document.querySelector('#project').click()")
            wait("document.querySelector('#terminal_legacy_target_amount')?.value === '100' && document.querySelector('.retirement-facts').innerText.includes('100.00')")
            # Today's sample has several FIRE buckets, so the bucket-based solver
            # differs. Reuse the two-source benchmark's exact spending input.
            capacity = "33037.16"
            record("benchmark_flexible", capacity)
            js("document.querySelector('a[data-reviewed-action][href*=monte-carlo]').click()")
            wait("document.querySelector('#mc-form')")
            capture("mc-setup")
            assert js("document.querySelector('#resilience').value === 'core'")
            assert js("[...document.querySelector('#resilience').options].slice(0,3).map(o=>o.text).join('|')") == "Adaptive lifestyle|Core only|Full fixed lifestyle"
            js("""const mode=document.querySelector('#resilience');mode.value='core_only';
                mode.dispatchEvent(new Event('change'));void 0""")
            assert js("document.querySelector('#flexible_amount').readOnly")
            js("document.querySelector('#resilience').scrollIntoView({block:'center'})")
            capture("core-only")
            js("""document.querySelector('#resilience').value='core';
                document.querySelector('#resilience').dispatchEvent(new Event('change'))""")
            assert not js("document.querySelector('#flexible_amount').readOnly")
            record("lifestyle_choices")
            js(f"""document.querySelector('#flexible_amount').value='{capacity}';

                ['equity','income','liquidity','alternatives'].forEach((r,i)=>
                  document.getElementById(r+'_percent').value=[50,30,10,10][i]);
                document.querySelector('#mc-form').requestSubmit()""")
            progress = "Number(document.querySelector('.mc-progress')?.getAttribute('aria-valuenow'))"
            wait(progress + " > 0", 30)
            first_update = js(progress)
            wait(progress + f" > {first_update}")
            record("stream", [first_update, js(progress)])
            wait("document.querySelector('#mc-charts canvas') && Chart.getChart(document.querySelector('#mc-charts canvas'))", 100)
            counts = js("""JSON.stringify([...document.querySelectorAll('.mc-frequency + .meta')].map(e=>parseInt(e.textContent)))""")
            record("counts", json.loads(counts))
            assert json.loads(counts) == [459, 362, 529, 628, 459, 362]
            assert js("document.querySelectorAll('.resilience-strategies tbody tr').length") == 8
            capture("resilience")
            js("document.querySelector('#mc-save').click()")
            wait("document.querySelector('#save-analysis')")
            assert js("!document.querySelector('#save-analysis [autofocus]')")
            capture("save-analysis")
            js("document.querySelector('#notes').value='x'.repeat(2001);document.querySelector('#save-analysis button').click()")
            wait("document.querySelector('#notes-error') && document.activeElement.id === 'notes'")
            assert js("document.querySelector('.error-summary a').hash === '#notes'")
            js("document.querySelector('#notes').value=''")
            record("analysis_notes_recovery")
            js("document.querySelector('#name').value='Synthetic';document.querySelector('#save-analysis button').click()")
            wait("document.querySelector('[data-view=paths]')")
            js("document.querySelector('[data-view=paths]').click()")
            wait("document.querySelector('[data-view=paths][aria-current]') && document.querySelector('.mc-figure canvas')")
            assert js("""[...document.querySelectorAll('.mc-figure')].every(s=>
                [...s.querySelectorAll('tbody tr')].every((r,i)=>[...r.querySelectorAll('td')].every(
                (td,j)=>Number(td.dataset.value)===Chart.getChart(s.querySelector('canvas')).data.datasets[j].data[i])))""")
            capture("paths")
            record("saved_path_chart_table")
            from app.services.local_databases import HEAD, inspect_database, migrate_file
            folder = evidence / "Preview data"
            previous = "e8f2a6b0c4d7"
            migrate_file(folder / "Older.sqlite3", previous)
            native(lambda: delegate.choose_(None))
            wait("document.querySelector('[aria-label*=Older]')")
            js("document.querySelector('[aria-label*=Older]').click()")
            wait("document.querySelector('form[action$=upgrade]')")
            js("document.querySelector('form[action$=upgrade] input[type=submit]').click()")
            wait("document.body.innerText.includes('Your recovery copy is saved at')")
            copy, = (folder / "upgrade-backups").glob("*.sqlite3")
            assert inspect_database(copy.parent, copy.name).revision == previous
            assert inspect_database(folder, "Older.sqlite3").revision == HEAD
            record("upgrade_and_recovery")

            # Drive the native menu action with disposable panel responses.
            from app.services.local_databases import fingerprint
            import shutil
            external = evidence / "Original.sqlite3"
            shutil.copyfile(folder / "B - Missing and stale.sqlite3", external)
            original = fingerprint(external)
            notices = []
            delegate.notify_import = lambda title, message: notices.append(title)

            def transfer(path, stem):
                delegate.pick_database = lambda: path
                delegate.confirm_import = lambda source: stem
                native(lambda: delegate.importDatabase_(None))

            transfer(external, None)
            assert not notices and not (folder / "import-backups").exists()
            bad = evidence / "Unrelated.db"
            bad.write_bytes(b"unrelated")
            transfer(bad, "Rejected")
            assert notices.pop() == "Import stopped" and not (folder / "Rejected.sqlite3").exists()
            journal = external.with_name(external.name + "-journal")
            journal.write_bytes(b"pending")
            transfer(external, "Pending")
            assert notices.pop() == "Import stopped" and not (folder / "Pending.sqlite3").exists()
            journal.unlink()
            transfer(external, "Imported")
            wait("document.querySelector('[aria-label*=Imported]')")
            imported = folder / "Imported.sqlite3"
            saved, = (folder / "import-backups").glob("*.sqlite3")
            assert fingerprint(imported) == fingerprint(saved) == original
            assert not saved.samefile(imported) and not external.samefile(imported)
            transfer(external, "Imported")
            assert notices.pop() == "Import stopped" and fingerprint(imported) == original
            transfer(saved, "Recovered")
            wait("document.querySelector('[aria-label*=Recovered]')")
            assert fingerprint(folder / "Recovered.sqlite3") == fingerprint(external) == original
            record("transfer_cancel_reject_copy_recover")

            from datetime import datetime
            from desktop.backups import metadata
            manager = delegate.backups
            manager.clock = lambda: datetime(2026, 9, 1)
            js("document.querySelector('[aria-label*=Imported]').click()")
            wait("document.querySelector('.headline')")
            current = js("location.pathname.split('/').slice(0,3).join('/')")
            navigate(current + "/settings", "#automatic-backups dt")
            slots = manager.folder(imported)
            latest = slots / "latest.zip"
            assert latest.stat().st_size < imported.stat().st_size
            marker = slots / "build"
            assert marker.read_text() == str(BUILD)
            assert not (slots / "before.zip").exists()
            # Simulate an older installation on disk, keeping the actual running build.
            marker.write_text(str(BUILD - 1))
            manager.seen.clear()
            manager.opening_check(imported)
            original_zip = fingerprint(latest)
            assert fingerprint(slots / "before.zip") == original_zip
            assert marker.read_text() == str(BUILD)
            record("backup_build", marker.read_text())
            extra = evidence / "Drive"
            extra.mkdir()
            # Hold a real folder change while checking AppKit and Settings responsiveness.
            import desktop.backups as backup_module
            snapshot = backup_module.snapshot
            entered, release = Event(), Event()

            def slow_snapshot(*args):
                entered.set()
                if not release.wait(20):
                    raise TimeoutError("Backup gate timed out")
                return snapshot(*args)

            backup_module.snapshot = slow_snapshot
            notice = Event()
            messages = []
            delegate.notify_backup = lambda title, text: (messages.append(title), notice.set())
            try:
                native(lambda: delegate.configure_backup(extra))
                assert entered.wait(5)
                assert native(lambda: delegate.configuring)
                native(lambda: view.window().setContentSize_((440, 700)))
                navigate(current + "/settings", "#backup-pending")
                wait("innerWidth <= 450")
                assert js("document.documentElement.scrollWidth <= innerWidth")
                js("document.querySelector('#automatic-backups').scrollIntoView()")
                assert js("document.querySelector('#backup-pending').innerText.includes('Checking')")
                capture("background-check")
                js("document.querySelector('#backup_file').focus()")
                assert js("document.activeElement.id === 'backup_file'")
                assert not notice.is_set()
            finally:
                release.set()
                backup_module.snapshot = snapshot
            assert notice.wait(10) and messages == ["Additional backups enabled"]
            wait("document.querySelector('#mirror-verified')")
            assert js("document.activeElement.id === 'backup_file'")
            assert js("document.documentElement.scrollWidth <= innerWidth")
            js("document.querySelector('#automatic-backups').scrollIntoView({block:'center'})")
            capture("verified-narrow")
            native(lambda: view.window().setContentSize_((1020, 740)))
            record("background_configuration")
            mirror = manager.destination()
            assert fingerprint(mirror / "Imported.sqlite3.zip") == original_zip
            target = mirror / "Imported.sqlite3.zip"
            navigate(current + "/overview", ".headline")
            target.rename(extra / "moved.zip")
            navigate(current + "/settings", "#mirror-verified")
            assert fingerprint(target) == original_zip
            target.write_bytes(b"incomplete")
            assert manager.status(imported)["verified"] and fingerprint(target) == original_zip
            extra.rename(evidence / "Offline")
            navigate(current + "/settings", "#automatic-backups [role=alert]")
            assert imported in manager.errors
            (evidence / "Offline").rename(extra)
            navigate(current + "/settings", "#mirror-verified")
            js("document.querySelector('#automatic-backups').scrollIntoView()")
            capture("verified-copy")
            record("unchanged_database_recovery")
            # A failed quarantine must leave the evidence and the good mirror intact.
            damaged_dir = slots / "damaged"
            damaged_dir.write_bytes(b"blocked")
            initial_db = fingerprint(imported)
            latest.write_bytes(b"broken latest")
            assert manager.status(imported)["error"]
            assert latest.read_bytes() == b"broken latest" and fingerprint(target) == original_zip
            damaged_dir.rename(evidence / "obstruction")
            navigate(current + "/settings", "#backup-recovery")
            assert imported not in manager.errors and fingerprint(imported) == initial_db
            assert fingerprint(latest) == fingerprint(target)
            assert metadata(latest, True)["time"][:10] == "2026-09-01"
            assert [p.read_bytes() for p in damaged_dir.glob("*.zip")] == [b"broken latest"]
            record("repair_after_failed_preservation")

            def post_price(day):
                js(f"""window.posted=false;void fetch('{current}/values/price', {{
                    method:'POST',body:new URLSearchParams({{
                    csrf_token:document.querySelector('[name=csrf_token]').value,
                    instrument_id:'1',effective_date:'2026-09-{day:02}',currency_code:'USD',
                    price_amount:'{day}.123456'}})}}).then(r=>window.posted=r.redirected)""")
                wait("window.posted")

            for day in range(2, 14):
                manager.clock = lambda: datetime(2026, 9, day)
                if day == 4:
                    (slots / "previous.zip").write_bytes(b"bad previous")
                if day == 12:
                    extra.rename(evidence / "Unplugged")
                post_price(day)
                manager.flush()
                assert len(list(slots.glob("*.zip"))) <= 4
                if day == 12:
                    assert imported in manager.errors
                    (evidence / "Unplugged").rename(extra)
            assert imported not in manager.errors
            assert fingerprint(latest) == fingerprint(mirror / "Imported.sqlite3.zip")
            assert fingerprint(slots / "before.zip") == original_zip
            times = {p.stem: metadata(p, True)["time"][:10] for p in slots.glob("*.zip")}
            assert times == {"latest": "2026-09-13", "previous": "2026-09-12",
                             "weekly": "2026-09-08", "before": "2026-09-01"}, times
            # Fail the checksum with a readable ZIP, then exercise the next real POST.
            from zipfile import ZipFile
            history = {p: fingerprint(p) for p in slots.glob("*.zip") if p != latest}
            with ZipFile(latest, "a") as archive:
                info = json.loads(archive.comment)
                info["digest"] = "0" * 64
                archive.comment = json.dumps(info).encode()
            failed_digest = fingerprint(latest)
            old_digest = metadata(target, True)["digest"]
            manager.clock = lambda: datetime(2026, 9, 14)
            post_price(14)
            manager.flush()
            assert imported not in manager.errors
            assert metadata(latest, True)["digest"] != old_digest
            assert fingerprint(target) == fingerprint(latest)
            assert all(fingerprint(p) == digest for p, digest in history.items())
            assert fingerprint(saved) == original
            assert failed_digest in [fingerprint(p) for p in damaged_dir.glob("*.zip")]
            assert len(list(damaged_dir.glob("*.zip"))) == 3
            navigate(current + "/settings", "#backup-recovery")
            wait("document.querySelector('#backup-recovery')?.innerText.includes('3 (')")
            js("document.querySelector('#automatic-backups').scrollIntoView()")
            capture("backup-repair")
            # Reopening on the same build after edits must preserve the original.
            manager.seen.clear()
            manager.opening_check(imported)
            assert fingerprint(latest) != original_zip
            assert fingerprint(slots / "before.zip") == original_zip
            record("same_build_preserved")
            record("local_backup_repair")
            manager.change_location(None).result(timeout=10)
            navigate(current + "/settings", "#automatic-backups dt")
            wait("!document.querySelector('#mirror-verified') && document.querySelectorAll('#automatic-backups dt').length === 4")
            js("document.querySelector('#automatic-backups').scrollIntoView()")
            capture("backups")
            record("rotation", times)
            transfer(latest, "FromZIP")
            wait("document.querySelector('[aria-label*=FromZIP]')")
            assert fingerprint(folder / "FromZIP.sqlite3") == metadata(latest)["digest"]
            damaged = evidence / "broken.zip"
            damaged.write_bytes(latest.read_bytes()[:500])
            transfer(damaged, "Broken")
            assert notices.pop() == "Import stopped" and not (folder / "Broken.sqlite3").exists()
            record("zip_recovery")

            def plain_view():
                config = delegate.configuration.copy()
                config.defaultWebpagePreferences().setAllowsContentJavaScript_(False)
                plain = delegate.new_window(config)
                url = NSURL.URLWithString_(delegate.origin + first + "/activity/new?type=buy")
                plain.loadRequest_(NSURLRequest.requestWithURL_(url))
                return plain

            view = native(plain_view)
            wait("document.querySelector('select#instrument_id')")
            assert js("!document.querySelector('#instrument_id').hidden && !document.querySelector('#instrument_id-list')")
            record("plain_select")
            native(lambda: view.window().setContentSize_((440, 700)))
            for page, selector in (("holdings", "#holdings-notes"), ("accounts", "#accounts-notes"),
                                   ("instruments", "#instruments-notes")):
                navigate(first + "/" + page, selector)
                assert js("document.documentElement.scrollWidth <= innerWidth"), page
                if page == "accounts":
                    assert js("document.querySelector('[data-chart=value-breakdown]').offsetHeight === 0")
                    assert js("document.querySelector('.split-breakdown table').offsetHeight > 0")
                capture(page + "-narrow")
                if page == "accounts":
                    js("document.querySelector('tbody th a').focus()")
                    key("\r", 36)
                    wait("document.querySelector('#account-value-breakdown')")
                    assert js("document.documentElement.scrollWidth <= innerWidth")
                    capture("account-detail-narrow")
            js("document.querySelector('tbody a[href*=classification]').focus()")
            key("\r", 36)
            wait("document.querySelector('#classification-guide')")
            assert js("document.documentElement.scrollWidth <= innerWidth")
            capture("classification-narrow")
            js("document.querySelector('#effective_date').value=''; document.querySelector('#save_classification').focus()")
            key("\r", 36)
            wait("document.querySelector('.error-summary a[href*=effective_date]')")
            assert js("document.activeElement.id === 'effective_date'")
            record("plain_classification_recovery")
            navigate(current + "/guide", "#database-guide-heading")
            assert js("document.body.innerText.includes('File → Choose Database')")
            assert js("document.documentElement.scrollWidth <= innerWidth")
            js("document.querySelector('#database-guide-heading + p a').focus()")
            key("\r", 36)
            wait("document.querySelector('.database-card')")
            record("plain_mac_help")
            navigate(current + "/settings", "#check-backups")
            js("document.querySelector('#check-backups').focus()")
            key("\r", 36)
            wait("document.querySelector('#automatic-backups dt')")
            record("plain_backup_check")

            native(lambda: view.window().close())
            view = delegate.main
            navigate(current + "/settings?check_backups=1", "#automatic-backups dt")
            manager.flush()
            # Freeze the first backup after it captures the first edit. A second
            # committed edit must reach Latest even if Command-Q arrives now.
            entered.clear()
            release.clear()

            def hold_after_snapshot(*args):
                snapshot(*args)
                entered.set()
                if not release.wait(20):
                    raise TimeoutError("Quit gate timed out")

            backup_module.snapshot = hold_after_snapshot
            try:
                manager.clock = lambda: datetime(2026, 9, 15)
                post_price(15)
                assert entered.wait(5)
                captured = metadata(latest, True)["digest"]
                post_price(16)
                assert metadata(latest, True)["digest"] == captured
                record("pending_at_quit", captured)
                # AppKit may enter a nested modal loop inside the key event.
                key("q", 12, Mac.NSEventModifierFlagCommand, asynchronous=True)
                for _ in range(100):
                    if delegate.quitting:
                        break
                    sleep(.05)
                assert delegate.quitting
                record("passed")
            finally:
                release.set()
            sleep(12)
            raise AssertionError("Command-Q did not terminate")

        except Exception:
            traceback.print_exc()
            record("failed")
            try:
                capture("failure")
                print(js("document.body?.innerText.slice(0,1400)"), flush=True)
            finally:
                NSOperationQueue.mainQueue().addOperationWithBlock_(lambda: Mac.NSApp.terminate_(None))

    Thread(target=run, daemon=True).start()
