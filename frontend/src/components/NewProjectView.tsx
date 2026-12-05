import React, { useState } from "react";
import { ArrowRight, Loader2, Play, RefreshCw } from "lucide-react";
import { api } from "../api";
import { dict, type Lang } from "../i18n";
import type { PromptProfile, TopicIdea } from "../types";

interface Props {
  lang: Lang;
  profiles: PromptProfile[];
  onCreated: (slug: string) => void;
  hasApiKey: boolean;
  onOpenSettings: () => void;
}

export const NewProjectView: React.FC<Props> = ({
  lang,
  profiles,
  onCreated,
  hasApiKey,
  onOpenSettings,
}) => {
  const t = dict[lang];
  const [selectedProfileId, setSelectedProfileId] = useState(
    profiles[0]?.id || "ancient_humans_default"
  );
  const [promptText, setPromptText] = useState(profiles[0]?.content || "");
  const [showPromptEditor, setShowPromptEditor] = useState(false);
  const [nicheHint, setNicheHint] = useState("");
  const [ideas, setIdeas] = useState<TopicIdea[]>([]);
  const [loadingIdeas, setLoadingIdeas] = useState(false);
  const [customTitle, setCustomTitle] = useState("");
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState("");

  const handleProfileChange = (id: string) => {
    setSelectedProfileId(id);
    const found = profiles.find((p) => p.id === id);
    if (found) setPromptText(found.content);
  };

  const handleGenerateTopics = async () => {
    setError("");
    setLoadingIdeas(true);
    try {
      const res = await api.generateTopics(promptText, nicheHint);
      setIdeas(res.ideas || []);
    } catch (e: any) {
      setError(e.message || "Failed to generate topics");
    } finally {
      setLoadingIdeas(false);
    }
  };

  const handleLaunch = async (title: string, slug?: string) => {
    if (!title.trim()) return;
    setError("");
    setLaunching(true);
    try {
      const state = await api.createProject({
        title: title.trim(),
        slug,
        master_prompt_id: selectedProfileId,
        master_prompt_text: promptText,
        auto_run: true,
      });
      onCreated(state.slug);
    } catch (e: any) {
      setError(e.message || "Failed to create project");
      setLaunching(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto py-8 px-6 space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink dark:text-stone-100">
          {t.newTitle}
        </h1>
        <p className="text-sm text-muted mt-1">{t.newDesc}</p>
      </div>

      {!hasApiKey && (
        <div className="flex items-center justify-between gap-4 p-3.5 rounded-lg border border-amber-300 bg-amber-50 dark:bg-amber-950/30 dark:border-amber-800 text-sm">
          <span className="text-amber-900 dark:text-amber-200">{t.apiKeyMissing}</span>
          <button
            onClick={onOpenSettings}
            className="shrink-0 px-3 py-1.5 rounded-md bg-ink text-white text-xs font-medium hover:bg-stone-800"
          >
            {t.openSettings}
          </button>
        </div>
      )}

      {error && (
        <div className="p-3 rounded-lg border border-red-300 bg-red-50 dark:bg-red-950/30 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {/* Master Prompt Selector */}
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-3">
        <div className="flex items-center justify-between">
          <label className="text-xs font-semibold uppercase tracking-wider text-muted">
            {t.step1Prompt}
          </label>
          <button
            onClick={() => setShowPromptEditor((v) => !v)}
            className="text-xs font-medium text-accent hover:underline"
          >
            {showPromptEditor ? t.hidePrompt : t.viewEditPrompt}
          </button>
        </div>
        <select
          value={selectedProfileId}
          onChange={(e) => handleProfileChange(e.target.value)}
          className="w-full px-3 py-2 text-sm rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100 focus:outline-none focus:ring-2 focus:ring-ink/20"
        >
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>

        {showPromptEditor && (
          <textarea
            value={promptText}
            onChange={(e) => setPromptText(e.target.value)}
            rows={10}
            className="w-full p-3 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-200 focus:outline-none focus:ring-2 focus:ring-ink/20"
          />
        )}
      </div>

      {/* Topic Discovery */}
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-muted">
              {t.step2Topic}
            </div>
            <p className="text-xs text-muted mt-0.5">{t.step2Hint}</p>
          </div>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={nicheHint}
              onChange={(e) => setNicheHint(e.target.value)}
              placeholder={t.anglePlaceholder}
              className="px-3 py-1.5 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100 w-56"
            />
            <button
              onClick={handleGenerateTopics}
              disabled={loadingIdeas}
              className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90 disabled:opacity-50"
            >
              {loadingIdeas ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <RefreshCw className="w-3.5 h-3.5" />
              )}
              {t.generate5Ideas}
            </button>
          </div>
        </div>

        {ideas.length > 0 && (
          <div className="divide-y divide-line dark:divide-graphite-line border border-line dark:border-graphite-line rounded-md overflow-hidden">
            {ideas.map((idea, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between gap-4 p-3.5 hover:bg-stone-50 dark:hover:bg-stone-800/40 transition-colors"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-muted">0{idx + 1}</span>
                    <span className="text-sm font-medium text-ink dark:text-stone-100">
                      {idea.title}
                    </span>
                    <span className="px-2 py-0.5 text-[10px] font-medium rounded bg-stone-100 dark:bg-stone-800 text-muted border border-line dark:border-graphite-line">
                      {idea.angle}
                    </span>
                  </div>
                  {idea.hook_preview && (
                    <p className="text-xs text-muted mt-1 line-clamp-1 pl-6">
                      “{idea.hook_preview}”
                    </p>
                  )}
                </div>
                <button
                  disabled={launching}
                  onClick={() => handleLaunch(idea.title, idea.slug)}
                  className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-accent text-white text-xs font-medium hover:bg-orange-800 disabled:opacity-50"
                >
                  <Play className="w-3 h-3 fill-current" />
                  {t.runFullAuto}
                </button>
              </div>
            ))}
          </div>
        )}

        {/* Direct Custom Topic Input */}
        <div className="pt-2 border-t border-line dark:border-graphite-line">
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={customTitle}
              onChange={(e) => setCustomTitle(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleLaunch(customTitle)}
              placeholder={t.customTitlePlaceholder}
              className="flex-1 px-3 py-2 text-sm rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100 focus:outline-none focus:ring-2 focus:ring-ink/20"
            />
            <button
              disabled={!customTitle.trim() || launching}
              onClick={() => handleLaunch(customTitle)}
              className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-sm font-medium hover:opacity-90 disabled:opacity-40"
            >
              {launching ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <>
                  {t.startPipeline}
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
