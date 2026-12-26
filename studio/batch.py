"""Prepare a local or linked source and export manually selected ranges one at a time."""
import json
import logging
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from fastapi import APIRouter, Body
from fastapi.responses import FileResponse

from . import auth, batch_fetch, ctx, editor, editor_render, fetch_model, jobs, link_preview, media, safe, source_edit, transcribe
from .clipstudio_jobs import StorageFull, _check_free

router = APIRouter()
MAX_SOURCE_SECONDS = 3 * 3600 + 1  # allow a final frame or audio packet at the three-hour boundary
MAX_CLIP_SECONDS = 20 * 60
MAX_RANGES = 8
ASR_BLOCK_FRAMES = 60 * 16000
_ID = re.compile(r"[a-f0-9]{32}")
log = logging.getLogger(__name__)


def _linked(job):
    return job["source"].get("type") == "url" and job["source"].get("batch_source")


def prepare(job):
    jobs._check_cancel(job)
    jobs._set(job, status="running", stage="Reading source video", progress=.1, error=None)
    job.pop("resume", None)
    if _linked(job):
        url = job["source"]["url"]
        vid = link_preview.video_id(url)
        duration = (link_preview.preview(url).get("duration") or 0) if vid else 0
        title, uploader = job["title"], job["uploader"]
        if not duration:
            info = media.info(url)
            if info["kind"] != "video" or info["is_live"]:
                raise ValueError("Choose a single recorded video for Batch Studio.")
            duration, title, uploader = info["duration"], info["title"] or title, info["uploader"]
        if not math.isfinite(duration) or not 3 <= duration <= MAX_SOURCE_SECONDS:
            raise ValueError("Choose a recorded video from 3 seconds to 3 hours long.")
        jobs._check_cancel(job)
        jobs._set(job, status="done", stage="Ready for batch editing", progress=1, duration=duration,
                  title=title, uploader=uploader, batch_video_id=vid)
        return
    source = source_edit.whole_source(job)
    if source is None:
        raise ValueError("The uploaded source video is missing.")
    info = editor.probe_media(source, "video", max_duration=MAX_SOURCE_SECONDS)
    jobs._set(job, status="done", stage="Ready for batch editing", progress=1, source_path=str(source),
              duration=info["duration"], width=info["width"], height=info["height"], batch_audio=info["has_audio"])


def _request(job, body):
    required = {"id", "ranges", "aspect", "captions", "lang"}
    if not required <= set(body) or set(body) - required - {"authorized"}:
        raise ValueError("Choose ranges and export options.")
    if _linked(job) and body.get("authorized") is not True:
        raise ValueError("Confirm you have permission to edit this linked video.")
    bid, ranges, aspect, captions, lang = (body[k] for k in ("id", "ranges", "aspect", "captions", "lang"))
    if not isinstance(bid, str) or not _ID.fullmatch(bid):
        raise ValueError("Invalid batch request ID.")
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= MAX_RANGES:
        raise ValueError(f"Choose 1 to {MAX_RANGES} ranges per batch.")
    if aspect not in ("16:9", "9:16") or type(captions) is not bool or not isinstance(lang, str) or not fetch_model.known(lang):
        raise ValueError("Choose a supported format and caption language.")
    selected = []
    for item in ranges:
        if not isinstance(item, dict) or set(item) != {"start", "end"}:
            raise ValueError("Choose a start and end for each clip.")
        selected.append(source_edit._interval(job, item["start"], item["end"], minimum=3, maximum=MAX_CLIP_SECONDS))
    if len(set(selected)) != len(selected):
        raise ValueError("Choose each range once.")
    return bid, selected, {"aspect": aspect, "captions": captions, "lang": lang}


