import React, { useEffect, useState } from "react";
import { Check, Copy, Lock, Save, Upload, Users } from "lucide-react";
import { api } from "../api";
import type { ProjectArtifacts } from "../types";

type CastData = NonNullable<ProjectArtifacts["character_cast"]>;
type CastChar = CastData["characters"][number];

const VI_VOICE_OPTIONS = [
  { value: "vi-VN-HoaiMyNeural", label: "Nữ trẻ ấm áp (Hoài My)" },
  { value: "vi-VN-HoaiMyNeural@bright", label: "Nữ sắc sảo (Hoài My sáng)" },
  { value: "vi-VN-HoaiMyNeural@fast", label: "Nữ năng động (Hoài My nhanh)" },
  { value: "vi-VN-HoaiMyNeural@calm", label: "Nữ trầm / lớn tuổi (Hoài My chậm)" },
  { value: "vi-VN-NamMinhNeural@deep", label: "Nam tổng tài trầm (Nam Minh trầm)" },
  { value: "vi-VN-NamMinhNeural", label: "Nam chuẩn / trợ lý (Nam Minh)" },
  { value: "vi-VN-NamMinhNeural@bright", label: "Nam trẻ nhẹ nhàng (Nam Minh sáng)" },
];

interface Props {
  slug: string;
  initialCast: CastData;
  onUpdated?: () => void;
}

