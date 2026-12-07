"""Stage 2: 2-Pass Retention Script Engine + Gate 1 Script Critic QA."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from backend.config import QA_DIR
from backend.engine_runner import run_engine_script
from backend.providers.ai_cache import ai_cache
from backend.providers.ai_router import AITextClient
from backend.providers.channel_memory import build_compact_memory_context
from backend.providers.token_optimizer import distill_master_prompt

ANALYZE_SCRIPT_PATH = QA_DIR / "analyze_script.py"


def _clean_plain_narration(text: str) -> str:
    """Strip accidental markdown, headings, asterisks, italics, or stage directions."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    # Remove markdown bold/italic markers (**, __, *word*, _word_)
    cleaned = cleaned.replace("**", "").replace("__", "")
    cleaned = re.sub(r"\*([^*\n]+)\*", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", cleaned)
    # Remove lines that look like markdown headers or bracketed stage cues
    out_lines: list[str] = []
    for line in cleaned.splitlines():
        s = line.strip()
        if s.startswith("#") or (s.startswith("[") and s.endswith("]")):
            continue
        out_lines.append(s)
    result = "\n".join(out_lines)
    result = re.sub(r"\n{3,}", "\n\n", result).strip()
    return result


def run_gate1_script_critic(script_path: Path) -> dict[str, Any]:
    """Run the workspace's analyze_script.py and return parsed metrics + raw output."""
    if not ANALYZE_SCRIPT_PATH.exists():
        text = script_path.read_text(encoding="utf-8")
        wc = len(text.split())
        return {
            "passed": 1400 <= wc <= 2400,
            "word_count": wc,
            "raw_output": f"Fallback check: {wc} words",
        }

    rc, out = run_engine_script(ANALYZE_SCRIPT_PATH, ["--script", str(script_path)])
    wc_match = re.search(r"Word count\s*:\s*(\d+)", out, re.IGNORECASE)
    word_count = int(wc_match.group(1)) if wc_match else len(script_path.read_text(encoding="utf-8").split())

    return {
        "passed": rc == 0 and (1450 <= word_count <= 2450),
        "word_count": word_count,
        "raw_output": out.strip(),
    }


def _detect_vi_target_words(title: str) -> tuple[int, int, int, int]:
    """Return (min_target, max_target, hard_floor, hard_ceiling) for Vietnamese scripts.

    Vietnamese splits by syllable (~255-275 syllables/min at brisk witty Edge-TTS Pro cadence).
    Honors explicit duration hints like 'trong 6 phút' -> ~1,480-1,680 Vietnamese words (~5.5-6.2 min).
    """
    m = re.search(r"(\d{1,2})\s*ph[uú]t", title, re.IGNORECASE)
    if m:
        mins = max(2, min(20, int(m.group(1))))
        lo = int(mins * 245)
        hi = int(mins * 280)
        return lo, hi, max(450, lo - 120), hi + 160
    return 1850, 2250, 1650, 2450


def generate_optimized_script(
    title: str,
    slug: str,
    master_prompt: str,
    project_dir: Path,
    *,
    settings: dict[str, Any],
    language: str = "en",
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Run 2-Pass Script Generation (Draft -> Retention & Dramatic Polish) + Gate 1 QA."""
    client = AITextClient(settings)
    src_dir = project_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    script_path = src_dir / f"script_{slug}.txt"
    is_vi = (language or "en").lower().startswith("vi")

    if on_progress:
        on_progress(10, "Pass 1/2: Drafting full script...")

    system_dna, saved_tok = distill_master_prompt(master_prompt, "script")
    mem_ctx = build_compact_memory_context("script")
    if mem_ctx:
        system_dna = f"{system_dna}\n\n{mem_ctx}"
    ai_cache.record_compression_savings(saved_tok * 2)

    if is_vi:
        lo_w, hi_w, floor_w, ceil_w = _detect_vi_target_words(title)
        if log:
            log(
                f"[Stage 2] Pass 1/2: Drafting witty spoken Vietnamese script for '{title}' "
                f"(target {lo_w}–{hi_w} words) using {client.label} (saved ~{saved_tok} tokens)..."
            )

        pass1_prompt = f"""Thực hiện GIAI ĐOẠN 2 (Viết toàn bộ kịch bản lời thoại tiếng Việt) cho tiêu đề dưới đây.

TIÊU ĐỀ VIDEO: {title}

Viết TOÀN BỘ kịch bản lời thoại bằng **100% văn nói tiếng Việt tự nhiên, dí dỏm, châm biếm thông minh và cực kỳ cuốn hút** (phong cách kể chuyện hoạt hình người que hài hước kiểu Vui Vẻ — TUYỆT ĐỐI KHÔNG viết kiểu văn bản báo chí, sách giáo khoa hay dịch từ tiếng Anh).

QUY TẮC BẮT BUỘC:
1. **Độ dài chuẩn nhịp nói nhanh (~185 từ/phút):** Viết trong khoảng **{lo_w}–{hi_w} từ** (không dưới {floor_w} từ, không vượt quá {ceil_w} từ). Cô đọng, dồn dập, không câu giờ lan man.
2. **Thuần lời thoại 100%:** KHÔNG tiêu đề mục, KHÔNG đánh số 1/2/3 đầu dòng, KHÔNG gạch đầu dòng, KHÔNG markdown (`**`, `*`, `#`), KHÔNG ngoặc vuông/ngoặc đơn ghi chú cảnh hay âm thanh. Chỉ có lời để người đọc cất tiếng nói.
3. **Giọng kể có cá tính & văn nói đời thường:**
   - Xưng hô linh hoạt **"tôi"** (hoặc **"mình"**) với **"bạn"**, có thể tự cà khịa chính mình (*"tất cả những chiêu tôi vừa lượm được"*, *"nói ra hơi phũ nhưng mà đúng"*).
   - Dùng từ nối văn nói tự nhiên của người Việt (*"thì"*, *"là"*, *"mà"*, *"nói nôm na là"*, *"tức là sủi đấy!"*, *"ờ nhờ..."*, *"nghe quen không?"*, *"khoan đã..."*).
4. **Hook 4–5 dòng đầu MỞ LẠNH (COLD OPEN) — CẤM CHÀO HỎI SÁO RỖNG:**
   - **TUYỆT ĐỐI CẤM** mở bằng *"Bạn thân mến"*, *"Xin chào các bạn"*, *"Chào mừng bạn đến với..."*, *"Hôm nay tôi sẽ..."*.
   - Vào thẳng bằng **1 đoạn đối thoại ngắn cực vô lý mà ai nghe cũng bật cười** (VD: kiểu người yêu/sếp/bạn thân bẻ cong logic rồi nạn nhân ngơ ngác gật đầu *"Ờ nhờ... khoan đã, có gì đó sai sai!"*), sau đó chốt thẳng chủ đề trong 1 câu tự cà khịa (*"Để không bị dắt mũi như thế, tôi sẽ giải thích hết mấy chiêu này tôi vừa lượm được..."*).
5. **Kỹ thuật gây cười cấp độ cao (Rapid-Fire Bait-and-Switch):**
   - Triển khai **đủ dày và đa dạng** (nếu chủ đề liệt kê "tất cả các biện pháp", hãy quét nhanh 8–10 chiêu cực thú vị, mỗi chiêu đi theo công thức: **Tên chiêu → Cú bẻ lái hiểu nhầm hài hước (bait-and-switch)** (*"Không phải kiểu bạn... à đâu, đấy là..."*) → **Ví dụ thoại đời thực siêu phũ ở Việt Nam** → **1 câu chốt punchline cà khịa ngắn, đắt**).
   - Luôn nghĩ tới hình ảnh đi kèm: mỗi ví dụ phải dễ vẽ thành 1 cảnh truyện tranh hài (vác khung thành chạy, hóa tảng đá, ném bom trái tim, hóa con ma bay đi để lại chữ Đã xem...).
   - Giữ tên thuật ngữ tiếng Anh phổ biến (Gaslighting, Love Bombing, Ghosting, Guilt Trip, Moving the Goalposts...) rồi dịch nghĩa bình dân ngay lập tức.
6. **Dấu câu điều hướng nhấn nhá cho TTS & Sạch lỗi chính tả:** Chủ động dùng `?`, `!`, và `...` ngay trước cú bẻ lái/punchline. Kiểm tra kỹ 100% chính tả tiếng Việt (không viết dính chữ, không bịa từ vô nghĩa).
7. **Nhịp câu nhanh gọn & Outro ngắn:** Câu ngắn 8–16 từ làm chủ đạo. Kết thúc gọn gàng trong 2–3 câu dí dỏm, KHÔNG dài dòng kiểu *"Cảm ơn bạn đã lắng nghe..."*."""

        draft = _clean_plain_narration(
            client.generate_text(pass1_prompt, system_instruction=system_dna, temperature=0.85, high_quality=True)
        )
        draft_wc = len(draft.split())
        if on_progress:
            on_progress(52, f"Pass 2/2: Bơm chất dí dỏm & văn nói ({draft_wc} từ)...")
        if log:
            log(f"[Stage 2] Pass 1 complete ({draft_wc} words). Starting Pass 2/2: Vietnamese Spoken-Word & Comedy Polish...")

        pass2_prompt = f"""Bạn là biên tập viên kịch bản YouTube chuyên biến kịch bản "văn viết" thành **văn nói dí dỏm, lém lỉnh, nghe cực cuốn như người thật kể chuyện** (phong cách kênh hoạt hình người que hài hước Việt Nam như Vui Vẻ).

NHIỆM VỤ SỬA TRIỆT ĐỂ BẢN NHÁP DƯỚI ĐÂY:
1. **DIỆT SẠCH VĂN TEXT / VĂN DỊCH:** Gặp bất kỳ câu nào nghe cứng kiểu sách giáo khoa hay báo dịch (VD: *"điều này dẫn đến việc"*, *"thực chất là một cơ chế"*, *"trong cuộc sống hiện đại"*, *"hãy cùng tìm hiểu"*) → viết lại ngay thành văn nói đời thường tự nhiên (*"nói thẳng ra là"*, *"nghe thì oai chứ thực ra là"*, *"hiểu đơn giản thế này"*).
2. **BƠM NHỊP HÀI & BẺ LÁI (PUNCHLINES):** Đảm bảo cứ mỗi 4–6 câu có ít nhất một cú nhấn dí dỏm, một ví von bất ngờ (dễ vẽ thành cảnh hoạt hình hài hước), một câu bình luận bên lề (*"ờ nhờ..."*, *"ảo thật đấy!"*, *"nghe quen không?"*), hoặc một câu hỏi cà khịa người xem.
3. **TỐI ƯU NHỊP ĐỌC CHO EDGE-TTS PRO:**
   - Tách mọi câu dài quá 22 từ thành các câu ngắn gọn, dứt khoát (trung bình 10–15 từ/câu) để giọng đọc linh hoạt và ảnh đổi cảnh mượt mà.
   - Đặt dấu `...` ngay trước các cú bẻ lái/punchline, đặt `!` cho các câu chốt cảm thán ngắn, đặt `?` cho câu hỏi tương tác để engine giọng đọc biết chính xác chỗ nào cần lên giọng, chỗ nào cần dừng 0.4 giây tạo nhịp cười.
4. **ĐỘ DÀI CHUẨN:** Giữ bản cuối trong khoảng **{lo_w}–{hi_w} từ** (không dưới {floor_w} từ, không quá {ceil_w} từ). Giữ đầy đủ và chính xác các khái niệm/kiến thức trong bản nháp.
5. **ĐẦU RA:** Thuần lời thoại plain-text 100% (KHÔNG markdown, KHÔNG dấu sao, KHÔNG tiêu đề, KHÔNG số thứ tự đầu dòng, KHÔNG ngoặc vuông/ngoặc đơn ghi chú).

=== BẢN NHÁP ===
{draft}
=== HẾT BẢN NHÁP ==="""

        polished = _clean_plain_narration(
            client.generate_text(pass2_prompt, system_instruction=system_dna, temperature=0.78, high_quality=True)
        )
        polished_wc = len(polished.split())

        if polished_wc < floor_w:
            needed = max(180, lo_w - polished_wc)
            if on_progress:
                on_progress(72, f"Bổ sung chiều sâu kịch bản ({polished_wc} -> ~{lo_w} từ)...")
            if log:
                log(f"[Stage 2] Vietnamese script landed at {polished_wc} words (< {floor_w} floor). Expanding by ~{needed} words...")
            expand_prompt = f"""Kịch bản tiếng Việt dưới đây hiện có {polished_wc} từ — hơi ngắn hơn mục tiêu {lo_w}–{hi_w} từ.
Hãy mở rộng tự nhiên thêm khoảng {needed} từ (đích cuối {lo_w}–{hi_w} từ, không quá {ceil_w} từ) bằng cách thêm 1–2 chiêu thức/ví dụ đời thường cực hài hước và bẻ lái duyên dáng vào phần giữa.
GIỮ NGUYÊN văn nói tự nhiên, dấu câu nhấn nhá (`?`, `!`, `...`), mở đầu và kết bài. Xuất THUẦN lời thoại plain-text (không markdown, không tiêu đề, không ngoặc chú thích).

=== KỊCH BẢN HIỆN TẠI ({polished_wc} từ) ===
{polished}
=== HẾT ==="""
            expanded = _clean_plain_narration(
                client.generate_text(expand_prompt, system_instruction=system_dna, temperature=0.78, high_quality=True)
            )
            if len(expanded.split()) > polished_wc:
                polished = expanded

        script_path.write_text(polished + "\n", encoding="utf-8")

        if on_progress:
            on_progress(85, "Running Gate 1 Script Critic QA...")
        if log:
            log(f"[Stage 2] Saved polished Vietnamese script ({len(polished.split())} words) -> {script_path.name}")

        final_wc = len(polished.split())
        qa = {
            "passed": floor_w <= final_wc <= ceil_w,
            "word_count": final_wc,
            "target_range": f"{lo_w}-{hi_w}",
            "raw_output": f"VI Witty Spoken QA: {final_wc} words (target {lo_w}-{hi_w})",
        }
        if on_progress:
            on_progress(100, f"Script ready ({qa['word_count']} words)")
        if log:
            status_str = "PASS" if qa["passed"] else "WARN"
            log(f"[Stage 2] Gate 1 Result: {status_str} ({qa['word_count']} words, target {lo_w}-{hi_w})")
        return script_path, qa

    if log:
        log(
            f"[Stage 2] Pass 1/2: Drafting full 2nd-person script for '{title}' "
            f"using {client.label} (saved ~{saved_tok} prompt tokens via distillation)..."
        )

    pass1_prompt = f"""Execute STAGE 2 (Full Narration Script) for the selected title below.

SELECTED VIDEO TITLE: {title}

Write the COMPLETE narration script now in the exact language specified by the Channel Master Prompt (English or Vietnamese).
STRICT RULES:
1. Length: **1,800–2,150 words** (tight 9–11 minute video). **HARD FLOOR: NEVER write fewer than 1,650 words; HARD CEILING: NEVER exceed 2,300 words.** Do NOT write a short summary — fully develop every evidence stack, concrete reconstructed scene, and modern mirror.
2. Pure spoken narration ONLY — ZERO headings, ZERO bullet points, ZERO brackets, ZERO asterisks/italics (*...*), ZERO stage directions, ZERO title line.
3. Strict 2nd-person voice ("you", "your ancestors", "your body" / or "bạn", "não bộ của bạn", "cơ thể bạn") — ZERO 1st-person pronouns ("we", "our", "us", "I" / "chúng ta", "tôi").
4. Conversational, friendly Grade 7–8 clarity: explain complex ideas like a smart friend talking over coffee. Avoid heavy textbook/academic jargon walls; decode any scientific term immediately in simple everyday words.
5. Opening 4 lines MUST drop the viewer into a fresh, vivid, topic-specific sensory moment, then pivot with a surprising reframe. NEVER reuse generic AI clichés like "For ninety-nine percent of human history, this wasn't a hypothetical", "Sounds brutal/exhausting, right?", "That wasn't even the hardest part", or "Here is where the story takes a sharp turn".
6. Weave at least 4 REAL, verifiable named researchers, studies, or archaeological sites naturally into the story.
7. Rhythm: Short sentence. Short sentence. One medium sentence that builds depth. Short sentence. Include a punchy, curiosity-sparking question every 5–7 sentences so the viewer stays mentally engaged.
8. End with a closing line that directly echoes the very first line, completely reframed."""

    draft = _clean_plain_narration(
        client.generate_text(pass1_prompt, system_instruction=system_dna, temperature=0.78, high_quality=True)
    )
    draft_wc = len(draft.split())
    if on_progress:
        on_progress(52, f"Pass 2/2: Polishing script ({draft_wc} words)...")
    if log:
        log(f"[Stage 2] Pass 1 complete ({draft_wc} words). Starting Pass 2/2: Anti-Cliché & Retention Polish...")

    pass2_prompt = f"""You are a senior YouTube retention script doctor for a friendly, hand-drawn 2D doodle educational storytelling channel.
Your job is to make the draft script below feel genuinely human, crystal-clear, focused, and impossible to click away from — while keeping 100% of its factual accuracy and matching the language of the draft.

PROBLEMS TO FIX STRICTLY:
1. KILL AI CLICHÉS: Delete and rewrite any recycled stock phrases such as "For ninety-nine percent of human history, this wasn't a hypothetical", "Sounds brutal/exhausting, right?", "That wasn't even the hardest part", "Here is where the story takes a sharp turn", or "Imagine a world where". Every transition must be fresh and tailored to this exact topic.
2. SIMPLIFY TEXTBOOK JARGON: Replace stiff academic/essay phrasing with warm, vivid, everyday spoken language that a curious 15-year-old understands effortlessly on the first listen.
3. FIX VOICE & PRONOUNS: Convert EVERY stray 1st-person pronoun ("we", "our", "us", "I" / "chúng ta", "tôi") into direct 2nd-person ("you", "your" / "bạn", "của bạn").
4. ENGAGEMENT & PACING: Plant a natural, curiosity-sparking question every 5–7 sentences. Break any bloated 28+ word sentence into crisp spoken beats (<= 18 words average) so visual slides change every 4–6 seconds instead of dragging for 10+ seconds.
5. TIGHT WORD COUNT (QA HARD RANGE): Keep the final script strictly between **1,750 and 2,200 words** — **NEVER cut below 1,620 words** and **NEVER bloat above 2,300 words**. If the draft is under 1,700 words, enrich the concrete scene reconstruction or add one vivid real-world example rather than trimming.
6. Keep ALL real named researchers, studies, and archaeological sites intact.
7. Output PURE plain-text narration ONLY (ZERO markdown, ZERO asterisks, ZERO headings, ZERO brackets, ZERO commentary).

=== DRAFT SCRIPT ===
{draft}
=== END DRAFT ==="""

    polished = _clean_plain_narration(
        client.generate_text(pass2_prompt, system_instruction=system_dna, temperature=0.7, high_quality=True)
    )
    polished_wc = len(polished.split())

    # Automatic QA Floor Guard: if Pass 2 still lands under 1,580 words, expand cleanly so QA never deducts points!
    if polished_wc < 1580:
        needed = max(250, 1850 - polished_wc)
        if on_progress:
            on_progress(72, f"Expanding script ({polished_wc}w -> ~1,850w to hit QA 1,500–2,400 target)...")
        if log:
            log(f"[Stage 2] Script landed at {polished_wc} words (< 1,580 floor). Running targeted +{needed}-word depth expansion...")
        expand_prompt = f"""The narration script below is currently {polished_wc} words — slightly under our 1,500–2,400 word YouTube QA target.
Expand it naturally by roughly {needed} words so the final script lands cleanly between **1,800 and 2,100 words** (NEVER below 1,650 words and NEVER above 2,300 words).

RULES:
- Keep the exact same language, 2nd-person voice, opening hook, and closing callback.
- Add concrete sensory storytelling details and 1 vivid real-world example or real researcher insight in the middle sections (zero fluff, zero repetition).
- Output PURE plain-text narration ONLY (no markdown, no headings, no brackets, no commentary).

=== CURRENT SCRIPT ({polished_wc} words) ===
{polished}
=== END ==="""
        expanded = _clean_plain_narration(
            client.generate_text(expand_prompt, system_instruction=system_dna, temperature=0.7, high_quality=True)
        )
        if len(expanded.split()) > polished_wc:
            polished = expanded

    script_path.write_text(polished + "\n", encoding="utf-8")

    if on_progress:
        on_progress(85, "Running Gate 1 Script Critic QA...")
    if log:
        log(f"[Stage 2] Saved polished script ({len(polished.split())} words) -> {script_path.name}")
        log("[Stage 2] Running Gate 1 QA (script-critic / analyze_script.py)...")

    qa = run_gate1_script_critic(script_path)
    if on_progress:
        on_progress(100, f"Script ready ({qa['word_count']} words)")
    if log:
        status_str = "PASS" if qa["passed"] else "WARN"
        log(f"[Stage 2] Gate 1 Result: {status_str} ({qa['word_count']} words)")

    return script_path, qa