def submit(job, body):
    bid, selected, options = _request(job, body)
    source = source_edit.whole_source(job)
    linked = _linked(job)
    has_audio = job.get("batch_audio")
    if has_audio is None and source is not None:
        has_audio = editor.probe_media(source, "video", max_duration=MAX_SOURCE_SECONDS)["has_audio"]
    with jobs._lock:
        existing = [c for c in job["clips"] if c.get("batch_id") == bid]
        if existing:
            if [(c["start"], c["end"]) for c in existing] != selected or existing[0]["batch_options"] != options:
                raise source_edit.Busy("This batch request was already used for another selection.")
            return existing
        if job["status"] != "done" or (not linked and (source is None or source_edit.whole_source(job) != source)):
            raise source_edit.Busy("Wait for the source to be ready, or import it again.")
        if any(c.get("batch_id") and c["status"] in ("queued", "rendering") for other in jobs.list_jobs()
               for c in other["clips"]):
            raise source_edit.Busy("Your current batch is still running.")
        if options["captions"] and (linked or has_audio) and not transcribe.model_ready(options["lang"]):
            raise ValueError("Install the selected speech model in Settings, then retry.")
        job["batch_audio"] = has_audio
        original_count = len(job["clips"])
        try:
            for i, (start, end) in enumerate(selected, 1):
                clip = source_edit._new_clip(job, start, end, "", words=[])
                clip.update(batch_id=bid, batch_options=options, captions=options["captions"],
                            title=f"{job['title'][:84]} · {original_count + i}", hook="", aspect=options["aspect"])
                job["clips"].append(clip)
            jobs.save(job)
        except BaseException:
            del job["clips"][original_count:]
            raise
        jobs._q.put(("batch-export", job["id"], bid), user=job["user"])
        return job["clips"][original_count:]


class _Stop:
    def __init__(self, clip):
        self.clip = clip

    def is_set(self):
        return bool(self.clip.get("batch_cancelled"))

    def wait(self, timeout):
        if not self.is_set():
            time.sleep(timeout)
        return self.is_set()


def _words(source, clip, work, progress, stop, start):
    """Decode one selected span to disk and recognize at most a minute of samples at once."""
    import soundfile

    duration = clip["end"] - clip["start"]
    lang = clip["batch_options"]["lang"]
    audio = work / "caption.wav"
    editor_render._run(
        ["ffmpeg", "-y", "-v", "error", "-nostdin", *editor_render.INPUT_FLAGS, "-ss", str(start),
         "-i", str(source), "-t", str(duration), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
         "-af", "aresample=async=1:first_pts=0", "-c:a", "pcm_s16le", str(audio)],
        work, stop, timeout=max(60, duration * 2))
    result = []
    with soundfile.SoundFile(audio) as samples:
        offset = 0.0
        while (block := samples.read(ASR_BLOCK_FRAMES, dtype="int16")).size:
            editor_render._check(stop)
            for word in transcribe.transcribe(block, lang=lang, local_only=True, max_workers=1):
                left = max(0, offset + word["s"])
                right = min(duration, offset + word["e"])
                if right > left:
                    result.append({"w": word["w"], "s": left, "e": right, "asset_id": "clip"})
            offset += len(block) / 16000
            progress("Generating captions", .05 + .35 * min(1, offset / duration))
    return result


