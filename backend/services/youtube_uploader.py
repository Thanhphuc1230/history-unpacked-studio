"""YouTube Data API v3 OAuth2 Loopback + Resumable Scheduled Upload Service."""

from __future__ import annotations

import html
import http.server
import json
import os
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Callable

import httpx

from backend.config import DATA_DIR, load_settings, save_settings

YOUTUBE_TOKEN_PATH = DATA_DIR / "youtube_token.json"
YOUTUBE_SCOPES = " ".join(
    [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.force-ssl",
        "https://www.googleapis.com/auth/youtube.readonly",
    ]
)
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
YT_THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
YT_COMMENTS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"
YT_CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"


class YouTubeUploadError(RuntimeError):
    """Raised when YouTube OAuth2 or upload fails."""


def _load_token() -> dict[str, Any]:
    if YOUTUBE_TOKEN_PATH.exists():
        try:
            data = json.loads(YOUTUBE_TOKEN_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_token(data: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = YOUTUBE_TOKEN_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, YOUTUBE_TOKEN_PATH)


def disconnect_youtube() -> None:
    if YOUTUBE_TOKEN_PATH.exists():
        YOUTUBE_TOKEN_PATH.unlink(missing_ok=True)


def get_youtube_status() -> dict[str, Any]:
    tok = _load_token()
    s = load_settings()
    has_creds = bool(str(s.get("youtube_client_id") or "").strip() and str(s.get("youtube_client_secret") or "").strip())
    connected = bool(tok.get("refresh_token") or tok.get("access_token"))
    return {
        "has_client_creds": has_creds,
        "connected": connected,
        "channel_title": tok.get("channel_title") or "",
        "channel_id": tok.get("channel_id") or "",
    }


def _refresh_access_token(client_id: str, client_secret: str) -> str:
    tok = _load_token()
    access = str(tok.get("access_token") or "")
    expires_at = float(tok.get("expires_at") or 0)
    if access and time.time() < expires_at - 60:
        return access

    refresh = str(tok.get("refresh_token") or "")
    if not refresh:
        raise YouTubeUploadError("YouTube chưa được kết nối. Vui lòng bấm 'Kết nối Kênh YouTube' trong Settings.")

    resp = httpx.post(
        GOOGLE_TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
        timeout=30.0,
    )
    if resp.status_code >= 400:
        raise YouTubeUploadError(f"Refresh token failed ({resp.status_code}): {resp.text[:250]}")
    new_data = resp.json()
    tok["access_token"] = new_data["access_token"]
    tok["expires_at"] = time.time() + int(new_data.get("expires_in", 3600))
    _save_token(tok)
    return tok["access_token"]


def start_youtube_oauth_flow(client_id: str, client_secret: str, *, timeout_sec: int = 120) -> dict[str, Any]:
    """Open browser OAuth2 consent flow, capture code via local loopback server, and save token."""
    cid = (client_id or "").strip()
    csec = (client_secret or "").strip()
    if not cid or not csec:
        raise YouTubeUploadError("Vui lòng nhập đầy đủ YouTube OAuth Client ID và Client Secret.")

    save_settings({"youtube_client_id": cid, "youtube_client_secret": csec})

    code_box: dict[str, str] = {}
    done_ev = threading.Event()

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if "code" in qs:
                code_box["code"] = qs["code"][0]
                body = "<h2>Ket noi YouTube thanh cong! Ban co the dong tab nay va quay lai Studio Render Video AI.</h2>"
            else:
                err = html.escape(str(qs.get("error", ["unknown"])[0]))
                code_box["error"] = err
                body = f"<h2>Ket noi that bai: {err}</h2>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))
            done_ev.set()

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}"

    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()
    try:
        params = urllib.parse.urlencode(
            {
                "client_id": cid,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": YOUTUBE_SCOPES,
                "access_type": "offline",
                "prompt": "consent",
            }
        )
        webbrowser.open(f"{GOOGLE_AUTH_URL}?{params}")
        if not done_ev.wait(timeout=timeout_sec):
            raise YouTubeUploadError("Hết thời gian chờ đăng nhập Google (120s).")
        if "error" in code_box:
            raise YouTubeUploadError(f"Google OAuth error: {code_box['error']}")
        auth_code = code_box.get("code", "")
    finally:
        server.shutdown()
        server.server_close()

    resp = httpx.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": auth_code,
            "client_id": cid,
            "client_secret": csec,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=30.0,
    )
    if resp.status_code >= 400:
        raise YouTubeUploadError(f"Token exchange failed ({resp.status_code}): {resp.text[:300]}")
    tok_json = resp.json()
    tok_data = {
        "access_token": tok_json["access_token"],
        "refresh_token": tok_json.get("refresh_token", ""),
        "expires_at": time.time() + int(tok_json.get("expires_in", 3600)),
        "channel_title": "",
        "channel_id": "",
    }
    try:
        ch_resp = httpx.get(
            YT_CHANNELS_URL,
            params={"part": "snippet", "mine": "true"},
            headers={"Authorization": f"Bearer {tok_data['access_token']}"},
            timeout=15.0,
        )
        if ch_resp.status_code == 200:
            items = ch_resp.json().get("items") or []
            if items:
                tok_data["channel_id"] = items[0].get("id", "")
                tok_data["channel_title"] = (items[0].get("snippet") or {}).get("title", "")
    except Exception:
        pass

    _save_token(tok_data)
    return get_youtube_status()


