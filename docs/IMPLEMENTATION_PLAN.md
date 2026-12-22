# PeakCutPro V2 Implementation Plan

> Execute the user specification incrementally. The verbatim spec is authoritative; this file records work,
> acceptance evidence and unresolved dependencies. Read it at every continuation before changing code.

**Goal:** Complete the cost-first universal video workflow while preserving the existing PeakCutPro and Studio.
**Architecture:** Existing Python/FastAPI modular monolith, explicit processing interfaces and independently
executable bounded workers; persistent owner-scoped state. No new paid services or infrastructure by default.
**Tech stack:** Existing Python, FastAPI, SQLite/PostgreSQL, FFmpeg, plain browser JavaScript and existing LLM/ASR
integrations. Optional new ASR/storage adapters must remain optional and be benchmarked before recommendation.
**Spec:** [Exact user specification](requirements/PEAKCUTPRO_V2_SPEC.md).
**Spec SHA256:** `9E21FD1CE8E02AAC388A27EE87DC00780ECB75EC2EDD3164C5A716FEE353C2C4`.

## Global constraints

- Preserve user media/settings/keys/OAuth, existing English/Arabic recognition, Studio and legally required notices.
- No upstream commit-history imports, blind replacements, paid-provider tests, paid resources or GitHub pushes.
- User authorized small meaningful milestone commits; stage only owned implementation/docs/tests.
- Costs, quality, latency and readiness are claims requiring evidence. Separate fixtures/mocks, real media,
  actual providers, benchmarks, deployment smoke checks and estimates.
- No copyright-detection evasion or promise of claim immunity; publishing remains user-controlled.
- Never silently drop required functionality to meet cost targets, or mark blocked validation complete.

## Verified starting state

- Initially opened checkout was detached at `253cd9d`, with no local source changes.
- Existing Studio source was freshly verified clean at `ddd809d` on `feat/studio-workspace`.
- V2 branch `codex/peakcutpro-v2` starts from that existing Studio snapshot; no other checkout was moved or updated.
- Installed checkout was separately verified at `253cd9d`; HTTP port8765 refused connection at initial inspection.
- GitHub connector is not authenticated. Public upstream source audit uses public endpoints, without executing scripts.
- Previous test/benchmark claims are historical evidence only; fresh baseline is required below.

## Milestones

| Milestone | Phase coverage | Current state | Acceptance |
|---|---|---|---|
| M0 | 0,1; design for2,3 | Audit complete; known constraints recorded | Baseline/resource/lifecycle/source matrix and LLD committed42312ae; regression capacity exceptions documented |
| M1 | 5,6 | Live controls checked; quality open | Actual dashboard and Studio shell on port8766. Selected lecture and multilingual provider in the browser. Hindi/Hinglish benchmark quality remains inadequate. |
| M2 | 7,9,12 | Local implementation verified with fixtures | Staged shortlist, optional image evidence, transcript-bound ranking and three reviewable title alternatives. Real semantic quality and cross-block reranking remain open. |
| M3 | 8,10,16 | Partial | Bounded provider requests, durable candidate decisions, job timings and dated cost estimates. Broader quotas, durable transcript reuse and a measured encoding comparison remain open. |
| M4 | 2,3,4,11,14,17 | Partial | Candidate checkpoint guards, media admission, local Compose, readiness and SQLite recovery tooling. Independent worker, shared leases, object storage and container smoke remain open. |
| M5 | 13,15,18 | Local workflow verified with fixtures | Studio job submission, permission confirmation, source-based edits and real export exercised with fake provider/ASR responses. Real category and live browser acceptance remain open. |

## Phase acceptance ledger

