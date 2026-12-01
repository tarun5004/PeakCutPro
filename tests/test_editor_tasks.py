"""Persistent tasks with actual owned storage; ASR/provider calls are mocked."""
import importlib
import json
import os
from contextlib import ExitStack
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

_data = tempfile.TemporaryDirectory(prefix="pc-task-import-")
os.environ["PEAKCUT_DATA"] = _data.name
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import config, ctx, editor


class Tasks(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("studio.editor_tasks"), "Task worker must exist")
        self.t = importlib.import_module("studio.editor_tasks")
        self.folder = tempfile.TemporaryDirectory(prefix="pc-tasks-")
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(config, "USERS_DIR", Path(self.folder.name) / "users").start()
        patch.object(editor.shutil, "disk_usage", return_value=SimpleNamespace(free=10**12)).start()
        patch.object(self.t, "start").start()
        patch.object(self.t, "_resource_reason", return_value="").start()
        self.context = ctx.as_user("owner_123")
        self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)
        self.t._pending.clear()
        self.t._active.clear()

    def video(self, audio=True):
        p = editor.create()
        source = Path(self.folder.name) / "source.mp4"
        source.write_bytes(b"source bytes")
        with patch.object(editor, "probe_media", return_value={"duration": 4, "width": 160,
                "height": 120, "has_audio": audio}):
            return editor.attach_upload(p["id"], source, "source.mp4", "video")

    def execute(self, task):
        self.t._run_one("owner_123", task["id"])
        return self.t.get(task["id"])

    def test_owned_queue_cancel_limits_and_persistent_interruption(self):
        p = self.video()
        tasks = [self.t.submit(p["id"], "export") for _ in range(4)]
        with self.assertRaises(editor.IntakeBusy):
            self.t.submit(p["id"], "export")
        self.assertTrue(self.t.busy("owner_123"))
        with ctx.as_user("other_123"):
            with self.assertRaises(FileNotFoundError):
                self.t.get(tasks[0]["id"])
        self.assertEqual(self.t.cancel(tasks[0]["id"])["status"], "cancelled")
        self.t._recover()
        self.assertEqual(self.t.get(tasks[1]["id"])["status"], "interrupted")
        self.assertFalse(self.t.busy())
        retry = self.t.retry(tasks[1]["id"])
        self.assertEqual(retry["status"], "queued")
        self.assertNotEqual(retry["id"], tasks[1]["id"])
        self.assertEqual(len(self.t.list_tasks(p["id"])), 5)

    def test_snapshot_export_retry_and_private_download(self):
        p = self.video()
        task = self.t.submit(p["id"], "export")
        editor.save(p["id"], {"revision": p["revision"], "name": "Changed after export"})
        def render(snapshot, assets, target, on_progress=None, cancel_event=None):
            self.assertEqual(snapshot["name"], "Untitled project")
            self.assertTrue(assets[next(iter(assets))].is_file())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"rendered")
            target.with_suffix(".srt").write_text("subtitle")
            return {"duration": 4, "width": 720, "height": 1280}
        with patch("studio.editor_render.render_project", render):
            result = self.execute(task)
        self.assertEqual(result["status"], "succeeded")
        self.assertNotIn(str(config.USERS_DIR), json.dumps(result))
        self.assertNotIn("filename", json.dumps(result))
        self.assertEqual(self.t.download(task["id"], "mp4").read_bytes(), b"rendered")
        second = self.t.submit(p["id"], "export")
        with patch("studio.editor_render.render_project", side_effect=RuntimeError("failed")):
            self.assertEqual(self.execute(second)["status"], "failed")
        self.assertEqual(self.t.download(task["id"], "mp4").read_bytes(), b"rendered")
        with ctx.as_user("other_123"), self.assertRaises(FileNotFoundError):
            self.t.download(task["id"], "mp4")

    def test_caption_conflict_does_not_overwrite_edits(self):
        p = self.video()
        task = self.t.submit(p["id"], "captions", {"lang": "en"})
        editor.save(p["id"], {"revision": p["revision"], "name": "My edit"})
        with patch.object(self.t, "_transcribe", return_value=[{"w": "hello", "s": 0, "e": 1}]):
            result = self.execute(task)
        self.assertEqual(result["status"], "failed")
        self.assertIn("changed", result["error"].lower())
        current = editor.get(p["id"])
        self.assertEqual(current["name"], "My edit")
        self.assertEqual(current["captions"]["words"], [])
        retry = self.t.retry(task["id"])
        with patch.object(self.t, "_transcribe", return_value=[{"w": "retry", "s": 0, "e": 1}]):
            self.assertEqual(self.execute(retry)["status"], "succeeded")
        self.assertEqual(editor.get(p["id"])["name"], "My edit")
        self.assertEqual(editor.get(p["id"])["captions"]["words"][0]["w"], "retry")

    def test_caption_success_silent_and_missing_language_failures(self):
        p = self.video()
        task = self.t.submit(p["id"], "captions", {"lang": "en"})
        with patch.object(self.t, "_transcribe", return_value=[{"w": "hello", "s": 0, "e": 1}]):
            self.assertEqual(self.execute(task)["status"], "succeeded")
        self.assertEqual(editor.get(p["id"])["captions"]["words"][0]["w"], "hello")
        with self.assertRaisesRegex(ValueError, "language"):
            self.t.submit(p["id"], "captions", {"lang": "xx"})
        silent = self.video(False)
        task = self.t.submit(silent["id"], "captions", {"lang": "en"})
        self.assertIn("audio", self.execute(task)["error"])

    def test_metadata_uses_selected_words_and_keeps_saved_post(self):
        p = self.video()
        aid = p["assets"][0]["id"]
        captions = p["captions"]
        captions["words"] = [{"id": str(i), "asset_id": aid, "w": word, "s": i*.1, "e": i*.1+.05}
            for i, word in enumerate(["one", "two", "three", "four"])]
        captions["words"].append({"id": "excluded", "asset_id": aid, "w": "excluded", "s": 3, "e": 3.5})
        p["segments"][0]["out"] = 1
        editor.save(p["id"], {"revision": p["revision"], "captions": captions,
            "segments": p["segments"],
            "post": {"title": "Mine", "description": "My description", "hashtags": []}})
        task = self.t.submit(p["id"], "metadata")
        def provider(text, **kwargs):
            self.assertEqual(text, "one two three four")
            return {"title": "Suggestion", "description": "Grounded", "hashtags": []}
        with patch("studio.brain.post_text", provider):
            result = self.execute(task)
        self.assertEqual(result["result"]["title"], "Suggestion")
        self.assertEqual(editor.get(p["id"])["post"]["title"], "Mine")

    def metadata_task(self):
        p = self.video()
        aid = p["assets"][0]["id"]
        p["captions"]["words"] = [{"id": str(i), "asset_id": aid, "w": word,
            "s": i*.1, "e": i*.1+.05} for i, word in enumerate(["one", "two", "three", "four"])]
        editor.save(p["id"], {"revision": p["revision"], "captions": p["captions"]})
        return self.t.submit(p["id"], "metadata")

    def test_metadata_unreadable_has_one_paid_attempt_and_explicit_retry(self):
        from studio import ai, brain
        task = self.metadata_task()
        calls, recorded = [], []
        def provider(model, *args, **kwargs):
            calls.append(model)
            if len(calls) == 1:
                raise ai.Unreadable("Unusable paid answer", sent=10, wrote=20)
            return {"title": "Suggestion", "description": "Grounded", "hashtags": []}, 3, 4
        with patch.object(config, "ai_ready", return_value=True), \
                patch.object(ai, "models", return_value=["first", "fallback"]), \
                patch.object(ai, "call", side_effect=provider), \
                patch.object(brain.usage, "record", side_effect=lambda *row: recorded.append(row)):
            result = self.execute(task)
            self.assertEqual(calls, ["first"])
            self.assertEqual(result["status"], "failed")
            self.assertIn("retry explicitly", result["error"])
            self.assertEqual(recorded, [(10, 20, "Clip: post text")])
            retry = self.t.retry(task["id"])
            self.assertNotEqual(retry["id"], task["id"])
            self.assertEqual(self.execute(retry)["status"], "succeeded")
            self.assertEqual(calls, ["first", "first"])
            self.assertEqual(recorded[-1], (3, 4, "Clip: post text"))
            self.assertEqual(self.t.get(task["id"])["status"], "failed")

    def test_metadata_cancelled_in_flight_keeps_usage_and_never_calls_again(self):
        from studio import ai, brain
        for unreadable in (True, False):
            with self.subTest(unreadable=unreadable):
                task = self.metadata_task()
                calls, recorded = [], []
                def provider(model, *args, **kwargs):
                    calls.append(model)
                    if len(calls) == 1:
                        self.t.cancel(task["id"])
                        if unreadable:
                            raise ai.Unreadable("Unusable paid answer", sent=10, wrote=20)
                    return {"title": "Suggestion", "description": "Grounded", "hashtags": []}, 10, 20
                with patch.object(config, "ai_ready", return_value=True), \
                        patch.object(ai, "models", return_value=["first", "fallback"]), \
                        patch.object(ai, "call", side_effect=provider), \
                        patch.object(brain.usage, "record", side_effect=lambda *row: recorded.append(row)):
                    result = self.execute(task)
                self.assertEqual(calls, ["first"])
                self.assertEqual(result["status"], "cancelled")
                self.assertIsNone(result["result"])
                self.assertEqual(recorded, [(10, 20, "Clip: post text")])

    def test_metadata_provider_failure_does_not_wait_retry_or_fallback(self):
        from studio import ai, brain
        for status in (429, 503, 401):
            with self.subTest(status=status):
                task = self.metadata_task()
                with patch.object(config, "ai_ready", return_value=True), \
                        patch.object(ai, "models", return_value=["first", "fallback"]), \
                        patch.object(ai, "call", side_effect=ai.AIError(f"HTTP {status}")) as provider, \
                        patch.object(brain.time, "sleep") as sleep, \
                        patch.object(brain, "_provider_trouble"):
                    result = self.execute(task)
                self.assertEqual(provider.call_count, 1)
                sleep.assert_not_called()
                self.assertEqual(result["status"], "failed")

    def test_metadata_cancel_during_http_negotiation_stops_real_helper_chain(self):
        import httpx
        from studio import ai
        for provider in ("gemini", "openai"):
            for status in (400, 422):
                with self.subTest(provider=provider, status=status):
                    task = self.metadata_task()
                    requests = []
                    def post(*args, **kwargs):
                        requests.append(kwargs["json"])
                        self.t.cancel(task["id"])
                        return httpx.Response(status, json={"error": "unsupported option"})
                    with patch.object(config, "ai_ready", return_value=True), \
                            patch.object(ai, "models", return_value=["first", "fallback"]), \
                            patch.object(ai, "provider", return_value=provider), \
                            patch.object(ai.httpx, "post", side_effect=post):
                        result = self.execute(task)
                    self.assertEqual(len(requests), 1)
                    self.assertEqual(result["status"], "cancelled")
                    self.assertIsNone(result["result"])

    def test_valid_unicode_metadata_remains_readable_after_persistence(self):
        p = self.video()
        aid = p["assets"][0]["id"]
        p["captions"]["words"] = [{"id": str(i), "asset_id": aid, "w": "word", "s": i*.1, "e": i*.1+.05}
            for i in range(4)]
        editor.save(p["id"], {"revision": p["revision"], "captions": p["captions"]})
        task = self.t.submit(p["id"], "metadata")
        post = {"title": "🔥"*100, "description": "🔥"*5000, "hashtags": ["🔥"*100]*30}
        with patch("studio.brain.post_text", return_value=post):
            try:
                result = self.execute(task)
            except FileNotFoundError:
                self.fail("A valid metadata result became unreadable after task persistence")
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["result"], post)

    def test_resource_wait_is_bounded_and_cancellable(self):
        p = self.video()
        task = self.t.submit(p["id"], "export")
        with patch.object(self.t, "_resource_reason", return_value="Low free disk"), patch.object(self.t, "RESOURCE_WAIT", .05):
            result = self.execute(task)
        self.assertEqual(result["status"], "failed")
        self.assertIn("Low free disk", result["error"])
        task = self.t.submit(p["id"], "export")
        with patch.object(self.t, "_resource_reason", return_value="Busy"):
            timer = threading.Timer(.05, lambda: self.t._active[("owner_123", task["id"])].set())
            timer.start()
            try:
                self.assertEqual(self.execute(task)["status"], "cancelled")
            finally:
                timer.cancel()

    def test_caption_storage_failure_cannot_apply_words_then_report_failed(self):
        p = self.video()
        task = self.t.submit(p["id"], "captions", {"lang": "en"})
        with patch.object(self.t, "_storage_reason", return_value="Your account storage is full"), \
                patch.object(self.t, "_transcribe", return_value=[{"w": "hello", "s": 0, "e": 1}]):
            result = self.execute(task)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(editor.get(p["id"])["captions"]["words"], [])

    def test_speech_model_missing_does_not_download_or_read_media(self):
        p = self.video()
        task = self.t.submit(p["id"], "captions", {"lang": "en"})
        with patch("studio.transcribe.model_ready", return_value=False):
            result = self.execute(task)
        self.assertEqual(result["status"], "failed")
        self.assertIn("Settings", result["error"])

    def test_quota_and_reserved_disk_are_checked_even_when_cpu_is_busy(self):
        p = self.video()
        private = editor.get(p["id"], private=True)
        # A native encode often saturates CPU. Ongoing storage checks must still run.
        with patch.object(config, "MAX_USER_GB", 1e-9), patch.object(self.t.load, "busy", return_value=True):
            self.assertIn("account storage", self.t._storage_reason(private, "export", 0))

    def test_global_queue_cap_and_cancel_release_slot(self):
        p = self.video()
        first = self.t.submit(p["id"], "export")
        with patch.object(self.t, "MAX_ACTIVE", 1):
            with ctx.as_user("other_123"):
                other = self.video()
                with self.assertRaises(editor.IntakeBusy):
                    self.t.submit(other["id"], "export")
            self.t.cancel(first["id"])
            with ctx.as_user("other_123"):
                self.assertEqual(self.t.submit(other["id"], "export")["status"], "queued")

    def test_safe_audio_extraction_with_mocked_recognizer(self):
        p = editor.create()
        source = Path(self.folder.name) / "audio-source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
            "color=c=blue:size=64x64:rate=15:duration=1", "-f", "lavfi", "-i", "sine=frequency=330:duration=1",
            "-c:v", "libx264", "-c:a", "aac", str(source)], check=True)
        # Use the actual probe rather than the fake metadata fixture used by other queue tests.
        p = editor.attach_upload(p["id"], source, "source.mp4", "video")
        task = self.t.submit(p["id"], "captions", {"lang": "en"})
        def recognize(audio, on_progress=None, lang=None):
            self.assertEqual(lang, "en")
            self.assertGreater(len(audio), 15000)
            self.assertGreater(abs(audio).max(), 100)
            # Real transcribe calls progress from an ASR pool thread on multi-core hosts.
            errors = []
            def callback():
                try:
                    on_progress(.5)
                except Exception as error:
                    errors.append(error)
            child = threading.Thread(target=callback)
            child.start()
            child.join()
            if errors:
                raise errors[0]
            return [{"w": "heard", "s": 0, "e": .8}]
        with patch("studio.transcribe.model_ready", return_value=True), patch("studio.transcribe.transcribe", recognize), \
                patch("studio.media.run", side_effect=RuntimeError("An uncontrolled extraction subprocess was invoked")):
            result = self.execute(task)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(editor.get(p["id"])["captions"]["words"][0]["w"], "heard")

    def test_cancel_during_caption_extraction_reaps_child_and_releases_worker(self):
        p = self.video()
        task = self.t.submit(p["id"], "captions", {"lang": "en"})
        event = self.t._active[("owner_123", task["id"])]
        original_popen = subprocess.Popen
        children = []
        def spawn(command, **kwargs):
            child = original_popen([sys.executable, "-c", "import time;time.sleep(20)"], **kwargs)
            children.append(child)
            timer = threading.Timer(.1, event.set)
            timer.start()
            self.addCleanup(timer.cancel)
            return child
        with patch("studio.transcribe.model_ready", return_value=True), \
                patch("studio.editor_render.subprocess.Popen", side_effect=spawn):
            result = self.execute(task)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll(), "Cancelled extraction child is still alive")
        self.assertFalse(self.t.busy())

    def test_real_worker_serializes_jobs_propagates_owner_and_starts_without_models(self):
        script = r'''
import os, sys, tempfile, threading, time
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from studio import config, ctx, editor, editor_tasks as t, editor_render as r
assert "studio.transcribe" not in sys.modules
ctx.set_uid("worker_123")
p = editor.create()
source = Path(os.environ["PEAKCUT_DATA"]) / "fake.mp4"
source.write_bytes(b"owned")
with patch.object(editor, "probe_media", return_value={"duration":1,"width":64,"height":64,"has_audio":False}), patch.object(editor.shutil,"disk_usage",return_value=SimpleNamespace(free=10**12)):
    p = editor.attach_upload(p["id"],source,"fake.mp4","video")
entered, release = threading.Event(), threading.Event()
seen = []
def render(project, assets, destination, on_progress=None, cancel_event=None):
    assert ctx.uid() == "worker_123"
    seen.append(project["id"])
    if len(seen) == 1:
        entered.set()
        assert release.wait(5)
        r._check(cancel_event)
    destination.write_bytes(b"mp4")
    destination.with_suffix(".srt").write_text("")
    return {"duration":1,"width":720,"height":1280}
with patch.object(t,"_resource_reason",return_value=""), patch.object(t,"_storage_reason",return_value=""), patch.object(r,"render_project",render):
    t.start()
    assert "studio.transcribe" not in sys.modules
    a, b = t.submit(p["id"],"export"), t.submit(p["id"],"export")
    assert entered.wait(5)
    assert t.get(b["id"])["status"] == "queued"
    assert t.cancel(a["id"])["status"] == "running"
    assert t.busy("worker_123")
    release.set()
    deadline = time.monotonic()+5
    while t.busy() and time.monotonic() < deadline:
        time.sleep(.02)
    assert t.get(a["id"])["status"] == "cancelled",t.get(a["id"])
    assert t.get(b["id"])["status"] == "succeeded",t.get(b["id"])
    assert len(seen) == 2
print("worker verified")
'''
        env = dict(os.environ, PEAKCUT_DATA=self.folder.name, DATABASE_URL="")
        completed = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("worker verified", completed.stdout)

    def test_chunked_asr_source_offsets_progress_cancel_and_combined_word_bound(self):
        import numpy as np
        p = self.video()
        private = editor.get(p["id"], private=True)
        assets = {a["id"]: editor.asset_path(p["id"], a["id"]) for a in private["assets"]}
        def run(recognize, event, progress):
            with ExitStack() as stack:
                for name, replacement in [("studio.transcribe.model_ready", lambda lang: True),
                        ("studio.transcribe._chunks", lambda audio: iter([(0, 320000), (320000, 640000), (640000, 800000)])),
                        ("studio.editor_render._run", lambda *args, **kwargs: None),
                        ("studio.media.extract_audio", lambda *args: None),
                        ("studio.media.load_audio", lambda *args: np.zeros(800000, dtype=np.int16)),
                        ("studio.transcribe.transcribe", recognize)]:
                    stack.enter_context(patch(name, replacement))
                return self.t._transcribe(private, assets, "en", event, progress)
        sizes, progress = [], []
        def recognize(audio, on_progress=None, lang=None):
            sizes.append(len(audio))
            on_progress(.5)
            on_progress(1)
            return [{"w": "piece", "s": .5, "e": 1}]
        words = run(recognize, threading.Event(), progress.append)
        self.assertEqual(sizes, [320000, 320000, 160000])
        self.assertEqual([word["s"] for word in words], [.5, 20.5, 40.5])
        self.assertEqual(progress, [.2, .4, .6, .8, .9, 1])
        event = threading.Event()
        calls = []
        def cancel_after_piece(audio, on_progress=None, lang=None):
            calls.append(len(audio))
            event.set()
            return [{"w": "piece", "s": .5, "e": 1}]
        with self.assertRaises(self.t.render.Cancelled):
            run(cancel_after_piece, event, lambda value: None)
        self.assertEqual(calls, [320000])
        calls.clear()
        def excessive_words(audio, on_progress=None, lang=None):
            calls.append(len(audio))
            return [{"w": "piece", "s": .5, "e": 1}]*10001
        with self.assertRaisesRegex(ValueError, "20,000"):
            run(excessive_words, threading.Event(), lambda value: None)
        self.assertEqual(calls, [320000, 320000])


if __name__ == "__main__":
    unittest.main()
