# MoFu: cách hoạt động và model

[Về README](../README.vi.md)

## Mục tiêu

Mục tiêu theo thứ tự ưu tiên:

1. **Khung chữ đúng:** một khung bao một khối chữ, không bao cả bóng thoại hay nét trang trí; thoại tách nhóm thì thành mục riêng.
2. **Furigana đúng chỗ:** chỉ lấy furigana **thực sự được in**, gắn đúng vào chữ gốc.
3. **Đủ nhanh và đủ nhẹ** để chạy trên máy cá nhân.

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

**Nới khung cho furigana.** Model dò khung khoanh theo chữ chính, nên furigana ở mép ngoài hay bị khung cắt mất một phần hoặc nằm hẳn ngoài (đo trên 231 khối chữ dọc có furigana: 89 khối bị như vậy, gần 40%). App tự đo phần chữ nhỏ rồi nới khung cho ôm lấy nó:
- Chữ dọc thì tìm bên **phải**, chữ ngang thì tìm **phía trên**. Một dòng dài (rộng hơn cao 2,5 lần) được coi là chữ ngang; khối rộng hơn cao mà bên phải không có gì thì cũng tìm phía trên (bảng tên, tiêu đề hai dòng).
- Chỉ nới theo vệt chữ nhỏ đo được trên trang, và không lấn quá nửa khoảng tới khung bên cạnh.
- Khối không có chữ Hán lẫn cách đọc thì giữ nguyên. Tắt đọc furigana thì khung chữ dọc vẫn được nới như vậy.
- Khi đọc cũng thế: nếu model furigana không thấy gì ở một khối ngang, app đưa lại ảnh có thêm khoảng trống phía trên.

**Furigana** là phần mất nhiều công nhất:
1. Model furigana đọc cả khối và liệt kê các cách đọc nhỏ, nhưng **không nói chúng ứng với chữ nào**.
2. Một lần **khớp toàn cục bằng quy hoạch động** đặt từng cách đọc lên các "nguyên tử" của chữ gốc (từng chữ Hán, từng từ Latin, chỗ furigana in lên kana). Điểm dựa vào từ điển KANJIDIC2 (cách đọc có hợp chữ không), vị trí chữ nhỏ trên trang, và katakana gloss (như `発掘《マイニング》`).
3. Khi còn cách đọc chưa có chỗ, mới tìm các dải chữ nhỏ cạnh cột và **đọc từng dải bằng hayai** để xác định vị trí. Cách đọc nào không có bằng chứng (từ điển không biết **và** trang không có chữ nhỏ ở đó) bị bỏ vì thường là model bịa.
4. Furigana hiển thị theo từng chữ Hán khi tách được bằng bảng KANJIDIC2; chỉ đổi cách hiển thị, văn bản lưu vẫn theo từ.

**Bộ nhớ và phần cứng.** App tự chọn card đồ hoạ hay CPU cho detector theo bộ nhớ ảo còn trống; kiểm tra thử (`probe`) trước khi dùng. Bộ đọc hayai luôn chạy CPU (nửa số luồng, để máy không bị giữ ở mức tối đa). Model furigana là tiến trình riêng, được gắn vào Job Object của Windows nên tự tắt khi app tắt (kể cả khi bị kill). Góc dưới phải cửa sổ ghi từng phần đang chạy trên GPU hay CPU (rê chuột để xem tên card và lý do); nếu phải chạy CPU vì ít bộ nhớ, app tự chuyển dò khung sang card ở lần đọc sau khi đã đủ.

**Chống rác.** Bộ giải mã đôi khi lặp vô hạn (`アアアアア…`, `ミミミミ…`) hoặc nhả chuỗi Latin dài vô nghĩa: các khối này bị phát hiện, đọc lại ở cỡ khác, vẫn hỏng thì bỏ.

## Công nghệ

