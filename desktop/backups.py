"""Bounded, verified Mac backups. Never rotate the chooser's recovery files."""
from contextlib import closing
from datetime import datetime
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from threading import RLock
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from app.services.local_databases import checked_path, fingerprint, inspect_database

SLOTS = {"latest": "Latest", "previous": "Previous day with changes",
         "weekly": "Weekly", "before": "Before app update"}


def directory(path):
    if path.is_symlink():
        raise OSError("Linked backup directory")
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def publish(source, target):
    """Stage on the destination volume. Never truncate a good copy in place."""
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "copy"
        with source.open("rb") as reader, staged.open("xb") as writer:
            shutil.copyfileobj(reader, writer)
            writer.flush()
            os.fsync(writer.fileno())
        if fingerprint(source) != fingerprint(staged):
            raise OSError("Copy verification failed")
        os.replace(staged, target)


def metadata(path, verify=False):
    if path.is_symlink():
        raise OSError("Linked archive")
    with ZipFile(path) as archive:
        info = json.loads(archive.comment)
        if verify:
            with archive.open("Portfolio.sqlite3") as data:
                if file_digest(data, "sha256").hexdigest() != info["digest"]:
                    raise OSError("Archive verification failed")
        return info


def snapshot(source, folder, now):
    # SQLite's online backup API captures a consistent image, including committed WAL.
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        image = Path(tmp) / "Portfolio.sqlite3"
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            with closing(sqlite3.connect(image)) as dest:
                def progress(status, left, total):
                    if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                        raise OSError("Database busy")
                db.backup(dest, pages=256, progress=progress)
        if inspect_database(image.parent, image.name).status not in {"ready", "empty"}:
            raise OSError("Invalid database copy")
        digest = fingerprint(image)
        latest = folder / "latest.zip"
        previous = folder / "previous.zip"
        weekly = folder / "weekly.zip"
        old = metadata(latest, True) if latest.exists() else None
        if old and old["digest"] == digest:
            return
        staged = Path(tmp) / "new.zip"
        with staged.open("xb") as stream:
            with ZipFile(stream, "w", ZIP_DEFLATED, compresslevel=1) as archive:
                archive.write(image, image.name)
                archive.comment = json.dumps({"time": now.isoformat(), "digest": digest}).encode()
            stream.flush()
            os.fsync(stream.fileno())
        metadata(staged, True)
        if old and datetime.fromisoformat(old["time"]).date() < now.date():
            if previous.exists():
                candidate = datetime.fromisoformat(metadata(previous, True)["time"]).date()
                if not weekly.exists() or (candidate - datetime.fromisoformat(metadata(weekly)["time"]).date()).days >= 7:
                    publish(previous, weekly)
            publish(latest, previous)
        os.replace(staged, latest)


def display_folder(mirror):
    folder = mirror.parent
    cloud = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs"
    if folder.is_relative_to(cloud):
        return " → ".join(("iCloud Drive", *folder.relative_to(cloud).parts))
    return str(folder)


class Backups:
    def __init__(self, root, build, clock=datetime.now):
        self.root = root
        self.build = build
        self.clock = clock
        self.lock = RLock()
        self.seen = {}
        self.errors = {}
        self.preference = root / ".backup-destination"
        self.opened = set()

    def folder(self, path):
        parent = directory(self.root / "automatic-backups")
        return directory(parent / path.name)

    def configure(self, destination):
        with self.lock:
            if destination is None:
                self.preference.unlink(missing_ok=True)
            else:
                destination = destination.resolve(strict=True)
                if destination.is_relative_to(self.root.resolve()):
                    raise ValueError("Choose a folder outside the LookThrough data folder.")
                # A unique subdirectory avoids collisions with other Macs.
                mirror = destination / ("LookThrough-" + uuid4().hex[:12])
                mirror.mkdir(mode=0o700)
                with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                    setting = Path(tmp) / "location"
                    setting.write_text(str(mirror))
                    os.replace(setting, self.preference)
            self.seen.clear()
            for path in list(self.opened):
                self.check(path)

    def destination(self):
        if self.preference.is_symlink():
            raise OSError("Linked preference")
        return Path(self.preference.read_text()) if self.preference.exists() else None

    def check(self, path, *, verify=False):
        with self.lock:
            self.opened.add(path)
            problem = "Automatic backup failed. Check disk space and permissions, then reopen Settings."
            try:
                checked_path(self.root, path.name)
                def stamp():
                    return tuple((p.stat().st_mtime_ns, p.stat().st_size, p.stat().st_ino)
                                 for p in (path, Path(str(path) + "-wal")) if p.exists())
                version = stamp()
                folder = self.folder(path)
                latest = folder / "latest.zip"
                unchanged = self.seen.get(path) == version and latest.is_file()
                if unchanged and not verify:
                    return
                marker = folder / "build"
                prior = marker.read_text() if marker.is_file() else None
                # Capture before the first write under a different app build.
                if unchanged:
                    metadata(latest, True)
                else:
                    snapshot(path, folder, self.clock())
                if prior != self.build:
                    if prior is not None:
                        publish(latest, folder / "before.zip")
                    with tempfile.TemporaryDirectory(dir=folder) as tmp:
                        staged = Path(tmp) / "build"
                        staged.write_text(self.build)
                        os.replace(staged, marker)
                problem = "Local backup saved. Additional copy unavailable. Reconnect the folder and reopen Settings."
                mirror = self.destination()
                if mirror:
                    if mirror.is_symlink() or not mirror.is_dir():
                        raise OSError("Destination offline")
                    target = mirror / (path.name + ".zip")
                    if target.is_symlink() or not target.exists() or fingerprint(target) != fingerprint(latest):
                        publish(latest, target)
                self.errors.pop(path, None)
                self.seen[path] = version
            except Exception:
                # A backup failure must not turn a committed edit into a failed request.
                self.seen.pop(path, None)
                self.errors[path] = problem

    def status(self, path):
        with self.lock:
            self.check(path, verify=True)
            rows = []
            problem = self.errors.get(path)
            try:
                folder = self.folder(path)
                for slot, label in SLOTS.items():
                    archive = folder / (slot + ".zip")
                    if archive.exists():
                        timestamp = datetime.fromisoformat(metadata(archive)["time"])
                        rows.append((label, timestamp.strftime("%d %b %Y, %H:%M"), archive.stat().st_size))
                total = 0
                for name in ("automatic-backups", "import-backups", "upgrade-backups"):
                    parent = self.root / name
                    if parent.is_dir() and not parent.is_symlink():
                        total += sum(p.stat().st_size for p in parent.rglob("*")
                                     if not p.is_symlink() and p.is_file() and p.suffix in (".zip", ".sqlite3"))
                mirror = self.destination()
                return dict(rows=rows, total=total, error=problem, destination=mirror,
                            location=display_folder(mirror) if mirror else None,
                            verified=self.clock().strftime("%d %b %Y, %H:%M") if mirror and not problem else None)
            except Exception:
                return dict(rows=rows, error=problem or "Could not read backup details. Check the data folder.")
