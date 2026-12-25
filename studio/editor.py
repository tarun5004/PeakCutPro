"""Owner-scoped, non-destructive Studio projects. No AI or clip pipeline runs here."""
import copy
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import uuid

from . import config, ctx, load

MAX_PROJECT_BYTES = 2 * 1024 * 1024
MAX_VIDEO_BYTES = 1024 * 1024 * 1024
MAX_AUDIO_BYTES = 100 * 1024 * 1024
MAX_DURATION = 1800
EDITABLE = {"name", "canvas", "segments", "captions", "overlays", "music", "post"}
FONTS = {"Arial", "DejaVu Sans", "Poppins ExtraBold", "Anton", "Bangers", "Montserrat ExtraBold", "Noto Sans"}
MEDIA_EXTENSIONS = {"video": {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".ts", ".mpeg", ".mpg"},
                    "audio": {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"}}
_locks = {}
_guard = threading.Lock()
_ID = re.compile(r"[a-f0-9]{32}\Z")
MAX_INTAKES = 4
_intake_guard = threading.Lock()
_intakes = {}


class Conflict(ValueError):
    """A newer draft was saved. Reload before applying this edit."""


class StorageFull(OSError):
    """There is insufficient free disk or account storage for this intake."""


class IntakeBusy(RuntimeError):
    """Another intake currently owns the available upload/copy slot."""


class _Intake:
    def __init__(self, uid, pid, streamed):
        self.uid, self.pid, self.streamed = uid, pid, streamed
        self.budget = self.materialized = 0

    def allocated(self, size):
        with _intake_guard:
            self.materialized = size

    def close(self):
        with _intake_guard:
            if _intakes.get(self.uid) is self:
                del _intakes[self.uid]


def intake_busy(uid=None):
    """Active raw streams and source copies, for parent idle/deletion/storage guards."""
    with _intake_guard:
        return bool(_intakes) if uid is None else uid in _intakes


def _preflight(pid, filename, kind, size):
    project = _read(pid)
    if kind not in ("video", "audio"):
        raise ValueError("Asset kind must be video or audio.")
    if any(a["kind"] == kind for a in project["assets"]):
        raise ValueError(f"This project already has its {kind} asset. Create a new project for another source.")
    filename = _text(filename, 255, "Filename", empty=False).replace("\\", "/").rsplit("/", 1)[-1]
    if Path(filename).suffix.lower() not in MEDIA_EXTENSIONS[kind]:
        raise ValueError("Choose a supported video or music file extension.")
    maximum = MAX_VIDEO_BYTES if kind == "video" else MAX_AUDIO_BYTES
    if size is not None and (type(size) is not int or not 0 < size <= maximum):
        raise ValueError(f"The {kind} file is empty or exceeds its {maximum // (1024 * 1024)} MiB limit.")
    return project, filename, maximum if size is None else size


def _storage_check(pid, additional, lease):
    """Called under _intake_guard; live bytes include any staging already on disk."""
    reserved = sum(max(0, item.budget - item.materialized) for item in _intakes.values() if item is not lease)
    free = shutil.disk_usage(_directory(pid)).free
    if free - reserved - additional < load.MIN_FREE_DISK_GB * 1e9:
        raise StorageFull("There isn't enough free disk space for this file and the disk safety reserve. Delete older files and try again.")
    total = 0
    for root, _dirs, files in os.walk(config.user_dir(ctx.uid())):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except FileNotFoundError:
                pass
    if total + additional > config.MAX_USER_GB * 1e9:
        raise StorageFull("There isn't room for this file in your account storage, including its temporary copy. Delete older videos and try again.")


def begin_intake(pid, filename, kind, size=None, streamed=False):
    """Reserve one owner slot and bounded disk bytes before receiving/copying any media.

    Unknown-length streams reserve their kind's maximum. Raw uploads reserve both staging
    and the final copy; existing job media reserves only the extra copy, never the original.
    """
    uid = ctx.uid()
    lease = _Intake(uid, pid, streamed)
    with _intake_guard:
        if uid in _intakes:
            raise IntakeBusy("Another Studio upload or import is in progress for your account. Wait for it to finish.")
        if len(_intakes) >= MAX_INTAKES:
            raise IntakeBusy("Studio has too many uploads or imports in progress. Try again shortly.")
        _intakes[uid] = lease
    try:
        with _lock(pid):
            _project, name, admitted = _preflight(pid, filename, kind, size)
            with _intake_guard:
                budget = admitted * (2 if streamed else 1) + MAX_PROJECT_BYTES
                _storage_check(pid, budget, lease)
                lease.filename, lease.kind, lease.input_limit = name, kind, admitted
                lease.budget = budget
        return lease
    except BaseException:
        lease.close()
        raise


def _root():
    home = config.user_dir(ctx.uid()).resolve()
    root = (home / "studio" / "projects").resolve()
    if not root.is_relative_to(home):
        raise FileNotFoundError("Project not found.")
    return root


def _directory(pid):
    if not isinstance(pid, str) or not _ID.fullmatch(pid):
        raise FileNotFoundError("Project not found.")
    root = _root()
    path = root / pid
    if not path.resolve().is_relative_to(root):
        raise FileNotFoundError("Project not found.")
    return path


def _lock(pid):
    key = str(_directory(pid))
    with _guard:
        return _locks.setdefault(key, threading.RLock())


def _read(pid):
    try:
        path = _directory(pid) / "project.json"
        if path.stat().st_size > MAX_PROJECT_BYTES:
            raise FileNotFoundError("Project not found.")
        project = json.loads(path.read_text(encoding="utf-8"))
        if project.get("id") != pid or project.get("user") != ctx.uid():
            raise FileNotFoundError("Project not found.")
        return project
    except (OSError, ValueError, AttributeError):
        raise FileNotFoundError("Project not found.") from None


def project_dir(pid):
    """Return only an existing, owned project directory."""
    _read(pid)
    return _directory(pid)


def public(project):
    result = {k: copy.deepcopy(project[k]) for k in ("id", "revision", "name", "created", "updated",
              "canvas", "segments", "captions", "overlays", "music", "post")}
    result["assets"] = [{k: a[k] for k in ("id", "kind", "name", "duration", "width", "height", "has_audio")}
                        | {"url": f"/api/studio/projects/{project['id']}/assets/{a['id']}"}
                        for a in project["assets"]]
    return result


def get(pid, private=False):
    with _lock(pid):
        project = _read(pid)
        return project if private else public(project)


def list_projects():
    result = []
    for path in _root().glob("*/project.json"):
        try:
            project = get(path.parent.name)
        except FileNotFoundError:
            continue
        result.append({k: project[k] for k in ("id", "name", "revision", "created", "updated")})
    return sorted(result, key=lambda p: p["updated"], reverse=True)


def _encoded(data):
    try:
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Project must contain valid JSON values.") from None
    if len(body) > MAX_PROJECT_BYTES:
        raise ValueError("Project is too large. The limit is 2 MiB.")
    return body


def _write(project):
    body = _encoded(project)
    directory = _directory(project["id"])
    temporary = directory / (uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, directory / "project.json")
    finally:
        temporary.unlink(missing_ok=True)
    ctx.bump()


def _object(value, keys, name):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f"{name} has invalid fields.")
    return value


def _text(value, maximum, name, empty=True):
    if not isinstance(value, str) or len(value) > maximum or "\x00" in value or (not empty and not value.strip()):
        raise ValueError(f"{name} must be text of at most {maximum} characters.")
    return value


def _number(value, low, high, name):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or (isinstance(value, float) and not math.isfinite(value)) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}.")
    return value


