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
- **Bộ đo mở rộng bản `0.2.5` (`253` trang = `227` trang furigana + `26` trang thứ tự khung):** `0` trang lỗi, tốc độ trung bình `4,78` giây/trang (trung vị `3,86`, `p90 = 8,11`).
  - **Furigana (`227` trang = `160` cũ + `67` mới nhiều ca khó):** đạt **`2127/2208` (`96,33%` nhãn chắc chắn)** — gồm `160` trang cũ (`1922/1987`) và `67` trang mới chứa nhiều ca khó/giới hạn cứng (`205/221 = 92,76%`). Quy về cùng mẫu số đủ `2018` trên `160` trang cũ như `v0.2.0`/`v0.2.4` (`1959/2018`, dư `38`): lượt chạy `253` trang đạt `1956/2018` (dư `41`); sau khi siết điều kiện nới khung dọc không ăn vào viền đen đặc, trang bị ảnh hưởng trực tiếp phục hồi về `25/26` (`+2` đúng, `-2` dư), đưa tổng kết về **`1958/2018` (`97,03%`, dư `39`)** — ngang `v0.2.4` trong biên dao động của VLM.
  - **Thứ tự đọc theo khung tranh (`26` trang / `21` trang có từ 2 câu trở lên, `11` bộ truyện):** **`17/21` trang đúng tuyệt đối**, **`99,29%` (`704/709` cặp)** — gồm `16` trang màu nước viền nâu (`10/11` trang đúng, `316/317 = 99,68%`) và `10` trang đen trắng đa bộ (`7/10` trang đúng, `388/392 = 98,98%`).
- **Hồi quy mở rộng bản `0.2.7` (`253` trang = `227` trang furigana + `26` trang thứ tự khung):** `0` trang lỗi, `0` lần `HTTP 500`, tốc độ trung bình **`4,28` giây/trang** (trung vị `3,64`, `p90 = 7,27`, chậm nhất `22,91`).
  - **Furigana (`227` trang):** **`2136/2208` (`96,74%` nhãn chắc chắn, tăng `+9` so với `0.2.5`, dư `60`)** — gồm `160` trang cũ (`1926/1987 = 96,93%`; quy về mẫu số đủ `2018` đạt **`1958/2018 = 97,03%`**, dư `39`) và `67` trang mới khó (**`210/221 = 95,02%`**, tăng `+5` so với `0.2.5`).
  - **Thứ tự đọc theo khung tranh (`26` trang / `21` trang có từ 2 câu trở lên):** giữ nguyên **`17/21` trang đúng tuyệt đối**, **`99,29%` (`704/709` cặp)**.
- **Bộ nghiệm thu kín `gold_v2` bản `0.2.7` (`86` trang = `78` trang truyện + `8` trang bìa/quảng cáo/khác):** `0` trang lỗi, tốc độ trung bình **`4,14` giây/trang** (trung vị `3,51`, `p90 = 7,06`, chậm nhất `14,52`).
  - **Cách chấm mù:** các trang được lấy mẫu và loại trùng với `TEST`/`temp` bằng dhash (bỏ trang trùng, bản dịch không phải tiếng Nhật và trang bị từ chối). **2 subagent Claude Sonnet** chấm độc lập hoàn toàn (đã kiểm tay nghề trước trên 20 trang có đáp án: cả hai đạt `222/222` furigana, thứ tự `256/256` và `271/272` cặp; trước khi gộp hai người khớp `2233/2239` cặp thứ tự, SFX khớp `93` lệch `8`, free-text khớp `64` lệch `7`), và **1 subagent Claude Sonnet** phân xử 26 trang lệch. Tác giả không biết ảnh nào được lấy, chỉ phân xử 1 ca biên `either`, và **tuyệt đối không sửa code theo từng trang của bộ này**.

  | Nhóm | Số trang | Thứ tự đọc (câu / cặp / trang đúng hết) | Free-text (tìm thấy / đúng chữ khớp) | SFX vị trí (+ nhận thành thoại) | SFX đúng chữ (`text_agreed`) |
  |---|---:|---|---|---|---|
  | **Tất cả truyện** | 78 | `525/535` (`98,13%`) · `2047/2090` (**`97,94%`**) · `57/70` | `57/61` (**`93,44%`**) · `45/52` (`86,54%`) | `74/87` (**`85,06%`**) `(+9)` | `43/56` (`76,79%`) |
  | **Bộ truyện mới (`new_series`)** | 29 | `195/198` (`98,48%`) · `731/757` (**`96,57%`**) · `19/26` | `21/23` (**`91,30%`**) · `16/18` (`88,89%`) | `30/36` (**`83,33%`**) `(+5)` | `20/24` (`83,33%`) |
  | **Cùng bộ, trang mới** | 49 | `330/337` (`97,92%`) · `1316/1333` (**`98,72%`**) · `38/44` | `36/38` (**`94,74%`**) · `29/34` (`85,29%`) | `44/51` (**`86,27%`**) `(+4)` | `23/32` (`71,88%`) |

