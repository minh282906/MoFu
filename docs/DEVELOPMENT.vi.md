# MoFu: cho người lập trình

[Về README](../README.vi.md)

## Chạy từ mã nguồn

Cần **Python `>= 3.11`** và [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
uv run mofu
```

**Chế độ nhà phát triển** (tuỳ chọn — bật trong **Cài đặt → Chung → Chế độ nhà phát triển** để dùng bộ công cụ gán nhãn ngay trên app, hoặc chạy với `MOFU_DEV="1"` khi cần xem mọi khung ứng viên, chỉnh siêu tham số bộ dò và nút debug `askAI` online):

- Trong app (**Settings → Chế độ nhà phát triển**): bổ sung nút **Thêm không đọc** trên thanh khung khoanh (lưu thẳng `box`/`quad` gắn cờ `"hand": true`), **Chỉnh khung** (kéo sửa khung 2D/3D giữ nguyên chữ), nút chuyển nhanh **SFX**, và cảnh báo trước khi chạy lại/đặt lại đè lên khung đã sửa.
- Chạy kèm `MOFU_DEV="1"`: mở thêm nút `Ctrl+D` (soi mọi khung ứng viên của bộ dò kèm độ tin cậy), tab **Cài đặt → Dò khung** (ngưỡng `conf` / `iou` / `imgsz` / `tighten`), và nút debug `askAI` online.
- Tách sạch file `.mofu` + ảnh đóng góp thành 2 tập `detector/` (`labels_bbox` + `labels_obb`) và `ocr/` (mảnh crop đã duỗi thẳng + `labels.jsonl` gồm furigana & chữ thuần; xem thêm [CONTRIBUTING_DATA.vi.md](CONTRIBUTING_DATA.vi.md)) bằng lệnh:

```powershell
uv run python scripts/export_dataset.py <thư-mục-hoặc-file-mofu> -o dataset_out
```

Chạy kèm `MOFU_DEV="1"` để mở thêm tab tinh chỉnh siêu tham số **Cài đặt → Dò khung** và `askAI` online:

```powershell
$env:MOFU_DEV="1"; uv run mofu
```

Khi muốn tắt đi trong cùng cửa sổ PowerShell, hãy xoá biến môi trường thay vì gán `0`:

```powershell
Remove-Item Env:MOFU_DEV -ErrorAction SilentlyContinue; uv run mofu
```

Model **không** nằm trong git. Đặt vào thư mục `models/`:

| File | Nguồn |
|---|---|
| `detector/hayai-yolo26l-seg.onnx` | `JustANormalTinkerer/hayai-yolo26l-segmentation` (ONNX 4 lớp ở 1280 px, AGPL-3.0) |
| `ppocrv5/det.onnx` | `PaddlePaddle/PP-OCRv5_server_det` (Apache-2.0; dùng cho cột siêu dài, dự phòng khi lặp/rác và SFX màu) |
| `ogkalu/detector.onnx` (+ `config.json`, `preprocessor_config.json`) | `ogkalu/comic-text-and-bubble-detector` |
| `hayai-onnx/` (`hayai_*_int8.onnx`, `tokenizer.json`, ...) | `JustANormalTinkerer/hayai-ocr-v2.7-supernova-onnx` |
| `paddleocr-vl-manga/*-Q4_K_M.gguf` và `*-mmproj-Q8.gguf` | chép từ thư mục `models` của bản MoFu đã phát hành. MoFu tự chuyển sang GGUF và nén từ bản gốc `sorryhyun/paddleocr-vl-1.8-manga-ft` (bản `v1-preview`) |
| `llama/` (`llama-server.exe` và các `.dll`) | llama.cpp, bản Windows Vulkan |

> *Lịch sử:* các bản `0.1.x` dùng `detector/manga-text.onnx` (`lordtrilink/manga-text-detector-v0`, xuất bằng `tools/export_detector.py`). Từ `0.2.0`, model này được thay bằng `hayai-yolo26l-seg.onnx` + `ppocrv5/det.onnx`; `installer/MoFu.iss` tự xoá file cũ qua `[InstallDelete]`.

Đóng gói:

```powershell
uv run --with pyinstaller python -m PyInstaller MoFu.spec --noconfirm
uv run python installer/bundle_models.py          # chép bản thử vào dist/MoFu/models
uv run python installer/pack_models.py            # tạo dist/model_packs/ (2 zip base + furi + SHA256SUMS.txt)
uv run python installer/make_zip.py 0.2.6         # zip nhẹ không kèm models/
# trình cài đặt & gói cập nhật (đều không kèm models/):
# ISCC /DMyAppVersion=0.2.6 installer\MoFu.iss
# ISCC /DUpdateOnly /DMyAppVersion=0.2.6 installer\MoFu.iss
```

Bản đóng gói ưu tiên dùng `models\` cạnh `MoFu.exe` nếu đã có model sẵn (tương thích ngược với `0.1.x`/`0.2.x` và cài offline thủ công), còn lại sẽ tải về `%LOCALAPPDATA%\MoFu\models`. Có thể đổi URL nguồn tải bằng biến môi trường `MOFU_MODELS_URL` (khi thử nghiệm trên máy). `bundle_models.py` chép đúng các model cần và thay bộ thư viện C++ cũ đi kèm Python 3.11 bằng bản mới của Windows (bản cũ làm `onnxruntime` sập). Trình cài đặt dùng [Inno Setup](https://jrsoftware.org/isinfo.php).

Kiểm thử: `uv run python -m unittest discover -s tests`.

## Cấu trúc thư mục

```
src/mofu/            MoFu
  app.py               cửa sổ pywebview + Api cho trang web
  core/
    local_ocr.py       đường ống: dò khung → bố cục → đọc chữ → furigana
    boxes.py           khung nào là chữ, cách cắt, thứ tự đọc
    reading_checks.py  loại chữ đọc bị lặp hoặc bịa
    detector_io.py, hardware.py  đầu vào/ra bộ dò khung; bộ nhớ và card đồ hoạ
    detectors.py       YOLO / ogkalu, co khung, tách cột chấm, gộp SFX
    hayai_onnx.py      bộ đọc chữ (ONNX)
    furi_model.py      model furigana qua llama-server
    ruby.py            ghép furigana toàn cục
    panels.py, markup.py, images.py, library.py
  web/                 index.html, style.css, *.js (app.js loads last), furigana.js, readings.js
installer/           spec, script đóng gói, trình cài đặt
tools/               export_detector.py (YOLO .pt -> ONNX)
benchmarks/rotation/ bộ đo chữ xoay/phối cảnh tổng hợp
tests/
docs/                trang chi tiết này, video demo
```
