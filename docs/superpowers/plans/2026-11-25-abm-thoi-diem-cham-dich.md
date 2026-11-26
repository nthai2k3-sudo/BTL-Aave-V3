# Kế hoạch phân tích khả năng và thời điểm chạm cụm đích sau mốc B

**Câu hỏi chính** — Trên cùng ngày, cùng danh mục và cùng đường nền, bật phản hồi bán WETH của liquidator làm thay đổi tần suất và thời điểm chạm cụm đích như thế nào?

**Thiết kế** — Dùng kết quả offline của ABM đã chốt trong de-tai-aave-v3.md và ket-qua-abm-da-chot.md. Phân tích chính dùng 1× (medium), đối chứng off, cửa sổ 60 phút. Giữ B, cụm nguồn và đích như lượt gốc. Đích là dải sâu hơn gần nhất thuộc nhóm dư nợ cao thỏa giới hạn khoảng cách đã chốt. Nhãn cao lấy từ phân vị 2/3 của dư nợ dương toàn mẫu, dùng cho phân tích hồi cứu. Đường Binance dùng riêng để đối chiếu.

## 1. Khóa mẫu trước khi tính kết quả

- [ ] Tạo abm/history_abm_touch_timing.py dùng thư viện chuẩn. Đọc screening.csv, outcomes.csv và daily_scores.csv từ results/history_abm_dynamic. Ghép dải nguồn với results/history_hits/daily_bands.csv theo date_utc và source_band = band. Lấy group_strict_common từ bảng gốc để tránh sai số do làm tròn ngưỡng.
- [ ] Chọn ngày có đích hợp lệ và đủ năm cặp off/medium hoàn tất với run_status = ok. Ghép theo ngày, path và cửa sổ. Tách dòng binance (mỗi ngày một đường). Kiểm tra khóa duy nhất, đủ B, đủ nhãn nguồn, đủ hai nhánh và timestamp thuộc cửa sổ gốc. Thiếu dữ liệu hoặc sai mẫu thì ghi rõ ngày và nguyên nhân trước khi tổng hợp.
- [ ] Đối soát với kết quả đã chốt: 48 ngày có B, 20 ngày đo đích, 100 cặp. Trong 20 ngày có 11 nguồn thuộc nhóm cao và 9 nguồn còn lại. Tần suất chạm đích của off và medium lần lượt là 40/100 và 41/100.

## 2. Tách thay đổi kết cục và thay đổi thời gian

- [ ] Xuất results/history_abm_touch_timing/pairs.csv, mỗi dòng một cặp. Ghi ngày, đường nền, B, dải và dư nợ nguồn, nhóm nguồn, dải đích, phút chạm đầu của từng nhánh tính từ B. B+0 là giá trị hợp lệ. Thiếu thời điểm chạm ở nhánh hoàn tất nghĩa là chưa chạm trong cửa sổ.
- [ ] Đếm bốn kết cục loại trừ nhau: cả hai chạm, chỉ bật chạm, chỉ tắt chạm, cả hai chưa chạm. Báo tử số/mẫu số cho từng nhánh và thay đổi ròng theo điểm phần trăm: 100 × (chỉ bật chạm − chỉ tắt chạm) / tổng số cặp.
- [ ] Với các cặp cùng chạm, tính Δ phút = phút chạm khi bật trừ phút chạm khi tắt. Giá trị âm nghĩa là chạm sớm hơn. Báo số cặp sớm / cùng phút / muộn, trung vị Δ và số ngày đóng góp. Giữ trống Δ cho cặp chỉ một nhánh chạm. Khi không có cặp cùng chạm, ghi “không đủ cặp để tính”.
- [ ] Xuất daily.csv và summary.csv cho toàn mẫu, nguồn cao, nguồn còn lại. Trình bày tần suất theo ngày (mỗi ngày 5 đường) và số cặp tương ứng. Ghi rõ trung vị thời gian tính trên các cặp cùng chạm. So sánh hai nhóm nguồn mang tính mô tả. Năm đường của một ngày dùng chung một danh mục và một B.
- [ ] Đối chiếu Binance bằng số ngày chạm trong 20 ngày và phút chạm thật từ B cho từng ngày. Ghi rõ chênh lệch bật/tắt mô tả tác động bổ sung trong mô hình. Biến động quan sát trên Binance còn có thể chứa áp lực bán từ nhiều nguồn.

## 3. Kiểm thử và bàn giao

- [ ] Trong tests/test_history_abm_touch_timing.py kiểm tra đủ bốn kết cục, B+0, dấu của Δ, cặp thiếu một nhánh, khóa trùng, và nhóm chưa có cặp cùng chạm. Tổng bốn ô phải bằng tổng số cặp và tổng hai nhóm nguồn phải khớp toàn mẫu.
- [ ] Chạy py -B -m unittest discover -s tests -v rồi py -B -m abm.history_abm_touch_timing. Đối chiếu 04/11/2025 đường 5 cho Δ = 30 − 43 = −13 phút. Đối chiếu 21/11/2025 đường 5 vào ô chỉ bật chạm, Δ để trống.
- [ ] Ghi một bảng và một đoạn kết luận trong ket-qua-abm-da-chot.md sau khi đạt kiểm tra. Kết luận lần lượt trả lời có thêm bao nhiêu lượt chạm, có bao nhiêu cặp chạm sớm hơn, và có bao nhiêu ngày đứng sau khác biệt ở từng nhóm. Kết quả nghiên cứu hiện tại được giữ nguyên để đối chiếu.
