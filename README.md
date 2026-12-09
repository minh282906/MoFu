# MoFu (漫振)

Đọc chữ và **furigana** của manga tiếng Nhật ngay trên máy bạn: không cần tài khoản, không cần API key, không gửi ảnh đi đâu.

Bạn mở một thư mục chương, bấm đọc, và nhận được từng câu thoại theo đúng thứ tự, kèm furigana đúng chỗ (`漢字《かんじ》`), SFX ở mục riêng, rồi chỉnh tay ngay trên danh sách và xuất ra file `.txt`.

![MoFu đọc một chương](docs/media/MoFu-demo.gif)

Video đầy đủ hơn: [docs/media/MoFu-demo.mp4](docs/media/MoFu-demo.mp4)

---

## Dành cho ai

Người dịch, biên tập và học tiếng Nhật qua manga: cần chữ gốc đã gõ sẵn (kèm cách đọc) để dịch, tra từ hoặc đọc.

## Yêu cầu máy

| | Tối thiểu | Khuyên dùng |
|---|---|---|
| Hệ điều hành | Windows 10 hoặc 11, 64-bit | Windows 11 |
| Ổ đĩa | 2 GB trống | |
| Bộ nhớ (RAM + bộ nhớ ảo trống) | khoảng 2,5 GB khi chỉ đọc chữ, **khoảng 5,5 GB khi đọc cả furigana** | 8 GB trống trở lên |
| Card đồ hoạ | không bắt buộc | NVIDIA hoặc AMD rời, từ 4 GB VRAM |
| WebView2 | cần | Windows 10/11 thường **đã có sẵn** (xem mục dưới) |

**Vì sao cần WebView2?** Giao diện MoFu là một trang web, nên chương trình phải có sẵn một bộ máy trình duyệt bên trong để hiện nó. WebView2 là bộ máy đó của Microsoft (cùng lõi Chromium với Chrome), có sẵn trong Windows 10/11 mới. Nếu máy bạn thiếu, tải "Evergreen Runtime" tại <https://developer.microsoft.com/microsoft-edge/webview2/>.

## Tốc độ thực tế

Đo trên máy có RTX 3070 Laptop (8 GB), model đã nạp sẵn:

| Trường hợp | Tốc độ |
|---|---|
| Chương thử 18 trang (thoại bình thường) | khoảng **3 giây mỗi trang** |
| Cả một tập 200 trang, furigana dày | trung bình **6,3 giây mỗi trang**, tổng 20,8 phút, không lỗi |
| Trang đông chữ và nhiều furigana | 10 đến 30 giây |
| **Không có card đồ hoạ** (chỉ CPU, đo 8 trang) | trung bình khoảng **34 giây mỗi trang** |

Nếu máy chỉ có CPU và không cần furigana, tắt đọc furigana trong Cài đặt: ước tính còn khoảng 4 giây mỗi trang (số ước tính từ lần đo trước, chưa đo riêng trên máy không card).

## Cài đặt

Có hai cách, chọn một:

**Cách 1 - file nén (không cần cài):**
1. Giải nén `MoFu-0.1.0-win64.zip` vào một thư mục bất kỳ (đừng tách riêng thư mục `models`).
2. Chạy `MoFu.exe`.

**Cách 2 - trình cài đặt:** chạy `MoFu-Setup-0.1.0.exe`, làm theo hướng dẫn. Có thể cài cho riêng người dùng, không cần quyền quản trị.

Lần đầu mở, Windows có thể báo *"Windows protected your PC"* vì chương trình chưa được ký số. Bấm **More info** rồi **Run anyway**.

Mở xong, đợi vài giây để nạp model. Lần đọc furigana đầu tiên mất thêm khoảng 4 giây để nạp model furigana; model tự tắt sau 3 phút không dùng để trả lại bộ nhớ.

## Cách dùng

