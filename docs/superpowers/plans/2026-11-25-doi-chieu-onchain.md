# Kế hoạch kiểm chứng bot thanh lý trên ca 10–11/10/2025

**Mục tiêu** — Đối chiếu thời điểm và quy mô thanh lý mô phỏng với LiquidationCall của cùng nhóm ví trong 24 giờ, từ 20:00 UTC 10/10 đến trước 20:00 UTC 11/10. Dùng Python chuẩn và các tệp offline. Thiết kế gốc ở `de-tai-aave-v3.md`.

- [ ] Kiểm tra snapshot block 23.549.569, bộ ví WETH/USDC, đủ nến ETH/USDC theo phút và giá đóng liền trước cửa sổ. Đối chiếu độ phủ log trong manifest. Thiếu trường bắt buộc thì ghi phạm vi thiếu và dừng bước so sánh.
- [ ] Trong `abm/cluster_replay.py`, tái sử dụng cách gán ví vào dải tại snapshot và hàm simulate của `abm/model.py`. Chạy toàn danh mục trên đường giá Binance thực với phản hồi tắt, chi phí 21,61 USDC, thưởng 5%, oracle dùng đóng cửa phút trước. Nhóm kết quả theo ví sau khi chạy. Giữ nguyên nhãn dải suốt cửa sổ.
- [ ] Ghép log ở `results/replay/cluster_liquidations.csv` theo địa chỉ ví chuẩn hóa. Loại trùng theo hash giao dịch và log index. Đếm riêng sự kiện, giao dịch duy nhất và ví duy nhất. Với mô phỏng, đếm lượt thanh lý và ví.
- [ ] Xuất `results/replay/abm_onchain_by_zone.csv` với ba hàng 6–7%, 8–9%, 9–10%. Mỗi hàng ghi thời điểm đầu hai bên, số ví, lượt thanh lý, USDC trả nợ và chênh lệch USDC (ABM trừ on-chain). Đưa timestamp block về phút UTC khi tính chênh lệch thời điểm. Khi thiếu sự kiện ở một bên, ghi số lượt và tiền bằng 0, để trống thời điểm và chênh lệch phút.
- [ ] Bổ sung kiểm thử vào `tests/test_cluster_replay.py` cho biên cuối cửa sổ, nhiều log cùng transaction, ví thanh lý nhiều lần và dải không có sự kiện. Đối chiếu tổng USDC và số ví quan sát với `results/replay/cluster_summary.csv`. Số ví kỳ vọng lần lượt là 7, 0 và 4.
- [ ] Chạy `py -B -m unittest discover -s tests -v` và lệnh xuất bảng trên dữ liệu ca thật. Trong báo cáo, ghi riêng hạn chế do oracle lấy mẫu, thay đổi vị thế sau snapshot và phí cố định. Mức khớp là kết quả kiểm chứng cả cơ chế. Muốn quy sai lệch cho một giả định cụ thể cần thí nghiệm riêng.

