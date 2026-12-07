import React, { useEffect, useRef, useState } from "react";
import {
  Check,
  Copy,
  Download,
  ExternalLink,
  FolderOpen,
  Play,
  RefreshCw,
  Save,
  Square,
  Terminal,
  Upload,
} from "lucide-react";
import { api } from "../api";
import { dict, type Lang } from "../i18n";
import type { ProjectArtifacts, ProjectState, StepDefinition } from "../types";
import { PipelineStrip } from "./PipelineStrip";

interface Props {
  lang: Lang;
  slug: string;
  definitions: StepDefinition[];
  liveState: ProjectState | null;
  artifacts: ProjectArtifacts | null;
  onRefresh: () => void;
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
  onRefresh,
}) => {
  const t = dict[lang];
  const [selectedStep, setSelectedStep] = useState<string>("audit_meta");
  const [activeTab, setActiveTab] = useState<"review" | "seo" | "script" | "srt">("review");
  const [scriptDraft, setScriptDraft] = useState("");
  const [savingScript, setSavingScript] = useState(false);
  const [syncingFlow, setSyncingFlow] = useState(false);
  const [copiedFolder, setCopiedFolder] = useState(false);
  const [showLogs, setShowLogs] = useState(true);
  const logEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (artifacts?.script_text != null) {
      setScriptDraft(artifacts.script_text);
    }
  }, [slug, artifacts?.script_text]);

  useEffect(() => {
    if (liveState?.current_step) {
      setSelectedStep(liveState.current_step);
    }
  }, [liveState?.current_step]);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [liveState?.logs?.length]);

  if (!liveState || !artifacts) {
    return <div className="p-8 text-sm text-muted">Loading project…</div>;
  }

  const flowStep = liveState.steps["images"];
  const isWaitingFlow = flowStep?.status === "waiting_flow";
  const audit = artifacts.youtube_audit?.audit;
  const ff = artifacts.youtube_audit?.ffprobe || liveState.steps["build"]?.metrics?.ffprobe;
  const seo = artifacts.youtube_metadata;
  const shortMeta = artifacts.short_metadata;

  const handleSyncFlowNow = async () => {
    setSyncingFlow(true);
    try {
      await api.syncFlow(slug);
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

  const cacheBust = encodeURIComponent(liveState.updated_at || "1");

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
            {liveState.uploaded_to_youtube && (
              <span className="shrink-0 px-2 py-0.5 rounded bg-emerald-600 text-white text-[10px] font-semibold uppercase tracking-wide">
                done
              </span>
            )}
            <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-stone-100 dark:bg-stone-800 text-muted border border-line dark:border-graphite-line">
              project/{liveState.slug}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => api.openFolder(slug, "out")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800"
          >
            <FolderOpen className="w-3.5 h-3.5" />
            {t.openOut}
          </button>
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
          onSelectStep={setSelectedStep}
          onRerunFrom={(stepId) => api.runProject(slug, { from_step: stepId }).then(onRefresh)}
          isRunning={liveState.is_running}
          uploadedToYoutube={Boolean(liveState.uploaded_to_youtube)}
          onToggleUploaded={() =>
            api.setUploaded(slug, !liveState.uploaded_to_youtube).then(onRefresh)
          }
        />

        {/* Google Flow (h2dev_flow) Live Sync Card */}
        {(isWaitingFlow || selectedStep === "images" || selectedStep === "prompts") && (
          <div className="bg-surface dark:bg-graphite-surface border border-orange-300 dark:border-orange-800/80 rounded-lg p-4 flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-accent">
                  {t.flowTitle}
                </span>
                <span className="font-mono text-xs px-2 py-0.5 rounded bg-orange-50 dark:bg-orange-950/50 text-accent">
                  {artifacts.image_count} / {artifacts.prompts_count || "?"} {t.imagesSynced}
                </span>
              </div>
              <p className="text-xs text-muted leading-relaxed">
                {t.flowDesc1}{" "}
                <span className="font-mono text-ink dark:text-stone-200 select-all">image_prompts_{slug}.txt</span>{" "}
                {t.flowDesc2} <span className="font-semibold">h2dev_flow</span> {t.flowDesc3}{" "}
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
            <div className="flex items-center gap-2">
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
          </div>
        )}

        {/* Workbench Tabs */}
        <div className="flex items-center gap-1 border-b border-line dark:border-graphite-line">
          {[
            { id: "review", label: t.tabReview },
            { id: "seo", label: t.tabSeo },
            { id: "script", label: t.tabScript },
            { id: "srt", label: t.tabSrt },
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
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            {/* Main 16:9 Video + Short 9:16 Preview */}
            <div className="lg:col-span-7 space-y-4">
              <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                    Main YouTube Video (16:9 · 1080p)
                  </span>
                  {ff && (
                    <div className="flex items-center gap-1.5 font-mono text-[11px]">
                      <span className={`px-1.5 py-0.5 rounded ${ff.is_1080p ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-red-50 text-red-700"}`}>
                        {ff.resolution}
                      </span>
                      <span className={`px-1.5 py-0.5 rounded ${ff.is_bt709 ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-red-50 text-red-700"}`}>
                        {ff.color_space}
                      </span>
                      <span className={`px-1.5 py-0.5 rounded ${ff.is_lufs_ok ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-amber-50 text-amber-700"}`}>
                        {ff.integrated_lufs != null ? `${ff.integrated_lufs} LUFS` : "LUFS n/a"}
                      </span>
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
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                    {lang === "vi" ? "YouTube Thumbnails (16:9 · 1280×720)" : "YouTube Thumbnails (16:9 · 1280×720)"}
                  </span>
                  <span className="font-mono text-[11px] text-muted">
                    [THUMB01] · [THUMB02]
                  </span>
                </div>
                {artifacts.thumbnails && artifacts.thumbnails.length > 0 ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {artifacts.thumbnails.map((fname) => (
                      <div
                        key={fname}
                        className="border border-line dark:border-graphite-line rounded-md overflow-hidden bg-paper dark:bg-graphite"
                      >
                        <img
                          src={`/api/projects/${slug}/thumbnails/${encodeURIComponent(fname)}?t=${cacheBust}`}
                          alt={fname}
                          className="w-full aspect-video object-cover"
                        />
                        <div className="px-2.5 py-1.5 flex items-center justify-between gap-2 text-[11px]">
                          <span className="font-mono text-muted truncate">{fname}</span>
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
                    ))}
                  </div>
                ) : (
                  <div className="p-4 rounded-md bg-paper dark:bg-graphite border border-dashed border-line dark:border-graphite-line text-center text-xs text-muted">
                    {lang === "vi"
                      ? "2 mẫu Thumbnail ([THUMB01], [THUMB02]) sẽ tự động hiển thị tại đây sau khi đồng bộ từ Google Flow (không bao giờ lọt vào timeline video)."
                      : "2 Thumbnail variants ([THUMB01], [THUMB02]) will appear here once synced from Google Flow (automatically separated from video scenes)."}
                  </div>
                )}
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
                    </>
                  ) : (
                    <p className="text-xs text-muted">
                      Automatically extracts the strongest 35–55s hook or twist with burned-in English
                      captions and a channel CTA banner.
                    </p>
                  )}
                </div>
              </div>
            </div>

            {/* Gate 5 YouTube Upload Readiness Auditor */}
            <div className="lg:col-span-5 bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4 h-fit">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-muted">
                    Gate 5 · YouTube Upload Auditor
                  </div>
                  <div className="text-xs text-muted mt-0.5">
                    Evaluates hook, pacing, EN subtitles & technical specs before upload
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
                      English Subtitles (output.srt)
                    </div>
                    <p className="text-muted leading-relaxed">{audit.subtitle_quality}</p>
                  </div>

                  {audit.strengths?.length > 0 && (
                    <div>
                      <div className="font-semibold text-emerald-700 dark:text-emerald-400 mb-1">
                        Strengths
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
                        Pre-Upload Checklist
                      </div>
                      <ul className="list-disc pl-4 space-y-1 text-muted">
                        {audit.action_items.map((a, i) => (
                          <li key={i}>{a}</li>
                        ))}
                      </ul>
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
        )}

        {/* TAB 2: SEO Metadata & Short Pack */}
        {activeTab === "seo" && (
          <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
            {seo ? (
              <>
                <CopyBox label="Recommended Viral Title" value={seo.recommended_title || ""} rows={1} />
                {seo.viral_titles && seo.viral_titles.length > 1 && (
                  <CopyBox
                    label="Alternative Title Options"
                    value={seo.viral_titles.join("\n")}
                    rows={3}
                  />
                )}
                <CopyBox
                  label="YouTube Description (Hook + Chapters + Hashtags)"
                  value={seo.description || ""}
                  rows={8}
                />
                <CopyBox label="Viral SEO Tags (Comma-separated)" value={seo.tags || ""} mono rows={3} />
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

        {/* TAB 4: English Subtitles (.srt) */}
        {activeTab === "srt" && (
          <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                English Subtitles (out/output.srt)
              </span>
              {artifacts.has_srt && (
                <a
                  href={`/api/projects/${slug}/media/srt`}
                  download={`${slug}_en.srt`}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-stone-50 dark:hover:bg-stone-800"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download .srt
                </a>
              )}
            </div>
            <pre className="p-3.5 rounded-md bg-paper dark:bg-graphite border border-line dark:border-graphite-line text-xs font-mono overflow-x-auto max-h-96 whitespace-pre-wrap text-ink dark:text-stone-300">
              {artifacts.srt_preview || "output.srt will appear after Stage 4 / Stage 7."}
            </pre>
          </div>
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
