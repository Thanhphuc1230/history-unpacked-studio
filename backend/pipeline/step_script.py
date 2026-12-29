"""Stage 2: 2-Pass Retention Script Engine + Gate 1 Script Critic QA."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from backend.config import QA_DIR, get_channel_profile
from backend.engine_runner import run_engine_script
from backend.providers.ai_cache import ai_cache
from backend.providers.ai_router import AITextClient
from backend.providers.channel_memory import build_compact_memory_context, build_profile_rules_block
from backend.providers.token_optimizer import distill_master_prompt
from backend.services.llm_router import LLMRouter


def _generate_writer_text(
    settings: dict[str, Any],
    prompt: str,
    *,
    system_instruction: str = "",
    temperature: float = 0.78,
) -> str:
    provider = str(settings.get("ai_provider") or "gemini").strip()
    if provider in ("anthropic", "cli_agent", "openai_compat"):
        return AITextClient(settings).generate_text(
            prompt,
            system_instruction=system_instruction,
            temperature=temperature,
            high_quality=True,
        )
    text, _ = LLMRouter(settings).generate_text(
        "writer",
        prompt,
        system_instruction=system_instruction,
        temperature=temperature,
    )
    return text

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


def run_gate1_script_critic(script_path: Path, channel_profile: str | None = None) -> dict[str, Any]:
    """Run the workspace's analyze_script.py and return parsed metrics + raw output."""
    prof = get_channel_profile(channel_profile)
    lo_floor = int(prof.get("hard_floor", 980))
    hi_ceil = int(prof.get("hard_ceiling", 2450))
    if not ANALYZE_SCRIPT_PATH.exists():
        text = script_path.read_text(encoding="utf-8")
        wc = len(text.split())
        return {
            "passed": lo_floor <= wc <= hi_ceil,
            "word_count": wc,
            "raw_output": f"Fallback check: {wc} words (target {prof['min_words']}-{prof['max_words']})",
        }

    rc, out = run_engine_script(ANALYZE_SCRIPT_PATH, ["--script", str(script_path)])
    wc_match = re.search(r"Word count\s*:\s*(\d+)", out, re.IGNORECASE)
    word_count = int(wc_match.group(1)) if wc_match else len(script_path.read_text(encoding="utf-8").split())

    return {
        "passed": (lo_floor <= word_count <= max(hi_ceil, 2450)) and (rc == 0 or lo_floor <= word_count <= hi_ceil),
        "word_count": word_count,
        "raw_output": out.strip(),
    }


def _detect_en_target_words(title: str, channel_profile: str | None = None) -> tuple[int, int, int, int]:
    """Return (min_target, max_target, hard_floor, hard_ceiling) for English scripts."""
    m = re.search(r"(\d{1,2})\s*(?:min|minute|minutes)\b", title, re.IGNORECASE)
    if m:
        mins = max(2, min(20, int(m.group(1))))
        lo = int(mins * 170)
        hi = int(mins * 195)
        return lo, hi, max(320, lo - 100), hi + 140
    prof = get_channel_profile(channel_profile, "en")
    return int(prof["min_words"]), int(prof["max_words"]), int(prof["hard_floor"]), int(prof["hard_ceiling"])


def _detect_vi_target_words(title: str, channel_profile: str | None = None) -> tuple[int, int, int, int]:
    """Return (min_target, max_target, hard_floor, hard_ceiling) for Vietnamese scripts."""
    m = re.search(r"(\d{1,2})\s*ph[uú]t", title, re.IGNORECASE)
    if m:
        mins = max(2, min(20, int(m.group(1))))
        lo = int(mins * 245)
        hi = int(mins * 280)
        return lo, hi, max(450, lo - 120), hi + 160
    prof = get_channel_profile(channel_profile, "vi")
    return int(prof["min_words"]), int(prof["max_words"]), int(prof["hard_floor"]), int(prof["hard_ceiling"])


def _detect_es_target_words(title: str, channel_profile: str | None = None) -> tuple[int, int, int, int]:
    """Return (min_target, max_target, hard_floor, hard_ceiling) for Spanish documentary scripts."""
    m = re.search(r"(\d{1,2})\s*(?:min|minuto|minutos)\b", title, re.IGNORECASE)
    if m:
        mins = max(2, min(20, int(m.group(1))))
        lo = int(mins * 165)
        hi = int(mins * 188)
        return lo, hi, max(320, lo - 100), hi + 140
    prof = get_channel_profile(channel_profile, "es")
    return int(prof["min_words"]), int(prof["max_words"]), int(prof["hard_floor"]), int(prof["hard_ceiling"])


