export type StepStatus =
  | "idle"
  | "running"
  | "waiting_flow"
  | "needs_polish"
  | "passed"
  | "failed"
  | "skipped";

export interface StepDefinition {
  id: string;
  name: string;
  short: string;
  description: string;
}

export interface StepState {
  id: string;
  name: string;
  status: StepStatus;
  started_at?: string | null;
  finished_at?: string | null;
  duration_sec?: number | null;
  message: string;
  progress: number;
  metrics: Record<string, any>;
}

export type ProjectStatusKey =
  | "not_started"
  | "pending"
  | "in_progress"
  | "in_review"
  | "approved"
  | "cancelled";

export interface ProjectState {
  slug: string;
  title: string;
  master_prompt_id: string;
  master_prompt_text: string;
  channel_profile?: string;
  visual_style?: "2d_doodle" | "3d_animation";
  language?: string;
  tts_engine?: string | null;
  voice_name?: string | null;
  pause_after_script?: boolean;
  generate_tiktok?: boolean;
  flow_folder_name: string;
  created_at: string;
  updated_at: string;
  is_running: boolean;
  current_step?: string | null;
  uploaded_to_youtube?: boolean;
  uploaded_at?: string | null;
  project_status?: ProjectStatusKey | "";
  category?: string;
  publish_checklist?: Record<string, boolean>;
  steps: Record<string, StepState>;
  logs: string[];
}

export interface ProjectSummary {
  slug: string;
  title: string;
  number?: number | null;
  number_label?: string;
  updated_at: string;
  is_running: boolean;
  waiting_flow?: boolean;
  current_step?: string | null;
  uploaded_to_youtube?: boolean;
  project_status?: ProjectStatusKey;
  category?: string;
  language?: string;
  publish_checklist?: Record<string, boolean>;
  passed_steps: number;
  total_steps: number;
}

export interface ImagesStatus {
  total_expected: number;
  scene_expected: number;
  thumb_expected: number;
  present_count: number;
  missing_count: number;
  missing_numbers: number[];
  missing_ranges: string;
  preview_images: string[];
}

export interface ProjectArtifacts {
  script_text: string;
  prompts_count: number;
  flow_queue_path: string;
  video_motion_prompts_path?: string;
  scene_render_plan?: {
    video_3d_count: number;
    image_only_count: number;
    total_scenes: number;
    scenes: Array<{
      seq: number;
      ts: string;
      slot_prefix: string;
      mode: "VIDEO_3D" | "IMAGE_ONLY";
      reason: string;
      spoken: string;
      video_motion_prompt?: string;
    }>;
  } | null;
  character_cast?: {
    series_name: string;
    series_slug: string;
    cast_locked: boolean;
    cast_ready?: boolean;
    cast_missing?: string[];
    cast_summary?: string;
    episode_character_count: number;
    characters: Array<{
      id: string;
      name: string;
      role: string;
      lock_3d: string;
      portrait_prompt: string;
      voice: string;
      has_ref_image: boolean;
      ref_image_url: string;
      appears_in_episode: boolean;
      is_narrator?: boolean;
      sample_line?: string;
    }>;
  } | null;
  image_count: number;
  thumbnails?: string[];
  short_thumbnails?: string[];
  has_voice: boolean;
  has_video: boolean;
  has_srt: boolean;
  has_short: boolean;
  has_tiktok?: boolean;
  srt_preview: string;
  youtube_metadata: {
    viral_titles?: string[];
    recommended_title?: string;
    thumbnail_texts?: string[];
    description?: string;
    tags?: string;
    hashtags?: string[];
    pinned_comment?: string;
    thumbnail_prompt?: string;
    recommended_thumbnail?: string;
    recommended_thumbnail_reason?: string;
  } | null;
  script_qa?: {
    total_score: number;
    max_score: number;
    threshold: number;
    passed: boolean;
    needs_polish: boolean;
    word_count: number;
    target_range: string;
    channel_profile: string;
    hook_score: number;
    spoken_rhythm_score: number;
    clarity_score: number;
    structure_pacing_score: number;
    script_flaws: string[];
    rewritten_opening: string;
    clarity_notes: string;
    cut_merge_suggestions: string[];
    new_rules_learned?: string[];
    critic_provider: string;
    clarity_provider: string;
  } | null;
  youtube_audit: {
    pacing?: { passed: boolean; raw_output: string };
    ffprobe?: {
      resolution: string;
      color_space: string;
      integrated_lufs: number | null;
      size_mb: number;
      duration_sec: number;
      is_1080p: boolean;
      is_bt709: boolean;
      is_lufs_ok: boolean;
      all_checks_passed: boolean;
    };
    audit?: {
      upload_readiness_score: number;
      verdict: string;
      needs_revision?: boolean;
      score_breakdown?: {
        criterion: string;
        score: number;
        max_score: number;
        reason: string;
      }[];
      hook_assessment: string;
      subtitle_quality: string;
      strengths: string[];
      action_items: string[];
      critical_flaws?: string[];
      cross_check_notes?: string;
      ai_disclosure_note: string;
    };
  } | null;
  short_metadata: {
    start_sec: number;
    end_sec: number;
    headline: string;
    short_title: string;
    short_description: string;
    pinned_comment?: string;
    recommended_short_thumbnail?: string;
    recommended_short_thumbnail_reason?: string;
    reason: string;
  } | null;
  tiktok_metadata?: {
    tiktok_title: string;
    tiktok_caption: string;
    tiktok_pinned_comment?: string;
  } | null;
  qa_report_md: string;
}

