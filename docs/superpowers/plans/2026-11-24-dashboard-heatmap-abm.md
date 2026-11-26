# Kế hoạch triển khai dashboard ABM và heatmap Aave V3

> Triển khai theo từng tác vụ bằng superpowers:executing-plans sau khi duyệt.

**Mục tiêu** — Trình bày thí nghiệm chính từ mốc B. Người xem chọn một ca và một trong năm đường nền, so ABM tắt với ABM bật, rồi mở đường Binance thật để đối chiếu chạm, thủng và hồi. Tab lịch sử cho tua nến trên heatmap của 180 ngày.

**Kiến trúc** — Python kiểm tra các CSV, JSON và ZIP đã đối soát, rồi xuất dữ liệu tĩnh theo ngày. HTML, CSS và JavaScript chạy cục bộ qua máy chủ localhost. Biểu đồ dùng Canvas hoặc SVG có sẵn trong trình duyệt. Bản đầu trình bày các lượt đã chạy và có thể mở offline.

**Đặc tả** — [Đề cương đã chốt](../../../de-tai-aave-v3.md) · [Kết quả ABM đã chốt](../../../ket-qua-abm-da-chot.md)

## Phạm vi và mặc định

- Màn hình chính là **ABM đối chứng**. Mặc định giữ **1×**, **60 phút** và **đường nền lịch sử tương tự**. Có thể chuyển 0,5×, 1,5×, 2× hoặc cửa sổ 15 và 120 phút. Đường nền đi ngang là lựa chọn đối chứng phụ, dùng các mức đã có cho riêng thiết kế đó.
- Đề xuất chọn **21/11/2025** làm ca demo ban đầu, với nhãn **Ca minh họa**. Ngày này thể hiện khác biệt của một cặp, nên luôn kèm kết quả 4/5 và 5/5 của cả ca cùng kết quả toàn mẫu. Mọi ca có mốc B đều có thể chọn.
- Tab **Tua giá lịch sử** dùng nến Binance 1 phút ghép với heatmap cố định lúc 00:00 UTC. Giữ một thang màu chung cho 180 ngày, dùng thang log với nợ dương và màu riêng cho ô 0 USDC. Chú giải dùng giá trị USDC.
- Ca 10–11/10 giữ là dữ liệu phát lại riêng, không gộp vào hai tab của bản đầu. Demo blockchain và viết báo cáo là các đầu việc sau dashboard. Giữ repo offline, không commit hoặc push.

## Tệp dự kiến

| Tệp | Vai trò |
| --- | --- |
| `abm/dashboard_data.py` | Dựng và kiểm tra dữ liệu tĩnh |
| `dashboard/index.html`, `dashboard/style.css`, `dashboard/app.js` | Hai tab, biểu đồ, điều khiển tua và trạng thái đối chiếu |
| `tests/test_dashboard_data.py` | Kiểm tra dữ liệu theo ngày, trạng thái lỗi và liên kết danh mục |
| `results/dashboard/` | Gói tĩnh sinh từ mã và kết quả phân tích |
| `README.md` | Hướng dẫn dựng, mở và trình chiếu |

## 1. Đóng gói dữ liệu offline

