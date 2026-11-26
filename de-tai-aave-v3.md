# Đề cương BTL đã chốt — Aave V3 và các cụm thanh lý ETH

## 1. Tên đề tài

**Tiếng Việt**  
Mô phỏng đa tác tử về phản hồi giá và thanh lý dây chuyền trên Aave V3, đối chiếu với dữ liệu thị trường thực tế

**Tiếng Anh**  
Agent-Based Modeling of Price Feedback and Liquidation Cascades in Aave V3 with Comparison to Observed Market Data

## 2. Câu hỏi nghiên cứu

- **Câu hỏi chính** — Sau khi thanh lý bắt đầu ở một cụm trên Aave V3, phản hồi giá từ việc liquidator bán WETH có làm giá mô phỏng chạm thêm cụm sâu hơn không? Kết quả chạm, thủng và hồi của hai lượt mô phỏng khớp đến đâu với giá Binance ETH/USDC quan sát sau đó?
- **Câu hỏi lịch sử** — Ở cùng dải khoảng cách tới giá spot, các ô có dư nợ cao có tỷ lệ bị giá chạm trong 24 giờ cao hơn các ô có dư nợ thấp không?

ABM là thí nghiệm chính. Heatmap xác định dải giá và dư nợ trước khi chạy. Bảng lịch sử 180 ngày cung cấp bối cảnh quan sát. So sánh bật và tắt đo đóng góp của phản hồi giá trong mô hình. Đối chiếu với Binance cho biết mô hình tái hiện được sự kiện nào, trong khi giá thực tế có thể chịu thêm các tác động thị trường khác.

## 3. Phạm vi và dữ liệu

Chọn **Aave V3 trên Ethereum**, chỉ xét các tài khoản dùng **WETH làm tài sản thế chấp và chỉ vay USDC**. Giá tham chiếu thị trường là **ETH/USDC trên Binance Spot**, dùng nến **1 phút** trong toàn giai đoạn. Mỗi ngày lấy một snapshot Aave tại block Ethereum cuối cùng trước 00:00 UTC và quan sát giá trong **24 giờ sau snapshot**. Dùng UTC để ghép dữ liệu.

| Giai đoạn | Ngày theo UTC | Vai trò |
| --- | --- | --- |
| 90 ngày trước | 12/07–09/10/2025 | Phân tích dữ liệu trước cú sập |
| Ca phát lại riêng | 10–11/10/2025 | Đối chiếu chi tiết spot, oracle và giao dịch thanh lý |
| 90 ngày sau | 12/10/2025–09/01/2026 | Phân tích dữ liệu sau cú sập |

Mẫu chính có **180 snapshot** và khoảng **259.200 nến spot** trong các cửa sổ 24 giờ. Báo cáo kết quả toàn mẫu và riêng cho từng giai đoạn trước, sau.

