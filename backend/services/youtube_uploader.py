"""YouTube Data API v3 OAuth2 Loopback + Multi-Channel Resumable Upload Service."""

from __future__ import annotations

import hashlib
import html
import http.server
import json
import os
import re
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Callable

import httpx

from backend.config import DATA_DIR, load_settings, save_settings
from backend.services.browser_helper import open_url_in_preferred_browser

YOUTUBE_TOKEN_PATH = DATA_DIR / "youtube_token.json"
YOUTUBE_TOKENS_DIR = DATA_DIR / "youtube_tokens"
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
YT_CAPTIONS_URL = "https://www.googleapis.com/upload/youtube/v3/captions"
YT_COMMENTS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"
YT_CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
YT_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

YOUTUBE_LOCALIZATION_PRESETS: dict[str, list[str]] = {
    "high_rpm": ["en", "de", "fr", "es", "pt", "ja", "ko"],
    "global_15": ["en", "es", "pt", "fr", "de", "it", "vi", "id", "th", "ko", "hi", "ar", "tr", "ro", "fil"],
}

_LOCALIZATION_LANG_NAMES: dict[str, str] = {
    "en": "English",
    "es": "Spanish",
    "pt": "Portuguese (Brazil)",
    "fr": "French",
    "de": "German",
    "it": "Italian",
    "vi": "Vietnamese",
    "id": "Indonesian",
    "th": "Thai",
    "ko": "Korean",
    "ja": "Japanese",
    "hi": "Hindi",
    "ar": "Arabic",
    "tr": "Turkish",
    "ro": "Romanian",
    "fil": "Filipino (Tagalog)",
}


