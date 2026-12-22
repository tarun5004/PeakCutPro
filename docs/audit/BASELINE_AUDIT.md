# PeakCutPro V2 baseline audit

## Scope and reproducibility

Application/test baseline: existing Studio commit `ddd809de989dbfb1b0370a093f85e20c5a848ab5`.
V2 documentation was then added on the branch now named `codex/peakcutpro-v2`; no application source was changed during this baseline.
The installed checkout and earlier Studio worktree were separately inspected and retained. Port8765 refused
connection at initial inspection; no running-user-workload throughput or live-provider quality is inferred.
Raw command output and source comparisons are retained in ignored `.superpowers/v2-audit/`.

## Verified environment

- Windows, Python3.12.10, four logical CPUs, 7.705GiB reported RAM.
- Installed relevant versions match requirements: FastAPI0.162.5, httpx0.28.1, NumPy2.2.6,
  SQLAlchemy2.0.57, sherpa-onnx2.0.1, Uvicorn0.54.0, yt-dlp2026.10.26. `pip check`: no broken requirements.
- FFmpeg9.1 is available. Docker daemon answered version29.9.2; that is not a container build/smoke pass.
- faster-whisper/CTranslate2 are absent from the installed environment. Do not mutate the installed environment
  to benchmark a new optional backend.
- Host available RAM during regression was about1.07GB; C: free space about5.07GB decimal at one sample
  (about4.71GiB at another). Both filesystem drives reported resolve to this same physical space.
- Three-second test-server sample while the suite ran: working set98.10MiB, private173.43MiB,
  normalized CPU0.13%. This is a light control-plane observation during tests, not peak video/ASR memory,
  a controlled idle benchmark, or evidence of processing cost/speed.

## Current architecture

```mermaid
flowchart LR
  Browser[Dashboard and Studio plain JS] --> Gate[FastAPI auth and body gates]
  Gate --> Jobs[Legacy jobs and fair in-process queue]
  Gate --> Editor[Owned revisioned Studio project API]
  Gate --> Accounts[Auth OAuth publishing configuration]
  Accounts --> SQL[(SQLAlchemy SQLite or PostgreSQL)]
  Jobs --> Ingest[yt-dlp and FFmpeg ingestion]
  Ingest --> ASR[YouTube transcript or local English Arabic ASR]
  ASR --> Brain[LLM selection and metadata]
  Brain --> Render[Clip render and optional audio review]
  Editor --> Tasks[Studio snapshot task worker]
  Tasks --> ASR
  Tasks --> StudioRender[Bounded Studio FFmpeg renderer]
  Jobs --> Files[(Owner JSON and local media)]
  Editor --> Files
  Tasks --> Files
  Render --> Publish[Review or configured posting]
```

SQL currently stores users/sessions/usage and related records, not the full processing queue. Legacy jobs use
owner JSON, in-memory caches and a fair queue. Studio has its own project/task JSON and worker. The separate
recorder process is real; it is not a general independently claimable video worker.

## Lifecycle, intelligence and UI findings

| Area | Existing verified behavior | Gap / consequence |
|---|---|---|
| Legacy jobs | Progressive blocks, words.json, done_blocks and clip state support partial resume | Ingest/audio can repeat; no SQL claim, worker lease/fence or global idempotency |
| Expensive calls | Usage tracking, selected-clip caption caches, Studio explicit single attempt/cancel | No job monetary/request budget, owner/version response cache or durable uncertain-attempt handling |
| Discovery | Fifteen-minute transcript windows, loudness/chat hints, overlap rejection and sentence snapping | Gaming prompt/categories; no universal classifier, silent-event shortlist or component scoring |
| Languages | Existing English/Arabic and optional remote recognition; native YouTube captions can be borrowed | Unsupported languages fall back to English in multiple places; Hindi/Hinglish local recognition unimplemented |
| Metadata | One title/description/tag suggestion; rewrite does not render again | Three alternatives, explicit metadata language, thumbnail text and rationale missing |
| Studio | Owned copies, strict schema, revisions, snapshots, conflict/draft recovery, timeline/captions/audio/text/export | Upload does not run automatic selection; imports copy rendered pixels without original transcript/scores |
| Cross-process state | Per-process caches and ctx.bump notifications | Independent workers require durable read/sync, serializable tasks and crash-safe claims |

The main AI is a configured general model receiving instructions; no project-specific weight-training pipeline
was found. Existing scores are generated judgements, not calibrated retention or guaranteed virality.

## Security, media and storage findings

- Existing Gate enforces host/origin/session/ownership and bounded request bodies. Studio validates owned asset
  references, normalized crops, timestamps, revisions and paths. These are foundations to retain.
