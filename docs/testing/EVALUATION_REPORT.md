# PeakCutPro V2 evaluation record

This is an evidence log for work in progress, not acceptance of all phases or a production-readiness claim.
The authoritative phase ledger is [IMPLEMENTATION_PLAN.md](../IMPLEMENTATION_PLAN.md).

## Regression evidence

| Run | Environment / source scope | Actual result |
|---|---|---|
| Before V2 application edits | Installed Python3.12 environment; Studio base ddd809d | 72 groups, exit1: incomplete mocked ASR-worker readiness fixture |
| Selected upstream port follow-up | Installed environment; started4542faf, small fixture/diagnostic edits landed during run | Completed; one synthetic facecam positive-containment failure; not a frozen full acceptance |
| Isolated facecam reproduction | Same source, no fix | All8 checks passed; intermittent full-run failure remains unexplained |
| Pure strategies | 554f045/a2fb3a4; mocked/pure data | 8 tests passed; scoped review approved duplicate-evidence fix |
| Speech adapter | d152486/d99fa21; injected recognizers | 15 tests and existing speech suite passed; scoped review approved legacy timing bridge |
| Isolated dependency environment | Pillow13.0.0, faster-whisper1.2.1, CTranslate2 4.9.4 | Installation exit0; pip check clean; full runner exit1: Studio render8 errors and integration2 failures hit actual default disk reserve |
| Same-source temporary-fixture follow-up | Explicit test-process-only disk reserve1.5GB; production default unchanged | 13 real FFmpeg render tests PASS48.676s; 9 Studio integration tests PASS1.236s; all other full-run groups had passed |

No real paid model calls, publishing, cloud provisioning or GitHub pushes were performed for these checks.
Mocked provider tests validate contracts, not content quality or live integrations.

## Licensed real speech smoke observations

