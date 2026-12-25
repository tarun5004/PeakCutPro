# PeakCutPro on Azure

These templates document an Azure Container Apps Consumption pilot. The pilot has been removed. The current local installation runs with `tools/start-local.ps1`.

The pilot served the Studio UI and API on one HTTPS origin. Its PostgreSQL firewall allowed the container's published outbound IPv4 addresses, and an Azure Files share persisted projects, media, settings and models. The owner's Entra object ID was the only allowed principal. Anonymous HTTPS requests to the dashboard and API returned 401, and the sign-in URL redirected to Microsoft.

Enable **ID tokens (used for implicit and hybrid flows)** on the PeakCutPro Entra web registration. Azure Container Apps Easy Auth requests `code id_token` and posts the result to the registered callback. PeakCutPro's registration had ID token issuance disabled, which blocked this flow at sign-in. The corrected registration still requires the same single-tenant owner policy. [Microsoft Entra registration for Container Apps](https://learn.microsoft.com/azure/container-apps/authentication-entra)

The hosted Studio API accepted an English test upload, saved and reopened its project, generated 19 timed words with pinned faster-whisper, and exported a 720 × 1280 MP4 with audio and an SRT. After an Azure replica restart, the new container loaded both speech models, reopened the project and served the same 221,002-byte MP4. The separate on-demand Azure job processed the English test through Blob, Queue and Table storage and exited successfully. Live owner browser sign-in, AI-provider calls, actual channel publishing and Hindi/Hinglish quality require separate acceptance.

