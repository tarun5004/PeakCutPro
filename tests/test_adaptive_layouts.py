"""Adaptive layouts and caption placement, with real FFmpeg and predictable face positions."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, ".")
from studio import clipstudio, media, render, split, templates, track  # noqa: E402


class AdaptiveLayouts(unittest.TestCase):
    def test_built_in_styles_and_camera_shots(self):
        self.assertEqual(templates.get("b-podcast")["look"]["layout"], "podcast")
        self.assertEqual(templates.get("b-standup")["look"]["layout"], "track")
        for layout in ("podcast", "track"):
            self.assertEqual(templates.clean_look({"layout": layout})["layout"], layout)
            self.assertIn(layout, render.LAYOUTS)

        diffs = [0.0] * 90
        diffs[30] = diffs[60] = 50.0
        left, middle, right = (130, 160, 56, 64), (310, 160, 56, 64), (510, 160, 56, 64)
        faces = [[right, left], [right], [right, middle, left]]
        looks = [(n, faces[n // 30], [None] * len(faces[n // 30])) for n in (0, 15, 30, 45, 60, 75)]
        plan = split.build(diffs, looks, 640, 360, 640, 30)
        self.assertEqual([s["mode"] for s in plan["segments"]], ["split", "full", "fit"])
        top, bottom = plan["segments"][0]["boxes"]
        self.assertLess(top["x"], bottom["x"])
        self.assertEqual(split.cap_places(plan), [(0, 1, 960), (1, 2, 1450), (2, 3, 1444)])

    def test_captions_follow_layout_and_studio_edits(self):
        places = [(0, 1, 960), (1, 3, 1450)]
        words = [{"w": "One", "s": 0.7, "e": 1.25}, {"w": "Two", "s": 1.3, "e": 1.6}]
        ass = render.build_ass(words, 0, 3, "", "clean", [], 200, 960, places=places)
        rows = [line.split(",", 9) for line in ass.splitlines() if line.startswith("Dialogue:")]
        first = [row for row in rows if row[-1].endswith("One")]
        second = [row for row in rows if row[-1].endswith("Two")]
        self.assertEqual(first[-1][2], "0:00:01.00")
        self.assertNotEqual(first[-1][-1].split(")", 1)[0], second[0][-1].split(")", 1)[0])
        segments = [(0.0, 0.5, 1.0), (None, 0.5, 0), (1.5, 2.5, 2.0)]
        self.assertEqual(clipstudio._caption_places(places, segments, 960), [(0, 1, 960), (1, 1.5, 1450)])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required")
    def test_real_vertical_renders_with_audio(self):
        with tempfile.TemporaryDirectory(prefix="peakcut-layout-") as data:
            root = Path(data)
            src = root / "source.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=640x360:r=30:d=2",
                            "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "libx264", "-threads", "1",
                            "-c:a", "aac", "-pix_fmt", "yuv420p", "-shortest", str(src)], check=True, timeout=30)
            if hasattr(split._cv2(), "FaceDetectorYN") and split.YUNET.is_file():
                no_faces = split.plan(src, 0.25, 1.25, 640, 360)
                self.assertEqual(no_faces["frames"], 30)
                self.assertEqual([s["mode"] for s in no_faces["segments"]], ["fit"])
                self.assertIsNone(track.plan(src, 0.25, 1.25, 640, 360))
            diffs = [0.0] * 60
            diffs[30] = 50.0
            left, right = (130, 160, 60, 70), (510, 160, 60, 70)
            pod = split.build(diffs, [(0, [left, right], [None, None]), (30, [right], [None])], 640, 360, 640, 30)
            follow = track.build(diffs, [(0, [left], [None]), (30, [right], [None])], 640, 360, 640, 30)
            self.assertGreater(follow["xs"][30] - follow["xs"][29], 250)

            with patch.object(render, "_qsv_ok", False), patch.object(split, "plan", return_value=pod), \
                    patch.object(track, "plan", return_value=follow):
                for layout in ("podcast", "track"):
                    clip = {"start": 0, "end": 2, "layout": layout, "hook": "Heading"}
                    if layout == "track":
                        clip["look"] = templates.get("b-standup")["look"]
                    got = render.render_clip(src, root, layout, clip, [], 640, 360, extras={"studio_layer": True})
                    self.assertEqual(got["layout"], layout)
                    if layout == "podcast":
                        self.assertEqual(got["cap_places"], [(0, 1, 960), (1, 2, 1450)])
                    else:
                        self.assertIn(r"\fscx150", (root / "track.ass").read_text(encoding="utf-8"))
                    info = media.probe(root / got["file"])
                    self.assertEqual((info["width"], info["height"]), (1080, 1920))
                    self.assertAlmostEqual(info["duration"], 2, delta=0.05)
            with patch.object(split, "_cv2", return_value=None), patch.object(render, "_qsv_ok", False):
                for layout, fallback in (("podcast", "blur"), ("track", "crop")):
                    got = render.render_clip(src, root, f"plain-{layout}", {"start": 0, "end": 0.5, "layout": layout}, [], 640, 360)
                    self.assertEqual(got["layout"], fallback)


if __name__ == "__main__":
    unittest.main()
