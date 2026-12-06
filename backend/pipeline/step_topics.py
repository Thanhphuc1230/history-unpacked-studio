"""Stage 1: Generate 5 viral YouTube topic ideas (EN / VI) from a Master Prompt."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from backend.providers.ai_cache import ai_cache
from backend.providers.ai_router import AITextClient
from backend.providers.token_optimizer import distill_master_prompt


def slugify_topic(title: str) -> str:
    """Convert an English or Vietnamese video title into a clean ASCII lowercase hyphenated slug."""
    s = title.lower().strip().replace("đ", "d").replace("Đ", "d")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[_\-/]+", " ", s)
    s = re.sub(r"[^a-z0-9\s]", "", s)
    parts = [p for p in re.split(r"\s+", s.strip()) if p][:10]
    return "-".join(parts) or "untitled-video"


def _detect_prompt_language(master_prompt: str, requested_language: str = "") -> str:
    req = (requested_language or "").strip().lower()
    if req in ("vi", "en"):
        return req
    sample = master_prompt[:2000].lower()
    vi_signals = ("tiếng việt", "kịch bản", "ngách", "giọng kể", "người xem", "chủ đề")
    hits = sum(1 for sig in vi_signals if sig in sample)
    return "vi" if hits >= 2 else "en"


def generate_topic_ideas(
    master_prompt: str,
    *,
    settings: dict[str, Any],
    niche_hint: str = "",
    language: str = "",
    completed_topics: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Return 5 structured viral topic ideas in the requested/detected language, excluding completed topics."""
    client = AITextClient(settings)
    eff_lang = _detect_prompt_language(master_prompt, language)
    extra = f"\nAdditional focus requested by creator: {niche_hint.strip()}" if niche_hint.strip() else ""

    avoid_block = ""
    if completed_topics:
        lines = "\n".join(
            f"- {item.get('title', item.get('slug', ''))} (slug: {item.get('slug', '')})"
            for item in completed_topics
        )
        avoid_block = f"""
ALREADY PRODUCED VIDEOS — STRICTLY DO NOT DUPLICATE OR OVERLAP THESE TOPICS/ANGLES:
{lines}
All 5 new ideas MUST explore completely fresh, distinct topics and angles (do NOT repeat any topic listed above).
"""

    system_dna, saved_tok = distill_master_prompt(master_prompt, "topics")
    ai_cache.record_compression_savings(saved_tok)

    if eff_lang == "vi":
        prompt = f"""Thực hiện GIAI ĐOẠN 1 (Đề xuất 5 Chủ đề Viral) cho kênh YouTube TIẾNG VIỆT dựa trên Master Prompt trong system instructions.
{extra}
{avoid_block}

QUY TẮC NGÔN NGỮ & TIÊU ĐỀ VIRAL BẮT BUỘC:
- Toàn bộ "title", "angle", và "hook_preview" PHẢI viết 100% bằng TIẾNG VIỆT tự nhiên, cuốn hút, kích thích tò mò (TUYỆT ĐỐI KHÔNG viết tiếng Anh).
- TRONG MỖI TIÊU ĐỀ ("title"), PHẢI nhấn mạnh 1–2 từ khóa cảm xúc đắt giá bằng CHỮ IN HOA để kéo CTR cực mạnh (vd: "Những Cách Sinh Tồn ĐIÊN RỒ NHẤT Của Người Cổ Đại", "Chuyện Gì Xảy Ra Khi Bạn BỎ CÀ PHÊ 30 Ngày?", "Sự Thật ĐÁNG SỢ Đằng Sau Giấc Ngủ Lúc 2 Giờ Sáng").
- "slug" viết bằng chữ thường không dấu nối bằng dấu gạch ngang "-" (4-7 từ, vd: tai-sao-nao-nhac-ky-uc-xau-ho).

Trả về ĐÚNG 1 mảng JSON gồm 5 object, mỗi object có các trường:
- "title": Tiêu đề YouTube tiếng Việt gây tò mò (< 75 ký tự)
- "angle": Nhãn góc khai thác bằng tiếng Việt ngắn gọn (vd: "Bí mật Cơ thể", "Tâm lý Đời thường", "Góc nhìn Bất ngờ", "Thử nghiệm 30 Ngày", "POV Giả định")
- "hook_preview": 1 câu mở đầu ngôi thứ 2 ("bạn") cực cuốn bằng tiếng Việt
- "slug": slug không dấu chữ thường nối bằng dấu gạch ngang "-"

Chỉ trả về mảng JSON hợp lệ, không thêm chữ thừa."""
    else:
        prompt = f"""Execute STAGE 1 (Topic Ideation) for this YouTube channel.
{extra}
{avoid_block}

Generate exactly 5 high-CTR, viral English YouTube video topic ideas matching the Channel DNA and Proven Viral Topic Angles in your system instructions.
TITLE CTR RULE: Every "title" MUST capitalize 1–2 explosive power words in ALL-CAPS for maximum scroll-stopping contrast (e.g., "The CRAZIEST Survival Methods Used by Ancient Humans", "How Ancient Humans Survived WITHOUT Fire", "Why You Wouldn't Last 24 HOURS in the Ice Age").
Return a JSON array of 5 objects, each with:
- "title": High-CTR curiosity-driven English title (< 70 chars) with 1–2 strategic ALL-CAPS power words
- "angle": Short label of the viral angle (e.g., "Survival Hook", "Everyday Taboo", "Counterintuitive Twist", "POV Scenario", "What If")
- "hook_preview": A punchy 1-sentence 2nd-person opening hook preview ("You wake up...")
- "slug": Short lowercase-hyphen-slug (4-7 words max, e.g., how-ancient-humans-survived-ice-age)

Return ONLY valid JSON array."""

    data: Any = client.generate_json(
        prompt,
        system_instruction=system_dna,
        temperature=0.85,
        high_quality=False,
        use_cache=False,
    )
    if isinstance(data, dict) and "topics" in data:
        data = data["topics"]
    if not isinstance(data, list):
        raise ValueError("Expected JSON list of 5 topics from AI.")

    ideas: list[dict[str, str]] = []
    for item in data[:5]:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        title = str(item["title"]).strip()
        ideas.append(
            {
                "title": title,
                "angle": str(item.get("angle", "Góc khai thác" if eff_lang == "vi" else "Viral Angle")).strip(),
                "hook_preview": str(item.get("hook_preview", "")).strip(),
                "slug": slugify_topic(str(item.get("slug") or title)),
            }
        )
    return ideas
