# Kết quả chốt — ABM phản hồi giá và thanh lý dây chuyền trên Aave V3

**Kết luận chính.** Với đường nền động, bật phản hồi bán WETH ở mức 1× làm thêm **1 trong 100 cặp đường nền** chạm cụm đích trong 60 phút. Tỷ lệ mô phỏng chạm tăng từ 40% lên 41%. So với Binance thật, tỷ lệ khớp sự kiện chạm tăng từ 66% lên 67%, còn sai lệch giá đóng cửa từng phút không giảm. Kết quả cho thấy phản hồi có thể kích hoạt thêm một cụm trong thí nghiệm, với mức cải thiện nhỏ và thiếu nhất quán khi đối chiếu thị trường thật.

## 1. Mẫu và thiết kế

- Xét Aave V3 trên Ethereum, các vị thế thế chấp WETH và vay USDC. Dùng nến Binance Spot ETH/USDC 1 phút.
- Sàng lọc 180 ngày, gồm 12/07–09/10/2025 và 12/10/2025–09/01/2026 theo UTC. Giữ 10–11/10/2025 làm ca phát lại riêng.
- Có 48 ngày khởi phát thanh lý trong một dải heatmap. Trong số đó, 21 ngày không có cụm đích phù hợp và 7 ngày đã chạm đích trước mốc B. Còn **20 ngày đủ điều kiện đo chạm và thủng đích**. Có **47 ngày đủ cửa sổ 60 phút để đo hồi qua cụm nguồn**, bao gồm các ngày không đo được đích.
- Mỗi ngày có mốc B dùng 5 đoạn giá tương tự từ 5 ngày khác nhau trong tối đa 30 ngày đã qua. Hai đặc điểm so khớp là mức tăng/giảm và độ biến động của 15 giá đóng cửa trước mốc, được chuẩn hóa và có trọng số ngang nhau. Chạy bật và tắt trên từng đường nền. Đoạn Binance thật sau mốc B chỉ tham gia đối chiếu.
- Cửa sổ chính là 60 phút, hệ số chính là 1×. Kiểm tra độ nhạy ở 15 và 120 phút, cùng các mức 0,5×, 1,5× và 2×. Giữ đường nền đi ngang làm đối chứng riêng. [Đề cương và quy tắc đã chốt](de-tai-aave-v3.md) · [Sàng lọc từng ngày](results/history_abm_dynamic/screening.csv) · [Nguồn của các đường nền](results/history_abm_dynamic/matches.csv)

## 2. Kết quả chính trong 60 phút

Các tỷ lệ ABM được tính trên 5 đường nền của mỗi ngày, sau đó lấy trung bình với trọng số ngang nhau giữa các ngày. Cột Binance đếm mỗi ngày một lần.

| Sự kiện | ABM tắt phản hồi | ABM bật 1× | Binance thật |
| --- | ---: | ---: | ---: |
| Chạm mép trên cụm đích | 40/100 (40%) | 41/100 (41%) | 10/20 ngày (50%) |
| Thủng mép dưới cụm đích | 12/100 (12%) | 13/100 (13%) | 3/20 ngày (15%) |
| Hồi qua mép trên cụm nguồn | 107/235 (45,5%) | 106/235 (45,1%) | 23/47 ngày (48,9%) |

Ca có lượt chạm phát sinh do bật 1× là **21/11/2025**. Lượt tắt chạm ở 4/5 đường nền, lượt bật chạm ở 5/5 và Binance cũng chạm. Trên chính ngày đó, số đường thủng tăng từ 1/5 lên 2/5, trong khi Binance chỉ chạm và chưa thủng trong 60 phút. [Kết quả từng ngày](results/history_abm_dynamic/daily_scores.csv) · [Từng lượt mô phỏng và đối chiếu](results/history_abm_dynamic/outcomes.csv)

## 3. Mức khớp với giá Binance thật

| Thước đo | Tắt phản hồi | Bật 1× |
| --- | ---: | ---: |
| Khớp chạm hoặc không chạm | 66/100 (66%) | 67/100 (67%) |
| Tái hiện chạm ở ngày Binance có chạm | 28/50 (56%) | 29/50 (58%) |
| Tái hiện không chạm ở ngày Binance không chạm | 38/50 (76%) | 38/50 (76%) |
| Khớp thủng hoặc không thủng | 81/100 (81%) | 80/100 (80%) |
| Khớp hồi hoặc chưa hồi | 145/235 (61,7%) | 146/235 (62,1%) |
| Sai lệch tuyệt đối trung bình của giá đóng cửa từng phút | 0,80% · 28,70 USDC/ETH | 0,82% · 29,46 USDC/ETH |