- [ ] Xuất `data/index.json` có danh sách 180 ngày lịch sử, 48 ngày ABM có mốc B và danh mục các hệ số. Tải dữ liệu chi tiết chỉ khi chọn ngày.
- [ ] Xuất `data/history/YYYY-MM-DD.json` từ ZIP Binance và `results/history_hits/daily_bands.csv`. Mỗi ngày gồm mốc tham chiếu, 1.440 nến OHLC theo UTC và 10 dải với mép giá, dư nợ, nhãn và phút chạm. Kiểm tra SHA-256 theo báo cáo độ phủ.
- [ ] Xuất `data/abm/YYYY-MM-DD.json` từ `results/history_abm_dynamic/`. Mỗi ngày gồm mốc B, cụm nguồn, cụm đích, trạng thái sàng lọc, 5 đoạn đối chứng, chuỗi giá mô phỏng và một chuỗi Binance riêng. Gắn nguồn ngày và giờ của mỗi đoạn theo `matches.csv`. Lấy trạng thái từng cửa sổ từ `outcomes.csv`; giữ các nến có kết quả trước phút lỗi.
- [ ] Ghép riêng mức 1,5× từ `results/history_abm_dynamic_1_5/` sau khi đối chiếu khóa ngày × đường nền và xác nhận dữ liệu tắt/Binance giữa hai bộ khớp. Dùng `results/history_abm_counterfactual/` cho lựa chọn nền đi ngang.
- [ ] Xuất `data/summary.json` với kết quả chính 1×, so độ nhạy cùng mẫu từ `matched_summary.json` và bảng lịch sử từ `hit_rates.csv`. Sao chép cả bảng số liệu và nhãn mẫu số. Giao diện đọc các số đã kiểm chứng.
- [ ] Viết kiểm thử đầu tiên với tệp sai phút, dữ liệu 1,5× ghép sai đường, ô đích trống hợp lệ và timeline ngắn do lỗi mô phỏng. Lệnh dựng báo rõ tệp hoặc khóa lỗi nếu đầu vào không khớp. Chỉ xuất bản gói sau khi dữ liệu qua kiểm tra.

## 2. Màn hình chính ABM đối chứng

- [ ] Đặt chọn ngày, đường nền, hệ số và cửa sổ phía trên biểu đồ. Đặt 5 đường nền ở bộ chọn rõ số thứ tự và cho xem ngày, giờ nguồn của đường đang chọn.
- [ ] Vẽ **ABM tắt**, **ABM bật** từ mốc B, với nét và nhãn riêng. Dùng low để xác nhận chạm/thủng và close để xác nhận hồi. Đánh dấu dải nguồn, dải đích và các sự kiện xuất sẵn trong dữ liệu.
- [ ] Nút **Hiện giá Binance thật** mới phủ đường quan sát và hiện kết quả thực tế của ca. Trước khi bấm, biểu đồ, tooltip, nhãn sự kiện và vùng giá hiển thị chỉ dựa vào hai đường mô phỏng và các dải. Khi đổi ca, đặt lại trạng thái ẩn đường thật.
- [ ] Bảng bên dưới hiện số đường **chạm, thủng, hồi trên cả 5 đường**, cùng số mẫu khả dụng. Kết quả của đường đang chọn được nhấn riêng. Giữ phân biệt giữa **không chạm**, **không có cụm đích**, **đích đã chạm trước B**, **thiếu thời gian** và **lỗi mô phỏng**. Không có đích vẫn có thể đọc kết quả hồi.
- [ ] Mức 2× nếu lỗi sau khi đã hoàn tất cửa sổ 60 phút thì 60 phút vẫn có kết quả. Ở cửa sổ gặp lỗi, đường kết thúc tại phút hợp lệ cuối và hiện thông báo riêng. Khi chuyển sang nền đi ngang, chỉ hiện các hệ số thực sự có trong bộ đối chứng đó.
- [ ] Đặt kết quả toàn mẫu cạnh bảng từng ca. Ghi rõ **20 ngày / 100 cặp đường nền** cho kết quả chạm chính và **19 ngày / 95 cặp** cho độ nhạy cùng mẫu ở 60 phút. Giải thích 58% ngay cạnh số liệu nếu hiển thị. Đó là 29/50 đường mô phỏng ở 10 ngày Binance đã chạm.

## 3. Tab tua giá lịch sử

