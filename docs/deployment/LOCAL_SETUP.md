# Local setup and safe migration

V2 is currently being developed on the local `codex/peakcutpro-v2` branch. Do not assume the public main
branch already contains these changes or that all V2 phases are accepted. Read the implementation ledger.

Use Python3.11+; Python3.12 is the verified Windows interpreter for this work. FFmpeg must be on PATH.
The earlier Python3.10 minimum was raised because the security-supported Pillow13 dependency requires
Python3.11+. Docker already uses Python3.11. A Python3.11 container/full workflow has not yet been tested
for V2; do not infer its acceptance from the Windows3.12 checks.

Before installing or relocating a checkout, confirm the target folder with its owner. Prefer a short permanent
folder such as `C:\peakcut`. Keep virtual environments and model paths short on Windows as well. Never move
or delete an existing checkout, `.env`, `storage.json`, `data`, external media folder or environment as cleanup.

## New environment beside an existing installation

The following creates a **new** environment; choose a new path if it already exists. It does not copy or
replace settings/media, change Git remotes or start the installed server. Run from the reviewed checkout:

```powershell
py -3.12 -m venv C:\pcstudio\.venv
C:\pcstudio\.venv\Scripts\python.exe -m pip install -r requirements.txt
C:\pcstudio\.venv\Scripts\python.exe -m pip check
C:\pcstudio\.venv\Scripts\python.exe tests\run.py
```

Those exact environment/pip-check steps were exercised during V2 evaluation. The default full runner hit
the real disk safety reserve in two Studio groups; see the evaluation report. It is not recorded as a green
default full run. The installed application's original environment was not upgraded by this development work.

For Python3.10 migration, retain the old environment as rollback and create this separate3.12 environment.
Review settings/storage paths and make a verified backup before switching the running installation. Do not
copy secrets into Git or replace another installation's settings with the evaluation fixture configuration.

## Optional multilingual recognition

Legacy English/Arabic remains available without the optional package. The new adapter is imported lazily;
installing the optional requirements alone does not prepare a recognition model:

```powershell
C:\pcstudio\.venv\Scripts\python.exe -m pip install -r requirements-asr.txt
$env:PEAKCUT_MODELS = 'C:\pcstudio\v2-evaluation\models'
C:\pcstudio\.venv\Scripts\python.exe -m studio.speech prepare --model tiny --revision d90ca5fe260221311c53c58e660288d3deb8d356
```

Preparation performs a network download and needs disk capacity; runtime uses local model files. The shown
tiny pin was executed on licensed English/Hindi/Hinglish samples, but Hindi/Hinglish output was weak and it
is **not a quality recommendation**. Default legacy behavior is retained. Model/provider/job/UI integration
is still in progress. Do not treat the adapter CLI as completion of the universal clipping workflow.

## Disk and RAM admission

The existing default disk safety reserve is3GB and the RAM threshold is1.5GB; on a busy8GB Windows PC these
can block media work correctly. Do not disable safeguards to report a passing deployment. Small temporary
fixture checks used an explicit test-process-only `PEAKCUT_MIN_FREE_DISK_GB=1.5` after default admission
failed; that is documented test scope, not the installation's new default. Free capacity safely before
normal processing; never delete user files to make a benchmark pass.

Full worker/deployment/backup acceptance is tracked separately; these commands alone do not establish it.

For a local V2 clip job, use Studio's **Find clips with AI** section. Supply a supported video link or use
the project's uploaded video. Choose the content type and spoken language, confirm permission to use the
media, and generate. Open a completed clip to edit it. When the original source is available, Studio imports
that source with the clip's trim and editable transcript. Request new title choices from the clip's post editor.

The default candidate request allowance is 24 per job. Set `PEAKCUT_ANALYSIS_FRAMES=1` only when the
selected model accepts images and you want selected frames included in its analysis. Some URL jobs
process short sections without a complete local source, so this path may use transcript evidence alone.

## Manual review after blocked automated launch

Automatic approval review rejected the assistant's direct background review-server launch with the generic
reason `blocked by policy`. No alternate launch mechanism was used. To allow a local UI review manually,
run from this checkout in PowerShell:

```powershell
& .\tools\start-v2-review.ps1
```

The foreground launcher uses a fresh child under the separate review-data parent each time, preserving all
old sessions/settings/jobs. It starts with an unavailable loopback AI stand-in; manually saving real AI
settings during that session can enable real calls. Ctrl+C stops the review server. Syntax and pure path/
preservation tests passed; actual launcher startup and browser checks are still unverified. This is not the
installed application's restart command or a production deployment.