- **Hồi quy bản `0.2.8` (`253 + 86` trang, `0` lỗi):**
  - `253` trang mở rộng giữ nguyên **`2136/2208` (`96,74%`)** furigana và **`704/709` (`99,29%`, `17/21`)** thứ tự khung.
  - `gold_v2` (`78` trang truyện): giữ nguyên **`2047/2090` (`97,94%`, `57/70`)** thứ tự đọc, **`57/61` (`93,44%`)** free-text, **`74/87` (`85,06%`)** vị trí SFX; chữ SFX (`text_agreed`) tăng từ `43/56` lên **`44/56` (`78,57%`, `+1`)**.

- **Bản `0.2.10` (`100` trang của bộ `gold_v4`, `0` lỗi):** đây là nửa mở của bộ, tức các trang đã được xem trong lúc sửa lỗi, nên kết quả trên trang lạ có thể thấp hơn.

  | Loại chữ | `0.2.8` | `0.2.10` |
  |---|---:|---:|
  | Thoại | `673/717` | `697/717` |
  | Lời dẫn | `97/106` | `102/106` |
  | Chữ ngoài bóng | `107/137` | `122/137` |
  | Biển hiệu | `23/75` | `39/75` |
  | SFX | `274/315` | `293/315` |
  | Furigana | `777/827` | `814/828` |
  | Trang đúng thứ tự đọc | `89/100` | `100/100` |

  - Bộ `253` trang (đo được `252`): furigana **`2217/2237`**, thứ tự khung đúng `21/21` trang (`0.2.9` đúng `20/21`; đọc lại cả hai bộ, ngoài thứ tự của trang đó chỉ khác thêm một dấu gạch).
  - Tốc độ: `6,6` giây/trang trên `100` trang, `5,7` giây/trang trên `252` trang (RTX 3070 Laptop).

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

## Bản thử `0.3.0` nặng (chưa phát hành)

> Đây là bản thử, **không tải về được**. Các số dưới đây không phải của bản MoFu đang phát hành. Ghi lại vì tới giờ đây là bản đọc đúng nhất đã đo, và vì nó cho thấy cái gì làm app chậm.

Bản này thêm hai model nhẹ: **Moji v5** (dò chữ, 41 MB) và **PP-OCRv6 manga** (đọc từng dòng, 21 MB). Nó cũng thêm nhiều bước soát lại những chỗ còn ngờ.

### Kết quả trên bộ `gold_v4` (200 trang, 60 truyện)

Bộ chia theo truyện. **Nửa mở** (100 trang) dùng để tìm và sửa lỗi, nên điểm đẹp hơn thực tế. **Nửa kín** (100 trang) không dùng để sửa app, nên gần với trang lạ hơn.

| Loại chữ | Nửa mở: `0.2.8` | Nửa mở: bản thử | Nửa kín: `0.2.8` | Nửa kín: bản thử |
|---|---:|---:|---:|---:|
| Thoại | `673/717` | `711/717` | `611/652` | `628/652` |
| Lời dẫn | `97/106` | `106/106` | `71/72` | `71/72` |
| Chữ ngoài bóng | `107/137` | `129/137` | `114/155` | `124/155` |
| Biển hiệu | `23/75` | `41/75` | chưa soát | chưa soát |
| SFX | `274/315` | `306/315` | chưa soát | chưa soát |
| Furigana | `777/827` | `826/829` | `488/524` | `497/524` |
| Trang đúng thứ tự đọc | `89/100` | `100/100` | `91/100` | `95/100` |

