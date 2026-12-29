# Master Plan: Kênh Tiếng Tây Ban Nha — Ingeniería Oculta (@IngenieriaOcultaES)
## Chiến lược Scan YouTube Nhật (Yukkuri Kỹ Thuật, Cơ Khí & Lịch Sử) → Triển Khai Top 10 Video Tiếng Tây Ban Nha

---

## 1. Kết Quả Scan Thị Trường Nhật Bản (Empirical `yt-dlp` Scan — 71 Video Top)
Nguồn dữ liệu thô: `docs/jp_yukkuri_engineering_scan.json`

### Các kênh Yukkuri Nhật Bản dẫn đầu phân khúc Kỹ thuật, Cơ khí & Lịch sử:
| Kênh Nhật Bản | Video đột phá | Lượt xem thực tế | Thời lượng | Điểm ăn tiền |
|---|---|---:|---:|---|
| `闇世界のツーリスト【ゆっくり解説】` | 6 Kỹ thuật cổ đại hiện đại không tái tạo được | **2,099,274** | 23:29 | Nghịch lý cổ đại vs hiện đại |
| `るーいのゆっくり科学` | Bản chất thật sự của dòng điện là gì? | **1,634,204** | 14:28 | Giải thích cơ chế chậm rãi, trực quan |
| `【ゆっくり解説】9割が知らない雑学` | Chì — kim loại gây thảm họa môi trường lớn nhất lịch sử | **1,600,909** | 14:20 | Cú sốc khoa học lịch sử |
| `ゆっくり土建図鑑` | Con bu-lông ẩn trong cây cầu tự gãy sau 10 năm | **1,035,840** | 8:26 | Bí ẩn kỹ thuật cực đời thường nhưng rùng mình |
| `【ゆっくり解説】9割が知らない雑学` | Tại sao chỉ đèn LED xanh dương mới đoạt giải Nobel? | **676,777** | 15:04 | Câu chuyện kỹ thuật "bất khả thi" |
| `ゆっくり土建図鑑` | Bê tông La Mã cổ đại tự chữa lành sau 2.000 năm | **546,108** | 8:18 | Đối lập 2.000 năm vs 50 năm |
| `歴史雑記ヒストリカ` | Lịch sử tiến hóa của con ốc vít vĩ đại | **475,183** | 30:54 | Vật nhỏ bé thay đổi cả nền văn minh |
| `ゆっくり土建図鑑` | Bên trong tháp làm mát bê tông khổng lồ hoạt động ra sao? | **355,251** | 9:16 | Corte transversal — phá tan hiểu lầm phổ biến |
| `ゆっくり解説『不思議の雑学』` | Cỗ máy Antikythera — máy tính Hy Lạp 2.000 năm tuổi | **273,772** | 9:05 | Cơ khí cổ đại vượt thời đại |
| `航空工学館【航空技術ゆっくり解説】` | Tại sao cánh máy bay không gãy trong bão? | **235,486** | 12:43 | Cơ học kết cấu + con số uốn cong gây sốc |
| `ゆっくり情報科学ちゃんねる` | Nữ minh tinh Hollywood phát minh Wi-Fi từ ngư lôi | **207,878** | 41:14 | Cốt truyện lịch sử công nghệ cực cuốn |

---

## 2. Danh Sách 10 Video Top Đầu Triển Khai Cho Kênh Tây Ban Nha (`@IngenieriaOcultaES`)
- **Profile:** `ingenieria_oculta_es` (`data/ingenieria_oculta_es_master_prompt.md`)
- **Giọng đọc khóa cứng:** `es-ES-AlvaroNeural` (`edge_tts_pro`, documentary prosody)
- **Thời lượng video dài:** `>= 8:00` (`~8:30–10:15`, `1.480–1.720` từ tiếng Tây Ban Nha)
- **Short 3 phút (`short_mode="full_3m"`):** Cắt trọn vẹn đoạn mở đầu `0:00–2:45` (<176s) như một mini-documentary hoàn chỉnh đúng chủ đề video.
- **Tạo ảnh:** Cloudflare Workers AI (`FLUX.1-schnell`, pool `DTP15052001` + `xemphimnewhd@gmail.com`).

