import React, { useEffect, useState } from "react";
import { X, StickyNote, Clock, CheckCircle2, Save, ShieldAlert } from "lucide-react";
import { api } from "../api";

interface HotNoteModalProps {
  open: boolean;
  onClose: () => void;
}

const CHANNEL_SCHEDULE_ROWS = [
  {
    channel: "Daily Why (@DailyWhy-vn)",
    market: "Việt Nam (VI)",
    publishVn: "19:00 giờ VN",
    uploadEarly: "Upload/Hẹn từ 06:00–08:00 sáng cùng ngày (trước 11–13h)",
    voice: "vi-VN-NamMinhNeural (khóa giọng đơn)",
    notes: "Cụm chủ đề liên hoàn (Cờ, Rubik, Não bộ) · 1.800–2.200 từ (>=8:00)",
  },
  {
    channel: "Chronicles of Empires (@ChroniclesOfEmpiresUS)",
    market: "Hoa Kỳ (EN-US)",
    publishVn: "05:00 sáng VN (~17:00 EST Mỹ)",
    uploadEarly: "Upload/Hẹn từ 15:00–18:00 chiều hôm trước (trước 11–14h)",
    voice: "en-US-ChristopherNeural (khóa giọng tài liệu)",
    notes: "KHÔNG mascot · Bật Auto-Dubbing + 15 ngôn ngữ (global_15)",
  },
  {
    channel: "History Unpacked (@HistoryUnpackedLab)",
    market: "Hoa Kỳ (EN-US)",
    publishVn: "05:00 sáng VN (~17:00 EST Mỹ)",
    uploadEarly: "Upload/Hẹn từ 15:00–18:00 chiều hôm trước (trước 11–14h)",
    voice: "en-US-AndrewNeural (nhập vai sinh tồn)",
    notes: "GIỮ nhân vật nhập vai 'YOU' · Chỉ làm sinh tồn/lịch sử cổ đại",
  },
  {
    channel: "Crónicas Ocultas (@CronicasOcultasES)",
    market: "Tây Ban Nha / LATAM (ES)",
    publishVn: "20:00 – 22:00 giờ VN",
    uploadEarly: "Upload/Hẹn từ 07:00–09:00 sáng cùng ngày (trước 11–14h)",
    voice: "es-ES-AlvaroNeural",
    notes: "Lịch sử ẩn giấu & địa lý bí ẩn · >=8:00",
  },
  {
    channel: "Chroniken des Versagens (DE)",
    market: "Đức (DE)",
    publishVn: "18:00 – 20:00 giờ VN",
    uploadEarly: "Upload/Hẹn từ 05:00–07:00 sáng cùng ngày (trước 11–14h)",
    voice: "de-DE-ConradNeural",
    notes: "Thất bại kỹ thuật, tài chính & siêu dự án Đức",
  },
  {
    channel: "Mente Oculta BR (PT-BR)",
    market: "Brazil (PT)",
    publishVn: "21:00 – 23:00 giờ VN",
    uploadEarly: "Upload/Hẹn từ 08:00–10:00 sáng cùng ngày (trước 11–14h)",
    voice: "pt-BR-AntonioNeural",
    notes: "Tâm lý hành vi, tiềm thức & giải mã não bộ",
  },
  {
    channel: "機械と歴史の謎ゆっくり解説 (JP)",
    market: "Nhật Bản (JA)",
    publishVn: "16:00 – 18:00 giờ VN",
    uploadEarly: "Upload/Hẹn từ tối hôm trước (trước 12–15h)",
    voice: "ja-JP-KeitaNeural",
    notes: "Cơ khí, công nghệ cổ đại & kỹ thuật kiểu Yukkuri",
  },
];

