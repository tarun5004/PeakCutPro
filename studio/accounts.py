"""Each user's connected social accounts and personal settings (alerts, posting pause).

Stored under users/<user>/accounts. People connect YouTube, Instagram and TikTok with one click: they sign in on the
platform's own page and come back. For that, whoever runs the server registers one app with each platform once
(its id and secret), in .env or in the dashboard (Settings, Connected apps, Set up). Those belong to the server,
never to users."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

from . import config, ctx, db

_lock = threading.RLock()
CONNECT_STATE_SECONDS = 15 * 60

SECRET_KEYS = ("discord_webhook", "telegram_token")
SETTING_DEFAULTS = {"discord_webhook": "", "telegram_token": "", "telegram_chat": "", "paused": False,
                    "digest_hour": 8, "last_digest": "", "tour_done": False, "os_seen": False, "rated": False, "day_limit": 3}

YT_SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
IG = "https://graph.instagram.com"
FB = "https://graph.facebook.com/v21.0"      # Instagram through Facebook login lives here
IG_UPLOAD = "https://rupload.facebook.com/ig-api-upload/v21.0"
IG_SCOPES = "instagram_business_basic,instagram_business_content_publish"
TT = "https://open.tiktokapis.com/v2"
TT_SCOPES = "user.info.basic,video.publish"
PLATFORM_NAMES = {"youtube": "YouTube", "instagram": "Instagram", "tiktok": "TikTok"}


def _dir() -> Path:
    d = config.user_dir(ctx.uid()) / "accounts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read(name, default):
    f = _dir() / name
    if not f.exists():
        return default
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return default


def _write(name, data):
    with _lock:
        d = _dir()
        tmp = d / (name + ".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        try:
            tmp.chmod(0o600)                 # these hold posting tokens: readable by the app only
        except OSError:
            pass
        tmp.replace(d / name)
        if name == "settings.json":
            _settings_mem[ctx.uid()] = {**SETTING_DEFAULTS, **data}
    ctx.bump()


# ------------------------------------------------------------------ the server's apps with each platform
# name -> (what the platform calls the id, what it calls the secret, .env names for both)
APPS = {"google": ("Client ID", "Client secret", "PEAKCUT_YOUTUBE_CLIENT_ID", "PEAKCUT_YOUTUBE_CLIENT_SECRET"),
        "instagram": ("Instagram app ID", "Instagram app secret", "PEAKCUT_IG_APP_ID", "PEAKCUT_IG_APP_SECRET"),
        "tiktok": ("Client key", "Client secret", "PEAKCUT_TIKTOK_CLIENT_KEY", "PEAKCUT_TIKTOK_CLIENT_SECRET")}
APP_FOR = {"youtube": "google", "instagram": "instagram", "tiktok": "tiktok"}
_apps_seen = {"at": None, "data": {}}


def _apps_file() -> Path:
    return config.DATA_DIR / "apps.json"


def _apps_saved() -> dict:
    f = _apps_file()
    try:
        at = f.stat().st_mtime_ns
    except OSError:
        at = 0
    if _apps_seen["at"] != at:
        try:
            data = json.loads(f.read_text(encoding="utf-8")) if at else {}
        except (OSError, ValueError):
            data = {}
        _apps_seen.update(at=at, data=data if isinstance(data, dict) else {})
    return _apps_seen["data"]


def app_keys(name: str) -> tuple:
    """(id, secret) of the server's app with this platform: what the dashboard saved, or else .env."""
    if name == "google":
        return _youtube_keys()
    saved = _apps_saved().get(name) or {}
    if saved.get("id") and saved.get("secret"):
        return saved["id"], saved["secret"]
    return _app_env_keys(name)


def _app_env_keys(name: str) -> tuple:
    _l1, _l2, id_env, secret_env = APPS[name]
    return (config.env(id_env) or "").strip(), (config.env(secret_env) or "").strip()


def _youtube_keys(client_id: str = "", *, legacy: bool = False) -> tuple:
    # The dashboard's existing apps.json key is "google". Older connections used it or the site sign-in client.
    saved = _apps_saved().get("google") or {}
    dashboard = (saved.get("id", ""), saved.get("secret", ""))
    if all(dashboard) and (not client_id or dashboard[0] == client_id):
        return dashboard
    dedicated = _app_env_keys("google")
    if not legacy and all(dedicated) and (not client_id or dedicated[0] == client_id):
        return dedicated
    google = config.google_client()
    if all(google) and (not client_id or google[0] == client_id):
        return google
    if legacy and all(dedicated):
        return dedicated
    return "", ""


def ig_config() -> str:
    """The Facebook login configuration id for Instagram (set in the dashboard or PEAKCUT_IG_CONFIG_ID). When there
    is one, Instagram connects through Facebook login; without it, through Instagram's own login."""
    return str((_apps_saved().get("instagram") or {}).get("config") or config.env("PEAKCUT_IG_CONFIG_ID") or "").strip()


def app_open(platform: str) -> bool:
    """Is this platform's app open to everyone? Yes unless an admin unticked it: until a platform approves an app
    only its testers can sign in, so ordinary users are then not offered a Connect button that would fail; admins
    always see it to test."""
    return bool((_apps_saved().get(APP_FOR[platform]) or {}).get("open", True))


def can_connect(platform: str) -> bool:
    return all(app_keys(APP_FOR[platform]))


def redirect_for(platform: str) -> str:
    return f"{config.PUBLIC_URL}/oauth/{platform}/callback"


def apps_public() -> dict:
    """For the setup panel: whether each app is set, never its secret."""
    out = {}
    for platform, name in APP_FOR.items():
        cid, secret = app_keys(name)
        out[platform] = {"ready": bool(cid and secret), "id_label": APPS[name][0], "secret_label": APPS[name][1],
                         "id_hint": cid[:6] + "…" if len(cid) > 10 else cid, "redirect": redirect_for(platform),
                         "https": config.PUBLIC_URL.startswith("https://"),
                         "from_dashboard": bool((_apps_saved().get(name) or {}).get("id")), "open": app_open(platform)}
    out["instagram"].update(config_label="Login configuration ID (Facebook login, newer Meta apps)", facebook=bool(ig_config()),
                            config_hint=ig_config()[:6] + "…" if len(ig_config()) > 10 else ig_config())
    return out


