# Studio Render Video AI

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Node.js](https://img.shields.io/badge/Node.js-20%2B-339933?logo=node.js&logoColor=white)](https://nodejs.org/)
[![React](https://img.shields.io/badge/React-18%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Windows](https://img.shields.io/badge/Desktop-Windows%20.exe%20(WebView2)-0078D6?logo=windows&logoColor=white)](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)

**Studio Render Video AI** là phần mềm desktop Windows độc lập (All-in-One) giúp tự động hóa trọn bộ quy trình sản xuất video YouTube giáo dục hoạt hình doodle 2D theo **9 giai đoạn kiểu GitHub Actions** — hỗ trợ cả **Tiếng Anh (EN)** và **Tiếng Việt (VI)** riêng cho từng dự án.

> **Extension đồng hành bắt buộc cho Giai đoạn 6 (Tạo & tải ảnh hàng loạt trên Google Flow):**  
> 👉 **[Bulk Image for Google Flow (h2dev_flow)](https://github.com/Thanhphuc1230/Bulk-image-for-google-flow)** *(tự động tải sẵn vào thư mục `extension\` khi chạy `setup_and_run.bat`)*

---

## Chạy nhanh trên máy mới / Quán Net (All-in-One)

### Cách 1: Clone repo & chạy 1-Click All-in-One (Khuyên dùng)

Mở **PowerShell** hoặc **CMD** tại ổ đĩa muốn lưu (ví dụ ổ `D:\`), gõ:

```powershell
git clone https://github.com/Thanhphuc1230/history-unpacked-studio.git
cd history-unpacked-studio
.\setup_and_run.bat
```

File `setup_and_run.bat` sẽ **tự động làm hết mọi thứ từ A–Z**:
1. Kiểm tra & tự cài **Python 3.12**, **Node.js LTS**, **FFmpeg** qua `winget` (nếu máy chưa có).
2. Tự tạo môi trường ảo `.venv` và cài toàn bộ thư viện trong `requirements.txt`.
3. Tự build giao diện Web (`frontend/dist`).
4. Tự tải sẵn Extension **[Bulk-image-for-google-flow](https://github.com/Thanhphuc1230/Bulk-image-for-google-flow)** vào thư mục `extension\`.
5. Tự động mở ngay **Studio Render Video AI**.

### Cách 2: Mang USB ra Quán Net (Mở chạy trong 3 giây, không cần cài Python/Node)

Nếu bạn đã build sẵn bản đóng gói tại máy nhà bằng `build_exe.bat`:
1. Copy thư mục `dist\StudioRenderVideoAI\` và thư mục Extension `Bulk-image-for-google-flow` vào USB.
2. Ra quán net, nếu máy chưa có FFmpeg thì mở PowerShell chạy đúng 1 lệnh:
   ```powershell
   winget install -e --id Gyan.FFmpeg
   ```
3. Mở thẳng **`StudioRenderVideoAI.exe`** là chạy được ngay (nhớ nhập Gemini API Key trong tab **Cài đặt**).

---

## Cài đặt thủ công các công cụ (Nếu máy Net tắt `winget`)

Nếu máy bạn không có `winget`, chỉ cần tải & cài 4 phần mềm miễn phí sau (nhớ tích **Add to PATH** khi cài Python):

| Công cụ | Yêu cầu | Link tải chính thức |
|---|---|---|
| **Python** | 3.11 – 3.14 *(tích "Add python.exe to PATH")* | https://www.python.org/downloads/ |
| **Node.js** | v20 LTS trở lên | https://nodejs.org/ |
| **FFmpeg** | Bản `full_build` (thêm thư mục `bin\` vào PATH) | https://www.gyan.dev/ffmpeg/builds/ |
| **Git** | Bản Windows 64-bit | https://git-scm.com/downloads/win |

Sau khi cài xong, chạy lại `.\setup_and_run.bat` là hoàn tất.

---

## Cài & Dùng Extension Google Flow (Chạy song song nhiều dự án)

1. Link kho mã nguồn Extension: **[https://github.com/Thanhphuc1230/Bulk-image-for-google-flow](https://github.com/Thanhphuc1230/Bulk-image-for-google-flow)**  
   *(Nếu bạn đã chạy `setup_and_run.bat`, extension đã nằm sẵn trong thư mục `extension\` ngay trong repo này.)*
2. Mở **Chrome** hoặc **Microsoft Edge** → vào `chrome://extensions` (hoặc `edge://extensions`).
3. Bật **Chế độ dành cho nhà phát triển (Developer mode)** góc trên phải → bấm **Tải tiện ích đã giải nén (Load unpacked)** → chọn thư mục `extension\`.
4. Mở trang **Google Flow** → mở Side Panel của extension **Bulk Image for Google Flow**:
   - **QUAN TRỌNG:** Tại ô nhập prompt dưới cùng của Google Flow, **TẮT nút gạt hình ngôi sao ✨ (Chế độ Tác nhân / Agent Mode)** để Flow hiện chế độ tạo **Hình ảnh (Nano Banana 2.1 · 16:9 · x1)**.
   - Kéo thả file `projects\<tên-dự-án>\src\image_prompts_<tên-dự-án>.txt` vào extension.
   - Bấm nút **Copy** tên thư mục trong Studio rồi dán vào ô **"Thư mục con (trong Downloads)"** trên extension → bấm **Bắt đầu**.
5. **Mẹo chạy song song 2–4 dự án cùng lúc ở máy mạnh / quán net:**
   - Mở **nhiều Chrome Profile riêng biệt** (hoặc 1 bên **Chrome** + 1 bên **Edge**), cài extension vào từng Profile và đăng nhập mỗi Profile 1 tài khoản Google khác nhau.
   - Mỗi cửa sổ chạy 1 dự án riêng (`Downloads\<project_1>`, `Downloads\<project_2>`), Studio sẽ tự động nhận diện & đồng bộ riêng từng dự án không bị lẫn ảnh.

---

## Tính năng nổi bật

- **Quy trình 9 giai đoạn tự động hóa kiểu GitHub Actions:**
  ```mermaid
  flowchart LR
      S1["1. Topic"] --> S2["2. 2-Pass Script<br/>+ Gate 1 QA"]
      S2 --> S3["3. Voice Studio<br/>(EN / VI)"]
      S3 --> S4["4. Local Whisper<br/>+ SRT (Cached)"]
      S4 --> S5["5. Auto-Batch<br/>Prompts (x20)"]
      S5 --> S6["6. Google Flow<br/>Auto-Watcher"]
      S6 --> S7["7. Clean + Lint<br/>+ Build 1080p"]
      S7 --> S8["8. Auto Promo<br/>Short (9:16)"]
      S8 --> S9["9. YT Auditor<br/>+ SEO Pack"]
  ```
- **Hỗ trợ đa ngôn ngữ (Tiếng Anh & Tiếng Việt) riêng cho từng dự án:** Chọn ngôn ngữ (`EN` / `VI`), công cụ giọng đọc (`Dynamic Edge-TTS Pro`, `Gemini 3.8 Flash TTS`, hoặc `VieNeu v4`) và **Nghe thử** ngay lúc tạo dự án mới. Tự động phát hiện khi dán Master Prompt tiếng Việt.
- **2-Pass Witty Spoken Script Engine (Văn nói dí dỏm EN & VI):** Viết 100% văn nói tự nhiên (mở lạnh không sáo rỗng, bẻ lái hài hước *bait-and-switch*, tự chèn dấu `?`/`!`/`...` điều hướng nhịp đọc, và **tự động cân độ dài theo số phút trong tiêu đề** như *"trong 6 phút"* / *"in 6 minutes"*).
- **Expressive Dynamic Edge-TTS Pro (Nhấn nhá có hồn cho cả EN & VI):** Tự động tách dấu `...` để dừng nhịp hài `0.30s` rồi lật tông giọng ở vế punchline (`-5Hz` deadpan / `+6–7Hz` câu hỏi & cảm thán), micro-batch thông minh + `Semaphore(4)` chống lỗi rate-limit `1006`, EQ sáng giọng `3.2kHz`, và xuất `voice.edge_timings.json` giúp Stage 4 bỏ qua Whisper (`0.1s`, không lệch phụ đề).
- **Comedy Comic-Panel Image Prompts (Truyện tranh meme, không học thuật):** Chuyển lời thoại thành cảnh chơi chữ nghĩa đen hài hước trên nền sáng sạch, khóa nhất quán nhân vật & chữ IN HOA bản địa (100% tiếng Việt có dấu cho video VI, tiếng Anh cho video EN).
- **Local `faster-whisper` tối ưu tốc độ (`BatchedInferencePipeline`):** Chạy 100% cục bộ cho file voice ngoài Edge-TTS, giữ nguyên dấu tiếng Việt khi force-align, tự động tách slide tĩnh > 7.5 giây, và **chia sẻ cache `output.mp4.transcript.json`** sang Giai đoạn 7.
- **Build 1080p chuẩn YouTube chạy ngầm hoàn toàn (không nháy CMD):** Tự xóa watermark Gemini (`clean_watermarks.py`), kiểm tra Gate 2 (`check_images.py` + `build_video.py --lint`), render GPU (`h264_qsv` / `h264_nvenc` / `libx264`) chuẩn `1920x1080`, `bt709`, `-14 LUFS`, và tự cắt **Promo Short 9:16** (`short_promo.mp4`).
- **3 giao diện (Sáng / Tối / Theo hệ thống) & Song ngữ Việt/Anh**, kèm phím tắt tạo Shortcut Desktop (`build_exe.bat`).

---

## Đóng gói file `.exe` độc lập & Chạy Test

```powershell
# Đóng gói StudioRenderVideoAI.exe + tự tạo Shortcut ngoài Desktop
.\build_exe.bat

# Chạy bộ kiểm thử tự động (23 unit tests)
.\.venv\Scripts\python.exe -m pytest -v tests/test_studio.py
```

---

## Cấu trúc thư mục

```text
history-unpacked-studio/
├── setup_and_run.bat         # 1-Click All-in-One: tự cài môi trường + tải Extension + mở app
├── build_exe.bat             # Build React UI + đóng gói StudioRenderVideoAI.exe + tạo Shortcut Desktop
├── run_studio.bat            # Khởi chạy nhanh app
├── StudioRenderVideoAI.spec  # Cấu hình PyInstaller (đã nhúng sẵn faster_whisper VAD & certifi)
├── backend/                  # FastAPI + WebSocket server, 9-stage orchestrator & AI/TTS providers
├── engine/                   # Bộ render video & QA đóng gói sẵn (build_video.py, clean_watermarks.py, qa/)
├── frontend/                 # Giao diện React 18 + TypeScript + Vite + Tailwind CSS
├── data/                     # Master Prompt mặc định & danh sách chủ đề đã hoàn thành
├── extension/                # (Tự tải khi chạy setup_and_run.bat) Bulk-image-for-google-flow
├── projects/                 # Thư mục lưu các dự án video (tự động tạo, không đẩy lên Git)
└── tests/                    # Bộ test tự động pytest
```

> **Lưu ý bảo mật:** API Key và cài đặt cá nhân được lưu riêng tại `%APPDATA%\HistoryUnpackedStudio\studio_settings.json` (nằm ngoài repo, không bao giờ bị đẩy lên Git). Khi đổi sang máy mới / quán net, bạn chỉ cần mở tab **Cài đặt** và dán API Key của mình vào là dùng ngay.
