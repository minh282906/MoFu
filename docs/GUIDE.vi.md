# MoFu: hướng dẫn dùng

[Về README](../README.vi.md)

## Cách dùng

1. **Mở chương:** `Ctrl+O` hoặc kéo thả thư mục/ảnh vào cửa sổ (`Ctrl+Shift+O` để mở ảnh lẻ).
2. **Đọc:** `F5` đọc cả chương (khi mở từ 2 trang trở lên), `F6` đọc hoặc đọc lại trang đang xem. Khi đang đọc cả chương, các nút chuyển trang bị khoá còn cột ảnh thu nhỏ vẫn cuộn tự do; kết quả hiện ra khi đọc xong hoặc khi bạn tạm dừng.
3. **Đọc thêm một vùng:** `Shift` + kéo chuột quanh chữ bị sót (có thể bật kiểu rê chuột trong Cài đặt hoặc bấm `M`), rồi nhấn `Space` (hoặc nút *Đọc các khung đã chọn*; có nút *Dừng* khi đọc nhiều khung). `Esc` xoá toàn bộ khung đang chọn.
4. **Chỉnh tay:** bấm khung trên trang hoặc bấm số thứ tự để chọn dòng (`↑` / `↓` chuyển dòng, `Shift` + bấm hoặc `Shift` + `↑` / `↓` chọn cả dải để dời/xoá cùng lúc, `Ctrl` + bấm chọn nhiều dòng rời để xoá hàng loạt); bấm đúp, nhấn `Enter` hoặc bấm thẳng vào chữ để sửa tại chỗ (dòng đang sửa hiện cả `《》`). Khi đang sửa, `Enter` lưu và thoát về chế độ chọn, `Esc` huỷ phần vừa gõ, `Shift+Enter` tách câu tại vị trí trỏ, `Backspace` ở đầu dòng gộp với dòng trên. `Ctrl+↑/↓` hoặc kéo cột số để đổi thứ tự; `Delete` / `Ctrl+Delete` xoá các dòng đang chọn; `Ctrl+Z` / `Ctrl+Y` hoàn tác / làm lại.
5. **Furigana:** nút **ふり** (phím `R`) bật/tắt hiển thị.
   - **Dịch và ghi chú:** dưới mỗi câu có thể gõ bản dịch hoặc ghi chú (chọn câu là thấy ô trống; Shift+Enter xuống dòng; nút ghi chú trên thanh công cụ mở ô cho mọi câu). Ghi chú lưu cùng câu, đọc lại trang vẫn còn, có trong .mofu và file .txt. MoFu không tự dịch.
6. **Lưu:** `Ctrl+S` ghi thẳng `<tên thư mục>.txt` vào thư mục chương theo kiểu chữ đã chọn trong Cài đặt (kèm furigana hay chữ thuần; mở ảnh lẻ từ nhiều thư mục thì hỏi nơi lưu). `Ctrl+Shift+S` mở **Lưu .txt thành…**, còn bấm nút Lưu trên thanh công cụ sẽ xổ menu 3 mục (**Lưu .txt**, **Lưu .txt thành…**, **Lưu dự án (.mofu)**) — file `.mofu` nằm cạnh ảnh, giữ chữ đã đọc và đã sửa, tự cập nhật từ đó về sau. App cũng tự nhận lại trang đã đọc theo nội dung ảnh, dù bạn đổi tên hay chuyển thư mục.
7. **Cập nhật:** có bản mới thì app báo một lần khi mở (bấm *Để sau* thì không báo lại bản đó); xem phiên bản và kiểm tra lại ở mục **Phiên bản** trên màn hình đầu, mục này có chấm khi còn bản mới. Gói cập nhật chỉ chứa phần app (khoảng 100 MB), model giữ nguyên.

Khác: **chuột phải** vào một dòng để copy câu đó ở dạng chữ thường (không kèm `｜《》`), `←` / `→` chuyển trang, `Ctrl+G` lưới trang, `Ctrl+lăn chuột` đổi cỡ chữ danh sách, `B` hiện/ẩn khung, `Ctrl+T` đổi sáng/tối, `F11` toàn màn hình, `Ctrl+,` Cài đặt.

Định dạng furigana trong file: `漢字《かんじ》`; khi cách đọc ứng với nhiều chữ liền nhau dùng `｜` đánh dấu đầu chữ gốc, ví dụ `｜今世《こんせ》のわたし`.

## Chế độ trình duyệt

Bấm **biểu tượng quả địa cầu** trên thanh công cụ để chuyển giao diện sang trình duyệt mặc định của máy. Ở đó bạn dùng được luôn các tiện ích mở rộng của trình duyệt, ví dụ **Yomitan, Jiten Reader** hay nối sang **Anki**, tuỳ cách đọc và học của bạn.

- Trang mở ở `mofu.localhost`, kèm một cửa sổ nhỏ có nút về cửa sổ app; đóng cửa sổ nhỏ là tắt MoFu.
- Bấm một lần chỉ chọn dòng (để bôi đen, tra từ); muốn sửa thì **bấm đúp** hoặc nhấn `Enter`. Có thể đổi giữa **Bấm một lần** và **Bấm đúp** trong **Cài đặt → Chung → Thao tác → Mở sửa câu** (tuỳ chọn này có trên cả cửa sổ app lẫn trình duyệt; mặc định trong trình duyệt là bấm đúp).
- Model vẫn chạy trong MoFu trên máy bạn, trang chỉ truy cập được từ chính máy đó.
- Kéo thả thư mục hoặc ảnh cũng dùng được. Trình duyệt không cho biết file nằm ở đâu, nên MoFu mở đúng ảnh gốc khi đã biết thư mục đó (hoặc thư mục bên cạnh), còn không thì giữ một bản chép và hỏi nơi lưu.