- **Đáp án do AI soạn, có người soát lại:** hai lượt Claude Sonnet chép độc lập, không thấy kết quả của MoFu; lượt thứ ba phân xử chỗ lệch. Sau đó người làm app tự xem lại trên ảnh những chỗ app và đáp án khác nhau, và các chỗ mơ hồ. Chỗ app và đáp án giống nhau thì không soát từng chỗ, nên lỗi mà cả hai cùng mắc có thể chưa lộ ra.
- **Nửa kín có sửa đáp án sau lần chấm đầu**, khi xem những chỗ app và đáp án khác nhau; app không sửa theo. Lần chấm đầu, `0.2.8` → bản thử: thoại `599/644` → `613/644`, lời dẫn `68/71` → `68/71`, chữ ngoài bóng `109/155` → `119/155`, furigana `488/525` → `496/525`, thứ tự `80/100` → `84/100`.
- Biển hiệu và SFX của nửa kín chưa có người soát đáp án nên không đưa số.

### Vì sao chậm

Trên cả 200 trang, bản thử mất trung bình khoảng **13,4 giây/trang**, còn `0.2.8` khoảng **4,0**.

**Nguyên nhân chính là số bước soát lại, không phải số model hay cỡ model:**

| Trên 100 trang nửa mở | Giây/trang |
|---|---:|
| Bản đầu của `0.2.9`: model cũ, ít bước soát | 4,0 |
| Mã của bản thử, **vẫn chỉ model cũ**, đủ bước soát | 9,8 |
| Bản thử đủ model mới | khoảng 11–13 |

- Cùng bộ model cũ, chỉ thêm bước soát đã tăng từ 4,0 lên 9,8 giây. Hai model mới chỉ thêm khoảng 1–3 giây.
- Mỗi chỗ còn ngờ bị đọc lại nhiều lần: cắt sát hơn, tách từng cột, xoay thẳng, nắn nét nghiêng, rồi so phiếu giữa các model. Một lượt đọc của hayai trên CPU chỉ khoảng 0,15–0,2 giây, nhưng cộng lại chiếm 8,3 trong 13,1 giây ở lần đo từng bước.
- Một phần là lỗi cài đặt: chế độ tiết kiệm bộ nhớ bật nhầm trên máy đo, tốn khoảng 1,4 giây/trang mà không đọc tốt hơn. `0.2.9` đã sửa chỗ này, cho hayai đọc trước những mẩu chắc chắn sẽ cần, và bớt vài bước chậm.
- **Cách giảm có ích nhất:** cho model đọc dòng rất nhẹ (vài phần nghìn giây) xem trước, model nặng hơn chỉ soát lại khi nó thấy khác.
- **Không tắt bớt theo độ tự tin được:** `コミコミ` viết nghiêng bị đọc thành `フミコミ` với độ chắc 0,89. Hai model cùng đọc giống nhau cũng có lúc cùng sai.

### Các bước soát có ích

- **Chữ nghiêng** (`早乙女`, `コミコミ`, `その上に`): tách từng dòng, xoay thẳng, nắn nét nghiêng rồi đọc lại. Chỉ đổi khi hai model cùng đọc ra chữ mới.
- **Một cột viết tay ngả khác các cột bên cạnh** (`も――っ`): đọc riêng cột đó thì hayai chắc 0,99, đọc cả bong bóng thì chỉ 0,10.
- **Chữ lặp** (`グマ゙アアア`): hayai hay đếm thừa, nên theo số đếm khi hai model kia cùng đếm một số.
- **Chữ Hán hayai không biết** (`宥`): hỏi PaddleOCR-VL ở 5 cỡ lề, chỉ đổi khi cả 5 giống nhau và hợp với furigana in bên cạnh.
- **SFX nét răng cưa** (`ギュ`): làm mờ nhẹ ảnh rồi mới đọc. Chỉ dùng khi không lần đọc nào chắc, vì làm mờ hay hỏng các SFX khác.
- **Dấu `゙` đứng lẻ:** hayai hay thêm dấu này. App nhìn lại 6 lần, thấy từ 2 lần mới giữ.