The pilot reached `ScaledToZero` with zero minimum replicas and one maximum replica. Active compute, PostgreSQL, storage and the Basic registry have separate meters. Check the pricing and spending limits for your subscription before provisioning resources. [Container Apps billing](https://learn.microsoft.com/azure/container-apps/billing)

## Request-driven Studio and database

- An HTTPS request wakes Studio. The scale rule allows a single replica and a two-minute cooldown. Idle tabs stop polling. While a video, recording or Studio task runs, short-lived messages on the private `studio-activity` queue keep that replica available even if the browser closes. The messages expire after work finishes.
- The Studio startup container starts PostgreSQL when needed. A lightweight Azure Job checks twice an hour and parks the database when the Studio has scaled to zero. Both operations take the same Blob lease so the idle check cannot stop the database while Studio is starting. Storage and backups persist while database compute is stopped. [PostgreSQL stop and start](https://learn.microsoft.com/azure/postgresql/configure-maintain/how-to-stop-server)
- Continuous channel watching and clock-based publishing depend on an active process. The on-demand setup wakes on incoming requests or ongoing work. A separate scheduled trigger is required to run those automations while idle.

Live acceptance confirmed an export finished after a private activity message was published, then the revision returned to zero replicas. The idle job stopped PostgreSQL. A subsequent HTTPS request activated Studio from zero and triggered a successful PostgreSQL start. The database operation took about 123 seconds in Azure's activity log. The app later returned to zero with a healthy revision. The request that tested activation was unauthenticated and did not receive any Studio content. Azure can begin allocation before sign-in.

For 20 sessions per month with 15 minutes of Studio compute per session and 15 database compute hours in total, published rates give a **$10.62 base estimate per 30 days**. That includes $1.30 for Studio compute, $0.35 for database compute, $3.97 for 32 GB of PostgreSQL storage, and about $5 for the existing Basic registry. Azure Files, queue requests, the scheduled idle check, transfers and external AI usage are additional. Grants or student credits can reduce the bill. [Azure retail prices](https://learn.microsoft.com/rest/api/cost-management/retail-prices/azure-retail-prices), [Container Registry pricing](https://azure.microsoft.com/pricing/details/container-registry/)

## Target request flow once the editor and queue worker are separated

1. **Open the editor.** Azure Static Web Apps Free serves static HTML, JavaScript and CSS. The final editor signs in through Microsoft Entra ID and calls the Azure Container Apps API at its own HTTPS origin. The API validates the tenant, audience, scope and owner's Entra object ID. The Free frontend does not proxy a linked Container App. Limit API CORS to the exact frontend origin.
2. **Upload the source.** The API allocates a private Blob Storage object and issues a short-lived user-delegation SAS scoped to that object. The browser uploads directly to storage. The API validates completion, size and ownership before making the upload eligible for a job. Downloads use separate, short-lived read URLs.
3. **Queue and process.** Azure Table Storage keeps job state and an enqueue intent in the same partition. A dispatcher republishes pending intents after failures. Azure Queue Storage triggers a Container Apps Job with one worker execution to start. The worker claims work by conditional update, renews its lease and queue visibility, and acknowledges the message after durable results or a terminal outcome. Bound retries and route exhausted messages to the poison queue. Duplicate deliveries must not repeat completed outputs or publishing.
4. **Export.** The worker reuses the existing FFmpeg and speech code. It stages inputs and scratch files locally, uses a pinned speech model from private storage, and writes checkpoints and rendered clips back to Blob Storage. It records progress and output references in the job table. The API returns status and an authorized download link. Cold start, scratch disk and model download time must be measured on a real video.
5. **Publish when approved.** A separate publish job sends the finished file to YouTube using the owner's authorized connection. Instagram must use Meta's supported direct upload flow or an expiring read URL for just the selected clip. Keep social tokens server-side. A retry after an ambiguous provider response needs reconciliation before it can publish again.

## Future scale-to-zero rollout

| Step | Azure resources | Acceptance |
| --- | --- | --- |
| Frontend edge | Static Web Apps Free | The provider-issued HTTPS endpoint serves the expected static deployment. |
| Storage and owner sign-in | Private Blob containers, queues and job table, API identity and Entra app registration | Anonymous and second-user requests are rejected. An authorized browser completes a real upload and gets a short-lived read link. |
| First video workflow | Container Apps Consumption API and on-demand media job, private image registry | Upload, real speech-to-text, FFmpeg export and download complete. Restart and duplicate delivery checks preserve the job and do not repeat work. Both compute components return to zero when idle. |
| Studio and publishing | Cloud-backed projects, explicit publish jobs and a time-limited recording job | Existing Studio operations use cloud persistence. OAuth and uploads are verified with the owner's permission. A recording passes a test for its intended duration. |

API and worker deployments need separate entry points. The existing FastAPI startup launches background threads. Existing Studio projects use local paths, the local queue can disappear with its process, and the default database is SQLite. Leave the existing Windows/Compose profile in use while cloud adapters are built and verified. Keep persistent cloud state outside the containers. Never put SQLite on a network share shared by multiple workers.

Start the first cloud worker with owned file uploads. Link imports also need an outbound access policy that covers redirects and prevents access to internal destinations. Register each social OAuth callback against the final API origin. Store its short-lived, single-use state durably and bind it to the signed-in owner.

For on-demand live recording, start a bounded worker when the owner requests or schedules a recording. Continuous channel monitoring has a separate always-on cost. Keep that mode outside the first cloud rollout.

## Deployment files

`deploy/azure/studio.bicep` and `studio.bicepparam` deploy the current Studio with server-side settings and a pinned private image. Use the Dockerfile's `studio` target for dependency changes or `Dockerfile.studio-update` with the previously verified private image digest for code-only updates. Set `PEAKCUT_DEPLOY_PUBLIC=true` when redeploying the existing public app. Credential parameters come from the deployer's environment. `postgres-firewall.bicep` defines the database egress allowlist, and `database-idle.bicep` deploys the separate `azure-control` image. The runtime identity can work with the dedicated activity queue and lock container, read the Studio app, and start or stop only the PeakCutPro database.

`deploy/azure/frontend.bicep` creates only a Free Static Web App. `deploy/azure/edge/` contains the staging status page. `deploy/azure/storage.bicep` defines private input, output and speech-model containers, the job and poison queues, and the job table. It disables shared-key authorization and allows browser requests from the configured frontend origin. Assign scoped data roles to the API and job identities when deploying the backend. The storage template has no automatic deletion rules.

`deploy/azure/worker.bicep` defines the intended Container Apps worker and its managed identity. `deploy/azure/pilot-instance.bicep` runs one bounded, private verification container with no public ingress and no auto-restart. `worker.py` verifies the original upload's ETag, persists the transcript before rendering, and writes the MP4 after the SRT. The pilot fits the source inside a vertical canvas and exports up to the first 45 seconds of the video. Clip analysis, voice dubbing, social publishing and browser-driven processing are outside this pilot.

For a new Azure deployment, run from the repository root with the target resource group supplied in `PEAKCUT_DEPLOY_RESOURCE_GROUP`.

```powershell
az deployment group create --resource-group $env:PEAKCUT_DEPLOY_RESOURCE_GROUP --name peakcut-edge --template-file deploy/azure/frontend.bicep
```

For the backend, publish images only after the API and worker entry points are ready. Use an image pinned by digest, managed identities for Azure access and a protected deployment identity. Keep registry, storage, logs and data transfer in the cost estimate. Order the rollout as storage and identity, API, worker, then the static editor. Keep the previous frontend artifact and container revision for rollback.

## Future scale-to-zero cost example

At 20 jobs per month, 10 minutes of worker runtime per job, and 2 vCPU / 4 GiB per job, the worker uses 24,000 vCPU-seconds and 48,000 GiB-seconds. The Azure Container Apps monthly grant of 180,000 vCPU-seconds and 360,000 GiB-seconds is shared across the subscription. This example fits inside the grant if enough allowance remains. Rough East Asia retail baseline for a Basic private registry and 20 GB of Hot LRS Blob data is **US$5.48 per 30 days**, plus transactions, logs, outbound transfer, external AI usage and tax. The existing Free frontend does not require the registry.

- [Azure Container Apps pricing](https://azure.microsoft.com/en-us/pricing/details/container-apps/) and [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices)
- [Azure Static Web Apps plans](https://learn.microsoft.com/en-us/azure/static-web-apps/plans) and [backend linking limits](https://learn.microsoft.com/azure/static-web-apps/apis-container-apps)
- [Azure Container Apps Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs) and [direct Blob access with user-delegation SAS](https://learn.microsoft.com/rest/api/storageservices/create-user-delegation-sas)
