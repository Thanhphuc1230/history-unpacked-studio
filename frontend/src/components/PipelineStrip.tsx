import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Circle,
  Clock,
  Loader2,
  RotateCcw,
  XCircle,
} from "lucide-react";
import type { StepDefinition, StepState } from "../types";

function formatElapsed(startedAt?: string | null, nowMs?: number): string {
  if (!startedAt) return "";
  const parsed = Date.parse(startedAt.replace(" ", "T"));
  if (Number.isNaN(parsed)) return "";
  const sec = Math.max(0, Math.floor(((nowMs ?? Date.now()) - parsed) / 1000));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

interface Props {
  definitions: StepDefinition[];
  steps: Record<string, StepState>;
  selectedStep: string;
  onSelectStep: (id: string) => void;
  onRerunFrom: (id: string) => void;
  isRunning: boolean;
  uploadedToYoutube?: boolean;
  onToggleUploaded?: () => void;
}

export const PipelineStrip: React.FC<Props> = ({
  definitions,
  steps,
  selectedStep,
  onSelectStep,
  onRerunFrom,
  isRunning,
  uploadedToYoutube = false,
  onToggleUploaded,
}) => {
  const runningSteps = definitions
    .map((d) => ({ def: d, st: steps[d.id] }))
    .filter((x) => x.st?.status === "running" || x.st?.status === "waiting_flow");

  const [nowMs, setNowMs] = useState(() => Date.now());
  const hasActiveRun = runningSteps.some((x) => x.st?.status === "running");

  useEffect(() => {
    if (!hasActiveRun) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [hasActiveRun]);

  return (
    <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-3 space-y-2.5 overflow-x-auto">
      <div className="flex items-center gap-1.5 min-w-max">
        {definitions.map((def, idx) => {
          const st = steps[def.id];
          const status = st?.status || "idle";
          const pct = Math.max(0, Math.min(100, st?.progress ?? 0));
          const isSelected = selectedStep === def.id;

          let icon = <Circle className="w-4 h-4 text-muted" />;
          let ring = "border-line dark:border-graphite-line";
          if (status === "passed") {
            icon = <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />;
            ring = "border-emerald-200 dark:border-emerald-900/60";
          } else if (status === "running") {
            icon = <Loader2 className="w-4 h-4 text-amber-600 animate-spin" />;
            ring = "border-amber-400 dark:border-amber-500 bg-amber-50/70 dark:bg-amber-950/30 shadow-sm";
          } else if (status === "waiting_flow") {
            icon = <Clock className="w-4 h-4 text-orange-600 animate-pulse" />;
            ring = "border-orange-300 dark:border-orange-700 bg-orange-50/50 dark:bg-orange-950/20";
          } else if (status === "needs_polish") {
            icon = <Clock className="w-4 h-4 text-amber-600" />;
            ring = "border-amber-400 dark:border-amber-600 bg-amber-50/70 dark:bg-amber-950/30";
          } else if (status === "failed") {
            icon = <XCircle className="w-4 h-4 text-red-600" />;
            ring = "border-red-300 dark:border-red-800 bg-red-50/50 dark:bg-red-950/20";
          }

          return (
            <React.Fragment key={def.id}>
              <div
                onClick={() => onSelectStep(def.id)}
                title={st?.message || def.description}
                className={`group relative overflow-hidden flex items-center gap-2 px-3 py-2 rounded-md border cursor-pointer transition-colors ${ring} ${
                  isSelected
                    ? "ring-2 ring-ink/80 dark:ring-stone-200/80"
                    : "hover:bg-stone-50 dark:hover:bg-stone-800/40"
                }`}
              >
                {icon}
                <div className="leading-tight">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-ink dark:text-stone-100 whitespace-nowrap">
                    <span>{def.short}</span>
                    {status === "running" && (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] font-mono font-bold bg-amber-500/20 text-amber-700 dark:text-amber-300">
                        <span className="w-1.5 h-1.5 rounded-full bg-amber-500 animate-ping" />
                        RUN
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] font-mono text-muted whitespace-nowrap">
                    {status === "running"
                      ? `${pct}%${st?.started_at ? ` · ${formatElapsed(st.started_at, nowMs)}` : ""}`
                      : status === "waiting_flow"
                      ? `flow ${pct}%`
                      : status === "needs_polish"
                      ? "needs polish"
                      : st?.duration_sec != null
                      ? `${st.duration_sec}s`
                      : status}
                  </div>
                </div>
                {!isRunning && def.id !== "topics" && (
                  <button
                    title={`Re-run pipeline from ${def.name}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onRerunFrom(def.id);
                    }}
                    className="opacity-0 group-hover:opacity-100 ml-1 p-1 rounded hover:bg-stone-200 dark:hover:bg-stone-700 text-muted hover:text-ink dark:hover:text-white transition-opacity"
                  >
                    <RotateCcw className="w-3 h-3" />
                  </button>
                )}
                {(status === "running" || status === "waiting_flow") && (
                  <div className="absolute bottom-0 left-0 right-0 h-1 bg-stone-200/70 dark:bg-stone-800">
                    <div
                      className={`h-full transition-all duration-300 ${
                        status === "running" ? "bg-amber-500" : "bg-orange-500"
                      }`}
                      style={{ width: `${Math.max(4, pct)}%` }}
                    />
                  </div>
                )}
              </div>
              {idx < definitions.length - 1 && (
                <div
                  className={`w-4 h-[1.5px] shrink-0 ${
                    status === "passed"
                      ? "bg-emerald-500/60"
                      : "bg-line dark:bg-graphite-line"
                  }`}
                />
              )}
            </React.Fragment>
          );
        })}
        {onToggleUploaded && (
          <>
            <div
              className={`w-4 h-[1.5px] shrink-0 ${
                uploadedToYoutube
                  ? "bg-emerald-500/70"
                  : "bg-line dark:bg-graphite-line"
              }`}
            />
            <button
              type="button"
              onClick={onToggleUploaded}
              title={
                uploadedToYoutube
                  ? "Đã upload lên YouTube (bấm để bỏ đánh dấu)"
                  : "Đánh dấu video này đã upload lên YouTube"
              }
              className={`flex items-center gap-2 px-3 py-2 rounded-md border cursor-pointer transition-colors shrink-0 ${
                uploadedToYoutube
                  ? "border-emerald-500 bg-emerald-600 text-white shadow-sm hover:bg-emerald-700"
                  : "border-dashed border-line dark:border-graphite-line hover:border-emerald-500 hover:bg-emerald-50/40 dark:hover:bg-emerald-950/20 text-ink dark:text-stone-200"
              }`}
            >
              {uploadedToYoutube ? (
                <CheckCircle2 className="w-4 h-4 text-white shrink-0" />
              ) : (
                <Circle className="w-4 h-4 text-muted shrink-0" />
              )}
              <div className="leading-tight text-left">
                <div className="text-xs font-semibold whitespace-nowrap">
                  10. YouTube
                </div>
                <div
                  className={`text-[11px] font-mono whitespace-nowrap ${
                    uploadedToYoutube ? "text-emerald-100" : "text-muted"
                  }`}
                >
                  {uploadedToYoutube ? "done" : "chưa up"}
                </div>
              </div>
            </button>
          </>
        )}
      </div>

      {runningSteps.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 pt-1.5 border-t border-line/60 dark:border-graphite-line/60 text-xs">
          {runningSteps.map(({ def, st }) => {
            const pct = Math.max(0, Math.min(100, st?.progress ?? 0));
            return (
              <div
                key={def.id}
                className="flex items-center gap-2.5 flex-1 min-w-[260px] bg-paper dark:bg-graphite px-3 py-1.5 rounded border border-amber-300/60 dark:border-amber-800/60"
              >
                <Loader2 className="w-3.5 h-3.5 text-amber-500 animate-spin shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-ink dark:text-stone-100 truncate">
                      {def.short} — {st?.message || "Running..."}
                    </span>
                    <span className="font-mono font-bold text-amber-600 dark:text-amber-400 shrink-0">
                      {pct}%
                    </span>
                  </div>
                  <div className="w-full h-1.5 mt-1 rounded-full bg-stone-200 dark:bg-stone-800 overflow-hidden">
                    <div
                      className="h-full bg-amber-500 rounded-full transition-all duration-300"
                      style={{ width: `${Math.max(4, pct)}%` }}
                    />
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
