# MoFu (<ruby>漫<rt>も</rt>振<rt>ふ</rt></ruby>)

**[English](README.md)** · Tiếng Việt

Đọc chữ và **furigana** của manga tiếng Nhật ngay trên máy: không tài khoản, không API key, hoàn toàn offline. Mở một thư mục chương, bấm đọc, nhận từng câu thoại theo đúng thứ tự kèm furigana đúng chỗ (`漢字《かんじ》`), SFX ở mục riêng, rồi chỉnh tay ngay trên danh sách và xuất ra `.txt`.

https://github.com/user-attachments/assets/e0b925af-feb0-495d-aed5-34adb2aae1dc

> **Trạng thái:** bản thử nghiệm `0.2.8`. Cải thiện đọc đoạn văn ngang nhiều dòng và mục lục (không còn cụt chữ hay đọc lặp, tự xuống dòng sau tiêu đề và trước các dòng đầu mục), gom đủ tên/tiêu đề in đậm phía trên phần mô tả, tách riêng 2 cột chữ dọc đứng tách rời, và đổi `Shift+Enter` trong ô thoại thành xuống dòng mềm (`96,74%` furigana trên `227` trang; bộ nghiệm thu kín `gold_v2` `78` trang truyện đạt **`97,94%` thứ tự đọc, `93,44%` free-text, `85,06%` vị trí SFX, `78,57%` chữ SFX**, `0` lỗi). Dùng chung bộ model [`models-v1`](https://github.com/minh282906/MoFu/releases/tag/models-v1). Xem [Hạn chế](#hạn-chế-đã-biết) và [Đo đạc](docs/MEASUREMENTS.vi.md).
>
> **Cần góp sức:** một model local nhỏ đọc chữ Nhật kèm luôn furigana. [Xem lý do và cách tham gia](https://github.com/minh282906/MoFu/discussions/3).

## Cài đặt

| | Tối thiểu | Khuyên dùng |
|---|---|---|
| Hệ điều hành | Windows 10 hoặc 11, 64-bit | Windows 11 |
| Ổ đĩa | 2 GB trống | |
| Bộ nhớ (RAM + bộ nhớ ảo trống) | khoảng 2,5 GB khi chỉ đọc chữ; **khoảng 5,5 GB khi đọc cả furigana** | 8 GB trống trở lên |
| Card đồ hoạ | không bắt buộc | NVIDIA/AMD rời, từ 4 GB VRAM |

Không có card đồ hoạ thì app vẫn chạy, nhưng đọc kèm furigana sẽ chậm (khoảng 20 giây mỗi trang, so với 3 giây khi có card).

**Cách 1 - file nén (không cần cài):** giải nén [`MoFu-0.2.8-win64.zip`](https://github.com/minh282906/MoFu/releases/download/v0.2.8/MoFu-0.2.8-win64.zip) (khoảng 120 MB) vào một thư mục rồi chạy `MoFu.exe`.

**Cách 2 - trình cài đặt:** chạy [`MoFu-Setup-0.2.8.exe`](https://github.com/minh282906/MoFu/releases/download/v0.2.8/MoFu-Setup-0.2.8.exe) (khoảng 110 MB). Không cần quyền quản trị.

Lần đầu mở, MoFu sẽ tải bộ model đầy đủ một lần vào `%LOCALAPPDATA%\MoFu\models` (**Cơ bản** 547 MB + **Furigana** 804 MB, hỗ trợ tải tiếp nếu huỷ giữa chừng và kiểm tra SHA-256). Đọc đúng furigana bản in là điểm độc bản của MoFu; chỉ nên bấm dòng link nhỏ *"Chỉ tải gói cơ bản"* khi máy ít RAM hoặc ổ đĩa. Nếu muốn cài offline hoàn toàn, tải 2 gói zip từ release [`models-v1`](https://github.com/minh282906/MoFu/releases/tag/models-v1) rồi giải nén vào thư mục `models\` cạnh `MoFu.exe` (hoặc `%LOCALAPPDATA%\MoFu\models`). Các bản `0.1.x`/`0.2.x` cũ đã có `models\` cạnh `MoFu.exe` vẫn chạy bình thường, không cần tải lại.

Mọi file tải đều nằm ở trang [**Releases**](https://github.com/minh282906/MoFu/releases/latest).

Lần đầu mở, Windows có thể báo *"Windows protected your PC"* vì chương trình chưa được ký số: bấm **More info** rồi **Run anyway**. Mở xong đợi vài giây để nạp model; lần đọc furigana đầu tiên mất thêm khoảng 4 giây để nạp model furigana, model tự tắt sau 3 phút không dùng để trả lại bộ nhớ.

| Gặp | Cách xử lý |
|---|---|
| *Thiếu file model* | Bấm dòng trạng thái model ở góc dưới phải (hoặc **Cài đặt → Chung → Model OCR → Quản lý…**) để tải gói còn thiếu, hoặc giải nén 2 file zip `models-v1` vào `%LOCALAPPDATA%\MoFu\models`. |
| *Máy chỉ còn ... GB bộ nhớ ảo* | Đóng bớt chương trình (trình duyệt nhiều tab ngốn nhiều nhất), tăng bộ nhớ ảo của Windows, hoặc tắt đọc furigana trong Cài đặt. |
| Hiện hộp thoại báo lỗi DLL | Dùng đúng bản tải về (không chép lẻ file) rồi thử lại; nếu vẫn lỗi, mở một issue kèm ảnh chụp. |
| Cửa sổ trắng | Hiếm: máy thiếu WebView2. Cài "Evergreen Runtime" tại <https://developer.microsoft.com/microsoft-edge/webview2/>. |

## Tính năng

- Tự tìm khung chữ, đọc theo đúng thứ tự, **furigana** gắn đúng chữ, SFX gom riêng.
- Đọc cả chương một lượt; chỗ nào sót thì kéo chuột khoanh để đọc thêm — có thể di chuyển, kéo cạnh sửa cỡ, xoay góc hoặc kéo 4 điểm góc độc lập để đọc chữ nghiêng/mặt phẳng 3D, với khung kết quả dạng đa giác ôm sát chữ.
- Sửa ngay trên danh sách: tách câu, gộp câu, đổi thứ tự, gõ thêm bản dịch hoặc ghi chú.
- Xuất `.txt` kèm furigana hoặc chữ thuần, hoặc lưu dự án `.mofu` để làm tiếp.
- **Chế độ trình duyệt** (biểu tượng quả địa cầu): dùng được tiện ích mở rộng như Yomitan, Jiten Reader hay nối sang Anki.

Đọc hoàn toàn trên máy bạn. Việc duy nhất cần mạng là tìm bản cập nhật mới, tắt được trong Cài đặt.

## Vì sao có dự án này

MoFu bắt đầu từ [ObyG](https://github.com/HunderBlade/ObyG), một app OCR và dịch manga hàng loạt dùng Gemini API. MoFu đi hướng khác, thử nghiệm OCR kèm furigana bằng các model chuyên biệt chạy trên máy bạn; nếu hứng thú, bạn có thể qua ObyG xem có gì.

## Hạn chế đã biết

- **Chữ tiêu đề rất lớn, chữ cách điệu:** hay bị sót hoặc đọc sai.
- **Ảnh nhỏ** (ngang khoảng 700 px): furigana đọc kém rõ.
- **Chữ nghiêng quá khoảng 30 độ hoặc mặt phẳng 3D:** đọc tự động vẫn yếu, nhưng bạn có thể khoanh thủ công, xoay khung hoặc kéo 4 điểm góc để duỗi thẳng chữ nghiêng/3D trước khi đọc.
- **Còn vài hạn chế nhỏ khác** (SFX, chữ mờ, ngôn ngữ…): xem chi tiết hơn ở [trang Số đo](docs/MEASUREMENTS.vi.md#hạn-chế-đã-biết).

## Cần góp sức

Không model nào trong MoFu do mình train; MoFu là phần keo dán chúng lại. Thứ giúp được nhiều nhất là một **model local nhỏ đọc chữ Nhật kèm luôn furigana**. Bạn có thể bật **Cài đặt → Chung → Chế độ nhà phát triển** để tự vẽ hoặc chỉnh lại khung 2D/3D ngay trên trang (có hoặc không cần chạy OCR) rồi lưu file `.mofu` cạnh ảnh — xem chi tiết ở [hướng dẫn đóng góp dữ liệu](docs/CONTRIBUTING_DATA.vi.md). Nếu bạn có thể góp dữ liệu ảnh + `.mofu` mà bạn có quyền chia sẻ, công gán nhãn, sức mạnh tính toán hay một model tốt hơn, hoặc chỉ muốn báo chỗ MoFu đọc sai, hãy vào [thảo luận này](https://github.com/minh282906/MoFu/discussions/3) hoặc mở một issue.

## Tìm hiểu thêm

| Trang | Có gì |
|---|---|
| [Hướng dẫn dùng](docs/GUIDE.vi.md) | mọi thao tác và phím tắt, chế độ trình duyệt |
| [Đo đạc và thử nghiệm](docs/MEASUREMENTS.vi.md) | tốc độ, độ chính xác, hạn chế, những gì đã thử và loại |
| [Cách hoạt động và model](docs/HOW-IT-WORKS.vi.md) | đường ống, công nghệ, vì sao dùng Python + WebView2, giới hạn của model |
| [Cho người lập trình](docs/DEVELOPMENT.vi.md) | chạy từ mã nguồn, đóng gói, cấu trúc thư mục |

## Giấy phép và ghi công

Mã nguồn theo giấy phép trong `LICENSE`. **Model có giấy phép riêng**:

- Detector chữ/SFX/khung tranh (`JustANormalTinkerer/hayai-yolo26l-segmentation`): **AGPL-3.0**, train trên Manga109-s (chỉ dùng phi thương mại), nên các bản đóng gói cũng chỉ dùng phi thương mại.
- `PP-OCRv5_server_det` (`PaddlePaddle`), `hayai-ocr`, `ogkalu/comic-text-and-bubble-detector`, PaddleOCR-VL manga fine-tune của `sorryhyun`: Apache-2.0. llama.cpp: MIT.
- Bảng cách đọc chữ Hán lấy từ KANJIDIC2 (CC BY-SA 4.0).

Cảm ơn các tác giả những model trên và tác giả ObyG: MoFu chỉ ghép chúng lại và thêm phần gắn furigana, bố cục và giao diện.

Video demo có hình từ một bộ manga đã phát hành thương mại, chỉ để minh hoạ phần mềm; bản quyền thuộc về chủ sở hữu.