def generate_youtube_localizations(
    title: str,
    description: str,
    *,
    source_lang: str = "en",
    preset: str = "high_rpm",
    settings: dict[str, Any] | None = None,
    cache_path: Path | None = None,
) -> dict[str, dict[str, str]]:
    """Translate YouTube title & description into target markets via LLMRouter in 1 JSON call."""
    preset_key = (preset or "none").strip().lower()
    if preset_key not in YOUTUBE_LOCALIZATION_PRESETS:
        return {}

    src = (source_lang or "en").strip().lower().split("-")[0]
    target_langs = [code for code in YOUTUBE_LOCALIZATION_PRESETS[preset_key] if code != src]
    if not target_langs:
        return {}

    clean_title = (title or "").strip()[:100]
    clean_desc = (description or "").strip()[:5000]
    if not clean_title:
        return {}

    cache_sig = hashlib.sha256(
        f"{preset_key}|{src}|{clean_title}|{clean_desc}".encode("utf-8", errors="ignore")
    ).hexdigest()[:16]

    if cache_path and cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict):
                if cached.get("signature") == cache_sig:
                    locs = cached.get("localizations")
                    if isinstance(locs, dict) and locs:
                        return locs
                # Also accept pre-generated flat {lang_code: {"title": ..., "description": ...}} files
                flat_locs = {
                    k.strip().lower(): {
                        "title": str(v.get("title") or "").strip()[:100],
                        "description": str(v.get("description") or clean_desc).strip()[:5000],
                    }
                    for k, v in cached.items()
                    if isinstance(v, dict) and str(v.get("title") or "").strip() and k.strip().lower() != src
                }
                if flat_locs:
                    return flat_locs
        except Exception:
            pass

    from backend.services.llm_router import LLMRouter

    cfg = settings if settings is not None else load_settings()
    router = LLMRouter(cfg)
    lang_spec = ", ".join(f'"{c}" ({_LOCALIZATION_LANG_NAMES.get(c, c)})' for c in target_langs)
    prompt = (
        "You are a viral YouTube localization editor.\n"
        f"Translate the YouTube video TITLE and DESCRIPTION from `{src}` into these exact language codes:\n"
        f"{lang_spec}\n\n"
        "STRICT RULES:\n"
        "1. Keep titles punchy, natural, and click-worthy for native speakers (max 95 characters each, NEVER exceed 100 chars).\n"
        "2. Preserve all chapter timestamps (e.g. `00:00`, `02:15`) and line breaks in the description, translating only the text around them.\n"
        "3. Translate/adapt hashtags naturally without spaces inside any hashtag. Use ZERO emojis.\n"
        "4. Output ONLY a valid JSON object mapping each target language code to `{\"title\": \"...\", \"description\": \"...\"}`.\n\n"
        f"SOURCE TITLE ({src}):\n{clean_title}\n\n"
        f"SOURCE DESCRIPTION ({src}):\n{clean_desc}\n"
    )
    raw = router.generate_json(
        "seo_optimizer",
        prompt,
        system_instruction="Return strict JSON mapping ISO language codes to {\"title\": string, \"description\": string}.",
        temperature=0.35,
    )
    out: dict[str, dict[str, str]] = {}
    if isinstance(raw, dict):
        src_map = raw.get("localizations") if isinstance(raw.get("localizations"), dict) else raw
        for code in target_langs:
            entry = src_map.get(code)
            if not isinstance(entry, dict):
                continue
            t_loc = str(entry.get("title") or "").strip()[:100]
            d_loc = str(entry.get("description") or clean_desc).strip()[:5000]
            if t_loc:
                out[code] = {"title": t_loc, "description": d_loc}

    if out and cache_path:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps(
                    {
                        "signature": cache_sig,
                        "preset": preset_key,
                        "source_lang": src,
                        "localizations": out,
                    },
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass
    return out


class YouTubeUploadError(RuntimeError):
    """Raised when YouTube OAuth2 or upload fails."""


def _safe_account_id(account_id: str | None) -> str:
    raw = (account_id or "").strip()
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", raw)
    return cleaned or "default"


def _token_path_for(account_id: str | None) -> Path:
    if not account_id or account_id == "default":
        per_acc = YOUTUBE_TOKENS_DIR / "default.json"
        if per_acc.exists():
            return per_acc
        return YOUTUBE_TOKEN_PATH
    return YOUTUBE_TOKENS_DIR / f"{_safe_account_id(account_id)}.json"


def _load_token(account_id: str | None = None) -> dict[str, Any]:
    path = _token_path_for(account_id)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_token(data: dict[str, Any], account_id: str | None = None) -> None:
    if not account_id or account_id == "default":
        path = YOUTUBE_TOKEN_PATH
    else:
        path = YOUTUBE_TOKENS_DIR / f"{_safe_account_id(account_id)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _get_configured_channels(settings: dict[str, Any] | None = None) -> list[dict[str, str]]:
    s = settings if settings is not None else load_settings()
    raw_list = s.get("youtube_channels")
    channels: list[dict[str, str]] = []
    if isinstance(raw_list, list):
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            cid = str(item.get("client_id") or "").strip()
            csec = str(item.get("client_secret") or "").strip()
            acc_id = _safe_account_id(str(item.get("id") or ""))
            name = str(item.get("name") or "").strip() or f"Channel {len(channels) + 1}"
            channels.append(
                {
                    "id": acc_id,
                    "name": name,
                    "client_id": cid,
                    "client_secret": csec,
                }
            )
    # Backward compatibility: migrate legacy single-channel settings into virtual "default"
    if not channels:
        leg_cid = str(s.get("youtube_client_id") or "").strip()
        leg_csec = str(s.get("youtube_client_secret") or "").strip()
        leg_tok = _load_token("default")
        if leg_cid or leg_csec or leg_tok:
            channels.append(
                {
                    "id": "default",
                    "name": str(leg_tok.get("channel_title") or "Kênh mặc định"),
                    "client_id": leg_cid,
                    "client_secret": leg_csec,
                }
            )
    return channels


def save_youtube_channel(
    *,
    name: str,
    client_id: str,
    client_secret: str,
    account_id: str | None = None,
) -> dict[str, Any]:
    """Create or update a YouTube channel credential entry in settings."""
    s = load_settings()
    channels = _get_configured_channels(s)
    acc_id = _safe_account_id(account_id) if account_id else f"ch_{uuid.uuid4().hex[:10]}"
    clean_name = (name or "").strip() or "YouTube Channel"
    cid = (client_id or "").strip()
    csec = (client_secret or "").strip()

    updated = False
    for ch in channels:
        if ch["id"] == acc_id:
            ch["name"] = clean_name
            ch["client_id"] = cid
            ch["client_secret"] = csec
            updated = True
            break
    if not updated:
        channels.append(
            {
                "id": acc_id,
                "name": clean_name,
                "client_id": cid,
                "client_secret": csec,
            }
        )
    save_settings({"youtube_channels": channels})
    return {"id": acc_id, "name": clean_name, "status": get_youtube_status()}


def delete_youtube_channel(account_id: str) -> dict[str, Any]:
    """Delete a YouTube channel entry and remove its saved OAuth token."""
    acc_id = _safe_account_id(account_id)
    disconnect_youtube(acc_id)
    s = load_settings()
    channels = [ch for ch in _get_configured_channels(s) if ch["id"] != acc_id]
    patch: dict[str, Any] = {"youtube_channels": channels}
    if acc_id == "default":
        patch["youtube_client_id"] = ""
        patch["youtube_client_secret"] = ""
    save_settings(patch)
    return get_youtube_status()


def disconnect_youtube(account_id: str | None = None) -> None:
    if account_id:
        p = _token_path_for(account_id)
        if p.exists():
            p.unlink(missing_ok=True)
        return
    if YOUTUBE_TOKEN_PATH.exists():
        YOUTUBE_TOKEN_PATH.unlink(missing_ok=True)
    if YOUTUBE_TOKENS_DIR.exists():
        for f in YOUTUBE_TOKENS_DIR.glob("*.json"):
            f.unlink(missing_ok=True)


def get_youtube_status() -> dict[str, Any]:
    s = load_settings()
    channels = _get_configured_channels(s)
    accounts: list[dict[str, Any]] = []
    for ch in channels:
        tok = _load_token(ch["id"])
        has_creds = bool(ch["client_id"] and ch["client_secret"])
        connected = bool(tok.get("refresh_token") or tok.get("access_token"))
        accounts.append(
            {
                "id": ch["id"],
                "name": ch["name"],
                "client_id": ch["client_id"],
                "client_secret": ch["client_secret"],
                "has_client_creds": has_creds,
                "connected": connected,
                "channel_title": tok.get("channel_title") or "",
                "channel_id": tok.get("channel_id") or "",
            }
        )

    primary = next((a for a in accounts if a["connected"]), accounts[0] if accounts else None)
    return {
        "accounts": accounts,
        "has_client_creds": bool(primary["has_client_creds"]) if primary else False,
        "connected": any(a["connected"] for a in accounts),
        "channel_title": primary["channel_title"] if primary else "",
        "channel_id": primary["channel_id"] if primary else "",
    }


def _resolve_account(account_id: str | None = None) -> tuple[dict[str, str], dict[str, Any]]:
    s = load_settings()
    channels = _get_configured_channels(s)
    if not channels:
        raise YouTubeUploadError("Chưa cấu hình kênh YouTube nào trong Settings.")

    target: dict[str, str] | None = None
    if account_id:
        acc_id = _safe_account_id(account_id)
        target = next((c for c in channels if c["id"] == acc_id), None)
        if not target:
            raise YouTubeUploadError(f"Không tìm thấy cấu hình kênh YouTube '{account_id}'.")
    else:
        for c in channels:
            tok = _load_token(c["id"])
            if tok.get("refresh_token") or tok.get("access_token"):
                target = c
                break
        if target is None:
            target = channels[0]

    tok = _load_token(target["id"])
    return target, tok


def _refresh_access_token(client_id: str, client_secret: str, account_id: str | None = None) -> str:
    tok = _load_token(account_id)
    access = str(tok.get("access_token") or "")
    expires_at = float(tok.get("expires_at") or 0)
    if access and time.time() < expires_at - 60:
        return access

    refresh = str(tok.get("refresh_token") or "")
    if not refresh:
        raise YouTubeUploadError("Kênh YouTube này chưa được kết nối. Vui lòng bấm 'Kết nối' trong Settings.")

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
    _save_token(tok, account_id)
    return tok["access_token"]


def start_youtube_oauth_flow(
    client_id: str,
    client_secret: str,
    *,
    account_id: str | None = None,
    name: str = "",
    timeout_sec: int = 180,
) -> dict[str, Any]:
    """Open browser OAuth2 consent flow, capture code via local loopback server, and save token."""
    cid = (client_id or "").strip()
    csec = (client_secret or "").strip()
    if not cid or not csec:
        raise YouTubeUploadError("Vui lòng nhập đầy đủ YouTube OAuth Client ID và Client Secret.")

    saved = save_youtube_channel(
        account_id=account_id,
        name=name or "YouTube Channel",
        client_id=cid,
        client_secret=csec,
    )
    resolved_id = saved["id"]

    code_box: dict[str, str] = {}
    done_ev = threading.Event()

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            qs = urllib.parse.parse_qs(parsed.query)
            if "code" in qs:
                code_box["code"] = qs["code"][0]
                body = "<h2>Ket noi YouTube thanh cong! Ban co the dong tab nay va quay lai Studio Render Video AI.</h2>"
                should_finish = True
            elif "error" in qs:
                err = html.escape(str(qs.get("error", ["unknown"])[0]))
                code_box["error"] = err
                body = f"<h2>Ket noi that bai: {err}</h2>"
                should_finish = True
            else:
                body = "<h2>Dang cho xac nhan OAuth...</h2>"
                should_finish = False
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))
            if should_finish:
                done_ev.set()

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    redirect_uri = f"http://localhost:{port}/"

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
        open_url_in_preferred_browser(f"{GOOGLE_AUTH_URL}?{params}")
        if not done_ev.wait(timeout=timeout_sec):
            raise YouTubeUploadError("Hết thời gian chờ đăng nhập Google (180s). Hãy bấm Tiếp tục trên trình duyệt để hoàn tất.")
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

    _save_token(tok_data, resolved_id)
    return get_youtube_status()


