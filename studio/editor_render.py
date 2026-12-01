"""Non-destructive Studio timeline export. Only server-built filters reach FFmpeg."""
from collections import deque
import json
import math
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

MAX_WORDS = 20000
MAX_OUTPUT_BYTES = 8 * 1024**3
DIRECT_FORMATS = "mov,matroska,webm,avi,mpegts,mpeg,ogg,aac,mp3,wav,flac"
INPUT_FLAGS = ["-protocol_whitelist", "file,pipe", "-format_whitelist", DIRECT_FORMATS]


class Cancelled(Exception):
    """The user stopped this operation."""


def _check(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise Cancelled("Studio task cancelled.")


def mapped_words(project):
    """Clip source words against each selected segment, then project onto output time."""
    source = sorted(project["captions"]["words"], key=lambda w: (w["s"], w["e"]))
    out, offset = [], 0.0
    for segment in project["segments"]:
        for word in source:
            if word["s"] >= segment["out"]:
                break
            if word["asset_id"] != segment["asset_id"]:
                continue
            start, end = max(word["s"], segment["in"]), min(word["e"], segment["out"])
            if end > start:
                if len(out) >= MAX_WORDS:
                    raise ValueError("Selected segments expand captions beyond 20,000 output words. Remove repeated segments or words.")
                out.append({"w": word["w"], "s": offset + start - segment["in"],
                            "e": offset + end - segment["in"]})
        offset += segment["out"] - segment["in"]
    return out


def _groups(words):
    group = []
    for word in words:
        if group and (len(group) >= 6 or len(" ".join(w["w"] for w in group)) + len(word["w"]) > 42
                      or word["s"] - group[-1]["e"] > .5 or word["e"] - group[0]["s"] > 3):
            yield group
            group = []
        group.append(word)
    if group:
        yield group


def _stamp(seconds, ass=False):
    scale = 100 if ass else 1000
    value = max(0, round(seconds * scale))
    hours, rest = divmod(value, 3600 * scale)
    minutes, rest = divmod(rest, 60 * scale)
    seconds, fraction = divmod(rest, scale)
    return (f"{hours}:{minutes:02}:{seconds:02}.{fraction:02}" if ass else
            f"{hours:02}:{minutes:02}:{seconds:02},{fraction:03}")


def write_srt(project, path):
    lines = []
    for i, group in enumerate(_groups(mapped_words(project)), 1):
        text = " ".join(w["w"].replace("\r", " ").replace("\n", " ") for w in group)
        # Keep SRT text literal rather than interpreting user-supplied HTML tags.
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines.append(f"{i}\n{_stamp(group[0]['s'])} --> {_stamp(max(w['e'] for w in group))}\n{text}\n")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def _escape(text):
    # Full-width braces/slash make ASS overrides impossible while preserving readable text.
    return text.replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\r", "").replace("\n", r"\N")


def _color(rgb):
    return "&H00" + rgb[5:7] + rgb[3:5] + rgb[1:3]


def _ass(project, path, width, height):
    from .editor import FONTS
    style = project["captions"]["style"]
    font = style["font"] if style["font"] in FONTS else "Arial"
    alignment = {"top": 8, "center": 5, "bottom": 2}[style["position"]]
    header = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Caption,{font},{style['size']},{_color(style['color'])},&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,2,0,{alignment},36,36,60,1\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    events = []

    def event(start, end, text, layer=0):
        events.append(f"Dialogue: {layer},{_stamp(start, True)},{_stamp(end, True)},Caption,,0,0,0,,{text}\n")

    if project["captions"]["enabled"]:
        for group in _groups(mapped_words(project)):
            start, end = group[0]["s"], max(w["e"] for w in group)
            if style.get("highlight"):
                # Partition at every word boundary so overlapping source timestamps never double-draw.
                boundaries = sorted({start, end, *(w[k] for w in group for k in ("s", "e"))})
                for lo, hi in zip(boundaries, boundaries[1:]):
                    active = next((i for i, w in enumerate(group) if w["s"] <= lo < w["e"]), None)
                    parts = [((r"{\c" + _color(style["highlight_color"]) + "&}") if i == active else "")
                             + _escape(w["w"]) + (r"{\r}" if i == active else "") for i, w in enumerate(group)]
                    event(lo, hi, " ".join(parts))
            else:
                event(start, end, " ".join(_escape(w["w"]) for w in group))
    for overlay in project["overlays"]:
        tags = (r"{\an5\pos(" + f"{round(overlay['x']*width)},{round(overlay['y']*height)}"
                + r")\fnArial\fs" + str(overlay["size"]) + r"\c" + _color(overlay["color"]) + "&}")
        event(overlay["start"], overlay["end"], tags + _escape(overlay["text"]), 1)
    path.write_text(header + "".join(events), encoding="utf-8")


def _run(command, cwd, cancel_event=None, on_progress=None, duration=1, timeout=1800, check_storage=None):
    """Drain both pipes, poll cancellation, and always reap the process, even without progress."""
    _check(cancel_event)
    proc = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    progress = queue.Queue(maxsize=64)
    errors = deque(maxlen=32)

    def drain(stream, is_progress):
        try:
            for raw in iter(stream.readline, b""):
                line = raw.decode("utf-8", errors="replace").strip()
                if is_progress and line.startswith("out_time_us="):
                    try:
                        progress.put_nowait(min(1, max(0, int(line.split("=", 1)[1]) / 1e6 / duration)))
                    except (ValueError, queue.Full):
                        pass
                elif not is_progress:
                    errors.append(line[-1000:])
        finally:
            stream.close()

    readers = [threading.Thread(target=drain, args=(proc.stdout, True), daemon=True),
               threading.Thread(target=drain, args=(proc.stderr, False), daemon=True)]
    for reader in readers:
        reader.start()
    started, checked = time.monotonic(), 0.0
    try:
        while proc.poll() is None:
            _check(cancel_event)
            now = time.monotonic()
            if now - started > timeout:
                raise RuntimeError("The media operation took too long. Try a shorter edit or lower resolution.")
            if check_storage is not None and now - checked >= 1:
                check_storage()
                checked = now
            while not progress.empty():
                value = progress.get_nowait()
                if on_progress:
                    on_progress(value)
            if cancel_event is not None:
                cancel_event.wait(.05)
            else:
                time.sleep(.05)
        _check(cancel_event)
        if proc.returncode:
            # Raw FFmpeg stderr can contain private paths and media-controlled strings.
            raise RuntimeError("FFmpeg could not process this media. Check the file and chosen crop, then try again.")
        if on_progress:
            on_progress(1)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        proc.wait()
        for reader in readers:
            reader.join(timeout=3)


def _dimensions(canvas):
    short = canvas["resolution"]
    long = short * 16 // 9
    return {"9:16": (short, long), "16:9": (long, short), "1:1": (short, short)}[canvas["aspect"]]


def _verify_export(path, duration, width, height):
    """FFmpeg can return zero at -fs. Check both picture and sound, not just container length."""
    try:
        probe = subprocess.run(["ffprobe", "-v", "error", *INPUT_FLAGS, "-show_streams", "-show_format",
                                "-of", "json", str(path)], capture_output=True, timeout=30,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        info = json.loads(probe.stdout)
        video = next(s for s in info["streams"] if s["codec_type"] == "video")
        audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
        tolerance = max(.15, min(.5, duration * .001))
        if (probe.returncode or (int(video["width"]), int(video["height"])) != (width, height)
                or any(abs(float(stream["duration"])-duration) > tolerance for stream in (video, audio))):
            raise ValueError()
    except (OSError, ValueError, KeyError, StopIteration, subprocess.TimeoutExpired):
        raise RuntimeError("The rendered media is incomplete. Check free disk space or shorten the timeline, then retry.") from None


def render_project(project, assets, destination, on_progress=None, cancel_event=None):
    _check(cancel_event)
    if not project["segments"]:
        raise ValueError("Add at least one video segment before exporting.")
    mapped_words(project)  # Fail bounded-output validation before decoding any media.
    destination = Path(destination)
    duration = sum(s["out"] - s["in"] for s in project["segments"])
    width, height = _dimensions(project["canvas"])
    metadata = {a["id"]: a for a in project["assets"]}
    from . import load

    def storage():
        for directory in (work, destination.parent):
            if shutil.disk_usage(directory).free < load.MIN_FREE_DISK_GB * 1e9:
                raise OSError("Export stopped because free disk space reached the safety reserve. Delete older files and retry.")
        # Tasks additionally enforce owner quota through this progress callback.
        if on_progress:
            on_progress(last_progress[0])

    def notify(value):
        last_progress[0] = max(last_progress[0], value)
        if on_progress:
            on_progress(last_progress[0])

    destination.parent.mkdir(parents=True, exist_ok=True)
    last_progress = [0.0]
    staged = destination.with_name(uuid.uuid4().hex + ".partial.mp4")
    staged_srt = staged.with_suffix(".srt")
    try:
        # System temporary folder stays short on Windows; ASS/fonts paths are relative to cwd.
        with tempfile.TemporaryDirectory(prefix="pcs-") as temporary:
            work = Path(temporary)
            storage()
            fonts = work / "fonts"
            shutil.copytree(Path(__file__).parent / "fonts", fonts, ignore=shutil.ignore_patterns("*.txt"))
            _ass(project, work / "text.ass", width, height)
            write_srt(project, staged_srt)
            common = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin", "-progress", "pipe:1"]
            video_encoder = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                             "-maxrate", "12M", "-bufsize", "24M", "-threads", "2", "-fs", str(MAX_OUTPUT_BYTES)]
            encoder = video_encoder + ["-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
            files = []
            offset = 0.0
            pcm = work / "timeline.pcm"
            pcm.touch()
            for i, segment in enumerate(project["segments"]):
                _check(cancel_event)
                span = segment["out"] - segment["in"]
                end = offset + span
                # An output frame k belongs to the edit containing k/30. Quantize cumulative
                # boundaries ONCE; rounding each span independently loses later edits.
                first_frame = math.ceil(offset * 30 - 1e-7)
                next_frame = math.ceil(end * 30 - 1e-7)
                frames = next_frame - first_frame
                phase = max(0, first_frame/30 - offset)
                samples = round(end * 48000) - round(offset * 48000)
                command = common + INPUT_FLAGS + ["-ss", str(segment["in"]), "-t", str(span),
                                                   "-i", str(Path(assets[segment["asset_id"]]).resolve())]
                audio = metadata[segment["asset_id"]]["has_audio"]
                if not audio:
                    command += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
                crop = segment["crop"]
                # YUV 4:2:0 needs even, nonzero crop sizes, including valid sub-pixel selections.
                vf = (f"crop=w='max(2,trunc(iw*{crop['w']}/2)*2)':h='max(2,trunc(ih*{crop['h']}/2)*2)':"
                      f"x='min(iw-ow,iw*{crop['x']})':y='min(ih-oh,ih*{crop['y']})',"
                      f"scale={width}:{height}:force_original_aspect_ratio=")
                if project["canvas"]["fit"] == "crop":
                    vf += f"increase,crop={width}:{height}"
                else:
                    vf += f"decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x{project['canvas']['background'][1:]}"
                vf += (f",setsar=1,setpts=PTS-STARTPTS-{phase}/TB,"
                       "tpad=stop_mode=clone:stop_duration=0.066667,fps=30:start_time=0,setpts=N/(30*TB)")
                af = (f"aresample=48000:async=1:first_pts=0,volume={segment['volume']},apad,atrim=end_sample={samples},"
                      "asetpts=PTS-STARTPTS")
                filename = f"seg{i:03}.mp4"
                if frames:
                    command += ["-map", "0:V:0", "-an", "-vf", vf, "-frames:v", str(frames),
                                *video_encoder, "-video_track_timescale", "30000", filename]
                audio_file = work / "piece.pcm"
                if samples:
                    command += ["-map", "0:a:0" if audio else "1:a:0", "-vn", "-af", af,
                                "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", "-f", "s16le", "piece.pcm"]
                if not frames and not samples:
                    offset = end
                    continue
                _run(command, work, cancel_event, lambda value, n=i: notify(.75*(n+value)/len(project["segments"])),
                     span, min(3600, max(120, span*30)), storage)
                if frames:
                    if (work / filename).stat().st_size >= MAX_OUTPUT_BYTES - 1024**2:
                        raise ValueError("Export exceeds the 8 GiB media-file limit. Shorten the timeline and retry.")
                    files.append(f"file '{filename}'\n")
                if samples:
                    if audio_file.stat().st_size != samples * 4:
                        raise RuntimeError("The rendered audio is incomplete. Check the source file and retry.")
                    with pcm.open("ab") as joined, audio_file.open("rb") as piece:
                        while chunk := piece.read(1024 * 1024):
                            _check(cancel_event)
                            joined.write(chunk)
                    audio_file.unlink()
                offset = end
            (work / "list.txt").write_text("".join(files), encoding="ascii")
            command = common + ["-protocol_whitelist", "file,pipe", "-format_whitelist", "concat," + DIRECT_FORMATS,
                                "-f", "concat", "-safe", "1", "-i", "list.txt",
                                "-f", "s16le", "-ar", "48000", "-ac", "2", "-i", "timeline.pcm"]
            music = project.get("music")
            if music:
                command += INPUT_FLAGS + ["-stream_loop", "-1", "-i", str(Path(assets[music["asset_id"]]).resolve())]
                command += ["-filter_complex", f"[2:a]volume={music['volume']}[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                            "-map", "0:v:0", "-map", "[a]"]
            else:
                command += ["-map", "0:v:0", "-map", "1:a:0"]
            command += ["-vf", "ass=text.ass:fontsdir=fonts", "-t", str(duration), *encoder,
                        "-movflags", "+faststart", str(staged.resolve())]
            _run(command, work, cancel_event, lambda value: notify(.75+.24*value), duration,
                 min(7200, max(120, duration*30)), storage)
            _check(cancel_event)
            storage()
            _verify_export(staged, duration, width, height)
            if staged.stat().st_size >= MAX_OUTPUT_BYTES - 1024**2:
                raise ValueError("Export exceeds the 8 GiB media-file limit. Shorten the timeline and retry.")
            # The callback can reject publication (quota/cancel). Never call it after replacement.
            notify(1)
            _check(cancel_event)
            os.replace(staged_srt, destination.with_suffix(".srt"))
            os.replace(staged, destination)
            return {"duration": duration, "width": width, "height": height}
    finally:
        staged.unlink(missing_ok=True)
        staged_srt.unlink(missing_ok=True)
