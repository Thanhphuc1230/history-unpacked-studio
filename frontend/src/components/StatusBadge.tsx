import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  CircleDashed,
  Clock,
  PieChart,
  XCircle,
} from "lucide-react";
import type { Lang } from "../i18n";
import type { ProjectStatusKey } from "../types";

export interface StatusMeta {
  key: ProjectStatusKey;
  labelEn: string;
  labelVi: string;
  pillClass: string;
  iconClass: string;
  Icon: React.FC<{ className?: string }>;
}

export const PROJECT_STATUS_LIST: StatusMeta[] = [
  {
    key: "pending",
    labelEn: "Pending",
    labelVi: "Pending",
    pillClass:
      "bg-amber-100 text-amber-800 border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800/70",
    iconClass: "text-amber-600 dark:text-amber-400",
    Icon: Clock,
  },
  {
    key: "in_review",
    labelEn: "In Review",
    labelVi: "In Review",
    pillClass:
      "bg-sky-100 text-sky-800 border-sky-200 dark:bg-sky-950/60 dark:text-sky-300 dark:border-sky-800/70",
    iconClass: "text-sky-600 dark:text-sky-400",
    Icon: AlertTriangle,
  },
  {
    key: "in_progress",
    labelEn: "In Progress",
    labelVi: "In Progress",
    pillClass:
      "bg-purple-100 text-purple-800 border-purple-200 dark:bg-purple-950/60 dark:text-purple-300 dark:border-purple-800/70",
    iconClass: "text-purple-600 dark:text-purple-400",
    Icon: PieChart,
  },
  {
    key: "not_started",
    labelEn: "Not started",
    labelVi: "Not started",
    pillClass:
      "bg-stone-200/80 text-stone-700 border-stone-300/80 dark:bg-stone-800 dark:text-stone-300 dark:border-stone-700",
    iconClass: "text-stone-500 dark:text-stone-400",
    Icon: CircleDashed,
  },
  {
    key: "cancelled",
    labelEn: "Cancelled",
    labelVi: "Cancelled",
    pillClass:
      "bg-red-100 text-red-700 border-red-200 dark:bg-red-950/60 dark:text-red-300 dark:border-red-800/70",
    iconClass: "text-red-600 dark:text-red-400",
    Icon: XCircle,
  },
  {
    key: "approved",
    labelEn: "Approved",
    labelVi: "Approved",
    pillClass:
      "bg-emerald-100 text-emerald-800 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800/70",
    iconClass: "text-emerald-600 dark:text-emerald-400",
    Icon: CheckCircle2,
  },
];

export const STATUS_MAP: Record<ProjectStatusKey, StatusMeta> = Object.fromEntries(
  PROJECT_STATUS_LIST.map((s) => [s.key, s])
) as Record<ProjectStatusKey, StatusMeta>;

export function resolveStatusMeta(status?: string | null): StatusMeta {
  const key = (status || "not_started") as ProjectStatusKey;
  return STATUS_MAP[key] || STATUS_MAP.not_started;
}

export const StatusPill: React.FC<{
  status?: string | null;
  lang?: Lang;
  compact?: boolean;
}> = ({ status, lang = "vi", compact = false }) => {
  const meta = resolveStatusMeta(status);
  const Icon = meta.Icon;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border font-medium whitespace-nowrap leading-none ${
        compact ? "px-1.5 py-0.5 text-[9.5px]" : "px-2.5 py-1 text-[11px]"
      } ${meta.pillClass}`}
    >
      <Icon className={`${compact ? "w-2.5 h-2.5" : "w-3 h-3"} shrink-0 ${meta.iconClass}`} />
      <span>{lang === "vi" ? meta.labelVi : meta.labelEn}</span>
    </span>
  );
};

export const StatusPicker: React.FC<{
  status?: string | null;
  lang?: Lang;
  onChange: (next: ProjectStatusKey) => void;
}> = ({ status, lang = "vi", onChange }) => {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const meta = resolveStatusMeta(status);
  const Icon = meta.Icon;

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [open]);

  return (
    <div ref={ref} className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title={lang === "vi" ? "Đổi trạng thái dự án" : "Change project status"}
        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-semibold transition-opacity hover:opacity-90 ${meta.pillClass}`}
      >
        <Icon className={`w-3.5 h-3.5 shrink-0 ${meta.iconClass}`} />
        <span>{lang === "vi" ? meta.labelVi : meta.labelEn}</span>
        <ChevronDown className="w-3 h-3 opacity-70" />
      </button>

      {open && (
        <div className="absolute left-0 mt-1.5 z-40 w-56 p-2 rounded-lg border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface shadow-xl">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted px-1.5 pb-1.5">
            {lang === "vi" ? "Chọn trạng thái dự án" : "Select project status"}
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            {PROJECT_STATUS_LIST.map((item) => {
              const ItemIcon = item.Icon;
              const active = item.key === meta.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => {
                    onChange(item.key);
                    setOpen(false);
                  }}
                  className={`inline-flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-full border text-[11px] font-semibold transition-all ${
                    item.pillClass
                  } ${active ? "ring-2 ring-ink/70 dark:ring-stone-200/80 scale-[1.02]" : "opacity-85 hover:opacity-100"}`}
                >
                  <ItemIcon className={`w-3 h-3 shrink-0 ${item.iconClass}`} />
                  <span>{lang === "vi" ? item.labelVi : item.labelEn}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
