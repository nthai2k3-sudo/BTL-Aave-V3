# Kế hoạch chạy lại ABM đối chứng trên 180 ngày

> Triển khai tuần tự theo superpowers:executing-plans sau khi người dùng duyệt. Đề cương gốc nằm ở [de-tai-aave-v3.md](../../../de-tai-aave-v3.md).

**Mục tiêu** — Đo khi nào phản hồi từ WETH bán sau thanh lý làm giá mô phỏng chạm thêm cụm sâu. Sau khi ghi kết quả mô phỏng, đối chiếu sự kiện chạm, thủng và hồi với nến Binance thật.

**Cách triển khai** — Dùng lại mô hình Python và dữ liệu đã đối soát. Thêm lệnh chạy thí nghiệm mới và bộ kết quả riêng. Dùng các bảng đầu ra cho dashboard sau khi nghiệm thu thí nghiệm.

## Dữ liệu và phạm vi

- Dùng đủ 180 snapshot 00:00 UTC, tệp độ phủ, nến Binance ETH/USDC 1 phút và heatmap ngày đã có. Hai ngày 10–11/10/2025 vẫn là ca phát lại riêng.
- Nguồn là dải có mức giá cao nhất trong phút thanh lý đầu tiên thuộc heatmap. Đích là dải nợ cao gần nhất bên dưới, cách mép dưới nguồn tối đa 2%. Nhãn nợ cao lấy từ `group_strict_common` trong `daily_bands.csv`. Đây là phân nhóm chung đã dựng cho mẫu lịch sử.
- Cửa sổ chính 60 phút, hai cửa sổ độ nhạy 15 và 120 phút, tính cả phút B. Các mức phản hồi 0,5×, 1×, 2× dùng từ `inputs/run_config.json`, mức 1× là chính. Giữ thưởng 5%, chi phí cố định 21,61 USDC và suy giảm tuyến tính 20 phút như bản hiện hành.
- ABM tắt phản hồi 180 ngày đã có dùng nến thật suốt 24 giờ. Chỉ dùng đầu ra đó để kiểm tra chéo phần chạy trước B. Cả lượt tắt và lượt bật của thiết kế mới cùng dùng đường nền đi ngang sau B.
- Kết quả mới ghi trong `results/history_abm_counterfactual/`. Giữ các kết quả cũ để tái lập. Chạy offline, không commit hoặc push. Nếu chương trình gặp ngày lỗi, ghi ngày, cửa sổ và lỗi cụ thể trước khi diễn giải tỷ lệ.

## 1. Nạp dữ liệu và dựng danh sách sàng lọc

**Tệp dự kiến:** `abm/history_abm_counterfactual.py`, `tests/test_history_abm_counterfactual.py`.

- [ ] Tái sử dụng `verified_days`, `load_candles`, bộ đọc snapshot đã đối soát và quy tắc dải trong `analysis.build_zones`. Kiểm tra hash ZIP, đúng 180 ngày, đủ 1.440 nến/ngày và snapshot đúng block. Tách danh mục mô phỏng đầy đủ khỏi tập vị thế `HF ≥ 1` dùng để lập heatmap.
- [ ] Ghép các ví vào dải đúng quy tắc biên hiện hành. Đối chiếu 10 dải mỗi ngày với bảng lịch sử theo mép giá và dư nợ. Nạp nhãn `high` từ bảng đó, cùng một ngưỡng cho cả hai giai đoạn. Không dùng ba mã dải cố định của ca 10–11/10 để gán cho 180 ngày.
- [ ] Thêm kiểm thử cho ví nằm đúng mép giữa hai dải, ví ngoài 0–10%, ví `HF < 1` tại snapshot và dữ liệu lệch block. Ngày lỗi đầu vào phải được nêu rõ.

## 2. Xác định mốc B và trạng thái chung

**Tệp dự kiến:** `abm/history_abm_counterfactual.py`; chỉ tách helper ở `abm/model.py` nếu cần tái sử dụng bước thanh lý theo lô.

