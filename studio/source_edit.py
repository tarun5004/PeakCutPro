"""Read-only source previews and queued, owner-scoped manual clips."""
from contextlib import contextmanager
from io import BytesIO
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse
from PIL import Image

from . import auth, ctx, editor, jobs, media, safe, templates
from .clipstudio_jobs import StorageFull, _check_free

router = APIRouter()
MAX_LENGTH = 180
MAX_PENDING = 4
MAX_GLOBAL_PENDING = 16
WORDS_MAX_BYTES = 16 * 1024 * 1024
WIDTH, HEIGHT, COLS, ROWS = 160, 90, 6, 4


class Busy(Exception):
    pass


@contextmanager
def _errors():
    try:
        yield
    except auth.AuthError as error:
        raise HTTPException(429, str(error)) from None
    except FileNotFoundError:
        raise HTTPException(404, "This video or storyboard picture was not found.") from None
    except StorageFull as error:
        raise HTTPException(507, str(error)) from None
    except Busy as error:
        raise HTTPException(409, str(error)) from None
    except (TypeError, ValueError, OverflowError) as error:
        raise HTTPException(400, safe.friendly(error)) from None


def _owned(jid):
    job = jobs.get(jid) if re.fullmatch(r"[\w-]{8,60}", jid) else None
    if not job or job.get("kind") == "live":
        raise FileNotFoundError()
    return job


def _inside(job, path, *, media_only=False):
    if not path:
        return None
    directory = Path(job["dir"]).resolve()
    path = Path(path).resolve()
    if path.is_relative_to(directory) and path.is_file() and (not media_only or path.suffix.lower() in editor.MEDIA_EXTENSIONS["video"]):
        return path
    return None


def whole_source(job):
    if job.get("video_deleted") or jobs.retention_busy(job):
        return None
    paths = (job.get("source_path"), (job.get("source") or {}).get("path"), *jobs._source_files(job))
    return next((found for path in paths if (found := _inside(job, path, media_only=True))), None)


def _parts(job):
    if jobs.retention_busy(job):
        return
    for clip in job.get("clips", []):
        start, end = clip.get("src_offset"), clip.get("src_end")
        if start is None or end is None or clip.get("status") == "dropped":
            continue
        path = _inside(job, clip.get("src"), media_only=True)
        if path and end > start:
            yield path, start, end


def kept(job):
    """Original-source availability on the job clock without exposing paths."""
    whole = whole_source(job) is not None
    parts = [] if whole else sorted({(start, end) for _, start, end in _parts(job)})
    return {"whole": whole, "here": whole, "parts": parts, "tidy": jobs.tidies_sources(), "until": None}


def _pending(job):
    return int(bool(job.get("source_storyboard_pending"))) + sum(c.get("status") in ("queued", "rendering")
                                                                for c in job["clips"] if c.get("hand"))


def busy(uid=None, job=None):
    if job is not None:
        return bool(_pending(job))
    return any(_pending(j) for j in jobs.all_jobs() if uid is None or j["user"] == uid)


def _slots(job):
    """Called under the jobs lock with admission and intent persistence."""
    if jobs.retention_busy(job):
        raise Busy("Wait for the source video cleanup to finish.")
    active = [(j["user"], _pending(j)) for j in jobs.all_jobs()]
    if sum(n for _, n in active) >= MAX_GLOBAL_PENDING or sum(n for uid, n in active if uid == job["user"]) >= MAX_PENDING:
        raise Busy("Too many timeline requests are being made. Wait for one to finish.")
    if job.get("status") not in ("done", "error") or job.get("cancel_asked"):
        raise Busy("Wait until the processing job has finished before using its timeline.")


def _interval(job, start, end, *, maximum, minimum=0):
    try:
        if isinstance(start, bool) or isinstance(end, bool):
            raise ValueError()
        a, b = sorted((float(start), float(end)))
        duration = float(job.get("duration") or 0)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Choose valid start and end times.") from None
    if not all(math.isfinite(x) for x in (a, b, duration)) or a < 0 or a >= duration or b > duration + .01:
        raise ValueError("Choose times within the video.")
    a, b = round(a, 2), round(min(b, duration), 2)
    if b - a < minimum - .0001 or b - a > maximum + .0001:
        raise ValueError(f"Choose a selection from {minimum} to {maximum} seconds long.")
    return a, b