1. **Mở chương:** bấm *Mở thư mục chương* (`Ctrl+O`) hoặc **kéo thả** thư mục hoặc ảnh vào cửa sổ. Ảnh lẻ mở bằng `Ctrl+Shift+O`.
2. **Đọc:** `F5` đọc cả chương, `F6` đọc lại trang đang xem. Khi đang đọc cả chương, các nút chuyển trang bị khoá; xong thì app báo bằng âm thanh nếu cửa sổ không ở phía trước.
3. **Đọc thêm một vùng:** giữ `Shift` và kéo chuột quanh chữ app bỏ sót, rồi bấm *Đọc các khung đã chọn* hoặc `Enter`. `Esc` bỏ các khung chờ.
4. **Chỉnh tay:** mỗi dòng ứng với một khung chữ trên trang. Bấm khung hoặc bấm dòng để sửa ngay tại chỗ (dòng đang sửa hiện cả dấu `《》`).
   - `Enter` tách câu, `Backspace` ở đầu dòng gộp với dòng trên.
   - Kéo cột số để đổi thứ tự, `Ctrl+Delete` xoá dòng.
   - `Ctrl+Z` / `Ctrl+Y` hoàn tác và làm lại.
5. **SFX (tiếng động):** nằm ở mục riêng cuối danh sách, khung màu xanh lá. Có thể đóng hoặc mở, và bật hoặc tắt khi xuất.
6. **Lưu:** `Ctrl+S` ghi `<tên thư mục>.txt` ngay trong thư mục chương. Nếu mở ảnh lẻ từ nhiều thư mục thì app hỏi nơi lưu. Có thể xuất kèm hoặc không kèm furigana.

Các phím tắt khác: `Ctrl+G` lưới trang, `Ctrl+←/→` chuyển trang, `Ctrl+lăn chuột` đổi cỡ chữ danh sách, lăn chuột trên ảnh để zoom, `Ctrl+D` hiện hoặc ẩn khung, `Ctrl+T` đổi sáng/tối, `F11` toàn màn hình, `Ctrl+,` Cài đặt (phím tắt đổi được). Giao diện có tiếng Việt và tiếng Anh.

Định dạng furigana trong file: `漢字《かんじ》`; khi một cách đọc ứng với nhiều chữ liền nhau thì dùng `｜` để chỉ rõ chữ gốc, ví dụ `｜今世《こんせ》`.

## Độ chính xác (nói thật)

- **Khung chữ và chữ chính tiếng Nhật** (kể cả chữ viết tay) khá tốt, đo trên nhiều bộ truyện: bóng thoại gần như không sót.
- **Furigana:** trên chương thử 18 trang, đúng **129/134** cách đọc in sẵn, gắn sai 3. Trên 16 trang khác có furigana khó (cách đọc không theo chữ, chơi chữ): đúng 312/327, gắn sai 6. **Lưu ý:** hai bộ này là bộ dùng để chỉnh code, nên chưa phải con số cho truyện hoàn toàn mới. Trên truyện lạ nên coi là khoảng 9 phần 10.
- Chỉ đọc cách đọc furigana **thực sự được in**. App không tự đoán cách đọc cho chữ không có furigana.

## Hạn chế đã biết

- **Chữ tiêu đề cỡ rất lớn và chữ cách điệu** (bìa, tựa chương, chữ vỡ kính): hay bị bỏ sót, vỡ thành mảnh hoặc đọc sai, và thường không có furigana.
- **SFX cỡ lớn** đôi khi bị tách thành từng chữ; một số SFX nhỏ bị nhầm với nét vẽ.
- **Chữ nghiêng quá khoảng 30 độ** hoặc xoay hẳn: bộ đọc đọc sai.
- **Ảnh scan nhỏ** (khoảng dưới 900 px ngang): furigana đọc kém. Ảnh từ 1400 px trở lên tốt hơn rõ.
- Chữ mờ dày trên màn hình, diễn đàn, hoặc nhiều bình luận chồng nhau: có thể gộp hoặc sai thứ tự.
- Chỉ **tiếng Nhật** (dọc là chính, ngang có hỗ trợ). Tiếng Anh và tiếng Việt không được tối ưu.
- Khi đọc cả chương, thứ tự đọc dựa trên bố cục khung tranh; thỉnh thoảng sai ở trang có bố cục lạ.

