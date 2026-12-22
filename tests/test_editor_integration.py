"""Studio routes use the real application auth/body gates, with temporary data."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, ".")
DATA = tempfile.TemporaryDirectory(prefix="pc-studio-integration-")
os.environ.update(PEAKCUT_DATA=DATA.name, DATABASE_URL="", PEAKCUT_ACCOUNTS="0",
                  PEAKCUT_PUBLIC_URL="http://127.0.0.1:8765", PEAKCUT_FETCH_MODEL="0", PEAKCUT_UPDATE_CHECK="0",
                  PEAKCUT_AI_KEY="", PEAKCUT_AI_KEY_FILE="", PEAKCUT_AI_MODELS="",
                  PEAKCUT_STORAGE_FILE=str(Path(DATA.name) / "storage.json"))
from fastapi.testclient import TestClient
from studio import db, server


class TestStudioIntegration(unittest.TestCase):
    def test_readiness_reports_disk_admission_independently_of_health(self):
        with patch.object(server.shutil, "disk_usage", return_value=type("Disk", (), {"free": 1})()):
            blocked = self.client.get("/readyz")
        self.assertEqual(blocked.status_code, 503, blocked.text)
        self.assertFalse(blocked.json()["storage"])
        self.assertEqual(self.client.get("/healthz").status_code, 200)

    def test_clip_generation_requires_rights_and_routes_owned_url_options(self):
        payload = {"url": "https://www.youtube.com/watch?v=example1234",
                   "options": {"content_profile": "lecture"}}
        with patch.object(server, "create_from_link", return_value={"id": "queued123"}) as queue:
            refused = self.client.post("/api/studio/clip-jobs", json=payload)
            self.assertEqual(refused.status_code, 400)
            unexpected = self.client.post("/api/studio/clip-jobs", json={
                **payload, "authorized": True, "options": {"campaign": "campaign-id"},
            })
            self.assertEqual(unexpected.status_code, 400)
            queue.assert_not_called()
            accepted = self.client.post("/api/studio/clip-jobs", json={**payload, "authorized": True})
        self.assertEqual(accepted.status_code, 200, accepted.text)
        queue.assert_called_once_with(payload)

    def test_clip_generation_unknown_project_is_not_queued(self):
        with patch.object(server.jobs, "enqueue") as queue:
            response = self.client.post("/api/studio/clip-jobs", json={
                "project_id": "0" * 32, "asset_id": "1" * 32, "authorized": True,
            })
        self.assertEqual(response.status_code, 404, response.text)
        queue.assert_not_called()

    @classmethod
    def setUpClass(cls):
        db.init()
        cls.client = TestClient(server.app, base_url="http://127.0.0.1:8765",
                                headers={"Origin": "http://127.0.0.1:8765"}, client=("127.0.0.1", 50000))

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        db.engine.dispose()
        DATA.cleanup()

    def project(self):
        response = self.client.post("/api/studio/projects", json={"name": "Integrated project"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_studio_project_api(self):
        with patch.object(server.brain, "require_ai", side_effect=AssertionError("Manual Studio must not need AI")):
            project = self.project()
            response = self.client.put(f"/api/studio/projects/{project['id']}",
                                       json={"revision": project["revision"], "name": "Saved edit"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "Saved edit")
        self.assertEqual(self.client.get(f"/api/studio/projects/{project['id']}").json()["revision"], 1)

    def test_gate_allows_bounded_studio_json_but_not_unbounded(self):
        # The Studio validator (400), not the old 256KiB global gate (413), handles this bounded JSON.
        response = self.client.post("/api/studio/projects", json={"name": "x" * 300_000})
        self.assertEqual(response.status_code, 400)
        response = self.client.post("/api/studio/projects", content=b"x" * (2 * 1024 * 1024 + 1),
                                    headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 413)

    def test_cross_site_studio_write_is_blocked(self):
        response = self.client.post("/api/studio/projects", json={"name": "No"},
                                    headers={"Origin": "https://other.invalid"})
        self.assertEqual(response.status_code, 403)

    def test_authenticated_cookie_owners_cannot_access_each_others_project(self):
        from studio import auth, config, editor
        first, _ = auth._create("studio-first@example.test", "First", google_sub="studio-first")
        second, _ = auth._create("studio-second@example.test", "Second", google_sub="studio-second")
        first_headers = {"Cookie": f"{auth.COOKIE}={auth.start_session(first.id)}"}
        second_headers = {"Cookie": f"{auth.COOKIE}={auth.start_session(second.id)}"}
        with patch.object(config, "ACCOUNTS", True):
            made = self.client.post("/api/studio/projects", json={"name": "Private"}, headers=first_headers)
            self.assertEqual(made.status_code, 200, made.text)
            project = made.json()
            url = f"/api/studio/projects/{project['id']}"
            with patch.object(editor, "probe_media", return_value={"duration": 1, "width": 64,
                                                                  "height": 64, "has_audio": False}):
                uploaded = self.client.post(url + "/assets?filename=private.mp4&kind=video",
                                            content=b"private fixture", headers=first_headers)
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            asset_url = uploaded.json()["assets"][0]["url"]
            self.assertEqual(self.client.get(asset_url, headers=first_headers).status_code, 200)
            for endpoint in (url, asset_url, url + "/tasks"):
                self.assertEqual(self.client.get(endpoint, headers=second_headers).status_code, 404)
            self.assertEqual(self.client.put(url, json={"revision": 1, "name": "Stolen"},
                                             headers=second_headers).status_code, 404)
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(self.client.get("/api/studio/projects", headers=second_headers).json(),
                             {"projects": []})

    def test_raw_studio_upload_passes_gate_without_ai(self):
        project = self.project()
        video = Path(DATA.name) / "silent.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:d=1:r=5",
                        "-an", "-c:v", "libx264", str(video)], check=True, timeout=30)
        payload = video.read_bytes() + b"\x00" * 300_000
        with patch.object(server.brain, "require_ai", side_effect=AssertionError("No AI on manual upload")):
            response = self.client.post(f"/api/studio/projects/{project['id']}/assets",
                                        params={"filename": "silent.mp4", "kind": "video"}, content=payload,
                                        headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(response.status_code, 200, response.text)
        asset = response.json()["assets"][0]
        self.assertFalse(asset["has_audio"])
        fetched = self.client.get(asset["url"], headers={"Range": "bytes=0-31"})
        self.assertEqual(fetched.status_code, 206)
        self.assertEqual(fetched.content, payload[:32])

    def test_studio_activity_blocks_app_restart(self):
        with patch.object(server, "_studio_busy", return_value=True), patch.object(server.threading, "Timer") as timer:
            self.assertFalse(server._nothing_running())
            response = self.client.post("/api/app/quit")
            self.assertEqual(response.status_code, 409)
            timer.assert_not_called()

    def test_studio_activity_blocks_storage_change(self):
        with patch.object(server, "_studio_busy", return_value=True):
            response = self.client.put("/api/storage", json={"path": str(Path(DATA.name) / "new-home")})
        self.assertEqual(response.status_code, 409)
        self.assertFalse((Path(DATA.name) / "storage.json").exists())

    def test_studio_activity_blocks_account_deletion(self):
        from studio import account, auth
        user, _ = auth._create("editor-delete@example.test", "Studio owner", password_hash="fixture")
        with patch("studio.editor_tasks.busy", return_value=True):
            with self.assertRaises(account.Busy):
                account.delete_account(user.id)
        self.assertIsNotNone(auth.get_user(user.id))

    def test_studio_page_and_assets(self):
        page = self.client.get("/app/studio")
        self.assertEqual(page.status_code, 200)
        self.assertIn("PeakCutPro Studio", page.text)
        self.assertIn("text/css", self.client.get("/assets/studio.css").headers.get("content-type", ""))
        self.assertEqual(self.client.get("/assets/studio.js").status_code, 200)
        self.assertEqual(self.client.get("/assets/config.py").status_code, 404)


if __name__ == "__main__":
    unittest.main()
