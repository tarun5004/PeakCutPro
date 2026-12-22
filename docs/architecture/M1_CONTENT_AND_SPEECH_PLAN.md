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

- [ ] RED: all nine required strategies; unknown/manual/auto decisions; Hindi/English mixed evidence; finite and
  normalized weight boundaries; immutable snapshots; malformed deployment JSON; injected source instructions
  treated as data. Run the new test file and observe missing-contract failures.
- [ ] Implement the minimal profile/config/classifier helpers from the LLD.
- [ ] GREEN: run the new suite, compile and diff checks; document heuristic/quality limits and commit focused files.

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

- [ ] RED: legacy en/ar unchanged with fake decoder; no eager optional import/download; auto/Hindi/Hinglish
  metadata and Unicode words; no language substitution; generator cancellation/fallback bounds; invalid/out-of-range
  times; cache hit/invalidation/owner isolation; model initialization serialization and actionable missing package/model.
- [ ] Implement lazy adapter, versioned cache, capability/preparation contracts and optional requirements.
- [ ] GREEN: new suite and relevant legacy speech tests; compile/diff; focused commit and exact contract report.

## Task 3: Caller integration and real acceptance

After reviewing Tasks1/2, inspect exact new contracts and expand job/Studio/API options atomically: provider/language/
content selection, immutable resolved snapshots, safe readiness and correct source timestamps. Preserve old job
schemas and legacy defaults; no frontend redesign. Add route/options/cancellation/revision regressions before changes.

- [ ] Implement and verify API/job/Studio capability integration using new adapters.
- [ ] Prepare optional backend in an isolated environment only after disk/RAM checks. Existing installed environment
  stays unchanged. Benchmark licensed short English/Hindi/Hinglish samples and record provenance and limitations.
- [ ] Mark M1 complete only after actual support is verified; module presence or mocked ASR is insufficient.

M2 candidate/ranking/metadata integration is a separate plan after these contracts are stable. Unavailable
hardware, licensed fixtures or provider authorization are recorded as blocked acceptance, never invented results.