def _write_clip(job, clip, source, progress, stop, *, offset=0, has_audio=None):
    start = clip["start"] - offset
    duration = clip["end"] - clip["start"]
    directory = Path(job["dir"]) / "clips"
    directory.mkdir(exist_ok=True)
    _check_free(job, max(16 * 1024**2, int(duration * 1_000_000)))
    name = clip["id"]
    options = clip["batch_options"]
    with tempfile.TemporaryDirectory(prefix="pk-batch-") as scratch, \
         tempfile.TemporaryDirectory(prefix=".batch-", dir=directory) as stage:
        work, output = Path(scratch), Path(stage)
        cache = directory / f"{name}.batch-words.json"
        if options["captions"] and (job.get("batch_audio") if has_audio is None else has_audio):
            if cache.is_file():
                words = json.loads(cache.read_text(encoding="utf-8"))
            else:
                progress("Generating captions", .05)
                words = _words(source, clip, work, progress, stop, start)
                checkpoint = output / "words.json"
                checkpoint.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
                checkpoint.replace(cache)
        else:
            words = []
        width, height = (1280, 720) if options["aspect"] == "16:9" else (720, 1280)
        vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
              f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1")
        if options["aspect"] == "9:16":
            vf += ",fps=30"
        if words:
            captions = {"segments": [{"asset_id": "clip", "in": 0, "out": duration}], "overlays": [],
                        "captions": {"enabled": True, "words": words, "style": {
                            "font": "Arial", "size": 34 if width > height else 38, "color": "#FFFFFF", "position": "bottom"}}}
            shutil.copytree(Path(editor_render.__file__).parent / "fonts", work / "f", ignore=shutil.ignore_patterns("*.txt"))
            editor_render._ass(captions, work / "caption.ass", width, height)
            editor_render.write_srt(captions, output / f"{name}.srt")
            vf += ",ass=caption.ass:fontsdir=f"
        target = output / f"{name}.mp4"
        progress("Rendering video", .4)
        editor_render._run(
            ["ffmpeg", "-y", "-v", "error", "-nostdin", "-progress", "pipe:1", "-filter_threads", "1",
             *editor_render.INPUT_FLAGS, "-ss", str(start), "-threads", "1", "-i", str(source), "-t", str(duration),
             "-map", "0:V:0", "-map", "0:a:0?", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
             "-threads", "2", "-maxrate", "6M", "-bufsize", "12M", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", str(target)],
            work, stop, duration=duration, timeout=max(90, duration * 8),
            on_progress=lambda value: progress("Rendering video", .4 + .58 * value))
        result = media.probe(target, require_audio=False)
        if abs(result["duration"] - duration) > .5:
            raise RuntimeError("The export is incomplete. Retry this range.")
        media.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(target), "-frames:v", "1", "-threads", "1",
                   "-vf", "scale=360:-2", str(output / f"{name}.jpg")], timeout=30)
        editor_render._check(stop)
        for asset in output.iterdir():
            asset.replace(directory / asset.name)
    return {"file": f"{name}.mp4", "cover": f"{name}.jpg", "subtitle": f"{name}.srt" if words else None}


def run(job, bid):
    ready = [c for c in job["clips"] if c.get("batch_id") == bid and c["status"] == "queued"]
    try:
        for clip in ready:
            if clip["status"] == "queued":
                _export(job, clip)
    finally:
        if ready and (job.get("batch_audio") or _linked(job)) and ready[0]["batch_options"]["captions"]:
            transcribe.unload(ready[0]["batch_options"]["lang"])


def _linked_piece(job, clip, progress, stop):
    start, end = clip["start"], clip["end"]
    existing = source_edit._inside(job, clip.get("batch_piece"), media_only=True)
    if existing:
        return existing, clip["batch_piece_audio"]
    editor_render._check(stop)
    progress("Waiting for the video site", None)
    _check_free(job, max(16 * 1024**2, int((end - start) * 2_000_000)))
    directory = Path(job["dir"]) / "clips"
    directory.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".batch-source-", dir=directory) as temporary:
        try:
            part = batch_fetch.fetch(job["source"]["url"], temporary, start, end, stop,
                                     lambda fraction: progress("Downloading selected range", .20 * fraction))
        except (OSError, RuntimeError, subprocess.SubprocessError):
            clip["batch_source_refused"] = True  # local upload can reuse the selection after a download failure
            raise
        editor_render._check(stop)
        info = editor.probe_media(part, "video", max_duration=MAX_CLIP_SECONDS + 2)
        if abs(info["duration"] - (end - start)) > .5:
            raise ValueError("The site sent an incomplete range. Retry or use a local copy.")
        path = directory / f"{clip['id']}.batch-source{part.suffix.lower()}"
        part.replace(path)
    clip.update(batch_piece=str(path), batch_piece_audio=info["has_audio"])
    jobs.save(job)
    return path, info["has_audio"]