export interface TopicIdea {
  title: string;
  angle: string;
  hook_preview: string;
  why_it_works?: string;
  slug: string;
}

export interface ChannelCompetitor {
  name: string;
  url: string;
  notes: string;
}

export interface ChannelMemory {
  profile_id: string;
  niche_keywords: string[];
  competitor_channels: ChannelCompetitor[];
  breakout_examples: string[];
  learned_rules: string[];
  updated_at?: string;
}

export interface PromptProfile {
  id: string;
  name: string;
  content: string;
}

export interface YouTubeChannelAccount {
  id: string;
  name: string;
  client_id: string;
  client_secret: string;
  has_client_creds?: boolean;
  connected?: boolean;
  channel_title?: string;
  channel_id?: string;
}

export interface YouTubeStatus {
  accounts: YouTubeChannelAccount[];
  has_client_creds: boolean;
  connected: boolean;
  channel_title: string;
  channel_id: string;
}

export interface SeriesCharacterBible {
  name: string;
  role: string;
  gender: string;
  age_group?: string;
  lock_3d: string;
  voice: string;
}

export interface SeriesEpisodeOutline {
  ep: number;
  title: string;
  conflict_motif?: string;
  proactive_move?: string;
  twist?: string;
}

export interface SeriesBible {
  id: string;
  title: string;
  premise: string;
  narrator_voice?: string;
  characters: SeriesCharacterBible[];
  episode_outlines: SeriesEpisodeOutline[];
  updated_at?: string;
}

export interface FlowAccountProfile {
  browser: "chrome" | "coccoc" | "edge";
  profile_dir: string;
  name: string;
  email?: string;
  enabled?: boolean;
}

export interface CloudflareAccount {
  name: string;
  account_id: string;
  api_token: string;
  enabled?: boolean;
}

export interface StudioSettings {
  ai_provider: "gemini" | "openai_compat" | "anthropic" | "cli_agent";
  gemini_api_key: string;
  gemini_api_keys?: string[];
  text_model: string;
  fast_model: string;
  gemini_thinking: boolean;
  openai_base_url: string;
  openai_api_key: string;
  openai_model: string;
  anthropic_api_key: string;
  anthropic_model: string;
  cli_agent_command: string;
  groq_api_key?: string;
  groq_model?: string;
  groq_base_url?: string;
  openrouter_api_key?: string;
  openrouter_model?: string;
  openrouter_base_url?: string;
  subtle_motion?: boolean;
  zoom_factor?: number;
  video_transitions?: boolean;
  video_sfx?: boolean;
  video_meme_sfx?: boolean;
  auto_bgm?: boolean;
  bgm_db?: number;
  image_gen_mode?: "manual_flow" | "cloudflare";
  cloudflare_account_id?: string;
  cloudflare_api_token?: string;
  cloudflare_accounts?: CloudflareAccount[];
  backup_dir?: string;
  youtube_client_id?: string;
  youtube_client_secret?: string;
  youtube_channels?: YouTubeChannelAccount[];
  preferred_browser?: "coccoc" | "default" | "chrome" | "edge";
  custom_browser_path?: string;
  project_categories?: string[];
  flow_url?: string;
  flow_accounts?: FlowAccountProfile[];
  tts_engine: "gemini_tts" | "vieneu_tts" | "edge_tts_pro" | "kokoro_tts";
  kokoro_tts_voice?: string;
  gemini_tts_model: string;
  gemini_tts_voice: string;
  gemini_tts_style: string;
  vieneu_api_key?: string;
  vieneu_tts_voice?: string;
  vieneu_tts_emotion?: string;
  edge_tts_voice: string;
  whisper_model: string;
  whisper_device: string;
  projects_dir: string;
  flow_downloads_dir: string;
  auto_watch_flow: boolean;
  short_duration_sec: number;
  short_mode?: "short_30s" | "full_3m";
  theme: "light" | "dark" | "system";
  language: "vi" | "en";
  show_guide_on_startup: boolean;
  google_sheets_spreadsheet_id?: string;
  google_sheets_key_path?: string;
  google_sheets_auto_sync?: boolean;
}

export interface ChannelProfile {
  id: string;
  name: string;
  subtitle: string;
  language: "vi" | "en";
  master_prompt_id: string;
  min_words: number;
  max_words: number;
  duration_label: string;
  description: string;
}