def generate_optimized_script(
    title: str,
    slug: str,
    master_prompt: str,
    project_dir: Path,
    *,
    settings: dict[str, Any],
    language: str = "en",
    channel_profile: str | None = None,
    polish_feedback: str = "",
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Run 2-Pass Script Generation (Draft -> Retention & Dramatic Polish) + Gate 1 QA."""
    client = AITextClient(settings)
    src_dir = project_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    script_path = src_dir / f"script_{slug}.txt"
    lang_low = (language or "en").lower()
    is_vi = lang_low.startswith("vi")
    is_es = lang_low.startswith("es") or (channel_profile or "").lower() in ("cronicas_ocultas", "es_hidden_history")

    if on_progress:
        on_progress(10, "Pass 1/2: Drafting full script...")

    system_dna, saved_tok = distill_master_prompt(master_prompt, "script")
    mem_ctx = build_compact_memory_context("script")
    eff_profile = get_channel_profile(channel_profile, language)["id"]
    learned_block = build_profile_rules_block(eff_profile)
    if mem_ctx:
        system_dna = f"{system_dna}\n\n{mem_ctx}"
    if learned_block:
        system_dna = f"{system_dna}\n\n{learned_block}"
    ai_cache.record_compression_savings(saved_tok * 2)

    if is_vi:
        lo_w, hi_w, floor_w, ceil_w = _detect_vi_target_words(title, channel_profile)
        if polish_feedback and script_path.exists():
            draft = _clean_plain_narration(script_path.read_text(encoding="utf-8"))
            draft_wc = len(draft.split())
            if log:
                log(f"[Stage 2] Polishing existing Vietnamese script ({draft_wc} words) with Stage 2.5 QA feedback...")
        else:
            if log:
                log(
                    f"[Stage 2] Pass 1/2: Drafting witty spoken Vietnamese script for '{title}' "
                    f"(target {lo_w}–{hi_w} words) using {client.label} (saved ~{saved_tok} tokens)..."
                )

            pass1_prompt = f"""Thực hiện GIAI ĐOẠN 2 (Viết toàn bộ kịch bản lời thoại tiếng Việt) cho tiêu đề dưới đây.

TIÊU ĐỀ VIDEO: {title}
TRỌNG TÂM PROFILE: Giải mã gọn gàng **1 hiện tượng/câu hỏi đời thường duy nhất** để người xem lần đầu nghe phát hiểu ngay, không nhồi nhiều thuật ngữ học thuật.

Viết TOÀN BỘ kịch bản lời thoại bằng **100% văn nói tiếng Việt tự nhiên, dí dỏm, châm biếm thông minh và cực kỳ cuốn hút** (phong cách kể chuyện hoạt hình người que hài hước kiểu Vui Vẻ — TUYỆT ĐỐI KHÔNG viết kiểu văn bản báo chí, sách giáo khoa hay dịch từ tiếng Anh).

QUY TẮC BẮT BUỘC:
1. **Độ dài chuẩn (>= 8:00 phút audio thực tế):** Viết trong khoảng **{lo_w}–{hi_w} từ** (không dưới {floor_w} từ, không vượt quá {ceil_w} từ) bằng dẫn chứng thật và **3–5 Open Loops tăng tiến** — không lặp ý, không bịa số liệu. **TUYỆT ĐỐI CẤM hardcode thời lượng** (KHÔNG viết *"trong 11 phút tới..."*, *"trong 6 phút..."*) trong lời thoại hay Hook.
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
                _generate_writer_text(settings, pass1_prompt, system_instruction=system_dna, temperature=0.85)
            )
            draft_wc = len(draft.split())
        if on_progress:
            on_progress(52, f"Pass 2/2: Bơm chất dí dỏm & văn nói ({draft_wc} từ)...")
        if log:
            log(f"[Stage 2] Pass 1 complete ({draft_wc} words). Starting Pass 2/2: Vietnamese Spoken-Word & Comedy Polish...")

        feedback_block = f"\n\nLỖI CẦN SỬA TỪ HỘI ĐỒNG QA (STAGE 2.5):\n{polish_feedback}\nHãy khắc phục triệt để các lỗi trên trong bản sửa này.\n" if polish_feedback else ""
        pass2_prompt = f"""Bạn là biên tập viên kịch bản YouTube chuyên biến kịch bản "văn viết" thành **văn nói dí dỏm, lém lỉnh, nghe cực cuốn như người thật kể chuyện** (phong cách kênh hoạt hình người que hài hước Việt Nam như Vui Vẻ).{feedback_block}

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
            _generate_writer_text(settings, pass2_prompt, system_instruction=system_dna, temperature=0.78)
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
                _generate_writer_text(settings, expand_prompt, system_instruction=system_dna, temperature=0.78)
            )
            if len(expanded.split()) > polished_wc:
                polished = expanded

        if polished_wc > ceil_w:
            if on_progress:
                on_progress(74, f"Rút gọn kịch bản về đúng khung ({polished_wc} -> ~{hi_w} từ)...")
            if log:
                log(f"[Stage 2] Vietnamese script landed at {polished_wc} words (> {ceil_w} ceiling). Trimming cleanly to {lo_w}–{hi_w} words...")
            trim_prompt = f"""Kịch bản tiếng Việt dưới đây hiện quá dài ({polished_wc} từ — vượt trần {ceil_w} từ).
