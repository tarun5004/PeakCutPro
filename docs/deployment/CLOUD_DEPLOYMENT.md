# Deployment profiles

| Profile | Runtime and storage | Current verification |
|---|---|---|
| Local workstation | Python process, SQLite and local files | Windows fixture review and focused tests. |
| Single server | Existing PostgreSQL/Caddy Compose, or a private local Compose app with SQLite | The private Compose configuration validates. Container build and smoke are pending. |
| On-demand | Long-running container tasks, shared durable queue, database and private object storage | Design only. Wait for separate worker ownership, durable leases and object storage integration. |

For a **new private review installation** with adequate disk space, run from the repository:

```powershell
docker compose -p peakcut-local-review -f deploy/compose.local.yml config --quiet
docker compose -p peakcut-local-review -f deploy/compose.local.yml up -d --build
```

Open [the local dashboard](http://127.0.0.1:8767/app). The profile binds to loopback, starts with a separate
named volume, runs as UID 10001, and defaults to a two-CPU ceiling and a 4 GiB memory
limit. Model preparation can require a download. `/healthz` checks the running app and database.
`/readyz` checks database, media tools and storage admission and reports whether ASR and AI are configured.
Configuration flags do not test a paid credential or the reachability of a remote ASR server.

The existing public Compose stack still requires its own `.env`, database password, domain and HTTPS proxy.
Set `PEAKCUT_ACCOUNTS=1` for public access. Use a trusted edge and enforce outbound restrictions for the
downloader and worker. Application URL admission checks the initial link. Downloader redirects and CDN
traffic need a deployment-level egress policy. Keep private ASR and database listeners off the public internet.

Configure YouTube OAuth with the exact public origin and `/oauth/youtube/callback`. Preserve the old
client while testing a new origin. Review [backup and recovery](BACKUP_AND_RECOVERY.md) before switching.
The existing volumes may be owned by root. Use a fresh volume for the non-root profile and verify a
restore there before switching. Keep the existing volume and image available for rollback.
