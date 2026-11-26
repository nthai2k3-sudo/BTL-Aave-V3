# Kế hoạch triển khai tab Demo Sepolia và hợp đồng cho vay

Đọc cùng 2026-11-25-ke-hoach-demo-sepolia.md. Thứ tự triển khai đi từ phép tính nguyên, hợp đồng và kiểm thử cục bộ đến kết nối ví, triển khai testnet và diễn tập. Công cụ đề xuất là Solidity, Foundry và ethers v6 đóng gói cục bộ cho tab HTML/JS hiện tại. Ghi phiên bản cụ thể được dùng khi bắt đầu phát triển.

### 1. Chốt cấu hình triển khai bằng dữ liệu đọc từ chain

- [ ] Tạo thư mục contracts với cấu hình Foundry, mã nguồn, test và script triển khai. Tạo cấu hình public cho chain 11155111, Circle USDC, WETH, địa chỉ ví và explorer. Để trống địa chỉ deployment cho đến khi có receipt.
- [ ] Đối chiếu token WETH người vay thực nhận sau wrap và token USDC theo địa chỉ Circle. Gọi decimals, balanceOf, allowance và kiểm tra bytecode tại địa chỉ. Yêu cầu WETH 18 và USDC 6 chữ số thập phân. Trước khi ký triển khai, hiển thị lại mạng, token, ví quản trị và số dư gas.
- [ ] Các thao tác ký dùng ví của nhóm. Cấu hình public chỉ chứa địa chỉ, ABI và thông tin deployment.

### 2. Viết hợp đồng và xác định chính xác phép làm tròn

- [ ] Thêm contracts/src/DemoLending.sol. Constructor nhận hai ERC-20, quản trị và giá ban đầu. Giá là micro-USDC cho 1 WETH. Giữ token cố định, quản trị riêng cho setPrice với giá dương. Sổ vị thế theo địa chỉ gồm WETH thế chấp C và USDC nợ D. Nạp vốn USDC vào hợp đồng trước lượt đầu.
- [ ] Cài deposit, borrow, repay, withdraw, liquidate(borrower), setPrice và hàm đọc vị thế, xem trước thanh lý và hạn mức rút. Dùng safe ERC-20 transfers. Ghi sự kiện chứa người thực hiện, ví vay và số token thực chuyển. Đối chiếu số dư trước/sau giao dịch.
- [ ] Gọi V = floor(C × price / 10^18) tính theo micro-USDC. Sau vay, tổng nợ ≤ 70% V và hợp đồng đủ USDC. Khi rút với D > 0, kiểm tra 80% giá trị còn lại ≥ D. Tính lượng phải giữ bằng cách làm tròn lên, khớp đúng phép kiểm tra thực thi. D = 0 hiển thị “Đã hết nợ”. Cho trả từng phần hoặc toàn bộ, tránh số tiền 0 hoặc vượt nợ.
- [ ] So sánh ngưỡng HF bằng số nguyên trước khi làm tròn để hiển thị. HF ≥ 1 thì từ chối. Với 0,95 < HF < 1 dùng floor(D/2), với HF ≤ 0,95 dùng D. Số trả thực bằng mức nhỏ hơn giữa giới hạn trên và số nợ có thể trả từ WETH còn lại kể cả thưởng 5%. Quy đổi sang WETH theo giá, bảo đảm không vượt C. Từ chối lượng thực thi bằng 0, để lại nợ thiếu nếu cạn thế chấp. Tính lại ở thời điểm ký thực thi. Kiểm tra đủ số dư và allowance của liquidator.
- [ ] Tính gợi ý giá trên UI từ HF mục tiêu × D / (C × 0,8), chuẩn hóa đơn vị, rồi kiểm tra HF thực tại giá nguyên đã chọn. Chỉ hiện gợi ý khi cả nợ lẫn thế chấp dương. Người dùng có thể sửa trước khi ký.

### 3. Kiểm thử hợp đồng trước deployment