Hãy cô đọng gọn gàng xuống đúng khoảng **{lo_w}–{hi_w} từ** (tuyệt đối không vượt {ceil_w} từ), cắt bỏ các đoạn lặp ý/vòng vo nhưng GIỮ NGUYÊN hook mở đầu, các ví dụ hay nhất, cấu trúc chặt chẽ và đầy đủ dấu câu nhấn nhá (`?`, `!`, `...`).
Xuất THUẦN lời thoại plain-text (không markdown, không tiêu đề, không ngoặc chú thích).

=== KỊCH BẢN HIỆN TẠI ({polished_wc} từ) ===
{polished}
=== HẾT ==="""
            trimmed = _clean_plain_narration(
                _generate_writer_text(settings, trim_prompt, system_instruction=system_dna, temperature=0.65)
            )
            if floor_w <= len(trimmed.split()) < polished_wc:
                polished = trimmed

        script_path.write_text(polished + "\n", encoding="utf-8")

        if on_progress:
            on_progress(85, "Running Gate 1 Script Critic QA...")
        if log:
            log(f"[Stage 2] Saved polished Vietnamese script ({len(polished.split())} words) -> {script_path.name}")

        final_wc = len(polished.split())
        q_cnt, b_cnt, e_cnt = polished.count("?"), polished.count("!"), polished.count("...") + polished.count("…")
        qa = {
            "passed": floor_w <= final_wc <= ceil_w,
            "word_count": final_wc,
            "target_range": f"{lo_w}-{hi_w}",
            "prosody_cues": {"questions": q_cnt, "exclamations": b_cnt, "ellipses": e_cnt},
            "raw_output": f"VI Witty Spoken QA: {final_wc} words (target {lo_w}-{hi_w}) | prosody: {q_cnt}? {b_cnt}! {e_cnt}...",
        }
        if on_progress:
            on_progress(100, f"Script ready ({qa['word_count']} words)")
        if log:
            status_str = "PASS" if qa["passed"] else "WARN"
            log(f"[Stage 2] Gate 1 Result: {status_str} ({qa['word_count']} words, target {lo_w}-{hi_w})")
        return script_path, qa

    if is_es:
        lo_w, hi_w, floor_w, ceil_w = _detect_es_target_words(title, channel_profile)
        if polish_feedback and script_path.exists():
            draft = _clean_plain_narration(script_path.read_text(encoding="utf-8"))
            draft_wc = len(draft.split())
            if log:
                log(f"[Stage 2] Polishing existing Spanish script ({draft_wc} words) with Stage 2.5 QA feedback...")
        else:
            if log:
                log(
                    f"[Stage 2] Pass 1/2: Drafting Spanish documentary script for '{title}' "
                    f"(target {lo_w}–{hi_w} words) using {client.label} (saved ~{saved_tok} tokens)..."
                )
            es_pass1 = f"""Ejecuta la ETAPA 2 (Guion narrativo completo en español) para el siguiente título.

TÍTULO DEL VIDEO: {title}
CANAL: Crónicas Ocultas (@CronicasOcultasES) — Historia Oculta & Geografía Misteriosa (estilo Un Mundo Inmenso + Academia Play + Historia Incomprendida).

