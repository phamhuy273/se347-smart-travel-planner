# Kiểm chứng lịch trình trực tuyến

1. Đồng bộ giá niêm yết và khung giờ với nguồn công khai theo đúng ID. Tách giá tham khảo cũ, giờ chưa xác minh và dịch vụ tùy chọn. Dùng cùng số liệu cho lịch, tổng tiền và giao diện.
2. Tích hợp Valhalla motor_scooter cho máy phát triển. Chỉ gửi cặp tọa độ, giới hạn tốc độ gọi, cache theo chiều. Không giả lập bằng ô tô. Khi lỗi giữ chặng chưa xác minh. Cho phép cấu hình máy chủ riêng.
3. Đối chiếu ý định từ Gemini với từ khóa phủ định tiếng Việt, xử lý yêu cầu tránh leo núi và tránh địa điểm cụ thể. Hiển thị yêu cầu đạt/chưa đạt.
4. Chạy kiểm thử tự động và thử trực tuyến nhiều miền, so sánh chéo nhu cầu trên cùng tuyến, kiểm tra trùng điểm, giờ đến, phương tiện, chi phí và phản hồi khi thiếu dữ liệu.
5. Build, chạy lại dịch vụ, kiểm tra trình duyệt, ghi kết quả và giới hạn.

## Nghiệm thu 16/12/2026

Dùng dữ liệu live và yêu cầu cho hai khách, ngày 12/03/2027. Các kết quả bên dưới là từng lần ghi nhận trong quá trình sửa, không phải điểm chuẩn chất lượng hay cam kết giá. Lệnh gọi thực có thể tiêu tốn hạn mức. Các ca được chạy nối tiếp, dừng khi gặp lỗi hạn mức rồi thử riêng sau khi nghỉ.

| Mã | Kết quả quan sát |
|---|---|
| family | Hà Nội – Ninh Bình, có Tràng An, không xếp Hang Múa. Không cam kết khả năng tiếp cận cho mọi người. |
| hike | Cùng tuyến, có Hang Múa và Núi Kỳ Lân, không xếp chùa. |
| scooter | Đà Nẵng – Hội An, 7/7 chặng có di chuyển dùng Valhalla, phố cổ và không đi biển. |
| museum | Hội An – Đà Nẵng có Bảo tàng Điêu khắc Chăm, 60.000 đồng vé phổ thông. |
| quiet | Đà Nẵng – Huế có Đại Nội, lịch thong thả, không xếp quán cà phê. |
| food | TP.HCM – Cần Thơ từng gặp giới hạn, sau đó lịch không khả thi. Sau sửa có chợ nổi ngày hai, không có chùa, chưa xác nhận được nhà hàng đặc sản. |
| budget | Ninh Bình, 400.000 đồng. Lịch bị từ chối do giá ước tính từ 3.110.000 đồng. |
| city | Hà Nội, lần đầu có cảnh báo mô hình. Lần sau có Văn Miếu 70.000 đồng, Valhalla 6/6 chặng, không có cảnh báo. |

### Độ tin cậy và phạm vi

- Thêm 10 mục tra cứu theo ID, 9 có giá và 4 có giờ công bố. Đối chiếu tại [Văn Miếu](https://vanmieu.gov.vn/vi/visitor-information), [Bảo tàng Chăm](https://chammuseum.vn/), [Bảo tàng Chứng tích Chiến tranh](https://ticket.baotangchungtichchientranh.vn/terms-and-conditions.html), [Thung Nham](https://www.thungnham.com/?page=sign_in) và [bảng giá Ninh Bình tháng 7/2025](https://hoilienhiepphunutinh.ninhbinh.gov.vn/trai-nghiem-du-lich/bang-gia-ve-mot-so-khu-diem-du-lich-trong-tinh-ninh-binh-thoi-diem-thang-72025-1890.html). Đây là bản chụp thông tin, cần cập nhật thủ công khi thay đổi. Chưa phân loại vé trẻ em. Giá mặc định các điểm chưa xác minh có thể thấp hơn thực tế.
- Trong Chrome 375 px, đã thử luồng tài khoản riêng → tạo → lưu → đọc PostgreSQL, lịch có 6 điểm và 3 liên kết. Khi Gemini không phân tích được ghi chú, hệ thống dùng danh mục và trình bày lý do. Không chuyển sang fixture.
- Sau thay đổi giá, kịch bản 4 khách 4 điểm tăng cận trên vé từ 800.000 lên 2.480.000 đồng. Điều chỉnh ngân sách ca kiểm thử hoạt động bổ sung đúng phần tăng 1.680.000 đồng. Giữ kiểm tra riêng mức cũ 5,8 và 6 triệu. Có test chuyển điểm đóng cửa sớm và bảo toàn hành vi lịch thưa.
- 303 pytest, 64 Vitest unit, 2 e2e NestJS đã qua. Cả hai build qua, Vite cảnh báo dung lượng bundle.
- Trong ai-service dùng `.\.venv\Scripts\python.exe scripts/start_live.py` rồi `.\.venv\Scripts\python.exe -X utf8 scripts/check_trips.py family hike scooter museum food quiet budget city`. Cần dotenv từ gói preview. Script kiểm tra một số tiêu chí tự động, đọc lại danh sách điểm để đánh giá thêm.
- [Máy chủ Valhalla demo](https://valhalla.github.io/valhalla/) chỉ dùng thử cục bộ. Hai tọa độ được gửi mỗi lần, không gửi ghi chú hay khóa nhà cung cấp khác. Đặt SE214_SCOOTER_URL trỏ máy chủ riêng khi triển khai, hoặc để trống để tắt. Docker Compose không tự bật máy chủ demo. Thời gian motor_scooter là ước tính, không có giao thông trực tiếp.