def save_app(platform: str, cid: str, secret: str, config_id=None, opened=None) -> dict:
    """Save the server's app for a platform, from the dashboard. An empty secret keeps the saved one."""
    if platform not in APP_FOR:
        raise ValueError("Unknown platform.")
    name = APP_FOR[platform]
    cid, secret = str(cid or "").strip()[:200], str(secret or "").strip()[:300]
    old = _apps_saved().get(name) or {}
    if not cid and not secret:
        raise ValueError(f"Paste the {APPS[name][0]} and {APPS[name][1]}.")
    cid = cid or old.get("id", "")                # only a new secret typed: keep the saved id
    if not re.fullmatch(r"[\w.\-]{4,200}", cid):
        raise ValueError(f"Paste the {APPS[name][0]} exactly as the platform shows it.")
    secret = secret or (old.get("secret") if old.get("id") == cid else "")
    if not secret:
        raise ValueError(f"Paste the {APPS[name][1]} too.")
    cfg = str(config_id if config_id is not None else old.get("config", "")).strip()[:60]
    if cfg and not re.fullmatch(r"\d{5,30}", cfg):
        raise ValueError("The login configuration ID is only digits. Paste it exactly as Meta shows it.")
    with _lock:
        data = dict(_apps_saved())
        was_open = (_apps_saved().get(name) or {}).get("open", True)
        data[name] = {"id": cid, "secret": secret, "open": bool(opened) if opened is not None else was_open,
                      **({"config": cfg} if cfg and platform == "instagram" else {})}
        tmp = _apps_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        tmp.replace(_apps_file())
        _apps_seen["at"] = None
    return apps_public()


def _new_state(platform: str) -> str:
    state = secrets.token_urlsafe(16)
    now = db.now()
    table = db.social_oauth_states
    with db.engine.begin() as conn:
        conn.execute(table.delete().where(table.c.expires_at <= now))
        conn.execute(table.insert().values(token_hash=hashlib.sha256(state.encode()).hexdigest(),
                                           user_id=ctx.uid(), platform=platform, expires_at=now + CONNECT_STATE_SECONDS))
    return state


def _take_state(state: str, platform: str):
    table = db.social_oauth_states
    used = 0
    if state:
        with db.engine.begin() as conn:
            used = conn.execute(table.delete().where(
                table.c.token_hash == hashlib.sha256(state.encode()).hexdigest(), table.c.user_id == ctx.uid(),
                table.c.platform == platform, table.c.expires_at > db.now())).rowcount
    if used != 1:
        raise ValueError("This sign-in has expired. Press Connect again.")


def connect_url(platform: str) -> str:
    """Where the Connect button sends the browser: the platform's own sign-in page."""
    if platform not in APP_FOR:
        raise ValueError("Unknown platform.")
    cid, secret = app_keys(APP_FOR[platform])
    if not (cid and secret):
        raise ValueError(f"Connecting {PLATFORM_NAMES[platform]} isn't set up on this server yet.")
    state, redirect = _new_state(platform), redirect_for(platform)
    if platform == "youtube":
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": YT_SCOPES,
            "access_type": "offline", "prompt": "consent", "state": state})
    if platform == "instagram" and ig_config():
        # exactly the login link Meta's dashboard gives for an "Instagram Login Compatible" configuration: the page
        # leads with "Continue with Instagram", so people sign in with Instagram, not a Facebook account
        return "https://www.facebook.com/dialog/oauth?" + urlencode({
            "client_id": cid, "config_id": ig_config(), "display": "popup", "override_default_response_type": "true",
            "redirect_uri": redirect, "response_type": "code", "state": state, "prompt": "login"})
    if platform == "instagram":
        return "https://www.instagram.com/oauth/authorize?" + urlencode({
            "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": IG_SCOPES, "state": state})
    return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode({
        "client_key": cid, "redirect_uri": redirect, "response_type": "code",
        "scope": TT_SCOPES + (",video.upload" if config.env("PEAKCUT_TIKTOK_DRAFTS") == "1" else ""), "state": state})


def connect_finish(platform: str, code: str, state: str) -> dict:
    _take_state(state, platform)
    code = (code or "").split("#")[0]           # Instagram adds "#_" to the code
    if not code:
        raise ValueError("The platform did not send a sign-in code. Try again.")
    return {"youtube": _youtube_finish, "instagram": _instagram_finish, "tiktok": _tiktok_finish}[platform](code)


# ------------------------------------------------------------------ links the platforms can fetch a clip from
# Instagram takes a video by address, not as an upload. Each address works for one clip, for one hour, and is
# signed, so it cannot be guessed or changed to reach anything else.
def _link_key() -> bytes:
    f = config.DATA_DIR / "link.key"
    if not f.exists():
        with _lock:
            if not f.exists():
                f.write_bytes(secrets.token_bytes(32))
                try:
                    f.chmod(0o600)
                except OSError:
                    pass
    return f.read_bytes()


def clip_link(job_id: str, file_name: str, seconds: int = 3600) -> str:
    body = json.dumps([ctx.uid(), job_id, file_name, int(time.time() + seconds)], separators=(",", ":")).encode()
    b = base64.urlsafe_b64encode(body).decode().rstrip("=")
    sig = base64.urlsafe_b64encode(hmac.new(_link_key(), b.encode(), hashlib.sha256).digest()[:18]).decode().rstrip("=")
    return f"{config.PUBLIC_URL}/pub/{b}.{sig}.mp4"


def read_clip_link(token: str):
    """(user id, job id, file name) for a valid, unexpired link, else None."""
    try:
        b, sig = token.split(".")
        want = base64.urlsafe_b64encode(hmac.new(_link_key(), b.encode(), hashlib.sha256).digest()[:18]).decode().rstrip("=")
        if not hmac.compare_digest(sig, want):
            return None
        uid, job_id, name, until = json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))
        if time.time() > until or not re.fullmatch(r"[\w\-]+\.mp4", name):
            return None
        return uid, job_id, name
    except (ValueError, TypeError):
        return None


