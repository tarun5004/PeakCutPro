"""Generated-clip Studio routes against the app gate and real, synthetic FFmpeg media."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, ".")
DATA = tempfile.TemporaryDirectory(prefix="pc-clipstudio-test-")
os.environ.update(PEAKCUT_DATA=DATA.name, DATABASE_URL="", PEAKCUT_ACCOUNTS="1",
                  PEAKCUT_PUBLIC_URL="http://127.0.0.1:8765", PEAKCUT_FETCH_MODEL="0", PEAKCUT_UPDATE_CHECK="0",
                  PEAKCUT_AZURE_STORAGE_ACCOUNT="", PEAKCUT_STORAGE_FILE=str(Path(DATA.name) / "storage.json"))

from fastapi.testclient import TestClient
from PIL import Image
from studio import auth, brain, clipstudio, clipstudio_jobs, config, ctx, db, jobs, load, media, server, templates


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg and FFprobe")
class GeneratedClipStudioTests(unittest.TestCase):
    def setUp(self):
        db.init()
        tag = self._testMethodName.split("_")[1]
        owner, _ = auth._create(f"{tag}-clip-owner@example.test", "Owner", google_sub=f"{tag}-owner")
        stranger, _ = auth._create(f"{tag}-clip-stranger@example.test", "Stranger", google_sub=f"{tag}-stranger")
        origin = config.PUBLIC_URL
        self.client = TestClient(server.app, base_url=origin, headers={"Origin": origin}, client=("127.0.0.1", 50000))
        self.addCleanup(self.client.close)
        self.owner = {"Cookie": f"{auth.COOKIE}={auth.start_session(owner.id)}"}
        self.stranger = {"Cookie": f"{auth.COOKIE}={auth.start_session(stranger.id)}"}
        self.user = owner.id
        self.jid = "example-job-001"
        self.directory = config.user_dir(owner.id) / "jobs" / self.jid
        (self.directory / "clips").mkdir(parents=True)
        self.source = self.directory / "source.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=180x320:d=4:r=30",
                        "-f", "lavfi", "-i", "sine=f=300:d=4", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(self.source)],
                       check=True, timeout=30)
        words = [{"w": "Hello", "s": .2, "e": .6}, {"w": "from", "s": .6, "e": .8}, {"w": "Studio", "s": .8, "e": 1.4}]
        (self.directory / "words.json").write_text(json.dumps(words), encoding="utf-8")
        clips = []
        for cid in ("clip01", "clip02"):
            name = f"{cid}.mp4"
            shutil.copyfile(self.source, self.directory / "clips" / name)
            clips.append({"id": cid, "file": name, "title": "Example", "hook": "Source headline", "score": 80,
                          "description": "Fixture source", "hashtags": [], "start": 0, "end": 4, "status": "done",
                          "version": 1, "look": templates.clean_look({"layout": "fit"})})
        self.job = {"id": self.jid, "user": self.user, "dir": str(self.directory), "source_path": str(self.source),
                    "source": {"type": "upload"}, "status": "done", "kind": "video", "creator": None,
                    "clips": clips, "options": {"captions": True}, "height": 320, "width": 180, "created": 1}
        jobs.save(self.job)
        jobs._jobs[self.jid] = self.job
        self.addCleanup(jobs._jobs.pop, self.jid, None)
        self.url = f"/api/jobs/{self.jid}/clips/clip01/studio"

    def reply(self, endpoint, **kwargs):
        response = self.client.post(self.url + endpoint, headers=self.owner, **kwargs)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _take_pending(self):
        queue = jobs._q
        if self.job["clips"][0]["studio_pending"]["kind"] == "layer":
            self.assertIn(("clip-layer", self.jid, "clip01"), queue.quick)
            self.assertEqual(queue.get(quick_only=True), ("clip-layer", self.jid, "clip01"))
            return False
        self.assertTrue(queue.lines.get(self.user), "The Studio intent never reached the worker queue")
        self.assertEqual(queue.get(), ("clip-studio", self.jid, "clip01"))
        return True

    def process(self):
        counted = self._take_pending()
        try:
            with ctx.as_user(self.user):
                clipstudio_jobs.run(self.job, self.job["clips"][0])
        finally:
            if counted:
                jobs._q.done()
        self.assertNotIn("studio_error", self.job["clips"][0], self.job["clips"][0].get("studio_error"))

    def test_manual_link_renders_only_the_selected_range_without_ai(self):
        url = "https://www.youtube.com/watch?v=manual-test"
        payload = {"url": url, "manual_range": {"start": .5, "end": 3.5}, "options": {"layout": "fit"}}

        def download_section(url, directory, stem, start, end, height, *, exact):
            self.assertEqual((start, end, exact), (.5, 3.5, True))
            output = directory / (stem + ".mp4")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.5", "-i", str(self.source),
                            "-t", "3", "-an", "-c:v", "libx264", str(output)], check=True, timeout=30)
            return output

        with patch.object(brain, "require_ai", side_effect=AssertionError("Manual cuts do not need AI")), \
             patch.object(media, "info", return_value={"kind": "video", "is_live": False, "duration": 4,
                                                       "title": "Example", "uploader": ""}), \
             patch.object(media, "download_section", side_effect=download_section) as download, \
             patch.object(load, "MIN_FREE_DISK_GB", .1):
            bad = self.client.post("/api/jobs", headers=self.owner, json={**payload, "manual_range": {"start": 3.5, "end": .5}})
            self.assertEqual(bad.status_code, 400, bad.text)
            response = self.client.post("/api/jobs", headers=self.owner, json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            jid = response.json()["id"]
            with ctx.as_user(self.user):
                job = jobs.get(jid)
                self.assertEqual(jobs._q.get(), ("job", jid, None))
                try:
                    jobs._run_job(job)
                finally:
                    jobs._q.done()
            self.assertEqual(job["status"], "done")
            self.assertEqual(len(job["clips"]), 1)
            clip = job["clips"][0]
            self.assertEqual((clip["start"], clip["end"], clip["status"]), (.5, 3.5, "done"))
            self.assertFalse(clip["captions"])
            out = Path(job["dir"]) / "clips" / clip["file"]
            self.assertAlmostEqual(media.probe(out, require_audio=False)["duration"], 3, delta=.12)
            download.assert_called_once()

    def test_edit_uses_owner_layers_and_real_audio_video_export(self):
        other = self.client.post(self.url + "/layers", headers=self.stranger)
        self.assertEqual(other.status_code, 404, other.text)
        late = self.client.post(self.url + "/after", headers=self.stranger, json={"job": self.jid, "clip": "clip02"})
        self.assertEqual(late.status_code, 404, late.text)
        self.assertEqual(self.reply("/layers"), {"state": "making", "step": "Waiting for the Studio worker"})
        self.assertTrue(clipstudio_jobs.busy(self.user))
        self.assertEqual(self.reply("/layers")["state"], "making")
        with patch.object(load, "MIN_FREE_DISK_GB", .1):
            self.process()
            layer = self.reply("/layers")
            self.assertEqual(layer["state"], "ready")
            self.assertEqual([w["w"] for w in layer["words"]], ["Hello", "from", "Studio"])
            raw = f"/media/{self.jid}/{layer['file']}"
            self.assertEqual(self.client.get(raw, headers=self.owner).status_code, 200)
            self.assertEqual(self.client.get(raw, headers=self.stranger).status_code, 404)
            source_frame = self.url.removesuffix("/studio") + "/source.jpg"
            self.assertEqual(self.client.get(source_frame, headers=self.owner).headers["content-type"], "image/jpeg")
            self.assertEqual(self.client.get(source_frame, headers=self.stranger).status_code, 404)
            image = io.BytesIO()
            Image.new("RGBA", (64, 64), (255, 10, 10, 190)).save(image, "PNG")
            upload = self.reply("/image", files={"file": ("sticker.png", image.getvalue(), "image/png")})
            image_url = f"/media/{self.jid}/{upload['file']}"
            self.assertEqual(self.client.get(image_url, headers=self.owner).status_code, 200)
            self.assertEqual(self.client.get(image_url, headers=self.stranger).status_code, 404)
            self.reply("/music/lib", json={"id": "happy-clappy"})
            song = self.directory / "song.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=400:d=3", str(song)],
                           check=True, timeout=15)
            uploaded = self.reply("/music", files={"file": ("song.wav", song.read_bytes(), "audio/wav")})
            song_url = f"/media/{self.jid}/{uploaded['clips'][0]['studio']['music_file']}"
            self.assertEqual(self.client.get(song_url, headers=self.owner).status_code, 200)
            self.assertEqual(self.client.get(song_url, headers=self.stranger).status_code, 404)
            queued = self.reply("", json={"music": {"vol": 20}, "look": "warm", "cuts": [[1.5, 2.5]],
                "gaps": [[0, .3]], "range": [0, 3], "over": True, "words": layer["words"],
                "effects": [{"kind": kind, "at": at, "dur": .3} for kind, at in
                            (("slow", .3), ("fast", .8), ("zoom", 1), ("flash", 1.3), ("shake", 1.6))],
                "sounds": [{"id": clipstudio.library()["sounds"][0]["id"], "at": .6}],
                "hook": {"text": "Edited headline", "at": .5},
                "layers": {"cap": {"y": 75}, "hook_style": {"in": "bounce"}, "frame": {"s": .8, "bg": "AA1100"}},
                "images": [{"file": upload["file"], "at": 0, "dur": 2, "w": 30}],
                "texts": [{"text": "Extra line", "at": .4, "dur": 1.5, "x": 35, "in": "pop"}]})
            self.assertEqual(queued["clips"][0]["status"], "rendering")
            self.assertNotIn("studio_pending", queued["clips"][0])
            # Lose the in-memory queue item, then reconstruct it from job.json as startup does.
            self._take_pending()
            jobs._q.done()
            jobs._load_file(self.directory / "job.json", self.user)
            self.addCleanup(jobs._by_user.pop, self.user, None)
            self.job = jobs._jobs[self.jid]
            self.assertTrue(self.job["clips"][0]["studio_pending"])
            jobs._pick_up_after_restart()
            self.process()
            clip = self.job["clips"][0]
            self.assertEqual(clip["version"], 2)
            output = self.directory / "clips" / clip["file"]
            self.assertAlmostEqual(media.probe(output)["duration"], 3, delta=.15)
            self.assertEqual(clipstudio.base(self.job, clip).read_bytes(), self.source.read_bytes())
            joined = self.reply("/after", json={"job": self.jid, "clip": "clip02"})
            self.reply("", json={"after": [{**joined, "dur": 0}], "own": {"vol": 80}})
            self.process()
            self.assertAlmostEqual(media.probe(output)["duration"], 8, delta=.2)
            self.assertEqual(self.job["clips"][0]["studio"]["after"][0]["dur"], 4)
            self.reply("", json={})
            self.process()
            self.assertEqual(output.read_bytes(), self.source.read_bytes())


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        db.engine.dispose()
        DATA.cleanup()