def link_range(body):
    if not isinstance(body, dict) or set(body) != {"start", "end"}:
        raise ValueError("Choose a start and end time.")
    end = body["end"]
    start, stop = _interval({"duration": end}, body["start"], end, minimum=3, maximum=MAX_LENGTH)
    return [start, stop]


def render_link(job):
    """Download only the selected span, then use the existing manual clip renderer."""
    url = job["source"]["url"]
    start, end = job["source"]["manual_range"]
    job.pop("resume", None)
    jobs._check_cancel(job)
    if job["clips"] and job["clips"][0]["status"] == "done":
        jobs._set(job, status="done", stage="Ready", progress=1.0, error=None)
        return
    jobs._set(job, status="running", stage="Checking the selected range", progress=.04, error=None)
    if not job["duration"]:
        info = media.info(url)
        if info["kind"] != "video" or info["is_live"]:
            raise ValueError("Choose a recorded video for a manual cut.")
        job.update(title=info["title"] or "Video", uploader=info["uploader"], duration=info["duration"])
    start, end = _interval(job, start, end, minimum=3, maximum=MAX_LENGTH)
    if not job["clips"]:
        clip = _new_clip(job, start, end, "")
        clip["hook"] = job["options"].get("hook_text", "")
        clip["reason"] = "Selected by hand from the video link."
        job["clips"].append(clip)
    clip = job["clips"][0]
    clip.update(status="queued", error=None, captions=False)
    if not _inside(job, clip.get("src"), media_only=True):
        jobs._set(job, stage="Downloading the selected range", progress=.12)
        _check_free(job, max(16 * 1024**2, int((end - start) * 3_000_000)))
        directory = Path(job["dir"]) / "clips"
        directory.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="pk-range-") as stage:
            part = media.download_section(url, Path(stage), "source", start, end,
                                          int(job["options"]["quality"]), exact=True)
            jobs._check_cancel(job)
            info = media.probe(part, require_audio=False)
            if info["duration"] < end - start - .25:
                raise ValueError("The site sent an incomplete range. Try again or use a local copy.")
            filename = directory / f"{clip['id']}.src{part.suffix.lower()}"
            shutil.move(str(part), str(filename))
        clip.update(src=str(filename), src_offset=start, src_end=end)
        jobs.save(job)
    jobs._set(job, stage="Rendering your clip", progress=.60)
    render_manual(job, clip)
    if clip["status"] != "done":
        raise RuntimeError(clip.get("error") or "Could not render the selected range.")
    jobs._set(job, status="done", stage="Ready", progress=1.0, error=None)


def _source_for_range(job, start, end):
    source = whole_source(job)
    if source:
        return source, None, None
    piece = next((p for p in _parts(job) if p[1] <= start + .001 and end <= p[2] + .001), None)
    if piece is None:
        raise ValueError("This range is no longer saved. Choose a retained span or add the original video again.")
    return piece


def _words(job, start, end):
    """Read only the selected source transcript, with bounded memory and word count."""
    path = _inside(job, Path(job["dir"]) / "words.json")
    if path is None:
        return []
    try:
        with path.open("rb") as stream:
            data = stream.read(WORDS_MAX_BYTES + 1)
        if len(data) > WORDS_MAX_BYTES:
            return []
        data = json.loads(data)
    except (OSError, ValueError, UnicodeError):
        return []
    if not isinstance(data, list):
        return []
    words = []
    for item in data:
        if not isinstance(item, dict) or not isinstance(item.get("w"), str):
            continue
        a, b = item.get("s"), item.get("e")
        if not isinstance(a, (float, int)) or not isinstance(b, (float, int)) or not start <= a < end or not a <= b:
            continue
        text = " ".join(item["w"].split())[:120]
        if text:
            words.append({"w": text, "s": a, "e": min(b, end)})
            if len(words) >= 3000:
                break
    return words


