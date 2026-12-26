"""Isolate linked-range downloads so a stuck FFmpeg cannot block the batch worker."""
import json
import os
from pathlib import Path
import queue
import signal
import subprocess
import sys
import threading
import time

from . import editor_render, media


class Stalled(TimeoutError):
    pass


def _stop_process(child):
    if child.poll() is not None:
        return
    if os.name == "nt":
        # The venv launcher and yt-dlp can both have descendants. Stop only this worker's tree.
        try:
            subprocess.run(["taskkill.exe", "/PID", str(child.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=7,
                           creationflags=media.NO_WINDOW, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if child.poll() is None:
        child.kill()


def _wait(command, duration, stop, on_progress, *, stalled_after=90, output_dir=None):
    recent = queue.Queue(maxsize=8)
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             creationflags=media.NO_WINDOW, start_new_session=os.name != "nt")

    def read_progress():
        with child.stdout as pipe:
            for line in pipe:
                if line.startswith(b"out_time_us="):
                    try:
                        recent.put_nowait(int(line.split(b"=", 1)[1]) / 1_000_000)
                    except (ValueError, queue.Full):
                        pass

    reader = threading.Thread(target=read_progress, daemon=True)
    reader.start()
    started = advanced_at = time.monotonic()
    position = written = 0
    try:
        while child.poll() is None:
            editor_render._check(stop)
            now = time.monotonic()
            while not recent.empty():
                got = recent.get_nowait()
                if got > position:
                    advanced_at, position = now, got
                    on_progress(min(1, position / duration))
            if output_dir is not None:
                # Some downloads write media without FFmpeg timing. Growth proves activity, not a percentage.
                sizes = []
                for output in output_dir.glob("source.*"):
                    try:
                        sizes.append(output.stat().st_size)
                    except FileNotFoundError:  # the downloader can rename a partial file at any time
                        continue
                size = max(sizes, default=0)
                if size > written:
                    written, advanced_at = size, now
            if now - advanced_at > stalled_after:
                raise Stalled("The download made no progress. Retry or use a local copy.")
            if now - started > max(120, 60 + 6 * duration):
                raise Stalled("The download took too long. Retry or use a local copy.")
            stop.wait(.1)
        editor_render._check(stop)
        if child.returncode:
            raise RuntimeError("The linked video could not be downloaded. Retry or use a local copy.")
    finally:
        _stop_process(child)
        child.wait(timeout=10)
        reader.join(timeout=2)


def fetch(url, directory, start, end, stop, on_progress):
    directory = Path(directory).resolve()
    request = directory / "request.json"
    request.write_text(json.dumps({"url": url, "start": start, "end": end}), encoding="utf-8")
    editor_render._check(stop)
    _wait([sys.executable, "-m", "studio.batch_fetch", str(request)], end - start, stop, on_progress,
          output_dir=directory)
    result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
    if result.get("refused"):
        raise media.SectionRefused(media.SECTION_REFUSED)
    name = result.get("file")
    if not isinstance(name, str) or Path(name).name != name or not (directory / name).is_file():
        raise RuntimeError("The linked video could not be downloaded. Retry or use a local copy.")
    return directory / name


def _worker(request):
    path = Path(request)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not media.site_allowed(data["url"]):
        return 1
    try:
        file = media.download_section(data["url"], path.parent, "source", data["start"], data["end"],
                                      720, exact=True, report_progress=True)
        result = {"file": file.name}
    except Exception as error:
        if not media.section_refused(error):
            return 1
        result = {"refused": True}
    (path.parent / "result.json").write_text(json.dumps(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(_worker(sys.argv[1]))