def _color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("Colors must use #RRGGBB.")


def _items(value, maximum, name):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f"{name} allows at most {maximum} items.")
    ids = set()
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", item["id"]):
            raise ValueError(f"{name} needs valid item IDs.")
        if item["id"] in ids:
            raise ValueError(f"{name} IDs must be unique.")
        ids.add(item["id"])
    return value


def _validate(project):
    _text(project["name"], 120, "Project name", empty=False)
    canvas = _object(project["canvas"], ("aspect", "fit", "background", "resolution"), "Canvas")
    if canvas["aspect"] not in ("9:16", "16:9", "1:1") or canvas["fit"] not in ("crop", "contain"):
        raise ValueError("Choose a supported canvas aspect and fit.")
    if type(canvas["resolution"]) is not int or canvas["resolution"] not in (720, 1080):
        raise ValueError("Resolution must be 720 or 1080.")
    _color(canvas["background"])
    assets = {a["id"]: a for a in project["assets"]}
    duration = 0
    for segment in _items(project["segments"], 100, "Segments"):
        _object(segment, ("id", "asset_id", "in", "out", "crop", "volume"), "Segment")
        asset = assets.get(segment["asset_id"]) if isinstance(segment["asset_id"], str) else None
        if not asset or asset["kind"] != "video":
            raise ValueError("Segments must refer to this project's video.")
        _number(segment["in"], 0, asset["duration"], "Segment start")
        _number(segment["out"], 0, asset["duration"], "Segment end")
        if segment["out"] <= segment["in"]:
            raise ValueError("A segment's end must follow its start.")
        crop = _object(segment["crop"], ("x", "y", "w", "h"), "Crop")
        for axis in ("x", "y", "w", "h"):
            _number(crop[axis], 0, 1, "Crop " + axis)
        if crop["w"] <= 0 or crop["h"] <= 0 or crop["x"] + crop["w"] > 1.000001 or crop["y"] + crop["h"] > 1.000001:
            raise ValueError("Crop must stay inside the source image.")
        _number(segment["volume"], 0, 2, "Original audio volume")
        duration += segment["out"] - segment["in"]
    captions = _object(project["captions"], ("enabled", "lang", "style", "words"), "Captions")
    if type(captions["enabled"]) is not bool or not isinstance(captions["lang"], str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,24}", captions["lang"]):
        raise ValueError("Captions need an enabled flag and a language code.")
    if not isinstance(captions["style"], dict):
        raise ValueError("Caption style must be an object.")
    style = captions["style"]
    style.setdefault("highlight", False)
    style.setdefault("highlight_color", "#a5b4fc")
    _object(style, ("font", "size", "color", "position", "highlight", "highlight_color"), "Caption style")
    if not isinstance(style["font"], str) or style["font"] not in FONTS or style["position"] not in ("top", "center", "bottom"):
        raise ValueError("Choose a supported caption font and position.")
    if type(style["highlight"]) is not bool:
        raise ValueError("Word highlighting must be on or off.")
    _color(style["highlight_color"])
    _number(style["size"], 12, 200, "Caption size")
    _color(style["color"])
    for word in _items(captions["words"], 20000, "Caption words"):
        _object(word, ("id", "asset_id", "w", "s", "e"), "Caption word")
        asset = assets.get(word["asset_id"]) if isinstance(word["asset_id"], str) else None
        if not asset or asset["kind"] != "video":
            raise ValueError("Captions must refer to this project's video.")
        _text(word["w"], 500, "Caption word", empty=False)
        _number(word["s"], 0, asset["duration"], "Word start")
        _number(word["e"], 0, asset["duration"], "Word end")
        if word["e"] <= word["s"]:
            raise ValueError("A word's end must follow its start.")
    for overlay in _items(project["overlays"], 50, "Overlays"):
        _object(overlay, ("id", "text", "start", "end", "x", "y", "size", "color"), "Overlay")
        _text(overlay["text"], 2000, "Overlay text", empty=False)
        _number(overlay["start"], 0, duration, "Overlay start")
        _number(overlay["end"], 0, duration, "Overlay end")
        if overlay["end"] <= overlay["start"]:
            raise ValueError("An overlay's end must follow its start.")
        _number(overlay["x"], 0, 1, "Overlay x")
        _number(overlay["y"], 0, 1, "Overlay y")
        _number(overlay["size"], 12, 200, "Overlay size")
        _color(overlay["color"])
    music = project["music"]
    if music is not None:
        _object(music, ("asset_id", "volume"), "Music")
        asset = assets.get(music["asset_id"]) if isinstance(music["asset_id"], str) else None
        if not asset or asset["kind"] != "audio":
            raise ValueError("Music must refer to this project's audio asset.")
        _number(music["volume"], 0, 2, "Music volume")
    post = _object(project["post"], ("title", "description", "hashtags"), "Post text")
    _text(post["title"], 100, "Post title")
    _text(post["description"], 5000, "Post description")
    if not isinstance(post["hashtags"], list) or len(post["hashtags"]) > 30:
        raise ValueError("Use at most 30 hashtags.")
    for tag in post["hashtags"]:
        _text(tag, 100, "Hashtag", empty=False)
    _encoded(project)


