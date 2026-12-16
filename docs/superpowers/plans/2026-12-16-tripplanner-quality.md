# Đồng bộ giao diện và kiểm tra lịch VietRoute

1. Thay 8 vị trí logo bằng một component Vue. Giữ màu navy và xanh dương, cỡ chữ responsive, tương phản khi đặt trên ảnh. Kiểm tra bàn phím và màn hình nhỏ.
2. Kiểm thử trực tuyến với 2 người, ô tô, ngày 01/02/2027. Hà Nội – Ninh Bình đạt, 6 điểm. TP.HCM – Cần Thơ phải chặn ngân sách 300.000 đồng. Hải Châu – Sơn Trà có 4 chặng thiếu giờ và dự toán 935.000–1.820.000 đồng so với 1.200.000 đồng.
3. Viết test ORS lỗi 2010 cho tâm quận và POI. Tìm đường trong phạm vi 1.500 m chỉ ở tâm hành chính ô tô khi cần, công khai sai số. Không thay tọa độ POI. Giữ giới hạn gọi.
4. Sửa mặc định xe máy, thông báo chờ, thứ tự giờ và cảnh báo khi chỉ cận trên vượt ngân sách. Giữ tiêu chí cận trên của hệ thống. Hiện lý do lịch không khả thi và thao tác sửa.
5. Chạy lại pytest, build và kiểm thử web trên Chrome, kiểm tra lại Sơn Trà trực tuyến.

## Kết quả sau sửa

- 297 kiểm thử Python, 64 unit NestJS và 2 e2e NestJS qua. Build Vue và NestJS qua. Vite còn cảnh báo kích thước bundle bản đồ.
- Chrome 375 px với schema kiểm thử riêng, logo ở My Trips và Planner cùng 20px, navy và xanh dương. Form và preview rộng 349 px, không tràn ngang.
- Cùng yêu cầu Sơn Trà, trước sửa 4 chặng thiếu giờ, sau sửa có đủ giờ từ 08:00 đến 13:28. Cảnh báo APPROXIMATE_ADMIN_ROUTE. Ngân sách vẫn thiếu 620.000 đồng so với cận trên. Hai kiểu cảnh báo ngân sách và nút lưu bị khóa đã kiểm tra trên Chrome với dữ liệu giả lập.
- Kiểm tra live trên Chrome cho Hà Nội – Ninh Bình, 2 ngày, 6 điểm, 2 lượt Gemini, 1.920.000–3.760.000 đồng. Lưu và mở Planner thành công. Đã dọn tài khoản thử.
- TP.HCM – Cần Thơ, ngân sách 300.000 đồng cho 2 người, dự toán 1.870.000–3.540.000 đồng. Hệ thống trả infeasible đúng dự kiến.
- Chưa kiểm chứng tại chỗ giá vé, giờ mở cửa hay tính tối ưu tuyệt đối. Xe máy vẫn chỉ tham khảo. Chưa đo chất lượng ngoài các ca đã thử.
