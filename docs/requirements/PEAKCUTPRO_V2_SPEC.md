# PeakCutPro V2 — Production-Ready, Cost-Optimized Universal AI Video Platform

Act as a Senior Software Architect, AI Engineer, DevOps Engineer, Security Engineer, and Video Processing Specialist.

## 1. Project context

Our repository:
https://github.com/tarun5004/PeakCutPro

Original upstream repository:
https://github.com/haziqahmedqasmi/PeakCut

PeakCutPro is an existing AI-powered video clipping and editing platform. It uses Python, FastAPI, FFmpeg, yt-dlp, local speech recognition, LLM integration, SQLite, background workers, and a Studio editor.

The current AI engine has gaming-oriented instructions and must evolve into a universal, multilingual, content-aware video processing platform.

## 2. Primary objectives

In priority order:

1. Preserve existing functionality.
2. Minimize infrastructure and AI processing costs.
3. Improve clipping accuracy across content categories.
4. Make local and cloud deployment simple.
5. Maintain reliability, security, and data integrity.
6. Improve scalability without overengineering.

Treat deployment cost as a first-class architectural requirement, not a later optimization.

Never reduce costs by silently removing required functionality. If cost, quality, and performance conflict, benchmark the alternatives and document the trade-off.

## 3. Phase 0 — Complete repository autopsy

Before modifying anything:

- Read AGENTS.md and all relevant project documentation.
- Verify the current branch, Git remotes, working tree, running application, and dependencies.
- Map the entire architecture and video processing lifecycle.
- Inspect frontend, Studio, backend, database, workers, transcription, LLM prompts, rendering, publishing, and update mechanisms.
- Identify dead code, duplication, tight coupling, hardcoded configurations, security risks, memory leaks, unnecessary API calls, inefficient video processing, and deployment blockers.
- Measure current resource consumption.
- Run baseline tests.
- Document current behavior and known failures.

Create `docs/audit/BASELINE_AUDIT.md`.

Do not assume previously reported file paths, commit IDs, or features are still accurate.

## 4. Phase 1 — Original upstream repository audit

Check the latest available state of:

https://github.com/haziqahmedqasmi/PeakCut

Compare it with PeakCutPro using source-level differences, not commit ancestry alone.

Identify:

- New features
- Bug fixes
- Security fixes
- Performance improvements
- Dependency updates
- AI prompt improvements
- Transcription changes
- FFmpeg changes
- Studio and UI changes
- Deployment improvements
- Breaking changes

Create a compatibility matrix containing:

- Upstream change
- Existing PeakCutPro behavior
- Benefit
- Risk
- Integration decision
- Required tests

Import only beneficial and compatible source changes.

Rules:

- Do not merge unrelated Git histories.
- Do not import upstream commit history.
- Do not overwrite our custom Studio functionality.
- Do not blindly replace files.
- Preserve legally required licenses and attribution.
- Review upstream dependencies and scripts before executing them.
- Verify each imported change with tests.
- Keep upstream update imports in separate, focused commits.
- Keep PeakCutPro's own update mechanism connected to PeakCutPro.

Record the exact inspected upstream commit and selected changes in `docs/audit/UPSTREAM_SYNC.md`.

## 5. Phase 2 — Cost-first system architecture

Prefer a modular monolith with an independently executable background worker.

Do not introduce microservices, Kubernetes, managed Redis, dedicated vector databases, or continuously running GPU infrastructure unless measured evidence justifies them.

Design logical modules for:

- API and authentication
- Project management
- Media ingestion
- Job orchestration
- Transcription
- Content classification
- Candidate generation
- AI scoring
- Rendering
- Metadata generation
- Studio integration
- Storage
- Observability

Keep responsibilities separated through clear interfaces.

Preserve compatibility with the existing architecture and avoid unnecessary repository-wide refactoring.

## 6. Phase 3 — Deployment profiles

Support three deployment profiles through configuration rather than separate codebases.

### Profile A: Local-first

- Existing local application.
- Local SQLite database.
- Local media storage.
- CPU-based processing.
- Optional GPU acceleration.
- Minimal external service dependency.

### Profile B: Budget single-server deployment

- Docker or Docker Compose.
- FastAPI application and background processing.
- Persistent database and media volumes.
- Configurable worker concurrency.
- Reverse proxy and HTTPS where necessary.
- No mandatory paid managed services.

### Profile C: On-demand cloud deployment

- Lightweight API control plane.
- Durable asynchronous jobs.
- On-demand video processing workers.
- Object storage when workers are ephemeral.
- Persistent job state across restarts.
- Scale-to-zero workers where supported.
- Optional GPU jobs only when economically justified.

