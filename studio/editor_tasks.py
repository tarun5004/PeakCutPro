"""One persistent Studio worker. Import/start never loads a speech model or calls AI."""
from collections import deque
import copy
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
import uuid

from . import config, ctx, editor, load, safe
from . import editor_render as render

RESOURCE_WAIT = 120
MAX_ACTIVE = 20
MAX_OWNER_ACTIVE = 4
_condition = threading.Condition(threading.RLock())
_pending = deque()
_active = {}
_thread = None
_ID = re.compile(r"[a-f0-9]{32}\Z")
_LIVE = {"queued", "running"}


def _directory(tid):
    if not isinstance(tid, str) or not _ID.fullmatch(tid):
        raise FileNotFoundError("Studio task not found.")
    root = config.user_dir(ctx.uid()).resolve()
    target = (root / "studio" / "tasks" / tid).resolve()
    if not target.is_relative_to(root):
        raise FileNotFoundError("Studio task not found.")
    return target


def _read(tid):
    try:
        path = _directory(tid) / "task.json"
        # Post limits count characters; non-ASCII UTF-8 can need four bytes each.
        if path.stat().st_size > 128 * 1024:
            raise ValueError()
        task = json.loads(path.read_text(encoding="utf-8"))
        if task["id"] != tid or task["user"] != ctx.uid():
            raise ValueError()
        return task
    except (OSError, KeyError, TypeError, ValueError):
        raise FileNotFoundError("Studio task not found.") from None


