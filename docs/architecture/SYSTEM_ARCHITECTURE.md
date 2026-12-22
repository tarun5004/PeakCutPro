# PeakCutPro V2 architecture and implementation contracts

Status: additive design derived from the M0 source audit. A module/contract below is planned until its milestone
has implementation and verification evidence in `docs/IMPLEMENTATION_PLAN.md`. Current architecture is recorded
separately in `docs/audit/BASELINE_AUDIT.md`.

## Decisions

Keep Python/FastAPI, existing auth/OAuth, SQLAlchemy, local media, FFmpeg and plain JavaScript. Preserve both
legacy jobs and revisioned Studio projects. Introduce operation interfaces at actual boundaries; do not rewrite
the monolith or add Redis, Kubernetes, vector infrastructure or an agent framework. Default to one heavy worker.

Use additive schemas and explicit versioned snapshots. New profile/model/scoring settings cannot silently alter
an already queued job. Existing completed jobs retain their outputs. The new engine must either complete all
required stages or explain a budget/capability/resource stop; silently dropping required work is not optimization.

```mermaid
flowchart TB
  UI[Existing dashboard and Studio] --> API[Auth and owner-scoped API]
  API --> Projects[Revisioned projects and immutable task snapshots]
  API --> Repo[Durable processing repository]
  Repo --> DB[(SQLite single node or PostgreSQL)]
  Worker[Embedded or separately executable worker] --> Repo
  Worker --> Ingest[Validated ingestion and probe]
  Ingest --> Speech[Language-aware speech adapter]
  Speech --> Candidates[Content strategies and cheap candidate signals]
  Candidates --> Inference[Bounded cached AI operations]
  Inference --> Rank[Components context checks and reranking]
  Rank --> Render[Existing bounded renderers]
  Rank --> Metadata[Grounded publishing suggestions]
  Projects --> Render
  Worker --> Store[Owned artifact materialization and manifests]
  Store --> Local[(Local filesystem)]
  Store -. optional .-> Objects[(S3-compatible storage)]
  Repo --> Usage[Measured usage and explicit cost estimates]
```

## Responsibilities and contracts

| Module | Responsibility / boundary |
|---|---|
| Existing server/editor APIs | Authenticate, authorize, validate bounded requests, return task IDs; no long media work in handlers |
| `content_profiles.py` | Configuration-driven strategies, cheap classifier, manual override and immutable resolved-profile snapshot |
| `speech.py` | Lazy optional multilingual recognition plus existing English/Arabic adapter; normalized timestamped transcript |
| `analysis.py` | Pure candidate generation/filtering, component scores, context/boundary validation and deduplication |
| `inference.py` | Owner/version operation cache, request/token budgets, model routing, deadline and uncertain-attempt policy |
| Processing repository | Idempotent creation, atomic claims/leases/fences, checkpoints, cancellation and durable public status |
| `worker.py` | Explicit worker role, heartbeat, bounded execution, graceful shutdown and serializable dispatch |
| Artifact boundary | Opaque owner references, atomic staging/materialization/stat, quota/retention/reference policy; optional S3 |
| Existing brain/AI | Provider transport and legacy compatibility; new operations use explicit bounded contracts |
| Existing renderers | Validated cuts/crop/caption/audio; retain timing, cancellation and output verification |

New module names are verified against existing responsibilities; `profiles.py` already means public-channel
scraping and must not be replaced by content profiles. Exact durable-repository/storage names are expanded
with their task before M4 to avoid introducing unused abstractions during M1.

## M1 content and speech LLD

`content_profiles.py` owns nine IDs: `gaming`, `podcast`, `lecture`, `spiritual`, `music`, `sports`,
`entertainment`, `news`, `general`. Each has a version, label, selection/context/metadata instructions,
preferred duration bounds, signal preferences and weights for `hook,relevance,context,clarity,value,audio,visual,boundary`.
Weights must be finite, nonnegative, nonzero in total and normalized. Configuration is trusted deployment JSON;
request bodies may choose an ID/validated overrides, never a filesystem path or arbitrary instructions.

Public helpers: `classify(title, transcript, *, threshold=0.65)` returns ranked evidence and heuristic confidence;
`resolve_profile(requested, classification)` returns a fresh immutable/reserializable snapshot with requested,
resolved, source, confidence and version. Valid manual selection wins. Unknown IDs reject. Auto below threshold
resolves general. A heuristic score is not a calibrated probability or content-quality guarantee.

`speech.py` exposes a typed `TranscriptionRequest` and `transcribe_audio(pcm_16k_mono, request,
on_progress=None, check_cancel=None) -> TranscriptResult`. Request fields include provider, model/revision,
language (`auto,en,ar,hi,hinglish`), CPU/device policy and explicit fallback policy. Result includes words `{w,s,e}`,
detected language/confidence, timestamp quality, provider/model/revision, duration, elapsed time and warnings.
Hinglish selects a mixed-language policy, not a fabricated ISO language code. Finite word times must remain
ordered and within input duration; segment-only results are labelled rather than represented as exact words.

Legacy provider delegates to existing `transcribe.transcribe` for supported English/Arabic. Optional
faster-whisper is imported only on use, with bounded CPU threads, one model at a time and no startup fetch.
Preparation/download is explicit and capacity-checked. Unknown/unavailable language/provider must produce an
actionable error or explicit supported fallback; never silently substitute English. Capabilities are data for
the API/UI. Model/provider fallback is bounded, cancellation-aware and cannot erase the requested language.

Transcript caching is owner-scoped and includes audio digest, provider/package/model revision, requested/detected
language policy, timing/schema version and relevant configuration. Cache only validated successful results.
New speech models do not replace the existing registry or trigger a download on an ordinary import/health check.

## Deployment and migration boundaries

Profile A retains local SQLite/media and the existing local command. Profile B adds API/worker roles to a shared
image and persistent volumes, finite budgets and configured HTTPS/auth. Profile C requires a durable external
database/queue-equivalent, object materialization, event activation and provider-specific runtime constraints.
Do not share SQLite across independently scaled hosts or claim Profile C from a static YAML file.

Migration is additive and idempotent: schema version plus durable import markers retain original JSON/media;
new stage results reference immutable content/config versions. Every asynchronous publication must validate
owner, live lease/fence, cancellation and expected project revision where applicable. Legacy local behavior
remains testable throughout the migration. Rollback must not restore an old DB over active WAL files.

Current machine constraints require capacity checks before optional environments/models/images: only one C:
filesystem was found, about4.7GiB free during baseline, and limited available RAM. These observations do not
authorize deleting files, changing another application's resources or reducing required quality invisibly.
