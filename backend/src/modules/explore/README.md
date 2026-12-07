# Explore và tương tác chuyến đi

Các đường dẫn bên dưới dùng prefix mặc định `/api/v1`. Các response được bọc bởi `TransformInterceptor` của ứng dụng như các API hiện có.

| Method | Đường dẫn                               | Đăng nhập | Nội dung                                        |
| ------ | --------------------------------------- | --------- | ----------------------------------------------- |
| GET    | `/explore`                              | Không     | Chỉ chuyến PUBLIC, chưa xóa                     |
| GET    | `/trips/:id/public`                     | Không     | Chi tiết PUBLIC/UNLISTED, ngày và địa điểm      |
| GET    | `/trips/:id/comments`                   | Không     | Bình luận trên PUBLIC/UNLISTED                  |
| POST   | `/trips/:id/like`                       | JWT       | Toggle tim, trả `{ liked, like_count }`         |
| POST   | `/trips/:id/bookmark`                   | JWT       | Toggle lưu, trả `{ bookmarked }`                |
| POST   | `/trips/:id/comments`                   | JWT       | Body `{ "content": "..." }`, trim, 1–5000 ký tự |
| DELETE | `/trips/:id/comments?comment_id=<uuid>` | JWT       | Tác giả bình luận hoặc chủ chuyến đi được xóa   |
| DELETE | `/trips/:id/comments/:commentId`        | JWT       | Cách gọi tương đương để xóa bình luận           |
| POST   | `/trips/:id/clone`                      | JWT       | Clone sâu PUBLIC/UNLISTED về tài khoản hiện tại |

Ví dụ lọc: `GET /api/v1/explore?destination=Đà%20Lạt&duration=4-7&sort=likes&page=1&limit=20`.

- `destination`: tìm chuỗi con, không phân biệt hoa/thường; `%` và `_` là ký tự thường.
- `duration`: `1-3`, `4-7`, `8+`. Số ngày = `end_date - start_date + 1` theo ngày lịch, không phụ thuộc số TripDay hiện có.
- `sort`: `newest` (mặc định), `likes`, `clones`; cùng hạng thì dùng ngày tạo mới nhất và ID để giữ thứ tự ổn định.
- Explore và danh sách bình luận trả `{ items, total, page, limit }`; mặc định trang 1, 20 mục; tối đa 100 mục/trang.
- PRIVATE, đã xóa hoặc không tồn tại trả 404 ở các API chia sẻ. Tác giả/chủ chuyến vẫn có thể xóa bình luận sau khi chuyến chuyển sang PRIVATE.
- POST like/bookmark là toggle, gọi lại sẽ bỏ trạng thái hiện tại; client cần tránh tự động retry POST khi chưa biết kết quả.

Clone chạy hoàn toàn trong `prisma.$transaction`: tạo Trip PRIVATE mới với `owner_id` hiện tại và `source_trip_id`, tạo ID mới cho từng TripDay, ánh xạ các PlaceItem sang ID ngày mới và sao chép cả kho tạm (`trip_day_id = null`). Giữ ngày, tọa độ, danh mục, địa chỉ/ảnh, thứ tự, giờ bắt đầu, thời lượng và ghi chú. Không sao chép thành viên, lời mời, checklist hoặc tương tác xã hội. Chỉ tăng `clone_count` của nguồn khi transaction thành công; bản mới bắt đầu từ 0.

Ghi tương tác và clone khóa hàng chuyến đi nguồn (`FOR UPDATE`) trong transaction để serialize các yêu cầu đồng thời và thay đổi visibility. Đọc danh sách dùng snapshot `RepeatableRead` để tổng số và các mục nhất quán. Không cần thay đổi schema hiện tại.

Kiểm thử:

```powershell
npm test
npm run build
npm run lint
# PostgreSQL riêng, DB bắt buộc có tên explore_test; test tự chạy migrate deploy.
$env:TEST_DATABASE_URL = 'postgresql://postgres:password@127.0.0.1:15439/explore_test'
npm run test:explore:integration
```

Integration test dùng API HTTP thật với JWT và PostgreSQL, kiểm tra bộ lọc biên, phân quyền, toggle/clone đồng thời, ID độc lập và rollback cả cây khi cập nhật clone_count thất bại. Không có `TEST_DATABASE_URL` thì integration suite được bỏ qua.
