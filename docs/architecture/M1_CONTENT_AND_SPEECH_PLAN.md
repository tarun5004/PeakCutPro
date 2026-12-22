# M1 Content Profiles and Speech Implementation Plan

> Use subagent-driven development one implementation task at a time, with scoped review. Read the verbatim V2
> specification and central milestone tracker first. Source-only M0 repairs are separate commits.

**Goal:** Add reusable universal profile/language contracts without replacing existing recognition or Studio.
**Architecture:** Pure profile strategies plus a lazy optional speech adapter above existing transcription.
**Tech stack:** Existing Python/NumPy, optional faster-whisper1.2.1; no new service or frontend framework.
**Spec:** `docs/requirements/PEAKCUTPRO_V2_SPEC.md`, phases5/6 and the M1 LLD in SYSTEM_ARCHITECTURE.md.

## Global constraints

Preserve legacy English/Arabic and remote ASR. No implicit English substitution, startup model downloads,
paid-provider tests or edits to the installed environment. Existing completed projects/jobs must remain readable.
Cache scope includes owner/content/provider/model/config versions. Model preparation is explicit and bounded.
Core unit tests use injected/mocked recognizers; actual recognition/quality/resource acceptance is separate.

## Review focus

Language/provider mismatches, cancellation during lazy generators or fallback, mixed-language text and finite
word times, concurrent model loading/cache ownership, changed profile config during a resumed job, and optional
dependencies absent at ordinary startup.

## Task 1: Pure content strategies

Files: new `studio/content_profiles.py`, `studio/content_profiles.json`, `tests/test_content_profiles.py`.

Interfaces:

- `registry() -> dict`: validated profile definitions loaded from bundled JSON; optional trusted deployment
  config path may override, but requests cannot supply paths. Return independent data, not mutable global state.
- `classify(title: str, transcript: str = '', *, threshold: float = .65) -> dict`: bounded cheap heuristic evidence,
  confidence, alternatives and resolved ID; no LLM call. Confidence is labelled heuristic, not probability.
- `resolve_profile(requested='auto', classification=None, overrides=None) -> dict`: manual override wins;
  auto below threshold/general unknown fallback; invalid IDs and invalid/zero/nonfinite weights reject.
- `prompt_guidance(snapshot: dict) -> str`: trusted strategy guidance for later integration, separate from untrusted
  source text. Snapshot includes version and normalized eight-component weights.

Nine IDs: gaming,podcast,lecture,spiritual,music,sports,entertainment,news,general. Include duration preferences,
selection/context/metadata rules and audio/visual signal preferences. New guidance must preserve speaker meaning
and avoid gaming tags/emoji rules on unrelated content.

- [x] RED: all nine required strategies; unknown/manual/auto decisions; Hindi/English mixed evidence; finite and
  normalized weight boundaries; immutable snapshots; malformed deployment JSON; injected source instructions
  treated as data. Run the new test file and observe missing-contract failures.
- [x] Implement the minimal profile/config/classifier helpers from the LLD.
- [x] GREEN: run the new suite, compile and diff checks; document heuristic/quality limits and commit focused files.

## Task 2: Optional multilingual recognition contract

Files: new `studio/speech.py`, `requirements-asr.txt`, `tests/test_speech_adapter.py`.

Interfaces:

- Immutable `TranscriptionRequest` with provider/model/revision/language/device/fallback policy.
- `transcribe_audio(pcm_16k_mono, request, on_progress=None, check_cancel=None) -> TranscriptResult`;
  result has canonical words, segments, language/confidence, timing quality, provider/model identity, duration,
  elapsed time and warnings, with a JSON-safe public serialization.
- `capabilities() -> dict`: supported language/provider, installed-package/model status and preparation guidance;
  never load a model or make a network request.
- Explicit CLI preparation/transcription commands may be supplied, but no optional package/model is installed,
  downloaded or loaded during implementation tests. Parent owns isolated setup and actual benchmarks.

Retain legacy provider for known en/ar and configured remote behavior. Optional faster-whisper handles
auto/en/ar/hi/hinglish, CPU int8, one model/worker, bounded threads and lazy segments. Hinglish hints Hindi/mixed
recognition and preserves actual Unicode/English words; it is not sent as a nonexistent ISO code.
Do not fall back to an incapable language model. Unsupported/unprepared providers fail actionably. Successful
validated transcript cache keys include owner, audio digest and every relevant request/model/schema version.
Do not write secrets/absolute user paths into cache/log/public results. Missing word timestamps remain labelled
segment-only; do not invent alignment.

