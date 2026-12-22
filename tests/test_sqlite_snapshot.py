import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import sqlite_snapshot


class SQLiteSnapshotTests(unittest.TestCase):
    def test_snapshot_includes_committed_wal_and_never_overwrites_restore(self):
        with tempfile.TemporaryDirectory(prefix="pc-backup-") as directory:
            root = Path(directory)
            source, backup, restored = (root / name for name in ("app.db", "backup.db", "restore.db"))
            connection = sqlite3.connect(source)
            try:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("CREATE TABLE projects (name TEXT)")
                connection.execute("INSERT INTO projects VALUES ('before backup')")
                connection.commit()
                sqlite_snapshot.snapshot(source, backup)
                connection.execute("INSERT INTO projects VALUES ('after backup')")
                connection.commit()
                sqlite_snapshot.snapshot(backup, restored)
                view = sqlite3.connect(restored)
                try:
                    self.assertEqual(view.execute("SELECT name FROM projects").fetchall(), [("before backup",)])
                finally:
                    view.close()
                before = restored.read_bytes()
                with self.assertRaises(FileExistsError):
                    sqlite_snapshot.snapshot(source, restored)
                self.assertEqual(restored.read_bytes(), before)
            finally:
                connection.close()


if __name__ == "__main__":
    unittest.main()