- [ ] Tạo contracts/test/DemoLending.t.sol với hai token thử cục bộ và ba địa chỉ. Chạy forge build, forge test. Kiểm tra sai vai trò cập nhật giá, thiếu allowance, thiếu vốn USDC, vượt 70%, không thể rút WETH của người khác.
- [ ] Kiểm tra đúng biên HF = 1, ngay dưới 1, đúng 0,95 và ngay trên 0,95. Kiểm tra tài sản thiếu để trả hết, bụi làm tròn, trả một phần, trả hết, rút tối đa rồi thử rút vượt một đơn vị.
- [ ] Chạy liên tiếp hai kịch bản theo bảng kế hoạch. Xác minh số dư từng ví, event, khoản thưởng, nợ về 0, WETH còn dư, giá đặt lại và số vốn USDC có thể tái sử dụng. Test không cho thanh lý lần nữa khi vị thế đã an toàn.

### 4. Tích hợp dashboard và ví

- [ ] Thêm tab trong dashboard/index.html, giao diện trong dashboard/style.css, adapter hợp đồng và MetaMask trong dashboard/sepolia.js. Mở rộng switchTab và wireEvents trong dashboard/app.js. Cập nhật abm/dashboard_data.py để xuất JS, ABI, thư viện và cấu hình cần thiết vào results/dashboard; giữ các tab nghiên cứu dùng được offline.
- [ ] Dựng khung trạng thái chứa mạng, vai trò, ví đang kết nối, người vay đang theo dõi, giá oracle, HF, dư nợ, WETH và giá tới hạn. Tách ví đang ký khỏi địa chỉ người vay được theo dõi. Tại mọi bước hiện yêu cầu cụ thể, kết quả dự kiến và link Sepolia Etherscan cho hợp đồng.
- [ ] Lắng nghe accountsChanged và chainChanged. Khi sai ví hoặc sai mạng, hiển thị hướng dẫn và khóa thao tác ký. Đổi tài khoản mở yêu cầu chọn ví nếu provider hỗ trợ. Logout xóa phiên kết nối giao diện, hỗ trợ thu hồi quyền kết nối khi ví cho phép. Giữ lịch sử demo và allowance ERC-20.
- [ ] Lưu mã lượt, hash, bước và địa chỉ người vay theo chain và deployment. Sau khi có hash hiện link explorer. Chỉ tiến bước khi receipt thành công và đã đọc lại vị thế. Khi reload hoặc logout vẫn theo dõi receipt bằng provider chỉ đọc. Mô tả riêng hủy ký, revert, giao dịch chờ và giao dịch thay thế. Tránh gửi trùng khi người dùng nhấn lại.
- [ ] Tách chuỗi bốn bước chính khỏi thao tác sau thanh lý. Cho nhập khoản trả, nút Trả hết, rút theo lượng chỉ định và Rút tối đa. Kiểm tra cả hai số dư bằng 0 trước khi cho tạo lượt tiếp. Khi bước tự chọn làm thay đổi vị thế, đọc lại báo giá và hạn mức.

### 5. Chạy thử ngoài lớp và bàn giao

- [ ] Chạy bộ test Python hiện có, xuất lại dashboard và mở bằng HTTP local. Kiểm tra hai tab cũ, thiếu MetaMask, sai mạng, đổi giữa ba tài khoản, logout giữa giao dịch, reload và popup explorer. Kiểm tra giá trị dự kiến so với kết quả thực ở hai kịch bản.
- [ ] Sau khi nhóm sẵn sàng ký, triển khai hợp đồng trên Sepolia, lưu địa chỉ, block, hash, ABI và tham số constructor. Nạp trước vốn và allowance đúng bảng setup, kiểm tra số dư/allowance mới nhất trước mỗi lượt. Dùng faucet Circle khi thiếu đường swap. Khi MetaMask hoặc RPC gián đoạn, giữ hash đã gửi và đọc receipt trước khi thử lại.
- [ ] Diễn tập 50% → đóng vị thế → đặt lại giá → 100% → rút phần dư. Đối chiếu từng giao dịch với explorer. Lưu hash và trạng thái trước/sau cho báo cáo, ghi lại số token cần nạp bù nếu muốn diễn tập lại. Đầu ra cuối gồm mã, bộ test, tab dashboard chạy được, cấu hình deployment public và bằng chứng hai lượt Sepolia.
