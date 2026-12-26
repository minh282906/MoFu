# MoFu: hướng dẫn dùng

[Về README](../README.vi.md)

## Cách dùng

1. **Mở chương:** mở thư mục hoặc kéo thả thư mục/ảnh vào cửa sổ (cũng có thể mở ảnh lẻ).
2. **Đọc:** đọc cả chương (từ 2 trang trở lên) hoặc đọc/đọc lại trang đang xem. Khi đang đọc cả chương, các nút chuyển trang bị khoá còn cột ảnh thu nhỏ vẫn cuộn tự do; kết quả hiện ra khi đọc xong hoặc khi bạn tạm dừng.
3. **Đọc thêm một vùng:** khoanh quanh chữ bị sót (có thể bật chế độ kéo thường trong Cài đặt), chỉnh lại khung ngay trên trang — bấm chọn khung, kéo bên trong để di chuyển, kéo 4 cạnh để đổi kích thước, kéo 4 chấm tròn ở 4 góc để bẻ tứ giác bám sát chữ trên mặt phẳng nghiêng 3D, hoặc rê ra ngoài góc để xoay (`Shift` khoá từng nấc 15°; tự hít quanh 0°/±90°/180°), hoặc giữ <kbd>Ctrl</kbd> + bấm chọn nhiều khung rồi xoá cùng lúc — sau đó bấm đọc các khung đã chọn (khung xoay và khung 3D sẽ giữ viền kết quả dạng đa giác ôm sát chữ; có nút *Dừng* khi đọc nhiều khung). Khi bật **Cài đặt → Chung → Chế độ nhà phát triển**, bạn còn có thêm **Thêm không đọc** (lưu thẳng khung vừa khoanh không cần OCR) và **Chỉnh khung** (kéo chỉnh lại khung có sẵn mà không mất chữ) để gán nhãn hoặc gửi `.mofu` kèm ảnh đóng góp dữ liệu (xem [Hướng dẫn đóng góp dữ liệu](CONTRIBUTING_DATA.vi.md)).
4. **Chỉnh tay:** bấm khung trên trang hoặc bấm số thứ tự để chọn dòng rồi sửa tại chỗ (dòng đang sửa hiện cả `《》`). Có thể chọn nhiều dòng liên tiếp hoặc rời để đổi thứ tự hoặc xoá hàng loạt, kéo cột số để sắp xếp lại, và hoàn tác / làm lại riêng theo từng trang trong phiên.
5. **Furigana, dịch & ghi chú:** nút **ふり** bật/tắt hiển thị furigana. Dưới mỗi câu có thể gõ bản dịch hoặc ghi chú (chọn câu là thấy ô trống; nút ghi chú trên thanh công cụ mở ô cho mọi câu). Ghi chú lưu cùng câu, đọc lại trang vẫn còn, có trong `.mofu` và `.txt`. MoFu không tự dịch.
6. **Lưu:** ghi thẳng `<tên thư mục>.txt` vào thư mục chương theo kiểu chữ đã chọn trong Cài đặt (kèm furigana hay chữ thuần; mở ảnh lẻ từ nhiều thư mục thì hỏi nơi lưu). Bấm nút Lưu trên thanh công cụ xổ menu 3 mục (**Lưu .txt**, **Lưu .txt thành…**, **Lưu dự án (.mofu)**) — file `.mofu` nằm cạnh ảnh, giữ chữ đã đọc và đã sửa, tự cập nhật từ đó về sau. App cũng tự nhận lại trang đã đọc theo nội dung ảnh, dù bạn đổi tên hay chuyển thư mục.
7. **Cập nhật:** có bản mới thì app báo một lần khi mở (bấm *Để sau* thì không báo lại bản đó); xem phiên bản và kiểm tra lại ở mục **Phiên bản** trên màn hình đầu, mục này có chấm khi còn bản mới. Các bản cập nhật chỉ sửa code thường khoảng 100 MB (giữ nguyên model cũ); các bản nâng cấp model (như `0.2.0`) sẽ tự mang và thay thế phần model mới.

Định dạng furigana trong file: `漢字《かんじ》`; khi cách đọc ứng với nhiều chữ liền nhau dùng `｜` đánh dấu đầu chữ gốc, ví dụ `｜今世《こんせ》のわたし`.

## Phím tắt & thao tác

### Mở, đọc & lưu

| Phím tắt / Thao tác | Chức năng |
| :--- | :--- |
| <kbd>Ctrl</kbd>+<kbd>O</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>O</kbd> (hoặc kéo thả) | Mở thư mục chương / Mở ảnh lẻ |
| <kbd>F5</kbd> / <kbd>Shift</kbd>+<kbd>F5</kbd> / <kbd>F6</kbd> | Đọc các trang chưa đọc (≥ 2 trang) / Đọc lại toàn bộ trang / Đọc hoặc đọc lại trang đang xem |
| <kbd>S</kbd> (hoặc nút **SFX** trên dòng) | Đổi nhanh dòng đang chọn giữa thoại và SFX (tắt sẽ trả về đúng vị trí cũ trong phiên) |
| Bấm tên ảnh ở thanh dưới | Mở thư mục chứa ảnh trong File Explorer và bôi sẵn đúng file |
| <kbd>Shift</kbd> + kéo chuột (hoặc <kbd>M</kbd>) | Khoanh vùng đọc chữ bị sót |
| Kéo khung / 4 cạnh / 4 điểm góc / góc ngoài | Di chuyển, kéo cỡ, bẻ tứ giác 3D theo 4 góc, hoặc xoay khung khoanh tay (giữ <kbd>Shift</kbd> xoay từng nấc 15°) |
| <kbd>Ctrl</kbd> + bấm nhiều khung rồi <kbd>Delete</kbd> | Chọn nhiều khung khoanh tay và xoá cùng lúc |
| <kbd>Space</kbd> / <kbd>Esc</kbd> | Đọc các khung đã khoanh / Xoá khung đang khoanh (hoặc bỏ chọn dòng) |
| <kbd>Ctrl</kbd>+<kbd>S</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>S</kbd> | Lưu thẳng `<tên thư mục>.txt` theo kiểu chữ trong Cài đặt / **Lưu .txt thành…** |
| <kbd>Ctrl</kbd>+<kbd>,</kbd> | Mở Cài đặt |