# ------------------------------------------------------------------ settings
_settings_mem: dict = {}


def settings() -> dict:
    u = ctx.uid()
    if u not in _settings_mem:
        _settings_mem[u] = {**SETTING_DEFAULTS, **_read("settings.json", {})}
    return dict(_settings_mem[u])


def save_settings(patch: dict) -> dict:
    with _lock:
        s = settings()
        for k, v in patch.items():
            if k not in SETTING_DEFAULTS:
                continue
            if k in ("paused", "tour_done", "os_seen", "rated"):
                v = bool(v)
            elif k == "digest_hour":
                v = max(0, min(23, int(v)))
            elif k == "day_limit":
                v = max(1, min(20, int(v)))  # most posts the schedule takes on one day
            else:
                v = str(v).strip()[:300]
                if k == "discord_webhook" and v and not v.startswith("https://discord.com/api/webhooks/"):
                    raise ValueError("That doesn't look like a Discord webhook link.")
                if k in SECRET_KEYS and v == "":
                    continue  # blank means "keep what is saved"
            s[k] = v
        _write("settings.json", s)
        return s


def public_settings() -> dict:
    s = settings()
    return {k: (bool(v) if k in SECRET_KEYS else v) for k, v in s.items()}


# ------------------------------------------------------------------ accounts
def _all() -> list:
    return [a for a in _read("accounts.json", []) if a.get("platform") in PLATFORM_NAMES]


def get(aid):
    return next((a for a in _all() if a["id"] == aid), None)


def list_accounts() -> list:
    return [{"id": a["id"], "platform": a["platform"], "label": PLATFORM_NAMES[a["platform"]], "name": a["name"],
             "added": a["added"], "detail": a.get("detail", ""),
             **(_tiktok_capabilities(a) if a["platform"] == "tiktok" else {})} for a in _all()]


def _put(acc):
    with _lock:
        rest = [a for a in _all() if a["id"] != acc["id"]]
        _write("accounts.json", rest + [acc])


def remove(aid):
    with _lock:
        _write("accounts.json", [a for a in _all() if a["id"] != aid])


def _check(r, what):
    if r.status_code >= 400:
        raise RuntimeError(f"{what} failed ({r.status_code}): {r.text[:300]}")
    return r


def _token_response(r, what):
    if r.status_code >= 400:
        # Token endpoint errors can contain parts of the request, which include app credentials.
        raise ValueError(f"{what} failed ({r.status_code}). Try connecting again.")
    return r.json()


# ------------------------------------------------------------------ YouTube
def youtube_ready() -> bool:
    return can_connect("youtube")


def _youtube_finish(code: str) -> dict:
    cid, secret = app_keys("google")
    tok = _token_response(httpx.post("https://oauth2.googleapis.com/token", data={
        "code": code, "client_id": cid, "client_secret": secret,
        "redirect_uri": redirect_for("youtube"), "grant_type": "authorization_code"}, timeout=30), "Google sign-in")
    if "refresh_token" not in tok:
        raise ValueError("Google did not return a long-lived sign-in. Remove PeakCut's access in your Google account and connect again.")
    ch = _check(httpx.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                          headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=30), "Reading the channel").json()
    if not ch.get("items"):
        raise ValueError("That Google account has no YouTube channel. Create one on YouTube, then connect again.")
    item = ch["items"][0]
    acc = {"id": f"yt_{item['id']}", "platform": "youtube", "name": item["snippet"]["title"], "added": time.time(),
           "oauth_client_id": cid, "refresh_token": tok["refresh_token"], "access_token": tok["access_token"],
           "expires": time.time() + tok.get("expires_in", 3600) - 60}
    _put(acc)
    return acc


def _yt_token(acc) -> str:
    if acc.get("expires", 0) > time.time():
        return acc["access_token"]
    client_id = acc.get("oauth_client_id") or ""
    cid, secret = _youtube_keys(client_id, legacy=not client_id)
    if not cid:
        raise ValueError("Reconnect this YouTube channel. Its original sign-in app is no longer configured.")
    tok = _token_response(httpx.post("https://oauth2.googleapis.com/token", data={
        "client_id": cid, "client_secret": secret,
        "refresh_token": acc["refresh_token"], "grant_type": "refresh_token"}, timeout=30),
        "Refreshing the YouTube sign-in")
    acc.update(oauth_client_id=cid, access_token=tok["access_token"], expires=time.time() + tok.get("expires_in", 3600) - 60)
    _put(acc)
    return acc["access_token"]


def youtube_upload(acc, path: Path, title: str, description: str, tags: list, privacy: str, *, short=True,
                   session="", remember_session=None):
    token = _yt_token(acc)
    meta = {"snippet": {"title": re.sub(r"[<>]", "", title)[:100] or "Clip", "description": re.sub(r"[<>]", "", description)[:4900],
                        "tags": tags[:15], "categoryId": "20"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "embeddable": True,
                       "publicStatsViewable": True, "license": "youtube", "containsSyntheticMedia": False}}
    size = path.stat().st_size
    headers = {"Authorization": f"Bearer {token}"}
    offset = 0
    if session:
        _check_youtube_session(session)
        status = httpx.put(session, content=b"", headers={**headers, "Content-Length": "0",
                           "Content-Range": f"bytes */{size}"}, timeout=60)
        if status.status_code != 308:
            if status.status_code in (404, 410):
                raise ValueError("The upload session expired. Check your channel before starting a new upload.")
            vid = _check(status, "Checking the previous YouTube upload").json()["id"]
            return vid, _youtube_url(vid, short)
        accepted = status.headers.get("Range")
        if accepted:
            match = re.fullmatch(r"bytes=0-(\d+)", accepted)
            if not match or not 0 < (offset := int(match[1]) + 1) < size:
                raise RuntimeError("YouTube returned an invalid resume position.")
    else:
        start = _check(httpx.post("https://www.googleapis.com/upload/youtube/v3/videos",
                                  params={"uploadType": "resumable", "part": "snippet,status"}, json=meta,
                                  headers={**headers, "X-Upload-Content-Type": "video/mp4",
                                           "X-Upload-Content-Length": str(size)}, timeout=60), "Starting the YouTube upload")
        session = start.headers["Location"]
        _check_youtube_session(session)
        if remember_session:
            remember_session(session)
    transfer = {**headers, "Content-Type": "video/mp4", "Content-Length": str(size - offset)}
    if offset:
        transfer["Content-Range"] = f"bytes {offset}-{size-1}/{size}"
    with path.open("rb") as f:
        f.seek(offset)
        response = httpx.put(session, content=iter(lambda: f.read(1024 * 1024), b""), headers=transfer, timeout=900)
    vid = _check(response, "Uploading to YouTube").json()["id"]
    return vid, _youtube_url(vid, short)