- [ ] Chạy theo phút từ snapshot, dùng close đã biết của phút trước và phản hồi tắt trong phần chung. Dùng lại đúng logic xét lô, lợi nhuận và cập nhật vị thế. Các giao dịch ở ví ngoài heatmap trước B vẫn cập nhật danh mục.
- [ ] Ở phút đầu tiên có lô thanh lý chứa ví thuộc heatmap, đặt mốc B ở **đầu phút**. Lưu trạng thái danh mục ngay trước lô B và giá đóng cửa phút trước. Nếu cùng lô có ví ở nhiều dải, chọn dải có giá cao nhất.
- [ ] Tìm đích nợ cao gần nhất bên dưới có khoảng cách `(mép dưới nguồn − mép trên đích) / mép dưới nguồn ≤ 0,02`. Chỉ xét nến thật đã hoàn tất trước B để kiểm tra đích từng bị chạm. Ghi trạng thái `eligible`, `no_source`, `no_target` hoặc `target_touched_before_B` cho từng ngày. Chạy phần theo dõi hồi cho ngày có nguồn dù đích trống hoặc đã chạm trước B.
- [ ] Kiểm thử phút B có nhiều dải, dải đích cách đúng 2%, đích đã chạm trước B và ngày không có nguồn. Kiểm thử thay toàn bộ nến thật từ B trở đi vẫn giữ nguyên mốc B, nguồn, đích và trạng thái danh mục trước B.

## 3. Chạy đối chứng và đo ba mốc

**Tệp dự kiến:** `abm/history_abm_counterfactual.py`; tái sử dụng `abm/model.py` và quy tắc đo trong `abm/analysis.py`.

- [ ] Tạo nến nền từ B với low và close đều bằng close Binance ngay trước B. Chạy từ cùng trạng thái trước lô B bằng bốn hệ số, gồm tắt và ba mức bật. Giới hạn tới 120 phút hoặc cuối ngày. Lô đầu ở B phải trùng giữa bốn lượt. Chỉ giá sau lô mới khác khi có phản hồi.
- [ ] Cắt từng đường ra cửa sổ 15, 60 và 120 phút. Đánh dấu cửa sổ thiếu ở cấp ngày × cửa sổ, tách khỏi trạng thái không chạm hoặc chưa hồi.
- [ ] Đo chạm đích khi low ≤ mép trên, thủng khi low < mép dưới, và hồi nguồn khi hai close liên tiếp > mép trên nguồn. Ghi thời điểm chạm/thủng theo phút mở nến, hồi theo thời điểm đóng nến xác nhận thứ hai, cùng đáy thấp nhất từ phút thủng đến hết cửa sổ.
- [ ] Kiểm thử các ca chạm mà chưa thủng, thủng rồi hồi, thủng mà chưa hồi, chỉ hồi, cửa sổ thiếu vì qua nửa đêm và ca có nguồn nhưng thiếu đích. Kiểm thử bật/tắt cùng lô B và mức tắt đi ngang đúng giá nền.

## 4. Đối chiếu Binance và xuất kết quả

**Tệp dự kiến:** `results/history_abm_counterfactual/{screening.csv,outcomes.csv,summary.json}`.

- [ ] Tính các chỉ số ABM trước khi đưa nến Binance từ B trở đi vào bước đối chiếu. Áp dụng cùng cụm, cửa sổ và điều kiện chạm/thủng/hồi cho Binance. Ghi chênh lệch thời gian nếu cả Binance và lượt mô phỏng đều chạm.
- [ ] Ghi `screening.csv` cho đủ 180 ngày, gồm kỳ, block, B, dải nguồn, dải đích và lý do. Ghi `outcomes.csv` theo ngày × cửa sổ × đường giá, cùng thời điểm chạm, thủng, hồi, đáy sau thủng, số lượt thanh lý mô phỏng và USDC trả nợ. Ô thanh lý của đường Binance để trống khi chưa có log Aave cho cửa sổ đó. Lưu đường giá theo phút của các ca đã chạy để dashboard có thể phát lại.
- [ ] Ghi `summary.json` với mẫu số theo từng cửa sổ. Chỉ số chính gồm số ca bật 1× chạm và tắt không chạm trên số ca có đích hợp lệ, đủ 60 phút. Báo thêm các trường hợp khớp hoặc lệch so với Binance ở cả lượt bật và tắt, kết quả trước/sau, các cửa sổ và hệ số độ nhạy. Nếu mẫu số bằng 0, ghi không tính được tỷ lệ.
- [ ] Kiểm thử ca ABM chạm nhưng Binance không chạm, ca Binance chạm nhưng ABM không chạm, và ca cả hai không chạm. Ca có đích hợp lệ và cửa sổ đầy đủ vẫn ở mẫu số khi không chạm.