### Những ca đã thử mà vẫn chưa đọc được

| Ca | Vì sao khó |
|---|---|
| `婕妤` (chữ Hán rất hiếm) | có lúc nhận ra từng chữ, hiếm khi đúng cả từ (PaddleOCR-VL 3/36 lần); app không biết lần nào đúng |
| `目立《めだ》` | một nét của cảnh nền rơi đúng giữa hai chữ furigana cao khoảng 8 px; app để trống chứ không ghi sai |
| `ちゃわんに` viết tay | `ん` nhỏ lọt vào trong `に` và dính nét, model thấy hai chữ như một |
| `梅ひじきおにぎり` | chữ rỗng viền, vẽ cách điệu; đủ khung vẫn 0/18 ở cả ba model |
| `ピキィィン‥` | một SFX mà mỗi chữ nằm một nơi, qua hai khung tranh |
| `えー♥` | hình tim chỉ khoảng 5 px |
| `やっば` | hayai và PaddleOCR-VL đều đọc `やっぱ`; PP-OCRv6 đúng 2/6 cách cắt |
| Tiếng hò hét rải rác trên tranh | nét tốc độ cắt ngang chữ |

`漁師` bị gạch chéo thì có lúc đọc được nhưng không ổn định. `うそー！` rất nhỏ và mờ: quét cả trang không thấy, khoanh tay đúng 5/15 cỡ khung.

### Từ bản thử đến `0.2.13`

`0.2.9` dùng chung mã với bản thử nhưng chỉ chạy model cũ và bớt vài bước chậm. Các bản sau sửa thêm những lỗi mà bản thử **chưa có bản sửa**: thứ tự hai cột bong bóng cạnh nhau (`0.2.10`), đoạn văn dài bị cắt đôi và lỗi chứng chỉ khi tải model (`0.2.11`), báo rõ lúc nạp model (`0.2.12`), chữ nghiêng trong khung kẻ tay (`0.2.13`).

Vì vậy số ở trên không phải điểm của `0.3.0` sau này. Bản đó sẽ làm từ `0.2.x` mới nhất, chỉ gọi model mới ở dòng còn ngờ, rồi đo lại từ đầu trên nhiều trang hơn.

## Hạn chế đã biết

### 1. Giới hạn quét tự động — bỏ sót hoặc đọc sai/thiếu

> **✓ Khoanh vùng thủ công cứu được:** Các trường hợp dưới đây quét toàn trang dễ sót hoặc đọc sai/thiếu, nhưng **khoanh tay đúng vùng (xoay khung hoặc kéo 4 góc ôm sát mặt phẳng chữ)** sẽ giúp app đọc lại chính xác. Ảnh minh hoạ là khung thật chụp trực tiếp từ MoFu.