def _trim_tags(tags: list[str] | None, max_total_chars: int = 460) -> list[str]:
    """Sanitize and trim tags to YouTube Data API v3 limits (<= 500 chars including quotes on multi-word tags)."""
    out: list[str] = []
    seen: set[str] = set()
    total = 0
    for raw in tags or []:
        t = re.sub(r'[<>"\'#]+', "", str(raw or ""))
        t = re.sub(r"\s+", " ", t).strip()
        if not t or len(t) > 100:
            continue
        key = t.lower()
        if key in seen:
            continue
        # YouTube counts enclosing quotes (+2) for any multi-word tag containing spaces
        yt_len = len(t) + (2 if " " in t else 0)
        cost = yt_len + (1 if out else 0)
        if total + cost > max_total_chars:
            break
        seen.add(key)
        out.append(t)
        total += cost
        if len(out) >= 30:
            break
    return out


def upload_caption_to_youtube(
    *,
    video_id: str,
    caption_path: Path,
    language: str = "en",
    name: str | None = None,
    account_id: str | None = None,
) -> bool:
    """Upload an .srt subtitle track to a YouTube video via Captions API."""
    if not caption_path.exists():
        return False
    account, _ = _resolve_account(account_id)
    access_token = _refresh_access_token(account["client_id"], account["client_secret"], account["id"])

    lang_code = (language or "en").strip().lower()
    # Keep track name empty ("") so YouTube treats it as the primary default subtitle track
    # for `lang_code` instead of creating a secondary "Tiếng Việt - Tiếng Việt" track alongside ASR.
    track_name = name if name is not None else ""
    snippet_json = json.dumps(
        {
            "snippet": {
                "videoId": video_id,
                "language": lang_code,
                "name": track_name,
                "isDraft": False,
            }
        },
        ensure_ascii=False,
    ).encode("utf-8")
    srt_bytes = caption_path.read_bytes()

    boundary = "studio_srt_boundary_987654"
    body = (
        f"--{boundary}\r\n"
        f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
    ).encode("utf-8") + snippet_json + (
        f"\r\n--{boundary}\r\n"
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + srt_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    resp = httpx.post(
        f"{YT_CAPTIONS_URL}?uploadType=multipart&part=snippet",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
        content=body,
        timeout=60.0,
    )
    return resp.status_code < 400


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
    account_id: str | None = None,
    default_language: str | None = None,
    location_description: str | None = None,
    location_coords: tuple[float, float] | None = None,
    caption_path: Path | None = None,
    caption_language: str | None = None,
    public_stats_viewable: bool = False,
    localizations: dict[str, dict[str, str]] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Resumable upload of MP4 to YouTube Data API v3 for a specific channel account."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    account, tok = _resolve_account(account_id)
    cid = account["client_id"]
    csec = account["client_secret"]
    if not cid or not csec:
        raise YouTubeUploadError(f"Kênh '{account['name']}' chưa có Client ID / Secret trong Settings.")

    access_token = _refresh_access_token(cid, csec, account["id"])

    # YouTube requires privacyStatus='private' when publishAt is specified
    eff_privacy = "private" if publish_at_iso else (privacy_status or "private")
    status_obj: dict[str, Any] = {
        "privacyStatus": eff_privacy,
        "selfDeclaredMadeForKids": False,
        "publicStatsViewable": bool(public_stats_viewable),
    }
    if publish_at_iso:
        status_obj["publishAt"] = publish_at_iso

    snippet_obj: dict[str, Any] = {
        "title": (title or "Untitled Video")[:100],
        "description": (description or "")[:5000],
        "tags": _trim_tags(tags),
        "categoryId": category_id,
    }
    if default_language:
        snippet_obj["defaultLanguage"] = default_language
        snippet_obj["defaultAudioLanguage"] = default_language

    metadata: dict[str, Any] = {
        "snippet": snippet_obj,
        "status": status_obj,
    }
    parts = ["snippet", "status"]
    if location_description or location_coords:
        rec_obj: dict[str, Any] = {}
        if location_description:
            rec_obj["locationDescription"] = location_description
        if location_coords:
            rec_obj["location"] = {
                "latitude": float(location_coords[0]),
                "longitude": float(location_coords[1]),
            }
        metadata["recordingDetails"] = rec_obj
        parts.append("recordingDetails")

    clean_locs: dict[str, dict[str, str]] = {}
    if localizations:
        src_base = (default_language or "en").strip().lower().split("-")[0]
        for code, val in localizations.items():
            c_norm = str(code or "").strip().lower()
            if not c_norm or c_norm == src_base or not isinstance(val, dict):
                continue
            loc_title = str(val.get("title") or "").strip()[:100]
            loc_desc = str(val.get("description") or "").strip()[:5000]
            if loc_title:
                clean_locs[c_norm] = {"title": loc_title, "description": loc_desc}
        if clean_locs:
            if not snippet_obj.get("defaultLanguage"):
                snippet_obj["defaultLanguage"] = src_base
                snippet_obj["defaultAudioLanguage"] = src_base
            metadata["localizations"] = clean_locs
            parts.append("localizations")

    file_size = video_path.stat().st_size
    if on_progress:
        on_progress(5, f"Initializing upload to {account['name']}...")

    init_resp = httpx.post(
        f"{YT_UPLOAD_URL}?uploadType=resumable&part={','.join(parts)}",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=metadata,
        timeout=30.0,
    )
    if init_resp.status_code == 400 and "invalidTags" in init_resp.text:
        # Fallback: retry with stricter tag cap (or drop tags if still rejected)
        metadata["snippet"]["tags"] = _trim_tags(tags, max_total_chars=300)
        init_resp = httpx.post(
            f"{YT_UPLOAD_URL}?uploadType=resumable&part={','.join(parts)}",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(file_size),
                "X-Upload-Content-Type": "video/mp4",
            },
            json=metadata,
            timeout=30.0,
        )
        if init_resp.status_code == 400 and "invalidTags" in init_resp.text:
            metadata["snippet"].pop("tags", None)
            init_resp = httpx.post(
                f"{YT_UPLOAD_URL}?uploadType=resumable&part={','.join(parts)}",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json; charset=UTF-8",
                    "X-Upload-Content-Length": str(file_size),
                    "X-Upload-Content-Type": "video/mp4",
                },
                json=metadata,
                timeout=30.0,
            )
    if (
        init_resp.status_code == 400
        and "localizations" in parts
        and any(k in init_resp.text.lower() for k in ("localization", "invalidlanguage", "defaultlanguage"))
    ):
        metadata.pop("localizations", None)
        parts = [p for p in parts if p != "localizations"]
        clean_locs = {}
        init_resp = httpx.post(
            f"{YT_UPLOAD_URL}?uploadType=resumable&part={','.join(parts)}",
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

    caption_uploaded = False
    if caption_path and caption_path.exists():
        if on_progress:
            on_progress(94, "Uploading subtitle (.srt)...")
        try:
            caption_uploaded = upload_caption_to_youtube(
                video_id=video_id,
                caption_path=caption_path,
                language=caption_language or default_language or "en",
                account_id=account["id"],
            )
        except Exception:
            caption_uploaded = False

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
        "caption_uploaded": caption_uploaded,
        "comment_posted": comment_posted,
        "account_id": account["id"],
        "account_name": account["name"],
        "channel_title": tok.get("channel_title") or "",
        "localized_languages": sorted(clean_locs.keys()),
    }


