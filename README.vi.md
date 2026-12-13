# MoFu (漫振)

**[English](README.md)** · Tiếng Việt

Đọc chữ và **furigana** của manga tiếng Nhật ngay trên máy: không tài khoản, không API key, không gửi ảnh đi đâu. Mở một thư mục chương, bấm đọc, nhận từng câu thoại theo đúng thứ tự kèm furigana đúng chỗ (`漢字《かんじ》`), SFX ở mục riêng, rồi chỉnh tay ngay trên danh sách và xuất ra `.txt`.

https://github.com/user-attachments/assets/e0b925af-feb0-495d-aed5-34adb2aae1dc

> **Trạng thái:** bản thử nghiệm `0.1.5`, làm trong vài ngày, đã chạy tốt trên một máy (RTX 3070 Laptop). Chưa thử trên máy khác. Phần [Hạn chế](#hạn-chế-đã-biết) nói rõ chỗ còn yếu.
>
> **Cần góp sức:** một model local nhỏ đọc chữ Nhật kèm luôn furigana. [Xem lý do và cách tham gia](https://github.com/minh282906/MoFu/discussions/3).

## Mục lục

- [Vì sao có dự án này](#vì-sao-có-dự-án-này)
- [Tính năng](#tính-năng)
- [Cài đặt](#cài-đặt)
- [Cách dùng](#cách-dùng)
- [Tốc độ](#tốc-độ) · [Độ chính xác](#độ-chính-xác) · [Hạn chế](#hạn-chế-đã-biết)
- [Công nghệ](#công-nghệ) · [Cách hoạt động](#cách-hoạt-động)
- [Các thử nghiệm](#các-thử-nghiệm-và-vì-sao-chọn-như-hiện-tại) · [Model có sẵn, giới hạn và lời mời](#model-có-sẵn-giới-hạn-và-lời-mời)
- [Chạy từ mã nguồn](#chạy-từ-mã-nguồn) · [Cấu trúc thư mục](#cấu-trúc-thư-mục)
- [Giấy phép](#giấy-phép-và-ghi-công)

## Vì sao có dự án này

Dự án bắt đầu từ [ObyG](https://github.com/HunderBlade/ObyG), một app OCR manga hàng loạt dùng Gemini API. Bản đó đọc tốt nhưng cần API key, có giới hạn lượt gọi (gói miễn phí 15 lượt/phút, 500 lượt/ngày), hay gặp lỗi 429/503 khi chạy nhiều luồng, và gửi ảnh cho Google.

MoFu thử một hướng khác: **model chuyên biệt chạy trên máy** cho 90% công việc (dò khung chữ, đọc chữ, đọc furigana), không cần mạng. Mục tiêu theo thứ tự ưu tiên:

1. **Khung chữ đúng:** một khung bao một khối chữ, không bao cả bóng thoại hay nét trang trí; thoại tách nhóm thì thành mục riêng.
2. **Furigana đúng chỗ:** chỉ lấy furigana **thực sự được in**, gắn đúng vào chữ gốc.
3. **Đủ nhanh và đủ nhẹ** để chạy trên máy cá nhân.

## Tính năng

- Dò khung chữ tự động, đọc chữ chính tiếng Nhật (dọc là chính, có hỗ trợ ngang), **thứ tự đọc** theo bố cục khung tranh.
- **Furigana** gắn vào từng chữ (hoặc cụm chữ) ngay trong dòng; hiển thị ruby trên giao diện; xuất kèm hoặc không kèm furigana.
- **SFX** (tiếng động) tách riêng, khung màu xanh lá, bật/tắt khi xuất.
- **Chỉnh tay như bảng tính:** một dòng ứng với một khung, sửa ngay tại dòng; tách câu, gộp câu, kéo đổi thứ tự, hoàn tác.
- **Đọc thêm vùng bị sót:** giữ `Shift` và kéo chuột quanh vùng (hoặc bấm `M`), rồi nhấn `Space`; app đọc và thêm vào cuối danh sách (không đụng các dòng cũ).
- Đọc **cả chương** theo lô, có tạm dừng/dừng, báo bằng âm thanh khi xong. Lúc đang đọc, vệt quét hồng chạy trên trang đang đọc và vòng logo là thanh tiến trình.
- Zoom đến 500%, ảnh thu nhỏ, lưới trang, giao diện sáng/tối, **tiếng Việt và tiếng Anh**, phím tắt đổi được.
- **Đọc hoàn toàn trên máy.** Dữ liệu (cài đặt, chương gần đây) ở `%LOCALAPPDATA%\MoFu`. Việc duy nhất cần mạng là tìm bản mới: khi mở, app hỏi GitHub danh sách bản phát hành (không gửi ảnh hay chữ nào); tắt được trong Cài đặt.
- **Lưu dự án** (`.mofu`) nằm cạnh ảnh: chuyển thư mục hay chép sang máy khác rồi mở lại vẫn còn chữ.

## Cài đặt

| | Tối thiểu | Khuyên dùng |
|---|---|---|
| Hệ điều hành | Windows 10 hoặc 11, 64-bit | Windows 11 |
| Ổ đĩa | 2 GB trống | |
| Bộ nhớ (RAM + bộ nhớ ảo trống) | khoảng 2,5 GB khi chỉ đọc chữ; **khoảng 5,5 GB khi đọc cả furigana** | 8 GB trống trở lên |
| Card đồ hoạ | không bắt buộc | NVIDIA/AMD rời, từ 4 GB VRAM |

**Cách 1 - file nén (không cần cài):** giải nén `MoFu-0.1.5-win64.zip` vào một thư mục (đừng tách riêng thư mục `models`), chạy `MoFu.exe`.

**Cách 2 - trình cài đặt:** chạy `MoFu-Setup-0.1.5.exe`. Không cần quyền quản trị.

Hai file nằm ở mục **Releases** của repo (quá nặng để để trong git: khoảng 1,4 GB mỗi file, vì kèm model).

Lần đầu mở, Windows có thể báo *"Windows protected your PC"* vì chương trình chưa được ký số: bấm **More info** rồi **Run anyway**. Mở xong đợi vài giây để nạp model; lần đọc furigana đầu tiên mất thêm khoảng 4 giây để nạp model furigana, model tự tắt sau 3 phút không dùng để trả lại bộ nhớ.

| Gặp | Cách xử lý |
|---|---|
| *Thiếu file model* | Thư mục `models` phải nằm **cạnh** `MoFu.exe`. Giải nén lại nguyên cả thư mục. |
| *Máy chỉ còn ... GB bộ nhớ ảo* | Đóng bớt chương trình (trình duyệt nhiều tab ngốn nhiều nhất), tăng bộ nhớ ảo của Windows, hoặc tắt đọc furigana trong Cài đặt. |
| Hiện hộp thoại báo lỗi DLL | Dùng đúng bản tải về (không chép lẻ file) rồi thử lại; nếu vẫn lỗi, mở một issue kèm ảnh chụp. |
| Cửa sổ trắng | Hiếm: máy thiếu WebView2. Cài "Evergreen Runtime" tại <https://developer.microsoft.com/microsoft-edge/webview2/>. |

## Cách dùng

1. **Mở chương:** `Ctrl+O` hoặc kéo thả thư mục/ảnh vào cửa sổ (`Ctrl+Shift+O` để mở ảnh lẻ).
2. **Đọc:** `F5` đọc cả chương (khi mở từ 2 trang trở lên), `F6` đọc hoặc đọc lại trang đang xem. Khi đang đọc cả chương, các nút chuyển trang bị khoá còn cột ảnh thu nhỏ vẫn cuộn tự do; kết quả hiện ra khi đọc xong hoặc khi bạn tạm dừng.
3. **Đọc thêm một vùng:** `Shift` + kéo chuột quanh chữ bị sót (có thể bật kiểu rê chuột trong Cài đặt hoặc bấm `M`), rồi nhấn `Space` (hoặc nút *Đọc các khung đã chọn*; có nút *Dừng* khi đọc nhiều khung). `Esc` xoá toàn bộ khung đang chọn.
4. **Chỉnh tay:** bấm khung trên trang hoặc bấm số thứ tự để chọn dòng (`↑` / `↓` chuyển dòng, `Shift` + bấm hoặc `Shift` + `↑` / `↓` chọn cả dải để dời/xoá cùng lúc, `Ctrl` + bấm chọn nhiều dòng rời để xoá hàng loạt); bấm đúp, nhấn `Enter` hoặc bấm thẳng vào chữ để sửa tại chỗ (dòng đang sửa hiện cả `《》`). Khi đang sửa, `Enter` lưu và thoát về chế độ chọn, `Esc` huỷ phần vừa gõ, `Shift+Enter` tách câu tại vị trí trỏ, `Backspace` ở đầu dòng gộp với dòng trên. `Ctrl+↑/↓` hoặc kéo cột số để đổi thứ tự; `Delete` / `Ctrl+Delete` xoá các dòng đang chọn; `Ctrl+Z` / `Ctrl+Y` hoàn tác / làm lại.
5. **Furigana:** nút **ふり** (phím `R`) bật/tắt hiển thị.
   - **Dịch và ghi chú:** dưới mỗi câu có thể gõ bản dịch hoặc ghi chú (chọn câu là thấy ô trống; Shift+Enter xuống dòng; nút ghi chú trên thanh công cụ mở ô cho mọi câu). Ghi chú lưu cùng câu, đọc lại trang vẫn còn, có trong .mofu và file .txt. MoFu không tự dịch.
6. **Lưu:** `Ctrl+S` ghi `<tên thư mục>.txt` vào thư mục chương (app hỏi chữ thuần hay kèm furigana). Mở ảnh lẻ từ nhiều thư mục thì hỏi nơi lưu. Trong hộp lưu còn có **Dự án (.mofu)**: file nằm cạnh ảnh, giữ chữ đã đọc và đã sửa, tự cập nhật từ đó về sau. App cũng tự nhận lại trang đã đọc theo nội dung ảnh, dù bạn đổi tên hay chuyển thư mục.
7. **Cập nhật:** có bản mới thì app báo một lần khi mở (bấm *Để sau* thì không báo lại bản đó); xem phiên bản và kiểm tra lại ở mục **Phiên bản** trên màn hình đầu, mục này có chấm khi còn bản mới. Gói cập nhật chỉ chứa phần app (khoảng 100 MB), model giữ nguyên.

Khác: **chuột phải** vào một dòng để copy câu đó ở dạng chữ thường (không kèm `｜《》`), `←` / `→` chuyển trang, `Ctrl+G` lưới trang, `Ctrl+lăn chuột` đổi cỡ chữ danh sách, `B` hiện/ẩn khung, `Ctrl+T` đổi sáng/tối, `F11` toàn màn hình, `Ctrl+,` Cài đặt.

Định dạng furigana trong file: `漢字《かんじ》`; khi cách đọc ứng với nhiều chữ liền nhau dùng `｜` đánh dấu đầu chữ gốc, ví dụ `｜今世《こんせ》のわたし`.

### Tra từ và tạo thẻ Anki bằng Yomitan

[Yomitan](https://yomitan.wiki/) là tiện ích trình duyệt: rê chuột lên một từ tiếng Nhật là hiện nghĩa và cách đọc. Nó chỉ chạy trong trình duyệt, nên MoFu có chế độ hiện trong trình duyệt:

1. Cài Yomitan cho Chrome, Edge hoặc Firefox (trình duyệt mặc định của máy) và nhập ít nhất một từ điển.
2. Trong MoFu bấm **biểu tượng quả địa cầu** trên thanh công cụ. Trang mở ở `mofu.localhost`, kèm một cửa sổ nhỏ có nút về cửa sổ app; đóng cửa sổ nhỏ là tắt MoFu.
3. Giữ `Shift` và rê chuột lên chữ ở **cột bên phải**. Trong trình duyệt, bấm một lần chỉ chọn dòng (để bôi đen, tra từ); muốn sửa thì **bấm đúp** hoặc nhấn `Enter`. Người soát chữ muốn bấm một lần là sửa ngay thì bật **Cài đặt → Chung → Bấm một lần để sửa** (mục này chỉ hiện khi đang mở trong trình duyệt).

Model vẫn chạy trong MoFu trên máy bạn, trang chỉ truy cập được từ chính máy đó. Muốn tạo thẻ ghi nhớ thì cài thêm [Anki](https://apps.ankiweb.net/) và tiện ích AnkiConnect, rồi bật *Anki integration* trong cài đặt Yomitan ([hướng dẫn](https://yomitan.wiki/anki/)). Kéo thả thư mục hoặc ảnh cũng dùng được. Trình duyệt không cho biết file nằm ở đâu, nên MoFu mở đúng ảnh gốc khi đã biết thư mục đó (hoặc thư mục bên cạnh), còn không thì giữ một bản chép và hỏi nơi lưu.

## Tốc độ

Đo trên RTX 3070 Laptop (8 GB), model đã nạp sẵn:

| Trường hợp | Tốc độ |
|---|---|
| Chương thử 18 trang, thoại bình thường | khoảng **3 giây/trang** |
| Cả tập 200 trang, furigana dày (18 cặp/trang) | trung bình **6,3 giây/trang** (trung vị 5,1; trang nặng nhất 30,5), tổng **20,8 phút**, 0 lỗi |
| Trang ít khối (≤ 6) / nhiều khối (≥ 15) | 2,7 giây / 10,2 giây |
| **Không có card đồ hoạ** (chỉ CPU, đo 8 trang) | trung bình khoảng **34 giây/trang** |

Gánh nặng chính là **đọc furigana**: trên trang đông chữ, phần ghép furigana chiếm tới 25 giây vì phải đọc hàng trăm dải chữ nhỏ (xem [thử nghiệm](#các-thử-nghiệm-và-vì-sao-chọn-như-hiện-tại)). Tắt furigana trong Cài đặt thì nhanh hơn nhiều (ước tính khoảng 4 giây/trang trên máy không card; số này suy từ lần đo trước, chưa đo riêng).

So với bản Gemini của ObyG v0.4.0 trên cùng chương (model `gemini-3.5-flash-lite`, mức suy nghĩ high): một luồng khoảng 400 giây cho 18 trang (nhiều lỗi 503); 4 luồng khoảng 194 giây và vẫn có 32 lỗi 429/503. MoFu khoảng 55 giây, không lỗi, nhưng cần máy đủ mạnh.

## Độ chính xác

- **Khung chữ và chữ chính tiếng Nhật** (kể cả chữ viết tay) khá tốt trên nhiều bộ truyện; bóng thoại gần như không sót.
- **Furigana:** trên chương thử 18 trang, đúng **129/134** cách đọc in sẵn (gắn sai 3). Trên 16 trang khác có furigana khó (cách đọc không theo chữ, chơi chữ): đúng 312/327, gắn sai 6.

  **Lưu ý trung thực:** hai bộ trên là bộ dùng để *chỉnh code*, nên không phải con số cho truyện hoàn toàn mới. Một bài thi mù trên 8 truyện lạ (71 furigana, người chấm độc lập) cho 65/71 (92%) ở thời điểm đó, về sau code được chỉnh thêm nên các bài đó cũng không còn "lạ" nữa. Với truyện mới nên coi là khoảng 9 phần 10.
- Chỉ đọc cách đọc **thực sự được in**. App không đoán cách đọc cho chữ không có furigana.

## Hạn chế đã biết

- **Chữ tiêu đề cỡ rất lớn, chữ cách điệu, chữ vỡ kính** (bìa, tựa chương): hay bị bỏ sót, vỡ thành mảnh hoặc đọc sai; thường không có furigana. Detector *có thấy* chữ lớn nhưng chấm độ tin cậy thấp nên bị loại.
- **SFX cỡ lớn** đôi khi bị tách từng chữ; một số SFX nhỏ bị nhầm với nét vẽ (tim, mắt, số trang).
- **Chữ nghiêng quá khoảng 30 độ** hoặc xoay hẳn: bộ đọc đọc sai (xem [thử nghiệm xoay](#chữ-nghiêng-và-xoay)).
- **Ảnh scan nhỏ** (dưới khoảng 900 px ngang): furigana đọc kém; từ 1400 px trở lên tốt hơn rõ.
- Chữ mờ dày trên màn hình/diễn đàn, nhiều bình luận chồng nhau: có thể gộp hoặc sai thứ tự.
- Chỉ tiếng Nhật. Tiếng Anh/Việt không được tối ưu (đọc ra rác ở vài thử nghiệm).
- Chưa thử trên máy khác, chưa thử trên máy yếu, chưa ký số.

## Công nghệ

| Phần | Dùng gì |
|---|---|
| Giao diện | HTML/CSS/JS thuần trong cửa sổ [pywebview](https://pywebview.flowrl.com/) (dùng Microsoft WebView2 có sẵn trong Windows) |
| Lõi | Python 3.11; `numpy`, `Pillow`, `OpenCV` (headless) cho xử lý ảnh |
| Chạy model | `onnxruntime` (DirectML để chạy trên card đồ hoạ, CPU khi thiếu bộ nhớ) và `tokenizers` |
| Dò khung chữ | YOLO manga-text-detector (xuất sang ONNX) + `ogkalu/comic-text-and-bubble-detector` (RT-DETR) |
| Đọc chữ | `hayai-ocr` v2.7 bản ONNX int8 (chạy CPU) |
| Furigana | PaddleOCR-VL 1.8 tinh chỉnh cho manga (`sorryhyun`), lượng tử hoá GGUF Q4_K_M, chạy bằng `llama-server` của llama.cpp trên Vulkan |
| Bảng cách đọc chữ Hán | KANJIDIC2 (đã rút gọn thành `readings.js`, 126 KB) |
| Đóng gói | PyInstaller (thư mục), Inno Setup (trình cài đặt) |

Tổng model cần cho app khoảng **1,47 GB**: detector 36 MB, ogkalu 168 MB, hayai int8 267 MB, model furigana 286 MB + projector 570 MB, llama.cpp khoảng 100 MB.

## Cách hoạt động

```
ảnh trang
  │
  ├─ [1] DÒ KHUNG   YOLO (thoại + SFX) ∪ ogkalu (chữ ngoài bóng) ──► khung ứng viên
  │        co khung sát mực · tách khối toàn chấm · gộp SFX chồng · lọc nét vẽ yếu
  │
  ├─ [2] BỐ CỤC     sắp thứ tự đọc (XY-cut theo khe giữa khung tranh)
  │
  ├─ [3] ĐỌC CHỮ    hayai-ocr đọc từng khối ─► chống vòng lặp/rác ─► (SFX: hỏi thêm model furigana)
  │
  └─ [4] FURIGANA   model furigana liệt kê các cách đọc của khối (OCR2:)
           ghép toàn cục các cách đọc lên chữ gốc (quy hoạch động + từ điển + vị trí chữ nhỏ)
```

**Dò khung.** Hai detector chạy song song và được hợp lại: YOLO cho thoại và SFX, ogkalu bổ sung chữ ngoài bóng thoại (tiêu đề, tên tác giả, biển hiệu). Sau đó:
- *Co khung sát mực* và nới lại theo vùng tiếp xúc, nhưng không cắt mất chữ thò ra hoặc furigana.
- Tách khối chỉ gồm nhiều cột chấm (……) thành từng cột; gộp khung SFX chồng nhau; bỏ khung YOLO yếu trùm lên nhiều khung ogkalu rời; bỏ SFX chỉ đọc ra một chữ mà độ tin cậy thấp (thường là nét vẽ).
- Khung SFX to bao một câu thoại thì giữ lại, che thoại trước khi đọc SFX.

**Furigana** là phần mất nhiều công nhất:
1. Model furigana đọc cả khối và liệt kê các cách đọc nhỏ, nhưng **không nói chúng ứng với chữ nào**.
2. Một lần **khớp toàn cục bằng quy hoạch động** đặt từng cách đọc lên các "nguyên tử" của chữ gốc (từng chữ Hán, từng từ Latin, chỗ furigana in lên kana). Điểm dựa vào từ điển KANJIDIC2 (cách đọc có hợp chữ không), vị trí chữ nhỏ trên trang, và katakana gloss (như `発掘《マイニング》`).
3. Khi còn cách đọc chưa có chỗ, mới tìm các dải chữ nhỏ cạnh cột và **đọc từng dải bằng hayai** để xác định vị trí. Cách đọc nào không có bằng chứng (từ điển không biết **và** trang không có chữ nhỏ ở đó) bị bỏ vì thường là model bịa.
4. Furigana hiển thị theo từng chữ Hán khi tách được bằng bảng KANJIDIC2; chỉ đổi cách hiển thị, văn bản lưu vẫn theo từ.

**Bộ nhớ và phần cứng.** App tự chọn card đồ hoạ hay CPU cho detector theo bộ nhớ ảo còn trống; kiểm tra thử (`probe`) trước khi dùng. Bộ đọc hayai luôn chạy CPU (nửa số luồng, để máy không bị giữ ở mức tối đa). Model furigana là tiến trình riêng, được gắn vào Job Object của Windows nên tự tắt khi app tắt (kể cả khi bị kill). Góc dưới phải cửa sổ ghi từng phần đang chạy trên GPU hay CPU (rê chuột để xem tên card và lý do); nếu phải chạy CPU vì ít bộ nhớ, app tự chuyển dò khung sang card ở lần đọc sau khi đã đủ.

**Chống rác.** Bộ giải mã đôi khi lặp vô hạn (`アアアアア…`, `ミミミミ…`) hoặc nhả chuỗi Latin dài vô nghĩa: các khối này bị phát hiện, đọc lại ở cỡ khác, vẫn hỏng thì bỏ.

## Các thử nghiệm và vì sao chọn như hiện tại

Phần lớn thời gian làm dự án là thử và đo. Ghi lại ở đây cả cái dùng được lẫn cái bị loại, để khỏi thử lại. (Bộ trang test là manga có bản quyền nên không đưa vào repo; chỉ có vài khung hình trong video demo.)

### Dò khung

Đo trên 18 trang với 122 khung chuẩn dựng tay:

| Cấu hình | Khung đúng | Khung thừa |
|---|---|---|
| YOLO cỡ 1536, co khung sát mực | 108-112 | 2-4 |
| ogkalu cỡ 640 + co khung | 106 | 9 |
| YOLO + ogkalu (**đang dùng**) | 112-115 | 2-7 |
| comic-text-detector | 71 | - |

- **Co khung sát mực là cải tiến lớn nhất.** Một luật "nét vẽ to = rác" từng làm hỏng 5 trang, nên từ đó mọi luật khung đều phải chạy lại cả bộ trang và xem ảnh.
- **ogkalu bản int8** (11 MB) nhanh hơn 0,5 giây/trang nhưng mất 3/126 khung (2 chữ nhỏ thật) so với bản đầy đủ: giữ bản đầy đủ vì khung là ưu tiên số 1.
- **AnimeText** (YOLO + AnimeText-m cỡ 640) bắt được biển thư viện mà YOLO bỏ sót và nhẹ hơn, nhưng mất tên tác giả và một SFX, lại thêm khung số trang: **chưa đổi**.
- **Mask của comic-text-detector** thấy được vài chữ lớn viền mờ, nhưng khi dùng để vớt thêm thì 36 ứng viên hầu hết là tay/tóc/tai và tốn thêm 1,3 GB bộ nhớ: bỏ.
- Thử nhiều cỡ ảnh (640/960), cắt ảnh làm 4: không cải thiện khung thoại.

### Đọc chữ

| Bộ đọc | Kết quả |
|---|---|
| **hayai-ocr int8** (đang dùng) | chữ rất tốt; trên đáp án furigana 108/134 khi đọc dải |
| hayai fp16 | 111/134 nhưng chậm gấp 3 và tốn RAM hơn nhiều: không đáng |
| manga-ocr 2025 (ONNX) | 96/134: loại |
| PaddleOCR-VL manga đọc từng dải | 113/134, chậm gấp 4 |

PaddleOCR-VL đọc **chữ cỡ lớn** vùng khoanh tay rất tốt (9/9 cụm trên một bìa màu trong khi hayai hỏng), và trên thoại ch10 giống hayai 95%, nhưng cần chọn khung tự động cho chữ lớn và đường CPU vẫn cần hayai, nên chưa thay.

**SFX có "ý kiến thứ hai":** model furigana (VLM) cũng đọc SFX; nếu bộ đọc cho kết quả rỗng/một chữ/toàn Latin, hoặc thiếu 1-2 chữ cuối thì dùng của VLM. Trên 137 SFX/97 trang, 14 khối đổi, 7 sửa rõ rệt (`ッ→ハハハ`, `ビク→ビクッ`, `RAPH→緊急`), 0 làm hỏng; tốn thêm 1,5-6% thời gian.

### Furigana (đo trên 134 cách đọc của chương thử)

| Phiên bản | Đúng | Sai |
|---|---|---|
| Đọc dải bằng hayai, gắn theo vị trí | 82 | 19 |
| + gắn theo cột | 108 | 11 |
| + model furigana liệt kê cả khối (`OCR2:`) + ghép | 120 | 7 |
| + ghép nhiều mảnh, chia theo độ dài cụm | 123-129 | 5 |
| + khớp toàn cục (quy hoạch động) + từ điển (**hiện tại**) | **129** | **3** |

Thi mù 8 truyện lạ (71 furigana): MoFu 65/71, MoFu **không** có model furigana 43/71, ObyG Gemini 66/71. Trên 16 trang furigana khó: MoFu 312/327 (sai 6), Gemini 290/327 (sai 33).

Những thử nghiệm furigana khác:
- **Cho model furigana đọc luôn các dải** (GPU, nhanh gấp 3, gần như không dùng CPU): đúng bằng nhau (312/327) nhưng gắn sai 11 thay vì 6, nên **giữ hayai**.
- **Gộp nhiều dải vào một lượt đọc** và **lưu kết quả đọc để khỏi đọc trùng**: không nhanh hơn, gộp lượt còn làm đổi kết quả ở 20 khối: bỏ. Mỗi lượt đọc dải tốn cố định khoảng 0,26 giây trên CPU.
- **Bỏ hẳn bước đọc dải**: nhanh hơn nhưng trên 60 trang mới, 8 khối kém đi và chỉ 2 khối tốt lên. Cách "chỉ đọc dải khi còn cách đọc chưa có chỗ" giữ được cả hai (380/381 khối giống bản đầy đủ).
- Trên 36 trang đông chữ: bước đọc dải chỉ chạy ở 16% khối; trong 32 khối kết quả khác nhau, khoảng 22 khối có đọc dải thêm furigana **đúng**, khoảng 5 khối thêm rác.
- **Luật lọc cách đọc dài hơn hẳn chữ gốc**: bắt 29 cách đọc nhưng phần lớn là đúng (`緋《かすり》`, `発掘《マイニング》`), rác thật không tách được bằng độ dài: không thêm.
- **Chỉ ép sửa chữ bằng luật** (`ぺ→べ`) bị từ chối ngay từ đầu: thay bằng đọc lại 5 kiểu rồi lấy đa số; luật chỉ được *bỏ rác*, không được viết lại cách đọc.
- Thử một model "furigana OCR" khác (LFM2-VL): không dùng được.
- Furigana trên **scan nhỏ** (700-850 px ngang) tệ và phóng to 2-3 lần cũng không cứu được.

### Chữ nghiêng và xoay

Một bộ ảnh tổng hợp (font OFL, script tạo và chấm nằm ở [`benchmarks/rotation`](benchmarks/rotation)) cho thấy hayai đọc **đúng 100% khi nghiêng đến 30 độ, 27% ở 45 độ, 0% ở 60/90/180/270 độ**; phối cảnh bị nghiêng 50%. Detector vẫn thấy khung ở mọi góc nhưng app không chỉnh hướng.
- Dùng mask của comic-text-detector + xoay thẳng + đọc lại: đọc đúng 想像力, リズム, 曲想..., nhưng sau lọc chỉ đạt khoảng 50% độ chính xác và lợi chừng 2-3 từ trên 11 trang: **không đưa vào app**.
- Tiền xử lý ảnh màu (xám, CLAHE, nhị phân thích nghi...) trên một bìa màu: không phép nào hơn rõ rệt; chúng bổ sung nhau nhưng `新連載`, `第1話` không phép nào đọc được.

### Chữ cỡ lớn

Detector thấy chữ lớn nhưng chấm thấp (`恋の物語` 0,35, `新連載` dưới 0,25) nên bị loại dưới ngưỡng 0,45. Thử hạ ngưỡng cho khung lớn trên 70 trang: chỉ vớt thêm 10 khung, một nửa là dòng danh mục/chú thích bản quyền, vài ô là chữ vẽ giả; `新連載` vẫn không có khung. Cho VLM đọc lại khối lớn: không đều (đúng ở `原作…構成`, sai ở `爆`, `AAAA`). Gốc là **khung**, không phải bộ đọc: muốn tốt hơn cần một detector riêng cho chữ lớn và một bộ trang có đáp án.

### Tốc độ

- Đọc chữ và furigana **song song** (hai luồng): chương thử từ 64 giây xuống 54 giây.
- Detector trên **GPU**: 0,22 giây/trang (CPU: 2,0; card tích hợp AMD: 0,52) với khung giống hệt.
- Mặc định bộ đọc chạy CPU với bộ nhớ tối giản (tắt arena): app 1,1 GB thay 2,3 GB, chữ đọc ra giống hệt.
- Giai đoạn trước: 6,6 giây/trang → 3,5 giây/trang nhờ chỉ đọc dải khi cần; thêm song song → 3,0 giây/trang.

## Model có sẵn, giới hạn và lời mời

**Dự án này không có một model nào do mình train.** Mình không có máy, dữ liệu gán nhãn và ngân sách để train; vì vậy toàn bộ phần "thông minh" là các model công khai trên GitHub và Hugging Face của người khác, còn phần của MoFu là **keo dán**: hình học, luật, và các thuật toán nối kết quả của nhiều model lại với nhau.

Cụ thể, mỗi model chỉ làm đúng một việc, rồi code quyết định phần còn lại:

| Việc | Model | Code của MoFu làm gì thêm |
|---|---|---|
| Tìm khung chữ | YOLO manga-text-detector + RT-DETR của ogkalu | hợp hai bộ khung, co khung sát mực, tách khối chấm (……), gộp SFX chồng, lọc nét vẽ, chọn card đồ hoạ hay CPU |
| Đọc chữ | hayai-ocr | sắp thứ tự đọc theo khung tranh, tách/gộp thoại theo khoảng cách cột, chặn vòng lặp và chuỗi rác |
| Liệt kê furigana | PaddleOCR-VL tinh chỉnh cho manga | **khớp** từng cách đọc lên đúng chữ gốc (model chỉ trả một chuỗi, không nói đứng cạnh chữ nào) |
| Ý kiến thứ hai cho SFX | cũng PaddleOCR-VL | luật chọn giữa hai kết quả (chỉ đổi khi bộ đọc rõ ràng sai) |

Những gì các model **còn hạn chế**, thấy rõ trong lúc ghép:

- **Detector** (YOLO, RT-DETR): thoại và SFX nhỏ thì tốt; chữ **cỡ rất lớn / cách điệu / tiêu đề** (chữ bìa, chữ vỡ kính) bị chấm độ tin cậy thấp hoặc chỉ ra từng mảnh. Không phân biệt được loại chữ: thoại, SFX, tiêu đề, chữ trong tranh, ghi chú bên lề, chữ không cần dịch; đây là việc MoFu đang phải đoán bằng luật.
- **Bộ đọc chữ** (hayai): rất tốt với chữ thẳng, nhưng **đứng im ở 30 độ**: nghiêng 45 độ còn 27%, từ 60 độ trở đi gần như 0%, và khi không đọc được nó **không từ chối** mà trả về chữ Latin vô nghĩa. Đôi khi lặp vô hạn.
- **Model furigana** (VLM 1,8 tỉ tham số): đọc cả khối tốt, nhưng **không trả vị trí**, đọc từng dải nhỏ riêng lẻ thì thiếu ngữ cảnh và sai nhiều hơn bộ đọc chuyên dụng; ngốn khoảng 3 GB bộ nhớ và gần như bắt buộc phải có GPU để dùng được.
- **Furigana nói chung:** không có model công khai nào vừa đọc furigana *vừa* gắn nó vào chữ gốc. Mình phải tự viết bước khớp.

**Điều mình mong:**

- Nếu có model **tốt hơn** (detector chữ lớn và chữ cách điệu, bộ đọc chịu được xoay và phối cảnh, model đọc furigana kèm vị trí hoặc kèm chữ gốc, bộ phân loại loại chữ trong manga), hãy mở issue hoặc PR: MoFu được thiết kế để thay từng model một, mỗi model nằm sau một hàm nhỏ trong `src/mofu/core/`.
- Nếu bạn có điều kiện **train một model chuyên biệt hơn** thì đây là chỗ mình thấy lợi nhất: (1) detector/phân loại chữ cho manga gồm cả chữ lớn và chữ cách điệu, (2) bộ đọc chữ xoay/phối cảnh, (3) model xuất cặp *(chữ gốc, furigana)*. Mình để sẵn một [bộ đo xoay/phối cảnh tổng hợp](benchmarks/rotation) (không dùng trang manga nào, font mở) và [bản thư gửi tác giả model](benchmarks/rotation/message_to_authors.md) để ai cũng chạy lại được số liệu.
- Nếu bạn là tác giả của một trong các model trên và thấy MoFu dùng chưa đúng cách, cứ nói: mình rất sẵn lòng sửa.

**Mong mọi người cùng nâng cấp model.** Mình tin rằng một model chuyên biệt cho đúng việc này, nếu có đủ dữ liệu huấn luyện tốt, sẽ làm tốt hơn các API AI thương mại mà mọi người đang dùng, không chỉ về chi phí và quyền riêng tư mà cả độ chính xác trên đúng loại trang này: chữ dọc, furigana, chữ viết tay, tiếng động. Đó là niềm tin chứ chưa phải số đo; các thử nghiệm ở trên là bằng chứng mình có cho đến giờ. Nếu bạn có thể góp **dữ liệu huấn luyện mà bạn có quyền chia sẻ, công gán nhãn, sức mạnh tính toán, hoặc một model tốt hơn**, hoặc chỉ cần thử MoFu trên các chương của bạn rồi báo chỗ nó đọc sai, hãy mở issue hoặc pull request. Mỗi khung sai hay chữ đọc sai bạn báo đều là một ví dụ huấn luyện cho người làm ra model tiếp theo.

## Chạy từ mã nguồn

Cần **Python `>= 3.11`** và [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
uv run mofu
```

**Chế độ nhà phát triển / Developer mode** (tuỳ chọn — **người dùng cuối không cần bật**; chỉ dành cho ai muốn thử nghiệm sâu, tinh chỉnh tham số bộ dò khung và kiểm tra đầu ra mô hình):

- Mở nút `Ctrl+D` (soi mọi khung ứng viên của bộ dò kèm độ tin cậy, và hiện nhãn `M` + độ tin cậy của khung khoanh tay).
- Mở thêm mục tinh chỉnh ngưỡng/tham số bộ dò trong **Cài đặt**.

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
| `detector/manga-text.onnx` | `lordtrilink/manga-text-detector-v0` (YOLO), đã xuất sang ONNX bằng `tools/export_detector.py` |
| `ogkalu/detector.onnx` (+ `config.json`, `preprocessor_config.json`) | `ogkalu/comic-text-and-bubble-detector` |
| `hayai-onnx/` (`hayai_*_int8.onnx`, `tokenizer.json`, ...) | `JustANormalTinkerer/hayai-ocr-v2.7-supernova-onnx` |
| `paddleocr-vl-manga/*-Q4_K_M.gguf` và `*-mmproj-Q8.gguf` | `rroke/PaddleOCR-VL-1.8-manga-ft-GGUF` (bản gốc `sorryhyun/paddleocr-vl-1.8-manga-ft`) |
| `llama/` (`llama-server.exe` và các `.dll`) | llama.cpp, bản Windows Vulkan |

Đóng gói:

```powershell
uv run --with pyinstaller python -m PyInstaller MoFu.spec --noconfirm
uv run python installer/bundle_models.py
uv run python installer/make_zip.py 0.1.5
# gói cập nhật không kèm model: ISCC /DUpdateOnly /DMyAppVersion=0.1.5 installer\MoFu.iss
# (đưa cả MoFu-Update-<bản>.exe và mã của nó trong SHA256SUMS.txt lên Release)
```

`bundle_models.py` chép đúng các model cần và thay bộ thư viện C++ cũ đi kèm Python 3.11 bằng bản mới của Windows (bản cũ làm `onnxruntime` sập). Trình cài đặt dùng [Inno Setup](https://jrsoftware.org/isinfo.php): `ISCC /DMyAppVersion=0.1.5 installer\MoFu.iss`.

Kiểm thử: `uv run python -m unittest tests.test_mofu`.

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
docs/                video demo
```

## Giấy phép và ghi công

Mã nguồn theo giấy phép trong `LICENSE`. **Model có giấy phép riêng**:

- Detector YOLO (`lordtrilink`): **CC BY-NC-SA 4.0**, chỉ dùng phi thương mại, nên MoFu cũng chỉ dùng phi thương mại.
- `hayai-ocr`, `ogkalu/comic-text-and-bubble-detector`, PaddleOCR-VL manga fine-tune của `sorryhyun`: Apache-2.0. llama.cpp: MIT.
- Bảng cách đọc chữ Hán lấy từ KANJIDIC2 (CC BY-SA 4.0).

Cảm ơn các tác giả những model trên và tác giả ObyG: MoFu chỉ ghép chúng lại và thêm phần gắn furigana, bố cục và giao diện.