- [x] RED: legacy en/ar unchanged with fake decoder; no eager optional import/download; auto/Hindi/Hinglish
  metadata and Unicode words; no language substitution; generator cancellation/fallback bounds; invalid/out-of-range
  times; cache hit/invalidation/owner isolation; model initialization serialization and actionable missing package/model.
- [x] Implement lazy adapter, versioned process cache, capability/preparation contracts and optional requirements.
- [x] GREEN: new suite and relevant legacy speech tests; compile/diff; focused commit and exact contract report.

## Task 3: Caller integration and real acceptance

After reviewing Tasks1/2, inspect exact new contracts and expand job/Studio/API options atomically: provider/language/
content selection, immutable resolved snapshots, safe readiness and correct source timestamps. Preserve old job
schemas and legacy defaults; no frontend redesign. Add route/options/cancellation/revision regressions before changes.

Integration responsibilities and contracts:

- Deployment configuration chooses the optional model/revision/threads, defaulting to a pinned tested tiny model
  for smoke support. Requests choose only provider/language/profile; they cannot select arbitrary model paths,
  deployment JSON, large models, thread counts or downloads. No startup model fetching is introduced.
- Existing jobs without V2 fields retain their current behavior. Newly submitted jobs accept validated
  `content_profile` (`auto` or a registry ID) and `asr_provider` (`legacy` or `faster-whisper`). Invalid explicit
  language/provider pairs fail before scheduling instead of silently becoming English. Existing missing-option
  legacy defaults remain English. The adapter receives `media.load_audio(...).astype(float32)/32768` once.
- Snapshot the configured speech request at job/task creation. Persist the resolved content strategy before the
  first AI analysis; manual wins, otherwise classify bounded title/transcript evidence with general fallback.
  Saved snapshots survive configuration changes on resume. Do not reuse transcript checkpoints across a changed
  provider/model/revision/language. Legacy artifact-version invalidation must be explicit, not assumed from
  a request label. Existing YouTube transcript reuse and configured remote English/Arabic ASR remain supported.
- `brain.find_clips` gains optional trusted content strategy input; absence preserves its old contract.
  New strategy prompts must not inherit forced gaming selection/categories/tags for spiritual/lecture/music.
  Preserve `_safe`, `_text`, AI accounting, clip bounds/context checks and no-view-promises. Live changes belong
  to later staged analysis unless the same bounded compatible contract can be reused safely.
- Jobs retain canonical source-relative words and actual detected language/provider/timing-quality diagnostics.
  Unsupported/segment-only transcripts produce actionable results rather than fabricated aligned captions.
  Cancellation propagates around optional lazy transcription and is never treated as a fallback opportunity.
- Extend Studio caption task options additively: old `{lang}` stays valid; explicit provider is optional.
  Existing rendering, immutable project revisions, ownership, word limits and resource reservations remain.
  Only the new provider path uses the new adapter; preserve the old chunk/unload behavior for legacy.
- Expose read-only capabilities with profile IDs/labels and language/provider/model readiness, including configured
  remote legacy availability. Use the configured pinned optional request. Never return absolute model paths or
  secrets, load weights, install packages, download models, or accept owner IDs in the capability request.
- Add simple profile/provider/language controls to existing ingest/Studio caption forms using capabilities,
  keeping palette/no-shadow conventions. An unavailable model gives the exact preparation command and retry
  guidance. Broader Studio auto-generation/editable-source integration stays in M5 and must not be claimed here.

Required regressions: old option/task payloads unchanged; invalid explicit combinations rejected; snapshot reuse
on resume/config edits; manual override and unknown fallback; nongaming guidance/tag behavior; actual Unicode
preservation; selected language reaches adapter; callback cancellation; owner-safe capability response; no eager
optional import/network; a missing optional package/model cannot disable ordinary startup or legacy recognition.

Real acceptance is parent-owned: pinned licensed English/Hindi/Hinglish samples, measured model load/recognition/
cache runtime and sampled memory, normalized word error with its limitations, plus current full regression.
Tiny-model smoke behavior alone is not evidence of useful universal clipping quality or production readiness.

- [x] Implement API/job/Studio capability integration and verify focused mocked tests; live acceptance remains open.
- [x] Prepare optional backend in an isolated environment only after disk/RAM checks. Existing installed environment
  stays unchanged. Benchmark licensed short English/Hindi/Hinglish samples and record provenance and limitations.
- [ ] Mark M1 complete only after actual support is verified; module presence or mocked ASR is insufficient.

M2 candidate/ranking/metadata integration is a separate plan after these contracts are stable. Unavailable
hardware, licensed fixtures or provider authorization are recorded as blocked acceptance, never invented results.