def _new_clip(job, start, end, heading, *, words=None):
    opts = job.get("options") or {}
    speech = " ".join(w["w"] for w in (_words(job, start, end) if words is None else words)[:8])
    title = (speech or job.get("title") or "Manual clip")[:100]
    existing = {clip["id"] for clip in job["clips"]}
    n = len(existing) + 1
    while f"clip{n:02d}" in existing:
        n += 1
    clip = {"id": f"clip{n:02d}", "start": start, "end": end, "score": 0, "category": "other",
            "hook": (heading or opts.get("hook_text") or title)[:60], "title": title, "description": "", "hashtags": [],
            "highlight_words": [], "reason": "Selected by hand on the source timeline.", "asked": True, "hand": True,
            "style": opts.get("style") or jobs.DEFAULTS["style"], "layout": opts.get("layout") or jobs.DEFAULTS["layout"],
            "captions": opts.get("captions", True), "status": "queued", "version": 0}
    if isinstance(opts.get("look"), dict):
        clip.update(look=templates.clean_look(opts["look"]), template=opts.get("template", ""))
    return clip


def submit(job, body):
    if set(body) - {"start", "end", "hook"} or not isinstance(body.get("hook", ""), str):
        raise ValueError("Choose a start time, end time and optional heading.")
    start, end = _interval(job, body.get("start"), body.get("end"), minimum=3, maximum=MAX_LENGTH)
    requested_hook = " ".join(body.get("hook", "").split())[:60]
    with jobs._lock:
        _slots(job)
        _source_for_range(job, start, end)
        clip = _new_clip(job, start, end, requested_hook)
        job["clips"].append(clip)
        try:
            jobs.save(job)
        except BaseException:
            job["clips"].remove(clip)
            raise
        jobs._q.put(("source-edit", job["id"], clip["id"]), user=job["user"])
    return clip["id"]


def render_manual(job, clip):
    """Use stored media and captions only, with no fallback download or inference."""
    start, end = clip["start"], clip["end"]
    try:
        source, left, right = _source_for_range(job, start, end)
        required = max(16 * 1024**2, int((end - start) * 3_000_000))
        if left is not None:
            owned_piece = _inside(job, clip.get("src"), media_only=True)
            if owned_piece and owned_piece.name.startswith(f"{clip['id']}.src."):
                source, left, right = owned_piece, clip["src_offset"], clip["src_end"]
            else:
                _check_free(job, required + source.stat().st_size)
                directory = Path(job["dir"]) / "clips"
                directory.mkdir(exist_ok=True)
                destination = directory / f"{clip['id']}.src{source.suffix.lower()}"
                with tempfile.TemporaryDirectory(prefix=".source-piece-", dir=directory) as scratch:
                    staged = Path(scratch) / destination.name
                    shutil.copyfile(source, staged)
                    staged.replace(destination)
                source = destination
            clip.update(src=str(source), src_offset=left, src_end=right)
        else:
            job["source_path"] = str(source)
            for key in ("src", "src_offset", "src_end"):
                clip.pop(key, None)
        _check_free(job, required)
        info = media.probe(source, require_audio=False)
        jobs.render_one(job, clip, _words(job, start, end), dimensions=(info["width"], info["height"]))
    except (OSError, ValueError, RuntimeError, StorageFull, subprocess.SubprocessError) as error:
        clip.update(status="error", error=safe.friendly(error, 300))
        jobs.save(job)


def _sheet_file(job, n):
    return _inside(job, Path(job["dir"]) / "sb" / f"{n}.jpg")


def _cached(job):
    storyboard = job.get("sb") or {}
    return storyboard if storyboard.get("n") == 1 and _sheet_file(job, 0) else {}


def _request_sheet(job):
    with jobs._lock:
        existing = _cached(job)
        if existing:
            return {"state": "ready", "sb": existing}
        if job.get("source_storyboard_pending"):
            return {"state": "making", "sb": {}}
        if jobs.retention_busy(job):
            raise Busy("Wait for the source video cleanup to finish.")
        if not whole_source(job) or not job.get("duration"):
            return {"state": "no", "sb": {}}
        if job.get("source_storyboard_error_at", 0) > time.time() - 20:
            return {"state": "no", "sb": {}, "error": "The storyboard could not be made. Try again in a moment."}
        _slots(job)
        job["source_storyboard_pending"] = True
        try:
            jobs.save(job)
        except BaseException:
            job.pop("source_storyboard_pending", None)
            raise
        jobs._q.put(("source-edit", job["id"], None), user=job["user"])
        return {"state": "making", "sb": {}}


