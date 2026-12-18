"""Cloudflare Workers AI (FLUX.1-schnell) parallel in-app image generation.

Supports both:
- Generating ALL Stage 6 scene + thumbnail images in parallel (8 threads, no browser/Google Flow)
- Auto-filling only missing slots
Uses Cloudflare's 10,000 free Neurons/day tier (~100+ 16:9 images/day at 0 VND, zero watermark).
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
from .h2dev_bridge import analyze_missing_images, parse_prompt_file, parse_thumbnail_prompts

CF_FLUX_MODEL = "@cf/black-forest-labs/flux-1-schnell"
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()


class CloudflareImageError(RuntimeError):
    pass


def generate_cloudflare_image(
    prompt: str,
    *,
    account_id: str,
    api_token: str,
    steps: int = 4,
) -> bytes:
    """Call Cloudflare Workers AI FLUX.1-schnell and return PNG/JPEG bytes."""
    acc = (account_id or "").strip()
    tok = (api_token or "").strip()
    if not acc or not tok:
        raise CloudflareImageError("Chưa cấu hình Cloudflare Account ID hoặc API Token trong Settings.")

    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{CF_FLUX_MODEL}"
    last_err = ""
    for attempt in range(3):
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
            json={"prompt": prompt, "num_steps": max(1, min(8, int(steps)))},
            timeout=90,
        )
        if resp.status_code == 429 or resp.status_code >= 500:
            last_err = f"Cloudflare AI HTTP {resp.status_code}: {resp.text[:200]}"
            time.sleep(1.5 * (attempt + 1))
            continue
        if resp.status_code >= 400:
            raise CloudflareImageError(f"Cloudflare AI HTTP {resp.status_code}: {resp.text[:300]}")

        ctype = (resp.headers.get("content-type") or "").lower()
        if "application/json" in ctype:
            data = resp.json()
            if not data.get("success", True):
                raise CloudflareImageError(f"Cloudflare AI error: {data.get('errors') or data}")
            b64 = ((data.get("result") or {}).get("image") or "").strip()
            if not b64:
                raise CloudflareImageError("Cloudflare AI did not return image data.")
            return base64.b64decode(b64)
        return resp.content
    raise CloudflareImageError(last_err or "Cloudflare AI failed after retries.")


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
    """Generate missing (or all) scene images in parallel inside the app without Google Flow."""
    settings = settings or load_settings()
    acc = str(settings.get("cloudflare_account_id") or "").strip()
    tok = str(settings.get("cloudflare_api_token") or "").strip()
    if not acc or not tok:
        raise CloudflareImageError("Chưa cấu hình Cloudflare Account ID hoặc API Token trong Settings → Kênh YouTube.")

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
            existing = list(thumb_dir.glob(f"{tag}*"))
            if not existing:
                thumb_tasks.append((tag, tprompt))

    total = len(missing_nums) + len(thumb_tasks)
    if total == 0:
        return {"filled": 0, "remaining_missing": 0, "message": "Đã đủ toàn bộ ảnh."}

    if slug:
        with _JOBS_LOCK:
            _JOBS[slug] = {"status": "running", "done": 0, "total": total, "errors": 0, "message": f"Đang vẽ 0/{total} ảnh (8 luồng)..."}

    generated: list[str] = []
    errors = 0

    def _run_scene(num: int) -> str:
        mm, ss, full_line = parsed[num - 1]
        prompt_text = re.sub(r"^\[\d{2}:\d{2}\]\s*", "", full_line).strip()
        img_bytes = generate_cloudflare_image(prompt_text, account_id=acc, api_token=tok, steps=4)
        mmss = f"{mm}{ss}"
        out_name = f"{num:03d}-[{mmss}]_cf_flux.png"
        (image_dir / out_name).write_bytes(img_bytes)
        return out_name

    def _run_thumb(tag: str, full_line: str) -> str:
        prompt_text = re.sub(r"^\[THUMB\d+\]\s*", "", full_line, flags=re.IGNORECASE).strip()
        img_bytes = generate_cloudflare_image(prompt_text, account_id=acc, api_token=tok, steps=4)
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
                        "message": f"Đang vẽ trong app: {done_count}/{total} ảnh (8 luồng song song)...",
                    }

    after = analyze_missing_images(prompts_path, image_dir, downloads_dir, thumb_dir=thumb_dir)
    res = {
        "filled": len(generated),
        "errors": errors,
        "files": sorted(generated),
        "remaining_missing": after.get("missing_count", 0),
        "missing_ranges": after.get("missing_ranges", ""),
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
    acc = str(settings.get("cloudflare_account_id") or "").strip()
    tok = str(settings.get("cloudflare_api_token") or "").strip()
    if not acc or not tok:
        raise CloudflareImageError("Chưa cấu hình Cloudflare Account ID hoặc API Token trong Settings → Kênh YouTube.")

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
                max_slots=200,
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
