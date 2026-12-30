import React, { useEffect, useRef, useState } from "react";
import { ArrowRight, FileText, Loader2, Play, RefreshCw, Sparkles, Upload, Volume2, Youtube } from "lucide-react";
import { api } from "../api";
import { dict, type Lang } from "../i18n";
import type { PromptProfile, TopicIdea } from "../types";

const GEMINI_VOICES = [
  { id: "Charon", label: "⭐ Charon (Nam · Tài liệu trầm ấm · Mất phí API)" },
  { id: "Fenrir", label: "👨 Fenrir (Nam · Kể chuyện sâu · Mất phí API)" },
  { id: "Orus", label: "👨 Orus (Nam · Điềm tĩnh · Mất phí API)" },
  { id: "Puck", label: "👨 Puck (Nam · Năng động · Mất phí API)" },
  { id: "Kore", label: "👩 Kore (Nữ · Tự nhiên rõ ràng · Mất phí API)" },
  { id: "Aoede", label: "👩 Aoede (Nữ · Ấm áp truyền cảm · Mất phí API)" },
  { id: "Leda", label: "👩 Leda (Nữ · Kể chuyện nhẹ nhàng · Mất phí API)" },
  { id: "Zephyr", label: "👩 Zephyr (Nữ · Tươi sáng thân thiện · Mất phí API)" },
];

const KOKORO_VOICES_EN = [
  { id: "am_michael", label: "⭐ Michael (US Male · Broadcast Documentary · Miễn phí CPU)" },
  { id: "am_adam", label: "👨 Adam (US Male · Deep Authoritative · Miễn phí CPU)" },
  { id: "am_fenrir", label: "👨 Fenrir (US Male · Dramatic Storytelling · Miễn phí CPU)" },
  { id: "am_echo", label: "👨 Echo (US Male · Crisp Explainer · Miễn phí CPU)" },
  { id: "bm_george", label: "👨 George (UK Male · Classic History · Miễn phí CPU)" },
  { id: "af_heart", label: "⭐ Heart (US Female · Expressive Warm · Miễn phí CPU)" },
  { id: "af_bella", label: "👩 Bella (US Female · Clear Storytelling · Miễn phí CPU)" },
  { id: "bf_emma", label: "👩 Emma (UK Female · Polished Documentary · Miễn phí CPU)" },
];

const EDGE_VOICES_EN = [
  { id: "en-US-ChristopherNeural", label: "⭐ Christopher (US Male · Documentary · Chronicles of Empires)" },
  { id: "en-US-AndrewMultilingualNeural", label: "⭐ Andrew Multilingual (US Male · Đề xuất · Miễn phí)" },
  { id: "en-US-BrianMultilingualNeural", label: "👨 Brian Multilingual (US Male · Documentary · Miễn phí)" },
  { id: "en-GB-RyanNeural", label: "👨 Ryan (UK Male · Classic · Miễn phí)" },
  { id: "en-US-AvaMultilingualNeural", label: "👩 Ava Multilingual (US Female · Warm · Miễn phí)" },
  { id: "en-US-EmmaMultilingualNeural", label: "👩 Emma Multilingual (US Female · Clear · Miễn phí)" },
];

const EDGE_VOICES_VI = [
  { id: "vi-VN-NamMinhNeural", label: "⭐ Nam Minh (Nam · Chuẩn Việt · Trầm ấm · Miễn phí)" },
  { id: "vi-VN-NamMinhNeural@deep", label: "👨 Nam Minh Trầm (Nam · Tài liệu sâu, chậm rãi · Miễn phí)" },
  { id: "vi-VN-NamMinhNeural@brisk", label: "👨 Nam Minh Nhanh (Nam · Giải thích năng động · Miễn phí)" },
  { id: "en-US-AndrewMultilingualNeural", label: "👨 Andrew Đa Ngôn Ngữ (Nam · Đọc Việt tự nhiên · Miễn phí)" },
  { id: "en-US-BrianMultilingualNeural", label: "👨 Brian Đa Ngôn Ngữ (Nam · Đọc tài liệu · Miễn phí)" },
  { id: "vi-VN-HoaiMyNeural", label: "⭐ Hoài My (Nữ · Chuẩn Việt · Truyền cảm · Miễn phí)" },
  { id: "vi-VN-HoaiMyNeural@warm", label: "👩 Hoài My Ấm (Nữ · Tâm sự, podcast nhẹ · Miễn phí)" },
  { id: "vi-VN-HoaiMyNeural@bright", label: "👩 Hoài My Năng Động (Nữ · Giáo dục tươi sáng · Miễn phí)" },
  { id: "en-US-AvaMultilingualNeural", label: "👩 Ava Đa Ngôn Ngữ (Nữ · Mượt mà · Miễn phí)" },
  { id: "en-US-EmmaMultilingualNeural", label: "👩 Emma Đa Ngôn Ngữ (Nữ · Rõ ràng · Miễn phí)" },
];

const VIENEU_VOICES_VI = [
  { id: "son-ky", label: "⭐ Sơn Kỳ (Nam · Bắc · Trầm ấm, kể chuyện · Mất phí API)" },
  { id: "thien-minh", label: "👨 Thiện Minh (Nam · Bắc · Cảm xúc, truyền cảm · Mất phí API)" },
  { id: "ta-nien", label: "👨 Tạ Niên (Nam · Bắc · Dẫn dắt tài liệu · Mất phí API)" },
  { id: "dang-quan", label: "👨 Đăng Quân (Nam · Nam · Review & giải thích · Mất phí API)" },
  { id: "son-tuong", label: "👨 Sơn Tường (Nam · Nam · Trầm ấm, dễ nghe · Mất phí API)" },
  { id: "bich-ngoc", label: "⭐ Bích Ngọc (Nữ · Bắc · Kể chuyện truyền cảm · Mất phí API)" },
  { id: "ta-thanh-an", label: "👩 Tạ Thanh An (Nữ · Bắc · Kể chuyện tự nhiên · Mất phí API)" },
  { id: "ai-cuc", label: "👩 Ái Cúc (Nữ · Bắc · Tâm sự, podcast · Mất phí API)" },
  { id: "tuong-vy", label: "👩 Tưởng Vy (Nữ · Nam · Ngọt ngào, gần gũi · Mất phí API)" },
  { id: "yen-nhi-hue", label: "👩 Yến Nhi (Nữ · Miền Trung · Ấm áp, dễ nghe · Mất phí API)" },
];

function detectPromptLanguage(text: string): "en" | "vi" {
  const sample = text.slice(0, 1500).toLowerCase();
  const viSignals = ["tiếng việt", "kịch bản", "ngách", "giọng kể", "người xem", "chủ đề"];
  const hits = viSignals.filter((s) => sample.includes(s)).length;
  return hits >= 2 ? "vi" : "en";
}