| STT | Slug Dự Án | Tiêu Đề Tiếng Tây Ban Nha (`<= 65` ký tự) | Text Thumbnail (2–4 từ) | Góc Short 3 Phút (`0:00–2:45`) |
|---:|---|---|---|---|
| 1 | `074-hormigon-romano-2000-anos` | `Por Qué el Hormigón Romano Dura 2.000 Años (Y el Nuestro 50)` | `2.000 AÑOS INTACTO` | Nghịch lý Panteón & cảng biển La Mã tự hàn gắn khi gặp nước biển |
| 2 | `075-perno-oculto-puentes-10-anos` | `El Perno Oculto en los Puentes Que Se Rompe a los 10 Años` | `FALLA EN 10 AÑOS` | Hiện tượng giòn hydro khiến bu-lông cường độ cao tự nổ sau nhiều năm |
| 3 | `076-computadora-griega-antikythera` | `La Computadora Griega de 2.000 Años Que No Debería Existir` | `NO DEBERÍA EXISTIR` | 30 bánh răng đồng cổ đại tính chính xác nhật thực & chu kỳ Olympic |
| 4 | `077-por-que-led-azul-gano-nobel` | `Por Qué Solo el LED Azul Ganó un Premio Nobel Imposible` | `EL LED IMPOSIBLE` | 30 năm bế tắc toàn cầu và kỹ sư Nhật Shuji Nakamura tự chế lò phản ứng |
| 5 | `078-6-tecnologias-antiguas-irreplicables` | `6 Tecnologías Antiguas Que Hoy No Podemos Replicar` | `IMPOSIBLE COPIAR` | Thép Damascus, lửa Hy Lạp & những công thức thất truyền thật sự |
| 6 | `079-por-que-alas-avion-no-se-rompen` | `Por Qué las Alas de un Avión NO Se Rompen en Tormentas` | `SE DOBLA 7 METROS` | Thử nghiệm uốn cánh 154% tải trọng cực hạn của Boeing 787 |
| 7 | `080-como-el-tornillo-cambio-ingenieria` | `Cómo un Simple Tornillo Cambió la Historia de la Ingeniería` | `CAMBIÓ EL MUNDO` | Từ trục vít Archimedes đến chuẩn ren Whitworth mở ra cách mạng công nghiệp |
| 8 | `081-metal-enveneno-mundo-100-anos` | `El Metal Que Envenenó al Mundo Entero Durante 100 Años` | `EL METAL MALDITO` | Xăng pha chì của Thomas Midgley và nhà khoa học Clair Patterson lật tẩy |
| 9 | `082-actriz-hollywood-invento-wifi` | `La Actriz de Hollywood Que Inventó el Wi-Fi Para Torpedos` | `DE TORPEDO A WI-FI` | Hedy Lamarr & hệ thống nhảy tần số chống nhiễu ngư lôi năm 1942 |
| 10 | `083-como-funciona-torre-enfriamiento` | `Cómo Funciona por Dentro una Torre de Enfriamiento Gigante` | `VACÍA POR DENTRO` | Bí mật tháp hyperboloid rỗng 90% không hề thải khói phóng xạ |

---

## 3. Tiêu Chuẩn Nghiệm Thu Bắt Buộc (Harness + 1,000-Viewer Gate)
1. **1,000-Viewer Focus Group (`audience_1000_report.json`):** Điểm `>= 82/100`, `click_intent_pct >= 68%` (tối thiểu 680/1.000 khán giả bấm xem nếu public).
2. **Script QA & Anti-AI:** `1.480–1.720` từ, tỷ lệ dấu `!` `<= 25%`, 0 lời chào sáo rỗng, 0 hardcoded duration.
3. **Visual-Audio Sync Harness (`check_sync_harness.py`):** Drift `<= 18s`, không nhảy ngược timestamp, `0` lỗi lint.
4. **Audio & Video Spec:** `1920x1080` `bt709` `-15.5..-13.5 LUFS`, thời lượng `>= 8:00`.
5. **Short 3 Phút (`short_promo.mp4`):** `1080x1920` 9:16, `120s–176s`, mở đầu từ `0.0s` câu hoàn chỉnh, phụ đề rõ không tràn viền, CTA tiếng Tây Ban Nha khớp giọng `es-ES-AlvaroNeural`.
