"""Bounded batch tests. Cloud CI can also exercise a real twenty-minute output."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, ".")
ROOT = tempfile.TemporaryDirectory(prefix="pc-batch-test-")
os.environ.update(PEAKCUT_DATA=ROOT.name, PEAKCUT_STORAGE_FILE=str(Path(ROOT.name) / "storage.json"),
                  DATABASE_URL="", PEAKCUT_ACCOUNTS="0", PEAKCUT_PUBLIC_URL="http://127.0.0.1:8765",
                  PEAKCUT_FETCH_MODEL="0", PEAKCUT_UPDATE_CHECK="0", PEAKCUT_AZURE_STORAGE_ACCOUNT="")
from studio import accounts, batch, batch_fetch, brain, ctx, db, jobs, link_preview, load, media, posting, server, transcribe


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe are required")
class BatchTests(unittest.TestCase):
    def setUp(self):
        db.init()
        self.client = TestClient(server.app, base_url="http://127.0.0.1:8765",
                                 headers={"Origin": "http://127.0.0.1:8765"}, client=("127.0.0.1", 12345))
        self.addCleanup(self.client.close)
        self.queue = jobs._FairQueue()
        queue_patch = patch.object(jobs, "_q", self.queue)
        queue_patch.start()
        self.addCleanup(queue_patch.stop)
        account_patch = patch.object(load, "MIN_FREE_DISK_GB", .1)
        account_patch.start()
        self.addCleanup(account_patch.stop)

    def source(self, name, duration, audio=False):
        path = Path(ROOT.name) / name
        command = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=32x32:r=1"]
        if audio:
            command += ["-f", "lavfi", "-i", "sine=frequency=500:sample_rate=16000"]
        subprocess.run(command + ["-t", str(duration), "-c:v", "libx264", "-threads", "1", "-preset",
                                  "ultrafast", "-g", "10", str(path)], check=True, timeout=90)
        return path

    def import_file(self, path):
        with patch.object(brain, "require_ai", side_effect=AssertionError("Batch import requires no AI key")):
            response = self.client.post("/api/upload/start", json={
                "name": path.name, "size": path.stat().st_size, "purpose": "batch-source"})
            self.assertEqual(response.status_code, 200, response.text)
            upload = response.json()
            with path.open("rb") as stream:
                for index in range(upload["parts"]):
                    r = self.client.put(f"/api/upload/{upload['id']}/{index}", content=stream.read(upload["part"]))
                    self.assertEqual(r.status_code, 200, r.text)
            response = self.client.post(f"/api/upload/{upload['id']}/finish")
            self.assertEqual(response.status_code, 200, response.text)
        job = jobs._jobs[response.json()["id"]]
        self.addCleanup(jobs._jobs.pop, job["id"], None)
        self.addCleanup(jobs._by_user[job["user"]].pop, job["id"], None)
        self.assertEqual(self.queue.get(), ("job", job["id"], None))
        with ctx.as_user(job["user"]):
            jobs._run_job(job)
        self.queue.done()
        self.assertEqual(job["status"], "done")
        return job

    def enqueue(self, job, ranges, *, title, captions, aspect="16:9"):
        body = {"id": title * 32, "ranges": [{"start": a, "end": b} for a, b in ranges],
                "aspect": aspect, "captions": captions, "lang": "en"}
        url = f"/api/jobs/{job['id']}/batch"
        response = self.client.post(url, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.post(url, json=body).json()["clips"], response.json()["clips"])
        self.assertEqual(self.queue.get(), ("batch-export", job["id"], body["id"]))
        self.assertTrue(self.queue.exporting_batch)
        with ctx.as_user(job["user"]):
            batch.run(job, body["id"])
        self.queue.done()
        self.assertFalse(self.queue.exporting_batch)
        return [c for c in job["clips"] if c["batch_id"] == body["id"]]

    def test_local_three_hour_source_can_seek_and_export_a_late_range(self):
        job = self.import_file(self.source("three-hours.mp4", 10800))
        self.assertEqual(job["duration"], 10800)
        preview = self.client.get(f"/api/jobs/{job['id']}/batch-source", headers={"Range": "bytes=0-31"})
        self.assertEqual((preview.status_code, len(preview.content)), (206, 32))
        length = 1200 if os.environ.get("PEAKCUT_TEST_LONG_EXPORT") == "1" else 3
        with ctx.as_user(job["user"]):
            _, spans, _ = batch._request(job, {"id": "f" * 32, "ranges": [{"start": 9000, "end": 10200}],
                                                "aspect": "16:9", "captions": False, "lang": "en"})
        self.assertEqual(spans, [(9000, 10200)])
        [clip] = self.enqueue(job, [(9000, 9000 + length)], title="a", captions=False)
        self.assertEqual(clip["status"], "done", clip.get("error"))
        probe = media.probe(Path(job["dir"]) / "clips" / clip["file"], require_audio=False)
        self.assertEqual((probe["width"], probe["height"]), (1280, 720))
        self.assertAlmostEqual(probe["duration"], length, delta=.5)
        bid = "c" * 32
        url = f"/api/jobs/{job['id']}/batch"
        queued = self.client.post(url, json={"id": bid, "ranges": [{"start": 10, "end": 14}],
                                            "aspect": "16:9", "captions": False, "lang": "en"})
        self.assertEqual(queued.status_code, 200, queued.text)
        stopped = self.client.post(f"{url}/{bid}/stop")
        self.assertEqual(stopped.status_code, 200, stopped.text)
        self.assertEqual(job["clips"][-1]["status"], "error")
        self.assertEqual(self.queue.get(), ("batch-export", job["id"], bid))
        batch.run(job, bid)
        self.queue.done()
        self.assertNotIn("file", job["clips"][-1])

    def test_ai_range_reuses_prepared_upload_and_can_be_retried(self):
        original = self.import_file(self.source("highlight-source.mp4", 12, audio=True))
        endpoint = f"/api/jobs/{original['id']}/find-highlights"
        request = {"id": "a" * 32, "start": 2, "end": 10, "options": {"max_clips": 2, "focus": "Useful ideas"}}
        with patch.object(brain, "require_ai"):
            self.assertEqual(self.client.post(endpoint, json={**request, "end": 30}).status_code, 400)
            self.assertEqual(self.client.post(endpoint, json={**request, "start": 9}).status_code, 400)
            response = self.client.post(endpoint, json=request)
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertEqual(self.client.post(endpoint, json=request).json()["id"], result["id"])
            self.assertEqual(self.client.post(endpoint, json={**request, "end": 9}).status_code, 409)
        queued = jobs._jobs[result["id"]]
        self.addCleanup(jobs._jobs.pop, queued["id"], None)
        self.addCleanup(jobs._by_user[queued["user"]].pop, queued["id"], None)
        self.assertEqual(self.queue.get(), ("job", queued["id"], None))
        self.queue.done()
        self.assertTrue(Path(queued["source"]["path"]).samefile(original["source"]["path"]))
        self.assertEqual(original["status"], "done")
        self.assertEqual((result["options"]["range_start"], result["options"]["range_end"]), (2, 10))
        self.assertEqual(result["options"]["max_clips"], 2)

    def test_selected_audio_gets_offset_correct_captions_and_batch_publishing_is_idempotent(self):
        job = self.import_file(self.source("speech-fixture.mp4", 8, audio=True))
        with patch.object(transcribe, "model_ready", return_value=True), \
             patch.object(transcribe, "transcribe", return_value=[{"w": "Fixture", "s": .25, "e": .7}]) as asr:
            clips = self.enqueue(job, [(1, 4), (4, 7)], title="b", captions=True, aspect="9:16")
        self.assertEqual(asr.call_count, 2)
        self.assertTrue(all(len(call.args[0]) <= 3 * 16000 for call in asr.call_args_list))
        for clip in clips:
            self.assertEqual(clip["status"], "done", clip.get("error"))
            srt = self.client.get(f"/api/jobs/{job['id']}/batch/{clip['id']}/captions")
            self.assertEqual(srt.status_code, 200)
            self.assertIn("00:00:00,250 --> 00:00:00,700", srt.text)
            probe = media.probe(Path(job["dir"]) / "clips" / clip["file"])
            self.assertEqual((probe["width"], probe["height"]), (720, 1280))
        selection = {"job": job["id"], "clips": [c["id"] for c in clips], "accounts": ["yt"], "authorized": True}
        with patch.object(accounts, "get", return_value={"id": "yt", "platform": "youtube", "name": "Channel"}), \
             patch.object(posting, "_posts", []):
            self.assertEqual(self.client.post("/api/posts/batch", json={**selection, "authorized": False}).status_code, 400)
            first = self.client.post("/api/posts/batch", json=selection)
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(first.json()["queued"], 2)
            self.assertEqual(self.client.post("/api/posts/batch", json=selection).json()["queued"], 0)
            posting._posts[0]["yt_session"] = "private-upload-session"
            with ctx.as_user(job["user"]):
                self.assertNotIn("yt_session", posting.overview()["posts"][0])
                self.assertNotIn("yt_session", posting._row(posting._posts[0], {}))

    def test_youtube_resume_streams_only_unaccepted_bytes(self):
        path = Path(ROOT.name) / "transfer-fixture.bin"
        path.write_bytes(b"0123456789")
        seen = []

        def put(url, *, content, headers, timeout):
            seen.append((headers.get("Content-Range"), content if isinstance(content, bytes) else b"".join(content)))
            if len(seen) == 1:
                return httpx.Response(308, headers={"Range": "bytes=0-3"})
            return httpx.Response(201, json={"id": "fixture"})

        with patch.object(accounts, "_yt_token", return_value="fixture"), patch.object(accounts.httpx, "put", side_effect=put):
            self.assertEqual(accounts.youtube_upload({}, path, "Fixture", "", [], "private", short=False,
                session="https://www.googleapis.com/upload/youtube/v3/videos?upload_id=fixture"),
                ("fixture", "https://www.youtube.com/watch?v=fixture"))
        self.assertEqual(seen, [("bytes */10", b""), ("bytes 4-9/10", b"456789")])

    def test_link_previews_without_download_and_fetches_only_authorized_ranges(self):
        sample = self.source("remote-fixture.mp4", 3, audio=True)
        url = "https://www.youtube.com/watch?v=abcdefghijk"
        with patch.object(brain, "require_ai", side_effect=AssertionError("Preview needs no AI key")), \
             patch.object(link_preview, "preview", return_value={"duration": 7200, "frames": []}), \
             patch.object(media, "download_section", side_effect=AssertionError("Preparing a timeline fetches no video")):
            result = self.client.post("/api/jobs", json={"purpose": "batch-source", "url": url})
            self.assertEqual(result.status_code, 200, result.text)
            jid = result.json()["id"]
            self.assertEqual(self.client.post("/api/jobs", json={"purpose": "batch-source", "url": url}).json()["id"], jid)
            job = jobs._jobs[jid]
            self.addCleanup(jobs._jobs.pop, jid, None)
            self.addCleanup(jobs._by_user[job["user"]].pop, jid, None)
            self.assertEqual(self.queue.get(), ("job", jid, None))
            with ctx.as_user(job["user"]):
                jobs._run_job(job)
            self.queue.done()
        self.assertEqual((job["status"], job["duration"], job["batch_video_id"]), ("done", 7200, "abcdefghijk"))
        ai_endpoint = f"/api/jobs/{jid}/find-highlights"
        ai_request = {"id": "b" * 32, "start": 15, "end": 300}
        self.assertEqual(self.client.post(ai_endpoint, json=ai_request).status_code, 400)
        with patch.object(brain, "require_ai"), patch.object(media, "download_section", side_effect=AssertionError):
            response = self.client.post(ai_endpoint, json={**ai_request, "authorized": True})
            self.assertEqual(response.status_code, 200, response.text)
        ai_job = jobs._jobs[response.json()["id"]]
        self.addCleanup(jobs._jobs.pop, ai_job["id"], None)
        self.addCleanup(jobs._by_user[ai_job["user"]].pop, ai_job["id"], None)
        self.assertEqual(ai_job["source"]["url"], url)
        self.assertEqual(self.queue.get(), ("job", ai_job["id"], None))
        self.queue.done()

        def fetch(link, directory, start, end, stop, progress):
            self.assertEqual(link, url)
            active = next(c for c in job["clips"] if c["start"] == start)
            self.assertEqual(active["prog"], {"step": "Waiting for the video site", "p": None})
            if start == 6000:
                raise RuntimeError("ffmpeg exited with code 3436169992")
            progress(.5)
            path = Path(directory) / "source.mp4"
            shutil.copyfile(sample, path)
            return path

        body = {"id": "d" * 32, "ranges": [{"start": 3600, "end": 3603}, {"start": 6000, "end": 6003}],
                "aspect": "16:9", "captions": True, "lang": "en"}
        endpoint = f"/api/jobs/{jid}/batch"
        self.assertEqual(self.client.post(endpoint, json=body).status_code, 400)
        with patch.object(batch_fetch, "fetch", side_effect=fetch) as download, \
             patch.object(transcribe, "model_ready", return_value=True), \
             patch.object(transcribe, "transcribe", return_value=[{"w": "Fixture", "s": .25, "e": .7}]):
            result = self.client.post(endpoint, json={**body, "authorized": True})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(self.queue.get(), ("batch-export", jid, body["id"]))
            with ctx.as_user(job["user"]):
                batch.run(job, body["id"])
            self.queue.done()
        self.assertEqual([call.args[2:4] for call in download.call_args_list], [(3600, 3603), (6000, 6003)])
        first, second = job["clips"]
        self.assertEqual(first["status"], "done", first.get("error"))
        subtitles = self.client.get(f"/api/jobs/{jid}/batch/{first['id']}/captions")
        self.assertIn("00:00:00,250 --> 00:00:00,700", subtitles.text)
        self.assertTrue(second["batch_source_refused"])
        self.assertEqual(second["error"], media.SECTION_REFUSED)
        public = self.client.get(f"/api/jobs/{jid}").json()
        self.assertNotIn("batch_piece", public["clips"][0])
        self.assertEqual(self.client.post(f"{endpoint}/{second['id']}/retry").status_code, 200)

    def test_link_worker_reports_progress_and_times_out_when_idle(self):
        progress = []
        stop = threading.Event()
        batch_fetch._wait([sys.executable, "-c", "import time; print('out_time_us=2000000', flush=True); time.sleep(.5)"],
                          4, stop, progress.append, stalled_after=10)
        self.assertEqual(progress, [.5])
        with self.assertRaises(batch_fetch.Stalled):
            batch_fetch._wait([sys.executable, "-c", "import time; time.sleep(30)"], 4, stop, progress.append,
                              stalled_after=.3)

    def test_download_activity_without_ffmpeg_timing_does_not_invent_a_percentage(self):
        folder = Path(ROOT.name) / "active-download"
        folder.mkdir()
        script = "import sys, time\nwith open(sys.argv[1], 'wb', buffering=0) as f:\n for _ in range(5):\n  f.write(b'chunk')\n  time.sleep(.3)"
        progress = []
        batch_fetch._wait([sys.executable, "-c", script, str(folder / "source.mp4.part")], 4,
                          threading.Event(), progress.append, stalled_after=.9, output_dir=folder)
        self.assertEqual(progress, [])


def tearDownModule():
    db.engine.dispose()


if __name__ == "__main__":
    unittest.main()
