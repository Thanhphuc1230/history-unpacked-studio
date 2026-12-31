"""GitHub-Actions-style Pipeline Orchestrator with persistence, WebSocket broadcast, and Flow Watcher."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.config import (
    DEFAULT_MASTER_PROMPT_PATH,
    get_channel_profile,
    get_projects_dir,
    list_prompt_profiles,
    load_settings,
    record_completed_topic,
)
from backend.models import PIPELINE_STEPS, ProjectState, StepState, StepStatus
from backend.pipeline.step_align import run_local_whisper_alignment
from backend.pipeline.step_audit_meta import run_youtube_auditor_and_seo
from backend.pipeline.step_build import run_build_pipeline, verify_ffprobe_metadata
from backend.pipeline.step_prompts import generate_all_image_prompts
from backend.pipeline.step_script import generate_optimized_script, run_gate1_script_critic
from backend.pipeline.step_script_qa import run_script_qa_gate
from backend.pipeline.step_shorts import generate_promo_short, generate_tiktok_full_video
from backend.pipeline.step_topics import slugify_topic
from backend.pipeline.step_voice import generate_voiceover
from backend.providers.image_flow_bridge import (
    analyze_missing_images,
    export_image_flow_queue,
    import_flow_images,
    parse_prompt_file,
    scan_flow_folder,
)

STEP_ORDER = [s["id"] for s in PIPELINE_STEPS]


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _default_steps() -> dict[str, StepState]:
    return {s["id"]: StepState(id=s["id"], name=s["name"]) for s in PIPELINE_STEPS}


class PipelineOrchestrator:
    """Manages project state, background pipeline execution, and live WebSocket broadcasts."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active_threads: dict[str, threading.Thread] = {}
        self._stop_flags: dict[str, threading.Event] = {}
        self._ws_clients: set[Any] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def register_ws(self, ws: Any) -> None:
        self._ws_clients.add(ws)

    def unregister_ws(self, ws: Any) -> None:
        self._ws_clients.discard(ws)

    def _broadcast(self, event: dict[str, Any]) -> None:
        if not self._loop or not self._ws_clients:
            return
        payload = json.dumps(event, ensure_ascii=False)
        for ws in list(self._ws_clients):
            try:
                asyncio.run_coroutine_threadsafe(ws.send_text(payload), self._loop)
            except Exception:
                self._ws_clients.discard(ws)

    def project_dir(self, slug: str) -> Path:
        return get_projects_dir() / slug

    def state_path(self, slug: str) -> Path:
        return self.project_dir(slug) / "pipeline_state.json"

    def _infer_existing_project(self, slug: str) -> ProjectState:
        """Bootstrap pipeline_state.json for projects that already exist on disk."""
        pdir = self.project_dir(slug)
        src = pdir / "src"
        out = pdir / "out"
        now = _now_iso()
        steps = _default_steps()

        steps["topics"].status = StepStatus.PASSED
        steps["topics"].message = "Imported existing workspace project"

        if list(src.glob("script*.txt")):
            steps["script"].status = StepStatus.PASSED
        if (out / "script_qa.json").exists():
            try:
                sqa = json.loads((out / "script_qa.json").read_text(encoding="utf-8"))
                steps["script_qa"].metrics = sqa
                steps["script_qa"].status = StepStatus.PASSED if sqa.get("passed", True) else StepStatus.NEEDS_POLISH
                steps["script_qa"].message = f"{sqa.get('total_score', 0)}/100"
            except Exception:
                steps["script_qa"].status = StepStatus.PASSED
        if list(src.glob("*.mp3")):
            steps["voice"].status = StepStatus.PASSED
        if list(src.glob("timestamped_script*.txt")) or (out / "output.srt").exists():
            steps["align"].status = StepStatus.PASSED
        if list(src.glob("image_prompts*.txt")):
            steps["prompts"].status = StepStatus.PASSED
        prompts_files = list(src.glob("image_prompts*.txt"))
        expected = len(parse_prompt_file(prompts_files[0])) if prompts_files else 0
        img_dir = src / "image"
        img_count = len(scan_flow_folder(img_dir)) if img_dir.is_dir() else 0
        if img_count > 0 and (expected == 0 or img_count >= expected):
            steps["images"].status = StepStatus.PASSED
            steps["images"].metrics = {"image_count": img_count, "expected": expected or img_count}
        elif steps["prompts"].status == StepStatus.PASSED:
            steps["images"].status = StepStatus.WAITING_FLOW
            steps["images"].message = f"Waiting for Google Flow ({img_count}/{expected or '?'} images)"
            steps["images"].metrics = {"image_count": img_count, "expected": expected}
        if (out / "output.mp4").exists():
            steps["build"].status = StepStatus.PASSED
        if (out / "short_promo.mp4").exists():
            steps["shorts"].status = StepStatus.PASSED
        if (out / "youtube_metadata.json").exists():
            steps["audit_meta"].status = StepStatus.PASSED

        # Auto-detect Vietnamese vs English from script content
        detected_lang = "en"
        script_files = list(src.glob("script*.txt"))
        if script_files:
            sample_txt = script_files[0].read_text(encoding="utf-8", errors="ignore")[:1500]
            if any(ch in sample_txt for ch in "ăâđêôơưĂÂĐÊÔƠƯ"):
                detected_lang = "vi"

        mp_id = "everyday_education_vi_default" if detected_lang == "vi" else "ancient_humans_default"
        matched_mp = next((p.get("content", "") for p in list_prompt_profiles() if p.get("id") == mp_id), "")
        default_mp = matched_mp or (
            DEFAULT_MASTER_PROMPT_PATH.read_text(encoding="utf-8")
            if DEFAULT_MASTER_PROMPT_PATH.exists()
            else ""
        )
        title = ""
        ym_file = out / "youtube_metadata.json"
        if ym_file.exists():
            try:
                ym_data = json.loads(ym_file.read_text(encoding="utf-8"))
                title = str(ym_data.get("recommended_title") or "").strip()
            except Exception:
                pass
        if not title:
            clean_slug = re.sub(r"^\d+[-_]+", "", slug)
            title = clean_slug.replace("_", " ").replace("-", " ").strip().title() or slug
        state = ProjectState(
            slug=slug,
            title=title,
            master_prompt_id=mp_id,
            master_prompt_text=default_mp,
            language=detected_lang,
            flow_folder_name=slug,
            created_at=now,
            updated_at=now,
            steps=steps,
        )
        self.save_state(state)
        return state

    def load_state(self, slug: str) -> ProjectState:
        with self._lock:
            sp = self.state_path(slug)
            if sp.exists():
                try:
                    raw = sp.read_text(encoding="utf-8").strip()
                    if not raw:
                        raise ValueError("Empty pipeline_state.json")
                    data = json.loads(raw)
                    state = ProjectState.model_validate(data)
                    # Ensure all step keys exist
                    for s in PIPELINE_STEPS:
                        if s["id"] not in state.steps:
                            state.steps[s["id"]] = StepState(id=s["id"], name=s["name"])
                    # Clear stale running flag if no thread is active
                    t = self._active_threads.get(slug)
                    if state.is_running and (t is None or not t.is_alive()):
                        state.is_running = False
                        state.current_step = None
                    # Always keep default master prompt synced with latest bundled version
                    if state.master_prompt_id == "ancient_humans_default" and DEFAULT_MASTER_PROMPT_PATH.exists():
                        state.master_prompt_text = DEFAULT_MASTER_PROMPT_PATH.read_text(encoding="utf-8")
                    return state
                except Exception:
                    # Auto-recover from truncated/corrupt pipeline_state.json instead of hiding project
                    return self._infer_existing_project(slug)
            if self.project_dir(slug).is_dir():
                return self._infer_existing_project(slug)
            raise FileNotFoundError(f"Project '{slug}' not found.")

    def save_state(self, state: ProjectState) -> None:
        with self._lock:
            state.updated_at = _now_iso()
            sp = self.state_path(state.slug)
            sp.parent.mkdir(parents=True, exist_ok=True)
            tmp = sp.with_suffix(".json.tmp")
            payload = state.model_dump_json(indent=2)
            tmp.write_text(payload, encoding="utf-8")
            last_err: Exception | None = None
            for attempt in range(8):
                try:
                    tmp.replace(sp)
                    last_err = None
                    break
                except PermissionError as exc:
                    last_err = exc
                    time.sleep(0.05 * (attempt + 1))
            if last_err is not None:
                try:
                    sp.write_text(payload, encoding="utf-8")
                    tmp.unlink(missing_ok=True)
                except PermissionError:
                    raise last_err
        self._broadcast({"type": "state", "slug": state.slug, "state": state.model_dump()})

    def _next_project_number(self) -> int:
        """Return next sequential 1-based project number based on existing folders in projects_dir."""
        projects_dir = get_projects_dir()
        max_num = 0
        dir_count = 0
        for entry in projects_dir.iterdir():
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            dir_count += 1
            m = re.match(r"^(\d+)[-_]", entry.name)
            if m:
                max_num = max(max_num, int(m.group(1)))
        return max(max_num, dir_count) + 1

    def list_projects(self) -> list[dict[str, Any]]:
        projects_dir = get_projects_dir()
        items: list[dict[str, Any]] = []
        for entry in sorted(projects_dir.iterdir()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            try:
                st = self.load_state(entry.name)
                passed = sum(1 for s in st.steps.values() if s.status == StepStatus.PASSED)
                m = re.match(r"^(\d+)[-_]", st.slug)
                seq_num = int(m.group(1)) if m else None
                img_step = st.steps.get("images")
                is_waiting_flow = bool(img_step and img_step.status == StepStatus.WAITING_FLOW)
                has_failed = any(s.status == StepStatus.FAILED for s in st.steps.values())
                eff_status = (st.project_status or "").strip()
                if not eff_status:
                    if st.uploaded_to_youtube:
                        eff_status = "approved"
                    elif has_failed:
                        eff_status = "cancelled"
                    elif st.is_running:
                        eff_status = "in_progress"
                    elif is_waiting_flow:
                        eff_status = "pending"
                    elif passed >= len(PIPELINE_STEPS):
                        eff_status = "in_review"
                    elif passed > 1:
                        eff_status = "in_progress"
                    else:
                        eff_status = "not_started"
                items.append(
                    {
                        "slug": st.slug,
                        "title": st.title,
                        "number": seq_num,
                        "number_label": f"#{seq_num:03d}" if seq_num is not None else "",
                        "updated_at": st.updated_at,
                        "is_running": st.is_running,
                        "waiting_flow": is_waiting_flow,
                        "current_step": st.current_step,
                        "uploaded_to_youtube": st.uploaded_to_youtube,
                        "project_status": eff_status,
                        "category": st.category or "",
                        "language": st.language or "en",
                        "publish_checklist": st.publish_checklist,
                        "passed_steps": passed,
                        "total_steps": len(PIPELINE_STEPS),
                    }
                )
            except Exception:
                continue
        items.sort(key=lambda x: (x["updated_at"], x["number"] or 0), reverse=True)
        return items

    def create_project(
        self,
        title: str,
        *,
        slug: str | None = None,
        master_prompt_id: str = "ancient_humans_default",
        master_prompt_text: str = "",
        channel_profile: str | None = None,
        visual_style: str = "2d_doodle",
        category: str = "",
        language: str = "en",
        tts_engine: str | None = None,
        voice_name: str | None = None,
        custom_script: str | None = None,
        pause_after_script: bool = False,
        generate_tiktok: bool = False,
    ) -> ProjectState:
        eff_profile = get_channel_profile(channel_profile, language)["id"]
        base_slug = slugify_topic(slug or title)
        if re.match(r"^\d{2,}-", base_slug):
            final_slug = base_slug
        else:
            next_num = self._next_project_number()
            final_slug = f"{next_num:03d}-{base_slug}"
        pdir = self.project_dir(final_slug)
        (pdir / "src" / "image").mkdir(parents=True, exist_ok=True)
        (pdir / "out").mkdir(parents=True, exist_ok=True)

        if not master_prompt_text:
            matched = next(
                (p.get("content", "") for p in list_prompt_profiles() if p.get("id") == master_prompt_id),
                "",
            )
            if matched:
                master_prompt_text = matched
            elif DEFAULT_MASTER_PROMPT_PATH.exists():
                master_prompt_text = DEFAULT_MASTER_PROMPT_PATH.read_text(encoding="utf-8")

        now = _now_iso()
        steps = _default_steps()
        steps["topics"].status = StepStatus.PASSED
        steps["topics"].progress = 100
        steps["topics"].finished_at = now
        steps["topics"].message = f"Selected topic: {title}"

        init_logs = [
            f"[{now}] Created project '{final_slug}' ({(language or 'en').upper()}"
            + (f", voice={voice_name}" if voice_name else "")
            + f") — {title.strip()}"
        ]

        cleaned_custom = (custom_script or "").strip()
        if cleaned_custom:
            script_path = pdir / "src" / f"script_{final_slug}.txt"
            script_path.write_text(cleaned_custom + "\n", encoding="utf-8")
            qa = run_gate1_script_critic(script_path, eff_profile)
            qa["imported_by_user"] = True
            steps["script"].status = StepStatus.PASSED
            steps["script"].progress = 100
            steps["script"].started_at = now
            steps["script"].finished_at = now
            steps["script"].duration_sec = 0.0
            steps["script"].metrics = qa
            steps["script"].message = f"{qa.get('word_count', len(cleaned_custom.split()))} words — Imported by user"
            init_logs.append(
                f"[{now}] [Stage 2] Imported custom user script ({qa.get('word_count', 0)} words) -> {script_path.name}"
            )

        state = ProjectState(
            slug=final_slug,
            title=title.strip(),
            master_prompt_id=master_prompt_id,
            master_prompt_text=master_prompt_text,
            channel_profile=eff_profile,
            visual_style=visual_style or "2d_doodle",
            category=(category or "").strip(),
            language=language or "en",
            tts_engine=tts_engine,
            voice_name=voice_name,
            pause_after_script=pause_after_script,
            generate_tiktok=generate_tiktok,
            flow_folder_name=final_slug,
            created_at=now,
            updated_at=now,
            steps=steps,
            logs=init_logs,
        )
        self.save_state(state)
        record_completed_topic(final_slug, title.strip(), status="in_progress")
        return state

    def _append_log(self, state: ProjectState, msg: str) -> None:
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
        with self._lock:
            state.logs.append(line)
            if len(state.logs) > 400:
                state.logs = state.logs[-400:]
        self._broadcast({"type": "log", "slug": state.slug, "line": line})

    def stop_pipeline(self, slug: str) -> ProjectState:
        from ..engine_runner import cancel_active_processes

        ev = self._stop_flags.get(slug)
        if ev:
            ev.set()
        killed = cancel_active_processes(slug)
        state = self.load_state(slug)
        state.is_running = False
        state.current_step = None
        for st in state.steps.values():
            if st.status == StepStatus.RUNNING:
                st.status = StepStatus.IDLE
                st.finished_at = _now_iso()
                st.message = "Stopped by user."
        note = f"Stop requested by user (terminated {killed} active process(es))." if killed > 0 else "Stop requested by user."
        self._append_log(state, note)
        self.save_state(state)
        return state

    def start_pipeline(
        self,
        slug: str,
        *,
        from_step: str | None = None,
        only_step: str | None = None,
    ) -> ProjectState:
        from ..engine_runner import clear_cancel

        with self._lock:
            existing = self._active_threads.get(slug)
            if existing and existing.is_alive():
                return self.load_state(slug)

            clear_cancel(slug)
            stop_ev = threading.Event()
            self._stop_flags[slug] = stop_ev
            state = self.load_state(slug)
            state.is_running = True
            self.save_state(state)

            t = threading.Thread(
                target=self._run_worker,
                args=(slug, from_step, only_step, stop_ev),
                daemon=True,
                name=f"pipeline-{slug}",
            )
            self._active_threads[slug] = t
            t.start()
            return state

    def _run_worker(
        self,
        slug: str,
        from_step: str | None,
        only_step: str | None,
        stop_ev: threading.Event,
    ) -> None:
        state = self.load_state(slug)
        settings = load_settings()
        pdir = self.project_dir(slug)

        if only_step:
            queue = [only_step] if only_step in STEP_ORDER else []
        else:
            start_idx = STEP_ORDER.index(from_step) if from_step in STEP_ORDER else 1
            queue = STEP_ORDER[start_idx:]

        try:
            idx = 0
            while idx < len(queue):
                if stop_ev.is_set():
                    break
                step_id = queue[idx]
                # Run Stage 8 (shorts) and Stage 9 (audit_meta) IN PARALLEL right after Stage 7!
                if (
                    step_id == "shorts"
                    and idx + 1 < len(queue)
                    and queue[idx + 1] == "audit_meta"
                    and not only_step
                ):
                    self._append_log(state, "Running Stage 8 (Short 9:16) & Stage 9 (QA & SEO) in parallel...")
                    with self._lock:
                        state.current_step = "shorts+audit_meta"
                    self.save_state(state)
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        f_short = pool.submit(self._execute_step, state, "shorts", pdir, settings, stop_ev, False)
                        f_audit = pool.submit(self._execute_step, state, "audit_meta", pdir, settings, stop_ev, False)
                        f_short.result()
                        f_audit.result()
                    idx += 2
                    continue

                self._execute_step(state, step_id, pdir, settings, stop_ev)
                if state.steps[step_id].status in (StepStatus.FAILED, StepStatus.NEEDS_POLISH):
                    break
                if step_id == "script_qa" and state.pause_after_script and not only_step:
                    self._append_log(state, "Paused after Stage 2.5 (Pause after Script enabled).")
                    break
                if state.steps[step_id].status == StepStatus.WAITING_FLOW and stop_ev.is_set():
                    break
                idx += 1

            # Render TikTok Full (9:16) LAST after YouTube Main, Short, and QA/SEO are all ready
            if (
                not stop_ev.is_set()
                and state.generate_tiktok
                and state.steps["audit_meta"].status == StepStatus.PASSED
                and (pdir / "out" / "output.mp4").exists()
                and not (pdir / "out" / "tiktok_full.mp4").exists()
            ):
                self._append_log(state, "YouTube Main, Short & QA/SEO ready — rendering TikTok Full (9:16) last...")
                try:
                    tt_res = generate_tiktok_full_video(
                        pdir,
                        state.title,
                        settings,
                        log=lambda m: self._append_log(state, m),
                    )
                    with self._lock:
                        sh_st = state.steps["shorts"]
                        sh_st.metrics["tiktok_path"] = tt_res["tiktok_path"]
                        sh_st.metrics["tiktok_duration_sec"] = tt_res["duration_sec"]
                        sh_st.metrics["tiktok_metadata"] = tt_res.get("tiktok_metadata")
                        if "+ TikTok Full" not in sh_st.message:
                            sh_st.message = f"{sh_st.message} + TikTok Full"
                    self.save_state(state)
                except Exception as exc:  # noqa: BLE001
                    self._append_log(state, f"[WARN] TikTok Full render failed (YouTube deliverables unaffected): {exc}")
        finally:
            if stop_ev.is_set():
                for st in state.steps.values():
                    if st.status == StepStatus.RUNNING:
                        st.status = StepStatus.IDLE
                        st.finished_at = _now_iso()
                        st.message = "Stopped by user."
            state.is_running = False
            state.current_step = None
            self.save_state(state)
            try:
                from ..config import get_projects_dir
                from ..services.sheets_sync import trigger_background_sync

                trigger_background_sync(get_projects_dir())
            except Exception:  # noqa: BLE001
                pass

    def _execute_step(
        self,
        state: ProjectState,
        step_id: str,
        pdir: Path,
        settings: dict[str, Any],
        stop_ev: threading.Event,
        set_current_step: bool = True,
    ) -> None:
        with self._lock:
            st = state.steps[step_id]
            st.status = StepStatus.RUNNING
            st.started_at = _now_iso()
            st.finished_at = None
            st.progress = 5
            st.message = "Running..."
            if set_current_step:
                state.current_step = step_id
        self.save_state(state)

        t0 = time.monotonic()
        src = pdir / "src"
        out = pdir / "out"
        src.mkdir(parents=True, exist_ok=True)
        out.mkdir(parents=True, exist_ok=True)

        def log_fn(msg: str) -> None:
            self._append_log(state, msg)

        def prog_fn(pct: int, msg: str) -> None:
            with self._lock:
                st.progress = max(0, min(100, int(pct)))
                st.message = msg
            self.save_state(state)

        try:
            if step_id == "topics":
                st.status = StepStatus.PASSED
                st.message = f"Topic: {state.title}"

            elif step_id == "script":
                script_path, qa = generate_optimized_script(
                    state.title,
                    state.slug,
                    state.master_prompt_text,
                    pdir,
                    settings=settings,
                    language=state.language,
                    channel_profile=state.channel_profile,
                    log=log_fn,
                    on_progress=prog_fn,
                )
                st.metrics = qa
                st.message = f"{qa.get('word_count', 0)} words — Gate 1 {'PASS' if qa.get('passed') else 'WARN'}"
                st.status = StepStatus.PASSED

            elif step_id == "script_qa":
                res = run_script_qa_gate(
                    pdir,
                    state.title,
                    settings=settings,
                    language=state.language,
                    channel_profile=state.channel_profile,
                    log=log_fn,
                    on_progress=prog_fn,
                )
                st.metrics = res
                st.progress = 100
                st.finished_at = _now_iso()
                st.duration_sec = round(time.monotonic() - t0, 1)
                st.message = f"{res['total_score']}/100 ({'Passed' if res['passed'] else 'Needs Polish'})"
                st.status = StepStatus.PASSED if res["passed"] else StepStatus.NEEDS_POLISH

            elif step_id == "voice":
                script_files = list(src.glob("script*.txt"))
                if not script_files:
                    raise FileNotFoundError("Script file not found. Run Stage 2 first.")
                speaker_voices = None
                eff_voice = state.voice_name
                sc_file = src / "series_scenes.json"
                sp_file = src / "speaker_voices.json"
                if sc_file.exists() or getattr(state, "visual_style", "2d_doodle") == "3d_animation":
                    from backend.services.character_voices import get_character_voice_map
                    s_name = ""
                    if sc_file.exists():
                        try:
                            s_name = str(json.loads(sc_file.read_text(encoding="utf-8")).get("series_name") or "")
                        except Exception:
                            s_name = ""
                    speaker_voices = get_character_voice_map(
                        s_name or state.category or "Hợp Đồng Bữa Sáng",
                        project_dir=pdir,
                        language=state.language,
                    )
                    if speaker_voices.get("__narrator__"):
                        eff_voice = speaker_voices["__narrator__"]
                elif sp_file.exists():
                    try:
                        sp_data = json.loads(sp_file.read_text(encoding="utf-8"))
                        if isinstance(sp_data, dict) and sp_data:
                            speaker_voices = {str(k): str(v) for k, v in sp_data.items() if k and v}
                            if speaker_voices.get("__narrator__"):
                                eff_voice = speaker_voices["__narrator__"]
                    except Exception:
                        speaker_voices = None
                res = generate_voiceover(
                    script_files[0],
                    src / "voice.mp3",
                    settings,
                    language=state.language,
                    channel_profile=state.channel_profile,
                    tts_engine_override=state.tts_engine,
                    voice_override=eff_voice,
                    speaker_voices=speaker_voices,
                    log=log_fn,
                    on_progress=prog_fn,
                )
                st.metrics = res
                st.message = f"{res['engine']} ({state.language.upper()}) — {res['duration_sec']}s"
                st.status = StepStatus.PASSED

            elif step_id == "align":
                script_files = list(src.glob("script*.txt"))
                audio_path = src / "voice.mp3"
                if not audio_path.exists():
                    mp3s = list(src.glob("*.mp3"))
                    if mp3s:
                        audio_path = mp3s[0]
                    else:
                        raise FileNotFoundError("voice.mp3 not found. Run Stage 3 first.")
                if not script_files:
                    raise FileNotFoundError("Script file not found.")
                res = run_local_whisper_alignment(
                    audio_path,
                    script_files[0],
                    src / f"timestamped_script_{state.slug}.txt",
                    out / "output.srt",
                    model_size=settings.get("whisper_model", "tiny.en"),
                    language=state.language,
                    device=settings.get("whisper_device", "auto"),
                    log=log_fn,
                    on_progress=prog_fn,
                )
                st.metrics = res
                st.message = f"{res['line_count']} synced beats + {state.language.upper()} SRT"
                st.status = StepStatus.PASSED

            elif step_id in {"prompts", "images", "build"} and (
                getattr(state, "visual_style", "2d_doodle") == "3d_animation" or (src / "series_scenes.json").exists()
            ):
                from backend.services.character_cast import validate_3d_cast_ready

                readiness = validate_3d_cast_ready(
                    pdir,
                    state.slug,
                    category=state.category,
                    language=state.language,
                )
                if not readiness["ready"]:
                    raise ValueError(readiness["summary"])

            if step_id == "prompts":
                ts_path = src / f"timestamped_script_{state.slug}.txt"
                if not ts_path.exists():
                    raise FileNotFoundError("Timestamped script not found. Run Stage 4 first.")
                res = generate_all_image_prompts(
                    ts_path,
                    state.master_prompt_text,
                    src / f"image_prompts_{state.slug}.txt",
                    settings=settings,
                    language=state.language,
                    visual_style=getattr(state, "visual_style", "2d_doodle") or "2d_doodle",
                    title=state.title,
                    log=log_fn,
                    on_progress=prog_fn,
                )
                st.metrics = res
                st.message = f"{res['prompt_count']} prompts ready for Google Flow"
                st.status = StepStatus.PASSED

            elif step_id == "images":
                prompts_files = list(src.glob("image_prompts*.txt"))
                prompts_path = prompts_files[0] if prompts_files else None
                expected = len(parse_prompt_file(prompts_path)) if prompts_path else 0
                img_dir = src / "image"
                thumb_dir = src / "thumbnails"
                img_dir.mkdir(parents=True, exist_ok=True)

                def _check_ready() -> tuple[bool, int, dict[str, Any]]:
                    imgs = scan_flow_folder(img_dir)
                    if not prompts_path or expected == 0:
                        return (len(imgs) > 0, len(imgs), {})
                    info = analyze_missing_images(prompts_path, img_dir, downloads_dir=None, thumb_dir=thumb_dir)
                    missing = int(info.get("missing_count") or 0)
                    # Also ensure scene count >= expected and no duplicate serials block Stage 7
                    ready = missing == 0 and len(imgs) >= expected
                    return (ready, len(imgs), info)

                is_ready, cur_cnt, miss_info = _check_ready()
                # Stage 6 image mode: "manual_flow" (default) | "cloudflare" (auto 8 threads)
                from backend.providers.cloudflare_images import fill_missing_images_cloudflare, has_cloudflare_account

                img_mode = str(settings.get("image_gen_mode") or "manual_flow").strip().lower()
                if not is_ready and prompts_path and img_mode == "cloudflare" and has_cloudflare_account(settings):
                    try:
                        log_fn(
                            "[Stage 6] Mode=cloudflare — auto-generating missing images in-app (8 threads)..."
                        )
                        st.message = "Auto-generating images in-app (Cloudflare FLUX pool)..."
                        self.save_state(state)
                        cf_res = fill_missing_images_cloudflare(
                            pdir,
                            downloads_dir=None,
                            settings=settings,
                            max_slots=250,
                            workers=8,
                            include_thumbnails=True,
                            slug=state.slug,
                        )
                        log_fn(
                            f"[Stage 6] Cloudflare FLUX generated {cf_res.get('filled', 0)} image(s) "
                            f"(errors={cf_res.get('errors', 0)}, remaining_missing={cf_res.get('remaining_missing', 0)})."
                        )
                        is_ready, cur_cnt, miss_info = _check_ready()
                    except Exception as cf_exc:  # noqa: BLE001
                        log_fn(f"[Stage 6] [WARN] Cloudflare auto-generation failed ({cf_exc}); falling back to Google Flow watch.")
                elif not is_ready and img_mode == "cloudflare" and not has_cloudflare_account(settings):
                    log_fn(
                        "[Stage 6] Mode=cloudflare selected but no Cloudflare AI accounts configured "
                        "(Settings → Cloudflare AI). Waiting for Google Flow (image_flow)..."
                    )
                elif not is_ready:
                    log_fn("[Stage 6] Mode=manual_flow — waiting for manual Google Flow images (or click 'Tạo ảnh trong App (8 luồng)').")

                if is_ready:
                    log_fn(f"[Stage 6] Found all {cur_cnt} images (0 missing). Continuing...")
                    st.metrics = {"synced": cur_cnt, "expected": expected or cur_cnt}
                    st.message = f"{cur_cnt} images ready"
                    st.status = StepStatus.PASSED
                else:
                    # Watch Downloads/<flow_folder_name>/ for image_flow auto-sync
                    dl_root = Path(settings.get("flow_downloads_dir") or (Path.home() / "Downloads"))
                    watch_dir = dl_root / (state.flow_folder_name or state.slug)
                    miss_cnt = int(miss_info.get("missing_count") or 0)
                    miss_rng = str(miss_info.get("missing_ranges") or "")
                    st.status = StepStatus.WAITING_FLOW
                    st.message = (
                        f"Missing {miss_cnt} image(s): {miss_rng} — waiting in {watch_dir.name}/"
                        if miss_cnt > 0 and cur_cnt > 0
                        else f"Waiting for image_flow (Nano Banana 2.1) -> {watch_dir.name}/ ({cur_cnt}/{expected or '?'})"
                    )
                    st.metrics = {
                        "watch_dir": str(watch_dir),
                        "synced": cur_cnt,
                        "expected": expected,
                        "missing_count": miss_cnt,
                        "missing_ranges": miss_rng,
                    }
                    log_fn(
                        f"[Stage 6] Ready for Google Flow! Drag & drop src/image_prompts_{state.slug}.txt into image_flow "
                        f"with folder '{watch_dir.name}'. Auto-watching {watch_dir}..."
                    )
                    self.save_state(state)

                    while not stop_ev.is_set():
                        if watch_dir.is_dir():
                            dl_imgs = scan_flow_folder(watch_dir)
                            if len(dl_imgs) > len(scan_flow_folder(img_dir)):
                                import_flow_images(watch_dir, img_dir, prompts_path)
                        is_ready, cur_count, miss_info = _check_ready()
                        miss_cnt = int(miss_info.get("missing_count") or 0)
                        miss_rng = str(miss_info.get("missing_ranges") or "")
                        st.metrics = {
                            "watch_dir": str(watch_dir),
                            "synced": cur_count,
                            "expected": expected,
                            "missing_count": miss_cnt,
                            "missing_ranges": miss_rng,
                        }
                        if expected > 0:
                            st.progress = min(99, int(cur_count * 100 / expected))
                            if miss_cnt > 0 and cur_count >= expected:
                                st.message = f"Missing {miss_cnt} image(s): {miss_rng} (check duplicates)"
                            else:
                                st.message = f"Synced {cur_count}/{expected} images from Google Flow..."
                        else:
                            st.message = f"Synced {cur_count} images..."
                        self.save_state(state)

                        if is_ready:
                            log_fn(f"[Stage 6] All {cur_count}/{expected} Flow images & thumbnails verified! Resuming pipeline...")
                            st.status = StepStatus.PASSED
                            st.message = f"Synced {cur_count}/{expected} Flow images"
                            break
                        time.sleep(3.0)

            elif step_id == "build":
                res = run_build_pipeline(
                    pdir,
                    state.slug,
                    language=state.language,
                    subtle_motion=bool(settings.get("subtle_motion", True)),
                    zoom_factor=float(settings.get("zoom_factor", 1.05)),
                    transitions=bool(settings.get("video_transitions", True)),
                    sfx=bool(settings.get("video_sfx", True)),
                    meme_sfx=bool(settings.get("video_meme_sfx", True)),
                    dynamic_fx=bool(settings.get("video_dynamic_fx", True)),
                    host_pack=str(settings.get("video_host_pack") or "daily_why"),
                    auto_bgm=bool(settings.get("auto_bgm", True)),
                    bgm_db=float(settings.get("bgm_db", -26.0)),
                    stop_event=stop_ev,
                    log=log_fn,
                    on_progress=prog_fn,
                )
                st.metrics = res
                ff = res["ffprobe"]
                st.message = f"{ff['resolution']} · {ff['color_space']} · {ff['integrated_lufs']} LUFS"
                st.status = StepStatus.PASSED

            elif step_id == "shorts":
                from backend.pipeline.step_shorts import build_native_vertical_short, export_native_short_prompts

                short1_imgs = pdir / "src" / "short_01_images"
                has_native_imgs = short1_imgs.is_dir() and any(
                    f.is_file() and f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm"}
                    for f in short1_imgs.iterdir()
                )
                if has_native_imgs:
                    res = build_native_vertical_short(
                        pdir, state.slug, settings, slot=1, log=log_fn, on_progress=prog_fn
                    )
                    st.metrics = res
                    st.message = f"Native 9:16 Full-Screen Short #1 ({res.get('duration_sec', 0)}s)"
                    st.status = StepStatus.PASSED
                else:
                    # Hard Rule: NEVER crop/letterbox 16:9 video into Shorts. Export auto-recommended Native 9:16 prompt packs.
                    plan = export_native_short_prompts(
                        pdir, state.slug, state.title, settings, short_count=0, log=log_fn
                    )
                    st.metrics = plan
                    st.message = (
                        f"Đề xuất {plan.get('short_count', 2)} Short 9:16 riêng — đã xuất prompt trong src/"
                    )
                    st.status = StepStatus.PASSED

            elif step_id == "audit_meta":
                ff_meta = state.steps["build"].metrics.get("ffprobe")
                if not ff_meta and (out / "output.mp4").exists():
                    ff_meta = verify_ffprobe_metadata(out / "output.mp4")
                res = run_youtube_auditor_and_seo(
                    pdir,
                    state.title,
                    state.master_prompt_text,
                    ff_meta or {},
                    settings,
                    language=state.language,
                    channel_profile=state.channel_profile,
                    visual_style=getattr(state, "visual_style", "2d_doodle"),
                    log=log_fn,
                    on_progress=prog_fn,
                )
                st.metrics = res
                score = res["audit"].get("upload_readiness_score", 0)
                verdict = res["audit"].get("verdict", "DONE")
                st.message = f"YouTube Score: {score}/100 ({verdict})"
                st.status = StepStatus.PASSED

            if st.status == StepStatus.PASSED:
                st.progress = 100
                st.finished_at = _now_iso()
                st.duration_sec = round(time.monotonic() - t0, 1)

        except Exception as exc:
            if stop_ev.is_set():
                st.status = StepStatus.IDLE
                st.finished_at = _now_iso()
                st.duration_sec = round(time.monotonic() - t0, 1)
                st.message = "Stopped by user."
                log_fn(f"[{step_id}] Stopped by user.")
            else:
                st.status = StepStatus.FAILED
                st.finished_at = _now_iso()
                st.duration_sec = round(time.monotonic() - t0, 1)
                st.message = str(exc)
                log_fn(f"[ERROR in {step_id}] {exc}")

        self.save_state(state)


orchestrator = PipelineOrchestrator()
