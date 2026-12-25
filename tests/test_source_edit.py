"""Local source timeline through the real API gate, queue, and FFmpeg."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, ".")
DATA = tempfile.TemporaryDirectory(prefix="pc-source-edit-")
os.environ.update(PEAKCUT_DATA=DATA.name, DATABASE_URL="", PEAKCUT_ACCOUNTS="1",
                  PEAKCUT_PUBLIC_URL="http://127.0.0.1:8765", PEAKCUT_FETCH_MODEL="0", PEAKCUT_UPDATE_CHECK="0",
                  PEAKCUT_AZURE_STORAGE_ACCOUNT="", PEAKCUT_STORAGE_FILE=str(Path(DATA.name) / "storage.json"))

from fastapi.testclient import TestClient
from PIL import Image
from studio import auth, config, ctx, db, jobs, load, media, server, source_edit


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg and FFprobe")
class SourceTimelineTest(unittest.TestCase):
    def test_manual_range_storyboard_transcript_and_owned_source(self):
        db.init()
        owner, _ = auth._create("source-owner@example.test", "Owner", google_sub="source-owner")
        stranger, _ = auth._create("source-stranger@example.test", "Stranger", google_sub="source-stranger")
        client = TestClient(server.app, base_url=config.PUBLIC_URL, headers={"Origin": config.PUBLIC_URL},
                            client=("127.0.0.1", 50000))
        self.addCleanup(client.close)
        headers = {"Cookie": f"{auth.COOKIE}={auth.start_session(owner.id)}"}
        other = {"Cookie": f"{auth.COOKIE}={auth.start_session(stranger.id)}"}
        jid = "source-test-01"
        directory = config.user_dir(owner.id) / "jobs" / jid
        (directory / "clips").mkdir(parents=True)
        source = directory / "source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=180x320:d=3:r=30",
                        "-f", "lavfi", "-i", "color=c=blue:s=180x320:d=3:r=30", "-f", "lavfi", "-i", "sine=f=300:d=6",
                        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a",
                        "-c:v", "libx264", "-c:a", "aac", "-shortest", str(source)], check=True, timeout=30)
        (directory / "words.json").write_text(json.dumps([{"w": "Opening", "s": .1, "e": .4},
                                                          {"w": "Selected", "s": 2, "e": 2.4},
                                                          {"w": "words", "s": 3.5, "e": 4}]), encoding="utf-8")
        job = {"id": jid, "user": owner.id, "dir": str(directory), "source_path": str(source),
               "source": {"type": "file", "path": str(source)}, "status": "done", "kind": "video", "creator": None,
               "duration": 6, "width": 180, "height": 320, "title": "Source video", "created": 1, "clips": [],
               "options": {"captions": True, "cap_lang": "hi"}}
        jobs._jobs[jid] = job
        self.addCleanup(jobs._jobs.pop, jid, None)
        self.addCleanup(jobs._by_user.pop, owner.id, None)
        jobs.save(job)
        base = f"/api/jobs/{jid}"
        self.assertEqual(client.get(base + "/said?a=1&b=5", headers=headers).json(), {"text": "Selected words"})
        self.assertEqual(client.get(base + "/said?a=1&b=5", headers=other).status_code, 404)
        self.assertEqual(client.post(base + "/range", json={"start": 1, "end": 2}, headers=headers).status_code, 400)
        self.assertEqual(client.post(base + "/range", json={"start": 1, "end": 9}, headers=headers).status_code, 400)
        self.assertEqual(client.post(base + "/range", json={"start": 1, "end": 5}, headers=other).status_code, 404)
        self.assertEqual(client.post(base + "/sb", headers=other).status_code, 404)
        self.assertEqual(client.post(base + "/sb", headers=headers).json()["state"], "making")
        self.assertEqual(client.post(base + "/sb", headers=headers).json()["state"], "making")
        with patch.object(load, "MIN_FREE_DISK_GB", .1), ctx.as_user(owner.id):
            self._take(owner.id, jid, None)
            source_edit.render_storyboard(job)
        status = client.post(base + "/sb", headers=headers).json()
        self.assertEqual(status["state"], "ready", status)
        data = client.get(base + "/sb/0.jpg", headers=headers)
        self.assertEqual(data.status_code, 200)
        self.assertEqual(client.get(base + "/sb/0.jpg", headers=other).status_code, 404)
        with Image.open(io.BytesIO(data.content)) as sheet:
            red = sheet.getpixel((source_edit.WIDTH // 2, source_edit.HEIGHT // 2))
            blue = sheet.getpixel((source_edit.WIDTH * 5 + source_edit.WIDTH // 2, source_edit.HEIGHT // 2))
            self.assertGreater(red[0], 4 * red[2])
            self.assertGreater(blue[2], 4 * blue[0])
        result = client.post(base + "/range", json={"start": 1, "end": 5, "hook": "Chosen moment"}, headers=headers)
        self.assertEqual(result.status_code, 200, result.text)
        response = result.json()
        self.assertTrue(response["job"]["kept"]["whole"])
        cid = response["clip"]
        self.assertEqual(response["job"]["clips"][0]["status"], "queued")
        self._take(owner.id, jid, cid)
        jobs._load_file(directory / "job.json", owner.id)
        jobs._pick_up_after_restart()
        job = jobs._jobs[jid]
        self._take(owner.id, jid, cid)
        callback = Mock()
        with patch.object(load, "MIN_FREE_DISK_GB", .1), ctx.as_user(owner.id), \
                patch.object(jobs.brain, "translate_captions") as translate, \
                patch.object(jobs.brain, "english_captions") as english, \
                patch.object(jobs, "on_clip_ready", [callback]):
            source_edit.render_manual(job, job["clips"][0])
        translate.assert_not_called()
        english.assert_not_called()
        callback.assert_not_called()
        clip = job["clips"][0]
        self.assertEqual(clip["status"], "done", clip.get("error"))
        self.assertEqual(clip["hook"], "Chosen moment")
        self.assertEqual(clip["title"], "Selected words")
        self.assertAlmostEqual(media.probe(directory / "clips" / clip["file"])["duration"], 4, delta=.12)
        self.assertIn("selected", (directory / "clips" / f"{cid}.ass").read_text(encoding="utf-8").casefold())

        with self.assertRaisesRegex(ValueError, "180 seconds"):
            source_edit._interval({"duration": 500}, 0, 181, minimum=3, maximum=180)
        self.assertEqual(client.post(base + "/slim", json={}, headers=headers).status_code, 400)
        self.assertEqual(client.post(base + "/slim", json={"confirmed": True}, headers=other).status_code, 404)
        self.assertTrue(source.is_file())
        compacted = client.post(base + "/slim", json={"confirmed": True}, headers=headers)
        self.assertEqual(compacted.status_code, 200, compacted.text)
        self.assertGreater(compacted.json()["bytes"], 0)
        self.assertFalse(source.exists())
        self.assertTrue(job["video_deleted"])
        retained = Path(clip["src"])
        self.assertTrue(retained.is_file())
        clip.update(src_offset=8, src_end=14)
        job.update(duration=16)
        jobs.save(job)
        unavailable = client.post(base + "/range", json={"start": 2, "end": 6}, headers=headers)
        self.assertEqual(unavailable.status_code, 400, unavailable.text)
        result = client.post(base + "/range", json={"start": 9, "end": 12}, headers=headers)
        self.assertEqual(result.status_code, 200, result.text)
        new_id = result.json()["clip"]
        self.assertEqual(result.json()["job"]["kept"]["parts"], [[8, 14]])
        self._take(owner.id, jid, new_id)
        with patch.object(load, "MIN_FREE_DISK_GB", .1), ctx.as_user(owner.id):
            source_edit.render_manual(job, job["clips"][-1])
        remake = job["clips"][-1]
        self.assertEqual(remake["status"], "done", remake.get("error"))
        self.assertEqual(remake["src_offset"], 8)
        self.assertEqual(Path(remake["src"]).name, f"{new_id}.src.mp4")
        self.assertTrue(retained.is_file())

    def _take(self, uid, jid, cid):
        with jobs._q.cv:
            self.assertTrue(jobs._q.lines.get(uid), "The source task never reached the worker queue")
        self.assertEqual(jobs._q.get(), ("source-edit", jid, cid))
        jobs._q.done()


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        db.engine.dispose()
        DATA.cleanup()
