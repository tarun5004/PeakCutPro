"""Live controls use the owner session, the existing clip queue and the saved job."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ.update(PEAKCUT_DATA=tempfile.mkdtemp(prefix="pc-live-controls-"), DATABASE_URL="", PEAKCUT_ACCOUNTS="1",
                  PEAKCUT_VERIFY_EMAIL="0", PEAKCUT_PUBLIC_URL="http://localhost")
sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from studio import auth, brain, creators, ctx, db, jobs, live, server

db.init()
origin = {"Origin": "http://localhost"}


def client(name):
    user, _ = auth._create(f"{name}@example.com", name, password_hash="fixture")
    browser = TestClient(server.app, base_url="http://localhost")
    browser.cookies.set(auth.COOKIE, auth.start_session(user.id))
    return user, browser


owner, browser = client("owner")
_, other = client("other")
with ctx.as_user(owner.id):
    creator = creators.create({"name": "Fixture", "channel": "https://kick.com/fixture"})
    job = jobs.create({"type": "live", "url": creator["channel"], "name": "Fixture stream"}, {}, enqueue=False,
                      creator=creator["id"], kind="live")
    job.update(status="live", stage="Recording", title="Fixture stream")
    session = live.Session(job, creator)
    live.SESSIONS[job["id"]] = session
    session.part = 1
    session.afiles = [["p01_a00000.pcm", 0]]
    session.samples = session.pending_base = 40 * live.SR
    session.t_done = 40
    session.clock_fix = 0.75
    session.words = [{"w": f"word{i}", "s": i + 1., "e": i + 1.5} for i in range(36)]
    session.db = [-20.] * 40
    for name in ("p01_00000.ts", "p01_00001.ts", "p01_00002.ts"):
        (session.buf / name).touch()
    (session.buf / "p01.csv").write_text("p01_00000.ts,0,6\np01_00001.ts,6,12\np01_00002.ts,20,26\n", encoding="utf-8")
    session._scan_segments()
    session._publish()

jid = job["id"]
ask = f"/api/jobs/{jid}/ask"
pause = f"/api/live/{jid}/pause"
mark = f"/api/live/{jid}/mark"

for url, payload in ((ask, {"ask": "hello"}), (pause, {"on": True}), (mark, {"start": 2, "end": 7})):
    assert other.post(url, json=payload, headers=origin).status_code == 404
assert browser.post(ask, json={"ask": "foreign"}, headers={"Origin": "https://example.org"}).status_code == 403
assert browser.post(ask, json={"ask": 123}, headers=origin).status_code == 400
assert browser.post(ask, json={"ask": "  keep   clutch plays\n"}, headers=origin).json()["options"]["ask"] == "keep clutch plays"

with ctx.as_user(owner.id), patch.object(brain, "judge_transcript", return_value=([], 0)) as judge:
    session.settings["focus"] = "keep the creator's focus"
    session._ai_check()
    assert judge.call_args.kwargs["focus"] == "keep the creator's focus Live request: keep clutch plays"
assert browser.post(ask, json={"ask": "x" * 500}, headers=origin).json()["options"]["ask"] == "x" * 120
assert browser.post(ask, json={"ask": ""}, headers=origin).json()["options"]["ask"] == ""
assert browser.post(ask, json={"ask": "track the ending"}, headers=origin).status_code == 200

assert browser.post(pause, json={"on": "false"}, headers=origin).status_code == 400
session.said = session.spike = {"t": 1, "why": "test trigger"}
status = browser.post(pause, json={"on": True}, headers=origin).json()
assert status["status"] == "live" and status["live"]["ai_paused"] is True
assert (status["live"]["tl_from"], status["live"]["tl_to"], status["live"]["tl_end"]) == (0.75, 26.75, 40)
assert session.said is None and session.spike is None and not session.stop_flag.is_set()
session._triggers([{"w": "clip", "s": 39, "e": 40}])
assert session.said is None
with patch.object(session, "_ask_ai") as schedule:
    session._auto_checks(busy=False)
    schedule.assert_not_called()

with patch.object(jobs, "submit_live") as render_queue:
    assert browser.post(mark, json={"start": 8, "end": 21}, headers=origin).status_code == 400
    assert browser.post(mark, json={"start": 23, "end": 30}, headers=origin).status_code == 400
    assert browser.post(mark, json={"start": "NaN", "end": 8}, headers=origin).status_code == 400
    assert browser.post(mark, json={"start": 0, "end": 181}, headers=origin).status_code == 400
    session.manual = [{"start": 1, "end": 6}] * live.MANUAL_LIMIT
    assert browser.post(mark, json={"start": 2, "end": 7}, headers=origin).status_code == 429
    session.manual.clear()
    assert browser.post(mark, json={"start": 2, "end": 7, "hook": "  Our   exact heading "}, headers=origin).json() == {"ok": True}
    clip = job["clips"][0]
    assert clip["status"] == "queued" and clip["hook"] == "Our exact heading"
    assert (clip["start"], clip["end"], job["live"]["pending_clips"]) == (2, 7, 1)
    persisted = json.loads((Path(job["dir"]) / "job.json").read_text(encoding="utf-8"))
    assert persisted["clips"][0]["id"] == clip["id"]
    with ctx.as_user(owner.id):
        restored, _ = live._rebuild(persisted, None)
    assert restored.ai_paused and restored.job["options"]["ask"] == "track the ending" and restored.clock_fix == 0.75

    cleanup = lambda: None
    session._after_buffer_cuts(cleanup)
    assert render_queue.call_count == 1
    render_action = render_queue.call_args.args[0]
    with patch.object(session, "_cut", return_value=True), patch.object(jobs, "render_one") as renderer:
        render_action()
        renderer.assert_called_once()
    assert render_queue.call_args.args[0] is cleanup
    assert (clip["heard"]["a"], clip["heard"]["b"]) == (2, 7)
    assert all(2 <= word["s"] < 7 for word in clip["heard"]["words"])

assert browser.post(pause, json={"on": False}, headers=origin).json()["live"]["ai_paused"] is False
assert session.last_check == session.t_done
session.t_done += 180
with patch.object(session, "_ask_ai") as schedule:
    session._auto_checks(busy=False)
    schedule.assert_called_once()
session.ended = True
assert browser.post(mark, json={"start": 2, "end": 6}, headers=origin).status_code == 404

print("PASS live controls, ownership, buffered range, queued recovery, and AI scheduling")
