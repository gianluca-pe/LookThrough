"""Bounded, verified Mac backups. Never rotate the chooser's recovery files."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from threading import RLock
from uuid import uuid4
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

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
    try:
        with ZipFile(path) as archive:
            info = json.loads(archive.comment)
            if not isinstance(info, dict) or not isinstance(info.get("time"), str):
                raise BadZipFile("Missing backup timestamp")
            datetime.fromisoformat(info["time"])
            digest = info.get("digest")
            if not isinstance(digest, str) or len(digest) != 64 or len(bytes.fromhex(digest)) != 32:
                raise BadZipFile("Invalid backup checksum")
            member = archive.getinfo("Portfolio.sqlite3")
            if member.flag_bits & 1 or member.compress_type not in (ZIP_DEFLATED, ZIP_STORED):
                raise BadZipFile("Unexpected backup encoding")
            if verify:
                with archive.open(member) as data:
                    if file_digest(data, "sha256").hexdigest() != digest:
                        raise BadZipFile("Archive verification failed")
            return info
    except (ValueError, KeyError, EOFError, zlib.error) as error:
        # Permission, device and other I/O errors must never be classified as corruption.
        raise BadZipFile("Invalid backup data") from error


def history_slot(path, *, verify=True):
    """Preserve a damaged ZIP before allowing its normal slot to be reused."""
    if path.is_symlink():
        raise OSError("Linked archive")
    try:
        return metadata(path, verify)
    except FileNotFoundError:
        return None
    except BadZipFile:
        damaged = directory(path.parent / "damaged")
        # A same-volume rename needs no additional space for the broken data.
        path.rename(damaged / f"{path.stem}-{uuid4().hex}.zip")
        return None


def snapshot(source, folder, now, old):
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
        if old is None and latest.exists():
            # Keep the failed bytes without removing Latest before atomic replacement.
            # A retry after a failed replace reuses the same hard link.
            damaged = directory(folder / "damaged")
            retained = damaged / f"latest-{fingerprint(latest)}.zip"
            if retained.is_symlink():
                raise OSError("Linked recovery file")
            if not retained.exists():
                os.link(latest, retained, follow_symlinks=False)
            elif fingerprint(retained) != fingerprint(latest):
                raise OSError("Recovery file changed")
        if old and datetime.fromisoformat(old["time"]).date() < now.date():
            previous_info = history_slot(previous)
            if previous_info:
                candidate = datetime.fromisoformat(previous_info["time"]).date()
                weekly_info = history_slot(weekly)
                if not weekly_info or (candidate - datetime.fromisoformat(weekly_info["time"]).date()).days >= 7:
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
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Backup")
        self.seen = {}
        self.errors = {}
        self.preference = root / ".backup-destination"
        self.opened = set()

    def close(self):
        self.worker.shutdown(wait=True)

    def flush(self):
        self.worker.submit(lambda: None).result()

    def opening_check(self, path):
        # Finish Before app update before any request can edit this database.
        self.schedule(path).result()

    def schedule(self, path):
        # Read the stamp when this task starts. A POST during compression gets
        # another turn, while already captured stamps skip redundant work.
        return self.worker.submit(self.check, path)

    def change_location(self, destination):
        return self.worker.submit(self.configure, destination)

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
            return not self.errors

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
                try:
                    old = metadata(latest, True)
                except FileNotFoundError:
                    old = None
                except BadZipFile:
                    problem = "Latest backup is damaged. Check space and folder permissions, then reopen Settings to retry recovery."
                    old = None
                if not unchanged or old is None:
                    snapshot(path, folder, self.clock(), old)
                if prior != self.build:
                    if prior is not None:
                        history_slot(folder / "before.zip")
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
        return self.worker.submit(self._status, path).result()

    def _status(self, path):
        with self.lock:
            self.check(path, verify=True)
            rows = []
            problem = self.errors.get(path)
            try:
                folder = self.folder(path)
                for slot, label in SLOTS.items():
                    archive = folder / (slot + ".zip")
                    if slot == "latest":
                        try:
                            info = metadata(archive, verify=bool(problem))
                        except (BadZipFile, FileNotFoundError):
                            problem = problem or "Latest backup unavailable. Reopen Settings to retry."
                            continue
                    else:
                        info = history_slot(archive, verify=False)
                    if info:
                        timestamp = datetime.fromisoformat(info["time"])
                        rows.append((label, timestamp.strftime("%d %b %Y, %H:%M"), archive.stat().st_size))
                damaged = folder / "damaged"
                if damaged.is_symlink():
                    raise OSError("Linked damaged folder")
                retained = [p.stat().st_size for p in damaged.glob("*.zip")
                            if not p.is_symlink() and p.is_file()]
                total = 0
                for name in ("automatic-backups", "import-backups", "upgrade-backups"):
                    parent = self.root / name
                    if parent.is_dir() and not parent.is_symlink():
                        total += sum(p.stat().st_size for p in parent.rglob("*")
                                     if not p.is_symlink() and p.is_file() and p.suffix in (".zip", ".sqlite3"))
                mirror = self.destination()
                return dict(rows=rows, total=total, error=problem, destination=mirror,
                            damaged_count=len(retained), damaged_bytes=sum(retained),
                            location=display_folder(mirror) if mirror else None,
                            verified=self.clock().strftime("%d %b %Y, %H:%M") if mirror and not problem else None)
            except Exception:
                return dict(rows=rows, error=problem or "Could not read backup details. Check the data folder.")