def _frame(source, at):
    args = ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{at:.3f}", "-threads", "1", *media.LOCAL_MEDIA_INPUT,
            "-i", str(source), "-an", "-frames:v", "1", "-filter_threads", "1", "-vf",
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1",
            "-c:v", "mjpeg", "-threads", "1", "-f", "image2pipe", "pipe:1"]
    got = subprocess.run(args, capture_output=True, timeout=10, creationflags=media.NO_WINDOW)
    if got.returncode or not got.stdout:
        return None
    with Image.open(BytesIO(got.stdout), formats=["JPEG"]) as frame:
        return frame.convert("RGB")


def render_storyboard(job):
    """Seek a bounded set of source frames without decoding the whole upload."""
    source = whole_source(job)
    try:
        if source is None:
            raise ValueError("The original video is no longer saved.")
        _check_free(job, 4 * 1024**2)
        duration = min(float(job["duration"]), media.probe(source, require_audio=False)["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Could not read the duration of the source video.")
        count = min(COLS * ROWS, max(1, math.ceil(duration)))
        step = duration / count
        sheet = Image.new("RGB", (WIDTH * COLS, HEIGHT * ROWS))
        before = time.monotonic()
        frame = None
        for i in range(count):
            if time.monotonic() - before > 75:
                raise TimeoutError("Reading the timeline pictures took too long.")
            got = _frame(source, min(i * step + step / 2, max(0, duration - .2)))
            if got:
                frame = got
            if frame:
                sheet.paste(frame, (i % COLS * WIDTH, i // COLS * HEIGHT))
        if frame is None:
            raise ValueError("No pictures could be read from this video.")
        directory = Path(job["dir"]) / "sb"
        directory.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".storyboard-", dir=directory) as tmp:
            temporary = Path(tmp) / "0.jpg"
            sheet.save(temporary, "JPEG", quality=80, optimize=True)
            temporary.replace(directory / "0.jpg")
        job["sb"] = {"n": 1, "rows": ROWS, "cols": COLS, "w": WIDTH, "h": HEIGHT, "frames": count,
                     "fps": 1 / step, "step": step}
        job.pop("source_storyboard_error_at", None)
    except (OSError, ValueError, RuntimeError, StorageFull, subprocess.SubprocessError):
        job["source_storyboard_error_at"] = time.time()
    finally:
        job.pop("source_storyboard_pending", None)
        jobs.save(job)


@router.post("/api/jobs/{jid}/range")
def mark(jid: str, body: dict = Body(...)):
    with _errors():
        auth.throttle("source-range:" + ctx.uid(), 20, 600)
        job = _owned(jid)
        cid = submit(job, body)
        return {"job": jobs.public(job), "clip": cid}


@router.post("/api/jobs/{jid}/sb")
def storyboard(jid: str):
    with _errors():
        auth.throttle("source-sheet:" + ctx.uid(), 180, 600)
        return _request_sheet(_owned(jid))


@router.get("/api/jobs/{jid}/sb/{i}.jpg")
def picture(jid: str, i: int):
    with _errors():
        job = _owned(jid)
        path = _sheet_file(job, i) if 0 <= i < _cached(job).get("n", 0) else None
        if path is None:
            raise FileNotFoundError()
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


@router.get("/api/jobs/{jid}/said")
def said(jid: str, a: float, b: float):
    with _errors():
        auth.throttle("source-speech:" + ctx.uid(), 120, 60)
        job = _owned(jid)
        start, end = _interval(job, a, b, maximum=300)
        return {"text": " ".join(w["w"] for w in _words(job, start, end))[:3000]}


@router.get("/api/preview/frames")
def public_link_frames(url: str = ""):
    from . import link_preview
    with _errors():
        auth.throttle("source-link-preview:" + ctx.uid(), 12, 60)
        if len(url) > 500:
            raise ValueError("Paste a full link up to 500 characters.")
        return link_preview.preview(url)
