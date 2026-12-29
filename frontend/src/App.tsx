import React, { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  FileSpreadsheet,
  Film,
  Folder,
  FolderOpen,
  Monitor,
  Moon,
  Plus,
  RefreshCw,
  Settings,
  SlidersHorizontal,
  Star,
  StickyNote,
  Sun,
} from "lucide-react";
import { api, connectWs } from "./api";
import { NewProjectView } from "./components/NewProjectView";
import { OnboardingModal } from "./components/OnboardingModal";
import { ProjectWorkbench } from "./components/ProjectWorkbench";
import { SettingsView } from "./components/SettingsView";
import { HotNoteModal } from "./components/HotNoteModal";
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
  const [showHotNote, setShowHotNote] = useState(false);
  const [reloadingProjects, setReloadingProjects] = useState(false);
  const [syncingSheet, setSyncingSheet] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedStatuses, setSelectedStatuses] = useState<ProjectStatusKey[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("studio_sidebar_filters_v1") || "{}");
      return Array.isArray(raw.statuses) ? raw.statuses : [];
    } catch {
      return [];
    }
  });
  const [selectedLanguages, setSelectedLanguages] = useState<string[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("studio_sidebar_filters_v1") || "{}");
      return Array.isArray(raw.languages) ? raw.languages : [];
    } catch {
      return [];
    }
  });
  const [selectedChecklist, setSelectedChecklist] = useState<string[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("studio_sidebar_filters_v1") || "{}");
      return Array.isArray(raw.checklist) ? raw.checklist : [];
    } catch {
      return [];
    }
  });
  const [selectedCategories, setSelectedCategories] = useState<string[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("studio_sidebar_filters_v1") || "{}");
      return Array.isArray(raw.categories) ? raw.categories : [];
    } catch {
      return [];
    }
  });
  const [categories, setCategories] = useState<string[]>([]);
  const [newCatInput, setNewCatInput] = useState("");
  const [sortBy, setSortBy] = useState<"updated_desc" | "stt_asc" | "stt_desc" | "abc_asc">(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("studio_sidebar_filters_v1") || "{}");
      if (["updated_desc", "stt_asc", "stt_desc", "abc_asc"].includes(raw.sortBy)) {
        return raw.sortBy;
      }
    } catch {
      // ignore storage errors
    }
    return "updated_desc";
  });
  const [pinnedSlugs, setPinnedSlugs] = useState<string[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("studio_sidebar_filters_v1") || "{}");
      return Array.isArray(raw.pinnedSlugs) ? raw.pinnedSlugs : [];
    } catch {
      return [];
    }
  });
  const [groupByCategory, setGroupByCategory] = useState<boolean>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("studio_sidebar_filters_v1") || "{}");
      return typeof raw.groupByCategory === "boolean" ? raw.groupByCategory : true;
    } catch {
      return true;
    }
  });
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem("studio_sidebar_filters_v1") || "{}");
      return raw.collapsedGroups && typeof raw.collapsedGroups === "object" ? raw.collapsedGroups : {};
    } catch {
      return {};
    }
  });
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});

  useEffect(() => {
    try {
      localStorage.setItem(
        "studio_sidebar_filters_v1",
        JSON.stringify({
          statuses: selectedStatuses,
          languages: selectedLanguages,
          checklist: selectedChecklist,
          categories: selectedCategories,
          sortBy,
          pinnedSlugs,
          groupByCategory,
          collapsedGroups,
        })
      );
    } catch {
      // ignore storage errors
    }
  }, [
    selectedStatuses,
    selectedLanguages,
    selectedChecklist,
    selectedCategories,
    sortBy,
    pinnedSlugs,
    groupByCategory,
    collapsedGroups,
  ]);

  const togglePin = useCallback((slug: string) => {
    setPinnedSlugs((prev) =>
      prev.includes(slug) ? prev.filter((s) => s !== slug) : [slug, ...prev]
    );
  }, []);
  const [showFilterPopup, setShowFilterPopup] = useState(false);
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
    const [h, projs, profs, setts, cats] = await Promise.all([
      api.health(),
      api.listProjects(),
      api.getProfiles(),
      api.getSettings(),
      api.getCategories().catch(() => []),
    ]);
    setDefinitions(h.steps);
    setProjects(projs);
    setProfiles(profs);
    setSettings(setts);
    setCategories(cats);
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

  const handleReloadProjects = useCallback(async () => {
    setReloadingProjects(true);
    try {
      const [projs, cats] = await Promise.all([
        api.listProjects(),
        api.getCategories().catch(() => null),
      ]);
      setProjects(projs);
      if (cats) setCategories(cats);
      if (view === "project" && activeSlug) {
        await loadProject(activeSlug);
      }
    } finally {
      setTimeout(() => setReloadingProjects(false), 300);
    }
  }, [view, activeSlug, loadProject]);

  const allCategories = React.useMemo(() => {
    const out: string[] = [];
    const seen = new Set<string>();
    for (const c of categories) {
      const clean = c.trim();
      if (clean && !seen.has(clean.toLowerCase())) {
        seen.add(clean.toLowerCase());
        out.push(clean);
      }
    }
    for (const p of projects) {
      const clean = (p.category || "").trim();
      if (clean && !seen.has(clean.toLowerCase())) {
        seen.add(clean.toLowerCase());
        out.push(clean);
      }
    }
    return out;
  }, [categories, projects]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "F5") {
        e.preventDefault();
        handleReloadProjects();
      }
    };
    const onFocus = () => {
      handleReloadProjects();
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("focus", onFocus);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("focus", onFocus);
    };
  }, [handleReloadProjects]);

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
      <HotNoteModal open={showHotNote} onClose={() => setShowHotNote(false)} />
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
            <div className="flex items-center gap-0.5">
              <button
                type="button"
                onClick={async () => {
                  setSyncingSheet(true);
                  try {
                    const r = await api.syncSheets();
                    if (r.url) await api.openUrl(r.url);
                  } catch {
                    setView("settings");
                  } finally {
                    setSyncingSheet(false);
                  }
                }}
                disabled={syncingSheet}
                title={lang === "vi" ? "Đồng bộ & mở Google Sheet quản lý kênh" : "Sync & open Google Sheet"}
                className="p-1 rounded text-emerald-700 dark:text-emerald-400 hover:bg-emerald-50 dark:hover:bg-emerald-950/40 disabled:opacity-50"
              >
                <FileSpreadsheet className={`w-3.5 h-3.5 ${syncingSheet ? "animate-pulse" : ""}`} />
              </button>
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
          </div>
          <div className="relative flex items-center gap-1.5">
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={lang === "vi" ? "Tìm #007 hoặc tên dự án..." : "Search #007 or title..."}
              className="flex-1 min-w-0 px-2.5 py-1 text-[11px] rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100 focus:outline-none focus:ring-1 focus:ring-ink/30"
            />
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              title={lang === "vi" ? "Sắp xếp danh sách" : "Sort projects"}
              className="shrink-0 max-w-[92px] px-1.5 py-1 text-[10px] rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-200"
            >
              <option value="updated_desc">{lang === "vi" ? "Mới nhất" : "Updated"}</option>
              <option value="stt_asc">{lang === "vi" ? "STT ↑" : "STT ↑"}</option>
              <option value="stt_desc">{lang === "vi" ? "STT ↓" : "STT ↓"}</option>
              <option value="abc_asc">{lang === "vi" ? "A → Z" : "A → Z"}</option>
            </select>
            <button
              type="button"
              onClick={() => setGroupByCategory((v) => !v)}
              title={
                lang === "vi"
                  ? groupByCategory
                    ? "Đang nhóm theo thư mục (bấm để xem danh sách phẳng)"
                    : "Bật nhóm dự án theo thư mục"
                  : groupByCategory
                  ? "Grouped by folder (click for flat list)"
                  : "Group projects by folder"
              }
              className={`shrink-0 p-1.5 rounded border transition-colors ${
                groupByCategory
                  ? "border-accent/60 bg-accent/15 text-accent"
                  : "border-line dark:border-graphite-line bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-white"
              }`}
            >
              <Folder className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setShowFilterPopup((v) => !v)}
              title={lang === "vi" ? "Lọc theo danh mục, trạng thái & checklist" : "Filter by category, status & checklist"}
              className={`shrink-0 relative p-1.5 rounded border transition-colors ${
                selectedStatuses.length + selectedLanguages.length + selectedChecklist.length + selectedCategories.length > 0
                  ? "border-ink dark:border-stone-200 bg-ink dark:bg-stone-100 text-white dark:text-ink"
                  : "border-line dark:border-graphite-line bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-white"
              }`}
            >
              <SlidersHorizontal className="w-3.5 h-3.5" />
              {selectedStatuses.length + selectedLanguages.length + selectedChecklist.length + selectedCategories.length > 0 && (
                <span className="absolute -top-1.5 -right-1.5 min-w-[14px] h-[14px] px-0.5 rounded-full bg-accent text-white text-[9px] font-bold flex items-center justify-center">
                  {selectedStatuses.length + selectedLanguages.length + selectedChecklist.length + selectedCategories.length}
                </span>
              )}
            </button>

            {showFilterPopup && (
              <div className="absolute right-0 top-full mt-1.5 w-64 z-50 rounded-lg border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface shadow-lg p-3 space-y-2.5 max-h-[75vh] overflow-y-auto">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold text-ink dark:text-stone-100">
                    {lang === "vi" ? "Lọc dự án (chọn nhiều)" : "Filter Projects"}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedStatuses([]);
                      setSelectedLanguages([]);
                      setSelectedChecklist([]);
                      setSelectedCategories([]);
                    }}
                    className="text-[10px] text-accent hover:underline"
                  >
                    {lang === "vi" ? "Tất cả" : "Reset"}
                  </button>
                </div>

                {/* Categories Filter & Quick Create */}
                <div className="space-y-1.5 pb-2 border-b border-line dark:border-graphite-line">
                  <div className="text-[10px] uppercase tracking-wider text-muted font-semibold">
                    {lang === "vi" ? "Danh mục" : "Categories"}
                  </div>
                  {allCategories.length > 0 ? (
                    <div className="space-y-1 max-h-32 overflow-y-auto">
                      {allCategories.map((cat) => {
                        const checked = selectedCategories.includes(cat);
                        return (
                          <div key={cat} className="flex items-center justify-between gap-1">
                            <label className="flex items-center gap-1.5 text-[11px] text-ink dark:text-stone-200 cursor-pointer min-w-0">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() =>
                                  setSelectedCategories((prev) =>
                                    checked ? prev.filter((x) => x !== cat) : [...prev, cat]
                                  )
                                }
                                className="rounded border-line accent-ink"
                              />
                              <span className="truncate">{cat}</span>
                            </label>
                            <button
                              type="button"
                              onClick={async () => {
                                const next = await api.deleteCategory(cat);
                                setCategories(next);
                                setSelectedCategories((prev) => prev.filter((x) => x !== cat));
                              }}
                              title={lang === "vi" ? "Xóa danh mục" : "Delete category"}
                              className="text-[10px] text-muted hover:text-red-500 px-1"
                            >
                              ×
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="text-[10px] text-muted italic">
                      {lang === "vi" ? "Chưa có danh mục nào" : "No categories yet"}
                    </div>
                  )}
                  <div className="flex items-center gap-1 pt-0.5">
                    <input
                      type="text"
                      value={newCatInput}
                      onChange={(e) => setNewCatInput(e.target.value)}
                      placeholder={lang === "vi" ? "Tên danh mục mới..." : "New category..."}
                      className="flex-1 min-w-0 px-2 py-1 text-[10px] rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                    />
                    <button
                      type="button"
                      disabled={!newCatInput.trim()}
                      onClick={async () => {
                        const next = await api.createCategory(newCatInput.trim());
                        setCategories(next);
                        setNewCatInput("");
                      }}
                      className="px-2 py-1 rounded bg-ink dark:bg-stone-100 text-white dark:text-ink text-[10px] font-medium disabled:opacity-40"
                    >
                      +
                    </button>
                  </div>
                </div>

                <div className="space-y-1">
                  <div className="text-[10px] uppercase tracking-wider text-muted font-semibold">
                    {lang === "vi" ? "Ngôn ngữ" : "Language"}
                  </div>
                  <div className="grid grid-cols-2 gap-1">
                    {[
                      { k: "vi", label: "🇻🇳 Tiếng Việt" },
                      { k: "en", label: "🇺🇸 English" },
                    ].map((l) => {
                      const checked = selectedLanguages.includes(l.k);
                      return (
                        <label
                          key={l.k}
                          className="flex items-center gap-1.5 text-[11px] text-ink dark:text-stone-200 cursor-pointer py-0.5"
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              setSelectedLanguages((prev) =>
                                checked ? prev.filter((x) => x !== l.k) : [...prev, l.k]
                              )
                            }
                            className="rounded border-line accent-ink"
                          />
                          <span>{l.label}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-1">
                  <div className="text-[10px] uppercase tracking-wider text-muted font-semibold">
                    {lang === "vi" ? "Trạng thái" : "Status"}
                  </div>
                  <div className="grid grid-cols-2 gap-1">
                    {PROJECT_STATUS_LIST.map((st) => {
                      const checked = selectedStatuses.includes(st.key);
                      return (
                        <label
                          key={st.key}
                          className="flex items-center gap-1.5 text-[11px] text-ink dark:text-stone-200 cursor-pointer py-0.5"
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              setSelectedStatuses((prev) =>
                                checked ? prev.filter((k) => k !== st.key) : [...prev, st.key]
                              )
                            }
                            className="rounded border-line accent-ink"
                          />
                          <span className="truncate">{lang === "vi" ? st.labelVi : st.labelEn}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>

                <div className="pt-2 border-t border-line dark:border-graphite-line space-y-1">
                  <div className="text-[10px] uppercase tracking-wider text-muted font-semibold">
                    {lang === "vi" ? "Checklist thành phẩm" : "Publish Checklist"}
                  </div>
                  <div className="grid grid-cols-2 gap-1">
                    {[
                      { k: "in_review", vi: "Đang review", en: "In review", danger: false },
                      { k: "uploaded_main", vi: "Đăng video gốc", en: "Main uploaded", danger: false },
                      { k: "uploaded_short", vi: "Đăng short", en: "Short uploaded", danger: false },
                      { k: "uploaded_tiktok", vi: "Đăng tiktok", en: "TikTok uploaded", danger: false },
                      { k: "comment_youtube", vi: "Comment YouTube", en: "Comment YT", danger: false },
                      { k: "comment_short", vi: "Comment short", en: "Comment Short", danger: false },
                      { k: "comment_tiktok", vi: "Comment tiktok", en: "Comment TikTok", danger: false },
                      { k: "needs_check", vi: "Cần check", en: "Needs check", danger: true },
                    ].map((item) => {
                      const checked = selectedChecklist.includes(item.k);
                      return (
                        <label
                          key={item.k}
                          className={`flex items-center gap-1.5 text-[11px] cursor-pointer ${
                            item.danger ? "text-red-600 dark:text-red-400 font-medium" : "text-ink dark:text-stone-200"
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              setSelectedChecklist((prev) =>
                                checked ? prev.filter((x) => x !== item.k) : [...prev, item.k]
                              )
                            }
                            className={`rounded border-line ${item.danger ? "accent-red-600" : "accent-ink"}`}
                          />
                          <span className="truncate">{lang === "vi" ? item.vi : item.en}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => setShowFilterPopup(false)}
                  className="w-full py-1 rounded bg-ink dark:bg-stone-100 text-white dark:text-ink text-[11px] font-medium"
                >
                  {lang === "vi" ? "Đóng" : "Done"}
                </button>
              </div>
            )}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-2 space-y-0.5">
          {(() => {
            const list = projects
              .filter((p) => {
              if (
                selectedStatuses.length > 0 &&
                !selectedStatuses.includes(p.project_status as ProjectStatusKey)
              ) {
                return false;
              }
              if (
                selectedLanguages.length > 0 &&
                !selectedLanguages.includes((p.language || "en").toLowerCase())
              ) {
                return false;
              }
              if (
                selectedChecklist.length > 0 &&
                !selectedChecklist.every((k) => Boolean(p.publish_checklist?.[k]))
              ) {
                return false;
              }
              if (
                selectedCategories.length > 0 &&
                !selectedCategories.some((sel) => {
                  const cat = p.category || "";
                  return cat === sel || cat.startsWith(`${sel} / `);
                })
              ) {
                return false;
              }
              const q = searchQuery.trim().toLowerCase();
              if (!q) return true;
              return (
                p.title.toLowerCase().includes(q) ||
                p.slug.toLowerCase().includes(q) ||
                (p.number_label || "").toLowerCase().includes(q) ||
                (p.category || "").toLowerCase().includes(q)
              );
            })
            .sort((a, b) => {
              const aPin = pinnedSlugs.includes(a.slug) ? 1 : 0;
              const bPin = pinnedSlugs.includes(b.slug) ? 1 : 0;
              if (aPin !== bPin) return bPin - aPin;
              if (sortBy === "stt_asc") {
                return (a.number ?? 999999) - (b.number ?? 999999);
              }
              if (sortBy === "stt_desc") {
                return (b.number ?? 0) - (a.number ?? 0);
              }
              if (sortBy === "abc_asc") {
                return a.title.localeCompare(b.title, "vi", { sensitivity: "base" });
              }
              return (b.updated_at || "").localeCompare(a.updated_at || "");
            });

            const renderProjectRow = (p: ProjectSummary, idx: number, compactGroup = false) => {
              const active = view === "project" && activeSlug === p.slug;
              const isPinned = pinnedSlugs.includes(p.slug);
              const sttLabel =
                p.number_label || `#${String(projects.length - idx).padStart(3, "0")}`;
              return (
                <div
                  key={p.slug}
                  role="button"
                  tabIndex={0}
                  title={p.title}
                  onClick={() => {
                    setActiveSlug(p.slug);
                    setView("project");
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setActiveSlug(p.slug);
                      setView("project");
                    }
                  }}
                  className={`group w-full text-left px-2.5 py-2 rounded-md transition-colors cursor-pointer ${
                    active
                      ? "bg-stone-100 dark:bg-stone-800 text-ink dark:text-white"
                      : "hover:bg-stone-50 dark:hover:bg-stone-800/50 text-stone-700 dark:text-stone-300"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          togglePin(p.slug);
                        }}
                        title={
                          isPinned
                            ? lang === "vi"
                              ? "Bỏ ghim dự án"
                              : "Unpin project"
                            : lang === "vi"
                            ? "Ghim dự án lên đầu"
                            : "Pin project to top"
                        }
                        className={`shrink-0 p-0.5 rounded transition-opacity ${
                          isPinned
                            ? "text-amber-500 opacity-100"
                            : "text-muted opacity-40 hover:opacity-100 hover:text-amber-500"
                        }`}
                      >
                        <Star className={`w-3 h-3 ${isPinned ? "fill-amber-400" : ""}`} />
                      </button>
                      <span className="shrink-0 font-mono text-[10px] font-semibold px-1 py-0.5 rounded bg-stone-200/80 dark:bg-stone-700/80 text-ink dark:text-stone-200">
                        {sttLabel}
                      </span>
                      <span
                        className={`shrink-0 font-mono text-[9px] font-bold px-1 py-0.5 rounded ${
                          (p.language || "en") === "vi"
                            ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                            : "bg-sky-100 text-sky-800 dark:bg-sky-950/60 dark:text-sky-300"
                        }`}
                      >
                        {(p.language || "en").toUpperCase()}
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
                  <div className="flex items-center justify-between gap-2 mt-1 pl-4">
                    <div className="flex items-center gap-1.5 min-w-0">
                      {!compactGroup && p.category && (
                        <span className="shrink-0 px-1.5 py-0.2 rounded bg-violet-100 text-violet-800 dark:bg-violet-950/60 dark:text-violet-300 text-[9px] font-medium truncate max-w-[90px]">
                          {p.category}
                        </span>
                      )}
                      <div className="text-[10px] font-mono text-muted truncate">{p.slug}</div>
                    </div>
                    <StatusPill status={p.project_status} lang={lang} compact />
                  </div>
                </div>
              );
            };

            if (!groupByCategory) {
              return list.map((p, idx) => renderProjectRow(p, idx, false));
            }

            const pinnedItems = list.filter((p) => pinnedSlugs.includes(p.slug));
            const unpinnedItems = list.filter((p) => !pinnedSlugs.includes(p.slug));
            const groupMap = new Map<string, ProjectSummary[]>();
            for (const p of unpinnedItems) {
              const gName = (p.category || "").trim() || (lang === "vi" ? "Chưa phân loại" : "Uncategorized");
              const arr = groupMap.get(gName) || [];
              arr.push(p);
              groupMap.set(gName, arr);
            }
            const groupEntries = Array.from(groupMap.entries());
            const GROUP_LIMIT = 7;

            return (
              <div className="space-y-1.5">
                {pinnedItems.length > 0 && (
                  <div className="space-y-0.5">
                    <button
                      type="button"
                      onClick={() =>
                        setCollapsedGroups((prev) => ({
                          ...prev,
                          __pinned__: !prev.__pinned__,
                        }))
                      }
                      className="w-full flex items-center justify-between gap-1.5 px-2 py-1 rounded text-[11px] font-semibold text-amber-600 dark:text-amber-400 hover:bg-stone-50 dark:hover:bg-stone-800/40"
                    >
                      <span className="flex items-center gap-1.5 min-w-0">
                        <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400 shrink-0" />
                        <span className="truncate">{lang === "vi" ? "Đã ghim" : "Pinned"}</span>
                        <span className="text-[10px] font-mono opacity-75">({pinnedItems.length})</span>
                      </span>
                      {collapsedGroups.__pinned__ ? (
                        <ChevronRight className="w-3.5 h-3.5 shrink-0 opacity-70" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5 shrink-0 opacity-70" />
                      )}
                    </button>
                    {!collapsedGroups.__pinned__ && (
                      <div className="pl-1.5 space-y-0.5 border-l border-amber-400/30 ml-2.5">
                        {pinnedItems.map((p, idx) => renderProjectRow(p, idx, false))}
                      </div>
                    )}
                  </div>
                )}

                {groupEntries.map(([gName, items]) => {
                  const isCollapsed = Boolean(collapsedGroups[gName]);
                  const isExpanded = Boolean(expandedGroups[gName]);
                  const visibleItems = isExpanded ? items : items.slice(0, GROUP_LIMIT);
                  const hiddenCount = Math.max(0, items.length - GROUP_LIMIT);
                  return (
                    <div key={gName} className="space-y-0.5">
                      <button
                        type="button"
                        onClick={() =>
                          setCollapsedGroups((prev) => ({
                            ...prev,
                            [gName]: !prev[gName],
                          }))
                        }
                        className="w-full flex items-center justify-between gap-1.5 px-2 py-1 rounded text-[11px] font-medium text-muted hover:text-ink dark:hover:text-stone-100 hover:bg-stone-50 dark:hover:bg-stone-800/40"
                      >
                        <span className="flex items-center gap-1.5 min-w-0">
                          {isCollapsed ? (
                            <Folder className="w-3.5 h-3.5 shrink-0 text-stone-400" />
                          ) : (
                            <FolderOpen className="w-3.5 h-3.5 shrink-0 text-stone-400" />
                          )}
                          <span className="truncate">{gName}</span>
                          <span className="text-[10px] font-mono opacity-65">({items.length})</span>
                        </span>
                        {isCollapsed ? (
                          <ChevronRight className="w-3.5 h-3.5 shrink-0 opacity-60" />
                        ) : (
                          <ChevronDown className="w-3.5 h-3.5 shrink-0 opacity-60" />
                        )}
                      </button>
                      {!isCollapsed && (
                        <div className="pl-1.5 space-y-0.5 border-l border-line/70 dark:border-graphite-line/70 ml-2.5">
                          {visibleItems.map((p, idx) => renderProjectRow(p, idx, true))}
                          {hiddenCount > 0 && (
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedGroups((prev) => ({
                                  ...prev,
                                  [gName]: !prev[gName],
                                }))
                              }
                              className="w-full text-left px-2.5 py-1 rounded text-[11px] font-medium text-muted hover:text-accent hover:bg-stone-50 dark:hover:bg-stone-800/40 transition-colors"
                            >
                              {isExpanded
                                ? lang === "vi"
                                  ? "Thu gọn"
                                  : "Show less"
                                : lang === "vi"
                                ? `Xem thêm ${hiddenCount} dự án`
                                : `Show ${hiddenCount} More`}
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })()}
        </div>

        <div className="p-2 border-t border-line dark:border-graphite-line space-y-0.5">
          <button
            onClick={() => setShowHotNote(true)}
            className="w-full flex items-center gap-2 px-3 py-1.5 rounded-md text-xs font-semibold text-amber-600 dark:text-amber-400 hover:bg-amber-50 dark:hover:bg-amber-950/30 transition"
          >
            <StickyNote className="w-3.5 h-3.5" />
            {lang === "vi" ? "Hot Note · Lịch đăng" : "Hot Notes & Schedule"}
          </button>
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
            defaultKokoroVoice={settings?.kokoro_tts_voice || "am_michael"}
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
            categories={allCategories}
            onCategoriesUpdated={setCategories}
            onRefresh={() => {
              loadProject(activeSlug);
              api.listProjects().then(setProjects);
            }}
            onDeleted={async () => {
              const projs = await api.listProjects();
              setProjects(projs);
              setProjectState(null);
              setArtifacts(null);
              if (projs.length > 0) {
                setActiveSlug(projs[0].slug);
                setView("project");
              } else {
                setActiveSlug(null);
                setView("new");
              }
            }}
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
