# Hướng dẫn triển khai bằng Remix IDE và trình diễn Demo Sepolia

## Chạy với hợp đồng của nhóm

Mở PowerShell tại gốc repo và chạy `py -m http.server 8000 --bind 127.0.0.1 --directory results/dashboard`. Mở [dashboard](http://127.0.0.1:8000/) và chọn **Demo Sepolia**. Nếu dùng hợp đồng đã có, đi thẳng đến mục 3 và nhập địa chỉ dưới đây. Mục 2 dành cho người muốn triển khai một hợp đồng mới bằng Remix.

| Thiết lập | Giá trị trên Ethereum Sepolia |
| --- | --- |
| DemoLending | [`0xfB1E0710393d86814afBF49dad20337b0d18e092`](https://sepolia.etherscan.io/address/0xfB1E0710393d86814afBF49dad20337b0d18e092) |
| WETH | `0xfFf9976782d46CC05630D1f6eBAb18b2324d6B14` |
| USDC | `0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238` |
| Quản trị của hợp đồng này | `0x5fE1c115F3EF2D73Ab0cEf29C77D2D9A313F5e06` |

Người trình diễn cần điều khiển ví quản trị trên để cập nhật giá của hợp đồng này. Nếu dùng ba ví riêng của bạn, triển khai hợp đồng mới với ví quản trị của bạn. Với hợp đồng đã dùng, kiểm tra giá hiện tại, vị thế, vốn khả dụng và quyền chi token trước khi chạy lại. Chỉ nạp thêm vốn nếu số dư khả dụng thấp hơn khoản định vay. Ví người vay cấp quyền USDC để trả phần nợ còn lại ở kịch bản 50%. Sau khi kết thúc lượt trước, quản trị có thể đưa giá về 3.000.

## 1. Chuẩn bị ví và token

- Dùng ba tài khoản MetaMask riêng cho người vay, quản trị oracle và liquidator. Chọn **Ethereum Sepolia**, chain ID **11155111**, và để lại Sepolia ETH trong cả ba ví để trả gas.
- Người vay cần ít nhất **0,014375 WETH** cho hai lượt. Wrap Sepolia ETH và sao chép địa chỉ hợp đồng WETH từ token thực nhận. Giao diện yêu cầu WETH có 18 chữ số thập phân.
- Chuẩn bị **20 USDC** trong ví quản trị để nạp vào hợp đồng và **30 USDC** trong ví liquidator. Demo dùng **Circle USDC testnet** tại `0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238`. Kiểm tra địa chỉ token trong ví. Có thể lấy từ [Circle Faucet](https://faucet.circle.com/) hoặc đổi trước trên Sepolia nếu Uniswap có báo giá cho địa chỉ này.

## 2. Biên dịch và deploy bằng Remix IDE

1. Mở [Remix IDE](https://remix.ethereum.org/). Trong **File Explorer**, tải lên file `contracts/src/DemoLending.sol` hoặc tạo file cùng tên và dán toàn bộ nội dung. File này tự chứa interface ERC-20 và mã hợp đồng.
2. Trong **Solidity Compiler**, chọn **0.8.30**, mở **Advanced Configurations**, chọn **EVM Version: Shanghai** và để **Enable optimization** tắt để khớp cấu hình build của repo. Bấm **Compile DemoLending.sol**.
3. Trong MetaMask, chọn ví **quản trị** và mạng **Ethereum Sepolia**. Trong **Deploy & Run Transactions**, chọn **Browser Extension** và MetaMask. Một số phiên bản Remix hiển thị **Injected Provider – MetaMask**. Kiểm tra đúng địa chỉ ví quản trị, đúng Sepolia (chain ID 11155111) và để **Value = 0**.
4. Chọn contract **DemoLending**, mở các trường constructor cạnh nút **Deploy** và điền:

| Trường Remix | Giá trị |
| --- | --- |
| `weth_` | Địa chỉ hợp đồng WETH thực nhận sau khi wrap trên Ethereum Sepolia |
| `usdc_` | `0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238` |
| `admin_` | Địa chỉ công khai của ví quản trị |
| `initialPrice` | `3000000000` |

Giá trong constructor dùng đơn vị micro-USDC. `3000000000` tương ứng **3.000 USDC/WETH**. Khi thao tác trên dashboard, nhập `3000` vì giao diện tự quy đổi.

5. Bấm **Deploy** và xác nhận trong MetaMask. Sau khi giao dịch thành công, sao chép **địa chỉ hợp đồng** ở **Deployed Contracts**. Có thể mở hợp đồng trong Remix và đọc lại `price`, `admin`, `weth`, `usdc` để đối chiếu. Lưu riêng hash triển khai để xem receipt trên Sepolia Etherscan. [Hướng dẫn Deploy & Run của Remix](https://remix-ide.readthedocs.io/en/latest/run.html)

## 3. Gắn hợp đồng đã deploy vào dashboard

Nếu repo đã có `results/dashboard/sepolia-artifact.json` và `results/dashboard/ethers.umd.min.js`, chỉ cần chạy máy chủ. Nếu thiếu chúng, tạo lại từ gốc repo:

```powershell
npm.cmd ci --prefix contracts --ignore-scripts
node contracts/build.cjs
py -B -m abm.dashboard_data
```

```powershell
py -m http.server 8000 --bind 127.0.0.1 --directory results/dashboard
```

1. Mở http://127.0.0.1:8000 và chọn **Demo Sepolia → Thiết lập hợp đồng và ba ví**. Điền WETH, ba địa chỉ ví và dán địa chỉ vừa sao chép vào **Hợp đồng đã triển khai**. Bấm **Lưu cấu hình**. Với hợp đồng vừa triển khai, giá khởi đầu phải hiện **3.000 USDC/WETH**. Nút **Triển khai trên Sepolia** dành cho lần tạo hợp đồng từ dashboard. Khi đã deploy bằng Remix, dùng địa chỉ vừa lưu để thao tác tiếp.

2. Với ví quản trị, ký **Nạp vốn 20 USDC** một lần. Xem **Vốn khả dụng** đã tăng thêm 20 USDC.
3. Chuyển sang ví người vay, ký **Cấp quyền 0,02 WETH** và **Cấp quyền trả nợ 10 USDC**. Chuyển sang liquidator, ký **Cấp quyền thanh lý 30 USDC**. Kiểm tra mỗi giao dịch thành công trên Etherscan. Các quyền cấp cho địa chỉ hợp đồng vừa triển khai. Mức quyền trên khớp hai lượt mặc định.
4. Để vị thế người vay trống và giá thử nghiệm ở **3.000 USDC/WETH** trước lúc lên lớp.

## 4. Trình diễn hai lượt

| Thao tác | Lượt 50% | Lượt 100% |
| --- | --- | --- |
| Người vay ký **Nạp WETH**, rồi **Vay USDC** | Nạp 0,01 WETH, vay 20 USDC. HF 1,20. | Mở vị thế mới với cùng bộ số. |
| Chọn kịch bản, quản trị ký **Cập nhật giá** | Giá 2.400, HF 0,96. | Giá 2.250, HF 0,90. |
| Liquidator ký **Thanh lý** | Trả 10 USDC, nhận 0,004375 WETH. Vị thế còn nợ 10 USDC, HF 1,08. | Trả 20 USDC, nhận khoảng 0,009333 WETH. Vị thế hết nợ. |
| Người vay xử lý vị thế | Bấm **Điền toàn bộ nợ**, ký **Trả nợ**, bấm **Điền mức rút tối đa** rồi ký **Rút WETH**. | Điền mức rút tối đa rồi ký **Rút WETH** để nhận khoảng 0,000667 WETH. |

Giữa hai lượt, kiểm tra nợ và thế chấp đều về 0. Ví quản trị bấm **Điền giá ban đầu** rồi ký **Cập nhật giá** để đưa giá về 3.000. Nếu muốn trình bày rút hoặc trả một phần, nhập số tiền trong giới hạn giao diện hiển thị. Tính lại số dư, vốn và allowance nếu thay bộ số hoặc diễn tập thêm lượt.

## 5. Theo dõi giao dịch và lấy bằng chứng

- Dùng **Đổi tài khoản** hoặc chuyển trực tiếp trong MetaMask. **Ngắt kết nối ví** giữ lịch sử hiển thị và các quyền ERC-20 đã ký.
- Khi thấy trạng thái chờ xác nhận, mở link giao dịch trên Sepolia Etherscan. Nếu đã gửi thành công, đợi dashboard xác nhận hoặc tải lại số liệu bằng **Làm mới số liệu**. Kiểm tra receipt trước khi gửi lại giao dịch.
- Lưu địa chỉ hợp đồng, hash triển khai và hai hash thanh lý để đưa vào báo cáo. Chụp bảng vị thế ngay trước và sau mỗi lần thanh lý. Hợp đồng dùng giá do ví quản trị đặt để tái hiện tình huống trên lớp.


Nếu MetaMask thay thế hoặc hủy giao dịch trong lúc dashboard đã đóng, sao chép hash giao dịch thay thế đã xác nhận từ MetaMask hoặc Etherscan. Điền hash tại **Giao dịch của phiên demo** rồi bấm **Đối chiếu giao dịch thay thế**. Dashboard kiểm tra người gửi và nonce trước khi cập nhật trạng thái.

## 6. Lịch sử và kiểm tra trước buổi trình bày

Khi giao dịch nạp mở vị thế mới đã xác nhận, dashboard bắt đầu dây mới. Nút **Lịch sử** mở các dây cũ trên cùng trình duyệt và cấu hình, kèm giờ Việt Nam, kịch bản và lượng WETH đã rút. Khi đổi máy hoặc dùng trình duyệt mới, dùng hash để tra lại trên explorer.

Từ gốc repo, chạy kiểm thử Python và kiểm thử hợp đồng cục bộ trên Windows:

```powershell
py -B -m unittest discover -s tests -q
node --test contracts/test/demo.test.cjs
```

Lệnh thứ hai cần Node.js và các dependency trong contracts/node_modules (xem mục 3). Bài test tự khởi động Anvil ở cổng 18545, triển khai token thử và chạy hai lượt liên tiếp. Khi chuyển máy để trình bày, sao chép toàn bộ results/dashboard/ đã dựng. Để dựng lại bằng abm.dashboard_data, cần cả bộ dữ liệu lịch sử và các kết quả ABM tại chỗ.

Ví dụ đã xác nhận cho kịch bản 100%: [thanh lý 20 USDC](https://sepolia.etherscan.io/tx/0x170b04c251ed2dd1bc1f27e56570aa6585bd7b3b2843cbf23969a84604960202), sau đó [rút phần WETH còn dư](https://sepolia.etherscan.io/tx/0xf185a742f9ed0b8f09a32b560f40b46794585b201fdcc8f754bc43420f4b83db).