def create(data=None):
    data = {} if data is None else data
    if not isinstance(data, dict) or set(data) - {"name", "job_id", "clip_id"}:
        raise ValueError("A new project accepts name, job_id and clip_id only.")
    name = _text(data.get("name", "Untitled project"), 120, "Project name", empty=False).strip()
    for key in ("job_id", "clip_id"):
        if key in data and (not isinstance(data[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", data[key])):
            raise ValueError(f"A valid {key} is required when importing media.")
    if "clip_id" in data and "job_id" not in data:
        raise ValueError("Choose a video before choosing its clip.")
    pid = uuid.uuid4().hex
    now = time.time()
    project = {"id": pid, "user": ctx.uid(), "revision": 0, "name": name, "created": now, "updated": now,
               "assets": [], "canvas": {"aspect": "9:16", "fit": "contain", "background": "#000000", "resolution": 720},
               "segments": [], "captions": {"enabled": True, "lang": "en", "style": {"font": "Arial", "size": 48,
               "color": "#ffffff", "position": "bottom", "highlight": False,
               "highlight_color": "#a5b4fc"}, "words": []}, "overlays": [], "music": None,
               "post": {"title": "", "description": "", "hashtags": []}}
    _validate(project)
    directory = _directory(pid)
    directory.mkdir(parents=True)
    try:
        with _lock(pid):
            _write(project)
            if data.get("job_id"):
                return import_job(pid, data["job_id"], data.get("clip_id"))
        return public(project)
    except Exception:
        shutil.rmtree(directory)
        raise


def save(pid, data):
    with _lock(pid):
        project = _read(pid)
        if not isinstance(data, dict) or set(data) - EDITABLE - {"revision"}:
            raise ValueError("Only editable project fields and revision can be saved.")
        revision = data.get("revision")
        if type(revision) is not int or revision < 0:
            raise ValueError("A valid project revision is required.")
        if revision != project["revision"]:
            raise Conflict("This project changed. Reload the latest draft before saving again.")
        project.update(copy.deepcopy({k: v for k, v in data.items() if k in EDITABLE}))
        _validate(project)
        project.update(revision=revision + 1, updated=time.time())
        _write(project)
        return public(project)


def asset_path(pid, aid):
    project = get(pid, private=True)
    asset = next((a for a in project["assets"] if a["id"] == aid), None)
    if not asset:
        raise FileNotFoundError("Asset not found.")
    directory = _directory(pid)
    name = asset.get("filename", "")
    path = directory / "assets" / name
    if not re.fullmatch(r"[a-f0-9]{32}\.[a-z0-9]{1,8}", name) or not path.resolve().is_relative_to(directory.resolve()) or not path.is_file():
        raise FileNotFoundError("Asset not found.")
    return path


def probe_media(path, kind, *, max_duration=MAX_DURATION):
    """Read stream metadata locally, including videos which have no audio stream."""
    if kind not in ("video", "audio"):
        raise ValueError("Asset kind must be video or audio.")
    try:
        completed = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
            "-format_whitelist", "mov,matroska,webm,avi,mpegts,mpeg,ogg,aac,mp3,wav,flac",
            "-print_format", "json", "-show_format", "-show_streams", str(Path(path).resolve())],
            capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if completed.returncode:
            raise ValueError("This media file could not be read.")
        data = json.loads(completed.stdout)
        streams = data.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
        audio = any(s.get("codec_type") == "audio" for s in streams)
        if (kind == "video" and not video) or (kind == "audio" and (not audio or video)):
            raise ValueError("Choose a video file for the source or an audio-only file for music.")
        duration = float(data.get("format", {}).get("duration", (video or {}).get("duration", 0)))
        _number(duration, .001, max_duration if kind == "video" else math.inf, "Media duration in seconds")
        width, height = (int(video["width"]), int(video["height"])) if video else (0, 0)
        if video:
            if width < 16 or height < 16 or width * height > 3840 * 2160:
                raise ValueError("Video resolution must be between 16 pixels and 4K.")
            rotation = next((s.get("rotation", 0) for s in video.get("side_data_list", []) if "rotation" in s), 0)
            if abs(float(rotation)) % 180 == 90:
                width, height = height, width
        return {"duration": duration, "width": width, "height": height, "has_audio": audio}
    except (OSError, subprocess.TimeoutExpired, KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("This media file could not be read. Check the format and try again.") from None


def attach_upload(pid, temp_path, filename, kind, lease=None):
    """Copy a trusted server-side temporary file. Never called with a client filesystem path."""
    source = Path(temp_path)
    size = source.stat().st_size
    own_lease = lease is None
    if own_lease:
        lease = begin_intake(pid, filename, kind, size)
    try:
        return _attach_copy(pid, source, filename, kind, size, lease)
    finally:
        if own_lease:
            lease.close()


def _attach_copy(pid, source, filename, kind, size, lease):
    with _lock(pid):
        project, filename, _maximum = _preflight(pid, filename, kind, size)
        suffix = Path(filename).suffix.lower()
        with _intake_guard:
            if (_intakes.get(ctx.uid()) is not lease or lease.pid != pid or lease.kind != kind
                    or lease.filename != filename or size > lease.input_limit):
                raise ValueError("This media intake reservation is no longer valid.")
            # The streamed temporary file (if any) is now included in measured owner/disk use.
            _storage_check(pid, size + MAX_PROJECT_BYTES, lease)
        aid = uuid.uuid4().hex
        directory = _directory(pid) / "assets"
        directory.mkdir(exist_ok=True)
        target = directory / (aid + suffix)
        try:
            # Copy a bounded stream, so even a changing temporary file cannot evade admission limits.
            with source.open("rb") as original, target.open("xb") as copied:
                total = 0
                while chunk := original.read(1024 * 1024):
                    total += len(chunk)
                    if total > size:
                        raise ValueError("This media file changed while being imported. Try again.")
                    copied.write(chunk)
                    copied.flush()
                    lease.allocated((size if lease.streamed else 0) + total)
            if total != size:
                raise ValueError("This media file changed while being imported. Try again.")
            info = probe_media(target, kind)
            asset = {"id": aid, "kind": kind, "name": filename, "filename": target.name, **info}
            project["assets"].append(asset)
            if kind == "video":
                project["segments"] = [{"id": uuid.uuid4().hex, "asset_id": aid, "in": 0, "out": info["duration"],
                                       "crop": {"x": 0, "y": 0, "w": 1, "h": 1}, "volume": 1}]
            else:
                project["music"] = {"asset_id": aid, "volume": .2}
            project.update(revision=project["revision"] + 1, updated=time.time())
            _validate(project)
            _write(project)
            return public(project)
        except Exception:
            target.unlink(missing_ok=True)
            raise


def import_job(pid, jid, cid=None):
    """Copy existing owned media, independent of job cleanup or the AI clip pipeline."""
    from . import jobs
    project_dir(pid)
    if not isinstance(jid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", jid):
        raise FileNotFoundError("Video not found.")
    job = jobs.get(jid)
    if not job:
        raise FileNotFoundError("Video not found.")
    base = Path(job["dir"]).resolve()
    clip = None
    original = next((Path(p) for p in (job.get("source_path"), job.get("source", {}).get("path"))
                     if isinstance(p, str) and Path(p).is_file() and Path(p).resolve().is_relative_to(base)), None)
    if cid is not None:
        if not isinstance(cid, str):
            raise FileNotFoundError("Clip not found.")
        clip = next((c for c in job.get("clips", []) if c.get("id") == cid and c.get("status") == "done"), None)
        if not clip or not clip.get("file"):
            raise FileNotFoundError("Completed clip not found.")
        source = original if clip.get("analysis") and original else base / "clips" / clip["file"]
    else:
        if not original:
            raise ValueError("The original video is no longer available. Upload it again.")
        source = original
    if not source.resolve().is_relative_to(base) or not source.is_file():
        raise FileNotFoundError("The requested video file is no longer available.")
    project = attach_upload(pid, source, source.name, "video")
    if clip and source == original:
        return _import_clip_timeline(pid, project, base, job, clip)
    return project


def _import_clip_timeline(pid, project, base, job, clip):
    """Set the project trim and captions in original source seconds."""
    segment = project["segments"][0]
    asset = project["assets"][0]
    start = max(0., float(clip["start"]))
    end = min(asset["duration"], float(clip["end"]))
    if end <= start:
        raise ValueError("The clip does not fit within the original video.")
    segment.update({"in": start, "out": end})
    captions = project["captions"]
    language = job.get("lang")
    if isinstance(language, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,24}", language):
        captions["lang"] = language
    words_path = base / "words.json"
    try:
        with words_path.open("rb") as stream:
            raw = stream.read(8_000_001)
        words = json.loads(raw) if len(raw) <= 8_000_000 else []
    except (OSError, ValueError):
        words = []
    for word in words if isinstance(words, list) else []:
        if len(captions["words"]) >= 20000:
            break
        if not isinstance(word, dict) or not isinstance(word.get("w"), str) or not word["w"].strip():
            continue
        a, b = word.get("s"), word.get("e")
        if not all(type(value) in (int, float) and math.isfinite(value) for value in (a, b)):
            continue
        if 0 <= a < b and a < end and b > start:
            captions["words"].append({"id": uuid.uuid4().hex, "asset_id": asset["id"],
                                      "w": word["w"][:500], "s": a, "e": min(asset["duration"], b)})
    post = {"title": clip.get("title") or "", "description": clip.get("description") or "",
            "hashtags": clip.get("hashtags") or []}
    return save(pid, {"revision": project["revision"], "segments": [segment], "captions": captions, "post": post})
