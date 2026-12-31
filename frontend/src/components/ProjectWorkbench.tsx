import React, { useEffect, useRef, useState } from "react";
import {
  Bell,
  BellOff,
  Check,
  Copy,
  Download,
  ExternalLink,
  FileText,
  FolderOpen,
  Image as ImageIcon,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  Save,
  Square,
  Terminal,
  Trash2,
  Upload,
  Youtube,
} from "lucide-react";
import { api } from "../api";
import { dict, type Lang } from "../i18n";
import type { ImagesStatus, ProjectArtifacts, ProjectState, StepDefinition } from "../types";
import { PipelineStrip } from "./PipelineStrip";
import { CharacterCastPanel } from "./CharacterCastPanel";

function getDefaultYouTubeSchedule(isVi: boolean): string {
  const targetHour = isVi ? 19 : 5; // 19:00 VN for VI; 05:00 VN (~17:00 US East) for EN
  const now = new Date();
  // Default +2 days from today so YouTube has time to process HD/captions/checks before going public
  const cand = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 2, targetHour, 0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${cand.getFullYear()}-${pad(cand.getMonth() + 1)}-${pad(cand.getDate())}T${pad(cand.getHours())}:${pad(cand.getMinutes())}`;
}
import { StatusPicker } from "./StatusBadge";

function playChime() {
  try {
    const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    [523.25, 659.25].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.08, ctx.currentTime + i * 0.14);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + i * 0.14 + 0.35);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + i * 0.14);
      osc.stop(ctx.currentTime + i * 0.14 + 0.36);
    });
  } catch {
    // Ignore audio context autoplay errors
  }
}

interface Props {
  lang: Lang;
  slug: string;
  definitions: StepDefinition[];
  liveState: ProjectState | null;
  artifacts: ProjectArtifacts | null;
  categories?: string[];
  onCategoriesUpdated?: (cats: string[]) => void;
  onRefresh: () => void;
  onDeleted?: (slug: string) => void;
}

const CopyBox: React.FC<{ label: string; value: string; mono?: boolean; rows?: number }> = ({
  label,
  value,
  mono = false,
  rows = 3,
}) => {
  const [copied, setCopied] = useState(false);
  const doCopy = () => {
    navigator.clipboard.writeText(value);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-muted uppercase tracking-wider">{label}</span>
        <button
          onClick={doCopy}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium border border-line dark:border-graphite-line hover:bg-stone-100 dark:hover:bg-stone-800 text-ink dark:text-stone-200"
        >
          {copied ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <textarea
        readOnly
        rows={rows}
        value={value}
        className={`w-full p-2.5 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-200 resize-none ${
          mono ? "font-mono" : ""
        }`}
      />
    </div>
  );
};

export const ProjectWorkbench: React.FC<Props> = ({
  lang,
  slug,
  definitions,
  liveState,
  artifacts,
  categories = [],
  onCategoriesUpdated,
  onRefresh,
  onDeleted,
}) => {
  const t = dict[lang];
  const [creatingCat, setCreatingCat] = useState(false);
  const [newCatName, setNewCatName] = useState("");
  const [nativeShortsBusy, setNativeShortsBusy] = useState(false);
  const [nativeShortsMsg, setNativeShortsMsg] = useState("");
  const [nativeShortsCount, setNativeShortsCount] = useState<number>(0);
  const [nativeShortsPlan, setNativeShortsPlan] = useState<any[]>([]);
  const [nativeShortsRecReason, setNativeShortsRecReason] = useState<string>("");
  const [copiedShortFolder, setCopiedShortFolder] = useState<number | null>(null);
  const [activeShortPreviewSlot, setActiveShortPreviewSlot] = useState<number | null>(null);
  const [activeShortSeoSlot, setActiveShortSeoSlot] = useState<number | null>(null);
  const [shortSeoDrafts, setShortSeoDrafts] = useState<Record<number, { title: string; desc: string; tags: string; comment: string; publishAt: string; thumb: string }>>({});
  const [uploadingShortSlot, setUploadingShortSlot] = useState<number | null>(null);

  useEffect(() => {
    setNativeShortsPlan([]);
    setNativeShortsRecReason("");
    setActiveShortPreviewSlot(null);
    api.getNativeShortsPlan(slug).then((p) => {
      if (p?.shorts?.length) {
        setNativeShortsPlan(p.shorts);
        setNativeShortsRecReason(p.recommended_reason || "");
      }
    }).catch(() => {});
  }, [slug]);
  const [selectedStep, setSelectedStep] = useState<string>("audit_meta");
  const [activeTab, setActiveTab] = useState<"review" | "seo" | "script" | "srt">("review");
  const [scriptDraft, setScriptDraft] = useState("");
  const [savingScript, setSavingScript] = useState(false);
  const [srtDraft, setSrtDraft] = useState("");
  const [savingSrt, setSavingSrt] = useState(false);
  const [srtSavedMsg, setSrtSavedMsg] = useState("");
  const [qaActing, setQaActing] = useState(false);
  const [busyRegenComment, setBusyRegenComment] = useState(false);
  const [commentQaMsg, setCommentQaMsg] = useState("");
  const [busyTiktok, setBusyTiktok] = useState(false);
  const [ytStatus, setYtStatus] = useState<import("../types").YouTubeStatus | null>(null);
  const [ytAccountId, setYtAccountId] = useState<string>("");
  const [ytTarget, setYtTarget] = useState<"main" | "short" | "both">("main");
  const [ytMode, setYtMode] = useState<"private" | "schedule" | "unlisted" | "public">("schedule");
  const [ytScheduleLocal, setYtScheduleLocal] = useState(() => getDefaultYouTubeSchedule(true));
  const [ytThumb, setYtThumb] = useState("");
  const [ytShortThumb, setYtShortThumb] = useState("");
  const [ytPostComment, setYtPostComment] = useState(true);
  const [ytLocalizationPreset, setYtLocalizationPreset] = useState<"none" | "high_rpm" | "global_15">("none");
  const [shortThumbBusy, setShortThumbBusy] = useState(false);
  const [shortThumbMsg, setShortThumbMsg] = useState("");
  const [shortThumbPath, setShortThumbPath] = useState("");
  const [shortThumbTargetDir, setShortThumbTargetDir] = useState<"src" | "out">("src");
  const [shortFolderCopied, setShortFolderCopied] = useState(false);
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const shortThumbInputRef = useRef<HTMLInputElement | null>(null);
  const [ytUploading, setYtUploading] = useState(false);
  const [ytProgress, setYtProgress] = useState(0);
  const [ytProgressMsg, setYtProgressMsg] = useState("");
  const [ytResult, setYtResult] = useState<{
    url: string;
    studio_url: string;
    publish_at: string;
    account_name?: string;
  } | null>(null);
  const [ytRecords, setYtRecords] = useState<{
    main?: { url: string; studio_url: string; account_name?: string };
    short?: { url: string; studio_url: string; account_name?: string };
  } | null>(null);
  const [ytErr, setYtErr] = useState("");

  useEffect(() => {
    const onF5 = (e: KeyboardEvent) => {
      if (e.key === "F5") {
        setRefreshing(true);
        setRefreshNonce(Date.now());
        api.getImagesStatus(slug).then(setImgStatus).catch(() => {});
        setTimeout(() => setRefreshing(false), 500);
      }
    };
    window.addEventListener("keydown", onF5);
    return () => window.removeEventListener("keydown", onF5);
  }, [slug]);

  useEffect(() => {
    api
      .getYouTubeStatus()
      .then((st) => {
        setYtStatus(st);
        const connected = (st.accounts || []).filter((a) => a.connected);
        if (connected.length > 0) {
          const isViProj = (liveState?.language || "").toLowerCase() === "vi";
          const langMatch = connected.find((a) => {
            const nm = `${a.name} ${a.channel_title || ""}`.toLowerCase();
            return isViProj
              ? nm.includes("(vi)") || nm.includes("việt") || nm.includes("kiến thức") || nm.includes("mèo")
              : nm.includes("(en)") || nm.includes("history") || nm.includes("english");
          });
          setYtAccountId((langMatch || connected[0]).id);
        }
      })
      .catch(() => {});
  }, [slug, liveState?.language]);

  useEffect(() => {
    setYtResult(null);
    setYtRecords(null);
    setYtErr("");
    setYtUploading(false);
    setYtProgress(0);
    setYtProgressMsg("");
    api
      .getYouTubeUploadStatus(slug)
      .then((st) => {
        if (st.result) setYtResult(st.result);
        if (st.records) setYtRecords(st.records);
        if (st.status === "running") {
          setYtUploading(true);
          setYtProgress(st.progress || 5);
          setYtProgressMsg(st.message || "");
        } else if (st.status === "error" && st.error) {
          setYtErr(st.error);
        }
      })
      .catch(() => {});
  }, [slug]);

  useEffect(() => {
    if (!ytUploading) return;
    const id = setInterval(() => {
      api
        .getYouTubeUploadStatus(slug)
        .then((st) => {
          setYtProgress(st.progress || 0);
          setYtProgressMsg(st.message || "");
          if (st.status === "done") {
            setYtUploading(false);
            if (st.result) setYtResult(st.result);
            if (st.records) setYtRecords(st.records);
            onRefresh();
          } else if (st.status === "error") {
            setYtUploading(false);
            setYtErr(st.error || st.message || "YouTube upload failed");
          }
        })
        .catch(() => {});
    }, 1500);
    return () => clearInterval(id);
  }, [ytUploading, slug]);
  const [syncingFlow, setSyncingFlow] = useState(false);
  const [copiedFolder, setCopiedFolder] = useState(false);
  const [copiedPromptPath, setCopiedPromptPath] = useState(false);
  const [hookVideoPath, setHookVideoPath] = useState("");
  const [hookVideoMsg, setHookVideoMsg] = useState("");
  const [motionNotice, setMotionNotice] = useState<string>("");
  const [copiedSuppFolder, setCopiedSuppFolder] = useState(false);
  const [showLogs, setShowLogs] = useState(true);
  const [soundEnabled, setSoundEnabled] = useState(true);
  const [imgStatus, setImgStatus] = useState<ImagesStatus | null>(null);
  const [showGallery, setShowGallery] = useState(false);
  const [zoomImage, setZoomImage] = useState<string | null>(null);
  const [suppFolder, setSuppFolder] = useState("");
  const [flowActionMsg, setFlowActionMsg] = useState("");
  const [busyFlowAction, setBusyFlowAction] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deletingProject, setDeletingProject] = useState(false);
  const [flowProfiles, setFlowProfiles] = useState<import("../types").FlowAccountProfile[]>([]);
  const [selectedFlowProfile, setSelectedFlowProfile] = useState<string>("");
  const [flowAutoStatus, setFlowAutoStatus] = useState<{
    status: string;
    message?: string;
    active_profile?: { name?: string; email?: string; profile_dir?: string; browser?: string };
  } | null>(null);
  const prevStepStatusesRef = useRef<Record<string, string>>({});
  const logEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (artifacts?.script_text != null) {
      setScriptDraft(artifacts.script_text);
    }
  }, [slug, artifacts?.script_text]);

  useEffect(() => {
    if (artifacts?.srt_preview != null) {
      setSrtDraft(artifacts.srt_preview);
    }
  }, [slug, artifacts?.srt_preview]);

  useEffect(() => {
    const folderBase =
      liveState?.slug === slug && liveState?.flow_folder_name
        ? liveState.flow_folder_name
        : slug;
    setSuppFolder(`${folderBase}-bosung`);
    setFlowActionMsg("");
    setConfirmDelete(false);
  }, [slug, liveState?.slug, liveState?.flow_folder_name]);

  useEffect(() => {
    api.getImagesStatus(slug).then(setImgStatus).catch(() => setImgStatus(null));
  }, [slug, liveState?.updated_at, artifacts?.image_count, artifacts?.thumbnails?.length]);

  useEffect(() => {
    api
      .getSettings()
      .then((s) => {
        const enabled = (s.flow_accounts || []).filter((a) => a.enabled !== false);
        if (enabled.length > 0) {
          setFlowProfiles(enabled);
          setSelectedFlowProfile((prev) => prev || enabled[0].profile_dir);
        } else {
          api.getFlowProfiles("chrome").then((list) => {
            setFlowProfiles(list);
            if (list.length > 0) setSelectedFlowProfile((prev) => prev || list[0].profile_dir);
          });
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    api.getFlowAutoStatus(slug).then(setFlowAutoStatus).catch(() => {});
  }, [slug]);

  useEffect(() => {
    const st = flowAutoStatus?.status;
    if (st !== "pending" && st !== "running" && st !== "switching") return;
    const id = setInterval(() => {
      api
        .getFlowAutoStatus(slug)
        .then((res) => {
          setFlowAutoStatus(res);
          if (res.status === "done") onRefresh();
        })
        .catch(() => {});
    }, 2500);
    return () => clearInterval(id);
  }, [flowAutoStatus?.status, slug]);

  // Play gentle completion chime when Stage 5 -> waiting_flow or Stage 9 -> passed
  useEffect(() => {
    if (!liveState?.steps) return;
    const prev = prevStepStatusesRef.current;
    const curImg = liveState.steps["images"]?.status;
    const curAudit = liveState.steps["audit_meta"]?.status;
    if (
      soundEnabled &&
      ((prev["images"] === "running" && curImg === "waiting_flow") ||
        (prev["audit_meta"] === "running" && curAudit === "passed"))
    ) {
      playChime();
    }
    prevStepStatusesRef.current = {
      images: curImg || "",
      audit_meta: curAudit || "",
    };
  }, [liveState?.steps, soundEnabled]);

  useEffect(() => {
    if (liveState?.current_step) {
      setSelectedStep(liveState.current_step);
    }
  }, [liveState?.current_step]);

  useEffect(() => {
    if (!liveState) return;
    setYtScheduleLocal(getDefaultYouTubeSchedule(liveState.language === "vi"));
  }, [slug, liveState?.language]);

  const handleSelectStep = (stepId: string) => {
    setSelectedStep(stepId);
    if (stepId === "script" || stepId === "voice") {
      setActiveTab("script");
    } else if (stepId === "align") {
      setActiveTab("srt");
    } else if (stepId === "build" || stepId === "shorts" || stepId === "audit_meta") {
      setActiveTab("review");
    }
  };

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [liveState?.logs?.length]);

  if (!liveState || !artifacts) {
    return <div className="p-8 text-sm text-muted">Loading project…</div>;
  }

  const flowStep = liveState.steps["images"];
  const isWaitingFlow = flowStep?.status === "waiting_flow";
  const audit = artifacts.youtube_audit?.audit;
  const scriptQa = artifacts.script_qa || (liveState.steps["script_qa"]?.metrics?.total_score != null ? (liveState.steps["script_qa"].metrics as any) : null);
  const imageGuard = liveState.steps["build"]?.metrics?.image_guard;
  const ff = artifacts.youtube_audit?.ffprobe || liveState.steps["build"]?.metrics?.ffprobe;
  const seo = artifacts.youtube_metadata;
  const shortMeta = artifacts.short_metadata;
  const tiktokMeta = artifacts.tiktok_metadata;

  const handleSyncFlowNow = async () => {
    setSyncingFlow(true);
    setFlowActionMsg("");
    try {
      const res: any = await api.syncFlow(slug);
      if (res && res.started_build === false && Number(res.missing_count || 0) > 0) {
        setFlowActionMsg(
          lang === "vi"
            ? `Chưa đủ ảnh (thiếu ${res.missing_count} ảnh: ${res.missing_ranges}) — chưa chạy Build`
            : `Missing ${res.missing_count} image(s) (${res.missing_ranges}) — Build blocked`
        );
      }
      onRefresh();
    } finally {
      setSyncingFlow(false);
    }
  };

  const handleSaveScript = async () => {
    setSavingScript(true);
    try {
      await api.saveScript(slug, scriptDraft);
      onRefresh();
    } finally {
      setSavingScript(false);
    }
  };

  const handleSaveSrt = async () => {
    setSavingSrt(true);
    setSrtSavedMsg("");
    try {
      await api.saveSrt(slug, srtDraft);
      setSrtSavedMsg(lang === "vi" ? "Đã lưu output.srt!" : "Saved output.srt!");
      setTimeout(() => setSrtSavedMsg(""), 2500);
      onRefresh();
    } finally {
      setSavingSrt(false);
    }
  };

  const handleExportMissing = async () => {
    setBusyFlowAction(true);
    setFlowActionMsg("");
    try {
      const res = await api.exportMissingPrompts(slug);
      setFlowActionMsg(
        lang === "vi"
          ? `Đã xuất ${res.missing_count} prompt thiếu (${res.missing_ranges || "0"}) -> prompts_bosung_${slug}.txt`
          : `Exported ${res.missing_count} missing prompts (${res.missing_ranges || "0"})`
      );
    } catch (e: any) {
      setFlowActionMsg(e.message || "Export failed");
    } finally {
      setBusyFlowAction(false);
    }
  };

  const handleMergeSupplement = async () => {
    if (!suppFolder.trim()) return;
    setBusyFlowAction(true);
    setFlowActionMsg("");
    try {
      const res = await api.mergeSupplementFolder(slug, suppFolder.trim());
      setFlowActionMsg(
        lang === "vi"
          ? `Đã gộp ${res.merged_scenes} ảnh cảnh + ${res.merged_thumbs} thumbnail! Còn thiếu: ${res.remaining_missing}`
          : `Merged ${res.merged_scenes} scenes + ${res.merged_thumbs} thumbnails! Remaining: ${res.remaining_missing}`
      );
      api.getImagesStatus(slug).then(setImgStatus).catch(() => {});
      onRefresh();
    } catch (e: any) {
      setFlowActionMsg(e.message || "Merge failed");
    } finally {
      setBusyFlowAction(false);
    }
  };

  const isViVideo = liveState.language === "vi";
  const isPausedAfterScript =
    !liveState.is_running &&
    liveState.steps["script"]?.status === "passed" &&
    liveState.steps["voice"]?.status === "idle";

  const cacheBust = `${encodeURIComponent(liveState.updated_at || "1")}_${refreshNonce}`;

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Top Action Bar */}
      <div className="px-6 py-4 border-b border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2.5">
            {(() => {
              const m = liveState.slug.match(/^(\d+)[-_]/);
              return m ? (
                <span className="shrink-0 font-mono text-xs font-bold px-2 py-0.5 rounded bg-ink dark:bg-stone-100 text-white dark:text-ink">
                  #{m[1]}
                </span>
              ) : null;
            })()}
            <h1 className="text-base font-semibold text-ink dark:text-stone-100 truncate">
              {liveState.title}
            </h1>
            <StatusPicker
              status={
                liveState.project_status ||
                (liveState.uploaded_to_youtube
                  ? "approved"
                  : liveState.is_running
                  ? "in_progress"
                  : isWaitingFlow
                  ? "pending"
                  : "in_review")
              }
              lang={lang}
              onChange={(nextStatus) =>
                api.setProjectStatus(slug, nextStatus).then(onRefresh)
              }
            />
            {creatingCat ? (
              <div className="inline-flex items-center gap-1">
                <input
                  type="text"
                  value={newCatName}
                  onChange={(e) => setNewCatName(e.target.value)}
                  placeholder={lang === "vi" ? "Tên danh mục..." : "Category name..."}
                  className="px-2 py-0.5 text-[11px] rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite w-28"
                  autoFocus
                />
                <button
                  type="button"
                  onClick={async () => {
                    const name = newCatName.trim();
                    if (name) {
                      const nextCats = await api.createCategory(name);
                      onCategoriesUpdated?.(nextCats);
                      await api.setProjectCategory(slug, name);
                      onRefresh();
                    }
                    setNewCatName("");
                    setCreatingCat(false);
                  }}
                  className="px-1.5 py-0.5 rounded bg-ink dark:bg-stone-100 text-white dark:text-ink text-[10px] font-medium"
                >
                  {lang === "vi" ? "Lưu" : "Save"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setNewCatName("");
                    setCreatingCat(false);
                  }}
                  className="px-1 text-[11px] text-muted hover:text-ink"
                >
                  ×
                </button>
              </div>
            ) : (
              <select
                value={liveState.category || ""}
                onChange={async (e) => {
                  const val = e.target.value;
                  if (val === "__new__") {
                    setCreatingCat(true);
                    return;
                  }
                  await api.setProjectCategory(slug, val);
                  onRefresh();
                }}
                title={lang === "vi" ? "Gán danh mục cho dự án" : "Assign project category"}
                className="px-2 py-0.5 text-[11px] rounded border border-violet-300/70 dark:border-violet-800 bg-violet-50/70 dark:bg-violet-950/40 text-violet-900 dark:text-violet-200 font-medium"
              >
                <option value="">{lang === "vi" ? "📁 Chưa phân loại" : "📁 Uncategorized"}</option>
                {categories.map((c) => (
                  <option key={c} value={c}>
                    📁 {c}
                  </option>
                ))}
                {liveState.category && !categories.includes(liveState.category) && (
                  <option value={liveState.category}>📁 {liveState.category}</option>
                )}
                <option value="__new__">{lang === "vi" ? "+ Tạo danh mục mới..." : "+ New category..."}</option>
              </select>
            )}
            <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-stone-100 dark:bg-stone-800 text-muted border border-line dark:border-graphite-line">
              project/{liveState.slug}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setSoundEnabled((v) => !v)}
            title={
              soundEnabled
                ? lang === "vi"
                  ? "Âm báo hoàn thành: Đang bật"
                  : "Completion sound: On"
                : lang === "vi"
                ? "Âm báo hoàn thành: Đã tắt"
                : "Completion sound: Off"
            }
            className="p-1.5 rounded-md border border-line dark:border-graphite-line text-muted hover:text-ink dark:hover:text-white hover:bg-stone-50 dark:hover:bg-stone-800"
          >
            {soundEnabled ? <Bell className="w-3.5 h-3.5" /> : <BellOff className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => {
              setRefreshing(true);
              setRefreshNonce(Date.now());
              onRefresh();
              api.getImagesStatus(slug).then(setImgStatus).catch(() => {});
              setTimeout(() => setRefreshing(false), 500);
            }}
            title={lang === "vi" ? "Tải lại dữ liệu & ảnh mới từ ổ đĩa (F5)" : "Reload project data & images from disk (F5)"}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin text-accent" : ""}`} />
            {lang === "vi" ? "Làm mới (F5)" : "Refresh (F5)"}
          </button>
          <a
            href="https://studio.youtube.com"
            onClick={(e) => {
              e.preventDefault();
              api.openUrl("https://studio.youtube.com");
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800"
            title="YouTube Studio"
          >
            <Youtube className="w-3.5 h-3.5 text-red-600" />
            YT Studio
          </a>
          <button
            onClick={() => api.openFolder(slug, "out")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800"
          >
            <FolderOpen className="w-3.5 h-3.5" />
            {t.openOut}
          </button>
          {confirmDelete ? (
            <div className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-red-400 bg-red-50 dark:bg-red-950/40">
              <span className="text-[11px] font-medium text-red-700 dark:text-red-300">
                {lang === "vi" ? "Xóa vĩnh viễn?" : "Delete?"}
              </span>
              <button
                type="button"
                disabled={deletingProject}
                onClick={async () => {
                  setDeletingProject(true);
                  try {
                    await api.deleteProject(slug);
                    setConfirmDelete(false);
                    onDeleted?.(slug);
                  } finally {
                    setDeletingProject(false);
                  }
                }}
                className="px-2 py-0.5 rounded bg-red-600 text-white text-[11px] font-medium hover:bg-red-700 disabled:opacity-50"
              >
                {deletingProject ? "..." : lang === "vi" ? "Xác nhận" : "Confirm"}
              </button>
              <button
                type="button"
                disabled={deletingProject}
                onClick={() => setConfirmDelete(false)}
                className="px-1.5 py-0.5 rounded text-[11px] text-muted hover:text-ink dark:hover:text-white"
              >
                {lang === "vi" ? "Hủy" : "Cancel"}
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              title={lang === "vi" ? "Xóa dự án này khỏi ổ đĩa" : "Delete this project from disk"}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-muted hover:text-red-600 hover:border-red-300 dark:hover:border-red-800"
            >
              <Trash2 className="w-3.5 h-3.5" />
              {lang === "vi" ? "Xóa" : "Delete"}
            </button>
          )}
          {liveState.is_running ? (
            <button
              onClick={() => api.stopProject(slug).then(onRefresh)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-red-600 text-white text-xs font-medium hover:bg-red-700"
            >
              <Square className="w-3 h-3 fill-current" />
              {t.stopPipeline}
            </button>
          ) : (
            <button
              onClick={() => {
                const nextStep =
                  definitions.find(
                    (d) => d.id !== "topics" && liveState.steps[d.id]?.status !== "passed"
                  )?.id || "script";
                api.runProject(slug, { from_step: nextStep }).then(onRefresh);
              }}
              className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90"
            >
              <Play className="w-3 h-3 fill-current" />
              {t.runFullAuto}
            </button>
          )}
        </div>
      </div>

      {/* Main Scrollable Content */}
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
        {/* GitHub Actions Style Pipeline Bar */}
        <PipelineStrip
          definitions={definitions}
          steps={liveState.steps}
          selectedStep={selectedStep}
          onSelectStep={handleSelectStep}
          onRerunFrom={(stepId) => api.runProject(slug, { from_step: stepId }).then(onRefresh)}
          isRunning={liveState.is_running}
          uploadedToYoutube={Boolean(liveState.uploaded_to_youtube)}
          onToggleUploaded={() =>
            api.setUploaded(slug, !liveState.uploaded_to_youtube).then(onRefresh)
          }
        />

        {/* Stage 1 Topic Summary Card */}
        {selectedStep === "topics" && (
          <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1">
              <div className="text-xs font-semibold uppercase tracking-wider text-muted">
                Stage 1 · {lang === "vi" ? "Chủ đề & Định dạng" : "Topic & Profile"}
              </div>
              <div className="text-sm font-semibold text-ink dark:text-stone-100">
                {liveState.title}
              </div>
              <div className="text-xs text-muted font-mono">
                {liveState.slug} · {liveState.channel_profile || "default"} · {(liveState.language || "vi").toUpperCase()}
              </div>
            </div>
            <button
              type="button"
              onClick={() => api.runProject(slug, { from_step: "script" }).then(onRefresh)}
              disabled={liveState.is_running}
              className="px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-stone-900 text-xs font-medium disabled:opacity-50"
            >
              {lang === "vi" ? "Chạy lại từ Stage 2 (Kịch bản)" : "Re-run from Stage 2"}
            </button>
          </div>
        )}

        {/* Stage 2 Pause & Approve Banner */}
        {isPausedAfterScript && selectedStep === "script" && (
          <div className="bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-300 dark:border-emerald-800 rounded-lg p-3.5 flex flex-wrap items-center justify-between gap-3">
            <div className="text-xs text-emerald-900 dark:text-emerald-200">
              <span className="font-semibold">
                {lang === "vi"
                  ? "Đã hoàn tất Stage 2 (Kịch bản) — Đang tạm dừng để bạn duyệt!"
                  : "Stage 2 (Script) complete — Paused for your review!"}
              </span>{" "}
              {lang === "vi"
                ? "Hãy mở tab Kịch bản & Giọng đọc để đọc lướt/chỉnh sửa, sau đó bấm nút bên phải để chạy tiếp Stage 3 → 9."
                : "Review or edit your script in the Script tab, then click approve to continue Stage 3 → 9."}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setActiveTab("script")}
                className="px-3 py-1.5 rounded-md border border-emerald-400 dark:border-emerald-700 text-xs font-medium text-emerald-900 dark:text-emerald-200 hover:bg-emerald-100 dark:hover:bg-emerald-900/40"
              >
                {lang === "vi" ? "Xem kịch bản" : "Review Script"}
              </button>
              <button
                type="button"
                onClick={() => api.runProject(slug, { from_step: "voice" }).then(onRefresh)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700"
              >
                <Play className="w-3 h-3 fill-current" />
                {lang === "vi" ? "Duyệt & Chạy tiếp Stage 3" : "Approve & Run Stage 3"}
              </button>
            </div>
          </div>
        )}

        {/* Stage 2.5 Script QA Gate Card */}
        {selectedStep === "script_qa" && !scriptQa && (
          <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 flex items-center justify-between gap-3">
            <span className="text-xs text-muted">
              {lang === "vi"
                ? "Stage 2.5 (Script QA) chưa có dữ liệu chấm điểm cho dự án này."
                : "Stage 2.5 (Script QA) has not been run for this project yet."}
            </span>
            <button
              type="button"
              onClick={() => api.runProject(slug, { from_step: "script_qa" }).then(onRefresh)}
              disabled={liveState.is_running}
              className="px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-stone-900 text-xs font-medium disabled:opacity-50"
            >
              {lang === "vi" ? "Chạy Stage 2.5 (Script QA)" : "Run Stage 2.5 (Script QA)"}
            </button>
          </div>
        )}
        {selectedStep === "script_qa" && scriptQa && (
          <div className="bg-surface dark:bg-graphite-surface border border-amber-300 dark:border-amber-700 rounded-lg p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                    Stage 2.5 · Script QA Gate (Groq 50đ + Mistral 50đ)
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
                      scriptQa.passed
                        ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                        : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                    }`}
                  >
                    {scriptQa.passed ? "Passed (≥ 80)" : "Needs Polish (< 80)"}
                  </span>
                </div>
                <div className="text-[11px] text-muted mt-0.5 font-mono">
                  {scriptQa.word_count} words (target {scriptQa.target_range}) · Profile: {scriptQa.channel_profile}
                </div>
              </div>
              <div className="text-2xl font-bold font-mono text-ink dark:text-stone-100">
                {scriptQa.total_score}
                <span className="text-xs font-normal text-muted">/100</span>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="p-2.5 rounded bg-paper dark:bg-graphite border border-line dark:border-graphite-line">
                <div className="text-[11px] text-muted">Hook 15s (Groq)</div>
                <div className="font-mono font-bold text-ink dark:text-stone-100">{scriptQa.hook_score}/25</div>
              </div>
              <div className="p-2.5 rounded bg-paper dark:bg-graphite border border-line dark:border-graphite-line">
                <div className="text-[11px] text-muted">Spoken Rhythm (Groq)</div>
                <div className="font-mono font-bold text-ink dark:text-stone-100">{scriptQa.spoken_rhythm_score}/25</div>
              </div>
              <div className="p-2.5 rounded bg-paper dark:bg-graphite border border-line dark:border-graphite-line">
                <div className="text-[11px] text-muted">Clarity (Mistral)</div>
                <div className="font-mono font-bold text-ink dark:text-stone-100">{scriptQa.clarity_score}/25</div>
              </div>
              <div className="p-2.5 rounded bg-paper dark:bg-graphite border border-line dark:border-graphite-line">
                <div className="text-[11px] text-muted">Pacing/Length (Mistral)</div>
                <div className="font-mono font-bold text-ink dark:text-stone-100">{scriptQa.structure_pacing_score}/25</div>
              </div>
            </div>

            {scriptQa.script_flaws?.length > 0 && (
              <div className="text-xs space-y-1">
                <div className="font-semibold text-amber-700 dark:text-amber-400">
                  {lang === "vi" ? "Lỗi phát hiện (Penalty-First):" : "Detected Script Flaws:"}
                </div>
                <ul className="list-disc pl-4 space-y-1 text-muted">
                  {scriptQa.script_flaws.map((f: string, idx: number) => (
                    <li key={idx}>{f}</li>
                  ))}
                </ul>
              </div>
            )}

            {scriptQa.clarity_notes && (
              <div className="text-xs text-muted bg-paper dark:bg-graphite p-2.5 rounded border border-line dark:border-graphite-line">
                <span className="font-semibold text-ink dark:text-stone-200">OpenRouter Clarity: </span>
                {scriptQa.clarity_notes}
              </div>
            )}

            {scriptQa.new_rules_learned && scriptQa.new_rules_learned.length > 0 && (
              <div className="text-xs bg-emerald-50/70 dark:bg-emerald-950/25 border border-emerald-300 dark:border-emerald-800 rounded p-2.5 space-y-1.5">
                <div className="font-semibold text-emerald-800 dark:text-emerald-300">
                  {lang === "vi" ? "Đã lưu vào bộ nhớ kênh (Self-Learning Rules):" : "Saved to Channel Memory:"}
                </div>
                {scriptQa.new_rules_learned.map((rule: string, idx: number) => (
                  <div key={idx} className="flex items-center justify-between gap-2 text-ink dark:text-stone-200">
                    <span>{rule}</span>
                    <button
                      type="button"
                      onClick={async () => {
                        await api.removeChannelRule(scriptQa.channel_profile || "en_history_survival", rule);
                        onRefresh();
                      }}
                      className="shrink-0 px-2 py-0.5 rounded border border-red-300 dark:border-red-800 text-[11px] text-red-700 dark:text-red-300 hover:bg-red-50 dark:hover:bg-red-950/40"
                    >
                      {lang === "vi" ? "Bỏ qua / Xóa rule này" : "Dismiss / Delete Rule"}
                    </button>
                  </div>
                ))}
              </div>
            )}

            {scriptQa.rewritten_opening && (
              <div className="space-y-1.5">
                <div className="text-xs font-semibold text-ink dark:text-stone-200">
                  {lang === "vi" ? "Đề xuất Hook mở đầu mới (Groq):" : "Suggested Sharper Opening (Groq):"}
                </div>
                <pre className="text-xs whitespace-pre-wrap p-2.5 rounded bg-paper dark:bg-graphite border border-line dark:border-graphite-line text-ink dark:text-stone-200">
                  {scriptQa.rewritten_opening}
                </pre>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 pt-1">
              {scriptQa.rewritten_opening && (
                <button
                  type="button"
                  disabled={qaActing || liveState.is_running}
                  onClick={async () => {
                    setQaActing(true);
                    try {
                      await api.applyScriptHook(slug, scriptQa.rewritten_opening);
                      onRefresh();
                    } finally {
                      setQaActing(false);
                    }
                  }}
                  className="px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90 disabled:opacity-50"
                >
                  {qaActing ? "..." : lang === "vi" ? "Áp dụng Hook mới" : "Apply New Hook"}
                </button>
              )}
              <button
                type="button"
                disabled={qaActing || liveState.is_running}
                onClick={async () => {
                  setQaActing(true);
                  try {
                    await api.polishScriptFromQa(slug);
                    onRefresh();
                  } finally {
                    setQaActing(false);
                  }
                }}
                className="px-3 py-1.5 rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-xs font-medium text-ink dark:text-stone-100 hover:bg-stone-100 dark:hover:bg-stone-800 disabled:opacity-50"
              >
                {qaActing ? "..." : lang === "vi" ? "Chạy lại Stage 2 (Pass 2)" : "Re-run Stage 2 (Pass 2)"}
              </button>
              <button
                type="button"
                disabled={qaActing || liveState.is_running}
                onClick={() => api.runProject(slug, { from_step: "voice" }).then(onRefresh)}
                className="px-3 py-1.5 rounded-md bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 disabled:opacity-50"
              >
                {lang === "vi" ? "Tiếp tục sang Stage 3 (Voice) →" : "Continue to Stage 3 (Voice) →"}
              </button>
            </div>
          </div>
        )}

        {artifacts.character_cast && (selectedStep === "prompts" || selectedStep === "images") && (
          <CharacterCastPanel
            slug={slug}
            initialCast={artifacts.character_cast}
            onUpdated={onRefresh}
          />
        )}

        {/* Google Flow (image_flow) Live Sync Card */}
        {(selectedStep === "images" || selectedStep === "prompts") && (
          <div className="bg-surface dark:bg-graphite-surface border border-orange-300 dark:border-orange-800/80 rounded-lg p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-accent">
                    {t.flowTitle}
                  </span>
                  <span className="font-mono text-xs px-2 py-0.5 rounded bg-orange-50 dark:bg-orange-950/50 text-accent">
                    {artifacts.image_count} / {artifacts.prompts_count || "?"} {t.imagesSynced}
                  </span>
                  {imgStatus && imgStatus.missing_count > 0 && (
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-300/60 dark:border-amber-800/60">
                      {lang === "vi"
                        ? `Thiếu ${imgStatus.missing_count} ảnh: ${imgStatus.missing_ranges}`
                        : `Missing ${imgStatus.missing_count}: ${imgStatus.missing_ranges}`}
                    </span>
                  )}
                </div>
                <p className="text-xs text-muted leading-relaxed">
                  {t.flowDesc1}{" "}
                  <span className="font-mono text-ink dark:text-stone-200 select-all">image_prompts_{slug}.txt</span>{" "}
                  {t.flowDesc2} <span className="font-semibold">image_flow</span> {t.flowDesc3}{" "}
                  <button
                    type="button"
                    onClick={() => {
                      const folderName = liveState.flow_folder_name || slug;
                      navigator.clipboard.writeText(folderName);
                      setCopiedFolder(true);
                      setTimeout(() => setCopiedFolder(false), 1600);
                    }}
                    title={lang === "vi" ? "Bấm để sao chép tên thư mục" : "Click to copy folder name"}
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-stone-100 dark:bg-stone-800 border border-line dark:border-graphite-line font-mono text-ink dark:text-stone-100 hover:border-accent transition-colors"
                  >
                    <span>{liveState.flow_folder_name || slug}</span>
                    {copiedFolder ? (
                      <Check className="w-3 h-3 text-emerald-600 shrink-0" />
                    ) : (
                      <Copy className="w-3 h-3 text-muted shrink-0" />
                    )}
                  </button>
                  . {t.flowDesc4}
                </p>
              </div>
              {artifacts.flow_queue_path && (
                <div className="space-y-2">
                  {/* Step-by-step Stage 6 Production Guide */}
                  <div className="rounded-md border border-line dark:border-graphite-line bg-paper/70 dark:bg-graphite/60 p-3 space-y-2 text-[11px]">
                    <div className="font-semibold text-ink dark:text-stone-100">
                      {lang === "vi"
                        ? "Quy trình 4 bước chuẩn ở Stage 6 (Ảnh + Video Hook động):"
                        : "Stage 6 4-Step Workflow (Images + Animated Hook Clips):"}
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-muted">
                      <div className="px-2.5 py-1.5 rounded bg-surface dark:bg-graphite-surface border border-line/70 dark:border-graphite-line">
                        <span className="font-semibold text-ink dark:text-stone-200">1. Mở nhanh file:</span>{" "}
                        {lang === "vi" ? "Kiểm tra kịch bản & prompt ảnh trước khi nạp Flow." : "Review script & prompts."}
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          <button
                            type="button"
                            onClick={() => api.openFlowPrompts(slug, "script").catch(() => {})}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-[10px] font-medium text-ink dark:text-stone-200 hover:border-accent"
                          >
                            <FileText className="w-3 h-3" />
                            {lang === "vi" ? "Mở Kịch bản" : "Open Script"}
                          </button>
                          <button
                            type="button"
                            onClick={() => api.openFlowPrompts(slug, "prompts").catch(() => {})}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 text-[10px] font-semibold hover:bg-emerald-500/25"
                          >
                            <FileText className="w-3 h-3" />
                            {lang === "vi" ? "Mở File Prompt Ảnh" : "Open Prompts"}
                          </button>
                        </div>
                      </div>
                      <div className="px-2.5 py-1.5 rounded bg-surface dark:bg-graphite-surface border border-line/70 dark:border-graphite-line">
                        <span className="font-semibold text-ink dark:text-stone-200">2. Tạo Ảnh (Google Flow / App):</span>{" "}
                        {lang === "vi" ? (
                          <>
                            Chọn tỉ lệ <b className="text-ink dark:text-stone-100">{liveState.visual_style === "3d_animation" ? "9:16" : "16:9"}</b> · nạp file prompt vào <b>image_flow</b> (hoặc bấm <i>Tạo ảnh trong App</i>).
                          </>
                        ) : (
                          <>
                            Aspect <b className="text-ink dark:text-stone-100">{liveState.visual_style === "3d_animation" ? "9:16" : "16:9"}</b> · load prompts into <b>image_flow</b>.
                          </>
                        )}
                      </div>
                      <div className="px-2.5 py-1.5 rounded bg-violet-500/5 border border-violet-500/40">
                        <span className="font-semibold text-violet-700 dark:text-violet-300">
                          3. Video Hook 0:00–0:30 (BẮT BUỘC · tối thiểu 3 clip):
                        </span>{" "}
                        {lang === "vi" ? (
                          <>
                            Tạo <b>3–6 clip Image-to-Video (Veo)</b> · <b className="text-ink dark:text-stone-100">16:9 · 4–5 giây/clip</b>, lưu <code className="font-mono text-[10px]">001-[0000]_hook.mp4</code> vào <code className="font-mono text-[10px]">src/image/</code>. Stage 7 sẽ chặn Build nếu chưa đủ 3 clip động!
                          </>
                        ) : (
                          <>
                            <b>MANDATORY:</b> Generate <b>3–6 Veo clips (16:9 · 4–5s)</b>, save into <code className="font-mono text-[10px]">src/image/</code>. Stage 7 blocks Build if &lt;3 motion clips!
                          </>
                        )}
                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                const res = await api.exportHookVideoPrompts(slug);
                                setHookVideoPath(res.path);
                                setHookVideoMsg(`Đã xuất ${res.count} prompt Video Hook (16:9 · 4–5s)`);
                              } catch (err: any) {
                                setHookVideoMsg(err?.message || "Lỗi xuất prompt Hook Video");
                              }
                            }}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-violet-500/40 bg-violet-500/15 text-violet-700 dark:text-violet-300 text-[10px] font-semibold hover:bg-violet-500/25"
                          >
                            <Play className="w-3 h-3" />
                            {lang === "vi" ? "Xuất 6 Prompt Video Hook" : "Export 6 Hook Prompts"}
                          </button>
                          {hookVideoPath && (
                            <button
                              type="button"
                              onClick={() => api.openFlowPrompts(slug, "hook_video").catch(() => {})}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-violet-500/40 bg-violet-500/25 text-violet-700 dark:text-violet-200 text-[10px] font-semibold hover:bg-violet-500/35"
                            >
                              <FileText className="w-3 h-3" />
                              {lang === "vi" ? "Mở file Hook Video" : "Open Hook File"}
                            </button>
                          )}
                        </div>
                        {hookVideoMsg && (
                          <div className="mt-1 text-[10px] text-violet-600 dark:text-violet-300">{hookVideoMsg}</div>
                        )}
                      </div>
                      <div className="px-2.5 py-1.5 rounded bg-surface dark:bg-graphite-surface border border-line/70 dark:border-graphite-line">
                        <span className="font-semibold text-ink dark:text-stone-200">4. Đồng bộ & Render:</span>{" "}
                        {lang === "vi"
                          ? "Đủ ảnh/clip → bấm Đồng bộ & Build ngay (app tự chèn 10 pose host động lên cảnh trống host + sticker + SFX + BGM)."
                          : "Click Sync & Build Now (auto-applies 10-pose host on host-free scenes + FX + BGM)."}
                      </div>
                    </div>
                  </div>
                  {/* Quick-open prompt path bar */}
                  <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-md border border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 text-[11px]">
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <div className="font-medium">
                        {lang === "vi"
                          ? `File prompt ảnh sẵn sàng (${artifacts.prompts_count || 0} prompts):`
                          : `Image prompts file ready (${artifacts.prompts_count || 0} prompts):`}
                      </div>
                      <div className="font-mono text-[10px] break-all select-all opacity-90">
                        {artifacts.flow_queue_path}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          navigator.clipboard?.writeText(artifacts.flow_queue_path || "");
                          setCopiedPromptPath(true);
                          setTimeout(() => setCopiedPromptPath(false), 1600);
                        }}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded border border-emerald-500/40 bg-emerald-500/10 hover:bg-emerald-500/20 text-[10px] font-medium"
                      >
                        {copiedPromptPath ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                        {copiedPromptPath
                          ? lang === "vi"
                            ? "Đã copy"
                            : "Copied"
                          : lang === "vi"
                          ? "Copy path"
                          : "Copy"}
                      </button>
                      <button
                        type="button"
                        onClick={() => api.openFlowPrompts(slug, "prompts").catch(() => {})}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded border border-emerald-500/40 bg-emerald-500/25 hover:bg-emerald-500/35 text-[10px] font-semibold"
                      >
                        <FileText className="w-3 h-3" />
                        {lang === "vi" ? "Mở file prompt" : "Open file"}
                      </button>
                      <button
                        type="button"
                        onClick={() => api.openFolder(slug, "src").catch(() => {})}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded border border-emerald-500/40 bg-emerald-500/15 hover:bg-emerald-500/25 text-[10px] font-medium"
                      >
                        <FolderOpen className="w-3 h-3" />
                        {lang === "vi" ? "Mở thư mục src/" : "Open src/"}
                      </button>
                    </div>
                  </div>
                </div>
              )}
              <div className="flex flex-wrap items-center gap-2">
                {flowProfiles.length > 0 && artifacts.scene_render_plan && artifacts.scene_render_plan.video_3d_count > 0 && (
                  <select
                    value={selectedFlowProfile}
                    onChange={(e) => setSelectedFlowProfile(e.target.value)}
                    className="px-2.5 py-1.5 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-200 max-w-[210px]"
                    title={lang === "vi" ? "Chọn Chrome Profile / Gmail mở Google Flow" : "Select Chrome Profile"}
                  >
                    {flowProfiles.map((p) => (
                      <option key={`${p.browser}:${p.profile_dir}`} value={p.profile_dir}>
                        {p.name}
                        {p.email ? ` (${p.email})` : ""}
                      </option>
                    ))}
                  </select>
                )}
                <button
                  type="button"
                  disabled={busyFlowAction}
                  onClick={async () => {
                    setBusyFlowAction(true);
                    setFlowActionMsg("");
                    try {
                      const st0 = await api.startInAppImages(slug);
                      setFlowActionMsg(st0.message);
                      const poll = window.setInterval(async () => {
                        try {
                          const st = await api.getInAppImagesStatus(slug);
                          setFlowActionMsg(st.message);
                          onRefresh();
                          if (st.status !== "running") {
                            window.clearInterval(poll);
                            setBusyFlowAction(false);
                          }
                        } catch {
                          window.clearInterval(poll);
                          setBusyFlowAction(false);
                        }
                      }, 1500);
                    } catch (e: any) {
                      setFlowActionMsg(e.message || "In-app generation failed");
                      setBusyFlowAction(false);
                    }
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 disabled:opacity-50"
                  title="Tạo toàn bộ ảnh trực tiếp trong app (8 luồng song song qua Cloudflare FLUX 0đ, không cần Google Flow)"
                >
                  <ImageIcon className="w-3.5 h-3.5" />
                  {lang === "vi" ? "Tạo ảnh trong App (8 luồng)" : "Generate In-App (8x)"}
                </button>
                {artifacts.scene_render_plan && artifacts.scene_render_plan.video_3d_count > 0 && (
                  <button
                    type="button"
                    onClick={async () => {
                      const prof = flowProfiles.find((p) => p.profile_dir === selectedFlowProfile);
                      const res = await api.startFlowAuto(slug, {
                        browser: prof?.browser || "chrome",
                        profile_dir: selectedFlowProfile || undefined,
                        auto_build: true,
                        skip_open: true,
                        mode: "video_3d",
                      });
                      setFlowAutoStatus(res);
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-violet-500/40 bg-violet-500/10 text-violet-700 dark:text-violet-300 text-xs font-medium hover:bg-violet-500/20"
                    title="Đẩy riêng các cảnh Video 3D (Veo) sang tab Google Flow đang mở"
                  >
                    <Play className="w-3.5 h-3.5" />
                    {`Đẩy ${artifacts.scene_render_plan.video_3d_count} Video 3D sang Flow`}
                  </button>
                )}
                {artifacts.flow_queue_path && (
                  <a
                    href={`/api/projects/${slug}/media/flow_queue`}
                    download={`image_prompts_${slug}.txt`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800"
                  >
                    <Download className="w-3.5 h-3.5" />
                    {t.downloadFlowQueue}
                  </a>
                )}
                <button
                  onClick={() => api.openFolder(slug, "src")}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800"
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                  {t.openSrc}
                </button>
                <button
                  onClick={handleSyncFlowNow}
                  disabled={syncingFlow}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-accent text-white text-xs font-medium hover:bg-orange-800 disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${syncingFlow ? "animate-spin" : ""}`} />
                  {t.syncAndBuildNow}
                </button>
              </div>
              {flowAutoStatus && flowAutoStatus.status !== "idle" && (
                <div className="w-full text-[11px] px-2.5 py-1.5 rounded bg-sky-50 dark:bg-sky-950/40 border border-sky-200 dark:border-sky-900 text-sky-800 dark:text-sky-200">
                  <b>Google Flow Auto:</b> {flowAutoStatus.message || flowAutoStatus.status}
                </div>
              )}
              {artifacts.scene_render_plan && (
                <div className="mt-2 pt-2.5 border-t border-amber-500/20 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-[11px] text-ink dark:text-stone-200">
                      <span className="font-semibold text-violet-600 dark:text-violet-400">Phân luồng tiết kiệm Credit:</span>{" "}
                      <span className="px-1.5 py-0.5 rounded bg-violet-500/15 text-violet-700 dark:text-violet-300 font-mono">
                        {artifacts.scene_render_plan.video_3d_count} cảnh Model Video 3D (Veo/Kling)
                      </span>{" "}
                      ·{" "}
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 font-mono">
                        {artifacts.scene_render_plan.image_only_count} cảnh Ảnh Thường
                      </span>
                    </div>
                    {artifacts.video_motion_prompts_path && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            const r = await fetch(`/api/projects/${encodeURIComponent(slug)}/export-video-motion`, { method: "POST" });
                            const data = await r.json();
                            if (!r.ok) throw new Error(data?.detail || "Export failed");
                            setMotionNotice(`Đã lưu ${data.filename} vào Downloads\\${data.folder_name}\\`);
                          } catch (err) {
                            setMotionNotice(err instanceof Error ? err.message : "Lỗi xuất file Video Motion Prompts");
                          }
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-violet-600 text-white text-[11px] font-medium hover:bg-violet-700"
                      >
                        <Download className="w-3 h-3" />
                        Tải Prompt Video 3D (.txt)
                      </button>
                    )}
                  </div>
                  {motionNotice && (
                    <div className="text-[11px] px-2.5 py-1.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300">
                      {motionNotice}
                    </div>
                  )}
                  <div className="text-[11px] px-2.5 py-1.5 rounded bg-stone-100/80 dark:bg-stone-900/60 border border-line dark:border-graphite-line flex flex-wrap items-center gap-x-3 gap-y-1 text-ink dark:text-stone-200">
                    <span>
                      <b>File Prompt:</b>{" "}
                      <code className="font-mono text-violet-700 dark:text-violet-300 select-all">
                        video_motion_prompts_{slug}.txt
                      </code>
                    </span>
                    <span>
                      <b>Thư mục lưu clip (.mp4):</b>{" "}
                      <button
                        type="button"
                        onClick={() => {
                          const fName = liveState.flow_folder_name || slug;
                          navigator.clipboard.writeText(fName);
                          setMotionNotice(`Đã copy tên thư mục: ${fName}`);
                        }}
                        className="font-mono text-emerald-700 dark:text-emerald-300 underline decoration-dotted hover:opacity-80"
                        title="Bấm để copy tên thư mục Downloads"
                      >
                        Downloads\{liveState.flow_folder_name || slug}
                      </button>
                    </span>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5 max-h-44 overflow-y-auto pr-1">
                    {artifacts.scene_render_plan.scenes.map((sc) => (
                      <div
                        key={sc.seq}
                        className={`text-[11px] rounded border px-2 py-1.5 ${
                          sc.mode === "VIDEO_3D"
                            ? "border-violet-500/30 bg-violet-500/5"
                            : "border-line dark:border-graphite-line bg-stone-50/50 dark:bg-stone-900/40"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-mono font-semibold text-ink dark:text-stone-200 select-all">
                            {sc.mode === "VIDEO_3D" ? `${sc.slot_prefix}-clip.mp4` : sc.slot_prefix}
                          </span>
                          <div className="flex items-center gap-1">
                            <span
                              className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${
                                sc.mode === "VIDEO_3D"
                                  ? "bg-violet-600 text-white"
                                  : "bg-stone-200 dark:bg-stone-700 text-stone-700 dark:text-stone-200"
                              }`}
                            >
                              {sc.mode === "VIDEO_3D" ? "Video 3D" : "Ảnh Thường"}
                            </span>
                            {sc.mode === "VIDEO_3D" && sc.video_motion_prompt && (
                              <button
                                type="button"
                                onClick={() => {
                                  navigator.clipboard.writeText(sc.video_motion_prompt || "");
                                  setMotionNotice(`Đã copy Motion Prompt cho ${sc.slot_prefix}`);
                                }}
                                className="text-[10px] px-1.5 py-0.5 rounded border border-violet-500/30 text-violet-600 dark:text-violet-300 hover:bg-violet-500/10"
                                title="Copy Motion Prompt cho Veo / Kling"
                              >
                                Copy
                              </button>
                            )}
                          </div>
                        </div>
                        <div className="text-[10px] text-mute dark:text-stone-400 truncate mt-0.5">{sc.reason}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Smart Missing-Image Recovery & Thumbnail Gallery Controls */}
            {imgStatus && (imgStatus.missing_count > 0 || imgStatus.preview_images.length > 0) && (
              <div className="pt-2.5 border-t border-line/70 dark:border-graphite-line/70 flex flex-wrap items-center justify-between gap-2.5 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  {imgStatus.missing_count > 0 && (
                    <>
                      <button
                        type="button"
                        disabled={busyFlowAction}
                        onClick={handleExportMissing}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-amber-400 dark:border-amber-700 bg-amber-50 dark:bg-amber-950/40 text-amber-900 dark:text-amber-200 font-medium hover:bg-amber-100 disabled:opacity-50"
                      >
                        <Download className="w-3.5 h-3.5" />
                        {lang === "vi" ? "Xuất file Prompt thiếu" : "Export Missing Prompts"}
                      </button>
                      <button
                        type="button"
                        disabled={busyFlowAction}
                        onClick={async () => {
                          setBusyFlowAction(true);
                          setFlowActionMsg("");
                          try {
                            const r = await api.fillMissingImagesAi(slug);
                            setFlowActionMsg(
                              lang === "vi"
                                ? `Đã vẽ bù ${r.filled} ảnh bằng Cloudflare FLUX! Còn thiếu: ${r.remaining_missing}.`
                                : `Generated ${r.filled} missing images via Cloudflare FLUX! Remaining: ${r.remaining_missing}.`
                            );
                            onRefresh();
                          } catch (e: any) {
                            setFlowActionMsg(e.message || "Cloudflare AI fill failed");
                          } finally {
                            setBusyFlowAction(false);
                          }
                        }}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-sky-400 dark:border-sky-700 bg-sky-50 dark:bg-sky-950/40 text-sky-900 dark:text-sky-200 font-medium hover:bg-sky-100 disabled:opacity-50"
                      >
                        {lang === "vi" ? "Vẽ bù AI (0đ)" : "AI Fill Missing (Free)"}
                      </button>
                      <div className="inline-flex items-center gap-1">
                        <input
                          type="text"
                          value={suppFolder}
                          onChange={(e) => setSuppFolder(e.target.value)}
                          placeholder="folder-bosung"
                          className="px-2 py-1 text-[11px] font-mono rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100 w-56"
                        />
                        <button
                          type="button"
                          onClick={() => {
                            if (!suppFolder.trim()) return;
                            navigator.clipboard.writeText(suppFolder.trim());
                            setCopiedSuppFolder(true);
                            setTimeout(() => setCopiedSuppFolder(false), 1600);
                          }}
                          title={lang === "vi" ? "Sao chép tên thư mục bổ sung" : "Copy supplement folder name"}
                          className="p-1.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-stone-100"
                        >
                          {copiedSuppFolder ? (
                            <Check className="w-3 h-3 text-emerald-600" />
                          ) : (
                            <Copy className="w-3 h-3" />
                          )}
                        </button>
                        <button
                          type="button"
                          disabled={busyFlowAction || !suppFolder.trim()}
                          onClick={handleMergeSupplement}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-ink dark:bg-stone-100 text-white dark:text-ink text-[11px] font-medium hover:opacity-90 disabled:opacity-40"
                        >
                          <Layers className="w-3 h-3" />
                          {lang === "vi" ? "Gộp bổ sung" : "Merge"}
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await api.openFlowPrompts(slug, "missing");
                            } catch (e: any) {
                              setFlowActionMsg(
                                e.message ||
                                  (lang === "vi"
                                    ? "Chưa có file prompts_bosung. Hãy bấm 'Xuất file Prompt thiếu' trước!"
                                    : "Missing prompts file not found. Click 'Export Missing Prompts' first!")
                              );
                            }
                          }}
                          title={lang === "vi" ? "Mở file prompts_bosung_<slug>.txt" : "Open prompts_bosung_<slug>.txt"}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-amber-500/50 bg-amber-500/10 text-amber-800 dark:text-amber-200 text-[11px] font-medium hover:bg-amber-500/20"
                        >
                          <FileText className="w-3 h-3" />
                          {lang === "vi" ? "Mở file prompt thiếu" : "Open missing file"}
                        </button>
                      </div>
                    </>
                  )}
                  {flowActionMsg && (
                    <span
                      className={`text-[11px] font-medium ${
                        !/^(Đã xuất|Exported|Đã gộp|Merged)/i.test(flowActionMsg) &&
                        /not found|error|fail|lỗi|chưa đủ|thiếu/i.test(flowActionMsg)
                          ? "text-red-600 dark:text-red-400"
                          : "text-emerald-700 dark:text-emerald-400"
                      }`}
                    >
                      {flowActionMsg}
                    </span>
                  )}
                </div>

                {imgStatus.preview_images.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowGallery((v) => !v)}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-line dark:border-graphite-line text-muted hover:text-ink dark:hover:text-stone-100 hover:bg-stone-50 dark:hover:bg-stone-800"
                  >
                    <ImageIcon className="w-3.5 h-3.5" />
                    {showGallery
                      ? lang === "vi"
                        ? "Ẩn lưới ảnh"
                        : "Hide Gallery"
                      : lang === "vi"
                      ? `Xem nhanh ${imgStatus.preview_images.length} ảnh`
                      : `Preview ${imgStatus.preview_images.length} Images`}
                  </button>
                )}
              </div>
            )}

            {showGallery && imgStatus && imgStatus.preview_images.length > 0 && (
              <div className="grid grid-cols-3 sm:grid-cols-6 lg:grid-cols-8 gap-2 max-h-64 overflow-y-auto pt-1">
                {imgStatus.preview_images.map((fname) => (
                  <button
                    key={fname}
                    type="button"
                    onClick={() => setZoomImage(`/api/projects/${slug}/media/image/${encodeURIComponent(fname)}?t=${cacheBust}`)}
                    className="group relative aspect-video rounded overflow-hidden border border-line dark:border-graphite-line bg-stone-900 hover:ring-2 hover:ring-accent"
                    title={fname}
                  >
                    <img
                      loading="lazy"
                      src={`/api/projects/${slug}/media/image/${encodeURIComponent(fname)}?t=${cacheBust}`}
                      alt={fname}
                      className="w-full h-full object-cover"
                    />
                    <span className="absolute bottom-0 left-0 right-0 bg-black/65 text-[9px] font-mono text-white px-1 truncate">
                      {fname.slice(0, 12)}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Lightbox for zoomed gallery image */}
        {zoomImage && (
          <div
            onClick={() => setZoomImage(null)}
            className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-6 cursor-zoom-out"
          >
            <img src={zoomImage} alt="Preview" className="max-w-full max-h-full rounded-lg shadow-2xl" />
          </div>
        )}

        {/* Stage 8 Dedicated Native 9:16 Shorts Studio (Short-only workspace — no 16:9 main video clutter) */}
        {selectedStep === "shorts" && (
          <div className="bg-surface dark:bg-graphite-surface border border-amber-500/40 rounded-lg p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line dark:border-graphite-line pb-3">
              <div>
                <h3 className="text-sm font-semibold text-amber-600 dark:text-amber-400">
                  {lang === "vi"
                    ? "Stage 8 · Native Full-Screen 9:16 Shorts Studio (Chuẩn #053)"
                    : "Stage 8 · Native Full-Screen 9:16 Shorts Studio"}
                </h3>
                <p className="text-xs text-muted mt-0.5">
                  {lang === "vi"
                    ? "Quản lý riêng cho Shorts 9:16: Prompt dọc (+2 Thumbnail), dựng full màn hình, xem nhanh, tối ưu SEO và hẹn giờ đăng YouTube."
                    : "Dedicated 9:16 Shorts workspace: vertical prompts (+2 thumbnails), full-screen build, quick preview, SEO & scheduled upload."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={nativeShortsCount}
                  onChange={(e) => setNativeShortsCount(Number(e.target.value))}
                  className="px-2 py-1.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-xs"
                >
                  <option value={0}>{lang === "vi" ? "Tự động đề xuất" : "Auto Recommend"}</option>
                  <option value={1}>1 Short</option>
                  <option value={2}>2 Shorts</option>
                  <option value={3}>3 Shorts</option>
                </select>
                <button
                  type="button"
                  disabled={nativeShortsBusy}
                  onClick={async () => {
                    setNativeShortsBusy(true);
                    setNativeShortsMsg("");
                    try {
                      const res = await api.exportNativeShortPrompts(slug, nativeShortsCount);
                      setNativeShortsPlan(res.shorts || []);
                      setNativeShortsRecReason(res.recommended_reason || "");
                      setNativeShortsMsg(
                        lang === "vi"
                          ? `Đã đề xuất & xuất ${res.short_count} bộ prompt dọc 9:16 (kèm 2 Thumbnail) trong src/`
                          : `Exported ${res.short_count} vertical 9:16 prompt packs (+2 thumbnails) in src/`
                      );
                    } catch (e: any) {
                      setNativeShortsMsg(e?.message || "Export failed");
                    } finally {
                      setNativeShortsBusy(false);
                    }
                  }}
                  className="px-3 py-1.5 rounded bg-amber-600 text-white text-xs font-medium hover:bg-amber-700 disabled:opacity-50"
                >
                  {nativeShortsBusy
                    ? "..."
                    : lang === "vi"
                    ? "Đề xuất & Xuất Prompt 9:16"
                    : "Plan & Export 9:16 Prompts"}
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedStep("audit_meta")}
                  className="px-2.5 py-1.5 rounded border border-line dark:border-graphite-line text-xs hover:bg-stone-100 dark:hover:bg-stone-800"
                >
                  {lang === "vi" ? "← Video chính (16:9)" : "← Main Video (16:9)"}
                </button>
              </div>
            </div>

            {nativeShortsRecReason && (
              <div className="text-xs text-amber-700 dark:text-amber-300 bg-amber-500/10 px-3 py-2 rounded">
                {nativeShortsRecReason}
              </div>
            )}
            {nativeShortsMsg && (
              <div className="text-xs font-mono text-emerald-600 dark:text-emerald-400">
                {nativeShortsMsg}
              </div>
            )}

            {nativeShortsPlan.length === 0 ? (
              <div className="p-6 text-center text-xs text-muted border border-dashed border-line dark:border-graphite-line rounded-lg">
                {lang === "vi"
                  ? "Chưa có bộ prompt Short 9:16 nào. Bấm 'Đề xuất & Xuất Prompt 9:16' ở trên để AI tự chia 1–3 Short độc lập kèm 2 Thumbnail dọc."
                  : "No native 9:16 Short plans yet. Click 'Plan & Export 9:16 Prompts' above."}
              </div>
            ) : (
              <div className="space-y-3">
                {nativeShortsPlan.map((s: any) => (
                  <div
                    key={s.slot}
                    className="p-3.5 rounded-lg border border-line dark:border-graphite-line bg-paper dark:bg-graphite space-y-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="text-xs font-semibold text-ink dark:text-stone-100">
                          Short #{s.slot}: {s.short_title} ({s.duration_sec}s · {s.beat_count} ảnh + 2 thumb)
                        </div>
                        <div className="font-mono text-[11px] text-muted break-all">
                          Prompt: {s.prompts_filename} · Folder Downloads: {s.downloads_folder}
                        </div>
                        {s.uploaded?.video_id && (
                          <div className="text-[11px] text-emerald-600 dark:text-emerald-400 flex items-center gap-2 pt-0.5">
                            <span>
                              ✓ Đã đăng YouTube ({s.uploaded.video_id})
                              {s.uploaded.publish_at ? ` · Hẹn: ${s.uploaded.publish_at}` : ""}
                            </span>
                            <a
                              href={`https://studio.youtube.com/video/${s.uploaded.video_id}/edit`}
                              target="_blank"
                              rel="noreferrer"
                              className="underline font-medium"
                            >
                              Mở YouTube Studio
                            </a>
                          </div>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => api.openNativeShortPrompt(slug, s.slot).catch(() => {})}
                          className="px-2.5 py-1 rounded border border-line dark:border-graphite-line text-[11px] hover:bg-stone-100 dark:hover:bg-stone-800"
                        >
                          Mở Prompt
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            navigator.clipboard.writeText(s.downloads_folder);
                            setCopiedShortFolder(s.slot);
                            setTimeout(() => setCopiedShortFolder(null), 1500);
                          }}
                          className="px-2.5 py-1 rounded border border-line dark:border-graphite-line text-[11px] hover:bg-stone-100 dark:hover:bg-stone-800"
                        >
                          {copiedShortFolder === s.slot ? "Đã Copy!" : "Copy Folder"}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (activeShortSeoSlot === s.slot) {
                              setActiveShortSeoSlot(null);
                              return;
                            }
                            setShortSeoDrafts((prev) => ({
                              ...prev,
                              [s.slot]: prev[s.slot] || {
                                title: s.short_title || "",
                                desc: s.short_description || "",
                                tags: Array.isArray(s.tags) ? s.tags.join(", ") : "",
                                comment: s.pinned_comment || "",
                                publishAt: s.suggested_publish_at || "",
                                thumb: (s.thumbnails && s.thumbnails[0]) || "",
                              },
                            }));
                            setActiveShortSeoSlot(s.slot);
                          }}
                          className="px-2.5 py-1 rounded border border-amber-500/50 text-amber-600 dark:text-amber-400 text-[11px] hover:bg-amber-500/10"
                        >
                          {activeShortSeoSlot === s.slot ? "Đóng SEO" : "SEO & Đăng"}
                        </button>
                        <button
                          type="button"
                          disabled={nativeShortsBusy}
                          onClick={async () => {
                            setNativeShortsBusy(true);
                            setNativeShortsMsg("");
                            try {
                              await api.buildNativeShort(slug, s.slot, s.downloads_folder);
                              setNativeShortsMsg(`Đã dựng xong Short #${s.slot} Full-Screen 9:16!`);
                              const p = await api.getNativeShortsPlan(slug);
                              setNativeShortsPlan(p.shorts || []);
                              onRefresh();
                            } catch (e: any) {
                              setNativeShortsMsg(e?.message || `Build Short #${s.slot} failed`);
                            } finally {
                              setNativeShortsBusy(false);
                            }
                          }}
                          className="px-3 py-1 rounded bg-emerald-600 text-white text-[11px] font-medium hover:bg-emerald-700 disabled:opacity-50"
                        >
                          Dựng #{s.slot} (9:16)
                        </button>
                      </div>
                    </div>

                    {/* Quick 9:16 Video Preview + Separated Vertical Thumbnails */}
                    <div className="flex flex-wrap items-start gap-4">
                      {s.built ? (
                        <video
                          controls
                          src={`/api/projects/${slug}/media/short_0${s.slot}?t=${cacheBust}`}
                          className="w-40 aspect-[9/16] rounded-md bg-black shrink-0"
                        />
                      ) : (
                        <div className="w-40 aspect-[9/16] rounded-md border border-dashed border-line dark:border-graphite-line flex items-center justify-center text-center p-3 text-[11px] text-muted shrink-0">
                          Chưa dựng Short #{s.slot}
                        </div>
                      )}

                      <div className="flex-1 min-w-[220px] space-y-2">
                        {Array.isArray(s.thumbnails) && s.thumbnails.length > 0 && (
                          <div>
                            <div className="text-[11px] font-medium text-muted mb-1.5">
                              Thumbnail dọc 9:16 ({s.thumbnails.length} ảnh — click để phóng to):
                            </div>
                            <div className="flex flex-wrap gap-2">
                              {s.thumbnails.map((tn: string) => (
                                <img
                                  key={tn}
                                  src={`/api/projects/${slug}/thumbnails/${encodeURIComponent(tn)}?t=${cacheBust}`}
                                  alt={tn}
                                  title={tn}
                                  onClick={() =>
                                    setZoomImage(`/api/projects/${slug}/thumbnails/${encodeURIComponent(tn)}?t=${cacheBust}`)
                                  }
                                  className="w-20 aspect-[9/16] object-cover rounded border border-line dark:border-graphite-line cursor-zoom-in hover:ring-2 hover:ring-amber-500"
                                />
                              ))}
                            </div>
                          </div>
                        )}

                        {activeShortSeoSlot === s.slot && shortSeoDrafts[s.slot] && (
                          <div className="p-3 rounded border border-amber-500/30 bg-amber-500/5 space-y-2">
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                              <div className="sm:col-span-2">
                                <label className="text-[10px] text-muted block mb-0.5">
                                  Tiêu đề SEO Short ({shortSeoDrafts[s.slot].title.length}/62 ký tự)
                                </label>
                                <input
                                  type="text"
                                  value={shortSeoDrafts[s.slot].title}
                                  onChange={(e) =>
                                    setShortSeoDrafts((prev) => ({
                                      ...prev,
                                      [s.slot]: { ...prev[s.slot], title: e.target.value },
                                    }))
                                  }
                                  className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                />
                              </div>
                              <div className="sm:col-span-2">
                                <label className="text-[10px] text-muted block mb-0.5">Mô tả & Hashtags (0 emoji)</label>
                                <textarea
                                  rows={2}
                                  value={shortSeoDrafts[s.slot].desc}
                                  onChange={(e) =>
                                    setShortSeoDrafts((prev) => ({
                                      ...prev,
                                      [s.slot]: { ...prev[s.slot], desc: e.target.value },
                                    }))
                                  }
                                  className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                />
                              </div>
                              <div>
                                <label className="text-[10px] text-muted block mb-0.5">Từ khoá (Tags)</label>
                                <input
                                  type="text"
                                  value={shortSeoDrafts[s.slot].tags}
                                  onChange={(e) =>
                                    setShortSeoDrafts((prev) => ({
                                      ...prev,
                                      [s.slot]: { ...prev[s.slot], tags: e.target.value },
                                    }))
                                  }
                                  className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                />
                              </div>
                              <div>
                                <label className="text-[10px] text-muted block mb-0.5">Bình luận ghim</label>
                                <input
                                  type="text"
                                  value={shortSeoDrafts[s.slot].comment}
                                  onChange={(e) =>
                                    setShortSeoDrafts((prev) => ({
                                      ...prev,
                                      [s.slot]: { ...prev[s.slot], comment: e.target.value },
                                    }))
                                  }
                                  className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                />
                              </div>
                              <div>
                                <label className="text-[10px] text-muted block mb-0.5">Hẹn giờ đăng (VN +07:00)</label>
                                <input
                                  type="datetime-local"
                                  value={shortSeoDrafts[s.slot].publishAt}
                                  onChange={(e) =>
                                    setShortSeoDrafts((prev) => ({
                                      ...prev,
                                      [s.slot]: { ...prev[s.slot], publishAt: e.target.value },
                                    }))
                                  }
                                  className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                />
                              </div>
                              <div>
                                <label className="text-[10px] text-muted block mb-0.5">Thumbnail 9:16</label>
                                <select
                                  value={shortSeoDrafts[s.slot].thumb}
                                  onChange={(e) =>
                                    setShortSeoDrafts((prev) => ({
                                      ...prev,
                                      [s.slot]: { ...prev[s.slot], thumb: e.target.value },
                                    }))
                                  }
                                  className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                >
                                  <option value="">Tự động</option>
                                  {(s.thumbnails || []).map((tn: string) => (
                                    <option key={tn} value={tn}>
                                      {tn}
                                    </option>
                                  ))}
                                </select>
                              </div>
                            </div>
                            <div className="flex justify-end">
                              <button
                                type="button"
                                disabled={!s.built || uploadingShortSlot === s.slot}
                                onClick={async () => {
                                  const d = shortSeoDrafts[s.slot];
                                  setUploadingShortSlot(s.slot);
                                  setNativeShortsMsg("");
                                  try {
                                    const res = await api.uploadNativeShort(slug, {
                                      slot: s.slot,
                                      title: d.title,
                                      description: d.desc,
                                      tags: d.tags.split(",").map((x) => x.trim()).filter(Boolean),
                                      pinned_comment: d.comment,
                                      publish_at: d.publishAt,
                                      account_id: ytAccountId || "",
                                      thumbnail_filename: d.thumb || "",
                                      localization_preset: ytLocalizationPreset || "global_15",
                                    });
                                    setNativeShortsMsg(
                                      `Đã đăng Short #${s.slot} thành công (${res.upload?.video_id})!`
                                    );
                                    const p = await api.getNativeShortsPlan(slug);
                                    setNativeShortsPlan(p.shorts || []);
                                  } catch (e: any) {
                                    setNativeShortsMsg(e?.message || `Upload Short #${s.slot} failed`);
                                  } finally {
                                    setUploadingShortSlot(null);
                                  }
                                }}
                                className="px-3 py-1.5 rounded bg-red-600 text-white text-xs font-medium hover:bg-red-700 disabled:opacity-50"
                              >
                                {uploadingShortSlot === s.slot
                                  ? `Đang đăng Short #${s.slot}...`
                                  : `Đăng YouTube Short #${s.slot}`}
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Workbench Tabs (Hidden while viewing dedicated Stage 8 Shorts Studio) */}
        {selectedStep !== "shorts" && (
        <>
        <div className="flex items-center gap-1 border-b border-line dark:border-graphite-line">
          {[
            { id: "review", label: t.tabReview },
            { id: "seo", label: t.tabSeo },
            { id: "script", label: t.tabScript },
            {
              id: "srt",
              label:
                lang === "vi"
                  ? isViVideo
                    ? "Phụ đề Tiếng Việt (.srt)"
                    : "Phụ đề Tiếng Anh (.srt)"
                  : isViVideo
                  ? "Vietnamese Subtitles (.srt)"
                  : "English Subtitles (.srt)",
            },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as any)}
              className={`px-3.5 py-2 text-xs font-medium border-b-2 transition-colors ${
                activeTab === tab.id
                  ? "border-ink dark:border-stone-100 text-ink dark:text-stone-100"
                  : "border-transparent text-muted hover:text-ink dark:hover:text-stone-200"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* TAB 1: Final Deliverables & YouTube Auditor */}
        {activeTab === "review" && (
          <div className="space-y-4">
            {/* Publish & Review Checklist */}
            <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                  {lang === "vi" ? "Checklist Thành phẩm & Đăng tải" : "Deliverables & Publish Checklist"}
                </span>
                <span className="text-[11px] font-mono text-muted">
                  {Object.values(liveState.publish_checklist || {}).filter(Boolean).length}/8
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                {[
                  { k: "in_review", vi: "Đang review", en: "In review", danger: false },
                  { k: "uploaded_main", vi: "Đăng video gốc", en: "Main uploaded", danger: false },
                  { k: "uploaded_short", vi: "Đăng short", en: "Short uploaded", danger: false },
                  { k: "uploaded_tiktok", vi: "Đăng tiktok", en: "TikTok uploaded", danger: false },
                  { k: "comment_youtube", vi: "Comment YouTube", en: "Comment YouTube", danger: false },
                  { k: "comment_short", vi: "Comment short", en: "Comment Short", danger: false },
                  { k: "comment_tiktok", vi: "Comment tiktok", en: "Comment TikTok", danger: false },
                  { k: "needs_check", vi: "Cần check", en: "Needs check", danger: true },
                ].map((item) => {
                  const checked = Boolean(liveState.publish_checklist?.[item.k]);
                  const activeCls = item.danger
                    ? "border-red-500 dark:border-red-500 bg-red-50/80 dark:bg-red-950/40 text-red-700 dark:text-red-300 font-semibold"
                    : "border-emerald-400 dark:border-emerald-600 bg-emerald-50/70 dark:bg-emerald-950/30 text-emerald-800 dark:text-emerald-200 font-medium";
                  const idleCls = item.danger
                    ? "border-red-300/70 dark:border-red-800/70 bg-paper dark:bg-graphite text-red-600 dark:text-red-400 hover:bg-red-50/40 dark:hover:bg-red-950/20"
                    : "border-line dark:border-graphite-line bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-stone-100";
                  return (
                    <label
                      key={item.k}
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs cursor-pointer transition-colors ${
                        checked ? activeCls : idleCls
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={async () => {
                          const next = {
                            ...(liveState.publish_checklist || {}),
                            [item.k]: !checked,
                          };
                          await api.setPublishChecklist(slug, next);
                          onRefresh();
                        }}
                        className={`rounded border-line ${item.danger ? "accent-red-600" : "accent-emerald-600"}`}
                      />
                      <span>{lang === "vi" ? item.vi : item.en}</span>
                    </label>
                  );
                })}
              </div>
            </div>

            {/* YouTube Auto-Upload Card (Multi-Channel + Private Default) */}
            <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                    {lang === "vi" ? "Upload Tự Động Lên YouTube" : "YouTube Auto-Upload"}
                  </span>
                  {(ytStatus?.accounts || []).some((a) => a.connected) ? (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                      ✓ {(ytStatus?.accounts || []).filter((a) => a.connected).length}{" "}
                      {lang === "vi" ? "kênh đã kết nối" : "channel(s) connected"}
                    </span>
                  ) : (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300">
                      {lang === "vi" ? "Chưa kết nối kênh nào (vào Settings)" : "No channels connected (open Settings)"}
                    </span>
                  )}
                </div>
                {(ytRecords?.main || ytRecords?.short || ytResult) && (
                  <div className="flex flex-wrap items-center gap-3 text-xs">
                    {ytRecords?.main && (
                      <span className="inline-flex items-center gap-1.5">
                        <span className="text-[11px] font-medium text-muted">
                          {lang === "vi" ? "Gốc:" : "Main:"}
                        </span>
                        <a
                          href={ytRecords.main.url}
                          onClick={(e) => {
                            e.preventDefault();
                            api.openUrl(ytRecords.main!.url);
                          }}
                          className="text-emerald-600 dark:text-emerald-400 font-medium hover:underline"
                        >
                          ✓ {ytRecords.main.url}
                        </a>
                        <a
                          href={ytRecords.main.studio_url}
                          onClick={(e) => {
                            e.preventDefault();
                            api.openUrl(ytRecords.main!.studio_url);
                          }}
                          className="text-accent hover:underline"
                        >
                          YT Studio →
                        </a>
                      </span>
                    )}
                    {ytRecords?.short && (
                      <span className="inline-flex items-center gap-1.5">
                        <span className="text-[11px] font-medium text-muted">Short:</span>
                        <a
                          href={ytRecords.short.url}
                          onClick={(e) => {
                            e.preventDefault();
                            api.openUrl(ytRecords.short!.url);
                          }}
                          className="text-emerald-600 dark:text-emerald-400 font-medium hover:underline"
                        >
                          ✓ {ytRecords.short.url}
                        </a>
                        <a
                          href={ytRecords.short.studio_url}
                          onClick={(e) => {
                            e.preventDefault();
                            api.openUrl(ytRecords.short!.studio_url);
                          }}
                          className="text-accent hover:underline"
                        >
                          YT Studio →
                        </a>
                      </span>
                    )}
                    {!ytRecords?.main && !ytRecords?.short && ytResult && (
                      <span className="inline-flex items-center gap-1.5">
                        {ytResult.account_name && (
                          <span className="text-[11px] font-medium text-muted">[{ytResult.account_name}]</span>
                        )}
                        <a
                          href={ytResult.url}
                          onClick={(e) => {
                            e.preventDefault();
                            api.openUrl(ytResult.url);
                          }}
                          className="text-emerald-600 dark:text-emerald-400 font-medium hover:underline"
                        >
                          ✓ {ytResult.url}
                        </a>
                        <a
                          href={ytResult.studio_url}
                          onClick={(e) => {
                            e.preventDefault();
                            api.openUrl(ytResult.studio_url);
                          }}
                          className="text-accent hover:underline"
                        >
                          YT Studio →
                        </a>
                      </span>
                    )}
                  </div>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 items-end">
                <div className="space-y-1 lg:col-span-2">
                  <label className="text-[11px] text-muted">{lang === "vi" ? "Chọn Kênh YouTube" : "Target Channel"}</label>
                  <select
                    value={ytAccountId}
                    onChange={(e) => setYtAccountId(e.target.value)}
                    className="w-full px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  >
                    <option value="">
                      {lang === "vi" ? "-- Chọn kênh để đăng --" : "-- Select YouTube channel --"}
                    </option>
                    {(ytStatus?.accounts || [])
                      .filter((a) => a.connected)
                      .map((acc) => (
                        <option key={acc.id} value={acc.id}>
                          {acc.name}
                          {acc.channel_title ? ` (${acc.channel_title})` : ""}
                        </option>
                      ))}
                  </select>
                </div>

                <div className="space-y-1">
                  <label className="text-[11px] text-muted">{lang === "vi" ? "Video cần đăng" : "Target Video"}</label>
                  <select
                    value={ytTarget}
                    onChange={(e) => setYtTarget(e.target.value as "main" | "short" | "both")}
                    className="w-full px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  >
                    <option value="both">{lang === "vi" ? "Cả 2 (Gốc + Short)" : "Both (Main + Short)"}</option>
                    <option value="main">Video chính (16:9)</option>
                    <option value="short">YouTube Short (9:16)</option>
                  </select>
                </div>

                <div className="space-y-1">
                  <label className="text-[11px] text-muted">{lang === "vi" ? "Chế độ đăng" : "Publish Mode"}</label>
                  <select
                    value={ytMode}
                    onChange={(e) => setYtMode(e.target.value as any)}
                    className="w-full px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  >
                    <option value="private">{lang === "vi" ? "Riêng tư (Private)" : "Private"}</option>
                    <option value="schedule">{lang === "vi" ? "Hẹn giờ đăng" : "Schedule"}</option>
                    <option value="unlisted">{lang === "vi" ? "Không công khai" : "Unlisted"}</option>
                    <option value="public">{lang === "vi" ? "Công khai ngay" : "Public Now"}</option>
                  </select>
                </div>

                {ytTarget !== "short" && (
                  <div className="space-y-1">
                    <label className="text-[11px] text-muted">
                      {lang === "vi" ? "Thumbnail (16:9)" : "Thumbnail (16:9)"}
                    </label>
                    <select
                      value={ytThumb}
                      onChange={(e) => setYtThumb(e.target.value)}
                      className="w-full px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                    >
                      <option value="__none__">
                        {lang === "vi" ? "Không gửi (Mặc định YouTube)" : "None (YouTube Default)"}
                      </option>
                      <option value="">{lang === "vi" ? "Tự động (#01)" : "Auto (#01)"}</option>
                      {(artifacts.thumbnails || []).map((tname) => (
                        <option key={tname} value={tname}>
                          {tname}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                {ytTarget !== "main" && (
                  <div className="space-y-1">
                    <label className="text-[11px] text-muted">
                      {lang === "vi" ? "Thumbnail Short (9:16)" : "Short Thumbnail (9:16)"}
                    </label>
                    <select
                      value={ytShortThumb}
                      onChange={(e) => setYtShortThumb(e.target.value)}
                      className="w-full px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                    >
                      <option value="__none__">
                        {lang === "vi" ? "Không gửi (Mặc định YouTube)" : "None (YouTube Default)"}
                      </option>
                      <option value="">{lang === "vi" ? "Tự động (#01)" : "Auto (#01)"}</option>
                      {(artifacts.short_thumbnails || []).map((tname) => (
                        <option key={tname} value={tname}>
                          {tname}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                {ytMode === "schedule" && (
                  <div className="space-y-1 lg:col-span-2">
                    <div className="flex items-center justify-between gap-2">
                      <label className="text-[11px] text-muted">{lang === "vi" ? "Ngày & giờ hẹn đăng" : "Schedule Date/Time"}</label>
                      <button
                        type="button"
                        onClick={() => setYtScheduleLocal(getDefaultYouTubeSchedule(isViVideo))}
                        className="text-[10px] text-accent hover:underline"
                      >
                        {isViVideo
                          ? "Giờ vàng VN: 19:00 (+2 ngày)"
                          : "Giờ vàng Mỹ (~17:00 EST): 05:00 (+2 ngày)"}
                      </button>
                    </div>
                    <input
                      type="datetime-local"
                      value={ytScheduleLocal}
                      onChange={(e) => setYtScheduleLocal(e.target.value)}
                      className="w-full px-2 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                    />
                  </div>
                )}

                <div className="space-y-1 lg:col-span-2">
                  <label className="text-[11px] text-muted">
                    {lang === "vi" ? "Đa ngôn ngữ (Tiêu đề & Mô tả)" : "Auto-Localization (Title & Desc)"}
                  </label>
                  <select
                    value={ytLocalizationPreset}
                    onChange={(e) => setYtLocalizationPreset(e.target.value as "none" | "high_rpm" | "global_15")}
                    className="w-full px-2 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  >
                    <option value="none">
                      {lang === "vi" ? "Tắt (Chỉ ngôn ngữ gốc)" : "Off (Source language only)"}
                    </option>
                    <option value="high_rpm">
                      {lang === "vi"
                        ? "High RPM — 7 thị trường giàu (EN, DE, FR, ES, PT, JA, KO)"
                        : "High RPM — 7 top markets (EN, DE, FR, ES, PT, JA, KO)"}
                    </option>
                    <option value="global_15">
                      {lang === "vi"
                        ? "Global 15 — 15 ngôn ngữ toàn cầu (có EN, ES, DE, PT, JA — kiểu @TOI-Histoire)"
                        : "Global 15 — 15 global markets (incl. EN, ES, DE, PT, JA — @TOI-Histoire)"}
                    </option>
                  </select>
                  <p className="text-[10px] text-amber-600 dark:text-amber-400">
                    {lang === "vi"
                      ? "Mẹo thực chiến: Nên Upload & Hẹn giờ sớm trước 11–15 tiếng (VN công khai 19:00 · Mỹ 05:00 sáng VN) để YouTube kịp quét & đẩy đề xuất."
                      : "Pro tip: Upload & Schedule 11–15h early (VN 19:00 · US 05:00 VN / 17:00 EST) so YouTube indexes before peak hours."}
                  </p>
                </div>

                <div className={`flex flex-wrap items-center justify-between gap-2 pb-0.5 ${ytMode === "schedule" ? "lg:col-span-4" : ""}`}>
                  <div className="flex items-center gap-3">
                    <label className="inline-flex items-center gap-1.5 text-xs text-ink dark:text-stone-200 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={ytPostComment}
                        onChange={(e) => setYtPostComment(e.target.checked)}
                        className="rounded border-line accent-ink"
                      />
                      <span>{lang === "vi" ? "Bình luận đầu" : "1st comment"}</span>
                    </label>
                  </div>

                  <button
                    type="button"
                    disabled={
                      ytUploading ||
                      !ytAccountId ||
                      (ytTarget === "both"
                        ? !artifacts.has_video || !artifacts.has_short
                        : ytTarget === "main"
                        ? !artifacts.has_video
                        : !artifacts.has_short) ||
                      (ytMode === "schedule" && !ytScheduleLocal)
                    }
                    onClick={async () => {
                      setYtErr("");
                      setYtUploading(true);
                      setYtProgress(2);
                      setYtProgressMsg(lang === "vi" ? "Đang khởi tạo upload..." : "Starting upload...");
                      try {
                        const publishAtIso =
                          ytMode === "schedule" && ytScheduleLocal
                            ? new Date(ytScheduleLocal).toISOString()
                            : null;
                        const st = await api.uploadToYouTube(slug, {
                          account_id: ytAccountId,
                          target: ytTarget,
                          privacy_status: ytMode === "schedule" ? "private" : ytMode,
                          publish_at: publishAtIso,
                          thumbnail_filename: ytThumb || null,
                          short_thumbnail_filename: ytShortThumb || null,
                          post_first_comment: ytPostComment,
                          public_stats_viewable: false,
                          localization_preset: ytLocalizationPreset,
                        });
                        setYtProgress(st.progress || 5);
                        setYtProgressMsg(st.message || "");
                        if (st.status === "done") {
                          setYtUploading(false);
                          if (st.result) setYtResult(st.result);
                          onRefresh();
                        } else if (st.status === "error") {
                          setYtUploading(false);
                          setYtErr(st.message || "YouTube upload failed");
                        }
                      } catch (e: any) {
                        setYtErr(e.message || "YouTube upload failed");
                        setYtUploading(false);
                      }
                    }}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-md bg-red-600 text-white text-xs font-medium hover:bg-red-700 disabled:opacity-40 whitespace-nowrap"
                  >
                    {ytUploading && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                    {ytUploading
                      ? lang === "vi"
                        ? "Đang upload..."
                        : "Uploading..."
                      : ytMode === "schedule"
                      ? lang === "vi"
                        ? "Upload & Hẹn giờ"
                        : "Upload & Schedule"
                      : ytMode === "private"
                      ? lang === "vi"
                        ? "Upload Riêng Tư"
                        : "Upload Private"
                      : lang === "vi"
                      ? "Upload lên YouTube"
                      : "Upload to YouTube"}
                  </button>
                </div>
              </div>
              {ytUploading && (
                <div className="space-y-1 pt-1">
                  <div className="flex items-center justify-between text-[11px] text-muted">
                    <span>{ytProgressMsg || (lang === "vi" ? "Đang tải lên YouTube..." : "Uploading to YouTube...")}</span>
                    <span className="font-mono font-semibold text-ink dark:text-stone-200">{ytProgress}%</span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-stone-200 dark:bg-stone-800 overflow-hidden">
                    <div
                      className="h-full bg-red-600 transition-all duration-300"
                      style={{ width: `${Math.max(4, Math.min(100, ytProgress))}%` }}
                    />
                  </div>
                </div>
              )}
              {ytErr && <div className="text-xs text-red-600">{ytErr}</div>}
            </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            {/* Main 16:9 Video + Short 9:16 Preview */}
            <div className="lg:col-span-7 space-y-4">
              <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                    Main YouTube Video (16:9 · 1080p)
                  </span>
                  {ff && (
                    <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                      <span className={`px-1.5 py-0.5 rounded ${ff.is_1080p ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-red-50 text-red-700"}`}>
                        {ff.resolution}
                      </span>
                      <span className={`px-1.5 py-0.5 rounded ${ff.is_bt709 ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-red-50 text-red-700"}`}>
                        {ff.color_space}
                      </span>
                      <span className={`px-1.5 py-0.5 rounded ${ff.is_lufs_ok ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-amber-50 text-amber-700"}`}>
                        {ff.integrated_lufs != null ? `${ff.integrated_lufs} LUFS` : "LUFS n/a"}
                      </span>
                      {imageGuard && (
                        <span className={`px-1.5 py-0.5 rounded ${imageGuard.ok ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-amber-50 text-amber-700"}`}>
                          {imageGuard.ok ? `Guard OK (${imageGuard.total_images})` : `Guard Warn (dup:${imageGuard.md5_duplicates?.length || 0})`}
                        </span>
                      )}
                    </div>
                  )}
                </div>

                {artifacts.has_video ? (
                  <video
                    controls
                    src={`/api/projects/${slug}/media/video?t=${cacheBust}`}
                    className="w-full aspect-video rounded-md bg-black"
                  />
                ) : (
                  <div className="w-full aspect-video rounded-md bg-paper dark:bg-graphite border border-dashed border-line dark:border-graphite-line flex items-center justify-center text-xs text-muted">
                    output.mp4 will appear here once Stage 7 (Build) finishes.
                  </div>
                )}
              </div>

              {/* YouTube Thumbnails Preview (16:9 · 1280x720) */}
              <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                    {lang === "vi" ? "YouTube Thumbnails (16:9 · 1280×720)" : "YouTube Thumbnails (16:9 · 1280×720)"}
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] text-muted">
                      [THUMB01]–[THUMB04]
                    </span>
                    {artifacts.thumbnails && artifacts.thumbnails.length > 1 && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await api.recommendThumbnail(slug);
                            onRefresh();
                          } catch (e) {
                            console.error(e);
                          }
                        }}
                        className="px-2 py-0.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite hover:border-accent text-[11px] font-medium text-ink dark:text-stone-200 transition-colors"
                      >
                        {lang === "vi" ? "★ Đề xuất Thumbnail" : "★ Recommend"}
                      </button>
                    )}
                  </div>
                </div>
                {artifacts.thumbnails && artifacts.thumbnails.length > 0 ? (
                  <>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      {artifacts.thumbnails.map((fname) => {
                        const isRec = artifacts.youtube_metadata?.recommended_thumbnail === fname;
                        return (
                          <div
                            key={fname}
                            className={`rounded-md overflow-hidden bg-paper dark:bg-graphite border ${
                              isRec
                                ? "border-accent ring-2 ring-accent/25"
                                : "border-line dark:border-graphite-line"
                            }`}
                          >
                            <div className="relative">
                              <img
                                src={`/api/projects/${slug}/thumbnails/${encodeURIComponent(fname)}?t=${cacheBust}`}
                                alt={fname}
                                className="w-full aspect-video object-cover"
                              />
                              {isRec && (
                                <span className="absolute top-2 left-2 px-2 py-0.5 rounded bg-accent text-white text-[10px] font-semibold shadow">
                                  {lang === "vi" ? "★ Đề xuất CTR cao nhất" : "★ Recommended CTR"}
                                </span>
                              )}
                            </div>
                            <div className="px-2.5 py-1.5 flex items-center justify-between gap-2 text-[11px]">
                              <span className={`font-mono truncate ${isRec ? "text-accent font-semibold" : "text-muted"}`}>
                                {fname}
                              </span>
                              <a
                                href={`/api/projects/${slug}/thumbnails/${encodeURIComponent(fname)}`}
                                download={`${slug}_${fname}`}
                                className="inline-flex items-center gap-1 font-medium text-ink dark:text-stone-200 hover:text-accent shrink-0"
                              >
                                <Download className="w-3 h-3" />
                                {lang === "vi" ? "Tải về" : "Download"}
                              </a>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                    {artifacts.youtube_metadata?.recommended_thumbnail_reason && (
                      <div className="text-xs text-muted bg-paper dark:bg-graphite border border-line dark:border-graphite-line rounded-md px-3 py-2">
                        <span className="font-semibold text-ink dark:text-stone-200">
                          {lang === "vi" ? "Gợi ý chọn Thumbnail: " : "Thumbnail Pick: "}
                        </span>
                        {artifacts.youtube_metadata.recommended_thumbnail_reason}
                      </div>
                    )}
                  </>
                ) : (
                  <div className="p-4 rounded-md bg-paper dark:bg-graphite border border-dashed border-line dark:border-graphite-line text-center text-xs text-muted">
                    {lang === "vi"
                      ? "4 mẫu Thumbnail ([THUMB01]–[THUMB04]) sẽ tự động hiển thị tại đây sau khi đồng bộ từ Google Flow (không bao giờ lọt vào timeline video)."
                      : "4 Thumbnail variants ([THUMB01]–[THUMB04]) will appear here once synced from Google Flow (automatically separated from video scenes)."}
                  </div>
                )}

                <div className="pt-3 border-t border-line dark:border-graphite-line space-y-2.5">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                      {lang === "vi" ? "Short Thumbnails (9:16 · 1080×1920)" : "Short Thumbnails (9:16 · 1080×1920)"}
                    </span>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="font-mono text-[11px] text-muted mr-1">
                        [STHUMB01]–[STHUMB04]
                      </span>
                      <button
                        type="button"
                        disabled={shortThumbBusy}
                        onClick={async () => {
                          setShortThumbBusy(true);
                          setShortThumbMsg("");
                          try {
                            const res = await api.exportShortThumbPrompts(slug);
                            const blob = new Blob([res.content + "\n"], { type: "text/plain;charset=utf-8" });
                            const url = URL.createObjectURL(blob);
                            const a = document.createElement("a");
                            a.href = url;
                            a.download = res.filename;
                            a.click();
                            URL.revokeObjectURL(url);
                            setShortThumbPath(res.path);
                            setShortThumbTargetDir("src");
                            setShortThumbMsg(
                              lang === "vi"
                                ? `Đã xuất ${res.count} prompt dọc tại:`
                                : `Exported ${res.count} vertical prompts to:`
                            );
                          } catch (e: any) {
                            setShortThumbMsg(e.message || "Export failed");
                          } finally {
                            setShortThumbBusy(false);
                          }
                        }}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite hover:border-accent text-[11px] font-medium text-ink dark:text-stone-200 disabled:opacity-40"
                      >
                        <Download className="w-3 h-3" />
                        {lang === "vi" ? "Xuất Prompt Short (9:16)" : "Export Short Prompts"}
                      </button>
                      <input
                        ref={shortThumbInputRef}
                        type="file"
                        accept="image/*"
                        multiple
                        className="hidden"
                        onChange={async (e) => {
                          const selected = Array.from(e.target.files || []);
                          e.target.value = "";
                          if (!selected.length) return;
                          setShortThumbBusy(true);
                          setShortThumbMsg("");
                          try {
                            const res = await api.uploadShortThumbnails(slug, selected);
                            setShortThumbPath("");
                            setShortThumbTargetDir("out");
                            setShortThumbMsg(
                              lang === "vi"
                                ? `Đã bổ sung ${res.exported.length} Short Thumb (đã xoá watermark, 1080×1920) -> out/short_thumbnail_*.png`
                                : `Added ${res.exported.length} Short Thumbnails (watermark cleaned, 1080×1920) -> out/short_thumbnail_*.png`
                            );
                            onRefresh();
                          } catch (err: any) {
                            setShortThumbMsg(err.message || "Upload failed");
                          } finally {
                            setShortThumbBusy(false);
                          }
                        }}
                      />
                      <button
                        type="button"
                        disabled={shortThumbBusy}
                        onClick={() => shortThumbInputRef.current?.click()}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-accent/60 bg-accent/10 hover:bg-accent/20 text-[11px] font-medium text-accent disabled:opacity-40"
                      >
                        {shortThumbBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Upload className="w-3 h-3" />}
                        {lang === "vi" ? "Bổ sung Short Thumb" : "Add Short Thumbs"}
                      </button>
                      {artifacts.short_thumbnails && artifacts.short_thumbnails.length > 1 && (
                        <button
                          type="button"
                          disabled={shortThumbBusy}
                          onClick={async () => {
                            setShortThumbBusy(true);
                            try {
                              await api.recommendShortThumbnail(slug);
                              onRefresh();
                            } catch (e: any) {
                              setShortThumbMsg(e.message || "Recommend failed");
                            } finally {
                              setShortThumbBusy(false);
                            }
                          }}
                          className="px-2 py-0.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite hover:border-accent text-[11px] font-medium text-ink dark:text-stone-200 transition-colors disabled:opacity-40"
                        >
                          {lang === "vi" ? "★ Đề xuất Cover" : "★ Recommend"}
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted bg-paper dark:bg-graphite border border-line dark:border-graphite-line rounded-md px-2.5 py-1.5">
                    <span>{lang === "vi" ? "Thư mục Downloads ảnh dọc:" : "Downloads folder:"}</span>
                    <code className="px-1.5 py-0.5 rounded bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line text-ink dark:text-stone-200 font-mono select-all">
                      {`${liveState.flow_folder_name || slug}-short-thumb`}
                    </code>
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard?.writeText(`${liveState.flow_folder_name || slug}-short-thumb`);
                        setShortFolderCopied(true);
                        setTimeout(() => setShortFolderCopied(false), 1500);
                      }}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-line dark:border-graphite-line hover:border-accent text-[10px] font-medium text-ink dark:text-stone-200"
                    >
                      {shortFolderCopied ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3" />}
                      {shortFolderCopied ? (lang === "vi" ? "Đã copy" : "Copied") : (lang === "vi" ? "Copy tên folder" : "Copy folder")}
                    </button>
                    <button
                      type="button"
                      disabled={shortThumbBusy}
                      onClick={async () => {
                        setShortThumbBusy(true);
                        setShortThumbMsg("");
                        setShortThumbPath("");
                        try {
                          const res = await api.syncShortThumbnailsFromDownloads(slug);
                          setShortThumbTargetDir("out");
                          setRefreshNonce(Date.now());
                          const dupNote =
                            res.duplicates_skipped > 0
                              ? lang === "vi"
                                ? ` (đã lọc ${res.duplicates_skipped} ảnh trùng)`
                                : ` (skipped ${res.duplicates_skipped} dupes)`
                              : "";
                          setShortThumbMsg(
                            lang === "vi"
                              ? `Đã đồng bộ ${res.exported.length} ảnh dọc từ ${res.folder_name}${dupNote} — đã xoá watermark & xuất 1080×1920!`
                              : `Synced ${res.exported.length} covers from ${res.folder_name}${dupNote} — watermark removed & exported 1080×1920!`
                          );
                          onRefresh();
                        } catch (e: any) {
                          setShortThumbMsg(e.message || "Sync failed");
                        } finally {
                          setShortThumbBusy(false);
                        }
                      }}
                      className="ml-auto inline-flex items-center gap-1 px-2.5 py-0.5 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-medium disabled:opacity-40"
                    >
                      {shortThumbBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <RefreshCw className="w-3 h-3" />}
                      {lang === "vi" ? "Đồng bộ từ Downloads" : "Sync Downloads"}
                    </button>
                  </div>
                  {shortThumbMsg && (
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-emerald-700 dark:text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded px-2.5 py-2">
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div>{shortThumbMsg}</div>
                        {shortThumbPath && (
                          <div className="font-mono text-[10px] break-all select-all opacity-90">
                            {shortThumbPath}
                          </div>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {shortThumbPath && (
                          <>
                            <button
                              type="button"
                              onClick={() => navigator.clipboard?.writeText(shortThumbPath)}
                              className="inline-flex items-center gap-1 px-2 py-1 rounded border border-emerald-500/40 bg-emerald-500/10 hover:bg-emerald-500/20 text-[10px] font-medium"
                            >
                              <Copy className="w-3 h-3" />
                              {lang === "vi" ? "Copy path" : "Copy"}
                            </button>
                            <button
                              type="button"
                              onClick={() => api.openShortThumbPrompts(slug).catch(() => {})}
                              className="inline-flex items-center gap-1 px-2 py-1 rounded border border-emerald-500/40 bg-emerald-500/25 hover:bg-emerald-500/35 text-[10px] font-semibold"
                            >
                              <FileText className="w-3 h-3" />
                              {lang === "vi" ? "Mở file prompt" : "Open file"}
                            </button>
                          </>
                        )}
                        <button
                          type="button"
                          onClick={() => api.openFolder(slug, shortThumbTargetDir).catch(() => {})}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded border border-emerald-500/40 bg-emerald-500/15 hover:bg-emerald-500/25 text-[10px] font-medium"
                        >
                          <FolderOpen className="w-3 h-3" />
                          {lang === "vi" ? `Mở thư mục ${shortThumbTargetDir}/` : `Open ${shortThumbTargetDir}/`}
                        </button>
                      </div>
                    </div>
                  )}
                  {artifacts.short_thumbnails && artifacts.short_thumbnails.length > 0 ? (
                    <>
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                        {artifacts.short_thumbnails.map((fname) => {
                          const isRec = artifacts.short_metadata?.recommended_short_thumbnail === fname;
                          return (
                            <div
                              key={fname}
                              className={`rounded-md overflow-hidden bg-paper dark:bg-graphite border ${
                                isRec
                                  ? "border-accent ring-2 ring-accent/25"
                                  : "border-line dark:border-graphite-line"
                              }`}
                            >
                              <div className="relative">
                                <img
                                  src={`/api/projects/${slug}/thumbnails/${encodeURIComponent(fname)}?t=${cacheBust}`}
                                  alt={fname}
                                  className="w-full aspect-[9/16] object-cover"
                                />
                                {isRec && (
                                  <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-accent text-white text-[9px] font-semibold shadow">
                                    {lang === "vi" ? "★ Đề xuất CTR" : "★ Best CTR"}
                                  </span>
                                )}
                              </div>
                              <div className="px-2 py-1 flex items-center justify-between gap-1 text-[10px]">
                                <span className={`font-mono truncate ${isRec ? "text-accent font-semibold" : "text-muted"}`}>
                                  {fname}
                                </span>
                                <a
                                  href={`/api/projects/${slug}/thumbnails/${encodeURIComponent(fname)}`}
                                  download={`${slug}_${fname}`}
                                  className="inline-flex items-center gap-0.5 font-medium text-ink dark:text-stone-200 hover:text-accent shrink-0"
                                >
                                  <Download className="w-3 h-3" />
                                </a>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                      {artifacts.short_metadata?.recommended_short_thumbnail_reason && (
                        <div className="text-xs text-muted bg-paper dark:bg-graphite border border-line dark:border-graphite-line rounded-md px-3 py-2">
                          <span className="font-semibold text-ink dark:text-stone-200">
                            {lang === "vi" ? "Gợi ý chọn Cover Short: " : "Short Cover Pick: "}
                          </span>
                          {artifacts.short_metadata.recommended_short_thumbnail_reason}
                        </div>
                      )}
                    </>
                  ) : (
                    <div className="p-3 rounded-md bg-paper dark:bg-graphite border border-dashed border-line dark:border-graphite-line text-center text-[11px] text-muted">
                      {lang === "vi"
                        ? "Chưa có Short Thumbnail dọc (9:16). Bấm 'Xuất Prompt Short (9:16)' để tải prompt tạo ảnh dọc trên Flow, sau đó bấm 'Bổ sung Short Thumb' để thêm vào và tự xoá watermark."
                        : "No vertical 9:16 Short thumbnails yet. Click 'Export Short Prompts' to generate them on Flow, then 'Add Short Thumbs' to import & auto-clean watermarks."}
                    </div>
                  )}
                </div>
              </div>

              {/* Promo Short Preview */}
              <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 flex flex-col sm:flex-row gap-4">
                <div className="w-full sm:w-44 shrink-0">
                  {artifacts.has_short ? (
                    <video
                      controls
                      src={`/api/projects/${slug}/media/short?t=${cacheBust}`}
                      className="w-full aspect-[9/16] rounded-md bg-black"
                    />
                  ) : (
                    <div className="w-full aspect-[9/16] rounded-md bg-paper dark:bg-graphite border border-dashed border-line dark:border-graphite-line flex items-center justify-center text-center p-3 text-[11px] text-muted">
                      9:16 Promo Short (Stage 8)
                    </div>
                  )}
                </div>
                <div className="flex-1 space-y-2">
                  <div className="text-xs font-semibold uppercase tracking-wider text-muted">
                    Auto Promo YouTube Short (9:16)
                  </div>
                  {shortMeta ? (
                    <>
                      <div className="text-sm font-medium text-ink dark:text-stone-100">
                        {shortMeta.short_title}
                      </div>
                      <div className="font-mono text-[11px] text-muted">
                        Clip window: {shortMeta.start_sec}s → {shortMeta.end_sec}s · Banner: “{shortMeta.headline}”
                      </div>
                      <p className="text-xs text-muted">{shortMeta.reason}</p>
                      {shortMeta.pinned_comment && (
                        <div className="pt-2 space-y-1.5">
                          <CopyBox
                            label={lang === "vi" ? "Bình luận đầu tiên để ghim (Short)" : "Pinned First Comment (Short)"}
                            value={shortMeta.pinned_comment}
                            rows={2}
                          />
                          <div className="flex flex-wrap items-center gap-2">
                            <button
                              type="button"
                              disabled={busyRegenComment}
                              onClick={async () => {
                                setBusyRegenComment(true);
                                setCommentQaMsg("");
                                try {
                                  const res = await api.regeneratePinnedComments(slug);
                                  setCommentQaMsg(`QA ${res.qa_score}/10 · ${res.qa_notes}`);
                                  onRefresh();
                                } finally {
                                  setBusyRegenComment(false);
                                }
                              }}
                              className="px-2.5 py-1 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-[11px] font-medium hover:bg-stone-100 dark:hover:bg-stone-800 disabled:opacity-50"
                            >
                              {busyRegenComment
                                ? "..."
                                : lang === "vi"
                                ? "Tạo lại & QA Bình luận"
                                : "Regenerate & QA Comments"}
                            </button>
                            {commentQaMsg && (
                              <span className="text-[11px] font-mono text-emerald-600 dark:text-emerald-400">
                                {commentQaMsg}
                              </span>
                            )}
                          </div>
                        </div>
                      )}
                    </>
                  ) : (
                    <p className="text-xs text-muted">
                      Automatically extracts the strongest 35–55s hook or twist with burned-in English
                      captions and a channel CTA banner.
                    </p>
                  )}

                  {/* Native Full-Screen 9:16 Multi-Short (#053 Gold Standard) */}
                  <div className="pt-2.5 mt-2 border-t border-line dark:border-graphite-line space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[11px] font-semibold text-amber-600 dark:text-amber-400">
                        {lang === "vi"
                          ? "Native Full-Screen 9:16 Multi-Short (Chuẩn #053)"
                          : "Native Full-Screen 9:16 Multi-Short"}
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <select
                          value={nativeShortsCount}
                          onChange={(e) => setNativeShortsCount(Number(e.target.value))}
                          className="px-1.5 py-1 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-[11px]"
                        >
                          <option value={0}>{lang === "vi" ? "Tự động đề xuất" : "Auto Recommend"}</option>
                          <option value={1}>1 Short</option>
                          <option value={2}>2 Shorts</option>
                          <option value={3}>3 Shorts</option>
                        </select>
                        <button
                          type="button"
                          disabled={nativeShortsBusy}
                          onClick={async () => {
                            setNativeShortsBusy(true);
                            setNativeShortsMsg("");
                            try {
                              const res = await api.exportNativeShortPrompts(slug, nativeShortsCount);
                              setNativeShortsPlan(res.shorts || []);
                              setNativeShortsRecReason(res.recommended_reason || "");
                              setNativeShortsMsg(
                                lang === "vi"
                                  ? `Đã đề xuất & xuất ${res.short_count} bộ prompt dọc 9:16 trong src/`
                                  : `Exported ${res.short_count} vertical 9:16 prompt packs in src/`
                              );
                            } catch (e: any) {
                              setNativeShortsMsg(e?.message || "Export failed");
                            } finally {
                              setNativeShortsBusy(false);
                            }
                          }}
                          className="px-2.5 py-1 rounded border border-amber-500/50 bg-amber-500/10 text-amber-700 dark:text-amber-300 text-[11px] font-medium hover:bg-amber-500/20 disabled:opacity-50"
                        >
                          {nativeShortsBusy
                            ? "..."
                            : lang === "vi"
                            ? "Đề xuất & Xuất Prompt 9:16"
                            : "Plan & Export 9:16 Prompts"}
                        </button>
                      </div>
                    </div>
                    {nativeShortsRecReason && (
                      <div className="text-[11px] text-amber-700 dark:text-amber-300/90">
                        {nativeShortsRecReason}
                      </div>
                    )}
                    {nativeShortsMsg && (
                      <div className="text-[11px] font-mono text-emerald-600 dark:text-emerald-400">
                        {nativeShortsMsg}
                      </div>
                    )}
                    {nativeShortsPlan.length > 0 && (
                      <div className="space-y-2">
                        {nativeShortsPlan.map((s: any) => (
                          <div
                            key={s.slot}
                            className="p-2.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-[11px] space-y-1.5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="min-w-0 flex-1">
                                <div className="font-semibold text-ink dark:text-stone-100 truncate">
                                  Short #{s.slot}: {s.short_title} ({s.duration_sec}s · {s.beat_count} ảnh 9:16)
                                </div>
                                <div className="font-mono text-[10px] text-muted truncate">
                                  Prompt: {s.prompts_filename} · Folder: {s.downloads_folder}
                                </div>
                              </div>
                              <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                                <button
                                  type="button"
                                  onClick={() => api.openNativeShortPrompt(slug, s.slot).catch(() => {})}
                                  className="px-2 py-1 rounded border border-line dark:border-graphite-line text-[10px] hover:bg-stone-100 dark:hover:bg-stone-800"
                                >
                                  {lang === "vi" ? "Mở Prompt" : "Open Prompt"}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    navigator.clipboard.writeText(s.downloads_folder);
                                    setCopiedShortFolder(s.slot);
                                    setTimeout(() => setCopiedShortFolder(null), 1500);
                                  }}
                                  className="px-2 py-1 rounded border border-line dark:border-graphite-line text-[10px] hover:bg-stone-100 dark:hover:bg-stone-800"
                                >
                                  {copiedShortFolder === s.slot
                                    ? "Copied!"
                                    : lang === "vi"
                                    ? "Copy Folder"
                                    : "Copy Folder"}
                                </button>
                                {s.built && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      setActiveShortPreviewSlot(activeShortPreviewSlot === s.slot ? null : s.slot)
                                    }
                                    className="px-2 py-1 rounded border border-sky-500/50 text-sky-600 dark:text-sky-400 text-[10px] hover:bg-sky-500/10"
                                  >
                                    {activeShortPreviewSlot === s.slot ? "Ẩn" : "Xem"}
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (activeShortSeoSlot === s.slot) {
                                      setActiveShortSeoSlot(null);
                                      return;
                                    }
                                    setShortSeoDrafts((prev) => ({
                                      ...prev,
                                      [s.slot]: prev[s.slot] || {
                                        title: s.short_title || "",
                                        desc: s.short_description || "",
                                        tags: Array.isArray(s.tags) ? s.tags.join(", ") : "",
                                        comment: s.pinned_comment || "",
                                        publishAt: s.suggested_publish_at || "",
                                        thumb: (s.thumbnails && s.thumbnails[0]) || "",
                                      },
                                    }));
                                    setActiveShortSeoSlot(s.slot);
                                  }}
                                  className="px-2 py-1 rounded border border-amber-500/50 text-amber-600 dark:text-amber-400 text-[10px] hover:bg-amber-500/10"
                                >
                                  {activeShortSeoSlot === s.slot ? "Đóng SEO" : "SEO & Đăng"}
                                </button>
                                <button
                                  type="button"
                                  disabled={nativeShortsBusy}
                                  onClick={async () => {
                                    setNativeShortsBusy(true);
                                    setNativeShortsMsg("");
                                    try {
                                      await api.buildNativeShort(slug, s.slot, s.downloads_folder);
                                      setNativeShortsMsg(`Đã dựng xong Short #${s.slot} Full-Screen 9:16!`);
                                      const p = await api.getNativeShortsPlan(slug);
                                      setNativeShortsPlan(p.shorts || []);
                                      onRefresh();
                                    } catch (e: any) {
                                      setNativeShortsMsg(e?.message || `Build Short #${s.slot} failed`);
                                    } finally {
                                      setNativeShortsBusy(false);
                                    }
                                  }}
                                  className="px-2.5 py-1 rounded bg-emerald-600 text-white text-[10px] font-medium hover:bg-emerald-700 disabled:opacity-50"
                                >
                                  {lang === "vi" ? `Dựng #${s.slot} (9:16)` : `Build #${s.slot}`}
                                </button>
                              </div>
                            </div>
                            {s.uploaded?.video_id && (
                              <div className="text-[10px] text-emerald-600 dark:text-emerald-400 flex items-center gap-2">
                                <span>
                                  ✓ Đã đăng YouTube ({s.uploaded.video_id})
                                  {s.uploaded.publish_at ? ` · Hẹn: ${s.uploaded.publish_at}` : ""}
                                </span>
                                <a
                                  href={`https://studio.youtube.com/video/${s.uploaded.video_id}/edit`}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="underline font-medium"
                                >
                                  Mở Studio
                                </a>
                              </div>
                            )}
                            {activeShortSeoSlot === s.slot && shortSeoDrafts[s.slot] && (
                              <div className="mt-1.5 p-2.5 rounded border border-amber-500/30 bg-amber-500/5 space-y-2">
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                                  <div className="sm:col-span-2">
                                    <label className="text-[10px] text-muted block mb-0.5">
                                      Tiêu đề SEO Short ({shortSeoDrafts[s.slot].title.length}/62 ký tự)
                                    </label>
                                    <input
                                      type="text"
                                      value={shortSeoDrafts[s.slot].title}
                                      onChange={(e) =>
                                        setShortSeoDrafts((prev) => ({
                                          ...prev,
                                          [s.slot]: { ...prev[s.slot], title: e.target.value },
                                        }))
                                      }
                                      className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                    />
                                  </div>
                                  <div className="sm:col-span-2">
                                    <label className="text-[10px] text-muted block mb-0.5">Mô tả & Hashtags (0 emoji)</label>
                                    <textarea
                                      rows={2}
                                      value={shortSeoDrafts[s.slot].desc}
                                      onChange={(e) =>
                                        setShortSeoDrafts((prev) => ({
                                          ...prev,
                                          [s.slot]: { ...prev[s.slot], desc: e.target.value },
                                        }))
                                      }
                                      className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                    />
                                  </div>
                                  <div>
                                    <label className="text-[10px] text-muted block mb-0.5">Từ khoá (Tags, cách nhau dấu phẩy)</label>
                                    <input
                                      type="text"
                                      value={shortSeoDrafts[s.slot].tags}
                                      onChange={(e) =>
                                        setShortSeoDrafts((prev) => ({
                                          ...prev,
                                          [s.slot]: { ...prev[s.slot], tags: e.target.value },
                                        }))
                                      }
                                      className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                    />
                                  </div>
                                  <div>
                                    <label className="text-[10px] text-muted block mb-0.5">Bình luận ghim (câu hỏi mở)</label>
                                    <input
                                      type="text"
                                      value={shortSeoDrafts[s.slot].comment}
                                      onChange={(e) =>
                                        setShortSeoDrafts((prev) => ({
                                          ...prev,
                                          [s.slot]: { ...prev[s.slot], comment: e.target.value },
                                        }))
                                      }
                                      className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                    />
                                  </div>
                                  <div>
                                    <label className="text-[10px] text-muted block mb-0.5">Hẹn giờ đăng (Giờ VN +07:00)</label>
                                    <input
                                      type="datetime-local"
                                      value={shortSeoDrafts[s.slot].publishAt}
                                      onChange={(e) =>
                                        setShortSeoDrafts((prev) => ({
                                          ...prev,
                                          [s.slot]: { ...prev[s.slot], publishAt: e.target.value },
                                        }))
                                      }
                                      className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                    />
                                  </div>
                                  <div>
                                    <label className="text-[10px] text-muted block mb-0.5">Thumbnail 9:16</label>
                                    <select
                                      value={shortSeoDrafts[s.slot].thumb}
                                      onChange={(e) =>
                                        setShortSeoDrafts((prev) => ({
                                          ...prev,
                                          [s.slot]: { ...prev[s.slot], thumb: e.target.value },
                                        }))
                                      }
                                      className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                                    >
                                      <option value="">Tự động</option>
                                      {(s.thumbnails || []).map((tn: string) => (
                                        <option key={tn} value={tn}>
                                          {tn}
                                        </option>
                                      ))}
                                    </select>
                                  </div>
                                </div>
                                <div className="flex items-center justify-end gap-2">
                                  <button
                                    type="button"
                                    disabled={!s.built || uploadingShortSlot === s.slot}
                                    onClick={async () => {
                                      const d = shortSeoDrafts[s.slot];
                                      setUploadingShortSlot(s.slot);
                                      setNativeShortsMsg("");
                                      try {
                                        const res = await api.uploadNativeShort(slug, {
                                          slot: s.slot,
                                          title: d.title,
                                          description: d.desc,
                                          tags: d.tags.split(",").map((x) => x.trim()).filter(Boolean),
                                          pinned_comment: d.comment,
                                          publish_at: d.publishAt,
                                          account_id: ytAccountId || "",
                                          thumbnail_filename: d.thumb || "",
                                          localization_preset: ytLocalizationPreset || "global_15",
                                        });
                                        setNativeShortsMsg(
                                          `Đã đăng Short #${s.slot} thành công (${res.upload?.video_id})!`
                                        );
                                        const p = await api.getNativeShortsPlan(slug);
                                        setNativeShortsPlan(p.shorts || []);
                                      } catch (e: any) {
                                        setNativeShortsMsg(e?.message || `Upload Short #${s.slot} failed`);
                                      } finally {
                                        setUploadingShortSlot(null);
                                      }
                                    }}
                                    className="px-3 py-1.5 rounded bg-red-600 text-white text-[11px] font-medium hover:bg-red-700 disabled:opacity-50"
                                  >
                                    {uploadingShortSlot === s.slot
                                      ? `Đang đăng Short #${s.slot}...`
                                      : `Đăng YouTube Short #${s.slot}`}
                                  </button>
                                </div>
                              </div>
                            )}
                            {activeShortPreviewSlot === s.slot && s.built && (
                              <video
                                controls
                                src={`/api/projects/${slug}/media/short_0${s.slot}?t=${cacheBust}`}
                                className="w-40 aspect-[9/16] rounded bg-black mt-1"
                              />
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {/* TikTok Full Video (9:16) */}
              <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 flex flex-col sm:flex-row gap-4">
                <div className="w-full sm:w-44 shrink-0">
                  {artifacts.has_tiktok ? (
                    <video
                      controls
                      src={`/api/projects/${slug}/media/tiktok?t=${cacheBust}`}
                      className="w-full aspect-[9/16] rounded-md bg-black"
                    />
                  ) : (
                    <div className="w-full aspect-[9/16] rounded-md bg-paper dark:bg-graphite border border-dashed border-line dark:border-graphite-line flex items-center justify-center text-center p-3 text-[11px] text-muted">
                      TikTok Full 9:16
                    </div>
                  )}
                </div>
                <div className="flex-1 space-y-2.5">
                  <div className="text-xs font-semibold uppercase tracking-wider text-muted">
                    {lang === "vi" ? "TikTok Full Video (9:16 · Toàn bộ video)" : "TikTok Full Video (9:16 · Full Episode)"}
                  </div>
                  <p className="text-xs text-muted">
                    {lang === "vi"
                      ? "Xuất toàn bộ video gốc sang khung dọc 9:16 (1080×1920) kèm phụ đề burn-in để đăng thẳng lên TikTok."
                      : "Converts the entire main episode into a 1080×1920 vertical video with burned-in captions for TikTok."}
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busyTiktok || !artifacts.has_video}
                      onClick={async () => {
                        setBusyTiktok(true);
                        try {
                          await api.generateTiktokFull(slug);
                          onRefresh();
                        } finally {
                          setBusyTiktok(false);
                        }
                      }}
                      className="px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90 disabled:opacity-50"
                    >
                      {busyTiktok
                        ? lang === "vi"
                          ? "Đang render TikTok..."
                          : "Rendering TikTok..."
                        : artifacts.has_tiktok
                        ? lang === "vi"
                          ? "Render lại TikTok Full"
                          : "Re-render TikTok Full"
                        : lang === "vi"
                        ? "Tạo TikTok Full (9:16)"
                        : "Generate TikTok Full (9:16)"}
                    </button>
                    {artifacts.has_tiktok && (
                      <a
                        href={`/api/projects/${slug}/media/tiktok`}
                        download={`${slug}_tiktok_full.mp4`}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-stone-100 dark:hover:bg-stone-800"
                      >
                        <Download className="w-3.5 h-3.5" />
                        {lang === "vi" ? "Tải TikTok MP4" : "Download TikTok MP4"}
                      </a>
                    )}
                  </div>
                  {tiktokMeta && (
                    <div className="pt-2 space-y-2">
                      <CopyBox
                        label={lang === "vi" ? "Tiêu đề TikTok" : "TikTok Title"}
                        value={tiktokMeta.tiktok_title}
                        rows={1}
                      />
                      <CopyBox
                        label={lang === "vi" ? "Caption & Hashtags TikTok" : "TikTok Caption & Hashtags"}
                        value={tiktokMeta.tiktok_caption}
                        rows={2}
                      />
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Gate 5 YouTube Upload Readiness Auditor */}
            <div className="lg:col-span-5 bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4 h-fit">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-muted">
                    {lang === "vi"
                      ? "Gate 5 · Đánh giá Chuẩn YouTube"
                      : "Gate 5 · YouTube Upload Auditor"}
                  </div>
                  <div className="text-xs text-muted mt-0.5">
                    {lang === "vi"
                      ? "Đánh giá Hook, nhịp độ, phụ đề & thông số kỹ thuật trước khi đăng"
                      : "Evaluates hook, pacing, subtitles & technical specs before upload"}
                  </div>
                </div>
                {audit && (
                  <div className="text-right">
                    <div className="text-2xl font-bold font-mono text-ink dark:text-stone-100">
                      {audit.upload_readiness_score}
                      <span className="text-xs font-normal text-muted">/100</span>
                    </div>
                    <span
                      className={`inline-block text-[10px] font-semibold px-2 py-0.5 rounded ${
                        audit.verdict === "READY TO UPLOAD"
                          ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                          : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                      }`}
                    >
                      {audit.verdict}
                    </span>
                  </div>
                )}
              </div>

              {audit ? (
                <div className="space-y-3 text-xs">
                  {/* Detailed 100-Point Scoring Rubric Breakdown */}
                  <div className="p-3 rounded-md bg-paper dark:bg-graphite border border-line dark:border-graphite-line space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-ink dark:text-stone-200">
                        {lang === "vi" ? "Chi tiết Thang điểm QA (100đ)" : "QA Score Breakdown (100 pts)"}
                      </span>
                      <span className="text-[10px] font-mono text-muted">
                        Hook 25 · Script 20 · Pacing 20 · Audio 15 · Tech 20
                      </span>
                    </div>
                    {audit.score_breakdown && audit.score_breakdown.length > 0 ? (
                      <div className="space-y-2">
                        {audit.score_breakdown.map((row, idx) => {
                          const ratio = row.max_score > 0 ? row.score / row.max_score : 0;
                          const barColor =
                            ratio >= 0.85
                              ? "bg-emerald-500"
                              : ratio >= 0.65
                              ? "bg-amber-500"
                              : "bg-red-500";
                          const textColor =
                            ratio >= 0.85
                              ? "text-emerald-700 dark:text-emerald-400"
                              : ratio >= 0.65
                              ? "text-amber-700 dark:text-amber-400"
                              : "text-red-700 dark:text-red-400";
                          return (
                            <div key={idx} className="space-y-1">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-medium text-ink dark:text-stone-200">
                                  {row.criterion}
                                </span>
                                <span className={`font-mono font-bold ${textColor}`}>
                                  {row.score}/{row.max_score}
                                </span>
                              </div>
                              <div className="w-full h-1.5 rounded-full bg-stone-200 dark:bg-stone-800 overflow-hidden">
                                <div
                                  className={`h-full rounded-full ${barColor}`}
                                  style={{ width: `${Math.max(4, Math.min(100, ratio * 100))}%` }}
                                />
                              </div>
                              {row.reason && (
                                <p className="text-[11px] text-muted leading-snug">{row.reason}</p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      <div className="text-[11px] text-muted leading-relaxed">
                        {lang === "vi"
                          ? "Thang 100đ: Hook 0–30s (25đ) · Kịch bản & Cấu trúc (20đ) · Nhịp chuyển cảnh <8s (20đ) · Âm thanh & khoảng lặng (15đ) · Kỹ thuật 1080p/bt709/-14 LUFS & SRT (20đ). Chạy lại Stage 9 để xem điểm tách chi tiết từng mục."
                          : "100-pt rubric: 0–30s Hook (25) · Script & Structure (20) · Visual Pacing <8s (20) · Audio & Dead-Air (15) · Tech 1080p/bt709/-14 LUFS & SRT (20). Re-run Stage 9 for per-criterion breakdown."}
                      </div>
                    )}
                  </div>

                  <div className="p-3 rounded-md bg-paper dark:bg-graphite border border-line dark:border-graphite-line">
                    <div className="font-semibold text-ink dark:text-stone-200 mb-1">
                      0–30s Hook & Retention
                    </div>
                    <p className="text-muted leading-relaxed">{audit.hook_assessment}</p>
                  </div>

                  <div className="p-3 rounded-md bg-paper dark:bg-graphite border border-line dark:border-graphite-line">
                    <div className="font-semibold text-ink dark:text-stone-200 mb-1">
                      {lang === "vi" ? "Phụ đề (output.srt)" : "Subtitles (output.srt)"}
                    </div>
                    <p className="text-muted leading-relaxed">{audit.subtitle_quality}</p>
                  </div>

                  {audit.strengths?.length > 0 && (
                    <div>
                      <div className="font-semibold text-emerald-700 dark:text-emerald-400 mb-1">
                        {lang === "vi" ? "Điểm mạnh" : "Strengths"}
                      </div>
                      <ul className="list-disc pl-4 space-y-1 text-muted">
                        {audit.strengths.map((s, i) => (
                          <li key={i}>{s}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {audit.action_items?.length > 0 && (
                    <div>
                      <div className="font-semibold text-amber-700 dark:text-amber-400 mb-1">
                        {lang === "vi" ? "Cần chỉnh trước khi đăng" : "Pre-Upload Checklist"}
                      </div>
                      <ul className="list-disc pl-4 space-y-1 text-muted">
                        {audit.action_items.map((a, i) => (
                          <li key={i}>{a}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {audit.cross_check_notes && (
                    <div className="p-3 rounded-md bg-paper dark:bg-graphite border border-line dark:border-graphite-line">
                      <div className="font-semibold text-ink dark:text-stone-200 mb-1">
                        Mistral Clarity & CTR Cross-Check
                      </div>
                      <p className="text-muted leading-relaxed">{audit.cross_check_notes}</p>
                    </div>
                  )}

                  {audit.ai_disclosure_note && (
                    <div className="pt-2 border-t border-line dark:border-graphite-line text-[11px] text-muted">
                      <span className="font-semibold">YouTube Upload Note:</span> {audit.ai_disclosure_note}
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-xs text-muted py-6 text-center border border-dashed border-line dark:border-graphite-line rounded-md">
                  Run Stage 9 (QA & SEO) to audit your finished video for YouTube upload readiness.
                </div>
              )}
            </div>
          </div>
          </div>
        )}

        {/* TAB 2: SEO Metadata & Short Pack */}
        {activeTab === "seo" && (
          <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
            {seo ? (
              <>
                <CopyBox label="Recommended Viral Title" value={seo.recommended_title || ""} rows={1} />
                {seo.viral_titles && seo.viral_titles.length > 1 && (
                  <CopyBox
                    label="Alternative Title Options (< 70 chars)"
                    value={seo.viral_titles.join("\n")}
                    rows={3}
                  />
                )}
                {seo.thumbnail_texts && seo.thumbnail_texts.length > 0 && (
                  <CopyBox
                    label="Thumbnail Text Options (2–4 words, mobile-readable)"
                    value={seo.thumbnail_texts.join("  |  ")}
                    rows={1}
                  />
                )}
                <CopyBox
                  label="YouTube Description (Hook + Chapters + Hashtags)"
                  value={(() => {
                    const desc = (seo.description || "").trim();
                    const missing = (seo.hashtags || []).filter(
                      (h) => !desc.toLowerCase().includes(h.toLowerCase())
                    );
                    return missing.length > 0 ? `${desc}\n\n${missing.join(" ")}` : desc;
                  })()}
                  rows={9}
                />
                <CopyBox label="Viral SEO Tags (Comma-separated)" value={seo.tags || ""} mono rows={3} />
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-line dark:border-graphite-line">
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                    {lang === "vi" ? "Bình luận ghim (Video chính & Short)" : "Pinned Comments (Main & Short)"}
                  </span>
                  <div className="flex items-center gap-2">
                    {commentQaMsg && (
                      <span className="text-[11px] font-mono text-emerald-600 dark:text-emerald-400">
                        {commentQaMsg}
                      </span>
                    )}
                    <button
                      type="button"
                      disabled={busyRegenComment}
                      onClick={async () => {
                        setBusyRegenComment(true);
                        setCommentQaMsg("");
                        try {
                          const res = await api.regeneratePinnedComments(slug);
                          setCommentQaMsg(`QA ${res.qa_score}/10 · ${res.qa_notes}`);
                          onRefresh();
                        } finally {
                          setBusyRegenComment(false);
                        }
                      }}
                      className="px-2.5 py-1 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-[11px] font-medium hover:bg-stone-100 dark:hover:bg-stone-800 disabled:opacity-50"
                    >
                      {busyRegenComment
                        ? "..."
                        : lang === "vi"
                        ? "Tạo lại & QA Bình luận"
                        : "Regenerate & QA Comments"}
                    </button>
                  </div>
                </div>
                {seo.pinned_comment && (
                  <CopyBox
                    label={lang === "vi" ? "Bình luận đầu tiên để ghim (Video chính)" : "Main Video Pinned First Comment"}
                    value={seo.pinned_comment}
                    rows={2}
                  />
                )}
                {seo.thumbnail_prompt && (
                  <CopyBox
                    label="Google Flow Thumbnail Prompt (Nano Banana 2.1)"
                    value={seo.thumbnail_prompt}
                    mono
                    rows={3}
                  />
                )}
                {shortMeta && (
                  <div className="pt-4 border-t border-line dark:border-graphite-line space-y-3">
                    <CopyBox label="Promo Short Title" value={shortMeta.short_title} rows={1} />
                    <CopyBox
                      label="Promo Short Description & Hashtags"
                      value={shortMeta.short_description}
                      rows={3}
                    />
                    {shortMeta.pinned_comment && (
                      <CopyBox
                        label={lang === "vi" ? "Bình luận đầu tiên để ghim (Gây hứng thú & kéo view)" : "Short Pinned First Comment (Engagement Hook)"}
                        value={shortMeta.pinned_comment}
                        rows={2}
                      />
                    )}
                  </div>
                )}
              </>
            ) : (
              <div className="text-xs text-muted py-8 text-center">
                SEO Metadata will be generated automatically at Stage 9.
              </div>
            )}
          </div>
        )}

        {/* TAB 3: Script & Voice */}
        {activeTab === "script" && (
          <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
            {artifacts.has_voice && (
              <div className="flex items-center justify-between gap-4 p-3 rounded-md bg-paper dark:bg-graphite border border-line dark:border-graphite-line">
                <span className="text-xs font-semibold text-muted uppercase">Narration Audio</span>
                <audio
                  controls
                  src={`/api/projects/${slug}/media/voice?t=${cacheBust}`}
                  className="flex-1 h-8"
                />
              </div>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-mono text-muted">
                {scriptDraft.trim() ? scriptDraft.trim().split(/\s+/).length : 0} words
              </span>
              <div className="flex items-center gap-2">
                <label className="cursor-pointer inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800">
                  <Upload className="w-3.5 h-3.5" />
                  {lang === "vi" ? "Import .txt" : "Import .txt"}
                  <input
                    type="file"
                    accept=".txt,.md,text/plain"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (!f) return;
                      const reader = new FileReader();
                      reader.onload = () => setScriptDraft(String(reader.result || ""));
                      reader.readAsText(f, "utf-8");
                      e.target.value = "";
                    }}
                  />
                </label>
                <button
                  type="button"
                  onClick={() => navigator.clipboard.writeText(scriptDraft)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800"
                >
                  <Copy className="w-3.5 h-3.5" />
                  Copy
                </button>
                <button
                  onClick={handleSaveScript}
                  disabled={savingScript}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium"
                >
                  <Save className="w-3.5 h-3.5" />
                  {savingScript ? "Saving…" : "Save Script"}
                </button>
              </div>
            </div>
            <textarea
              value={scriptDraft}
              onChange={(e) => setScriptDraft(e.target.value)}
              rows={16}
              className="w-full p-3.5 text-sm leading-relaxed rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-200 focus:outline-none focus:ring-2 focus:ring-ink/20"
            />
          </div>
        )}

        {/* TAB 4: Editable Subtitles (.srt) */}
        {activeTab === "srt" && (
          <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                  {lang === "vi"
                    ? isViVideo
                      ? "Phụ đề Tiếng Việt (out/output.srt)"
                      : "Phụ đề Tiếng Anh (out/output.srt)"
                    : isViVideo
                    ? "Vietnamese Subtitles (out/output.srt)"
                    : "English Subtitles (out/output.srt)"}
                </span>
                {srtSavedMsg && (
                  <span className="text-xs text-emerald-600 dark:text-emerald-400 font-medium">
                    {srtSavedMsg}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => navigator.clipboard.writeText(srtDraft)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-stone-50 dark:hover:bg-stone-800"
                >
                  <Copy className="w-3.5 h-3.5" />
                  Copy
                </button>
                <button
                  type="button"
                  onClick={handleSaveSrt}
                  disabled={savingSrt}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium disabled:opacity-50"
                >
                  <Save className="w-3.5 h-3.5" />
                  {savingSrt
                    ? lang === "vi"
                      ? "Đang lưu…"
                      : "Saving…"
                    : lang === "vi"
                    ? "Lưu .srt"
                    : "Save .srt"}
                </button>
                {artifacts.has_srt && (
                  <a
                    href={`/api/projects/${slug}/media/srt`}
                    download={`${slug}_${isViVideo ? "vi" : "en"}.srt`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-stone-50 dark:hover:bg-stone-800"
                  >
                    <Download className="w-3.5 h-3.5" />
                    {lang === "vi" ? "Tải .srt" : "Download .srt"}
                  </a>
                )}
              </div>
            </div>
            <textarea
              value={srtDraft}
              onChange={(e) => setSrtDraft(e.target.value)}
              rows={18}
              placeholder={
                lang === "vi"
                  ? "Phụ đề output.srt sẽ hiển thị tại đây sau Stage 4..."
                  : "output.srt will appear after Stage 4 / Stage 7."
              }
              className="w-full p-3.5 rounded-md bg-paper dark:bg-graphite border border-line dark:border-graphite-line text-xs font-mono leading-relaxed text-ink dark:text-stone-200 focus:outline-none focus:ring-2 focus:ring-ink/20"
            />
          </div>
        )}
        </>
        )}
      </div>

      {/* Collapsible Live Pipeline Console */}
      <div className="border-t border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface">
        <div className="w-full px-6 py-2 flex items-center justify-between text-xs font-mono text-muted">
          <button
            onClick={() => setShowLogs((v) => !v)}
            className="inline-flex items-center gap-2 hover:text-ink dark:hover:text-stone-200"
          >
            <Terminal className="w-3.5 h-3.5" />
            {t.consoleTitle} ({liveState.logs.length} {t.lines})
          </button>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => navigator.clipboard.writeText(liveState.logs.join("\n"))}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-line dark:border-graphite-line hover:text-ink dark:hover:text-stone-100 hover:bg-stone-100 dark:hover:bg-stone-800"
              title="Copy all logs"
            >
              <Copy className="w-3 h-3" />
              Copy logs
            </button>
            <button
              onClick={() => setShowLogs((v) => !v)}
              className="hover:text-ink dark:hover:text-stone-200"
            >
              {showLogs ? t.collapse : t.expand}
            </button>
          </div>
        </div>
        {showLogs && (
          <div className="h-40 overflow-y-auto px-6 pb-3 font-mono text-[11px] leading-relaxed text-stone-700 dark:text-stone-300 bg-paper/60 dark:bg-graphite/60 select-text cursor-text">
            {liveState.logs.map((line, i) => (
              <div key={i} className="whitespace-pre-wrap select-text">
                {line}
              </div>
            ))}
            <div ref={logEndRef} />
          </div>
        )}
      </div>
    </div>
  );
};