def upload_video_to_youtube(
    *,
    video_path: Path,
    title: str,
    description: str,
    tags: list[str] | None = None,
    privacy_status: str = "private",
    publish_at_iso: str | None = None,
    thumbnail_path: Path | None = None,
    first_comment: str | None = None,
    category_id: str = "27",
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Resumable upload of MP4 to YouTube Data API v3 + optional schedule, thumbnail & first comment."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    s = load_settings()
    cid = str(s.get("youtube_client_id") or "").strip()
    csec = str(s.get("youtube_client_secret") or "").strip()
    if not cid or not csec:
        raise YouTubeUploadError("Chưa cấu hình YouTube Client ID / Secret trong Settings.")

    access_token = _refresh_access_token(cid, csec)

    # YouTube requires privacyStatus='private' when publishAt is specified
    eff_privacy = "private" if publish_at_iso else (privacy_status or "private")
    status_obj: dict[str, Any] = {
        "privacyStatus": eff_privacy,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at_iso:
        status_obj["publishAt"] = publish_at_iso

    metadata = {
        "snippet": {
            "title": (title or "Untitled Video")[:100],
            "description": (description or "")[:5000],
            "tags": [t.strip() for t in (tags or []) if t.strip()][:30],
            "categoryId": category_id,
        },
        "status": status_obj,
    }

    file_size = video_path.stat().st_size
    if on_progress:
        on_progress(5, "Initializing YouTube resumable upload...")

    init_resp = httpx.post(
        f"{YT_UPLOAD_URL}?uploadType=resumable&part=snippet,status",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=metadata,
        timeout=30.0,
    )
    if init_resp.status_code >= 400:
        raise YouTubeUploadError(f"Upload init failed ({init_resp.status_code}): {init_resp.text[:300]}")
    upload_url = init_resp.headers.get("Location")
    if not upload_url:
        raise YouTubeUploadError("YouTube did not return resumable upload Location header.")

    chunk_size = 8 * 1024 * 1024  # 8 MB
    uploaded = 0
    video_id = ""
    with video_path.open("rb") as f:
        while uploaded < file_size:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            end_byte = uploaded + len(chunk) - 1
            put_resp = httpx.put(
                upload_url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {uploaded}-{end_byte}/{file_size}",
                    "Content-Type": "video/mp4",
                },
                content=chunk,
                timeout=180.0,
            )
            if put_resp.status_code in (200, 201):
                video_id = str(put_resp.json().get("id") or "")
                uploaded = file_size
                break
            if put_resp.status_code == 308:
                uploaded += len(chunk)
                if on_progress:
                    pct = min(90, int(10 + 80 * uploaded / file_size))
                    on_progress(pct, f"Uploading ({pct}%)...")
                continue
            raise YouTubeUploadError(f"Chunk upload failed ({put_resp.status_code}): {put_resp.text[:300]}")

    if not video_id:
        raise YouTubeUploadError("Upload finished but YouTube returned no video ID.")

    thumb_uploaded = False
    if thumbnail_path and thumbnail_path.exists():
        if on_progress:
            on_progress(92, "Uploading custom thumbnail...")
        mime = "image/jpeg" if thumbnail_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
        t_resp = httpx.post(
            f"{YT_THUMB_URL}?videoId={video_id}",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": mime,
            },
            content=thumbnail_path.read_bytes(),
            timeout=60.0,
        )
        thumb_uploaded = t_resp.status_code < 400

    comment_posted = False
    if first_comment and first_comment.strip():
        if on_progress:
            on_progress(96, "Posting first creator comment...")
        c_resp = httpx.post(
            f"{YT_COMMENTS_URL}?part=snippet",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            json={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {
                        "snippet": {"textOriginal": first_comment.strip()}
                    },
                }
            },
            timeout=30.0,
        )
        comment_posted = c_resp.status_code < 400

    if on_progress:
        on_progress(100, f"Uploaded: https://youtu.be/{video_id}")

    return {
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "studio_url": f"https://studio.youtube.com/video/{video_id}/edit",
        "privacy_status": eff_privacy,
        "publish_at": publish_at_iso or "",
        "thumbnail_uploaded": thumb_uploaded,
        "comment_posted": comment_posted,
    }