### Chỉnh sửa lời thoại

| Phím tắt / Thao tác | Chức năng |
| :--- | :--- |
| <kbd>↑</kbd> / <kbd>↓</kbd> | Di chuyển giữa các dòng thoại |
| <kbd>Shift</kbd> + bấm hoặc <kbd>Shift</kbd>+<kbd>↑</kbd> / <kbd>↓</kbd> | Chọn dải dòng liên tiếp (<kbd>Ctrl</kbd> + bấm chọn nhiều dòng rời) |
| <kbd>Enter</kbd> (hoặc bấm chữ / bấm đúp) | Mở sửa tại chỗ (hiện cả `《》`); khi đang sửa: <kbd>Enter</kbd> lưu & thoát, <kbd>Esc</kbd> huỷ phần vừa gõ |
| <kbd>Shift</kbd>+<kbd>Enter</kbd> | Xuống dòng trong cùng câu (cả ô thoại lẫn ô ghi chú) |
| <kbd>Backspace</kbd> (ở đầu dòng) | Gộp với dòng phía trên |
| <kbd>G</kbd> (khi đang chọn nhiều dòng) | Nhóm các dòng thành một câu, khung trên trang vẫn rời nhau; bấm lại để bỏ nhóm |
| <kbd>Ctrl</kbd>+<kbd>Enter</kbd> | Thêm dòng mới |
| <kbd>Ctrl</kbd>+<kbd>↑</kbd> / <kbd>Ctrl</kbd>+<kbd>↓</kbd> hoặc kéo cột số | Đổi thứ tự dòng / nhóm dòng đang chọn |
| <kbd>Delete</kbd> / <kbd>Ctrl</kbd>+<kbd>Delete</kbd> | Xoá dòng hoặc nhóm dòng đang chọn |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Y</kbd> (<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd>) | Hoàn tác / Làm lại (lưu riêng cho từng trang trong phiên) |
| Chuột phải vào dòng | Sao chép câu ở dạng chữ thuần (không kèm `｜《》`) |

### Điều hướng & hiển thị

| Phím tắt / Thao tác | Chức năng |
| :--- | :--- |
| <kbd>←</kbd> / <kbd>→</kbd> | Trang trước / Trang sau |
| <kbd>Ctrl</kbd>+<kbd>G</kbd> | Mở lưới chọn trang nhanh |
| <kbd>Ctrl</kbd>+<kbd>B</kbd> | Hiện / ẩn cột ảnh thu nhỏ |
| <kbd>R</kbd> / <kbd>B</kbd> | Bật / tắt hiển thị furigana (**ふり**) / Hiện hoặc ẩn khung chữ trên trang |
| <kbd>Ctrl</kbd>+<kbd>+</kbd> / <kbd>Ctrl</kbd>+<kbd>-</kbd> / <kbd>Ctrl</kbd>+<kbd>0</kbd> | Phóng to / Thu nhỏ / Vừa khung (hoặc lăn chuột / kéo ảnh) |
| <kbd>Ctrl</kbd> + lăn chuột (ở cột thoại) | Đổi cỡ chữ danh sách |
| <kbd>Ctrl</kbd>+<kbd>T</kbd> / <kbd>F11</kbd> | Đổi sáng–tối / Toàn màn hình |

## Chế độ trình duyệt

Bấm **biểu tượng quả địa cầu** trên thanh công cụ để chuyển giao diện sang trình duyệt mặc định của máy. Ở đó bạn dùng được luôn các tiện ích mở rộng của trình duyệt, ví dụ **Yomitan, Jiten Reader** hay nối sang **Anki**, tuỳ cách đọc và học của bạn.

- Trang mở ở `mofu.localhost`, kèm một cửa sổ nhỏ có nút về cửa sổ app; đóng cửa sổ nhỏ là tắt MoFu.
- Bấm một lần chỉ chọn dòng (để bôi đen, tra từ); muốn sửa thì **bấm đúp** hoặc nhấn `Enter`. Có thể đổi giữa **Bấm một lần** và **Bấm đúp** trong **Cài đặt → Chung → Thao tác → Mở sửa câu** (tuỳ chọn này có trên cả cửa sổ app lẫn trình duyệt; mặc định trong trình duyệt là bấm đúp).
- Model vẫn chạy trong MoFu trên máy bạn, trang chỉ truy cập được từ chính máy đó.
- Kéo thả thư mục hoặc ảnh cũng dùng được. Trình duyệt không cho biết file nằm ở đâu, nên MoFu mở đúng ảnh gốc khi đã biết thư mục đó (hoặc thư mục bên cạnh), còn không thì giữ một bản chép và hỏi nơi lưu.
