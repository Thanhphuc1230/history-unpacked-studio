"""Persistent Channel Memory ('không bị quên') — global bible + per-profile competitor research & self-learning rules."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.config import BUNDLE_ROOT, DATA_DIR, load_completed_topics

MEMORY_PATH = DATA_DIR / "channel_memory.json"
CHANNEL_MEMORY_DIR = DATA_DIR / "channel_memory"
SEED_CHANNEL_MEMORY_DIR = BUNDLE_ROOT / "data" / "channel_memory"

DEFAULT_MEMORY: dict[str, Any] = {
    "character_bible": (
        "Main character ('you'): round white-headed stick figure, spiky bright RED hair, "
        "round black-rimmed glasses, expressive oval eyes, plain white t-shirt. "
        "Ancient human: messy brown hair. Modern everyman: bald white round head. "
        "Elder: gray bun + colored dress."
    ),
    "style_lock": "Flat 2D hand-drawn doodle, bold black marker outlines, zero gradients, zero shadows, 16:9.",
    "winning_hooks": [],
    "qa_lessons": [
        "Open with a vivid 2nd-person sensory moment in the first 4 lines, then contrast with a modern stat.",
        "Plant a curiosity open-loop or contrast twist every 45-60 seconds to prevent viewer drop-off.",
        "Always weave at least 3-4 real verifiable named researchers, studies, or archaeological sites.",
    ],
    "updated_at": "",
}

DEFAULT_PROFILE_MEMORIES: dict[str, dict[str, Any]] = {
    "vi_short_edutainment": {
        "profile_id": "vi_short_edutainment",
        "niche_keywords": [
            "giải mã hiện tượng đời thường",
            "tâm lý học hành vi",
            "so sánh kiến thức khoa học",
            "sự thật về não bộ",
            "tư duy chiến thuật & xác suất",
        ],
        "competitor_channels": [
            {
                "name": "Vẽ Khoa Học (@VeKhoaHoc — 171K view/video)",
                "url": "https://www.youtube.com/@VeKhoaHoc",
                "notes": "Video dài 9–13 phút (VS so sánh, khó đến mức nào?, làm gì bộ não?, lịch sử trong 11 phút, vậy VN có gì?); Shorts 1p30s–2p53s kể trọn 1 ý/nghịch lý với tên khái niệm kêu.",
            },
            {
                "name": "Vui Vẻ / Explainer VN",
                "url": "https://www.youtube.com/",
                "notes": "Hook lạnh 5 giây đầu bằng tình huống đời thường, bẻ lái hài hước, văn nói gần gũi",
            },
        ],
        "breakout_examples": [
            "Cờ Tướng vs Cờ Vua: Môn nào khó hơn? (887K views · 10m29s)",
            "Trở thành đại kiện tướng cờ vua khó đến mức nào? (526K views · 11m45s)",
            "Tại sao cờ vây nhìn đơn giản nhưng phức tạp gấp hàng tỷ lần? (392K views · 10m43s)",
            "Giải Rubik nhiều sẽ làm gì bộ não của bạn? (299K views · 8m56s)",
            "Trung Quốc có Cờ Tướng, Nhật Bản có Shogi. Vậy Việt Nam có gì? (153K views · 9m25s)",
            "\"Thuật toán của quỷ\" trong Rubik 3x3! (792K views · Short 2m15s)",
        ],
        "learned_rules": [
            "Không mở đầu bằng lời chào hoặc định nghĩa từ điển dài quá 15 từ.",
            "Mỗi 45-60 giây phải có một câu hỏi chuyển nhịp hoặc cú twist nhỏ.",
        ],
        "updated_at": "",
    },
    "en_history_survival": {
        "profile_id": "en_history_survival",
        "niche_keywords": [
            "ancient human survival",
            "ice age daily life",
            "prehistory weird facts",
        ],
        "competitor_channels": [
            {
                "name": "History / Survival Doodle Explainers",
                "url": "https://www.youtube.com/",
                "notes": "2nd-person POV immersion in the first 5 seconds, stark survival contrast, dry humor",
            }
        ],
        "breakout_examples": [
            "Why You Wouldn't Last 24 HOURS in the Ice Age",
            "The CRAZIEST Survival Methods Used by Ancient Humans",
            "How Ancient Humans Survived WITHOUT Medicine",
        ],
        "learned_rules": [
            "Drop straight into a vivid 2nd-person survival dilemma in the first 4 lines.",
            "Plant a counterintuitive twist or real archaeological detail every 45-60 seconds.",
        ],
        "updated_at": "",
    },
    "capital_chronicles": {
        "profile_id": "capital_chronicles",
        "niche_keywords": [
            "business history",
            "corporate collapse",
            "billion dollar mistakes",
            "us finance documentary",
        ],
        "competitor_channels": [
            {
                "name": "Capital Chronicles (US Finance Explainers)",
                "url": "https://www.youtube.com/",
                "notes": "High-stakes dollar contrast in first 5 seconds, 3 open loops, boardroom twists, clean doodle visuals",
            }
        ],
        "breakout_examples": [
            "How One Single Mistake Cost Blockbuster A Billion-Dollar Empire",
            "How Kodak Invented the Digital Camera—and Killed Itself",
            "Why Toys R Us Actually Went Bankrupt",
        ],
        "learned_rules": [
            "Open with a shocking real dollar-amount contrast inside the first 30 seconds.",
            "Use crisp 8-16 word spoken beats with verified facts, years, and financial figures.",
        ],
        "updated_at": "",
    },
    "cronicas_ocultas": {
        "profile_id": "cronicas_ocultas",
        "niche_keywords": [
            "historia oculta",
            "geografia misteriosa",
            "lugares prohibidos",
            "archivos secretos",
            "fronteras inexplicables",
            "civilizaciones perdidas",
        ],
        "competitor_channels": [
            {
                "name": "Un Mundo Inmenso (718K–2.9M views/video)",
                "url": "https://www.youtube.com/@UnMundoInmenso",
                "notes": "Geografía insólita, fronteras imposibles, islas aisladas, ritmo ágil 8–11 min con mapas limpios.",
            },
            {
                "name": "Historia Incomprendida / Academia Play",
                "url": "https://www.youtube.com/",
                "notes": "Archivos secretos del Vaticano, misterios antiguos, narrativa documental con giros verificables.",
            },
        ],
        "breakout_examples": [
            "Lo que ESCONDE la ANTÁRTIDA (4.86M views)",
            "Gibraltar, el lugar más extraño de Europa (2.90M views)",
            "Los Secretos Más Oscuros del Vaticano (2.11M views)",
            "Fronteras más extrañas del mundo (1.77M views)",
            "Por qué está prohibido visitar la Antártida (1.61M views)",
        ],
        "learned_rules": [
            "Nunca empezar con saludos ('Hola amigos', 'Bienvenidos'); abrir en 0:00 con un dato prohibido o paradoja geográfica real.",
            "Estructurar los primeros 2:30–2:50 minutos como un arco completo viral para el Short de 3 minutos.",
            "Mantener las exclamaciones <= 25% y usar preguntas retóricas y pausas '...' para voz documental natural.",
        ],
        "updated_at": "",
    },
}


def _safe_profile_id(profile_id: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (profile_id or "").strip()).strip("_")
    return cleaned or "en_history_survival"


def _norm_rule_key(text: str) -> str:
    s = re.sub(r"^\[Auto\]\s*", "", (text or "").strip(), flags=re.IGNORECASE)
    s = re.sub(r"[^\w\s]", "", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def load_profile_memory(profile_id: str) -> dict[str, Any]:
    """Load per-profile competitor research & learned_rules, seeding defaults if missing."""
    pid = _safe_profile_id(profile_id)
    CHANNEL_MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    target = CHANNEL_MEMORY_DIR / f"{pid}.json"

    base: dict[str, Any] = dict(
        DEFAULT_PROFILE_MEMORIES.get(
            pid,
            {
                "profile_id": pid,
                "niche_keywords": [],
                "competitor_channels": [],
                "breakout_examples": [],
                "learned_rules": [],
                "updated_at": "",
            },
        )
    )

    if not target.exists():
        seed = SEED_CHANNEL_MEMORY_DIR / f"{pid}.json"
        if seed.exists():
            try:
                seed_data = json.loads(seed.read_text(encoding="utf-8"))
                if isinstance(seed_data, dict):
                    base.update(seed_data)
            except Exception:
                pass
        base["profile_id"] = pid
        target.write_text(json.dumps(base, indent=2, ensure_ascii=False), encoding="utf-8")
        return base

    try:
        saved = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            base.update(saved)
    except Exception:
        pass
    base["profile_id"] = pid
    return base


def save_profile_memory(profile_id: str, payload: dict[str, Any], *, max_rules: int = 20) -> dict[str, Any]:
    """Persist normalized per-profile channel memory atomically."""
    pid = _safe_profile_id(profile_id)
    CHANNEL_MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    cur = load_profile_memory(pid)

    if "niche_keywords" in payload and isinstance(payload["niche_keywords"], list):
        cur["niche_keywords"] = [str(x).strip() for x in payload["niche_keywords"] if str(x).strip()][:20]
    if "breakout_examples" in payload and isinstance(payload["breakout_examples"], list):
        cur["breakout_examples"] = [str(x).strip() for x in payload["breakout_examples"] if str(x).strip()][:20]
    if "competitor_channels" in payload and isinstance(payload["competitor_channels"], list):
        chans = []
        for item in payload["competitor_channels"]:
            if isinstance(item, dict) and str(item.get("name") or "").strip():
                chans.append(
                    {
                        "name": str(item.get("name") or "").strip(),
                        "url": str(item.get("url") or "").strip(),
                        "notes": str(item.get("notes") or "").strip(),
                    }
                )
        cur["competitor_channels"] = chans[:15]
    if "learned_rules" in payload and isinstance(payload["learned_rules"], list):
        seen: set[str] = set()
        deduped: list[str] = []
        for r in payload["learned_rules"]:
            rs = str(r).strip()
            nk = _norm_rule_key(rs)
            if nk and nk not in seen:
                seen.add(nk)
                deduped.append(rs)
        cur["learned_rules"] = deduped[-max_rules:]

    cur["profile_id"] = pid
    cur["updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    target = CHANNEL_MEMORY_DIR / f"{pid}.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)
    return cur


def add_learned_rule(
    profile_id: str,
    rule: str,
    *,
    auto: bool = False,
    max_rules: int = 20,
) -> tuple[dict[str, Any], str | None]:
    """Add a deduplicated learned rule to profile memory (capped at max_rules). Returns (memory, added_rule)."""
    raw = (rule or "").strip()
    if not raw:
        return load_profile_memory(profile_id), None
    if auto and not raw.lower().startswith("[auto]"):
        formatted = f"[Auto] {raw}"
    else:
        formatted = raw

    mem = load_profile_memory(profile_id)
    rules = list(mem.get("learned_rules") or [])
    new_key = _norm_rule_key(formatted)
    if not new_key:
        return mem, None
    for existing in rules:
        ek = _norm_rule_key(existing)
        if ek == new_key or (len(new_key) > 18 and (new_key in ek or ek in new_key)):
            return mem, None

    rules.append(formatted)
    updated = save_profile_memory(profile_id, {"learned_rules": rules}, max_rules=max_rules)
    return updated, formatted


def remove_learned_rule(profile_id: str, rule: str) -> dict[str, Any]:
    """Remove a rule from profile memory by exact match or normalized key."""
    mem = load_profile_memory(profile_id)
    target_key = _norm_rule_key(rule)
    remaining = [
        r for r in (mem.get("learned_rules") or [])
        if r != rule and _norm_rule_key(r) != target_key
    ]
    return save_profile_memory(profile_id, {"learned_rules": remaining})


def build_profile_rules_block(profile_id: str) -> str:
    """Return compact [CHANNEL SELF-LEARNING RULES] block for Stage 2 script prompts."""
    mem = load_profile_memory(profile_id)
    rules = [str(r).strip() for r in (mem.get("learned_rules") or []) if str(r).strip()]
    if not rules:
        return ""
    lines = "\n".join(f"- {r}" for r in rules[-15:])
    return f"[CHANNEL SELF-LEARNING RULES - BẮT BUỘC TUÂN THỦ]\n{lines}"


def load_channel_memory() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    mem = dict(DEFAULT_MEMORY)
    if MEMORY_PATH.exists():
        try:
            saved = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                mem.update(saved)
        except Exception:
            pass
    return mem


def record_video_memory(
    *,
    title: str,
    hook_opening: str = "",
    audit_score: int | None = None,
    lessons: list[str] | None = None,
) -> dict[str, Any]:
    """Save high-performing hook & QA takeaways into persistent channel memory."""
    mem = load_channel_memory()
    if hook_opening.strip() and (audit_score is None or audit_score >= 80):
        hooks = list(mem.get("winning_hooks") or [])
        entry = f"{title}: {hook_opening.strip()[:160]}"
        if entry not in hooks:
            hooks.append(entry)
        mem["winning_hooks"] = hooks[-8:]

    if lessons:
        cur = list(mem.get("qa_lessons") or [])
        for l in lessons:
            clean = l.strip()
            if clean and clean not in cur:
                cur.append(clean)
        mem["qa_lessons"] = cur[-10:]

    mem["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    MEMORY_PATH.write_text(json.dumps(mem, indent=2, ensure_ascii=False), encoding="utf-8")
    return mem


def build_compact_memory_context(stage: str) -> str:
    """Return an ultra-compact (<150 token) memory block so AI stays consistent without wasting tokens."""
    mem = load_channel_memory()
    if stage == "prompts":
        return f"CHANNEL MEMORY (Character Consistency): {mem.get('character_bible', '')}"
    if stage == "script":
        lessons = "; ".join((mem.get("qa_lessons") or [])[:4])
        return f"CHANNEL MEMORY (Proven Retention Rules): {lessons}"
    if stage == "topics":
        done = [c["title"] for c in load_completed_topics()]
        return f"ALREADY PRODUCED ({len(done)}): " + " | ".join(done[-15:])
    return ""