## 5. Nghiệm thu trước khi cập nhật dashboard

- [ ] Chạy `py -B -m unittest discover -s tests`.
- [ ] Chạy `py -B -m abm.history_abm_counterfactual` và xác nhận có 180 dòng sàng lọc, số dòng khớp với lý do sàng lọc, mẫu số khớp với các ca đủ điều kiện. Chọn vài ca để đối chiếu lô B, sự kiện và mốc thời gian trực tiếp với dữ liệu phút.
- [ ] Xác nhận các kết quả lịch sử đã công bố và lượt ABM tắt dùng nến thật còn nguyên. Nếu có lỗi chạy hoặc số ca hợp lệ quá ít, báo cụ thể trước khi đổi ngưỡng, đổi cách chọn ca hoặc rút kết luận.
- [ ] Khi đã có kết quả, cập nhật kế hoạch dashboard để phần ABM trình bày đường mô phỏng trước, rồi mở đường Binance từ B để đối chiếu. Giữ heatmap tua giá lịch sử và ca phát lại 10–11/10 làm phần riêng.

## Hợp đồng triển khai

### Các hàm và trách nhiệm

| Hàm dự kiến | Dữ liệu vào | Đầu ra và điều kiện |
| --- | --- | --- |
| `model.liquidation_batch(positions, reference_close, config)` | Danh mục tại đầu phút, close đã biết, cấu hình | Trả lô `Liquidation` theo thứ tự danh mục. Chỉ đọc trạng thái. `simulate` và bước tìm mốc B dùng chung hàm này, rồi áp dụng thay đổi số dư sau khi đã xét cả lô. |
| `screen_day(positions, zones, bars, initial_close, off_config)` | Danh mục đầy đủ, các dải với tập ví cố định, nến theo UTC | Trả lý do sàng lọc, `branch_minute_index`, nguồn, đích nếu có, close ngay trước B và các vị thế ngay trước lô B. Ở phút B, đọc thời điểm mở nến và close phút trước. `low` và `close` thực tế của nến B chỉ được dùng ở bước đối chiếu. |
| `make_flat_bars(branch_start, anchor_close, available_minutes)` | Mốc B, close phút trước, số phút còn lại trong ngày | Trả tối đa 120 nến liên tiếp có low và close cùng bằng giá mốc. Thời điểm được dựng từ đồng hồ UTC. |
| `measure_outcome(bars, source, target, horizon_minutes)` | Đường giá sau B, dải nguồn, dải đích có thể trống, cửa sổ | Trả trạng thái đủ cửa sổ và thời điểm chạm, thủng, hồi, cùng đáy sau khi thủng. Chỉ nến trong cửa sổ mới được dùng. Ghi kết quả đích trống nếu ca không có đích hợp lệ. |
| `run(…)` | Các đường dẫn dữ liệu của repo, cấu hình và thư mục đầu ra | Ghi bốn lượt mô phỏng trước bước đối chiếu Binance cho từng ca. Tạo đủ các bảng sàng lọc, đường giá, kết quả và tổng hợp. |

Mốc B là **đầu phút**, nên không áp dụng lô B vào danh mục khi lưu trạng thái. Từng lượt sau B sẽ tự áp dụng lô đó đúng một lần. Các lô thanh lý xảy ra trước B đã cập nhật danh mục chung. Khi gặp ngày chậm ở bước sàng lọc, đo thời gian trước khi tối ưu. Mọi tối ưu phải giữ nguyên danh mục và giao dịch, kiểm tra bằng so sánh với phiên bản duyệt đầy đủ.

### Lệnh và định dạng đầu ra

Lệnh đầy đủ dùng đường dẫn mặc định của repo. Tùy chọn `--date YYYY-MM-DD` và `--out` phục vụ chạy thử một ca vào thư mục riêng. Chỉ lượt đủ 180 ngày mới phát hành bảng tổng hợp chính.

