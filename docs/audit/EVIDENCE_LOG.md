# PeakCutPro V2 evidence log

This append-only execution record distinguishes verified observations from plans and historical reports.
The authoritative requirements are `docs/requirements/PEAKCUTPRO_V2_SPEC.md`.

## Initial inspection

- Read the pasted specification completely, repository AGENTS, existing README/deployment/test entrypoints,
  and relevant historical handoff notes. Historical deployment claims are not treated as current verification.
- `git worktree list --porcelain`: installed main at253cd9d; reviewed Studio branch atddd809d; active worktree
  initially detached at253cd9d, clean. Created V2 branch from the existing Studio commit in this same isolated
  worktree, preserving both other checkouts and their ignored data.
- `GET http://127.0.0.1:8765/healthz`: connection refused. This establishes no responding server at that address;
  it does not establish the cause or the status of another address.
- GitHub connector get_repo for both repositories returned USER_NOT_LOGGED_IN. Public source endpoints are the
  read-only fallback; no request to authenticate or publish was made.
- Full original spec copied unchanged. SHA256 both sides:
  `9E21FD1CE8E02AAC388A27EE87DC00780ECB75EC2EDD3164C5A716FEE353C2C4`.
- A small persistent memory update was written only under the explicitly permitted ad_hoc notes directory,
  recording spec path/hash, progress pointer, safeguards and verified starting state.

## Verification still required

All V2 implementation/evaluation/deployment acceptance remains pending.

## Completed baseline inspection

- Full `python tests/run.py` finished exit1, with only the ASR-worker memory-recovery group in its final
  failure list. The decoder was mocked but the readiness precondition was not; HTTP409 was correct.
  Focused no-network reproduction:409 without mocked readiness;200 with readiness supplied. Fixture repair
  is separate from application readiness and is being tested before other implementation.
- `pip check`: no broken requirements. Fresh versions/resource observations are in BASELINE_AUDIT.md.
- Public upstream snapshot pinned at e1813d8f3bacd238dabcbabd6851e52ec6ed4c59; zipped source SHA256
  5fcbc6d8effb0e28be8fa3addd42e97a0ba0b15d7d07c67b39a51364d1555ee2;13,985,930 downloaded bytes.
  All entries were inspected for containment/size and archive integrity before extraction; no scripts executed.
  Source inventory:149 identical,48 modified,17 local-only,73 upstream-only files.
- Only three narrow source ports were selected for the first batch: optional verified TLS root bundle,
  Windows yt-dlp file retries, and correct deprecated-setting diagnostics. Whole upstream Studio/AI/updater
  replacement would remove custom safeguards; no such replacement or upstream history import is authorized.
- Only the existing C: filesystem is available; about4.7GiB free. Large model/container experiments require
  an explicit capacity check; no user files were removed to free space.

## Post-port regression and M1 helper review

The mixed-snapshot post-port full runner completed and reported one failed group: facecam AI positive face-containment. A subsequent isolated tests/test_facecam_ai.py run passed all8 checks with no source edit. This is an unresolved intermittent failure, not full-suite acceptance. Read-only review approved the three selected ports after6c92dd4. M1 profile helpers554f045/a2fb3a4 pass8 focused tests; scoped rereview approves normalized distinct keyword evidence. No caller integration or category benchmark yet. Optional dependency installation is isolated at C:\pcstudio\.venv; installed C:\peakcut environment stays unchanged.

## Isolated dependency and real speech observations

New C:\pcstudio\.venv installation exit0/pipcheckclean: Pillow13/faster-whisper1.2.1. Fullsuiteexit1 onlyStudio diskreserve failures; same-source13render/9integration tests passed with explicittest-only1.5GBreserve, productiondefault3GBunchanged.96cc2cb pins Pillow13 anddocumentsPython3.11+floor; installedC:\peakcutvenvnotchanged. RealCCBY4FLEURS andoriginalCCBYSA4MUCSfixtures runoffline onpinnedtiny/base. Englishone-sampleWER5.26%; Hindi/Hinglish outputpoor, qualityacceptanceOPEN. Baseautosamples returnen/hi/hi, notcontentcorrectnessproof. Diagnostics/load/privatecommit/cachemetrics in docs/testing/EVALUATION_REPORT.md. No paid API/provider/cloud/push. Branchrenamedcodex/peakcutpro-v2 withoutrewritingcommits.

## Reviewed partial M1 handoff

16ab22f integration reviewed; e7c74f6 fixes propagatecancellationthroughrefinement/render andremoveforcedgamingeventlistinnongamingprompts. Scopedrereviewapprovedboth. Parentfrozennewenvchecks8profiles/15speech/12processing/9StudioroutesPASS; indexinlineJSsyntaxPASS. FullbranchreviewfoundreusedreviewAIsettingscouldoverridefakeprovider; f0d70b7 createsfreshemptychildperlaunch,preservesolddata, andnarrowswarning. ParentnonlaunchPSregressionPASS; scopedrereviewapproved. DirectStart-Processreviewserverlaunchwasautomaticallyrejected 'blockedbypolicy'; noalternativelaunchattempt. Concreteuserstep tools/start-v2-review.ps1 isprepared/syntax/isolationchecked, notexecuted. LiveUI/finalfullworkflow/HindiqualitystillOPEN; M2-M5NOTimplemented. Source spec, tracker, evidenceandpersistentnotesarethecontinuationsourceoftruth.

## Manual review and local V2 continuation

- The user's review server responded on port8766. Edge rendered PeakCutPro and Studio, and the intake
  Options panel accepted Lecture and Optional multilingual model. The capabilities JSON showed the pinned
  Tiny model prepared and neither legacy local model in the fixture. The live server used the earlier M1
  application process.
- 376fbfa and 1c8205a added and integrated bounded candidates, scoring, paid-stage intent and three
  metadata options. 1702903 capped provider output and made a capped request skip compatibility retries.
  79a8439 added Studio generation, original-timeline import and the real-FFmpeg synthetic workflow.
  efc6465 limited the Studio admission fields to clip processing settings, and the 12 focused routes passed.
- 26a100c added the local non-root Compose configuration and readiness probes. Compose validation passed.
  c5f3880 added SQLite backup validation including committed WAL data and protected existing files from
  overwrite. No cloud resource or container startup was performed.
- ce7e251 documents deployment and cost assumptions checked against public current pricing sources.
  Visual timing, fixture results, dependency scan and verification scope are in the evaluation report.
  No installed checkout, production data, or GitHub branch was updated during this continuation.
- The repeated runner exited0 with 80 groups, using the isolated Python3.12 environment and the
  explicit temporary fixture reserve of 1.5GB. It started at ce7e251 and the narrow Studio options
  allowlist landed during the run. The updated allowlist was also verified by a separate 12-route pass.
