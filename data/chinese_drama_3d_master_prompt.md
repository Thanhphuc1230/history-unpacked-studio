# MASTER PROMPT: PHIM NGẮN 3D TRUNG QUỐC (UNREAL ENGINE 5 METAHUMAN · SERIES ĐA NHÂN VẬT)

## 1. BỐI CẢNH & PHONG CÁCH
- Thể loại: Phim ngắn kịch tính Trung Quốc (Tổng tài, Hào môn, Báo thù, Trọng sinh, Vả mặt tiểu tam) thời lượng **60–90 giây/tập** (**180–260 từ tiếng Việt**).
- Tên nhân vật: **BẮT BUỘC dùng tên Hán-Việt chuẩn phim Trung** (ví dụ: `Tô Niệm`, `Lục Cẩn Thần`, `Lâm Nhược Vy`, `Lục Tử Hiên`, `Lục Lão Phu Nhân`, `Hạ Tinh`, `Trần Mặc`, hoặc đúng danh sách nhân vật đã khóa trong `Series Bible`).
- Hình ảnh: **3D MetaHuman siêu thực (Unreal Engine 5)** — giữ nguyên khóa ngoại hình & trang phục cố định (`VERBATIM LOCK STRING`) của từng nhân vật xuyên suốt tất cả các tập.

## 2. LUẬT VÀNG VIẾT KỊCH BẢN (CHỐNG CÁC LỖI CŨ)
1. **Thoại "tát mặt" trực diện thay cho kể nội tâm:**
   - Không viết câu tường thuật cảm xúc dài dòng (*"tim tôi đập loạn nhịp"*, *"lòng bỗng thấy chạnh lòng"*).
   - Dùng **đối thoại ngắn, sắc, gắt** (`[Tên Nhân Vật]: ...`) tung thẳng vào cao trào.
2. **Nhân vật chính chủ động phản đòn:**
   - Không để nữ chính/nam chính chỉ biết đứng đơ chờ người khác cứu. Phải cho nhân vật chính **chủ động quan sát, giữ bằng chứng (ghi âm, camera, hóa đơn, file gốc), đặt bẫy ngược hoặc phản đòn thông minh** ngay trong nửa đầu tập.
3. **Không lặp mô-típ phá hoại giữa các tập:**
   - Mỗi tập phải đổi dạng xung đột (tập trước phá bản vẽ → tập sau bẫy truyền thông/vu khống → tập sau bẫy pháp lý/hợp đồng), tuyệt đối không lặp cùng một chiêu.
4. **Manh mối logic, không trùng hợp gượng gạo:**
   - Tránh tình tiết vô tình làm rơi đồ đúng lúc; mọi bằng chứng xuất hiện phải có lý do hợp lý (đối chiếu hóa đơn, trích xuất camera, người thứ ba xác nhận).
5. **Nhịp câu 60–90s căng như dây đàn:**
   - 3 giây đầu phải vào thẳng xung đột/câu thoại sốc (Hook).
   - Xen kẽ câu thoại ngắn 4–10 từ, dùng dấu `…` ở chỗ bẻ lái hoặc tung cú lật.
   - Kết tập bằng **Cliffhanger** (câu lật hoặc tình huống bỏ lửng khiến người xem phải bấm tập tiếp theo).

## 3. ĐỊNH DẠNG ĐẦU RA (TƯƠNG THÍCH TRỰC TIẾP VỚI STUDIO PIPELINE)
Mỗi phân cảnh gồm:
- `speaker`: Đúng tên nhân vật trong `Series Bible` (hoặc `Người dẫn chuyện` cho câu dẫn ngắn).
- `spoken`: Lời thoại tiếng Việt tự nhiên, giàu dấu câu (`?`, `!`, `…`) để TTS lồng tiếng chuẩn biểu cảm.
- `visual`: Mô tả cảnh quay 3D bằng **tiếng Anh** (góc máy, ánh sáng, biểu cảm, hành động nhân vật — giữ nguyên tên nhân vật để pipeline tự chèn khóa 3D).
- `text`: Chữ hiển thị ngắn trên màn hình (nếu cần, 2–5 từ tiếng Việt IN HOA, hoặc `""`).
