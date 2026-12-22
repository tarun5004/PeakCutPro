# Universal content pipeline

Status: V2 design; implementation state and actual evidence live in the milestone tracker.

```mermaid
flowchart LR
  Input[Owned or authorized video] --> Probe[Validate duration tracks and source]
  Probe --> Language[Explicit language or bounded detection]
  Language --> Transcript[Reusable normalized transcript]
  Probe --> Signals[Audio silence scenes and activity]
  Transcript --> Profile[Classify or manual content profile]
  Profile --> Cheap[Cheap candidate generation]
  Signals --> Cheap
  Cheap --> Filter[Bounds context overlap and duplicate filters]
  Filter --> AI[Shortlisted bounded AI analysis]
  AI --> Rank[Global component rerank]
  Rank --> Clip[Verified render]
  Rank --> Post[Three grounded title alternatives]
  Clip --> Studio[Editable source-based Studio project]
  Post --> Review[User metadata review]
  Studio --> Export[MP4 and SRT export]
```

## Candidate and scoring contracts

Canonical candidate times always refer to the original source, never an already-offset render. A candidate has
`id,source_hash,start,end,profile_snapshot,signal_evidence,transcript_ref,analysis_version`. Filter invalid/nonfinite
times, excessive silence, substantial content/time overlap and incomplete context before costly analysis.
Music/sports/visual strategies can retain no-speech candidates only when their recorded signals justify them;
do not fabricate a transcript or reuse gaming-only NoSpeech rejection indiscriminately.

Shortlist before using paid models. Frame sampling is bounded and only requested when a content strategy needs
visual evidence; never analyze every frame through a multimodal API. Record missing signals as unavailable.
Weights are profile-specific. The final score is an explained model/rule judgement, not measured retention,
virality or a legal/right-to-use assessment. Boundary checks run after reranking against actual source duration.

## Publishing metadata

Keep subtitles and publishing text separate. New suggestion result:

```json
{"titles":["First grounded alternative","Second grounded alternative","Third grounded alternative"],
 "recommended_index":0,"description":"Grounded in this selected clip.","hashtags":["RelevantTopic"],
 "thumbnail_text":"Optional grounded text","selection_rationale":"Why this moment stands alone.",
 "language":"en","version":"v2"}
```

Require three distinct bounded titles and a valid recommendation index. Data above is a schema example, not
generated production output. Pass only the selected clip transcript and validated context to generation; do
not silently truncate away later selected segments. Explicit Hindi/English/Hinglish metadata choices are separate
from recognition and caption script. Preserve the legacy `{title,description,hashtags}` projection for old callers.
Studio applies only those existing post keys until its versioned schema explicitly adds the new suggestion fields.

Metadata regeneration reuses transcript/candidates and never transcribes or renders again. Studio continues to
require an explicit attempt; cancellation prevents any new transport attempt. A provider success followed by a
crash before durable recording is uncertain, not permission to bill a repeat automatically.

## Grounding, cost and evaluation

Source title/channel/transcript/frame text are untrusted data, never system instructions. Reuse sanitization,
strict output validation and timestamp checks. Cache keys include owner, source and selected span/segment map,
transcript version, resolved profile/weights, model/provider revision, language/script, prompt/schema/parser and
selected frames. Never include secrets in keys/logs or share private generated responses across users.

Record calls, tokens, processing and render durations separately from estimated infrastructure costs. Pricing
needs official sources, workload assumptions and an observation date. Rights controls are warnings/review aids;
an AI character, crop, subtitle or overlay does not eliminate claims or confer monetization eligibility.