For serverless deployments, explicitly verify maximum execution duration, event-driven worker activation, ephemeral storage constraints, request timeouts, upload limits, and cold-start behavior.

Never attempt to run long video-processing jobs inside ordinary short-lived HTTP request handlers.

Do not assume scale-to-zero automatically means lower total cost. Compare storage, networking, cold starts, compute duration, and operational complexity.

## 7. Phase 4 — Intelligent job orchestration

Implement or improve a persistent job lifecycle.

Suggested stages:

- Queued
- Downloading
- Transcribing
- Classifying
- Analyzing
- Ranking
- Rendering
- Generating metadata
- Completed
- Failed
- Cancelled

Requirements:

- Unique job identifiers
- Idempotency
- Durable processing checkpoints
- Atomic job claiming
- Worker leases or equivalent crash-safe ownership
- Bounded retries
- Configurable timeouts
- Cancellation
- Progress reporting
- Backpressure
- Duplicate processing prevention
- Recovery after application restarts

Never repeat successful expensive stages after a later stage fails.

Reuse existing job infrastructure where possible.

SQLite is acceptable for a low-concurrency single-node deployment. Do not share SQLite across independently scaled instances using an unsafe network-mounted filesystem. Define a clear migration path to an appropriate external database or queue when measured concurrency requirements justify it.

## 8. Phase 5 — Universal content intelligence

Create configuration-driven content profiles for:

- Gaming and streaming
- Podcasts and interviews
- Lectures and tutorials
- Spiritual discourse and pravachan
- Bhajan, kirtan, and music
- Sports
- Entertainment
- News and documentaries
- General and unknown content

Each profile defines:

- Moment selection criteria
- Context requirements
- Clip duration preferences
- Scoring weights
- Prompt templates
- Audio and visual signals
- Metadata generation rules

Implement automatic content classification, confidence-based fallback, and manual user override.

Use reusable strategies instead of creating separate agents for every category.

## 9. Phase 6 — Multilingual transcription

Support English, Hindi, Hinglish, and existing supported languages.

Evaluate multilingual local ASR implementations such as faster-whisper.

Requirements:

- Automatic language detection
- Configurable transcription providers
- Word-level timestamps where supported
- Model and provider fallback
- CPU-friendly inference
- Optional GPU acceleration
- Transcript caching
- Sentence segmentation
- Unicode-safe processing

Benchmark transcription accuracy, runtime, RAM usage, and model loading overhead.

Do not remove currently functional speech recognition models.

Compare local transcription compute costs with external API costs. Local inference is not automatically cheaper when running on a paid cloud server.

## 10. Phase 7 — Low-cost multimodal analysis

Implement a staged candidate-generation pipeline.

Stage A: Lightweight analysis

- Transcript semantics
- Audio energy
- Silence detection
- Scene boundaries
- Visual activity
- Sentence boundaries

Stage B: Candidate filtering

- Remove duplicates
- Remove weak candidates
- Detect overlapping moments
- Apply content-specific rules

Stage C: Targeted AI analysis

- Analyze shortlisted candidates with LLMs.
- Use selected frames only when visual context is necessary.
- Avoid sending entire videos to expensive multimodal providers.

Stage D: Final reranking

- Rank useful, standalone, meaningful clips.
- Validate start and end timestamps.
- Preserve complete context.
- Explain why each clip was selected.

Do not analyze every frame using multimodal LLMs.

## 11. Phase 8 — AI inference cost optimization

Implement a provider-agnostic AI interface compatible with the existing integrations.

Requirements:

- Configurable model routing
- Low-cost models for classification and basic metadata
- Higher-capability models only when necessary
- Structured output validation
- Prompt and response caching
- Transcript chunking
- Context-window budgeting
- Maximum output token limits
- Per-job configurable AI budgets
- Bounded retries
- Provider timeouts
- Rate-limit handling
- Request deduplication
- Token and request usage tracking

Before selecting a provider or model, verify current official pricing and benchmark actual quality.

Cache keys must account for relevant model versions, prompt versions, processed content, language, and configuration.

Prevent cache leakage between users.

Do not introduce an agentic framework just to wrap straightforward LLM calls.

## 12. Phase 9 — Intelligent scoring and context validation

Replace gaming-specific generic scoring with content-aware scoring.

Evaluate:

- Hook strength
- Semantic relevance
- Context completeness
- Standalone clarity
- Information or entertainment value
- Audio quality
- Visual quality
- Clip boundary quality

Support configurable scoring weights.

Validate timestamps and caption synchronization against source video duration.

Prevent clips that:

