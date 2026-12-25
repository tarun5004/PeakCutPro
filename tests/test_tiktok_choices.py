"""Native TikTok options through the post queue. All provider traffic is mocked."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

os.environ.update(PEAKCUT_DATA=tempfile.mkdtemp(prefix="pc-tiktok-choices-"), DATABASE_URL="", PEAKCUT_ACCOUNTS="1",
                  PEAKCUT_VERIFY_EMAIL="0", PEAKCUT_PUBLIC_URL="http://localhost", PEAKCUT_TIKTOK_DRAFTS="",
                  PEAKCUT_TIKTOK_CLIENT_KEY="fixture-client", PEAKCUT_TIKTOK_CLIENT_SECRET="fixture-secret")
sys.path.insert(0, ".")

import httpx
from fastapi.testclient import TestClient
from studio import accounts, auth, ctx, db, jobs, media, posting, server

db.init()
origin = {"Origin": "http://localhost"}


def client(name):
    user, _ = auth._create(f"{name}@example.com", name, password_hash="fixture")
    browser = TestClient(server.app, base_url="http://localhost", follow_redirects=False)
    browser.cookies.set(auth.COOKIE, auth.start_session(user.id))
    return user, browser


owner, browser = client("owner")
_, other = client("other")
with ctx.as_user(owner.id):
    legacy = {"id": "tt_old", "platform": "tiktok", "name": "@Old", "added": time.time(),
              "access_token": "fixture-access", "expires": time.time() + 3600}
    accounts._put(legacy)
    accounts._put({**legacy, "id": "tt_both", "name": "@Creator", "scopes": "user.info.basic,video.publish,video.upload"})
    job = jobs.create({"type": "file", "name": "TikTok fixture"}, {}, enqueue=False)
    folder = Path(job["dir"]) / "clips"
    folder.mkdir(exist_ok=True)
    for n in range(1, 5):
        name = f"clip{n:02}.mp4"
        (folder / name).write_bytes(b"fixture video bytes")
        job["clips"].append({"id": f"clip{n}", "file": name, "status": "done", "title": f"Clip {n}"})
    jobs.save(job)

old_start = browser.get("/oauth/tiktok/start")
old_scope = parse_qs(urlparse(old_start.headers["location"]).query)["scope"][0]
assert old_scope == "user.info.basic,video.publish"
with patch.dict(os.environ, {"PEAKCUT_TIKTOK_DRAFTS": "1"}):
    draft_start = browser.get("/oauth/tiktok/start")
    scope = parse_qs(urlparse(draft_start.headers["location"]).query)["scope"][0]
    assert set(scope.split(",")) == {"user.info.basic", "video.publish", "video.upload"}

calls = []
remote_states = {}
upload_errors = {"draft": True}
unaudited = {"on": False}


def response(data, status=200, code="ok"):
    return httpx.Response(status, json={"data": data, "error": {"code": code}})


def post(url, json=None, **_):
    path = urlparse(url).path
    calls.append((path, json))
    if path.endswith("/creator_info/query/"):
        return response({"creator_nickname": "TikTok Creator", "creator_username": "creator",
                         "privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"], "duet_disabled": True,
                         "max_video_post_duration_sec": 90})
    if path.endswith("/inbox/video/init/"):
        assert set(json) == {"source_info"} and json["source_info"]["source"] == "FILE_UPLOAD"
        return response({"publish_id": "draft-id", "upload_url": "https://upload.example/draft?secret=fixture"})
    if path.endswith("/video/init/"):
        if unaudited["on"]:
            return response({}, 403, "unaudited_client_can_only_post_to_private_accounts")
        return response({"publish_id": "direct-id", "upload_url": "https://upload.example/direct?secret=fixture"})
    if path.endswith("/status/fetch/"):
        return response(remote_states.get(json["publish_id"], {"status": "PROCESSING_UPLOAD"}))
    raise AssertionError(f"Unexpected mock endpoint {path}")


def put(url, content, headers, **_):
    mode = urlparse(url).path[1:]
    calls.append(("PUT", mode))
    persisted = posting._FILE.read_text(encoding="utf-8")
    assert f"{mode}-id" in persisted and "upload.example" not in persisted
    assert headers["Content-Range"] == f"bytes 0-{len(content) - 1}/{len(content)}"
    if upload_errors.pop(mode, False):
        raise httpx.ReadTimeout("fixture connection interruption")
    return httpx.Response(201)


def queue(clip, aid, choices, *, now=True, at=None):
    return browser.post("/api/posts", json={"job": job["id"], "clip": clip, "accounts": [aid],
                                            "now": now, "at": at, "tiktok": choices}, headers=origin)


with patch.object(accounts.httpx, "post", post), patch.object(accounts.httpx, "put", put), \
     patch.object(media, "probe", return_value={"duration": 60}):
    info = browser.get("/api/accounts/tt_both/tiktok").json()
    assert info["nickname"] == "TikTok Creator" and info["duet_off"] is True
    assert info["supports_direct"] and info["supports_drafts"]
    assert other.get("/api/accounts/tt_both/tiktok").status_code in (400, 404)
    old = next(a for a in browser.get("/api/accounts").json() if a["id"] == "tt_old")
    assert old["supports_direct"] and not old["supports_drafts"]

    assert queue("clip1", "tt_old", {"mode": "draft"}).status_code == 400
    assert queue("clip1", "tt_both", {"mode": "draft"}).json()["queued"] == 1
    draft = posting._posts[-1]
    with ctx.as_user(owner.id):
        posting._post(draft)
        assert draft["status"] == "posting" and draft["remote_id"] == "draft-id"
        posting.check_processing()
        assert draft["status"] == "posting"
        draft["uploaded_at"] -= posting.TT_PROCESSING_MAX + 1
        posting.check_processing()
        assert draft["status"] == "failed" and draft["remote_id"] == "draft-id"
        posting.retry(draft["id"])
        posting._post(draft)
        assert calls.count(("PUT", "draft")) == 1
        remote_states["draft-id"] = {"status": "SEND_TO_USER_INBOX"}
        posting.check_processing()
        assert draft["status"] == "draft" and draft["draft"] and not draft["url"]
        assert posting.posted() == 0 and posting.waiting() == 0
        assert job["clips"][0]["posts"][draft["id"]]["status"] == "draft"
        assert posting.overview()["posts"][0]["status"] == "draft"
    assert queue("clip1", "tt_both", {"mode": "draft"}).status_code == 400

    selected = {"mode": "direct", "privacy": "PUBLIC_TO_EVERYONE", "title": "A chosen caption", "comment": True,
                "duet": True, "stitch": False, "disclose": True, "own_brand": True}
    assert queue("clip2", "tt_old", selected).status_code == 400
    selected["consent"] = True
    selected_time = time.time() + 7200
    assert queue("clip2", "tt_old", selected, now=False, at=selected_time).json()["queued"] == 1
    direct = posting._posts[-1]
    assert direct["due_at"] == selected_time and direct["tt"]["title"] == "A chosen caption"
    with ctx.as_user(owner.id):
        posting._post(direct)
        post_info = next(body["post_info"] for endpoint, body in calls if endpoint.endswith("/video/init/") and "post_info" in body)
        assert post_info["privacy_level"] == "PUBLIC_TO_EVERYONE" and post_info["title"] == "A chosen caption"
        assert post_info["disable_duet"] and post_info["disable_stitch"] and not post_info["disable_comment"]
        assert post_info["brand_organic_toggle"] and not post_info["brand_content_toggle"]
        remote_states["direct-id"] = {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [12345]}
        posting.check_processing()
        assert direct["status"] == "posted" and posting.posted() == 1
        assert direct["url"] == "https://www.tiktok.com/@creator/video/12345"

    unaudited["on"] = True
    assert queue("clip3", "tt_old", selected).status_code == 200
    with ctx.as_user(owner.id):
        denied = posting._posts[-1]
        posting._post(denied)
        assert denied["status"] == "failed" and "Only you" in denied["error"]
    sent_visibilities = [body["post_info"]["privacy_level"] for endpoint, body in calls
                         if endpoint.endswith("/video/init/") and "post_info" in body]
    assert sent_visibilities == ["PUBLIC_TO_EVERYONE", "PUBLIC_TO_EVERYONE"]
    assert queue("clip4", "tt_old", selected, now=False, at=selected_time).status_code == 200
    with ctx.as_user(owner.id):
        changed = posting._posts[-1]
        job["clips"][3]["version"] = 1
        before = len(calls)
        posting._post(changed)
        assert changed["status"] == "failed" and "changed" in changed["error"] and len(calls) == before
    assert "fixture-access" not in json.dumps(browser.get("/api/accounts").json())

print("PASS TikTok draft/direct choices, queue persistence, consent, legacy scope, and post status")
