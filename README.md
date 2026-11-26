# Aave V3 WETH/USDC — mô phỏng đa tác tử

Nghiên cứu ca biến động 10–11/10/2025 trên Ethereum. Giá spot là ETH/USDC Binance theo phút. Mô phỏng đối chứng dùng cùng danh mục và cùng đường giá nền, rồi thay đổi duy nhất việc bán WETH có tác động ngược lên giá hay không.

## Mở demo đã dựng

Từ thư mục gốc của bản dự án trên máy, chạy trong PowerShell:

```powershell
py -m http.server 8000 --bind 127.0.0.1 --directory results/dashboard
```

Mở [dashboard](http://127.0.0.1:8000/). Hai tab nghiên cứu dùng dữ liệu đã lưu. Tab Sepolia cần mạng, MetaMask và tài khoản đúng vai trò để ký. Dừng máy chủ bằng Ctrl+C. Khi chuyển sang máy khác, sao chép nguyên thư mục `results/dashboard/` gồm cả `data/`: Git đang bỏ qua `results/`. Có thể dùng ngay gói này với Python, không cần tải lại snapshot hay biên dịch Solidity. Xem [hướng dẫn chạy và kiểm thử hai kịch bản](docs/huong-dan-demo-sepolia.md).

## Chạy trên Windows

Mở PowerShell ngay trong repo. Bản này dùng Python và thư viện chuẩn.

~~~powershell
py -B -m unittest discover -s tests -v
py -B -m abm prepare-data
py -B -m abm replay
~~~

- Chuỗi spot gồm 2.880 nến đã lưu trong hai file ZIP gốc của Binance và được chuẩn hóa thành data/spot_1m.csv.
- Ca phát lại ghi số thanh lý và USDC trả nợ theo phút, giá oracle gần nhất **đã đọc tại một block lấy mẫu**, và tuổi của điểm đọc. Kết quả nằm trong results/replay. Sự kiện lọc theo Aave Pool và cặp token, chưa lọc các ví chỉ có một tài sản thế chấp và một loại nợ nếu chưa có snapshot.
- Bảng transaction_checks.csv dùng trạng thái **cuối block liền trước giao dịch**. Nếu oracle hoặc vị thế đổi ngay trong block thanh lý, dữ liệu này chỉ là mốc tham chiếu. Phí gas trong bảng là phí toàn bộ transaction, nên dùng mã giao dịch để loại trùng trước khi tổng hợp phí.
- Direct_swaps.csv ghi các ca mẫu xác minh được log swap và luồng chuyển WETH/USDC trong cùng transaction. Giá khớp quan sát được dùng để đối chiếu, còn ABM chính dùng chi phí gộp cố định 21,61 USDC mỗi giao dịch.
- Data-check.json và chain_sample_manifest.json ghi rõ phạm vi của dữ liệu on-chain. Script quét toàn cửa sổ 10–11/10 theo UTC bằng RPC chỉ đọc. Khi đủ dữ liệu, toàn cửa sổ áp dụng cho **log thanh lý**; oracle vẫn là các giá trị đọc chọn lọc, gồm các block có thanh lý và mẫu dày hơn quanh đợt đầu.

~~~powershell
.\scripts\fetch-chain-case.ps1
py -B -m abm prepare-data
py -B -m abm replay
~~~

Nguồn gồm [Binance Public Data](https://github.com/binance/binance-public-data), [Aave V3 Pool](https://aave.com/docs/aave-v3/smart-contracts/pool) và [Aave Oracle](https://aave.com/docs/aave-v3/smart-contracts/oracles). Script RPC lưu từng đoạn ở data/raw/case-cache để chạy lại khi đường truyền ngắt.

## Lấy snapshot đầy đủ

**Block đã xác minh:** 23.549.569 với timestamp **10/10/2025 19:59:59 UTC**. Block sau là **20:00:11 UTC**. WETH liquidation bonus đọc từ cấu hình reserve tại block đó là **5%**, mức đã chốt cho mô phỏng.

1. Tạo API key với gói Free của The Graph. Lưu key thành một dòng trong file .graph-api-key tại gốc repo, hoặc đặt biến môi trường THEGRAPH_API_KEY trong PowerShell đang dùng. File key đã được Git bỏ qua. Giữ key trên máy.
2. Chạy lệnh bên dưới với Ethereum archive RPC có thể đọc trạng thái ở block đã chốt. RPC trong ví dụ đã được kiểm tra đọc cấu hình WETH tại block đó.

~~~powershell
py -B -m abm fetch-snapshot --rpc-url https://eth.drpc.org
py -B -m abm.audit_snapshot --rpc-url https://eth.drpc.org
py -B -m abm prepare-data
py -B -m abm preview-zones
~~~

Lệnh lấy snapshot phân trang ứng viên từ Aave subgraph, lọc tài khoản chỉ bật WETH làm thế chấp và chỉ có nợ USDC, rồi quy đổi scaled balance theo chỉ số on-chain tại block đã chốt. Snapshot và manifest được viết vào data. Nếu an toàn truy vấn hoặc độ phủ không đạt, xem lỗi trước khi dùng kết quả. Lệnh audit đọc lại số dư và Health Factor từ Aave tại cùng block cho các ví được subgraph chọn. Nó giữ bản gốc ở data/snapshot_indexed.csv và ghi số dư đã đối soát vào data/snapshot.csv. Kết quả đối soát nằm trong data/snapshot_audit.json.

[Aave Protocol Subgraphs](https://github.com/aave/protocol-subgraphs) · [Hướng dẫn The Graph](https://thegraph.com/docs/en/subgraphs/querying/introduction/)

## Phát lại ba cụm theo ví trong snapshot

~~~powershell
py -B -m abm.cluster_replay
~~~

Lệnh đọc các cụm đã chốt trong inputs/run_config.json và ghi cluster_summary.csv, cluster_summary.json, cluster_liquidations.csv vào results/replay. Bảng thống kê 24 giờ từ 20:00 UTC ngày 10/10, dùng nhãn cụm tại snapshot để ghép ví với giao dịch. Chạm dải được ghi theo phút mở nến. Mốc oracle chỉ phản ánh các block đã lấy mẫu.

## Chạy ABM đối chứng

- Các cụm mục tiêu là **6–7%, 8–9% và 9–10%**. Lượt đầu dùng thưởng **5%** và chi phí gộp cố định **21,61 USDC** đã được duyệt. Đây là chi phí làm tròn của một giao dịch đơn lẻ đo đủ gas và chi phí khớp lệnh sau cú sập.
- Đường thử nghiệm lấy các mốc từ Binance. Nhịp sâu từ 21:16 được thay bằng đoạn hồi có kiểm soát về mốc 21:45. Giữ giá đóng ở mốc cuối cho phần theo dõi 24 giờ và 120 phút. Tệp scenario_manifest.json chứa các mốc đầu vào.
- Hệ số tham chiếu là **phần giảm giá tương đối trên mỗi WETH bán**, tính từ lượng bán hữu hiệu trong lượt tắt phản hồi và khoảng cách tối thiểu tới cụm 9–10%. Ba mức đã duyệt lấy **0,5×, 1× và 2×** hệ số này. Kết quả ABM có thể khác ngưỡng tính tĩnh vì phản hồi làm thay đổi các lần thanh lý. Kết quả reference là dữ liệu nguồn cho các giá trị trong run_config.json.

~~~powershell
py -B -m abm.pilot build-scenario
py -B -m abm.pilot reference
py -B -m abm compare --scenario inputs/scenario.csv --config inputs/run_config.json
~~~

Để tái lập đối chiếu chi phí trên mạng, script lấy 67 receipt trong 24 giờ sau snapshot. Bảng execution_costs.csv tách chi phí thực thi swap khỏi gas toàn giao dịch. Chi phí khớp đo theo giá pool ngay trước swap, dùng swap trước đó trong cùng block hoặc trạng thái cuối block trước.

~~~powershell
.\scripts\fetch-case-receipts.ps1
py -B -m abm.execution_cost --rpc-url https://eth.drpc.org
~~~

- Mỗi phút, bot và oracle dùng giá đóng cửa phút trước. Bot đề nghị trả mức tối đa hợp lệ, xét theo lô và xử lý mỗi vị thế tối đa một lần trong phút. Bot chỉ chạy nếu dự kiến có lãi. Lượng WETH nhận được giả định bán hết.
- Thử mức sâu, vừa, mỏng cùng lượt tắt phản hồi. Khi bật, tác động vào chính phút bán rồi giảm tuyến tính hết sau 20 phút. Kết quả gồm từng timeline, giao dịch mô phỏng, dải giá và summary.
- Thống kê xuất hai cách xử lý dải 0–1% gồm yêu cầu low xuống dưới mép trên, hoặc loại dải đó. Biến post_window_complete cho biết ca có đủ thời gian theo dõi sau lần chạm hay không.
- Các hệ số là kịch bản thí nghiệm. Lượt phát lại dùng dữ liệu thị trường quan sát và bảng sự kiện. Cặp ABM dùng đường giá nền thử nghiệm được duyệt.

## Kiểm tra dữ liệu lịch sử 180 ngày

Đặt các gói nến Binance Spot ETHUSDC-1m theo tháng từ 2025-07 đến 2026-01 trong data/history/raw. Dữ liệu giá cần đủ nến cho cả ngày trước và ngày sau từng mốc 00:00 UTC. Lệnh dùng API key The Graph đã cấu hình ở gốc repo.

~~~powershell
py -B -m abm.history_coverage
py -B -m abm.history_coverage --retry-missing --rpc-url https://eth-mainnet.public.blastapi.io
~~~

Hai khoảng kiểm tra là 12/07–09/10/2025 và 12/10/2025–09/01/2026 theo UTC. Kết quả ở results/history_coverage/coverage.csv và coverage_summary.json. Mỗi hàng xác nhận số nến, hai block bao quanh mốc 00:00 UTC, giá WETH/USDC do oracle dùng ở block snapshot và khả năng truy vấn đúng block qua The Graph. Cờ graph_probe_ok thể hiện một truy vấn mẫu thành công tại block đó. Hai lần tải đầy đủ đầu và cuối mẫu nằm trong data/history/pilots, kèm báo cáo đối soát riêng. Bước kiểm tra này chưa tính tỷ lệ chạm.

Sau khi cả 180 ngày có `coverage_ok=True`, tải và đối soát vị thế tại đúng các block đã kiểm tra.

```powershell
py -B -m abm.history_snapshots
```

Chạy lại cùng lệnh để dùng lại dữ liệu đã tải và tiếp tục ngày còn thiếu. Các snapshot mới và hai tệp phân nhóm theo điều kiện `HF < 1` hoặc `HF >= 1` nằm trong `data/history/snapshots/YYYY-MM-DD/`. Hai snapshot mẫu giữ bản tải và bản đối soát ở `data/history/pilots/`. Phân nhóm dùng giá WETH và USDC từ oracle tại block snapshot. Tiến độ, số vị thế và lỗi từng ngày nằm trong `results/history_snapshots/progress.csv` và `summary.json`.

## Tỷ lệ chạm trong 24 giờ

```powershell
py -B -m abm.history_hits
```

Lệnh chạy offline, kiểm tra lại SHA-256 của các gói nến và yêu cầu đủ 180 snapshot đã đối soát. Kết quả nằm trong `results/history_hits/`.

- `daily_bands.csv` có 10 dải mỗi ngày, mép dải cố định theo giá đóng cửa 23:59 UTC, số dư nợ USDC, nhãn nhóm và phút đầu tiên dải bị giá spot chạm.
- `hit_rates.csv` có số ô, số lần chạm, tỷ lệ và chênh lệch điểm phần trăm giữa nhóm nợ cao và thấp. Cột `small_sample` đánh dấu trường hợp một trong hai nhóm có ít hơn 10 ô. Xem kết quả theo từng dải khi so ở cùng khoảng cách.
- `tercile_cutoffs.csv` lưu ngưỡng dư nợ của mẫu chung và ngưỡng tính riêng trước/sau. Các ô có cùng dư nợ nhận cùng nhãn. Ô 0 USDC vẫn có trong bảng ngày và được loại khỏi so sánh.
- `summary.json` ghi cách tính biến động trước snapshot và ngưỡng trung vị. Phân tích chính yêu cầu giá xuống dưới mép trên ở dải 0–1%. Lượt kiểm tra độ nhạy loại dải đó và tính lại các ngưỡng dư nợ.

## ABM lịch sử với phản hồi giá tắt

```powershell
py -B -m abm.history_abm
```

Lệnh chạy độc lập từng cửa sổ 24 giờ của 180 ngày đã duyệt. Mỗi cửa sổ khởi tạo lại từ toàn bộ vị thế đã đối soát tại snapshot 00:00 UTC. Oracle mô phỏng dùng giá đóng cửa Binance Spot ETH/USDC của phút trước. Giá trong lượt chạy giữ nguyên theo nến thật. Phần thưởng là 5% và chi phí gộp là 21,61 USDC mỗi giao dịch theo cấu hình.

Kết quả ở `results/history_abm_off/` gồm bảng theo ngày, sổ các giao dịch do mô hình tạo và tổng hợp theo giai đoạn. Sổ giao dịch đánh dấu các ví đã đủ điều kiện thanh lý theo oracle Aave tại snapshot. Số lượt thanh lý trong các bảng là đầu ra mô phỏng.

## ABM đối chứng sau mốc B trên 180 ngày

~~~powershell
py -B -m abm.history_abm_counterfactual --date 2025-07-15
py -B -m abm.history_abm_counterfactual
~~~

Lệnh dùng lại snapshot và nến đã đối soát. Nó dò lô thanh lý đầu tiên thuộc heatmap để xác định mốc B, rồi chạy lượt tắt và ba mức bật trên đường nền giữ ngang tại giá đóng cửa ngay trước B. Nến Binance từ B trở đi chỉ dùng trong bước đối chiếu.

Đầu ra đầy đủ nằm trong `results/history_abm_counterfactual/`. Bảng `screening.csv` ghi lý do cho mọi ngày. Bảng `outcomes.csv` và `timelines.csv` chứa các sự kiện và đường giá. `summary.json` ghi mẫu số theo cửa sổ, hệ số và giai đoạn, kèm các lỗi từng lượt. Chương trình ghi các bảng rồi trả mã lỗi khi có lượt vượt giới hạn mô hình. Lượt lỗi được đánh dấu riêng. Khi đọc tỷ lệ, dùng mẫu số tương ứng trong bảng tổng hợp.

## ABM đối chứng dùng năm đường nền lịch sử

~~~powershell
py -B -m abm.history_abm_dynamic --date 2025-08-01
py -B -m abm.history_abm_dynamic
~~~

Mỗi ca dùng tối đa 30 ngày đã xảy ra trước ca và chọn năm đoạn từ năm ngày khác nhau. Hai biến so khớp là tỷ lệ thay đổi giữa 15 giá đóng cửa và căn bậc hai tổng bình phương lợi suất log giữa các giá đóng đó. Mỗi biến được chia cho độ lệch chuẩn của nó trên tập ứng viên của ca. Dùng khoảng cách Euclid giữa hai biến đã chuẩn hóa. Giữ đoạn gần nhất của từng ngày, rồi chọn năm ngày gần nhất. Các đoạn đều có đủ 120 phút sau mốc bắt đầu trong ngày nguồn. Ca không đủ năm ngày được ghi riêng.

Kết quả nằm trong `results/history_abm_dynamic/`. `matches.csv` lưu ngày và phút bắt đầu của từng đoạn. `daily_scores.csv` đếm kết quả trong năm cặp ở mỗi ngày và dùng trọng số ngang nhau giữa các ngày khi tổng hợp. Chỉ tính một ngày cho từng mức và cửa sổ nếu đủ năm cặp hoàn tất. Nếu một lượt vượt giới hạn tác động, các cửa sổ kết thúc trước phút lỗi vẫn có kết quả. Xem `run_errors` để biết ngày và đường nền gặp lỗi. `outcomes.csv` và `timelines.csv` tách từng đường nền, cùng một đường Binance cho mỗi ca. Lượt đi ngang được lưu trong bộ kết quả đối chứng riêng.

Chạy thêm mức độ nhạy 1,5× bằng `py -B -m abm.history_abm_dynamic --add-1-5`. Lượt này giữ riêng trong `results/history_abm_dynamic_1_5/`. Lệnh đối chiếu ngày, đoạn giá, lượt tắt và kết quả Binance với lần chạy gốc trước khi xuất `matched_summary.json`. Bảng này so cả bốn hệ số trên cùng những ngày có đủ năm cặp hợp lệ tại mỗi cửa sổ.

## Dashboard offline

~~~powershell
py -B -m abm.dashboard_data
py -m http.server 8000 --bind 127.0.0.1 --directory results/dashboard
~~~

Mở [dashboard tại localhost](http://127.0.0.1:8000/). Giữ cửa sổ terminal chạy trong lúc sử dụng. Gói tĩnh chỉ dùng tệp cục bộ trong `results/dashboard/`. Sau khi cập nhật kết quả phân tích, chạy lại lệnh dựng để làm mới giao diện.

- **ABM đối chứng.** Ca 04/11/2025 minh họa chạm sớm, nút 21/11 minh họa chạm thêm. Hai ca mở ở đường 5, mức 1× và 60 phút. So đường tắt và bật trước, đọc kết quả của cả 5 đường, rồi bấm **Hiện giá Binance thật**. Thử mức 2× ngày 17/11/2025, đường 3 để xem cửa sổ 60 phút còn kết quả và 120 phút bị lỗi.
- **Tua giá lịch sử.** Chọn một ngày và một dải, bấm **Phát** hoặc kéo thanh thời gian. Tua lùi qua phút chạm để ẩn lại mốc. Màu của các ô 0,1% thể hiện dư nợ tại snapshot 00:00 UTC. Rê chuột, chạm vào ô hoặc dùng phím lên/xuống trên biểu đồ để xem giá, dư nợ, số vị thế và trạng thái chạm spot. Heatmap giữ dư nợ của snapshot trong suốt ngày. Bảng bên dưới giữ kết quả kiểm định theo dải 1%.

## Demo Sepolia

Xem [hướng dẫn triển khai và trình diễn](docs/huong-dan-demo-sepolia.md) để build dashboard, chuẩn bị ba tài khoản MetaMask và chạy hai kịch bản thanh lý.
