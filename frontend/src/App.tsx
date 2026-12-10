import React, { useCallback, useEffect, useState } from "react";
import { BookOpen, Film, Monitor, Moon, Plus, RefreshCw, Settings, Sun } from "lucide-react";
import { api, connectWs } from "./api";
import { NewProjectView } from "./components/NewProjectView";
import { OnboardingModal } from "./components/OnboardingModal";
import { ProjectWorkbench } from "./components/ProjectWorkbench";
import { SettingsView } from "./components/SettingsView";
import { PROJECT_STATUS_LIST, StatusPill } from "./components/StatusBadge";
import { dict, type Lang } from "./i18n";
import type {
  ProjectArtifacts,
  ProjectState,
  ProjectStatusKey,
  ProjectSummary,
  PromptProfile,
  StepDefinition,
  StudioSettings,
} from "./types";

export default function App() {
  const [view, setView] = useState<"new" | "project" | "settings">("new");
  const [activeSlug, setActiveSlug] = useState<string | null>(null);
  const [definitions, setDefinitions] = useState<StepDefinition[]>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [profiles, setProfiles] = useState<PromptProfile[]>([]);
  const [settings, setSettings] = useState<StudioSettings | null>(null);
  const [projectState, setProjectState] = useState<ProjectState | null>(null);
  const [artifacts, setArtifacts] = useState<ProjectArtifacts | null>(null);
  const [themeMode, setThemeMode] = useState<"light" | "dark" | "system">("system");
  const [showGuide, setShowGuide] = useState(false);
  const [reloadingProjects, setReloadingProjects] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | ProjectStatusKey>("all");
  const [sidebarWidth, setSidebarWidth] = useState<number>(() => {
    try {
      const saved = Number(localStorage.getItem("studio_sidebar_width"));
      if (Number.isFinite(saved) && saved >= 220 && saved <= 540) return saved;
    } catch {
      // ignore storage errors
    }
    return 300;
  });
  const [resizingSidebar, setResizingSidebar] = useState(false);

  useEffect(() => {
    if (!resizingSidebar) return;
    const onMove = (e: MouseEvent) => {
      const next = Math.max(220, Math.min(540, Math.round(e.clientX)));
      setSidebarWidth(next);
    };
    const onUp = () => {
      setResizingSidebar(false);
    };
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [resizingSidebar]);

  useEffect(() => {
    try {
      localStorage.setItem("studio_sidebar_width", String(sidebarWidth));
    } catch {
      // ignore storage errors
    }
  }, [sidebarWidth]);

  const lang: Lang = settings?.language === "en" ? "en" : "vi";
  const t = dict[lang];

  const loadGlobal = useCallback(async () => {
    const [h, projs, profs, setts] = await Promise.all([
      api.health(),
      api.listProjects(),
      api.getProfiles(),
      api.getSettings(),
    ]);
    setDefinitions(h.steps);
    setProjects(projs);
    setProfiles(profs);
    setSettings(setts);
    setThemeMode(
      setts.theme === "dark" || setts.theme === "light" || setts.theme === "system"
        ? setts.theme
        : "system"
    );
    if (setts.show_guide_on_startup !== false) {
      setShowGuide(true);
    }
  }, []);

  const loadProject = useCallback(async (slug: string) => {
    const res = await api.getProject(slug);
    setProjectState(res.state);
    setArtifacts(res.artifacts);
  }, []);

  useEffect(() => {
    loadGlobal();
  }, [loadGlobal]);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const isDark = themeMode === "dark" || (themeMode === "system" && mq.matches);
      document.documentElement.classList.toggle("dark", isDark);
    };
    apply();
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [themeMode]);

  useEffect(() => {
    if (view === "project" && activeSlug) {
      loadProject(activeSlug);
    }
  }, [view, activeSlug, loadProject]);

  useEffect(() => {
    return connectWs((ev) => {
      if (ev.type === "state") {
        api.listProjects().then(setProjects);
        if (ev.slug === activeSlug) {
          setProjectState(ev.state);
          if (!ev.state.is_running || ev.state.current_step) {
            api.getProject(ev.slug).then((r) => setArtifacts(r.artifacts));
          }
        }
      } else if (ev.type === "log" && ev.slug === activeSlug) {
        setProjectState((prev) =>
          prev ? { ...prev, logs: [...prev.logs.slice(-399), ev.line] } : prev
        );
      }
    });
  }, [activeSlug]);

  const cycleTheme = async () => {
    const order: Array<"light" | "dark" | "system"> = ["light", "dark", "system"];
    const next = order[(order.indexOf(themeMode) + 1) % order.length];
    setThemeMode(next);
    if (settings) {
      const updated = await api.saveSettings({ theme: next });
      setSettings(updated);
    }
  };

  const handleChangeLang = async (nextLang: Lang) => {
    const updated = await api.saveSettings({ language: nextLang });
    setSettings(updated);
  };

  const handleReloadProjects = async () => {
    setReloadingProjects(true);
    try {
      const projs = await api.listProjects();
      setProjects(projs);
      if (view === "project" && activeSlug) {
        await loadProject(activeSlug);
      }
    } finally {
      setTimeout(() => setReloadingProjects(false), 300);
    }
  };

  const handleCloseGuide = async (dontShowAgain: boolean, goToSettings = false) => {
    setShowGuide(false);
    if (dontShowAgain) {
      const updated = await api.saveSettings({ show_guide_on_startup: false });
      setSettings(updated);
    }
    if (goToSettings) {
      setView("settings");
    }
  };

  return (
    <div className="h-screen flex bg-paper dark:bg-graphite text-ink dark:text-stone-100 overflow-hidden">
      {showGuide && (
        <OnboardingModal
          lang={lang}
          onChangeLang={handleChangeLang}
          onClose={(dontShow) => handleCloseGuide(dontShow, false)}
          onOpenSettings={(dontShow) => handleCloseGuide(dontShow, true)}
        />
      )}

      {/* Resizable Sidebar */}
      <aside
        style={{ width: `${sidebarWidth}px` }}
        className="relative shrink-0 border-r border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface flex flex-col"
      >
        <div
          onMouseDown={(e) => {
            e.preventDefault();
            setResizingSidebar(true);
          }}
          onDoubleClick={() => setSidebarWidth(300)}
          title={
            lang === "vi"
              ? "Kéo trái/phải để chỉnh độ rộng thanh bên (nháy đúp để đặt lại)"
              : "Drag left/right to resize sidebar (double-click to reset)"
          }
          className={`absolute top-0 right-0 bottom-0 w-1.5 z-20 cursor-col-resize transition-colors ${
            resizingSidebar
              ? "bg-accent/70"
              : "hover:bg-accent/40 bg-transparent"
          }`}
        />
        <div className="px-4 py-4 border-b border-line dark:border-graphite-line flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-6 h-6 rounded bg-ink dark:bg-stone-100 text-white dark:text-ink flex items-center justify-center">
              <Film className="w-3.5 h-3.5" />
            </div>
            <div>
              <div className="text-sm font-semibold leading-none tracking-tight">
                Studio Render Video AI
              </div>
              <div className="text-[10px] font-mono uppercase tracking-widest text-muted mt-0.5">
                {t.appSubtitle}
              </div>
            </div>
          </div>
          <button
            onClick={cycleTheme}
            title={`${t.toggleTheme} (${themeMode})`}
            className="p-1.5 rounded-md text-muted hover:text-ink dark:hover:text-white hover:bg-stone-100 dark:hover:bg-stone-800"
          >
            {themeMode === "dark" ? (
              <Moon className="w-3.5 h-3.5" />
            ) : themeMode === "light" ? (
              <Sun className="w-3.5 h-3.5" />
            ) : (
              <Monitor className="w-3.5 h-3.5" />
            )}
          </button>
        </div>

        <div className="p-3">
          <button
            onClick={() => setView("new")}
            className={`w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md text-xs font-medium transition-colors ${
              view === "new"
                ? "bg-ink dark:bg-stone-100 text-white dark:text-ink"
                : "border border-line dark:border-graphite-line hover:bg-stone-50 dark:hover:bg-stone-800"
            }`}
          >
            <Plus className="w-3.5 h-3.5" />
            {t.newPipeline}
          </button>
        </div>

        <div className="px-3 pb-1.5 space-y-1.5">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-muted">
              {t.projects} ({projects.length})
            </span>
            <button
              type="button"
              onClick={handleReloadProjects}
              disabled={reloadingProjects}
              title={lang === "vi" ? "Tải lại danh sách dự án từ ổ đĩa" : "Reload projects from disk"}
              className="p-1 rounded text-muted hover:text-ink dark:hover:text-white hover:bg-stone-100 dark:hover:bg-stone-800 disabled:opacity-50"
            >
              <RefreshCw className={`w-3 h-3 ${reloadingProjects ? "animate-spin" : ""}`} />
            </button>
          </div>
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={lang === "vi" ? "Tìm #007 hoặc tên dự án..." : "Search #007 or title..."}
            className="w-full px-2.5 py-1 text-[11px] rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100 focus:outline-none focus:ring-1 focus:ring-ink/30"
          />
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              onClick={() => setStatusFilter("all")}
              className={`px-2 py-0.5 rounded-full text-[10px] font-medium border transition-colors ${
                statusFilter === "all"
                  ? "bg-ink dark:bg-stone-100 text-white dark:text-ink border-transparent"
                  : "bg-stone-100 dark:bg-stone-800 text-muted border-transparent hover:text-ink dark:hover:text-stone-100"
              }`}
            >
              {lang === "vi" ? "Tất cả" : "All"}
            </button>
            {PROJECT_STATUS_LIST.map((st) => {
              const Icon = st.Icon;
              const active = statusFilter === st.key;
              return (
                <button
                  key={st.key}
                  type="button"
                  onClick={() => setStatusFilter(active ? "all" : st.key)}
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium border transition-all ${
                    active
                      ? `${st.pillClass} ring-1 ring-ink/40 dark:ring-stone-200/50`
                      : "bg-stone-100/80 dark:bg-stone-800/80 text-muted border-transparent hover:text-ink dark:hover:text-stone-100"
                  }`}
                >
                  <Icon className={`w-2.5 h-2.5 ${active ? st.iconClass : ""}`} />
                  <span>{lang === "vi" ? st.labelVi : st.labelEn}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-2 space-y-0.5">
          {projects
            .filter((p) => {
              if (statusFilter !== "all" && p.project_status !== statusFilter) return false;
              const q = searchQuery.trim().toLowerCase();
              if (!q) return true;
              return (
                p.title.toLowerCase().includes(q) ||
                p.slug.toLowerCase().includes(q) ||
                (p.number_label || "").toLowerCase().includes(q)
              );
            })
            .map((p, idx) => {
              const active = view === "project" && activeSlug === p.slug;
              const sttLabel =
                p.number_label || `#${String(projects.length - idx).padStart(3, "0")}`;
              return (
                <button
                  key={p.slug}
                  title={p.title}
                  onClick={() => {
                    setActiveSlug(p.slug);
                    setView("project");
                  }}
                  className={`w-full text-left px-2.5 py-2 rounded-md transition-colors ${
                    active
                      ? "bg-stone-100 dark:bg-stone-800 text-ink dark:text-white"
                      : "hover:bg-stone-50 dark:hover:bg-stone-800/50 text-stone-700 dark:text-stone-300"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className="shrink-0 font-mono text-[10px] font-semibold px-1 py-0.5 rounded bg-stone-200/80 dark:bg-stone-700/80 text-ink dark:text-stone-200">
                        {sttLabel}
                      </span>
                      <span className="text-xs font-medium truncate">{p.title}</span>
                    </div>
                    <span
                      className={`shrink-0 font-mono text-[10px] ${
                        p.is_running ? "text-amber-600 font-semibold" : "text-muted"
                      }`}
                    >
                      {p.is_running ? "RUN" : `${p.passed_steps}/${p.total_steps}`}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2 mt-1">
                    <div className="text-[10px] font-mono text-muted truncate">{p.slug}</div>
                    <StatusPill status={p.project_status} lang={lang} compact />
                  </div>
                </button>
              );
            })}
        </div>

        <div className="p-2 border-t border-line dark:border-graphite-line space-y-0.5">
          <button
            onClick={() => setShowGuide(true)}
            className="w-full flex items-center gap-2 px-3 py-1.5 rounded-md text-xs font-medium text-muted hover:text-ink dark:hover:text-white hover:bg-stone-50 dark:hover:bg-stone-800/50"
          >
            <BookOpen className="w-3.5 h-3.5" />
            {t.guideBtn}
          </button>
          <button
            onClick={() => setView("settings")}
            className={`w-full flex items-center gap-2 px-3 py-1.5 rounded-md text-xs font-medium ${
              view === "settings"
                ? "bg-stone-100 dark:bg-stone-800 text-ink dark:text-white"
                : "text-muted hover:text-ink dark:hover:text-white hover:bg-stone-50 dark:hover:bg-stone-800/50"
            }`}
          >
            <Settings className="w-3.5 h-3.5" />
            {t.settings}
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto">
        {view === "new" && (
          <NewProjectView
            lang={lang}
            profiles={profiles}
            defaultTtsEngine={settings?.tts_engine || "gemini_tts"}
            defaultGeminiVoice={settings?.gemini_tts_voice || "Charon"}
            defaultVieneuVoice={settings?.vieneu_tts_voice || "son-ky"}
            defaultEdgeVoice={settings?.edge_tts_voice || "en-US-AndrewMultilingualNeural"}
            hasVieneuKey={Boolean(settings?.vieneu_api_key)}
            hasApiKey={Boolean(
              settings?.ai_provider === "openai_compat"
                ? settings.openai_base_url
                : settings?.ai_provider === "anthropic"
                ? settings.anthropic_api_key
                : settings?.ai_provider === "cli_agent"
                ? settings.cli_agent_command
                : settings?.gemini_api_key
            )}
            onOpenSettings={() => setView("settings")}
            onProfilesUpdated={() => api.getProfiles().then(setProfiles)}
            onCreated={(slug) => {
              api.listProjects().then(setProjects);
              setActiveSlug(slug);
              setView("project");
            }}
          />
        )}

        {view === "project" && activeSlug && (
          <ProjectWorkbench
            lang={lang}
            slug={activeSlug}
            definitions={definitions}
            liveState={projectState}
            artifacts={artifacts}
            onRefresh={() => loadProject(activeSlug)}
          />
        )}

        {view === "settings" && settings && (
          <SettingsView
            lang={lang}
            settings={settings}
            onSaved={(next) => {
              setSettings(next);
              if (next.theme === "light" || next.theme === "dark" || next.theme === "system") {
                setThemeMode(next.theme);
              }
              api.listProjects().then(setProjects);
            }}
          />
        )}
      </main>
    </div>
  );
}