| Phase | Requirement | State | Evidence / next check |
|---|---|---|---|
| 0 | Repository autopsy | Audited | docs/audit/BASELINE_AUDIT.md; actual baseline failures/resource observations preserved |
| 1 | Upstream source audit | Audited; selected ports tested | Pinned e1813d8f source matrix in docs/audit/UPSTREAM_SYNC.md; deferred imports explicit; no ancestry imported |
| 2 | Cost-first architecture | Partial | Existing monolith preserved. Bounded analysis separated into a module. Independent general worker remains open. |
| 3 | Three deployment profiles | Partial | Local non-root Compose validates. Existing single-server documented. On-demand worker and storage integration pending. |
| 4 | Durable jobs | Partial | Versioned candidate checkpoints, request intent and bounded reserve. Atomic job claim, shared leases, stage manifests and recovery beyond candidate decisions still pending. |
| 5 | Universal profiles | Implemented; category acceptance open | Nine strategies, job snapshots, nongaming prompts and controls; mocked integration verified, real category clipping quality unverified |
| 6 | Multilingual ASR | Implemented experimental path; quality acceptance open | Reviewed adapter and caller integration; real tiny/base explicit/auto observations show inadequate Hindi/Hinglish output |
| 7 | Staged multimodal candidates | Local fixture verified | Bounded clip evidence, real luma samples and JPEG extraction, one bounded simulated model batch. |
| 8 | Inference efficiency | Partial | Checkpoint reuse, candidate request allowance and provider output caps. Daily/monthly limits and broader cache and routing acceptance pending. |
| 9 | Content-aware scoring | Local fixture verified | Profile weights, available-evidence components, immutable spans and deduplication inside a block. Cross-block global ranking and representative quality pending. |
| 10 | Media optimization | Partial | One audio extraction per run and low-resolution analysis samples. Across-restart ingest reuse and video performance comparison pending. |
| 11 | Storage | Pending | Local/optional object adapter, quotas, safe retention and access |
| 12 | YouTube metadata | Local fixture verified | On-demand bundle requires three grounded suggestions and explicit selection, with no video rewrite. Automatic bundles for every clip and real language-quality evaluation remain open. |
| 13 | Studio | Local fixture verified | URL routing, owned upload queue, profile/language controls, original-trim import and real export. New live browser flow pending. |
| 14 | Security | Partial | Pillow13, explicit URL admission, direct-media subprocess constraints, ownership checks and non-root local container target. Downloader egress and complete production audit pending. |
| 15 | Rights/publishing | Partial | Permission confirmation gates the new Studio flow. Existing publishing controls remain in place. Broader rights review pending. |
| 16 | Cost visibility | Partial | Candidate tokens/requests and timing measurements plus priced monthly scenarios. GPU/network usage and shared monetary guardrails pending. |
| 17 | Deployment | Partial | Readiness, validated local Compose configuration, CI workflow and independently tested SQLite copy. Container startup, remote CI and complete restore rehearsal pending. |
| 18 | Evaluation | Partial | Synthetic video through real FFmpeg and Studio with fake providers; real licensed ASR separately. Representative category and paid-model quality remain open. |

## Review focus

Unknown content/language must choose explicit fallback rather than silently force gaming/English. Repeated,
cancelled or restarted work must not double spend paid stages or let another worker publish stale results.
Cache/storage keys must isolate owners and include content/config/model/prompt versions. Rights settings cannot
become a claim of legal clearance. Cleanup must preserve source media and all active references.

## Execution record

- [x] Read and byte-copy user spec; verify SHA256; write user-authorized persistent memory reference.
- [x] Inspect actual checkouts and preserve existing Studio as the V2 base.
- [x] Complete M0 baseline/upstream audits and write task-level LLD before implementation; retain actual failures and limits.
- [ ] Implement and verify M1–M5 incrementally; append commands/results/commit IDs after each.
- [ ] Run full end-to-end acceptance and publish an honest final report of completed/unverified work.

Do not infer completion from code presence. Full milestone tasks are expanded after the M0 audit identifies the
existing interfaces and exact gaps; pending work remains pending until its own evidence is recorded.

## Prior handoff before the manual review launch

M0 audit/source review is recorded. M1 implementation16ab22f/e7c74f6 and helper commits passed scoped
reviews; final branch review found one manual-launcher isolation issue, fixed/reviewed in f0d70b7. Fresh
Python3.12/Pillow13 focused checks:8 profile +15 speech adapter +12 processing +9 Studio route tests passed.
Inline index JavaScript syntax and the non-launch PowerShell fixture-isolation regression passed.

This is **not all-phase completion**. M1 quality/live acceptance remains open; M2–M5 implementation has not
started. M2 has a task-level plan only. The full default dependency-environment regression previously exited1
at real disk reserves; targeted temporary-fixture follow-ups passed with an explicit lower test-only reserve.
A final frozen whole-workflow run has not been accepted.

The assistant's direct isolated review-server launch was rejected by automatic approval review, with only
`blocked by policy` as its stated reason. No alternative server launch was attempted as a workaround. The
user's concrete manual step is `tools/start-v2-review.ps1`: syntax and pure fixture isolation were verified,
but server startup/browser behavior were not. It creates a fresh child fixture each run, preserves prior
data, and starts with an unavailable loopback AI stand-in. Saving real AI settings during a review can enable
real calls. Do not relabel this launcher as a normal production deployment or bypass the launch restriction.

Keep the queued legacy Studio model-identity limit, dropped Studio auto diagnostics and stat-based identity
limitations visible in the evaluation report before claiming immutable-model execution. Recognition cache
is process-local, not durable restart recovery. No paid test, cloud resource or push was performed.

## Continuation after the manual review server started

The earlier browser-start blocker cleared after the user manually launched the review server. In a separate
browser session the app rendered, the intake Options panel allowed selecting Lecture and Optional multilingual
model, and Studio showed its speech controls. `/healthz`, `/app` and the capabilities endpoint returned 200.
This live session was started before the later commits, so it verifies the M1 controls only.

The local V2 end-to-end test exercised upload, controlled ASR, scoring, actual FFmpeg clip output, metadata
regeneration without bytes changing, source-timestamp Studio import, and real Studio export. Recognition and
provider judgments in that workflow were fixtures. See the evaluation record and changelog for commit IDs.
