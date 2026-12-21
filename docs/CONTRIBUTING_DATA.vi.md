# Đóng góp dữ liệu huấn luyện (`.mofu` + ảnh)

[English](CONTRIBUTING_DATA.md) · [Quay lại README](../README.vi.md)

Mỗi file dự án `.mofu` đã chứa đầy đủ dữ liệu cho cả **dò khung (Detector)** lẫn **đọc chữ + furigana (OCR)** trong cùng một cấu trúc thống nhất — không cần tạo hay gửi 2 file riêng.

---

## Phần A: Dành cho người đóng góp

### 1. Chuẩn bị & bật Chế độ nhà phát triển
- Chỉ gửi những bộ/trang **bạn có quyền chia sẻ**.
- Mở **MoFu** → **Cài đặt → Chung → bật `Chế độ nhà phát triển`** → bấm **OK** (bấm dấu `?` ngay cạnh tiêu đề để xem tóm tắt nhanh).
  - Bật mục này trên bản `.exe`/`.zip` sẽ mở: **Thêm không đọc** và **Chỉnh khung** (nút đổi nhanh **SFX** / phím <kbd>S</kbd> đã mở cho mọi người dùng ngay trên từng dòng; còn phần xem mọi khung `Ctrl+D` kèm độ tin cậy và chỉnh siêu tham số vẫn chỉ mở khi chạy với `MOFU_DEV=1`).
- Nếu bấm chạy lại trang/chương (`F5`/`F6`) hoặc trả trang về bản gốc khi đang bật chế độ này, app sẽ cảnh báo lần đầu (có ô tick *Không hỏi lại*) để tránh ghi đè nhầm khung bạn đã sửa.

### 2. Rà soát và gán nhãn trên từng trang
1. Mở thư mục ảnh và chạy đọc tự động trước (`F5`/`F6`) cho nhanh (hoặc bỏ qua nếu muốn tự vẽ tay từ đầu).
2. Kiểm tra từng dòng ở cột phải:
   - Sửa chữ và furigana sai theo quy ước `漢字《かんじ》`, dùng `｜từ ghép《...》` khi một cách đọc trải dài qua nhiều chữ Hán.
   - Đưa đúng các tiếng động vẽ trên tranh sang nhóm **SFX** (kéo sang mục SFX, bấm nút **SFX** ngay trên dòng hoặc nhấn phím <kbd>S</kbd>).
   - Xoá khung rác/nhiễu.
3. Chỉnh khung và thêm khung sót:
   - **Khung bị lệch mép:** bấm chọn khung đó trên trang → bấm **Chỉnh khung** (hoặc phím <kbd>E</kbd>) ở cạnh dưới → kéo 4 cạnh, xoay 2D hoặc kéo 4 chấm góc 3D cho khít sát chữ → nhấn `Enter` để lưu (giữ nguyên chữ đã đọc).
   - **Chữ bị sót:** giữ `Shift` + kéo chuột khoanh vùng → chỉnh 2D/3D nếu cần → bấm **Đọc các khung đã chọn** (`Space`), hoặc bấm **Thêm không đọc** để lưu thẳng tọa độ khung rồi tự gõ chữ (nếu chỉ đóng góp nhãn khung bbox mà chưa gõ chữ thì để trống dòng).
4. **Lưu ý khi rà trang:**
   - Nếu trang nào bạn **đã kiểm đủ 100% khung** trên cả trang → dùng tốt cho cả bộ **Detector** lẫn bộ **OCR**.
   - Nếu trang nào bạn chỉ vẽ lẻ 1–2 khung (bỏ lại các chữ khác không khoanh) → vẫn dùng tốt để cắt mẫu **OCR** nhưng sẽ không đưa vào tập Detector toàn trang.

### 3. Đóng gói và gửi
1. Bấm **Lưu → Lưu dự án (`.mofu`)** — file `.mofu` nằm ngay cạnh thư mục ảnh.
2. Nén chung **thư mục ảnh + file `.mofu`** thành file `.zip`.
3. Gửi qua [GitHub Discussion #3](https://github.com/minh282906/MoFu/discussions/3) hoặc mở Issue kèm ghi chú ngắn (đã rà full trang hay chỉ rà một phần).

---

## Phần B: Quy trình xử lý phía maintainer (sau khi nhận `.zip`)

1. Giải nén thư mục vào máy rồi mở thẳng file `.mofu` đó bằng **MoFu** (đã bật *Chế độ nhà phát triển*).
2. **Duyệt lại trực quan trên trang:**
   - Trường `original` trong `.mofu` giữ lại kết quả máy đọc ban đầu, còn `hand: true` đánh dấu các khung do người dùng vẽ tay hoặc chỉnh sửa lại — giúp bạn đối chiếu nhanh chỗ máy yếu và kiểm tra chất lượng khung họ kẻ.
   - Sửa trực tiếp bằng **Chỉnh khung** hoặc sửa chữ nếu thấy sai rồi lưu lại.
   - Phân loại thư mục theo mức độ hoàn chỉnh (trang đã đủ hết khung vs trang chỉ có mẫu lẻ cho OCR).
3. **Chạy script tách ra 2 tập dữ liệu độc lập:**

```powershell
uv run python scripts/export_dataset.py <thư-mục-hoặc-file-mofu> -o dataset_out
```

*(Tuỳ chọn `--only-hand`: chỉ trích các khung có cờ `"hand": true` do người vẽ/chỉnh tay.)*

4. **Kết quả xuất ra trong `dataset_out/`:**
   - `detector/`:
     - `classes.txt` (`0 = text`, `1 = sfx`)
     - `images/` (ảnh gốc của từng trang)
     - `labels_bbox/` (chuẩn YOLO axis-aligned `<cls> <cx> <cy> <w> <h>`, gồm cả các khung chỉ kẻ bbox mà để trống chữ `s == ""`)
     - `labels_obb/` (chuẩn YOLO 4-point polygon `<cls> <x1> <y1> ... <x4> <y4>`, ưu tiên `quad` 3D/xoay nếu có)
   - `ocr/`:
     - `crops/` (mảnh ảnh cắt từng dòng; nếu dòng có `quad` 3D/xoay thì tự `warpPerspective` duỗi phẳng trước khi lưu)
     - `labels.jsonl` (chỉ gồm dòng có chữ `s != ""`, chứa `image`, `text_furi`, `text_plain`, `sfx`, `hand`, `manual`, `is_quad`, `page`, `mofu_version`)
   - `summary.json`: thống kê số project, trang, bbox, quad, crop OCR và khung tay.
