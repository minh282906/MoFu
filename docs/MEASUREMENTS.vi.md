# MoFu: đo đạc và thử nghiệm

[Về README](../README.vi.md)

## Tốc độ

Đo ngày 14/12/2026 với bản `0.1.5` trên 12 bộ truyện bản số (ảnh ngang 726–1445 px). Máy có RTX 3070 Laptop (8 GB) và CPU 16 luồng (app dùng một nửa), model đã nạp sẵn. Truyện ngắn đo hết; volume trên 150 trang lấy ngẫu nhiên 30 trang.

**36 trang (3 trang ngẫu nhiên mỗi bộ), đo cả bốn kiểu trên cùng trang, giây mỗi trang:**

| | Chạy bằng card đồ hoạ | Chỉ chạy bằng CPU |
|---|---|---|
| **Tắt đọc furigana** | **2,1** | **3,0** |
| **Bật đọc furigana** | **2,8** | **21** (trung vị 16,5; chậm nhất 67) |

**Cả 353 trang, chạy bằng card:** trung bình 2,2 giây khi tắt furigana, 2,9 giây khi bật (trung vị 2,4; chậm nhất 12,3), 0 trang lỗi. Giữa các bộ chênh từ 1,6 đến 5 giây, tuỳ lượng chữ và furigana.

Một tập 200 trang furigana dày đã đo trước đó (bản cũ hơn, bằng card): trung bình 6,3 giây/trang, trang nặng nhất 30,5 giây.