def _youtube_url(vid, short):
    return f"https://www.youtube.com/shorts/{vid}" if short else f"https://www.youtube.com/watch?v={vid}"


def _check_youtube_session(session):
    from urllib.parse import urlsplit
    url = urlsplit(session)
    if (url.scheme != "https" or url.hostname not in ("www.googleapis.com", "youtube.googleapis.com", "upload.youtube.com")
            or url.username is not None or url.port not in (None, 443)):
        raise ValueError("YouTube returned an invalid upload session.")


def youtube_states(acc, ids: list) -> dict:
    """{video id: (state, why)} for uploaded videos: "processed" once YouTube has finished with it and it can be
    watched, "uploaded" while YouTube is still processing, or "failed" / "rejected" / "deleted" (why: YouTube's reason)."""
    out = {}
    for i in range(0, len(ids), 50):
        r = _check(httpx.get("https://www.googleapis.com/youtube/v3/videos",
                             params={"part": "status,processingDetails", "id": ",".join(ids[i:i + 50])},
                             headers={"Authorization": f"Bearer {_yt_token(acc)}"}, timeout=30), "Checking the YouTube upload").json()
        seen = set()
        for it in r.get("items", []):
            st = it.get("status") or {}
            seen.add(it["id"])
            state = st.get("uploadStatus") or "uploaded"
            if (it.get("processingDetails") or {}).get("processingStatus") == "failed":
                state = "failed"
            out[it["id"]] = (state, st.get("failureReason") or st.get("rejectionReason") or "")
        for v in ids[i:i + 50]:
            if v not in seen:
                out[v] = ("deleted", "")
    return out


def youtube_views(acc, ids: list) -> dict:
    out = {}
    for i in range(0, len(ids), 50):
        r = _check(httpx.get("https://www.googleapis.com/youtube/v3/videos",
                             params={"part": "statistics", "id": ",".join(ids[i:i + 50])},
                             headers={"Authorization": f"Bearer {_yt_token(acc)}"}, timeout=30), "Reading YouTube views").json()
        for it in r.get("items", []):
            out[it["id"]] = int(it["statistics"].get("viewCount", 0))
    return out


# ------------------------------------------------------------------ Instagram (Instagram Login, professional accounts)
def _instagram_finish_fb(code: str) -> dict:
    """Facebook login: the code becomes the person's access token (swapped for a 60-day one and renewed weekly), which
    names the Instagram accounts they shared; every one of them is connected, and the first is returned."""
    cid, secret = app_keys("instagram")
    tok = _token_response(httpx.get(f"{FB}/oauth/access_token", params={
        "client_id": cid, "client_secret": secret, "redirect_uri": redirect_for("instagram"), "code": code}, timeout=30),
        "Instagram sign-in")
    try:        # a person's token is swapped for a 60-day one; a business (system user) token never expires and stays as it is
        token = _fb_long(tok["access_token"], cid, secret)
    except Exception:  # noqa: BLE001
        token = tok["access_token"]
    ids, fb_user, scopes, page_ids = [], "", set(), []
    try:        # what was shared, from the token itself: Instagram accounts and Pages
        info = _check(httpx.get(f"{FB}/debug_token", params={"input_token": token, "access_token": f"{cid}|{secret}"}, timeout=30),
                      "Reading what was shared").json().get("data", {})
        fb_user = str(info.get("user_id") or "")
        scopes = set(info.get("scopes") or [])
        for g in info.get("granular_scopes") or []:
            sc = str(g.get("scope", ""))
            scopes.add(sc)
            if sc.startswith("instagram"):
                ids += [str(i) for i in g.get("target_ids") or []]
            elif sc.startswith("pages_"):
                page_ids += [str(i) for i in g.get("target_ids") or []]
    except Exception:  # noqa: BLE001
        pass
    fields = "instagram_business_account{id},connected_instagram_account{id}"
    pages = []
    try:        # the Pages the person manages, with the Instagram account linked to each
        pages = _check(httpx.get(f"{FB}/me/accounts", params={"fields": "id," + fields, "limit": 100, "access_token": token}, timeout=30),
                       "Reading the Instagram accounts").json().get("data", []) or []
    except Exception:  # noqa: BLE001
        pass
    seen = {str(p.get("id")) for p in pages}
    for pid in [p for p in dict.fromkeys(page_ids) if p not in seen][:20]:   # Pages shared through a business, not listed above
        try:
            pages.append(_check(httpx.get(f"{FB}/{pid}", params={"fields": "id," + fields, "access_token": token}, timeout=30),
                                "Reading a Page").json())
        except Exception:  # noqa: BLE001
            pass
    for p in pages:
        for k in ("instagram_business_account", "connected_instagram_account"):
            if (p.get(k) or {}).get("id"):
                ids.append(str(p[k]["id"]))
    ids = list(dict.fromkeys(ids))
    notes = []
    if not ids:     # a business (system user) sign-in: the Instagram account is an asset of that user, not behind a Page
        ids, notes = _ig_probe(token)
        if ids and ids[0] == "ig":      # only Instagram's own API knows this sign-in
            return _instagram_save(token)
    # what came back, for working out a failed connect (counts and permission names only, nothing personal)
    print(f"instagram connect: scopes={sorted(scopes)} pages={len(pages)} instagram={len(ids)} probe={notes}", flush=True)
    if not ids:
        why = f" (Meta shared: {', '.join(sorted(scopes)) or 'no permissions'}; Pages: {len(pages)}; {' '.join(notes)})"
        if scopes and not {"instagram_basic", "instagram_content_publish"} <= scopes:
            raise ValueError("Instagram was not shared. Connect again and leave every permission ticked." + why)
        if not pages:
            raise ValueError("No Instagram account was shared. Connect again and pick your Instagram account when Meta asks." + why)
        raise ValueError("The shared Facebook Page has no Instagram account linked. Link your Instagram Business or Creator "
                         "account to that Page (Instagram: Settings, Account type and tools, or the Page's settings), then connect again." + why)
    first = None
    for ig_id in ids[:5]:
        acc = _instagram_save_fb(token, ig_id, fb_user)
        first = first or acc
    return first


