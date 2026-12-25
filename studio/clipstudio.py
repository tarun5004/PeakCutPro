# Adapted from upstream PeakCut 9ba57479ed9d3d8a056143efdae1e9ed2f1c4f6a (MIT, see LICENSE).
"""The Studio: a made clip edited further, drawn on the server. Background music (a song uploaded, or one from the
library), sound effects at moments of the clip, effects (zoom punch-ins, shake, flash, slow motion and speed-ups) and
a colour look.

A clip's Studio settings live on the clip ("studio"). The clip as it came out of the clipper is kept beside it as
<id>.base.mp4, so the Studio's work can be changed or taken off again, and is put on again after the clip is made
again (a new trim, a new style).

Two clocks: the video's own pieces (cuts, slow motion and speed-ups, and the gaps left before a piece moved later)
are on the plain clip's clock; everything laid over it (text layers, sound effects, zooms, shakes and flashes, the
music) is on the finished clip's clock, as the Studio's timeline shows it. "range" is the part of that timeline
exported: everything outside it is cut off.

"over": the Studio draws the captions, the heading, pictures and the campaign's logo itself, on the finished clip's
clock, over the clip's plain picture (its layer, <id>-raw.mp4): each is a layer of its own, and moving or trimming
the video's pieces doesn't move or cut them."""
import json
import math
import secrets
import tempfile
from functools import lru_cache
import re
import shutil
import subprocess
from pathlib import Path

from . import config, media, render, templates

MUSIC_MAX_MB = 40
MUSIC_TYPES = {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".flac", ".webm"}
LIB = Path(__file__).resolve().parent / "library"
FX = ("zoom", "shake", "flash", "slow", "fast")
LOOKS = {  # a colour look: ffmpeg's filter for the clip, and the browser's for its preview (the page has the same list)
    "none": "", "warm": "colorbalance=rs=.08:gs=.02:bs=-.08:rm=.06:bm=-.06,eq=saturation=1.12",
    "cool": "colorbalance=rs=-.06:bs=.08:rm=-.04:bm=.06,eq=saturation=1.05", "bw": "hue=s=0,eq=contrast=1.08",
    "vivid": "eq=saturation=1.45:contrast=1.06", "vintage": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131,eq=saturation=.85:contrast=.95",
    "punchy": "eq=contrast=1.18:saturation=1.2:brightness=-.02"}
SPEED = {"slow": 0.5, "fast": 1.5}
TMAX = 900.0                                       # the finished clip's clock goes this far at most
IMG_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
IMG_MAX_MB = 15
AUDIO_INPUT = ["-protocol_whitelist", "file,pipe", "-format_whitelist", "mov,matroska,webm,ogg,aac,mp3,wav,flac"]
IMAGE_INPUT = ["-protocol_whitelist", "file,pipe", "-format_whitelist", "image2,png_pipe,jpeg_pipe,webp_pipe,gif"]
DURATION_LIMIT = 180 if config.env("PEAKCUT_AZURE_STORAGE_ACCOUNT") else TMAX
MAX_BITRATE = 8_000_000
COMMAND_TIMEOUT = 600 if config.env("PEAKCUT_AZURE_STORAGE_ACCOUNT") else 1200
AFTER_MAX = 10                                     # other clips joined on after this one


def _num(v, lo, hi, d):
    try:
        x = float(v)
        return max(lo, min(hi, x)) if x == x else d
    except (OverflowError, TypeError, ValueError):
        return d