- [ ] Chọn một trong 180 ngày và một trong 10 dải. Vẽ heatmap cố định, phủ nến 1 phút. Hiện số USDC, khoảng giá và trạng thái dải được chọn.
- [ ] Thêm **Phát**, **Tạm dừng**, thanh thời gian và **Về đầu**. Bắt đầu ở 00:00 UTC với heatmap và giá mốc. Hiện nến dần và chỉ đánh dấu chạm khi nến xác nhận đã xuất hiện. Tua lùi qua phút chạm phải ẩn lại mốc. Đổi ngày sẽ dừng phát và đặt lại con trỏ.
- [ ] Hết 24 giờ mà chưa chạm thì hiện **Không chạm trong 24 giờ**. Dùng kết quả chạm đã kiểm định, gồm quy tắc nghiêm cho dải 0–1%.
- [ ] Bảng dưới biểu đồ mặc định so nợ cao và thấp trong cùng dải. Có lọc trước/sau, biến động thấp/cao và độ nhạy bỏ dải 0–1%. Hiện số chạm/tổng số, tỷ lệ và nhãn mẫu mỏng. Tỷ lệ gộp có nhãn mô tả.

## 4. Nghiệm thu trước khi trình chiếu

- [ ] Chạy `py -B -m unittest discover -s tests` và `py -B -m abm.dashboard_data`. Xác nhận đủ 180 tệp lịch sử, 48 tệp ngày ABM và 240 đường nền lịch sử tương tự.
- [ ] Mở với `py -m http.server 8000 --bind 127.0.0.1 --directory results/dashboard`. Kiểm tra tải offline, cửa sổ màn hình trình chiếu, thao tác bàn phím và chuyển tab không mất trạng thái đang xem.
- [ ] **Ca 21/11/2025, 1×, 60 phút.** Kiểm tra bảng chạm 4/5 khi tắt và 5/5 khi bật. Binance chỉ hiện sau khi bấm nút. Thử đổi đường nền và quay lại.
- [ ] **Ca 15/07/2025.** Hiện trạng thái không có cụm đích và vẫn có kết quả hồi nếu đủ cửa sổ. **Ca 14/12/2025.** Cửa sổ 15 phút có thể đọc, cửa sổ 60 phút báo thiếu thời gian.
- [ ] **Ca 17/11/2025, đường 3, mức 2×.** Cửa sổ 60 phút giữ kết quả, 120 phút báo lỗi. **Ca 19/11/2025, đường 4, mức 2×.** Giữ kết quả 15 phút, báo lỗi ở 60 phút.
- [ ] Kiểm tra tua tới rồi lùi qua lần chạm, nến cuối lúc 23:59 và bộ lọc bỏ dải 0–1%. Đối chiếu hàng 6–7% toàn mẫu với nhóm thấp 1/40 và nhóm cao 9/55.
- [ ] Ghi lệnh dựng, cách mở và một kịch bản demo trong README. Dùng file kết quả đã chốt để đối chiếu số liệu trước khi bắt đầu viết báo cáo.

## 5. Đọc sự kiện trực tiếp trên biểu đồ ABM

- [x] Dùng mốc sự kiện đã xuất trong từng cửa sổ. Ghép chạm và thủng với đáy nến của phút ghi nhận. Ghép hồi với giá đóng cửa của nến thứ hai ngay trước thời điểm ghi nhận. Đặt dấu tại giá nến và dóng tới mép dùng để xét.
- [x] Gắn giá cho hai mép cụm đích. Hiện popup khi rê tới dấu hoặc chạm trên màn hình cảm ứng. Popup ghi đường giá, giờ UTC, phút kể từ B và phép so sánh. Gộp các đường ghi nhận cùng loại sự kiện trong cùng phút. Giá Binance chỉ xuất hiện khi người xem bật đối chiếu.
- [x] Bảng bên phải hiện phép so sánh ngay cả khi không mở popup. Nếu cửa sổ hợp lệ mà chưa chạm, ghi đáy thấp nhất và khoảng cách đến ngưỡng. Giữ trạng thái dữ liệu thiếu, không có đích và lỗi mô phỏng.
- [x] Nghiệm thu ca 21/11/2025, đường 5, mức 1×, 60 phút. Đáy lượt tắt 2.775,55 còn cách ngưỡng 0,57. Lượt bật chạm tại đáy 2.762,64 và Binance chạm tại đáy 2.770,27 trong cùng phút. Kiểm tra popup ẩn ngoài vùng dấu, xử lý chạm trên màn hình nhỏ và không đổi cách đếm sự kiện.
