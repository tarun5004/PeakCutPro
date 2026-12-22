"""Exercise the real V2 job, Studio import and export with synthetic media and fake AI/ASR."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
DATA = tempfile.TemporaryDirectory(prefix="pc-v2-flow-")
os.environ.update(PEAKCUT_DATA=DATA.name, DATABASE_URL="", PEAKCUT_ACCOUNTS="0",
                  PEAKCUT_ASR_URL="", PEAKCUT_FETCH_MODEL="0", PEAKCUT_UPDATE_CHECK="0",
                  PEAKCUT_AI_PROVIDER="ollama", PEAKCUT_AI_MODELS="fixture",
                  PEAKCUT_AI_BASE_URL="http://127.0.0.1:9/v1", PEAKCUT_KEEP_SOURCE="1")
from studio import auth, brain, ctx, db, editor, editor_render, jobs, server, transcribe
from fastapi.testclient import TestClient


class V2Workflow(unittest.TestCase):
    def test_generate_import_and_export_without_a_paid_provider(self):
        db.init()
        self.addCleanup(db.engine.dispose)
        source = Path(DATA.name) / "fixture.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=12:d=9",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=9", "-shortest",
                        "-c:v", "libx264", "-threads", "1", str(source)], check=True, timeout=20)
        sentence = "Air resistance slows falling objects down."
        words = [{"w": word, "s": 1 + i, "e": 1.5 + i} for i, word in enumerate(sentence.split())]
        base = "http://127.0.0.1:8765"
        client = TestClient(server.app, base_url=base, headers={"Origin": base})
        self.addCleanup(client.close)
        owner = auth.local_user().id
        with ctx.as_user(owner):
            project = editor.create({"name": "Synthetic teaching fixture"})
            project = editor.attach_upload(project["id"], source, source.name, "video")
        with patch.object(jobs, "enqueue") as enqueue, patch.object(server, "_need_ai"):
            response = client.post("/api/studio/clip-jobs", json={
                "authorized": True, "project_id": project["id"], "asset_id": project["assets"][0]["id"],
                "options": {"content_profile": "lecture", "min_len": 5, "max_len": 10,
                            "max_clips": 1, "captions": False},
            })
        self.assertEqual(response.status_code, 200, response.text)
        job = enqueue.call_args.args[0]
        with patch.object(transcribe, "transcribe", return_value=words), \
             patch.object(transcribe, "model_ready", return_value=True), \
             patch.object(brain, "ask_ai", return_value=([{
                 "id": "c01", "accept": True, "quote": sentence, "reason": "A complete explanation.",
                 "title": "Why air resistance matters", "scores": dict.fromkeys(
                     ("hook", "relevance", "context", "clarity", "value", "boundary"), 85),
             }], "fixture", 46)) as ai:
            with ctx.as_user(owner):
                jobs._run_job(job)
        self.assertEqual(ai.call_count, 1)
        self.assertEqual(job["status"], "done")
        clip = job["clips"][0]
        self.assertEqual((clip["start"], clip["end"], clip["status"]), (1, 6.5, "done"))
        rendered = Path(job["dir"]) / "clips" / clip["file"]
        before = rendered.read_bytes()
        self.assertEqual(len(list((Path(job["dir"]) / "candidate-checkpoints").glob("*.json"))), 1)
        titles = [{"text": text, "supporting_quote": sentence} for text in (
            "Why air resistance matters", "What slows falling objects?", "Falling objects and air resistance")]
        with patch.object(brain, "ask_ai", return_value=({
            "titles": titles, "recommended_index": 1, "description": sentence,
            "rationale": "Names the question answered.", "hashtags": ["Physics"],
        }, "fixture", 36)) as ai:
            suggestions = client.post(f"/api/jobs/{job['id']}/clips/{clip['id']}/metadata-suggestions")
        self.assertEqual(suggestions.status_code, 200, suggestions.text)
        self.assertEqual(suggestions.json()["titles"], titles)
        self.assertEqual(ai.call_count, 1)
        self.assertEqual(clip["title"], "Why air resistance matters")
        self.assertEqual(rendered.read_bytes(), before)
        with ctx.as_user(owner):
            edit = editor.create({"job_id": job["id"], "clip_id": clip["id"]})
            original = editor.asset_path(edit["id"], edit["assets"][0]["id"])
        self.assertEqual((edit["segments"][0]["in"], edit["segments"][0]["out"]), (1, 6.5))
        self.assertEqual(editor_render.mapped_words(edit)[0]["s"], 0)
        path = Path(DATA.name) / "edited-export.mp4"
        editor_render.render_project(edit, {edit["assets"][0]["id"]: original}, path)
        self.assertTrue(path.is_file())
        duration = json.loads(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_format", "-of", "json", str(path)], timeout=15))["format"]["duration"]
        self.assertAlmostEqual(float(duration), 5.5, delta=.15)


if __name__ == "__main__":
    unittest.main()