**Cách đọc 58%.** Binance chạm cụm đích ở 10 ngày. Mỗi ngày có 5 đường mô phỏng, cho 50 lượt đối chiếu. ABM bật 1× chạm được ở 29 lượt. Đây là tỷ lệ tái hiện có điều kiện trên các đường nền đã chạy. Năm đường của một ngày dùng chung giá Binance quan sát, nên các lượt này không phải 50 ngày độc lập.

**Cách đọc 0,82%.** Lấy trị tuyệt đối của chênh lệch giá đóng cửa mỗi phút, chia cho giá Binance của cùng phút. Lấy trung bình theo phút, theo các đường nền rồi theo ngày, trên cùng 47 ngày có đủ 60 phút. Phép đối chiếu giá giữ ngang ở mức đóng cửa ngay trước B có sai lệch **0,61%**, tương đương **22,03 USDC/ETH**. Tỷ lệ khớp sự kiện được tính riêng với sai lệch giá.

Có ba ngày Binance thủng cụm đích. Mức 1× tái hiện thủng ở **4/15** đường nền của ba ngày đó. Tỷ lệ khớp thủng 80% tính cả nhiều trường hợp Binance không thủng. [Kết quả từng ngày](results/history_abm_dynamic/daily_scores.csv) · [Đường giá từng phút](results/history_abm_dynamic/timelines.csv)

## 4. Độ nhạy của hệ số phản hồi

So sánh trên **cùng 19 ngày**, với 5 đường nền mỗi ngày hợp lệ ở cả bốn mức và cùng cửa sổ 60 phút.

| Phản hồi | Chạm cụm đích | Thủng cụm đích |
| --- | ---: | ---: |
| Tắt | 37/95 | 11/95 |
| 0,5× | 38/95 | 11/95 |
| 1× | 38/95 | 12/95 |
| 1,5× | 38/95 | 14/95 |
| 2× | 40/95 | 16/95 |

Mức 1,5× tạo thêm hai lượt thủng so với 1×, với cùng số lượt chạm. Sai lệch chạm trung bình theo ngày so với Binance là khoảng **32,6 điểm phần trăm** ở cả bốn mức bật trên mẫu chung. Sai lệch về thủng tăng từ **18,9 điểm phần trăm khi tắt** lên **20,0 ở mức 1× và 1,5×**, rồi **22,1 ở mức 2×**.

Trên toàn bộ các ca đã chạy, có **2 lượt 1,5×** và **7 lượt 2×** vượt giới hạn của công thức tác động giá. Cửa sổ hoàn tất trước phút lỗi vẫn được giữ. Mẫu chung thay đổi theo cửa sổ tùy khả năng hoàn tất của các lượt. [Bảng độ nhạy theo cùng mẫu, gồm 15/60/120 phút](results/history_abm_dynamic_1_5/matched_summary.json)

## 5. Vai trò của dữ liệu lịch sử và đối chứng đi ngang

- **Heatmap quan sát 180 ngày.** So nợ cao và thấp ở cùng khoảng cách cho thấy kết quả khác nhau giữa các dải. Tín hiệu cùng chiều nhất ở khoảng 6–8% dưới giá mốc, nhưng số lượt chạm còn ít. Bảng này dùng làm bối cảnh cho câu hỏi khuếch đại trong ABM. [Bảng tỷ lệ chạm lịch sử](results/history_hits/hit_rates.csv)
- **Đường nền đi ngang.** Ở mức 1× có 1/20 ca chạm thêm đích. Mô hình không hồi qua nguồn trong 47 ca đủ cửa sổ vì giá nền cố định nằm dưới mép trên nguồn. Đường nền động cho phép mô phỏng cả hướng hồi và hướng giảm tiếp. [Đối chứng đi ngang](results/history_abm_counterfactual/summary.json)

## 6. Kết luận dùng trong báo cáo

> Trong thiết kế đối chứng dùng năm đường giá nền ghép từ dữ liệu quá khứ, phản hồi từ việc bán WETH ở mức 1× làm phát sinh thêm một lượt chạm cụm đích trong 100 cặp đường nền. Mức khớp sự kiện chạm với Binance chỉ tăng từ 66% lên 67%, trong khi mức khớp sự kiện thủng giảm từ 81% xuống 80%. Kết quả hỗ trợ khả năng khuếch đại trong một số kịch bản của mô hình. Khả năng tái hiện diễn biến thị trường chưa cải thiện nhất quán.

