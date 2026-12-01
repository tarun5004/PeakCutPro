"""Real FFmpeg exports and hand-checked non-destructive timeline mapping."""
import copy
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def project():
    return {"canvas": {"aspect": "9:16", "fit": "contain", "background": "#102030", "resolution": 720},
        "assets": [{"id": "v", "kind": "video", "has_audio": False, "duration": 4}],
        "segments": [{"id": "s", "asset_id": "v", "in": 2, "out": 3,
            "crop": {"x": .25, "y": 0, "w": .5, "h": 1}, "volume": .5},
            {"id": "t", "asset_id": "v", "in": 0, "out": 1,
            "crop": {"x": 0, "y": 0, "w": 1, "h": 1}, "volume": 1}],
        "captions": {"enabled": True, "style": {"font": "Arial", "size": 48, "position": "bottom",
            "color": "#ffffff", "highlight": True, "highlight_color": "#a5b4fc"},
            "words": [{"id": "a", "asset_id": "v", "w": "first", "s": .1, "e": .5},
                {"id": "b", "asset_id": "v", "w": "clipped", "s": 1.8, "e": 2.4},
                {"id": "c", "asset_id": "v", "w": "last", "s": 2.8, "e": 3.2}]},
        "overlays": [{"id": "o", "text": "Safe {text} \\N\nsecond line", "start": .1, "end": 1.6,
            "x": .5, "y": .2, "size": 36, "color": "#ffeeaa"}], "music": None}


