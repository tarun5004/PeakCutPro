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
| M1 | 5,6 | Implementation reviewed; acceptance open | Profiles/adapter/jobs/Studio controls integrated; focused tests pass; poor Hindi/Hinglish quality and live/final full validation remain open |
| M2 | 7,9,12 | Pending | Staged candidates, content-aware scoring/context checks, three grounded metadata alternatives |
| M3 | 8,10,16 | Pending | Owner-safe cache/budgets/dedup; media efficiency; measured usage and dated cost estimates |
| M4 | 2,3,4,11,14,17 | Pending | Durable ownership/checkpoints, worker entrypoint, storage/security, tested deployment/rollback |
| M5 | 13,15,18 | Pending | Studio integration, rights controls, representative evaluation and verified complete workflow |

## Phase acceptance ledger

| Phase | Requirement | State | Evidence / next check |
|---|---|---|---|
| 0 | Repository autopsy | Audited | docs/audit/BASELINE_AUDIT.md; actual baseline failures/resource observations preserved |
| 1 | Upstream source audit | Audited; selected ports tested | Pinned e1813d8f source matrix in docs/audit/UPSTREAM_SYNC.md; deferred imports explicit; no ancestry imported |
| 2 | Cost-first architecture | Pending | Existing module map, boundaries, worker/API contracts |
| 3 | Three deployment profiles | Pending | Local, single-server and on-demand settings/config validation |
| 4 | Durable jobs | Pending | Atomic claim/lease/checkpoint/idempotency/crash/cancel regressions |
| 5 | Universal profiles | Implemented; category acceptance open | Nine strategies, job snapshots, nongaming prompts and controls; mocked integration verified, real category clipping quality unverified |
| 6 | Multilingual ASR | Implemented experimental path; quality acceptance open | Reviewed adapter and caller integration; real tiny/base explicit/auto observations show inadequate Hindi/Hinglish output |
| 7 | Staged multimodal candidates | Pending | Cheap signals, filtering, selected-frame use and reranking |
| 8 | Inference efficiency | Pending | Routing/cache/version keys/budget/dedup/token tracking tests |
| 9 | Content-aware scoring | Pending | Weighted scores, context/boundary/duplicate validation |
| 10 | Media optimization | Pending | Audit FFmpeg calls and benchmark compatible optimizations |
| 11 | Storage | Pending | Local/optional object adapter, quotas, safe retention and access |
| 12 | YouTube metadata | Pending | Three titles/recommendation/description/tags/rationale; no re-render |
| 13 | Studio | Pending | Ingest -> generate -> editable clips; profiles/language/scores/progress |
| 14 | Security | In progress | Pillow13/Python3.11 floor96cc2cb; full ownership/URL/subprocess/deployment audit still pending |
| 15 | Rights/publishing | Pending | Authorized inputs; user review; no legal-clearance claims |
| 16 | Cost visibility | Pending | Measured usage, explicit estimates, official dated pricing/scenarios |
| 17 | Deployment | Pending | Container/config/smoke/health/readiness/migration/backup/rollback |
| 18 | Evaluation | Pending | Licensed fixtures, regression/failure/restart/concurrency/media comparisons |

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

## Current handoff boundary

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
