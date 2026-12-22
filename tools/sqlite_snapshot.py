"""Make a checked SQLite copy to a new path, including committed WAL data."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
from time import monotonic
from uuid import uuid4


def snapshot(source, destination, *, timeout=120):
    source = Path(source).resolve(strict=True)
    destination = Path(destination).absolute()
    if not source.is_file() or not destination.parent.is_dir():
        raise ValueError("Choose an existing database and an existing destination directory.")
    if os.path.lexists(destination):
        raise FileExistsError("The destination already exists. Choose a new database path.")
    temporary = destination.with_name(f".peakcut-snapshot-{uuid4().hex}.partial")
    deadline = monotonic() + timeout

    def progress(_status, _remaining, _total):
        if monotonic() > deadline:
            raise TimeoutError("SQLite snapshot did not finish in time.")

    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(temporary)) as copied:
                original.backup(copied, pages=128, sleep=.1, progress=progress)
                if copied.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                    raise sqlite3.DatabaseError("The snapshot could not be made self-contained.")
                if copied.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise sqlite3.DatabaseError("The snapshot failed SQLite integrity_check.")
        # Publish atomically. A concurrent backup cannot replace the winner.
        os.link(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(f"Verified SQLite copy saved at {snapshot(args.source, args.destination)}")


if __name__ == "__main__":
    main()
