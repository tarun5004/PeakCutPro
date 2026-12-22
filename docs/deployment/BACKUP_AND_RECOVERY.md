# Backup and recovery

1. Record the application commit or image, Python version, effective data root, model directory, database
   type and configured external volumes. Identify settings and OAuth files without copying them into Git.
2. Pause incoming requests and scheduled publishing. Drain active jobs, Studio tasks and live recordings.
   The loopback `/healthz` response exposes activity counts. Once idle, stop writers before making a
   filesystem snapshot. Copy media folders, project JSON, candidate checkpoints, `.env`, storage settings
   and required secret files to a new private backup location. Protect the destination with restricted access.
3. For SQLite, `python tools/sqlite_snapshot.py <live-database> <new-backup-file>` reads committed WAL
   changes via SQLite's backup API, validates the result and publishes the copy on filesystems supporting
   hard links. The same command can restore a backup to a **new** database file. Preserve WAL and SHM with
   an offline cold copy when using filesystem-only backup. For PostgreSQL,
   take a `pg_dump --format=custom` archive. List it with `pg_restore --list` before proceeding. Keep the
   media snapshot and database from the same maintenance window.
4. Restore into **new directories and a new database**. Start the recorded app revision on a spare loopback
   port with publishing and recording disabled, and with inert test credentials. Verify project counts,
   original sources, clip previews, one Studio export and timestamps. Compare checksums for important media.
5. Before updating the installed app, hold on to the working backup and previous image. If an update fails,
   stop its writers and point the previous revision at a fresh restore of the pre-update backup. A restore
   over a running database or active WAL is unsafe. Keep both copies until the owner accepts the restored state.

The current project uses additive database initialization for existing tables and owner-scoped local media.
Full restore rehearsal, new container startup and a shared object-storage migration are still pending.