Kết quả mang tính hồi cứu, với 20 ngày đủ điều kiện đo đích. Các đường nền lịch sử có thể đã phản ánh nhiều lực thị trường, kể cả thanh lý. Vì thế, chênh lệch bật/tắt đo phần phản hồi bổ sung trong đặc tả ABM. Muốn đánh giá khả năng dự báo, cần cố định cấu hình rồi kiểm tra trên giai đoạn chưa dùng để điều chỉnh mô hình. **80% là một mức có thể quan sát trên dữ liệu mới, không phải mục tiêu để tinh chỉnh trên mẫu hiện tại.**


## 7. Khả năng chạm đích theo quy mô nguồn

Giữ mốc B và các đích gốc. Trong 60 phút ở mức 1×, 40 cặp cùng chạm, 59 cặp cùng chưa chạm, 1 cặp chỉ chạm khi bật và 0 cặp chỉ chạm khi tắt. Ngày 21/11/2025, đường 5, là cặp duy nhất đổi kết cục. Dải nguồn 1–2% có dư nợ 1.299.886,86 USDC tại snapshot và đích thuộc dải 2–3%.

| Nhóm nguồn | Ngày | Cặp | Tắt chạm | Bật chạm | Chênh lệch | Binance chạm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Toàn mẫu | 20 | 100 | 40/100 | 41/100 | +1,00 điểm % | 10/20 ngày |
| Một phần ba dư nợ cao nhất toàn mẫu | 11 | 55 | 24/55 | 25/55 | +1,82 điểm % | 6/11 ngày |
| Các nguồn còn lại | 9 | 45 | 16/45 | 16/45 | 0 điểm % | 4/9 ngày |

Mỗi ngày có năm đường nền dùng chung mốc B. Chênh lệch bật/tắt trong nhóm cao đến từ một ngày và một đường nền. Tần suất chạm giữa hai nhóm đã khác nhau ở lượt tắt. Do đó, so sánh này chưa xác lập quy mô nguồn là nguyên nhân của khác biệt giữa các nhóm. Chỉ số đo có chạm trong cửa sổ; thời điểm chạm cần được đánh giá riêng.

Chạy lại bằng `py -B -m abm.history_abm_touch_probability`. [Bảng tổng hợp](results/history_abm_touch_probability/summary.csv) · [Từng ngày](results/history_abm_touch_probability/daily.csv) · [Từng cặp](results/history_abm_touch_probability/pairs.csv)

## 8. Kiểm chứng thanh lý theo ví trong ca 10–11/10/2025

Từ 20:00 UTC ngày 10/10 đến trước 20:00 UTC ngày 11/10, ABM dùng giá Binance lịch sử, tắt phản hồi và mô phỏng toàn danh mục đã đối soát. Các ví được ghép theo dải tại snapshot block 23.549.569. Thời điểm dưới đây là UTC ngày 10/10.

| Dải | Đầu tiên ABM / on-chain | Số ví ABM / on-chain | USDC trả nợ ABM / on-chain |
| --- | --- | ---: | ---: |
| 6–7% | 21:14 / 21:15:59 | 7 / 7 | 646.682,75 / 640.245,41 |
| 8–9% | 21:17 / chưa ghi nhận | 9 / 0 | 209.889,86 / 0 |
| 9–10% | 21:17 / 21:18:59 | 10 / 4 | 2.408.966,14 / 2.460.122,40 |

Ở dải 6–7%, mô hình tái hiện gần tổng USDC và số ví. Ở dải 8–9%, mô hình sinh thêm thanh lý dù không ghi nhận log tương ứng cho các ví cùng dải. Ở dải 9–10%, tổng tiền gần nhau trong khi số ví chênh đáng kể. So thời gian theo phút mở nến, ABM sớm hơn một phút ở hai dải có log. Oracle mô phỏng dùng giá đóng Binance phút trước, oracle on-chain chỉ được lấy mẫu, chi phí bot cố định 21,61 USDC và số dư thực có thể thay đổi sau snapshot. Bảng chưa tách riêng ảnh hưởng của từng giả định. [Kết quả chi tiết, gồm lượt thanh lý, giao dịch và số ví](results/replay/abm_onchain_by_zone.csv)