def _atomic(path, value):
    temporary = path.with_name(uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write(task):
    task["updated"] = time.time()
    _atomic(_directory(task["id"]) / "task.json", task)
    ctx.bump()


def _public(task):
    result = {k: copy.deepcopy(task[k]) for k in ("id", "project_id", "kind", "status", "stage", "progress",
              "error", "revision", "result", "created", "updated")}
    if task["kind"] == "export" and task["status"] == "succeeded":
        result["download_url"] = f"/api/studio/tasks/{task['id']}/download"
    return result


def get(tid):
    with _condition:
        return _public(_read(tid))


def list_tasks(pid):
    editor.project_dir(pid)
    result = []
    root = config.user_dir(ctx.uid()) / "studio" / "tasks"
    with _condition:
        for path in root.glob("*/task.json"):
            try:
                task = _read(path.parent.name)
            except FileNotFoundError:
                continue
            if task["project_id"] == pid:
                result.append(_public(task))
    return sorted(result, key=lambda item: item["created"], reverse=True)


def busy(uid=None):
    with _condition:
        return any(uid is None or user == uid for user, _tid in _active)


def _options(kind, options):
    if kind not in ("captions", "export", "metadata"):
        raise ValueError("Choose captions, export or metadata.")
    options = {} if options is None else options
    if not isinstance(options, dict) or (not {'lang'} <= set(options) <= {'lang', 'asr_provider'} if kind == 'captions' else bool(options)):
        raise ValueError("Choose a spoken language for captions; other tasks accept no options.")
    if kind == "captions":
        from . import processing_options
        processing_options.request(options)
    return copy.deepcopy(options)


def submit(pid, kind, options=None):
    options = _options(kind, options)
    project = editor.get(pid, private=True)
    if not project["segments"]:
        raise ValueError("Add a video segment before starting this task.")
    return _submit(project, kind, options)


def _submit(snapshot, kind, options):
    start()
    uid = ctx.uid()
    with _condition:
        if len(_active) >= MAX_ACTIVE or sum(user == uid for user, _ in _active) >= MAX_OWNER_ACTIVE:
            raise editor.IntakeBusy("Studio's task queue is full. Wait for a task to finish or cancel one, then try again.")
        tid = uuid.uuid4().hex
        now = time.time()
        task = {"id": tid, "project_id": snapshot["id"], "user": uid, "kind": kind, "options": options,
                "status": "queued", "stage": "Queued", "progress": 0, "error": "", "revision": snapshot["revision"],
                "result": None, "created": now, "updated": now}
        if kind == 'captions':
            from . import processing_options
            task['speech_snapshot'] = processing_options.snapshot(options)
        directory = _directory(tid)
        directory.mkdir(parents=True)
        try:
            _atomic(directory / "snapshot.json", snapshot)
            _write(task)
        except BaseException:
            shutil.rmtree(directory)
            raise
        _active[(uid, tid)] = threading.Event()
        _pending.append((uid, tid))
        _condition.notify()
        return _public(task)


def cancel(tid):
    with _condition:
        task = _read(tid)
        if task["status"] in _LIVE:
            key = (ctx.uid(), tid)
            event = _active.get(key)
            if event:
                event.set()
            if task["status"] == "queued":
                task.update(status="cancelled", stage="Cancelled")
                if key in _pending:
                    _pending.remove(key)
                _active.pop(key, None)
            else:
                task["stage"] = "Cancelling; waiting for the current media or speech step to stop"
            _write(task)
        return _public(task)


def retry(tid):
    with _condition:
        task = _read(tid)
        if task["status"] not in {"failed", "cancelled", "interrupted"}:
            raise ValueError("Only failed, interrupted or cancelled tasks can be retried.")
        editor.project_dir(task["project_id"])
        snapshot = (editor.get(task["project_id"], private=True) if task["kind"] == "captions" else _snapshot(tid))
    # An explicit new attempt preserves the old result and the original export revision.
    return _submit(snapshot, task["kind"], task["options"])


def download(tid, format):
    if format not in ("mp4", "srt"):
        raise ValueError("Choose MP4 or SRT.")
    with _condition:
        task = _read(tid)
        if task["kind"] != "export" or task["status"] != "succeeded":
            raise FileNotFoundError("A completed Studio export was not found.")
        editor.project_dir(task["project_id"])
        path = _directory(tid) / ("export." + format)
        if not path.is_file() or not path.resolve().is_relative_to(_directory(tid)):
            raise FileNotFoundError("Export is no longer available. Retry the export.")
        return path


def _snapshot(tid):
    path = _directory(tid) / "snapshot.json"
    if path.stat().st_size > editor.MAX_PROJECT_BYTES:
        raise ValueError("Saved task snapshot is too large.")
    project = json.loads(path.read_text(encoding="utf-8"))
    if project.get("user") != ctx.uid():
        raise FileNotFoundError("Studio snapshot not found.")
    return project


def _recover():
    """On process restart, require an explicit retry rather than spending inference twice."""
    with _condition:
        _pending.clear()
        _active.clear()
        for path in config.USERS_DIR.glob("*/studio/tasks/*/task.json"):
            user = path.parents[3].name
            try:
                with ctx.as_user(user):
                    task = _read(path.parent.name)
                    if task["status"] in _LIVE:
                        task.update(status="interrupted", stage="Interrupted", error="The app restarted before this task finished. Retry when ready.")
                        _write(task)
                        # No files from interrupted attempts are downloadable.
                        for name in ("export.mp4", "export.srt"):
                            (_directory(task["id"]) / name).unlink(missing_ok=True)
            except (OSError, ValueError, KeyError):
                continue


def start():
    global _thread
    with _condition:
        if _thread is None or not _thread.is_alive():
            _recover()
            _thread = threading.Thread(target=_work, name="studio-editor", daemon=True)
            _thread.start()


def _work():
    while True:
        with _condition:
            _condition.wait_for(lambda: bool(_pending))
            uid, tid = _pending.popleft()
        try:
            _run_one(uid, tid)
        except Exception:
            # A removed account, full disk or failed task-file write must not kill the only worker.
            with _condition:
                _active.pop((uid, tid), None)


def _budget(project, kind):
    duration = sum(s["out"] - s["in"] for s in project["segments"])
    if kind == "export":
        # Bounded H.264 bitrate plus AAC, both intermediate and final; Windows may copy across drives.
        return max(16 * 1024**2, int(duration * (12_000_000 / 8 + 32_000) * 3.2))
    if kind == "captions":
        duration = max(a.get("duration", 0) for a in project["assets"])
        return int(duration * 16000 * 2 * 3 + editor.MAX_PROJECT_BYTES)
    return 32768


def _resource_reason(project, kind, additional=None):
    if load.busy():
        return "The computer is busy or low on memory. Close heavy apps, then retry."
    return _storage_reason(project, kind, additional)


def _storage_reason(project, kind, additional=None):
    budget = _budget(project, kind) if additional is None else additional
    # Snapshot outstanding upload/copy bytes briefly; do not hold intake locks during disk scans.
    with editor._intake_guard:
        reserved = sum(max(0, lease.budget - lease.materialized) for lease in editor._intakes.values())
        own_lease = editor._intakes.get(ctx.uid())
        own_reserved = max(0, own_lease.budget - own_lease.materialized) if own_lease else 0
    home = config.user_dir(ctx.uid())
    try:
        for root in (home, Path(tempfile.gettempdir())):
            if shutil.disk_usage(root).free - reserved - budget < load.MIN_FREE_DISK_GB * 1e9:
                return "Not enough free disk space for this task and the safety reserve. Delete older files, then retry."
        total = sum(path.stat().st_size for path in home.rglob("*") if path.is_file())
        if total + own_reserved + budget > config.MAX_USER_GB * 1e9:
            return "Your account storage is full for this task, including temporary export copies. Delete older videos, then retry."
    except OSError:
        return "Studio could not check available storage. Check the data folder and retry."
    return ""


def _update(tid, **changes):
    with _condition:
        task = _read(tid)
        # Preserve a cancellation message while a native decode returns.
        if task["stage"].startswith("Cancelling") and changes.get("status", "running") == "running":
            changes.pop("stage", None)
        task.update(changes)
        _write(task)
        return task


def _wait_resources(project, kind, tid, event):
    deadline = time.monotonic() + RESOURCE_WAIT
    while True:
        render._check(event)
        reason = _resource_reason(project, kind)
        if not reason:
            return
        _update(tid, stage="Waiting for resources: " + reason)
        if time.monotonic() >= deadline:
            raise RuntimeError(reason)
        event.wait(min(.5, max(0, deadline-time.monotonic())))


def _transcribe(project, assets, lang, event, progress, saved=None):
    from . import fetch_model, media, transcribe
    optional = saved is not None and saved['request']['provider'] == 'faster-whisper'
    if not optional and not fetch_model.known(lang):
        raise ValueError("This spoken language is not supported.")
    if not optional and not transcribe.model_ready(lang):
        raise ValueError("The speech model for this language is missing. Install it in Settings > Speech models, then retry.")
    source = next(a for a in project["assets"] if a["kind"] == "video")
    if not source["has_audio"]:
        raise ValueError("This video has no audio track. Choose a video with speech to generate captions.")
    with tempfile.TemporaryDirectory(prefix="pca-") as temporary:
        work = Path(temporary)
        # Normalize once through our cancellable helper. This is already mono 16kHz PCM16,
        # so media.load_audio can read it directly without a second uncontrolled FFmpeg pass.
        render._run(["ffmpeg", "-v", "error", "-y", "-nostdin", *render.INPUT_FLAGS,
            "-i", str(assets[source["id"]]), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
            "-t", str(source["duration"]), "-af", "aresample=async=1:first_pts=0", "-c:a", "pcm_s16le", "safe.wav"],
            work, event, timeout=180)
        render._check(event)
        audio = media.load_audio(work / "safe.wav")
        render._check(event)

        if optional:
            from . import processing_options
            result = processing_options.recognize(audio, saved, on_progress=progress,
                                                  check_cancel=lambda: render._check(event))
            if not result.words or result.timing_quality != 'word':
                raise ValueError('No aligned speech was found. Check the model and language, then retry.')
            if len(result.words) > render.MAX_WORDS:
                raise ValueError('Speech exceeds the caption word limit. Choose a shorter video.')
            return result.words

        words = []
        try:
            # Reuse the recognizer's quiet-boundary splitter, but submit one piece at a time.
            # A cancelled long source must not wait for an executor full of pending pieces.
            for a, b in transcribe._chunks(audio):
                render._check(event)
                last = [0.0]

                def on_progress(value):
                    render._check(event)
                    last[0] = max(last[0], min(1, max(0, value)))
                    progress((a + (b-a)*last[0]) / len(audio))

                piece = transcribe.transcribe(audio[a:b], on_progress=ctx.bind(on_progress), lang=lang)
                render._check(event)
                if len(words) + len(piece) > render.MAX_WORDS:
                    raise ValueError("Speech exceeds the 20,000-word caption limit. Import a shorter source video.")
                words.extend({"w": word["w"], "s": a/16000 + word["s"],
                              "e": min(b/16000, a/16000 + word["e"])} for word in piece)
                if last[0] < 1:
                    on_progress(1)
        finally:
            # Studio captions are occasional manual work. Release the idle native model rather than
            # retaining ~1 GiB and starving the next export on small PCs. Active old jobs keep theirs.
            transcribe.unload(lang)
        render._check(event)
        if not words:
            raise ValueError("No speech was found. Check the audio and selected spoken language, then retry.")
        if len(words) > render.MAX_WORDS:
            raise ValueError("Speech exceeds the 20,000-word caption limit. Import a shorter source video.")
        return words


def _run_one(uid, tid):
    event = None
    directory = None
    succeeded = False
    with ctx.as_user(uid):
        try:
            with _condition:
                task = _read(tid)
                event = _active.get((uid, tid))
                if task["status"] != "queued" or event is None:
                    return
                directory = _directory(tid)
                _update(tid, status="running", stage="Checking resources")
            project = _snapshot(tid)
            render._check(event)
            _wait_resources(project, task["kind"], tid, event)
            assets = {a["id"]: editor.asset_path(project["id"], a["id"]) for a in project["assets"]}
            last_write, last_storage = [0.0], [0.0]

            def progress(value):
                render._check(event)
                now = time.monotonic()
                if now - last_storage[0] > 1:
                    reason = _storage_reason(project, task["kind"], additional=0)
                    if reason:
                        raise OSError(reason)
                    last_storage[0] = now
                if now - last_write[0] > .5:
                    _update(tid, progress=min(.99, max(0, value)))
                    last_write[0] = now

            if task["kind"] == "export":
                _update(tid, stage="Rendering immutable revision")
                result = render.render_project(project, assets, directory / "export.mp4", progress, event)
            elif task["kind"] == "captions":
                source = next(a for a in project["assets"] if a["kind"] == "video")
                if not source["has_audio"]:
                    raise ValueError("This video has no audio track. Choose a video with speech to generate captions.")
                _update(tid, stage="Generating speech captions")
                words = _transcribe(project, assets, task["options"]["lang"], event, progress,
                                    **({'saved': task['speech_snapshot']} if task.get('speech_snapshot', {}).get('request', {}).get('provider') == 'faster-whisper' else {}))
                captions = copy.deepcopy(project["captions"])
                captions["lang"] = task["options"]["lang"]
                captions["words"] = [{"id": uuid.uuid4().hex, "asset_id": source["id"],
                    "w": w["w"], "s": max(0, w["s"]), "e": min(source["duration"], w["e"])} for w in words
                    if min(source["duration"], w["e"]) > max(0, w["s"])]
                # Apply only in the final commit section after storage/cancellation checks.
                result = {"word_count": len(captions["words"])}
            else:
                from . import brain
                text = " ".join(w["w"] for w in render.mapped_words(project))[:12000]
                if len(text.split()) < 4:
                    raise ValueError("Generate captions for the selected segments first, or write post text yourself: at least four spoken words are needed.")
                _update(tid, stage="Generating post text suggestions")
                render._check(event)
                try:
                    result = brain.post_text(text, title=project["name"], single_attempt=True,
                                             check_cancel=lambda: render._check(event))
                except Exception:
                    render._check(event)
                    raise RuntimeError("Post text generation failed. Check AI settings and usage, then retry explicitly.") from None
                # Enforce the public output contract even if an upstream provider changes shape.
                post = {"title": result["title"], "description": result["description"], "hashtags": result["hashtags"]}
                check = copy.deepcopy(project)
                check["post"] = post
                editor._validate(check)
                result = post
            reason = _storage_reason(project, task["kind"], additional=0)
            if reason:
                raise OSError(reason)
            with _condition:
                render._check(event)
                if task["kind"] == "captions":
                    saved = editor.save(project["id"], {"revision": project["revision"], "captions": captions})
                    result["project_revision"] = saved["revision"]
                _update(tid, status="succeeded", stage="Completed", progress=1, error="", result=result)
                succeeded = True
        except render.Cancelled:
            _update(tid, status="cancelled", stage="Cancelled", error="", result=None)
        except Exception as error:
            message = safe.friendly(error)
            _update(tid, status="failed", stage="Failed", error=message, result=None)
        finally:
            if directory is not None and not succeeded:
                for name in ("export.mp4", "export.srt"):
                    (directory / name).unlink(missing_ok=True)
            with _condition:
                _active.pop((uid, tid), None)
                if (uid, tid) in _pending:
                    _pending.remove((uid, tid))
