"""Controls for the signed-in owner's active recording."""
from contextlib import contextmanager

from fastapi import APIRouter, Body, HTTPException

from . import auth, ctx, jobs, live

router = APIRouter()


@contextmanager
def _recording(jid, action, limit):
    session = live.mine(jid)
    if not session or session.ended or session.user_stopped:
        raise HTTPException(404, "This recording has already ended.")
    try:
        auth.throttle(f"{action}:{ctx.uid()}", limit, 60)
        yield session
    except live.NotLive as error:
        raise HTTPException(404, str(error)) from None
    except live.ManualQueueFull as error:
        raise HTTPException(429, str(error)) from None
    except auth.AuthError as error:
        raise HTTPException(429, str(error)) from None
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/api/jobs/{jid}/ask")
def live_ask(jid: str, body: dict = Body(default={})):
    with _recording(jid, "live-ask", 30) as session:
        text = body.get("ask", "")
        if not isinstance(text, str):
            raise ValueError("Write a text instruction for the AI.")
        session.set_live_ask(text)
        return jobs.public(session.job)


@router.post("/api/live/{jid}/pause")
def pause_live_ai(jid: str, body: dict = Body(default={})):
    with _recording(jid, "live-pause", 30) as session:
        on = body.get("on", True)
        if not isinstance(on, bool):
            raise ValueError("Choose whether to pause AI.")
        session.set_ai_paused(on)
        return jobs.public(session.job)


@router.post("/api/live/{jid}/mark")
def mark_live_clip(jid: str, body: dict = Body(...)):
    with _recording(jid, "clipnow", 6) as session:
        heading = body.get("hook", "")
        if not isinstance(heading, str):
            raise ValueError("Write a text heading for the clip.")
        session.clip_range(body.get("start"), body.get("end"), heading)
        return {"ok": True}
