<div align="center">

<img src="frontend/public/favicon.svg" alt="" width="72" height="72">

# TripPlanner

![Vue 3 · Vite 6](https://img.shields.io/badge/Vue%203-Vite%206-087f69?style=flat-square)
![Node.js 20 · NestJS 11](https://img.shields.io/badge/Node.js%2020-NestJS%2011-bf3151?style=flat-square)
![Python 3.11+ · FastAPI](https://img.shields.io/badge/Python%203.11%2B-FastAPI-087f8c?style=flat-square)
![PostgreSQL 16 · Prisma 6](https://img.shields.io/badge/PostgreSQL%2016-Prisma%206-326791?style=flat-square)
![LangGraph · Gemini](https://img.shields.io/badge/LangGraph-Gemini-7652b4?style=flat-square)
![License · MIT](https://img.shields.io/badge/License-MIT-328449?style=flat-square)

**Lên lịch du lịch cùng bạn bè, từ ý tưởng đầu tiên đến bản đồ từng ngày.**

[Chạy dự án](#setup) · [Multi-Agent](#agents) · [Dữ liệu thật](#live) · [Cấu trúc mã nguồn](#repo) · [Kiểm thử](#checks)

</div>

Bạn có thể tự kéo thả điểm dừng hoặc nhờ trợ lý lập lịch theo ngày đi, ngân sách và sở thích. Cả nhóm cùng chỉnh sửa trên bản đồ, chuẩn bị hành lý và xuất lịch trình thành PDF.

| Khi bạn muốn | TripPlanner hỗ trợ |
| --- | --- |
| Tìm ý tưởng | Khám phá lịch trình công khai, lưu hoặc sao chép chuyến đi. |
| Lên lịch | Chọn điểm dừng, sắp xếp theo ngày, xem tuyến đường và thời gian di chuyển ước tính. |
| Đi cùng nhóm | Mời thành viên, phân quyền xem hoặc chỉnh sửa, nhận cập nhật qua Socket.IO. |
| Mang lịch trình theo | Theo dõi danh sách hành lý, xuất PDF có liên kết bản đồ cho từng điểm. |

<a id="agents"></a>
## Trợ lý Multi-Agent

Ví dụ, với **2 người đi từ Hà Nội đến Ninh Bình trong 2 ngày, ngân sách nhóm 5 triệu đồng**, hệ thống cần chọn điểm hợp sở thích, tính cả thời gian đi lại và kiểm tra chi phí. Ba agent chia nhau các việc này. **LangGraph** quản lý thứ tự thực hiện và quyết định khi nào cần sửa lịch.

[![Sơ đồ Multi-Agent từ yêu cầu đến bản xem trước và bước lưu chuyến đi](docs/images/multi-agent.png)](docs/images/multi-agent.svg)

[Xem sơ đồ SVG](docs/images/multi-agent.svg) · [Mã điều phối](ai-service/app/agents/coordinator_v2.py) · [Yêu cầu mẫu](ai-service/examples/v2/plan_request.json) · [Phản hồi mẫu](ai-service/examples/v2/plan_response.json)

| Bước | Vai trò trong lịch trình |
| --- | --- |
| **Chọn điểm** · `poi_agent` | Xác định địa danh, lọc điểm tham quan theo sở thích. SQLite FTS5 hỗ trợ tra cứu tài liệu. Nếu thiếu dữ liệu, hệ thống chuyển thẳng đến bước tổng hợp. |
| **Xếp lịch** · `planning_agent` | Đề xuất thứ tự ghé thăm và giờ đến. Gemini có thể hỗ trợ đề xuất lịch. Khi không dùng mô hình, bộ lập lịch theo quy tắc vẫn hoạt động. |
| **Dự toán** · `budget_agent` | Tính chi phí dự kiến cho cả nhóm và đối chiếu với ngân sách. Mức giá tham khảo có thể khác giá tại điểm đến. |
| **Kiểm tra** · `validator` | Kiểm tra tính khả thi. Khi cần, trả lịch về bước xếp lịch để sửa **tối đa 2 vòng**, sau đó đánh giá lại. |
| **Tổng hợp** · `finalize` | Trả lịch từng ngày, chi phí, nguồn dữ liệu và cảnh báo để người dùng xem lại. |

**Xem trước và lưu là hai thao tác riêng.** Vue gọi `POST /api/v1/trips/ai/preview` với JWT. NestJS chuyển yêu cầu sang `POST /api/v2/plans` của FastAPI. Bản nháp nằm trong bộ nhớ backend tối đa **15 phút**. Khi người dùng xác nhận, `POST /api/v1/trips/ai/apply` nhận `draftId`, kiểm tra người sở hữu và ghi chuyến đi bằng Prisma. Nếu backend khởi động lại, hãy tạo bản xem trước mới.

<a id="setup"></a>
## Chạy dự án trên máy cá nhân

Cần **Node.js 20.x**, npm và Docker Compose v2. Dùng **Python 3.11+** nếu chạy dịch vụ AI trực tiếp. Các lệnh dưới đây dùng PowerShell. Mỗi terminal bắt đầu tại thư mục gốc của repo.

### 1. Lấy mã nguồn và tạo cấu hình

```powershell
git clone https://github.com/phamhuy273/se347-smart-travel-planner.git
Set-Location se347-smart-travel-planner
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Trong `.env` ở thư mục gốc, thay `JWT_SECRET` bằng chuỗi ngẫu nhiên riêng. Giữ `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` và `POSTGRES_PORT` khớp với `DATABASE_URL`. Để thử AI bằng dữ liệu có sẵn, thêm ba dòng sau.

```dotenv
SE214_ENV=development
SE214_DATA_MODE=fixture
SE214_PREFERENCE_INTERPRETER=0
```

```powershell
if (!(Test-Path backend/.env)) { Copy-Item .env backend/.env }
docker compose --profile ai up -d --build postgres ai-service
docker compose --profile ai ps
```

Đợi PostgreSQL báo `healthy`. Docker chạy **PostgreSQL và FastAPI**. Hai phần còn lại chạy ở các terminal riêng. Nếu chỉ cần lập lịch thủ công, dùng `docker compose up -d postgres`.

> Vite đọc `.env` ở gốc. NestJS ưu tiên `backend/.env` rồi mới đọc `.env` ở gốc. Prisma CLI chạy trong `backend/` cần `DATABASE_URL` tại đó. Nếu đổi cổng database, cập nhật cả hai nơi. Không commit file `.env` hoặc đặt bí mật trong biến `VITE_*`.

### 2. Khởi động backend

```powershell
Set-Location backend
npm ci
npx prisma generate
npx prisma migrate deploy
npm run start:dev
```

### 3. Khởi động frontend

```powershell
Set-Location frontend
npm ci
npm run dev
```

| Dịch vụ | Địa chỉ mặc định | Kiểm tra |
| --- | --- | --- |
| Vue 3, Vite, Pinia, Tailwind CSS | [localhost:5173](http://localhost:5173) | Mở trang chủ |
| NestJS, Prisma, Socket.IO | [localhost:3000/api/docs](http://localhost:3000/api/docs) | Xem API trên Swagger |
| FastAPI, Pydantic, LangGraph | [127.0.0.1:8000/healthz](http://127.0.0.1:8000/healthz) | Nhận `{"status":"ok"}` |
| PostgreSQL 16 | `localhost:5432` | Kiểm tra trạng thái container |

### 4. Thử một lịch trình không cần API key

Lệnh này gọi trực tiếp FastAPI bằng [dữ liệu mẫu](ai-service/app/data/dev_fixture). Bạn có thể kiểm tra riêng phần AI trước khi đăng nhập web.

```powershell
$ai = 'http://127.0.0.1:8000'
Invoke-RestMethod "$ai/api/v2/capabilities"
$plan = Invoke-RestMethod -Method Post -Uri "$ai/api/v2/plans" -ContentType 'application/json; charset=utf-8' -InFile 'ai-service/examples/v2/plan_request.json'
$plan | Select-Object status, data_mode, days, budget
```

Trong chế độ mẫu, yêu cầu Hà Nội → Ninh Bình trả về `data_mode = fixture`. Trên web, đăng nhập rồi vào **Chuyến đi → Tạo chuyến đi → Trợ lý AI → Xem trước lịch trình**. Biểu mẫu hỗ trợ 1–5 ngày, 1–10 người và tối đa 5 sở thích.

<details>
<summary><strong>Chạy FastAPI bằng Python thay cho container AI</strong></summary>

Nếu container AI đang chạy, dừng bằng `docker compose --profile ai stop ai-service` để giải phóng cổng 8000. Vẫn giữ PostgreSQL chạy.

```powershell
Set-Location ai-service
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,preview]"
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Đặt các biến `SE214_*` trong `ai-service/.env` theo chế độ muốn chạy. File mẫu mặc định dùng dữ liệu thật. Để thử không cần key, dùng ba dòng cấu hình `fixture` ở bước 1.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000 --reload
```

</details>

<a id="live"></a>
## Bật dữ liệu thật

Thêm hoặc cập nhật các biến trong `.env` ở gốc nếu dùng Docker, hoặc `ai-service/.env` nếu chạy bằng Python.

```dotenv
SE214_ENV=development
SE214_DATA_MODE=live
SE214_ORS_API_KEY=
SE214_GEMINI_API_KEY=
SE214_PREFERENCE_INTERPRETER=1
SE214_SCOOTER_URL=
```

| Cấu hình | Khi nào cần |
| --- | --- |
| `SE214_ORS_API_KEY` | OpenRouteService cung cấp địa danh, điểm tham quan và tuyến đường cho chế độ `live`. |
| `SE214_GEMINI_API_KEY` | Tùy chọn. Gemini hỗ trợ lập lịch. Khi bật `SE214_PREFERENCE_INTERPRETER=1`, mô hình cũng có thể đọc ghi chú sở thích. Tránh nhập thông tin cá nhân. |
| `SE214_SCOOTER_URL` | URL máy chủ Valhalla nếu cần định tuyến xe máy. Kiểm tra tính năng khả dụng trong `/api/v2/capabilities`. |
| `AI_SERVICE_URL` | Đặt trong `backend/.env` nếu FastAPI chạy ở địa chỉ khác `http://127.0.0.1:8000`. |

Với Docker, chạy lại `docker compose --profile ai up -d --build ai-service` sau khi sửa cấu hình. Với Python, khởi động lại Uvicorn. Chế độ `production` từ chối dữ liệu `fixture`.

<details>
<summary><strong>Bản đồ, ảnh, email và đăng nhập Google</strong></summary>

- **Bản đồ** — MapLibre GL hiển thị bản đồ với nền OpenStreetMap. Đặt `VITE_MAPBOX_TOKEN` nếu dùng Mapbox và `VITE_GOONG_API_KEY` để tìm địa điểm qua Goong. Cả hai biến nằm ở gốc, độc lập với ORS của dịch vụ AI.
- **Ảnh tải lên** — cấu hình `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY` và `CLOUDINARY_API_SECRET` cho backend.
- **Email** — thêm `SMTP_USER`, `SMTP_PASS` và tùy chọn `SMTP_FROM` vào `backend/.env` để gửi thư xác thực và khôi phục mật khẩu.
- **Google** — dùng cùng OAuth Client ID cho `VITE_GOOGLE_CLIENT_ID` ở gốc và `GOOGLE_CLIENT_ID` ở backend.

</details>

<a id="repo"></a>
## Cấu trúc mã nguồn

```text
se347-smart-travel-planner/
├── frontend/
│   ├── src/
│   │   ├── assets/ · components/ · layouts/ · views/
│   │   ├── composables/         # Logic Vue tái sử dụng
│   │   ├── router/              # Điều hướng
│   │   ├── services/            # API, ảnh và định tuyến
│   │   ├── stores/              # Trạng thái Pinia
│   │   ├── types/
│   │   └── utils/               # Xuất PDF và tiện ích
│   └── vite.config.ts
├── backend/
│   ├── prisma/                # schema.prisma và migrations
│   ├── src/
│   │   ├── common/
│   │   ├── prisma/
│   │   ├── modules/           # auth, checklists, collab, explore, notifications,
│   │   │                      # places, realtime, trips
│   │   └── main.ts
│   └── test/
├── ai-service/
│   ├── app/
│   │   ├── adapters/            # Gemini, ORS, Valhalla
│   │   ├── agents/              # Điều phối và lập lịch
│   │   ├── api/                 # Các endpoint v2
│   │   ├── core/                # Chi phí, ràng buộc và dữ liệu
│   │   ├── data/                # Dữ liệu mẫu
│   │   ├── eval/                # Đánh giá chất lượng
│   │   ├── models/              # Hợp đồng Pydantic
│   │   ├── services/            # Tra cứu tài liệu
│   │   ├── config.py
│   │   └── main.py
│   ├── examples/v2/           # JSON yêu cầu và kết quả mẫu
│   ├── scripts/
│   ├── tests/
│   ├── Dockerfile
│   └── pyproject.toml
├── docs/images/               # Sơ đồ PNG và SVG
├── .github/workflows/ci.yml
├── .env.example
├── docker-compose.yml
└── LICENSE
```

**Đọc luồng AI trong mã nguồn**

[Form Vue](frontend/src/components/trips/AiPlanner.vue) → [Controller NestJS](backend/src/modules/trips/ai.controller.ts) → [Quản lý bản nháp](backend/src/modules/trips/ai.service.ts) → [FastAPI v2](ai-service/app/api/v2.py) → [LangGraph](ai-service/app/agents/coordinator_v2.py)

<a id="checks"></a>
## Kiểm thử và đóng góp

Chạy từng lệnh trong thư mục tương ứng. Lệnh pytest cần môi trường Python đã cài nhóm `dev`.

| Thư mục | Lệnh | Mục đích |
| --- | --- | --- |
| `frontend/` | `npm run build` | Kiểm tra kiểu TypeScript và đóng gói Vite |
| `backend/` | `npm test` | Chạy Vitest |
| `backend/` | `npm run build` | Biên dịch NestJS |
| `ai-service/` | `.\.venv\Scripts\python.exe -m pytest -q` | Kiểm tra logic lập lịch và API |

[GitHub Actions](.github/workflows/ci.yml) kiểm tra bản dựng frontend và backend khi push hoặc mở pull request vào `main` và `develop`. Chạy kiểm thử AI riêng khi thay đổi thuật toán, dữ liệu hoặc hợp đồng API.

Tạo nhánh tính năng từ `develop`, đặt tên như `feat/SW-123-trip-preview`, dùng commit ngắn theo Conventional Commits và ghi cách kiểm thử trong pull request.

[Giấy phép MIT](LICENSE) · [Cấu hình mẫu](.env.example) · [Cấu hình AI](ai-service/.env.example)