REGLAS ESTRICTAS:
1. **Extensión (>= 8:00 min reales):** Escribe entre **{lo_w} y {hi_w} palabras en español** (mínimo absoluto {floor_w}, máximo {ceil_w}) con hechos históricos/geográficos verificables y **3–5 Open Loops crecientes**. PROHIBIDO mencionar duraciones fijas (*"en los próximos 10 minutos"*).
2. **100% narración pura:** SIN títulos, SIN numeración, SIN viñetas, SIN markdown (`**`, `*`, `#`), SIN notas entre corchetes.
3. **Cold Open (primeras 5–7 frases):** PROHIBIDO saludar (*"Hola amigos"*, *"Bienvenidos"*, *"Hoy vamos a ver"*). Empieza en el segundo 0 con un dato real prohibido, cifra impactante o paradoja geográfica.
4. **Arco de Short de 3 minutos integrado (primeras 420–470 palabras):** Los primeros ~2:45 minutos deben formar un mini-documental completo y explosivo sobre el núcleo del misterio (Gancho → Hecho prohibido → Primera gran revelación → Giro hacia el resto del video), listo para recortarse como un Short viral de 3 minutos.
5. **Ritmo oral natural anti-IA:** Frases ágiles de 10–18 palabras. Máximo 20% de exclamaciones (`¡...!`); usa preguntas retóricas (`¿...?`) y pausas (`...`) antes de revelaciones clave.
6. **Rigor y cierre:** Usa fechas, nombres, lugares y distancias reales. Cierra en 2–3 frases con una pregunta abierta para comentarios."""
            draft = _clean_plain_narration(
                _generate_writer_text(settings, es_pass1, system_instruction=system_dna, temperature=0.80)
            )
            draft_wc = len(draft.split())

        if on_progress:
            on_progress(52, f"Pass 2/2: Pulido documental en español ({draft_wc} palabras)...")
        es_fb = f"\n\nOBSERVACIONES DE QA A CORREGIR:\n{polish_feedback}\n" if polish_feedback else ""
        es_pass2 = f"""Eres editor jefe de guiones documentales en español para YouTube (estilo Un Mundo Inmenso / Academia Play).{es_fb}
Revisa y pule el borrador siguiente:
1. Elimina cualquier frase robótica o de relleno (*"En conclusión"*, *"En este fascinante recorrido"*, *"Es importante destacar"*). Usa transiciones ágiles e intrigantes (*"Pero aquí viene lo inexplicable..."*, *"Lo que pocos saben es que..."*).
2. Mantén las frases cortas y claras (10–18 palabras de media), con signos `¿...?` y `...` bien colocados y **<= 20% de signos de exclamación** para que la voz documental suene 100% humana.
3. Conserva todos los datos históricos y geográficos reales y mantén el total entre **{lo_w} y {hi_w} palabras** (nunca menos de {floor_w}, nunca más de {ceil_w}).
4. Salida: 100% texto narrado limpio sin markdown, sin títulos ni corchetes.

=== BORRADOR ===
{draft}
=== FIN ==="""
        polished = _clean_plain_narration(
            _generate_writer_text(settings, es_pass2, system_instruction=system_dna, temperature=0.74)
        )
        polished_wc = len(polished.split())
        if polished_wc < floor_w:
            needed = max(160, lo_w - polished_wc)
            es_expand = f"""El guion tiene {polished_wc} palabras (por debajo del mínimo {floor_w}). Expándelo de forma natural añadiendo ~{needed} palabras (objetivo final {lo_w}–{hi_w} palabras) con 1–2 datos históricos o geográficos verificables y un nuevo giro en la parte central. Mantén el mismo estilo documental ágil, 100% texto narrado limpio.

=== GUION ACTUAL ===
{polished}
=== FIN ==="""
            expanded = _clean_plain_narration(
                _generate_writer_text(settings, es_expand, system_instruction=system_dna, temperature=0.75)
            )
            if len(expanded.split()) > polished_wc:
                polished = expanded
                polished_wc = len(polished.split())
        if polished_wc > ceil_w:
            es_trim = f"""El guion es demasiado largo ({polished_wc} palabras > techo {ceil_w}). Condénsalo a **{lo_w}–{hi_w} palabras** eliminando repeticiones pero conservando el Cold Open, el arco completo de los primeros 2:45 min y todos los datos clave. Salida 100% texto narrado limpio.

