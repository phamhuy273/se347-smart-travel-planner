# Gợi ý địa danh và xử lý trùng tên

Mục tiêu — Giữ luồng tạo thủ công, dùng tìm kiếm địa danh VietRoute ở cả hai đầu hành trình. Không tự chọn kết quả đầu tiên.

- [x] M1. Tái hiện lỗi LOCATION_AMBIGUOUS cho Bình Phước. Viết kiểm thử NestJS cho gợi ý, lỗi 422 và tỉnh được chọn.
- [x] M2. Bổ sung GET /trips/ai/places có JWT, giữ field và suggestions qua bộ lọc lỗi, chuyển tỉnh vào API v2.
- [x] M3. Tạo combobox Vue hỗ trợ bàn phím, hủy kết quả cũ, xóa tỉnh khi đổi tên, hiện lỗi tại ô tương ứng và giữ các thông tin khác.
- [x] M4. Kiểm tra build và Chrome với Bình Phước → Sài Gòn từ 19/12/2026 trong 5 ngày, 4 người, 10 triệu, ô tô và xe máy, nhịp cân bằng, thiên nhiên, văn hóa, ẩm thực, khám phá. Kiểm tra kết quả và lý do nếu không thể lưu.

## Kết quả kiểm tra
- Trước sửa, VietRoute trả 422 LOCATION_AMBIGUOUS và NestJS bỏ danh sách gợi ý. ORS ghi Bin Phuoc cho vùng tỉnh, có địa danh khác không có tỉnh. Sau sửa xác nhận vùng 85680749, tọa độ kinh độ 106.942146 và vĩ độ 11.755572.
- Chrome 375 px với tài khoản thử riêng. Gõ hai đầu, chọn bằng phím, đổi tên để bỏ lựa chọn, nhấn Escape, gửi mơ hồ để kiểm tra lỗi và focus, chọn lại bằng chuột. Ngân sách và các lựa chọn vẫn giữ nguyên.
- Có lần chạm giới hạn 32 lượt HTTP khi cố giảm chi phí. Đã dừng thử đổi điểm khi chỉ còn vi phạm ngân sách và riêng cận trên phòng, ăn vượt trần, giữ nguyên giới hạn. Thử lại HTTP 201, 5 ngày có 2/2/2/2/1 điểm, dự toán nhóm 8.760.000–15.380.000 đồng, có dữ liệu xe máy. Lịch chưa được lưu vì trần 10 triệu. Số liệu có thể thay đổi giữa các lần gọi.
- 305 pytest, 67 unit backend, 2 e2e, build frontend và backend qua. Vite cảnh báo kích thước bundle. Web cổng 5173 trả 200, API gợi ý yêu cầu đăng nhập.