export const CharacterCastPanel: React.FC<Props> = ({ slug, initialCast, onUpdated }) => {
  const [cast, setCast] = useState<CastData>(initialCast);
  const [showAllSeries, setShowAllSeries] = useState(false);
  const [saving, setSaving] = useState(false);
  const [uploadingId, setUploadingId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string>("");

  useEffect(() => {
    setCast(initialCast);
  }, [initialCast]);

  const visibleChars = showAllSeries
    ? cast.characters
    : cast.characters.filter((c) => c.appears_in_episode);
  const listToRender = visibleChars.length > 0 ? visibleChars : cast.characters;

  const updateChar = (id: string, patch: Partial<CastChar>) => {
    setCast((prev) => ({
      ...prev,
      characters: prev.characters.map((c) => (c.id === id ? { ...c, ...patch } : c)),
    }));
  };

  const handleSave = async (lockNow: boolean) => {
    setSaving(true);
    setNotice("");
    try {
      const updated = await api.saveProjectCharacters(slug, {
        characters: cast.characters,
        cast_locked: lockNow ? true : cast.cast_locked,
      });
      setCast(updated);
      setNotice(
        lockNow
          ? "Đã lưu & KHÓA cứng tạo hình + giọng đọc cho cả series! Bạn có thể chạy Stage 3–5 để áp dụng đồng nhất."
          : "Đã lưu thay đổi nhân vật."
      );
      onUpdated?.();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Lỗi lưu dàn nhân vật");
    } finally {
      setSaving(false);
    }
  };

  const handleUploadRef = async (charId: string, file: File | undefined) => {
    if (!file) return;
    setUploadingId(charId);
    setNotice("");
    try {
      const updated = await api.uploadCharacterRefImage(slug, charId, file);
      setCast(updated);
      setNotice("Đã lưu ảnh chân dung mẫu cho nhân vật (dùng chung cho toàn bộ series).");
      onUpdated?.();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Lỗi tải ảnh mẫu nhân vật");
    } finally {
      setUploadingId(null);
    }
  };

  const handleCopyPrompt = (c: CastChar) => {
    navigator.clipboard.writeText(c.portrait_prompt);
    setCopiedId(c.id);
    setTimeout(() => setCopiedId(null), 1600);
  };

  return (
    <div className="rounded-xl border border-violet-500/30 bg-violet-500/5 dark:bg-violet-950/20 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Users className="w-4 h-4 text-violet-600 dark:text-violet-400" />
          <span className="text-xs font-bold uppercase tracking-wider text-violet-700 dark:text-violet-300">
            Dàn Nhân Vật 3D & Khóa Tạo Hình · {cast.series_name}
          </span>
          <span className="text-[11px] px-2 py-0.5 rounded-full bg-violet-600/15 text-violet-700 dark:text-violet-300 font-medium">
            {cast.episode_character_count} nhân vật tập này / {cast.characters.length} cả series
          </span>
          {cast.cast_locked ? (
            <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 font-medium">
              <Lock className="w-3 h-3" /> Đã khóa tạo hình
            </span>
          ) : (
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-300 font-medium">
              Chưa khóa (nên khóa trước khi tạo cảnh)
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAllSeries((v) => !v)}
            className="px-2.5 py-1 rounded text-[11px] border border-line dark:border-graphite-line text-ink dark:text-stone-200 hover:bg-stone-100 dark:hover:bg-stone-800"
          >
            {showAllSeries ? "Chỉ xem tập này" : `Xem cả ${cast.characters.length} nhân vật`}
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => handleSave(false)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] border border-violet-500/40 text-violet-700 dark:text-violet-300 hover:bg-violet-500/10 disabled:opacity-50"
          >
            <Save className="w-3 h-3" /> Lưu nháp
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => handleSave(true)}
            className="inline-flex items-center gap-1 px-3 py-1 rounded text-[11px] font-medium bg-violet-600 text-white hover:bg-violet-700 disabled:opacity-50"
          >
            <Lock className="w-3 h-3" /> {saving ? "Đang lưu..." : "Lưu & Khóa Dàn Nhân Vật"}
          </button>
        </div>
      </div>

      <p className="text-[11px] text-muted leading-relaxed">
        <b>Quy trình chuẩn để không bị lệch mặt/tóc/trang phục:</b> (1) Copy <i>Prompt tạo ảnh mẫu</i> bên dưới chạy trên Google Flow để tạo 1 ảnh chân dung chuẩn cho từng nhân vật → (2) Bấm <i>Tải ảnh mẫu lên</i> & chọn <i>Giọng đọc</i> cố định → (3) Bấm <b>Lưu & Khóa Dàn Nhân Vật</b> trước khi chạy Stage 5 tạo ảnh/video phim.
      </p>

      {notice && (
        <div className="text-xs px-3 py-2 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        {listToRender.map((c) => (
          <div
            key={c.id}
            className="rounded-lg border border-line dark:border-graphite-line bg-paper dark:bg-graphite p-3 space-y-2.5"
          >
            <div className="flex items-start gap-3">
              <div className="w-28 shrink-0 space-y-1.5">
                <div className="aspect-video rounded overflow-hidden border border-line dark:border-graphite-line bg-stone-100 dark:bg-stone-900 flex items-center justify-center">
                  {c.has_ref_image && c.ref_image_url ? (
                    <img src={c.ref_image_url} alt={c.name} className="w-full h-full object-cover" />
                  ) : (
                    <span className="text-[10px] text-muted text-center px-1">Chưa có ảnh mẫu</span>
                  )}
                </div>
                <label className="w-full inline-flex items-center justify-center gap-1 px-2 py-1 rounded border border-violet-500/40 text-[10px] font-medium text-violet-700 dark:text-violet-300 hover:bg-violet-500/10 cursor-pointer">
                  <Upload className="w-3 h-3" />
                  {uploadingId === c.id ? "Đang tải..." : c.has_ref_image ? "Đổi ảnh mẫu" : "Tải ảnh mẫu"}
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => handleUploadRef(c.id, e.target.files?.[0])}
                  />
                </label>
              </div>

              <div className="flex-1 min-w-0 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-sm font-bold text-ink dark:text-stone-100">{c.name}</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-stone-200 dark:bg-stone-800 text-stone-700 dark:text-stone-300">
                    {c.role}
                  </span>
                  {c.appears_in_episode && (
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-violet-600/15 text-violet-700 dark:text-violet-300 font-medium">
                      Có trong tập này
                    </span>
                  )}
                </div>

                <div>
                  <label className="block text-[10px] font-semibold text-muted uppercase mb-0.5">
                    Giọng đọc cố định (Edge-TTS)
                  </label>
                  <select
                    value={c.voice}
                    onChange={(e) => updateChar(c.id, { voice: e.target.value })}
                    className="w-full px-2 py-1 text-xs rounded border border-line dark:border-graphite-line bg-paper dark:bg-stone-900 text-ink dark:text-stone-100"
                  >
                    {VI_VOICE_OPTIONS.map((v) => (
                      <option key={v.value} value={v.value}>
                        {v.label}
                      </option>
                    ))}
                    {!VI_VOICE_OPTIONS.some((v) => v.value === c.voice) && (
                      <option value={c.voice}>{c.voice}</option>
                    )}
                  </select>
                </div>
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-0.5">
                <span className="text-[10px] font-semibold text-muted uppercase">
                  Prompt tạo ảnh chân dung mẫu (Google Flow)
                </span>
                <button
                  type="button"
                  onClick={() => handleCopyPrompt(c)}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium border border-violet-500/30 text-violet-700 dark:text-violet-300 hover:bg-violet-500/10"
                >
                  {copiedId === c.id ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
                  {copiedId === c.id ? "Đã copy!" : "Copy Prompt"}
                </button>
              </div>
              <textarea
                rows={2}
                value={c.portrait_prompt}
                onChange={(e) => updateChar(c.id, { portrait_prompt: e.target.value })}
                className="w-full p-1.5 text-[11px] font-mono rounded border border-line dark:border-graphite-line bg-stone-50 dark:bg-stone-900/60 text-ink dark:text-stone-200 resize-none"
              />
            </div>

            <div>
              <label className="block text-[10px] font-semibold text-muted uppercase mb-0.5">
                Khóa ngoại hình & trang phục (Verbatim Lock cho mọi cảnh)
              </label>
              <textarea
                rows={2}
                value={c.lock_3d}
                onChange={(e) => updateChar(c.id, { lock_3d: e.target.value })}
                className="w-full p-1.5 text-[11px] font-mono rounded border border-line dark:border-graphite-line bg-stone-50 dark:bg-stone-900/60 text-ink dark:text-stone-200 resize-none"
              />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
