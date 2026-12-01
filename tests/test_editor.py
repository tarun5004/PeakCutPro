"""Studio storage/API contracts, isolated from real user data and external services."""
import copy
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

_data = tempfile.TemporaryDirectory(prefix="pc-editor-")
os.environ["PEAKCUT_DATA"] = _data.name
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import config, ctx  # noqa: E402


class StudioCase(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("studio.editor"), "Studio project module must exist")
        self.editor = importlib.import_module("studio.editor")
        self.folder = tempfile.TemporaryDirectory(prefix="pc-project-")
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(config, "USERS_DIR", Path(self.folder.name) / "users").start()
        self.context = ctx.as_user("owner_123")
        self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)

    def video(self, audio=False):
        p = self.editor.create({"name": " Draft "})
        source = Path(self.folder.name) / "original.mp4"
        source.write_bytes(b"original source")
        with patch.object(self.editor, "probe_media", return_value={"duration": 12.0, "width": 640,
                                                                  "height": 360, "has_audio": audio}):
            return self.editor.attach_upload(p["id"], source, "original.mp4", "video"), source


class Projects(StudioCase):
    def test_empty_project_persists_and_owner_is_private(self):
        p = self.editor.create({"name": " Draft "})
        self.assertEqual((p["name"], p["revision"], p["assets"], p["segments"]), ("Draft", 0, [], []))
        self.assertEqual(p["post"], {"title": "", "description": "", "hashtags": []})
        self.assertNotIn("user", p)
        self.assertEqual(self.editor.get(p["id"]), p)
        self.assertEqual(self.editor.get(p["id"], private=True)["user"], "owner_123")
        self.assertEqual(self.editor.list_projects()[0]["id"], p["id"])
        with ctx.as_user("other_123"):
            self.assertEqual(self.editor.list_projects(), [])
            for action in (lambda: self.editor.get(p["id"]), lambda: self.editor.project_dir(p["id"]),
                           lambda: self.editor.save(p["id"], {"revision": 0, "name": "stolen"})):
                with self.assertRaises(FileNotFoundError):
                    action()

    def test_silent_import_is_copied_and_file_path_never_public(self):
        p, source = self.video()
        aid = p["assets"][0]["id"]
        source.unlink()
        self.assertEqual(self.editor.asset_path(p["id"], aid).read_bytes(), b"original source")
        self.assertFalse(p["assets"][0]["has_audio"])
        self.assertEqual((p["segments"][0]["in"], p["segments"][0]["out"]), (0, 12))
        self.assertNotIn("filename", p["assets"][0])
        self.assertNotIn(self.folder.name, json.dumps(p))
        with ctx.as_user("other_123"):
            with self.assertRaises(FileNotFoundError):
                self.editor.asset_path(p["id"], aid)

    def test_save_detects_stale_revision_and_preserves_editable_post(self):
        p, _ = self.video()
        saved = self.editor.save(p["id"], {"revision": 1, "post": {"title": "A real title",
                                  "description": "My own words", "hashtags": ["#demo"]}})
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(saved["post"]["description"], "My own words")
        with self.assertRaises(self.editor.Conflict):
            self.editor.save(p["id"], {"revision": 1, "name": "stale"})
        self.assertEqual(self.editor.get(p["id"]), saved)

    def test_concurrent_saves_have_exactly_one_winner(self):
        p = self.editor.create()
        results = []
        def save(name):
            with ctx.as_user("owner_123"):
                try:
                    results.append(self.editor.save(p["id"], {"revision": 0, "name": name})["name"])
                except self.editor.Conflict:
                    results.append("conflict")
        threads = [threading.Thread(target=save, args=(n,)) for n in ("one", "two")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count("conflict"), 1)
        self.assertEqual(self.editor.get(p["id"])["revision"], 1)

    def test_failed_atomic_save_keeps_previous_document(self):
        p = self.editor.create()
        with patch.object(self.editor.os, "replace", side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                self.editor.save(p["id"], {"revision": 0, "name": "not written"})
        self.assertEqual(self.editor.get(p["id"]), p)
        self.assertEqual(list(self.editor.project_dir(p["id"]).glob("*.tmp")), [])

    def test_invalid_edits_do_not_mutate_saved_state(self):
        p, _ = self.video()
        segment = p["segments"][0]
        cases = [
            {"assets": []}, {"user": "other_123"}, {"revision": True},
            {"segments": [{**segment, "out": 13}]},
            {"segments": [{**segment, "in": float("nan")}]},
            {"segments": [{**segment, "crop": {"x": .8, "y": 0, "w": .5, "h": 1}}]},
            {"segments": [{**segment, "asset_id": "foreign"}]},
            {"segments": [segment] * 101}, {"name": "x" * 121},
            {"canvas": {**p["canvas"], "resolution": 2160}},
            {"overlays": [{"id": "a", "text": "hi", "start": 0, "end": 99,
                            "x": .5, "y": .5, "size": 40, "color": "#ffffff"}]},
            {"captions": {**p["captions"], "words": [{"id": "word", "asset_id": segment["asset_id"],
                                                       "w": "hi", "s": 11, "e": 13}]}},
            {"music": {"asset_id": segment["asset_id"], "volume": .5}},
        ]
        for edit in cases:
            with self.subTest(edit=edit):
                with self.assertRaises(ValueError):
                    self.editor.save(p["id"], {"revision": p["revision"], **edit})
                self.assertEqual(self.editor.get(p["id"]), p)

    def test_caption_times_stay_source_relative_for_trimmed_segments(self):
        p, _ = self.video()
        segment = {**p["segments"][0], "in": 7, "out": 10}
        captions = copy.deepcopy(p["captions"])
        captions["words"] = [{"id": "w1", "asset_id": segment["asset_id"], "w": "late", "s": 8, "e": 9}]
        saved = self.editor.save(p["id"], {"revision": 1, "segments": [segment], "captions": captions})
        self.assertEqual(saved["captions"]["words"][0]["s"], 8)

    def test_word_highlighting_defaults_and_changes_are_persisted(self):
        p = self.editor.create()
        self.assertFalse(p["captions"]["style"]["highlight"])
        p["captions"]["style"].update(highlight=True, highlight_color="#ffaa11")
        saved = self.editor.save(p["id"], {"revision": 0, "captions": p["captions"]})
        self.assertEqual(saved["captions"]["style"]["highlight_color"], "#ffaa11")

    def test_nested_invalid_types_raise_validation_errors(self):
        p = self.editor.create()
        for field, value in (("font", []), ("highlight", 1), ("highlight_color", "red")):
            captions = copy.deepcopy(p["captions"])
            captions["style"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.editor.save(p["id"], {"revision": 0, "captions": captions})

    def test_rejects_invalid_ids_and_tampered_private_asset_path(self):
        p, _ = self.video()
        for pid in ("../escape", "..", "a/b", "C:\\private"):
            with self.assertRaises(FileNotFoundError):
                self.editor.get(pid)
        private = self.editor.get(p["id"], private=True)
        private["assets"][0]["filename"] = "../../outside.mp4"
        (self.editor.project_dir(p["id"]) / "project.json").write_text(json.dumps(private), encoding="utf-8")
        with self.assertRaises(FileNotFoundError):
            self.editor.asset_path(p["id"], private["assets"][0]["id"])

    def test_rejects_duplicate_video_and_oversized_source(self):
        p, source = self.video()
        with self.assertRaises(ValueError):
            self.editor.attach_upload(p["id"], source, "new.mp4", "video")
        empty = self.editor.create()
        with patch.object(self.editor, "MAX_VIDEO_BYTES", 2):
            with self.assertRaises(ValueError):
                self.editor.attach_upload(empty["id"], source, "new.mp4", "video")
        self.assertEqual(self.editor.get(empty["id"])["assets"], [])

    def test_upload_cannot_publish_html_on_the_authenticated_origin(self):
        p = self.editor.create()
        source = Path(self.folder.name) / "polyglot.html"
        source.write_bytes(b"<script>alert('unsafe')</script>")
        with patch.object(self.editor, "probe_media", return_value={"duration": 3, "width": 640,
                                                                    "height": 360, "has_audio": False}):
            with self.assertRaises(ValueError):
                self.editor.attach_upload(p["id"], source, "polyglot.html", "video")
        self.assertEqual(self.editor.get(p["id"]), p)

    def test_job_import_checks_owner_and_survives_original_removal(self):
        from studio import jobs
        source = Path(self.folder.name) / "source.mp4"
        source.write_bytes(b"downloaded")
        job = {"id": "job123", "user": "owner_123", "dir": self.folder.name,
               "source_path": str(source), "source": {}, "clips": []}
        with patch.object(jobs, "_jobs", {"job123": job}), patch.object(self.editor, "probe_media",
             return_value={"duration": 3, "width": 640, "height": 360, "has_audio": True}):
            with ctx.as_user("other_123"):
                with self.assertRaises(FileNotFoundError):
                    self.editor.create({"job_id": "job123"})
            p = self.editor.create({"job_id": "job123"})
        source.unlink()
        self.assertEqual(self.editor.asset_path(p["id"], p["assets"][0]["id"]).read_bytes(), b"downloaded")

    def test_job_import_uses_existing_source_if_old_source_path_is_gone(self):
        from studio import jobs
        source = Path(self.folder.name) / "source.mp4"
        source.write_bytes(b"downloaded")
        job = {"id": "job123", "user": "owner_123", "dir": self.folder.name,
               "source_path": str(source.with_name("gone.mp4")), "source": {"path": str(source)}, "clips": []}
        with patch.object(jobs, "_jobs", {"job123": job}), patch.object(self.editor, "probe_media",
             return_value={"duration": 3, "width": 640, "height": 360, "has_audio": True}):
            p = self.editor.create({"job_id": "job123"})
        self.assertEqual(self.editor.asset_path(p["id"], p["assets"][0]["id"]).read_bytes(), b"downloaded")

    def test_generated_clip_is_copied_as_its_own_source(self):
        from studio import jobs
        folder = Path(self.folder.name) / "clips"
        folder.mkdir()
        source = folder / "clip01.mp4"
        source.write_bytes(b"rendered clip")
        job = {"id": "job123", "user": "owner_123", "dir": self.folder.name, "source": {},
               "clips": [{"id": "clip01", "status": "done", "file": "clip01.mp4"}]}
        with patch.object(jobs, "_jobs", {"job123": job}), patch.object(self.editor, "probe_media",
             return_value={"duration": 4, "width": 640, "height": 360, "has_audio": True}):
            p = self.editor.create({"job_id": "job123", "clip_id": "clip01"})
        self.assertEqual((p["segments"][0]["in"], p["segments"][0]["out"]), (0, 4))
        source.unlink()
        self.assertEqual(self.editor.asset_path(p["id"], p["assets"][0]["id"]).read_bytes(), b"rendered clip")

    def test_probe_allows_real_silent_video(self):
        import shutil
        import subprocess
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg is not installed")
        source = Path(self.folder.name) / "silent.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:d=0.2",
                        "-c:v", "libx264", "-y", str(source)], check=True, capture_output=True)
        info = self.editor.probe_media(source, "video")
        self.assertEqual((info["width"], info["height"], info["has_audio"]), (64, 64, False))
        self.assertGreater(info["duration"], 0)