def update_video_localizations(
    video_id: str,
    localizations: dict[str, dict[str, str]],
    *,
    default_language: str = "en",
    account_id: str | None = None,
) -> dict[str, Any]:
    """Attach or update multi-language title/description localizations on an already-uploaded video."""
    if not video_id or not localizations:
        return {"video_id": video_id, "updated": False, "localized_languages": []}

    account, _ = _resolve_account(account_id)
    access_token = _refresh_access_token(account["client_id"], account["client_secret"], account["id"])
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json; charset=UTF-8"}

    get_resp = httpx.get(
        f"{YT_VIDEOS_URL}?part=snippet,localizations&id={video_id}",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30.0,
    )
    if get_resp.status_code >= 400:
        raise YouTubeUploadError(f"Failed to fetch video snippet ({get_resp.status_code}): {get_resp.text[:300]}")
    items = get_resp.json().get("items") or []
    if not items:
        raise YouTubeUploadError(f"Video not found on YouTube: {video_id}")

    snippet = items[0].get("snippet") or {}
    src_base = (default_language or snippet.get("defaultLanguage") or "en").strip().lower().split("-")[0]
    snippet["defaultLanguage"] = src_base
    if not snippet.get("defaultAudioLanguage"):
        snippet["defaultAudioLanguage"] = src_base

    clean_locs: dict[str, dict[str, str]] = {}
    for code, val in localizations.items():
        c_norm = str(code or "").strip().lower()
        if not c_norm or c_norm == src_base or not isinstance(val, dict):
            continue
        loc_title = str(val.get("title") or "").strip()[:100]
        loc_desc = str(val.get("description") or "").strip()[:5000]
        if loc_title:
            clean_locs[c_norm] = {"title": loc_title, "description": loc_desc}

    put_resp = httpx.put(
        f"{YT_VIDEOS_URL}?part=snippet,localizations",
        headers=headers,
        json={"id": video_id, "snippet": snippet, "localizations": clean_locs},
        timeout=30.0,
    )
    if put_resp.status_code >= 400:
        raise YouTubeUploadError(f"Failed to update localizations ({put_resp.status_code}): {put_resp.text[:300]}")
    return {
        "video_id": video_id,
        "updated": True,
        "localized_languages": sorted(clean_locs.keys()),
    }


