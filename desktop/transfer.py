"""Import a stopped installation's SQLite file, preserving the original bytes."""
from contextlib import closing
import os
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from app.services.local_databases import (
    DatabaseError, checked_path, fingerprint, identity, inspect_database,
    new_filename, read_connection,
)


def _copy(source, target):
    with source.open("rb") as reader, target.open("xb") as writer:
        os.fchmod(writer.fileno(), 0o600)
        shutil.copyfileobj(reader, writer)
        writer.flush()
        os.fsync(writer.fileno())


def _version(path):
    checked_path(path.parent, path.name)
    with closing(read_connection(path)):
        return identity(path), fingerprint(path)


def import_database(source: Path, folder: Path, stem: str):
    """Publish independent verified files, recovery first. Never overwrite."""
    if source.suffix.lower() == ".zip":
        from zipfile import ZipFile
        from desktop.backups import metadata
        with tempfile.TemporaryDirectory(prefix=".recover-", dir=folder) as stage:
            extracted = Path(stage) / "Portfolio.sqlite3"
            try:
                info = metadata(source)
                with ZipFile(source) as archive, archive.open(extracted.name) as reader:
                    with extracted.open("xb") as writer:
                        shutil.copyfileobj(reader, writer)
                if fingerprint(extracted) != info["digest"]:
                    raise ValueError("Invalid checksum")
            except Exception as error:
                raise DatabaseError("Could not verify this backup. Try another copy or check free space.") from error
            return import_database(extracted, folder, stem)
    name = new_filename(stem)
    if source.parent.resolve() == folder.resolve():
        raise DatabaseError("This file is already in the data folder. Open it in the chooser.")
    if any(p.name.casefold() == name.casefold() for p in folder.iterdir()):
        raise DatabaseError("That name is in use. Choose a different name.")
    backups = folder / "import-backups"
    if backups.is_symlink():
        raise DatabaseError("The import-backups folder cannot be a symbolic link.")
    original = _version(source)
    digest = original[1]
    with tempfile.TemporaryDirectory(prefix=".import-", dir=folder) as stage:
        working = Path(stage) / name
        recovery = Path(stage) / ".recovery"
        _copy(source, working)
        candidate = inspect_database(working.parent, name)
        if candidate.status not in {"ready", "empty", "upgrade"}:
            raise DatabaseError(candidate.reason)
        _copy(working, recovery)
        if (_version(source) != original or fingerprint(working) != digest
                or fingerprint(recovery) != digest):
            raise DatabaseError("The file changed or a copy failed verification. Close the source and retry.")
        backups.mkdir(mode=0o700, exist_ok=True)
        backup = backups / f"{working.stem}-{uuid4().hex}.sqlite3"
        os.link(recovery, backup)
        os.link(working, folder / name)
    return backup
