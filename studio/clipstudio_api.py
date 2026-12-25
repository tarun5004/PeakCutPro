"""HTTP contracts for the generated-clip Studio. The application gate supplies the owner."""
from contextlib import contextmanager
from pathlib import Path
import re
import tempfile

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from . import auth, clipstudio, clipstudio_jobs as work, ctx, jobs, safe

router = APIRouter()
CLIP = "/api/jobs/{jid}/clips/{cid}"
STUDIO = CLIP + "/studio"


@contextmanager
def _errors():
    try:
        yield
    except FileNotFoundError as error:
        raise HTTPException(404, safe.friendly(error)) from None
    except work.StorageFull as error:
        raise HTTPException(507, str(error)) from None
    except work.Busy as error:
        raise HTTPException(409, str(error)) from None
    except (ValueError, OverflowError, RuntimeError) as error:
        raise HTTPException(400, safe.friendly(error)) from None
    except auth.AuthError:
        raise HTTPException(429, "Too many Studio requests. Wait a moment and try again.") from None


def _throttle(action, count):
    auth.throttle(f"clip-studio:{action}:{ctx.uid()}", count, 600)


@contextmanager
def _upload(job, clip, file, max_mb):
    limit = max_mb * 1024 * 1024
    if file.size is not None and not 0 < file.size <= limit:
        raise HTTPException(413, f"Choose a file up to {max_mb} MB.")
    work.begin_upload(job, clip, file.size if file.size is not None else limit)
    try:
        with tempfile.NamedTemporaryFile(prefix=".clip-asset-", dir=clipstudio._dir(job), delete=False) as stream:
            path = Path(stream.name)
            try:
                size = 0
                while chunk := file.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"Choose a file up to {max_mb} MB.")
                    stream.write(chunk)
                stream.close()
                yield path
            finally:
                stream.close()
                path.unlink(missing_ok=True)
    finally:
        work.end_upload(job)


def _add_asset(job, clip, name, data, hide_after=False):
    with jobs._lock:
        work.require_ready(clip)
        assets = clip.setdefault("studio_assets", {})
        prefix = ".after-" if hide_after else ".img-"
        if sum(prefix in file for file in assets) >= (clipstudio.AFTER_MAX * 2 if hide_after else 24):
            raise ValueError("Save the clip with your selected assets before adding more.")
        assets[name] = data
        try:
            jobs.save(job)
        except BaseException:
            assets.pop(name, None)
            raise


@router.post(STUDIO + "/layers")
def layers(jid: str, cid: str, retry: bool = False):
    with _errors():
        _throttle("layers", 150)
        job, clip = work.find(jid, cid)
        return work.layers(job, clip, retry=retry)


@router.post(STUDIO)
def export(jid: str, cid: str, body: dict = Body(default={})):
    with _errors():
        _throttle("export", 30)
        job, clip = work.find(jid, cid)
        work.export(job, clip, body)
        return jobs.public(job)


@router.post(STUDIO + "/music")
def upload_music(jid: str, cid: str, file: UploadFile = File(...)):
    with _errors():
        _throttle("asset", 30)
        job, clip = work.find(jid, cid)
        with _upload(job, clip, file, clipstudio.MUSIC_MAX_MB) as path:
            settings = clipstudio.put_music(job, clip, path, file.filename or "song.mp3")
            try:
                with jobs._lock:
                    work.set_music(job, clip, settings)
            except BaseException:
                (clipstudio._dir(job) / settings["music_file"]).unlink(missing_ok=True)
                raise
        return jobs.public(job)


@router.delete(STUDIO + "/music")
def drop_music(jid: str, cid: str):
    with _errors():
        _throttle("asset", 30)
        job, clip = work.find(jid, cid)
        work.export(job, clip, {}, without_music=True)
        return jobs.public(job)


@router.post(STUDIO + "/music/lib")
def use_music(jid: str, cid: str, body: dict = Body(default={})):
    with _errors():
        _throttle("asset", 30)
        job, clip = work.find(jid, cid)
        with jobs._lock:
            work.set_music(job, clip, clipstudio.library_music(clip, str(body.get("id", ""))))
        return jobs.public(job)


@router.post(STUDIO + "/image")
def upload_image(jid: str, cid: str, file: UploadFile = File(...)):
    with _errors():
        _throttle("asset", 30)
        job, clip = work.find(jid, cid)
        with _upload(job, clip, file, clipstudio.IMG_MAX_MB) as path:
            name = clipstudio.put_image(job, clip, path, file.filename or "picture.png")
            try:
                _add_asset(job, clip, name, {})
            except BaseException:
                (clipstudio._dir(job) / name).unlink(missing_ok=True)
                raise
        return {"file": name}


@router.post(STUDIO + "/after")
def add_after(jid: str, cid: str, body: dict = Body(default={})):
    with _errors():
        _throttle("asset", 30)
        job, clip = work.find(jid, cid)
        other_job, other = work.find(str(body.get("job", "")), str(body.get("clip", "")))
        if other is clip:
            raise ValueError("Choose another clip to play after this one.")
        work.require_ready(other)
        directory = clipstudio._dir(other_job).resolve()
        src = (directory / str(other.get("file") or "")).resolve()
        if src.parent != directory or not src.is_file():
            raise FileNotFoundError("The finished clip could not be found.")
        work.begin_upload(job, clip, src.stat().st_size)
        try:
            item = clipstudio.put_after(job, clip, src, other.get("title") or other.get("hook") or "Untitled clip")
            try:
                _add_asset(job, clip, item["file"], item, hide_after=True)
            except BaseException:
                (clipstudio._dir(job) / item["file"]).unlink(missing_ok=True)
                raise
        finally:
            work.end_upload(job)
        return item


@router.get(CLIP + "/source.jpg")
def source_preview(jid: str, cid: str):
    with _errors():
        job, clip = work.find(jid, cid)
        path = work.source_image(job, clip)
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, no-cache"})


@router.get(CLIP + "/campaign-logo")
def campaign_logo(jid: str, cid: str):
    with _errors():
        job, _clip = work.find(jid, cid)
        path = work.campaign_logo(job)
        if path is None:
            raise FileNotFoundError("This clip has no campaign logo.")
        return FileResponse(path, headers={"Cache-Control": "private, max-age=600"})


@router.get("/api/studio/library")
def library():
    return {kind: [{**item, "url": "/api/studio/lib/" + item["file"]} for item in clipstudio.library().get(kind, [])
                   if clipstudio.lib_file(kind, item["id"])] for kind in ("music", "sounds")}


@router.get("/api/studio/lib/{kind}/{name}")
def library_file(kind: str, name: str):
    if kind not in ("music", "sounds") or not re.fullmatch(r"[a-z0-9-]+\.mp3", name):
        raise HTTPException(404)
    path = clipstudio.LIB / kind / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"})