- Start or end mid-sentence unnecessarily.
- Change the original speaker's meaning.
- Repeat substantially identical content.
- Contain excessive silence.
- Have invalid timestamps or corrupt output.

AI-generated quality scores must not be presented as guaranteed virality or measured retention.

## 13. Phase 10 — FFmpeg and media optimization

Audit all existing FFmpeg commands.

Optimize:

- Repeated encoding
- Duplicate audio extraction
- Unnecessary video conversions
- Intermediate file generation
- CPU thread allocation
- Parallel rendering
- Video preview generation
- Audio and video synchronization
- Caption rendering

Use stream copying when compatible and when exact editing requirements permit it.

Use lightweight proxies or thumbnails for previews when useful.

Render full-quality output only after necessary processing decisions are complete.

Preserve accurate trimming, cropping, subtitles, audio mixing, and export behavior.

Add configurable resource limits and validate input media.

## 14. Phase 11 — Storage optimization

Implement a storage abstraction only where needed to support local and cloud deployments.

Requirements:

- Local filesystem support
- Optional S3-compatible object storage
- Persistent media references
- Content-hash-based deduplication where appropriate
- Configurable temporary artifact retention
- Storage quotas
- Safe cleanup of expired intermediate files
- Preserved original project media
- Secure upload and download access

For cloud deployment, evaluate storage requests, storage duration, upload/download bandwidth, and cross-region transfer expenses.

Do not accidentally delete user media, active job artifacts, databases, settings, or project files.

Never delete existing user data without explicit approval.

## 15. Phase 12 — YouTube metadata intelligence

Separate video subtitles from YouTube publishing metadata.

For each selected clip, generate:

- Three title alternatives
- Recommended title
- Relevant description
- Relevant hashtags
- Optional thumbnail text
- Selection rationale

Support Hindi, English, and Hinglish.

Generate all metadata from the actual selected clip.

Avoid misleading clickbait, fabricated claims, irrelevant keywords, and unsupported promises of views.

Allow metadata regeneration without repeating transcription or rendering.

Keep publishing reviewable and user-controlled.

## 16. Phase 13 — Studio integration

Preserve existing Studio functionality.

Support:

- Automatic clip generation from uploaded videos
- Automatic clip generation from supported video URLs
- Auto-caption generation
- Content profile selection
- Language selection
- Viewing candidate scores and reasoning
- Timeline editing
- Caption editing
- Trim and split operations
- Preview
- Metadata editing
- Export

Show job progress, errors, cancellation, and recovery options.

Avoid redesigning the entire frontend during this engine upgrade.

## 17. Phase 14 — Security and production hardening

Assume the cloud deployment may receive untrusted inputs.

Implement or verify:

- Authentication and authorization
- Project ownership isolation
- Upload size and video duration limits
- Per-user usage quotas
- Rate limiting
- Safe filename handling
- Path traversal prevention
- SSRF protection for external video URLs
- Input and output validation
- Safe subprocess execution without shell injection
- FFmpeg processing timeouts
- Resource exhaustion prevention
- Secure secret management
- Restricted CORS
- Production-safe logging
- Dependency vulnerability checks
- Non-root Docker containers where compatible

Never commit credentials, OAuth secrets, databases, private media, or environment files.

Preserve existing YouTube OAuth functionality and document deployment-specific redirect URI requirements.

## 18. Phase 15 — Copyright and publishing controls

Support processing media the user owns or is authorized to use.

Do not implement features intended to evade copyright detection.

Never claim that AI-generated characters, cropping, subtitles, zooming, or overlays eliminate copyright claims.

Keep copyright assessment separate from YouTube monetization eligibility.

Treat automated checks as warnings, not legal clearance.

## 19. Phase 16 — Cost visibility and budgeting

Track or estimate per job:

- Input video duration
- Transcription processing time
- CPU/GPU runtime
- AI API requests
- Input/output tokens
- Rendering duration
- Estimated storage usage
- Estimated network transfer
- Estimated processing cost

Allow configurable daily, monthly, per-user, and per-job resource budgets.

Provide meaningful job cost estimates wherever sufficient pricing information is available.

Clearly distinguish measured usage from estimated infrastructure charges.

Create deployment cost scenarios for:

- Local-only operation
- 10 videos per month
- 100 videos per month
- 1,000 videos per month

Compare at least:

- Budget VPS deployment
- Serverless or on-demand container workers
- Managed API-based processing
- Hybrid local/cloud processing

Use current official provider pricing, explicitly state workload assumptions, video lengths, hardware requirements, and pricing dates.

Include idle compute, storage, egress, API costs, and persistent services.

Do not fabricate pricing or benchmark results.

