"""Small public YouTube seek-bar previews without downloading video streams."""
import base64
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from io import BytesIO
import json
import math
import re
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from PIL import Image

from . import media

_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
_WATCH_HOSTS = {"www.youtube.com", "youtube.com", "m.youtube.com"}
_MAX_SHEET_BYTES = 1024 * 1024
_MAX_OUTPUT_BYTES = 160 * 1024
_SLOTS = threading.BoundedSemaphore(2)


def video_id(url):
    """Reduce a supported URL to the video ID before it reaches the extractor."""
    if not media.site_allowed(url):
        raise ValueError("Paste a full link to a supported video site.")
    u = urlsplit(url.strip())
    parts = u.path.strip("/").split("/")
    value = ""
    if u.hostname == "youtu.be" and len(parts) == 1:
        value = parts[0]
    elif u.hostname in _WATCH_HOSTS:
        if parts == ["watch"]:
            value = parse_qs(u.query).get("v", [""])[0]
        elif len(parts) == 2 and parts[0] in ("shorts", "live", "embed"):
            value = parts[1]
    return value if _VIDEO_ID.fullmatch(value) else None


def _sheet_url(url, vid):
    """Only the public, provider-owned storyboard CDN can supply images."""
    if not isinstance(url, str) or len(url) > 2048 or any(ord(ch) < 33 or ord(ch) >= 127 for ch in url):
        return False
    try:
        u = urlsplit(url)
        return (u.scheme == "https" and u.netloc == "i.ytimg.com" and not u.fragment
                and re.fullmatch(rf"/sb/{re.escape(vid)}/storyboard[0-9]*_L[0-9]+/[A-Za-z0-9_-]+\.jpg", u.path) is not None)
    except ValueError:
        return False


def _duration(value):
    try:
        n = float(value)
        return n if math.isfinite(n) and n > 0 else 0
    except (ValueError, TypeError, OverflowError):
        return 0


def _select(info, vid):
    """Extract only selected sheet URLs so the metadata subprocess has small output."""
    duration = _duration(info.get("duration"))
    out = {"duration": duration, "samples": []}
    if (not duration or info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming", "post_live")
            or info.get("availability") not in (None, "public", "unlisted") or _duration(info.get("age_limit")) > 0):
        return {"duration": 0, "samples": []}
    boards = []
    for entry in (info.get("formats") or [])[:250]:
        if entry.get("format_note") != "storyboard":
            continue
        cols, rows, width, height = (entry.get(k) for k in ("columns", "rows", "width", "height"))
        if (not all(type(n) is int and n > 0 for n in (cols, rows, width, height))
                or cols * rows > 100 or width > 320 or height > 180 or (cols * rows * width * height) > 2_000_000):
            continue
        fragments = entry.get("fragments")
        if not isinstance(fragments, list) or not 1 <= len(fragments) <= 4096:
            continue
        fps = _duration(entry.get("fps")) or (cols * rows) / (_duration(fragments[0].get("duration")) or duration)
        if .0001 <= fps <= 60:
            rank = (width < 120, abs(width - 120))
            boards.append((rank, width, height, cols, rows, fps, fragments))
    for _, width, height, cols, rows, fps, fragments in sorted(boards, key=lambda b: b[0]):
        per = cols * rows
        for count in (12, 6):
            samples = []
            for k in range(count):
                frame = min(per * len(fragments) - 1, int((k + .5) * duration * fps / count))
                frag, tile = divmod(frame, per)
                u = fragments[frag].get("url")
                if not _sheet_url(u, vid):
                    break
                samples.append((u, (tile % cols) * width, (tile // cols) * height))
            if len(samples) == count and len({u for u, _, _ in samples}) <= 6:
                return dict(out, width=width, height=height, samples=samples)
    return out


def _probe_in_worker(vid):
    if not _VIDEO_ID.fullmatch(vid):
        return {"duration": 0, "samples": []}
    # One anonymous request path; don't reuse download fallback clients, cookies, or proxies.
    with media._ydl({"proxy": "", "cachedir": False, "socket_timeout": 4, "retries": 0, "extractor_retries": 0,
                     "skip_download": True, "check_formats": False, "ignore_no_formats_error": True, "age_limit": 0,
                     "extractor_args": {"youtube": {"player_client": ["web"], "skip": ["hls", "dash"]}}}) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False, process=False, ie_key="Youtube")
    return _select(info or {}, vid)


def _read_metadata(vid):
    result = subprocess.run([sys.executable, "-m", "studio.link_preview", vid], stdin=subprocess.DEVNULL, capture_output=True, timeout=12,
                            creationflags=media.NO_WINDOW)
    if result.returncode or len(result.stdout) > 40_000:
        return {"duration": 0, "samples": []}
    return json.loads(result.stdout)


def _get_sheet(client, url, deadline):
    with client.stream("GET", url) as response:
        if response.status_code != 200 or response.headers.get("content-type", "").split(";")[0].lower() != "image/jpeg":
            return b""
        if int(response.headers.get("content-length", 0)) > _MAX_SHEET_BYTES:
            return b""
        data = bytearray()
        for chunk in response.iter_raw(chunk_size=32 * 1024):
            data.extend(chunk)
            if len(data) > _MAX_SHEET_BYTES or time.monotonic() > deadline:
                return b""
        return bytes(data)


def _frames(vid, meta):
    samples, frames = (meta.get("samples") or [])[:12], []
    urls = list(dict.fromkeys(url for url, _, _ in samples))
    if not urls or len(urls) > 6 or not all(_sheet_url(url, vid) for url in urls):
        return []
    images = {}
    deadline = time.monotonic() + 7
    try:
        with httpx.Client(timeout=httpx.Timeout(2.5), follow_redirects=False, trust_env=False,
                          headers={"Accept-Encoding": "identity", "Accept": "image/jpeg"}) as client:
            with ThreadPoolExecutor(max_workers=3) as executor:
                sheets = list(executor.map(lambda url: _get_sheet(client, url, deadline), urls))
        for url, data in zip(urls, sheets):
            with Image.open(BytesIO(data), formats=["JPEG"]) as image:
                if image.width * image.height > 2_000_000:
                    return []
                images[url] = image.convert("RGB")
        w, h = meta["width"], meta["height"]
        total = 0
        for url, x, y in samples:
            sheet = images[url]
            if min(x, y) < 0 or x + w > sheet.width or y + h > sheet.height or min(w, h) <= 0:
                return []
            with BytesIO() as stream:
                frame = sheet.crop((x, y, x + w, y + h))
                frame.thumbnail((160, 100))
                frame.save(stream, "JPEG", quality=64)
                encoded = "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode("ascii")
                total += len(encoded)
                if total > _MAX_OUTPUT_BYTES:
                    return []
                frames.append(encoded)
    except (OSError, ValueError, TypeError, httpx.HTTPError, httpx.StreamError, Image.DecompressionBombError):
        return []
    return frames


@lru_cache(maxsize=16)
def _preview(vid, cache_window):
    try:
        meta = _read_metadata(vid)
        return {"duration": meta["duration"], "frames": _frames(vid, meta)}
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return {"duration": 0, "frames": []}


def preview(url):
    vid = video_id(url)
    if vid is None or not _SLOTS.acquire(blocking=False):
        return {"duration": 0, "frames": []}
    try:
        return _preview(vid, int(time.monotonic()) // 300)
    finally:
        _SLOTS.release()


if __name__ == "__main__":
    try:
        print(json.dumps(_probe_in_worker(sys.argv[1])))
    except Exception:
        print('{"duration":0,"samples":[]}')
