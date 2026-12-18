"""Cloudflare Workers AI (FLUX.1-schnell) free image generation fallback.

Used in Stage 6 to auto-fill missing image slots (or run browser-free) using
Cloudflare's 10,000 free Neurons/day tier.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

import requests

from ..config import load_settings
from .h2dev_bridge import analyze_missing_images, parse_prompt_file

CF_FLUX_MODEL = "@cf/black-forest-labs/flux-1-schnell"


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
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        json={"prompt": prompt, "num_steps": max(1, min(8, int(steps)))},
        timeout=90,
    )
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
    max_slots: int = 25,
) -> dict[str, Any]:
    """Generate only missing scene slots from image_prompts_*.txt into src/image/."""
    settings = settings or load_settings()
    acc = str(settings.get("cloudflare_account_id") or "").strip()
    tok = str(settings.get("cloudflare_api_token") or "").strip()

    src_dir = project_dir / "src"
    image_dir = src_dir / "image"
    thumb_dir = src_dir / "thumbnails"
    image_dir.mkdir(parents=True, exist_ok=True)

    pfiles = sorted(src_dir.glob("image_prompts_*.txt"))
    if not pfiles:
        raise CloudflareImageError("Chưa có file image_prompts_*.txt ở Stage 5.")
    prompts_path = pfiles[0]

    status = analyze_missing_images(prompts_path, image_dir, downloads_dir, thumb_dir=thumb_dir)
    missing_nums: list[int] = list(status.get("missing_numbers") or [])
    if not missing_nums:
        return {"filled": 0, "remaining_missing": 0, "message": "Không còn ảnh thiếu."}

    parsed = parse_prompt_file(prompts_path)
    generated: list[str] = []
    for num in missing_nums[:max_slots]:
        if not (1 <= num <= len(parsed)):
            continue
        ts, prompt_text, _ = parsed[num - 1]
        img_bytes = generate_cloudflare_image(prompt_text, account_id=acc, api_token=tok, steps=4)
        mmss = re.sub(r"[^0-9]", "", ts).zfill(4)[:4]
        out_name = f"{num:03d}-[{mmss}]_cf_flux.png"
        (image_dir / out_name).write_bytes(img_bytes)
        generated.append(out_name)

    after = analyze_missing_images(prompts_path, image_dir, downloads_dir, thumb_dir=thumb_dir)
    return {
        "filled": len(generated),
        "files": generated,
        "remaining_missing": after.get("missing_count", 0),
        "missing_ranges": after.get("missing_ranges", ""),
    }