export const HotNoteModal: React.FC<HotNoteModalProps> = ({ open, onClose }) => {
  const [tab, setTab] = useState<"schedule" | "notes">("schedule");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    api
      .getHotNotes()
      .then((res) => setNotes(res.hot_notes || ""))
      .catch(() => {});
  }, [open]);

  if (!open) return null;

  const handleSave = async () => {
    setSaving(true);
    try {
      await api.saveHotNotes(notes);
      setSavedAt(new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" }));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
      <div className="w-full max-w-4xl max-h-[88vh] flex flex-col rounded-2xl border border-hairline bg-card text-ink shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-hairline bg-paper/70">
          <div className="flex items-center gap-2.5">
            <StickyNote className="w-5 h-5 text-amber-500" />
            <div>
              <h2 className="text-sm font-bold tracking-tight">
                Hot Note &amp; Sổ Tay Vận Hành Kênh YouTube
              </h2>
              <p className="text-[11px] text-ink-muted">
                Lịch đăng sớm 11–15 tiếng · Quy tắc Cấp 0/1/2 · Ghi chú nóng lưu trực tiếp trong App
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-ink-muted hover:text-ink hover:bg-hairline/40 transition"
            title="Đóng"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex items-center gap-2 px-5 pt-3 border-b border-hairline bg-paper/40">
          <button
            onClick={() => setTab("schedule")}
            className={`px-3 py-1.5 text-xs font-semibold border-b-2 transition ${
              tab === "schedule"
                ? "border-amber-500 text-amber-500"
                : "border-transparent text-ink-muted hover:text-ink"
            }`}
          >
            <Clock className="w-3.5 h-3.5 inline mr-1.5 -mt-0.5" />
            Giờ đăng chuẩn &amp; Quy tắc Kênh
          </button>
          <button
            onClick={() => setTab("notes")}
            className={`px-3 py-1.5 text-xs font-semibold border-b-2 transition ${
              tab === "notes"
                ? "border-amber-500 text-amber-500"
                : "border-transparent text-ink-muted hover:text-ink"
            }`}
          >
            <StickyNote className="w-3.5 h-3.5 inline mr-1.5 -mt-0.5" />
            Ghi chú nóng của tôi (Hot Notes)
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {tab === "schedule" ? (
            <>
              {/* Alert: Cấp 0 Shorts rule & 11-15h rule */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3.5 text-xs space-y-1.5">
                  <div className="font-bold text-amber-400 flex items-center gap-1.5">
                    <ShieldAlert className="w-4 h-4" />
                    Quy tắc Shorts Chuẩn (@VeKhoaHoc × Cấp 0)
                  </div>
                  <p className="text-ink/90 leading-relaxed">
                    <strong>KHÔNG đăng Shorts ngắn 30–50s lệch ngách</strong> (gây loãng tệp Video dài).
                    Với <strong>Daily Why</strong>: đăng <strong>Shorts 2–3 phút trọn 1 case</strong> khóa cứng
                    100% cùng cụm chủ đề (Rubik/Cờ), lên sau Video dài <strong>24–48h</strong>, gắn{" "}
                    <strong>Related Video</strong> + bật <code>Global 15</code> &amp; Auto-Dubbing!
                  </p>
                </div>

                <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3.5 text-xs space-y-1.5">
                  <div className="font-bold text-emerald-400 flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4" />
                    Checklist Vàng trước khi Upload
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-ink/90">
                    <li>Upload &amp; Hẹn giờ <strong>sớm trước 11–15 tiếng</strong> để YouTube kịp phân phối.</li>
                    <li>Chữ Thumbnail <strong>to &gt;40% ảnh</strong>, chừa lề trên + trống góc dưới phải.</li>
                    <li>Tỷ lệ hình: <strong>60–70% ảnh AI + 30–40% thẻ số liệu / Remotion</strong>.</li>
                    <li>Đánh theo <strong>Cụm 10 video/tuyến</strong> + bật Auto-Dubbing &amp; <code>global_15</code>.</li>
                  </ul>
                </div>
              </div>

              {/* Channel Schedule Table */}
              <div className="rounded-xl border border-hairline overflow-hidden">
                <table className="w-full text-left text-xs">
                  <thead className="bg-paper/80 text-ink-muted uppercase text-[10px]">
                    <tr>
                      <th className="px-3 py-2.5">Kênh &amp; Thị trường</th>
                      <th className="px-3 py-2.5">Giờ Công Khai (VN)</th>
                      <th className="px-3 py-2.5">Khung Upload Sớm (11–15h)</th>
                      <th className="px-3 py-2.5">Giọng &amp; Ghi chú</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline">
                    {CHANNEL_SCHEDULE_ROWS.map((row) => (
                      <tr key={row.channel} className="hover:bg-paper/40">
                        <td className="px-3 py-2.5 align-top">
                          <div className="font-semibold text-ink">{row.channel}</div>
                          <div className="text-[11px] text-ink-muted">{row.market}</div>
                        </td>
                        <td className="px-3 py-2.5 align-top font-semibold text-amber-400 whitespace-nowrap">
                          {row.publishVn}
                        </td>
                        <td className="px-3 py-2.5 align-top text-emerald-400/90">
                          {row.uploadEarly}
                        </td>
                        <td className="px-3 py-2.5 align-top">
                          <div className="text-[11px] font-mono text-sky-400">{row.voice}</div>
                          <div className="text-[11px] text-ink-muted mt-0.5">{row.notes}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="space-y-3">
              <p className="text-xs text-ink-muted">
                Ghi chú nhanh lịch làm việc, ý tưởng cụm video, việc cần kiểm tra cho từng kênh (tự động lưu trong{" "}
                <code>studio_settings.json</code>):
              </p>
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={13}
                placeholder={
                  "- Daily Why (19:00 VN): Đang đẩy cụm Cờ (068–072) & Rubik (056, 073)...\n" +
                  "- History Unpacked (05:00 VN): 5 tập sinh tồn (057, 063–066) chờ tạo ảnh Flow...\n" +
                  "- Chronicles of Empires (05:00 VN): Bật global_15 + Auto-Dubbing..."
                }
                className="w-full rounded-xl border border-hairline bg-paper p-3.5 text-xs font-mono text-ink focus:outline-none focus:ring-2 focus:ring-amber-500/50"
              />
              <div className="flex items-center justify-between">
                <span className="text-[11px] text-ink-muted">
                  {savedAt ? `Đã lưu lúc ${savedAt}` : "Bấm Lưu để ghi nhớ vĩnh viễn"}
                </span>
                <button
                  onClick={handleSave}
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 hover:bg-amber-600 text-black font-semibold px-4 py-1.5 text-xs transition disabled:opacity-50"
                >
                  <Save className="w-3.5 h-3.5" />
                  {saving ? "Đang lưu..." : "Lưu Hot Note"}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