- Legacy probe/extract/render do not consistently apply Studio's direct-demuxer/protocol allowlist. Uploaded
  hostile manifests and external/local references need targeted regression coverage before cloud exposure.
- URL admission checks allowed domains and HTTP schemes. Resolved private addresses, redirects and downstream
  yt-dlp/thumbnail requests need a full egress policy; this audit does not claim a validated SSRF exploit.
- Legacy quotas are measurements rather than shared reservations; Studio admission has bounded intake leases.
  Multiple processes need a shared storage/resource policy and publication fencing.
- Repeated segment encoding is deliberate and protects Studio timing, crop, subtitle and audio correctness.
  Optimize only after real comparisons; unfiltered stream copying is not a substitute for filtered exports.
- Source copies decouple Studio from legacy cleanup. Storage abstraction/dedup require explicit references and
  materialization, not deletion of apparently duplicate files. Existing cleanup is not permission for user-data deletion.
- Required licence/trademark notices and social OAuth configuration remain intact.
- Public OSV batch screening covered22 known public installed dependencies. Pillow11.3.0 returned advisory
  matches; sampled current records explicitly list11.3.0 as affected and13.0.0 as fixed (for example
  GHSA-22hg-r758-rrw9 and GHSA-xvh5-g6gv-559v). This is advisory applicability evidence, not an exploit test
  or a claim that every listed advisory is independently triaged. Other packages had no batch match at this
  observation, which is not proof of absence of vulnerabilities. A patched Pillow upgrade requires isolated
  compatibility testing; PyPI metadata says13.0.0 requires Python3.11+, so retain an explicit older-Python
  compatibility/migration decision rather than silently changing support.

Sources: https://api.osv.dev/v1/vulns/GHSA-22hg-r758-rrw9 ,
https://api.osv.dev/v1/vulns/GHSA-xvh5-g6gv-559v , https://pypi.org/pypi/Pillow/json .

## Deployment findings

Existing Compose already supports PostgreSQL, persistent volumes, optional Caddy/HTTPS, resource settings and
a recorder. It requires configuration/secrets and does not satisfy the new minimal budget SQLite profile by
itself. The current container lacks a non-root USER. `/healthz` is not ASR/storage/worker readiness. General
durable workers, on-demand activation, migrations, reference-aware backup/restore and CI remain work items.
No cloud resource, container build, paid-provider benchmark or deployment was executed for this audit.

## Test baseline

Command: installed Python interpreter running `python tests/run.py` from this V2 worktree with installed-model
environment override removed, remote ASR disabled, and no local `.env`. The runner sets temporary data,
fake/no-key AI, disables model fetching/update checks and starts an isolated server on8799.

**Status: completed, exit1.** The final failure summary names only the ASR-worker memory-recovery test group.
Its mocked decoder is never reached because the fixture has no installed language model; `/decode` correctly
returns409 and the test then indexes a missing `pieces` field. A focused reproduction confirmed409 without a
readiness fixture and200 with mocked readiness. Repair the test fixture and retain missing-model guard coverage;
do not relax production readiness. Other groups, including Studio and Node lifecycle checks, completed without
another reported failing group. This is not a full green suite. TestClient/httpx deprecation and invalid-escape
SyntaxWarnings were observed. The complete log and parsed group summary are retained for comparison.

## Priorities

### Follow-up after selected upstream ports

The isolated ASR readiness fixture was repaired in af4f0b1/6c92dd4; production readiness was retained.
The post-port full runner completed with one different failure: the synthetic facecam test's positive
face-containment case. A subsequent isolated `tests/test_facecam_ai.py` run passed all eight checks without
source changes. Treat this as an unresolved intermittent regression/environment interaction, not a green
full suite or an established root cause. That full run started at4542faf while small fixture/diagnostic
fixes landed, so it was also not a frozen final-revision acceptance run.

The pure content-profile helper and its eight focused tests are implemented separately; caller integration
and multilingual recognition acceptance are still pending. The new optional dependency evaluation environment
is at `C:\pcstudio\.venv`; it is distinct from the installed application's environment and data.

1. Finish and preserve fresh baseline and the pinned source-level upstream matrix.
2. Add universal strategies and explicit language/provider capability validation before broad prompt changes.
3. Add cached staged analysis and grounded metadata without removing source context.
4. Add durable leased processing and usage/uncertain-attempt budgets before claiming independent/cloud workers.
5. Integrate Studio through original-source timestamps; verify output, ownership, crash/cancel/retry and deployment.

No phase is declared production-ready by this audit. Actual category quality, multilingual recognition,
per-video performance, cost and deployment verification remain acceptance requirements.