Nguyên nhân chậm chủ yếu là do **đọc furigana**: model đọc furigana khá nặng, không có card thì phải chạy trên CPU. Ngoài ra trên trang đông chữ, app còn phải đọc nhiều dải chữ nhỏ để biết furigana đứng cạnh chữ nào (xem [thử nghiệm](#các-thử-nghiệm-và-vì-sao-chọn-như-hiện-tại)).

## Độ chính xác

- **Khung chữ và chữ chính tiếng Nhật** (kể cả chữ viết tay) khá tốt trên nhiều bộ truyện; bóng thoại gần như không sót. Phần này chưa đo lại đợt này.
- **Furigana**, thi mù ngày 14/12/2026: 100 trang lấy ngẫu nhiên từ 9 bộ truyện app chưa từng được thử (ảnh ngang 835–1445 px), 1387 cách đọc in sẵn:

| Kết quả | Số cách đọc |
|---|---|
| Đúng | 1317 (**khoảng 95%**) |
| Sót | 47 |
| Sai | 23 |

  Ngoài ra app gắn thêm 1 cách đọc không hề in. Lỗi dồn vào vài trang: hơn nửa số chỗ sót và sai nằm ở 5 trang, phần lớn là trang mở đầu, giới thiệu chap.

  Ảnh nhỏ là chỗ yếu: ở một đợt đo trước, bộ ảnh ngang 726 px chỉ đúng khoảng 82%, các bộ nét hơn khoảng 98%.

  **Cách chấm:** một subagent dùng model Claude Opus chép lại mọi furigana từ ảnh mà không được xem kết quả của app; chỗ lệch được một subagent Opus khác xét lại, cũng không biết bên nào là của app; chỗ còn không chắc thì người làm app tự phân xử. Chỉ tính chữ in phía trên hoặc bên cạnh chữ gốc là furigana. Chỗ cả người chấm lẫn app cùng bỏ qua thì không lộ ra, nên số thật có thể thấp hơn chút.

- Chỉ đọc cách đọc **thực sự được in**. App không đoán cách đọc cho chữ không có furigana.
- **Đo hồi quy bản `0.2.0` (160 trang chuẩn = `100 CHECK + 60 TEST`, `2018` cách đọc in sẵn):** số cách đọc khớp chuẩn tăng từ `1936/2018` (`v0.1.11`, `35` nhãn dư/lệch) lên **`1959/2018`** (`38` nhãn dư/lệch, tăng ròng **`+23`**: `CHECK 1333/1380`, `TEST 626/638`).

### Ví dụ

Lấy từ một đợt đo trước (12 bộ khác), cắt đúng theo khung app vẽ, cỡ gốc (trang rộng 726–1125 px).

| Trên trang | Loại | App đọc |
|---|---|---|
| ![đúng](media/mau/dung.png) | Đúng | cả 8 cách đọc đúng |
| ![sót 1](media/mau/sot_1.png) | Sót | không gắn `こと` cho 事 |
| ![sót 2](media/mau/sot_2.png) | Sót | không thấy cách đọc nào; ảnh trang nhỏ (ngang 726 px) |
| ![sai 1](media/mau/sai_1.png) | Sai | in là `どお`, app đọc `とお` (mất dấu ゛) |
| ![sai 2](media/mau/sai_2.png) | Sai | đọc đúng `かくぶ` nhưng chữ chính 各部 bị đọc thành 名部 |
| ![thêm thừa](media/mau/thua.png) | Thêm thừa | tiêu đề không in furigana. Chữ 生 bị che một phần, app đọc thành 後 rồi gắn thêm hai cách đọc `にも` không hề có |

## Hạn chế đã biết

- **Chữ tiêu đề cỡ rất lớn, chữ cách điệu, chữ vỡ kính** (bìa, tựa chương): hay bị bỏ sót, vỡ thành mảnh hoặc đọc sai; đôi khi còn gắn cách đọc không hề có trong truyện. Detector *có thấy* chữ lớn nhưng chấm độ tin cậy thấp nên bị loại.
- **Chữ lớn bị hình vẽ hoặc khuôn mặt nhân vật chen cắt ngang giữa từ** (ví dụ hai chữ trắng tách xa nhau qua mặt người): cả hai bộ dò khung gần như bỏ qua và bộ đọc cũng khó đọc gộp thành một khung; cần khoanh tách riêng từng chữ hoặc gõ tay.
- **SFX cỡ lớn** đôi khi bị tách từng chữ; một số SFX nhỏ bị nhầm với nét vẽ (tim, mắt, số trang).
- **Chữ nghiêng quá khoảng 30 độ** hoặc nằm trên mặt phẳng nghiêng 3D: nhận diện tự động còn yếu (xem [thử nghiệm xoay](#chữ-nghiêng-và-xoay)), nhưng bạn có thể khoanh vùng thủ công rồi xoay khung hoặc kéo 4 điểm góc bám sát chữ nghiêng 3D để duỗi phẳng trước khi đọc.
- **Ảnh nhỏ** (ngang khoảng 700 px): furigana đọc kém rõ; có bản nét hơn thì nên dùng.
- Hộp suy nghĩ / dẫn chuyện đặt chếch hoặc bên dưới bóng thoại trong cùng một khung tranh lớn đôi khi có thể xen thứ tự với bóng thoại kế cận theo tọa độ tâm khung (app giữ sắp xếp trung thực theo tọa độ thay vì gộp đoán mò).
- Chữ mờ dày trên màn hình/diễn đàn, nhiều bình luận chồng nhau: có thể gộp hoặc sai thứ tự.
- Chỉ tiếng Nhật. Tiếng Anh/Việt không được tối ưu (đọc ra rác ở vài thử nghiệm).
- Chưa ký số.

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
- **AnimeText** (YOLO + AnimeText-m cỡ 640) bắt được biển thư viện mà YOLO bỏ sót và nhẹ hơn, nhưng mất tên tác giả và một SFX, lại thêm khung số trang: **tạm bỏ qua**.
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

Thi mù 8 truyện lạ (71 furigana): MoFu 65/71, MoFu **không** có model furigana 43/71. Trên 16 trang furigana khó: MoFu 312/327 (sai 6).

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

Một bộ ảnh tổng hợp (font OFL, script tạo và chấm nằm ở [`benchmarks/rotation`](../benchmarks/rotation)) cho thấy hayai đọc **đúng 100% khi nghiêng đến 30 độ, 27% ở 45 độ, 0% ở 60/90/180/270 độ**; phối cảnh bị nghiêng 50%. Detector vẫn thấy khung ở mọi góc nhưng app không chỉnh hướng.
- Dùng mask của comic-text-detector + xoay thẳng + đọc lại: đọc đúng 想像力, リズム, 曲想..., nhưng sau lọc chỉ đạt khoảng 50% độ chính xác và lợi chừng 2-3 từ trên 11 trang: **không đưa vào app**.
- Tiền xử lý ảnh màu (xám, CLAHE, nhị phân thích nghi...) trên một bìa màu: không phép nào hơn rõ rệt; chúng bổ sung nhau nhưng `新連載`, `第1話` không phép nào đọc được.

### Chữ cỡ lớn

Detector thấy chữ lớn nhưng chấm thấp (`恋の物語` 0,35, `新連載` dưới 0,25) nên bị loại dưới ngưỡng 0,45. Thử hạ ngưỡng cho khung lớn trên 70 trang: chỉ vớt thêm 10 khung, một nửa là dòng danh mục/chú thích bản quyền, vài ô là chữ vẽ giả; `新連載` vẫn không có khung. Cho VLM đọc lại khối lớn: không đều (đúng ở `原作…構成`, sai ở `爆`, `AAAA`). Gốc là **khung**, không phải bộ đọc: muốn tốt hơn cần một detector riêng cho chữ lớn và một bộ trang có đáp án.

### Tốc độ

- Đọc chữ và furigana **song song** (hai luồng): chương thử từ 64 giây xuống 54 giây.
- Detector trên **GPU**: 0,22 giây/trang (CPU: 2,0; card tích hợp AMD: 0,52) với khung giống hệt.
- Mặc định bộ đọc chạy CPU với bộ nhớ tối giản (tắt arena): app 1,1 GB thay 2,3 GB, chữ đọc ra giống hệt.
- Giai đoạn trước: 6,6 giây/trang → 3,5 giây/trang nhờ chỉ đọc dải khi cần; thêm song song → 3,0 giây/trang.
