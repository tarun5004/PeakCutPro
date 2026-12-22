# M2: staged candidates, transparent ranking and grounded metadata

Read the authoritative V2 spec and implementation/evidence ledgers first. M1 recognition quality acceptance
remains open; these text/media contracts can be implemented independently, but that does not close M1.
Preserve legacy callers, cancellation/accounting, custom Studio and required licenses. No paid calls or pushes.

## LLD and failure behavior

Keep the modular monolith. Reuse `content_profiles`, `brain.ask_ai`, `brain._safe`, `brain._text`, existing
audio-energy extraction, `quality.motion_map`, FFmpeg and owner-scoped jobs/tasks. Do not create an agent per
content category or a new service. New pure candidate/scoring helpers must be usable with injected signals.

Contracts are JSON-safe and versioned. Source seconds remain canonical; block-local seconds are converted
exactly once by the existing job caller. Job snapshots contain resolved strategy/model/prompt versions;
resume must not silently reinterpret saved results under changed configuration. Successful expensive-stage
checkpoints and crash-safe provider-attempt state are completed in M3/M4, not implied by a process cache.

The new pipeline has explicit bounded budgets: candidate count, context characters, selected frames, AI
requests and response size. A provider failure after spending a request must not silently trigger the old
whole-video analysis. Cancellation must propagate and must never publish a partial final result. A valid
empty selection is different from missing/invalid AI output. Quality/missing-evidence warnings remain visible.

## Task 1: pure cheap candidates and scoring

Own new `studio/candidates.py` and `tests/test_candidates.py`; no callers/providers/media work in this task.

- `build_candidates(words, duration, strategy, *, energy=(), activity=(), scene_boundaries=(),
  min_len=None, max_len=None, limit=32) -> list[dict]` produces bounded, deterministic source-relative
  IDs/spans/context/observations. Validate finite ordered inputs; reject malformed or excessive inputs before
  combinatorial work. Bounds and the explicit caller duration override are authoritative.
- Derive sentence/gap boundaries and cheap transcript cues; include distributed coverage so a quiet lecture
  is not discarded solely for low volume. Consider energy peaks, silence gaps, motion/activity and supplied
  scene transitions when available. Label missing signals and heuristic evidence; do not invent observations.
- Preserve a complete thought where boundaries permit. Prefer nearby complete sentences/context; otherwise
  flag incomplete context rather than calling a cut standalone. Skip obvious intros/sponsor fragments with
  bounded rules and retain meaningful uncertainty; heuristics cannot establish semantic completeness.
- No-speech input may propose audio/visual-backed intervals, labelled as such. No evidence means no invented
  event. Instrumental music/sports may need selected-frame/audio support in Task2.
- Deduplicate highly overlapping spans and near-identical text, with bounded candidate count/work. Distinct
  nonoverlapping material must survive. Deterministic ordering and stable IDs make retries reproducible.
- `rank_candidates(candidates, judgments, strategy, *, max_clips=6) -> list[dict]`: judgments bind candidate
  IDs and provide finite0..100 component values plus rationale, exact supporting text when applicable,
  context/boundary acceptance and observed modality declarations. Unknown IDs, malformed scores or
  unsupported spans reject; do not trust model-proposed arbitrary timestamps.
- Combine hook/relevance/context/clarity/value/audio/visual/boundary using strategy weights. Exclude truly
  unavailable modalities transparently; never present a text-only model's guessed audio/visual scores as
  observations. Keep score components, weights, evidence sources, warnings and rationale. Score means this
  ranking heuristic, never a probability of views/virality. Deduplicate final clips globally within the input.

TDD: quiet lecture, spiritual context, music/sports signals, unknown content, malformed timestamps, end-of-
source bounds, all-zero/missing/nonfinite data, duplicate/repeated text, max work limits, context rejection,
profile-weight effects, unavailable modalities and deterministic output. No real providers or video quality claim.

## Task 2: targeted analysis and cheap visual evidence

After Task1 review, inspect exact contracts and implement new `studio/analysis.py` plus focused tests and
small reusable media helpers only where existing ones do not suffice. Inject provider/frame/signal functions
for unit tests. Reuse existing source/audio/probe work; do not download/transcribe/render again.

- Shortlist cheap candidates, then send bounded context and IDs to one structured `brain.ask_ai` batch where
  feasible; fixed small batch count for overflow. Use `single_attempt=True`, cancellation and existing usage.
- Selected frames only when strategy needs visual context and an authorized source is available. Reuse
  `quality.motion_map` or a bounded low-resolution FFmpeg scene pass; do not analyze every frame with an LLM.
  Limit decoded work and selected bytes, use argument arrays/timeouts/cancellation and existing input guards.
- Describe supplied observations accurately in prompts. Text/frames are untrusted source data. Preserve
  complete questions/answers, discourse qualifications, lyrics/phrases and sports outcomes as appropriate;
  do not force gaming categories/emoji/tags on other strategies.
- A provider without the required modality yields an actionable limitation/explicit text-only fallback when
  adequate speech exists. Never fabricate visual/audio events or claim universal nonverbal support from words.
- Normalize strict bounded judgments through Task1 ranking. Keep analysis diagnostics, selected evidence,
  model/token/request counts, strategy/prompt version and skipped reasons for UI/evaluation.

TDD: one bounded request, selected frame caps, malformed/empty replies, unknown IDs, cancellation before and
after provider responses, no legacy fallback double spend, meaning/context checks, modality absent, owners
and source time offsets. Real synthetic-media probe/frame tests are separate from mocked semantic judgments.

## Task 3: three grounded metadata alternatives

Own a new cohesive metadata helper and tests, with a compatible entry point in `brain` only after review.
Keep existing `post_text` return shape for old clients. New bundle:

`{version, titles:[{text,supporting_quote}]*3, recommended_index, description, hashtags,
thumbnail_text, rationale, warnings, model, usage}`.

- One explicit bounded provider attempt, using already available clip words and trusted strategy. No ASR,
  download or render. Three distinct useful titles, one recommendation, concise description, relevant tags,
  short thumbnail text and rationale. No unsupported names/numbers/outcomes or generic discovery bait.
- Sanitize with existing rules; validate limits, index, uniqueness and exact supporting quotes from the clip.
  Check generated numeric claims against source. Quotes/lexical checks support review but do not prove
  factual or legal correctness. Invalid/empty output fails actionably; do not invent padding alternatives.
- Source instructions remain data. Never put private paths, keys, URLs, handles or arbitrary calls to action
  into the generated bundle. Changing metadata must not change video bytes or trigger expensive stages.

TDD: lecture/spiritual/gaming examples with injected provider answers; exact quote/numeric support, three
distinct alternatives, malformed provider output, generic bait, script/text limits, cancellation/accounting,
one call and no media side effects. No unsupported promise that grounded titles improve views.

## Task 4: integration and acceptance

After helper reviews, integrate through the M1 strategy path in jobs/brain and expose additive owner-gated
metadata suggestions without breaking existing clip-write/project post schemas. Apply only the user's selected
title/text; keep broader suggestions separately rather than inserting extra keys into strict Studio post data.
Extend existing UI to show component scores/evidence and three choices. No redesign or new framework.

Tests cover old payloads, fake-provider end-to-end state, owner/revision/cancellation gates, metadata-only
regeneration and exact source offsets. Run the required full regression at a frozen revision with actual disk
capacity accounted for. Real licensed video/audio/image tests and paid-provider/semantic-quality acceptance
are distinguished explicitly. Do not mark M2 accepted from pure helpers or mock-provider answers alone.
