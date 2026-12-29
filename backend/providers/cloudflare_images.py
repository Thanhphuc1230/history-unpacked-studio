"""Cloudflare Workers AI (FLUX.1-schnell) multi-account parallel in-app image generation.

Supports:
- Multiple Cloudflare accounts with automatic round-robin & instant failover/switch on 429 / quota / neurons limit
- Backward compatibility with legacy single cloudflare_account_id / cloudflare_api_token fields
- Generating ALL Stage 6 scene + thumbnail images in parallel (8 threads, no browser/Google Flow)
- Auto-filling only missing slots
Uses Cloudflare's 10,000 free Neurons/day per account (~100+ 16:9 images/day each at 0 VND, zero watermark).
"""

from __future__ import annotations

import base64
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import requests

from ..config import load_settings
from .image_flow_bridge import analyze_missing_images, parse_prompt_file, parse_thumbnail_prompts

CF_FLUX_MODEL = "@cf/black-forest-labs/flux-1-schnell"
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()

_POOL_LOCK = threading.Lock()
_POOL_CURSOR = 0
_LIMITED_UNTIL: dict[str, float] = {}


class CloudflareImageError(RuntimeError):
    pass


def get_cloudflare_accounts(settings: dict[str, Any] | None = None, *, include_disabled: bool = False) -> list[dict[str, Any]]:
    """Return configured Cloudflare accounts (multi-account list + legacy single-account fallback)."""
    settings = settings or load_settings()
    raw_list = settings.get("cloudflare_accounts") or []
    accounts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            continue
        acc_id = str(item.get("account_id") or "").strip()
        tok = str(item.get("api_token") or "").strip()
        enabled = bool(item.get("enabled", True))
        if not acc_id or not tok:
            continue
        dedup_key = f"{acc_id}:{tok[:16]}"
        if dedup_key in seen:
            continue
        if not include_disabled and not enabled:
            continue
        seen.add(dedup_key)
        accounts.append(
            {
                "name": str(item.get("name") or f"Cloudflare #{idx + 1}").strip(),
                "account_id": acc_id,
                "api_token": tok,
                "enabled": enabled,
            }
        )
    # Backward compatibility with single legacy fields
    legacy_acc = str(settings.get("cloudflare_account_id") or "").strip()
    legacy_tok = str(settings.get("cloudflare_api_token") or "").strip()
    if legacy_acc and legacy_tok and legacy_acc not in seen:
        accounts.append(
            {
                "name": "Cloudflare (Mặc định)",
                "account_id": legacy_acc,
                "api_token": legacy_tok,
                "enabled": True,
            }
        )
    return accounts


def has_cloudflare_account(settings: dict[str, Any] | None = None) -> bool:
    return len(get_cloudflare_accounts(settings)) > 0


def reset_cloudflare_limits() -> None:
    with _POOL_LOCK:
        _LIMITED_UNTIL.clear()