| Trên trang | Tình huống | Cách xử lý |
|---|---|---|
| ![chữ mặt phẳng 3D](media/mau/loai1_3d.png) | Chữ nằm trên mặt phẳng nghiêng 3D (`#3 → 真理峰探偵学園`) | Quét tự động vẫn bắt ra khung 2D nhưng đọc sai hoặc thiếu chữ (vướng nền chéo); khoanh tay kéo 4 điểm góc bám sát mặt phẳng chữ để duỗi thẳng và đọc đủ |
| ![hộp tít tách xa nền tối](media/mau/loai1_hop_tach.png) | Hộp tít đen tách xa thân chữ trên nền tối (`熱愛`, khoanh hồng) | Quét toàn trang bỏ sót hộp tách rời; khoanh vùng thủ công đọc được |
| ![bảng nghiêng](media/mau/loai1_bang_nghieng.png) | Bảng nghiêng (`1位`–`6位`, và chữ xoay 90°/lật ngược) | Tự quét hoặc khoanh tay 4 góc ôm sát mặt bảng đều tách được hàng (từ `v0.2.2`, bảng còn có thể lẫn nhẹ nhãn lề trái như `41-60`); với chữ xoay ngang/ngược, khoanh tay (từ `v0.2.4`) tự xoay đọc lại được |
| ![chữ text_free nét bút](media/mau/loai1_textfree.png) | Chữ ngoài bóng thoại (`text_free`) nét bút lớn trên nền tốc độ (`#19 → 大渋滞`) | Khoanh tay xoay góc bám sát cụm chữ để đọc đúng |
| ![chữ viết tay trên da](media/mau/loai1_viet_tay.png) | Chữ viết tay vẽ trực tiếp lên da hoặc đồ vật (`#7 → 広井翔也`) | Khoanh tay xoay góc quanh dòng chữ viết tay |
| ![chữ trắng nền chấm bi](media/mau/loai1_cham_bi.png) | Chữ trắng vẽ trang trí trên nền chấm bi (`#7`, `#8 → どき`) | Khoanh tách riêng từng chữ/hình tim để bước làm mờ chấm bi xử lý |
| ![SFX lớn bị nhân vật cắt ngang](media/mau/loai1_cat_ngang.png) | SFX/chữ lớn bị nhân vật chen cắt ngang (`S7 → デデン`) | Quét tự động bỏ sót hoặc tách rời từng mảnh; khoanh tay xoay khung ôm trọn cụm chữ vẫn đọc ra `デデン` |
| ![chữ bị hình trang trí đè](media/mau/loai1_bi_che.png) | Chữ cách điệu nghiêng bị hình trang trí đè ngang (`#9 → 蒼星ミラ`) | Quét tự động đọc thiếu chữ cuối (`蒼星ミ`); khoanh tay xoay theo góc chữ đọc chuẩn `蒼星ミラ` |