```powershell
py -B -m unittest discover -s tests -p test_history_abm_counterfactual.py
$sampleDate = Read-Host 'Nhap ngay chay thu (YYYY-MM-DD)'
py -B -m abm.history_abm_counterfactual --date $sampleDate --out results/history_abm_counterfactual_smoke
py -B -m abm.history_abm_counterfactual
py -B -m unittest discover -s tests
```

| Tệp | Khóa chính | Các cột tối thiểu |
| --- | --- | --- |
| `screening.csv` | `date_utc` | `period`, `snapshot_block`, `status`, `branch_utc`, `anchor_close_usdc`, `source_band`, `target_band`, mép giá nguồn và đích, số phút còn lại, lỗi nếu có |
| `outcomes.csv` | `date_utc × window_minutes × run` | `window_complete`, `target_eligible`, `first_touch_utc`, `first_break_utc`, `recovery_utc`, `lowest_after_break_usdc`, `liquidations`, `usdc_repaid`, `touch_difference_vs_binance_minutes` |
| `timelines.csv` | `date_utc × minute_utc × run` | `low_usdc`, `close_usdc`, `oracle_usdc`, `impact_fraction`, `liquidations`, `usdc_repaid` |
| `summary.json` | Cửa sổ, mức tác động và giai đoạn | Số ngày theo lý do sàng lọc, mẫu số hợp lệ, số bật chạm thêm, bảng khớp/lệch Binance, số ca thủng/hồi và số ca lỗi |

Các giá trị `run` gồm `off`, `deep` (0,5×), `medium` (1×), `thin` (2×) và `binance`. Các trường liquidation, oracle và tác động mô phỏng để trống cho Binance. Mốc thời gian ghi ISO 8601 UTC. Chênh lệch thời gian chạm tính bằng **phút mô phỏng trừ phút Binance**, chỉ có giá trị khi cả hai chạm trong cửa sổ hợp lệ.

### Các bài kiểm thử quyết định

1. **Không dùng dữ liệu sau B để dựng mô phỏng.** Thay toàn bộ low và close thật từ B trở đi trong một mẫu thử. Mốc B, nguồn/đích, bốn lượt ABM và kết quả mô phỏng phải bằng nhau. Chỉ kết quả đối chiếu Binance có thể thay đổi.
2. **Lô B chỉ chạy một lần.** Tạo danh mục với một giao dịch ngoài heatmap trước B và hai giao dịch ở hai dải trong B. Kiểm tra danh mục lưu đã phản ánh giao dịch trước B, nguồn là dải cao hơn và lô đầu của cả bốn lượt giống nhau.
3. **Điều kiện biên của cụm và thời gian.** Đích cách đúng 2% được chọn. Low bằng mép trên được tính là chạm, low bằng mép dưới chưa tính là thủng. Hai close trên mép nguồn xác nhận hồi tại giờ đóng nến thứ hai. Phút B được tính và nến đầu ngày tiếp theo nằm ngoài cửa sổ.
4. **Mẫu số và dữ liệu thiếu.** Ca hợp lệ không chạm vẫn góp vào mẫu số. Ca thiếu cửa sổ không góp vào tỷ lệ của cửa sổ đó. Ca không có đích vẫn có thể góp vào thống kê hồi. Nếu mẫu số 60 phút bằng 0 hoặc lượt chính bị lỗi, ghi tình trạng và số ca lỗi, rồi báo trước khi diễn giải.

### Trình tự chạy

1. Viết kiểm thử theo hợp đồng, xác nhận thất bại vì tính năng chưa có, rồi triển khai theo thứ tự mục 1–4.
2. Chạy thử trên dữ liệu lịch sử, đối chiếu mốc B và lô giao dịch với lượt tắt đã dùng nến thật. Chọn ngày chạy thử từ bước sàng lọc, theo loại ca và độ phủ, trước khi đối chiếu giá Binance sau B.
3. Chạy toàn bộ, xác nhận 180 dòng sàng lọc, kiểm tra tổng số ca hợp lệ theo cửa sổ và đối chiếu lại vài sự kiện trực tiếp từ dữ liệu phút. Lưu báo cáo kết quả và các trường hợp chưa đủ dữ liệu hoặc mô hình lỗi trước khi cập nhật dashboard.

