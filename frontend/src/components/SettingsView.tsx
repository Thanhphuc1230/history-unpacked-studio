import React, { useEffect, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Brain,
  Check,
  Cpu,
  Eye,
  EyeOff,
  Globe,
  GripVertical,
  Loader2,
  Plus,
  Save,
  Settings2,
  Trash2,
  Volume2,
  Youtube,
  Zap,
} from "lucide-react";
import { api } from "../api";
import { dict, type Lang } from "../i18n";
import type { ChannelMemory, StudioSettings } from "../types";

interface Props {
  lang: Lang;
  settings: StudioSettings;
  onSaved: (next: StudioSettings) => void;
}

const GEMINI_VOICES = ["Charon", "Fenrir", "Orus", "Puck", "Kore", "Zephyr"];
const VIENEU_VOICES = [
  { id: "son-ky", label: "Sơn Kỳ (Nam · Bắc · Trầm ấm, kể chuyện)" },
  { id: "thien-minh", label: "Thiện Minh (Nam · Bắc · Truyền cảm)" },
  { id: "ta-nien", label: "Tạ Niên (Nam · Bắc · Dẫn dắt tài liệu)" },
  { id: "dang-quan", label: "Đăng Quân (Nam · Nam · Review & giải thích)" },
  { id: "son-tuong", label: "Sơn Tường (Nam · Nam · Trầm ấm)" },
  { id: "bich-ngoc", label: "Bích Ngọc (Nữ · Bắc · Kể chuyện hay)" },
  { id: "ta-thanh-an", label: "Tạ Thanh An (Nữ · Bắc · Tự nhiên)" },
  { id: "ai-cuc", label: "Ái Cúc (Nữ · Bắc · Tâm sự, podcast)" },
  { id: "tuong-vy", label: "Tưởng Vy (Nữ · Nam · Ngọt ngào, gần gũi)" },
  { id: "yen-nhi-hue", label: "Yến Nhi (Nữ · Miền Trung · Ấm áp)" },
];
const KOKORO_VOICES = [
  { id: "am_michael", label: "Michael (US Male · Broadcast Documentary)" },
  { id: "am_adam", label: "Adam (US Male · Deep Authoritative)" },
  { id: "am_fenrir", label: "Fenrir (US Male · Dramatic Storytelling)" },
  { id: "am_echo", label: "Echo (US Male · Crisp Explainer)" },
  { id: "bm_george", label: "George (UK Male · Classic History)" },
  { id: "af_heart", label: "Heart (US Female · Expressive Warm)" },
  { id: "af_bella", label: "Bella (US Female · Clear Storytelling)" },
  { id: "bf_emma", label: "Emma (UK Female · Polished Documentary)" },
];
const EDGE_VOICES = [
  "vi-VN-NamMinhNeural",
  "vi-VN-NamMinhNeural@deep",
  "vi-VN-NamMinhNeural@brisk",
  "vi-VN-HoaiMyNeural",
  "vi-VN-HoaiMyNeural@warm",
  "vi-VN-HoaiMyNeural@bright",
  "en-US-AndrewMultilingualNeural",
  "en-US-BrianMultilingualNeural",
  "en-US-AvaMultilingualNeural",
  "en-US-EmmaMultilingualNeural",
  "en-GB-RyanNeural",
];

