import React from "react";
import {
  CheckCircle2,
  Circle,
  Clock,
  Loader2,
  RotateCcw,
  XCircle,
} from "lucide-react";
import type { StepDefinition, StepState } from "../types";

interface Props {
  definitions: StepDefinition[];
  steps: Record<string, StepState>;
  selectedStep: string;
  onSelectStep: (id: string) => void;
  onRerunFrom: (id: string) => void;
  isRunning: boolean;
}

export const PipelineStrip: React.FC<Props> = ({
  definitions,
  steps,
  selectedStep,
  onSelectStep,
  onRerunFrom,
  isRunning,
}) => {
  return (
    <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-3 overflow-x-auto">
      <div className="flex items-center gap-1.5 min-w-max">
        {definitions.map((def, idx) => {
          const st = steps[def.id];
          const status = st?.status || "idle";
          const isSelected = selectedStep === def.id;

          let icon = <Circle className="w-4 h-4 text-muted" />;
          let ring = "border-line dark:border-graphite-line";
          if (status === "passed") {
            icon = <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />;
            ring = "border-emerald-200 dark:border-emerald-900/60";
          } else if (status === "running") {
            icon = <Loader2 className="w-4 h-4 text-amber-600 animate-spin" />;
            ring = "border-amber-400 dark:border-amber-600 bg-amber-50/50 dark:bg-amber-950/20";
          } else if (status === "waiting_flow") {
            icon = <Clock className="w-4 h-4 text-orange-600 animate-pulse" />;
            ring = "border-orange-300 dark:border-orange-700 bg-orange-50/50 dark:bg-orange-950/20";
          } else if (status === "failed") {
            icon = <XCircle className="w-4 h-4 text-red-600" />;
            ring = "border-red-300 dark:border-red-800 bg-red-50/50 dark:bg-red-950/20";
          }

          return (
            <React.Fragment key={def.id}>
              <div
                onClick={() => onSelectStep(def.id)}
                className={`group relative flex items-center gap-2 px-3 py-2 rounded-md border cursor-pointer transition-colors ${ring} ${
                  isSelected
                    ? "ring-2 ring-ink/80 dark:ring-stone-200/80"
                    : "hover:bg-stone-50 dark:hover:bg-stone-800/40"
                }`}
              >
                {icon}
                <div className="leading-tight">
                  <div className="text-xs font-semibold text-ink dark:text-stone-100 whitespace-nowrap">
                    {def.short}
                  </div>
                  <div className="text-[11px] font-mono text-muted whitespace-nowrap">
                    {status === "running"
                      ? `${st?.progress ?? 0}%`
                      : st?.duration_sec != null
                      ? `${st.duration_sec}s`
                      : status === "waiting_flow"
                      ? "waiting flow"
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
      </div>
    </div>
  );
};