@lru_cache(maxsize=1)
def library() -> dict:
    """The music and sound effects anyone can use (all CC0): studio/library/library.json."""
    try:
        return json.loads((LIB / "library.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"music": [], "sounds": []}


def lib_item(kind, iid):
    return next((x for x in library().get(kind, []) if x["id"] == iid), None)


def lib_file(kind, iid):
    it = lib_item(kind, iid)
    f = LIB / it["file"] if it else None
    return f if f and f.is_file() else None


def clean(raw, clip, dur=None) -> dict:
    """The Studio's settings, tidied: anything missing takes its plain value, every moment inside the clip."""
    raw = raw if isinstance(raw, dict) else {}
    dur = dur or max(0.5, float(clip.get("end", 0)) - float(clip.get("start", 0)))
    out = {}
    m = raw.get("music") if isinstance(raw.get("music"), dict) else None
    st = clip.get("studio") or {}
    if m and (st.get("music_file") or st.get("music_lib")):
        out["music"] = {"vol": round(_num(m.get("vol"), 0, 100, 35)), "duck": round(_num(m.get("duck"), 0, 100, 100)),
                        "at": round(_num(m.get("at"), 0, 1800, 0), 1), "fade_in": round(_num(m.get("fade_in"), 0, 5, 0.5), 1),
                        "fade_out": round(_num(m.get("fade_out"), 0, 5, 1.5), 1)}
    snd = []
    for s in (raw.get("sounds") if isinstance(raw.get("sounds"), list) else [])[:30]:
        if isinstance(s, dict) and lib_file("sounds", str(s.get("id", ""))):
            snd.append({"id": str(s["id"]), "at": round(_num(s.get("at"), 0, TMAX, 0), 2), "vol": round(_num(s.get("vol"), 0, 150, 100))})
    if snd:
        out["sounds"] = sorted(snd, key=lambda s: s["at"])
    fx = []
    for e in (raw.get("effects") if isinstance(raw.get("effects"), list) else [])[:20]:
        if isinstance(e, dict) and e.get("kind") in FX:
            lim = dur if e["kind"] in SPEED else TMAX          # speed: the video's own clock; the rest: the finished clip's
            a = round(_num(e.get("at"), 0, lim - 0.2, 0), 2)
            d = round(_num(e.get("dur"), 0.2, min(10.0 if e["kind"] in SPEED else 120.0, lim - a), 1.0), 2)
            item = {"kind": e["kind"], "at": a, "dur": d}
            if e["kind"] == "zoom":
                item["amt"] = round(_num(e.get("amt"), 5, 60, 20))
            fx.append(item)
    # speed changes never overlap: the later one starts where the earlier ends
    fx.sort(key=lambda e: e["at"])
    end = 0.0
    for e in fx:
        if e["kind"] in SPEED:
            if e["at"] < end:
                e["at"] = round(end, 2)
            e["dur"] = round(max(0.2, min(e["dur"], dur - e["at"])), 2)
            end = e["at"] + e["dur"]
    fx = [e for e in fx if e["kind"] not in SPEED or e["at"] < dur - 0.1]
    if fx:
        out["effects"] = fx
    if isinstance(raw.get("look"), str) and raw["look"] in LOOKS and raw["look"] != "none":
        out["look"] = raw["look"]
    cuts = []                                     # stretches taken out of the clip
    for c in (raw.get("cuts") if isinstance(raw.get("cuts"), list) else [])[:40]:
        if isinstance(c, (list, tuple)) and len(c) == 2:
            a, b = sorted((_num(c[0], 0, dur, 0), _num(c[1], 0, dur, 0)))
            if b - a >= 0.05:
                cuts.append([round(a, 2), round(b, 2)])
    cuts.sort()
    merged = []
    for a, b in cuts:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if merged and sum(b - a for a, b in merged) < dur - 1:     # at least a second of the clip is left
        out["cuts"] = merged
    texts = []                                    # text layers of the Studio's own: a line, when, where, how it looks
    for t in (raw.get("texts") if isinstance(raw.get("texts"), list) else [])[:12]:
        if not isinstance(t, dict) or not str(t.get("text", "")).strip():
            continue
        a = round(_num(t.get("at"), 0, TMAX - 0.3, 0), 2)
        h = hook_style(t)
        texts.append({"text": " ".join(str(t["text"]).split())[:80], "at": a, "dur": round(_num(t.get("dur"), 0.3, TMAX - a, 3), 2),
                      "y": round(_num(t.get("y"), 5, 95, 50), 1), "x": round(_num(t.get("x"), 5, 95, 50), 1), **{k: h[k] for k in ("font", "color", "bg", "bgc", "outline", "size", "upper", "in", "out", "speed")}})
    if texts:
        out["texts"] = texts
    gaps = []                                      # a piece of the video moved later: [its start on the video's clock, the gap before it]
    for g in (raw.get("gaps") if isinstance(raw.get("gaps"), list) else [])[:40]:
        if isinstance(g, (list, tuple)) and len(g) == 2:
            a, s = round(_num(g[0], 0, dur, 0), 2), round(_num(g[1], 0, 600, 0), 2)
            if s >= 0.05 and all(abs(a - x) > 0.02 for x, _ in gaps):
                gaps.append([a, s])
    if gaps:
        out["gaps"] = sorted(gaps)
    r = raw.get("range")
    if isinstance(r, (list, tuple)) and len(r) == 2:   # the part exported
        a, b = sorted((_num(r[0], 0, TMAX, 0), _num(r[1], 0, TMAX, 0)))
        if b - a >= 0.5:
            out["range"] = [round(a, 2), round(b, 2)]
    if raw.get("over") and isinstance(raw.get("words"), list):   # the Studio's own captions and heading (finished clip's clock)
        ws = []
        for w in raw["words"][:3000]:
            if isinstance(w, dict) and str(w.get("w", "")).strip():
                a = round(_num(w.get("s"), 0, TMAX, 0), 3)
                ws.append({"w": " ".join(str(w["w"]).split())[:40], "s": a, "e": round(_num(w.get("e"), a + 0.02, TMAX, a + 0.3), 3)})
        h = raw.get("hook") if isinstance(raw.get("hook"), dict) else {}
        out.update(over=True, words=sorted(ws, key=lambda w: w["s"]),
                   hook={"text": " ".join(str(h.get("text", "")).split())[:60], "at": round(_num(h.get("at"), 0, TMAX, 0), 2),
                         "after": round(_num(h.get("after"), 0.5, 120, 4), 1)})
    imgs = []                                      # pictures: an upload of this clip's, or the campaign's logo
    for im in (raw.get("images") if isinstance(raw.get("images"), list) else [])[:12]:
        f = str((im or {}).get("file", "")) if isinstance(im, dict) else ""
        if f != "campaign" and not re.fullmatch(re.escape(str(clip.get("id", ""))) + r"\.img-[a-z0-9]{6,16}\.(png|jpe?g|webp|gif)", f):
            continue
        a = round(_num(im.get("at"), 0, TMAX - 0.2, 0), 2)
        imgs.append({"file": f, "at": a, "dur": round(_num(im.get("dur"), 0.2, TMAX - a, 3), 2), "x": round(_num(im.get("x"), -50, 150, 50), 2),
                     "y": round(_num(im.get("y"), -50, 150, 50), 2), "w": round(_num(im.get("w"), 2, 300, 30), 2)})
    if imgs:
        out["images"] = imgs
    aft = []                                       # other clips played after this one, each a copy kept beside it
    for x in (raw.get("after") if isinstance(raw.get("after"), list) else [])[:AFTER_MAX]:
        f = str(x.get("file", "")) if isinstance(x, dict) else ""
        if re.fullmatch(re.escape(str(clip.get("id", ""))) + r"\.after-[a-f0-9]{10}\.mp4", f):
            aft.append({"file": f, "title": " ".join(str(x.get("title", "")).split())[:120], "dur": round(_num(x.get("dur"), 0, 3600, 0), 1)})
    if aft:
        out["after"] = aft
    own = raw.get("own") if isinstance(raw.get("own"), dict) else None
    if own and round(_num(own.get("vol"), 0, 150, 100)) != 100:      # the clip's own sound, louder or quieter (0: muted)
        out["own"] = {"vol": round(_num(own.get("vol"), 0, 150, 100))}
    f = raw.get("frame") if isinstance(raw.get("frame"), dict) else None
    if f:                                          # the picture made bigger and moved: a crop of the clip
        fr = {"s": round(_num(f.get("s"), 1, 3, 1), 3), "x": round(_num(f.get("x"), -1, 1, 0), 3), "y": round(_num(f.get("y"), -1, 1, 0), 3)}
        if fr["s"] > 1.001:
            out["frame"] = fr
    return out


def hook_style(raw):
    """The heading styles shared by the generated-clip timeline and renderer."""
    accepted = {"font", "color", "bg", "bgc", "outline", "size", "upper", "show", "y", "in", "out", "speed", "align", "rot", "r"}
    data = {key: value for key, value in raw.items() if key in accepted and not isinstance(value, (dict, list))}
    for key in ("size", "outline", "y"):
        if key in data and data[key] not in (None, "", "auto"):
            data[key] = _num(data[key], -1000, 1000, 0)
    hook = templates.clean_look({"hook": data})["hook"]
    hook["in"] = raw.get("in") if raw.get("in") in (*render.HOOK_IN, "none", "words") else "fade"
    hook["out"] = raw.get("out") if raw.get("out") in (*render.HOOK_OUT, "none") else "none"
    hook["speed"] = raw.get("speed") if raw.get("speed") in tuple(render.HOOK_SPEED) else "quick"
    hook["align"] = raw.get("align") if raw.get("align") in ("center", "left", "right") else "center"
    hook["rot"] = round(_num(raw.get("rot"), -10, 10, 0))
    hook["r"] = round(_num(raw.get("r"), 0, 36, 26))
    return hook


def clean_frame(raw):
    if not isinstance(raw, dict):
        return None
    return {"s": _num(raw.get("s"), 0.15, 3, 1), "x": _num(raw.get("x"), -1, 1, 0),
            "y": _num(raw.get("y"), -1, 1, 0), "bg": templates._hex(raw.get("bg"), "000000")}


SETTINGS = ("music", "sounds", "effects", "look", "cuts", "frame", "own", "texts", "gaps", "range", "over", "words", "hook", "images", "after")


def shift(clip, d, dur) -> dict:
    """The Studio's work kept when the clip gets a new start or end in the clip window: a start d seconds later
    moves everything d seconds earlier (what was before the new start goes), and nothing runs past the new end."""
    st = dict(clip.get("studio") or {})
    raw = {k: json.loads(json.dumps(st[k])) for k in SETTINGS if k in st}

    def span(x):                                   # a thing with a start and a length: moved, cut at the new start
        a = x["at"] - d
        x["dur"], x["at"] = x.get("dur", 0) + min(0.0, a), max(0.0, a)
        return x
    for k in ("texts", "images", "effects"):
        raw[k] = [span(x) for x in raw.get(k) or [] if x["at"] + x.get("dur", 0) - d > 0.3]
    raw["sounds"] = [dict(x, at=x["at"] - d) for x in raw.get("sounds") or [] if x["at"] - d >= 0]
    raw["words"] = [dict(w, s=max(0.0, w["s"] - d), e=w["e"] - d) for w in raw.get("words") or [] if w["e"] - d > 0.05]
    if raw.get("hook"):
        raw["hook"] = dict(raw["hook"], at=max(0.0, raw["hook"].get("at", 0) - d))
    raw["cuts"] = [[max(0.0, a - d), b - d] for a, b in raw.get("cuts") or [] if b - d > 0]
    raw["gaps"] = [[a - d, g] for a, g in raw.get("gaps") or [] if a - d >= 0]
    if raw.get("range"):
        a, b = raw["range"][0] - d, raw["range"][1] - d
        raw["range"] = [max(0.0, a), b] if b - max(0.0, a) >= 1 else None
    for k in SETTINGS:
        st.pop(k, None)
    st.update(clean(raw, clip, dur))
    return st


def _dir(job) -> Path:
    return Path(job["dir"]) / "clips"


def base(job, clip) -> Path:
    return _dir(job) / f"{clip['id']}.base.mp4"


def music_file(job, clip):
    st = clip.get("studio") or {}
    if st.get("music_lib"):
        return lib_file("music", st["music_lib"])
    name = st.get("music_file")
    f = _dir(job) / name if name else None
    return f if f and f.is_file() else None


def probe_audio(path: Path) -> float:
    """Duration of a local audio stream in an accepted format."""
    try:
        data = subprocess.run(["ffprobe", "-v", "error", *AUDIO_INPUT, "-select_streams", "a:0",
                               "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(path)],
                              capture_output=True, text=True, timeout=15, check=True, creationflags=media.NO_WINDOW)
        probed = json.loads(data.stdout)
        dur = float(probed["format"]["duration"])
        if probed["streams"] and math.isfinite(dur):
            return dur
    except (KeyError, ValueError, subprocess.SubprocessError, OSError):
        pass
    return 0.0


def put_music(job, clip, tmp: Path, name: str) -> dict:
    """Store a validated song next to the clip before updating its reference."""
    ext = Path(name).suffix.lower()
    dur = probe_audio(tmp) if ext in MUSIC_TYPES else 0
    if not 1 <= dur <= 1800:
        raise ValueError("Choose a readable audio file between 1 second and 30 minutes long.")
    dst = _dir(job) / f"{clip['id']}.music-{secrets.token_hex(5)}{ext}"
    tmp.replace(dst)
    st = dict(clip.get("studio") or {})
    st.pop("music_lib", None)
    st.update(music_file=dst.name, music_name=(Path(name).stem or "Song")[:60], music_dur=round(dur, 2))
    return st


def library_music(clip, iid) -> dict:
    it = lib_item("music", iid)
    if not it or not lib_file("music", iid):
        raise ValueError("That track isn't in the library.")
    st = dict(clip.get("studio") or {})
    st.pop("music_file", None)
    st.update(music_lib=iid, music_name=it["name"], music_dur=it["dur"])
    return st


def without_music(clip):
    st = dict(clip.get("studio") or {})
    for key in ("music_file", "music_lib", "music_name", "music_dur", "music"):
        st.pop(key, None)
    return st


def has_work(clip) -> bool:
    st = clip.get("studio") or {}
    return bool(st.get("music") or st.get("sounds") or st.get("effects") or st.get("look") or st.get("cuts") or st.get("frame") or st.get("own") or st.get("texts")
                or st.get("gaps") or st.get("range") or st.get("over") or st.get("images") or st.get("after"))


def timeline(effects, dur, cuts=(), gaps=()):
    """The finished clip, in order: the plain clip's stretches that are kept, with their speed: (from, to, speed) on
    the plain clip's clock (the stretches cut out are left out); a gap before a piece moved later is (None, seconds, 0)."""
    gap = {round(a, 2): s for a, s in gaps or []}
    keep, t = [], 0.0
    for a, b in sorted(cuts or []):
        if a > t + 0.01:
            keep.append((t, min(a, dur)))
        t = max(t, b)
    if dur > t + 0.01:
        keep.append((t, dur))
    speeds = sorted((e for e in effects or [] if e["kind"] in SPEED), key=lambda e: e["at"])
    segs = []
    split = []                                     # a piece moved on its own: its stretch is broken where it starts
    for ka, kb in keep:
        cut_at = sorted(a for a in gap if ka + 0.03 < a < kb - 0.03)
        for x in cut_at:
            split.append((ka, x))
            ka = x
        split.append((ka, kb))
    keep = split
    for ka, kb in keep:
        g = next((s for a, s in gap.items() if abs(a - ka) <= 0.03), 0)
        if g >= 0.05:
            segs.append((None, g, 0))
        t = ka
        for e in speeds:
            a, b = max(t, e["at"]), min(kb, e["at"] + e["dur"])
            if b - a < 0.1:
                continue
            if a > t + 0.01:
                segs.append((t, a, 1.0))
            segs.append((a, b, SPEED[e["kind"]]))
            t = b
        if kb > t + 0.01:
            segs.append((t, kb, 1.0))
    return segs or [(0.0, dur, 1.0)]


def out_time(segs, x):
    """A moment on the plain clip's clock, on the finished clip's (after cuts, slow motion and speed-ups): a moment
    in a cut-out stretch lands where the clip goes on."""
    o = 0.0
    for a, b, k in segs:
        if a is None:
            o += b
            continue
        if x < a:
            return o
        if x <= b:
            return o + (x - a) / k
        o += (b - a) / k
    return o


def kept(segs, x) -> bool:
    return any(a is not None and a - 0.01 <= x <= b + 0.01 for a, b, _k in segs)


def length(segs) -> float:
    return sum(b if a is None else (b - a) / k for a, b, k in segs)


def _caption_places(places, segs, cap_y):
    """Map the plain clip's caption positions through the edit's cuts, gaps and speed changes."""
    out, elapsed = [], 0.0

    def append(a, b, y):
        if out and out[-1][2] == y and abs(out[-1][1] - a) < 0.001:
            a = out.pop()[0]
        out.append((a, b, y))

    for a, b, speed in segs:
        if a is None:
            append(elapsed, elapsed + b, cap_y)
            elapsed += b
            continue
        for start, end, y in places:
            lo, hi = max(a, start), min(b, end)
            if hi > lo:
                append(elapsed + (lo - a) / speed, elapsed + (hi - a) / speed, y)
        elapsed += (b - a) / speed
    if out and out[-1][1] < elapsed:
        a, _, y = out[-1]
        out[-1] = (a, elapsed, y)
    return out


def graph(st, dur, segs, n_in, size=(1080, 1920), texts_ass=None, bg="000000", over=None):
    """ffmpeg's filter graph for the Studio's work: the pieces in order (gaps between them in the background colour),
    then the picture's effects and look, then (over) the pictures, captions and heading, then the sound. Inputs: 0 the
    plain clip, then the music (when there is one), then each sound effect, then (over) each picture and emoji.
    Returns (graph, out dur)."""
    parts, total = [], length(segs)
    over = over or {}
    if len(segs) > 1 or segs[0][0] is None or segs[0][2] != 1.0 or segs[0][0] > 0.01 or segs[0][1] < dur - 0.01:
        n, real = len(segs), [i for i, x in enumerate(segs) if x[0] is not None]
        W, H = size
        if real:
            parts.append(f"[0:v]split={len(real)}" + "".join(f"[vs{i}]" for i in real))
            parts.append(f"[0:a]asplit={len(real)}" + "".join(f"[as{i}]" for i in real))
        for i, (a, b, k) in enumerate(segs):
            if a is None:                          # a gap: the background colour, silent
                parts.append(f"color=c=0x{bg}:s={W}x{H}:r=30:d={b:.3f},format=yuv420p,setsar=1[v{i}]")
                parts.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={b:.3f},aformat=sample_rates=48000:channel_layouts=stereo[a{i}]")
                continue
            parts.append(f"[vs{i}]trim=start={a:.3f}:end={b:.3f},setpts=(PTS-STARTPTS)/{k},fps=30,format=yuv420p,setsar=1[v{i}]")
            parts.append(f"[as{i}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,atempo={k},aformat=sample_rates=48000:channel_layouts=stereo[a{i}]")
        parts.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac]")
        v, au = "[vc]", "[ac]"
    else:
        v, au = "[0:v]", "[0:a]"
    # the picture: zoom punch-ins and shakes grow the frame and cut it back to size; a flash brightens it
    fx = [dict(e, a=e["at"], b=min(total, e["at"] + e["dur"])) for e in st.get("effects") or [] if e["kind"] not in SPEED]   # (the finished clip's clock)
    fx = [e for e in fx if e["b"] - e["a"] >= 0.05]
    z = ["1"] + [f"{e.get('amt', 20) / 100:.3f}*clip((t-{e['a']:.3f})/0.12,0,1)*clip(({e['b']:.3f}-t)/0.18,0,1)" for e in fx if e["kind"] == "zoom"]
    shakes = [e for e in fx if e["kind"] == "shake"]
    z += [f"0.07*between(t,{e['a']:.3f},{e['b']:.3f})" for e in shakes]
    flash = [f"0.55*clip(1-(t-{e['a']:.3f})/0.28,0,1)*gte(t,{e['a']:.3f})" for e in fx if e["kind"] == "flash"]
    W, H = size
    fo = over.get("frame")
    if fo:                                        # (over) the picture's own frame: its size and place, on its background
        sw, sh = 2 * round(W * fo["s"] / 2), 2 * round(H * fo["s"] / 2)
        ox, oy = round((W - sw) / 2 + fo["x"] * W), round((H - sh) / 2 + fo["y"] * H)
        parts.append(f"{v}fps=30,format=yuv420p,split[fra][frc];[fra]drawbox=x=0:y=0:w=iw:h=ih:color=0x{fo['bg']}:t=fill[frb];"
                     f"[frc]scale={sw}:{sh},setsar=1[frf];[frb][frf]overlay=x={ox}:y={oy}:eof_action=pass,setsar=1[vfr]")
        v = "[vfr]"
    vf = [f"fps=30,format=yuv420p"]
    fr = st.get("frame")
    if fr and fr.get("s", 1) > 1.001:            # the frame: the picture made bigger and moved, cut back to its size
        W, H = size
        vf.append(f"scale=w={2 * round(W * fr['s'] / 2)}:h={2 * round(H * fr['s'] / 2)},"
                  f"crop={W}:{H}:x='(iw-{W})/2*(1+{fr['x']})':y='(ih-{H})/2*(1+{fr['y']})'")
    if len(z) > 1:
        # zoompan: a new zoom every frame, about the middle (its clock is `it`, the frame's time); a shake moves the
        # middle a little each frame inside the extra room the zoom gives
        zz = "(" + "+".join(z).replace("(t-", "(it-").replace("-t)", "-it)").replace("(t,", "(it,") + ")"
        sx = "+".join(f"22*between(it,{e['a']:.3f},{e['b']:.3f})*sin(it*71)" for e in shakes) or "0"
        sy = "+".join(f"22*between(it,{e['a']:.3f},{e['b']:.3f})*cos(it*53)" for e in shakes) or "0"
        W, H = size
        vf.append(f"zoompan=z='{zz}':x='iw/2-(iw/zoom/2)+({sx})/zoom':y='ih/2-(ih/zoom/2)+({sy})/zoom':d=1:s={W}x{H}:fps=30")
    if flash:
        vf.append(f"eq=brightness='{'+'.join(flash)}':eval=frame")
    if st.get("look") and LOOKS.get(st["look"]):
        vf.append(LOOKS[st["look"]])
    parts.append(f"{v}{','.join(vf)}[vb]")
    last = "vb"
    for i, (n, x, y, w, a, b) in enumerate(over.get("images") or []):     # pictures, over the picture (not zoomed or shaken)
        parts.append(f"[{n}:v]scale={2 * round(W * w / 200)}:{H * 3}:force_original_aspect_ratio=decrease:force_divisible_by=2,format=rgba[im{i}];"
                     f"[{last}][im{i}]overlay=x={round(W * x / 100)}-overlay_w/2:y={round(H * y / 100)}-overlay_h/2:enable='between(t,{a:.3f},{b:.3f})':shortest=1[vi{i}]")
        last = f"vi{i}"
    if over.get("caps"):                          # the captions and heading
        parts.append(f"[{last}]ass={over['caps'][0]}:fontsdir={over['caps'][1]}[vcap]")
        last = "vcap"
    for i, (n, x, y, fade) in enumerate(over.get("emoji") or []):
        parts.append(f"[{n}:v]format=rgba,{fade}[em{i}];[{last}][em{i}]overlay={x}:{y}:shortest=1[ve{i}]")
        last = f"ve{i}"
    if texts_ass:                                 # the Studio's text layers, over everything (not zoomed or shaken)
        parts.append(f"[{last}]ass={texts_ass[0]}:fontsdir={texts_ass[1]}[vtx]")
        last = "vtx"
    parts.append(f"[{last}]setsar=1[vout]")
    # the sound: the clip's own (turned down under music), the music, each sound effect at its moment
    m, mix, k = st.get("music"), [], 1
    duck = ((st.get("own") or {}).get("vol") if st.get("own") else (m or {}).get("duck", 100)) / 100
    parts.append(f"{au}aformat=sample_rates=48000:channel_layouts=stereo,volume={duck:.3f}[o]")
    mix.append("[o]")
    if m and n_in.get("music"):
        fo = min(m["fade_out"], total / 2)
        parts.append(f"[{k}:a]atrim=start={m['at']},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"volume={m['vol'] / 100:.3f}" + (f",afade=t=in:d={m['fade_in']}" if m["fade_in"] else "")
                     + (f",afade=t=out:st={max(0.0, total - fo):.2f}:d={fo}" if fo else "") + "[m]")
        mix.append("[m]")
        k += 1
    for i, s in enumerate(st.get("sounds") or []):
        if s["at"] >= total - 0.05:             # past the end: silent
            parts.append(f"[{k}:a]anullsink")
            k += 1
            continue
        ms = int(round(s["at"] * 1000))
        parts.append(f"[{k}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={s['vol'] / 100:.3f},adelay={ms}|{ms}[s{i}]")
        mix.append(f"[s{i}]")
        k += 1
    if len(mix) > 1:
        parts.append("".join(mix) + f"amix=inputs={len(mix)}:duration=first:normalize=0,alimiter=limit=0.95[aout]")
    else:
        parts.append("[o]anull[aout]")
    return ";".join(parts), total


def duration(st, plain_duration):
    """The encoded timeline length and joined clips must fit the deployment's limit."""
    total = length(timeline(st.get("effects"), plain_duration, st.get("cuts"), st.get("gaps")))
    export = st.get("range") or [0, total]
    finished = max(total, export[1])
    joined = sum(item["dur"] for item in st.get("after", ()))
    if finished + joined > DURATION_LIMIT + 0.05:
        raise ValueError(f"The edited clip can be up to {DURATION_LIMIT:.0f} seconds, including gaps and joined clips.")
    return finished + joined


def _ffmpeg(inputs, output, work, filters, start=None, span=None, tags=None, maps=("[vout]", "[aout]")):
    args = ["ffmpeg", "-y", "-v", "error", "-nostdin", "-filter_complex_threads", "2", *inputs,
            "-filter_complex", filters, "-map", maps[0], "-map", maps[1], "-c:v", "libx264", "-threads:v", "2",
            "-preset", "veryfast", "-crf", "20", "-maxrate", str(MAX_BITRATE), "-bufsize", str(MAX_BITRATE * 2),
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
    if start is not None:
        args.extend(("-ss", f"{start:.3f}", "-t", f"{span:.3f}"))
    for key, value in (tags or {}).items():
        if value:
            args.extend(("-metadata", f"{key}={value}"))
    result = subprocess.run(args + [str(output)], cwd=work, capture_output=True, timeout=COMMAND_TIMEOUT,
                            creationflags=media.NO_WINDOW)
    if result.returncode or not output.is_file() or not output.stat().st_size:
        raise RuntimeError("Putting the Studio changes on the clip failed. Try again or remove the last change.")


def _copy_in_place(src, dest):
    with tempfile.TemporaryDirectory(prefix=".studio-copy-", dir=dest.parent) as root:
        temporary = Path(root) / dest.name
        shutil.copyfile(src, temporary)
        temporary.replace(dest)


def apply(job, clip, *, plain=None, logo=None):
    """Re-render from an immutable plain clip and replace the visible video only after successful encoding."""
    d = _dir(job).resolve()
    out, original = d / clip["file"], base(job, clip)
    plain = plain or (original if original.is_file() else out)
    if not plain.is_file():
        raise RuntimeError("The clip isn't there to edit. Make it again first.")
    if not original.is_file() and plain == out:
        _copy_in_place(out, original)
        plain = original
    st = clip.get("studio") or {}
    if not has_work(clip):
        _copy_in_place(plain, out)
        _cover(out, d, clip)
        return
    layer = (clip.get("layers") or {}).get("file")
    if st.get("over") and (not layer or not (d / layer).is_file()):
        raise RuntimeError("The clip's picture for the Studio isn't ready yet. Try again in a moment.")
    source = d / layer if st.get("over") else plain
    info = media.probe(source)
    size, dur = (info["width"], info["height"]), info["duration"]
    duration(st, dur)
    segs = timeline(st.get("effects"), dur, st.get("cuts"), st.get("gaps"))
    rg = st.get("range")
    if rg and rg[1] > length(segs) + 0.05:
        segs.append((None, round(rg[1] - length(segs), 3), 0))
    frame = (clip.get("look") or {}).get("frame") or {}
    song = music_file(job, clip) if st.get("music") else None
    if st.get("music") and not song:
        raise ValueError("The song is no longer available. Upload it again or remove it.")
    inputs = [*media.LOCAL_MEDIA_INPUT, "-i", str(source)]
    if song:
        inputs += ["-stream_loop", "-1", *AUDIO_INPUT, "-i", str(song)]
    for sound in st.get("sounds", []):
        f = lib_file("sounds", sound["id"])
        if not f:
            raise ValueError("A sound effect is no longer available. Remove it or pick another one.")
        inputs += [*AUDIO_INPUT, "-i", str(f)]
    tags = {"title": clip.get("title"), "description": clip.get("description"), "comment": clip.get("description")}
    with tempfile.TemporaryDirectory(prefix="pk-stu-") as tmp, tempfile.TemporaryDirectory(prefix=".studio-render-", dir=d) as stage:
        work, result = Path(tmp), Path(stage) / "clip.mp4"
        subtitles = st.get("texts") or st.get("over")
        if subtitles:
            (work / "fonts").mkdir()
            for f in config.FONTS_DIR.glob("*.ttf"):
                shutil.copyfile(f, work / "fonts" / f.name)
        texts = None
        if st.get("texts"):
            (work / "text.ass").write_text(render.text_layers_ass(st["texts"], lambda value: value), encoding="utf-8")
            texts = ("text.ass", "fonts")
        over = _over(clip, st, segs, size, d, inputs, work, logo)
        filters, total = graph(st, dur, segs, {"music": bool(song)}, size, texts, frame.get("bg", "000000"), over)
        a, b = (rg[0], min(rg[1], total)) if rg else (0.0, total)
        if b - a < 0.3:
            raise ValueError("Choose a timeline export range at least half a second long.")
        _ffmpeg(inputs, result, work, filters, a, b - a, tags=tags)
        if st.get("after"):
            _join(result, [d / x["file"] for x in st["after"]], size, tags)
        # Keep a newly rendered plain clip only when this generation successfully rendered its edits too.
        if plain != original and plain != out:
            _copy_in_place(plain, original)
        result.replace(out)
    _cover(out, d, clip)


def _cover(out, directory, clip):
    if clip.get("cover"):
        try:
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(out), "-frames:v", "1", "-q:v", "3",
                            str(directory / clip["cover"])], capture_output=True, timeout=30, creationflags=media.NO_WINDOW)
        except (subprocess.SubprocessError, OSError):
            pass


def _join(first, rest, size, tags):
    files = [first, *rest]
    if not all(f.is_file() for f in files):
        raise ValueError("A clip added after this one isn't there any more. Take it off the list and add it again.")
    w, h = size
    parts = [f"[{i}:v]fps=30,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{i}];"
             f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]" for i in range(len(files))]
    filters = ";".join(parts) + ";" + "".join(f"[v{i}][a{i}]" for i in range(len(files))) + f"concat=n={len(files)}:v=1:a=1[v][a]"
    whole = first.with_name("joined.mp4")
    _ffmpeg([flag for f in files for flag in (*media.LOCAL_MEDIA_INPUT, "-i", str(f))], whole, first.parent, filters,
            tags=tags, maps=("[v]", "[a]"))
    whole.replace(first)


def put_after(job, clip, src: Path, title: str) -> dict:
    """Snapshot a completed owned clip so later source edits cannot alter the export."""
    dur = media.probe(src)["duration"]
    if not math.isfinite(dur) or not 0.3 <= dur < DURATION_LIMIT:
        raise ValueError("That clip is too long to join to this one.")
    dst = _dir(job) / f"{clip['id']}.after-{secrets.token_hex(5)}.mp4"
    _copy_in_place(src, dst)
    return {"file": dst.name, "title": title[:120], "dur": round(dur, 2)}


def files_of(job, clip):
    """All artifacts scoped to one clip, including unattached draft uploads."""
    d = _dir(job)
    cid = clip["id"]
    return [base(job, clip), d / f"{cid}-raw.mp4", d / f"{cid}-source.jpg", *(file for pattern in (".music*", ".img-*", ".after-*")
                                                      for file in d.glob(f"{cid}{pattern}"))]


def put_image(job, clip, tmp: Path, name: str) -> str:
    """Validate content, dimensions and animation size before accepting an image."""
    from PIL import Image, UnidentifiedImageError
    ext = Path(name).suffix.lower()
    expected = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".gif": "GIF"}.get(ext)
    if not expected:
        raise ValueError("Try a PNG, JPG, WebP or GIF picture.")
    try:
        with Image.open(tmp, formats=[expected]) as im:
            if im.width * im.height > 4096 * 4096 or max(im.width, im.height) > 4096:
                raise ValueError("Pictures must be no larger than 4096 pixels on each side.")
            frames = getattr(im, "n_frames", 1)
            if frames > 180 or im.width * im.height * frames > 64_000_000:
                raise ValueError("Choose a shorter or smaller animated picture.")
            im.verify()
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, SyntaxError):
        raise ValueError("That picture can't be read. Try another one.") from None
    dst = _dir(job) / f"{clip['id']}.img-{secrets.token_hex(5)}{'.jpg' if ext == '.jpeg' else ext}"
    tmp.replace(dst)
    return dst.name


