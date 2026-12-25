import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import analysis, content_profiles, jobs, media, metadata


class StagedAnalysisTests(unittest.TestCase):
    def test_real_visual_signals_and_frame_from_synthetic_video(self):
        with tempfile.TemporaryDirectory(prefix="pc-motion-") as folder:
            path = Path(folder) / "motion.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=4",
                            "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-shortest",
                            "-c:v", "libx264", "-threads", "1", str(path)], check=True, timeout=20)
            self.assertAlmostEqual(media.probe(path)["duration"], 4, places=1)
            wav = Path(folder) / "audio.wav"
            media.extract_audio(path, wav)
            self.assertAlmostEqual(len(media.load_audio(wav)) / 16000, 4, places=1)
            activity, scenes = analysis.visual_signals(path, 0, 4)
            self.assertTrue(any(value > 0 for _, value in activity))
            self.assertTrue(all(0 <= at < 4 for at, _ in activity))
            self.assertTrue(all(0 <= at < 4 for at in scenes))
            self.assertTrue(analysis.frame_at(path, 1).startswith(b"\xff\xd8"))

    def test_one_bounded_request_and_server_owned_timestamps(self):
        strategy = content_profiles.resolve_profile("lecture")
        words = [{"w": word, "s": i, "e": i + .5}
                 for i, word in enumerate("Gravity pulls objects down.".split())]
        judgment = {"id": "c01", "accept": True, "quote": "Gravity pulls objects down.",
                    "reason": "Complete explanation.", "title": "How gravity pulls objects",
                    "start": 500, "end": 600, "scores": dict.fromkeys(strategy["weights"], 75)}
        with patch("studio.brain.ask_ai", return_value=([judgment], "mock", 56)) as ask:
            rows, info = analysis.find_clips(words, [], 10, strategy, min_len=3, max_len=6)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["start"], rows[0]["end"]), (0, 3.5))
        self.assertEqual(info["tokens"], 56)
        self.assertTrue(ask.call_args.kwargs["single_attempt"])
        self.assertEqual(ask.call_count, 1)

    def test_unmatched_quote_does_not_drop_grounded_candidates(self):
        strategy = content_profiles.resolve_profile("lecture")
        shortlist = [
            {"id": "c01", "start": 0, "end": 4, "text": "Gravity pulls objects down.", "observations": {}},
            {"id": "c02", "start": 5, "end": 9, "text": "Air resistance slows them.", "observations": {}},
        ]
        answer = {"accept": True, "reason": "Complete explanation.", "title": "How gravity works",
                  "scores": dict.fromkeys(strategy["weights"], 75)}
        reply = [dict(answer, id="c01", quote="GRAVITY  pulls objects down."),
                 dict(answer, id="c02", quote="This phrase was invented.")]
        with patch("studio.candidates.build_candidates", return_value=shortlist), \
                patch("studio.brain.ask_ai", return_value=(reply, "mock", 37)):
            clips, info = analysis.find_clips([], [], 10, strategy)
        self.assertEqual([(clip["start"], clip["end"]) for clip in clips], [(0, 4)])
        self.assertEqual(clips[0]["analysis"]["quote"], "Gravity pulls objects down.")
        self.assertIn("did not match", info["note"])

    def test_audio_refusal_uses_existing_completed_video(self):
        path = Path("source.mp4")
        video = Mock()
        saved = (path, {"width": 160, "height": 90, "duration": 10})
        job = {"source": {"url": "https://www.youtube.com/watch?v=abcdefghijk"}, "dir": "."}
        with patch.object(media, "download_audio", side_effect=media.YouTubeBlocked(media.YT_BLOCKED)), \
                patch.object(jobs, "retained_url_video", return_value=saved) as retained:
            audio, result = jobs._url_audio(job, video, None)
            self.assertEqual((audio, result), (path, saved))
            retained.assert_called_once_with(job)
            video.result.assert_called_once()
            with self.assertRaises(media.YouTubeBlocked):
                jobs._url_audio(job, None, None)

    def test_cancelled_shortlist_does_not_contact_ai(self):
        def cancel():
            raise InterruptedError()
        with patch("studio.brain.ask_ai") as ask, self.assertRaises(InterruptedError):
            analysis.find_clips([], [], 10, content_profiles.resolve_profile("lecture"), check_cancel=cancel)
        ask.assert_not_called()


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.source = "Gravity makes objects fall. Air resistance slows them down."
        self.reply = {"titles": [
            {"text": "Why objects fall", "supporting_quote": "Gravity makes objects fall."},
            {"text": "How air resistance slows falling objects", "supporting_quote": "Air resistance slows them down."},
            {"text": "Gravity and air resistance explained", "supporting_quote": self.source},
        ], "recommended_index": 2, "description": "Gravity and air resistance affect falling objects.",
            "hashtags": ["Gravity", "Physics"], "thumbnail_text": "Why Objects Fall", "rationale": "Names both forces."}

    def test_metadata_reuses_only_clip_text(self):
        with patch("studio.brain.ask_ai", return_value=(self.reply, "mock", 41)) as ask:
            result = metadata.suggest(self.source, content_profiles.resolve_profile("lecture"))
        self.assertEqual(len(result["titles"]), 3)
        self.assertEqual(result["recommended_index"], 2)
        self.assertTrue(ask.call_args.kwargs["single_attempt"])
        self.assertEqual(ask.call_count, 1)

    def test_invented_number_or_evidence_is_rejected(self):
        for change in ({"text": "Gravity pushes objects at 50 mph"}, {"supporting_quote": "It moves up."}):
            reply = {**self.reply, "titles": [{**self.reply["titles"][0], **change}, *self.reply["titles"][1:]]}
            with patch("studio.brain.ask_ai", return_value=(reply, "mock", 41)), self.assertRaises(ValueError):
                metadata.suggest(self.source, content_profiles.resolve_profile("lecture"))


if __name__ == "__main__":
    unittest.main()
