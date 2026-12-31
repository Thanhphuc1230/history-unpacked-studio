import type {
  ProjectArtifacts,
  ProjectState,
  ProjectSummary,
  PromptProfile,
  StepDefinition,
  StudioSettings,
  TopicIdea,
} from "./types";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const api = {
  health: () =>
    req<{ ok: boolean; workspace_root: string; steps: StepDefinition[] }>("/api/health"),
  getSettings: () => req<StudioSettings>("/api/settings"),
  saveSettings: (updates: Partial<StudioSettings>) =>
    req<StudioSettings>("/api/settings", { method: "PUT", body: JSON.stringify(updates) }),
  testKey: (payload: { provider: string; api_key: string; model?: string; base_url?: string }) =>
    req<{ ok: boolean; provider: string; model?: string; message: string; latency_ms: number }>(
      "/api/settings/test-key",
      { method: "POST", body: JSON.stringify(payload) }
    ),
  getSheetsStatus: () =>
    req<{
      configured: boolean;
      spreadsheet_id: string;
      url: string;
      auto_sync: boolean;
      service_account_email: string;
      has_key: boolean;
      last_sync?: { ok?: boolean; projects?: number; synced_at?: string; error?: string };
    }>("/api/sheets/status"),
  syncSheets: () =>
    req<{
      ok: boolean;
      spreadsheet_id: string;
      url: string;
      title: string;
      projects: number;
      schedule_rows: number;
      per_channel: Record<string, number>;
      synced_at: string;
    }>("/api/sheets/sync", { method: "POST" }),
  syncYoutubeStats: () =>
    req<{ ok: boolean; updated_videos: number; total_views: number }>(
      "/api/youtube/sync-stats",
      { method: "POST" }
    ),
  backupCleanupProjects: () =>
    req<{ ok: boolean; backed_up_projects: number; cleaned_projects: number; freed_mb: number; backup_dir: string }>(
      "/api/projects/backup-cleanup",
      { method: "POST" }
    ),
  testCloudflare: (account_id: string, api_token: string) =>
    req<{ ok: boolean; bytes: number; model: string }>("/api/settings/test-cloudflare", {
      method: "POST",
      body: JSON.stringify({ account_id, api_token }),
    }),
  getCloudflareStatus: () =>
    req<{ accounts: { name: string; account_id: string; enabled: boolean; limited: boolean; cooldown_sec: number }[] }>(
      "/api/cloudflare/status"
    ),
  resetCloudflareLimits: () =>
    req<{ ok: boolean; accounts: { name: string; account_id: string; enabled: boolean; limited: boolean; cooldown_sec: number }[] }>(
      "/api/cloudflare/reset-limits",
      { method: "POST" }
    ),
  fillMissingImagesAi: (slug: string) =>
    req<{ filled: number; files: string[]; remaining_missing: number; missing_ranges: string }>(
      `/api/projects/${slug}/images/fill-missing-ai`,
      { method: "POST" }
    ),
  startInAppImages: (slug: string) =>
    req<{ status: string; done: number; total: number; errors: number; message: string }>(
      `/api/projects/${slug}/images/generate-in-app`,
      { method: "POST" }
    ),
  getInAppImagesStatus: (slug: string) =>
    req<{ status: string; done: number; total: number; errors: number; message: string }>(
      `/api/projects/${slug}/images/generate-in-app-status`
    ),
  openUrl: (url: string) =>
    req<{ ok: string; browser: string }>("/api/open-url", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),
  getFlowProfiles: (browser = "chrome") =>
    req<import("./types").FlowAccountProfile[]>(
      `/api/flow/profiles?browser=${encodeURIComponent(browser)}`
    ),
  openFlowProfile: (browser: string, profile_dir: string, url = "") =>
    req<{ ok: boolean; browser: string; profile_dir: string }>("/api/flow/open-profile", {
      method: "POST",
      body: JSON.stringify({ browser, profile_dir, url }),
    }),
  getFlowAutoStatus: (slug: string) =>
    req<{
      status: string;
      slug?: string;
      message?: string;
      total?: number;
      active_profile?: { name?: string; email?: string; profile_dir?: string; browser?: string };
      limited_profiles?: string[];
    }>(`/api/projects/${slug}/flow/auto-status`),
  startFlowAuto: (slug: string, payload?: { browser?: string; profile_dir?: string; auto_build?: boolean; skip_open?: boolean; force_all?: boolean; mode?: "images" | "video_3d" }) =>
    req<{
      status: string;
      slug: string;
      message: string;
      total: number;
      active_profile?: { name?: string; email?: string; profile_dir?: string; browser?: string };
    }>(`/api/projects/${slug}/flow/start-auto`, {
      method: "POST",
      body: JSON.stringify(payload || { auto_build: true }),
    }),
  stopFlowAuto: () =>
    req<{ status: string; slug?: string; message?: string }>("/api/flow/stop", {
      method: "POST",
    }),
  getProjectCharacters: (slug: string) =>
    req<NonNullable<import("./types").ProjectArtifacts["character_cast"]>>(`/api/projects/${encodeURIComponent(slug)}/characters`),
  saveProjectCharacters: (
    slug: string,
    payload: {
      characters: NonNullable<import("./types").ProjectArtifacts["character_cast"]>["characters"];
      cast_locked?: boolean;
    }
  ) =>
    req<NonNullable<import("./types").ProjectArtifacts["character_cast"]>>(`/api/projects/${encodeURIComponent(slug)}/characters`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  uploadCharacterRefImage: async (slug: string, charId: string, file: File) => {
    const dataUrl = await new Promise<string>((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || ""));
      fr.onerror = () => reject(new Error("Không đọc được file ảnh"));
      fr.readAsDataURL(file);
    });
    return req<NonNullable<import("./types").ProjectArtifacts["character_cast"]>>(
      `/api/projects/${encodeURIComponent(slug)}/characters/${encodeURIComponent(charId)}/ref-image`,
      {
        method: "POST",
        body: JSON.stringify({ filename: file.name, data_url: dataUrl }),
      }
    );
  },
  getYouTubeStatus: () =>
    req<import("./types").YouTubeStatus>("/api/youtube/status"),
  saveYouTubeChannel: (payload: {
    id?: string | null;
    name: string;
    client_id: string;
    client_secret: string;
  }) =>
    req<{ id: string; name: string; status: import("./types").YouTubeStatus }>(
      "/api/youtube/channels",
      { method: "POST", body: JSON.stringify(payload) }
    ),
  deleteYouTubeChannel: (accountId: string) =>
    req<import("./types").YouTubeStatus>(
      `/api/youtube/channels/${encodeURIComponent(accountId)}`,
      { method: "DELETE" }
    ),
  connectYouTube: (payload: {
    account_id?: string | null;
    name?: string;
    client_id: string;
    client_secret: string;
  }) =>
    req<import("./types").YouTubeStatus>("/api/youtube/connect", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  disconnectYouTube: (account_id?: string | null) =>
    req<import("./types").YouTubeStatus>("/api/youtube/disconnect", {
      method: "POST",
      body: JSON.stringify({ account_id: account_id || null }),
    }),
  getYouTubeUploadStatus: (slug: string) =>
    req<{
      status: "idle" | "running" | "done" | "error";
      progress: number;
      message: string;
      target?: string;
      error?: string;
      result?: {
        video_id: string;
        url: string;
        studio_url: string;
        privacy_status: string;
        publish_at: string;
        thumbnail_uploaded: boolean;
        comment_posted: boolean;
        account_id?: string;
        account_name?: string;
        channel_title?: string;
      };
      records?: {
        main?: { url: string; studio_url: string; account_name?: string };
        short?: { url: string; studio_url: string; account_name?: string };
      };
    }>(`/api/projects/${slug}/youtube/upload-status`),
  uploadToYouTube: (
    slug: string,
    payload: {
      account_id?: string | null;
      target: "main" | "short" | "both";
      privacy_status: "private" | "unlisted" | "public";
      publish_at?: string | null;
      thumbnail_filename?: string | null;
      short_thumbnail_filename?: string | null;
      post_first_comment?: boolean;
      public_stats_viewable?: boolean;
      localization_preset?: "none" | "high_rpm" | "global_15";
    }
  ) =>
    req<{
      status: "running" | "done" | "error";
      progress: number;
      message: string;
      result?: any;
    }>(`/api/projects/${slug}/youtube/upload`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listSeriesBibles: () =>
    req<{
      bibles: import("./types").SeriesBible[];
      voices: { id: string; label: string }[];
    }>("/api/series/bibles"),
  generateSeriesBible: (premise: string, num_episodes = 10) =>
    req<import("./types").SeriesBible>("/api/series/bibles/generate", {
      method: "POST",
      body: JSON.stringify({ premise, num_episodes }),
    }),
  saveSeriesBible: (seriesId: string, bible: import("./types").SeriesBible) =>
    req<import("./types").SeriesBible>(
      `/api/series/bibles/${encodeURIComponent(seriesId)}`,
      { method: "PUT", body: JSON.stringify(bible) }
    ),
  generateSeriesEpisodes: (seriesId: string, start_ep: number, end_ep: number) =>
    req<{
      ok: boolean;
      created: { slug: string; episode: number; title: string; scenes: number }[];
      count: number;
    }>(`/api/series/bibles/${encodeURIComponent(seriesId)}/generate-episodes`, {
      method: "POST",
      body: JSON.stringify({ start_ep, end_ep }),
    }),
  getChannelProfiles: () => req<import("./types").ChannelProfile[]>("/api/channel-profiles"),
  getHotNotes: () => req<{ hot_notes: string }>("/api/hot-notes"),
  saveHotNotes: (hot_notes: string) =>
    req<{ ok: boolean; hot_notes: string }>("/api/hot-notes", {
      method: "PUT",
      body: JSON.stringify({ hot_notes }),
    }),
  getChannelMemory: (profileId: string) =>
    req<import("./types").ChannelMemory>(`/api/channel-memory/${encodeURIComponent(profileId)}`),
  saveChannelMemory: (
    profileId: string,
    payload: Partial<import("./types").ChannelMemory>
  ) =>
    req<import("./types").ChannelMemory>(`/api/channel-memory/${encodeURIComponent(profileId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  addChannelRule: (profileId: string, rule: string, auto = false) =>
    req<{ memory: import("./types").ChannelMemory; added: string | null }>(
      `/api/channel-memory/${encodeURIComponent(profileId)}/rules`,
      { method: "POST", body: JSON.stringify({ rule, auto }) }
    ),
  removeChannelRule: (profileId: string, rule: string) =>
    req<import("./types").ChannelMemory>(
      `/api/channel-memory/${encodeURIComponent(profileId)}/rules/remove`,
      { method: "POST", body: JSON.stringify({ rule }) }
    ),
  getProfiles: () => req<PromptProfile[]>("/api/profiles"),
  saveProfile: (profile: PromptProfile) =>
    req<PromptProfile>("/api/profiles", { method: "POST", body: JSON.stringify(profile) }),
  generateTopics: (
    master_prompt_text: string,
    niche_hint = "",
    language = "",
    channel_profile = ""
  ) =>
    req<{ ideas: TopicIdea[] }>("/api/topics/generate", {
      method: "POST",
      body: JSON.stringify({ master_prompt_text, niche_hint, language, channel_profile }),
    }),
  listProjects: () => req<ProjectSummary[]>("/api/projects"),
  createProject: (payload: {
    title: string;
    slug?: string;
    master_prompt_id: string;
    master_prompt_text: string;
    channel_profile?: string;
    visual_style?: "2d_doodle" | "3d_animation";
    category?: string;
    language?: string;
    tts_engine?: string;
    voice_name?: string;
    custom_script?: string;
    speaker_voices?: Record<string, string>;
    pause_after_script?: boolean;
    generate_tiktok?: boolean;
    cluster_next_topic?: string;
    auto_run: boolean;
  }) => req<ProjectState>("/api/projects", { method: "POST", body: JSON.stringify(payload) }),
  analyzeYouTubeRemix: (payload: {
    youtube_url: string;
    variation_note?: string;
    target_language?: string;
    target_duration_min?: number;
  }) =>
    req<{
      youtube_url: string;
      source_summary: string;
      detected_language: string;
      target_language: "vi" | "en";
      recommended_title: string;
      visual_style: "2d_doodle" | "3d_animation";
      channel_profile: string;
      voice_mode: "single" | "multi";
      voice_tone: string;
      tts_engine: string;
      narrator_voice: string;
      speaker_voices: Record<string, string>;
      speakers: Array<{ name: string; role: string; gender: string; style: string; voice_id: string }>;
      visual_dna: string;
      scene_notes: string[];
      remixed_script: string;
    }>("/api/youtube-remix/analyze", { method: "POST", body: JSON.stringify(payload) }),
  getProject: (slug: string) =>
    req<{ state: ProjectState; artifacts: ProjectArtifacts }>(`/api/projects/${slug}`),
  runProject: (slug: string, opts: { from_step?: string; only_step?: string } = {}) =>
    req<ProjectState>(`/api/projects/${slug}/run`, { method: "POST", body: JSON.stringify(opts) }),
  stopProject: (slug: string) =>
    req<ProjectState>(`/api/projects/${slug}/stop`, { method: "POST" }),
  deleteProject: (slug: string) =>
    req<{ deleted: string }>(`/api/projects/${slug}`, { method: "DELETE" }),
  applyScriptHook: (slug: string, rewritten_opening: string) =>
    req<{ saved: string; word_count: number; script_qa: any }>(
      `/api/projects/${slug}/script-qa/apply-hook`,
      { method: "POST", body: JSON.stringify({ rewritten_opening }) }
    ),
  polishScriptFromQa: (slug: string, feedback = "") =>
    req<{ gate1: any; script_qa: any }>(`/api/projects/${slug}/script-qa/polish`, {
      method: "POST",
      body: JSON.stringify({ feedback }),
    }),
  setUploaded: (slug: string, uploaded: boolean) =>
    req<ProjectState>(`/api/projects/${slug}/uploaded`, {
      method: "POST",
      body: JSON.stringify({ uploaded }),
    }),
  setProjectStatus: (slug: string, status: string) =>
    req<ProjectState>(`/api/projects/${slug}/status`, {
      method: "POST",
      body: JSON.stringify({ status }),
    }),
  setPublishChecklist: (slug: string, checklist: Record<string, boolean>) =>
    req<ProjectState>(`/api/projects/${slug}/checklist`, {
      method: "POST",
      body: JSON.stringify({ checklist }),
    }),
  regeneratePinnedComments: (slug: string) =>
    req<{
      main_pinned_comment: string;
      short_pinned_comment: string;
      qa_score: number;
      qa_notes: string;
    }>(`/api/projects/${slug}/pinned-comments/regenerate`, { method: "POST" }),
  recommendThumbnail: (slug: string) =>
    req<{
      recommended_thumbnail: string;
      recommended_thumbnail_reason: string;
    }>(`/api/projects/${slug}/recommend-thumbnail`, { method: "POST" }),
  recommendShortThumbnail: (slug: string) =>
    req<{
      recommended_short_thumbnail: string;
      recommended_short_thumbnail_reason: string;
    }>(`/api/projects/${slug}/recommend-short-thumbnail`, { method: "POST" }),
  exportShortThumbPrompts: (slug: string) =>
    req<{
      ok: boolean;
      path: string;
      filename: string;
      count: number;
      content: string;
    }>(`/api/projects/${slug}/short-thumbnails/export-prompts`, { method: "POST" }),
  uploadShortThumbnails: async (slug: string, files: File[]) => {
    const encoded = await Promise.all(
      files.slice(0, 4).map(
        (file) =>
          new Promise<{ filename: string; data_url: string }>((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () =>
              resolve({ filename: file.name, data_url: String(reader.result || "") });
            reader.onerror = () => reject(new Error("Failed to read file"));
            reader.readAsDataURL(file);
          })
      )
    );
    return req<{
      ok: boolean;
      uploaded: number;
      exported: string[];
      short_thumbnails: string[];
    }>(`/api/projects/${slug}/short-thumbnails/upload`, {
      method: "POST",
      body: JSON.stringify({ files: encoded, replace: true }),
    });
  },
  openShortThumbPrompts: (slug: string) =>
    req<{ ok: boolean; opened: string }>(
      `/api/projects/${slug}/short-thumbnails/open-prompts`,
      { method: "POST" }
    ),
  syncShortThumbnailsFromDownloads: (slug: string) =>
    req<{
      ok: boolean;
      folder: string;
      folder_name: string;
      found: number;
      duplicates_skipped: number;
      exported: string[];
      short_thumbnails: string[];
    }>(`/api/projects/${slug}/short-thumbnails/sync-downloads`, {
      method: "POST",
    }),
  generateTiktokFull: (slug: string) =>
    req<{ tiktok_path: string; duration_sec: number; headline: string }>(
      `/api/projects/${slug}/tiktok/generate`,
      { method: "POST" }
    ),
  saveScript: (slug: string, content: string) =>
    req<{ saved: string; word_count: number }>(`/api/projects/${slug}/script`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    }),
  saveSrt: (slug: string, content: string) =>
    req<{ saved: string; lines: number }>(`/api/projects/${slug}/srt`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    }),
  getCategories: () => req<string[]>("/api/categories"),
  createCategory: (name: string) =>
    req<string[]>("/api/categories", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  deleteCategory: (name: string) =>
    req<string[]>(`/api/categories/${encodeURIComponent(name)}`, {
      method: "DELETE",
    }),
  setProjectCategory: (slug: string, category: string) =>
    req<{ slug: string; category: string }>(`/api/projects/${slug}/category`, {
      method: "PUT",
      body: JSON.stringify({ category }),
    }),
  getImagesStatus: (slug: string) =>
    req<import("./types").ImagesStatus>(`/api/projects/${slug}/images/status`),
  exportMissingPrompts: (slug: string) =>
    req<{ missing_count: number; missing_ranges: string; out_path: string }>(
      `/api/projects/${slug}/images/export-missing`,
      { method: "POST" }
    ),
  mergeSupplementFolder: (slug: string, supplement_dir: string) =>
    req<{
      merged_scenes: number;
      merged_thumbs: number;
      remaining_missing: number;
      remaining_ranges: string;
    }>(`/api/projects/${slug}/images/merge-supplement`, {
      method: "POST",
      body: JSON.stringify({ supplement_dir }),
    }),
  syncFlow: (slug: string, source_dir?: string) =>
    req<{ imported: Record<string, number>; total_images: number }>(
      `/api/projects/${slug}/sync-flow`,
      { method: "POST", body: JSON.stringify({ source_dir }) }
    ),
  openFolder: (slug: string, target: "src" | "out" = "out") =>
    req<{ opened: string }>(`/api/projects/${slug}/open-folder?target=${target}`, {
      method: "POST",
    }),
  openFlowPrompts: (slug: string, kind: "prompts" | "script" | "hook_video" | "missing" = "prompts") =>
    req<{ ok: boolean; opened: string }>(
      `/api/projects/${encodeURIComponent(slug)}/open-prompts?kind=${kind}`,
      { method: "POST" }
    ),
  exportHookVideoPrompts: (slug: string) =>
    req<{ ok: boolean; count: number; path: string; filename: string }>(
      `/api/projects/${encodeURIComponent(slug)}/export-hook-video-prompts`,
      { method: "POST" }
    ),
  getNativeShortsPlan: (slug: string) =>
    req<{
      slug: string;
      short_count: number;
      recommended_count?: number;
      recommended_reason?: string;
      shorts: {
        slot: number;
        start_sec: number;
        end_sec: number;
        duration_sec: number;
        angle: string;
        headline: string;
        short_title: string;
        beat_count: number;
        prompts_filename: string;
        downloads_folder: string;
        built?: boolean;
        image_count?: number;
      }[];
    }>(`/api/projects/${encodeURIComponent(slug)}/shorts/plan`),
  exportNativeShortPrompts: (slug: string, count = 0) =>
    req<{ ok: boolean; short_count: number; recommended_count?: number; recommended_reason?: string; shorts: any[] }>(
      `/api/projects/${encodeURIComponent(slug)}/shorts/export-native-prompts?count=${count}`,
      { method: "POST" }
    ),
  openNativeShortPrompt: (slug: string, slot = 1) =>
    req<{ ok: boolean; opened: string }>(
      `/api/projects/${encodeURIComponent(slug)}/shorts/open-prompt?slot=${slot}`,
      { method: "POST" }
    ),
  buildNativeShort: (slug: string, slot = 1, downloads_folder = "") =>
    req<{ ok: boolean; slot: number; result: any }>(
      `/api/projects/${encodeURIComponent(slug)}/shorts/build-native?slot=${slot}&downloads_folder=${encodeURIComponent(downloads_folder)}`,
      { method: "POST" }
    ),
  uploadNativeShort: (
    slug: string,
    payload: {
      slot: number;
      title: string;
      description: string;
      tags: string[];
      pinned_comment?: string;
      publish_at?: string;
      privacy_status?: string;
      account_id?: string;
      thumbnail_filename?: string;
      localization_preset?: string;
    }
  ) =>
    req<{ ok: boolean; slot: number; upload: any }>(
      `/api/projects/${encodeURIComponent(slug)}/shorts/upload-native`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  previewVoice: async (payload: {
    text: string;
    tts_engine?: string;
    voice?: string;
    style?: string;
  }): Promise<string> => {
    const res = await fetch("/api/voice/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(body.detail || "Voice preview failed");
    }
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },
};

export function connectWs(onEvent: (data: any) => void): () => void {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${proto}//${window.location.host}/ws`;
  let ws: WebSocket | null = null;
  let closed = false;

  const open = () => {
    if (closed) return;
    ws = new WebSocket(wsUrl);
    ws.onmessage = (ev) => {
      try {
        onEvent(JSON.parse(ev.data));
      } catch {
        // ignore
      }
    };
    ws.onclose = () => {
      if (!closed) setTimeout(open, 2000);
    };
  };
  open();

  return () => {
    closed = true;
    ws?.close();
  };
}