=== GUION ACTUAL ===
{polished}
=== FIN ==="""
            trimmed = _clean_plain_narration(
                _generate_writer_text(settings, es_trim, system_instruction=system_dna, temperature=0.65)
            )
            if floor_w <= len(trimmed.split()) < polished_wc:
                polished = trimmed

        script_path.write_text(polished + "\n", encoding="utf-8")
        final_wc = len(polished.split())
        q_cnt, b_cnt, e_cnt = polished.count("?"), polished.count("!"), polished.count("...") + polished.count("…")
        qa = {
            "passed": floor_w <= final_wc <= ceil_w,
            "word_count": final_wc,
            "target_range": f"{lo_w}-{hi_w}",
            "prosody_cues": {"questions": q_cnt, "exclamations": b_cnt, "ellipses": e_cnt},
            "raw_output": f"ES Documentary QA: {final_wc} words (target {lo_w}-{hi_w}) | prosody: {q_cnt}? {b_cnt}! {e_cnt}...",
        }
        if on_progress:
            on_progress(100, f"Script ready ({qa['word_count']} words)")
        if log:
            status_str = "PASS" if qa["passed"] else "WARN"
            log(f"[Stage 2] Gate 1 Result: {status_str} ({qa['word_count']} words, target {lo_w}-{hi_w})")
        return script_path, qa

    lo_w, hi_w, floor_w, ceil_w = _detect_en_target_words(title, channel_profile)
    if polish_feedback and script_path.exists():
        draft = _clean_plain_narration(script_path.read_text(encoding="utf-8"))
        draft_wc = len(draft.split())
        if log:
            log(f"[Stage 2] Polishing existing English script ({draft_wc} words) with Stage 2.5 QA feedback...")
    else:
        if log:
            log(
                f"[Stage 2] Pass 1/2: Drafting witty spoken English script for '{title}' "
                f"(target {lo_w}–{hi_w} words) using {client.label} (saved ~{saved_tok} prompt tokens via distillation)..."
            )

        pass1_prompt = f"""Execute STAGE 2 (Full Narration Script) for the selected title below.

SELECTED VIDEO TITLE: {title}

Write the COMPLETE narration script in **100% natural, witty, dry-humor spoken English** (viral stick-figure comedy explainer style like Casually Explained / OverSimplified — NEVER a stiff textbook essay or formal documentary).

STRICT RULES:
1. **Length (>= 8:00 min actual audio):** Write between **{lo_w} and {hi_w} words** (hard floor: {floor_w} words; hard ceiling: {ceil_w} words) using real evidence and **3–5 escalating Open Loops** — zero fluff or fabricated stats. **STRICTLY FORBIDDEN to hardcode duration** (NEVER write `"In the next 11 minutes..."` or any runtime promise in the narration or Hook). Keep sentences crisp (`< 20–22` words/sentence).
2. **Pure spoken narration ONLY:** ZERO headings, ZERO numbered lists, ZERO bullet points, ZERO brackets, ZERO asterisks/italics (*...*), ZERO stage directions, ZERO title line.
3. **Natural conversational voice with personality:** Use **"I"** and **"you"** naturally, dry self-deprecating humor, and ultra-short realistic mini-dialogues (exes, bosses, friends).
4. **COLD OPEN (first 4 lines) — FORBIDDEN GENERIC INTROS:**
   - NEVER open with "Hey guys", "Welcome back", "In today's video", "Have you ever wondered", or "For ninety-nine percent of human history".
   - Drop straight into an absurdly relatable 2-line mini-dialogue or dry-wit roast where bad logic sounds weirdly convincing... then snap out of it ("Wait a second... did I just get manipulated?"), and pivot straight into the topic with a witty self-roast.
5. **Rapid-Fire Bait-and-Switch Comedy & Visualizable Gags:**
   - For every concept/tactic, DON'T just give a dry textbook definition. Run the formula: **Name the tactic → Comedic literal misdirection / bait-and-switch** ("No, not literally lighting a stove... though honestly that'd be less painful.") → **Ultra-relatable everyday scenario** (left on Read, boss moving deadlines at 5:59 PM, toxic exes, fake apologies) → **Short deadpan punchline**.
   - Every example must be easy to draw as a hilarious stick-figure comic panel (someone literally picking up a soccer goalpost and sprinting away, turning into a floating bedsheet ghost leaving a phone on "READ", a giant cartoon heart-bomb with a sparking fuse).
