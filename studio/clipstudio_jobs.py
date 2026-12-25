"""Durable, owner-scoped work for the generated-clip Studio."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from . import clipstudio, config, creators, ctx, jobs, load, media, render, roman, safe, templates

MAX_ACTIVE = 8
MAX_OWNER_ACTIVE = 2
MAX_ATTEMPTS = 2
_uploading = set()


class Busy(Exception):
    pass


class StorageFull(Exception):
    pass


def find(jid, cid):
    job = jobs.get(jid)
    if job and jobs.retention_busy(job):
        raise Busy("Wait for this video to finish freeing space.")
    clip = next((c for c in (job or {}).get("clips", []) if c.get("id") == cid and c.get("status") != "dropped"), None)
    if clip is None:
        raise FileNotFoundError("Clip not found.")
    return job, clip


def busy(uid=None):
    return (any(uid is None or owner == uid for owner in tuple(_uploading)) or
            any(c.get("studio_pending") for j in jobs.all_jobs() if uid is None or j["user"] == uid for c in j["clips"]))


def _check_free(job, needed):
    directory = Path(job["dir"])
    for root in (directory, Path(tempfile.gettempdir())):
        if shutil.disk_usage(root).free - needed < load.MIN_FREE_DISK_GB * 1e9:
            raise StorageFull("There isn't enough free disk space for this Studio operation.")
    total = 0
    for root, _dirs, names in os.walk(config.user_dir(job["user"])):
        for name in names:
            try:
                total += (Path(root) / name).stat().st_size
            except FileNotFoundError:
                pass
    if total + needed > config.MAX_USER_GB * 1e9:
        raise StorageFull("Your account storage is full for this Studio operation.")


def begin_upload(job, clip, needed):
    with jobs._lock:
        require_ready(clip)
        if job["user"] in _uploading or len(_uploading) >= MAX_ACTIVE:
            raise Busy("An asset is already being copied. Try again when it is ready.")
        _uploading.add(job["user"])
    try:
        _check_free(job, needed)
    except BaseException:
        end_upload(job)
        raise


def end_upload(job):
    with jobs._lock:
        _uploading.discard(job["user"])


def require_ready(clip):
    if clip.get("status") != "done" or clip.get("studio_pending"):
        raise Busy("This clip is being made. Wait a moment.")


def source(job, clip):
    home = Path(job["dir"]).resolve()
    for file, offset in ((clip.get("src"), clip.get("src_offset", 0)), (job.get("source_path"), 0)):
        if file:
            path = Path(file).resolve()
            if path.is_relative_to(home) and path.is_file():
                return path, offset
    return None, 0


def _look(clip):
    look = clip.get("look")
    if not isinstance(look, dict):
        look = templates.legacy(clip.get("style", "bounce"), clip.get("layout", "blur"))
    return look


def _layer_key(clip):
    look = _look(clip)
    picture = {key: look.get(key) for key in ("layout", "cam", "cam_src", "cam_style", "game_src")}
    return [clip["start"], clip["end"], json.dumps(picture, sort_keys=True), "pro-layer-1"]


def _ready(job, clip):
    layer = clip.get("layers") or {}
    return layer.get("key") == _layer_key(clip) and clipstudio.media_path(job, layer.get("file")) is not None


def campaign_extras(job):
    who = creators.get(job["creator"]) if job.get("creator") else None
    return creators.clip_extras(who, job.get("campaign")) if who or job.get("campaign") else {}


def campaign_logo(job):
    logo = campaign_extras(job).get("logo") or {}
    path = Path(logo["path"]) if logo.get("path") else None
    return path if path and path.is_file() else None


def _words(job, clip):
    start, end = clip["start"], clip["end"]
    span = [round(start, 2), round(end, 2), "en2"]
    script = ""
    translated = clip.get("trans_for") or []
    heard = clip.get("heard") or {}
    if translated[:2] == span[:2] and clip.get("trans_words"):
        words = clip["trans_words"]
        script = translated[-1] if translated[-1] in ("hi", "ur") else ""
    elif heard and heard["a"] - 0.5 <= start and end <= heard["b"] + 0.5:
        words = heard["words"]
    elif clip.get("fixed_for") == span and clip.get("fixed_words"):
        words = clip["fixed_words"]
    else:
        path = Path(job["dir"]) / "words.json"
        try:
            with path.open("rb") as stream:
                words = json.loads(stream.read(8_000_001))
            if not isinstance(words, list):
                words = []
        except (OSError, ValueError):
            words = []
    words = [word for word in words if word["s"] < end and word["e"] > start][:3000]
    if not script:
        words = roman.words(words)
    return [{"w": word["w"], "s": round(max(0, word["s"] - start), 3),
             "e": round(min(end, word["e"]) - start, 3)} for word in words], script


def draw_layer(job, clip, cam=None):
    src, offset = source(job, clip)
    if src is None:
        raise ValueError("The original video is no longer available for editing captions and headings.")
    look = templates.clean_look(_look(clip))
    plain = {**look, "cap": {**look["cap"], "show": False}, "hook": {**look["hook"], "show": False}}
    local = dict(clip, start=max(0, clip["start"] - offset), end=clip["end"] - offset,
                 hook="", look=plain, title="", description="")
    info = media.probe(src, require_audio=False)
    directory = Path(job["dir"]) / "clips"
    filename = f"{clip['id']}-raw.mp4"
    with tempfile.TemporaryDirectory(prefix=".studio-layer-", dir=directory) as stage:
        out = render.render_clip(src, Path(stage), "layer", local, [], info["width"], info["height"],
                                 extras={"cam": look.get("cam_src") or cam or clip.get("studio_cam")}, layer_only=True)
        (Path(stage) / out["file"]).replace(directory / filename)
        preview = Path(stage) / "source.jpg"
        try:
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", f"{local['start']:.3f}",
                            *media.LOCAL_MEDIA_INPUT, "-i", str(src), "-frames:v", "1", "-vf",
                            "scale='min(960,iw)':-2", "-q:v", "4", str(preview)],
                           capture_output=True, timeout=20, creationflags=media.NO_WINDOW)
            if preview.is_file():
                preview.replace(directory / f"{clip['id']}-source.jpg")
        except (OSError, subprocess.SubprocessError):
            pass
    words, script = _words(job, clip)
    layers = {"file": filename, "key": _layer_key(clip), "hook_y": out.get("hook_y"), "cap_y": out.get("cap_y"),
              "words": words, "script": script}
    if out.get("cap_places"):
        layers["cap_places"] = out["cap_places"]
    return layers


def source_image(job, clip):
    if not _ready(job, clip):
        raise FileNotFoundError("The source preview is not ready yet.")
    directory = clipstudio._dir(job).resolve()
    frame = (directory / f"{clip['id']}-source.jpg").resolve()
    if frame.parent != directory or not frame.is_file():
        raise FileNotFoundError("The source preview is not available.")
    return frame


def enqueue(job, clip):
    if clip["studio_pending"]["kind"] == "layer":
        jobs._q.put(("clip-layer", job["id"], clip["id"]))
    else:
        jobs._q.put(("clip-studio", job["id"], clip["id"]), user=job["user"])


def _queue(job, clip, intent):
    all_pending = [j["user"] for j in jobs.all_jobs() for c in j["clips"] if c.get("studio_pending")]
    if len(all_pending) >= MAX_ACTIVE or all_pending.count(job["user"]) >= MAX_OWNER_ACTIVE:
        raise Busy("Studio's render queue is full. Try again after another clip is ready.")
    snapshot = dict(clip)
    clip["studio_pending"] = dict(intent, attempts=0)
    clip.pop("studio_error", None)
    if intent["kind"] == "export":
        clip["status"] = "rendering"
    try:
        jobs.save(job)
    except BaseException:
        clip.clear()
        clip.update(snapshot)
        raise
    enqueue(job, clip)


def layers(job, clip, retry=False):
    with jobs._lock:
        pending = clip.get("studio_pending") or {}
        if pending.get("kind") == "layer":
            return {"state": "making", "step": "Drawing the editable layer" if pending.get("active") else "Waiting for the Studio worker"}
        if clip.get("status") != "done":
            return {"state": "no"}
        if _ready(job, clip):
            layer = clip["layers"]
            ex = campaign_extras(job)
            path = campaign_logo(job)
            logo = ex.get("logo") or {}
            campaign = {"logo": {**{k: logo.get(k) for k in ("pos", "size", "box")}, "ext": path.suffix.lower()}} if path else {}
            if ex.get("note"):
                campaign.update(note=ex["note"], note_box=ex.get("note_box"))
            result = {"state": "ready", **{k: layer.get(k) for k in ("file", "hook_y", "cap_y", "words")},
                      "words_made": layer["words"], "hook_edit": {}, "campaign": campaign}
            if layer.get("cap_places"):
                result["cap_places"] = layer["cap_places"]
            return result
        failure = clip.get("studio_layer_error") or {}
        if source(job, clip)[0] is None:
            return {"state": "no"}
        if not retry and failure.get("key") == _layer_key(clip):
            return {"state": "no", "error": clip.get("studio_error") or "The editable layer could not be made."}
        try:
            _queue(job, clip, {"kind": "layer"})
        except Busy:
            return {"state": "making", "step": "Waiting for a free Studio slot"}
        return {"state": "making", "step": "Waiting for the Studio worker"}


def _edited_look(clip, raw):
    look = copy.deepcopy(_look(clip))
    if not isinstance(raw, dict):
        return look
    cap = raw.get("cap")
    hook = raw.get("hook_style")
    if isinstance(cap, dict):
        known = {key: value for key, value in cap.items() if key in look["cap"] and not isinstance(value, (list, dict))}
        for key in ("size", "outline", "per", "pop", "y"):
            if key in known and known[key] not in (None, "", "auto"):
                known[key] = clipstudio._num(known[key], -1000, 1000, look["cap"].get(key) or 0)
        look["cap"] = templates.clean_look({"cap": {**look["cap"], **known}})["cap"]
    if isinstance(hook, dict):
        look["hook"] = clipstudio.hook_style({**look["hook"], **hook})
    if "game_src" in raw:
        from . import facecam
        look["game_src"] = facecam.clean(raw["game_src"])
    if "frame" in raw:
        look["frame"] = clipstudio.clean_frame(raw["frame"])
    return look


def _verified_assets(job, clip, settings):
    directory = Path(job["dir"]) / "clips"
    uploaded = clip.get("studio_assets") or {}
    for item in settings.get("after", []) + settings.get("images", []):
        name = item["file"]
        if name == "campaign" and campaign_logo(job):
            continue
        f = (directory / name).resolve()
        if name not in uploaded or f.parent != directory.resolve() or not f.is_file():
            raise ValueError("An image or joined clip is missing. Add it again or remove it.")
        if "dur" in uploaded[name]:
            item.update(uploaded[name])


def export(job, clip, body, *, without_music=False):
    with jobs._lock:
        require_ready(clip)
        previous = clip.get("studio") or {}
        if without_music and not previous.get("music"):
            set_music(job, clip, clipstudio.without_music(clip))
            return
        requested = ({key: previous[key] for key in clipstudio.SETTINGS if key in previous and key != "music"}
                     if without_music else body)
        studio = {key: value for key, value in previous.items() if key not in clipstudio.SETTINGS}
        if without_music:
            studio = clipstudio.without_music({"studio": studio})
        studio.update(clipstudio.clean(requested, {**clip, "studio": studio}))
        _verified_assets(job, clip, studio)
        clipstudio.duration(studio, clip["end"] - clip["start"])
        look = _edited_look(clip, requested.get("layers"))
        if studio.get("over") and not _ready(job, {**clip, "look": look}) and source(job, clip)[0] is None:
            raise ValueError("The original video is no longer available for editing captions and headings.")
        _queue(job, clip, {"kind": "export", "settings": studio, "look": look})


def set_music(job, clip, settings):
    require_ready(clip)
    previous = (clip.get("studio") or {}).get("music_file")
    prior_settings = clip.get("studio")
    clip["studio"] = settings
    try:
        jobs.save(job)
    except BaseException:
        if prior_settings is None:
            clip.pop("studio", None)
        else:
            clip["studio"] = prior_settings
        raise
    _remove_song(job, previous, settings)


def _remove_song(job, previous, settings):
    if previous and previous != settings.get("music_file"):
        path = clipstudio.media_path(job, previous)
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def run(job, clip):
    """Resume only local media work. A render never triggers speech inference or AI billing."""
    with jobs._lock:
        intent = clip.get("studio_pending")
        if not intent:
            return
        original_song = (clip.get("studio") or {}).get("music_file")
        snapshot = copy.deepcopy(clip)
        intent["attempts"] += 1
        intent["active"] = True
    try:
        jobs.save(job)
        if intent["attempts"] > MAX_ATTEMPTS:
            raise RuntimeError("The Studio was interrupted repeatedly. Open the clip and save again when ready.")
        raw = intent["kind"] == "layer"
        if not raw:
            snapshot.update(studio=intent["settings"], look=intent["look"])
        span = snapshot["end"] - snapshot["start"]
        target = span if raw else clipstudio.duration(snapshot["studio"], span)
        _check_free(job, max(16 * 1024**2, int(target * (clipstudio.MAX_BITRATE / 8 + 32_000) * 3)))
        if raw or (snapshot["studio"].get("over") and not _ready(job, snapshot)):
            snapshot["layers"] = draw_layer(job, snapshot)
        elif not _ready(job, snapshot):
            snapshot.pop("layers", None)
        if not raw:
            clipstudio.apply(job, snapshot, logo=campaign_logo(job))
        with jobs._lock:
            if snapshot.get("layers"):
                clip["layers"] = snapshot["layers"]
            else:
                clip.pop("layers", None)
            clip.pop("studio_layer_error", None)
            if not raw:
                clip.update(studio=snapshot["studio"], look=snapshot["look"], version=clip.get("version", 0) + 1)
    except Exception as error:
        with jobs._lock:
            clip["studio_error"] = safe.friendly(error, 300)
            if intent["kind"] == "layer":
                clip["studio_layer_error"] = {"key": _layer_key(clip), "at": time.time()}
    finally:
        with jobs._lock:
            clip["status"] = "done"
            clip.pop("studio_pending", None)
            jobs.save(job)
        if intent["kind"] == "export":
            _remove_song(job, original_song, clip.get("studio") or {})
