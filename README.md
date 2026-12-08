# ERX · Science of Demand Planning — module song ngữ (Việt | English)

Website học viên 10 buổi, 6 trò chơi mô phỏng, Forecasting Lab và **API liên kết với các module khác** (Production Planning, Procurement, Warehouse, Finance) trong một dịch vụ. Mọi trang có nút VI | EN. Bản này không chứa tài liệu dành cho giảng viên.

- **Deploy (Railway):** GitHub → Railway, một link cho cả website, Lab và API. Xem từng bước trong [HUONG_DAN_DEPLOY.md](HUONG_DAN_DEPLOY.md).
- **Liên kết module:** xem [INTEGRATION.md](INTEGRATION.md) — cách gắn module vào website ERX chung và cách module Production Planning đọc nhu cầu, gửi lại kế hoạch cung ứng.
- **Cấu hình lớp:** sửa `site/config.js` (ngày học, link nộp bài, ngôn ngữ mặc định, `LAB_URL`).

| Đường dẫn khi chạy | Nội dung |
| --- | --- |
| `/vi/`, `/en/` | Website học viên: 10 buổi, bài tập, trò chơi, thư viện, trang **Liên kết module** |
| `/lab/` | Forecasting Lab: 10 trang theo buổi + **Bộ công cụ thực chiến** (7 công cụ) + **Liên kết Production Planning** |
| `/lab/demo-1212` | **Demo 12/12**: 3 câu hỏi trình diễn trực tiếp và phần giới thiệu khóa (xem mục *Trang Demo 12/12* trong HUONG_DAN_DEPLOY.md) |
| `/api/v1/…`, `/api/docs` | API bàn giao: nhu cầu chưa giới hạn, dữ liệu gốc, kiểm tra công suất, nhận kế hoạch cung ứng |
| `/demand-planning/…` | Cùng module chạy dưới đường dẫn con, đúng như khi gắn vào website ERX chung |

| Thư mục | Nội dung |
| --- | --- |
| `site/` | Module web đã dựng: `vi/`, `en/`, `assets/`, `files/`, `config.js`, `module.json` |
| `lab/` | Forecasting Lab (Streamlit). `lab_pages/` (tiếng Việt, bản Anh tự sinh ở `*_en`); `ext_pages/` (ba trang mới, song ngữ ngay trong file); `data_ext/` (dữ liệu tuần mô phỏng) |
| `api/` | API liên kết module (FastAPI): `main.py`, `plan.py`, `contract.json` |
| `examples/` | `production_planning_client.py`: ví dụ một module khác gọi API |
| `deploy/`, `Dockerfile`, `railway.json` | Cấu hình chạy trên Railway |
| `src/pages/`, `i18n/`, `tools/` | Nguồn tiếng Việt, bảng dịch và lệnh dựng lại bản song ngữ |

Chạy thử trên máy có Docker: `docker build -t erx-dpf . && docker run -p 8080:8080 erx-dpf`, rồi mở http://localhost:8080 (API: http://localhost:8080/api/docs; bản gắn thử dưới đường dẫn con: http://localhost:8080/demand-planning/).

Mọi số liệu là case mô phỏng Mekong Bloom Foods. Liên hệ: Thư Nguyễn · info@erx.vn