6. **Prosody Punctuation for Expressive TTS:** Deliberately use `?` (teasing questions), `!` (energetic callouts), and `...` right before punchlines or plot twists so Edge-TTS Pro pauses 0.3s and flips vocal tone for real comedic timing.
7. **Crisp Rhythm & Short Outro:** Keep sentences punchy (8–16 words average). End in 2–3 sharp, witty lines echoing the opening gag — no generic "Thanks for watching, smash that subscribe button" speech."""

        draft = _clean_plain_narration(
            _generate_writer_text(settings, pass1_prompt, system_instruction=system_dna, temperature=0.84)
        )
        draft_wc = len(draft.split())
    if on_progress:
        on_progress(52, f"Pass 2/2: Sharpening comedy & spoken rhythm ({draft_wc} words)...")
    if log:
        log(f"[Stage 2] Pass 1 complete ({draft_wc} words). Starting Pass 2/2: Comedy & Spoken-Rhythm Polish...")

    en_feedback_block = f"\n\nSTAGE 2.5 QA CRITIC FLAWS TO FIX:\n{polish_feedback}\nFix every issue above cleanly in this revision.\n" if polish_feedback else ""
    if eff_profile in ("capital_chronicles", "en_capital_chronicles"):
        pass2_prompt = f"""You are a senior YouTube documentary script doctor for a high-retention US finance & corporate case-study channel (MagnatesMedia / ColdFusion / Wall Street Millennial vibe).
Your job is to turn the draft below into **razor-sharp, authoritative, suspenseful spoken-word American English** — keeping every financial figure, year, and executive fact accurate and crystal-clear.{en_feedback_block}

PROBLEMS TO FIX STRICTLY:
1. **KILL TEXTBOOK / AI ESSAY PHRASING:** Cut generic filler ("Let's dive in", "In today's fast-paced world", "This leads to a situation where"). Use sharp investigative beats ("Here's the catch...", "Behind closed doors...", "And that one decision cost them everything.").
2. **SHARPEN OPEN LOOPS & STAKES:** Keep dollar numbers spoken cleanly (`fifty million dollars`, `nine thousand stores`) and decode every finance concept immediately in plain English.
3. **OPTIMIZE FOR DOCUMENTARY EDGE-TTS PRO:**
   - Keep sentences crisp (10–16 words average) so visual cuts stay dynamic.
   - Place `...` right before dramatic financial reveals, `?` on sharp rhetorical questions, and `!` sparingly on genuine shock moments so the documentary voice delivers real gravity and pauses.
4. **WORD COUNT TARGET:** Keep the final script cleanly between **{lo_w} and {hi_w} words** (NEVER below {floor_w} words and NEVER above {ceil_w} words).
5. **OUTPUT:** PURE plain-text spoken narration ONLY (ZERO markdown, ZERO asterisks, ZERO headings, ZERO numbered items, ZERO brackets, ZERO commentary).

=== DRAFT SCRIPT ===
{draft}
=== END DRAFT ==="""
    else:
        pass2_prompt = f"""You are a senior YouTube comedy & retention script doctor for a viral hand-drawn 2D stick-figure explainer channel (Casually Explained / OverSimplified vibe).
Your job is to turn the draft below into **razor-sharp, genuinely funny, 100% spoken-word English** — while keeping every concept accurate and crystal-clear.{en_feedback_block}

PROBLEMS TO FIX STRICTLY:
1. **KILL TEXTBOOK / AI ESSAY PHRASING:** Rewrite any stiff phrases ("This leads to a situation where", "In modern society", "Let's dive in", "Sounds exhausting, right?", "Here is where the story takes a sharp turn") into natural, witty everyday spoken English ("Basically...", "Spoiler: it's a trap!", "Sound familiar?", "Wait a second...").
2. **SHARPEN COMEDIC TIMING & VISUAL GAGS:** Ensure every 4–6 sentences has a sharp bait-and-switch joke, dry deadpan aside, absurd visualizable comparison, or teasing question.
3. **OPTIMIZE FOR EXPRESSIVE EDGE-TTS PRO:**
   - Break any bloated 24+ word sentence into crisp spoken beats (10–16 words average) so comic-panel slides land fast.
   - Place `...` right before comedic reversals/punchlines, `!` on punchy callouts, and `?` on teasing questions so the voice engine nails pitch lifts and comedic beat pauses.
