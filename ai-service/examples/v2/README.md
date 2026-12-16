# Ví dụ gửi/nhận `/api/v2` (issue #11)

> **Dữ liệu mẫu tự dựng (dev fixture), không phải kết quả tra cứu trực tiếp.** Lịch trình trong `plan_response*.json` hiện đã được tính qua luồng **`CoordinatorPlanServiceV2`** (Issue #9) kết hợp `TimelineScheduler` (Issue #10), `BudgetCalculator` (Issue #12) và `PlanValidatorV2` (Issue #9), giữ đúng shape theo [contract v1](../../../docs/architecture/api-contract-v1.md).

| File | Lệnh tạo | Ghi chú |
| --- | --- | --- |
| `capabilities_response.json` | `GET /api/v2/capabilities` | `supported` nghĩa là fixture có số liệu cho **một vài** cặp địa danh. coach/train/flight là `unavailable`. |
| `search_response.json` | `GET /api/v2/places/search?q=ninh binh` | Tìm không phân biệt dấu. |
| `plan_request.json` | — | Hà Nội → Ninh Bình, 2 ngày, ô tô + xe máy. |
| `plan_response.json` | `POST /api/v2/plans` với request trên | `complete` + `feasible`: đã qua Coordinator v2, BudgetCalculator và PlanValidatorV2. |
| `plan_response_coach_missing_duration.json` | như trên, `intercity=coach` | Chặng liên tỉnh `unavailable`, giờ phụ thuộc là `null`, `partial` + `unverified`. Thời gian ô tô chỉ nằm trong `explanations` (E-ROAD-REF). |
| `error_422_invalid_input.json` | `days=0`, `budget_vnd=-1` | `details.field_errors[]` có thông báo tiếng Việt. |
| `error_422_location_ambiguous.json` | `destination="Hòa Bình"` không có tỉnh | `details.suggestions[]` có cùng dạng với modal chọn địa danh ở frontend. |
| `budget_examples_v2.json` | — | 3 kịch bản tự kiểm Issue #12 (đủ ngân sách 2.460.000đ, vượt ngân sách 1 triệu, thiếu giá nghỉ 1.960.000đ). |
| `timeline_examples_v2.json` | — | 3 kịch bản tự kiểm Issue #10 (lịch 2D2P hợp lệ, khung giờ bất khả thi, thiếu thời gian xe khách). |
| `coordinator_examples_v2.json` | — | 3 kịch bản tự kiểm Issue #9 (`TC-09-01` khả thi 2D2P 2.660.000đ, `TC-09-02` bất khả thi ngân sách sau 2 vòng repair, `TC-09-03` thiếu giá lưu trú `partial`/`unverified`). |

`request_id`, `generated_at`, `retrieved_at` và `elapsed_ms` thay đổi ở mỗi lần gọi. Test `test_examples_match_current_api` kiểm tra các phần còn lại khớp với API hiện tại.

## Dữ liệu mẫu

File nằm ở [`app/data/dev_fixture/`](../../app/data/dev_fixture/). Nguồn trả về luôn có `provider="dev-fixture"` và `provenance_mode="snapshot"`.

- `places.json`: 10 địa danh. Có 2 chỗ trùng tên "Hòa Bình" để thử ca cần làm rõ, và danh sách địa danh ngoài Việt Nam để thử `OUTSIDE_VIETNAM`.
- `pois.json`: POI tổng hợp, tên có hậu tố "(fixture)", thời lượng tham quan dạng `{n,n}`. Hội An cố ý không có POI để thử ca `no_data`.
- `routes.json`: chặng liên tỉnh có hướng và khoảng thời gian nội vùng điển hình cho từng khu vực. Mode nào không có dòng dữ liệu nghĩa là **thiếu dữ liệu**, không bao giờ được lấy thời gian của mode khác thay vào.
- `prices.json`: bảng giá mẫu snapshot cho phương tiện liên vùng, nội vùng, lưu trú, ăn uống và vé tham quan các POI để phục vụ tính chi phí (Issue #12).

## Cho từng người

- **An (frontend):** đặt `VITE_API_BASE_URL=http://localhost:8000`, rồi tắt mock trong `planService` (`setUseMock(false)`). Với v2, `INVALID_INPUT` có thêm `details.field_errors` bên cạnh `details.fields`.
- **Hướng (Coordinator):** truyền `create_app(plan_builder_v2=...)` với object có hàm `plan(request: PlanRequestV2, *, request_id) -> PlanResponseV2`. Khi ghép phần tính chi phí, có thể gọi trực tiếp `BudgetCalculator(FixtureCostCatalog()).calculate(...)` hoặc khởi tạo `DraftPlanService(catalog, cost_catalog=FixtureCostCatalog())`.
- **Đức Huy (Planning):** có thể dùng `FixtureCatalog().list_pois(place_id)`, `intercity_route(...)`, `local_route(...)` làm dữ liệu vào. Đồng hồ trong bản tạm tính theo quy tắc `departure + upper + buffer`.
- **Quang Huy (Frontend / Kết quả):** đối chiếu cấu trúc `budget` trong `budget_examples_v2.json` để hiển thị bản kê chi phí toàn nhóm, chip trạng thái và cảnh báo thiếu giá / vượt ngân sách.
- **Hưng (Budget - Issue #12 đã hoàn thành):** cung cấp `BudgetCalculator` và `FixtureCostCatalog` tại `app.core.budget_v2`. Hỗ trợ tính số lượng (`QuantityBasis`), phép nhân làm tròn lên `ROUND_CEILING` bằng `Decimal`, phân loại đầy đủ các khoản `C-OUT/C-RETURN/C-LOCAL/C-STAY/C-FOOD/C-ACTIVITY/C-OTHER`, giữ khoản chưa có giá thành `unavailable` (`total_range_vnd=null`) và áp dụng chính sách ngân sách bảo thủ theo cận trên.