class Mapping(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("studio.editor_render"), "Renderer must exist")
        self.r = importlib.import_module("studio.editor_render")

    def test_reordered_intersections_keep_source_unchanged(self):
        p = project()
        original = copy.deepcopy(p)
        words = self.r.mapped_words(p)
        self.assertEqual([(w["w"], round(w["s"], 2), round(w["e"], 2)) for w in words],
                         [("clipped", 0, .4), ("last", .8, 1), ("first", 1.1, 1.5)])
        self.assertEqual(p, original)

    def test_repeated_segments_cannot_expand_words_past_limit(self):
        p = project()
        p["segments"] = [p["segments"][1]] * 100
        p["captions"]["words"] = [{"asset_id": "v", "w": "x", "s": 0, "e": .5}] * 201
        with self.assertRaisesRegex(ValueError, "20,000"):
            self.r.mapped_words(p)

    def test_srt_uses_output_times_and_plain_text(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.srt"
            self.r.write_srt(project(), path)
            text = path.read_text(encoding="utf-8")
            self.assertIn("00:00:00,000", text)
            self.assertIn("clipped", text)
            self.assertIn("first", text)
            self.assertNotIn("00:00:02,800", text)

    def test_pre_cancel_preserves_existing_output(self):
        event = threading.Event()
        event.set()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "out.mp4"
            target.write_bytes(b"previous successful output")
            with self.assertRaises(self.r.Cancelled):
                self.r.render_project(project(), {}, target, cancel_event=event)
            self.assertEqual(target.read_bytes(), b"previous successful output")

    def test_running_process_cancel_is_reaped_and_partial_not_published(self):
        event = threading.Event()
        with tempfile.TemporaryDirectory() as folder:
            # The helper must poll even when FFmpeg emits no progress or stderr.
            timer = threading.Timer(.15, event.set)
            timer.start()
            try:
                with self.assertRaises(self.r.Cancelled):
                    self.r._run([sys.executable, "-c", "import time;time.sleep(20)"],
                                Path(folder), event, timeout=3)
            finally:
                timer.cancel()

    def test_process_timeout_reaps_child(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(RuntimeError, "too long"):
                self.r._run([sys.executable, "-c", "import time;time.sleep(20)"],
                            Path(folder), None, timeout=.1)


class RealExport(unittest.TestCase):
    setUp = Mapping.setUp

    def test_tiny_valid_crop_and_1080_square(self):
        with tempfile.TemporaryDirectory(prefix="pc-render-test-") as folder:
            source = Path(folder) / "tiny.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "color=c=blue:size=64x64:rate=15:duration=1", "-c:v", "libx264", str(source)], check=True)
            p = project()
            p["segments"] = [p["segments"][1]]
            p["segments"][0]["crop"] = {"x": .999, "y": .999, "w": .001, "h": .001}
            p["canvas"].update(aspect="1:1", resolution=1080)
            p["overlays"] = []
            try:
                result = self.r.render_project(p, {"v": source}, Path(folder) / "out.mp4")
            except RuntimeError as error:
                self.fail(str(error))
            self.assertEqual((result["width"], result["height"]), (1080, 1080))

    def test_callback_failure_cannot_replace_existing_export(self):
        with tempfile.TemporaryDirectory(prefix="pc-render-test-") as folder:
            base = Path(folder)
            source = base / "silent.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "color=c=blue:size=64x64:rate=15:duration=1", "-c:v", "libx264", str(source)], check=True)
            p = project()
            p["segments"] = [p["segments"][1]]
            p["overlays"] = []
            target = base / "out.mp4"
            target.write_bytes(b"previous export")
            def progress(value):
                if value == 1:
                    raise OSError("disk became full")
            with self.assertRaises(OSError):
                self.r.render_project(p, {"v": source}, target, progress)
            self.assertEqual(target.read_bytes(), b"previous export")

    def test_many_short_segments_keep_exact_timeline_boundaries(self):
        with tempfile.TemporaryDirectory(prefix="pc-render-test-") as folder:
            source = Path(folder) / "colors.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "color=c=red:size=64x64:rate=30:duration=1", "-f", "lavfi", "-i",
                "color=c=blue:size=64x64:rate=30:duration=1", "-f", "lavfi", "-i", "sine=frequency=330:duration=1",
                "-f", "lavfi", "-i", "sine=frequency=880:duration=1", "-filter_complex",
                "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a][3:a]concat=n=2:v=0:a=1[a]",
                "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-c:a", "aac", str(source)], check=True)
            p = project()
            p["canvas"].update(aspect="1:1", fit="crop")
            p["captions"]["enabled"] = False
            p["assets"][0]["has_audio"] = True
            p["overlays"] = []
            segment = p["segments"][1]
            from decimal import Decimal
            # Expected content is evaluated at EVERY output frame from independently summed
            # decimal edit boundaries, not from renderer helpers or container durations.
            for case, spans in [("fifty-ms", [".05"]*24),
                                ("variable", [".11", ".07", ".13", ".05"]*6),
                                ("subframe", [".01", ".005", ".025", ".015"]*6)]:
                with self.subTest(case=case):
                    p["segments"] = [dict(segment, id=str(i), **{"in": i % 2, "out": i % 2 + float(span)})
                                     for i, span in enumerate(spans)]
                    target = Path(folder) / (case + ".mp4")
                    self.r.render_project(p, {"v": source}, target)
                    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(target),
                        "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
                    boundaries, end = [], Decimal(0)
                    for span in spans:
                        end += Decimal(span)
                        boundaries.append(end)
                    expected = []
                    frame = 0
                    while Decimal(frame)/30 < end:
                        owner = next(i for i, boundary in enumerate(boundaries) if Decimal(frame)/30 < boundary)
                        expected.append("R" if owner % 2 == 0 else "B")
                        frame += 1
                    observed = ["R" if raw[i] > raw[i+2] else "B" for i in range(0, len(raw), 3)]
                    self.assertEqual("".join(observed), "".join(expected))
                    import numpy as np
                    audio_raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(target),
                        "-map", "0:a:0", "-f", "f32le", "-ac", "1", "-ar", "48000", "pipe:1"])
                    audio = np.frombuffer(audio_raw, dtype="<f4")
                    start = Decimal(0)
                    for i, boundary in enumerate(boundaries):
                        if boundary-start < Decimal(".04"):
                            start = boundary
                            continue  # A 20ms frequency window cannot isolate a shorter edit.
                        midpoint = float((start + boundary)/2)
                        center = round(midpoint*48000)
                        window = audio[center-480:center+480]
                        spectrum = abs(np.fft.rfft(window*np.hanning(len(window))))
                        frequency = np.fft.rfftfreq(len(window), 1/48000)[spectrum.argmax()]
                        self.assertEqual(frequency < 600, i % 2 == 0, f"Audio drift at {midpoint}s")
                        start = boundary

    def test_rejects_renamed_playlist_without_reading_referenced_media(self):
        with tempfile.TemporaryDirectory(prefix="pc-render-test-") as folder:
            source = Path(folder) / "playlist.mp4"
            source.write_text("#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:1/forbidden.ts\n#EXT-X-ENDLIST\n")
            with self.assertRaises(RuntimeError):
                self.r.render_project(project(), {"v": source}, Path(folder) / "out.mp4")
            self.assertFalse((Path(folder) / "out.mp4").exists())

    def test_truncated_media_is_not_published_as_success(self):
        with tempfile.TemporaryDirectory(prefix="pc-render-test-") as folder:
            source = Path(folder) / "too-short.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "color=c=blue:size=64x64:rate=15:duration=0.3", "-c:v", "libx264", str(source)], check=True)
            p = project()
            p["segments"] = [p["segments"][1]]
            p["overlays"] = []
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                self.r.render_project(p, {"v": source}, Path(folder) / "out.mp4")
            self.assertFalse((Path(folder) / "out.mp4").exists())

    def test_silent_reordered_crop_music_captions_overlay_and_all_ratios(self):
        with tempfile.TemporaryDirectory(prefix="pc-render-test-") as folder:
            base = Path(folder)
            source, music = base / "silent.mp4", base / "music.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "testsrc2=size=160x120:rate=15:duration=4", "-c:v", "libx264", str(source)], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "sine=frequency=440:duration=1", str(music)], check=True)
            p = project()
            p["assets"].append({"id": "m", "kind": "audio", "has_audio": True})
            p["music"] = {"asset_id": "m", "volume": .2}
            for aspect, fit, expected in [("9:16", "contain", (720, 1280)),
                    ("16:9", "crop", (1280, 720)), ("1:1", "contain", (720, 720))]:
                p["canvas"].update(aspect=aspect, fit=fit)
                target = base / (aspect.replace(":", "-") + ".mp4")
                progress = []
                result = self.r.render_project(p, {"v": source, "m": music}, target, progress.append)
                info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                    "-show_format", "-of", "json", str(target)]))
                video = next(s for s in info["streams"] if s["codec_type"] == "video")
                self.assertEqual((video["width"], video["height"]), expected)
                self.assertTrue(any(s["codec_type"] == "audio" for s in info["streams"]))
                self.assertAlmostEqual(float(info["format"]["duration"]), 2, delta=.15)
                self.assertEqual(result["duration"], 2)
                self.assertEqual(progress[-1], 1)
                self.assertTrue(target.with_suffix(".srt").is_file())

    def test_original_audio_volume_and_music_mix_are_audible(self):
        with tempfile.TemporaryDirectory(prefix="pc-render-test-") as folder:
            base = Path(folder)
            source, music = base / "source.mp4", base / "music.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "color=c=blue:size=64x64:rate=15:duration=1", "-f", "lavfi", "-i", "sine=frequency=330:duration=1",
                "-c:v", "libx264", "-c:a", "aac", str(source)], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "sine=frequency=880:duration=1", str(music)], check=True)
            p = project()
            p["segments"] = [p["segments"][1]]
            p["segments"][0]["volume"] = .5
            p["assets"][0]["has_audio"] = True
            p["music"] = {"asset_id": "m", "volume": .5}
            p["assets"].append({"id": "m", "kind": "audio", "has_audio": True})
            p["overlays"] = []
            target = base / "out.mp4"
            self.r.render_project(p, {"v": source, "m": music}, target)
            import numpy as np
            raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(target),
                "-map", "0:a", "-f", "f32le", "-ac", "1", "-ar", "8000", "pipe:1"])
            samples = np.frombuffer(raw, dtype="<f4")
            frequencies = np.fft.rfftfreq(len(samples), 1/8000)
            spectrum = abs(np.fft.rfft(samples))
            for frequency in (330, 880):
                peak = max(spectrum[abs(frequencies-frequency) < 5])
                self.assertGreater(peak, 20, f"Missing audible {frequency} Hz source")


if __name__ == "__main__":
    unittest.main()
