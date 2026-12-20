"""Stage 1: Generate 5 viral YouTube topic ideas (EN / VI) from a Master Prompt."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from backend.config import get_channel_profile
from backend.providers.ai_cache import ai_cache
from backend.providers.ai_router import AITextClient
from backend.providers.channel_memory import load_profile_memory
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


def _build_competitor_research_block(profile_id: str) -> str:
    """Build compact competitor outlier & breakout title reference block for Stage 1."""
    mem = load_profile_memory(profile_id)
    keywords = [str(k).strip() for k in (mem.get("niche_keywords") or []) if str(k).strip()]
    breakouts = [str(b).strip() for b in (mem.get("breakout_examples") or []) if str(b).strip()]
    competitors = [
        f"{c.get('name', '')}: {c.get('notes', '')}".strip(": ")
        for c in (mem.get("competitor_channels") or [])
        if isinstance(c, dict) and (c.get("name") or c.get("notes"))
    ]
    parts: list[str] = []
    if keywords:
        parts.append("Niche Keywords: " + ", ".join(keywords[:8]))
    if competitors:
        parts.append("Competitor Style Notes: " + " | ".join(competitors[:5]))
    if breakouts:
        parts.append("Breakout Titles (analyze curiosity gap & hook, DO NOT copy verbatim):\n- " + "\n- ".join(breakouts[:8]))
    if not parts:
        return ""
    return "[COMPETITOR & BREAKOUT REFERENCE]\n" + "\n".join(parts)


def generate_topic_ideas(
    master_prompt: str,
    *,
    settings: dict[str, Any],
    niche_hint: str = "",
    language: str = "",
    channel_profile: str = "",
    completed_topics: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Return 5 structured viral topic ideas from competitor breakout research, excluding completed topics."""
    client = AITextClient(settings)
    eff_lang = _detect_prompt_language(master_prompt, language)
    eff_profile = get_channel_profile(channel_profile, eff_lang)["id"]
    research_block = _build_competitor_research_block(eff_profile)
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
        prompt = f"""Thực hiện GIAI ĐOẠN 1 (Nghiên cứu Đối thủ & Đề xuất 5 Chủ đề Viral) cho kênh YouTube TIẾNG VIỆT dựa trên Master Prompt trong system instructions.
{research_block}
{extra}
{avoid_block}

QUY TẮC NGÔN NGỮ & NGHIÊN CỨU ĐỘT PHÁ (OUTLIER RESEARCH):
- Phân tích mô-típ gây tò mò (curiosity gap / contrarian hook) từ các tiêu đề breakout & đối thủ ở trên, sau đó đề xuất **5 ý tưởng MỚI có góc tiếp cận khác biệt** (KHÔNG sao chép nguyên văn tiêu đề mẫu, KHÔNG trùng với danh sách đã làm).
- Toàn bộ "title", "angle", "hook_preview", "why_it_works" PHẢI viết 100% bằng TIẾNG VIỆT tự nhiên, cuốn hút.
- QUY TẮC ĐẶT TIÊU ĐỀ ("title") CHUẨN CTR KIỂU VẼ KHOA HỌC / DAILY WHY (**dưới 68 ký tự**):
  * Ưu tiên 5 công thức đã chứng minh bùng nổ view (150K–887K views):
    1. So sánh đối đầu: "A vs B: Cái nào khó/hại/tốn não hơn?"
    2. Thang đo cực hạn: "... khó đến mức nào?" hoặc "Tại sao A nhìn đơn giản nhưng lại phức tạp gấp hàng tỷ lần B?"
    3. Tác động não bộ: "[Hành động X] sẽ làm gì bộ não của bạn?"
    4. Nén gọn lịch sử/bí mật: "Toàn bộ lịch sử [X] trong 11 phút!"
    5. Đối chiếu Việt Nam / tên khái niệm kêu: "[Nước A] có X, [Nước B] có Y. Vậy Việt Nam có gì?"
  * Viết tự nhiên (sentence case), rõ ràng, có con số hoặc câu hỏi tranh luận — **KHÔNG viết HOA cả câu**, KHÔNG dùng sáo ngữ "KẾT QUẢ BẤT NGỜ", "MÀ BẠN KHÔNG BIẾT".

Trả về ĐÚNG 1 mảng JSON gồm 5 object, mỗi object có các trường:
- "title": Tiêu đề YouTube tiếng Việt sắc gọn, giàu tò mò (< 68 ký tự)
- "angle": 1 câu ngắn nêu góc khai thác khác biệt so với đối thủ
- "hook_preview": Câu mở đầu 5 giây đầu tiên cực cuốn bằng tiếng Việt
- "why_it_works": Lý do dễ đạt CTR/retention cao (tối đa 15 từ)
- "slug": slug không dấu chữ thường nối bằng dấu gạch ngang "-"

Chỉ trả về mảng JSON hợp lệ, không thêm chữ thừa."""
    else:
        prompt = f"""Execute STAGE 1 (Competitor Outlier Research & Topic Ideation) for this YouTube channel.
{research_block}
{extra}
{avoid_block}

OUTLIER RESEARCH & TITLE RULES:
- Analyze the curiosity gap and contrarian hook patterns in the Breakout Titles & Competitor Notes above, then propose **5 FRESH, DISTINCT topic ideas** with a differentiated angle (DO NOT copy breakout titles verbatim).
- Every "title" MUST be **<= 55 characters** (6–11 words, mobile-readable without truncation), natural conversational curiosity gap (avoid textbook templates or clickbait clichés like "YOU WON'T BELIEVE"), with at most **1–2 ALL-CAPS power words** (never all-caps the entire title).
Return a JSON array of 5 objects, each with:
- "title": Short, punchy curiosity-driven English title (<= 55 chars)
- "angle": 1 short sentence describing the differentiated angle vs competitors
- "hook_preview": Punchy first-5-seconds opening line ("You wake up...")
- "why_it_works": Max 15 words explaining why this drives high CTR & retention
- "slug": Short lowercase-hyphen-slug (4-7 words max)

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
                "why_it_works": str(item.get("why_it_works", "")).strip(),
                "slug": slugify_topic(str(item.get("slug") or title)),
            }
        )
    return ideas