def _ig_probe(token: str):
    """Other places a sign-in can name its Instagram accounts. Returns (ids, notes): ids is ["ig"] when only
    Instagram's own API answers; notes say what each place returned (codes and counts only, nothing personal)."""
    ids, notes = [], []
    sub = "id,instagram_business_account{id},connected_instagram_account{id}"
    tries = [("me", f"{FB}/me", {"fields": "id"}),
             # where Meta's Unified login (every app made since late 2026) lists the Instagram accounts it shared
             ("assigned_ig", f"{FB}/me/assigned_instagram_accounts", {"fields": "id", "limit": 100}),
             ("assigned_pages", f"{FB}/me/assigned_pages", {"fields": sub}),
             ("ig_accounts", f"{FB}/me/instagram_accounts", {"fields": "id"}),
             ("ig_business", f"{FB}/me/instagram_business_accounts", {"fields": "id"})]
    for name, url, params in tries:
        try:
            r = httpx.get(url, params={**params, "access_token": token}, timeout=20)
        except Exception:  # noqa: BLE001
            notes.append(f"{name}:x"); continue
        try:
            j = r.json() or {}
        except Exception:  # noqa: BLE001
            j = {}
        if r.status_code >= 400:
            notes.append(f"{name}:{(j.get('error') or {}).get('code', r.status_code)}"); continue
        rows = j.get("data") if isinstance(j.get("data"), list) else None
        notes.append(f"{name}:{len(rows) if rows is not None else 'ok'}")
        for row in rows or []:
            if name == "assigned_pages":
                ids += [str((row.get(k) or {}).get("id")) for k in ("instagram_business_account", "connected_instagram_account")
                        if (row.get(k) or {}).get("id")]
            elif row.get("id"):
                ids.append(str(row["id"]))
    if not ids:
        try:
            r = httpx.get(f"{IG}/me", params={"fields": "user_id"}, headers={"Authorization": f"Bearer {token}"}, timeout=20)
            notes.append(f"instagram_api:{r.status_code}")
            if r.status_code < 400 and _instagram_result(r.json()).get("user_id"):
                return ["ig"], notes
        except Exception:  # noqa: BLE001
            notes.append("instagram_api:x")
    return list(dict.fromkeys(ids)), notes


def _fb_long(token: str, cid: str = "", secret: str = "") -> str:
    """A short-lived Facebook token swapped for a long-lived (60 day) one; the same call renews a long-lived one."""
    if not cid:
        cid, secret = app_keys("instagram")
    r = _check(httpx.get(f"{FB}/oauth/access_token", params={"grant_type": "fb_exchange_token", "client_id": cid,
                                                            "client_secret": secret, "fb_exchange_token": token}, timeout=30),
               "Keeping the Instagram sign-in").json()
    return r.get("access_token") or token


def _instagram_save_fb(token: str, ig_id: str, fb_user: str = "") -> dict:
    # account_type only exists on Instagram's own API; asking Facebook's for it fails the whole read
    me = _check(httpx.get(f"{FB}/{ig_id}", params={"fields": "id,username", "access_token": token}, timeout=30),
                "Reading the Instagram account").json()
    kind = str(me.get("account_type") or "")
    acc = {"id": f"ig_{me.get('id') or ig_id}", "platform": "instagram", "api": "facebook", "name": "@" + str(me.get("username") or ig_id),
           "added": time.time(), "user_id": str(me.get("id") or ig_id), "token": token, "token_time": time.time(),
           "fb_user": fb_user, "detail": {"BUSINESS": "Business account", "MEDIA_CREATOR": "Creator account"}.get(kind.upper(), "")}
    _put(acc)
    return acc


def meta_user(signed_request: str) -> str:
    """The Facebook user id inside a signed request from Meta (the removal and deletion callbacks), after checking
    it was signed with this app's secret. Raises ValueError if it was not."""
    try:
        sig, payload = (signed_request or "").split(".", 1)
        want = base64.urlsafe_b64encode(hmac.new(app_keys("instagram")[1].encode(), payload.encode(), hashlib.sha256).digest()).rstrip(b"=")
        if not hmac.compare_digest(sig.encode(), want):
            raise ValueError
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return str(data["user_id"])
    except Exception:  # noqa: BLE001
        raise ValueError("That request was not signed by Meta.") from None


def forget_facebook_user(fb_user: str) -> int:
    """Remove every Instagram account connected by this Facebook person, for whoever in PeakCut connected it."""
    if not fb_user:
        return 0
    n = 0
    users = config.DATA_DIR / "users"
    for d in users.iterdir() if users.is_dir() else []:
        f = d / "accounts" / "accounts.json"
        try:
            items = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        keep = [a for a in items if not (a.get("platform") == "instagram" and a.get("fb_user") == fb_user)]
        if len(keep) != len(items):
            with _lock:
                f.write_text(json.dumps(keep, indent=1), encoding="utf-8")
            n += len(items) - len(keep)
    return n