def _export(job, clip):
    last = 0

    def progress(step, fraction):
        nonlocal last
        now = time.monotonic()
        if last and now - last < 1.5 and clip.get("prog", {}).get("step") == step:
            return
        last = now
        clip["prog"] = {"step": step, "p": fraction}
        ctx.bump(job["user"])

    with jobs._lock:
        if clip["status"] != "queued":
            return
        clip.update(status="rendering", error=None, prog={})
        clip.pop("batch_source_refused", None)
        jobs.save(job)
    try:
        source = source_edit.whole_source(job)
        stop = _Stop(clip)
        if source:
            out = _write_clip(job, clip, source, progress, stop)
        elif _linked(job):
            source, has_audio = _linked_piece(job, clip, progress, stop)
            out = _write_clip(job, clip, source, lambda step, fraction: progress(step, .20 + .80 * fraction),
                              stop, offset=clip["start"], has_audio=has_audio)
        else:
            raise FileNotFoundError("The source video is missing.")
        clip.update(out, status="done", version=1, made_at=time.time())
    except editor_render.Cancelled:
        clip.update(status="error", error="Batch stopped. Retry to export this clip.")
    except (OSError, RuntimeError, ValueError, TypeError, StorageFull, subprocess.SubprocessError) as error:
        denied = media.section_refused(error)
        clip.update(status="error", batch_source_refused=bool(clip.get("batch_source_refused")) or denied or isinstance(error, batch_fetch.Stalled),
                    error=media.SECTION_REFUSED if denied else safe.friendly(error, 300))
    except Exception:
        log.exception("Unexpected batch export error")
        clip.update(status="error", error="The export stopped unexpectedly. Retry this range.")
    finally:
        clip.pop("prog", None)
        jobs.save(job)


@router.post("/api/jobs/{jid}/batch")
def start(jid: str, body: dict = Body(...)):
    with source_edit._errors():
        auth.throttle("batch-export:" + ctx.uid(), 12, 600)
        job = source_edit._owned(jid)
        clips = submit(job, body)
        return {"job": jobs.public(job), "clips": [c["id"] for c in clips]}


@router.get("/api/jobs/{jid}/batch-source")
def preview(jid: str):
    with source_edit._errors():
        job = source_edit._owned(jid)
        source = source_edit.whole_source(job)
        if source is None or not job.get("duration"):
            raise FileNotFoundError()
        return FileResponse(source, headers={"Cache-Control": "private, max-age=300"})


@router.post("/api/jobs/{jid}/batch/{cid}/retry")
def retry(jid: str, cid: str):
    with source_edit._errors():
        auth.throttle("batch-export:" + ctx.uid(), 12, 600)
        job = source_edit._owned(jid)
        with jobs._lock:
            clip = next((c for c in job["clips"] if c["id"] == cid and c.get("batch_id")), None)
            if not clip:
                raise FileNotFoundError()
            if clip["status"] != "error" or source_edit.busy(uid=job["user"]):
                raise source_edit.Busy("Wait for the active export before retrying a failed clip.")
            if not _linked(job) and source_edit.whole_source(job) is None:
                raise FileNotFoundError()
            clip.update(status="queued", error=None)
            clip.pop("batch_cancelled", None)
            jobs.save(job)
            jobs._q.put(("batch-export", jid, clip["batch_id"]), user=job["user"])
        return jobs.public(job)


@router.post("/api/jobs/{jid}/batch/{bid}/stop")
def stop(jid: str, bid: str):
    with source_edit._errors():
        job = source_edit._owned(jid)
        with jobs._lock:
            active = [c for c in job["clips"] if c.get("batch_id") == bid and c["status"] in ("queued", "rendering")]
            for clip in active:
                clip["batch_cancelled"] = True
                if clip["status"] == "queued":
                    clip.update(status="error", error="Batch stopped. Retry to export this clip.")
            if active:
                jobs.save(job)
        return jobs.public(job)


@router.get("/api/jobs/{jid}/batch/{cid}/captions")
def subtitles(jid: str, cid: str):
    with source_edit._errors():
        job = source_edit._owned(jid)
        clip = next((c for c in job["clips"] if c["id"] == cid and c.get("batch_id") and c["status"] == "done"), None)
        if not clip or not clip.get("subtitle"):
            raise FileNotFoundError()
        path = source_edit._inside(job, Path(job["dir"]) / "clips" / clip["subtitle"])
        if path is None:
            raise FileNotFoundError()
        return FileResponse(path, media_type="application/x-subrip", filename=f"{cid}.srt")