interface Props {
  lang: Lang;
  profiles: PromptProfile[];
  defaultTtsEngine?: string;
  defaultGeminiVoice?: string;
  defaultVieneuVoice?: string;
  defaultKokoroVoice?: string;
  defaultEdgeVoice?: string;
  hasVieneuKey?: boolean;
  onCreated: (slug: string) => void;
  hasApiKey: boolean;
  onOpenSettings: () => void;
  onProfilesUpdated?: () => void;
}

export const NewProjectView: React.FC<Props> = ({
  lang,
  profiles,
  defaultTtsEngine = "gemini_tts",
  defaultGeminiVoice = "Charon",
  defaultVieneuVoice = "son-ky",
  defaultKokoroVoice = "am_michael",
  defaultEdgeVoice = "en-US-AndrewMultilingualNeural",
  hasVieneuKey = false,
  onCreated,
  hasApiKey,
  onOpenSettings,
  onProfilesUpdated,
}) => {
  const t = dict[lang];
  const initialPrompt = profiles[0]?.content || "";
  const initialVideoLang = detectPromptLanguage(initialPrompt);
  const initialEngine =
    initialVideoLang === "vi" && hasVieneuKey ? "vieneu_tts" : defaultTtsEngine;
  const [selectedProfileId, setSelectedProfileId] = useState(
    profiles[0]?.id || "ancient_humans_default"
  );
  const [channelProfile, setChannelProfile] = useState<string>(
    initialVideoLang === "vi" ? "vi_short_edutainment" : "en_history_survival"
  );
  const [visualStyle, setVisualStyle] = useState<"2d_doodle" | "3d_animation">("2d_doodle");
  const [promptText, setPromptText] = useState(initialPrompt);
  const [videoLang, setVideoLang] = useState<"en" | "vi">(initialVideoLang);
  const [ttsEngine, setTtsEngine] = useState<string>(initialEngine);
  const [voiceName, setVoiceName] = useState<string>(
    initialEngine === "kokoro_tts"
      ? defaultKokoroVoice
      : initialEngine === "vieneu_tts"
      ? defaultVieneuVoice
      : initialEngine === "gemini_tts"
      ? defaultGeminiVoice
      : initialVideoLang === "vi"
      ? "vi-VN-NamMinhNeural"
      : defaultEdgeVoice
  );
  const [previewing, setPreviewing] = useState(false);
  const [showPromptEditor, setShowPromptEditor] = useState(false);
  const [nicheHint, setNicheHint] = useState("");
  const [ideas, setIdeas] = useState<TopicIdea[]>([]);
  const [loadingIdeas, setLoadingIdeas] = useState(false);
  const [customTitle, setCustomTitle] = useState("");
  const [scriptMode, setScriptMode] = useState<"ai" | "import" | "youtube">("ai");
  const [pauseAfterScript, setPauseAfterScript] = useState(false);
  const [generateTiktok, setGenerateTiktok] = useState(false);
  const [clusterNextTopic, setClusterNextTopic] = useState("");
  const [customScript, setCustomScript] = useState("");
  const [importedFileName, setImportedFileName] = useState("");
  const [ytUrl, setYtUrl] = useState("");
  const [ytVariationNote, setYtVariationNote] = useState("");
  const [ytTargetLang, setYtTargetLang] = useState<"auto" | "vi" | "en">("auto");
  const [ytDurationMin, setYtDurationMin] = useState<string>("");
  const [ytAnalyzing, setYtAnalyzing] = useState(false);
  const [ytRemixResult, setYtRemixResult] = useState<{
    source_summary: string;
    voice_mode: "single" | "multi";
    voice_tone: string;
    speaker_voices: Record<string, string>;
    speakers: Array<{ name: string; role: string; gender: string; style: string; voice_id: string }>;
    visual_dna: string;
    scene_notes: string[];
  } | null>(null);
  const scriptFileInputRef = useRef<HTMLInputElement | null>(null);
  const promptFileInputRef = useRef<HTMLInputElement | null>(null);
  const [promptImportMsg, setPromptImportMsg] = useState("");
  const [newProfileName, setNewProfileName] = useState("");
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState("");
  const [seriesBibles, setSeriesBibles] = useState<import("../types").SeriesBible[]>([]);
  const [seriesVoices, setSeriesVoices] = useState<{ id: string; label: string }[]>([]);
  const [selectedBibleId, setSelectedBibleId] = useState<string>("");
  const [newSeriesPremise, setNewSeriesPremise] = useState("");
  const [newSeriesEpCount, setNewSeriesEpCount] = useState(10);
  const [genBibleBusy, setGenBibleBusy] = useState(false);
  const [savingBible, setSavingBible] = useState(false);
  const [epStart, setEpStart] = useState(1);
  const [epEnd, setEpEnd] = useState(3);
  const [genEpsBusy, setGenEpsBusy] = useState(false);
  const [seriesMsg, setSeriesMsg] = useState("");

  useEffect(() => {
    if (visualStyle === "3d_animation" || channelProfile === "3d_chinese_drama") {
      api
        .listSeriesBibles()
        .then((res) => {
          setSeriesBibles(res.bibles || []);
          setSeriesVoices(res.voices || []);
          if (!selectedBibleId && res.bibles?.length) {
            setSelectedBibleId(res.bibles[0].id);
          }
        })
        .catch(() => {});
    }
  }, [visualStyle, channelProfile]);

  const activeBible = seriesBibles.find((b) => b.id === selectedBibleId) || null;

  const applyLanguageSwitch = (nextLang: "en" | "vi", engine = ttsEngine) => {
    setVideoLang(nextLang);
    if (nextLang === "vi") {
      // Single-Voice Brand Lock for Daily Why (VI): always default to 1 consistent signature voice
      setTtsEngine("edge_tts_pro");
      setVoiceName("vi-VN-NamMinhNeural");
      return;
    }
    if (engine === "vieneu_tts") {
      const enEngine = defaultTtsEngine === "vieneu_tts" ? "kokoro_tts" : defaultTtsEngine;
      setTtsEngine(enEngine);
      setVoiceName(
        enEngine === "kokoro_tts"
          ? defaultKokoroVoice || "am_michael"
          : enEngine === "gemini_tts"
          ? defaultGeminiVoice || "Charon"
          : defaultEdgeVoice || "en-US-AndrewMultilingualNeural"
      );
      return;
    }
    if (engine === "edge_tts_pro") {
      setVoiceName("en-US-AndrewMultilingualNeural");
    }
  };

  const handleEngineSwitch = (nextEngine: string) => {
    setTtsEngine(nextEngine);
    if (nextEngine === "kokoro_tts") {
      setVoiceName(defaultKokoroVoice || "am_michael");
    } else if (nextEngine === "vieneu_tts") {
      setVoiceName(defaultVieneuVoice || "son-ky");
    } else if (nextEngine === "gemini_tts") {
      setVoiceName(defaultGeminiVoice || "Charon");
    } else {
      setVoiceName(videoLang === "vi" ? "vi-VN-NamMinhNeural" : defaultEdgeVoice || "en-US-AndrewMultilingualNeural");
    }
  };

  const handlePromptTextChange = (nextText: string) => {
    setPromptText(nextText);
    const detected = detectPromptLanguage(nextText);
    if (detected !== videoLang) {
      applyLanguageSwitch(detected);
    }
  };

  const handleProfileChange = (id: string) => {
    setSelectedProfileId(id);
    const found = profiles.find((p) => p.id === id);
    if (found) handlePromptTextChange(found.content);
    if (id === "capital_chronicles_default") {
      // Strict Single-Voice Brand Lock for Chronicles of Empires / Capital Chronicles
      setChannelProfile("capital_chronicles");
      setVisualStyle("2d_doodle");
      setVideoLang("en");
      setTtsEngine("edge_tts_pro");
      setVoiceName("en-US-ChristopherNeural");
    }
  };

  const handleQuickChannelProfile = (
    cpId: "vi_short_edutainment" | "en_history_survival" | "3d_chinese_drama"
  ) => {
    setChannelProfile(cpId);
    if (cpId === "3d_chinese_drama") {
      setVisualStyle("3d_animation");
      setVideoLang("vi");
      setTtsEngine("edge_tts_pro");
      setVoiceName("vi-VN-HoaiMyNeural");
      const dramaProf = profiles.find((p) => p.id === "chinese_drama_3d_default");
      if (dramaProf) {
        setSelectedProfileId(dramaProf.id);
        setPromptText(dramaProf.content);
      }
      return;
    }
    setVisualStyle("2d_doodle");
    if (cpId === "vi_short_edutainment") {
      applyLanguageSwitch("vi");
      setTtsEngine("edge_tts_pro");
      setVoiceName("vi-VN-NamMinhNeural");
      const viProf = profiles.find((p) => p.id === "everyday_education_vi_default");
      if (viProf) {
        setSelectedProfileId(viProf.id);
        setPromptText(viProf.content);
      }
    } else {
      applyLanguageSwitch("en");
      setTtsEngine("edge_tts_pro");
      setVoiceName("en-US-AndrewNeural");
      const enProf = profiles.find((p) => p.id === "ancient_humans_default");
      if (enProf) {
        setSelectedProfileId(enProf.id);
        setPromptText(enProf.content);
      }
    }
  };

  const handlePreviewVoice = async () => {
    setPreviewing(true);
    setError("");
    try {
      const sampleText =
        videoLang === "vi"
          ? "Bạn vừa đặt lưng xuống giường, tắt đèn, và bỗng nhiên não bạn tua lại một câu nói ngớ ngẩn từ năm năm trước."
          : "Imagine walking through an ancient forest where almost every bright berry could kill you in an hour.";
      const style =
        videoLang === "vi"
          ? "Speak in clear, warm, natural Vietnamese with calm educational storytelling pacing."
          : undefined;
      const url = await api.previewVoice({
        text: sampleText,
        tts_engine: ttsEngine,
        voice: voiceName,
        style,
      });
      const audio = new Audio(url);
      audio.play();
    } catch (e: any) {
      setError(e.message || "Voice preview failed");
    } finally {
      setPreviewing(false);
    }
  };

  const handleGenerateTopics = async () => {
    setError("");
    setLoadingIdeas(true);
    try {
      const res = await api.generateTopics(promptText, nicheHint, videoLang, channelProfile);
      setIdeas(res.ideas || []);
    } catch (e: any) {
      setError(e.message || "Failed to generate topics");
    } finally {
      setLoadingIdeas(false);
    }
  };

  const handleScriptFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const content = String(reader.result || "");
      setCustomScript(content);
      setImportedFileName(file.name);
      setScriptMode("import");
    };
    reader.readAsText(file, "utf-8");
    e.target.value = "";
  };

  const handlePromptFileImport = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      const content = String(reader.result || "").trim();
      if (!content) return;
      const base = file.name.replace(/\.(md|txt)$/i, "").trim() || "custom_prompt";
      const safeId = base.toLowerCase().replace(/[^a-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "") || "custom_prompt";
      try {
        const saved = await api.saveProfile({ id: safeId, name: base, content });
        onProfilesUpdated?.();
        setSelectedProfileId(saved.id);
        handlePromptTextChange(saved.content);
        setPromptImportMsg(
          lang === "vi" ? `Đã import & lưu profile "${saved.name}"` : `Imported & saved "${saved.name}"`
        );
        setTimeout(() => setPromptImportMsg(""), 3500);
      } catch (err: any) {
        setError(err.message || "Failed to import prompt");
      }
    };
    reader.readAsText(file, "utf-8");
    e.target.value = "";
  };

  const handleSaveCurrentPromptAsProfile = async () => {
    const label = (newProfileName || "").trim();
    if (!label || !promptText.trim()) return;
    const safeId = label.toLowerCase().replace(/[^a-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "") || "custom_prompt";
    try {
      const saved = await api.saveProfile({ id: safeId, name: label, content: promptText });
      onProfilesUpdated?.();
      setSelectedProfileId(saved.id);
      setNewProfileName("");
      setPromptImportMsg(
        lang === "vi" ? `Đã lưu profile "${saved.name}"` : `Saved profile "${saved.name}"`
      );
      setTimeout(() => setPromptImportMsg(""), 3500);
    } catch (err: any) {
      setError(err.message || "Failed to save profile");
    }
  };

  const handleAnalyzeYouTube = async () => {
    if (!ytUrl.trim()) {
      setError(lang === "vi" ? "Vui lòng dán link video YouTube!" : "Please paste a YouTube video URL!");
      return;
    }
    setError("");
    setYtAnalyzing(true);
    try {
      const parsedDur = Number.parseInt(ytDurationMin, 10);
      const res = await api.analyzeYouTubeRemix({
        youtube_url: ytUrl.trim(),
        variation_note: ytVariationNote.trim(),
        target_language: ytTargetLang,
        target_duration_min: Number.isFinite(parsedDur) && parsedDur > 0 ? parsedDur : undefined,
      });
      setCustomTitle(res.recommended_title);
      setCustomScript(res.remixed_script);
      setVideoLang(res.target_language);
      setChannelProfile(res.channel_profile);
      setVisualStyle(res.visual_style);
      setTtsEngine(res.tts_engine);
      setVoiceName(res.narrator_voice);
      setYtRemixResult({
        source_summary: res.source_summary,
        voice_mode: res.voice_mode,
        voice_tone: res.voice_tone,
        speaker_voices: res.speaker_voices || {},
        speakers: res.speakers || [],
        visual_dna: res.visual_dna,
        scene_notes: res.scene_notes || [],
      });
    } catch (e: any) {
      setError(e.message || "Failed to analyze YouTube video");
    } finally {
      setYtAnalyzing(false);
    }
  };

  const handleLaunch = async (title: string, slug?: string) => {
    if (!title.trim()) return;
    if ((scriptMode === "import" || scriptMode === "youtube") && !customScript.trim()) {
      setError(
        scriptMode === "youtube"
          ? lang === "vi"
            ? "Vui lòng bấm 'Phân tích & Biến tấu' để tạo kịch bản từ link YouTube trước khi chạy!"
            : "Please click 'Analyze & Remix' to generate the script from the YouTube link first!"
          : lang === "vi"
          ? "Vui lòng dán nội dung kịch bản hoặc chọn file .txt trước khi chạy!"
          : "Please paste your script or upload a .txt file before launching!"
      );
      return;
    }
    setError("");
    setLaunching(true);
    try {
      const effectiveMasterPrompt =
        scriptMode === "youtube" && ytRemixResult?.visual_dna
          ? `${promptText}\n\n[REFERENCE VISUAL DNA FROM YOUTUBE REMIX]\n${ytRemixResult.visual_dna}`.trim()
          : promptText;
      const speakerVoices =
        scriptMode === "youtube" && ytRemixResult && Object.keys(ytRemixResult.speaker_voices).length > 0
          ? ytRemixResult.speaker_voices
          : undefined;
      const state = await api.createProject({
        title: title.trim(),
        slug,
        master_prompt_id: selectedProfileId,
        master_prompt_text: effectiveMasterPrompt,
        channel_profile: channelProfile,
        visual_style: visualStyle,
        language: videoLang,
        tts_engine: ttsEngine,
        voice_name: voiceName,
        custom_script: scriptMode === "import" || scriptMode === "youtube" ? customScript.trim() : undefined,
        speaker_voices: speakerVoices,
        pause_after_script: scriptMode === "ai" ? pauseAfterScript : false,
        generate_tiktok: generateTiktok,
        cluster_next_topic: clusterNextTopic.trim() || undefined,
        auto_run: true,
      });
      onCreated(state.slug);
    } catch (e: any) {
      setError(e.message || "Failed to create project");
      setLaunching(false);
    }
  };

  const voiceOptions =
    ttsEngine === "kokoro_tts"
      ? KOKORO_VOICES_EN
      : ttsEngine === "vieneu_tts"
      ? VIENEU_VOICES_VI
      : ttsEngine === "gemini_tts"
      ? GEMINI_VOICES
      : videoLang === "vi"
      ? EDGE_VOICES_VI
      : EDGE_VOICES_EN;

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

      {/* Quick Channel Profiles */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <button
          type="button"
          onClick={() => handleQuickChannelProfile("vi_short_edutainment")}
          className={`text-left p-4 rounded-lg border transition-all ${
            channelProfile === "vi_short_edutainment"
              ? "border-ink dark:border-stone-100 bg-surface dark:bg-graphite-surface ring-1 ring-ink/30 dark:ring-stone-200/30"
              : "border-line dark:border-graphite-line bg-surface/60 dark:bg-graphite-surface/60 hover:border-stone-400"
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-ink dark:text-stone-100">
              🇻🇳 Daily Why (Tiếng Việt 2D)
            </span>
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300">
              1.800–2.200 từ
            </span>
          </div>
          <p className="text-[11px] text-muted mt-1">
            &gt;= 8 phút · 2D Doodle · Giải mã đời thường.
          </p>
          <p className="text-[10px] font-mono text-emerald-600 dark:text-emerald-400 mt-1">
            🔒 Khóa giọng: NamMinhNeural (Edge-TTS Pro)
          </p>
        </button>

        <button
          type="button"
          onClick={() => handleQuickChannelProfile("en_history_survival")}
          className={`text-left p-4 rounded-lg border transition-all ${
            channelProfile === "en_history_survival"
              ? "border-ink dark:border-stone-100 bg-surface dark:bg-graphite-surface ring-1 ring-ink/30 dark:ring-stone-200/30"
              : "border-line dark:border-graphite-line bg-surface/60 dark:bg-graphite-surface/60 hover:border-stone-400"
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-ink dark:text-stone-100">
              🇺🇸 History Unpacked (EN 2D)
            </span>
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-sky-100 text-sky-800 dark:bg-sky-950/60 dark:text-sky-300">
              1,600–1,800w
            </span>
          </div>
          <p className="text-[11px] text-muted mt-1">
            &gt;= 8 min · 2D Doodle · Survival &amp; ancient daily life.
          </p>
          <p className="text-[10px] font-mono text-sky-600 dark:text-sky-400 mt-1">
            🔒 Voice Lock: AndrewNeural (Edge-TTS Pro)
          </p>
        </button>

        <button
          type="button"
          onClick={() => handleQuickChannelProfile("3d_chinese_drama")}
          className={`text-left p-4 rounded-lg border transition-all ${
            channelProfile === "3d_chinese_drama"
              ? "border-accent bg-surface dark:bg-graphite-surface ring-1 ring-accent/40"
              : "border-line dark:border-graphite-line bg-surface/60 dark:bg-graphite-surface/60 hover:border-stone-400"
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-ink dark:text-stone-100">
              🎬 Phim Ngắn 3D Trung Quốc
            </span>
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-orange-100 text-orange-800 dark:bg-orange-950/60 dark:text-orange-300">
              Series 3D
            </span>
          </div>
          <p className="text-[11px] text-muted mt-1">
            ~60–90s/tập · Khóa cứng 3D MetaHuman · Đa giọng nhân vật.
          </p>
          <p className="text-[10px] font-mono text-orange-600 dark:text-orange-400 mt-1">
            🔒 Giọng chính: HoaiMyNeural · Đa nhân vật
          </p>
        </button>
      </div>

      {/* Visual Style Option: 2D Doodle vs 3D Animation */}
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-muted">
            {lang === "vi" ? "Phong cách Hình ảnh (Stage 5)" : "Visual Style (Stage 5)"}
          </div>
          <p className="text-[11px] text-muted mt-0.5">
            {lang === "vi"
              ? "Chọn 2D Doodle cho video giải thích hoặc 3D Animation cho phim ngắn / dài tập nhiều nhân vật."
              : "Choose 2D Doodle for explainers or 3D Animation for episodic multi-character stories."}
          </p>
        </div>
        <div className="inline-flex rounded-md border border-line dark:border-graphite-line overflow-hidden">
          <button
            type="button"
            onClick={() => setVisualStyle("2d_doodle")}
            className={`px-3 py-1.5 text-xs font-medium transition-colors ${
              visualStyle === "2d_doodle"
                ? "bg-ink text-white dark:bg-stone-100 dark:text-ink"
                : "bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-white"
            }`}
          >
            ✏️ 2D Doodle
          </button>
          <button
            type="button"
            onClick={() => setVisualStyle("3d_animation")}
            className={`px-3 py-1.5 text-xs font-medium transition-colors border-l border-line dark:border-graphite-line ${
              visualStyle === "3d_animation"
                ? "bg-violet-600 text-white"
                : "bg-paper dark:bg-graphite text-muted hover:text-ink dark:hover:text-white"
            }`}
          >
            🎬 3D Animation
          </button>
        </div>
      </div>

      {/* 3D Chinese Drama Series Studio (Visible when 3D Animation is selected) */}
      {visualStyle === "3d_animation" && (
        <div className="bg-surface dark:bg-graphite-surface border border-violet-300 dark:border-violet-800 rounded-lg p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-violet-700 dark:text-violet-300">
                🎬 Series Studio 3D Trung Quốc (Khóa Nhân Vật + Đa Giọng + Tập 1–30)
              </div>
              <p className="text-[11px] text-muted mt-0.5">
                Tạo Series Bible 1 lần để khóa cứng ngoại hình 3D MetaHuman & giọng nói từng nhân vật xuyên suốt cả bộ phim.
              </p>
            </div>
            {seriesBibles.length > 0 && (
              <select
                value={selectedBibleId}
                onChange={(e) => setSelectedBibleId(e.target.value)}
                className="px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              >
                {seriesBibles.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.title} ({b.characters.length} nhân vật)
                  </option>
                ))}
              </select>
            )}
          </div>

          {/* Generate new Series Bible */}
          <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-line/60 dark:border-graphite-line/60">
            <input
              type="text"
              value={newSeriesPremise}
              onChange={(e) => setNewSeriesPremise(e.target.value)}
              placeholder="Ý tưởng series mới (VD: Cô trợ lý giấu nghề ký hợp đồng hôn nhân với tổng tài lạnh lùng...)"
              className="flex-1 min-w-[240px] px-3 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            />
            <select
              value={newSeriesEpCount}
              onChange={(e) => setNewSeriesEpCount(Number(e.target.value))}
              className="px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
            >
              <option value={10}>10 tập</option>
              <option value={20}>20 tập</option>
              <option value={30}>30 tập</option>
            </select>
            <button
              type="button"
              disabled={genBibleBusy || !newSeriesPremise.trim()}
              onClick={async () => {
                setError("");
                setSeriesMsg("");
                setGenBibleBusy(true);
                try {
                  const created = await api.generateSeriesBible(newSeriesPremise.trim(), newSeriesEpCount);
                  const nextList = [created, ...seriesBibles.filter((b) => b.id !== created.id)];
                  setSeriesBibles(nextList);
                  setSelectedBibleId(created.id);
                  setNewSeriesPremise("");
                  setSeriesMsg(`Đã tạo Series Bible '${created.title}' với ${created.characters.length} nhân vật & ${created.episode_outlines.length} tập!`);
                } catch (e: any) {
                  setError(e.message || "Không tạo được Series Bible");
                } finally {
                  setGenBibleBusy(false);
                }
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-violet-600 text-white text-xs font-medium hover:bg-violet-700 disabled:opacity-50"
            >
              {genBibleBusy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              AI Sinh Series Bible mới
            </button>
          </div>

          {activeBible && (
            <div className="space-y-3 pt-2 border-t border-line/60 dark:border-graphite-line/60">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold text-ink dark:text-stone-100">
                  Nhân vật & Giọng nói đã khóa ({activeBible.characters.length}):
                </span>
                <button
                  type="button"
                  disabled={savingBible}
                  onClick={async () => {
                    setSavingBible(true);
                    try {
                      const saved = await api.saveSeriesBible(activeBible.id, activeBible);
                      setSeriesBibles((prev) => prev.map((b) => (b.id === saved.id ? saved : b)));
                      setSeriesMsg("Đã lưu khóa nhân vật & phân vai giọng nói!");
                    } finally {
                      setSavingBible(false);
                    }
                  }}
                  className="px-2.5 py-1 rounded border border-line dark:border-graphite-line text-[11px] font-medium hover:bg-muted/10"
                >
                  {savingBible ? "Đang lưu..." : "Lưu khóa nhân vật & giọng"}
                </button>
              </div>

              <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                {activeBible.characters.map((ch, cIdx) => (
                  <div
                    key={`${ch.name}-${cIdx}`}
                    className="p-2.5 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="text-xs font-semibold text-ink dark:text-stone-100">
                        {ch.name} <span className="text-[11px] font-normal text-muted">· {ch.role}</span>
                      </div>
                      <select
                        value={ch.voice}
                        onChange={(e) => {
                          const updatedChars = [...activeBible.characters];
                          updatedChars[cIdx] = { ...ch, voice: e.target.value };
                          setSeriesBibles((prev) =>
                            prev.map((b) => (b.id === activeBible.id ? { ...b, characters: updatedChars } : b))
                          );
                        }}
                        className="px-2 py-1 text-[11px] rounded border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface"
                      >
                        {seriesVoices.map((v) => (
                          <option key={v.id} value={v.id}>
                            {v.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <input
                      type="text"
                      value={ch.lock_3d}
                      onChange={(e) => {
                        const updatedChars = [...activeBible.characters];
                        updatedChars[cIdx] = { ...ch, lock_3d: e.target.value };
                        setSeriesBibles((prev) =>
                          prev.map((b) => (b.id === activeBible.id ? { ...b, characters: updatedChars } : b))
                        );
                      }}
                      className="w-full px-2 py-1 text-[11px] font-mono rounded border border-line/70 dark:border-graphite-line bg-surface dark:bg-graphite-surface text-muted"
                    />
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-line/60 dark:border-graphite-line/60">
                <div className="flex items-center gap-2 text-xs">
                  <span className="text-muted">Sinh tập:</span>
                  <input
                    type="number"
                    min={1}
                    max={30}
                    value={epStart}
                    onChange={(e) => setEpStart(Number(e.target.value))}
                    className="w-16 px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  />
                  <span>→</span>
                  <input
                    type="number"
                    min={1}
                    max={30}
                    value={epEnd}
                    onChange={(e) => setEpEnd(Number(e.target.value))}
                    className="w-16 px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                  />
                </div>
                <button
                  type="button"
                  disabled={genEpsBusy}
                  onClick={async () => {
                    setError("");
                    setSeriesMsg("");
                    setGenEpsBusy(true);
                    try {
                      await api.saveSeriesBible(activeBible.id, activeBible);
                      const res = await api.generateSeriesEpisodes(activeBible.id, epStart, epEnd);
                      setSeriesMsg(`Đã tạo ${res.count} tập 3D chuẩn khóa nhân vật & đa giọng!`);
                      if (res.created?.[0]?.slug) {
                        onCreated(res.created[0].slug);
                      }
                    } catch (e: any) {
                      setError(e.message || "Không sinh được tập series");
                    } finally {
                      setGenEpsBusy(false);
                    }
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90 disabled:opacity-50"
                >
                  {genEpsBusy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  {genEpsBusy ? "Đang sinh kịch bản 3D..." : "Sinh Kịch Bản & Tạo Projects 3D"}
                </button>
              </div>
              {seriesMsg && <div className="text-xs text-emerald-600 dark:text-emerald-400">{seriesMsg}</div>}
            </div>
          )}
        </div>
      )}

      {/* Master Prompt Selector */}
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className="text-xs font-semibold uppercase tracking-wider text-muted">
            {t.step1Prompt}
          </label>
          <div className="flex items-center gap-3">
            <input
              ref={promptFileInputRef}
              type="file"
              accept=".md,.txt"
              onChange={handlePromptFileImport}
              className="hidden"
            />
            <button
              type="button"
              onClick={() => promptFileInputRef.current?.click()}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-xs font-medium text-ink dark:text-stone-100 hover:bg-stone-100 dark:hover:bg-stone-800"
            >
              <Upload className="w-3.5 h-3.5" />
              {lang === "vi" ? "Import Prompt (.md/.txt)" : "Import Prompt (.md/.txt)"}
            </button>
            <button
              type="button"
              onClick={() => setShowPromptEditor((v) => !v)}
              className="text-xs font-medium text-accent hover:underline"
            >
              {showPromptEditor ? t.hidePrompt : t.viewEditPrompt}
            </button>
          </div>
        </div>
        {promptImportMsg && (
          <div className="text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
            ✓ {promptImportMsg}
          </div>
        )}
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
          <div className="space-y-2">
            <textarea
              value={promptText}
              onChange={(e) => handlePromptTextChange(e.target.value)}
              rows={10}
              className="w-full p-3 text-xs font-mono rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-200 focus:outline-none focus:ring-2 focus:ring-ink/20"
            />
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={newProfileName}
                onChange={(e) => setNewProfileName(e.target.value)}
                placeholder={lang === "vi" ? "Đặt tên profile mới để lưu (VD: Kênh Mèo Bí Ẩn)..." : "New profile name..."}
                className="flex-1 px-2.5 py-1.5 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
              />
              <button
                type="button"
                disabled={!newProfileName.trim()}
                onClick={handleSaveCurrentPromptAsProfile}
                className="px-3 py-1.5 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-xs font-medium hover:opacity-90 disabled:opacity-40"
              >
                {lang === "vi" ? "Lưu thành Profile" : "Save as Profile"}
              </button>
            </div>
          </div>
        )}

        {/* Per-project Language & Voice Selector */}
        <div className="pt-3 border-t border-line dark:border-graphite-line grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
          <div className="md:col-span-3 space-y-1">
            <label className="text-[11px] font-medium text-muted">
              {lang === "vi" ? "Ngôn ngữ video" : "Video Language"}
            </label>
            <select
              value={videoLang}
              onChange={(e) => applyLanguageSwitch(e.target.value as "en" | "vi")}
              className="w-full px-2.5 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100"
            >
              <option value="en">English (EN)</option>
              <option value="vi">Tiếng Việt (VI)</option>
            </select>
          </div>

          <div className="md:col-span-3 space-y-1">
            <label className="text-[11px] font-medium text-muted">
              {lang === "vi" ? "Công cụ giọng đọc" : "TTS Engine"}
            </label>
            <select
              value={ttsEngine}
              onChange={(e) => handleEngineSwitch(e.target.value)}
              className="w-full px-2.5 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100"
            >
              <option value="kokoro_tts">Kokoro-82M Local CPU · Giọng Anh Broadcast (Miễn phí 100%)</option>
              <option value="vieneu_tts">VieNeu v4 TTS · 5 Nam 5 Nữ Việt (Mất phí API)</option>
              <option value="edge_tts_pro">Dynamic Edge-TTS Pro · 5 Nam 5 Nữ (Miễn phí)</option>
              <option value="gemini_tts">Gemini 3.8 Flash TTS (Mất phí API)</option>
            </select>
          </div>

          <div className="md:col-span-4 space-y-1">
            <label className="text-[11px] font-medium text-muted">
              {lang === "vi" ? "Giọng đọc dự án này" : "Project Voice"}
            </label>
            <select
              value={voiceName}
              onChange={(e) => setVoiceName(e.target.value)}
              className="w-full px-2.5 py-2 text-xs rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100"
            >
              {voiceOptions.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-2">
            <button
              type="button"
              onClick={handlePreviewVoice}
              disabled={previewing}
              className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-xs font-medium text-ink dark:text-stone-100 hover:bg-stone-100 dark:hover:bg-stone-800 disabled:opacity-50"
            >
              {previewing ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Volume2 className="w-3.5 h-3.5" />
              )}
              {lang === "vi" ? "Nghe thử" : "Preview"}
            </button>
          </div>
        </div>
      </div>

      {/* Topic Discovery */}
      <div className="bg-surface dark:bg-graphite-surface border border-line dark:border-graphite-line rounded-lg p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-muted">
              {videoLang === "vi"
                ? lang === "vi"
                  ? "2. Chọn Chủ đề Viral (Tiếng Việt)"
                  : "2. Pick a Viral Topic (Vietnamese)"
                : t.step2Topic}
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
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-muted">0{idx + 1}</span>
                    <span className="text-sm font-medium text-ink dark:text-stone-100">
                      {idea.title}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 mt-1 pl-6">
                    <span className="px-2 py-0.5 text-[10px] font-medium rounded bg-stone-100 dark:bg-stone-800 text-muted border border-line dark:border-graphite-line">
                      {lang === "vi" ? "Góc khai thác:" : "Angle:"} {idea.angle}
                    </span>
                    {idea.why_it_works && (
                      <span className="px-2 py-0.5 text-[10px] font-medium rounded bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                        {idea.why_it_works}
                      </span>
                    )}
                  </div>
                  {idea.hook_preview && (
                    <p className="text-xs text-muted mt-1 line-clamp-2 pl-6">
                      <span className="font-semibold text-ink/80 dark:text-stone-300">Hook 5s: </span>“{idea.hook_preview}”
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
        <div className="pt-3 border-t border-line dark:border-graphite-line space-y-3">
          {/* Option 1 (AI Auto) vs Option 2 (Import Script) */}
          <div className="space-y-2.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-muted">
              {lang === "vi" ? "3. Nguồn Kịch bản (Stage 2)" : "3. Script Source (Stage 2)"}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <button
                type="button"
                onClick={() => setScriptMode("ai")}
                className={`flex items-start gap-2.5 p-3 rounded-lg border text-left transition-colors ${
                  scriptMode === "ai"
                    ? "border-accent bg-accent/5 dark:bg-accent/15 ring-1 ring-accent"
                    : "border-line dark:border-graphite-line hover:bg-stone-50 dark:hover:bg-stone-800/40"
                }`}
              >
                <Sparkles className="w-4 h-4 text-accent shrink-0 mt-0.5" />
                <div>
                  <div className="text-xs font-semibold text-ink dark:text-stone-100">
                    {lang === "vi" ? "Option 1: AI tự tạo kịch bản" : "Option 1: AI Auto-Generate Script"}
                  </div>
                  <p className="text-[11px] text-muted mt-0.5">
                    {lang === "vi"
                      ? "Tự động viết 2-Pass + chấm điểm Gate 1 theo Master Prompt"
                      : "2-Pass AI writing + Gate 1 QA from your Master Prompt"}
                  </p>
                </div>
              </button>

              <button
                type="button"
                onClick={() => setScriptMode("import")}
                className={`flex items-start gap-2.5 p-3 rounded-lg border text-left transition-colors ${
                  scriptMode === "import"
                    ? "border-accent bg-accent/5 dark:bg-accent/15 ring-1 ring-accent"
                    : "border-line dark:border-graphite-line hover:bg-stone-50 dark:hover:bg-stone-800/40"
                }`}
              >
                <FileText className="w-4 h-4 text-accent shrink-0 mt-0.5" />
                <div>
                  <div className="text-xs font-semibold text-ink dark:text-stone-100">
                    {lang === "vi" ? "Option 2: Tự Import kịch bản" : "Option 2: Import Your Own Script"}
                  </div>
                  <p className="text-[11px] text-muted mt-0.5">
                    {lang === "vi"
                      ? "Dán trực tiếp hoặc tải file .txt — chạy thẳng Stage 3 Voice"
                      : "Paste text or upload .txt — jumps straight to Stage 3 Voice"}
                  </p>
                </div>
              </button>

              <button
                type="button"
                onClick={() => setScriptMode("youtube")}
                className={`flex items-start gap-2.5 p-3 rounded-lg border text-left transition-colors ${
                  scriptMode === "youtube"
                    ? "border-accent bg-accent/5 dark:bg-accent/15 ring-1 ring-accent"
                    : "border-line dark:border-graphite-line hover:bg-stone-50 dark:hover:bg-stone-800/40"
                }`}
              >
                <Youtube className="w-4 h-4 text-red-500 shrink-0 mt-0.5" />
                <div>
                  <div className="text-xs font-semibold text-ink dark:text-stone-100">
                    {lang === "vi" ? "Option 3: Remix từ Link YouTube" : "Option 3: Remix YouTube Link"}
                  </div>
                  <p className="text-[11px] text-muted mt-0.5">
                    {lang === "vi"
                      ? "Xem video gốc, biến tấu kịch bản, tự chọn 1 hoặc nhiều giọng & DNA hình ảnh"
                      : "Watches video, remixes script, auto-picks voices & visual prompt DNA"}
                  </p>
                </div>
              </button>
            </div>

            {scriptMode === "ai" && (
              <label className="flex items-center gap-2 text-xs text-muted cursor-pointer select-none pt-0.5">
                <input
                  type="checkbox"
                  checked={pauseAfterScript}
                  onChange={(e) => setPauseAfterScript(e.target.checked)}
                  className="rounded border-line accent-accent"
                />
                <span>
                  {lang === "vi"
                    ? "Dừng sau Stage 2 để tôi đọc duyệt & chỉnh sửa kịch bản trước khi đọc Voice"
                    : "Pause after Stage 2 so I can review & edit the script before generating Voice"}
                </span>
              </label>
            )}
            {scriptMode === "ai" && (
              <div className="pt-1">
                <label className="block text-[11px] text-muted mb-1">
                  {lang === "vi"
                    ? "Tập tiếp theo trong cụm (End-Screen Bridge — tùy chọn, để AI gieo câu nối cuối video)"
                    : "Next episode in Topic Cluster (End-Screen Bridge — optional closing hook)"}
                </label>
                <input
                  type="text"
                  value={clusterNextTopic}
                  onChange={(e) => setClusterNextTopic(e.target.value)}
                  placeholder={
                    lang === "vi"
                      ? "VD: Cờ Vây vs Cờ Tướng: Môn nào phức tạp hơn?"
                      : "e.g. Could You Survive 24 Hours as a Roman Gladiator?"
                  }
                  className="w-full px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-graphite"
                />
              </div>
            )}

            <label className="flex items-center gap-2 text-xs text-muted cursor-pointer select-none pt-0.5">
              <input
                type="checkbox"
                checked={generateTiktok}
                onChange={(e) => setGenerateTiktok(e.target.checked)}
                className="rounded border-line accent-accent"
              />
              <span>
                {lang === "vi"
                  ? "Tạo thêm bản TikTok Full (9:16 toàn bộ video) ở Stage 8"
                  : "Also render Full-Length 9:16 TikTok Video at Stage 8"}
              </span>
            </label>

            {scriptMode === "import" && (
              <div className="p-3 rounded-lg border border-line dark:border-graphite-line bg-paper dark:bg-graphite space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs text-muted font-mono">
                    {customScript.trim()
                      ? `${customScript.trim().split(/\s+/).length} ${lang === "vi" ? "từ" : "words"} (~${Math.max(
                          1,
                          Math.round(customScript.trim().split(/\s+/).length / 160)
                        )} min)`
                      : lang === "vi"
                      ? "Chưa có nội dung kịch bản"
                      : "No script content yet"}
                    {importedFileName && (
                      <span className="ml-2 text-emerald-600 dark:text-emerald-400">
                        · {importedFileName}
                      </span>
                    )}
                  </div>
                  <div>
                    <input
                      ref={scriptFileInputRef}
                      type="file"
                      accept=".txt,.md,text/plain"
                      onChange={handleScriptFileUpload}
                      className="hidden"
                    />
                    <button
                      type="button"
                      onClick={() => scriptFileInputRef.current?.click()}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-line dark:border-graphite-line text-xs font-medium text-ink dark:text-stone-200 hover:bg-stone-100 dark:hover:bg-stone-800"
                    >
                      <Upload className="w-3.5 h-3.5" />
                      {lang === "vi" ? "Tải file .txt" : "Upload .txt"}
                    </button>
                  </div>
                </div>
                <textarea
                  value={customScript}
                  onChange={(e) => setCustomScript(e.target.value)}
                  rows={7}
                  placeholder={
                    lang === "vi"
                      ? "Dán toàn bộ kịch bản đọc (plain text) của bạn vào đây, hoặc bấm 'Tải file .txt' ở góc phải..."
                      : "Paste your full narration script (plain text) here, or click 'Upload .txt'..."
                  }
                  className="w-full p-2.5 text-xs leading-relaxed rounded-md border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface text-ink dark:text-stone-100 focus:outline-none focus:ring-2 focus:ring-ink/20"
                />
              </div>
            )}

            {scriptMode === "youtube" && (
              <div className="p-3 rounded-lg border border-line dark:border-graphite-line bg-paper dark:bg-graphite space-y-3">
                <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
                  <input
                    type="text"
                    value={ytUrl}
                    onChange={(e) => setYtUrl(e.target.value)}
                    placeholder={
                      lang === "vi"
                        ? "Dán link YouTube công khai (vd: https://www.youtube.com/watch?v=...)..."
                        : "Paste public YouTube URL (e.g. https://www.youtube.com/watch?v=...)..."
                    }
                    className="md:col-span-6 px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface text-ink dark:text-stone-100 focus:outline-none focus:ring-2 focus:ring-ink/20"
                  />
                  <select
                    value={ytTargetLang}
                    onChange={(e) => setYtTargetLang(e.target.value as "auto" | "vi" | "en")}
                    className="md:col-span-2 px-2 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface text-ink dark:text-stone-100"
                  >
                    <option value="auto">{lang === "vi" ? "Ngôn ngữ: Theo video" : "Lang: Auto"}</option>
                    <option value="vi">{lang === "vi" ? "Xuất Tiếng Việt" : "Output VI"}</option>
                    <option value="en">{lang === "vi" ? "Xuất Tiếng Anh" : "Output EN"}</option>
                  </select>
                  <input
                    type="number"
                    min={1}
                    max={30}
                    value={ytDurationMin}
                    onChange={(e) => setYtDurationMin(e.target.value)}
                    placeholder={lang === "vi" ? "Phút (tự động)" : "Min (auto)"}
                    className="md:col-span-2 px-2 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface text-ink dark:text-stone-100"
                  />
                  <button
                    type="button"
                    disabled={ytAnalyzing || !ytUrl.trim()}
                    onClick={handleAnalyzeYouTube}
                    className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded bg-red-600 hover:bg-red-700 text-white text-xs font-medium disabled:opacity-40"
                  >
                    {ytAnalyzing ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Youtube className="w-3.5 h-3.5" />
                    )}
                    <span>{ytAnalyzing ? (lang === "vi" ? "Đang xem..." : "Analyzing...") : lang === "vi" ? "Phân tích" : "Remix"}</span>
                  </button>
                </div>

                <input
                  type="text"
                  value={ytVariationNote}
                  onChange={(e) => setYtVariationNote(e.target.value)}
                  placeholder={
                    lang === "vi"
                      ? "Ghi chú biến tấu (tuỳ chọn, vd: Đổi bối cảnh sang Việt Nam / Hài hước hơn / Giữ nguyên cấu trúc nhưng đổi chủ đề sang...)..."
                      : "Optional variation note (e.g. Adapt examples to modern office / More comedic tone)..."
                  }
                  className="w-full px-2.5 py-1.5 text-xs rounded border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface text-ink dark:text-stone-100"
                />

                {ytRemixResult && (
                  <div className="space-y-2 pt-1 border-t border-line dark:border-graphite-line">
                    <div className="text-[11px] text-muted">
                      <span className="font-semibold text-ink dark:text-stone-200">
                        {lang === "vi" ? "Video gốc:" : "Source:"}{" "}
                      </span>
                      {ytRemixResult.source_summary}
                    </div>
                    <div className="flex flex-wrap gap-1.5 text-[11px]">
                      <span className="px-2 py-0.5 rounded bg-accent/10 text-accent font-medium">
                        {ytRemixResult.voice_mode === "multi"
                          ? lang === "vi"
                            ? `Nhiều giọng (${ytRemixResult.speakers.length} nhân vật)`
                            : `Multi-voice (${ytRemixResult.speakers.length} speakers)`
                          : lang === "vi"
                          ? `1 giọng kể (${ytRemixResult.voice_tone})`
                          : `Single narrator (${ytRemixResult.voice_tone})`}
                      </span>
                      {ytRemixResult.speakers.map((sp) => (
                        <span
                          key={sp.name}
                          className="px-2 py-0.5 rounded bg-stone-200/70 dark:bg-stone-700/70 text-ink dark:text-stone-200"
                        >
                          {sp.name}: {sp.voice_id}
                        </span>
                      ))}
                    </div>
                    {ytRemixResult.visual_dna && (
                      <div className="text-[11px] text-muted bg-surface dark:bg-graphite-surface p-2 rounded border border-line dark:border-graphite-line">
                        <span className="font-semibold text-ink dark:text-stone-200">Visual DNA: </span>
                        {ytRemixResult.visual_dna}
                      </div>
                    )}
                    <textarea
                      value={customScript}
                      onChange={(e) => setCustomScript(e.target.value)}
                      rows={7}
                      className="w-full p-2.5 text-xs leading-relaxed rounded-md border border-line dark:border-graphite-line bg-surface dark:bg-graphite-surface text-ink dark:text-stone-100 focus:outline-none focus:ring-2 focus:ring-ink/20"
                    />
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="flex items-center gap-2">
            <input
              type="text"
              value={customTitle}
              onChange={(e) => setCustomTitle(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleLaunch(customTitle)}
              placeholder={
                videoLang === "vi"
                  ? "Hoặc nhập tiêu đề video tiếng Việt của bạn (vd: Điều Gì Xảy Ra Khi Bạn Bỏ Cà Phê 30 Ngày?)..."
                  : t.customTitlePlaceholder
              }
              className="flex-1 px-3 py-2 text-sm rounded-md border border-line dark:border-graphite-line bg-paper dark:bg-graphite text-ink dark:text-stone-100 focus:outline-none focus:ring-2 focus:ring-ink/20"
            />
            <button
              disabled={
                !customTitle.trim() ||
                launching ||
                ((scriptMode === "import" || scriptMode === "youtube") && !customScript.trim())
              }
              onClick={() => handleLaunch(customTitle)}
              className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-ink dark:bg-stone-100 text-white dark:text-ink text-sm font-medium hover:opacity-90 disabled:opacity-40"
            >
              {launching ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <>
                  {scriptMode === "import" || scriptMode === "youtube"
                    ? lang === "vi"
                      ? "Chạy từ Stage 2.5 → Render"
                      : "Run QA → Voice → Render"
                    : t.startPipeline}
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
