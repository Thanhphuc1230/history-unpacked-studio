"""Unified 3D Chinese Drama Series Studio (Series Bible, Character Locks, Multi-Voice Auto-Casting & Episode 1..30 Generator)."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.config import CHINESE_DRAMA_3D_PROMPT_PATH, get_user_data_dir, load_settings
from backend.models import StepStatus
from backend.pipeline.orchestrator import orchestrator
from backend.services.character_voices import (
    DEFAULT_SERIES_CHARACTER_VOICES,
    load_all_series_voices,
    save_all_series_voices,
)
from backend.services.llm_router import LLMRouter
from backend.services.series_importer import _FIXED_3D_LOCKS

AVAILABLE_CHARACTER_VOICES: list[dict[str, str]] = [
    {"id": "vi-VN-HoaiMyNeural", "label": "Hoài My (Nữ chính · Tự nhiên)"},
    {"id": "vi-VN-HoaiMyNeural@bright", "label": "Hoài My · Sắc sảo (Phản diện nữ)"},
    {"id": "vi-VN-HoaiMyNeural@fast", "label": "Hoài My · Nhanh nhẹn (Bạn thân / Trợ lý)"},
    {"id": "vi-VN-HoaiMyNeural@calm", "label": "Hoài My · Trầm tĩnh (Trưởng bối / Phu nhân)"},
    {"id": "vi-VN-HoaiMyNeural@warm", "label": "Hoài My · Ấm áp"},
    {"id": "vi-VN-NamMinhNeural@deep", "label": "Nam Minh · Trầm quyền lực (Tổng tài / Nam chính)"},
    {"id": "vi-VN-NamMinhNeural", "label": "Nam Minh (Nam · Chuẩn)"},
    {"id": "vi-VN-NamMinhNeural@bright", "label": "Nam Minh · Sắc (Phản diện nam)"},
    {"id": "vi-VN-NamMinhNeural@brisk", "label": "Nam Minh · Nhanh"},
]


def _bibles_dir() -> Path:
    d = get_user_data_dir() / "series_bibles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _slugify(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    ascii_s = "".join(c for c in nfkd if not unicodedata.combining(c)).replace("đ", "d").replace("Đ", "D")
    s = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_s.lower()).strip("-")
    return s[:48] or "series-3d"


def auto_cast_character_voice(role: str, gender: str = "female", age_group: str = "young") -> str:
    """Pick a distinct, role-matched Edge-TTS voice for a 3D Chinese drama character."""
    r = (role or "").lower()
    g = (gender or "").lower()
    a = (age_group or "").lower()

    if g.startswith("m") or any(k in r for k in ("nam", "tổng tài", "trợ lý nam", "thiếu gia", "bố", "chú")):
        if any(k in r for k in ("tổng tài", "nam chính", "ceo", "chủ tịch")):
            return "vi-VN-NamMinhNeural@deep"
        if any(k in r for k in ("phản diện", "tiểu nhân", "tình địch", "em trai")):
            return "vi-VN-NamMinhNeural@bright"
        return "vi-VN-NamMinhNeural"

    if a == "elder" or any(k in r for k in ("bà", "phu nhân", "mẹ", "trưởng bối")):
        return "vi-VN-HoaiMyNeural@calm"
    if any(k in r for k in ("phản diện", "tiểu tam", "trà xanh", "tình địch", "đối thủ")):
        return "vi-VN-HoaiMyNeural@bright"
    if any(k in r for k in ("bạn thân", "trợ lý", "đồng nghiệp")):
        return "vi-VN-HoaiMyNeural@fast"
    return "vi-VN-HoaiMyNeural"


def _seed_default_bible_if_empty() -> None:
    bdir = _bibles_dir()
    if any(bdir.glob("*.json")):
        return
    voices = DEFAULT_SERIES_CHARACTER_VOICES.get("Hợp Đồng Bữa Sáng", {})
    roles = {
        "tô niệm": ("Nữ chính · Nhà thiết kế thực tập thông minh", "female", "young"),
        "lục cẩn thần": ("Nam chính · Tổng tài lạnh lùng", "male", "young"),
        "lâm nhược vy": ("Phản diện nữ · Tiểu thư kiêu ngạo", "female", "young"),
        "lục tử hiên": ("Phản diện nam · Em họ mưu mô", "male", "young"),
        "lục lão phu nhân": ("Trưởng bối · Bà nội quyền lực", "female", "elder"),
        "hạ tinh": ("Bạn thân nữ chính · Nhanh nhẹn", "female", "young"),
        "trần mặc": ("Trợ lý tổng tài · Điềm tĩnh", "male", "young"),
    }
    chars = []
    for key, lock in _FIXED_3D_LOCKS.items():
        name = lock.split("(", 1)[0].strip()
        role, gender, age = roles.get(key, ("Nhân vật phụ", "female", "young"))
        chars.append(
            {
                "name": name,
                "role": role,
                "gender": gender,
                "age_group": age,
                "lock_3d": lock,
                "voice": voices.get(name, auto_cast_character_voice(role, gender, age)),
            }
        )
    seed = {
        "id": "01-hop-dong-bua-sang",
        "title": "Hợp Đồng Bữa Sáng",
        "premise": "Cô thực tập sinh thiết kế vô tình ký hợp đồng làm bữa sáng với vị tổng tài lạnh lùng để trả nợ, rồi cùng nhau vạch trần âm mưu trong tập đoàn.",
        "narrator_voice": "vi-VN-HoaiMyNeural",
        "characters": chars,
        "episode_outlines": [],
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    save_series_bible(seed)


def list_series_bibles() -> list[dict[str, Any]]:
    _seed_default_bible_if_empty()
    items: list[dict[str, Any]] = []
    for fp in sorted(_bibles_dir().glob("*.json")):
        try:
            items.append(json.loads(fp.read_text(encoding="utf-8")))
        except Exception:
            continue
    return items


def get_series_bible(series_id: str) -> dict[str, Any]:
    _seed_default_bible_if_empty()
    fp = _bibles_dir() / f"{_slugify(series_id)}.json"
    if not fp.exists():
        raise FileNotFoundError(f"Series Bible '{series_id}' not found.")
    return json.loads(fp.read_text(encoding="utf-8"))


def save_series_bible(bible: dict[str, Any]) -> dict[str, Any]:
    sid = _slugify(bible.get("id") or bible.get("title") or "series-3d")
    bible["id"] = sid
    bible["updated_at"] = datetime.now().isoformat(timespec="seconds")

    # Sync character voices into global persistent series_character_voices.json
    title = str(bible.get("title") or sid).strip()
    all_v = load_all_series_voices()
    vmap = dict(all_v.get(title) or {})
    vmap["__narrator__"] = str(bible.get("narrator_voice") or "vi-VN-HoaiMyNeural")
    for ch in bible.get("characters") or []:
        cname = str(ch.get("name") or "").strip()
        cvoice = str(ch.get("voice") or "").strip()
        if cname and cvoice:
            vmap[cname] = cvoice
    all_v[title] = vmap
    save_all_series_voices(all_v)

    fp = _bibles_dir() / f"{sid}.json"
    fp.write_text(json.dumps(bible, indent=2, ensure_ascii=False), encoding="utf-8")
    return bible


def generate_series_bible_with_ai(
    premise: str,
    *,
    num_episodes: int = 10,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Use AI writer to build a complete 3D Chinese drama Series Bible with locked MetaHuman characters & 1..N outlines."""
    cfg = settings or load_settings()
    ep_count = max(3, min(30, int(num_episodes or 10)))
    router = LLMRouter(cfg)

    prompt = f"""Bạn là Showrunner chuyên sản xuất Series Phim Ngắn 3D Trung Quốc (Unreal Engine 5 MetaHuman, 60–90 giây/tập).
Hãy tạo một **Series Bible** hoàn chỉnh từ ý tưởng sau:
"{premise}"

YÊU CẦU BẮT BUỘC:
1. Tên series & toàn bộ nhân vật PHẢI dùng **tên Hán-Việt chuẩn phim Trung** (4–6 nhân vật: nữ chính, nam chính/tổng tài, phản diện nữ, phản diện nam, trưởng bối hoặc trợ lý).
2. Mỗi nhân vật phải có `lock_3d` bằng **tiếng Anh** cực kỳ chi tiết theo chuẩn Unreal Engine 5 MetaHuman (tuổi, khuôn mặt, skin pores, kiểu tóc cố định, trang phục cố định kèm mã màu `#hex`, phụ kiện nhận diện) để khóa cứng ngoại hình xuyên suốt {ep_count} tập.
3. Tạo đủ **{ep_count} tập** trong `episode_outlines` (`ep` từ 1 đến {ep_count}):
   - Nữ chính/nhân vật chính PHẢI chủ động thu thập bằng chứng, đặt bẫy ngược hoặc phản đòn từ nửa đầu truyện.
   - TUYỆT ĐỐI KHÔNG lặp cùng một chiêu phá hoại giữa các tập (đổi dạng xung đột liên tục: dữ liệu -> truyền thông -> pháp lý -> gia tộc...).
   - Mọi manh mối phải logic, không trùng hợp sắp đặt.

Trả về JSON đúng schema:
{{
  "title": "Tên Series Tiếng Việt Chuẩn Phim Trung",
  "premise": "Tóm tắt tiền đề 2 câu",
  "characters": [
    {{
      "name": "Tên Hán-Việt",
      "role": "Vai trò (VD: Nữ chính / Tổng tài / Phản diện nữ)",
      "gender": "female" | "male",
      "age_group": "young" | "elder",
      "lock_3d": "Name (24yo East Asian ..., photorealistic MetaHuman 3D face with fine skin pores..., wearing #HEX ...)"
    }}
  ],
  "episode_outlines": [
    {{
      "ep": 1,
      "title": "Tên tập ngắn gọn giật tò mò",
      "conflict_motif": "Loại xung đột chính (1 câu)",
      "proactive_move": "Cách nhân vật chính chủ động phản đòn / giữ bằng chứng",
      "twist": "Cú lật cliffhanger cuối tập"
    }}
  ]
}}"""

    data, _ = router.generate_json("writer", prompt, temperature=0.75)
    chars: list[dict[str, Any]] = []
    for ch in data.get("characters") or []:
        name = str(ch.get("name") or "").strip()
        role = str(ch.get("role") or "").strip()
        gender = str(ch.get("gender") or "female").strip()
        age_group = str(ch.get("age_group") or "young").strip()
        if not name:
            continue
        chars.append(
            {
                "name": name,
                "role": role,
                "gender": gender,
                "age_group": age_group,
                "lock_3d": str(ch.get("lock_3d") or "").strip(),
                "voice": auto_cast_character_voice(role, gender, age_group),
            }
        )

    bible = {
        "id": _slugify(str(data.get("title") or premise[:40])),
        "title": str(data.get("title") or premise[:60]).strip(),
        "premise": str(data.get("premise") or premise).strip(),
        "narrator_voice": "vi-VN-HoaiMyNeural",
        "characters": chars,
        "episode_outlines": (data.get("episode_outlines") or [])[:ep_count],
    }
    return save_series_bible(bible)


