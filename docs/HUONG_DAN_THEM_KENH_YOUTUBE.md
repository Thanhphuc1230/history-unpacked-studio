# Hướng Dẫn Thêm Gmail & Kênh YouTube Mới (Upload Tự Động)

Tài liệu này hướng dẫn cách kết nối thêm **kênh YouTube mới** vào **Studio Render Video AI** để tự động upload Video gốc, Short, phụ đề `.srt`, bình luận ghim và hẹn giờ vàng (`19:00` VN / `05:00` sáng cho kênh Mỹ).

---

## Cách 1: Dùng chung Google Cloud Project cũ *(Nhanh nhất — Khuyên dùng)*

> Không tốn tiền. Chỉ cần thêm Gmail mới vào danh sách **Test users** để tránh lỗi `403: access_denied`.

### Bước 1: Thêm Gmail mới vào `Test users`
1. Mở [Google Cloud Console → Audience](https://console.cloud.google.com/auth/audience) bằng tài khoản đã tạo OAuth trước đó.
2. Kéo xuống mục **Test users** → bấm **+ Add users**.
3. Nhập địa chỉ **Gmail mới** quản lý kênh YouTube cần thêm → bấm **Save**.

### Bước 2: Thêm & kết nối trong Studio Render Video AI
1. Mở **Studio Render Video AI** → vào **Settings → Kênh YouTube**.
2. Tại mục **Thêm kênh YouTube mới**, nhập:
   - **Tên kênh:** Đặt tên dễ nhận diện (vd: `Kênh Mèo (VI)`, `Daily Why`, `History Unpacked`).
   - **Client ID & Client Secret:** Lấy tại [Google Cloud → Clients](https://console.cloud.google.com/auth/clients) → bấm vào Desktop client (vd: `StudioRenderYT`).
     - **Nếu Client secret cũ bị ẩn (`****TBHA`):** Bấm **`+ Add secret`** ngay dưới `Status: Enabled` để tạo secret mới và copy *(KHÔNG xóa secret cũ để các kênh cũ vẫn chạy bình thường)*.
     - Hoặc mở `C:\Users\Dell\AppData\Roaming\HistoryUnpackedStudio\studio_settings.json` (mục `youtube_channels`) để copy lại cặp `client_id` / `client_secret` đang dùng. *(Không chia sẻ hoặc commit 2 mã này lên Git.)*
3. Bấm **Lưu & Kết nối ngay**.
4. Trình duyệt mở trang đăng nhập Google:
   - Chọn đúng **Gmail mới**.
   - Nếu thấy cảnh báo *"Google hasn't verified this app"* → bấm **Tiếp tục (Continue)**.
   - Nếu Gmail có nhiều kênh / Brand Account → chọn **đúng kênh YouTube** muốn kết nối → bấm **Cho phép (Allow)**.
5. Quay lại app thấy trạng thái **Đã kết nối** là hoàn tất.

---

## Cách 2: Tạo Google Cloud Project riêng cho Gmail mới *(Khi muốn tách quota API hoàn toàn)*

1. Đăng nhập **Gmail mới** vào [Google Cloud Console](https://console.cloud.google.com/) → **Create Project**.
2. Vào **APIs & Services → Library** → tìm **YouTube Data API v3** → bấm **Enable**.
3. Vào **Google Auth platform / OAuth consent screen**:
   - Chọn **External** → điền tên app & email liên hệ → lưu lại.
   - Vào mục **Audience → Test users** → thêm chính **Gmail mới** đó.
4. Vào **Clients / Credentials → Create Credentials → OAuth client ID**:
   - **Application type:** Chọn **Desktop app** → bấm **Create**.
   - Copy **Client ID** và **Client Secret** vừa tạo.
5. Quay lại **Bước 2 của Cách 1** để dán vào **Studio Render Video AI** và bấm **Lưu & Kết nối ngay**.

---

## Cách sử dụng khi upload video
1. Mở dự án cần đăng → kéo xuống khung **Upload YouTube**.
2. Chọn đúng **Tên kênh** mới trong dropdown.
3. Chọn chế độ **Hẹn giờ đăng** (app tự gợi ý giờ vàng theo ngôn ngữ dự án):
   - **Video Tiếng Việt (`vi`):** `19:00` (giờ VN)
   - **Video Tiếng Anh (`en`):** `05:00` sáng (giờ VN, ~`17:00 EST` Mỹ)
4. Chọn **Video gốc / Short / Cả hai**, tick **Bình luận đầu**, rồi bấm **Upload**.

---

## Xử lý lỗi thường gặp

| Lỗi | Nguyên nhân | Cách khắc phục |
|---|---|---|
| `Error 400: That's an error / malformed` | Copy link đã chuyển hướng (`.../signin/oauth/delegation?authuser=0&part=...`) dán sang profile trình duyệt khác | Không copy link `/delegation`. Bấm **Kết nối lại** → ngay ở tab Cốc Cốc gốc vừa mở bấm **"Sử dụng một tài khoản khác"** rồi đăng nhập mail kênh mới (hoặc copy đúng link đầu tiên `https://accounts.google.com/o/oauth2/v2/auth?...` trước khi nó redirect sang `/delegation` rồi dán vào profile riêng) |
| `Error 403: access_denied` | Gmail mới chưa được thêm vào `Test users` | Làm lại **Bước 1 (Cách 1)** rồi bấm kết nối lại |
| Mở nhầm trình duyệt / sai mail | Trình duyệt mặc định đang đăng nhập mail khác | Chỉnh trình duyệt ưu tiên trong **Settings → Chung** (vd: Cốc Cốc) hoặc đăng nhập sẵn đúng Gmail |
| `invalid_grant` / hết hạn token | Token OAuth cũ bị thu hồi hoặc app ở chế độ Testing quá 7 ngày | Vào **Settings → Kênh YouTube** → bấm **Ngắt kết nối / Kết nối lại** |
| Upload thành công nhưng sai kênh | Chọn nhầm Brand Account lúc cấp quyền | Kết nối lại và chọn đúng tên kênh ở màn hình chọn tài khoản Google |

---

## Ghi chú về Google Sheets (`YTB Calendar`)
- Nếu bạn tạo thêm **1 kênh mới hoàn toàn** ngoài các kênh đã cấu hình (`Daily Why`, `History Unpacked`, `Phim 3D`, `Kênh Mèo`), hãy cập nhật thêm tên kênh vào `CHANNELS` trong `backend/services/sheets_sync.py` để app tự tạo tab riêng và thống kê lên `Dashboard`.