class API(StudioCase):
    def setUp(self):
        super().setUp()
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        api = importlib.import_module("studio.editor_api")
        app = FastAPI()
        @app.middleware("http")
        async def owner(request, call_next):
            with ctx.as_user(request.headers.get("x-test-owner", "owner_123")):
                return await call_next(request)
        app.include_router(api.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_raw_upload_range_ownership_and_stale_save(self):
        p = self.client.post("/api/studio/projects", json={"name": "API"}).json()
        url = f"/api/studio/projects/{p['id']}"
        with patch.object(self.editor, "probe_media", return_value={"duration": 4, "width": 64,
                                                                   "height": 64, "has_audio": False}):
            response = self.client.post(url + "/assets?kind=video&filename=clip.mp4", content=b"0123456789")
        self.assertEqual(response.status_code, 200, response.text)
        p = response.json()
        asset_url = p["assets"][0]["url"]
        response = self.client.get(asset_url, headers={"range": "bytes=2-5"})
        self.assertEqual((response.status_code, response.content), (206, b"2345"))
        self.assertEqual(self.client.get(asset_url, headers={"x-test-owner": "other_123"}).status_code, 404)
        self.assertEqual(self.client.put(url, json={"revision": 0, "name": "stale"}).status_code, 409)

    def test_stream_upload_limit_cleans_partial_and_preserves_project(self):
        p = self.editor.create()
        with patch.object(self.editor, "MAX_VIDEO_BYTES", 4):
            response = self.client.post(f"/api/studio/projects/{p['id']}/assets?kind=video&filename=a.mp4",
                                        content=b"12345")
        self.assertEqual(response.status_code, 413, response.text)
        self.assertEqual(self.editor.get(p["id"]), p)
        self.assertEqual(list(self.editor.project_dir(p["id"]).rglob("*.part")), [])

    def test_chunked_upload_cannot_bypass_limit(self):
        p = self.editor.create()
        with patch.object(self.editor, "MAX_VIDEO_BYTES", 4):
            response = self.client.post(f"/api/studio/projects/{p['id']}/assets?kind=video&filename=a.mp4",
                                        content=iter((b"123", b"45")))
        self.assertEqual(response.status_code, 413, response.text)
        self.assertEqual(list(self.editor.project_dir(p["id"]).glob("*.part")), [])
        self.assertEqual(self.editor.get(p["id"]), p)

    def test_unreadable_media_cleans_uploaded_copy_and_partial(self):
        p = self.editor.create()
        with patch.object(self.editor, "probe_media", side_effect=ValueError("Unreadable media")):
            response = self.client.post(f"/api/studio/projects/{p['id']}/assets?kind=video&filename=a.mp4", content=b"bad")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.editor.project_dir(p["id"]).rglob("*.part")), [])
        self.assertEqual(list((self.editor.project_dir(p["id"]) / "assets").glob("*")), [])
        self.assertEqual(self.editor.get(p["id"]), p)

    def test_api_rejects_nonobject_and_oversized_json_without_path_leak(self):
        self.assertEqual(self.client.post("/api/studio/projects", json=[]).status_code, 400)
        with patch.object(self.editor, "MAX_PROJECT_BYTES", 32):
            response = self.client.post("/api/studio/projects", content=json.dumps({"name": "x" * 40}),
                                        headers={"content-type": "application/json"})
        self.assertEqual(response.status_code, 413)
        self.assertNotIn(self.folder.name, response.text)


if __name__ == "__main__":
    unittest.main()