def generate_and_create_series_episodes(
    series_id: str,
    *,
    start_ep: int = 1,
    end_ep: int = 3,
    settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Generate scripts + verbatim 3D scene cues + multi-character voices for episodes start_ep..end_ep."""
    cfg = settings or load_settings()
    bible = get_series_bible(series_id)
    router = LLMRouter(cfg)
    mp_text = CHINESE_DRAMA_3D_PROMPT_PATH.read_text(encoding="utf-8") if CHINESE_DRAMA_3D_PROMPT_PATH.exists() else ""

    chars = bible.get("characters") or []
    char_names = [str(c["name"]) for c in chars if c.get("name")]
    characters_lock = "\n".join(f"  * {c['name']}: {c['lock_3d']}" for c in chars if c.get("name") and c.get("lock_3d"))
    character_voices = {"__narrator__": str(bible.get("narrator_voice") or "vi-VN-HoaiMyNeural")}
    for c in chars:
        if c.get("name") and c.get("voice"):
            character_voices[str(c["name"])] = str(c["voice"])

    outlines_by_ep = {int(o.get("ep", 0)): o for o in (bible.get("episode_outlines") or []) if o.get("ep")}
    created: list[dict[str, Any]] = []
    prev_summary = ""

    for ep in range(max(1, start_ep), max(start_ep, end_ep) + 1):
        ol = outlines_by_ep.get(ep) or {}
        ep_outline_txt = json.dumps(ol, ensure_ascii=False) if ol else f"Tập {ep} tiếp nối tuyến truyện của {bible['title']}."
        prompt = f"""{mp_text}

=== THÔNG TIN SERIES ĐÃ KHÓA ===
- Tên Series: {bible['title']}
- Tiền đề: {bible.get('premise', '')}
- Danh sách nhân vật BẮT BUỘC dùng đúng tên: {', '.join(char_names)} (cộng thêm 'Người dẫn chuyện' khi cần dẫn ngắn).
- Tóm tắt tập trước: {prev_summary or 'Đây là tập mở đầu.'}
- Dàn ý Tập {ep}: {ep_outline_txt}

Hãy viết hoàn chỉnh **Tập {ep}** (10–15 phân cảnh, tổng lời thoại **180–260 từ tiếng Việt**, đối thoại "tát mặt" trực diện, nhân vật chính chủ động phản đòn, kết bằng cliffhanger).
Trả về JSON:
{{
  "episode_title": "Tập {ep} · <Tên tập>",
  "summary": "Tóm tắt 1-2 câu kết thúc tập để nối tập sau",
  "scenes": [
    {{
      "speaker": "Tên nhân vật đúng danh sách hoặc Người dẫn chuyện",
      "spoken": "Lời thoại tiếng Việt (không chứa tên nhân vật ở đầu câu)",
      "visual": "Detailed English 3D MetaHuman scene description mentioning exact character names, camera angle, lighting, emotion",
      "text": "CHỮ NGẮN TRÊN MÀN HÌNH HOẶC RỖNG"
    }}
  ]
}}"""

        ep_data, _ = router.generate_json("writer", prompt, temperature=0.72)
        scenes = ep_data.get("scenes") or []
        if not scenes:
            continue

        ep_title = str(ep_data.get("episode_title") or ol.get("title") or f"Tập {ep}").strip()
        if not ep_title.lower().startswith("tập"):
            ep_title = f"Tập {ep} · {ep_title}"
        full_title = f"{bible['title']} — {ep_title}"
        slug_hint = f"{bible['id']}-tap-{ep:02d}"

        spoken_lines: list[str] = []
        clean_scenes: list[dict[str, str]] = []
        for sc in scenes:
            spk = str(sc.get("speaker") or "Người dẫn chuyện").strip()
            say = str(sc.get("spoken") or "").strip()
            vis = str(sc.get("visual") or "").strip()
            txt = str(sc.get("text") or "").strip()
            if not say:
                continue
            spoken_lines.append(f"[{spk}]: {say}")
            clean_scenes.append({"speaker": spk, "spoken": say, "visual": vis, "text": txt})

        spoken_script = "\n\n".join(spoken_lines)
        st = orchestrator.create_project(
            title=full_title,
            slug=slug_hint,
            master_prompt_id="chinese_drama_3d_default",
            master_prompt_text=mp_text,
            channel_profile="3d_chinese_drama",
            visual_style="3d_animation",
            category=bible["title"],
            language="vi",
            tts_engine="edge_tts_pro",
            voice_name=character_voices["__narrator__"],
            custom_script=spoken_script,
        )
        pdir = orchestrator.project_dir(st.slug)
        (pdir / "src" / "series_scenes.json").write_text(
            json.dumps(
                {
                    "series_name": bible["title"],
                    "episode_number": ep,
                    "episode_title": ep_title,
                    "summary": str(ep_data.get("summary") or ""),
                    "characters_lock": characters_lock,
                    "character_voices": character_voices,
                    "scenes": clean_scenes,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        # Store multi-character voice casting on Stage 2 metrics for UI visibility
        st.steps["script"].status = StepStatus.PASSED
        st.steps["script"].metrics["voice_casting"] = character_voices
        st.steps["script"].message = f"{len(spoken_script.split())} words · {len(clean_scenes)} cảnh 3D · Đa giọng nhân vật"
        orchestrator.save_state(st)

        prev_summary = str(ep_data.get("summary") or "")
        created.append({"slug": st.slug, "episode": ep, "title": full_title, "scenes": len(clean_scenes)})

    return created