| Nhóm dữ liệu | Trường cần lấy và mục đích |
| --- | --- |
| **Snapshot Aave V3** | Block, thời gian, địa chỉ ví, WETH bật làm thế chấp, dư nợ USDC đã tính lãi và ngưỡng thanh lý áp dụng. Kiểm tra các khoản vay và thế chấp khác để lọc đúng nhóm. Tính ngưỡng giá thanh lý cho từng vị thế. [Aave Protocol Subgraphs](https://github.com/aave/protocol-subgraphs) |
| **Binance Spot ETH/USDC** | Thời gian và giá mở, cao nhất, thấp nhất, đóng cửa từng phút. Dùng để đo chạm, xuyên và hồi. [Binance Public Data](https://github.com/binance/binance-public-data) |
| **Oracle Aave** | Giá WETH và USDC từ các nguồn Aave sử dụng ở thời điểm nghiên cứu, kèm thời điểm cập nhật. Dùng để kiểm tra khi nào vị thế có Health Factor dưới 1. [Aave Oracle](https://aave.com/docs/aave-v3/smart-contracts/oracles) |
| **Thanh lý on-chain** | Sự kiện LiquidationCall của đúng Aave V3 Pool trên Ethereum, lọc WETH/USDC và ghép với ví trong mẫu. Lấy thời gian, block, ví, USDC trả nợ, WETH bị thu giữ và mã giao dịch. [Aave V3 Pool](https://aave.com/docs/aave-v3/smart-contracts/pool) · [Dune Event Logs](https://docs.dune.com/data-catalog/evm/ethereum/decoded/event-logs) |

## 4. Heatmap và định nghĩa các kết quả

- **Heatmap** — Trục ngang là thời gian, trục dọc là giá USDC/ETH. Chia 0–10% dưới giá đóng cửa Binance của phút ngay trước snapshot thành 10 dải, mỗi dải rộng 1 điểm phần trăm. Cố định dải trong từng ca. Màu vàng biểu thị dư nợ USDC tập trung cao. Giao dịch thanh lý đo riêng theo dữ liệu mô phỏng hoặc log Aave.
- **Danh mục và heatmap** — Khởi tạo ABM từ toàn bộ vị thế đã đối soát. Giữ nhóm đã có `HF < 1` tại snapshot riêng. Chỉ nhóm `HF ≥ 1` góp dư nợ vào heatmap các ngưỡng có thể được kích hoạt sau đó.
- **Cụm nguồn** — Dải heatmap chứa vị thế được thanh lý trong phút đầu tiên có giao dịch mô phỏng thuộc heatmap. Nếu cùng phút có giao dịch ở nhiều dải, chọn dải có mức giá cao nhất.
- **Cụm đích** — Dải nợ cao theo ngưỡng chung của mẫu lịch sử gần nhất nằm dưới cụm nguồn. Khoảng cách từ mép dưới cụm nguồn đến mép trên cụm đích tối đa 2%, tính theo mép dưới cụm nguồn. Dùng cùng cụm đích trong các lượt mô phỏng và khi đối chiếu giá thật.
- **Chạm cụm đích** — Đáy nến 1 phút chạm hoặc xuống dưới mép trên cụm đích.
- **Thủng cụm đích** — Đáy nến xuống dưới mép dưới cụm đích. Ghi thêm đáy thấp nhất từ phút thủng đến hết cửa sổ.
- **Hồi qua cụm nguồn** — Hai nến 1 phút liên tiếp đóng cửa trên mép trên cụm nguồn. Ghi thời điểm đóng của nến thứ hai. Chạm, thủng và hồi được ghi riêng theo thời gian. Một ca có thể thủng rồi hồi.
- **Mẫu so sánh** — Khi không có cụm đích trong phạm vi hoặc cụm đích đã bị giá thật chạm trước mốc B, ca không vào mẫu đo chạm thêm hoặc thủng cụm đích. Vẫn có thể dùng ca đó để đo hồi qua cụm nguồn nếu cửa sổ đủ dữ liệu.

## 5. Phân tích dữ liệu lịch sử

Dùng bảng 180 ngày đã kiểm định để so tỷ lệ chạm giữa nhóm dư nợ cao và thấp trong **cùng dải khoảng cách**. Tỷ lệ gộp 10 dải dùng mô tả toàn mẫu. Loại ô 0 USDC khỏi phép so sánh và cho các ô bằng dư nợ cùng nhãn. Báo cáo số chạm, tổng số ô, tỷ lệ và chênh lệch điểm phần trăm. Đánh dấu mẫu mỏng khi một trong hai nhóm có dưới 10 ô.

Phân tích chính yêu cầu đáy nến xuống dưới mép trên ở dải 0–1% và chạm hoặc xuống dưới mép trên ở các dải còn lại. Đối chiếu thêm khi bỏ dải 0–1%, tách giai đoạn trước/sau và tách ngày biến động thấp/cao. Các ô trong một ngày cùng chịu một đường giá, vì vậy diễn giải ở mức liên hệ quan sát được.

## 6. Mô phỏng đa tác tử

| Thành phần | Quy tắc đã chốt |
| --- | --- |
| **Người vay và vị thế** | Khởi tạo từ snapshot Aave. Người vay không chủ động nạp thêm thế chấp hoặc trả nợ. Thanh lý cập nhật số dư nợ và WETH thế chấp. |
| **Liquidator** | Thanh lý khi `HF < 1` và lợi nhuận sau chi phí gộp dương. Dùng thưởng 5% và chi phí 21,61 USDC mỗi giao dịch theo cấu hình hiện tại. Đề nghị trả mức tối đa hợp lệ theo quy tắc mô hình và lượng thế chấp còn lại. Các ví được xét theo lô, mỗi ví tối đa một lần mỗi phút. Mô hình giả định liquidator bán toàn bộ WETH nhận được. |
| **Oracle mô phỏng** | Dùng giá đóng cửa của phút trước. Giá thấp nhất trong nến dùng để đo chạm và thủng. |
| **Phản hồi giá** | Lượng WETH bán tác động lên giá ngay trong phút bán. Tác động giảm tuyến tính trong 20 phút. Chạy mức tắt và ba mức giả định 0,5×, 1×, 2× mốc tham chiếu ca 10–11/10. Dùng 1× làm mức chính và áp dụng cùng hệ số cho mọi ngày. |

### Thiết kế đối chứng

1. **Sàng lọc cả 180 ngày.** Dùng nến Binance đã hoàn tất trước từng phút để chạy phần chung và tìm giao dịch thanh lý mô phỏng đầu tiên thuộc một dải heatmap. Ghi rõ lý do cho ngày không khởi phát hoặc không có cụm đích hợp lệ. Chọn ca theo thông tin có đến mốc B.
2. **Tách tại mốc B.** Mốc B là phút có giao dịch đầu tiên nói trên. Các lượt kế thừa cùng trạng thái ngay trước lô thanh lý ở B. Cả hai lượt thực hiện lô đầu tiên theo cùng quy tắc. Lượt bật tính tác động giá từ lượng WETH của chính lô đó.
3. **Dựng năm đường giá nền động.** Tìm các đoạn tương tự trong tối đa 30 ngày trước ca, mỗi ngày tối đa một đoạn và để riêng 10–11/10. So mức tăng/giảm và độ biến động của 15 nến trước B với hai đặc điểm đã chuẩn hóa, trọng số ngang nhau. Mỗi đoạn cho đủ 120 phút trong ngày nguồn. Quy đổi low và close về giá đóng cửa Binance ngay trước B, giữ nguyên biến động theo tỷ lệ. Chạy bật và tắt trên từng đường nền. Giữ lượt giá đi ngang làm đối chứng riêng. Nến thật từ B trở đi chỉ được mở để đối chiếu sau khi cố định các lượt mô phỏng.
4. **Theo dõi cùng cửa sổ.** Tính từ phút B và bao gồm phút B. Dùng 60 phút làm cửa sổ chính, 15 và 120 phút để kiểm tra độ nhạy. Nếu cửa sổ vắt qua 00:00 UTC kế tiếp, ghi thiếu thời gian theo dõi và loại ca khỏi tỷ lệ của riêng cửa sổ đó.
5. **Đo và đối chiếu.** Chỉ số chính là tỷ lệ đường nền mà lượt bật 1× chạm cụm đích còn lượt tắt chưa chạm trong 60 phút. Tính tỷ lệ trên 5 cặp cho từng ngày đủ điều kiện, rồi tổng hợp với trọng số ngang nhau cho các ngày. Báo riêng số ca, số đường mỗi ca và lượt lỗi. Ghi riêng chạm, thủng, hồi, thời điểm và đáy sau lần thủng, số lượt thanh lý và tổng USDC trả nợ. Đặt ABM tắt, ABM bật và giá Binance thật cạnh nhau. Khi cả mô hình và Binance đều chạm, ghi chênh lệch thời điểm. Khi hết cửa sổ mà chưa hồi, ghi rõ cửa sổ theo dõi.

Cấu hình đối chứng kiểm tra cơ chế thanh lý dây chuyền sau khởi phát. Đường nền động là các kịch bản lấy từ dữ liệu lịch sử đã biết trước B. Hệ số phản hồi là giả định độ nhạy dùng chung, được giữ cố định trước khi đối chiếu giá thật.

## 7. Ca phát lại lịch sử

Dùng duy nhất ca **10–11/10/2025 (UTC)**, đợt biến động sau thông báo thuế quan Mỹ–Trung. Lấy snapshot Aave trước cú sập, phủ nến Binance ETH/USDC 1 phút và đánh dấu các cập nhật oracle cùng giao dịch thanh lý thực tế. Giữ nguyên đường giá quan sát khi phát lại. Giữ ca này riêng để trình chiếu phần phát lại. Màn hình đối chứng chính trình bày kết quả mô phỏng trước rồi mở đoạn giá Binance sau mốc B để so chạm, thủng và hồi. Màn hình heatmap lịch sử vẫn có chế độ tua giá. [Báo cáo sự kiện Binance](https://www.binance.com/en-TR/support/announcement/detail/d9cb0d52d7c142a5be4f49732bd8760c) · [Báo cáo Chaos Labs](https://governance.aave.com/t/chaos-labs-risk-report-insights-from-recent-market-events-10-11-25/23248)

## 8. Demo blockchain tối giản trên Sepolia

Demo dùng hợp đồng DemoLending trên Ethereum Sepolia, WETH 18 chữ số thập phân và Circle USDC 6 chữ số thập phân. Dashboard dùng ba tài khoản cho người vay, quản trị giá và liquidator. MockToken chỉ phục vụ kiểm thử trên Anvil.

Từ vị thế 0,01 WETH và 20 USDC nợ ở giá 3.000, quản trị đặt giá 2.400 để minh họa thanh lý 50% dư nợ hoặc 2.250 để minh họa thanh lý 100%. Liquidator trả USDC và nhận WETH. Người vay có thể hoàn trả nợ còn lại và rút tài sản dư. Mỗi lần mở vị thế mới bắt đầu một dây giao dịch riêng. Xem [hướng dẫn demo](docs/huong-dan-demo-sepolia.md) để dùng hợp đồng đã triển khai và xem lại lịch sử.

## 9. Năm mục nộp cho giảng viên

| Mục | Nội dung dự kiến |
| --- | --- |
| **1. Drive và GitHub** | Drive chứa báo cáo và slide. GitHub chứa mã phân tích, ABM, dashboard, contract, hướng dẫn chạy và lịch sử commit của nhóm. |
| **2. Báo cáo chi tiết** | Câu hỏi, dữ liệu, phương pháp, kết quả thực nghiệm và giới hạn suy luận. |
| **3. Slide trình bày** | Cặp ABM đối chứng, đường Binance đối chiếu, heatmap lịch sử và giao dịch blockchain minh họa. |
| **4. Phương pháp mô hình hóa** | Tác tử, quy tắc thanh lý, oracle, phản hồi giá và phép so sánh đối chứng. |
| **5. Triển khai blockchain** | Địa chỉ contract Sepolia và giao dịch thanh lý mẫu để giảng viên kiểm tra. |

**Trạng thái hiện tại** — Đã có 180 snapshot đối soát, bảng tỷ lệ chạm lịch sử, lượt ABM tắt phản hồi dùng nến thật cả ngày và ca phát lại 10–11/10. Đã chạy cả đối chứng đi ngang và thí nghiệm năm đường nền động. Trong lượt động, 48 ngày có mốc B, 20 ngày có đích hợp lệ và đủ 60 phút ở mức 1×. Bảy lượt 2× gặp giới hạn tác động và được ghi riêng theo ngày, đường nền và cửa sổ. Xem [kế hoạch chạy lại ABM](docs/superpowers/plans/2026-11-24-abm-doi-chung-180-ngay.md).