export const SettingsView: React.FC<Props> = ({ lang, settings, onSaved }) => {
  const initialKeys: string[] =
    settings.gemini_api_keys && settings.gemini_api_keys.length > 0
      ? [...settings.gemini_api_keys]
      : [settings.gemini_api_key || ""];
  const [form, setForm] = useState<StudioSettings>({
    ...settings,
    gemini_api_keys: initialKeys,
  });
  const [revealedKeys, setRevealedKeys] = useState<Record<number, boolean>>({});
  const [saving, setSaving] = useState(false);
  const [savedOk, setSavedOk] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [previewErr, setPreviewErr] = useState("");
  const [testingKey, setTestingKey] = useState<Record<string, boolean>>({});
  const [testResults, setTestResults] = useState<
    Record<string, { ok: boolean; message: string; latency_ms?: number }>
  >({});
  const [memProfile, setMemProfile] = useState<string>("vi_short_edutainment");
  const [channelMem, setChannelMem] = useState<ChannelMemory | null>(null);
  const [keywordsText, setKeywordsText] = useState("");
  const [breakoutText, setBreakoutText] = useState("");
  const [newRuleInput, setNewRuleInput] = useState("");
  const [savingMem, setSavingMem] = useState(false);
  const [savedMemOk, setSavedMemOk] = useState(false);
  const [ytStatus, setYtStatus] = useState<import("../types").YouTubeStatus | null>(null);
  const [ytConnectingId, setYtConnectingId] = useState<string | null>(null);
  const [ytErr, setYtErr] = useState("");
  const [newYtName, setNewYtName] = useState("");
  const [newYtClientId, setNewYtClientId] = useState("");
  const [newYtClientSecret, setNewYtClientSecret] = useState("");
  const [scanBrowser, setScanBrowser] = useState<"chrome" | "coccoc" | "edge">("chrome");
  const [scannedProfiles, setScannedProfiles] = useState<import("../types").FlowAccountProfile[]>([]);
  const [scanningProfiles, setScanningProfiles] = useState(false);
  const [dragProfileIdx, setDragProfileIdx] = useState<number | null>(null);
  const [dragOverIdx, setDragOverIdx] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<"general" | "ai" | "voice" | "youtube" | "cloudflare" | "flow" | "memory">("general");
  const [newCfName, setNewCfName] = useState("");
  const [newCfAccountId, setNewCfAccountId] = useState("");
  const [newCfToken, setNewCfToken] = useState("");
  const [cfMsg, setCfMsg] = useState("");
  const [cfBusy, setCfBusy] = useState<string | null>(null);
  const [cfPoolStatus, setCfPoolStatus] = useState<
    { name: string; account_id: string; enabled: boolean; limited: boolean; cooldown_sec: number }[]
  >([]);

  const moveFlowAccount = async (fromIdx: number, toIdx: number) => {
    const list = [...(form.flow_accounts || [])];
    if (
      fromIdx < 0 ||
      toIdx < 0 ||
      fromIdx >= list.length ||
      toIdx >= list.length ||
      fromIdx === toIdx
    ) {
      return;
    }
    const [moved] = list.splice(fromIdx, 1);
    list.splice(toIdx, 0, moved);
    setForm((prev) => ({ ...prev, flow_accounts: list }));
    try {
      const updated = await api.saveSettings({ flow_accounts: list });
      onSaved(updated);
    } catch {
      // user can still click Save manually if needed
    }
  };

  useEffect(() => {
    api.getYouTubeStatus().then(setYtStatus).catch(() => {});
  }, []);

  useEffect(() => {
    api.getChannelMemory(memProfile).then((m) => {
      setChannelMem(m);
      setKeywordsText((m.niche_keywords || []).join("\n"));
      setBreakoutText((m.breakout_examples || []).join("\n"));
    });
  }, [memProfile]);

  useEffect(() => {
    if (activeTab === "cloudflare") {
      api
        .getCloudflareStatus()
        .then((st) => setCfPoolStatus(st.accounts || []))
        .catch(() => {});
    }
  }, [activeTab]);

  const handleTestKey = async (
    provider: string,
    apiKey: string,
    model = "",
    baseUrl = ""
  ) => {
    setTestingKey((prev) => ({ ...prev, [provider]: true }));
    try {
      const res = await api.testKey({
        provider,
        api_key: apiKey,
        model,
        base_url: baseUrl,
      });
      setTestResults((prev) => ({ ...prev, [provider]: res }));
    } catch (e: any) {
      setTestResults((prev) => ({
        ...prev,
        [provider]: { ok: false, message: e.message || "Test failed" },
      }));
    } finally {
      setTestingKey((prev) => ({ ...prev, [provider]: false }));
    }
  };

  const activeLang: Lang = form.language === "en" ? "en" : "vi";
  const t = dict[activeLang];

  const handleSave = async () => {
    setSaving(true);
    try {
      const updated = await api.saveSettings(form);
      onSaved(updated);
      setSavedOk(true);
      setTimeout(() => setSavedOk(false), 1800);
    } finally {
      setSaving(false);
    }
  };

  const handlePreviewVoice = async () => {
    setPreviewErr("");
    setPreviewing(true);
    try {
      await api.saveSettings(form);
      const url = await api.previewVoice({
        text:
          form.tts_engine === "vieneu_tts"
            ? "Bạn vừa đặt lưng xuống giường, tắt đèn, và bỗng nhiên não bạn tua lại một câu nói ngớ ngẩn từ năm năm trước."
            : "You wake up when your body is ready. No alarm, no schedule. For 99% of human history, this wasn't a hypothetical. Sounds peaceful, right? Here's the catch.",
        tts_engine: form.tts_engine,
        voice:
          form.tts_engine === "kokoro_tts"
            ? form.kokoro_tts_voice || "am_michael"
            : form.tts_engine === "vieneu_tts"
            ? form.vieneu_tts_voice || "son-ky"
            : form.tts_engine === "gemini_tts"
            ? form.gemini_tts_voice
            : form.edge_tts_voice,
        style: form.gemini_tts_style,
      });
      setPreviewUrl(url);
    } catch (e: any) {
      setPreviewErr(e.message || "Preview failed");
    } finally {
      setPreviewing(false);
    }
  };

  const navItems: {
    id: "general" | "ai" | "voice" | "youtube" | "cloudflare" | "flow" | "memory";
    labelVi: string;
    labelEn: string;
    icon: React.ReactNode;
  }[] = [
    {
      id: "general",
      labelVi: "Chung & Trình duyệt",
      labelEn: "General & Browser",
      icon: <Settings2 className="w-4 h-4 shrink-0" />,
    },
    {
      id: "ai",
      labelVi: "AI & API Keys",
      labelEn: "AI & API Keys",
      icon: <Cpu className="w-4 h-4 shrink-0" />,
    },
    {
      id: "voice",
      labelVi: "Giọng đọc (TTS)",
      labelEn: "Voice Studio",
      icon: <Volume2 className="w-4 h-4 shrink-0" />,
    },
    {
      id: "youtube",
      labelVi: "Kênh YouTube",
      labelEn: "YouTube Channels",
      icon: <Youtube className="w-4 h-4 shrink-0 text-red-500" />,
    },
    {
      id: "cloudflare",
      labelVi: "Cloudflare AI (0đ)",
      labelEn: "Cloudflare AI Pool",
      icon: <Zap className="w-4 h-4 shrink-0 text-amber-500" />,
    },
    {
      id: "flow",
      labelVi: "Google Flow (Gmail)",
      labelEn: "Google Flow Profiles",
      icon: <Globe className="w-4 h-4 shrink-0 text-sky-500" />,
    },
    {
      id: "memory",
      labelVi: "Channel Memory",
      labelEn: "Channel Memory",
      icon: <Brain className="w-4 h-4 shrink-0" />,
    },
  ];

  return (
    <div className="max-w-5xl mx-auto py-6 px-6">
      <div className="flex flex-col md:flex-row gap-6 items-start">
        {/* Left Settings Navbar (Antigravity-style) */}
        <aside className="w-full md:w-56 shrink-0 md:sticky md:top-6 bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-2 space-y-1">
          <div className="px-2.5 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted">
            {t.settingsTitle}
          </div>
          {navItems.map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium transition-colors text-left ${
                  active
                    ? "bg-ink text-white dark:bg-stone-100 dark:text-ink"
                    : "text-ink dark:text-stone-300 hover:bg-stone-100 dark:hover:bg-stone-800"
                }`}
              >
                {item.icon}
                <span className="truncate">{activeLang === "vi" ? item.labelVi : item.labelEn}</span>
              </button>
            );
          })}
        </aside>

        {/* Right Content Area */}
        <div className="flex-1 min-w-0 w-full space-y-5">
          <div className="flex items-center justify-between gap-4 pb-2 border-b border-line dark:border-graphite-line">
            <div className="min-w-0">
              <h1 className="text-lg font-semibold text-ink dark:text-stone-100">
                {activeLang === "vi"
                  ? navItems.find((n) => n.id === activeTab)?.labelVi
                  : navItems.find((n) => n.id === activeTab)?.labelEn}
              </h1>
              <p className="text-xs text-muted mt-0.5">{t.settingsDesc}</p>
            </div>
            <button
              onClick={handleSave}
              disabled={saving}
              className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90"
            >
              {savedOk ? <Check className="w-3.5 h-3.5 shrink-0" /> : <Save className="w-3.5 h-3.5 shrink-0" />}
              <span>{savedOk ? t.saved : t.saveSettings}</span>
            </button>
          </div>

          {activeTab === "general" && (
            <>
      {/* Appearance & Language */}
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div className="text-xs font-semibold uppercase tracking-wider text-muted">
          {t.generalSection}
        </div>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1">
            <label className="block text-xs font-medium text-ink dark:text-stone-200">
              {t.languageLabel}
            </label>
            <div className="inline-flex rounded-md border border-line dark:border-graphite-line overflow-hidden">
              <button
                type="button"
                onClick={() => setForm({ ...form, language: "vi" })}
                className={`px-3.5 py-1.5 text-xs font-medium ${
                  activeLang === "vi"
                    ? "bg-ink text-white dark:bg-stone-100 dark:text-ink"
                    : "bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-white"
                }`}
              >
                Tiếng Việt
              </button>
              <button
                type="button"
                onClick={() => setForm({ ...form, language: "en" })}
                className={`px-3.5 py-1.5 text-xs font-medium ${
                  activeLang === "en"
                    ? "bg-ink text-white dark:bg-stone-100 dark:text-ink"
                    : "bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-white"
                }`}
              >
                English
              </button>
            </div>
          </div>

          <div className="space-y-1">
            <label className="block text-xs font-medium text-ink dark:text-stone-200">
              {activeLang === "vi" ? "Giao diện (Theme)" : "Theme"}
            </label>
            <div className="inline-flex rounded-md border border-line dark:border-graphite-line overflow-hidden">
              {(
                [
                  { id: "light", vi: "Sáng", en: "Light" },
                  { id: "dark", vi: "Tối", en: "Dark" },
                  { id: "system", vi: "Hệ thống", en: "System" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setForm({ ...form, theme: opt.id })}
                  className={`px-3 py-1.5 text-xs font-medium whitespace-nowrap ${
                    (form.theme || "system") === opt.id
                      ? "bg-ink text-white dark:bg-stone-100 dark:text-ink"
                      : "bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-white"
                  }`}
                >
                  {activeLang === "vi" ? opt.vi : opt.en}
                </button>
              ))}
            </div>
          </div>

          <label className="inline-flex items-center gap-2 text-xs text-ink dark:text-stone-200 cursor-pointer pb-1">
            <input
              type="checkbox"
              checked={form.show_guide_on_startup !== false}
              onChange={(e) => setForm({ ...form, show_guide_on_startup: e.target.checked })}
              className="rounded border-line accent-ink"
            />
            {t.showGuideLabel}
          </label>
        </div>

        {/* Preferred Browser */}
        <div className="pt-3 border-t border-line dark:border-graphite-line grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="space-y-1">
            <label className="flex items-center gap-1.5 text-xs font-medium">
              <Globe className="w-3.5 h-3.5 text-muted" />
              {activeLang === "vi" ? "Trình duyệt mở liên kết & OAuth" : "Preferred Browser for Links & OAuth"}
            </label>
            <select
              value={form.preferred_browser || "coccoc"}
              onChange={(e) => setForm({ ...form, preferred_browser: e.target.value as any })}
              className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            >
              <option value="coccoc">Cốc Cốc (Mặc định cho app)</option>
              <option value="chrome">Google Chrome</option>
              <option value="edge">Microsoft Edge</option>
              <option value="default">
                {activeLang === "vi" ? "Trình duyệt mặc định Windows" : "Windows System Default"}
              </option>
            </select>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">
              {activeLang === "vi" ? "Đường dẫn .exe tùy chỉnh (nếu cần)" : "Custom Browser .exe Path (optional)"}
            </label>
            <input
              type="text"
              value={form.custom_browser_path || ""}
              onChange={(e) => setForm({ ...form, custom_browser_path: e.target.value })}
              placeholder="C:\Users\...\CocCoc\Browser\Application\browser.exe"
              className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
          </div>
        </div>
      </div>

      {/* Whisper & Flow Downloads (moved into General tab) */}
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div className="text-xs font-semibold uppercase tracking-wider text-muted">
          {t.whisperFlowSection}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1">
            <label className="text-xs font-medium">{t.whisperModelLabel}</label>
            <select
              value={form.whisper_model}
              onChange={(e) => setForm({ ...form, whisper_model: e.target.value })}
              className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            >
              <option value="tiny.en">tiny.en (Fastest)</option>
              <option value="base.en">base.en (Recommended)</option>
              <option value="small.en">small.en (Higher accuracy)</option>
            </select>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">
              {lang === "vi" ? "Chế độ YouTube Short" : "YouTube Short Mode"}
            </label>
            <select
              value={form.short_mode || "short_30s"}
              onChange={(e) => {
                const mode = e.target.value as "short_30s" | "full_3m";
                setForm({
                  ...form,
                  short_mode: mode,
                  short_duration_sec: mode === "full_3m" ? 150 : 45,
                });
              }}
              className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            >
              <option value="short_30s">
                {lang === "vi" ? "Short ngắn (30–55s · Hook nhanh)" : "Short Hook (30–55s)"}
              </option>
              <option value="full_3m">
                {lang === "vi" ? "Short đầy đủ (~3 phút · Trọn 1 ý kiểu Vẽ Khoa Học)" : "Full Idea Short (~3 min / 90–175s)"}
              </option>
            </select>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">{t.shortSecLabel}</label>
            <input
              type="number"
              min={(form.short_mode || "short_30s") === "full_3m" ? 90 : 25}
              max={(form.short_mode || "short_30s") === "full_3m" ? 175 : 58}
              value={form.short_duration_sec}
              onChange={(e) => setForm({ ...form, short_duration_sec: Number(e.target.value) })}
              className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
          </div>
        </div>
        <div className="space-y-1">
          <label className="text-xs font-medium">{t.projectsDirLabel}</label>
          <input
            type="text"
            value={form.projects_dir || ""}
            onChange={(e) => setForm({ ...form, projects_dir: e.target.value })}
            className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
          />
        </div>
        <div className="space-y-1">
          <label className="text-xs font-medium">{t.downloadsDirLabel}</label>
          <input
            type="text"
            value={form.flow_downloads_dir}
            onChange={(e) => setForm({ ...form, flow_downloads_dir: e.target.value })}
            className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
          />
        </div>
        <div className="space-y-2 pt-1">
          <label className="flex items-center gap-2 text-xs text-ink dark:text-stone-200 cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(form.subtle_motion ?? true)}
              onChange={(e) => setForm({ ...form, subtle_motion: e.target.checked })}
              className="rounded border-line accent-ink"
            />
            {activeLang === "vi"
              ? "Bật Chuyển động mượt Ken Burns (6 kiểu zoom/pan/pop 1.0 → 1.05) cho ảnh tĩnh ở Stage 7"
              : "Enable Smooth Ken Burns Motion (6 zoom/pan/pop modes) for static slides in Stage 7"}
          </label>
          <label className="flex items-center gap-2 text-xs text-ink dark:text-stone-200 cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(form.video_transitions ?? true)}
              onChange={(e) => setForm({ ...form, video_transitions: e.target.checked })}
              className="rounded border-line accent-ink"
            />
            {activeLang === "vi"
              ? "Bật Hiệu ứng chuyển cảnh FFmpeg xfade (trượt/quét/mờ 0.25s luân phiên)"
              : "Enable FFmpeg xfade transitions (0.25s slide/wipe/fade)"}
          </label>
          <label className="flex items-center gap-2 text-xs text-ink dark:text-stone-200 cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(form.video_sfx ?? true)}
              onChange={(e) => setForm({ ...form, video_sfx: e.target.checked })}
              className="rounded border-line accent-ink"
            />
            {activeLang === "vi"
              ? "Tự động chèn SFX chuyển cảnh (Whoosh / Pop nhẹ -22 dB)"
              : "Auto-mix subtle transition SFX (Whoosh / Pop -22 dB)"}
          </label>
          <label className="flex items-center gap-2 text-xs text-ink dark:text-stone-200 cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(form.video_meme_sfx ?? true)}
              onChange={(e) => setForm({ ...form, video_meme_sfx: e.target.checked })}
              className="rounded border-line accent-ink"
            />
            {activeLang === "vi"
              ? "Tự động chèn Meme SFX đúng điểm nhấn punchline (boing / boom / ding)"
              : "Auto-mix Punchline Meme SFX (boing / boom / ding)"}
          </label>
          <label className="flex items-center gap-2 text-xs text-ink dark:text-stone-200 cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(form.auto_bgm ?? true)}
              onChange={(e) => setForm({ ...form, auto_bgm: e.target.checked })}
              className="rounded border-line accent-ink"
            />
            {activeLang === "vi"
              ? "Tự động ghép Nhạc nền nhẹ theo kênh (-26 dB dưới giọng đọc)"
              : "Auto-mix channel-matched background music (-26 dB)"}
          </label>
        </div>
        <div className="border-t border-line dark:border-graphite-line pt-3 space-y-2">
          <label className="text-xs font-medium text-ink dark:text-stone-200">
            {activeLang === "vi" ? "Thư mục Backup Google Drive (tuỳ chọn)" : "Google Drive Backup Folder (optional)"}
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={form.backup_dir || ""}
              onChange={(e) => setForm({ ...form, backup_dir: e.target.value })}
              placeholder="G:\My Drive\StudioRenderBackup"
              className="flex-1 min-w-[220px] px-3 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
            <button
              type="button"
              onClick={async () => {
                await api.saveSettings({ backup_dir: form.backup_dir || "" });
                const r = await api.backupCleanupProjects();
                alert(
                  `Đã backup ${r.backed_up_projects} dự án, dọn ${r.cleaned_projects} thư mục tạm (giải phóng ${r.freed_mb} MB).`
                );
              }}
              className="px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-stone-50 dark:hover:bg-stone-800"
            >
              {activeLang === "vi" ? "Backup & Dọn file tạm" : "Backup & Cleanup Temp"}
            </button>
          </div>
        </div>
      </div>
            </>
          )}

          {activeTab === "ai" && (
      /* Multi-Provider AI Brain */
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-muted">
            {activeLang === "vi" ? "Bộ não AI (Viết Kịch bản, Prompt & SEO)" : "AI Brain (Script, Prompts & SEO)"}
          </div>
          <span className="text-[11px] font-mono text-muted">
            %APPDATA%\HistoryUnpackedStudio
          </span>
        </div>

        <div className="space-y-1">
          <label className="text-xs font-medium text-ink dark:text-stone-200">
            {activeLang === "vi" ? "Nhà cung cấp AI" : "AI Provider"}
          </label>
          <select
            value={form.ai_provider || "gemini"}
            onChange={(e) => setForm({ ...form, ai_provider: e.target.value as any })}
            className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
          >
            <option value="gemini">Google AI Studio (Gemini 3.8 Flash + Extended Thinking)</option>
            <option value="openai_compat">OpenRouter / OpenAI / DeepSeek / Ollama (Claude Sonnet, GPT, Gemini Pro…)</option>
            <option value="anthropic">Anthropic Claude Direct (Claude Sonnet / Opus)</option>
            <option value="cli_agent">External CLI Agent (agy / claude / gemini CLI)</option>
          </select>
        </div>

        {(form.ai_provider || "gemini") === "gemini" && (
          <>
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <label className="text-xs font-medium text-ink dark:text-stone-200">
                    {t.apiKeyLabel} ({(form.gemini_api_keys || [""]).filter((k) => k.trim()).length}{" "}
                    {activeLang === "vi" ? "key đang hoạt động" : "active key(s)"})
                  </label>
                  <p className="text-[11px] text-muted mt-0.5">
                    {activeLang === "vi"
                      ? "Gắn 2–5 API Key miễn phí: app tự chia tải song song và tự chuyển sang key kế tiếp ngay khi 1 key bị giới hạn (429 / Quota)."
                      : "Add 2–5 free API keys: Studio load-balances across them and auto-switches immediately on 429 / Quota limits."}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    const next = [...(form.gemini_api_keys || [form.gemini_api_key || ""]), ""];
                    setForm({ ...form, gemini_api_keys: next });
                  }}
                  className="shrink-0 whitespace-nowrap inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-xs font-medium text-ink dark:text-stone-100 hover:bg-stone-100 dark:hover:bg-stone-800"
                >
                  <Plus className="w-3.5 h-3.5" />
                  {activeLang === "vi" ? "Thêm API Key" : "Add API Key"}
                </button>
              </div>

              <div className="space-y-2">
                {(form.gemini_api_keys && form.gemini_api_keys.length > 0
                  ? form.gemini_api_keys
                  : [form.gemini_api_key || ""]
                ).map((keyVal, idx, arr) => (
                  <div key={idx} className="flex items-center gap-2">
                    <span className="shrink-0 w-16 font-mono text-[11px] text-muted">
                      Key #{idx + 1}
                    </span>
                    <input
                      type={revealedKeys[idx] ? "text" : "password"}
                      value={keyVal}
                      onChange={(e) => {
                        const next = [...arr];
                        next[idx] = e.target.value;
                        const firstNonEmpty = next.find((x) => x.trim()) || "";
                        setForm({
                          ...form,
                          gemini_api_keys: next,
                          gemini_api_key: firstNonEmpty,
                        });
                      }}
                      placeholder="AIzaSy..."
                      className="flex-1 px-3 py-1.5 text-sm font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setRevealedKeys((prev) => ({ ...prev, [idx]: !prev[idx] }))
                      }
                      title={revealedKeys[idx] ? "Ẩn key" : "Hiện key"}
                      className="p-1.5 rounded-md border border-line dark:border-graphite-line text-muted hover:text-ink dark:hover:text-white"
                    >
                      {revealedKeys[idx] ? (
                        <EyeOff className="w-3.5 h-3.5" />
                      ) : (
                        <Eye className="w-3.5 h-3.5" />
                      )}
                    </button>
                    {arr.length > 1 && (
                      <button
                        type="button"
                        onClick={() => {
                          const next = arr.filter((_, i) => i !== idx);
                          const firstNonEmpty = next.find((x) => x.trim()) || "";
                          setForm({
                            ...form,
                            gemini_api_keys: next,
                            gemini_api_key: firstNonEmpty,
                          });
                        }}
                        title={activeLang === "vi" ? "Xóa key này" : "Remove key"}
                        className="p-1.5 rounded-md border border-line dark:border-graphite-line text-muted hover:text-red-600 hover:border-red-300"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-xs font-medium text-ink dark:text-stone-200">
                  {t.scriptModelLabel}
                </label>
                <input
                  type="text"
                  value={form.text_model}
                  onChange={(e) => setForm({ ...form, text_model: e.target.value })}
                  className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-medium text-ink dark:text-stone-200">
                  {t.fastModelLabel}
                </label>
                <input
                  type="text"
                  value={form.fast_model}
                  onChange={(e) => setForm({ ...form, fast_model: e.target.value })}
                  className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                />
              </div>
            </div>
            <label className="inline-flex items-center gap-2 text-xs text-ink dark:text-stone-200 cursor-pointer">
              <input
                type="checkbox"
                checked={form.gemini_thinking !== false}
                onChange={(e) => setForm({ ...form, gemini_thinking: e.target.checked })}
                className="rounded border-line accent-ink"
              />
              {activeLang === "vi"
                ? "Bật chế độ Suy luận sâu (Extended Thinking) — kịch bản sắc nét & cuốn hơn rõ rệt"
                : "Enable Extended Thinking mode — significantly deeper hooks & stronger scripts"}
            </label>
          </>
        )}

        {/* Role-Based Multi-AI QA & SEO Keys */}
        <div className="pt-4 mt-2 border-t border-line dark:border-graphite-line space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-muted">
            {activeLang === "vi"
              ? "Phân vai Đa nhà cung cấp AI (QA Critic · SEO · Dự phòng :free)"
              : "Multi-AI Role Routing (QA Critic · SEO · :free Fallback)"}
          </div>

          {/* Groq QA Critic */}
          <div className="p-3 rounded-md border border-line dark:border-graphite-line bg-paper/60 dark:bg-graphite/60 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-ink dark:text-stone-200">
                {activeLang === "vi"
                  ? "Groq API Key (Chấm điểm Kịch bản & QA Critic — Penalty-First)"
                  : "Groq API Key (Script QA & Retention Critic — Penalty-First)"}
              </span>
              <button
                type="button"
                disabled={!!testingKey.groq}
                onClick={() =>
                  handleTestKey(
                    "groq",
                    form.groq_api_key || "",
                    form.groq_model || "openai/gpt-oss-120b",
                    form.groq_base_url || "https://api.groq.com/openai/v1"
                  )
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-medium border border-line dark:border-graphite-line hover:bg-stone-100 dark:hover:bg-stone-800"
              >
                {testingKey.groq && <Loader2 className="w-3 h-3 animate-spin" />}
                Test Key
              </button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <input
                type="password"
                value={form.groq_api_key || ""}
                onChange={(e) => setForm({ ...form, groq_api_key: e.target.value })}
                placeholder="gsk_..."
                className="sm:col-span-2 px-3 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
              <select
                value={form.groq_model || "openai/gpt-oss-120b"}
                onChange={(e) => setForm({ ...form, groq_model: e.target.value })}
                className="px-2.5 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              >
                <option value="openai/gpt-oss-120b">openai/gpt-oss-120b</option>
                <option value="qwen3.6-27b">qwen3.6-27b</option>
                <option value="llama-3.3-70b-versatile">llama-3.3-70b-versatile</option>
              </select>
            </div>
            {testResults.groq && (
              <div className={`text-[11px] font-mono ${testResults.groq.ok ? "text-emerald-600" : "text-red-600"}`}>
                {testResults.groq.ok ? `✓ ${testResults.groq.message} (${testResults.groq.latency_ms}ms)` : `✗ ${testResults.groq.message}`}
              </div>
            )}
          </div>

          {/* OpenRouter :free (Clarity, SEO/Thumbnail & Fallback) */}
          <div className="p-3 rounded-md border border-line dark:border-graphite-line bg-paper/60 dark:bg-graphite/60 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-ink dark:text-stone-200">
                {activeLang === "vi"
                  ? "OpenRouter API Key (Chấm độ dễ hiểu, SEO/Thumbnail & Dự phòng tự động :free)"
                  : "OpenRouter API Key (Viewer Clarity, SEO/Thumbnail & Automatic :free Fallback)"}
              </span>
              <button
                type="button"
                disabled={!!testingKey.openrouter}
                onClick={() =>
                  handleTestKey(
                    "openrouter",
                    form.openrouter_api_key || "",
                    form.openrouter_model || "deepseek/deepseek-chat",
                    form.openrouter_base_url || "https://openrouter.ai/api/v1"
                  )
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-medium border border-line dark:border-graphite-line hover:bg-stone-100 dark:hover:bg-stone-800"
              >
                {testingKey.openrouter && <Loader2 className="w-3 h-3 animate-spin" />}
                Test Key
              </button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <input
                type="password"
                value={form.openrouter_api_key || ""}
                onChange={(e) => setForm({ ...form, openrouter_api_key: e.target.value })}
                placeholder="sk-or-v1-..."
                className="sm:col-span-2 px-3 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
              <select
                value={form.openrouter_model || "deepseek/deepseek-chat"}
                onChange={(e) => setForm({ ...form, openrouter_model: e.target.value })}
                className="px-2.5 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              >
                <option value="deepseek/deepseek-chat">DeepSeek V3 (deepseek/deepseek-chat · Khuyên dùng)</option>
                <option value="deepseek/deepseek-reasoner">DeepSeek R1 (deepseek/deepseek-reasoner)</option>
                <option value="google/gemini-3.8-flash">Gemini 3.8 Flash (qua OpenRouter)</option>
              </select>
            </div>
            {testResults.openrouter && (
              <div className={`text-[11px] font-mono ${testResults.openrouter.ok ? "text-emerald-600" : "text-red-600"}`}>
                {testResults.openrouter.ok ? `✓ ${testResults.openrouter.message} (${testResults.openrouter.latency_ms}ms)` : `✗ ${testResults.openrouter.message}`}
              </div>
            )}
          </div>
        </div>

        {form.ai_provider === "openai_compat" && (
          <div className="space-y-3">
            <div className="flex flex-wrap gap-1.5">
              {[
                { name: "OpenRouter (Claude Sonnet 4)", url: "https://openrouter.ai/api/v1", model: "anthropic/claude-sonnet-4" },
                { name: "OpenAI (GPT-4.1)", url: "https://api.openai.com/v1", model: "gpt-4.1" },
                { name: "DeepSeek Reasoner", url: "https://api.deepseek.com/v1", model: "deepseek-reasoner" },
                { name: "Ollama Local", url: "http://localhost:11434/v1", model: "qwen2.5:14b" },
              ].map((p) => (
                <button
                  key={p.name}
                  type="button"
                  onClick={() => setForm({ ...form, openai_base_url: p.url, openai_model: p.model })}
                  className="px-2.5 py-1 rounded text-[11px] border border-line dark:border-graphite-line hover:bg-stone-100 dark:hover:bg-stone-800"
                >
                  {p.name}
                </button>
              ))}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-xs font-medium">Base URL</label>
                <input
                  type="text"
                  value={form.openai_base_url || ""}
                  onChange={(e) => setForm({ ...form, openai_base_url: e.target.value })}
                  className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-medium">Model ID</label>
                <input
                  type="text"
                  value={form.openai_model || ""}
                  onChange={(e) => setForm({ ...form, openai_model: e.target.value })}
                  className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                />
              </div>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium">API Key</label>
              <input
                type="password"
                value={form.openai_api_key || ""}
                onChange={(e) => setForm({ ...form, openai_api_key: e.target.value })}
                placeholder="sk-or-v1-... / sk-..."
                className="w-full px-3 py-2 text-sm font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
            </div>
          </div>
        )}

        {form.ai_provider === "anthropic" && (
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-medium">Anthropic API Key</label>
              <input
                type="password"
                value={form.anthropic_api_key || ""}
                onChange={(e) => setForm({ ...form, anthropic_api_key: e.target.value })}
                placeholder="sk-ant-..."
                className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium">Claude Model</label>
              <input
                type="text"
                value={form.anthropic_model || ""}
                onChange={(e) => setForm({ ...form, anthropic_model: e.target.value })}
                className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
            </div>
          </div>
        )}

        {form.ai_provider === "cli_agent" && (
          <div className="space-y-1.5">
            <label className="text-xs font-medium">
              {activeLang === "vi"
                ? "Lệnh CLI Agent (nhận prompt qua stdin, trả text qua stdout)"
                : "CLI Agent Command (receives prompt via stdin, prints response to stdout)"}
            </label>
            <input
              type="text"
              value={form.cli_agent_command || ""}
              onChange={(e) => setForm({ ...form, cli_agent_command: e.target.value })}
              placeholder="agy -p  (or: claude -p)"
              className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
          </div>
        )}
      </div>
          )}

          {activeTab === "voice" && (
      /* Expressive Narration Voice */
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div className="flex items-center justify-between gap-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-muted">
            {t.voiceSection}
          </div>
          <button
            onClick={handlePreviewVoice}
            disabled={previewing}
            className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-stone-50 dark:hover:bg-stone-800"
          >
            {previewing ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
            ) : (
              <Volume2 className="w-3.5 h-3.5 shrink-0" />
            )}
            <span>{t.testVoiceBtn}</span>
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1">
            <label className="text-xs font-medium">{t.ttsEngineLabel}</label>
            <select
              value={form.tts_engine}
              onChange={(e) => setForm({ ...form, tts_engine: e.target.value as any })}
              className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            >
              <option value="kokoro_tts">Kokoro-82M Local CPU · Giọng Anh Broadcast (Miễn phí)</option>
              <option value="vieneu_tts">VieNeu v4 TTS · Giọng Việt Pro (Mất phí API)</option>
              <option value="edge_tts_pro">Dynamic Edge-TTS Pro · 5 Nam 5 Nữ (Miễn phí)</option>
              <option value="gemini_tts">Gemini Expressive TTS (Mất phí API)</option>
            </select>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">{t.voiceLabel}</label>
            {form.tts_engine === "kokoro_tts" ? (
              <select
                value={form.kokoro_tts_voice || "am_michael"}
                onChange={(e) => setForm({ ...form, kokoro_tts_voice: e.target.value })}
                className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              >
                {KOKORO_VOICES.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label}
                  </option>
                ))}
              </select>
            ) : form.tts_engine === "vieneu_tts" ? (
              <select
                value={form.vieneu_tts_voice || "son-ky"}
                onChange={(e) => setForm({ ...form, vieneu_tts_voice: e.target.value })}
                className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              >
                {VIENEU_VOICES.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label}
                  </option>
                ))}
              </select>
            ) : form.tts_engine === "gemini_tts" ? (
              <select
                value={form.gemini_tts_voice}
                onChange={(e) => setForm({ ...form, gemini_tts_voice: e.target.value })}
                className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              >
                {GEMINI_VOICES.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
            ) : (
              <select
                value={form.edge_tts_voice}
                onChange={(e) => setForm({ ...form, edge_tts_voice: e.target.value })}
                className="w-full px-3 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              >
                {EDGE_VOICES.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>

        <div className="space-y-1">
          <label className="text-xs font-medium text-ink dark:text-stone-200">
            {activeLang === "vi"
              ? "VieNeu API Key (Giọng Việt v4 — api.vieneu.io)"
              : "VieNeu API Key (Vietnamese v4 TTS — api.vieneu.io)"}
          </label>
          <input
            type="password"
            value={form.vieneu_api_key || ""}
            onChange={(e) => setForm({ ...form, vieneu_api_key: e.target.value })}
            placeholder="vn_sk_..."
            className="w-full px-3 py-2 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
          />
        </div>

        {form.tts_engine === "gemini_tts" && (
          <div className="space-y-1">
            <label className="text-xs font-medium">{t.styleDirectionLabel}</label>
            <textarea
              rows={3}
              value={form.gemini_tts_style}
              onChange={(e) => setForm({ ...form, gemini_tts_style: e.target.value })}
              className="w-full p-2.5 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
          </div>
        )}

        {previewErr && <div className="text-xs text-red-600">{previewErr}</div>}
        {previewUrl && <audio controls autoPlay src={previewUrl} className="w-full h-9" />}
      </div>
          )}

          {activeTab === "memory" && (
      /* Channel Memory & Self-Learning Rules */
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-muted">
              {activeLang === "vi"
                ? "Channel Memory & Self-Learning Rules (Stage 1 & 2/2.5)"
                : "Channel Memory & Self-Learning Rules (Stage 1 & 2/2.5)"}
            </div>
            <p className="text-[11px] text-muted mt-0.5">
              {activeLang === "vi"
                ? "Lưu từ khóa ngách, tiêu đề breakout đối thủ và quy tắc tự rút kinh nghiệm cho từng profile kênh."
                : "Stores niche keywords, competitor breakout titles, and self-learned script rules per channel profile."}
            </p>
          </div>
          <select
            value={memProfile}
            onChange={(e) => setMemProfile(e.target.value)}
            className="px-2.5 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
          >
            <option value="vi_short_edutainment">vi_short_edutainment</option>
            <option value="en_history_survival">en_history_survival</option>
          </select>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="space-y-1">
            <label className="text-xs font-medium">
              {activeLang === "vi" ? "Từ khóa ngách (mỗi dòng 1 từ khóa)" : "Niche Keywords (1 per line)"}
            </label>
            <textarea
              rows={4}
              value={keywordsText}
              onChange={(e) => setKeywordsText(e.target.value)}
              className="w-full p-2.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">
              {activeLang === "vi" ? "Tiêu đề Breakout đối thủ (mỗi dòng 1 tiêu đề)" : "Breakout Titles (1 per line)"}
            </label>
            <textarea
              rows={4}
              value={breakoutText}
              onChange={(e) => setBreakoutText(e.target.value)}
              className="w-full p-2.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
          </div>
        </div>

        <div className="space-y-2">
          <div className="text-xs font-medium">
            {activeLang === "vi"
              ? `Learned Rules (${channelMem?.learned_rules?.length || 0}/20)`
              : `Learned Rules (${channelMem?.learned_rules?.length || 0}/20)`}
          </div>
          <div className="space-y-1.5">
            {(channelMem?.learned_rules || []).map((rule, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between gap-2 px-3 py-1.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-xs"
              >
                <span className="text-ink dark:text-stone-200">{rule}</span>
                <button
                  type="button"
                  onClick={async () => {
                    const next = await api.removeChannelRule(memProfile, rule);
                    setChannelMem(next);
                  }}
                  className="shrink-0 p-1 rounded text-muted hover:text-red-600"
                  title={activeLang === "vi" ? "Xóa rule" : "Delete rule"}
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={newRuleInput}
              onChange={(e) => setNewRuleInput(e.target.value)}
              placeholder={activeLang === "vi" ? "Thêm quy tắc mới cho kênh..." : "Add a new channel rule..."}
              className="flex-1 px-3 py-1.5 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
            <button
              type="button"
              disabled={!newRuleInput.trim()}
              onClick={async () => {
                const res = await api.addChannelRule(memProfile, newRuleInput.trim(), false);
                setChannelMem(res.memory);
                setNewRuleInput("");
              }}
              className="px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-stone-100 dark:hover:bg-stone-800 disabled:opacity-40"
            >
              {activeLang === "vi" ? "Thêm rule" : "Add Rule"}
            </button>
            <button
              type="button"
              disabled={savingMem}
              onClick={async () => {
                setSavingMem(true);
                try {
                  const updated = await api.saveChannelMemory(memProfile, {
                    niche_keywords: keywordsText.split("\n").map((s) => s.trim()).filter(Boolean),
                    breakout_examples: breakoutText.split("\n").map((s) => s.trim()).filter(Boolean),
                  });
                  setChannelMem(updated);
                  setSavedMemOk(true);
                  setTimeout(() => setSavedMemOk(false), 1800);
                } finally {
                  setSavingMem(false);
                }
              }}
              className="px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90"
            >
              {savedMemOk
                ? activeLang === "vi"
                  ? "Đã lưu ✓"
                  : "Saved ✓"
                : activeLang === "vi"
                ? "Lưu cấu hình kênh"
                : "Save Channel Memory"}
            </button>
          </div>
        </div>
      </div>
          )}

          {activeTab === "youtube" && (
      /* YouTube Auto-Upload & Multi-Channel Accounts */
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-muted">
            {activeLang === "vi"
              ? "Quản lý Nhiều Kênh YouTube (Data API v3)"
              : "Multi-Channel YouTube Accounts (Data API v3)"}
          </div>
          <p className="text-[11px] text-muted mt-0.5">
            {activeLang === "vi"
              ? "Thêm từng kênh (đặt tên riêng + OAuth Client ID/Secret) rồi bấm Kết nối để xác thực đúng kênh YouTube đó."
              : "Add each channel with a custom name and Desktop App OAuth Client ID/Secret, then connect individually."}
          </p>
        </div>

        {(ytStatus?.accounts || []).length > 0 && (
          <div className="space-y-2.5">
            {(ytStatus?.accounts || []).map((acc) => (
              <div
                key={acc.id}
                className="p-3 rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-ink dark:text-stone-100">
                      {acc.name}
                    </span>
                    {acc.connected ? (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                        ✓ {acc.channel_title || "Connected"}
                      </span>
                    ) : (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300">
                        {activeLang === "vi" ? "Chưa kết nối" : "Not connected"}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={ytConnectingId === acc.id || !acc.client_id || !acc.client_secret}
                      onClick={async () => {
                        setYtErr("");
                        setYtConnectingId(acc.id);
                        try {
                          const st = await api.connectYouTube({
                            account_id: acc.id,
                            name: acc.name,
                            client_id: acc.client_id,
                            client_secret: acc.client_secret,
                          });
                          setYtStatus(st);
                        } catch (e: any) {
                          setYtErr(e.message || "YouTube OAuth failed");
                        } finally {
                          setYtConnectingId(null);
                        }
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-red-600 text-white text-[11px] font-medium hover:bg-red-700 disabled:opacity-50"
                    >
                      {ytConnectingId === acc.id && <Loader2 className="w-3 h-3 animate-spin" />}
                      {acc.connected
                        ? activeLang === "vi"
                          ? "Kết nối lại"
                          : "Reconnect"
                        : activeLang === "vi"
                        ? "Kết nối"
                        : "Connect"}
                    </button>
                    {acc.connected && (
                      <button
                        type="button"
                        onClick={async () => {
                          const st = await api.disconnectYouTube(acc.id);
                          setYtStatus(st);
                        }}
                        className="px-2.5 py-1 rounded border border-line dark:border-graphite-line text-[11px] text-muted hover:text-amber-600"
                      >
                        {activeLang === "vi" ? "Ngắt" : "Disconnect"}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={async () => {
                        const st = await api.deleteYouTubeChannel(acc.id);
                        setYtStatus(st);
                      }}
                      className="px-2.5 py-1 rounded border border-line dark:border-graphite-line text-[11px] text-muted hover:text-red-600"
                    >
                      {activeLang === "vi" ? "Xóa" : "Delete"}
                    </button>
                  </div>
                </div>
                <div className="text-[11px] font-mono text-muted truncate">
                  Client ID: {acc.client_id || "—"}
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="p-3 rounded-md border border-dashed border-line dark:border-graphite-line space-y-2.5">
          <div className="text-xs font-medium text-ink dark:text-stone-200">
            {activeLang === "vi" ? "+ Thêm Kênh YouTube mới" : "+ Add New YouTube Channel"}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
            <div className="space-y-1">
              <label className="text-[11px] font-medium">
                {activeLang === "vi" ? "Tên gợi nhớ kênh" : "Channel Name"}
              </label>
              <input
                type="text"
                value={newYtName}
                onChange={(e) => setNewYtName(e.target.value)}
                placeholder={activeLang === "vi" ? "VD: Kênh Mèo, Kênh Lịch Sử EN..." : "e.g. Cat Channel, History EN"}
                className="w-full px-2.5 py-1.5 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-medium">Google OAuth Client ID</label>
              <input
                type="text"
                value={newYtClientId}
                onChange={(e) => setNewYtClientId(e.target.value)}
                placeholder="123456789-xxxx.apps.googleusercontent.com"
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-medium">Google OAuth Client Secret</label>
              <input
                type="password"
                value={newYtClientSecret}
                onChange={(e) => setNewYtClientSecret(e.target.value)}
                placeholder="GOCSPX-..."
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
            </div>
          </div>

          {ytConnectingId && (
            <div className="p-2.5 rounded-md bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-900 text-xs text-blue-700 dark:text-blue-300">
              {activeLang === "vi"
                ? "Đang chờ xác nhận trên trình duyệt... Hãy bấm nút 'Tiếp tục' (Continue) ở cuối trang Google để hoàn tất kết nối."
                : "Waiting for browser consent... Click 'Continue' on the Google page to complete connection."}
            </div>
          )}
          {ytErr && <div className="text-xs text-red-600">{ytErr}</div>}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!newYtName.trim() || !newYtClientId.trim() || !newYtClientSecret.trim()}
              onClick={async () => {
                setYtErr("");
                try {
                  const res = await api.saveYouTubeChannel({
                    name: newYtName.trim(),
                    client_id: newYtClientId.trim(),
                    client_secret: newYtClientSecret.trim(),
                  });
                  setYtStatus(res.status);
                  setNewYtName("");
                  setNewYtClientId("");
                  setNewYtClientSecret("");
                } catch (e: any) {
                  setYtErr(e.message || "Failed to save channel");
                }
              }}
              className="px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-muted/10 disabled:opacity-50"
            >
              {activeLang === "vi" ? "Lưu Kênh" : "Save Channel"}
            </button>
            <button
              type="button"
              disabled={
                ytConnectingId === "__new__" ||
                !newYtName.trim() ||
                !newYtClientId.trim() ||
                !newYtClientSecret.trim()
              }
              onClick={async () => {
                setYtErr("");
                setYtConnectingId("__new__");
                try {
                  const st = await api.connectYouTube({
                    name: newYtName.trim(),
                    client_id: newYtClientId.trim(),
                    client_secret: newYtClientSecret.trim(),
                  });
                  setYtStatus(st);
                  setNewYtName("");
                  setNewYtClientId("");
                  setNewYtClientSecret("");
                } catch (e: any) {
                  setYtErr(e.message || "YouTube OAuth failed");
                } finally {
                  setYtConnectingId(null);
                }
              }}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-red-600 text-white text-xs font-medium hover:bg-red-700 disabled:opacity-50"
            >
              {ytConnectingId === "__new__" && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              {activeLang === "vi" ? "Lưu & Kết nối ngay" : "Save & Connect"}
            </button>
          </div>
        </div>

        {/* Google Sheets Sync */}
        <div className="border-t border-line dark:border-graphite-line pt-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-xs font-semibold text-ink dark:text-stone-100">
                {activeLang === "vi"
                  ? "Đồng bộ quản lý đa kênh qua Google Sheets"
                  : "Google Sheets Multi-Channel Sync"}
              </div>
              <p className="text-[11px] text-muted">
                {activeLang === "vi"
                  ? "Tự đồng bộ Dashboard, Schedule, từng tab kênh và giữ nguyên cột Ghi chú."
                  : "Auto-syncs Dashboard, Schedule, per-channel tabs, preserving manual Notes."}
              </p>
            </div>
            <label className="inline-flex items-center gap-1.5 text-xs text-ink dark:text-stone-200 cursor-pointer">
              <input
                type="checkbox"
                checked={form.google_sheets_auto_sync ?? true}
                onChange={(e) =>
                  setForm({ ...form, google_sheets_auto_sync: e.target.checked })
                }
                className="rounded border-line accent-ink"
              />
              <span>{activeLang === "vi" ? "Tự động đồng bộ" : "Auto-sync"}</span>
            </label>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-[11px] text-muted">Spreadsheet ID</label>
              <input
                type="text"
                value={form.google_sheets_spreadsheet_id || ""}
                onChange={(e) =>
                  setForm({ ...form, google_sheets_spreadsheet_id: e.target.value.trim() })
                }
                placeholder="1_tgzRdsMw2ykgxPftdTe01Vtt690EXmKdwlZhrHBxbY"
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-muted">
                {activeLang === "vi" ? "Đường dẫn Service Account JSON (tuỳ chọn)" : "Service Account JSON path (optional)"}
              </label>
              <input
                type="text"
                value={form.google_sheets_key_path || ""}
                onChange={(e) =>
                  setForm({ ...form, google_sheets_key_path: e.target.value.trim() })
                }
                placeholder="secrets/google_service_account.json"
                className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={async () => {
                setYtErr("");
                setYtConnectingId("__sheets__");
                try {
                  await api.saveSettings({
                    google_sheets_spreadsheet_id: form.google_sheets_spreadsheet_id || "",
                    google_sheets_key_path: form.google_sheets_key_path || "",
                    google_sheets_auto_sync: form.google_sheets_auto_sync ?? true,
                  });
                  const r = await api.syncSheets();
                  setYtErr(`✓ Đã đồng bộ ${r.projects} dự án (${r.schedule_rows} lịch) lúc ${r.synced_at}`);
                } catch (e: any) {
                  setYtErr(e.message || "Google Sheets sync failed");
                } finally {
                  setYtConnectingId(null);
                }
              }}
              disabled={ytConnectingId === "__sheets__"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 disabled:opacity-50"
            >
              {ytConnectingId === "__sheets__" && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              {activeLang === "vi" ? "Lưu & Đồng bộ Sheet ngay" : "Save & Sync Sheet Now"}
            </button>
            {form.google_sheets_spreadsheet_id && (
              <button
                type="button"
                onClick={async () => {
                  setYtErr("");
                  setYtConnectingId("__stats__");
                  try {
                    const r = await api.syncYoutubeStats();
                    setYtErr(`✓ Đã kéo thống kê ${r.updated_videos} video (${r.total_views} views) & đồng bộ Sheet.`);
                  } catch (e: any) {
                    setYtErr(e.message || "Sync YouTube stats failed");
                  } finally {
                    setYtConnectingId(null);
                  }
                }}
                disabled={ytConnectingId === "__stats__"}
                className="px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs hover:bg-stone-50 dark:hover:bg-stone-800 disabled:opacity-50"
              >
                {activeLang === "vi" ? "Kéo Views YouTube → Sheet" : "Pull YT Views → Sheet"}
              </button>
            )}
            {form.google_sheets_spreadsheet_id && (
              <button
                type="button"
                onClick={() =>
                  api.openUrl(
                    `https://docs.google.com/spreadsheets/d/${form.google_sheets_spreadsheet_id}/edit`
                  )
                }
                className="px-3 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs hover:bg-stone-50 dark:hover:bg-stone-800"
              >
                {activeLang === "vi" ? "Mở Google Sheet" : "Open Google Sheet"}
              </button>
            )}
          </div>
        </div>

      </div>
          )}

          {activeTab === "cloudflare" && (
            <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
              {/* Stage 6 Image Generation Mode Selector */}
              <div className="space-y-2 pb-3 border-b border-line dark:border-graphite-line">
                <div className="text-xs font-semibold uppercase tracking-wider text-muted">
                  {activeLang === "vi" ? "Chế độ tạo ảnh mặc định (Stage 6)" : "Default Stage 6 Image Mode"}
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    onClick={async () => {
                      setForm({ ...form, image_gen_mode: "manual_flow" });
                      await api.saveSettings({ image_gen_mode: "manual_flow" });
                      setCfMsg(
                        activeLang === "vi"
                          ? "✓ Đã chuyển mặc định sang: Thủ công với Google Flow (chất lượng cao nhất)."
                          : "✓ Default mode: Manual Google Flow (highest quality)."
                      );
                    }}
                    className={`text-left p-3 rounded-lg border transition-colors ${
                      (form.image_gen_mode || "manual_flow") === "manual_flow"
                        ? "border-accent bg-orange-50/70 dark:bg-orange-950/30"
                        : "border-line dark:border-graphite-line bg-paper dark:bg-graphite hover:border-ink/40"
                    }`}
                  >
                    <div className="text-xs font-semibold text-ink dark:text-stone-100">
                      {activeLang === "vi" ? "1. Thủ công với Google Flow" : "1. Manual Google Flow"}
                    </div>
                    <div className="text-[11px] text-muted mt-0.5">
                      {activeLang === "vi"
                        ? "Chất lượng & chữ đẹp nhất (Nano Banana 2.1/3). Pipeline dừng ở Stage 6 chờ bạn tải."
                        : "Highest quality & text accuracy. Pipeline pauses at Stage 6."}
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      setForm({ ...form, image_gen_mode: "cloudflare" });
                      await api.saveSettings({ image_gen_mode: "cloudflare" });
                      setCfMsg(
                        activeLang === "vi"
                          ? "✓ Đã chuyển mặc định sang: Tự động bằng Cloudflare FLUX (nhanh, 8 luồng)."
                          : "✓ Default mode: Auto Cloudflare FLUX (fast, 8 threads)."
                      );
                    }}
                    className={`text-left p-3 rounded-lg border transition-colors ${
                      form.image_gen_mode === "cloudflare"
                        ? "border-emerald-500 bg-emerald-50/70 dark:bg-emerald-950/30"
                        : "border-line dark:border-graphite-line bg-paper dark:bg-graphite hover:border-ink/40"
                    }`}
                  >
                    <div className="text-xs font-semibold text-ink dark:text-stone-100">
                      {activeLang === "vi" ? "2. Tự động bằng Cloudflare FLUX" : "2. Auto Cloudflare FLUX"}
                    </div>
                    <div className="text-[11px] text-muted mt-0.5">
                      {activeLang === "vi"
                        ? "Rất nhanh (~1 phút, 8 luồng, 0đ), chất lượng không bằng Flow nhưng rảnh tay 100%."
                        : "Fast (~1 min, 8 threads, free), slightly lower text quality but fully automated."}
                    </div>
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-muted">
                    {activeLang === "vi"
                      ? "Cloudflare Workers AI — Xoay vòng nhiều tài khoản FLUX (0đ)"
                      : "Cloudflare Workers AI — Multi-Account FLUX Pool (Free)"}
                  </div>
                  <p className="text-[11px] text-muted mt-0.5">
                    {activeLang === "vi"
                      ? "Mỗi tài khoản miễn phí 10,000 Neurons/ngày (~100+ ảnh). Thêm nhiều tài khoản để tự động chuyển (switch) ngay khi chạm limit 429/quota."
                      : "Each free account grants 10,000 Neurons/day (~100+ images). Add multiple accounts to auto-switch instantly on 429/quota limits."}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      const st = await api.getCloudflareStatus();
                      setCfPoolStatus(st.accounts || []);
                    }}
                    className="px-2.5 py-1 rounded border border-line dark:border-graphite-line text-[11px] hover:bg-stone-50 dark:hover:bg-stone-800"
                  >
                    {activeLang === "vi" ? "Làm mới trạng thái" : "Refresh Status"}
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      const st = await api.resetCloudflareLimits();
                      setCfPoolStatus(st.accounts || []);
                      setCfMsg(activeLang === "vi" ? "✓ Đã reset trạng thái limit cho tất cả tài khoản." : "✓ Reset cooldown for all accounts.");
                    }}
                    className="px-2.5 py-1 rounded border border-amber-400/60 text-amber-700 dark:text-amber-300 text-[11px] hover:bg-amber-50 dark:hover:bg-amber-950/30"
                  >
                    {activeLang === "vi" ? "Reset Limit" : "Reset Limits"}
                  </button>
                </div>
              </div>

              {cfMsg && (
                <div
                  className={`text-xs px-3 py-2 rounded-md border ${
                    cfMsg.startsWith("✓")
                      ? "border-emerald-300 bg-emerald-50/70 dark:bg-emerald-950/30 text-emerald-800 dark:text-emerald-200"
                      : "border-red-300 bg-red-50/70 dark:bg-red-950/30 text-red-800 dark:text-red-200"
                  }`}
                >
                  {cfMsg}
                </div>
              )}

              {/* Existing accounts list */}
              <div className="space-y-2">
                {(form.cloudflare_accounts || []).length === 0 ? (
                  <div className="text-xs text-muted italic py-2">
                    {activeLang === "vi"
                      ? "Chưa có tài khoản Cloudflare nào. Hãy thêm tài khoản bên dưới để bật tự động tạo ảnh 8 luồng trong app."
                      : "No Cloudflare accounts added yet. Add an account below to enable 8-thread in-app auto image generation."}
                  </div>
                ) : (
                  (form.cloudflare_accounts || []).map((acc, idx) => {
                    const st = cfPoolStatus.find((x) => x.account_id === acc.account_id);
                    const isLimited = Boolean(st?.limited);
                    return (
                      <div
                        key={acc.account_id || idx}
                        className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          <input
                            type="checkbox"
                            checked={acc.enabled ?? true}
                            onChange={(e) => {
                              const next = [...(form.cloudflare_accounts || [])];
                              next[idx] = { ...next[idx], enabled: e.target.checked };
                              setForm({ ...form, cloudflare_accounts: next });
                            }}
                            className="rounded border-line accent-ink"
                          />
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="text-xs font-medium text-ink dark:text-stone-100 truncate">
                                {acc.name}
                              </span>
                              <span
                                className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${
                                  isLimited
                                    ? "bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300"
                                    : "bg-emerald-100 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-300"
                                }`}
                              >
                                {isLimited
                                  ? `Limit (${Math.ceil((st?.cooldown_sec || 0) / 60)}m)`
                                  : activeLang === "vi"
                                  ? "Sẵn sàng"
                                  : "Ready"}
                              </span>
                            </div>
                            <div className="text-[11px] font-mono text-muted truncate">
                              {acc.account_id} · ••••••{acc.api_token.slice(-4)}
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={cfBusy === acc.account_id}
                            onClick={async () => {
                              setCfMsg("");
                              setCfBusy(acc.account_id);
                              try {
                                const r = await api.testCloudflare(acc.account_id, acc.api_token);
                                setCfMsg(`✓ ${acc.name}: OK (${r.bytes} bytes)`);
                              } catch (e: any) {
                                setCfMsg(`${acc.name}: ${e.message || "Test failed"}`);
                              } finally {
                                setCfBusy(null);
                              }
                            }}
                            className="px-2.5 py-1 rounded border border-line dark:border-graphite-line text-[11px] hover:bg-stone-50 dark:hover:bg-stone-800 disabled:opacity-50"
                          >
                            {cfBusy === acc.account_id ? "..." : "Test"}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              const next = (form.cloudflare_accounts || []).filter((_, i) => i !== idx);
                              setForm({ ...form, cloudflare_accounts: next });
                            }}
                            className="px-2 py-1 rounded border border-red-300/60 text-red-600 dark:text-red-400 text-[11px] hover:bg-red-50 dark:hover:bg-red-950/30"
                          >
                            {activeLang === "vi" ? "Xoá" : "Delete"}
                          </button>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>

              {/* Add new account form */}
              <div className="border-t border-line dark:border-graphite-line pt-4 space-y-2.5">
                <div className="text-xs font-semibold text-ink dark:text-stone-100">
                  {activeLang === "vi" ? "Thêm tài khoản Cloudflare mới" : "Add New Cloudflare Account"}
                </div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                  <input
                    type="text"
                    value={newCfName}
                    onChange={(e) => setNewCfName(e.target.value)}
                    placeholder={activeLang === "vi" ? "Tên gợi nhớ (VD: CF Gmail 1)" : "Label (e.g. CF Account 1)"}
                    className="w-full px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  />
                  <input
                    type="text"
                    value={newCfAccountId}
                    onChange={(e) => setNewCfAccountId(e.target.value.trim())}
                    placeholder="Cloudflare Account ID"
                    className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  />
                  <input
                    type="password"
                    value={newCfToken}
                    onChange={(e) => setNewCfToken(e.target.value.trim())}
                    placeholder="Workers AI API Token"
                    className="w-full px-2.5 py-1.5 text-xs font-mono rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  />
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={!newCfAccountId.trim() || !newCfToken.trim() || cfBusy === "__add__"}
                    onClick={async () => {
                      setCfMsg("");
                      setCfBusy("__add__");
                      try {
                        const existing = form.cloudflare_accounts || [];
                        if (existing.some((x) => x.account_id === newCfAccountId.trim())) {
                          setCfMsg(activeLang === "vi" ? "Account ID này đã tồn tại trong danh sách." : "Account ID already exists.");
                          return;
                        }
                        const r = await api.testCloudflare(newCfAccountId.trim(), newCfToken.trim());
                        const added = {
                          name: newCfName.trim() || `Cloudflare #${existing.length + 1}`,
                          account_id: newCfAccountId.trim(),
                          api_token: newCfToken.trim(),
                          enabled: true,
                        };
                        const next = [...existing, added];
                        setForm({ ...form, cloudflare_accounts: next });
                        await api.saveSettings({ cloudflare_accounts: next });
                        setNewCfName("");
                        setNewCfAccountId("");
                        setNewCfToken("");
                        setCfMsg(`✓ Đã test (${r.bytes} bytes) & lưu tài khoản '${added.name}'!`);
                        const st = await api.getCloudflareStatus();
                        setCfPoolStatus(st.accounts || []);
                      } catch (e: any) {
                        setCfMsg(e.message || "Không kết nối được Cloudflare AI");
                      } finally {
                        setCfBusy(null);
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-amber-600 text-white text-xs font-medium hover:bg-amber-700 disabled:opacity-50"
                  >
                    {cfBusy === "__add__" && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                    {activeLang === "vi" ? "Test & Thêm tài khoản" : "Test & Add Account"}
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.saveSettings({ cloudflare_accounts: form.cloudflare_accounts || [] });
                      setCfMsg(activeLang === "vi" ? "✓ Đã lưu danh sách tài khoản Cloudflare." : "✓ Saved Cloudflare accounts.");
                      const st = await api.getCloudflareStatus();
                      setCfPoolStatus(st.accounts || []);
                    }}
                    className="px-3.5 py-1.5 rounded-md border border-line dark:border-graphite-line text-xs font-medium hover:bg-stone-50 dark:hover:bg-stone-800"
                  >
                    {activeLang === "vi" ? "Lưu danh sách" : "Save List"}
                  </button>
                </div>
              </div>
            </div>
          )}

          {activeTab === "flow" && (
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-muted">
            {activeLang === "vi"
              ? "Google Flow — Xoay vòng nhiều Profile Trình duyệt / Gmail"
              : "Google Flow — Multi-Profile Browser / Gmail Rotation"}
          </div>
          <p className="text-[11px] text-muted mt-0.5">
            {activeLang === "vi"
              ? "Quét các Profile Chrome/Cốc Cốc/Edge trên máy. Khi chạy Google Flow bị limit, app sẽ tự mở Profile Gmail tiếp theo để tạo ảnh tiếp."
              : "Scan local Chrome/CocCoc/Edge profiles. If Google Flow hits a limit, the app auto-switches to the next enabled profile."}
          </p>
        </div>

        <div className="space-y-1">
          <label className="text-xs font-medium">Google Flow URL</label>
          <input
            type="text"
            value={form.flow_url || "https://labs.google/fx/tools/flow"}
            onChange={(e) => setForm({ ...form, flow_url: e.target.value })}
            placeholder="https://labs.google/fx/tools/flow"
            className="w-full px-3 py-1.5 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={scanBrowser}
            onChange={(e) => setScanBrowser(e.target.value as any)}
            className="px-2.5 py-1.5 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
          >
            <option value="chrome">Google Chrome</option>
            <option value="coccoc">Cốc Cốc</option>
            <option value="edge">Microsoft Edge</option>
          </select>
          <button
            type="button"
            disabled={scanningProfiles}
            onClick={async () => {
              setScanningProfiles(true);
              try {
                const list = await api.getFlowProfiles(scanBrowser);
                setScannedProfiles(list);
                const existing = form.flow_accounts || [];
                const merged = [...existing];
                for (const p of list) {
                  if (!merged.some((m) => m.browser === p.browser && m.profile_dir === p.profile_dir)) {
                    merged.push({ ...p, enabled: true });
                  }
                }
                setForm({ ...form, flow_accounts: merged });
              } finally {
                setScanningProfiles(false);
              }
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90 disabled:opacity-50"
          >
            {scanningProfiles && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            {activeLang === "vi" ? "Quét & Thêm Profile trên máy" : "Scan & Import Browser Profiles"}
          </button>
        </div>

        <div className="space-y-2">
          {(form.flow_accounts || []).length === 0 ? (
            <div className="text-xs text-muted italic py-2">
              {activeLang === "vi"
                ? "Chưa có profile nào. Bấm 'Quét & Thêm Profile trên máy' để nạp các tab Chrome của bạn."
                : "No profiles added yet. Click Scan & Import Browser Profiles above."}
            </div>
          ) : (
            (form.flow_accounts || []).map((acc, idx) => (
              <div
                key={`${acc.browser}:${acc.profile_dir}`}
                draggable
                onDragStart={() => {
                  setDragProfileIdx(idx);
                  setDragOverIdx(idx);
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  if (dragOverIdx !== idx) setDragOverIdx(idx);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  if (dragProfileIdx !== null) {
                    moveFlowAccount(dragProfileIdx, idx);
                  }
                  setDragProfileIdx(null);
                  setDragOverIdx(null);
                }}
                onDragEnd={() => {
                  setDragProfileIdx(null);
                  setDragOverIdx(null);
                }}
                className={`flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-md border bg-paper dark:bg-graphite transition-colors ${
                  dragOverIdx === idx && dragProfileIdx !== null && dragProfileIdx !== idx
                    ? "border-amber-500 ring-1 ring-amber-500/40"
                    : "border-line dark:border-graphite-line"
                } ${dragProfileIdx === idx ? "opacity-60" : ""}`}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    title={activeLang === "vi" ? "Kéo thả để đổi thứ tự ưu tiên" : "Drag to reorder priority"}
                    className="cursor-grab active:cursor-grabbing text-muted hover:text-ink dark:hover:text-white p-0.5"
                  >
                    <GripVertical className="w-4 h-4" />
                  </span>
                  <span
                    className={`shrink-0 font-mono text-[10px] font-bold px-1.5 py-0.5 rounded ${
                      idx === 0 && acc.enabled !== false
                        ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                        : "bg-stone-200/80 dark:bg-stone-700/80 text-ink dark:text-stone-200"
                    }`}
                    title={
                      activeLang === "vi"
                        ? `Thứ tự ưu tiên #${idx + 1} (trên cùng dùng trước khi gọi Google Flow)`
                        : `Priority #${idx + 1} (top profile is used first for Google Flow)`
                    }
                  >
                    #{idx + 1}
                  </span>
                  <label className="flex items-center gap-2 cursor-pointer min-w-0">
                    <input
                      type="checkbox"
                      checked={acc.enabled !== false}
                      onChange={(e) => {
                        const next = [...(form.flow_accounts || [])];
                        next[idx] = { ...acc, enabled: e.target.checked };
                        setForm({ ...form, flow_accounts: next });
                      }}
                      className="rounded border-line accent-ink"
                    />
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-ink dark:text-stone-100 truncate">
                        {acc.name}{" "}
                        <span className="text-[10px] font-mono text-muted">
                          ({acc.browser} · {acc.profile_dir})
                        </span>
                      </div>
                      {acc.email && <div className="text-[11px] text-muted truncate">{acc.email}</div>}
                    </div>
                  </label>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={idx === 0}
                    onClick={() => moveFlowAccount(idx, idx - 1)}
                    title={activeLang === "vi" ? "Đưa lên ưu tiên cao hơn" : "Move up"}
                    className="p-1 rounded border border-line dark:border-graphite-line text-muted hover:text-ink dark:hover:text-white disabled:opacity-30"
                  >
                    <ArrowUp className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={idx === (form.flow_accounts || []).length - 1}
                    onClick={() => moveFlowAccount(idx, idx + 1)}
                    title={activeLang === "vi" ? "Đưa xuống ưu tiên thấp hơn" : "Move down"}
                    className="p-1 rounded border border-line dark:border-graphite-line text-muted hover:text-ink dark:hover:text-white disabled:opacity-30"
                  >
                    <ArrowDown className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      api.openFlowProfile(acc.browser, acc.profile_dir, form.flow_url || "")
                    }
                    className="px-2.5 py-1 rounded border border-line dark:border-graphite-line text-[11px] font-medium hover:bg-muted/10"
                  >
                    {activeLang === "vi" ? "Mở Flow" : "Open Flow"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const next = (form.flow_accounts || []).filter((_, i) => i !== idx);
                      setForm({ ...form, flow_accounts: next });
                    }}
                    className="px-2 py-1 rounded border border-line dark:border-graphite-line text-[11px] text-muted hover:text-red-600"
                  >
                    {activeLang === "vi" ? "Xóa" : "Remove"}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
        {scannedProfiles.length > 0 && (
          <div className="text-[11px] text-emerald-600 dark:text-emerald-400">
            ✓ Đã quét thấy {scannedProfiles.length} profile ({scanBrowser}) — nhớ bấm <b>Lưu Cài đặt</b> ở góc trên phải.
          </div>
        )}
      </div>
          )}
        </div>
      </div>
    </div>
  );
};