def sync_all_youtube_stats(projects_dir: Path) -> dict[str, Any]:
    """Fetch live viewCount/likeCount/privacyStatus for all uploaded videos into youtube_upload_result.json."""
    from datetime import datetime, timezone

    # Group video_ids by account_id
    records_to_update: list[tuple[Path, dict[str, Any], str, str, str]] = []
    by_account: dict[str, set[str]] = {}
    for pdir in sorted(p for p in projects_dir.iterdir() if p.is_dir()):
        rec_path = pdir / "out" / "youtube_upload_result.json"
        if not rec_path.is_file():
            continue
        try:
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        for kind in ("main", "short"):
            item = rec.get(kind)
            if not isinstance(item, dict):
                continue
            vid = str(item.get("video_id") or "").strip()
            acc_id = str(item.get("account_id") or "").strip()
            if vid:
                records_to_update.append((rec_path, rec, kind, vid, acc_id))
                by_account.setdefault(acc_id, set()).add(vid)

    if not records_to_update:
        return {"ok": True, "updated_videos": 0, "total_views": 0}

    stats_by_vid: dict[str, dict[str, Any]] = {}
    for acc_id, vids in by_account.items():
        try:
            account, _ = _resolve_account(acc_id or None)
            cid = (account.get("client_id") or "").strip()
            csec = (account.get("client_secret") or "").strip()
            if not cid or not csec:
                continue
            token = _refresh_access_token(cid, csec, account["id"])
        except Exception:
            continue
        vid_list = sorted(vids)
        for start in range(0, len(vid_list), 45):
            batch = vid_list[start : start + 45]
            resp = httpx.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "statistics,status", "id": ",".join(batch)},
                headers={"Authorization": f"Bearer {token}"},
                timeout=30.0,
            )
            if resp.status_code >= 400:
                continue
            for item in resp.json().get("items") or []:
                st = item.get("statistics") or {}
                su = item.get("status") or {}
                stats_by_vid[str(item.get("id") or "")] = {
                    "views": int(st.get("viewCount") or 0),
                    "likes": int(st.get("likeCount") or 0),
                    "comments": int(st.get("commentCount") or 0),
                    "privacy_status": str(su.get("privacyStatus") or ""),
                    "publish_at": str(su.get("publishAt") or ""),
                }

    now_iso = datetime.now(timezone.utc).isoformat()
    touched_files: dict[Path, dict[str, Any]] = {}
    updated_count = 0
    total_views = 0
    for rec_path, rec, kind, vid, _ in records_to_update:
        info = stats_by_vid.get(vid)
        if not info:
            continue
        item = rec[kind]
        item["views"] = info["views"]
        item["likes"] = info["likes"]
        item["comments"] = info["comments"]
        if info["privacy_status"]:
            item["privacy_status"] = info["privacy_status"]
        if info["publish_at"]:
            item["publish_at"] = info["publish_at"]
        item["stats_updated_at"] = now_iso
        touched_files[rec_path] = rec
        updated_count += 1
        total_views += info["views"]

    for rec_path, rec in touched_files.items():
        rec_path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")

    return {"ok": True, "updated_videos": updated_count, "total_views": total_views}