def _instagram_finish(code: str) -> dict:
    if ig_config():
        return _instagram_finish_fb(code)
    cid, secret = app_keys("instagram")
    form = {"client_id": cid, "client_secret": secret, "grant_type": "authorization_code",
            "redirect_uri": redirect_for("instagram"), "code": code}
    response = httpx.post("https://api.instagram.com/oauth/access_token",
                          files={name: (None, value) for name, value in form.items()}, timeout=30)
    short = _instagram_result(_token_response(response, "Instagram sign-in"))
    permissions = short.get("permissions")
    if isinstance(permissions, str):
        permissions = re.split(r"[\s,]+", permissions.strip())
    if permissions is not None and (not isinstance(permissions, list) or not all(s in permissions for s in IG_SCOPES.split(","))):
        raise ValueError("PeakCut needs permission to publish. Connect again and leave every box ticked.")
    long = _token_response(httpx.get(f"{IG}/access_token", params={"grant_type": "ig_exchange_token", "client_secret": secret,
                                                                 "access_token": short["access_token"]}, timeout=30),
                           "Keeping the Instagram sign-in")
    return _instagram_save(long["access_token"])


def _instagram_result(value) -> dict:
    # The Instagram API can wrap the result in a list. The code and profile are for one account.
    if isinstance(value, dict) and "data" in value:
        rows = value["data"]
        value = rows[0] if isinstance(rows, list) and len(rows) == 1 else None
    if not isinstance(value, dict):
        raise ValueError("Instagram did not return a single account. Try connecting again.")
    return value


def _instagram_save(token: str) -> dict:
    response = httpx.get(f"{IG}/me", params={"fields": "user_id,username,account_type"},
                         headers={"Authorization": f"Bearer {token}"}, timeout=30)
    me = _instagram_result(_check(response, "Reading the Instagram account").json())
    if not me.get("user_id") or not me.get("username"):
        raise ValueError("Instagram did not return a professional account. Connect with a Business or Creator account.")
    kind = str(me.get("account_type") or "")
    acc = {"id": f"ig_{me['user_id']}", "platform": "instagram", "name": "@" + me["username"], "added": time.time(),
           "user_id": str(me["user_id"]), "token": token, "token_time": time.time(),
           "detail": {"BUSINESS": "Business account", "MEDIA_CREATOR": "Creator account"}.get(kind.upper(), "")}
    _put(acc)
    return acc


def instagram_add(token: str) -> dict:
    """An account added with a token pasted from the Meta app dashboard (older way; Connect is the normal one)."""
    return _instagram_save(token.strip())


def _ig_host(acc) -> str:
    return FB if acc.get("api") == "facebook" else IG


def _ig_token(acc) -> str:
    if acc.get("api") == "facebook":
        if time.time() - acc.get("token_time", 0) > 7 * 86400:      # renewed weekly, so it never lapses while PeakCut is used
            try:
                acc.update(token=_fb_long(acc["token"]), token_time=time.time())
                _put(acc)
            except Exception:  # noqa: BLE001 - keep using the current token until it truly expires
                pass
        return acc["token"]
    if time.time() - acc.get("token_time", 0) > 7 * 86400:  # tokens last 60 days; refresh weekly
        try:
            r = _check(httpx.get(f"{IG}/refresh_access_token", params={"grant_type": "ig_refresh_token"},
                                 headers={"Authorization": f"Bearer {acc['token']}"}, timeout=30), "Refreshing").json()
            acc.update(token=r["access_token"], token_time=time.time())
            _put(acc)
        except Exception:  # noqa: BLE001 - keep using the current token until it truly expires
            pass
    return acc["token"]


def instagram_upload(acc, path: Path, caption: str, job_id: str = ""):
    """A Reel. On a public site Instagram fetches the clip from a one-hour signed link; on a computer it cannot
    reach, the file is sent instead (only possible for some app types)."""
    token = _ig_token(acc)
    auth = {"Authorization": f"Bearer {token}"}
    uid, IG = acc["user_id"], _ig_host(acc)
    reachable = config.PUBLIC_URL.startswith("https://") and not any(h in config.PUBLIC_URL for h in ("localhost", "127.0.0.1", "[::1]", ".local", ".test"))
    if reachable and job_id:
        box = _check(httpx.post(f"{IG}/{uid}/media", data={"media_type": "REELS", "video_url": clip_link(job_id, path.name),
                                                           "caption": caption[:2200], "share_to_feed": "true"},
                                headers=auth, timeout=60), "Starting the Instagram post").json()
    else:
        box = _check(httpx.post(f"{IG}/{uid}/media", data={"media_type": "REELS", "upload_type": "resumable",
                                                           "caption": caption[:2200], "share_to_feed": "true"},
                                headers=auth, timeout=60), "Starting the Instagram upload").json()
        size = str(path.stat().st_size)
        with path.open("rb") as f:
            _check(httpx.post(f"{IG_UPLOAD}/{box['id']}", content=iter(lambda: f.read(1024 * 1024), b""),
                              headers={"Authorization": f"OAuth {token}", "offset": "0",
                                       "file_size": size, "Content-Length": size}, timeout=900),
                   "Uploading to Instagram (posting from a computer needs a public https address)")
    for _ in range(90):
        st = _check(httpx.get(f"{IG}/{box['id']}", params={"fields": "status_code,status"}, headers=auth, timeout=30),
                    "Checking the Instagram upload").json()
        if st.get("status_code") in ("FINISHED", "PUBLISHED"):
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram rejected the video: {st.get('status', st['status_code'])}")
        time.sleep(6)
    else:
        raise RuntimeError("Instagram took too long to process the video.")
    pub = _check(httpx.post(f"{IG}/{uid}/media_publish", data={"creation_id": box["id"]}, headers=auth, timeout=60),
                 "Publishing on Instagram").json()
    link = ""
    try:
        link = httpx.get(f"{IG}/{pub['id']}", params={"fields": "permalink"}, headers=auth, timeout=30).json().get("permalink", "")
    except Exception:  # noqa: BLE001
        pass
    return pub["id"], link


def instagram_views(acc, media_id: str):
    r = httpx.get(f"{_ig_host(acc)}/{media_id}/insights", params={"metric": "views"},
                  headers={"Authorization": f"Bearer {_ig_token(acc)}"}, timeout=30)
    if r.status_code != 200:
        return None
    data = r.json().get("data", [])
    return int(data[0]["values"][0]["value"]) if data else None


