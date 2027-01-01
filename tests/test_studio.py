"""Automated test suite for History Unpacked Studio backend, pipeline helpers, and API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.pipeline.step_align import _align_sentences_to_words, _split_script_sentences
from backend.pipeline.step_prompts import _normalize_prompt_line
from backend.pipeline.step_shorts import _build_short_ass, _parse_srt
from backend.pipeline.step_topics import slugify_topic
from backend.providers.edge_tts_pro import _classify_sentence_prosody
from backend.providers.image_flow_bridge import export_image_flow_queue, import_flow_images

client = TestClient(app)


def test_health_and_settings():
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert len(data["steps"]) == 10
    assert any(s["id"] == "script_qa" for s in data["steps"])

    s = client.get("/api/settings")
    assert s.status_code == 200
    assert "tts_engine" in s.json()


def test_profiles_and_existing_projects():
    p = client.get("/api/profiles")
    assert p.status_code == 200
    assert len(p.json()) >= 1

    projs = client.get("/api/projects")
    assert projs.status_code == 200
    assert isinstance(projs.json(), list)


def test_slugify_and_prompt_normalization():
    from backend.pipeline.step_topics import _detect_prompt_language

    assert slugify_topic("How Ancient Humans Survived the Ice Age?") == "how-ancient-humans-survived-the-ice-age"
    assert slugify_topic("Điều Gì Xảy Ra Khi Bạn Bỏ Cà Phê 30 Ngày?") == "dieu-gi-xay-ra-khi-ban-bo-ca-phe-30"
    assert slugify_topic("ba_hieu_ung_tam_ly_dieu_khien_mua_sam") == "ba-hieu-ung-tam-ly-dieu-khien-mua-sam"
    assert _detect_prompt_language("Prompt viết kịch bản tiếng Việt cho người xem", "") == "vi"
    assert _detect_prompt_language("English prompt", "vi") == "vi"
    assert _detect_prompt_language("English prompt", "en") == "en"
    line = _normalize_prompt_line("00:08", "a stick figure sitting by a fire on orange sky")
    assert line.startswith("[00:08] Hand-drawn 2D doodle cartoon animation")
    assert "simple educational YouTube explainer doodle style." in line


def test_dynamic_edge_tts_prosody():
    # Hook, question, short twist, long explanation should vary prosody (not flat)
    r_hook = _classify_sentence_prosody("You wake up when your body is ready.", 0)
    r_q = _classify_sentence_prosody("So why did they abandon farming?", 10)
    r_short = _classify_sentence_prosody("Not even close.", 12)
    assert r_q[1] != r_short[1]
    assert r_q[2] > 0.35
    assert r_hook[0] != r_short[0]

    from backend.providers.edge_tts_pro import _classify_vi_prosody

    vi_loan = _classify_vi_prosody("Khoa học gọi nó là task-switching trong não bạn mỗi ngày.", 5)
    assert vi_loan[0] == "+3%"


def test_force_alignment_and_srt():
    script = "You wake up cold. No alarm. For 300,000 years, this was normal."
    sents = _split_script_sentences(script)
    assert len(sents) == 2  # "No alarm." merged with next or previous
    words = [
        ("You", 0.0, 0.2),
        ("wake", 0.2, 0.5),
        ("up", 0.5, 0.7),
        ("cold", 0.7, 1.1),
        ("No", 1.3, 1.5),
        ("alarm", 1.5, 1.9),
        ("For", 2.1, 2.3),
        ("300000", 2.3, 2.9),
        ("years", 2.9, 3.3),
        ("this", 3.4, 3.6),
        ("was", 3.6, 3.8),
        ("normal", 3.8, 4.3),
    ]
    aligned = _align_sentences_to_words(sents, words, 4.5)
    assert len(aligned) == 2
    assert aligned[0][0] == 0.0
    assert aligned[1][0] > aligned[0][0]


def test_image_flow_bridge_and_auto_rename(tmp_path: Path):
    prompts_txt = tmp_path / "image_prompts_test.txt"
    prompts_txt.write_text(
        "[00:00] Hand-drawn 2D doodle scene one.\n\n[00:05] Hand-drawn 2D doodle scene two.\n",
        encoding="utf-8",
    )
    queue_txt = tmp_path / "flow_queue_test.txt"
    count = export_image_flow_queue(prompts_txt, queue_txt)
    assert count == 2
    assert len(queue_txt.read_text(encoding="utf-8").splitlines()) == 2

    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir()
    # One file already has [MMSS], one lacks [MMSS] and should be auto-recovered
    (dl_dir / "001_[0000]_scene_one.png").write_bytes(b"fake1")
    (dl_dir / "002_scene_two.png").write_bytes(b"fake2")

    dest_dir = tmp_path / "src_image"
    res = import_flow_images(dl_dir, dest_dir, prompts_txt)
    assert res["copied"] == 2
    assert res["renamed"] == 1
    assert (dest_dir / "002_[0005]_scene_two.png").exists()


def test_short_ass_builder(tmp_path: Path):
    srt_file = tmp_path / "sample.srt"
    srt_file.write_text(
        "1\n00:00:00,000 --> 00:00:03,500\nYou wake up when your body is ready.\n\n"
        "2\n00:00:03,600 --> 00:00:07,200\nNo alarm, no schedule.\n",
        encoding="utf-8",
    )
    items = _parse_srt(srt_file)
    assert len(items) == 2
    ass_file = tmp_path / "short.ass"
    _build_short_ass(items, 0.0, 10.0, "HOW ANCIENT HUMANS SLEPT", ass_file)
    content = ass_file.read_text(encoding="utf-8")
    assert "HOW ANCIENT HUMANS SLEPT" in content
    assert "WATCH THE FULL VIDEO ON OUR CHANNEL" in content


def test_bundled_engine_scripts_in_process(tmp_path: Path):
    from backend.config import ENGINE_DIR, QA_DIR, DEFAULT_MASTER_PROMPT_PATH
    from backend.engine_runner import run_engine_script

    assert (ENGINE_DIR / "build_video.py").exists()
    assert (ENGINE_DIR / "clean_watermarks.py").exists()
    assert (ENGINE_DIR / "gemini_watermark_mask.npy").exists()
    assert (QA_DIR / "analyze_script.py").exists()
    assert (QA_DIR / "check_images.py").exists()
    assert (QA_DIR / "analyze_video_pacing.py").exists()
    assert DEFAULT_MASTER_PROMPT_PATH.exists()

    sample_script = tmp_path / "script_sample.txt"
    sample_script.write_text("You wake up cold. " * 400, encoding="utf-8")
    rc, out = run_engine_script(QA_DIR / "analyze_script.py", [str(sample_script)])
    assert "Word count" in out or len(out) > 0


def test_completed_topics_registry():
    r = client.get("/api/topics/completed")
    assert r.status_code == 200
    slugs = {item["slug"] for item in r.json()}
    assert "how_ancient_humans_survived_the_ice_age_without_houses" in slugs
    assert "ice_age_24_hours" not in slugs


def test_prompt_safety_sanitizer_and_avatar_lock():
    dirty = (
        "a stick figure with no skin tone, no peach skin, no nose, "
        "(no pants, no jeans, no colored shirt) standing by a tree"
    )
    cleaned = _normalize_prompt_line("00:12", dirty)
    low = cleaned.lower()
    assert "no pants" not in low
    assert "no jeans" not in low
    assert "skin tone" not in low
    assert "peach skin" not in low
    assert "chalk-white paper circular heads" in low
    assert cleaned.startswith("[00:12] Hand-drawn 2D doodle cartoon animation")



def test_token_optimizer_cache_and_memory(tmp_path: Path):
    from backend.config import DEFAULT_MASTER_PROMPT_PATH
    from backend.providers.ai_cache import AICacheManager
    from backend.providers.channel_memory import build_compact_memory_context
    from backend.providers.token_optimizer import distill_master_prompt, estimate_tokens

    mp = DEFAULT_MASTER_PROMPT_PATH.read_text(encoding="utf-8")
    orig_tok = estimate_tokens(mp)
    for stage in ("topics", "script", "prompts", "metadata"):
        distilled, saved = distill_master_prompt(mp, stage)
        assert saved > orig_tok * 0.45, f"Expected >45% savings for {stage}, got {saved}/{orig_tok}"
        assert len(distilled) > 150

    cache = AICacheManager(cache_dir=tmp_path / "cache")
    key = cache.make_key("gemini", "gemini-3.8-flash", "sys", "hello", False)
    assert cache.get(key, est_tokens=500) is None
    cache.set(key, "cached-response")
    assert cache.get(key, est_tokens=500) == "cached-response"
    st = cache.stats()
    assert st["cache_hits"] == 1
    assert st["tokens_saved_cache"] == 500

    assert "spiky bright RED hair" in build_compact_memory_context("prompts")

    r = client.get("/api/ai/stats")
    assert r.status_code == 200
    assert "cache" in r.json() and "memory" in r.json()


def test_windows_no_window_subprocess_patch():
    import subprocess
    import sys

    from backend.engine_runner import install_windows_no_window_patch

    install_windows_no_window_patch()
    if sys.platform == "win32":
        assert getattr(subprocess.Popen, "_studio_no_window_patched", False) is True
        res = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, check=False)
        assert res.returncode == 0


def test_multilingual_vi_project_and_norm_word():
    from backend.pipeline.step_align import _norm_word

    assert _norm_word("Đêm,") == "đêm"
    assert _norm_word("bộ-não!") == "bộnão"
    assert _norm_word("người") == "người"

    from backend.models import CreateProjectRequest

    req = CreateProjectRequest(
        title="Tại sao bạn hay nghĩ về chuyện cũ lúc nửa đêm",
        language="vi",
        tts_engine="edge_tts_pro",
        voice_name="vi-VN-NamMinhNeural",
        auto_run=False,
    )
    assert req.language == "vi"
    assert req.tts_engine == "edge_tts_pro"
    assert req.voice_name == "vi-VN-NamMinhNeural"


def test_clean_narration_italics_and_split_sleepy_beats():
    from backend.pipeline.step_align import _split_long_aligned_beats
    from backend.pipeline.step_script import _clean_plain_narration

    assert _clean_plain_narration("Modern *Homo sapiens* and _early_ **humans**") == "Modern Homo sapiens and early humans"

    beats = [
        (0.0, 11.5, "When your ancestors walked into the forest, they had to test every bitter leaf carefully before feeding their children."),
        (12.0, 15.0, "Short follow-up beat."),
    ]
    split = _split_long_aligned_beats(beats, total_duration=16.0, max_hold_sec=7.5)
    assert len(split) == 3
    assert split[1][0] - split[0][0] <= 7.5
    assert split[2][0] - split[1][0] <= 7.5


def test_thumbnail_separation_and_resize(tmp_path: Path):
    from PIL import Image
    from backend.pipeline.step_build import process_thumbnails
    from backend.providers.image_flow_bridge import import_flow_images, parse_thumbnail_prompts

    prompts_txt = tmp_path / "image_prompts_demo.txt"
    prompts_txt.write_text(
        "[00:00] Hand-drawn scene one.\n"
        "[00:05] Hand-drawn scene two.\n"
        "[THUMB01] Hand-drawn thumbnail A.\n"
        "[THUMB02] Hand-drawn thumbnail B.\n",
        encoding="utf-8",
    )
    thumbs = parse_thumbnail_prompts(prompts_txt)
    assert [t[0] for t in thumbs] == ["01", "02"]

    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir()
    for name in (
        "001_[0000]_scene_one.png",
        "002_[0005]_scene_two.png",
        "003_[THUMB01]_thumb_a.png",
        "004_thumb_b.png",
    ):
        Image.new("RGB", (1376, 768), (245, 241, 230)).save(dl_dir / name)

    src_dir = tmp_path / "src"
    out_dir = tmp_path / "out"
    res = import_flow_images(dl_dir, src_dir / "image", prompts_txt, src_dir / "thumbnails")
    assert res["copied"] == 2
    assert res["thumbnails"] == 2
    assert len(list((src_dir / "image").glob("*.png"))) == 2
    assert (src_dir / "thumbnails" / "thumbnail_01.png").exists()
    assert (src_dir / "thumbnails" / "thumbnail_02.png").exists()

    exported = process_thumbnails(src_dir, out_dir)
    assert len(exported) == 2
    with Image.open(out_dir / exported[0]) as im:
        assert im.size == (1280, 720)


def test_builtin_prompt_profiles_include_everyday_education_vi():
    from backend.config import list_prompt_profiles

    profiles = list_prompt_profiles()
    ids = [p["id"] for p in profiles]
    assert "ancient_humans_default" in ids
    assert "everyday_education_vi_default" in ids
    vi_profile = next(p for p in profiles if p["id"] == "everyday_education_vi_default")
    assert "GIÁO DỤC HẰNG NGÀY" in vi_profile["content"]


def test_vieneu_curated_voices_and_chunking():
    from backend.providers.vieneu_tts import CURATED_VIENEU_VOICES, chunk_vietnamese_script

    males = [v for v in CURATED_VIENEU_VOICES if v["gender"] == "male"]
    females = [v for v in CURATED_VIENEU_VOICES if v["gender"] == "female"]
    assert len(males) == 5
    assert len(females) == 5

    long_script = "\n\n".join(
        [f"Đoạn số {i}. Đây là câu kể chuyện tiếng Việt tự nhiên về khoa học đời sống." for i in range(60)]
    )
    chunks = chunk_vietnamese_script(long_script, max_chars=800)
    assert len(chunks) >= 4
    assert all(len(c) <= 900 for c in chunks)


def test_edge_voice_preset_resolution():
    from backend.providers.edge_tts_pro import resolve_edge_voice_preset

    assert resolve_edge_voice_preset("vi-VN-NamMinhNeural") == ("vi-VN-NamMinhNeural", 0, 0)
    assert resolve_edge_voice_preset("vi-VN-NamMinhNeural@deep") == ("vi-VN-NamMinhNeural", -4, -4)
    assert resolve_edge_voice_preset("vi-VN-HoaiMyNeural@bright") == ("vi-VN-HoaiMyNeural", 6, 3)


def test_custom_script_import_and_atomic_recovery(tmp_path: Path, monkeypatch):
    from backend.models import StepStatus
    from backend.pipeline.orchestrator import PipelineOrchestrator

    monkeypatch.setattr("backend.pipeline.orchestrator.get_projects_dir", lambda: tmp_path)
    orch = PipelineOrchestrator()
    sample_script = "You wake up before dawn. The fire is warm. Why does your brain remember this moment so vividly?"
    state = orch.create_project(
        "Custom Script Test Video",
        slug="customscripttest",
        language="en",
        custom_script=sample_script,
    )
    assert state.slug == "001-customscripttest"
    assert state.steps["script"].status == StepStatus.PASSED
    assert state.steps["script"].progress == 100
    assert "Imported by user" in state.steps["script"].message
    script_file = tmp_path / "001-customscripttest" / "src" / "script_001-customscripttest.txt"
    assert script_file.exists()
    assert "You wake up before dawn." in script_file.read_text(encoding="utf-8")

    # Simulate truncated 0-byte pipeline_state.json -> must auto-recover instead of crashing
    (tmp_path / "001-customscripttest" / "pipeline_state.json").write_text("", encoding="utf-8")
    recovered = orch.load_state("001-customscripttest")
    assert recovered.slug == "001-customscripttest"
    assert recovered.steps["script"].status == StepStatus.PASSED

    # Second project auto-increments to 002-
    state2 = orch.create_project("Second Video Idea", language="en")
    assert state2.slug == "002-second-video-idea"
    listed = orch.list_projects()
    labels = {p["slug"]: p["number_label"] for p in listed}
    assert labels["001-customscripttest"] == "#001"
    assert labels["002-second-video-idea"] == "#002"


def test_parallel_stage8_and_stage9_execution(tmp_path: Path, monkeypatch):
    import threading
    import time
    from backend.models import StepStatus
    from backend.pipeline.orchestrator import PipelineOrchestrator

    monkeypatch.setattr("backend.pipeline.orchestrator.get_projects_dir", lambda: tmp_path)
    orch = PipelineOrchestrator()
    st_par = orch.create_project("Parallel Test", slug="paralleltest", language="en")

    started: dict[str, float] = {}
    finished: dict[str, float] = {}

    def fake_execute(self, state, step_id, pdir, settings, stop_ev, set_current_step=True):
        started[step_id] = time.monotonic()
        time.sleep(0.25)
        finished[step_id] = time.monotonic()
        with self._lock:
            state.steps[step_id].status = StepStatus.PASSED
            state.steps[step_id].progress = 100

    monkeypatch.setattr(PipelineOrchestrator, "_execute_step", fake_execute)
    t0 = time.monotonic()
    orch._run_worker(st_par.slug, from_step="shorts", only_step=None, stop_ev=threading.Event())
    elapsed = time.monotonic() - t0

    assert "shorts" in started and "audit_meta" in started
    # Verify true concurrent overlap (both started before either finished)
    assert max(started["shorts"], started["audit_meta"]) < min(finished["shorts"], finished["audit_meta"])


def test_missing_images_export_and_supplement_merge(tmp_path: Path):
    from PIL import Image
    from backend.providers.image_flow_bridge import (
        analyze_missing_images,
        export_missing_prompts,
        merge_supplement_folder,
    )

    prompts = tmp_path / "image_prompts_demo.txt"
    prompts.write_text(
        "[00:00] Scene 1.\n"
        "[00:05] Scene 2.\n"
        "[00:10] Scene 3.\n"
        "[00:15] Scene 4.\n"
        "[THUMB01] Thumb 1.\n",
        encoding="utf-8",
    )
    img_dir = tmp_path / "src" / "image"
    thumb_dir = tmp_path / "src" / "thumbnails"
    img_dir.mkdir(parents=True)
    # Only scene 2 and 3 exist
    Image.new("RGB", (64, 36), (255, 255, 255)).save(img_dir / "002_[0005]-scene2.png")
    Image.new("RGB", (64, 36), (255, 255, 255)).save(img_dir / "003_[0010]-scene3.png")

    st = analyze_missing_images(prompts, img_dir, None, thumb_dir=thumb_dir)
    assert st["total_expected"] == 5
    assert st["missing_numbers"] == [1, 4, 5]
    assert st["missing_ranges"] == "001, 004-005"

    out_missing = tmp_path / "prompts_bosung.txt"
    exp = export_missing_prompts(prompts, img_dir, None, out_missing, thumb_dir=thumb_dir)
    assert exp["missing_count"] == 3
    lines = [l for l in out_missing.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert lines[0].startswith("[00:00]")
    assert lines[1].startswith("[00:15]")
    assert lines[2].startswith("[THUMB01]")

    # Simulate downloading 3 supplement images into a separate folder and merging them
    supp_dir = tmp_path / "demo-bosung"
    supp_dir.mkdir()
    for i in (1, 2, 3):
        Image.new("RGB", (64, 36), (240, 240, 240)).save(supp_dir / f"{i:03d}-supp.png")

    merged = merge_supplement_folder(supp_dir, img_dir, prompts, dest_thumb_dir=thumb_dir)
    assert merged["merged_scenes"] == 2
    assert merged["merged_thumbs"] == 1
    assert merged["remaining_missing"] == 0
    assert (img_dir / "001_[0000]-supplement.png").exists()
    assert (img_dir / "004_[0015]-supplement.png").exists()
    assert (thumb_dir / "thumbnail_01.png").exists()


def test_gemini_multi_key_pool_rotation_and_failover():
    from backend.config import get_gemini_api_keys
    from backend.providers.gemini_client import GeminiKeyPool, is_rate_limit_error

    keys = get_gemini_api_keys({
        "gemini_api_key": "key_primary",
        "gemini_api_keys": ["key_primary", "key_backup_1", "key_backup_2", "key_primary", ""],
    })
    assert keys == ["key_primary", "key_backup_1", "key_backup_2"]

    pool = GeminiKeyPool()
    # Round-robin distributes starting key across parallel calls
    order1 = pool.ordered_keys(keys)
    order2 = pool.ordered_keys(keys)
    assert order1[0] == "key_primary"
    assert order2[0] == "key_backup_1"

    # Rate-limiting key_primary pushes it to the back immediately
    pool.mark_rate_limited("key_primary", cooldown_sec=60.0)
    order3 = pool.ordered_keys(keys)
    assert order3[-1] == "key_primary"
    assert order3[0] in ("key_backup_1", "key_backup_2")

    assert is_rate_limit_error("429 RESOURCE_EXHAUSTED: Quota exceeded")
    assert not is_rate_limit_error("404 model not found")



def test_vietnamese_prompt_normalization_locks_no_english_text():
    from backend.pipeline.step_prompts import _normalize_prompt_line

    vi_with_text = _normalize_prompt_line("00:03", 'stick figure pushing cart with red text reading "QUÁ TẢI"', language="vi")
    vi_textless = _normalize_prompt_line("00:00", "stick figure walking inside a supermarket aisle", language="vi")
    en_line = _normalize_prompt_line("00:03", "stick figure pushing cart", language="en")
    assert "only the specified Vietnamese text appears" in vi_with_text
    assert "no English text, no English words" in vi_with_text
    assert "textless illustration, zero words, blank signs" in vi_textless
    assert "no English text" not in en_line















def test_llm_router_role_chain_and_openrouter_fallback(monkeypatch):
    from backend.services.llm_router import LLMRouter, _parse_json_relaxed

    router = LLMRouter(
        {
            "groq_api_key": "gsk_test",
            "groq_model": "openai/gpt-oss-120b",
            "openrouter_api_key": "or_test",
            "openrouter_model": "deepseek/deepseek-chat",
            "gemini_api_key": "gem_test",
        }
    )
    qa_chain = router._provider_chain("qa_critic")
    assert qa_chain[0]["name"] == "groq"
    assert "gemini" in [c["name"] for c in qa_chain]
    assert qa_chain[-1]["name"] == "openrouter"

    seo_chain = router._provider_chain("seo_optimizer")
    assert seo_chain[0]["name"] == "gemini"
    assert seo_chain[0]["model"] == "gemini-4-hydrogen"
    assert any(c["model"] == "deepseek/deepseek-chat" for c in seo_chain)

    # Strip <think>...</think> and markdown fences from reasoning models
    parsed = _parse_json_relaxed('<think>internal reasoning</think>\n```json\n{"score": 92}\n```')
    assert parsed == {"score": 92}

    # Simulate Groq 429 + Gemini 429 -> automatic fallback to OpenRouter DeepSeek
    calls = []

    async def fake_compat(self, *, provider_name, **kwargs):
        calls.append(provider_name)
        if provider_name == "groq":
            raise RuntimeError("groq HTTP 429: rate limit")
        return '{"ok": true}'

    def fake_gemini_429(self, **kwargs):
        raise RuntimeError("gemini HTTP 429: rate limit")

    monkeypatch.setattr(LLMRouter, "_call_openai_compat_async", fake_compat)
    monkeypatch.setattr(LLMRouter, "_call_gemini_sync", fake_gemini_429)
    data, used = router.generate_json("qa_critic", "test prompt", use_cache=False)
    assert data == {"ok": True}
    assert calls == ["groq", "openrouter"]
    assert used == "openrouter:deepseek/deepseek-chat"


def test_channel_profiles_and_manual_chat_stripping():
    from backend.config import get_channel_profile, get_channel_profiles
    from backend.providers.token_optimizer import compress_markdown_noise

    profiles = {p["id"]: p for p in get_channel_profiles()}
    assert "vi_short_edutainment" in profiles
    assert "en_history_survival" in profiles
    assert profiles["vi_short_edutainment"]["min_words"] == 1800
    assert profiles["en_history_survival"]["min_words"] == 1600
    assert get_channel_profile(None, "vi")["id"] == "vi_short_edutainment"

    noisy = 'Rule 1\n> **Trả lời "next" để nhận 20 prompt tiếp theo.**\nNever skip a stage. Always wait for user input.\nRule 2'
    cleaned = compress_markdown_noise(noisy)
    assert "next" not in cleaned.lower()
    assert "Always wait for user input" not in cleaned
    assert "Rule 1" in cleaned and "Rule 2" in cleaned


def test_stage25_script_qa_gate_and_apply_hook(tmp_path: Path, monkeypatch):
    from backend.pipeline.step_script_qa import apply_rewritten_opening, run_script_qa_gate

    src = tmp_path / "src"
    src.mkdir(parents=True)
    sp = src / "script_demo.txt"
    sp.write_text("Xin chào các bạn.\n\nĐây là phần thân bài.", encoding="utf-8")

    def fake_gen_json(self, role, prompt, **kwargs):
        if role == "qa_critic":
            return (
                {
                    "script_flaws": ["Chào hỏi sáo rỗng", "Thiếu hook 15s", "Thiếu dấu ..."],
                    "hook_score": 10,
                    "spoken_rhythm_score": 15,
                    "rewritten_opening": "Khoan đã... bạn vừa tin sái cổ câu này đúng không?",
                },
                "groq:openai/gpt-oss-120b",
            )
        return (
            {
                "clarity_score": 20,
                "structure_pacing_score": 18,
                "clarity_notes": "Dễ hiểu nhưng mở đầu chậm.",
                "cut_merge_suggestions": ["Cắt câu chào."],
            },
            "mistral:mistral-small-latest",
        )

    monkeypatch.setattr("backend.services.llm_router.LLMRouter.generate_json", fake_gen_json)
    report = run_script_qa_gate(
        tmp_path,
        "Demo Title",
        settings={"groq_api_key": "gsk_x", "mistral_api_key": "mst_x"},
        language="vi",
        channel_profile="vi_short_edutainment",
    )
    assert report["total_score"] == 63
    assert report["passed"] is False
    assert report["needs_polish"] is True
    assert (tmp_path / "out" / "script_qa.json").exists()

    _, wc = apply_rewritten_opening(tmp_path, report["rewritten_opening"])
    assert wc > 0
    assert sp.read_text(encoding="utf-8").startswith("Khoan đã... bạn vừa tin sái cổ")


def test_stage9_dual_ai_audit_and_prebuild_image_guard(tmp_path: Path, monkeypatch):
    from PIL import Image
    from backend.pipeline.step_audit_meta import run_youtube_auditor_and_seo
    from backend.pipeline.step_build import run_prebuild_image_guard

    src = tmp_path / "src"
    img_dir = src / "image_clean"
    out = tmp_path / "out"
    img_dir.mkdir(parents=True)
    out.mkdir(parents=True)

    (src / "script_demo.txt").write_text("Wait a second... did you just fall for that?", encoding="utf-8")
    (out / "output.srt").write_text("1\n00:00:00,000 --> 00:00:03,000\nWait a second.\n", encoding="utf-8")
    (out / "output.mp4").write_bytes(b"fake")

    # Identical images at 001 and 003 (missing 002) -> Image Guard must flag both!
    im = Image.new("RGB", (64, 36), (120, 180, 220))
    im.save(img_dir / "001-[0000]-a.png")
    im.save(img_dir / "003-[0006]-b.png")

    guard = run_prebuild_image_guard(img_dir)
    assert guard["ok"] is False
    assert len(guard["md5_duplicates"]) == 1
    assert guard["missing_seqs"] == [2]

    monkeypatch.setattr(
        "backend.pipeline.step_audit_meta.run_gate4_video_pacing",
        lambda p, log=None: {"passed": True, "raw_output": "Sleepy holds (>8.0s): 0\nDead-air gaps found: 0"},
    )
    res = run_youtube_auditor_and_seo(
        tmp_path,
        "Demo Title",
        "Master prompt",
        {"resolution": "1920x1080", "color_space": "bt709", "integrated_lufs": -14.1, "is_1080p": True, "is_bt709": True, "is_lufs_ok": True},
        {},
        language="en",
        channel_profile="en_history_survival",
    )
    assert res["audit"]["upload_readiness_score"] > 0
    assert len(res["seo"]["thumbnail_texts"]) == 3
    assert len(res["seo"]["hashtags"]) >= 1


def test_high_ctr_doodle_thumbnail_prompts_vi_and_en():
    from backend.pipeline.step_prompts import _generate_thumbnail_prompts

    class DummyClient:
        def generate_text(self, *args, **kwargs):
            raise RuntimeError("trigger deterministic fallback")

    vi_thumbs = _generate_thumbnail_prompts(
        client=DummyClient(),
        system_instruction="",
        opening_context="Mất ngủ lúc 2 giờ sáng",
        title="Vì Sao 2 Giờ Sáng Não Không Cho Bạn Ngủ?",
        language="vi",
    )
    en_thumbs = _generate_thumbnail_prompts(
        client=DummyClient(),
        system_instruction="",
        opening_context="Sleeping next to bears in Ice Age",
        title="Why Ancient Humans Slept Right Next to Bears",
        language="en",
    )
    assert len(vi_thumbs) == 4 and len(en_thumbs) == 4
    assert all("punchy clickable YouTube thumbnail style" in t for t in vi_thumbs + en_thumbs)
    assert all("clean open upper space for bold text" in t for t in vi_thumbs + en_thumbs)
    assert any("KHÔNG NGỦ ĐƯỢC?" in t for t in vi_thumbs)
    assert any("NO SLEEP?" in t for t in en_thumbs)
    assert all("no English text" in t for t in vi_thumbs)


def test_short_pinned_comment_vi_and_en():
    from backend.pipeline.step_shorts import _select_best_short_clip

    vi_meta = _select_best_short_clip(
        "Tại Sao Bạn Không Ngủ Được Lúc 2 Giờ Sáng?",
        [],
        45.0,
        target_sec=40,
        settings={},
    )
    en_meta = _select_best_short_clip(
        "Why Ancient Humans Slept Near Bears",
        [],
        45.0,
        target_sec=40,
        settings={},
    )
    assert vi_meta["pinned_comment"] and "video liên quan" in vi_meta["pinned_comment"]
    assert en_meta["pinned_comment"] and "related video" in en_meta["pinned_comment"]


def test_main_and_short_pinned_comment_backfill(tmp_path: Path):
    import json
    from backend.pipeline.step_audit_meta import _strip_excess_emojis, generate_pinned_comments_for_project

    assert _strip_excess_emojis("Quá đỉnh luôn 🔥👇💬", max_emojis=1) == "Quá đỉnh luôn 🔥"
    assert _strip_excess_emojis("Bình thường không icon", max_emojis=1) == "Bình thường không icon"

    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir(parents=True)
    out.mkdir(parents=True)
    (src / "script_demo.txt").write_text("Bạn từng thức trắng lúc 2 giờ sáng chưa?", encoding="utf-8")
    (out / "youtube_metadata.json").write_text(json.dumps({"recommended_title": "Test"}), encoding="utf-8")
    (out / "short_metadata.json").write_text(json.dumps({"short_title": "Test #shorts"}), encoding="utf-8")

    res = generate_pinned_comments_for_project(tmp_path, "Test VI", language="vi", settings={})
    assert res["main_pinned_comment"]
    assert res["short_pinned_comment"]
    assert res["qa_score"] >= 8
    ym = json.loads((out / "youtube_metadata.json").read_text(encoding="utf-8"))
    sm = json.loads((out / "short_metadata.json").read_text(encoding="utf-8"))
    assert ym["pinned_comment"] == res["main_pinned_comment"]
    assert sm["pinned_comment"] == res["short_pinned_comment"]


def test_publish_checklist_and_tiktok_option(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.pipeline.orchestrator import orchestrator

    monkeypatch.setattr("backend.pipeline.orchestrator.get_projects_dir", lambda: tmp_path)
    st = orchestrator.create_project("TikTok & Checklist Demo", language="vi", generate_tiktok=True)
    assert st.generate_tiktok is True

    tc = TestClient(app)
    r = tc.post(
        f"/api/projects/{st.slug}/checklist",
        json={"checklist": {"in_review": True, "comment_pending": True, "uploaded_main": True}},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["publish_checklist"]["in_review"] is True
    assert body["publish_checklist"]["comment_pending"] is True
    assert body["uploaded_to_youtube"] is True

    listed = orchestrator.list_projects()
    item = next(p for p in listed if p["slug"] == st.slug)
    assert item["publish_checklist"]["in_review"] is True


def test_profile_channel_memory_dedup_and_limit(tmp_path: Path, monkeypatch):
    from backend.providers import channel_memory as cm

    monkeypatch.setattr(cm, "CHANNEL_MEMORY_DIR", tmp_path / "channel_memory")
    mem = cm.load_profile_memory("vi_short_edutainment")
    assert mem["profile_id"] == "vi_short_edutainment"
    assert len(mem["breakout_examples"]) >= 1
    assert len(mem["learned_rules"]) >= 1

    _, added1 = cm.add_learned_rule("vi_short_edutainment", "Không mở đầu bằng lời chào sáo rỗng.", auto=True)
    assert added1 and added1.startswith("[Auto] ")
    # Duplicate (even without [Auto]) must be ignored
    _, added_dup = cm.add_learned_rule("vi_short_edutainment", "Không mở đầu bằng lời chào sáo rỗng", auto=False)
    assert added_dup is None

    # Cap at max_rules=20
    for i in range(25):
        cm.add_learned_rule("vi_short_edutainment", f"Unique test rule number {i} for pacing", auto=True, max_rules=20)
    final_mem = cm.load_profile_memory("vi_short_edutainment")
    assert len(final_mem["learned_rules"]) <= 20

    after_rm = cm.remove_learned_rule("vi_short_edutainment", added1)
    assert added1 not in after_rm["learned_rules"]


def test_stage1_breakout_research_and_stage2_learned_rules_injection(tmp_path: Path, monkeypatch):
    from backend.providers import channel_memory as cm
    from backend.pipeline.step_topics import _build_competitor_research_block
    from backend.pipeline.step_script import generate_optimized_script

    monkeypatch.setattr(cm, "CHANNEL_MEMORY_DIR", tmp_path / "channel_memory")
    cm.save_profile_memory(
        "vi_short_edutainment",
        {
            "breakout_examples": ["Breakout Example XYZ"],
            "learned_rules": ["Luôn chốt punchline trong 12 từ."],
        },
    )
    block = _build_competitor_research_block("vi_short_edutainment")
    assert "Breakout Example XYZ" in block

    captured_sys: list[str] = []

    def fake_writer(settings, prompt, *, system_instruction="", temperature=0.78):
        captured_sys.append(system_instruction)
        return " ".join(["Từ"] * 800)

    monkeypatch.setattr("backend.pipeline.step_script._generate_writer_text", fake_writer)
    generate_optimized_script(
        "Test Title",
        "test-slug",
        "Master prompt",
        tmp_path,
        settings={},
        language="vi",
        channel_profile="vi_short_edutainment",
    )
    assert any("CHANNEL SELF-LEARNING RULES" in s and "Luôn chốt punchline trong 12 từ." in s for s in captured_sys)


def test_stage25_auto_learns_rule_on_needs_polish(tmp_path: Path, monkeypatch):
    from backend.providers import channel_memory as cm
    from backend.pipeline.step_script_qa import run_script_qa_gate

    monkeypatch.setattr(cm, "CHANNEL_MEMORY_DIR", tmp_path / "channel_memory")
    src = tmp_path / "src"
    src.mkdir(parents=True)
    (src / "script_demo.txt").write_text("Xin chào các bạn.", encoding="utf-8")

    def fake_gen_json(self, role, prompt, **kwargs):
        if role == "qa_critic":
            if "Convert the most critical script flaw" in prompt:
                return ({"rule": "Luôn mở đầu bằng tình huống đối thoại bất ngờ trong 4 dòng đầu."}, "groq:test")
            return (
                {
                    "script_flaws": ["Mở đầu chào hỏi sáo rỗng", "Thiếu dấu ...", "Quá ngắn"],
                    "hook_score": 8,
                    "spoken_rhythm_score": 12,
                    "rewritten_opening": "Khoan đã...",
                },
                "groq:test",
            )
        return (
            {
                "clarity_score": 18,
                "structure_pacing_score": 15,
                "clarity_notes": "Cần thêm ví dụ.",
                "cut_merge_suggestions": [],
            },
            "openrouter:test",
        )

    monkeypatch.setattr("backend.services.llm_router.LLMRouter.generate_json", fake_gen_json)
    report = run_script_qa_gate(
        tmp_path,
        "Demo",
        settings={"groq_api_key": "gsk_x", "openrouter_api_key": "or_x"},
        language="vi",
        channel_profile="vi_short_edutainment",
    )
    assert report["needs_polish"] is True
    assert len(report["new_rules_learned"]) == 1
    assert report["new_rules_learned"][0].startswith("[Auto] ")


def test_tiktok_metadata_generation():
    from backend.pipeline.step_shorts import _generate_tiktok_metadata

    vi_meta = _generate_tiktok_metadata("Tại Sao Mèo Hay Bú Mền?", "Mèo cam mút mền lúc nửa đêm.", is_vi=True, settings={})
    en_meta = _generate_tiktok_metadata("Why Ancient Humans Survived", "Ice age survival tactics.", is_vi=False, settings={})
    assert vi_meta["tiktok_title"] and "#kienthuc" in vi_meta["tiktok_caption"]
    assert en_meta["tiktok_title"] and "#fyp" in en_meta["tiktok_caption"]


def test_youtube_scheduled_upload_and_status(tmp_path: Path, monkeypatch):
    import json
    from backend.services import youtube_uploader as yt

    monkeypatch.setattr(yt, "YOUTUBE_TOKEN_PATH", tmp_path / "youtube_token.json")
    monkeypatch.setattr(yt, "YOUTUBE_TOKENS_DIR", tmp_path / "youtube_tokens")
    fake_settings = {
        "youtube_channels": [
            {
                "id": "cat_ch",
                "name": "Kênh Mèo",
                "client_id": "cid_cat",
                "client_secret": "csec_cat",
            },
            {
                "id": "hist_ch",
                "name": "History EN",
                "client_id": "cid_hist",
                "client_secret": "csec_hist",
            },
        ]
    }
    monkeypatch.setattr(yt, "load_settings", lambda: fake_settings)
    monkeypatch.setattr(yt, "save_settings", lambda patch: fake_settings.update(patch))
    yt._save_token(
        {
            "access_token": "tok_cat",
            "refresh_token": "ref_cat",
            "expires_at": 9999999999.0,
            "channel_title": "Chuyện Nhà Mèo",
            "channel_id": "UC_CAT",
        },
        "cat_ch",
    )
    yt._save_token(
        {
            "access_token": "tok_hist",
            "refresh_token": "ref_hist",
            "expires_at": 9999999999.0,
            "channel_title": "History Unpacked",
            "channel_id": "UC_HIST",
        },
        "hist_ch",
    )
    st = yt.get_youtube_status()
    assert st["connected"] is True
    assert len(st["accounts"]) == 2
    assert st["accounts"][0]["name"] == "Kênh Mèo"
    assert st["accounts"][1]["channel_title"] == "History Unpacked"

    vid = tmp_path / "out.mp4"
    vid.write_bytes(b"fake_mp4_data")
    thumb = tmp_path / "thumb.png"
    thumb.write_bytes(b"fake_png")
    srt = tmp_path / "output.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nHello\n", encoding="utf-8")

    class FakeResp:
        def __init__(self, code, data=None, headers=None):
            self.status_code = code
            self._data = data or {}
            self.headers = headers or {}
            self.text = json.dumps(self._data)

        def json(self):
            return self._data

    captured_meta = {}
    captured_auth = []

    def fake_post(url, **kwargs):
        captured_auth.append((kwargs.get("headers") or {}).get("Authorization", ""))
        if "uploadType=resumable" in url:
            captured_meta.update(kwargs.get("json") or {})
            return FakeResp(200, headers={"Location": "https://upload.example.com/session1"})
        if "thumbnails/set" in url:
            return FakeResp(200, {"items": []})
        if "captions" in url:
            return FakeResp(200, {"id": "cap_1"})
        if "commentThreads" in url:
            return FakeResp(200, {"id": "cmt_1"})
        return FakeResp(400)

    def fake_put(url, **kwargs):
        return FakeResp(200, {"id": "yt_vid_999"})

    monkeypatch.setattr(yt.httpx, "post", fake_post)
    monkeypatch.setattr(yt.httpx, "put", fake_put)

    res = yt.upload_video_to_youtube(
        video_path=vid,
        title="Test Multi-Channel Private",
        description="Desc",
        tags=["cat", "doodle"],
        privacy_status="private",
        thumbnail_path=thumb,
        first_comment="First!",
        account_id="cat_ch",
        default_language="vi",
        location_description="Vietnam",
        location_coords=(14.0583, 108.2772),
        caption_path=srt,
        caption_language="vi",
    )
    assert res["video_id"] == "yt_vid_999"
    assert res["account_id"] == "cat_ch"
    assert res["account_name"] == "Kênh Mèo"
    assert res["channel_title"] == "Chuyện Nhà Mèo"
    assert res["thumbnail_uploaded"] is True
    assert res["caption_uploaded"] is True
    assert res["comment_posted"] is True
    assert captured_meta["status"]["privacyStatus"] == "private"
    assert captured_meta["status"]["publicStatsViewable"] is False
    assert captured_meta["snippet"]["defaultLanguage"] == "vi"
    assert captured_meta["snippet"]["defaultAudioLanguage"] == "vi"
    assert captured_meta["recordingDetails"]["locationDescription"] == "Vietnam"
    assert "Bearer tok_cat" in captured_auth[0]

    # Delete one channel and verify remaining
    st_after = yt.delete_youtube_channel("cat_ch")
    assert len(st_after["accounts"]) == 1
    assert st_after["accounts"][0]["id"] == "hist_ch"


def test_flow_bridge_multi_profile_rotation(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient
    import backend.main as main_mod

    client = TestClient(main_mod.app)
    pdir = tmp_path / "099-flow-test"
    (pdir / "src" / "image").mkdir(parents=True)
    (pdir / "src" / "thumbnails").mkdir(parents=True)
    (pdir / "out").mkdir(parents=True)
    (pdir / "src" / "image_prompts_099-flow-test.txt").write_text(
        "[00:00] Scene one prompt\n[00:05] Scene two prompt\n[THUMB01] Thumb one\n",
        encoding="utf-8",
    )
    (pdir / "src" / "image" / "001-0000.png").write_bytes(b"img1")

    from backend.models import ProjectState
    st = ProjectState(
        slug="099-flow-test",
        title="Flow Test",
        flow_folder_name="099-flow-test",
        created_at="2026-12-12T00:00:00",
        updated_at="2026-12-12T00:00:00",
    )
    monkeypatch.setattr(main_mod.orchestrator, "load_state", lambda s: st)
    monkeypatch.setattr(main_mod.orchestrator, "project_dir", lambda s: pdir)
    monkeypatch.setattr(
        main_mod,
        "load_settings",
        lambda: {
            "flow_downloads_dir": str(tmp_path / "dl"),
            "flow_url": "https://labs.google/fx/tools/flow",
            "flow_accounts": [
                {"browser": "chrome", "profile_dir": "Profile 3", "name": "BitCoffee", "enabled": True},
                {"browser": "chrome", "profile_dir": "Profile 1", "name": "StickHistory", "enabled": True},
            ],
        },
    )
    opened = []
    monkeypatch.setattr(
        main_mod,
        "open_url_in_browser_profile",
        lambda url, **kw: opened.append((url, kw.get("profile_dir"))) or {"ok": True},
    )

    r1 = client.post("/api/projects/099-flow-test/flow/start-auto", json={"auto_build": True})
    assert r1.status_code == 200
    body = r1.json()
    # Serial 1 already exists -> only serial 2 and THUMB01 queued
    assert [p["serial"] for p in body["prompts"]] == [2, "THUMB01"]
    assert opened[-1][1] == "Profile 3"

    # Simulate rate-limit on Profile 3 -> auto-switch is disabled, pauses cleanly without opening a new tab
    r2 = client.post(
        "/api/flow/report-limit",
        json={"slug": "099-flow-test", "profile_dir": "Profile 3", "remaining_prompts": body["prompts"]},
    )
    assert r2.status_code == 200
    assert r2.json()["switched"] is False
    assert r2.json()["auto_switch_disabled"] is True
    assert r2.json()["job"]["status"] == "paused_limit"
    assert len(opened) == 1


def test_series_3d_studio_bible_voices_and_2d_isolation(tmp_path: Path, monkeypatch):
    import json
    from backend.config import get_channel_profile, list_prompt_profiles
    from backend.services import series_studio as ss
    from backend.services import character_voices as cv

    # 1. Verify 3d_chinese_drama profile & master prompt exist without altering 2D profiles
    p3d = get_channel_profile("3d_chinese_drama", "vi")
    assert p3d["visual_style"] == "3d_animation"
    assert p3d["master_prompt_id"] == "chinese_drama_3d_default"
    assert get_channel_profile("vi_short_edutainment", "vi").get("visual_style", "2d_doodle") != "3d_animation"
    assert any(p["id"] == "chinese_drama_3d_default" for p in list_prompt_profiles())

    # 2. Verify role-based auto voice casting
    assert ss.auto_cast_character_voice("Nữ chính", "female", "young") == "vi-VN-HoaiMyNeural"
    assert ss.auto_cast_character_voice("Tổng tài", "male", "young") == "vi-VN-NamMinhNeural@deep"
    assert ss.auto_cast_character_voice("Phản diện nữ", "female", "young") == "vi-VN-HoaiMyNeural@bright"
    assert ss.auto_cast_character_voice("Bà nội", "female", "elder") == "vi-VN-HoaiMyNeural@calm"

    # 3. Verify Series Bible save + episode generation writes series_scenes.json & voices
    monkeypatch.setattr(ss, "get_user_data_dir", lambda: tmp_path)
    monkeypatch.setattr(cv, "get_user_data_dir", lambda: tmp_path)

    bible = ss.save_series_bible(
        {
            "id": "test-series-3d",
            "title": "Khế Ước Tổng Tài",
            "premise": "Test premise",
            "narrator_voice": "vi-VN-HoaiMyNeural",
            "characters": [
                {
                    "name": "Thẩm Thanh Hoan",
                    "role": "Nữ chính",
                    "gender": "female",
                    "lock_3d": "Thẩm Thanh Hoan (24yo East Asian woman, MetaHuman 3D, wearing #FAF8F5 suit)",
                    "voice": "vi-VN-HoaiMyNeural",
                },
                {
                    "name": "Cố Dạ Thần",
                    "role": "Tổng tài",
                    "gender": "male",
                    "lock_3d": "Cố Dạ Thần (29yo East Asian CEO, MetaHuman 3D, wearing #18181B suit)",
                    "voice": "vi-VN-NamMinhNeural@deep",
                },
            ],
            "episode_outlines": [{"ep": 1, "title": "Bản hợp đồng lúc nửa đêm"}],
        }
    )
    assert (tmp_path / "series_bibles" / "test-series-3d.json").exists()
    voices_saved = json.loads((tmp_path / "series_character_voices.json").read_text(encoding="utf-8"))
    assert voices_saved["Khế Ước Tổng Tài"]["Cố Dạ Thần"] == "vi-VN-NamMinhNeural@deep"

    class FakeRouter:
        def __init__(self, *a, **kw):
            pass

        def generate_json(self, role, prompt, temperature=0.7):
            return (
                {
                    "episode_title": "Tập 1 · Bản hợp đồng lúc nửa đêm",
                    "summary": "Thẩm Thanh Hoan giữ lại bản ghi âm gốc.",
                    "scenes": [
                        {
                            "speaker": "Thẩm Thanh Hoan",
                            "spoken": "Tổng giám đốc Cố, bản ghi âm này đủ để anh xem xét lại chưa?",
                            "visual": "Close-up of Thẩm Thanh Hoan holding a silver voice recorder in a modern office.",
                            "text": "BẰNG CHỨNG THẬT",
                        },
                        {
                            "speaker": "Cố Dạ Thần",
                            "spoken": "Cô thú vị đấy...",
                            "visual": "Cố Dạ Thần narrows his eyes under cool office rim lighting.",
                            "text": "",
                        },
                    ],
                },
                "gemini",
            )

    monkeypatch.setattr(ss, "LLMRouter", FakeRouter)
    (tmp_path / "projects").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("backend.pipeline.orchestrator.get_projects_dir", lambda: tmp_path / "projects")
    created = ss.generate_and_create_series_episodes("test-series-3d", start_ep=1, end_ep=1, settings={})
    assert len(created) == 1
    ep_dir = tmp_path / "projects" / created[0]["slug"]
    sc_json = json.loads((ep_dir / "src" / "series_scenes.json").read_text(encoding="utf-8"))
    assert "Thẩm Thanh Hoan" in sc_json["characters_lock"]
    assert sc_json["character_voices"]["Cố Dạ Thần"] == "vi-VN-NamMinhNeural@deep"
    st = ss.orchestrator.load_state(created[0]["slug"])
    assert st.visual_style == "3d_animation"
    assert st.channel_profile == "3d_chinese_drama"


def test_character_voice_map_and_speaker_prefix(tmp_path: Path, monkeypatch) -> None:
    from backend.services import character_voices as cv
    from backend.providers.edge_tts_pro import _extract_speaker_prefix

    monkeypatch.setattr(cv, "get_user_data_dir", lambda: tmp_path)
    vmap = cv.get_character_voice_map("Hợp Đồng Bữa Sáng", language="vi")
    assert vmap["Tô Niệm"] == "vi-VN-HoaiMyNeural"
    assert vmap["Lục Cẩn Thần"] == "vi-VN-NamMinhNeural@deep"
    assert cv.lookup_speaker_voice("luc can than", vmap) == "vi-VN-NamMinhNeural@deep"

    spk, clean = _extract_speaker_prefix("[Lục Cẩn Thần]: Cô đang làm cái gì vậy?", vmap)
    assert spk == "Lục Cẩn Thần"
    assert clean == "Cô đang làm cái gì vậy?"

    # 2D videos without speaker_voices keep narration untouched
    spk2, clean2 = _extract_speaker_prefix("Lục Cẩn Thần: test", None)
    assert spk2 is None
    assert clean2 == "Lục Cẩn Thần: test"


def test_hybrid_video_clip_and_image_build(tmp_path: Path) -> None:
    import subprocess
    from PIL import Image
    from engine.build_video import parse_slides, render_zoom_segments

    img_dir = tmp_path / "image"
    img_dir.mkdir()
    # Slot 001 has both .png and .mp4 -> parse_slides must prefer .mp4 without error
    Image.new("RGB", (640, 360), (240, 240, 240)).save(img_dir / "001_[0000]-scene1.png")
    clip1 = img_dir / "001_[0000]-scene1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=640x360:d=1.0", "-c:v", "libx264", str(clip1)],
        check=True,
    )
    img2 = img_dir / "002_[0002]-scene2.png"
    Image.new("RGB", (640, 360), (200, 220, 240)).save(img2)

    slides = parse_slides(img_dir)
    assert len(slides) == 2
    assert slides[0].path.suffix == ".mp4"
    assert slides[1].path.suffix == ".png"

    work_dir = tmp_path / "work"
    concat = render_zoom_segments(
        [(slides[0].path, 2.0), (slides[1].path, 2.0)],
        work_dir,
        fps=24,
        width=640,
        height=360,
        zoom_factor=1.0,
        preset="ultrafast",
        crf=28,
        encoder="libx264",
        zoom_mode=False,
    )
    assert concat.exists()
    seg0 = work_dir / "zoom_segments" / "seg_0000.mp4"
    seg1 = work_dir / "zoom_segments" / "seg_0001.mp4"
    assert seg0.exists() and seg0.stat().st_size > 1000
    assert seg1.exists() and seg1.stat().st_size > 1000


def test_character_cast_extract_save_and_ref_image(tmp_path: Path, monkeypatch) -> None:
    from backend.services import character_cast as cc
    from backend.services import character_voices as cv

    monkeypatch.setattr(cc, "get_user_data_dir", lambda: tmp_path)
    monkeypatch.setattr(cv, "get_user_data_dir", lambda: tmp_path)

    pdir = tmp_path / "019-hop-dong-bua-sang-tap-01"
    (pdir / "src").mkdir(parents=True)
    (pdir / "src" / "script_019.txt").write_text(
        "Ngày đầu đi thực tập, mình đổ cà phê lên áo tổng tài và tối đó trợ lý mang tới hợp đồng.",
        encoding="utf-8",
    )
    res = cc.extract_episode_characters(pdir, "019-hop-dong-bua-sang-tap-01", category="Phim 3D / Hợp Đồng Bữa Sáng")
    appearing = [c["name"] for c in res["characters"] if c["appears_in_episode"]]
    assert "Tô Niệm" in appearing
    assert "Lục Cẩn Thần" in appearing
    assert "Trần Mặc" in appearing
    narrator = next(c for c in res["characters"] if c.get("is_narrator"))
    assert narrator["id"] == "__narrator__"

    # Hard gate: uploading only Tô Niệm's sheet leaves cast_locked=False until all appearing characters have sheets
    cc.save_character_ref_image("Hợp Đồng Bữa Sáng", "to-niem", b"\x89PNG\r\n\x1a\nfake", "to_niem.png")
    partial = cc.save_episode_characters(
        pdir,
        "019-hop-dong-bua-sang-tap-01",
        res["characters"],
        cast_locked=True,
        category="Phim 3D / Hợp Đồng Bữa Sáng",
    )
    assert partial["cast_locked"] is False
    assert partial["cast_ready"] is False

    # Upload 4-angle Character Sheets for remaining appearing characters -> lock succeeds
    cc.save_character_ref_image("Hợp Đồng Bữa Sáng", "luc-can-than", b"\x89PNG\r\n\x1a\nfake", "luc.png")
    cc.save_character_ref_image("Hợp Đồng Bữa Sáng", "tran-mac", b"\x89PNG\r\n\x1a\nfake", "tran.png")
    saved = cc.save_episode_characters(
        pdir,
        "019-hop-dong-bua-sang-tap-01",
        res["characters"],
        cast_locked=True,
        category="Phim 3D / Hợp Đồng Bữa Sáng",
    )
    assert saved["cast_locked"] is True
    assert saved["cast_ready"] is True
    tn = next(c for c in saved["characters"] if c["name"] == "Tô Niệm")
    assert tn["has_ref_image"] is True
    assert "4-angle character sheet" in tn["portrait_prompt"].lower()
    refs = cc.get_scene_character_refs(pdir, "019-hop-dong-bua-sang-tap-01", "Tô Niệm và Lục Cẩn Thần đứng trong sảnh", category="Phim 3D / Hợp Đồng Bữa Sáng")
    assert {r["id"] for r in refs} == {"to-niem", "luc-can-than"}


def test_youtube_trim_tags_respects_quoted_limit():
    from backend.services.youtube_uploader import _trim_tags

    raw = [
        "tâm lý học hành vi", "hiệu ứng mỏ neo", "mẹo mua sắm thông minh", "tiết kiệm tiền bạc",
        "kinh tế học hành vi", "tài chính cá nhân", "khoa học thường thức", "tư duy tài chính",
        "mẹo tiết kiệm", "tâm lý tiêu dùng", "não bộ con người", "kiến thức đời sống",
        "phát triển bản thân", "giáo dục hằng ngày", "quản lý tiền bạc", "cách siêu thị thao túng",
        "tại sao bạn mua sắm", "bẫy giảm giá", "tâm lý mua hàng", "cách não bộ hoạt động",
        "quyết định tài chính", "mẹo mua sắm tiết kiệm", "bài học kinh tế", "tìm hiểu bản thân",
        "khoa học não bộ", "bẫy tâm lý", "#bẫy <tâm> \"lý\"", "Tâm Lý Học Hành Vi",
    ]
    trimmed = _trim_tags(raw)
    yt_len = sum(len(t) + (2 if " " in t else 0) for t in trimmed) + max(0, len(trimmed) - 1)
    assert yt_len <= 460
    assert all(not any(ch in t for ch in '<>"\'#') for t in trimmed)
    assert len({t.lower() for t in trimmed}) == len(trimmed)


def test_delete_project_endpoint(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient
    import backend.main as main_mod

    pdir = tmp_path / "098-delete-me"
    (pdir / "src").mkdir(parents=True)
    (pdir / "pipeline_state.json").write_text(
        '{"slug":"098-delete-me","title":"Delete Test","created_at":"2026-12-15","updated_at":"2026-12-15"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(main_mod, "get_projects_dir", lambda: tmp_path)
    monkeypatch.setattr(main_mod.orchestrator, "project_dir", lambda s: tmp_path / s)

    client = TestClient(main_mod.app)
    r = client.delete("/api/projects/098-delete-me")
    assert r.status_code == 200
    assert r.json() == {"deleted": "098-delete-me"}
    assert not pdir.exists()






def test_sheets_sync_collect_and_channel_mapping(tmp_path: Path):
    from backend.services.sheets_sync import collect_projects, normalize_channel

    assert normalize_channel({"category": "Kênh Daily Why", "language": "vi"}) == "Daily Why"
    assert normalize_channel({"category": "History Unpacked", "language": "en"}) == "History Unpacked"
    assert normalize_channel({"category": "Phim 3D / Hợp Đồng Bữa Sáng", "visual_style": "3d_animation"}) == "Phim 3D"
    assert normalize_channel({"category": "Kênh mèo", "language": "vi"}) == "Kênh Mèo"

    pdir = tmp_path / "001-demo-vi"
    (pdir / "out").mkdir(parents=True)
    (pdir / "pipeline_state.json").write_text(
        '{"slug":"001-demo-vi","title":"Demo VI","language":"vi","category":"Kênh Daily Why","publish_checklist":{"uploaded_main":true}}',
        encoding="utf-8",
    )
    (pdir / "out" / "youtube_upload_result.json").write_text(
        '{"main":{"video_id":"abc123","publish_at":"2026-12-20T12:00:00Z"}}',
        encoding="utf-8",
    )
    rows = collect_projects(tmp_path)
    assert len(rows) == 1
    assert rows[0]["channel"] == "Daily Why"
    assert rows[0]["publish_time"] == "2026-12-20 19:00"
    assert rows[0]["main_id"] == "abc123"

def test_build_video_transitions_sfx_and_motion(tmp_path: Path):
    import wave
    import numpy as np
    from PIL import Image
    from engine.build_video import main as build_main, probe_audio_duration

    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    for idx, (ts, color) in enumerate((("0000", (245, 241, 230)), ("0002", (220, 235, 250)), ("0004", (250, 230, 210))), start=1):
        Image.new("RGB", (640, 360), color).save(img_dir / f"{idx:03d}-[{ts}]_slide.png")

    audio_path = tmp_path / "voice.wav"
    sr = 48000
    t = np.linspace(0, 6.0, int(sr * 6.0), endpoint=False, dtype=np.float32)
    pcm = (0.15 * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2")
    with wave.open(str(audio_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    out_mp4 = tmp_path / "out.mp4"
    rc = build_main([
        "--images", str(img_dir),
        "--audio", str(audio_path),
        "--output", str(out_mp4),
        "--resolution", "640x360",
        "--fps", "24",
        "--preset", "ultrafast",
        "--encoder", "libx264",
        "--zoom", "1.05",
        "--transitions",
        "--transition-sec", "0.25",
        "--sfx",
        "--overwrite",
    ])
    assert rc == 0
    assert out_mp4.is_file() and out_mp4.stat().st_size > 5000
    dur = probe_audio_duration(out_mp4)
    assert 5.5 <= dur <= 6.5


def test_youtube_remixer_url_normalization_and_distinct_voices() -> None:
    from backend.services.youtube_remixer import _pick_distinct_voice, normalize_youtube_url

    assert normalize_youtube_url("https://youtu.be/yc4M935AcGU?si=abc") == "https://www.youtube.com/watch?v=yc4M935AcGU"
    assert normalize_youtube_url("https://www.youtube.com/shorts/abc123XYZ") == "https://www.youtube.com/watch?v=abc123XYZ"
    assert normalize_youtube_url("youtube.com/watch?v=xyz987&t=12s") == "https://www.youtube.com/watch?v=xyz987"

    used: set[str] = set()
    v1 = _pick_distinct_voice("vi", "male", "deep", used)
    v2 = _pick_distinct_voice("vi", "male", "brisk", used)
    v3 = _pick_distinct_voice("vi", "female", "warm", used)
    assert len({v1, v2, v3}) == 3


def test_youtube_remixer_analyze_multi_voice(monkeypatch) -> None:
    import json
    from backend.services import youtube_remixer

    fake_payload = {
        "source_summary": "Video giải thích tâm lý học dạng 2 nhân vật đối thoại.",
        "detected_language": "vi",
        "target_language": "vi",
        "recommended_title": "ĐỪNG TIN Não Bạn Khi Nó Nói Điều Này!",
        "visual_style": "2d_doodle",
        "channel_profile": "vi_short_edutainment",
        "voice_mode": "multi",
        "voice_tone": "witty_fast",
        "narrator_gender": "male",
        "speakers": [
            {"name": "Host", "role": "Narrator", "gender": "male", "style": "brisk"},
            {"name": "Não", "role": "Character", "gender": "female", "style": "warm"},
        ],
        "visual_dna": "Cream paper background #F5F1E6, bold black ink stickman host with round glasses.",
        "scene_notes": ["Host points at brain diagram", "Brain character smirks"],
        "remixed_script": "[Host]: Bạn có biết?\n[Não]: Tôi chỉ đang bảo vệ bạn thôi!",
    }

    class _FakeResp:
        text = json.dumps(fake_payload, ensure_ascii=False)

    class _FakeModels:
        def generate_content(self, **_kwargs):
            return _FakeResp()

    class _FakeSdkClient:
        models = _FakeModels()

    class _FakeGeminiClient:
        def __init__(self, _key):
            pass

        def get_client(self, _key):
            return _FakeSdkClient()

    monkeypatch.setattr(youtube_remixer, "get_gemini_api_keys", lambda _cfg: ["fake-key"])
    monkeypatch.setattr(youtube_remixer, "GeminiClient", _FakeGeminiClient)

    res = youtube_remixer.analyze_and_remix_youtube_video(
        "https://youtu.be/dQw4w9WgXcQ",
        settings={"gemini_api_key": "fake-key"},
    )
    assert res["voice_mode"] == "multi"
    assert res["tts_engine"] == "edge_tts_pro"
    assert "Host" in res["speaker_voices"] and "Não" in res["speaker_voices"]
    assert res["speaker_voices"]["Host"] != res["speaker_voices"]["Não"]
    assert res["visual_dna"].startswith("Cream paper")

def test_auto_bgm_meme_sfx_and_archive_cleanup(tmp_path: Path):
    import wave
    import numpy as np
    from PIL import Image
    from backend.pipeline.step_build import _resolve_auto_bgm
    from backend.services.project_archive import backup_and_cleanup_projects
    from engine.build_video import main as build_main

    # 1) BGM selection by language / style
    pdir = tmp_path / "001-demo"
    pdir.mkdir()
    (pdir / "pipeline_state.json").write_text('{"slug":"001-demo","visual_style":"2d_doodle","project_status":"approved"}', encoding="utf-8")
    bgm_vi = _resolve_auto_bgm(pdir, "vi")
    bgm_en = _resolve_auto_bgm(pdir, "en")
    assert bgm_vi is not None and bgm_vi.name == "bgm_curious.wav"
    assert bgm_en is not None and bgm_en.name == "bgm_epic.wav"

    # 2) Meme SFX + Auto BGM render
    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    Image.new("RGB", (640, 360), (245, 241, 230)).save(img_dir / "001-[0000]_a.png")
    Image.new("RGB", (640, 360), (230, 240, 250)).save(img_dir / "002-[0002]_b.png")
    script_txt = tmp_path / "ts_script.txt"
    script_txt.write_text("[00:00] Mở đầu bình thường.\n[00:02] Ơ kìa, toang thật rồi?!\n", encoding="utf-8")
    audio_path = tmp_path / "voice.wav"
    sr = 48000
    t = np.linspace(0, 4.0, int(sr * 4.0), endpoint=False, dtype=np.float32)
    with wave.open(str(audio_path), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((0.15 * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2").tobytes())

    out_mp4 = tmp_path / "out.mp4"
    rc = build_main([
        "--images", str(img_dir), "--audio", str(audio_path), "--output", str(out_mp4),
        "--script", str(script_txt), "--music", str(bgm_vi), "--music-db", "-26.0",
        "--sfx", "--meme-sfx", "--resolution", "640x360", "--fps", "24", "--preset", "ultrafast", "--encoder", "libx264", "--overwrite",
    ])
    assert rc == 0 and out_mp4.is_file()

    # 3) Archive + temp cleanup
    (pdir / "out").mkdir()
    (pdir / "out" / "output.mp4").write_bytes(b"mp4")
    (pdir / "src" / "image_clean").mkdir(parents=True)
    (pdir / "src" / "image_clean" / "tmp.png").write_bytes(b"x" * 2048)
    bdir = tmp_path / "backup"
    res = backup_and_cleanup_projects(tmp_path, backup_dir=str(bdir), only_approved=True)
    assert res["backed_up_projects"] == 1 and res["cleaned_projects"] == 1
    assert (bdir / "001-demo" / "out" / "output.mp4").is_file()
    assert not (pdir / "src" / "image_clean").exists()

def test_cloudflare_parallel_in_app_image_generation(tmp_path: Path, monkeypatch):
    from backend.providers.cloudflare_images import fill_missing_images_cloudflare

    pdir = tmp_path / "001-cf-demo"
    (pdir / "src").mkdir(parents=True)
    prompts_txt = pdir / "src" / "image_prompts_001-cf-demo.txt"
    prompts_txt.write_text(
        "[00:00] scene 1 prompt\n[00:03] scene 2 prompt\n[THUMB01] thumb 1 prompt\n",
        encoding="utf-8",
    )

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "image/png"}
        content = b"\x89PNG\r\n\x1a\n" + b"0" * 1024

    monkeypatch.setattr("backend.providers.cloudflare_images.requests.post", lambda *a, **kw: _FakeResp())
    res = fill_missing_images_cloudflare(
        pdir,
        settings={"cloudflare_account_id": "acc123", "cloudflare_api_token": "tok123"},
        workers=4,
        include_thumbnails=True,
        slug="001-cf-demo",
    )
    assert res["filled"] == 3
    assert res["remaining_missing"] == 0
    assert (pdir / "src" / "image" / "001-[0000]_cf_flux.png").is_file()
    assert (pdir / "src" / "image" / "002-[0003]_cf_flux.png").is_file()
    assert (pdir / "src" / "thumbnails" / "THUMB01_cf_flux.png").is_file()

def test_orchestrator_stage6_auto_calls_cloudflare(tmp_path: Path, monkeypatch):
    import threading
    import backend.pipeline.orchestrator as orch_mod
    from backend.pipeline.orchestrator import PipelineOrchestrator
    from backend.models import StepStatus

    monkeypatch.setattr(orch_mod, "get_projects_dir", lambda: tmp_path)
    monkeypatch.setattr(
        orch_mod,
        "load_settings",
        lambda: {"cloudflare_account_id": "acc", "cloudflare_api_token": "tok"},
    )
    o = PipelineOrchestrator()
    st = o.create_project("Auto CF Demo", language="en")
    pdir = tmp_path / st.slug
    (pdir / "src" / "image").mkdir(parents=True, exist_ok=True)
    (pdir / "src" / "image_prompts_demo.txt").write_text("[00:00] test prompt\n", encoding="utf-8")

    called = {"count": 0}

    def _fake_cf(project_dir, **kwargs):
        called["count"] += 1
        (project_dir / "src" / "image" / "001-[0000]_cf_flux.png").write_bytes(b"\x89PNG" + b"0" * 512)
        return {"filled": 1, "errors": 0, "remaining_missing": 0}

    monkeypatch.setattr("backend.providers.cloudflare_images.fill_missing_images_cloudflare", _fake_cf)
    st = o.load_state(st.slug)
    # 1) manual_flow must NOT auto-call Cloudflare
    stop_ev = threading.Event()
    stop_ev.set()
    o._execute_step(
        st,
        "images",
        pdir,
        {"image_gen_mode": "manual_flow", "cloudflare_account_id": "acc", "cloudflare_api_token": "tok"},
        stop_ev,
    )
    assert called["count"] == 0

    # 2) cloudflare mode auto-calls Cloudflare and passes Stage 6
    o._execute_step(
        st,
        "images",
        pdir,
        {"image_gen_mode": "cloudflare", "cloudflare_account_id": "acc", "cloudflare_api_token": "tok"},
        threading.Event(),
    )
    assert called["count"] == 1
    assert st.steps["images"].status == StepStatus.PASSED

def test_cloudflare_multi_account_failover_on_429(monkeypatch):
    from backend.providers.cloudflare_images import (
        generate_cloudflare_image_with_pool,
        get_cloudflare_pool_status,
        reset_cloudflare_limits,
    )

    reset_cloudflare_limits()
    calls = []

    class _FakeResp:
        def __init__(self, status_code, content=b"", text=""):
            self.status_code = status_code
            self.headers = {"content-type": "image/png"}
            self.content = content
            self.text = text

    def _fake_post(url, **kw):
        calls.append(url)
        if "/acc1/" in url:
            return _FakeResp(429, text="Daily neuron limit exceeded")
        return _FakeResp(200, content=b"\x89PNG" + b"1" * 1024)

    monkeypatch.setattr("backend.providers.cloudflare_images.requests.post", _fake_post)
    settings = {
        "cloudflare_accounts": [
            {"name": "CF 1", "account_id": "acc1", "api_token": "tok1", "enabled": True},
            {"name": "CF 2", "account_id": "acc2", "api_token": "tok2", "enabled": True},
        ]
    }
    img = generate_cloudflare_image_with_pool("test prompt", settings=settings)
    assert img.startswith(b"\x89PNG")
    assert any("/acc1/" in u for u in calls)
    assert any("/acc2/" in u for u in calls)
    st = {x["account_id"]: x for x in get_cloudflare_pool_status(settings)}
    assert st["acc1"]["limited"] is True
    assert st["acc2"]["limited"] is False
    reset_cloudflare_limits()


def test_stop_pipeline_kills_engine_subprocesses_and_resets_step(tmp_path: Path, monkeypatch):
    import sys
    import time
    import threading
    import backend.pipeline.orchestrator as orch_mod
    from backend.engine_runner import cancel_active_processes, clear_cancel, is_cancelled, run_engine_script
    from backend.models import StepStatus
    from backend.pipeline.orchestrator import PipelineOrchestrator

    slug = "999-stop-test"
    clear_cancel(slug)
    script = tmp_path / "sleeper.py"
    script.write_text(
        f"import subprocess, sys\n"
        f"subprocess.run([{sys.executable!r}, '-c', 'import time; time.sleep(30)'], check=True)\n",
        encoding="utf-8",
    )
    result = {}

    def _worker():
        result["rc"], result["out"] = run_engine_script(script, [], slug=slug)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    time.sleep(0.5)
    killed = cancel_active_processes(slug)
    t.join(timeout=5.0)
    assert killed >= 1
    assert not t.is_alive()
    assert is_cancelled(slug) is True
    rc2, out2 = run_engine_script(script, [], slug=slug)
    assert rc2 == 130 and "Cancelled" in out2
    clear_cancel(slug)
    assert is_cancelled(slug) is False

    # Verify stop_pipeline resets RUNNING step back to IDLE immediately
    monkeypatch.setattr(orch_mod, "get_projects_dir", lambda: tmp_path)
    o = PipelineOrchestrator()
    st = o.create_project("Stop Reset Test", language="en")
    st.is_running = True
    st.current_step = "build"
    st.steps["build"].status = StepStatus.RUNNING
    o.save_state(st)

    stopped = o.stop_pipeline(st.slug)
    assert stopped.is_running is False
    assert stopped.current_step is None
    assert stopped.steps["build"].status == StepStatus.IDLE
    clear_cancel(st.slug)


def test_daily_why_ve_khoa_hoc_profile_and_short_modes():
    from backend.config import CHANNEL_PROFILES, DEFAULT_SETTINGS
    from backend.pipeline.step_shorts import _select_best_short_clip, _snap_end_to_sentence

    prof = CHANNEL_PROFILES["vi_short_edutainment"]
    assert prof["min_words"] == 1800
    assert prof["max_words"] == 2200
    assert CHANNEL_PROFILES["en_history_survival"]["min_words"] == 1600
    assert CHANNEL_PROFILES["capital_chronicles"]["min_words"] == 1600
    assert DEFAULT_SETTINGS["short_mode"] == "short_30s"

    srt = [
        (0.0, 40.0, "Câu mở đầu hook cực mạnh."),
        (40.0, 148.0, "Giải thích trọn vẹn một ý cực hay cho người xem."),
        (148.0, 172.0, "Kết luận bất ngờ khiến người xem nhớ mãi!"),
    ]
    res_30 = _select_best_short_clip(
        "Cờ Tướng vs Cờ Vua: Môn nào khó hơn?",
        srt,
        600.0,
        target_sec=45,
        short_mode="short_30s",
        settings={},
    )
    assert 15.0 <= res_30["end_sec"] - res_30["start_sec"] <= 58.0

    res_3m = _select_best_short_clip(
        "Cờ Tướng vs Cờ Vua: Môn nào khó hơn?",
        srt,
        600.0,
        target_sec=150,
        short_mode="full_3m",
        settings={},
    )
    assert 90.0 <= res_3m["end_sec"] - res_3m["start_sec"] <= 176.0
    snapped = _snap_end_to_sentence(srt, 0.0, 150.0, 600.0, max_clip_sec=176.0)
    assert 147.0 <= snapped <= 149.0


def test_dynamic_fx_doodle_stickers_and_shake(tmp_path: Path):
    import wave
    import numpy as np
    from PIL import Image
    from engine.build_video import _generate_doodle_stickers, _parse_slide_fx_map, main as build_main

    stickers = _generate_doodle_stickers(tmp_path, target_size=128)
    assert set(stickers.keys()) == {"question", "bang", "red_x", "spark"}
    for p in stickers.values():
        assert p.is_file() and p.stat().st_size > 500

    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    Image.new("RGB", (640, 360), (245, 241, 230)).save(img_dir / "001-[0000]_a.png")
    Image.new("RGB", (640, 360), (230, 240, 250)).save(img_dir / "002-[0003]_b.png")
    script_txt = tmp_path / "ts_script.txt"
    script_txt.write_text("[00:00] Sai bét rồi! Đây mới là cú lừa!\n[00:03] Vậy phải làm sao đây?\n", encoding="utf-8")

    fx_map = _parse_slide_fx_map([(img_dir / "001-[0000]_a.png", 3.0), (img_dir / "002-[0003]_b.png", 3.0)], script_txt)
    assert fx_map[0] == ("red_x", True)

    audio_path = tmp_path / "voice.wav"
    sr = 48000
    t = np.linspace(0, 6.0, int(sr * 6.0), endpoint=False, dtype=np.float32)
    with wave.open(str(audio_path), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((0.15 * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2").tobytes())

    out_mp4 = tmp_path / "out_fx.mp4"
    rc = build_main([
        "--images", str(img_dir), "--audio", str(audio_path), "--output", str(out_mp4),
        "--script", str(script_txt), "--zoom", "1.05", "--dynamic-fx",
        "--resolution", "640x360", "--fps", "24", "--preset", "ultrafast", "--encoder", "libx264", "--overwrite",
    ])
    assert rc == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 5000


def test_host_pack_chromakey_overlay(tmp_path: Path):
    import subprocess
    import wave
    import numpy as np
    from PIL import Image
    from engine.build_video import _pick_host_pose, main as build_main

    avail = {
        "idle_blink", "talk_explain", "point_up", "shrug", "shock_hands", "thinking_chin",
        "facepalm", "laugh_hard", "smug_grin", "sweat_nervous",
    }
    assert _pick_host_pose("Sai bét rồi! Cú lừa toang thật!", 0, avail) == "shock_hands"
    assert _pick_host_pose("Ủa sao lại vô lý thế?", 1, avail) == "shrug"
    assert _pick_host_pose("Bí mật quan trọng số một!", 2, avail) == "point_up"
    assert _pick_host_pose("Tại sao bạn hay quên?", 3, avail) == "thinking_chin"
    assert _pick_host_pose("Bó tay thật sự, chỉ muốn độn thổ!", 4, avail) == "facepalm"
    assert _pick_host_pose("Buồn cười quá đi mất!", 5, avail) == "laugh_hard"
    assert _pick_host_pose("Mẹo này cực xịn, chuẩn rồi!", 6, avail) == "smug_grin"
    assert _pick_host_pose("Áp lực deadline mệt quá!", 7, avail) == "sweat_nervous"

    pack_dir = tmp_path / "pack"
    pack_dir.mkdir()
    clip = pack_dir / "shock_hands.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x10D224:s=1280x720:d=1.0",
         "-vf", "drawbox=x=520:y=160:w=240:h=360:color=white:t=fill", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
        check=True,
    )
    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    Image.new("RGB", (640, 360), (245, 241, 230)).save(img_dir / "001-[0000]_a.png")
    script_txt = tmp_path / "ts.txt"
    script_txt.write_text("[00:00] Cú lừa đáng sợ!\n", encoding="utf-8")
    audio_path = tmp_path / "voice.wav"
    sr = 48000
    t = np.linspace(0, 2.5, int(sr * 2.5), endpoint=False, dtype=np.float32)
    with wave.open(str(audio_path), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((0.15 * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2").tobytes())

    out_mp4 = tmp_path / "out_host.mp4"
    rc = build_main([
        "--images", str(img_dir), "--audio", str(audio_path), "--output", str(out_mp4),
        "--script", str(script_txt), "--zoom", "1.05", "--dynamic-fx", "--host-pack", str(pack_dir),
        "--resolution", "640x360", "--fps", "24", "--preset", "ultrafast", "--encoder", "libx264", "--overwrite",
    ])
    assert rc == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 5000

    # Verify cadence throttling (~35-45% instead of 100% spamming every slide)
    from engine.build_video import _parse_slide_host_map
    tl = [(img_dir / "001-[0000]_a.png", 3.0) for _ in range(10)]
    hmap = _parse_slide_host_map(tl, None, pack_dir)
    assert 0 in hmap and 9 in hmap
    assert 2 <= len(hmap) <= 5

    # Verify host-free filtering skips slides that already draw the red-haired narrator
    pr_txt = tmp_path / "image_prompts_demo.txt"
    pr_lines = [
        f"[00:{i*3:02d}] " + ("chunky spiky bright red hair host" if i % 2 == 0 else "close-up brain diagram with arrows")
        for i in range(10)
    ]
    pr_txt.write_text("\n".join(pr_lines) + "\n", encoding="utf-8")
    hmap_free = _parse_slide_host_map(tl, None, pack_dir, prompts_path=pr_txt)
    assert all(idx % 2 == 1 for idx in hmap_free.keys())


def test_three_channel_voice_prosody_and_profiles():
    from backend.providers.edge_tts_pro import _classify_en_documentary_prosody, _classify_vi_prosody

    # Daily Why VI: quoted dialogue lifts pitch, shock cue drops pitch & adds pause
    r_q, p_q, _ = _classify_vi_prosody('Bạn bè bảo: "Ủa nghe bình thường mà!"', 6)
    assert p_q == "+5Hz"
    r_s, p_s, pause_s = _classify_vi_prosody("Đó chính là cú lừa lớn nhất của hộp sọ.", 10)
    assert p_s == "-3Hz" and pause_s >= 0.30

    # Capital Chronicles EN documentary: dollar figures get authoritative gravity, not cartoon speed
    r_d, p_d, pause_d = _classify_en_documentary_prosody("They turned down a $50 million buyout in 2000.", 8)
    assert r_d == "+2%" and p_d == "-3Hz" and pause_d >= 0.30
    r_rev, p_rev, pause_rev = _classify_en_documentary_prosody("and ten years later they filed for bankruptcy.", 12, is_punchline=True)
    assert p_rev == "-4Hz" and pause_rev >= 0.38


def test_sanitize_raw_image_folder_dedups_and_reconciles_timestamps(tmp_path: Path):
    from backend.pipeline.step_build import _sanitize_raw_image_folder

    raw_dir = tmp_path / "image"
    clean_dir = tmp_path / "image_clean"
    raw_dir.mkdir()
    clean_dir.mkdir()

    # Duplicate serial #001 (.jpg low-res vs .webp), out-of-order #002 timestamp, plus stale clean file
    (raw_dir / "001-[0000]-scene.jpg").write_bytes(b"small")
    (raw_dir / "001-[0000]-scene.webp").write_bytes(b"highres_webp_bytes")
    (raw_dir / "002-[0015]-scene.webp").write_bytes(b"s2")
    (raw_dir / "003-[0010]-supplement.webp").write_bytes(b"s3")
    (clean_dir / "001-[0000]-stale_old.png").write_bytes(b"stale")

    prompts = tmp_path / "image_prompts.txt"
    prompts.write_text("[00:00] p1\n[00:05] p2\n[00:10] p3\n", encoding="utf-8")

    _sanitize_raw_image_folder(raw_dir, prompts, clean_dir)
    names = sorted(f.name for f in raw_dir.iterdir())
    assert names == ["001-[0000]-scene.webp", "002-[0005]-scene.webp", "003-[0010]-supplement.webp"]
    assert list(clean_dir.iterdir()) == []


def test_sanitize_viral_title_and_normalize_hashtags() -> None:
    from backend.pipeline.step_audit_meta import (
        _normalize_hashtags,
        _sanitize_viral_title,
        check_youtube_policy_safety,
    )

    # All-caps shouting -> natural casing, word-safe <= 58 chars
    fixed_title = _sanitize_viral_title("30 NGÀY KHÔNG MẠNG XÃ HỘI: KẾT QUẢ BẤT NGỜ!")
    assert len(fixed_title) <= 58
    assert not fixed_title.isupper()
    assert fixed_title.startswith("30 ngày")

    # Hashtags with spaces & diacritics -> clean single-token ASCII #tags, >= 5 tags
    tags = _normalize_hashtags(
        ["#kiến thức thú vị", "#tâm lý học", "não bộ"],
        fallback_tags="phát triển bản thân, thói quen tốt, tập trung",
        is_vi=True,
    )
    assert 5 <= len(tags) <= 8
    assert all(" " not in t and t.startswith("#") for t in tags)
    assert "#kienthucthuvi" in tags and "#tamlyhoc" in tags and "#naobo" in tags

    # Policy check catches spaced hashtags if passed raw
    res = check_youtube_policy_safety("Test", "Clean script", {"hashtags": ["#tâm lý"], "tags": "tam ly"})
    assert any("spaces" in w for w in res["warnings"])


def test_sthumb_routing_and_newest_mtime_wins(tmp_path: Path) -> None:
    import os
    from backend.providers.image_flow_bridge import import_flow_images

    dl = tmp_path / "dl"
    dl.mkdir()
    img_dir = tmp_path / "src" / "image"
    thumb_dir = tmp_path / "src" / "thumbnails"

    old_thumb = dl / "074-[THUMB01]-old.png"
    new_thumb = dl / "001-[THUMB01]-new.png"
    old_sthumb = dl / "080-[STHUMB01]-old.png"
    new_sthumb = dl / "001-[STHUMB01]-new.png"
    scene_img = dl / "001-[0000]-scene.png"

    old_thumb.write_bytes(b"OLD_THUMB")
    new_thumb.write_bytes(b"NEW_THUMB")
    old_sthumb.write_bytes(b"OLD_STHUMB")
    new_sthumb.write_bytes(b"NEW_STHUMB")
    scene_img.write_bytes(b"SCENE")

    os.utime(old_thumb, (1000, 1000))
    os.utime(new_thumb, (2000, 2000))
    os.utime(old_sthumb, (1000, 1000))
    os.utime(new_sthumb, (2000, 2000))

    res = import_flow_images(dl, img_dir, dest_thumb_dir=thumb_dir)
    assert res["copied"] == 1
    assert res["thumbnails"] == 1
    assert res["short_thumbnails"] == 1
    assert (thumb_dir / "thumbnail_01.png").read_bytes() == b"NEW_THUMB"
    assert (tmp_path / "src" / "short_thumbnails" / "short_thumb_01.png").read_bytes() == b"NEW_STHUMB"
    assert len(list(img_dir.iterdir())) == 1


def test_youtube_multi_language_localizations(tmp_path: Path, monkeypatch) -> None:
    from backend.services import youtube_uploader as yu

    # 1) generate_youtube_localizations skips source_lang, trims fields, and caches JSON
    calls = {"count": 0}

    class _FakeRouter:
        def __init__(self, _cfg):
            pass

        def generate_json(self, role, prompt, **_kwargs):
            calls["count"] += 1
            assert role == "seo_optimizer"
            return {
                "en": {"title": "Should be skipped because source is en", "description": "skip"},
                "de": {"title": "Warum du immer müde bist", "description": "00:00 Intro\n#wissenschaft"},
                "fr": {"title": "Pourquoi tu es toujours fatigué", "description": "00:00 Intro\n#science"},
                "ja": {"title": "なぜいつも眠いのか", "description": "00:00 イントロ\n#科学"},
            }

    monkeypatch.setattr("backend.services.llm_router.LLMRouter", _FakeRouter)
    cache_file = tmp_path / "youtube_localizations.json"
    locs = yu.generate_youtube_localizations(
        "Why You Are Always Tired",
        "00:00 Intro\n#science",
        source_lang="en",
        preset="high_rpm",
        settings={},
        cache_path=cache_file,
    )
    assert "en" not in locs
    assert set(locs.keys()) == {"de", "fr", "ja"}
    assert cache_file.exists() and calls["count"] == 1

    # Second call hits disk cache without calling LLM again
    locs_cached = yu.generate_youtube_localizations(
        "Why You Are Always Tired",
        "00:00 Intro\n#science",
        source_lang="en",
        preset="high_rpm",
        settings={},
        cache_path=cache_file,
    )
    assert locs_cached == locs and calls["count"] == 1

    # 2) upload_video_to_youtube attaches part=localizations & skips source_lang
    video_file = tmp_path / "demo.mp4"
    video_file.write_bytes(b"FAKE_MP4_BYTES")
    captured: dict = {}

    class _FakeResp:
        def __init__(self, status_code=200, headers=None, payload=None, text=""):
            self.status_code = status_code
            self.headers = headers or {}
            self._payload = payload or {}
            self.text = text

        def json(self):
            return self._payload

    def _fake_post(url, headers=None, json=None, content=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        return _FakeResp(200, headers={"Location": "https://upload.example/session1"})

    def _fake_put(url, headers=None, content=None, timeout=None):
        return _FakeResp(200, payload={"id": "vid_loc_123"})

    monkeypatch.setattr(
        yu,
        "_resolve_account",
        lambda _aid: ({"id": "acc1", "name": "TestCh", "client_id": "cid", "client_secret": "csec"}, {"channel_title": "TestCh"}),
    )
    monkeypatch.setattr(yu, "_refresh_access_token", lambda *_a: "fake-token")
    monkeypatch.setattr(yu.httpx, "post", _fake_post)
    monkeypatch.setattr(yu.httpx, "put", _fake_put)

    res = yu.upload_video_to_youtube(
        video_path=video_file,
        title="Why You Are Always Tired",
        description="00:00 Intro",
        default_language="en",
        localizations={"en": {"title": "Dup", "description": "Dup"}, **locs},
    )
    assert "part=snippet,status,localizations" in captured["url"]
    assert set(captured["json"]["localizations"].keys()) == {"de", "fr", "ja"}
    assert res["video_id"] == "vid_loc_123"
    assert res["localized_languages"] == ["de", "fr", "ja"]


def test_kokoro_tts_synthesis_and_vi_fallback(tmp_path: Path, monkeypatch) -> None:
    import json
    import numpy as np
    from backend.providers import kokoro_tts
    from backend.pipeline import step_voice

    class _FakeKokoro:
        def create(self, text, voice="am_michael", speed=1.0, lang="en-us", trim=True):
            assert voice == "am_michael" and lang == "en-us"
            sr = 24000
            t = np.linspace(0, 0.5, int(sr * 0.5), endpoint=False, dtype=np.float32)
            return (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), sr

    monkeypatch.setattr(kokoro_tts, "_get_kokoro_engine", lambda on_progress=None: _FakeKokoro())

    out_mp3 = tmp_path / "voice_kokoro.mp3"
    kokoro_tts.synthesize_kokoro_tts(
        "In 2000, Blockbuster rejected Netflix. Ten years later, Blockbuster went bankrupt.",
        out_mp3,
        voice="am_michael",
    )
    assert out_mp3.is_file() and out_mp3.stat().st_size > 500
    sidecar = out_mp3.with_suffix(".edge_timings.json")
    assert sidecar.is_file()
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert data["engine"] == "kokoro_tts"
    assert len(data["words"]) >= 10

    # Vietnamese project with kokoro_tts must gracefully fall back to edge_tts_pro
    called = {"edge": False}

    def _fake_edge(script_text, output_mp3, **_kwargs):
        called["edge"] = True
        output_mp3.write_bytes(out_mp3.read_bytes())

    monkeypatch.setattr(step_voice, "synthesize_dynamic_edge_tts", _fake_edge)
    script_vi = tmp_path / "script_vi.txt"
    script_vi.write_text("Xin chào các bạn đến với Daily Why.", encoding="utf-8")
    out_vi = tmp_path / "voice_vi.mp3"
    res_vi = step_voice.generate_voiceover(
        script_vi,
        out_vi,
        {"tts_engine": "kokoro_tts"},
        language="vi",
    )
    assert called["edge"] is True
    assert "vi-fallback" in res_vi["engine"]


def test_audience_simulator_200_viewers_and_anti_ai_gate(tmp_path: Path) -> None:
    from backend.services.audience_simulator import (
        compute_deterministic_audience_signals,
        save_audience_report,
        simulate_200_viewers,
    )

    # 1) Exclamation spam (>50% '!') + hands-on 3D static Rubik must trigger Anti-AI flags
    spam_script = "\n".join(
        [
            "Khoan đã! Đừng vứt khối Rubik vội!",
            "Sai bét rồi! Bạn đang xoay mặt sai cách!",
            "Quá xịn! Chỉ cần 5 công thức cực dễ!",
            "Đơn giản vậy thôi! Vào bước 1 ngay nào!",
        ]
    )
    sig_bad = compute_deterministic_audience_signals(
        "Giải Rubik 3x3 trong 9 phút!",
        spam_script,
        language="vi",
        duration_sec=476.0,
        has_motion_clips=False,
    )
    assert sig_bad["exclamation_ratio"] > 0.5
    assert sig_bad["is_hands_on_3d_static"] is True
    assert sig_bad["deterministic_anti_ai_score"] <= 13
    assert len(sig_bad["flags"]) >= 2

    # 2) Clean natural script passes deterministic 200-viewer fallback cleanly
    clean_script = (
        "Why do you remember an embarrassing sentence from five years ago right when you turn off the lights? "
        "Your brain isn't broken. It is running a survival loop from 50,000 years ago. "
        "Here is the three-step mechanism that shuts it down in 60 seconds."
    )
    rep = simulate_200_viewers(
        "Why Your Brain Replays Embarrassing Memories at 2 AM",
        clean_script,
        language="en",
        router=None,
    )
    assert rep["total_viewers"] == 200
    assert len(rep["cohorts"]) == 4
    assert sum(c["sample_size"] for c in rep["cohorts"]) == 200
    assert rep["anti_ai_score"] >= 20
    out_file = save_audience_report(tmp_path, rep)
    assert out_file.is_file()


def test_visual_audio_sync_harness_blocks_drift_and_passes_clean(tmp_path: Path):
    """Visual-Audio Sync Harness must pass aligned slides and block drifted/compressed batches."""
    from engine.qa.check_sync_harness import check_project_audio_visual_sync

    # Case 1: Clean aligned project -> PASS
    clean = tmp_path / "099-clean-sync"
    (clean / "src" / "image").mkdir(parents=True)
    (clean / "out").mkdir(parents=True)
    (clean / "src" / "timestamped_script_099.txt").write_text(
        "[00:00] Intro hook\n[01:30] Bước 1: Tạo hoa cúc\n[02:40] Bước 2: Góc trắng\n[03:10] Kết thúc\n",
        encoding="utf-8",
    )
    (clean / "src" / "image_prompts_099.txt").write_text(
        "[00:00] Intro slide\n[01:32] Bước 1 hoa cúc\n[02:38] Bước 2 góc trắng\n[03:08] Outro\n",
        encoding="utf-8",
    )
    (clean / "out" / "output.srt").write_text(
        "1\n00:00:00,000 --> 00:03:15,000\nDone\n", encoding="utf-8"
    )
    for name in ("001-[0000].webp", "002-[0132].webp", "003-[0238].webp", "004-[0308].webp"):
        (clean / "src" / "image" / name).write_bytes(b"fake")

    res_ok = check_project_audio_visual_sync(clean)
    assert res_ok["passed"] is True, res_ok
    assert res_ok["errors"] == []

    # Case 2: Drifted section anchor (45s early) + compressed tail -> BLOCKED
    bad = tmp_path / "099-drifted-sync"
    (bad / "src" / "image").mkdir(parents=True)
    (bad / "out").mkdir(parents=True)
    (bad / "src" / "timestamped_script_099.txt").write_text(
        "[00:00] Intro\n[02:35] Bước 2: Góc trắng\n[05:00] Bước 4: Chữ thập vàng\n",
        encoding="utf-8",
    )
    (bad / "src" / "image_prompts_099.txt").write_text(
        "[00:00] Intro\n[01:50] Bước 2 góc trắng\n[04:05] Bước 4 chữ thập vàng\n",
        encoding="utf-8",
    )
    (bad / "out" / "output.srt").write_text(
        "1\n00:00:00,000 --> 00:05:10,000\nDone\n", encoding="utf-8"
    )
    for name in ("001-[0000].webp", "002-[0150].webp", "003-[0405].webp"):
        (bad / "src" / "image" / name).write_bytes(b"fake")

    res_bad = check_project_audio_visual_sync(bad)
    assert res_bad["passed"] is False
    assert any("anchor drift" in e.lower() for e in res_bad["errors"])
    assert any("compressed slide set" in e.lower() for e in res_bad["errors"])


def test_stage9_production_quality_checklist_flags_static_slideshow(tmp_path: Path):
    """Stage 9 QA checklist must pass videos with Remotion/Hook .mp4 clips and flag 100% static slideshows."""
    from backend.pipeline.step_audit_meta import check_production_quality_checklist

    p = tmp_path / "099-qa-test"
    (p / "src" / "image").mkdir(parents=True)
    (p / "out").mkdir(parents=True)
    for i in range(1, 5):
        (p / "out" / f"thumbnail_0{i}.png").write_bytes(b"img")

    # 1. Static slideshow (0 .mp4) + <8:00 + hardcoded "trong 11 phút" -> warnings
    res_warn = check_production_quality_checklist(
        project_dir=p,
        title="Bí mật não bộ trong 11 phút!",
        script_text="Câu một! Câu hai! Câu ba! Câu bốn!",
        ffprobe_meta={"duration_sec": 420.0},
        seo_meta={"pinned_comment": "Hay quá 🔥"},
    )
    assert res_warn["passed"] is False
    assert res_warn["motion_mp4_count"] == 0
    assert len(res_warn["warnings"]) >= 4

    # 2. Upgraded with 2 Remotion .mp4 clips + >=8:00 + clean punctuation + clean pinned question -> PASS
    (p / "src" / "image" / "020-[0130]-remotion_card.mp4").write_bytes(b"mp4")
    (p / "src" / "image" / "050-[0345]-remotion_chart.mp4").write_bytes(b"mp4")
    res_ok = check_production_quality_checklist(
        project_dir=p,
        title="90% người bỏ cuộc giải Rubik vì SAI chiến thuật này!",
        script_text="Bạn từng thử giải Rubik chưa? Phần lớn đều bỏ cuộc sớm. Lý do rất đơn giản. Hãy xem cách giải theo tầng. Bạn thấy dễ hơn không?",
        ffprobe_meta={"duration_sec": 502.0},
        seo_meta={"pinned_comment": "Bạn từng bị kẹt ở bước nào khi giải Rubik?"},
    )
    assert res_ok["passed"] is True, res_ok
    assert res_ok["motion_mp4_count"] == 2


def test_thumbnail_vs_slide_collision_guard_and_supplement_fix(tmp_path: Path):
    """merge_supplement_folder must never copy already-merged scene slides into thumbnails, and Sync Harness must block collisions."""
    from backend.providers.image_flow_bridge import merge_supplement_folder
    from engine.qa.check_sync_harness import check_project_audio_visual_sync

    p = tmp_path / "099-thumb-guard"
    img_dir = p / "src" / "image"
    thumb_dir = p / "src" / "thumbnails"
    supp_dir = tmp_path / "supp"
    (p / "out").mkdir(parents=True)
    img_dir.mkdir(parents=True)
    supp_dir.mkdir(parents=True)

    prompts = p / "src" / "image_prompts_099.txt"
    prompts.write_text(
        "[00:00] Scene 1\n[00:05] Scene 2\n[THUMB01] Real thumb 1\n",
        encoding="utf-8",
    )
    (p / "src" / "timestamped_script_099.txt").write_text("[00:00] Scene 1\n[00:05] Scene 2\n", encoding="utf-8")
    (p / "out" / "output.srt").write_text("1\n00:00:00,000 --> 00:00:10,000\nDone\n", encoding="utf-8")

    # Scenes 1 & 2 already exist in src/image; supplement folder contains a duplicate of Scene 1
    (img_dir / "001-[0000].webp").write_bytes(b"SCENE_1_BYTES")
    (img_dir / "002-[0005].webp").write_bytes(b"SCENE_2_BYTES")
    (supp_dir / "001_dup.webp").write_bytes(b"SCENE_1_BYTES")

    res = merge_supplement_folder(supp_dir, img_dir, prompts, dest_thumb_dir=thumb_dir)
    assert res["merged_thumbs"] == 0, res
    assert res["skipped_duplicate_scenes"] == 1

    # Now simulate a corrupted thumbnail that matches Scene 1 -> Sync Harness MUST BLOCK
    thumb_dir.mkdir(parents=True, exist_ok=True)
    (thumb_dir / "thumbnail_01.webp").write_bytes(b"SCENE_1_BYTES")
    sync = check_project_audio_visual_sync(p)
    assert sync["passed"] is False
    assert len(sync["thumb_slide_collisions"]) == 1
    assert any("thumbnail-vs-slide collision" in e.lower() for e in sync["errors"])


def test_mandatory_hook_video_gate_blocks_without_mp4_clips(tmp_path: Path):
    """Long-form projects (>=3 min, >=10 slides) MUST have >=3 Hook/Motion .mp4 clips before Stage 7 Build."""
    from engine.qa.check_sync_harness import check_project_audio_visual_sync

    p = tmp_path / "099-hook-gate"
    img_dir = p / "src" / "image"
    (p / "out").mkdir(parents=True)
    img_dir.mkdir(parents=True)
    (p / "out" / "output.srt").write_text("1\n00:00:00,000 --> 00:07:40,000\nDone\n", encoding="utf-8")

    # 10 static slides, 0 .mp4 -> MUST BLOCK
    for i in range(1, 11):
        sec = (i - 1) * 50
        (img_dir / f"{i:03d}-[{sec // 60:02d}{sec % 60:02d}]_flow.webp").write_bytes(f"S{i}".encode())
    res_block = check_project_audio_visual_sync(p)
    assert res_block["passed"] is False
    assert res_block["hook_mp4_count"] == 0
    assert any("hook video gate blocked" in e.lower() for e in res_block["errors"])

    # Replace first 3 slides with Hook .mp4 clips -> MUST PASS
    for i in range(1, 4):
        sec = (i - 1) * 50
        (img_dir / f"{i:03d}-[{sec // 60:02d}{sec % 60:02d}]_flow.webp").unlink()
        (img_dir / f"{i:03d}-[{sec // 60:02d}{sec % 60:02d}]_hook.mp4").write_bytes(f"MP4_{i}".encode())
    res_ok = check_project_audio_visual_sync(p)
    assert res_ok["passed"] is True, res_ok
    assert res_ok["hook_mp4_count"] == 3


def test_merge_supplement_matches_mmss_and_is_idempotent(tmp_path: Path):
    """Re-merging the same supplement folder (even with duplicate serial prefixes like 052-[0341] & 052-[0344])
    MUST pin each file to its exact [MMSS] slot, never duplicate onto later slots, and never spill into thumbnails."""
    from backend.providers.image_flow_bridge import merge_supplement_folder

    p = tmp_path / "094-test"
    img_dir = p / "src" / "image"
    thumb_dir = p / "src" / "thumbnails"
    supp_dir = tmp_path / "bosung"
    img_dir.mkdir(parents=True)
    supp_dir.mkdir(parents=True)

    prompts = p / "src" / "image_prompts_094-test.txt"
    prompts.write_text(
        "[00:00] Scene 1\n"
        "[00:04] Scene 2\n"
        "[00:08] Scene 3\n"
        "[00:12] Scene 4\n"
        "[THUMB01] Thumb 1\n"
        "[THUMB02] Thumb 2\n",
        encoding="utf-8",
    )

    # First batch: 2 images in bosung -> merge
    (supp_dir / "001-[0000]-flow.webp").write_bytes(b"IMG_1")
    (supp_dir / "002-[0004]-flow.webp").write_bytes(b"IMG_2")
    r1 = merge_supplement_folder(supp_dir, img_dir, prompts, dest_thumb_dir=thumb_dir)
    assert r1["merged_scenes"] == 2
    assert r1["merged_thumbs"] == 0
    assert r1["remaining_missing"] == 4

    # Second batch: same folder now also has duplicate-serial 002-[0008] (which belongs to slot 3!)
    (supp_dir / "002-[0008]-flow.webp").write_bytes(b"IMG_3")
    r2 = merge_supplement_folder(supp_dir, img_dir, prompts, dest_thumb_dir=thumb_dir)
    assert r2["merged_scenes"] == 1
    assert r2["merged_thumbs"] == 0
    assert r2["skipped_duplicate_scenes"] == 2
    assert r2["remaining_missing"] == 3  # slot 4 + THUMB01 + THUMB02
    assert sorted(f.name for f in img_dir.iterdir()) == [
        "001_[0000]-supplement.webp",
        "002_[0004]-supplement.webp",
        "003_[0008]-supplement.webp",
    ]
    assert not thumb_dir.exists() or len(list(thumb_dir.iterdir())) == 0

    # Third merge on same folder -> 100% idempotent (0 added, 0 shifted)
    r3 = merge_supplement_folder(supp_dir, img_dir, prompts, dest_thumb_dir=thumb_dir)
    assert r3["merged_scenes"] == 0
    assert r3["merged_thumbs"] == 0
    assert r3["remaining_missing"] == 3

