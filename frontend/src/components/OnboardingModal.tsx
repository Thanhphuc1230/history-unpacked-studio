import React, { useState } from "react";
import { BookOpen, CheckCircle2, Settings, X } from "lucide-react";
import { dict, type Lang } from "../i18n";

interface Props {
  lang: Lang;
  onChangeLang: (lang: Lang) => void;
  onClose: (dontShowAgain: boolean) => void;
  onOpenSettings: (dontShowAgain: boolean) => void;
}

export const OnboardingModal: React.FC<Props> = ({
  lang,
  onChangeLang,
  onClose,
  onOpenSettings,
}) => {
  const t = dict[lang];
  const [dontShow, setDontShow] = useState(false);

  const steps = [
    { title: t.guideStep1Title, body: t.guideStep1Body },
    { title: t.guideStep2Title, body: t.guideStep2Body },
    { title: t.guideStep3Title, body: t.guideStep3Body },
    { title: t.guideStep4Title, body: t.guideStep4Body },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 backdrop-blur-[1px] p-4">
      <div className="w-full max-w-2xl bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-xl shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-line dark:border-graphite-line flex items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="w-8 h-8 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink flex items-center justify-center shrink-0 mt-0.5">
              <BookOpen className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-ink dark:text-stone-100">
                {t.guideTitle}
              </h2>
              <p className="text-xs text-muted mt-0.5">{t.guideSubtitle}</p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <div className="inline-flex rounded-md border border-line dark:border-graphite-line overflow-hidden text-[11px] font-mono">
              <button
                onClick={() => onChangeLang("vi")}
                className={`px-2 py-1 ${
                  lang === "vi"
                    ? "bg-ink text-white dark:bg-stone-100 dark:text-ink font-semibold"
                    : "text-muted hover:text-ink dark:hover:text-white"
                }`}
              >
                VI
              </button>
              <button
                onClick={() => onChangeLang("en")}
                className={`px-2 py-1 ${
                  lang === "en"
                    ? "bg-ink text-white dark:bg-stone-100 dark:text-ink font-semibold"
                    : "text-muted hover:text-ink dark:hover:text-white"
                }`}
              >
                EN
              </button>
            </div>
            <button
              onClick={() => onClose(dontShow)}
              className="p-1 rounded-md text-muted hover:text-ink dark:hover:text-white hover:bg-stone-100 dark:hover:bg-stone-800"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* 4 Workflow Steps */}
        <div className="p-6 grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          {steps.map((s, idx) => (
            <div
              key={idx}
              className="p-3.5 rounded-lg border border-line dark:border-graphite-line bg-paper dark:bg-graphite space-y-1.5"
            >
              <div className="flex items-center gap-1.5 text-xs font-semibold text-ink dark:text-stone-100">
                <CheckCircle2 className="w-3.5 h-3.5 text-accent shrink-0" />
                <span>{s.title}</span>
              </div>
              <p className="text-xs text-muted leading-relaxed">{s.body}</p>
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-line dark:border-graphite-line bg-paper/60 dark:bg-graphite/60 flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer select-none">
            <input
              type="checkbox"
              checked={dontShow}
              onChange={(e) => setDontShow(e.target.checked)}
              className="rounded border-line accent-ink"
            />
            {t.dontShowAgain}
          </label>

          <div className="flex items-center gap-2">
            <button
              onClick={() => onOpenSettings(dontShow)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-100 dark:hover:bg-stone-800"
            >
              <Settings className="w-3.5 h-3.5" />
              {t.openSettings}
            </button>
            <button
              onClick={() => onClose(dontShow)}
              className="px-4 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90"
            >
              {t.startUsing}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