## Quyền riêng tư

Mọi thứ chạy trên máy bạn. Chương trình không gửi ảnh, văn bản hay thống kê ra mạng. Cài đặt và danh sách chương gần đây nằm ở `%LOCALAPPDATA%\MoFu`.

## Gặp lỗi?

| Thông báo | Cách xử lý |
|---|---|
| *Thiếu file model* | Thư mục `models` phải nằm **cạnh** `MoFu.exe`. Giải nén lại nguyên cả thư mục. |
| *Máy chỉ còn ... GB bộ nhớ ảo* | Đóng bớt chương trình (trình duyệt nhiều tab ngốn nhiều nhất), hoặc tăng bộ nhớ ảo của Windows, hoặc tắt đọc furigana trong Cài đặt. |
| Không mở được, hiện hộp thoại báo DLL | Dùng đúng bản tải về (không chép lẻ file), rồi thử lại. Nếu vẫn lỗi, gửi ảnh chụp hộp thoại. |
| Cửa sổ trắng | Máy thiếu WebView2: cài theo mục *Yêu cầu máy*. |

## Chạy từ mã nguồn

Cần Python 3.11 và [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
uv run mofu
```

Model **không** nằm trong git (khoảng 1,5 GB). Đặt vào thư mục `models/`:

| File | Nguồn |
|---|---|
| `detector/manga-text.onnx` | `lordtrilink/manga-text-detector-v0` (YOLO), đã xuất sang ONNX |
| `ogkalu/detector.onnx` (+ `config.json`, `preprocessor_config.json`) | `ogkalu/comic-text-and-bubble-detector` |
| `hayai-onnx/` (`hayai_*_int8.onnx`, `tokenizer.json`, ...) | `JustANormalTinkerer/hayai-ocr-v2.7-supernova-onnx` |
| `paddleocr-vl-manga/*-Q4_K_M.gguf` và `*-mmproj-Q8.gguf` | `rroke/PaddleOCR-VL-1.8-manga-ft-GGUF` (bản gốc `sorryhyun/paddleocr-vl-1.8-manga-ft`) |
| `llama/` (`llama-server.exe` và các `.dll`) | llama.cpp, bản Windows Vulkan |

Đóng gói thành `.exe`:

```powershell
uv run --with pyinstaller python -m PyInstaller MoFu.spec --noconfirm
uv run python installer/bundle_models.py
uv run python installer/make_zip.py 0.1.0
```

Trình cài đặt dùng [Inno Setup](https://jrsoftware.org/isinfo.php): `ISCC /DMyAppVersion=0.1.0 installer\MoFu.iss`.

Kiểm thử: `uv run python -m unittest tests.test_mofu`.

## Giấy phép và ghi công

Mã nguồn của dự án theo giấy phép trong file `LICENSE`. **Model có giấy phép riêng**, trong đó:

- Model dò khung chữ chính (YOLO, `lordtrilink`) theo **CC BY-NC-SA 4.0**: chỉ dùng phi thương mại.
- `hayai-ocr` (Apache-2.0), `ogkalu/comic-text-and-bubble-detector` (Apache-2.0), PaddleOCR-VL manga fine-tune của `sorryhyun` (Apache-2.0), llama.cpp (MIT).
- Bảng cách đọc chữ Hán lấy từ KANJIDIC2 (CC BY-SA 4.0).

Cảm ơn các tác giả những model trên: MoFu chỉ ghép chúng lại và thêm phần gắn furigana, bố cục và giao diện. Bản đầu của dự án phát triển từ [ObyG](https://github.com/HunderBlade/ObyG) (README cũ ở `docs/ObyG-README.md`).
