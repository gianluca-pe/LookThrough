"""Mac beta acceptance. Only generated databases and isolated app instances.

Exercise Finder-style launch, shell coexistence, browser parity, duplicate writers,
interruption, replacement, signature integrity, port cleanup and data persistence.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
import plistlib
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.samples import prepare_samples
from app.version import BUILD, DISPLAY_VERSION, RELEASE

NAME = "LookThrough"
BUNDLE = ROOT / "dist" / (NAME + ".app")


def health(port):
    try:
        with closing(HTTPConnection("127.0.0.1", port, timeout=1)) as conn:
            conn.request("GET", "/health")
            return conn.getresponse().read() == b"ok\n"
    except OSError:
        return False


@contextmanager
def child(command, directory, log, **options):
    with log.open("ab") as output:
        proc = subprocess.Popen(command, cwd=directory, stdout=output, stderr=output, **options)
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)


def listener(proc):
    listing = subprocess.run(["lsof", "-nP", "-a", "-p", str(proc.pid), "-iTCP", "-sTCP:LISTEN"],
                             capture_output=True, text=True).stdout.splitlines()[1:]
    if listing:
        assert len(listing) == 1 and "127.0.0.1:" in listing[0], listing
        return int(listing[0].split("127.0.0.1:")[1].split()[0])


def lifecycle(out):
    # Launch two copies from outside the checkout. Give both the same temporary HOME.
    home = out / "Home"
    home.mkdir()
    folder = home / "Library/Application Support" / NAME
    bundle = out / BUNDLE.name
    executable = bundle / "Contents/MacOS" / NAME
    timings = {}
    env = dict(os.environ, HOME=str(home), PATH="/usr/bin:/bin:/usr/sbin:/sbin")
    log = out / "lifecycle.log"
    prior = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else BUNDLE
    shutil.copytree(prior, bundle, symlinks=True)
    with child([executable], out, log, env=env) as proc:
        for _ in range(300):
            if (folder / ".running").exists():
                break
            sleep(.01)
        assert (folder / ".running").exists()
        proc.kill()
    assert not list(folder.glob("*.sqlite3"))
    prepare_samples(folder)
    for launch in ("recovery", "warm", "replacement"):
        if launch == "replacement":
            bundle.rename(out / "previous.app")
            shutil.copytree(BUNDLE, bundle, symlinks=True)
        start = monotonic()
        with child([executable], out, log, env=env) as proc:
            for _ in range(120):
                assert proc.poll() is None, log.read_text()
                port = listener(proc)
                if port and health(port):
                    break
                sleep(.1)
            else:
                raise AssertionError(log.read_text())
            timings[launch] = round(monotonic() - start, 3)
            assert port != 5001 and health(5001)
            if launch == "replacement":
                with closing(HTTPConnection("127.0.0.1", port, timeout=2)) as conn:
                    conn.request("GET", "/")
                    assert conn.getresponse().status == 403
            files = sorted(folder.glob("*.sqlite3"))
            assert len(files) == 2
            hashes = [sha256(f.read_bytes()).hexdigest() for f in files]
            if launch == "recovery":
                initial = hashes
                with child([executable], out, log, env=env) as duplicate:
                    sleep(2)
                    assert duplicate.poll() is None and not listener(duplicate)
                    assert health(port)
            assert hashes == initial
        assert not health(port)
    timings["hashes"] = initial
    (out / "lifecycle.json").write_text(json.dumps(timings, indent=2))
    print("Lifecycle passed. Seconds to HTTP health", timings, flush=True)


def run():
    out = Path(tempfile.mkdtemp(prefix="lt-preview-", dir="/tmp")).resolve()
    print("Artifacts", out, flush=True)
    with (BUNDLE / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    assert info["CFBundleVersion"] == str(BUILD)
    assert info["CFBundleShortVersionString"] == RELEASE.partition("-")[0]
    # Never fall back to a pre-existing server on the daily port.
    with socket.socket() as check:
        check.bind(("127.0.0.1", 5001))
    reference = out / "reference"
    reference.mkdir()
    for name in ("app", "migrations"):
        shutil.copytree(ROOT / name, reference / name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "run.sh", reference)
    (reference / ".venv").symlink_to(ROOT / ".venv")
    (reference / "instance").mkdir()
    prepare_samples(reference / "instance")
    with child(["./run.sh"], reference, out / "shell.log") as server:
        for _ in range(60):
            if health(5001):
                break
            sleep(.1)
        assert listener(server) == 5001
        log = out / "launch.log"
        start = monotonic()
        subprocess.run(["open", "-n", "-W", "--stdout", log, "--stderr", out / "launch.err",
                        BUNDLE, "--args", "--verify"], timeout=210, check=True)
        evidence = Path(log.read_text().splitlines()[0].removeprefix("Evidence: "))
        print("Native evidence", evidence, flush=True)
        checks = json.loads((evidence / "checks.json").read_text())
        assert checks.get("passed") and "failed" not in checks, log.read_text()
        assert checks["display_version"] == DISPLAY_VERSION
        assert checks["backup_build"] == info["CFBundleVersion"]
        assert checks["same_build_preserved"]
        print("Verified chooser, title, bundle and backup marker", DISPLAY_VERSION)
        # Inspect only disposable files after Launch Services confirms exit.
        from desktop.backups import metadata
        import sqlite3
        data = evidence / "Preview data"
        latest = data / "automatic-backups/Imported.sqlite3/latest.zip"
        final = metadata(latest, True)["digest"]
        with closing(sqlite3.connect(data / "Imported.sqlite3")) as source:
            with closing(sqlite3.connect(out / "after-quit.sqlite3")) as copy:
                source.backup(copy)
        assert final != checks["pending_at_quit"]
        assert final == sha256((out / "after-quit.sqlite3").read_bytes()).hexdigest()
        (out / "quit-check.json").write_text(json.dumps({"verified_latest": final}))
        print("Queued edit verified after Command-Q")
        assert not health(int(checks["origin"].rsplit(":", 1)[-1]))
        assert health(5001)
        # Verify the native print job produced text through the last section.
        from Foundation import NSURL
        from Quartz import PDFDocument
        doc = PDFDocument.alloc().initWithURL_(NSURL.fileURLWithPath_(str(evidence / "report.pdf")))
        assert 1 < doc.pageCount() < 60
        assert "Inputs and calculation" in doc.string() and "Starting source mix" in doc.string()
        print("Printed retirement report", doc.pageCount(), "pages")
        print("Launch Services through Command-Q", round(monotonic() - start, 2), "s")
        subprocess.run(["node", ROOT / "tests/web_preview_browser.cjs", evidence,
                        "http://127.0.0.1:5001"], timeout=90, check=True)
        lifecycle(out)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", BUNDLE], check=True)
    assert not any(BUNDLE.rglob("*.sqlite3"))
    assert not any(BUNDLE.rglob("instance"))
    assert len(list((BUNDLE / "Contents/Resources/migrations/versions").glob("*.py"))) == 22
    print("Mac beta acceptance passed.")


if __name__ == "__main__":
    run()