The optional adapter actually loaded and executed the multilingual
[Systran faster-whisper tiny model](https://huggingface.co/Systran/faster-whisper-tiny), pinned revision
`d90ca5fe260221311c53c58e660288d3deb8d356`, on CPU/int8 with2 threads. Runtime was forced offline.
Preparation was explicit and separate from ordinary startup. The installed application's environment/models
were not replaced. Samples/model live under the separate short evaluation directory, not in Git.

Fixtures:

- English10.560s and Hindi9.120s: Google FLEURS, revision
  `86d16aee3bf3cff25a23a354882b8e36a721f9b1`; original transcripts, filenames, hashes and attribution retained.
  Dataset license is CC-BY-4.0. [Pinned dataset card](https://huggingface.co/datasets/google/fleurs/blob/86d16aee3bf3cff25a23a354882b8e36a721f9b1/README.md).
- Natural Hindi-English technical lecture8.275s: MUCS-Hinglish test row0, revision
  `3c66ee127a7b0e0a746d4df1002858567135edc1`, segment `103085_w5Jyq3XMbb3WwiKQ_0000`.
  The HF conversion card labels CC-BY-4.0, while the [original OpenSLR104 resource](https://www.openslr.org/104/)
  labels **CC-BY-SA-4.0**. The evaluation manifest retains the original stronger license/attribution and this
  discrepancy. No fixture is relabelled as project-owned or redistributed in the source repository.

An initial harness run omitted the owner context and correctly failed recognition with `No signed-in user in
this context`; it only measured model loading. Those observations are preserved. The corrected harness used
an explicit synthetic benchmark owner, without changing authentication or serving a request as another user.

| One sample | Recognition wall time | Wall / audio duration | Raw normalized word error rate |
|---|---:|---:|---:|
| English | 3.578s | 0.339 | 1/19 =5.26% |
| Hindi | 20.156s | 2.210 | 24/24 =100% |
| Natural Hinglish | 12.046s | 1.456 | 19/19 =100% |

These are **observations under concurrent regression-suite load**, not isolated performance benchmarks.
One sample per language cannot establish overall accuracy. Word error uses Unicode NFKC/case folding and
punctuation removal, with standard edit distance; it does not transliterate scripts, normalize spoken numerals
or judge semantic equivalence. The model wrote Romanized Hindi against Devanagari reference, inflating both
Hindi error rates; inspection also found content errors. Do not read100% as a calibrated semantic-error rate,
or recommend tiny for Hindi/Hinglish based on this smoke check.

Cold model load in the corrected run was1.516s. Sampled peak process working set was246.74MiB and private
committed memory1031.36MiB; working set alone substantially understates memory pressure. Sampling25ms can
miss short peaks. All three repeat calls returned identical owner-scoped process-cache results. The Windows
timer reported0.0s for cache hits, so there is **no measured zero-latency guarantee**. Cached transcripts do
not survive a process restart; durable pipeline checkpoints are still pending.

The model produced finite in-range word/segment output in these three cases. This establishes execution of
the optional recognition path, not word-alignment accuracy, real automatic language-detection quality, GPU
support, rendering support or complete Studio/job integration. Auto detection, existing real Arabic/English
models, larger-model comparison and representative multi-content evaluation remain acceptance work.

### Base-model comparison and automatic detection

After the full runner removed its own main temporary fixture, free capacity recovered enough to pass a new
guard of3GiB plus twice the advertised model size. Explicit preparation of the147.9MB base repository
completed successfully; no files were deleted by the assistant. Base pin:
`ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66` from Systran/faster-whisper-base.

The full suite was no longer running for this comparison; background Windows applications and small mocked
integration tests still could compete for resources. Same CPU/int8/2-thread settings, same three fixtures,
both explicit language and `auto`, offline runtime, high-resolution performance timer:

| Fixture | Explicit seconds | Auto seconds | Auto language | Raw explicit / auto WER |
|---|---:|---:|---|---:|
| English10.560s | 2.924 | 3.175 | en | 5.26% /5.26% |
| Hindi9.120s | 2.524 | 3.421 | hi | 116.67% /116.67% |
| Hinglish8.275s | 3.193 | 4.954 | hi | 89.47% /89.47% |

WER can exceed100% because edit distance includes insertions. The same script/orthography limitations apply;
Hindi output contained inappropriate mixed script and Hinglish omitted substantial material. Automatic
language labels in these samples were plausible, but that did not make the transcription correct. A direct
real-provider diagnostic with beam5 instead of the adapter's beam1 did not resolve these examples; it did
not modify production decoder defaults or adapter caches. **Neither tested model is accepted as a Hindi/
Hinglish quality recommendation.** Stronger-model/provider evaluation remains open and resource constrained.

Base cold load1.902s; sampled peak working set306.43MiB, private committed memory1368.07MiB. Six matching
owner-scoped cache hits returned identical results in approximately1.36–2.03ms. These process-local cache
measurements do not imply durable restart reuse. Manual-language provider confidence1 is a forced language
selection, not measured recognition accuracy. No model comparison establishes complete clipping quality.

## Resource and cost boundaries

The PC has4 logical CPUs and about7.7GiB visible RAM. During evaluation, available RAM was about799MiB and
C: free space fell below the conservative3GiB model-preparation guard while regression fixtures were active.
The planned base-model comparison was stopped **before downloading** at that guard. No existing data,
environments, fixtures or models were deleted to make room. Capacity must be checked again after the suite.

No billable cloud/model service was used. Local wall time is not a cloud price or zero compute cost. Official
dated pricing scenarios, actual token usage for representative workflows, rendering comparisons and complete
ingest-to-export acceptance are still pending. They must not be inferred from these unit/smoke results.

## Local V2 continuation

The user started the isolated review server. The running M1 dashboard and Studio were opened in Edge.
`/healthz`, `/app`, and `/api/processing/capabilities` returned 200. The intake Options panel accepted Lecture
and Optional multilingual model and displayed Hindi and Hinglish. The empty Studio displayed its speech
controls. This browser session predated the M2 and later Studio changes.

| Verification | Evidence |
|---|---|
| Video workflow | `tests/test_v2_workflow.py` passed against synthetic H.264/AAC media. The fixture uses fake ASR and AI, with real media copy, FFmpeg clipping, editable source timestamps, metadata suggestions and a real 5.5s Studio export. Metadata regeneration left the clip bytes unchanged. |
| Provider request limits | Five AI tests, including strict capped requests for mocked Gemini, OpenAI and Anthropic transports, passed. |
| Studio | 34 editor tests, 12 route tests and seven Node UI tests passed. Studio route/media fixtures ran with the test-only 1.5GB disk reserve. |
| SQLite copy | One WAL-aware backup and fresh restore check passed. It verified committed rows, integrity checks and rejection of overwrite. |
| Deployment | `docker compose -p peakcut-local-review -f deploy/compose.local.yml config --quiet` passed. Container image build and startup remained unverified due available disk capacity. Workflow YAML parsed locally. |

The first continuation runner exited 1. The two new unit groups used direct Python file paths without a
package import path, the Arabic group still expected silent conversion of explicit unknown input to English,
and the CPU monitor saw sustained load after the stress workers finished. The unit groups were corrected to
use unittest discovery and the older speech assertion now checks rejection. The repeat run started at
ce7e251 and finished with exit0 and **80 groups passed**, including the CPU-load group. The narrow Studio
admission allowlist landed while that run was active, so the repeat is not final-revision coverage for
every group. The updated Studio routes passed independently. The run used the explicit test-only 1.5GB
reserve. The 3GB production disk reserve was never lowered.

An OSV scan on 2026-12-22 UTC checked 25 pinned and resolved public dependency/version pairs in the
isolated evaluation environment. It returned one match for Pillow 13.0.0. The advisory concerns
`ImageMath`, which is absent from the application's image call sites. No fixed release was listed at
the time of the check. Keep this issue open for the next dependency review.
[GitHub advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) · [PyPI release](https://pypi.org/project/pillow/)

### Synthetic visual sampling timings

On a generated 12-second, 640×360, 24-fps test pattern, three local runs gave median wall times of
2.138s for the existing full-frame motion map and 1.190s for the new one-frame-per-second grayscale
sampler. The full method returned six buckets and the sampler returned eleven differences. This small
comparison ran during regression activity and measures sampling cost only. Fast scene changes can be
missed by sparse sampling, and no clip-quality or end-to-end speed claim follows from this measurement.

See [dated cost scenarios](../deployment/COST_ANALYSIS.md) for deployment estimates. The V2 job record
tracks audio extraction time, transcript wait time, render wall times, and successful candidate request
and token totals. Audio/video quality, cumulative cloud usage and actual network billing remain separate
acceptance work.