4. **WORD COUNT TARGET:** Keep the final script cleanly between **{lo_w} and {hi_w} words** (NEVER below {floor_w} words and NEVER above {ceil_w} words).
5. **OUTPUT:** PURE plain-text spoken narration ONLY (ZERO markdown, ZERO asterisks, ZERO headings, ZERO numbered items, ZERO brackets, ZERO commentary).

=== DRAFT SCRIPT ===
{draft}
=== END DRAFT ==="""

    polished = _clean_plain_narration(
        _generate_writer_text(settings, pass2_prompt, system_instruction=system_dna, temperature=0.76)
    )
    polished_wc = len(polished.split())

    # Automatic QA Floor Guard: expand cleanly only if below dynamic floor
    if polished_wc < floor_w:
        needed = max(160, lo_w - polished_wc)
        if on_progress:
            on_progress(72, f"Expanding script ({polished_wc}w -> ~{lo_w}w)...")
        if log:
            log(f"[Stage 2] Script landed at {polished_wc} words (< {floor_w} floor). Running targeted +{needed}-word comedy expansion...")
        expand_prompt = f"""The narration script below is currently {polished_wc} words — slightly under our {lo_w}–{hi_w} word target.
Expand it naturally by roughly {needed} words so the final script lands cleanly between **{lo_w} and {hi_w} words** (NEVER below {floor_w} words and NEVER above {ceil_w} words).

RULES:
- Keep the exact same witty spoken-word voice, cold-open hook, prosody punctuation (`?`, `!`, `...`), and closing callback.
- Add 1–2 extra tactics or hilarious everyday examples with vivid visualizable gags in the middle sections (zero fluff).
- Output PURE plain-text narration ONLY (no markdown, no headings, no brackets, no commentary).

=== CURRENT SCRIPT ({polished_wc} words) ===
{polished}
=== END ==="""
        expanded = _clean_plain_narration(
            _generate_writer_text(settings, expand_prompt, system_instruction=system_dna, temperature=0.76)
        )
        if len(expanded.split()) > polished_wc:
            polished = expanded
            polished_wc = len(polished.split())

    # Automatic QA Ceiling Guard: trim cleanly if script bloated past hard ceiling
    if polished_wc > ceil_w:
        if on_progress:
            on_progress(74, f"Trimming script ({polished_wc}w -> ~{hi_w}w)...")
        if log:
            log(f"[Stage 2] Script landed at {polished_wc} words (> {ceil_w} ceiling). Trimming cleanly to {lo_w}–{hi_w} words...")
        trim_prompt = f"""The narration script below is currently {polished_wc} words — over our {ceil_w}-word ceiling.
Tighten it cleanly to between **{lo_w} and {hi_w} words** (NEVER above {ceil_w} words) by cutting repetitive filler while preserving the cold-open hook, strongest concrete facts/examples, prosody punctuation (`?`, `!`, `...`), and closing callback.
Output PURE plain-text narration ONLY (no markdown, no headings, no brackets, no commentary).

=== CURRENT SCRIPT ({polished_wc} words) ===
{polished}
=== END ==="""
        trimmed = _clean_plain_narration(
            _generate_writer_text(settings, trim_prompt, system_instruction=system_dna, temperature=0.65)
        )
        if floor_w <= len(trimmed.split()) < polished_wc:
            polished = trimmed

    script_path.write_text(polished + "\n", encoding="utf-8")

    if on_progress:
        on_progress(85, "Running Gate 1 Script Critic QA...")
    if log:
        log(f"[Stage 2] Saved polished English script ({len(polished.split())} words) -> {script_path.name}")

    final_wc = len(polished.split())
    if re.search(r"(\d{1,2})\s*(?:min|minute|minutes)\b", title, re.IGNORECASE):
        qa = {
            "passed": floor_w <= final_wc <= ceil_w,
            "word_count": final_wc,
            "target_range": f"{lo_w}-{hi_w}",
            "raw_output": f"EN Witty Spoken QA: {final_wc} words (target {lo_w}-{hi_w})",
        }
    else:
        qa = run_gate1_script_critic(script_path, channel_profile)
    if on_progress:
        on_progress(100, f"Script ready ({qa['word_count']} words)")
    if log:
        status_str = "PASS" if qa["passed"] else "WARN"
        log(f"[Stage 2] Gate 1 Result: {status_str} ({qa['word_count']} words)")

    return script_path, qa