- **Chữ nghiêng hơn ~30 độ hoặc nằm trên mặt phẳng 3D:** quét tự động vẫn có thể bắt ra khung chữ nhật 2D nhưng đọc sai hoặc thiếu chữ (xem [thử nghiệm xoay](#chữ-nghiêng-và-xoay)); khi khoanh vùng thủ công, xoay khung hoặc kéo 4 điểm góc bám sát mặt phẳng chữ sẽ duỗi thẳng và đọc đủ hơn.
- **Bảng nghiêng và chữ xoay 90°/lật ngược:** bảng không có furigana cần kéo 4 góc ôm sát mặt bảng; **bảng có furigana hiện đọc kiểu cũ chưa tách từng hàng**.
- **Hộp tít tách xa trên nền tối:** ví dụ hộp `熱愛` cách xa phần chữ chính trong tít báo thường bị bỏ sót khi quét tự động; khoanh vùng thủ công sẽ đọc được.
- **Chữ ngoài bóng thoại (`text_free`) cỡ lớn hoặc cách điệu trên nền tốc độ/hoa văn** (ví dụ `大渋滞`): quét toàn trang dễ bỏ sót do detector chấm độ tin cậy rất thấp; khoanh vùng thủ công sẽ đọc lại được.
- **Chữ viết tay tự nhiên vẽ trực tiếp trên da hoặc đồ vật** (ví dụ ghi chú mực trên lòng bàn tay): quét toàn trang thường không nhận ra là khung chữ; khoanh vùng thủ công thì đọc được.
- **Chữ trắng vẽ trang trí trên nền chấm bi (halftone)** (ví dụ `どき` trắng trong hình tim chấm bi): quét toàn trang thường bỏ qua; khoanh vùng thủ công có bước làm mờ nền chấm bi thì đọc lại được (**điều kiện:** khoanh tách riêng từng chữ/hình tim, không gộp nhiều khung chung một hình chữ nhật lớn).

### 2. Giới hạn cứng (đã thử cả khoanh tay xoay sát / tách riêng nhưng model vẫn chưa cứu được)

| Trên trang | Tình huống | Vì sao chưa cứu được |
|---|---|---|
| ![chữ hiếm rỗng viền mảnh](media/mau/loai2_chu_rong.png) | Chữ Hán hiếm `餞` rỗng viền mảnh trên nền sáng (`#20 → 食`) | Kể cả đã xoay khung thật sát, cả bộ đọc từng ký tự lẫn VLM đều chỉ nhận ra bộ thủ (`食`) thay vì `餞` (`の` và `文` khoanh riêng vẫn đọc được) |
| ![thứ tự hộp suy nghĩ chéo](media/mau/loai2_thu_tu_cheo.png) | Hộp suy nghĩ / dẫn chuyện đặt lệch tâm trong cùng khung (`11`/`12`/`13`) | App xếp trung thực theo tọa độ vật lý nên đôi khi đảo nhẹ mạch 2 câu chéo nhau (`11 → 12 → 13` thay vì `11 → 13 → 12`) |

- **Chữ tiêu đề cỡ rất lớn, chữ cách điệu, chữ vỡ kính** (bìa, tựa chương): hay bị bỏ sót, vỡ thành mảnh hoặc đọc sai; đôi khi còn gắn cách đọc không hề có trong truyện. Detector *có thấy* chữ lớn nhưng chấm độ tin cậy thấp nên bị loại.
- **Chữ Hán hiếm nét rỗng viền mảnh nhạt màu trên nền sáng** (ví dụ riêng chữ `餞` trong `餞の文`): cả bộ đọc từng ký tự lẫn model VLM đều không nhận đúng chữ hiếm này (`の` và `文` khoanh riêng vẫn đọc được); cần tự sửa tay.
- **Chữ bị hình trang trí đè ngang nét** (ví dụ `ラ` trong `蒼星ミラ` bị cánh ngôi sao che): quét tự động dễ đọc thiếu chữ bị che, nhưng khoanh tay xoay sát theo góc chữ có thể đọc lại được (xem mục 1).
- **Chữ lớn hoặc SFX bị hình vẽ, khuôn mặt hay thân nhân vật chen cắt ngang giữa từ** (ví dụ `デデ … ン`): quét toàn trang dễ bỏ sót hoặc tách rời; khoanh tay xoay khung ôm trọn cụm chữ có thể cứu được (xem mục 1), nếu khó hơn thì tách từng chữ hoặc gõ tay.
- **Ảnh độ phân giải thấp** (ngang khoảng 700 px): furigana đọc kém rõ hoặc dễ bị bỏ sót; có bản nét hơn thì nên dùng.
- **Khối tiêu đề cỡ rất lớn (từ `500 px` trở lên) có furigana nhỏ kèm nền rối** (ví dụ `こい`/`よ` trên `恋と呼ぶにはささやかですが`): **chưa phải giới hạn cứng của model**, mà do ở kích thước `1×` (`683×593 px`) VLM nằm sát ranh giới nhạy từng pixel nên hay trả rỗng (`x2` lệch `5 px` là đổi kết quả). Thử thu nhỏ chính khung đó về khoảng `0,4×` (`273×237 px`) thì model đọc ra thẳng `こい`/`よ`; hướng thử nghiệm nhánh thu nhỏ 1 lần đang được ghi nhận để đo lại trên đủ `227` trang ở bản sau.
- **Nhãn chữ viết tay siêu nhỏ kèm mũi tên ngoài bóng thoại** (ví dụ `スウェットC`): quét tự động dễ chấm độ tin cậy thấp, cần khoanh tách tay nếu muốn đọc.
- **Khung chữ sát tay chibi hoặc vạch tia nhấn mạnh** (ví dụ `すぐ戻る!`): chữ đọc đúng nhưng khung có thể ôm nhẹ nét vẽ kế bên để không cắt mất dấu `!!` hay furigana ở trang khác.
- **Thứ tự thoại trong khung lớn không có vạch kẻ chia cảnh** hoặc **hộp suy nghĩ / dẫn chuyện đặt chếch lệch tâm**: app sắp xếp trung thực theo tọa độ tâm khung nên đôi khi có thể đảo nhẹ thứ tự hai câu chéo nhau (giữ tự nhiên thay vì ép luật gây hỏng bóng thoại hẹp dọc).
- **SFX cỡ lớn** đôi khi bị tách từng chữ; một số SFX nhỏ bị nhầm với nét vẽ (tim, mắt, số trang).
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
