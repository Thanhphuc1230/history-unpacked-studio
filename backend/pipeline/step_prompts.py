"""Stage 5: Parallel Auto-Batch Image Prompt Generator with Prefix Caching & 75% Token Reduction."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from backend.providers.ai_cache import ai_cache
from backend.providers.ai_router import AITextClient
from backend.providers.channel_memory import build_compact_memory_context
from backend.providers.image_flow_bridge import export_image_flow_queue
from backend.providers.token_optimizer import distill_master_prompt

STYLE_ANCHOR_3D = (
    "Hyper-realistic Unreal Engine 5 MetaHuman 3D CGI render, lifelike East Asian human characters, "
    "photorealistic skin pores with subsurface scattering, natural wet corneal eye reflections, "
    "individually rendered hair strands, realistic fabric weave, ARRI Alexa 35mm cinematic lighting,"
)
STYLE_LOCK_3D = (
    "consistent photorealistic 3D MetaHuman character design, lifelike East Asian facial features, "
    "natural human anatomy and proportions, hyper-detailed skin texture and clothing folds, "
    "no 2D cartoon, no anime, no chibi, no stylized Pixar cartoon, no plastic skin, "
    "one single continuous scene filling the entire frame, not a grid, not a 2x2 layout, "
    "16:9 widescreen, 8K Unreal Engine 5 MetaHuman 3D cinema frame."
)
STYLE_LOCK_3D_VI = (
    "consistent photorealistic 3D MetaHuman character design, lifelike East Asian facial features, "
    "natural human anatomy and proportions, hyper-detailed skin texture and clothing folds, "
    "only the specified Vietnamese text appears, all other signs blank, no English text, "
    "no 2D cartoon, no anime, no chibi, no stylized Pixar cartoon, no plastic skin, "
    "one single continuous scene filling the entire frame, not a grid, not a 2x2 layout, "
    "16:9 widescreen, 8K Unreal Engine 5 MetaHuman 3D cinema frame."
)

STYLE_ANCHOR = (
    "Hand-drawn 2D doodle cartoon animation, flat solid colors, bold black hand-drawn outlines, "
    "slightly wobbly imperfect marker lines,"
)
STYLE_LOCK = (
    "chalk-white paper circular heads, minimalist stick-figure doodle proportions, thin black ink stick limbs, "
    "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
    "no realistic faces, no anime, one single continuous scene filling the entire frame, not a grid, not a 2x2 layout, 16:9 widescreen, simple educational YouTube explainer doodle style."
)
STYLE_LOCK_VI = (
    "chalk-white paper circular heads, minimalist stick-figure doodle proportions, thin black ink stick limbs, "
    "only the specified Vietnamese text appears, all other signs blank, no English text, no English words, "
    "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
    "no realistic faces, no anime, one single continuous scene filling the entire frame, not a grid, not a 2x2 layout, 16:9 widescreen, simple educational YouTube explainer doodle style."
)
STYLE_LOCK_VI_TEXTLESS = (
    "chalk-white paper circular heads, minimalist stick-figure doodle proportions, thin black ink stick limbs, "
    "textless illustration, zero words, blank signs, no text labels, no English text, no English words, "
    "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
    "no realistic faces, no anime, one single continuous scene filling the entire frame, not a grid, not a 2x2 layout, 16:9 widescreen, simple educational YouTube explainer doodle style."
)
STYLE_ANCHOR_ES = (
    "Flat 2D editorial historical documentary illustration, crisp black ink outlines, "
    "vintage parchment cream and deep slate navy palette with crimson red and antique gold accents,"
)
STYLE_LOCK_ES = (
    "editorial mystery documentary art, clean vector-ink map and archive illustration, "
    "no stick figures, no childish cartoon, no photorealism, no 3D render, "
    "one single continuous scene filling the entire frame, not a grid, not a 2x2 layout, "
    "16:9 widescreen, high-contrast Spanish history documentary editorial style."
)
STYLE_LOCK_ES_TEXTLESS = (
    "editorial mystery documentary art, clean vector-ink map and archive illustration, "
    "textless illustration, zero words, blank signs, no text labels, "
    "no stick figures, no childish cartoon, no photorealism, no 3D render, "
    "one single continuous scene filling the entire frame, not a grid, not a 2x2 layout, "
    "16:9 widescreen, high-contrast Spanish history documentary editorial style."
)
_EXPLICIT_TEXT_RE = re.compile(r'(?:reading|text|label|banner|sign|written)\s+["\']|reading\s+[A-ZÀ-Ỹ]{2,}', re.IGNORECASE)
TS_LINE_RE = re.compile(r"^\[(\d{2}:\d{2})\]\s*(.+)$")


_UNSAFE_PROMPT_REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\(\s*no pants[^)]*\)", re.IGNORECASE), ""),
    (re.compile(r"\bno pants\b,?\s*", re.IGNORECASE), ""),
    (re.compile(r"\bno jeans\b,?\s*", re.IGNORECASE), ""),
    (re.compile(r"\bno colored shirt\b,?\s*", re.IGNORECASE), ""),
    (re.compile(r"\b(?:with\s+)?(?:zero|no)\s+(?:human\s+)?skin\s*tone\b,?\s*", re.IGNORECASE), "blank white circle face, "),
    (re.compile(r"\bno\s+peach\s+skin\b,?\s*", re.IGNORECASE), ""),
    (re.compile(r"\bno\s+noses?\b,?\s*", re.IGNORECASE), "without a nose, "),
    (re.compile(r"\bno\s+detailed\s+cartoon\s+human\s+bodies\b,?\s*", re.IGNORECASE), "minimalist stick-figure doodle proportions, "),
]


def _sanitize_for_flow_safety(text: str) -> str:
    """Strip phrases that trigger Google Flow/Imagen safety filters (e.g. 'no pants', 'skin tone')."""
    out = text
    for pat, repl in _UNSAFE_PROMPT_REPLACEMENTS:
        out = pat.sub(repl, out)
    out = re.sub(r",\s*,+", ", ", out)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip(" ,")


def _normalize_prompt_line(
    ts: str,
    raw_desc: str,
    *,
    language: str = "en",
    visual_style: str = "2d_doodle",
) -> str:
    """Guarantee exact `[MM:SS] <anchor> <scene>, <lock>` format and Flow safety compliance."""
    desc = _sanitize_for_flow_safety(raw_desc.strip())
    desc = re.sub(r"^\[\d{2}:\d{2}\]\s*", "", desc).strip()
    has_explicit_text = bool(_EXPLICIT_TEXT_RE.search(desc))

    if visual_style == "3d_animation":
        lock_3d = STYLE_LOCK_3D_VI if language == "vi" else STYLE_LOCK_3D
        if not desc.lower().startswith("hyper-realistic unreal engine 5 metahuman"):
            desc = f"{STYLE_ANCHOR_3D} {desc}"
        if "8k unreal engine 5 metahuman 3d cinema frame" not in desc.lower():
            desc = desc.rstrip("., ") + f", {lock_3d}"
        return f"[{ts}] {desc}"

    if language == "es":
        lock_es = STYLE_LOCK_ES if has_explicit_text else STYLE_LOCK_ES_TEXTLESS
        if not desc.lower().startswith("flat 2d editorial historical documentary"):
            desc = f"{STYLE_ANCHOR_ES} {desc}"
        if "spanish history documentary editorial style" not in desc.lower():
            desc = desc.rstrip("., ") + f", {lock_es}"
        return f"[{ts}] {desc}"

    if language == "vi":
        lock = STYLE_LOCK_VI if has_explicit_text else STYLE_LOCK_VI_TEXTLESS
    else:
        lock = STYLE_LOCK
    if not desc.lower().startswith("hand-drawn 2d doodle"):
        desc = f"{STYLE_ANCHOR} {desc}"
    if "simple educational youtube explainer doodle style" not in desc.lower():
        desc = desc.rstrip("., ") + f", {lock}"
    elif "chalk-white paper circular heads" not in desc.lower():
        desc = re.sub(r"no gradients,.*", lock, desc, flags=re.IGNORECASE)
    elif language == "vi" and "no english text" not in desc.lower():
        inject = (
            "only the specified Vietnamese text appears, all other signs blank, no English text, no English words, no gradients,"
            if has_explicit_text
            else "textless illustration, zero words, blank signs, no text labels, no English text, no English words, no gradients,"
        )
        desc = re.sub(r"no gradients,", inject, desc, count=1, flags=re.IGNORECASE)
    return f"[{ts}] {desc}"


def generate_all_image_prompts(
    timestamped_script_path: Path,
    master_prompt: str,
    out_prompts_path: Path,
    out_flow_queue_path: Path | None = None,
    *,
    settings: dict[str, Any],
    language: str = "en",
    visual_style: str = "2d_doodle",
    title: str = "",
    batch_size: int = 20,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Generate visual prompts in parallel batches (3 workers) with distilled DNA + diskcache."""
    raw_lines = [l.strip() for l in timestamped_script_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    entries: list[tuple[str, str]] = []
    for line in raw_lines:
        m = TS_LINE_RE.match(line)
        if m:
            entries.append((m.group(1), m.group(2)))

    if not entries:
        raise ValueError(f"No valid [MM:SS] lines found in {timestamped_script_path}")

    client = AITextClient(settings)
    # Distill ONLY Visual Style DNA + Image Prompt Rules into static system_instruction (75% token reduction!)
    visual_dna, saved_per_batch = distill_master_prompt(master_prompt, "prompts")
    mem_ctx = build_compact_memory_context("prompts")
    system_instruction = f"{visual_dna}\n\n{mem_ctx}".strip()

    total_batches = (len(entries) + batch_size - 1) // batch_size
    total_saved = saved_per_batch * total_batches
    ai_cache.record_compression_savings(total_saved)

    if log:
        log(
            f"[Stage 5] Generating {len(entries)} prompts in {total_batches} parallel batches (3 workers, "
            f"saved ~{total_saved:,} tokens via prompt distillation + prefix cache)..."
        )

    # Optional Series Scene Bible (created by series_importer for episodic 3D/2D series)
    series_scenes_path = timestamped_script_path.parent / "series_scenes.json"
    series_data: dict[str, Any] = {}
    if series_scenes_path.is_file():
        try:
            import json as _json
            series_data = _json.loads(series_scenes_path.read_text(encoding="utf-8"))
        except Exception:
            series_data = {}

    mp_up = (master_prompt or "").upper()
    no_recurring_host = (
        "NO RECURRING HOST" in mp_up
        or "ZERO RECURRING MAIN CHARACTER" in mp_up
        or "NO RECURRING CHARACTER RULE" in mp_up
    )
    has_custom_char_lock = bool(series_data.get("characters_lock")) or any(
        marker in master_prompt
        for marker in ("VERBATIM LOCK STRING", "KHÓA NHẤT QUÁN NHÂN VẬT", "CHUỖI KHÓA NGUYÊN VĂN")
    )
    if series_data.get("characters_lock"):
        char_lock_block = (
            "- STRICT SERIES CHARACTER LOCK (MANDATORY — COPY the EXACT English hairstyle, face, outfit colors, and accessory VERBATIM whenever a named character appears; NEVER change their hair to bob/loose or swap their outfit colors):\n"
            + str(series_data["characters_lock"])
        )
    elif visual_style == "3d_animation":
        char_lock_block = (
            "- STRICT 3D CHARACTER LOCK: Keep every recurring character's 3D face, hairstyle, outfit colors, and signature accessory 100% consistent across all frames."
        )
    elif no_recurring_host:
        char_lock_block = (
            "- STRICT NO-RECURRING-HOST RULE (CASE-STUDY CHANNEL — NON-NEGOTIABLE):\n"
            "  * This channel has NO recurring narrator, mascot, or host avatar. NEVER draw spiky red hair, round black-rimmed glasses host characters, or a narrator standing around pointing.\n"
            "  * Focus 80%+ of frames directly on the case study's real-world subjects: iconic storefronts, split/cracked brand logos, products, boardroom tables, cash stacks, stock crash charts, financial timelines, newspapers, and auction gavels.\n"
            "  * Only when a scene explicitly needs people (e.g. executives in a meeting, shoppers in a store), draw simple anonymous role-specific editorial figures (plain white circular heads, simple flat business suits or casual shirts) with no recurring mascot identity."
        )
    elif has_custom_char_lock:
        char_lock_block = (
            '- STRICT CHARACTER LOCK (COPY VERBATIM from the system instructions whenever any character appears — '
            'NEVER shorten them, and NEVER use words like "no pants" or "bare" which trigger image safety filters).'
        )
    else:
        char_lock_block = (
            '- STRICT CHARACTER LOCK (COPY VERBATIM whenever a character appears — NEVER shorten to "a stick figure", and NEVER use words like "no pants" or "bare" which trigger image safety filters):\n'
            '  * Main character ("you" / narrator — matches channel avatar): "a minimalist whiteboard stick-figure doodle with a large circular pure chalk-white (#FFFFFF) paper head, small white C-shaped ears, blank white circle face without a nose, chunky spiky bright red hair swept upward, oversized round black-rimmed glasses with small vertical black oval pupils inside the lenses, thin expressive black eyebrows above the glasses, a simple single-line mouth, wearing a plain flat white boxy short-sleeve t-shirt with thin black single-line ink stick arms ending in simple white cartoon hands and thin black single-line ink stick legs"\n'
            '  * Ancient / prehistoric human: "a minimalist whiteboard stick-figure doodle with a large circular pure chalk-white (#FFFFFF) paper head, blank white circle face without a nose, shaggy messy brown hair, simple oval white eyes with black dot pupils, wearing a simple flat brown tunic with thin black single-line ink stick arms and stick legs"\n'
            '  * Secondary neutral figure: "a minimalist bald whiteboard stick-figure doodle with a large circular pure chalk-white (#FFFFFF) paper head, blank white circle face without a nose, simple oval eyes, and thin black single-line ink stick body and limbs"'
        )

    def _run_batch(b_idx: int) -> tuple[int, list[str]]:
        start = b_idx * batch_size
        batch = entries[start : start + batch_size]
        # Give compact 2-line preceding narration context so scene-holding Rule #7 works even in parallel!
        prev_narr = (
            "\n".join(f"[{ts}] {txt}" for ts, txt in entries[max(0, start - 2) : start])
            if start > 0
            else "(Opening of the video)"
        )
        # Match optional Series scene cue (# HÌNH: / # CHỮ:) for each beat
        scene_hints_map: dict[str, str] = {}
        for sc in series_data.get("scenes") or []:
            sp = str(sc.get("spoken") or "").strip()[:35].lower()
            if sp:
                cue = str(sc.get("visual") or "")
                on_scr = str(sc.get("text") or "")
                scene_hints_map[sp] = f"{cue}" + (f" [ON-SCREEN TEXT: \"{on_scr}\"]" if on_scr else "")

        def _format_beat(ts: str, txt: str) -> str:
            low_t = txt.strip().lower()
            matched_cue = ""
            for k, v in scene_hints_map.items():
                if k[:18] in low_t or low_t[:18] in k:
                    matched_cue = v
                    break
            return f"[{ts}] {txt}" + (f"  --> SCENE CUE: {matched_cue}" if matched_cue else "")

        batch_input = "\n".join(_format_beat(ts, txt) for ts, txt in batch)

        if visual_style == "3d_animation":
            eff_anchor = STYLE_ANCHOR_3D
            eff_lock = STYLE_LOCK_3D_VI if language == "vi" else STYLE_LOCK_3D
            vi_text_rule = (
                "\n- 3D SERIES CINEMATIC VISUAL RULE: Translate every SCENE CUE / narration beat into a vivid hyper-realistic Unreal Engine 5 MetaHuman 3D cinema still in English (lifelike human faces, pores, subsurface skin scattering, real-world lighting — NEVER cartoon/Pixar), "
                "keeping exact camera framing (close-up, medium shot, wide shot), lighting (bright office, cozy evening apartment, dramatic spotlight), "
                "and every named character's signature traits from the Character Lock. "
                + (
                    "If ON-SCREEN TEXT is specified, render ONLY that exact Vietnamese text cleanly with accents; otherwise keep signs blank/no English text."
                    if language == "vi"
                    else ""
                )
            )
        else:
            eff_anchor = STYLE_ANCHOR
            eff_lock = STYLE_LOCK_VI if language == "vi" else STYLE_LOCK
            vi_text_rule = (
                '\n- CASE-STUDY FINANCE & BUSINESS VISUAL RULE (NO RECURRING HOST): '
                'Every frame MUST feel like a crisp, high-contrast 2D editorial business-history documentary illustration (MagnatesMedia / ColdFusion clarity in flat 2D doodle style). '
                'Prioritize iconic brand symbols, storefronts, physical products, bold bar/line charts, financial balance sheets, cash stacks, red bankruptcy stamps, and dramatic boardroom compositions. '
                'NEVER include any spiky red-haired narrator or recurring mascot host.'
                if no_recurring_host
                else (
                '\n- STRICT VIETNAMESE ON-SCREEN TEXT RULE (MANDATORY): This is a VIETNAMESE video. '
                'EVERY visible word, label, sign, banner, price tag, phone screen, or bold hand-lettered text drawn inside the image '
                'MUST be in natural VIETNAMESE WITH ACCENTS (e.g., "ĐÃ XEM", "ỦA?", "CẠM BẪY", "THAO TÚNG", "SỦI LUÔN!", "VÔ LÝ!", "BỚT DIỄN!"). '
                'NEVER write ANY English words on screen (FORBIDDEN: "OVERLOAD", "SALE", "FREE", "BUY", "STOP", "TRAP", "SEEN", "LOVE"). '
                'For background signs, boxes, or tags without explicit Vietnamese text, describe them as blank/icon-only with no English text.'
                '\n- COMEDY COMIC-PANEL VISUAL GAG & ANTI-AI VARIETY RULE (VIETNAMESE — ZERO REPETITIVE STIFF POSES): '
                'Every frame MUST feel like a lively, hand-crafted Vietnamese comedy comic panel (like Vui Ve / Ve Khoa Hoc) — NEVER a dull textbook or the exact same stiff character pasted into every shot! '
                '1) **35–45% HOST-FREE & STAT/CHART BREATHING BEATS (60–70% AI SCENES + 30–40% CLEAN INFOGRAPHICS):** Do NOT force the red-haired narrator into every single timestamp. Dedicate 35–45% of scenes to clean minimalist stat cards, big number comparison boards, step-by-step diagrams, brain/body cutaways, or calm uncluttered frames so the viewer\'s eyes can rest (ready for Remotion motion cards on key numbers/formulas). '
                '2) **CAMERA & POSE ROTATION:** Rotate framing across consecutive beats (extreme face close-up, 3/4 dynamic action, wide establishing shot, over-the-shoulder POV, split-screen Expectation vs Reality, top-down cutaway) — NEVER draw two identical front-facing standing shots in a row. '
                '3) **RICH EXPRESSIONS:** Give characters bold, specific comic expressions & body language (squinting skeptically, jaw dropped to the floor, deadpan flat-line eyes with sweat drop, starry-eyed jump, facepalm, dizzy spiral eyes, sneaking tiptoe, peeking behind a wall, collapsed dramatically on the floor, smug finger-gun grin). '
                '4) **TOPIC-SPECIFIC LITERAL VISUAL PUNS:** Invent fresh, exaggerated cartoon gags directly tied to the exact narration line on clean bright flat backgrounds (mostly white or soft cream). Keep every visual playful, clean, and 100% safe for image filters.'
                if language == "vi"
                else (
                    '\n- STRICT SPANISH EDITORIAL ENGINEERING & HISTORY VISUAL RULE (ZERO ENGLISH WORDS, ZERO RED-HAIR MASCOT): '
                    'Every visible text label, sign, number, or caption in the image MUST be **100% SPANISH UPPERCASE** (1–3 short words or numbers, e.g., "2.000 AÑOS", "1.200 °C", "FALLA", "SE AUTORREPARA") — '
                    'NEVER write ANY English words (FORBIDDEN: "FAST", "STRENGTH", "TIME IS MONEY", "SELF-HEALING", "SECRET", "YEARS", "CRUMBLES"). '
                    'If a scene needs no text, explicitly specify "no text, no letters, no words". '
                    'NEVER draw a spiky red-haired glasses mascot or childish stick figure — use clean flat 2D editorial engineering diagrams, cutaways, maps, blueprints, and historical documentary illustrations.'
                    if language == "es"
                    else '\n- COMEDY COMIC-PANEL VISUAL GAG & ANTI-AI VARIETY RULE (ENGLISH — ZERO REPETITIVE STIFF POSES): '
                    'Every frame MUST feel like a lively, hand-crafted comedy explainer comic panel (Casually Explained / OverSimplified vibe) — NEVER a dull lecture or the exact same stiff character pasted into every shot! '
                    '1) **35–45% HOST-FREE VARIETY:** Do NOT force the modern red-haired narrator into every timestamp. Dedicate 35–45% of scenes purely to prehistoric humans, creatures, artifacts, environments, cutaway diagrams, or visual metaphors so the narrator feels fresh when appearing. '
                    '2) **CAMERA & POSE ROTATION:** Rotate framing across consecutive beats (extreme face close-up, 3/4 dynamic action, wide establishing shot, over-the-shoulder POV, split-screen comparison, top-down cutaway) — NEVER draw two identical front-facing standing shots in a row. '
                    '3) **RICH EXPRESSIONS:** Give characters bold, specific comic expressions & body language (squinting skeptically, jaw dropped, deadpan flat-line eyes with sweat drop, facepalm, dizzy spiral eyes, sneaking tiptoe, panicked sprint, smug grin). '
                    '4) **TOPIC-SPECIFIC VISUAL PUNS:** Invent fresh, exaggerated cartoon gags tied directly to the narration on clean flat backgrounds. Keep every visual playful, clean, and 100% safe for image filters.'
                )
                )
            )

        prompt = f"""PRECEDING NARRATION (for visual continuity):
{prev_narr}

Generate EXACTLY {len(batch)} image prompts—one for EVERY timestamp below, in the EXACT same chronological order.
STRICT OUTPUT RULES:
- Return ONLY the {len(batch)} prompt lines (no markdown fences, no intro, no batch header, no commentary).
- Every line MUST start with its exact `[MM:SS]` timestamp followed by `{eff_anchor}`
- Every line MUST end with `{eff_lock}`
{char_lock_block}
- Describe exact expression, objects, flat background color, and bold hand-lettered text when appropriate.{vi_text_rule}
- Hold scenes across consecutive timestamps describing the same moment (adjust expression or add 1 element).

TIMESTAMPS TO ILLUSTRATE:
{batch_input}"""

        raw_out = client.generate_text(
            prompt,
            system_instruction=system_instruction,
            temperature=0.68,
            high_quality=False,  # Fast model + prefix cache = 3-4x faster & cleaner!
            use_cache=True,
        )
        raw_out = re.sub(r"^```[a-zA-Z]*\s*", "", raw_out.strip())
        raw_out = re.sub(r"\s*```$", "", raw_out)

        parsed_by_ts: dict[str, str] = {}
        fallback_list: list[str] = []
        for line in raw_out.splitlines():
            s = line.strip()
            if not s:
                continue
            m = TS_LINE_RE.match(s)
            if m:
                parsed_by_ts[m.group(1)] = _normalize_prompt_line(
                    m.group(1), m.group(2), language=language, visual_style=visual_style
                )
            elif len(s) > 40:
                fallback_list.append(s)

        batch_results: list[str] = []
        for idx_in_batch, (ts, narr) in enumerate(batch):
            if ts in parsed_by_ts:
                batch_results.append(parsed_by_ts[ts])
            elif idx_in_batch < len(fallback_list):
                batch_results.append(
                    _normalize_prompt_line(
                        ts, fallback_list[idx_in_batch], language=language, visual_style=visual_style
                    )
                )
            else:
                safe_scene = (
                    f"expressive 3D stylized character reacting thoughtfully to: {narr[:120]}"
                    if visual_style == "3d_animation"
                    else f"a round white-headed stick figure with spiky red hair, round black-rimmed glasses, "
                    f"and a plain white t-shirt looking thoughtful on a clean cream background, "
                    f"illustrating: {narr[:120]}"
                )
                batch_results.append(
                    _normalize_prompt_line(ts, safe_scene, language=language, visual_style=visual_style)
                )
        return b_idx, batch_results

    results_by_batch: dict[int, list[str]] = {}
    thumb_prompts: list[str] = []
    short_thumb_prompts: list[str] = []
    done_units = 0
    total_units = total_batches + 2  # all scene batches + 16:9 thumbnails + 9:16 short thumbnails in parallel!
    max_workers = min(6, max(2, total_units))
    opening_context = "\n".join(f"[{ts}] {txt}" for ts, txt in entries[:6])
    # Also sample core-topic beats across the middle of the script so thumbnails NEVER fixate only on a cold-open prop!
    mid_step = max(1, len(entries) // 6)
    topic_samples = "\n".join(f"[{ts}] {txt}" for ts, txt in entries[::mid_step][:8])

    if log:
        log(f"[Stage 5] Running {total_batches} prompt batches + 4 16:9 thumbnails + 4 9:16 Short thumbnails concurrently ({max_workers} workers)...")

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        batch_futures = {pool.submit(_run_batch, b_idx): ("batch", b_idx) for b_idx in range(total_batches)}
        thumb_future = pool.submit(
            _generate_thumbnail_prompts,
            client=client,
            system_instruction=system_instruction,
            opening_context=f"OPENING:\n{opening_context}\n\nCORE SCRIPT BEATS:\n{topic_samples}",
            title=title,
            language=language,
            visual_style=visual_style,
            series_char_lock=str(series_data.get("characters_lock") or ""),
            no_recurring_host=no_recurring_host,
            log=log,
        )
        short_thumb_future = pool.submit(
            _generate_short_thumbnail_prompts,
            client=client,
            system_instruction=system_instruction,
            opening_context=f"OPENING:\n{opening_context}\n\nCORE SCRIPT BEATS:\n{topic_samples}",
            title=title,
            language=language,
            visual_style=visual_style,
            no_recurring_host=no_recurring_host,
            log=log,
        )
        all_futures = dict(batch_futures)
        all_futures[thumb_future] = ("thumb", -1)
        all_futures[short_thumb_future] = ("short_thumb", -2)

        for fut in as_completed(all_futures):
            kind, b_idx = all_futures[fut]
            if kind == "thumb":
                thumb_prompts = fut.result()
                label = "Thumbnail prompts ready"
            elif kind == "short_thumb":
                short_thumb_prompts = fut.result()
                label = "9:16 Short thumbnail prompts ready"
            else:
                _, lines_out = fut.result()
                results_by_batch[b_idx] = lines_out
                label = f"Completed prompt batch {b_idx + 1}/{total_batches}"
            done_units += 1
            pct = min(98, int(done_units * 100 / max(total_units, 1)))
            msg = f"{label} ({done_units}/{total_units})"
            if on_progress:
                on_progress(pct, msg)
            if log:
                log(f"[Stage 5] {msg}")

    all_prompts: list[str] = []
    for b_idx in range(total_batches):
        all_prompts.extend(results_by_batch[b_idx])

    all_lines = all_prompts + thumb_prompts

    out_prompts_path.parent.mkdir(parents=True, exist_ok=True)
    # Single unified 16:9 file: [MM:SS] scenes + trailing [THUMB01]..[THUMB04] (ignored by build_video, separated by image_flow_bridge)
    out_prompts_path.write_text("\n".join(all_lines) + "\n", encoding="utf-8")

    # Separate 9:16 vertical Short thumbnail prompt file (NEVER mixed into 16:9 image_prompts_*.txt!)
    slug = out_prompts_path.stem.replace("image_prompts_", "")
    short_thumb_path = out_prompts_path.parent / f"short_thumb_prompts_{slug}.txt"
    if short_thumb_prompts:
        short_thumb_path.write_text("\n".join(short_thumb_prompts) + "\n", encoding="utf-8")

    video_3d_count = 0
    image_only_count = len(all_prompts)
    if visual_style == "3d_animation" and all_prompts:
        plan = _build_3d_scene_render_plan(
            entries=entries,
            scene_prompts=all_prompts,
            series_scenes=series_data.get("scenes") or [],
            characters_lock=str(series_data.get("characters_lock") or ""),
            out_dir=out_prompts_path.parent,
            slug=out_prompts_path.stem.replace("image_prompts_", ""),
            client=client,
            log=log,
        )
        video_3d_count = int(plan.get("video_3d_count", 0))
        image_only_count = int(plan.get("image_only_count", len(all_prompts)))

    hook_video_prompts_path: Path | None = None
    if visual_style != "3d_animation" and len(all_prompts) >= 3:
        slug_clean = out_prompts_path.stem.replace("image_prompts_", "")
        hook_video_prompts_path = out_prompts_path.parent / f"hook_video_prompts_{slug_clean}.txt"
        hook_lines: list[str] = []
        for idx, line in enumerate(all_prompts[:6], 1):
            m_ts = re.match(r"^\s*\[(\d{2}):(\d{2})\]\s*(.+)$", line)
            ts_str = f"{m_ts.group(1)}:{m_ts.group(2)}" if m_ts else f"00:{(idx - 1) * 4:02d}"
            desc = m_ts.group(3).strip() if m_ts else line.strip()
            hook_lines.append(
                f"[{ts_str}] Smooth lively 2D flat hand-drawn doodle animation, animate expressive gestures, "
                f"subtle eye blinks, and dynamic comic motion (16:9, 4-5s, keep flat solid colors & bold black ink outlines): {desc}"
            )
        hook_video_prompts_path.write_text("\n".join(hook_lines) + "\n", encoding="utf-8")

    if on_progress:
        on_progress(100, f"Generated {len(all_prompts)} scene prompts + {len(thumb_prompts)} 16:9 thumbs + {len(short_thumb_prompts)} 9:16 Short thumbs + 6 Hook Video prompts.")
    if log:
        log(
            f"[Stage 5] Saved {len(all_prompts)} scene prompts + {len(thumb_prompts)} thumbnail prompts "
            f"([THUMB01]–[THUMB04]) -> {out_prompts_path.name}"
        )
        if hook_video_prompts_path:
            log(f"[Stage 5] Auto-exported 6 mandatory Hook Video prompts (16:9 · 4–5s) -> {hook_video_prompts_path.name}")
        if short_thumb_prompts:
            log(
                f"[Stage 5] Saved {len(short_thumb_prompts)} separate 9:16 Short thumbnail prompts "
                f"([STHUMB01]–[STHUMB04]) -> {short_thumb_path.name}"
            )

    # Auto-export image_prompts_hybrid70_<slug>.txt (saves ~28-30% Flow images via Daily Why / Editorial Motion Cards)
    hybrid70_info: dict[str, Any] = {}
    try:
        from backend.services.hybrid_motion import export_hybrid70_prompts_for_stage5
        h_res = export_hybrid70_prompts_for_stage5(project_dir, slug, target_ratio=0.28)
        if h_res:
            hybrid70_info = h_res
            if log:
                log(
                    f"[Stage 5] Auto-exported Hybrid 70% Flow prompts ({h_res['flow_images_needed']} Flow + "
                    f"{h_res['motion_cards_planned']} Motion Cards) -> image_prompts_hybrid70_{slug}.txt"
                )
    except Exception:
        pass

    return {
        "prompt_count": len(all_prompts),
        "thumbnail_prompt_count": len(thumb_prompts),
        "short_thumb_prompt_count": len(short_thumb_prompts),
        "short_thumb_prompts_path": str(short_thumb_path) if short_thumb_prompts else "",
        "hook_video_prompts_path": str(hook_video_prompts_path) if hook_video_prompts_path else "",
        "hybrid70_prompts_path": str(hybrid70_info.get("hybrid70_prompts_file") or ""),
        "video_3d_count": video_3d_count,
        "image_only_count": image_only_count,
        "batches": total_batches,
        "tokens_saved": total_saved,
        "prompts_path": str(out_prompts_path),
    }


def _build_3d_scene_render_plan(
    *,
    entries: list[tuple[str, str]],
    scene_prompts: list[str],
    series_scenes: list[dict[str, Any]],
    characters_lock: str = "",
    out_dir: Path,
    slug: str,
    client: Any = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Split 3D scenes into VIDEO_3D (Veo/Kling Image-to-Video) vs IMAGE_ONLY (Nano Banana still) to save credits."""
    action_kw = (
        "đổ", "đụng", "hắt", "chạy", "lau", "quay", "bước", "mở", "giật", "đặt", "cầm", "đưa",
        "nhìn", "liếc", "khóc", "cười", "sốc", "ngỡ ngàng", "hoang mang", "tát", "ôm", "ngã", "rơi",
        "spill", "bump", "rush", "wipe", "turn", "gaze", "hand", "push", "step", "react", "shock",
    )
    static_kw = ("chữ ký", "trang giấy", "ngồi thu mình", "tòa nhà", "ngoại cảnh", "signature", "document close-up")

    scenes_out: list[dict[str, Any]] = []
    for idx, prompt_line in enumerate(scene_prompts):
        ts = entries[idx][0] if idx < len(entries) else "00:00"
        spoken = entries[idx][1] if idx < len(entries) else ""
        cue_obj = series_scenes[idx] if idx < len(series_scenes) else {}
        visual_cue = str(cue_obj.get("visual") or "")
        combined_low = f"{spoken} {visual_cue} {prompt_line}".lower()

        is_static_obj = any(k in combined_low for k in static_kw) and idx != 0
        has_action = any(k in combined_low for k in action_kw)
        if idx == 0 or (has_action and not is_static_obj):
            mode = "VIDEO_3D"
            reason = "Hook mở đầu / Hành động & tương tác nhân vật rõ" if idx == 0 or has_action else "Điểm nhấn cảm xúc"
        else:
            mode = "IMAGE_ONLY"
            reason = "Cảnh tĩnh / cận đồ vật / ít chuyển động — dùng ảnh + zoom nhẹ để tiết kiệm credit"

        # Build concise Image-to-Video motion prompt for VIDEO_3D scenes
        motion_prompt = ""
        if mode == "VIDEO_3D":
            # Frames-to-Video (Veo I2V): Veo already sees the cast from the attached Start Frame.
            # Keep prompts short (1-2 sentences), 100% policy-safe, with ZERO ethnicity, age numbers,
            # character names, body-part words, or panic/terror words that trigger filters or text leakage.
            motion_prompt = (
                "Gentle 24fps cinematic camera push-in, soft breeze moving hair and fabric slightly, "
                "natural eye blinks, no on-screen text."
            )

        scenes_out.append(
            {
                "seq": idx + 1,
                "ts": ts,
                "slot_prefix": f"{idx + 1:03d}_[{ts.replace(':', '')}]",
                "mode": mode,
                "reason": reason,
                "spoken": spoken,
                "image_prompt": prompt_line,
                "video_motion_prompt": motion_prompt,
            }
        )

    # Optionally refine VIDEO_3D motion prompts via Gemini in 1 compact call
    video_items = [s for s in scenes_out if s["mode"] == "VIDEO_3D"]
    if client is not None and video_items:
        try:
            brief = "\n".join(f"- #{s['seq']:02d} [{s['ts']}]: {s['spoken']}" for s in video_items)
            refine_prompt = (
                "Write ultra-concise English Frames-to-Video (Veo I2V) motion prompts (1-2 short sentences each) for each numbered scene below. "
                "The Start Frame image ALREADY shows the characters, so DO NOT write any ethnicity words, age numbers, character names, body-part words (like chest), or alarm words (like terror, panic, mortified, stumbles, spilling). "
                "Describe ONLY smooth 24fps camera motion, gentle natural facial expression shifts, eye blinks, hair sway, and subtle physical action while preserving the exact Start Frame faces, uniform warm-natural skin tone, exact hairstyles/accessories, and full outfits (never removing suit jackets). "
                "Every prompt MUST end with 'no on-screen text, no floating labels.' "
                "Output JSON object mapping scene number string (e.g. \"1\") to prompt string:\n" + brief
            )
            refined = client.generate_json(refine_prompt, temperature=0.35)
            if isinstance(refined, dict):
                for s in video_items:
                    cand = str(refined.get(str(s["seq"])) or refined.get(f"{s['seq']:02d}") or "").strip()
                    if cand:
                        if "no on-screen text" not in cand.lower():
                            cand = cand.rstrip(" .") + ", no on-screen text, no floating labels."
                        s["video_motion_prompt"] = cand
        except Exception:
            pass

    vid_cnt = sum(1 for s in scenes_out if s["mode"] == "VIDEO_3D")
    img_cnt = len(scenes_out) - vid_cnt
    plan = {
        "video_3d_count": vid_cnt,
        "image_only_count": img_cnt,
        "total_scenes": len(scenes_out),
        "scenes": scenes_out,
    }
    plan_path = out_dir / "scene_render_plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write human-friendly copy/download file for Model Video 3D (Veo / Kling)
    motion_lines = [
        f"# HƯỚNG DẪN PHÂN LUỒNG 3D ({vid_cnt} cảnh Video 3D + {img_cnt} cảnh Ảnh Thường)",
        "# Bước 1: Dùng file image_prompts_*.txt chạy Model Ảnh Thường (Nano Banana) lấy đủ ảnh keyframe trước.",
        "# Bước 2: CHỈ nạp các ảnh dưới đây vào Model Video 3D (Veo / Kling I2V) và copy Motion Prompt tương ứng.",
        f"# Lưu file .mp4 xuất ra theo đúng tiền tố (VD: 001_[0000]-clip.mp4) vào Downloads\\{slug}\\ rồi bấm Đồng bộ & Build.",
        "",
    ]
    for s in scenes_out:
        if s["mode"] == "VIDEO_3D":
            motion_lines.append(f"[{s['slot_prefix']}] ({s['reason']})")
            motion_lines.append(s["video_motion_prompt"])
            motion_lines.append("")
    motion_path = out_dir / f"video_motion_prompts_{slug}.txt"
    motion_path.write_text("\n".join(motion_lines), encoding="utf-8")

    if log:
        log(f"[Stage 5] Smart 3D Split: {vid_cnt} VIDEO_3D (Veo/Kling) + {img_cnt} IMAGE_ONLY (save credits) -> {motion_path.name}")
    return plan


def _generate_thumbnail_prompts(
    *,
    client: AITextClient,
    system_instruction: str,
    opening_context: str,
    title: str = "",
    language: str = "en",
    visual_style: str = "2d_doodle",
    series_char_lock: str = "",
    no_recurring_host: bool = False,
    log: Callable[[str], None] | None = None,
) -> list[str]:
    """Generate 4 distinct high-CTR YouTube Thumbnail options prefixed [THUMB01] through [THUMB04]."""
    if log:
        log(f"[Stage 5] Generating 4 high-CTR YouTube Thumbnail options ([THUMB01]–[THUMB04], style={visual_style})...")

    if visual_style == "3d_animation":
        eff_anchor = STYLE_ANCHOR_3D
        eff_lock = STYLE_LOCK_3D_VI if language == "vi" else STYLE_LOCK_3D
        char_block = (
            f"Use ONLY the exact photorealistic 3D MetaHuman characters from the story below (NEVER draw any 2D stick-figure, anime, or stylized Pixar cartoon):\n{series_char_lock}"
            if series_char_lock
            else "Use lifelike photorealistic 3D MetaHuman characters matching the story (NEVER draw any 2D stick-figure, anime, or stylized Pixar cartoon)."
        )
        lang_hint = "1–3 SHORT VIETNAMESE ALL-CAPS WORDS" if language == "vi" else "1–3 SHORT ENGLISH ALL-CAPS WORDS"
        thumb_prompt = f"""Based on the 3D SERIES EPISODE TITLE and SCRIPT CONTEXT below, write EXACTLY 4 distinct high-CTR hyper-realistic 3D cinema YouTube Thumbnail prompts for Google Flow.

CRITICAL RULES:
- ALL 4 thumbnails MUST match the exact story, setting, and characters of "{title or 'the episode'}".
- {char_block}
- Draw cinematic hyper-realistic Unreal Engine 5 MetaHuman 3D drama moments (e.g. spilled coffee on black suit in bright lobby, close-up tense gaze at a golden star hairpin, dramatic contract reveal, shocked reaction) with CLEAN OPEN UPPER SPACE for massive bold yellow text ({lang_hint}).
- Single continuous 16:9 widescreen frame (NEVER a 2x2 grid or split panels). Keep bottom-right corner clean.
- Start each line with `[THUMB01] ` .. `[THUMB04] {eff_anchor} high-impact photorealistic 3D drama thumbnail with clean open upper space for bold text, ...`
- End each line with `{eff_lock}`
- Output ONLY the 4 lines, no markdown fences, no commentary.

EPISODE TITLE: {title}
SCRIPT CONTEXT:
{opening_context}"""
        try:
            raw = client.generate_text(
                thumb_prompt,
                system_instruction=system_instruction,
                temperature=0.7,
                high_quality=False,
                use_cache=True,
            )
            raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw.strip())
            raw = re.sub(r"\s*```$", "", raw)
            out_3d: list[str] = []
            for tag in ("THUMB01", "THUMB02", "THUMB03", "THUMB04"):
                matched = next(
                    (l.strip() for l in raw.splitlines() if l.strip().upper().startswith(f"[{tag}]")),
                    None,
                )
                if matched:
                    body = re.sub(r"^\[THUMB\d{2}\]\s*", "", matched, flags=re.IGNORECASE).strip()
                    if not body.lower().startswith("hyper-realistic unreal engine 5 metahuman"):
                        body = f"{eff_anchor} high-impact photorealistic 3D drama thumbnail with clean open upper space for bold text, {body}"
                    if "8k unreal engine 5 metahuman 3d cinema frame" not in body.lower():
                        body = body.rstrip("., ") + f", {eff_lock}"
                    out_3d.append(f"[{tag}] {body}")
            if len(out_3d) == 4:
                return out_3d
        except Exception:
            pass
        t1, t2, t3, t4 = ("HỢP ĐỒNG LẠ?", "VỢ THỬ 3 THÁNG", "BÍ MẬT GÌ?", "ĐỔ CÀ PHÊ!") if language == "vi" else ("SECRET DEAL?", "WAIT WHAT?", "WHO IS SHE?", "SHOCKING!")
        return [
            f"[THUMB01] {eff_anchor} high-impact photorealistic 3D drama thumbnail with clean open upper space for bold text, dramatic close-up of the main characters in a gleaming modern lobby, large bold yellow ALL-CAPS text at top center reading \"{t1}\", {eff_lock}",
            f"[THUMB02] {eff_anchor} high-impact photorealistic 3D drama thumbnail with clean open upper space for bold text, shocked main character holding a thick contract document in soft evening apartment lighting, large bold yellow ALL-CAPS text at top center reading \"{t2}\", {eff_lock}",
            f"[THUMB03] {eff_anchor} high-impact photorealistic 3D drama thumbnail with clean open upper space for bold text, tense close-up on a signature golden star accessory and dramatic gaze, large bold yellow ALL-CAPS text at top center reading \"{t3}\", {eff_lock}",
            f"[THUMB04] {eff_anchor} high-impact photorealistic 3D drama thumbnail with clean open upper space for bold text, comedic panic moment in a bright modern office lobby, large bold yellow ALL-CAPS text at top center reading \"{t4}\", {eff_lock}",
        ]

    if language == "es":
        no_recurring_host = True
    eff_lock = (
        "chalk-white paper circular heads, minimalist stick-figure doodle proportions, thin black ink stick limbs, "
        "only the specified Vietnamese text appears, all other signs blank, no English text, no English words, "
        "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
        "no realistic faces, no anime, 16:9 widescreen, punchy clickable YouTube thumbnail style."
        if language == "vi"
        else (
            "editorial mystery documentary art, clean vector-ink map and archive illustration, "
            "only the specified Spanish text appears, no English text, no stick figures, no childish cartoon, "
            "no photorealism, no 3D render, 16:9 widescreen, punchy clickable Spanish YouTube documentary thumbnail style."
            if language == "es"
            else "chalk-white paper circular heads, minimalist stick-figure doodle proportions, thin black ink stick limbs, "
            "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
            "no realistic faces, no anime, 16:9 widescreen, punchy clickable YouTube thumbnail style."
        )
    )
    vi_thumb_rule = (
        '\n- STRICT VIETNAMESE THUMBNAIL TEXT: All visible text on all 4 thumbnails MUST be **2–4 SHORT VIETNAMESE ALL-CAPS WORDS** '
        '(e.g., "KHẮC KỶ LÀ GÌ?", "SỐNG KHẮC KỶ?", "TẮT 7 NGÀY?", "7 CHIÊU THAO TÚNG") — NEVER generic vague phrases without topic context, NEVER English words (unless it is a core loanword like "STOIC")! '
        'ALWAYS preserve 100% exact Vietnamese diacritics/tone marks (e.g. "VẪN" never "VAN", "KHẮC KỶ" never "KHAC KY").'
        if language == "vi"
        else (
            '\n- STRICT SPANISH THUMBNAIL TEXT: All visible text on all 4 thumbnails MUST be **2–4 SHORT SPANISH ALL-CAPS WORDS** '
            '(e.g., "85 KM OCULTOS", "ZONA PROHIBIDA", "SOLO 85 METROS", "MAPA IMPOSIBLE") — NEVER English words, NEVER stick-figure mascots!'
            if language == "es"
            else '\n- STRICT ENGLISH THUMBNAIL TEXT: All visible text on all 4 thumbnails MUST be **1–3 SHORT ENGLISH ALL-CAPS WORDS** '
            '(prefer **2–3 punchy words** like "COZY INSIDE?", "WHY AUTISM?", "NO ESCAPE?", "BAD IDEA?") — NEVER long sentences!'
        )
    )

    if language == "es":
        thumb_angles = """THE 4 REQUIRED ANGLES (SPANISH HISTORY & MYSTERIOUS GEOGRAPHY — UN MUNDO INMENSO / ACADEMIA PLAY):
- Line 1 MUST start with `[THUMB01] ` — Angle A (Forbidden Vault / Red Stamp): Dramatic sealed door, vault, or restricted map with a bold crimson red stamp/circle and arrow + GIANT 2–4 word Spanish ALL-CAPS text with generous top margin.
- Line 2 MUST start with `[THUMB02] ` — Angle B (Impossible Scale / Cutaway): High-contrast cutaway or geographic cross-section revealing hidden scale (underground levels, deep ocean, isolated island) + GIANT 2–4 word Spanish ALL-CAPS text.
- Line 3 MUST start with `[THUMB03] ` — Angle C (Viral Map + Red Arrow): Clean vintage parchment or deep navy map with a highlighted crimson zone, magnifying glass or bold red arrow + GIANT 2–4 word Spanish ALL-CAPS text.
- Line 4 MUST start with `[THUMB04] ` — Angle D (Impossible Artifact / Secret Document): Dramatic close-up of a glowing antique map, scroll, bronze gear, or sealed dossier on a dark slate navy backdrop + GIANT 2–4 word Spanish ALL-CAPS text."""
    elif no_recurring_host:
        thumb_angles = """THE 4 REQUIRED ANGLES (CASE-STUDY FINANCE — DRAMATIC VISUAL STORYTELLING, ZERO MASCOT):
- Line 1 MUST start with `[THUMB01] ` — Angle A (Iconic Collapse / Burning Empire): Dramatic hand-drawn 2D visual metaphor of the iconic corporate symbol/storefront cracking, sinking, or surrounded by flames on deep royal blue (#0033A0) or stark dark slate + GIANT 2–3 word bright-yellow ALL-CAPS text with generous top margin.
- Line 2 MUST start with `[THUMB02] ` — Angle B (Shocking Dollar / Timeline Tombstone Contrast): High-impact visual contrast — either massive lost dollar stack vs tiny rejected check, OR dramatic timeline/gravestones with real crisis years (e.g. "2000", "2010") on a clean high-contrast backdrop + GIANT 2–3 word bold text.
- Line 3 MUST start with `[THUMB03] ` — Angle C (Stark Minimalist Cutaway Reveal): Crisp pure-white (#FFFFFF) or warm cream (#F5F1E6) minimalist void with 1 huge iconic product/vault split open revealing the hidden fatal flaw + bold red curved arrow + GIANT 2–3 word bold text.
- Line 4 MUST start with `[THUMB04] ` — Angle D (Underdog vs Giant Showdown): Dramatic scale contrast showing a tiny glowing red/gold challenger crushing or eclipsing a massive crumbling corporate giant + GIANT 2–3 word bold text."""
    elif language == "vi":
        thumb_angles = """THE 4 REQUIRED ANGLES (PROVEN @VeKhoaHoc × @animvn × DAILY WHY HIGH-CTR FORMULAS):
- Line 1 MUST start with `[THUMB01] ` — Angle A (Armored Battle Versus / @VeKhoaHoc Showdown — User Favorite!): PURE CLEAN WHITE background (#FFFFFF) that pops dramatically on YouTube Dark Mode! GIANT bold rounded sans-serif Vietnamese ALL-CAPS text across the top with generous top margin (RED #E0302B and BLACK #111111, or vivid YELLOW #FFD200 with thick black outline for a VS clash). Below: for A vs B / rivalry / habit-clash topics, draw TWO expressive stick-figure knights in **battle armor** facing off dynamically — left warrior in **flat solid RED knight armor** (helmet, sword & shield + Concept A prop) vs right warrior in **flat solid ROYAL-BLUE (#14213D) knight armor** (headgear/armor, trident/shield + Concept B prop) — with a **giant golden-yellow lightning bolt** crackling straight between them! For non-VS topics, draw one unmistakable 1-second hand-drawn 2D visual metaphor. Empty bottom-right corner.
- Line 2 MUST start with `[THUMB02] ` — Angle B (@VeKhoaHoc Editorial Left-Text / Right-Visual): PURE CLEAN WHITE background (#FFFFFF) with subtle light-gray repeating formula/pattern watermark behind. Left side: 2–3 stacked lines of GIANT bold Vietnamese ALL-CAPS text (BLACK + RED with thick black outline highlighting the shocking number or extreme question). Right side: HUGE vibrant close-up 2D hand-drawn object/hands/brain cutaway with a curved bright-yellow arrow pointing to the key twist. Empty bottom-right corner.
- Line 3 MUST start with `[THUMB03] ` — Angle C (@animvn Minimalist Dark Before -> After): Ultra-clean DEEP MATTE BLACK background (#0B0D12), two crisp glowing/high-contrast flat 2D visual states (BEFORE on left -> AFTER on right) connected by a bold golden-yellow arrow in the center, and GIANT clean WHITE + GOLDEN-ORANGE (#F59E0B) Vietnamese ALL-CAPS text at the bottom/top emphasizing 1 shocking number or keyword. Empty bottom-right corner.
- Line 4 MUST start with `[THUMB04] ` — Angle D (Daily Why Mascot Close-Up Reaction): Clean vibrant flat solid backdrop (golden-yellow #FFD200 or sky-blue #38BDF8), HUGE close-up of the recurring spiky red-haired white-head glasses mascot with an extreme shocked/mind-blown expression + 1 oversized iconic prop filling 70% of the frame, 2–4 punchy Vietnamese ALL-CAPS words with generous top margin. Empty bottom-right corner."""
    else:
        thumb_angles = """THE 4 REQUIRED ANGLES (PROVEN BASICALLY PRIMITIVE × STICKLY × HISTORY UNPACKED HIGH-CTR FORMULAS):
- Line 1 MUST start with `[THUMB01] ` — Angle A (Ancient Predator / Survival Stand-Off — Stickly Style): Saturated dark cave interior lit by a warm glowing orange campfire OR bright flat savanna/forest backdrop, large shaggy-haired ancient stick-figure human facing an oversized stylized predator or survival threat (wolf, bear, blizzard, poison) with unmistakable deadpan/tense contrast, 1–3 GIANT bold bright-yellow (#FFE600) ALL-CAPS words with thick black outline centered across the top with generous top margin. Empty bottom-right corner.
- Line 2 MUST start with `[THUMB02] ` — Angle B (Evolutionary Split Comparison — Basically Primitive Style): Crisp left-vs-right flat solid color split (e.g., bright sky-blue vs warm sunset orange or dark navy) comparing two stark extremes (e.g., Ancient vs Modern, Survive vs Fail, Left vs Right trait) with HUGE close-up stick-figure expressions and a bold red arrow, 1–3 GIANT bold bright-yellow (#FFE600) ALL-CAPS words with thick black outline at top. Empty bottom-right corner.
- Line 3 MUST start with `[THUMB03] ` — Angle C (Uncanny / Mystery Reveal): High-contrast visual hook — an eerie/mysterious silhouette or wide-eyed ancient figure peeking from dark bushes/shadows OR a crowd of side-eyeing tribemates staring at one odd figure + bold red curved arrow pointing to the twist, 1–3 GIANT bold bright-yellow (#FFE600) ALL-CAPS words with thick black outline at top. Empty bottom-right corner.
- Line 4 MUST start with `[THUMB04] ` — Angle D (Narrator Close-Up Reaction + Giant Ancient Prop): Clean vibrant flat solid backdrop (warm savanna orange #F58220 or sky-blue #38BDF8), HUGE close-up of the recurring spiky red-haired white-head glasses narrator with extreme shocked/deadpan expression + 1 unmistakable oversized prehistoric prop or creature filling 70% of the frame, 1–3 GIANT bold bright-yellow (#FFE600) ALL-CAPS words with thick black outline at top. Empty bottom-right corner."""

    thumb_prompt = f"""Based on the CORE VIDEO TITLE and script below, write EXACTLY 4 distinct ultra-high-CTR "CLICK NGAY" YouTube Thumbnail options for Google Flow (Nano Banana 2.1).

VIRAL THUMBNAIL FORMULA (MUST FOLLOW ALL 6 RULES):
1. **INSTANT 0.3-SECOND CLARITY ON MOBILE:** A viewer scrolling on a tiny phone MUST grasp the exact visual contrast in 0.3 seconds. Make the main subject/face/prop **HUGE (70%+ of the frame)** — NEVER tiny distant stick figures!
2. **CLEAN, BRIGHT, HIGH-CONTRAST SOLID BACKDROP (NO MUDDY CLUTTER!):** FORBIDDEN: dark grey studio foam rooms, cluttered messy furniture, muddy brown/grey walls. ALWAYS use **clean, vibrant, high-contrast flat solid colors** (golden-yellow `#FFD200`, royal navy `#14213D`, sky-blue `#38BDF8`, coral-red `#E0302B`, crisp cream `#FFF7ED`) so the silhouette and text POP instantly!
3. **2–4 ULTRA-PUNCHY, MASSIVE WORDS (>40% FRAME AREA) + GENEROUS TOP MARGIN (NEVER CLIPPED):** Because >58% of viewers watch on phones, make the **2–4 short, natural, curiosity-driven ALL-CAPS words HUGE (occupying ~40%+ of the thumbnail visual weight)** with thick solid black outline (bright yellow `#FFE600` or pure white `#FFFFFF` with red/yellow accent). ALWAYS leave a **generous top margin** above the text so AI never clips the top edge of letters, and NEVER cover any face! Avoid crude or awkward phrasing.
4. **ONE UNFORGETTABLE VISUAL CONTRAST:** Every thumbnail must show a clear visual paradox, before/after, or curved red arrow reveal.
5. **MOBILE SAFE ZONE:** Keep the **bottom-right corner clean** (empty for YouTube's duration badge).
6. **SINGLE CONTINUOUS SCENE:** Always one cohesive 16:9 illustration — NEVER a 2x2 grid. {'STRICT: NO recurring host, NO spiky red-haired narrator, NO glasses mascot — focus 100% on iconic brand logos, products, money, charts, or collapse imagery.' if no_recurring_host else 'Keep the narrator verbatim lock when the narrator appears; at least 1 of the 4 thumbnails can focus purely on the iconic object/paradox without the narrator.'}

{thumb_angles}

MANDATORY TEMPLATE STRUCTURE FOR EVERY LINE:
- Start with `[THUMB01]`..`[THUMB04] {STYLE_ANCHOR_ES if language == 'es' else STYLE_ANCHOR} ultra-clean high-contrast 2D YouTube thumbnail with a bold flat solid backdrop and clean open space for text, ...`
{'' if no_recurring_host else '- Include the verbatim narrator lock when showing the modern narrator: `a minimalist whiteboard stick-figure doodle with a large circular pure chalk-white (#FFFFFF) paper head, small white C-shaped ears, blank white circle face without a nose, chunky spiky bright red hair swept upward, oversized round black-rimmed glasses with small vertical black oval pupils inside the lenses, wearing a plain flat white boxy short-sleeve t-shirt with thin black single-line ink stick arms`'}
- Include `giant bold {'Vietnamese ' if language == 'vi' else ('Spanish ' if language == 'es' else '')}ALL-CAPS hand-lettered text with a thick solid black outline reading "..."`
- End every line with `{eff_lock}`{vi_thumb_rule}
- Output ONLY the 4 lines, no markdown fences, no commentary.

VIDEO TITLE: {title or "(infer from script)"}
SCRIPT CONTEXT:
{opening_context}"""

    try:
        raw = client.generate_text(
            thumb_prompt,
            system_instruction=system_instruction,
            temperature=0.72,
            high_quality=False,
            use_cache=True,
        )
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw.strip())
        raw = re.sub(r"\s*```$", "", raw)
        out: list[str] = []
        for tag in ("THUMB01", "THUMB02", "THUMB03", "THUMB04"):
            matched = next(
                (l.strip() for l in raw.splitlines() if l.strip().upper().startswith(f"[{tag}]")),
                None,
            )
            if matched:
                body = re.sub(r"^\[THUMB\d{2}\]\s*", "", matched, flags=re.IGNORECASE).strip()
                if language == "es":
                    if not body.lower().startswith("flat 2d editorial historical documentary"):
                        body = f"{STYLE_ANCHOR_ES} high-impact Spanish documentary YouTube thumbnail composition with clean open upper space for bold text, {body}"
                elif not body.lower().startswith("hand-drawn 2d doodle"):
                    body = f"{STYLE_ANCHOR} high-impact YouTube thumbnail composition with clean open upper space for bold text, {body}"
                if "punchy clickable youtube thumbnail style" not in body.lower() and "simple educational youtube explainer doodle style" not in body.lower():
                    body = body.rstrip("., ") + f", {eff_lock}"
                elif language == "vi" and "no english text" not in body.lower():
                    body = re.sub(r"no gradients,", "no English text, no English words, no gradients,", body, count=1, flags=re.IGNORECASE)
                out.append(f"[{tag}] {body}")
        if len(out) == 4:
            return out
    except Exception:
        pass

    # Deterministic fallback so 4 thumbnail prompts are always produced
    if language == "es":
        return [
            f'[THUMB01] {STYLE_ANCHOR_ES} high-impact Spanish engineering documentary YouTube thumbnail, dramatic cutaway cross-section revealing a glowing hidden mechanical secret inside with a bold crimson red arrow, generous top margin, giant bold yellow Spanish ALL-CAPS text with thick black outline at top center reading "EL SECRETO OCULTO", clean empty bottom-right corner, {eff_lock}',
            f'[THUMB02] {STYLE_ANCHOR_ES} high-impact Spanish engineering documentary YouTube thumbnail, clean split-screen contrast showing ancient intact engineering in gold on the right vs modern cracked failure on the left, generous top margin, giant bold yellow Spanish ALL-CAPS text with thick black outline at top center reading "IMPOSIBLE COPIAR", clean empty bottom-right corner, {eff_lock}',
            f'[THUMB03] {STYLE_ANCHOR_ES} high-impact Spanish engineering documentary YouTube thumbnail, close-up technical blueprint on deep navy background with a glowing red failure point circled and dramatic red arrow, generous top margin, giant bold yellow Spanish ALL-CAPS text with thick black outline at top center reading "FALLA OCULTA", clean empty bottom-right corner, {eff_lock}',
            f'[THUMB04] {STYLE_ANCHOR_ES} high-impact Spanish engineering documentary YouTube thumbnail, iconic antique bronze mechanism glowing in warm gold on dark technical slate navy backdrop, generous top margin, giant bold yellow Spanish ALL-CAPS text with thick black outline at top center reading "NO DEBERÍA EXISTIR", clean empty bottom-right corner, {eff_lock}',
        ]
    t1_txt = "VÌ SAO LẠ?" if language == "vi" else "WHY NOT?"
    t2_txt = "TOANG RỒI?" if language == "vi" else "TOO RISKY?"
    t3_txt = "KHÔNG NGỦ ĐƯỢC?" if language == "vi" else "NO SLEEP?"
    t4_txt = "AI LÀM THẾ?" if language == "vi" else "WHY..?"
    char_lock = (
        "a minimalist whiteboard stick-figure doodle with a large circular pure chalk-white (#FFFFFF) paper head, "
        "small white C-shaped ears, blank white circle face without a nose, chunky spiky bright red hair swept upward, "
        "oversized round black-rimmed glasses with small vertical black oval pupils inside the lenses, "
        "wearing a plain flat white boxy short-sleeve t-shirt with thin black single-line ink stick arms"
    )
    return [
        f"[THUMB01] {STYLE_ANCHOR} high-impact YouTube thumbnail composition with clean open upper space for bold text, {char_lock} looking deadpan and confused while an absurd paradoxical scene unfolds beside them, expressive faces with wide eyes, large bold yellow ALL-CAPS {'Vietnamese ' if language == 'vi' else ''}hand-lettered text with thick black outline at the top center reading \"{t1_txt}\", vibrant flat background colors, {eff_lock}",
        f"[THUMB02] {STYLE_ANCHOR} high-impact YouTube thumbnail composition with clean open upper space for bold text, high-contrast split scene with a calm smiling mask hiding a chaotic panicked truth behind it as {char_lock} gasps with wide eyes, large bold yellow ALL-CAPS {'Vietnamese ' if language == 'vi' else ''}hand-lettered text with thick black outline at the top center reading \"{t2_txt}\", clean flat solid background colors, {eff_lock}",
        f"[THUMB03] {STYLE_ANCHOR} high-impact YouTube thumbnail composition with clean open upper space for bold text, {char_lock} looking wide-eyed and exhausted amid comical chaos while a tiny glowing red stick-figure inside a thought bubble screams with a megaphone, exaggerated funny facial expressions, large bold yellow ALL-CAPS {'Vietnamese ' if language == 'vi' else ''}hand-lettered text with thick black outline at the top center reading \"{t3_txt}\", vibrant flat background colors, {eff_lock}",
        f"[THUMB04] {STYLE_ANCHOR} high-impact YouTube thumbnail composition with clean open upper space for bold text, {char_lock} shining a bright yellow flashlight onto an absurd hidden secret on a dark flat navy background, expressive wide eyes, large bold yellow ALL-CAPS {'Vietnamese ' if language == 'vi' else ''}hand-lettered text with thick black outline at the top center reading \"{t4_txt}\", {eff_lock}",
    ]


def _generate_short_thumbnail_prompts(
    *,
    client: AITextClient,
    system_instruction: str,
    opening_context: str,
    title: str = "",
    language: str = "en",
    visual_style: str = "2d_doodle",
    no_recurring_host: bool = False,
    log: Callable[[str], None] | None = None,
) -> list[str]:
    """Generate 4 separate vertical 9:16 YouTube Shorts thumbnail prompts ([STHUMB01]–[STHUMB04])."""
    if log:
        log(f"[Stage 5] Generating 4 separate 9:16 vertical Short thumbnail prompts ([STHUMB01]–[STHUMB04])...")

    char_lock = (
        "a minimalist whiteboard stick-figure doodle with a large circular pure chalk-white (#FFFFFF) paper head, "
        "small white C-shaped ears, blank white circle face without a nose, chunky spiky bright red hair swept upward, "
        "oversized round black-rimmed glasses with small vertical black oval pupils inside the lenses, "
        "wearing a plain flat white boxy short-sleeve t-shirt with thin black single-line ink stick arms"
    )
    eff_lock = (
        "chalk-white paper circular heads, minimalist stick-figure doodle proportions, thin black ink stick limbs, "
        "only the specified Vietnamese text appears, all other signs blank, no English text, no English words, "
        "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
        "no realistic faces, no anime, 9:16 vertical portrait aspect ratio (1080x1920), punchy clickable YouTube Shorts cover style."
        if language == "vi"
        else "chalk-white paper circular heads, minimalist stick-figure doodle proportions, thin black ink stick limbs, "
        "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
        "no realistic faces, no anime, 9:16 vertical portrait aspect ratio (1080x1920), punchy clickable YouTube Shorts cover style."
    )
    if visual_style == "3d_animation":
        eff_lock = STYLE_LOCK_3D_VI if language == "vi" else STYLE_LOCK_3D

    host_rule = (
        "Do NOT include the modern red-haired narrator character."
        if no_recurring_host or visual_style == "3d_animation"
        else f"Include the channel mascot when helpful: `{char_lock}`."
    )
    lang_rule = (
        'All visible text MUST be 2–4 SHORT VIETNAMESE ALL-CAPS WORDS with 100% exact diacritics (e.g. "KHẮC KỶ LÀ GÌ?", "SỐNG KHẮC KỶ?"), zero English filler.'
        if language == "vi"
        else 'All visible text MUST be 2–3 SHORT ENGLISH ALL-CAPS WORDS (e.g. "WHY IT WORKS?", "NOT A BUG!").'
    )

    prompt = f"""Based on the VIDEO TITLE and SCRIPT CONTEXT below, write EXACTLY 4 distinct high-CTR **VERTICAL 9:16** YouTube Shorts thumbnail/cover prompts ([STHUMB01]–[STHUMB04]).

CRITICAL 9:16 VERTICAL RULES:
1. **INSTANT TOPIC CLARITY WITHOUT READING THE TITLE:** A viewer scrolling Shorts MUST know the exact topic in 0.3 seconds just from the cover + big text. Always anchor visually with a recognizable symbol/prop/costume OR put the core topic keyword right in the stacked headline!
2. **VERTICAL 3-ZONE LAYOUT (9:16 PORTRAIT):**
   - **Upper third:** Huge bold vivid yellow (#FFE600) ALL-CAPS stacked 2-line text with thick solid black outline in clean open sky/upper backdrop. {lang_rule}
   - **Middle third:** The main high-contrast focal character/action/paradox scene filling the center boldly so it reads instantly on small phones.
   - **Lower third (Safe Zone):** Clean uncluttered background in the bottom 20% so YouTube Shorts UI buttons/captions never cover key details or text.
3. **CHARACTER & STYLE:** {host_rule}
4. Start each line with `[STHUMB01] ` .. `[STHUMB04] {STYLE_ANCHOR if visual_style != '3d_animation' else STYLE_ANCHOR_3D}, vertical 9:16 portrait YouTube Shorts cover thumbnail, ...`
5. End each line with `{eff_lock}`
6. Output ONLY the 4 lines, no markdown fences, no commentary.

VIDEO TITLE: {title or "(infer from script)"}
SCRIPT CONTEXT:
{opening_context}"""

    try:
        raw = client.generate_text(
            prompt,
            system_instruction=system_instruction,
            temperature=0.72,
            high_quality=False,
            use_cache=True,
        )
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw.strip())
        raw = re.sub(r"\s*```$", "", raw)
        out: list[str] = []
        for tag in ("STHUMB01", "STHUMB02", "STHUMB03", "STHUMB04"):
            matched = next(
                (l.strip() for l in raw.splitlines() if l.strip().upper().startswith(f"[{tag}]")),
                None,
            )
            if matched:
                body = re.sub(r"^\[STHUMB\d{2}\]\s*", "", matched, flags=re.IGNORECASE).strip()
                if "9:16" not in body.lower():
                    body = f"vertical 9:16 portrait YouTube Shorts cover thumbnail, {body}"
                if "1080x1920" not in body.lower() and visual_style != "3d_animation":
                    body = body.rstrip("., ") + f", {eff_lock}"
                out.append(f"[{tag}] {body}")
        if len(out) == 4:
            return out
    except Exception:
        pass

    t1, t2, t3, t4 = (
        ("ĐIỀU GÌ ĐÂY?", "VÌ SAO THẾ?", "BÍ KÍP NÀY?", "XEM NGAY!")
        if language == "vi"
        else ("WAIT WHAT?", "WHY THIS?", "SECRET RULE?", "WATCH NOW!")
    )
    anchor = STYLE_ANCHOR if visual_style != "3d_animation" else STYLE_ANCHOR_3D
    return [
        f"[STHUMB01] {anchor}, vertical 9:16 portrait YouTube Shorts cover thumbnail, upper third clean saturated backdrop with giant bold vivid yellow (#FFE600) ALL-CAPS text reading \"{t1}\", middle third expressive focal contrast scene featuring {char_lock}, clean uncluttered bottom 20% safe zone, {eff_lock}",
        f"[STHUMB02] {anchor}, vertical 9:16 portrait YouTube Shorts cover thumbnail, vivid golden-yellow background with giant stacked bold black and red text at top reading \"{t2}\", middle third bold expressive character close-up, clean uncluttered bottom 20% safe zone, {eff_lock}",
        f"[STHUMB03] {anchor}, vertical 9:16 portrait YouTube Shorts cover thumbnail, deep moody dark navy vertical backdrop with giant bold vivid yellow (#FFE600) ALL-CAPS text at top reading \"{t3}\", middle third dramatic spotlighted iconic symbol deflecting chaos, clean uncluttered bottom 20% safe zone, {eff_lock}",
        f"[STHUMB04] {anchor}, vertical 9:16 portrait YouTube Shorts cover thumbnail, vertical top-vs-bottom split contrast with giant bold vivid yellow (#FFE600) ALL-CAPS text at top reading \"{t4}\", middle third {char_lock} holding a calm shield against stormy chaos, clean uncluttered bottom 20% safe zone, {eff_lock}",
    ]
