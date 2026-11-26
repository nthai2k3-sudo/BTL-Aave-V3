# Kế hoạch đọc kết quả ABM trên dashboard

**Mục tiêu** — Người thuyết trình thấy ngay đơn vị mẫu, chuyển được giữa hai ca minh họa và luôn biết dữ liệu đang hiển thị thuộc ngày nào. Dùng dashboard HTML/CSS/JS hiện có và bộ xuất Python `abm/dashboard_data.py`. Kế thừa `2026-11-24-dashboard-heatmap-abm.md`.

- [ ] Từ bảng screening và daily_scores, xuất số ngày khảo sát, có B, đủ điều kiện đo đích, số cặp bật/tắt, số ngày đo hồi. Đặt cạnh kết quả toàn mẫu, ghi rõ cửa sổ và hệ số áp dụng. Nếu gắn với bộ lọc động, tính lại theo lựa chọn hiện tại. Nếu hiển thị cố định thì ghi rõ đây là kết quả chính 1×, 60 phút.
- [ ] Đặt ca mở mặc định 04/11/2025, đường 5, 1×, 60 phút. Cho chọn nhanh ca 21/11/2025 cùng cấu hình trong tab ABM. Mỗi lần chọn ca minh họa đặt đúng đường và cửa sổ, ẩn Binance đến khi người dùng mở để đối chiếu. Giữ nguyên lựa chọn thủ công cho các ngày khác.
- [ ] Trong `dashboard/app.js`, khi tải ngày mới, hiện ngày đang tải và tạm ẩn biểu đồ, bảng ca cũ cùng nút mở Binance. Khi tải lỗi, ghi đúng ngày bị lỗi và cho thử lại. Chỉ yêu cầu mới nhất được cập nhật giao diện. Cập nhật cấu trúc và kiểu hiển thị trong `dashboard/index.html` và `dashboard/style.css` nếu cần.
- [ ] Kiểm tra dữ liệu xuất bằng `tests/test_dashboard_data.py`. Ở 1×, 60 phút phải có 180 → 48 → 20 ngày → 100 cặp, riêng hồi là 47 ngày. Đối chiếu các con số với kết quả nguồn. Cập nhật hướng dẫn demo trong README.
- [ ] Mở dashboard đã xuất ở kích thước máy chiếu và điện thoại. Với ca 04/11, xác nhận tắt chạm B+43, bật B+30, Binance chạm B+2 và thủng B+27. Với 21/11 đường 5, tắt chưa chạm và bật chạm. Kiểm tra dấu sự kiện, popup và nút hiện Binance cho cả hai ca.
- [ ] Kiểm tra đổi ngày liên tục, tải chậm, lỗi tải rồi thử lại thành công. Không được thấy biểu đồ ngày A dưới lựa chọn ngày B. Chạy bộ unittest hiện có, xuất lại `results/dashboard/` và thử qua máy chủ HTTP offline trước khi demo.

