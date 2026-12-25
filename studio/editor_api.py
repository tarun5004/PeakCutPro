"""Studio routes, mounted under the application's existing auth and CSRF middleware."""
from contextlib import contextmanager
import json
import re
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from . import config, editor

router = APIRouter(prefix="/api/studio")


@contextmanager
def _errors():
    try:
        yield
    except editor.Conflict as error:
        raise HTTPException(409, str(error)) from None
    except editor.StorageFull as error:
        raise HTTPException(507, str(error)) from None
    except editor.IntakeBusy as error:
        raise HTTPException(429, str(error)) from None
    except (FileNotFoundError, KeyError):
        raise HTTPException(404, "This Studio item was not found.") from None
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    except OSError:
        raise HTTPException(500, "Studio could not read or save this file. Check free disk space and try again.") from None
    except RuntimeError:
        raise HTTPException(400, "Studio could not finish this action. Check the task and try again.") from None


async def _json(request):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > editor.MAX_PROJECT_BYTES:
            raise HTTPException(413, "Project JSON exceeds the 2 MiB limit.")
        body.extend(chunk)
    try:
        value = json.loads(body) if body else {}
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(400, "Send a valid JSON object.") from None
    if not isinstance(value, dict):
        raise HTTPException(400, "Send a JSON object.")
    return value


def _tasks():
    # Importing the router must not start workers, load ASR, or require AI settings.
    from . import editor_tasks
    return editor_tasks


def _write_chunk(stream, chunk):
    stream.write(chunk)
    # Only release reserved bytes once buffered data is visible to disk usage checks.
    stream.flush()


@router.get("/projects")
def projects():
    with _errors():
        result = {"projects": editor.list_projects()}
        if config.env("PEAKCUT_AZURE_STORAGE_ACCOUNT"):
            result["on_demand"] = True
        return result


@router.post("/projects")
async def create(request: Request):
    data = await _json(request)
    with _errors():
        return await run_in_threadpool(editor.create, data)


@router.get("/projects/{pid}")
def project(pid: str):
    with _errors():
        return editor.get(pid)


@router.get("/projects/{pid}/tasks")
def project_tasks(pid: str):
    with _errors():
        return {"tasks": _tasks().list_tasks(pid)}


@router.put("/projects/{pid}")
async def save(pid: str, request: Request):
    data = await _json(request)
    with _errors():
        return await run_in_threadpool(editor.save, pid, data)


@router.post("/projects/{pid}/assets")
async def upload(pid: str, request: Request, kind: str = "video", filename: str = ""):
    with _errors():
        directory = await run_in_threadpool(editor.project_dir, pid)
        if kind not in ("video", "audio"):
            raise ValueError("Asset kind must be video or audio.")
        if not filename or len(filename) > 255 or "\x00" in filename:
            raise ValueError("A media filename of at most 255 characters is required.")
        maximum = editor.MAX_VIDEO_BYTES if kind == "video" else editor.MAX_AUDIO_BYTES
        length = None
        if request.headers.get("content-length"):
            try:
                length = int(request.headers["content-length"])
            except ValueError:
                raise HTTPException(400, "Invalid upload length.") from None
            if length < 0:
                raise HTTPException(400, "Invalid upload length.")
            if length > maximum:
                raise HTTPException(413, "This file exceeds the Studio upload limit.")
        lease = await run_in_threadpool(editor.begin_intake, pid, filename, kind, length, True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(prefix="upload-", suffix=".part", dir=directory, delete=False) as stream:
                temporary = Path(stream.name)
                total = 0
                async for chunk in request.stream():
                    total += len(chunk)
                    if total > maximum:
                        raise HTTPException(413, "This file exceeds the Studio upload limit.")
                    if length is not None and total > length:
                        raise HTTPException(400, "Upload length does not match its declared size.")
                    await run_in_threadpool(_write_chunk, stream, chunk)
                    lease.allocated(total)
            if length is not None and total != length:
                raise HTTPException(400, "Upload length does not match its declared size.")
            return await run_in_threadpool(editor.attach_upload, pid, temporary, filename, kind, lease)
        finally:
            try:
                if temporary is not None:
                    await run_in_threadpool(temporary.unlink, missing_ok=True)
            finally:
                lease.close()


@router.get("/projects/{pid}/assets/{aid}")
def asset(pid: str, aid: str):
    with _errors():
        return FileResponse(editor.asset_path(pid, aid), headers={"Cache-Control": "private, no-cache"})


@router.post("/projects/{pid}/captions")
async def captions(pid: str, request: Request):
    data = await _json(request)
    if not {'lang'} <= set(data) <= {'lang', 'asr_provider'} or not isinstance(data["lang"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", data["lang"]):
        raise HTTPException(400, "Choose a supported spoken language.")
    with _errors():
        return await run_in_threadpool(_tasks().submit, pid, "captions", data)


@router.post("/projects/{pid}/exports")
def export(pid: str):
    with _errors():
        return _tasks().submit(pid, "export")


@router.post("/projects/{pid}/metadata")
def metadata(pid: str):
    with _errors():
        return _tasks().submit(pid, "metadata")


@router.get("/tasks/{tid}")
def task(tid: str):
    with _errors():
        result = _tasks().get(tid)
        if not result:
            raise FileNotFoundError()
        return result


@router.post("/tasks/{tid}/cancel")
def cancel(tid: str):
    with _errors():
        return _tasks().cancel(tid)


@router.post("/tasks/{tid}/retry")
def retry(tid: str):
    with _errors():
        return _tasks().retry(tid)


@router.get("/tasks/{tid}/download")
def download(tid: str, format: str = "mp4"):
    if format not in ("mp4", "srt"):
        raise HTTPException(400, "Choose MP4 or SRT download format.")
    with _errors():
        path = _tasks().download(tid, format)
        return FileResponse(path, filename=f"studio-export.{format}",
                            media_type="video/mp4" if format == "mp4" else "application/x-subrip",
                            headers={"Cache-Control": "private, no-store"})


@router.get("/projects/{pid}/captions.srt")
def srt(pid: str):
    from . import editor_render
    with _errors():
        project = editor.get(pid)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(prefix="captions-", suffix=".srt", dir=editor.project_dir(pid), delete=False) as stream:
                temporary = Path(stream.name)
            editor_render.write_srt(project, temporary)
            return FileResponse(temporary, filename="captions.srt", media_type="application/x-subrip",
                                headers={"Cache-Control": "private, no-store"},
                                background=BackgroundTask(temporary.unlink, missing_ok=True))
        except Exception:
            if temporary:
                temporary.unlink(missing_ok=True)
            raise