def get_cloudflare_pool_status(settings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Return safe status per account (never exposes API tokens)."""
    now = time.time()
    out: list[dict[str, Any]] = []
    for acc in get_cloudflare_accounts(settings, include_disabled=True):
        until = _LIMITED_UNTIL.get(acc["account_id"], 0.0)
        rem = max(0, int(until - now))
        out.append(
            {
                "name": acc["name"],
                "account_id": acc["account_id"],
                "enabled": acc["enabled"],
                "limited": rem > 0,
                "cooldown_sec": rem,
            }
        )
    return out


def _is_limit_error(status_code: int, text: str) -> bool:
    if status_code == 429:
        return True
    low = (text or "").lower()
    return any(k in low for k in ("quota", "limit", "neuron", "rate limit", "too many requests", "allocation", "exceeded"))


def _pick_ordered_accounts(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Round-robin order putting non-limited accounts first."""
    global _POOL_CURSOR
    now = time.time()
    with _POOL_LOCK:
        n = len(accounts)
        if n == 0:
            return []
        start = _POOL_CURSOR % n
        _POOL_CURSOR = (_POOL_CURSOR + 1) % n
        rotated = accounts[start:] + accounts[:start]
        ready = [a for a in rotated if _LIMITED_UNTIL.get(a["account_id"], 0.0) <= now]
        cooling = [a for a in rotated if _LIMITED_UNTIL.get(a["account_id"], 0.0) > now]
        return ready if ready else cooling


def _mark_limited(account_id: str, cooldown_sec: float = 3600.0) -> None:
    with _POOL_LOCK:
        _LIMITED_UNTIL[account_id] = max(_LIMITED_UNTIL.get(account_id, 0.0), time.time() + cooldown_sec)


def _pad_square_to_16_9(img_bytes: bytes) -> bytes:
    """Seamlessly extend square (1:1) FLUX images onto a 1920x1080 (16:9) flat-background canvas."""
    try:
        import io
        import numpy as np
        from PIL import Image

        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        w, h = im.size
        if abs((w / max(1, h)) - (16.0 / 9.0)) < 0.08:
            return img_bytes
        arr = np.array(im)
        edges = np.concatenate([arr[:, :8, :].reshape(-1, 3), arr[:, -8:, :].reshape(-1, 3)], axis=0)
        bg = tuple(int(x) for x in np.median(edges, axis=0))
        canvas = Image.new("RGB", (1920, 1080), bg)
        new_h = 1080
        new_w = max(1, int(round(w * (new_h / max(1, h)))))
        if new_w > 1920:
            new_w = 1920
            new_h = max(1, int(round(h * (new_w / max(1, w)))))
        scaled = im.resize((new_w, new_h), Image.Resampling.LANCZOS)
        canvas.paste(scaled, ((1920 - new_w) // 2, (1080 - new_h) // 2))
        buf = io.BytesIO()
        canvas.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return img_bytes


def generate_cloudflare_image(
    prompt: str,
    *,
    account_id: str,
    api_token: str,
    steps: int = 4,
) -> bytes:
    """Call Cloudflare Workers AI FLUX.1-schnell for a single account and return PNG/JPEG bytes."""
    acc = (account_id or "").strip()
    tok = (api_token or "").strip()
    if not acc or not tok:
        raise CloudflareImageError("Chưa cấu hình Cloudflare Account ID hoặc API Token trong Settings → Cloudflare AI.")

    safe_prompt = (prompt or "").strip()
    if len(safe_prompt) > 950:
        safe_prompt = safe_prompt[:950].rsplit(",", 1)[0].strip() or safe_prompt[:950]
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{CF_FLUX_MODEL}"
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        json={"prompt": safe_prompt, "steps": max(1, min(8, int(steps)))},
        timeout=90,
    )
    if resp.status_code >= 400:
        err_txt = resp.text[:300]
        if _is_limit_error(resp.status_code, err_txt):
            _mark_limited(acc, cooldown_sec=3600.0)
        raise CloudflareImageError(f"Cloudflare AI HTTP {resp.status_code}: {err_txt}")

    ctype = (resp.headers.get("content-type") or "").lower()
    if "application/json" in ctype:
        data = resp.json()
        if not data.get("success", True):
            err_s = str(data.get("errors") or data)
            if _is_limit_error(400, err_s):
                _mark_limited(acc, cooldown_sec=3600.0)
            raise CloudflareImageError(f"Cloudflare AI error: {err_s}")
        b64 = ((data.get("result") or {}).get("image") or "").strip()
        if not b64:
            raise CloudflareImageError("Cloudflare AI did not return image data.")
        return base64.b64decode(b64)
    return resp.content


def generate_cloudflare_image_with_pool(
    prompt: str,
    *,
    settings: dict[str, Any] | None = None,
    steps: int = 4,
) -> bytes:
    """Generate an image rotating across all enabled Cloudflare accounts, auto-switching on limit."""
    accounts = get_cloudflare_accounts(settings)
    if not accounts:
        raise CloudflareImageError("Chưa có tài khoản Cloudflare AI nào được bật trong Settings → Cloudflare AI.")

    ordered = _pick_ordered_accounts(accounts)
    last_err = ""
    for acc in ordered:
        try:
            return generate_cloudflare_image(
                prompt,
                account_id=acc["account_id"],
                api_token=acc["api_token"],
                steps=steps,
            )
        except Exception as exc:  # noqa: BLE001
            last_err = f"{acc['name']}: {exc}"
            err_low = str(exc).lower()
            if "http 429" in err_low or any(k in err_low for k in ("quota", "limit", "neuron", "exceeded")):
                _mark_limited(acc["account_id"], cooldown_sec=3600.0)
            elif "http 5" in err_low:
                _mark_limited(acc["account_id"], cooldown_sec=120.0)
            continue
    raise CloudflareImageError(f"Tất cả {len(ordered)} tài khoản Cloudflare đều lỗi/limit. Lỗi cuối: {last_err}")


def test_cloudflare_credentials(account_id: str, api_token: str) -> dict[str, Any]:
    """Verify Cloudflare token works for Workers AI."""
    img = generate_cloudflare_image(
        "minimalist white doodle lightbulb on cream background, flat 2D",
        account_id=account_id,
        api_token=api_token,
        steps=1,
    )
    return {"ok": len(img) > 500, "bytes": len(img), "model": CF_FLUX_MODEL}


def fill_missing_images_cloudflare(
    project_dir: Path,
    *,
    downloads_dir: Path | None = None,
    settings: dict[str, Any] | None = None,
    max_slots: int = 120,
    workers: int = 8,
    include_thumbnails: bool = False,
    slug: str | None = None,
) -> dict[str, Any]:
    """Generate missing (or all) scene images in parallel using the Cloudflare account pool."""
    settings = settings or load_settings()
    if not has_cloudflare_account(settings):
        raise CloudflareImageError("Chưa cấu hình tài khoản Cloudflare AI nào trong Settings → Cloudflare AI.")

    src_dir = project_dir / "src"
    image_dir = src_dir / "image"
    thumb_dir = src_dir / "thumbnails"
    image_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir.mkdir(parents=True, exist_ok=True)

    pfiles = sorted(src_dir.glob("image_prompts_*.txt"))
    if not pfiles:
        raise CloudflareImageError("Chưa có file image_prompts_*.txt ở Stage 5.")
    prompts_path = pfiles[0]

    status = analyze_missing_images(prompts_path, image_dir, downloads_dir, thumb_dir=thumb_dir)
    missing_nums: list[int] = list(status.get("missing_numbers") or [])[:max_slots]
    parsed = parse_prompt_file(prompts_path)

    thumb_tasks: list[tuple[str, str]] = []
    if include_thumbnails:
        for tag, tprompt in parse_thumbnail_prompts(prompts_path):
            existing = list(thumb_dir.glob(f"*{tag}*"))
            if not existing:
                thumb_tasks.append((tag, tprompt))

    total = len(missing_nums) + len(thumb_tasks)
    if total == 0:
        return {"filled": 0, "remaining_missing": 0, "message": "Đã đủ toàn bộ ảnh."}

    n_acc = len(get_cloudflare_accounts(settings))
    if slug:
        with _JOBS_LOCK:
            _JOBS[slug] = {
                "status": "running",
                "done": 0,
                "total": total,
                "errors": 0,
                "message": f"Đang vẽ 0/{total} ảnh ({workers} luồng · {n_acc} tài khoản Cloudflare)...",
            }

    generated: list[str] = []
    errors = 0

    def _run_scene(num: int) -> str:
        mm, ss, full_line = parsed[num - 1]
        prompt_text = re.sub(r"^\[\d{2}:\d{2}\]\s*", "", full_line).strip()
        img_bytes = _pad_square_to_16_9(generate_cloudflare_image_with_pool(prompt_text, settings=settings, steps=4))
        mmss = f"{mm}{ss}"
        out_name = f"{num:03d}-[{mmss}]_cf_flux.png"
        (image_dir / out_name).write_bytes(img_bytes)
        return out_name

    def _run_thumb(tag: str, full_line: str) -> str:
        prompt_text = re.sub(r"^\[THUMB\d+\]\s*", "", full_line, flags=re.IGNORECASE).strip()
        img_bytes = _pad_square_to_16_9(generate_cloudflare_image_with_pool(prompt_text, settings=settings, steps=4))
        tname = tag if tag.upper().startswith("THUMB") else f"THUMB{tag}"
        out_name = f"{tname}_cf_flux.png"
        (thumb_dir / out_name).write_bytes(img_bytes)
        return out_name

    done_count = 0
    with ThreadPoolExecutor(max_workers=max(1, min(10, workers))) as pool:
        futs = [pool.submit(_run_scene, n) for n in missing_nums if 1 <= n <= len(parsed)]
        futs += [pool.submit(_run_thumb, tag, pr) for tag, pr in thumb_tasks]
        for fut in as_completed(futs):
            done_count += 1
            try:
                generated.append(fut.result())
            except Exception:
                errors += 1
            if slug:
                with _JOBS_LOCK:
                    _JOBS[slug] = {
                        "status": "running",
                        "done": done_count,
                        "total": total,
                        "errors": errors,
                        "message": f"Đang vẽ trong app: {done_count}/{total} ảnh ({workers} luồng · {n_acc} tài khoản CF)...",
                    }

    after = analyze_missing_images(prompts_path, image_dir, downloads_dir, thumb_dir=thumb_dir)
    res = {
        "filled": len(generated),
        "errors": errors,
        "files": sorted(generated),
        "remaining_missing": after.get("missing_count", 0),
        "missing_ranges": after.get("missing_ranges", ""),
        "pool_status": get_cloudflare_pool_status(settings),
    }
    if slug:
        with _JOBS_LOCK:
            _JOBS[slug] = {
                "status": "done",
                "done": len(generated),
                "total": total,
                "errors": errors,
                "message": f"Hoàn tất vẽ {len(generated)}/{total} ảnh trong app! Còn thiếu: {res['remaining_missing']}.",
                **res,
            }
    return res


def start_in_app_image_job(
    slug: str,
    project_dir: Path,
    *,
    downloads_dir: Path | None = None,
    settings: dict[str, Any] | None = None,
    include_thumbnails: bool = True,
) -> dict[str, Any]:
    """Launch background 8-thread in-app image generation job for Stage 6."""
    settings = settings or load_settings()
    if not has_cloudflare_account(settings):
        raise CloudflareImageError("Chưa cấu hình tài khoản Cloudflare AI nào trong Settings → Cloudflare AI.")

    with _JOBS_LOCK:
        cur = _JOBS.get(slug)
        if cur and cur.get("status") == "running":
            return dict(cur)
        _JOBS[slug] = {"status": "running", "done": 0, "total": 0, "errors": 0, "message": "Đang khởi tạo 8 luồng vẽ ảnh..."}

    def _worker() -> None:
        try:
            fill_missing_images_cloudflare(
                project_dir,
                downloads_dir=downloads_dir,
                settings=settings,
                max_slots=250,
                workers=8,
                include_thumbnails=include_thumbnails,
                slug=slug,
            )
        except Exception as exc:  # noqa: BLE001
            with _JOBS_LOCK:
                _JOBS[slug] = {"status": "error", "done": 0, "total": 0, "errors": 1, "message": str(exc)}

    threading.Thread(target=_worker, daemon=True, name=f"cf-img-{slug}").start()
    return get_in_app_image_job(slug)


def get_in_app_image_job(slug: str) -> dict[str, Any]:
    with _JOBS_LOCK:
        return dict(_JOBS.get(slug) or {"status": "idle", "done": 0, "total": 0, "errors": 0, "message": ""})
