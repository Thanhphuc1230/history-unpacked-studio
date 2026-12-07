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
  getProfiles: () => req<PromptProfile[]>("/api/profiles"),
  saveProfile: (profile: PromptProfile) =>
    req<PromptProfile>("/api/profiles", { method: "POST", body: JSON.stringify(profile) }),
  generateTopics: (master_prompt_text: string, niche_hint = "", language = "") =>
    req<{ ideas: TopicIdea[] }>("/api/topics/generate", {
      method: "POST",
      body: JSON.stringify({ master_prompt_text, niche_hint, language }),
    }),
  listProjects: () => req<ProjectSummary[]>("/api/projects"),
  createProject: (payload: {
    title: string;
    slug?: string;
    master_prompt_id: string;
    master_prompt_text: string;
    language?: string;
    tts_engine?: string;
    voice_name?: string;
    custom_script?: string;
    auto_run: boolean;
  }) => req<ProjectState>("/api/projects", { method: "POST", body: JSON.stringify(payload) }),
  getProject: (slug: string) =>
    req<{ state: ProjectState; artifacts: ProjectArtifacts }>(`/api/projects/${slug}`),
  runProject: (slug: string, opts: { from_step?: string; only_step?: string } = {}) =>
    req<ProjectState>(`/api/projects/${slug}/run`, { method: "POST", body: JSON.stringify(opts) }),
  stopProject: (slug: string) =>
    req<ProjectState>(`/api/projects/${slug}/stop`, { method: "POST" }),
  setUploaded: (slug: string, uploaded: boolean) =>
    req<ProjectState>(`/api/projects/${slug}/uploaded`, {
      method: "POST",
      body: JSON.stringify({ uploaded }),
    }),
  saveScript: (slug: string, content: string) =>
    req<{ saved: string; word_count: number }>(`/api/projects/${slug}/script`, {
      method: "PUT",
      body: JSON.stringify({ content }),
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
