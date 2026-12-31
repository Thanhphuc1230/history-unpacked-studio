"""FastAPI backend + pywebview lightweight native Windows desktop launcher."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import (
    APP_ROOT,
    get_channel_profiles,
    get_gemini_api_keys,
    get_projects_dir,
    list_prompt_profiles,
    load_completed_topics,
    load_settings,
    record_completed_topic,
    save_prompt_profile,
    save_settings,
)
from backend.engine_runner import install_windows_no_window_patch
from backend.models import (
    PIPELINE_STEPS,
    ApplyHookRequest,
    CreateProjectRequest,
    YouTubeRemixAnalyzeRequest,
    GenerateTopicsRequest,
    ImportFlowImagesRequest,
    MergeSupplementRequest,
    PolishScriptRequest,
    PreviewVoiceRequest,
    RunPipelineRequest,
    SaveProfileRequest,
    SaveScriptRequest,
    AddRuleRequest,
    ProfileMemoryUpdateRequest,
    SetProjectStatusRequest,
    SetPublishChecklistRequest,
    SetUploadedRequest,
    StepStatus,
    TestKeyRequest,
    OpenUrlRequest,
    CategoryCreateRequest,
    SetProjectCategoryRequest,
    SeriesImportRequest,
    FlowOpenProfileRequest,
    FlowStartAutoRequest,
    SeriesGenerateBibleRequest,
    SeriesGenerateEpisodesRequest,
    YouTubeChannelSaveRequest,
    YouTubeConnectRequest,
    YouTubeDisconnectRequest,
    YouTubeUploadRequest,
)
from backend.pipeline.orchestrator import orchestrator
from backend.pipeline.step_audit_meta import generate_pinned_comments_for_project, recommend_best_thumbnail
from backend.pipeline.step_script import generate_optimized_script
from backend.pipeline.step_script_qa import apply_rewritten_opening, run_script_qa_gate
from backend.pipeline.step_shorts import generate_tiktok_full_video
from backend.pipeline.step_topics import generate_topic_ideas
from backend.services.llm_router import test_provider_key
from backend.services.sheets_sync import (
    SheetsSyncError,
    last_sync_result,
    resolve_key_path,
    service_account_email,
    sync_projects_to_sheet,
    trigger_background_sync,
)
from backend.providers.cloudflare_images import (
    CloudflareImageError,
    fill_missing_images_cloudflare,
    get_cloudflare_pool_status,
    get_in_app_image_job,
    reset_cloudflare_limits,
    start_in_app_image_job,
    test_cloudflare_credentials,
)
from backend.services.project_archive import backup_and_cleanup_projects
from backend.services.youtube_uploader import sync_all_youtube_stats
from backend.services.series_importer import import_series_episodes
from backend.services.series_studio import (
    AVAILABLE_CHARACTER_VOICES,
    generate_and_create_series_episodes,
    generate_series_bible_with_ai,
    list_series_bibles,
    save_series_bible,
)
from backend.services.browser_helper import (
    discover_browser_profiles,
    open_url_in_browser_profile,
    open_url_in_preferred_browser,
)
from backend.services.character_cast import (
    _detect_series_name,
    extract_episode_characters,
    get_character_ref_image_path,
    get_scene_character_refs,
    save_character_ref_image,
    save_episode_characters,
    validate_3d_cast_ready,
)
from backend.services.youtube_uploader import (
    YOUTUBE_LOCALIZATION_PRESETS,
    delete_youtube_channel,
    disconnect_youtube,
    generate_youtube_localizations,
    get_youtube_status,
    save_youtube_channel,
    start_youtube_oauth_flow,
    upload_video_to_youtube,
)
from backend.providers.ai_cache import ai_cache
from backend.providers.channel_memory import (
    add_learned_rule,
    load_channel_memory,
    load_profile_memory,
    remove_learned_rule,
    save_profile_memory,
)
from backend.providers.edge_tts_pro import synthesize_dynamic_edge_tts
from backend.providers.gemini_client import GeminiClient
from backend.providers.kokoro_tts import DEFAULT_KOKORO_VOICE, synthesize_kokoro_tts
from backend.providers.vieneu_tts import DEFAULT_VIENEU_VOICE, synthesize_vieneu_tts
from backend.providers.image_flow_bridge import (
    analyze_missing_images,
    export_missing_prompts,
    import_flow_images,
    merge_supplement_folder,
    scan_flow_folder,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    orchestrator.bind_event_loop(asyncio.get_running_loop())
    yield


app = FastAPI(title="Studio Render Video AI", version="1.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {
        "ok": True,
        "projects_dir": str(get_projects_dir()),
        "standalone": True,
        "steps": PIPELINE_STEPS,
    }


@app.get("/api/ai/stats")
def api_ai_stats() -> dict[str, Any]:
    return {
        "cache": ai_cache.stats(),
        "memory": load_channel_memory(),
    }


@app.post("/api/ai/cache/clear")
def api_clear_ai_cache() -> dict[str, Any]:
    cleared = ai_cache.clear()
    return {"cleared_entries": cleared}


@app.get("/api/settings")
def api_get_settings() -> dict[str, Any]:
    return load_settings()


@app.put("/api/settings")
def api_update_settings(payload: dict[str, Any]) -> dict[str, Any]:
    return save_settings(payload)


@app.get("/api/hot-notes")
def api_get_hot_notes() -> dict[str, Any]:
    s = load_settings()
    return {"hot_notes": str(s.get("hot_notes") or "")}


@app.put("/api/hot-notes")
def api_save_hot_notes(payload: dict[str, Any]) -> dict[str, Any]:
    notes = str(payload.get("hot_notes") or "")
    save_settings({"hot_notes": notes})
    return {"ok": True, "hot_notes": notes}


@app.post("/api/settings/test-key")
async def api_test_key(req: TestKeyRequest) -> dict[str, Any]:
    return await test_provider_key(
        req.provider,
        req.api_key,
        model=req.model,
        base_url=req.base_url,
    )


@app.post("/api/open-url")
def api_open_url(req: OpenUrlRequest) -> dict[str, Any]:
    url = (req.url or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(status_code=400, detail="Only http/https URLs are allowed.")
    return open_url_in_preferred_browser(url)


_flow_bridge_job: dict[str, Any] = {"status": "idle"}
_last_extension_ping_ts: float = 0.0
_flow_log_lock = threading.Lock()


def _flow_log_path() -> Path:
    from backend.config import get_user_data_dir

    p = get_user_data_dir() / "flow_bridge.log"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _append_flow_log(level: str, step: str, message: str, detail: str = "") -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] [{level.upper()}] [{step}] {message}" + (f" | {detail}" if detail else "")
    with _flow_log_lock:
        try:
            lp = _flow_log_path()
            if lp.exists() and lp.stat().st_size > 512_000:
                tail = lp.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
                lp.write_text("\n".join(tail) + "\n", encoding="utf-8")
            with lp.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass


@app.post("/api/flow/log")
def api_flow_post_log(payload: dict[str, Any]) -> dict[str, Any]:
    level = str(payload.get("level") or "INFO")
    step = str(payload.get("step") or "ext")
    msg = str(payload.get("message") or "")
    detail = str(payload.get("detail") or "")
    _append_flow_log(level, step, msg, detail)
    if _flow_bridge_job.get("status") == "running" and msg:
        _flow_bridge_job["last_log"] = f"[{step}] {msg}"
    return {"ok": True}


@app.get("/api/flow/logs")
def api_flow_get_logs(tail: int = 80) -> dict[str, Any]:
    lp = _flow_log_path()
    lines: list[str] = []
    if lp.exists():
        try:
            lines = lp.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, min(tail, 500)):]
        except Exception:
            lines = []
    return {"log_file": str(lp), "lines": lines}


@app.get("/api/flow/extension-version")
def api_flow_extension_version() -> dict[str, Any]:
    global _last_extension_ping_ts
    _last_extension_ping_ts = time.time()
    ext_dir = Path(r"D:\youtube-claude\image_flow")
    latest_mtime = 0
    if ext_dir.is_dir():
        for fname in ("manifest.json", "background.js", "content.js", "sidepanel.js", "sidepanel.html"):
            fpath = ext_dir / fname
            if fpath.is_file():
                latest_mtime = max(latest_mtime, int(fpath.stat().st_mtime))
    return {"version": str(latest_mtime)}


@app.get("/api/flow/profiles")
def api_flow_profiles(browser: str = "chrome") -> list[dict[str, str]]:
    return discover_browser_profiles(browser)


@app.post("/api/flow/open-profile")
def api_flow_open_profile(req: FlowOpenProfileRequest) -> dict[str, Any]:
    s = load_settings()
    target_url = (req.url or "").strip() or str(s.get("flow_url") or "https://labs.google/fx/tools/flow")
    return open_url_in_browser_profile(target_url, browser=req.browser, profile_dir=req.profile_dir)


@app.get("/api/flow/pending-job")
def api_flow_pending_job(browser: str = "") -> dict[str, Any]:
    if browser and _flow_bridge_job.get("status") in ("pending", "switching"):
        target_browser = str((_flow_bridge_job.get("active_profile") or {}).get("browser") or "chrome").lower()
        if browser.strip().lower() != target_browser:
            return {"status": "idle", "ignored_browser": browser}
    return _flow_bridge_job


@app.post("/api/flow/stop")
def api_flow_stop() -> dict[str, Any]:
    global _flow_bridge_job
    prev_slug = (_flow_bridge_job or {}).get("slug", "")
    _flow_bridge_job = {
        "status": "stopped",
        "slug": prev_slug,
        "message": "Đã gửi lệnh dừng Google Flow!",
    }
    return _flow_bridge_job


@app.post("/api/flow/job-ack")
def api_flow_job_ack(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    if _flow_bridge_job.get("status") in ("pending", "switching"):
        _flow_bridge_job["status"] = "running"
        prof = _flow_bridge_job.get("active_profile") or {}
        _flow_bridge_job["message"] = f"Đang chạy trên {prof.get('name') or prof.get('profile_dir') or 'Chrome'}..."
    return {"ok": True, "job": _flow_bridge_job}


@app.post("/api/flow/report-limit")
def api_flow_report_limit(payload: dict[str, Any]) -> dict[str, Any]:
    global _flow_bridge_job
    remaining = payload.get("remaining_prompts") or []
    req_slug = str(payload.get("slug") or "").strip()
    active_status = str(_flow_bridge_job.get("status") or "idle")
    active_slug = str(_flow_bridge_job.get("slug") or "").strip()
    if active_status not in ("idle", "stopped", "done", "paused_limit") and active_slug and req_slug != active_slug:
        return {"switched": False, "ignored": True, "reason": "mismatched_or_manual_job"}
    slug_val = str(req_slug or active_slug or "")
    folder_val = str(payload.get("folder_name") or _flow_bridge_job.get("folder_name") or slug_val)
    cur_prof = payload.get("profile_dir") or (_flow_bridge_job.get("active_profile") or {}).get("profile_dir") or ""
    if active_status == "idle":
        _flow_bridge_job = {
            "slug": slug_val,
            "folder_name": folder_val,
            "prompts": remaining,
            "total": len(remaining),
            "limited_profiles": [],
            "auto_build": True,
        }
    limited = list(_flow_bridge_job.get("limited_profiles") or [])
    if cur_prof and cur_prof not in limited:
        limited.append(cur_prof)
    elif not cur_prof:
        # If manual run didn't know active profile_dir, skip the first enabled profile
        s0 = load_settings()
        accs0 = [a for a in (s0.get("flow_accounts") or []) if isinstance(a, dict) and a.get("enabled", True)]
        if accs0 and accs0[0].get("profile_dir") not in limited:
            limited.append(accs0[0]["profile_dir"])
    _flow_bridge_job["limited_profiles"] = limited
    err_detail = str(payload.get("error") or "").strip()
    if err_detail:
        _append_flow_log("ERROR", "report-limit", f"slug={slug_val} prof={cur_prof}", err_detail)
        print(f"[flow/report-limit] slug={slug_val} err={err_detail}", flush=True)
    # Auto-switching Google Chrome tabs/profiles on Flow limit is disabled:
    # opening a fresh Flow tab triggers Google Flow's onboarding overlay and stalls.
    if isinstance(remaining, list) and remaining:
        _flow_bridge_job["prompts"] = remaining
    _flow_bridge_job["status"] = "paused_limit"
    _flow_bridge_job["message"] = (
        f"Google Flow đã tạm dừng ({err_detail or 'chạm limit / lỗi'}). "
        "Đã tắt tự động chuyển tab/profile — bạn có thể xử lý thủ công hoặc bấm Chạy lại."
    )
    return {"switched": False, "auto_switch_disabled": True, "job": _flow_bridge_job}


@app.post("/api/flow/complete-job")
def api_flow_complete_job(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    req_slug = str((payload or {}).get("slug") or "").strip()
    active_status = str(_flow_bridge_job.get("status") or "idle")
    active_slug = str(_flow_bridge_job.get("slug") or "").strip()
    if active_status in ("pending", "running", "switching") and active_slug and req_slug != active_slug:
        return {"ok": False, "ignored": True, "reason": "mismatched_or_manual_job"}
    slug = str(req_slug or active_slug or "")
    _flow_bridge_job["status"] = "done"
    _flow_bridge_job["message"] = "Đã tải xong toàn bộ ảnh từ Google Flow!"
    if slug:
        try:
            api_sync_flow(slug, ImportFlowImagesRequest())
        except Exception:
            pass
    return {"ok": True, "job": _flow_bridge_job}


@app.get("/api/projects/{slug}/flow/auto-status")
def api_project_flow_auto_status(slug: str) -> dict[str, Any]:
    if _flow_bridge_job.get("slug") == slug:
        return _flow_bridge_job
    return {"status": "idle", "slug": slug}


@app.post("/api/projects/{slug}/flow/start-auto")
def api_project_flow_start_auto(slug: str, req: FlowStartAutoRequest | None = None) -> dict[str, Any]:
    global _flow_bridge_job
    state = orchestrator.load_state(slug)
    pdir = orchestrator.project_dir(slug)
    pr_files = sorted((pdir / "src").glob("image_prompts*.txt"))
    if not pr_files:
        raise HTTPException(status_code=400, detail="Chưa có file image_prompts_*.txt (cần chạy xong Stage 5 trước).")

    mode = (req.mode if req and req.mode else "images").lower()
    force_all = bool(req.force_all) if req else False
    parsed_prompts: list[dict[str, Any]] = []
    import re as _re

    if mode == "video_3d":
        plan_file = pdir / "src" / "scene_render_plan.json"
        if not plan_file.exists():
            raise HTTPException(status_code=400, detail="Chưa có file scene_render_plan.json (chạy Stage 5 cho 3D trước).")
        plan_data = json.loads(plan_file.read_text(encoding="utf-8"))
        # Map each scene serial -> clean keyframe image so image_flow attaches the exact Chinese 3D MetaHuman face
        kf_by_seq: dict[int, Path] = {}
        for kf_dir in (pdir / "src" / "image_clean", pdir / "src" / "image"):
            if kf_dir.is_dir():
                for kf in sorted(kf_dir.iterdir()):
                    if kf.is_file() and kf.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                        m_seq = _re.match(r"^(\d{3,})[-_]", kf.name)
                        if m_seq:
                            sq = int(m_seq.group(1))
                            if sq not in kf_by_seq:
                                kf_by_seq[sq] = kf
        for sc in plan_data.get("scenes") or []:
            if sc.get("mode") == "VIDEO_3D" and sc.get("video_motion_prompt"):
                sq = int(sc["seq"])
                kf = kf_by_seq.get(sq)
                item_obj: dict[str, Any] = {
                    "serial": sq,
                    "prompt": str(sc["video_motion_prompt"]).strip(),
                    "kind": "video_3d",
                    "slot_prefix": str(sc.get("slot_prefix") or f"{sq:03d}"),
                }
                if kf is not None:
                    item_obj["image_url"] = f"/api/projects/{slug}/media/image/{kf.name}"
                    item_obj["image_name"] = kf.name
                    item_obj["image_path"] = str(kf.resolve())
                parsed_prompts.append(item_obj)
        if not parsed_prompts:
            raise HTTPException(status_code=400, detail="Không có cảnh VIDEO_3D nào trong scene_render_plan.json.")
    else:
        is_3d_project = getattr(state, "visual_style", "2d_doodle") == "3d_animation" or (pdir / "src" / "series_scenes.json").exists()
        if is_3d_project:
            readiness = validate_3d_cast_ready(pdir, slug, category=state.category, language=state.language)
            if not readiness["ready"]:
                raise HTTPException(status_code=400, detail=readiness["summary"])
        raw_text = pr_files[0].read_text(encoding="utf-8")
        scene_num = 0
        for line in raw_text.splitlines():
            line_s = line.strip()
            if not line_s:
                continue
            m_thumb = _re.match(r"^\[(THUMB\d{2})\]\s*(.+)$", line_s, flags=_re.IGNORECASE)
            if m_thumb:
                parsed_prompts.append({"serial": m_thumb.group(1).upper(), "prompt": m_thumb.group(2).strip()})
                continue
            m = _re.match(r"^\[(\d{2}):(\d{2})\]\s*(.+)$", line_s)
            if m:
                scene_num += 1
                p_text = m.group(3).strip()
                item_dict: dict[str, Any] = {"serial": scene_num, "prompt": p_text}
                if is_3d_project:
                    refs = get_scene_character_refs(pdir, slug, p_text, category=state.category, language=state.language)
                    if refs:
                        item_dict["ref_images"] = refs
                parsed_prompts.append(item_dict)
        if not parsed_prompts:
            raise HTTPException(status_code=400, detail="Không tìm thấy prompt ảnh nào trong file image_prompts.")

    # Filter out prompts whose serial or THUMBxx already exists in Downloads/<folder>, src/image/, or src/thumbnails/
    existing_serials: set[str] = set()
    img_dir = pdir / "src" / "image"
    thumb_dir = pdir / "src" / "thumbnails"
    dl_dir = Path(load_settings().get("flow_downloads_dir") or (Path.home() / "Downloads")) / (state.flow_folder_name or slug)
    if not force_all:
        for folder in (img_dir, dl_dir, thumb_dir):
            if folder.exists():
                for f in folder.iterdir():
                    if f.is_file():
                        if mode == "video_3d":
                            if f.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}:
                                sm = _re.match(r"^(\d{3,})[-_]", f.name)
                                if sm:
                                    existing_serials.add(str(int(sm.group(1))))
                            continue
                        tm = _re.search(r"(THUMB\d{2})", f.name, flags=_re.IGNORECASE)
                        if tm:
                            existing_serials.add(tm.group(1).upper())
                        sm = _re.match(r"^(\d{3,})[-_]", f.name)
                        if sm:
                            existing_serials.add(str(int(sm.group(1))))
                        thm = _re.match(r"^thumbnail_(\d{2})", f.name, flags=_re.IGNORECASE)
                        if thm:
                            existing_serials.add(f"THUMB{thm.group(1)}")
    pending_prompts = [p for p in parsed_prompts if str(p["serial"]).upper() not in existing_serials]
    if req and req.only_serials:
        allow = {str(x).strip().upper().lstrip("0") or "0" for x in req.only_serials}
        pending_prompts = [
            p for p in pending_prompts
            if (str(p["serial"]).strip().upper().lstrip("0") or "0") in allow
        ]
    if not pending_prompts:
        if mode == "video_3d":
            _flow_bridge_job = {"status": "done", "slug": slug, "message": "Đã đủ 100% clip .mp4 Video 3D!"}
            return _flow_bridge_job
        sync_res = api_sync_flow(slug, ImportFlowImagesRequest())
        if sync_res.get("started_build"):
            _flow_bridge_job = {"status": "done", "slug": slug, "message": "Đã đủ 100% ảnh — đã tự động sync & tiếp tục build!"}
        else:
            _flow_bridge_job = {
                "status": "waiting",
                "slug": slug,
                "message": f"Đang thiếu {sync_res.get('missing_count', '?')} ảnh ({sync_res.get('missing_ranges', '')}) — đã chặn Build!",
            }
        return _flow_bridge_job

    s = load_settings()
    accounts = [a for a in (s.get("flow_accounts") or []) if isinstance(a, dict) and a.get("enabled", True)]
    chosen_prof = None
    if req and req.profile_dir:
        chosen_prof = next(
            (a for a in accounts if a.get("profile_dir") == req.profile_dir),
            {"browser": req.browser or "chrome", "profile_dir": req.profile_dir, "name": req.profile_dir},
        )
    elif accounts:
        chosen_prof = accounts[0]
    else:
        discovered = discover_browser_profiles("chrome")
        chosen_prof = discovered[0] if discovered else {"browser": "chrome", "profile_dir": "Default", "name": "Default"}

    skip_open = bool(req.skip_open) if req else False
    if not skip_open and not (req and req.profile_dir) and (time.time() - _last_extension_ping_ts <= 12.0):
        skip_open = True
    _append_flow_log("INFO", "start-auto", f"slug={slug} mode={mode} total={len(pending_prompts)} skip_open={skip_open}")
    _flow_bridge_job = {
        "slug": slug,
        "folder_name": state.flow_folder_name or slug,
        "prompts": pending_prompts,
        "total": len(pending_prompts),
        "active_profile": chosen_prof,
        "limited_profiles": [],
        "auto_build": bool(req.auto_build) if req else True,
        "target_url_substr": (req.target_url_substr or "").strip() if req else "",
        "status": "pending",
        "message": (
            f"Đã đẩy {len(pending_prompts)} prompts sang Google Flow đang mở -> chờ image_flow nhận..."
            if skip_open
            else f"Đã mở {chosen_prof.get('name') or chosen_prof.get('profile_dir')} -> chờ image_flow nhận {len(pending_prompts)} prompts..."
        ),
    }

    if not skip_open:
        flow_url = str(s.get("flow_url") or "https://labs.google/fx/tools/flow")
        open_url_in_browser_profile(
            flow_url,
            browser=str(chosen_prof.get("browser") or "chrome"),
            profile_dir=str(chosen_prof.get("profile_dir") or "Default"),
        )
    return _flow_bridge_job


@app.get("/api/youtube/status")
def api_youtube_status() -> dict[str, Any]:
    return get_youtube_status()


@app.post("/api/youtube/channels")
def api_youtube_save_channel(req: YouTubeChannelSaveRequest) -> dict[str, Any]:
    return save_youtube_channel(
        account_id=req.id,
        name=req.name,
        client_id=req.client_id,
        client_secret=req.client_secret,
    )


@app.delete("/api/youtube/channels/{account_id}")
def api_youtube_delete_channel(account_id: str) -> dict[str, Any]:
    return delete_youtube_channel(account_id)


@app.post("/api/youtube/connect")
def api_youtube_connect(req: YouTubeConnectRequest) -> dict[str, Any]:
    try:
        return start_youtube_oauth_flow(
            req.client_id,
            req.client_secret,
            account_id=req.account_id,
            name=req.name,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/youtube/disconnect")
def api_youtube_disconnect(req: YouTubeDisconnectRequest | None = None) -> dict[str, Any]:
    disconnect_youtube(req.account_id if req else None)
    return get_youtube_status()


@app.get("/api/channel-profiles")
def api_get_channel_profiles() -> list[dict[str, Any]]:
    return get_channel_profiles()


@app.get("/api/channel-memory/{profile_id}")
def api_get_profile_memory(profile_id: str) -> dict[str, Any]:
    return load_profile_memory(profile_id)


@app.put("/api/channel-memory/{profile_id}")
def api_update_profile_memory(profile_id: str, req: ProfileMemoryUpdateRequest) -> dict[str, Any]:
    return save_profile_memory(profile_id, req.model_dump(exclude_none=True))


@app.post("/api/channel-memory/{profile_id}/rules")
def api_add_profile_rule(profile_id: str, req: AddRuleRequest) -> dict[str, Any]:
    mem, added = add_learned_rule(profile_id, req.rule, auto=req.auto)
    return {"memory": mem, "added": added}


@app.post("/api/channel-memory/{profile_id}/rules/remove")
def api_remove_profile_rule(profile_id: str, req: AddRuleRequest) -> dict[str, Any]:
    return load_profile_memory(profile_id) if not req.rule.strip() else remove_learned_rule(profile_id, req.rule)


@app.get("/api/profiles")
def api_get_profiles() -> list[dict[str, str]]:
    return list_prompt_profiles()


@app.post("/api/profiles")
def api_save_profile(req: SaveProfileRequest) -> dict[str, str]:
    return save_prompt_profile(req.id, req.name, req.content)


@app.get("/api/topics/completed")
def api_get_completed_topics() -> list[dict[str, str]]:
    return load_completed_topics()


@app.post("/api/topics/completed")
def api_add_completed_topic(payload: dict[str, str]) -> list[dict[str, str]]:
    slug = str(payload.get("slug") or "").strip()
    title = str(payload.get("title") or slug).strip()
    if not slug:
        raise HTTPException(status_code=400, detail="slug is required")
    return record_completed_topic(slug, title, status=payload.get("status", "completed"), notes=payload.get("notes", ""))


@app.post("/api/topics/generate")
def api_generate_topics(req: GenerateTopicsRequest) -> dict[str, Any]:
    settings = load_settings()
    try:
        ideas = generate_topic_ideas(
            req.master_prompt_text,
            settings=settings,
            niche_hint=req.niche_hint,
            language=req.language,
            channel_profile=req.channel_profile,
            completed_topics=load_completed_topics(),
        )
        return {"ideas": ideas}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects")
def api_list_projects() -> list[dict[str, Any]]:
    return orchestrator.list_projects()


@app.post("/api/projects")
def api_create_project(req: CreateProjectRequest) -> dict[str, Any]:
    has_custom_script = bool((req.custom_script or "").strip())
    eff_master_prompt = req.master_prompt_text or ""
    next_topic = (req.cluster_next_topic or "").strip()
    if next_topic and not has_custom_script:
        bridge_rule = (
            f"\n\n## TOPIC CLUSTER END-SCREEN BRIDGE (MANDATORY CLOSING):\n"
            f"Close the final 1–2 spoken sentences with a natural curiosity bridge pointing viewers "
            f"to the next episode in this cluster: \"{next_topic}\" (no cliché 'click the video on screen', "
            f"just tease the connected question so viewers naturally click the End Screen)."
        )
        eff_master_prompt = (eff_master_prompt + bridge_rule).strip()
    state = orchestrator.create_project(
        req.title,
        slug=req.slug,
        master_prompt_id=req.master_prompt_id,
        master_prompt_text=eff_master_prompt,
        channel_profile=req.channel_profile,
        visual_style=req.visual_style,
        category=req.category,
        language=req.language,
        tts_engine=req.tts_engine,
        voice_name=req.voice_name,
        custom_script=req.custom_script,
        pause_after_script=req.pause_after_script,
        generate_tiktok=req.generate_tiktok,
    )
    if next_topic:
        state.cluster_next_topic = next_topic
        orchestrator.save_state(state)
    if req.speaker_voices:
        clean_voices = {
            str(k).strip(): str(v).strip()
            for k, v in req.speaker_voices.items()
            if str(k).strip() and str(v).strip()
        }
        if clean_voices:
            sp_path = get_projects_dir() / state.slug / "src" / "speaker_voices.json"
            sp_path.parent.mkdir(parents=True, exist_ok=True)
            sp_path.write_text(json.dumps(clean_voices, ensure_ascii=False, indent=2), encoding="utf-8")
    if req.auto_run:
        start_stage = "script_qa" if has_custom_script else "script"
        state = orchestrator.start_pipeline(state.slug, from_step=start_stage)
    trigger_background_sync(get_projects_dir())
    return state.model_dump()


@app.post("/api/youtube-remix/analyze")
def api_youtube_remix_analyze(req: YouTubeRemixAnalyzeRequest) -> dict[str, Any]:
    from backend.services.youtube_remixer import analyze_and_remix_youtube_video

    try:
        return analyze_and_remix_youtube_video(
            req.youtube_url,
            variation_note=req.variation_note,
            target_language=req.target_language,
            target_duration_min=req.target_duration_min,
            settings=load_settings(),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/series/import")
def api_import_series(req: SeriesImportRequest) -> dict[str, Any]:
    try:
        return import_series_episodes(
            series_dir=Path(req.series_dir),
            parent_category=req.parent_category,
            visual_style=req.visual_style,
            tts_engine=req.tts_engine,
            voice_name=req.voice_name,
            episodes=req.episodes,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/series/bibles")
def api_list_series_bibles() -> dict[str, Any]:
    return {"bibles": list_series_bibles(), "voices": AVAILABLE_CHARACTER_VOICES}


@app.post("/api/series/bibles/generate")
def api_generate_series_bible(req: SeriesGenerateBibleRequest) -> dict[str, Any]:
    try:
        return generate_series_bible_with_ai(req.premise, num_episodes=req.num_episodes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/series/bibles/{series_id}")
def api_save_series_bible(series_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    payload["id"] = series_id
    return save_series_bible(payload)


@app.post("/api/series/bibles/{series_id}/generate-episodes")
def api_generate_series_episodes(series_id: str, req: SeriesGenerateEpisodesRequest) -> dict[str, Any]:
    try:
        created = generate_and_create_series_episodes(
            series_id, start_ep=req.start_ep, end_ep=req.end_ep
        )
        return {"ok": True, "created": created, "count": len(created)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/projects/{slug}")
def api_delete_project(slug: str) -> dict[str, Any]:
    pdir = orchestrator.project_dir(slug)
    if not pdir.exists():
        raise HTTPException(status_code=404, detail=f"Project not found: {slug}")
    root = get_projects_dir().resolve()
    resolved = pdir.resolve()
    if resolved == root or root not in resolved.parents:
        raise HTTPException(status_code=400, detail="Invalid project path")
    try:
        state = orchestrator.load_state(slug)
        if state.is_running:
            orchestrator.stop_project(slug)
    except Exception:
        pass
    import shutil
    shutil.rmtree(resolved)
    trigger_background_sync(get_projects_dir())
    return {"deleted": slug}


@app.get("/api/projects/{slug}")
def api_get_project(slug: str) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        src = pdir / "src"
        out = pdir / "out"

        script_files = list(src.glob("script*.txt"))
        prompt_files = list(src.glob("image_prompts*.txt"))

        thumb_files = sorted(
            [p.name for p in out.glob("thumbnail_*.*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
        )
        if not thumb_files and (src / "thumbnails").is_dir():
            thumb_files = sorted(
                [p.name for p in (src / "thumbnails").glob("thumbnail_*.*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
            )

        short_thumb_files = sorted(
            [p.name for p in out.glob("short_thumbnail_*.*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
        )
        if not short_thumb_files and (src / "short_thumbnails").is_dir():
            short_thumb_files = sorted(
                [p.name for p in (src / "short_thumbnails").glob("short_thumb_*.*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
            )

        plan_file = src / "scene_render_plan.json"
        motion_file = src / f"video_motion_prompts_{slug}.txt"
        extras: dict[str, Any] = {
            "script_text": script_files[0].read_text(encoding="utf-8") if script_files else "",
            "prompts_count": len(
                [l for l in prompt_files[0].read_text(encoding="utf-8").splitlines() if l.strip()]
            )
            if prompt_files
            else 0,
            "flow_queue_path": str(prompt_files[0]) if prompt_files else "",
            "video_motion_prompts_path": str(motion_file) if motion_file.exists() else "",
            "scene_render_plan": json.loads(plan_file.read_text(encoding="utf-8")) if plan_file.exists() else None,
            "character_cast": (
                extract_episode_characters(pdir, slug, category=state.category, language=state.language)
                if (getattr(state, "visual_style", "2d_doodle") == "3d_animation" or (src / "series_scenes.json").exists())
                else None
            ),
            "image_count": len(scan_flow_folder(src / "image")) + len(scan_flow_folder(src / "thumbnails")),
            "thumbnails": thumb_files,
            "short_thumbnails": short_thumb_files,
            "has_voice": (src / "voice.mp3").exists() or bool(list(src.glob("*.mp3"))),
            "has_video": (out / "output.mp4").exists(),
            "has_srt": (out / "output.srt").exists(),
            "has_short": (out / "short_promo.mp4").exists(),
            "has_tiktok": (out / "tiktok_full.mp4").exists(),
            "srt_preview": (out / "output.srt").read_text(encoding="utf-8", errors="replace")[:4000]
            if (out / "output.srt").exists()
            else "",
            "youtube_metadata": json.loads((out / "youtube_metadata.json").read_text(encoding="utf-8"))
            if (out / "youtube_metadata.json").exists()
            else None,
            "youtube_audit": json.loads((out / "youtube_audit.json").read_text(encoding="utf-8"))
            if (out / "youtube_audit.json").exists()
            else None,
            "script_qa": json.loads((out / "script_qa.json").read_text(encoding="utf-8"))
            if (out / "script_qa.json").exists()
            else None,
            "short_metadata": json.loads((out / "short_metadata.json").read_text(encoding="utf-8"))
            if (out / "short_metadata.json").exists()
            else None,
            "tiktok_metadata": json.loads((out / "tiktok_metadata.json").read_text(encoding="utf-8"))
            if (out / "tiktok_metadata.json").exists()
            else None,
            "qa_report_md": (pdir / "qa_report.md").read_text(encoding="utf-8")
            if (pdir / "qa_report.md").exists()
            else "",
        }
        return {"state": state.model_dump(), "artifacts": extras}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/run")
def api_run_project(slug: str, req: RunPipelineRequest) -> dict[str, Any]:
    state = orchestrator.start_pipeline(slug, from_step=req.from_step, only_step=req.only_step)
    return state.model_dump()


@app.post("/api/projects/{slug}/stop")
def api_stop_project(slug: str) -> dict[str, Any]:
    return orchestrator.stop_pipeline(slug).model_dump()


@app.post("/api/projects/{slug}/checklist")
def api_set_publish_checklist(slug: str, req: SetPublishChecklistRequest) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        cleaned = {str(k): bool(v) for k, v in (req.checklist or {}).items()}
        state.publish_checklist = cleaned
        if "uploaded_main" in cleaned:
            state.uploaded_to_youtube = bool(cleaned["uploaded_main"])
        orchestrator.save_state(state)
        trigger_background_sync(get_projects_dir())
        return state.model_dump()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/sheets/status")
def api_sheets_status() -> dict[str, Any]:
    s = load_settings()
    sid = str(s.get("google_sheets_spreadsheet_id") or "").strip()
    kp = resolve_key_path(s)
    return {
        "configured": bool(sid and kp),
        "spreadsheet_id": sid,
        "url": f"https://docs.google.com/spreadsheets/d/{sid}/edit" if sid else "",
        "auto_sync": bool(s.get("google_sheets_auto_sync", True)),
        "service_account_email": service_account_email(s),
        "has_key": bool(kp),
        "last_sync": last_sync_result(),
    }


@app.post("/api/sheets/sync")
def api_sheets_sync() -> dict[str, Any]:
    try:
        return sync_projects_to_sheet(get_projects_dir())
    except SheetsSyncError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/youtube/sync-stats")
def api_youtube_sync_stats() -> dict[str, Any]:
    try:
        res = sync_all_youtube_stats(get_projects_dir())
        trigger_background_sync(get_projects_dir())
        return res
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/backup-cleanup")
def api_backup_cleanup_projects() -> dict[str, Any]:
    try:
        s = load_settings()
        return backup_and_cleanup_projects(
            get_projects_dir(),
            backup_dir=str(s.get("backup_dir") or ""),
            only_approved=True,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/settings/test-cloudflare")
def api_test_cloudflare(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return test_cloudflare_credentials(
            str(payload.get("account_id") or ""),
            str(payload.get("api_token") or ""),
        )
    except CloudflareImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/cloudflare/status")
def api_cloudflare_status() -> dict[str, Any]:
    return {"accounts": get_cloudflare_pool_status(load_settings())}


@app.post("/api/cloudflare/reset-limits")
def api_cloudflare_reset_limits() -> dict[str, Any]:
    reset_cloudflare_limits()
    return {"ok": True, "accounts": get_cloudflare_pool_status(load_settings())}


@app.post("/api/projects/{slug}/images/fill-missing-ai")
def api_fill_missing_images_ai(slug: str) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        settings = load_settings()
        pdir = orchestrator.project_dir(slug)
        dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
        dl_dir = dl_root / (state.flow_folder_name or slug)
        return fill_missing_images_cloudflare(pdir, downloads_dir=dl_dir, settings=settings, workers=8)
    except CloudflareImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/images/generate-in-app")
def api_generate_images_in_app(slug: str) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        settings = load_settings()
        pdir = orchestrator.project_dir(slug)
        dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
        dl_dir = dl_root / (state.flow_folder_name or slug)
        return start_in_app_image_job(slug, pdir, downloads_dir=dl_dir, settings=settings, include_thumbnails=True)
    except CloudflareImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/projects/{slug}/images/generate-in-app-status")
def api_generate_images_in_app_status(slug: str) -> dict[str, Any]:
    return get_in_app_image_job(slug)


@app.post("/api/projects/{slug}/pinned-comments/regenerate")
def api_regenerate_pinned_comments(slug: str) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        settings = load_settings()
        res = generate_pinned_comments_for_project(
            pdir,
            state.title,
            language=state.language,
            settings=settings,
        )
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/recommend-thumbnail")
def api_recommend_thumbnail(slug: str) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        settings = load_settings()
        return recommend_best_thumbnail(
            pdir,
            state.title,
            settings,
            language=state.language,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/recommend-short-thumbnail")
def api_recommend_short_thumbnail(slug: str) -> dict[str, Any]:
    try:
        from backend.pipeline.step_audit_meta import recommend_best_short_thumbnail

        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        settings = load_settings()
        return recommend_best_short_thumbnail(
            pdir,
            state.title,
            settings,
            language=state.language,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/short-thumbnails/export-prompts")
def api_export_short_thumb_prompts(slug: str) -> dict[str, Any]:
    """Return or generate separate 9:16 Short thumbnail prompts file (src/short_thumb_prompts_<slug>.txt)."""
    try:
        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        src = pdir / "src"
        src.mkdir(parents=True, exist_ok=True)
        out_path = src / f"short_thumb_prompts_{slug}.txt"
        if out_path.exists() and out_path.read_text(encoding="utf-8").strip():
            lines = [l.strip() for l in out_path.read_text(encoding="utf-8").splitlines() if l.strip()]
            return {
                "ok": True,
                "path": str(out_path),
                "filename": out_path.name,
                "count": len(lines),
                "content": "\n".join(lines),
            }

        from backend.pipeline.step_prompts import _generate_short_thumbnail_prompts
        from backend.providers.ai_router import AITextClient
        from backend.providers.token_optimizer import distill_master_prompt

        settings = load_settings()
        client = AITextClient(settings)
        visual_dna, _ = distill_master_prompt(state.master_prompt_text or "", "prompts")
        ts_files = list(src.glob("timestamped_script*.txt"))
        script_files = list(src.glob("script*.txt"))
        if ts_files:
            raw_lines = [l.strip() for l in ts_files[0].read_text(encoding="utf-8").splitlines() if l.strip()]
            opening_context = "\n".join(raw_lines[:10]) + "\n...\n" + "\n".join(raw_lines[::max(1, len(raw_lines) // 6)][:6])
        elif script_files:
            opening_context = script_files[0].read_text(encoding="utf-8")[:1800]
        else:
            opening_context = state.title

        prompts = _generate_short_thumbnail_prompts(
            client=client,
            system_instruction=visual_dna,
            opening_context=opening_context,
            title=state.title,
            language=state.language,
            visual_style=getattr(state, "visual_style", "2d_doodle") or "2d_doodle",
        )
        out_path.write_text("\n".join(prompts) + "\n", encoding="utf-8")
        return {
            "ok": True,
            "path": str(out_path),
            "filename": out_path.name,
            "count": len(prompts),
            "content": "\n".join(prompts),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/short-thumbnails/upload")
def api_upload_short_thumbnails(slug: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Import 1-4 vertical 9:16 Short thumbnails, remove watermarks, and export 1080x1920 PNGs to out/."""
    import base64
    import shutil
    from backend.pipeline.step_build import process_short_thumbnails

    try:
        files = payload.get("files") or []
        if not isinstance(files, list) or not files:
            raise ValueError("Không có file ảnh nào được chọn.")

        pdir = orchestrator.project_dir(slug)
        src = pdir / "src"
        out = pdir / "out"
        sthumb_src = src / "short_thumbnails"
        sthumb_clean = src / "short_thumbnails_clean"
        sthumb_src.mkdir(parents=True, exist_ok=True)
        if sthumb_clean.exists():
            shutil.rmtree(sthumb_clean)
        if payload.get("replace", True):
            for old in list(sthumb_src.glob("short_thumb_*.*")):
                old.unlink(missing_ok=True)
            for old_out in list(out.glob("short_thumbnail_*.*")):
                old_out.unlink(missing_ok=True)

        saved_count = 0
        for idx, item in enumerate(files[:4], start=1):
            fname = str(item.get("filename") or f"short_thumb_{idx:02d}.png")
            ext = Path(fname).suffix.lower()
            if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
                ext = ".png"
            data_url = str(item.get("data_url") or "")
            if "," in data_url:
                data_url = data_url.split(",", 1)[1]
            raw = base64.b64decode(data_url)
            target = sthumb_src / f"short_thumb_{idx:02d}{ext}"
            target.write_bytes(raw)
            saved_count += 1

        exported = process_short_thumbnails(src, out)
        return {
            "ok": True,
            "uploaded": saved_count,
            "exported": exported,
            "short_thumbnails": exported,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/short-thumbnails/open-prompts")
def api_open_short_thumb_prompts(slug: str) -> dict[str, Any]:
    """Open src/short_thumb_prompts_<slug>.txt directly in the OS default text editor."""
    import sys

    pdir = orchestrator.project_dir(slug)
    prompt_file = pdir / "src" / f"short_thumb_prompts_{slug}.txt"
    if not prompt_file.exists():
        raise HTTPException(status_code=404, detail="Chưa có file prompt Short 9:16. Hãy bấm 'Xuất Prompt Short (9:16)' trước.")
    if sys.platform == "win32":
        os.startfile(str(prompt_file))
    return {"ok": True, "opened": str(prompt_file)}


@app.post("/api/projects/{slug}/short-thumbnails/sync-downloads")
def api_sync_short_thumbnails_from_downloads(slug: str) -> dict[str, Any]:
    """Sync newest unique vertical 9:16 images from Downloads/<flow_folder>-short-thumb, remove watermarks, and export 1080x1920."""
    import hashlib
    import shutil
    from backend.pipeline.step_build import process_short_thumbnails

    try:
        state = orchestrator.load_state(slug)
        settings = load_settings()
        pdir = orchestrator.project_dir(slug)
        src = pdir / "src"
        out = pdir / "out"
        dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
        folder_name = f"{state.flow_folder_name or slug}-short-thumb"
        dl_dir = dl_root / folder_name
        if not dl_dir.exists():
            alt_dir = dl_root / f"{slug}-short-thumb"
            if alt_dir.exists():
                dl_dir = alt_dir
            else:
                raise FileNotFoundError(
                    f"Không tìm thấy thư mục: {dl_dir}. Hãy tạo thư mục và tải ảnh dọc 9:16 vào đó trước."
                )

        raw_files = sorted(
            [p for p in dl_dir.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        seen_hashes: set[str] = set()
        unique_files: list[Path] = []
        dup_skipped = 0
        for f in raw_files:
            h = hashlib.md5(f.read_bytes()).hexdigest()
            if h in seen_hashes:
                dup_skipped += 1
                continue
            seen_hashes.add(h)
            unique_files.append(f)
            if len(unique_files) == 4:
                break
        if not unique_files:
            raise ValueError(f"Thư mục '{dl_dir.name}' chưa có file ảnh hợp lệ nào.")
        unique_files.reverse()  # oldest -> newest so 01..04 match download order

        sthumb_src = src / "short_thumbnails"
        sthumb_clean = src / "short_thumbnails_clean"
        if sthumb_clean.exists():
            shutil.rmtree(sthumb_clean)
        sthumb_src.mkdir(parents=True, exist_ok=True)
        for old in list(sthumb_src.glob("short_thumb_*.*")):
            old.unlink(missing_ok=True)
        for old_out in list(out.glob("short_thumbnail_*.*")):
            old_out.unlink(missing_ok=True)

        for idx, f in enumerate(unique_files, start=1):
            shutil.copy2(f, sthumb_src / f"short_thumb_{idx:02d}{f.suffix.lower()}")

        exported = process_short_thumbnails(src, out)
        return {
            "ok": True,
            "folder": str(dl_dir),
            "folder_name": dl_dir.name,
            "found": len(unique_files),
            "duplicates_skipped": dup_skipped,
            "exported": exported,
            "short_thumbnails": exported,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/tiktok/generate")
def api_generate_tiktok(slug: str) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        settings = load_settings()
        res = generate_tiktok_full_video(pdir, state.title, settings)
        state.generate_tiktok = True
        st = state.steps.get("shorts")
        if st:
            st.metrics["tiktok_path"] = res["tiktok_path"]
            st.metrics["tiktok_duration_sec"] = res["duration_sec"]
        orchestrator.save_state(state)
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


_yt_upload_jobs: dict[str, dict[str, Any]] = {}


@app.get("/api/projects/{slug}/youtube/upload-status")
def api_upload_to_youtube_status(slug: str) -> dict[str, Any]:
    job = _yt_upload_jobs.get(slug)
    if job:
        return job
    try:
        out = orchestrator.project_dir(slug) / "out"
        rec_path = out / "youtube_upload_result.json"
        if rec_path.exists():
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
            latest = rec.get("main") or rec.get("short")
            return {"status": "idle", "progress": 0, "message": "", "result": latest, "records": rec}
    except Exception:
        pass
    return {"status": "idle", "progress": 0, "message": ""}


@app.post("/api/projects/{slug}/youtube/upload")
def api_upload_to_youtube(slug: str, req: YouTubeUploadRequest) -> dict[str, Any]:
    try:
        existing = _yt_upload_jobs.get(slug)
        if existing and existing.get("status") == "running":
            return existing

        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        out = pdir / "out"
        target_mode = (req.target or "main").lower()
        targets_to_run = ["main", "short"] if target_mode == "both" else ["short" if target_mode == "short" else "main"]

        ym_path = out / "youtube_metadata.json"
        ym = json.loads(ym_path.read_text(encoding="utf-8")) if ym_path.exists() else {}
        sm_path = out / "short_metadata.json"
        sm = json.loads(sm_path.read_text(encoding="utf-8")) if sm_path.exists() else {}

        def _prepare_target(kind: str) -> dict[str, Any]:
            if kind == "short":
                vpath = out / "short_promo.mp4"
                if not vpath.exists():
                    raise FileNotFoundError(f"Video file not found: {vpath.name}")
                sm_tags = sm.get("tags") if isinstance(sm.get("tags"), list) else [
                    t.strip() for t in str(sm.get("tags") or "").split(",") if t.strip()
                ]
                ym_tags = [t.strip() for t in str(ym.get("tags") or "").split(",") if t.strip()]
                seen_t: set[str] = set()
                merged_tags = []
                for t in ["shorts", "youtube shorts", *sm_tags, *ym_tags]:
                    tl = t.lower()
                    if t and tl not in seen_t:
                        seen_t.add(tl)
                        merged_tags.append(t)
                short_thumb_p = None
                if req.short_thumbnail_filename == "__none__":
                    short_thumb_p = None
                elif req.short_thumbnail_filename:
                    for base in (out, pdir / "src" / "short_thumbnails"):
                        cand = base / req.short_thumbnail_filename
                        if cand.is_file():
                            short_thumb_p = cand
                            break
                else:
                    sth = sorted([p for p in out.glob("short_thumbnail_*.*") if p.suffix.lower() in {".png", ".jpg", ".jpeg"}])
                    if sth:
                        short_thumb_p = sth[0]
                return {
                    "kind": "short",
                    "video_path": vpath,
                    "title": str(sm.get("short_title") or f"{state.title[:58]} #shorts"),
                    "desc": str(sm.get("short_description") or state.title),
                    "tags": merged_tags,
                    "thumb_path": short_thumb_p,
                    "first_cmt": str(sm.get("pinned_comment") or "") if req.post_first_comment else None,
                    "srt_path": None,
                }
            vpath = out / "output.mp4"
            if not vpath.exists():
                raise FileNotFoundError(f"Video file not found: {vpath.name}")
            thumb_p = None
            if req.thumbnail_filename == "__none__":
                thumb_p = None
            elif req.thumbnail_filename:
                cand = out / req.thumbnail_filename
                if cand.exists():
                    thumb_p = cand
            else:
                thumbs = sorted([p for p in out.glob("thumbnail_*.*") if p.suffix.lower() in {".png", ".jpg", ".jpeg"}])
                if thumbs:
                    thumb_p = thumbs[0]
            return {
                "kind": "main",
                "video_path": vpath,
                "title": str(ym.get("recommended_title") or state.title),
                "desc": str(ym.get("description") or state.title),
                "tags": [t.strip() for t in str(ym.get("tags") or "").split(",") if t.strip()],
                "thumb_path": thumb_p,
                "first_cmt": str(ym.get("pinned_comment") or "") if req.post_first_comment else None,
                "srt_path": (out / "output.srt") if (out / "output.srt").exists() else None,
            }

        prepared_items = [_prepare_target(k) for k in targets_to_run]
        lang_code = "vi" if (state.language or "en").lower() == "vi" else "en"
        loc_desc = "Vietnam" if lang_code == "vi" else "United States"
        loc_coords = (14.0583, 108.2772) if lang_code == "vi" else (39.8283, -98.5795)

        job: dict[str, Any] = {
            "status": "running",
            "progress": 2,
            "message": "Đang khởi tạo upload lên YouTube...",
            "target": target_mode,
        }
        _yt_upload_jobs[slug] = job

        def _worker() -> None:
            try:
                total_items = len(prepared_items)
                results_map: dict[str, Any] = {}
                for idx_item, item in enumerate(prepared_items):
                    kind = item["kind"]
                    base_pct = 0 if total_items == 1 else (0 if idx_item == 0 else 70)
                    span_pct = 100 if total_items == 1 else (70 if idx_item == 0 else 30)
                    prefix = "" if total_items == 1 else (f"[{idx_item + 1}/2 {'Gốc' if kind == 'main' else 'Short'}] ")

                    def _on_prog(pct: int, msg: str, _b=base_pct, _s=span_pct, _p=prefix) -> None:
                        job["progress"] = min(99 if idx_item + 1 < total_items else 100, _b + int(pct * _s / 100))
                        job["message"] = f"{_p}{msg}"

                    loc_preset = (req.localization_preset or "none").strip().lower()
                    localizations_map: dict[str, dict[str, str]] | None = None
                    if loc_preset in YOUTUBE_LOCALIZATION_PRESETS:
                        _on_prog(3, f"Đang dịch tiêu đề & mô tả đa ngôn ngữ ({loc_preset})...")
                        cache_name = "short_localizations.json" if kind == "short" else "youtube_localizations.json"
                        try:
                            localizations_map = generate_youtube_localizations(
                                title=item["title"],
                                description=item["desc"],
                                source_lang=lang_code,
                                preset=loc_preset,
                                settings=load_settings(),
                                cache_path=out / cache_name,
                            )
                        except Exception as loc_exc:
                            _on_prog(4, f"Bỏ qua dịch đa ngôn ngữ ({loc_exc}), tiếp tục upload...")
                            localizations_map = None

                    res = upload_video_to_youtube(
                        video_path=item["video_path"],
                        title=item["title"],
                        description=item["desc"],
                        tags=item["tags"],
                        privacy_status=req.privacy_status,
                        publish_at_iso=req.publish_at,
                        thumbnail_path=item["thumb_path"],
                        first_comment=item["first_cmt"],
                        account_id=req.account_id,
                        default_language=lang_code,
                        location_description=loc_desc,
                        location_coords=loc_coords,
                        caption_path=item["srt_path"],
                        caption_language=lang_code,
                        public_stats_viewable=req.public_stats_viewable,
                        localizations=localizations_map,
                        on_progress=_on_prog,
                    )
                    results_map[kind] = res

                    cur_state = orchestrator.load_state(slug)
                    chk = dict(cur_state.publish_checklist or {})
                    if req.publish_at:
                        chk["waiting_schedule"] = True
                    if kind == "short":
                        chk["uploaded_short"] = True
                        if res.get("comment_posted"):
                            chk["comment_short"] = True
                    else:
                        chk["uploaded_main"] = True
                        cur_state.uploaded_to_youtube = True
                        if res.get("comment_posted"):
                            chk["comment_youtube"] = True
                    cur_state.publish_checklist = chk
                    orchestrator.save_state(cur_state)

                    record_path = out / "youtube_upload_result.json"
                    existing_rec = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else {}
                    existing_rec[kind] = res
                    record_path.write_text(json.dumps(existing_rec, indent=2, ensure_ascii=False), encoding="utf-8")

                trigger_background_sync(get_projects_dir())
                primary_res = results_map.get("main") or results_map.get("short")
                job["status"] = "done"
                job["progress"] = 100
                job["result"] = primary_res
                job["records"] = results_map
                loc_cnt = len(primary_res.get("localized_languages") or [])
                loc_suffix = f" (+{loc_cnt} ngôn ngữ)" if loc_cnt else ""
                if len(results_map) == 2:
                    job["message"] = f"Upload xong cả Gốc + Short{loc_suffix}: {results_map['main']['url']} & {results_map['short']['url']}"
                else:
                    job["message"] = f"Upload hoàn tất{loc_suffix}: {primary_res['url']}"
            except Exception as exc:
                job["status"] = "error"
                job["message"] = str(exc)
                job["error"] = str(exc)

        threading.Thread(target=_worker, daemon=True).start()
        return job
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/script-qa/apply-hook")
def api_apply_hook(slug: str, req: ApplyHookRequest) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        sp, wc = apply_rewritten_opening(pdir, req.rewritten_opening)
        settings = load_settings()
        qa = run_script_qa_gate(
            pdir,
            state.title,
            settings=settings,
            language=state.language,
            channel_profile=state.channel_profile,
            extract_rule=True,
        )
        st = state.steps["script_qa"]
        st.metrics = qa
        st.status = StepStatus.PASSED if qa["passed"] else StepStatus.NEEDS_POLISH
        st.message = f"{qa['total_score']}/100 ({'Passed' if qa['passed'] else 'Needs Polish'})"
        orchestrator.save_state(state)
        return {"saved": str(sp), "word_count": wc, "script_qa": qa}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/script-qa/polish")
def api_polish_script_from_qa(slug: str, req: PolishScriptRequest) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        settings = load_settings()
        feedback = (req.feedback or "").strip()
        if not feedback:
            flaws = (state.steps.get("script_qa") and state.steps["script_qa"].metrics.get("script_flaws")) or []
            feedback = "\n".join(f"- {f}" for f in flaws)
        _, g1 = generate_optimized_script(
            state.title,
            state.slug,
            state.master_prompt_text,
            pdir,
            settings=settings,
            language=state.language,
            channel_profile=state.channel_profile,
            polish_feedback=feedback,
        )
        state.steps["script"].metrics = g1
        state.steps["script"].message = f"{g1.get('word_count', 0)} words — Polished"
        qa = run_script_qa_gate(
            pdir,
            state.title,
            settings=settings,
            language=state.language,
            channel_profile=state.channel_profile,
            extract_rule=True,
        )
        st = state.steps["script_qa"]
        st.metrics = qa
        st.status = StepStatus.PASSED if qa["passed"] else StepStatus.NEEDS_POLISH
        st.message = f"{qa['total_score']}/100 ({'Passed' if qa['passed'] else 'Needs Polish'})"
        orchestrator.save_state(state)
        return {"gate1": g1, "script_qa": qa}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/uploaded")
def api_set_uploaded(slug: str, req: SetUploadedRequest) -> dict[str, Any]:
    try:
        state = orchestrator.load_state(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    from datetime import datetime, timezone

    state.uploaded_to_youtube = bool(req.uploaded)
    state.uploaded_at = datetime.now(timezone.utc).isoformat() if req.uploaded else None
    if req.uploaded:
        state.project_status = "approved"
    elif state.project_status == "approved":
        state.project_status = "in_review"
    orchestrator.save_state(state)
    trigger_background_sync(get_projects_dir())
    return state.model_dump()


VALID_PROJECT_STATUSES = {"not_started", "pending", "in_progress", "in_review", "approved", "cancelled"}


@app.get("/api/categories")
def api_get_categories() -> list[str]:
    s = load_settings()
    cats = [str(c).strip() for c in (s.get("project_categories") or []) if str(c).strip()]
    seen = {c.lower() for c in cats}
    changed = False
    try:
        for p in orchestrator.list_projects():
            pcat = str(getattr(p, "category", "") or "").strip()
            if pcat and pcat.lower() not in seen:
                cats.append(pcat)
                seen.add(pcat.lower())
                changed = True
    except Exception:
        pass
    if changed:
        save_settings({"project_categories": cats})
    return cats


@app.post("/api/categories")
def api_create_category(req: CategoryCreateRequest) -> list[str]:
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Category name is required")
    s = load_settings()
    cats = [str(c).strip() for c in (s.get("project_categories") or []) if str(c).strip()]
    if not any(c.lower() == name.lower() for c in cats):
        cats.append(name)
        save_settings({"project_categories": cats})
    return cats


@app.delete("/api/categories/{name}")
def api_delete_category(name: str) -> list[str]:
    target = (name or "").strip().lower()
    s = load_settings()
    cats = [str(c).strip() for c in (s.get("project_categories") or []) if str(c).strip()]
    cats = [c for c in cats if c.lower() != target]
    save_settings({"project_categories": cats})
    return cats


@app.put("/api/projects/{slug}/category")
def api_set_project_category(slug: str, req: SetProjectCategoryRequest) -> dict[str, Any]:
    state = orchestrator.load_state(slug)
    cat = (req.category or "").strip()
    state.category = cat
    orchestrator.save_state(state)
    if cat:
        s = load_settings()
        cats = [str(c).strip() for c in (s.get("project_categories") or []) if str(c).strip()]
        if not any(c.lower() == cat.lower() for c in cats):
            cats.append(cat)
            save_settings({"project_categories": cats})
    return {"slug": slug, "category": cat}


@app.post("/api/projects/{slug}/status")
def api_set_project_status(slug: str, req: SetProjectStatusRequest) -> dict[str, Any]:
    val = (req.status or "").strip().lower()
    if val not in VALID_PROJECT_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status '{val}'. Allowed: {sorted(VALID_PROJECT_STATUSES)}")
    try:
        state = orchestrator.load_state(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    from datetime import datetime, timezone

    state.project_status = val
    state.uploaded_to_youtube = val == "approved"
    state.uploaded_at = datetime.now(timezone.utc).isoformat() if val == "approved" else None
    orchestrator.save_state(state)
    trigger_background_sync(get_projects_dir())
    return state.model_dump()


@app.put("/api/projects/{slug}/script")
def api_save_script(slug: str, req: SaveScriptRequest) -> dict[str, Any]:
    pdir = orchestrator.project_dir(slug)
    src = pdir / "src"
    src.mkdir(parents=True, exist_ok=True)
    script_files = list(src.glob("script*.txt"))
    target = script_files[0] if script_files else (src / f"script_{slug}.txt")
    target.write_text(req.content.strip() + "\n", encoding="utf-8")
    return {"saved": str(target), "word_count": len(req.content.split())}


@app.put("/api/projects/{slug}/srt")
def api_save_srt(slug: str, req: SaveScriptRequest) -> dict[str, Any]:
    pdir = orchestrator.project_dir(slug)
    out = pdir / "out"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "output.srt"
    target.write_text(req.content.strip() + "\n", encoding="utf-8")
    return {"saved": str(target), "lines": len(req.content.splitlines())}


@app.get("/api/projects/{slug}/images/status")
def api_images_status(slug: str) -> dict[str, Any]:
    state = orchestrator.load_state(slug)
    settings = load_settings()
    pdir = orchestrator.project_dir(slug)
    src = pdir / "src"
    dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
    dl_dir = dl_root / (state.flow_folder_name or slug)
    prompts_files = list(src.glob("image_prompts*.txt"))
    prompts_path = prompts_files[0] if prompts_files else None
    return analyze_missing_images(prompts_path, src / "image", dl_dir, thumb_dir=src / "thumbnails")


@app.post("/api/projects/{slug}/images/export-missing")
def api_export_missing_prompts(slug: str) -> dict[str, Any]:
    state = orchestrator.load_state(slug)
    settings = load_settings()
    pdir = orchestrator.project_dir(slug)
    src = pdir / "src"
    prompts_files = list(src.glob("image_prompts*.txt"))
    if not prompts_files:
        raise HTTPException(status_code=404, detail="image_prompts file not found.")
    dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
    dl_dir = dl_root / (state.flow_folder_name or slug)
    out_path = src / f"prompts_bosung_{slug}.txt"
    res = export_missing_prompts(prompts_files[0], src / "image", dl_dir, out_path, thumb_dir=src / "thumbnails")
    # Also mirror a copy into Downloads/<flow_folder> if it exists for easy drag-drop
    if dl_dir.is_dir():
        try:
            (dl_dir / f"prompts_bosung_{slug}.txt").write_text(out_path.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError:
            pass
    return res


@app.post("/api/projects/{slug}/images/merge-supplement")
def api_merge_supplement(slug: str, req: MergeSupplementRequest) -> dict[str, Any]:
    state = orchestrator.load_state(slug)
    settings = load_settings()
    pdir = orchestrator.project_dir(slug)
    src = pdir / "src"
    prompts_files = list(src.glob("image_prompts*.txt"))
    if not prompts_files:
        raise HTTPException(status_code=404, detail="image_prompts file not found.")
    dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
    dl_dir = dl_root / (state.flow_folder_name or slug)
    raw_supp = req.supplement_dir.strip()
    supp_path = Path(raw_supp)
    if not supp_path.is_absolute():
        supp_path = dl_root / raw_supp
    try:
        return merge_supplement_folder(
            supp_path,
            src / "image",
            prompts_files[0],
            dest_thumb_dir=src / "thumbnails",
            downloads_dir=dl_dir,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/projects/{slug}/media/image/{filename}")
def api_serve_scene_image(slug: str, filename: str) -> FileResponse:
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    pdir = orchestrator.project_dir(slug)
    for base in (pdir / "src" / "image_clean", pdir / "src" / "image"):
        candidate = base / filename
        if candidate.is_file():
            return FileResponse(str(candidate))
    raise HTTPException(status_code=404, detail=f"Image '{filename}' not found.")


@app.post("/api/projects/{slug}/sync-flow")
def api_sync_flow(slug: str, req: ImportFlowImagesRequest) -> dict[str, Any]:
    """Manually trigger immediate import from Downloads/<flow_folder> and continue build."""
    state = orchestrator.load_state(slug)
    settings = load_settings()
    pdir = orchestrator.project_dir(slug)
    src = pdir / "src"
    dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
    source_dir = Path(req.source_dir) if req.source_dir else (dl_root / (state.flow_folder_name or slug))

    prompts_files = list(src.glob("image_prompts*.txt"))
    prompts_path = prompts_files[0] if prompts_files else None

    result = import_flow_images(source_dir, src / "image", prompts_path)
    total_imgs = len(scan_flow_folder(src / "image"))
    miss = (
        analyze_missing_images(prompts_path, src / "image", downloads_dir=None, thumb_dir=src / "thumbnails")
        if prompts_path
        else {"missing_count": 0, "missing_ranges": "", "scene_expected": total_imgs}
    )
    missing_count = int(miss.get("missing_count") or 0)
    missing_ranges = str(miss.get("missing_ranges") or "")
    scene_expected = int(miss.get("scene_expected") or 0)

    started_build = False
    if total_imgs > 0 and missing_count == 0 and (scene_expected == 0 or total_imgs >= scene_expected):
        state.steps["images"].status = StepStatus.PASSED
        state.steps["images"].progress = 100
        state.steps["images"].message = f"Synced {total_imgs} images from Google Flow"
        orchestrator.save_state(state)
        if not state.is_running:
            orchestrator.start_pipeline(slug, from_step="build")
            started_build = True
    else:
        state.steps["images"].status = StepStatus.WAITING_FLOW
        state.steps["images"].message = (
            f"Thiếu {missing_count} ảnh ({missing_ranges}) — chỉ Build khi đủ ảnh"
            if missing_count > 0
            else f"Waiting for images ({total_imgs}/{scene_expected or '?'})"
        )
        orchestrator.save_state(state)

    return {
        "imported": result,
        "total_images": total_imgs,
        "missing_count": missing_count,
        "missing_ranges": missing_ranges,
        "started_build": started_build,
    }


@app.post("/api/projects/{slug}/open-folder")
def api_open_folder(slug: str, target: str = "out") -> dict[str, Any]:
    pdir = orchestrator.project_dir(slug)
    folder = pdir / target if target in ("src", "out") else pdir
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(folder))
    return {"opened": str(folder)}


@app.post("/api/projects/{slug}/open-prompts")
def api_open_flow_prompts(slug: str, kind: str = "prompts") -> dict[str, Any]:
    """Open prompts, script, or hook_video_prompts directly in the OS default text editor."""
    pdir = orchestrator.project_dir(slug)
    src = pdir / "src"
    if kind == "script":
        target = src / f"script_{slug}.txt"
        if not target.exists():
            cands = sorted(src.glob("script*.txt"))
            target = cands[0] if cands else target
    elif kind == "hook_video":
        target = src / f"hook_video_prompts_{slug}.txt"
    elif kind == "missing":
        target = src / f"prompts_bosung_{slug}.txt"
    else:
        target = src / f"image_prompts_{slug}.txt"
        if not target.exists():
            cands = sorted(src.glob("image_prompts*.txt"))
            target = cands[0] if cands else target
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Chưa tìm thấy file ({target.name}).")
    if sys.platform == "win32":
        os.startfile(str(target))
    return {"ok": True, "opened": str(target)}


@app.post("/api/projects/{slug}/export-hook-video-prompts")
def api_export_hook_video_prompts(slug: str) -> dict[str, Any]:
    """Export the first 6 scenes (0:00-0:30) as ready-to-paste Google Flow Veo Image-to-Video prompts."""
    import re as _re

    pdir = orchestrator.project_dir(slug)
    src = pdir / "src"
    p_files = sorted(src.glob("image_prompts*.txt"))
    if not p_files:
        raise HTTPException(status_code=404, detail="Chưa có file image_prompts_*.txt (cần chạy xong Stage 5 trước).")

    hook_lines: list[str] = []
    idx = 0
    for raw in p_files[0].read_text(encoding="utf-8", errors="ignore").splitlines():
        s = raw.strip()
        m = _re.match(r"^\[(\d{2}):(\d{2})\]\s*(.+)$", s)
        if not m:
            continue
        sec = int(m.group(1)) * 60 + int(m.group(2))
        if idx >= 6 or (idx >= 4 and sec > 32):
            break
        idx += 1
        mm, ss = m.group(1), m.group(2)
        scene_desc = m.group(3).strip()
        # Strip quoted on-screen text for Veo (Veo Video models garble Vietnamese diacritics)
        scene_desc_clean = _re.sub(
            r'(?:with\s+)?(?:bold\s+|large\s+|huge\s+)?(?:hand-lettered\s+|handwritten\s+)?(?:red\s+|yellow\s+)?(?:Vietnamese\s+)?(?:text\s+(?:stamp\s+|bubble\s+)?(?:reading\s+)?|"[^"]+")',
            "",
            scene_desc,
            flags=_re.IGNORECASE,
        )
        scene_desc_clean = _re.sub(r"\s{2,}", " ", scene_desc_clean).strip(" ,;:")
        hook_lines.append(
            f"[{mm}:{ss}] Smooth lively 2D flat hand-drawn doodle animation, animate expressive gestures, "
            f"subtle eye blinks, and dynamic comic motion (16:9, 4-5s, keep flat solid colors & bold black ink outlines, "
            f"STRICTLY TEXTLESS, ZERO text, NO words, NO letters, NO captions, all signs completely blank): {scene_desc_clean}"
        )
    if not hook_lines:
        raise HTTPException(status_code=400, detail="Không tìm thấy cảnh [MM:SS] nào trong file image_prompts.")

    out_file = src / f"hook_video_prompts_{slug}.txt"
    out_file.write_text("\n".join(hook_lines) + "\n", encoding="utf-8")
    return {"ok": True, "count": len(hook_lines), "path": str(out_file), "filename": out_file.name}


@app.get("/api/projects/{slug}/shorts/plan")
def api_get_native_shorts_plan(slug: str) -> dict[str, Any]:
    from datetime import datetime, timedelta, timezone

    pdir = orchestrator.project_dir(slug)
    out_dir = pdir / "out"
    plan_path = out_dir / "shorts_plan.json"
    if not plan_path.exists():
        return {"slug": slug, "short_count": 0, "shorts": []}
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    up_res_path = out_dir / "youtube_upload_result.json"
    up_res = json.loads(up_res_path.read_text(encoding="utf-8")) if up_res_path.exists() else {}

    # Compute smart staggered schedule base from main video publish_at (or +2 days 18:30 VN)
    vn_tz = timezone(timedelta(hours=7))
    base_dt: datetime | None = None
    main_pub = str((up_res.get("main") or {}).get("publish_at") or "").strip()
    if main_pub:
        try:
            base_dt = datetime.fromisoformat(main_pub.replace("Z", "+00:00")).astimezone(vn_tz)
        except Exception:
            base_dt = None
    if base_dt is None:
        now_vn = datetime.now(vn_tz)
        base_dt = (now_vn + timedelta(days=1)).replace(hour=18, minute=30, second=0, microsecond=0)

    fallback_thumbs = sorted([p.name for p in out_dir.glob("short_thumbnail_*.png")])
    for s in plan.get("shorts", []):
        slot = int(s.get("slot") or 1)
        mp4 = Path(str(s.get("output_mp4") or ""))
        s["built"] = mp4.is_file()
        img_d = Path(str(s.get("images_dir") or ""))
        s["image_count"] = len([f for f in img_d.iterdir() if f.is_file()]) if img_d.is_dir() else 0
        slot_thumbs = sorted([p.name for p in out_dir.glob(f"short_{slot:02d}_thumb*.png")])
        if (out_dir / f"short_{slot:02d}_thumbnail.png").is_file() and f"short_{slot:02d}_thumbnail.png" not in slot_thumbs:
            slot_thumbs.insert(0, f"short_{slot:02d}_thumbnail.png")
        s["thumbnails"] = slot_thumbs or fallback_thumbs
        s["uploaded"] = up_res.get(f"short_{slot:02d}") or (up_res.get("short") if slot == 1 else None)
        offset_days = {1: 1, 2: 3, 3: 5}.get(slot, slot * 2)
        sug_dt = (base_dt + timedelta(days=offset_days)).replace(hour=18, minute=30, second=0, microsecond=0)
        s["suggested_publish_at"] = sug_dt.strftime("%Y-%m-%dT%H:%M")
        if not s.get("tags"):
            desc = str(s.get("short_description") or "")
            htags = [h.lstrip("#").strip() for h in re.findall(r"#([A-Za-z0-9_À-ỹ]+)", desc)]
            s["tags"] = htags or ["shorts", "daily why", "kien thuc"]
    return plan


from pydantic import BaseModel as _PydanticBaseModel, Field as _PydanticField


class NativeShortUploadRequest(_PydanticBaseModel):
    slot: int = 1
    title: str = ""
    description: str = ""
    tags: list[str] = _PydanticField(default_factory=list)
    pinned_comment: str = ""
    publish_at: str = ""
    privacy_status: str = "private"
    account_id: str = ""
    thumbnail_filename: str = ""
    localization_preset: str = "global_15"


@app.post("/api/projects/{slug}/shorts/upload-native")
def api_upload_native_short(slug: str, body: NativeShortUploadRequest) -> dict[str, Any]:
    """Save SEO edits and upload a Native 9:16 Short (#1..#3) to YouTube with smart schedule & likes hidden."""
    from datetime import datetime, timedelta, timezone
    from backend.services.youtube_uploader import generate_youtube_localizations, upload_video_to_youtube

    pdir = orchestrator.project_dir(slug)
    out_dir = pdir / "out"
    slot = max(1, min(3, int(body.slot or 1)))
    video_path = out_dir / f"short_{slot:02d}.mp4"
    if not video_path.is_file():
        raise HTTPException(status_code=400, detail=f"Chưa dựng {video_path.name}. Hãy bấm Dựng #{slot} (9:16) trước.")

    plan_path = out_dir / "shorts_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {"slug": slug, "shorts": []}
    seg = next((s for s in plan.get("shorts", []) if int(s.get("slot", 0)) == slot), None)

    eff_title = (body.title or (seg or {}).get("short_title") or f"{slug} #shorts").strip()[:100]
    eff_desc = (body.description or (seg or {}).get("short_description") or "").strip()[:5000]
    eff_tags = [t.strip() for t in (body.tags or []) if t.strip()][:25]
    eff_comment = (body.pinned_comment or (seg or {}).get("pinned_comment") or "").strip()

    # Persist SEO edits back into shorts_plan.json
    if seg is not None:
        seg["short_title"] = eff_title
        seg["short_description"] = eff_desc
        seg["tags"] = eff_tags
        seg["pinned_comment"] = eff_comment
        plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")

    # Convert local YYYY-MM-DDTHH:MM (VN +07:00) to UTC ISO if provided
    publish_iso: str | None = None
    if body.publish_at.strip():
        raw_p = body.publish_at.strip()
        try:
            if raw_p.endswith("Z") or "+" in raw_p[10:]:
                publish_iso = raw_p
            else:
                vn_tz = timezone(timedelta(hours=7))
                dt_local = datetime.fromisoformat(raw_p).replace(tzinfo=vn_tz)
                publish_iso = dt_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            publish_iso = None

    thumb_path: Path | None = None
    if body.thumbnail_filename and body.thumbnail_filename != "__none__":
        cand = out_dir / Path(body.thumbnail_filename).name
        if cand.is_file():
            thumb_path = cand
    if thumb_path is None:
        for pat in (f"short_{slot:02d}_thumbnail.png", f"short_{slot:02d}_thumb_01.png", "short_thumbnail_02.png", "short_thumbnail_01.png"):
            cand = out_dir / pat
            if cand.is_file():
                thumb_path = cand
                break

    settings = load_settings()
    st = orchestrator.load_state(slug)
    src_lang = "vi" if str(getattr(st, "language", "vi") or "vi").lower().startswith("vi") else "en"
    locs = None
    if body.localization_preset and body.localization_preset != "none":
        try:
            locs = generate_youtube_localizations(
                eff_title,
                eff_desc,
                source_lang=src_lang,
                preset=body.localization_preset,
                settings=settings,
                cache_path=out_dir / f"short_{slot:02d}_localizations.json",
            ) or None
        except Exception:
            locs = None

    try:
        up = upload_video_to_youtube(
            video_path=video_path,
            title=eff_title,
            description=eff_desc,
            tags=eff_tags or None,
            privacy_status="private" if publish_iso else (body.privacy_status or "private"),
            publish_at_iso=publish_iso,
            thumbnail_path=thumb_path,
            category_id="27",
            account_id=body.account_id or None,
            default_language=src_lang,
            public_stats_viewable=False,
            localizations=locs,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    res_path = out_dir / "youtube_upload_result.json"
    existing = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else {}
    existing[f"short_{slot:02d}"] = up
    if slot == 1:
        existing["short"] = up
    res_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "slot": slot, "upload": up}


@app.post("/api/projects/{slug}/shorts/export-native-prompts")
def api_export_native_short_prompts(slug: str, count: int = 0) -> dict[str, Any]:
    """Plan 1-3 self-contained 'Aha!' Shorts (#053 Gold Standard) and export dedicated 9:16 vertical Flow prompts."""
    from backend.pipeline.step_shorts import export_native_short_prompts

    try:
        st = orchestrator.load_state(slug)
        pdir = orchestrator.project_dir(slug)
        settings = load_settings()
        plan = export_native_short_prompts(pdir, slug, st.title, settings, short_count=count)
        return {"ok": True, **plan}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/shorts/open-prompt")
def api_open_native_short_prompt(slug: str, slot: int = 1) -> dict[str, Any]:
    pdir = orchestrator.project_dir(slug)
    pfile = pdir / "src" / f"short_{max(1, min(3, slot)):02d}_prompts_{slug}.txt"
    if not pfile.exists():
        raise HTTPException(status_code=404, detail=f"Prompt file not found: {pfile.name}")
    try:
        os.startfile(str(pfile))
    except Exception:
        pass
    return {"ok": True, "opened": str(pfile)}


@app.post("/api/projects/{slug}/shorts/build-native")
def api_build_native_vertical_short(slug: str, slot: int = 1, downloads_folder: str = "") -> dict[str, Any]:
    """Build a 100% full-screen 1080x1920 Native 9:16 Short for slot 1..3."""
    from backend.pipeline.step_shorts import build_native_vertical_short

    try:
        pdir = orchestrator.project_dir(slug)
        settings = load_settings()
        dl_path = (Path.home() / "Downloads" / downloads_folder.strip()) if downloads_folder.strip() else None
        res = build_native_vertical_short(pdir, slug, settings, slot=slot, downloads_dir=dl_path)
        return {"ok": True, "slot": slot, "result": res}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects/{slug}/thumbnails/{filename}")
def api_serve_thumbnail(slug: str, filename: str) -> FileResponse:
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    pdir = orchestrator.project_dir(slug)
    for base in (pdir / "out", pdir / "src" / "thumbnails", pdir / "src" / "short_thumbnails"):
        candidate = base / filename
        if candidate.is_file():
            return FileResponse(str(candidate))
    raise HTTPException(status_code=404, detail=f"Thumbnail '{filename}' not found.")


@app.get("/api/projects/{slug}/media/{kind}")
def api_serve_media(slug: str, kind: str) -> FileResponse:
    pdir = orchestrator.project_dir(slug)
    mapping = {
        "video": pdir / "out" / "output.mp4",
        "short": pdir / "out" / "short_promo.mp4",
        "short_01": pdir / "out" / "short_01.mp4",
        "short_02": pdir / "out" / "short_02.mp4",
        "short_03": pdir / "out" / "short_03.mp4",
        "tiktok": pdir / "out" / "tiktok_full.mp4",
        "srt": pdir / "out" / "output.srt",
        "voice": pdir / "src" / "voice.mp3",
        "flow_queue": pdir / "src" / f"image_prompts_{slug}.txt",
        "video_motion_prompts": pdir / "src" / f"video_motion_prompts_{slug}.txt",
    }
    path = mapping.get(kind)
    if not path or not path.exists():
        if kind == "voice":
            mp3s = list((pdir / "src").glob("*.mp3"))
            if mp3s:
                path = mp3s[0]
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail=f"Media '{kind}' not found.")
    if kind in {"flow_queue", "video_motion_prompts", "srt"}:
        return FileResponse(str(path), filename=path.name, media_type="text/plain; charset=utf-8")
    return FileResponse(str(path))


@app.get("/api/projects/{slug}/characters")
def api_get_project_characters(slug: str) -> dict[str, Any]:
    pdir = orchestrator.project_dir(slug)
    state = orchestrator.load_state(slug)
    return extract_episode_characters(pdir, slug, category=state.category, language=state.language)


@app.post("/api/projects/{slug}/characters")
def api_save_project_characters(slug: str, payload: dict[str, Any]) -> dict[str, Any]:
    pdir = orchestrator.project_dir(slug)
    state = orchestrator.load_state(slug)
    chars = payload.get("characters") or []
    cast_locked = payload.get("cast_locked")
    return save_episode_characters(
        pdir,
        slug,
        chars,
        cast_locked=cast_locked if isinstance(cast_locked, bool) else None,
        category=state.category,
        language=state.language,
    )


@app.post("/api/projects/{slug}/characters/{char_id}/ref-image")
def api_upload_character_ref_image(slug: str, char_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    import base64

    pdir = orchestrator.project_dir(slug)
    state = orchestrator.load_state(slug)
    series_name = _detect_series_name(pdir, state.category)
    data_url = str(payload.get("data_url") or "")
    filename = str(payload.get("filename") or "ref.png")
    if "," in data_url:
        data_url = data_url.split(",", 1)[1]
    try:
        raw = base64.b64decode(data_url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Dữ liệu ảnh không hợp lệ: {exc}") from exc
    if not raw:
        raise HTTPException(status_code=400, detail="File ảnh trống.")
    save_character_ref_image(series_name, char_id, raw, filename)
    return extract_episode_characters(pdir, slug, category=state.category, language=state.language)


@app.get("/api/projects/{slug}/characters/{char_id}/ref-image")
def api_get_character_ref_image(slug: str, char_id: str) -> FileResponse:
    pdir = orchestrator.project_dir(slug)
    state = orchestrator.load_state(slug)
    series_name = _detect_series_name(pdir, state.category)
    ref_path = get_character_ref_image_path(series_name, char_id)
    if not ref_path or not ref_path.is_file():
        raise HTTPException(status_code=404, detail="Chưa có ảnh mẫu cho nhân vật này.")
    return FileResponse(str(ref_path))


@app.post("/api/projects/{slug}/export-video-motion")
def api_export_video_motion(slug: str) -> dict[str, Any]:
    """Copy video_motion_prompts_<slug>.txt to Downloads/<flow_folder>/ and return exact paths."""
    pdir = orchestrator.project_dir(slug)
    state = orchestrator.load_state(pdir)
    src_file = pdir / "src" / f"video_motion_prompts_{slug}.txt"
    if not src_file.exists():
        raise HTTPException(status_code=404, detail="Chưa có file video_motion_prompts (cần chạy Stage 5 cho 3D trước).")
    settings = load_settings()
    dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
    folder_name = state.flow_folder_name or slug
    target_dir = dl_root / folder_name
    target_dir.mkdir(parents=True, exist_ok=True)
    dst_file = target_dir / src_file.name
    shutil.copy2(src_file, dst_file)
    return {
        "ok": True,
        "filename": src_file.name,
        "folder_name": folder_name,
        "target_dir": str(target_dir),
        "saved_path": str(dst_file),
    }


@app.post("/api/voice/preview")
def api_preview_voice(req: PreviewVoiceRequest) -> FileResponse:
    """Generate a quick 10-15s expressive voice sample for previewing tone."""
    settings = load_settings()
    engine = req.tts_engine or settings.get("tts_engine", "gemini_tts")
    sample_text = req.text.strip()[:420] or (
        "You wake up when your body is ready. No alarm, no schedule. "
        "For 99% of human history, this wasn't a hypothetical. Sounds peaceful, right? Here's the catch."
    )
    out_file = Path(tempfile.gettempdir()) / "hu_studio_voice_preview.mp3"
    try:
        if engine == "kokoro_tts":
            synthesize_kokoro_tts(
                sample_text,
                out_file,
                voice=req.voice or settings.get("kokoro_tts_voice", DEFAULT_KOKORO_VOICE),
            )
        elif engine == "vieneu_tts":
            synthesize_vieneu_tts(
                sample_text,
                out_file,
                settings.get("vieneu_api_key", ""),
                voice=req.voice or settings.get("vieneu_tts_voice", DEFAULT_VIENEU_VOICE),
                emotion=settings.get("vieneu_tts_emotion", "storytelling"),
            )
        elif engine == "gemini_tts":
            client = GeminiClient(get_gemini_api_keys(settings))
            client.synthesize_long_script_mp3(
                sample_text,
                out_file,
                model=settings.get("gemini_tts_model", "gemini-3.8-flash-tts"),
                voice_name=req.voice or settings.get("gemini_tts_voice", "Charon"),
                style_prompt=req.style or settings.get("gemini_tts_style", ""),
            )
        else:
            synthesize_dynamic_edge_tts(
                sample_text,
                out_file,
                voice=req.voice or settings.get("edge_tts_voice", "en-US-AndrewNeural"),
            )
        return FileResponse(str(out_file), media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    orchestrator.register_ws(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        orchestrator.unregister_ws(ws)


# Serve built React frontend when available
FRONTEND_DIST = APP_ROOT / "frontend" / "dist"
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    meipass_dist = Path(sys._MEIPASS) / "frontend_dist"
    if meipass_dist.exists():
        FRONTEND_DIST = meipass_dist

if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        candidate = FRONTEND_DIST / full_path
        if candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))


def _pick_free_port(preferred: int = 8765) -> int:
    for cand in (preferred, preferred + 1, preferred + 2, preferred + 3, preferred + 4):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", cand)) != 0:
                return cand
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def launch_desktop() -> None:
    """Start FastAPI in background thread and open native lightweight WebView2 desktop window."""
    install_windows_no_window_patch()
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")

    port = _pick_free_port(8765)
    url = f"http://127.0.0.1:{port}"

    server_thread = threading.Thread(
        target=lambda: uvicorn.run(app, host="127.0.0.1", port=port, log_config=None),
        daemon=True,
    )
    server_thread.start()

    # Wait briefly for server socket
    for _ in range(40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)

    if "--headless" in sys.argv:
        print(f"History Unpacked Studio API running at {url}")
        server_thread.join()
        return

    import webview

    webview.create_window(
        "Studio Render Video AI",
        url=url,
        width=1360,
        height=880,
        min_size=(1060, 700),
        text_select=True,
    )
    webview.start()


if __name__ == "__main__":
    launch_desktop()