# ------------------------------------------------------------------ TikTok (Login Kit + Content Posting API)
def _tt(r, what):
    """TikTok answers with an "error" object even on success; anything but "ok" is a failure."""
    try:
        data = r.json()
    except ValueError:
        data = {}
    err = data.get("error") if isinstance(data.get("error"), dict) else {}
    if r.status_code >= 400 or (err and err.get("code") not in (None, "ok")) or (isinstance(data.get("error"), str)):
        code = err.get("code") or data.get("error") or r.status_code
        msg = err.get("message") or data.get("error_description") or r.text[:200]
        e = RuntimeError(f"{what} failed ({code}): {msg}")
        e.code = code
        raise e
    return data


def _tt_tokens(form: dict) -> dict:
    cid, secret = app_keys("tiktok")
    return _tt(httpx.post(f"{TT}/oauth/token/", data={"client_key": cid, "client_secret": secret, **form},
                          headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30), "TikTok sign-in")


def _tiktok_finish(code: str) -> dict:
    tok = _tt_tokens({"code": code, "grant_type": "authorization_code", "redirect_uri": redirect_for("tiktok")})
    acc = {"id": f"tt_{tok['open_id']}", "platform": "tiktok", "name": "TikTok account", "added": time.time(),
           "open_id": tok["open_id"], "access_token": tok["access_token"], "refresh_token": tok["refresh_token"],
           "expires": time.time() + int(tok.get("expires_in", 7200)) - 120, "scopes": tok.get("scope") or ""}
    if not (tiktok_has_scope(acc, "video.publish") or tiktok_has_scope(acc, "video.upload")):
        raise ValueError("PeakCut needs permission to post videos or send drafts. Connect again and allow one of these.")
    try:
        if tiktok_has_scope(acc, "video.publish"):
            info = _tiktok_creator(acc)
            acc["name"] = "@" + info["creator_username"] if info.get("creator_username") else info.get("creator_nickname") or acc["name"]
        else:
            profile = _tt(httpx.get(f"{TT}/user/info/", params={"fields": "display_name"},
                                    headers={"Authorization": f"Bearer {acc['access_token']}"}, timeout=30), "Reading the TikTok account")
            acc["name"] = (profile.get("data", {}).get("user") or {}).get("display_name") or acc["name"]
    except Exception:  # noqa: BLE001 - the name is only for showing
        pass
    _put(acc)
    return acc


def _tt_token(acc) -> str:
    if acc.get("expires", 0) > time.time():
        return acc["access_token"]
    tok = _tt_tokens({"grant_type": "refresh_token", "refresh_token": acc["refresh_token"]})
    # every refresh hands out a new refresh token and retires the old one: keep the new one straight away
    acc.update(access_token=tok["access_token"], refresh_token=tok.get("refresh_token", acc["refresh_token"]),
               expires=time.time() + int(tok.get("expires_in", 7200)) - 120)
    if isinstance(tok.get("scope"), str) and tok["scope"]:
        acc["scopes"] = tok["scope"]
    _put(acc)
    return acc["access_token"]


def _tt_post(acc, path_, body, what):
    return _tt(httpx.post(f"{TT}{path_}", json=body, timeout=60,
                          headers={"Authorization": f"Bearer {_tt_token(acc)}", "Content-Type": "application/json; charset=UTF-8"}),
               what).get("data") or {}


def _tiktok_creator(acc) -> dict:
    return _tt_post(acc, "/post/publish/creator_info/query/", {}, "Reading the TikTok account")


# PeakCut's visibility setting -> what TikTok calls it, best first
TT_PRIVACY = {"public": ["PUBLIC_TO_EVERYONE", "FOLLOWER_OF_CREATOR", "MUTUAL_FOLLOW_FRIENDS"],
              "unlisted": ["MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR"], "private": ["SELF_ONLY"]}