def _over(clip, st, segs, size, d, inputs, work, logo):
    """Add the image and subtitle layers using short working paths for FFmpeg on Windows."""
    w, h = size
    look = clip.get("look") or templates.legacy(clip.get("style", "bounce"), clip.get("layout", "blur"))
    total = length(segs)
    n = inputs.count("-i")
    out = {"images": []}
    for im in st.get("images", []):
        f = logo if im["file"] == "campaign" else d / im["file"]
        if not f or not f.is_file():
            raise ValueError("A picture is no longer available. Upload it again or remove it.")
        if im["at"] >= total:
            continue
        ext = f.suffix.lower()
        if ext == ".gif":
            inputs += ["-stream_loop", "-1", "-ignore_loop", "1", *IMAGE_INPUT]
        elif ext in (".mp4", ".mov", ".webm"):
            inputs += ["-stream_loop", "-1", *media.LOCAL_MEDIA_INPUT]
        else:
            inputs += ["-loop", "1", *IMAGE_INPUT]
        inputs += ["-i", str(f)]
        out["images"].append((n, im["x"], im["y"], im["w"], im["at"], min(total, im["at"] + im["dur"])))
        n += 1
    if not st.get("over"):
        return out
    out["frame"] = clean_frame(look.get("frame"))
    lay = clip["layers"]
    hook_y, cap_y = lay.get("hook_y") or 300, lay.get("cap_y") or 1380
    places = None
    if look["cap"].get("y") is not None:
        cap_y = int(render.H * look["cap"]["y"] / 100)
    elif lay.get("cap_places"):
        places = _caption_places(lay["cap_places"], segs, cap_y)
    if look["hook"].get("y") is not None:
        hook_y = int(render.H * look["hook"]["y"] / 100)
    hook = st.get("hook") or {}
    info = {"emoji": []}
    at = float(hook.get("at") or 0)
    ass = render.build_ass(st.get("words") if look["cap"]["show"] else [], 0.0, total, hook.get("text", ""), look["cap"],
                           clip.get("highlight_words", []), hook_y, cap_y, info=info,
                           show_hook=look["hook"]["show"] and bool(hook.get("text")),
                           hook_look={**hook_style(look["hook"]), "after": hook.get("after", 4)},
                           script=lay.get("script") or "", hook_at=at, places=places)
    (work / "over.ass").write_text(ass, encoding="utf-8")
    out["caps"] = ("over.ass", "fonts")
    out["emoji"] = []
    for i, emoji in enumerate(info["emoji"]):
        png = work / f"emoji-{i}.png"
        if render.emoji_png(emoji["ch"], png, emoji["size"]):
            inputs += ["-loop", "1", *IMAGE_INPUT, "-i", png.name]
            appear, rise = info["hook_in"]
            leave = info["hook_out"]
            fade = f"fade=t=in:st={at + appear:.3f}:d={rise:.3f}:alpha=1"
            if leave:
                fade += f",fade=t=out:st={at + leave[0]:.3f}:d={leave[1]:.3f}:alpha=1"
            out["emoji"].append((n, round(emoji["x"] * w / render.W), round(emoji["y"] * h / render.H), fade))
            n += 1
    return out


def media_path(job, name):
    """Resolve only generated Studio assets for the existing job-owned media route."""
    if not isinstance(name, str):
        return None
    for clip in job.get("clips", []):
        if clip.get("status") == "dropped":
            continue
        cid = clip["id"]
        pattern = re.escape(cid) + r"(?:-raw\.mp4|\.base\.mp4|\.music(?:-[a-f0-9]{10})?\.(?:mp3|m4a|aac|wav|ogg|opus|flac|webm)|\.img-[a-f0-9]{10}\.(?:png|jpg|webp|gif))"
        if re.fullmatch(pattern, name):
            directory = _dir(job).resolve()
            path = (directory / name).resolve()
            if path.parent == directory and path.is_file():
                return path
    return None
