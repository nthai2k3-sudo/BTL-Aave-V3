# Kế hoạch trình diễn vị thế WETH/USDC trên Ethereum Sepolia

## Mục tiêu và phạm vi

Người xem theo dõi một ví vay USDC từ hợp đồng của nhóm, thấy HF thay đổi khi ví quản trị cập nhật giá, rồi xem một ví khác trả nợ thay và nhận WETH. Dashboard hiển thị bằng chứng giao dịch trên Sepolia Etherscan. Phần mô phỏng tác động bán WETH lên giá thuộc tab ABM. Demo blockchain kết thúc ở bước chuyển token và xử lý vị thế còn lại.

Thiết kế này cập nhật phương án sơ bộ tại mục 8 của de-tai-aave-v3.md. Dùng hai token có sẵn, tạo vị thế trước lớp và chạy hai kịch bản trên cùng một hợp đồng. Ba tài khoản trong cùng MetaMask lần lượt đóng vai người vay, quản trị oracle và liquidator.

## Chuẩn bị trước buổi học

| Nơi giữ | Số dư tối thiểu theo bộ số mặc định | Quyền cấp cho hợp đồng |
| --- | --- | --- |
| Người vay | 0,014375 WETH | 0,02 WETH cho hai lượt nạp và 10 USDC để trả nợ ở lượt đầu |
| Liquidator | 30 USDC | 30 USDC cho hai lượt thanh lý |
| Hợp đồng | 20 USDC vốn cho vay | Nhận vốn trước khi demo |
| Cả ba ví | Sepolia ETH trả gas | Kiểm tra đúng mạng 11155111 |

Wrap ETH thành WETH trước buổi học. Chọn USDC testnet của Circle tại 0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238 khi lấy báo giá Uniswap; có thể lấy cùng token qua faucet Circle. Địa chỉ WETH thực nhận từ thao tác wrap phải được xác minh trước triển khai. Ghi địa chỉ hai token, ba ví, hợp đồng và giao dịch triển khai vào cấu hình demo. Nếu đổi số tiền, tính lại số dư và allowance cần có cho cả hai lượt.

## Luồng ký và số liệu nhìn thấy

| Bước | Người ký | Kịch bản 50% | Kịch bản 100% |
| --- | --- | --- | --- |
| Chuẩn bị lượt | Quản trị | Đặt giá 3.000 USDC/WETH | Sau khi đóng vị thế cũ, đặt lại 3.000 |
| 1. Nạp thế chấp | Người vay | 0,01 WETH | 0,01 WETH |
| 2. Vay | Người vay | 20 USDC, HF 1,20 | 20 USDC, HF 1,20 |
| 3. Hạ giá | Quản trị | Đề xuất 2.400, HF 0,96 | Đề xuất 2.250, HF 0,90 |
| 4. Thanh lý | Liquidator | Trả 10 USDC, nhận 0,004375 WETH | Trả 20 USDC, nhận khoảng 0,009333 WETH |
| Sau thanh lý | Người xem | Nợ 10 USDC, còn 0,005625 WETH, HF 1,08 | Hết nợ, còn khoảng 0,000667 WETH |
| Đóng vị thế | Người vay | Trả 10 USDC, rút toàn bộ WETH còn lại | Rút toàn bộ WETH còn lại |

Các trường nạp và vay cho phép chỉnh. Hai nút kịch bản tính giá từ số dư hiện hành để đạt HF mục tiêu. Giá mới và HF dự kiến được hiển thị trước khi quản trị ký. Người vay có thể giữ vị thế, trả một phần, trả hết, hoặc rút một phần khi HF sau rút ≥ 1. Chỉ chuyển sang lượt hai sau khi ví vay đã có cả nợ và thế chấp bằng 0.

## Màn hình trình chiếu và tiêu chí hoàn thành

Tab thứ ba “Demo Sepolia” hiển thị bước hiện tại, địa chỉ cần ký, ví đang kết nối, thao tác và thay đổi dự kiến. Giao dịch có các trạng thái chờ ký, đã gửi, xác nhận thành công hoặc thất bại. Mỗi hash có link explorer ngay khi gửi. Có link riêng tới hợp đồng. Nút Đổi tài khoản và Ngắt kết nối ví giữ nguyên vị thế đang xem và lịch sử hai lượt.

Demo đạt khi cả hai kịch bản hoàn tất trên Sepolia, mỗi bước đối chiếu được bằng receipt, số dư và sự kiện. Bằng chứng cho báo cáo gồm địa chỉ hợp đồng, hash hai giao dịch thanh lý và ảnh trước/sau. Các con số trên là tiêu chí nghiệm thu cho lần chạy tương lai.