TT_LEVELS = ("PUBLIC_TO_EVERYONE", "FOLLOWER_OF_CREATOR", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY")


def tiktok_has_scope(acc, scope: str) -> bool:
    # Saved accounts created before drafts always authorized direct posting.
    if "scopes" not in acc:
        return scope == "video.publish"
    return scope in re.split(r"[,\s]+", str(acc["scopes"] or ""))


def _tiktok_capabilities(acc) -> dict:
    return {"supports_drafts": tiktok_has_scope(acc, "video.upload"), "supports_direct": tiktok_has_scope(acc, "video.publish")}


def tiktok_info(aid) -> dict:
    acc = get(aid)
    if not acc or acc["platform"] != "tiktok":
        raise ValueError("That TikTok account isn't connected.")
    info = _tiktok_creator(acc) if tiktok_has_scope(acc, "video.publish") else {}
    return {"nickname": info.get("creator_nickname") or acc["name"], "username": info.get("creator_username") or "",
            "privacy": [level for level in (info.get("privacy_level_options") or []) if level in TT_LEVELS],
            "comment_off": bool(info.get("comment_disabled")), "duet_off": bool(info.get("duet_disabled")),
            "stitch_off": bool(info.get("stitch_disabled")), "max_seconds": int(info.get("max_video_post_duration_sec") or 0),
            **_tiktok_capabilities(acc)}


def tiktok_choices(raw):
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("mode") not in ("draft", "direct"):
        raise ValueError("Choose whether to send a TikTok draft or post directly.")
    if raw["mode"] == "draft":
        return {"mode": "draft"}
    if raw.get("consent") is not True:
        raise ValueError("Confirm that you want to post this video directly to TikTok.")
    if raw.get("privacy") not in TT_LEVELS:
        raise ValueError("Choose who can see the TikTok post.")
    title = raw.get("title", "")
    if not isinstance(title, str):
        raise ValueError("Write a text caption for the TikTok post.")
    title = title.strip()
    if len(title.encode("utf-16-le", errors="replace")) > 4400:
        raise ValueError("Keep the TikTok caption within 2,200 characters.")
    choices = {"mode": "direct", "consent": True, "privacy": raw["privacy"], "title": title,
               **{key: raw.get(key) is True for key in ("comment", "duet", "stitch", "disclose", "own_brand", "branded")}}
    if not choices["disclose"]:
        choices["own_brand"] = choices["branded"] = False
    elif not (choices["own_brand"] or choices["branded"]):
        raise ValueError("Say if the video promotes your brand, a third party, or both.")
    if choices["branded"] and choices["privacy"] not in ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS"):
        raise ValueError("Choose Everyone or Friends for TikTok branded content.")
    return choices


def _tt_chunks(size: int) -> tuple:
    """(chunk size, how many). Up to 64 MB goes in one piece; bigger files in 10 MB pieces, the last one taking the rest."""
    if size <= 64_000_000:
        return size, 1
    return 10_000_000, size // 10_000_000


def _tt_source(path: Path) -> dict:
    size = path.stat().st_size
    if size <= 0:
        raise ValueError("The video file is empty.")
    chunk, count = _tt_chunks(size)
    return {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}


def _tt_send(upload_url: str, path: Path, source: dict):
    size, chunk, count = source["video_size"], source["chunk_size"], source["total_chunk_count"]
    with path.open("rb") as f:
        for n in range(count):
            first = n * chunk
            last = size - 1 if n == count - 1 else first + chunk - 1
            part = f.read(last - first + 1)
            if len(part) != last - first + 1:
                raise RuntimeError("The TikTok video file changed during upload.")
            response = httpx.put(upload_url, content=part, timeout=900, headers={
                "Content-Type": "video/mp4", "Content-Length": str(len(part)), "Content-Range": f"bytes {first}-{last}/{size}"})
            if response.status_code not in (200, 201, 206):
                raise RuntimeError(f"Uploading to TikTok failed ({response.status_code}).")


def tiktok_status(acc, publish_id: str) -> dict:
    return _tt_post(acc, "/post/publish/status/fetch/", {"publish_id": publish_id}, "Checking the TikTok post")


def tiktok_result(status: dict, username: str, publish_id: str) -> tuple:
    ids = status.get("publicaly_available_post_id") or status.get("publicly_available_post_id") or []
    video_id = str(ids[0]) if ids else ""
    url = (f"https://www.tiktok.com/@{username}/video/{video_id}"
           if re.fullmatch(r"[A-Za-z0-9._]+", username) and video_id.isdigit() else "")
    return video_id or publish_id, url


def tiktok_submit(acc, path: Path, choices: dict, on_init):
    """Start one explicit TikTok upload. Save its provider ID before sending the file."""
    draft = choices["mode"] == "draft"
    if draft and not tiktok_has_scope(acc, "video.upload"):
        raise ValueError("Reconnect this TikTok account and allow video uploads to send drafts.")
    if not draft and not tiktok_has_scope(acc, "video.publish"):
        raise ValueError("Reconnect this TikTok account and allow direct posting.")
    source = _tt_source(path)
    body = {"source_info": source}
    info = {}
    endpoint = "/post/publish/inbox/video/init/" if draft else "/post/publish/video/init/"
    if not draft:
        info = _tiktok_creator(acc)
        privacy = choices["privacy"]
        if privacy not in (info.get("privacy_level_options") or []):
            raise ValueError("TikTok no longer offers that privacy choice. Choose again before posting.")
        most = int(info.get("max_video_post_duration_sec") or 0)
        if most:
            from . import media
            if media.probe(path)["duration"] > most:
                raise ValueError(f"This TikTok account can post videos up to {most} seconds. Make the clip shorter.")
        body["post_info"] = {"title": choices["title"], "privacy_level": privacy,
                             "disable_comment": not choices["comment"] or bool(info.get("comment_disabled")),
                             "disable_duet": not choices["duet"] or bool(info.get("duet_disabled")),
                             "disable_stitch": not choices["stitch"] or bool(info.get("stitch_disabled")),
                             "brand_organic_toggle": choices["own_brand"], "brand_content_toggle": choices["branded"]}
    try:
        upload = _tt_post(acc, endpoint, body, "Starting the TikTok upload")
    except RuntimeError as error:
        if not draft and "unaudited" in str(getattr(error, "code", "")):
            raise ValueError("This TikTok app can post as Only you until TikTok reviews it. Choose Only you or send a draft.") from None
        raise
    on_init(upload["publish_id"], info.get("creator_username") or "")
    _tt_send(upload["upload_url"], path, source)


def tiktok_upload(acc, path: Path, caption: str, privacy: str = "public"):
    info = _tiktok_creator(acc)
    options = info.get("privacy_level_options") or ["SELF_ONLY"]
    level = next((p for p in TT_PRIVACY.get(privacy, ["SELF_ONLY"]) if p in options), "SELF_ONLY" if "SELF_ONLY" in options else options[0])
    source = _tt_source(path)

    def init(lv):
        return _tt_post(acc, "/post/publish/video/init/", {
            "post_info": {"title": caption[:2200], "privacy_level": lv, "disable_duet": False, "disable_comment": False,
                          "disable_stitch": False, "video_cover_timestamp_ms": 1000},
            "source_info": source},
            "Starting the TikTok post")
    note = ""
    try:
        box = init(level)
    except RuntimeError as e:
        # A TikTok app that has not passed TikTok's review can only post privately: post privately, and say so.
        if "unaudited" not in str(getattr(e, "code", "")) or level == "SELF_ONLY" or "SELF_ONLY" not in options:
            raise
        level, note = "SELF_ONLY", "Posted as private: this server's TikTok app hasn't passed TikTok's review yet."
        box = init(level)
    _tt_send(box["upload_url"], path, source)
    for _ in range(120):
        st = tiktok_status(acc, box["publish_id"])
        if st.get("status") == "PUBLISH_COMPLETE":
            break
        if st.get("status") == "FAILED":
            raise RuntimeError(f"TikTok did not publish the video: {st.get('fail_reason') or 'no reason given'}")
        time.sleep(5)
    else:
        raise RuntimeError("TikTok took too long to publish the video.")
    if note:
        acc["detail"] = "Posts are private until this server's TikTok app is reviewed"
        _put(acc)
    return tiktok_result(st, info.get("creator_username") or "", box["publish_id"])
