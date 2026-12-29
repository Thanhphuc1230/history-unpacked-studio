"""Pydantic data models for History Unpacked Studio API and pipeline state."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class StepStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    WAITING_FLOW = "waiting_flow"
    NEEDS_POLISH = "needs_polish"
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


PIPELINE_STEPS: list[dict[str, str]] = [
    {"id": "topics", "name": "Topic", "short": "1. Topic", "description": "Select or generate viral topic"},
    {"id": "script", "name": "2-Pass Script & Gate 1", "short": "2. Script", "description": "Draft + Retention Polish + Script Critic QA"},
    {"id": "script_qa", "name": "Script QA Gate", "short": "2.5. Script QA", "description": "Groq Critic & Mistral Clarity Gate (80/100)"},
    {"id": "voice", "name": "Expressive Voice", "short": "3. Voice", "description": "Gemini TTS / Dynamic Edge-TTS narration"},
    {"id": "align", "name": "Local Whisper & EN SRT", "short": "4. Whisper", "description": "Force-align timestamps & generate English SRT"},
    {"id": "prompts", "name": "Auto-Batch Prompts", "short": "5. Prompts", "description": "Generate 16:9 doodle prompts in batches of 20"},
    {"id": "images", "name": "Google Flow Sync", "short": "6. Images", "description": "Sync Nano Banana 2.1 images from image_flow"},
    {"id": "build", "name": "Clean, Lint & Build", "short": "7. Build", "description": "Remove watermarks, Gate 2 lint, render 1080p MP4"},
    {"id": "shorts", "name": "Promo Short (9:16)", "short": "8. Short", "description": "Extract best hook/twist into vertical YouTube Short"},
    {"id": "audit_meta", "name": "YT Auditor & SEO", "short": "9. QA & SEO", "description": "Gate 4-5 YouTube Readiness audit + Viral Metadata"},
]


class StepState(BaseModel):
    id: str
    name: str
    status: StepStatus = StepStatus.IDLE
    started_at: str | None = None
    finished_at: str | None = None
    duration_sec: float | None = None
    message: str = ""
    progress: int = 0
    metrics: dict[str, Any] = Field(default_factory=dict)


class ProjectState(BaseModel):
    slug: str
    title: str
    master_prompt_id: str = "ancient_humans_default"
    master_prompt_text: str = ""
    channel_profile: str = "en_history_survival"
    visual_style: str = "2d_doodle"  # "2d_doodle" | "3d_animation"
    language: str = "en"  # "en" | "vi"
    tts_engine: str | None = None  # "gemini_tts" | "edge_tts_pro" (None = inherit settings)
    voice_name: str | None = None  # per-project voice override (None = inherit settings)
    pause_after_script: bool = False
    generate_tiktok: bool = False
    cluster_next_topic: str = ""
    flow_folder_name: str = ""
    created_at: str
    updated_at: str
    is_running: bool = False
    current_step: str | None = None
    uploaded_to_youtube: bool = False
    uploaded_at: str | None = None
    project_status: str = ""  # "not_started" | "pending" | "in_progress" | "in_review" | "approved" | "cancelled"
    category: str = ""
    publish_checklist: dict[str, bool] = Field(default_factory=dict)
    steps: dict[str, StepState] = Field(default_factory=dict)
    logs: list[str] = Field(default_factory=list)


class GenerateTopicsRequest(BaseModel):
    master_prompt_text: str
    niche_hint: str = ""
    language: str = ""  # "en" | "vi" | "" (auto-detect)
    channel_profile: str = ""


class CreateProjectRequest(BaseModel):
    title: str
    slug: str | None = None
    master_prompt_id: str = "ancient_humans_default"
    master_prompt_text: str = ""
    channel_profile: str | None = None
    visual_style: str = "2d_doodle"
    category: str = ""
    language: str = "en"
    tts_engine: str | None = None
    voice_name: str | None = None
    custom_script: str | None = None
    speaker_voices: dict[str, str] | None = None
    pause_after_script: bool = False
    generate_tiktok: bool = False
    cluster_next_topic: str = ""
    auto_run: bool = True


class YouTubeRemixAnalyzeRequest(BaseModel):
    youtube_url: str
    variation_note: str = ""
    target_language: str = "auto"
    target_duration_min: int | None = None


class RunPipelineRequest(BaseModel):
    from_step: str | None = None
    only_step: str | None = None


class SaveScriptRequest(BaseModel):
    content: str


class SetUploadedRequest(BaseModel):
    uploaded: bool


class PreviewVoiceRequest(BaseModel):
    text: str
    tts_engine: str | None = None
    voice: str | None = None
    style: str | None = None


class SaveProfileRequest(BaseModel):
    id: str
    name: str
    content: str


class ImportFlowImagesRequest(BaseModel):
    source_dir: str | None = None


class MergeSupplementRequest(BaseModel):
    supplement_dir: str


class SetProjectStatusRequest(BaseModel):
    status: str


class TestKeyRequest(BaseModel):
    provider: str
    api_key: str
    model: str = ""
    base_url: str = ""


class ApplyHookRequest(BaseModel):
    rewritten_opening: str


class PolishScriptRequest(BaseModel):
    feedback: str = ""


class SetPublishChecklistRequest(BaseModel):
    checklist: dict[str, bool]


class ProfileMemoryUpdateRequest(BaseModel):
    niche_keywords: list[str] | None = None
    competitor_channels: list[dict[str, str]] | None = None
    breakout_examples: list[str] | None = None
    learned_rules: list[str] | None = None


class AddRuleRequest(BaseModel):
    rule: str
    auto: bool = False


class YouTubeConnectRequest(BaseModel):
    account_id: str | None = None
    name: str = ""
    client_id: str
    client_secret: str


class YouTubeChannelSaveRequest(BaseModel):
    id: str | None = None
    name: str
    client_id: str
    client_secret: str


class YouTubeDisconnectRequest(BaseModel):
    account_id: str | None = None


class YouTubeUploadRequest(BaseModel):
    account_id: str | None = None
    target: str = "main"  # "main" | "short" | "both"
    privacy_status: str = "private"  # "private" | "unlisted" | "public"
    publish_at: str | None = None  # ISO-8601 UTC e.g. "2026-12-13T12:00:00Z"
    thumbnail_filename: str | None = None
    short_thumbnail_filename: str | None = None
    post_first_comment: bool = True
    public_stats_viewable: bool = False
    localization_preset: str = "none"  # "none" | "high_rpm" | "global_15"


class OpenUrlRequest(BaseModel):
    url: str


class SetProjectCategoryRequest(BaseModel):
    category: str = ""


class CategoryCreateRequest(BaseModel):
    name: str


class SeriesImportRequest(BaseModel):
    series_dir: str
    parent_category: str = "Phim 3D"
    visual_style: str = "3d_animation"
    tts_engine: str = "edge_tts_pro"
    voice_name: str = "vi-VN-HoaiMyNeural"
    episodes: list[str] | None = None


class FlowOpenProfileRequest(BaseModel):
    browser: str = "chrome"
    profile_dir: str = "Default"
    url: str = ""


class FlowStartAutoRequest(BaseModel):
    browser: str | None = None
    profile_dir: str | None = None
    auto_build: bool = True
    mode: str = "images"
    force_all: bool = False
    skip_open: bool = False
    only_serials: list[str] | None = None
    target_url_substr: str | None = None


class SeriesGenerateBibleRequest(BaseModel):
    premise: str
    num_episodes: int = 10


class SeriesGenerateEpisodesRequest(BaseModel):
    start_ep: int = 1
    end_ep: int = 3
    skip_open: bool = False
    force_all: bool = False
    mode: str = "images"  # "images" | "video_3d"