| Phần | Dùng gì |
|---|---|
| Giao diện | HTML/CSS/JS thuần trong cửa sổ [pywebview](https://pywebview.flowrl.com/) (dùng Microsoft WebView2 có sẵn trong Windows) |
| Lõi | Python 3.11; `numpy`, `Pillow`, `OpenCV` (headless) cho xử lý ảnh |
| Chạy model | `onnxruntime` (DirectML để chạy trên card đồ hoạ, CPU khi thiếu bộ nhớ) và `tokenizers` |
| Dò khung chữ & khung tranh | `JustANormalTinkerer/hayai-yolo26l-segmentation` (ONNX 4 lớp ở 1280 px) + `ogkalu/comic-text-and-bubble-detector` (RT-DETR) + `PaddlePaddle/PP-OCRv5_server_det` (bổ sung cột dài & SFX màu) |
| Đọc chữ | `hayai-ocr` v2.7 bản ONNX int8 (chạy CPU) |
| Furigana | PaddleOCR-VL 1.8 tinh chỉnh cho manga (`sorryhyun`), lượng tử hoá GGUF Q4_K_M, chạy bằng `llama-server` của llama.cpp trên Vulkan |
| Bảng cách đọc chữ Hán | KANJIDIC2 (đã rút gọn thành `readings.js`, 126 KB) |
| Bảng từ kiểm furigana | JMdict (đã rút gọn thành `words.txt.gz`, 1,2 MB) |
| Đóng gói | PyInstaller (thư mục), Inno Setup (trình cài đặt) |

Tổng model cần cho app khoảng **1,63 GB** trên ổ đĩa (`hayai-yolo26l-seg` 113 MB, `PP-OCRv5` 88 MB, `ogkalu` 168 MB, `hayai` int8 267 MB, model furigana 286 MB + projector 570 MB, llama.cpp khoảng 100 MB). Từ bản `0.2.6`, trình cài đặt và file zip không đóng gói sẵn model; lần đầu mở app sẽ tải một lần bộ đầy đủ (**Cơ bản** 547 MB + **Furigana** 804 MB) vào `%LOCALAPPDATA%\MoFu\models` (hỗ trợ tải tiếp và kiểm tra SHA-256; máy ít RAM/ổ đĩa có link nhỏ để chỉ tải gói Cơ bản). Các thư mục đã có sẵn `models\` cạnh `MoFu.exe` vẫn dùng trực tiếp như cũ.

### Vì sao chọn Python + WebView2 (không chuyển sang Rust / GUI thuần)

Câu hỏi này hay được đặt ra, nên ghi rõ lý do kỹ thuật ở đây:

- **Phần nặng vốn đã chạy bằng mã gốc (native).** `onnxruntime-directml` (C++), `llama-server.exe` / `llama.cpp` (C++), `OpenCV` / `numpy` / `Pillow` (C/C++) và `tokenizers` (Rust) mới là chỗ xử lý chính. Python chỉ là lớp keo điều phối (khoảng 5.800 dòng). Trong trung bình 4,78 giây mỗi trang, gần như toàn bộ thời gian nằm trong model; viết lại lớp keo bằng Rust chỉ bớt được vài chục mili-giây.
- **Dung lượng tải nằm ở model, không phải Python.** Riêng thư mục `models` đã chiếm khoảng 1,63 GB. Chuyển sang Rust không làm bộ cài nhẹ đi đáng kể vì model và các DLL gốc vẫn giữ nguyên.
- **Tốc độ thử nghiệm quan trọng hơn lúc này.** MoFu vẫn đang thử model mới và tinh chỉnh luật hình học / ghép furigana (`ruby.py`, `local_ocr.py`, `panels.py`). Python cùng hệ sinh thái CV/ML giúp sửa và đo lại nhanh hơn rất nhiều so với vật lộn với bản build DirectML/OpenCV trong Rust trên Windows.
- **Tauri vẫn dùng chính WebView2.** Chuyển từ `pywebview` sang Tauri không hề bỏ được WebView — chỉ là đổi lớp vỏ mỏng bọc ngoài WebView2 của Windows. Khác với Electron, `pywebview` cũng không đóng gói kèm cả trăm MB Chromium mà dùng sẵn WebView2 trên máy.
- **Vì sao không bỏ hẳn WebView để dùng Rust GUI thuần (`egui`, `iced`, `slint`, `gpui`…)?** Kể cả chọn lại từ ngày đầu, trọng tâm giao diện của MoFu vẫn là hiển thị chữ Nhật kèm **`<ruby>` furigana**, fallback font CJK, bộ gõ IME tiếng Việt/Nhật mượt, bôi đen/copy chữ liền mạch và công cụ vẽ khung đa giác 2D/3D trên ảnh. Trình duyệt vốn là công cụ mạnh nhất cho những việc đó; tự dựng lại từ đầu bằng thư viện GUI Rust vừa tốn rất nhiều công vừa khó đạt chất lượng tương đương.
- **Khi nào mới đáng dùng Rust:** chỉ khi đo đạc (profile) thấy một đoạn thuần Python thực sự gây nghẽn (lúc đó viết riêng module đó bằng Rust qua PyO3), hoặc khi `pywebview` gặp giới hạn không gỡ được về cửa sổ/đóng gói (lúc đó đổi riêng phần vỏ sang Tauri).

## Model có sẵn, giới hạn và lời mời

**Dự án này không có một model nào do mình train.** Mình không có máy, dữ liệu gán nhãn và ngân sách để train; vì vậy toàn bộ phần "thông minh" là các model công khai trên GitHub và Hugging Face của người khác, còn phần của MoFu là **keo dán**: hình học, luật, và các thuật toán nối kết quả của nhiều model lại với nhau.

Cụ thể, mỗi model chỉ làm đúng một việc, rồi code quyết định phần còn lại:

| Việc | Model | Code của MoFu làm gì thêm |
|---|---|---|
| Tìm khung chữ & khung tranh | `hayai-yolo26l-segmentation` + RT-DETR của `ogkalu` + `PP-OCRv5_server_det` | hợp các bộ khung, co khung `ogkalu` sát mực, tách cột dài & khối chấm (……), xếp thứ tự khung tranh lồng nhau, cứu chữ nền tối & SFX màu, lọc nét má hồng, chọn card đồ hoạ hay CPU |
| Đọc chữ | hayai-ocr | sắp thứ tự đọc theo khung tranh, tách/gộp thoại theo khoảng cách cột, chặn vòng lặp và chuỗi rác |
| Liệt kê furigana | PaddleOCR-VL tinh chỉnh cho manga | **khớp** từng cách đọc lên đúng chữ gốc (model chỉ trả một chuỗi, không nói đứng cạnh chữ nào) |
| Ý kiến thứ hai cho SFX | cũng PaddleOCR-VL | luật chọn giữa hai kết quả (chỉ đổi khi bộ đọc rõ ràng sai) |

Những gì các model **còn hạn chế**, thấy rõ trong lúc ghép:

- **Detector** (YOLO, RT-DETR): thoại và SFX nhỏ thì tốt; chữ **cỡ rất lớn / cách điệu / tiêu đề** (chữ bìa, chữ vỡ kính) bị chấm độ tin cậy thấp hoặc chỉ ra từng mảnh. Không phân biệt được loại chữ: thoại, SFX, tiêu đề, chữ trong tranh, ghi chú bên lề, chữ không cần dịch; đây là việc MoFu đang phải đoán bằng luật.
- **Bộ đọc chữ** (hayai): rất tốt với chữ thẳng, nhưng **đứng im ở 30 độ**: nghiêng 45 độ còn 27%, từ 60 độ trở đi gần như 0%, và khi không đọc được nó **không từ chối** mà trả về chữ Latin vô nghĩa. Đôi khi lặp vô hạn.
- **Model furigana** (VLM gần 1 tỉ tham số): đọc cả khối tốt, nhưng **không trả vị trí**, đọc từng dải nhỏ riêng lẻ thì thiếu ngữ cảnh và sai nhiều hơn bộ đọc chuyên dụng; ngốn khoảng 3 GB bộ nhớ và gần như bắt buộc phải có GPU để dùng được.
- **Gắn furigana vào chữ gốc:** model đang dùng chỉ liệt kê cách đọc, nên mình phải tự viết bước khớp. Bản v1 mới của `sorryhyun` (tháng 12/2026) đã ghi furigana ngay sau chữ Hán; mình chưa thử.

**Điều mình mong:**

- Nếu có model **tốt hơn** (detector chữ lớn và chữ cách điệu, bộ đọc chịu được xoay và phối cảnh, model đọc furigana kèm vị trí hoặc kèm chữ gốc, bộ phân loại loại chữ trong manga), hãy mở issue hoặc PR: MoFu được thiết kế để thay từng model một, mỗi model nằm sau một hàm nhỏ trong `src/mofu/core/`.
- Nếu bạn có điều kiện **train một model chuyên biệt hơn** thì đây là chỗ mình thấy lợi nhất: (1) detector/phân loại chữ cho manga gồm cả chữ lớn và chữ cách điệu, (2) bộ đọc chữ xoay/phối cảnh, (3) model xuất cặp *(chữ gốc, furigana)*. Mình để sẵn một [bộ đo xoay/phối cảnh tổng hợp](../benchmarks/rotation) (không dùng trang manga nào, font mở) và [bản thư gửi tác giả model](../benchmarks/rotation/message_to_authors.md) để ai cũng chạy lại được số liệu.
- Nếu bạn là tác giả của một trong các model trên và thấy MoFu dùng chưa đúng cách, cứ nói: mình rất sẵn lòng sửa.

**Mong mọi người cùng nâng cấp model.** Mình tin rằng một model chuyên biệt cho đúng việc này, nếu có đủ dữ liệu huấn luyện tốt, sẽ làm tốt hơn các API AI thương mại mà mọi người đang dùng, không chỉ về chi phí và quyền riêng tư mà cả độ chính xác trên đúng loại trang này: chữ dọc, furigana, chữ viết tay, tiếng động. Đó là niềm tin chứ chưa phải số đo; [các thử nghiệm](MEASUREMENTS.vi.md#các-thử-nghiệm-và-vì-sao-chọn-như-hiện-tại) là bằng chứng mình có cho đến giờ. Nếu bạn có thể góp **dữ liệu huấn luyện mà bạn có quyền chia sẻ, công gán nhãn, sức mạnh tính toán, hoặc một model tốt hơn**, hoặc chỉ cần thử MoFu trên các chương của bạn rồi báo chỗ nó đọc sai, hãy vào [thảo luận này](https://github.com/minh282906/MoFu/discussions/3), hoặc mở issue hay pull request. Mỗi khung sai hay chữ đọc sai bạn báo đều là một ví dụ huấn luyện cho người làm ra model tiếp theo.