Recommend the lowest-cost architecture that satisfies the required quality, latency, reliability, and functionality targets.

## 20. Phase 17 — Deployment engineering

Create or improve:

- Multi-stage Dockerfile where useful
- `.dockerignore`
- Docker Compose configuration
- Production environment configuration
- `.env.example`
- Health and readiness endpoints
- Persistent volumes
- Resource limits
- Graceful shutdown
- Database migration procedures
- Backup and restore procedures
- CI pipeline
- Smoke tests
- Deployment and rollback documentation

Aim for a documented startup command such as:

`docker compose up -d --build`

The actual command must be verified against the implemented configuration.

Keep Docker images reasonably small. Avoid bundling every optional AI model into the image. Evaluate model download and warmup costs for ephemeral workers.

Ensure required model files can be obtained reliably and cached where appropriate.

Do not deploy to paid infrastructure or create billable cloud resources without explicit authorization.

## 21. Phase 18 — Evaluation and regression testing

Build representative evaluation fixtures covering all major content categories.

Use owned, authorized, public-domain, or appropriately licensed sample media.

Compare baseline and upgraded pipelines on:

- Clip relevance
- Context completeness
- Transcription accuracy
- Timestamp accuracy
- Caption synchronization
- Duplicate candidate rate
- Metadata quality
- Processing latency
- Peak RAM usage
- CPU utilization
- API requests and tokens
- Estimated cost per processed video minute

Test:

- Long videos
- Short videos
- Hindi and Hinglish content
- Silent visual events
- Invalid input
- Large uploads
- Provider failure
- Network interruption
- Worker crashes
- Job retries
- Cancellation
- Application restart
- Concurrent users
- Duplicate requests
- Insufficient disk space

Run unit, integration, regression, deployment smoke, and real media processing tests.

Do not claim an improvement without measurements.

## 22. Required documentation

Create or update:

- `docs/audit/BASELINE_AUDIT.md`
- `docs/audit/UPSTREAM_SYNC.md`
- `docs/architecture/SYSTEM_ARCHITECTURE.md`
- `docs/architecture/AI_PIPELINE.md`
- `docs/architecture/JOB_LIFECYCLE.md`
- `docs/deployment/LOCAL_SETUP.md`
- `docs/deployment/CLOUD_DEPLOYMENT.md`
- `docs/deployment/COST_ANALYSIS.md`
- `docs/deployment/BACKUP_AND_RECOVERY.md`
- `docs/testing/EVALUATION_REPORT.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/CHANGELOG.md`

Update AGENTS.md with verified architecture, dependency policies, deployment constraints, cost optimization rules, security requirements, and testing conventions.

Include Mermaid architecture and data flow diagrams in documentation.

## 23. Implementation discipline

Before implementation, divide the work into independently testable milestones:

M0 — Baseline and upstream audit

M1 — Content profiles and multilingual transcription

M2 — Candidate generation, ranking, and metadata

M3 — Resource and inference optimization

M4 — Durable jobs, storage, security, and deployment

M5 — Studio integration and end-to-end verification

Implement incrementally. Begin with additive, backward-compatible changes.

After every milestone:

1. Run relevant tests.
2. Compare with the baseline.
3. Inspect functionality regressions.
4. Measure resource and cost impact.
5. Review security implications.
6. Document results.
7. Create small and meaningful Git commits.

If a milestone exposes unresolved architectural risks, report them before making destructive or expensive changes.

Do not blindly complete all phases at the expense of existing stability.

## 24. Final acceptance criteria

The upgrade is complete only when:

- Existing PeakCutPro functionality remains operational.
- Beneficial upstream changes are reviewed and safely integrated.
- Multiple content types are supported.
- Multilingual transcription is verified.
- Uploaded videos can generate clips automatically.
- Generated clips remain editable in Studio.
- Metadata generation is relevant and grounded.
- Expensive operations are cached or avoided where appropriate.
- Interrupted jobs can recover safely.
- Deployment instructions are tested.
- Cost assumptions and measurements are documented.
- Secrets and user data remain protected.
- Original upstream Git history is not imported.
- Required third-party licenses remain intact.

Run the complete supported workflow locally:

Video ingestion → classification → transcription → candidate detection → reranking → rendering → Studio → metadata → export.

Provide a final report containing:

- Architecture changes
- Imported upstream improvements
- Changed files
- Git commits
- Actual test results
- Before-and-after benchmarks
- Estimated cost per video
- Recommended deployment profile
- Known limitations
- Remaining risks

Do not stop at planning. Start by auditing the actual repository, establish the baseline, and then implement verified improvements incrementally.

Do not push changes to GitHub or provision paid cloud infrastructure unless explicitly authorized.