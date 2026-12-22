# Durable job lifecycle

Current video jobs use JSON and in-process queues. V2 candidate judgment now keeps its own versioned
checkpoint per job and transcript block. The shared-worker contracts below are still planned.

States/stages: queued -> downloading -> transcribing -> classifying -> analyzing -> ranking -> rendering ->
generating_metadata -> completed. Failed/cancelled are terminal attempts; an explicit retry keeps completed,
valid stage artifacts and creates a new audited attempt. Paused/resource/budget states require a clear reason.

## Repository contract

- `create_or_get(owner, idempotency_key, input_digest, config_snapshot)` is unique by owner/key. A reused key with
  another digest/config is a conflict, not silent replacement.
- `claim(worker, now, lease_seconds)` transactionally returns one due job with a fencing generation.
- `renew(job, worker, fence, lease_seconds)` cannot resurrect an expired/reassigned claim.
- `checkpoint(job, fence, stage, input_digest, version, artifacts)` validates ownership, lease and cancellation;
  publication of durable artifact references and stage status is atomic where the store supports it.
- `request_cancel(owner, job)` is durable; workers check it before every new expensive/subprocess/provider step.
- `finish(job, fence, state)` rejects stale workers and cancelled publication.

A separate heartbeat protects long ASR/FFmpeg calls. Conservative initial lease is60seconds with10second renewal;
these defaults need crash/timeout tests and may be configured. Local SQLite transaction/CAS is appropriate for
one low-concurrency node; independently scaled workers require an appropriate external transactional store.

## Checkpoints and recovery

The implemented candidate checkpoint lives in the owned job directory. Before the capped model request it
reserves a job-specific budget slot and records intent. Once validated results are written, recovery can
reuse them when the input, strategy, prompt and model settings match. A pending intent without a final
result stops automatic replay. A process interruption may still repeat ingest, transcription or rendering
under legacy recovery.

The intent creation uses exclusive file creation for the block. Job budget reservation is coordinated
inside the application process. The implementation relies on the current single scheduler topology.
Cross-worker allocation and fencing need a transactional store before multiple processing instances share
the same queue. Keep candidate checkpoints with the media and job JSON in backups.

Persist validated probe/source, normalized audio, transcript blocks, classification/profile snapshot, candidate
analysis/ranking, each render and metadata. Reuse only when owner/content/config/model/prompt/stage versions and
artifact integrity match. Failed metadata must not repeat successful download/transcription/render.

Record paid operation intent before calling a provider. On crash with no definitive outcome, mark the attempt
uncertain and require explicit user retry if cost may have occurred. Exactly-once remote billing cannot be
promised without provider support. Retry transient failures with bounded attempts/deadline/backoff; cancellation,
invalid input, exhausted budgets and uncertain paid outcomes do not enter an unbounded automatic loop.

## Compatibility and failure handling

Preserve old JSON and original media during migration. Studio immutable snapshots, explicit export retry,
caption expected-revision checks and raw-draft conflict recovery remain contracts. Source-based generated clip
imports must map original timestamps exactly once and retain provenance; rendered imports keep their warning.

An independent API cannot rely solely on process-local job caches or ctx.bump counters. It must obtain durable
status/epochs from the repository. Dispatch payloads contain registered kinds and validated IDs/config, never
serialized closures, arbitrary Python names or client paths.

Tests must prove two competing claims, expired/stale fence rejection, heartbeat loss, every checkpoint restart,
duplicate input, cancellation during work, bounded retries, disk exhaustion, ownership and independent API sync.
Deployment readiness requires storage writability, required model capability and worker health, not just HTTP200.
