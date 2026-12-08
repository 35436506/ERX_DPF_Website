# Gắn module Demand Planning vào website ERX chung

Tài liệu này dành cho người dựng website trung tâm ERX và các anh chị phụ trách module khác (Production Planning, Procurement, Warehouse…). Mục tiêu: mỗi module là **một thư mục tĩnh tự chứa**, song ngữ Việt – Anh, gắn vào website chung chỉ bằng cách chép thư mục và thêm một dòng menu.

## 1. Cấu trúc module

```
site/                      ← toàn bộ module, chép nguyên thư mục này
├── index.html             ← bộ chọn ngôn ngữ: chuyển sang vi/ hoặc en/
├── vi/  *.html            ← 29 trang tiếng Việt
├── en/  *.html            ← 29 trang tiếng Anh, cùng tên file
├── assets/                ← CSS, JS, font, logo, pdf.js (dùng chung cho 2 ngôn ngữ)
│   ├── css/erx-tokens.css ← biến màu, font, nút VI | EN — dùng chung cho mọi module ERX
│   └── js/games/en/       ← bản tiếng Anh của 6 trò chơi (tự sinh)
├── files/                 ← slide, Excel, giáo trình (tài liệu tải về — hiện là tiếng Việt)
├── config.js              ← cấu hình lớp: ngày học, link nộp bài, LAB_URL, ngôn ngữ mặc định
├── module.json            ← "hồ sơ" module cho website chung đọc (tên, trang, ngôn ngữ, liên kết module khác)
└── 404.html
```

Mọi liên kết trong trang đều là **đường dẫn tương đối**, nên module chạy được ở bất kỳ đường dẫn nào: `/`, `/demand-planning/`, `/khoa-hoc/dp/`… Bản demo Railway chứng minh điều này: cùng một thư mục được phục vụ ở cả `/` và `/demand-planning/`.

## 2. Gắn vào website chung (3 bước)

1. Chép thư mục `site/` vào website chung, đổi tên thành `demand-planning/` (tên gợi ý trong `module.json → suggestedMountPath`).
2. Thêm vào menu website chung một liên kết tới `demand-planning/` — trang `index.html` của module tự chuyển sang tiếng Việt hoặc tiếng Anh theo lựa chọn của người học.
3. Forecasting Lab (Streamlit) không phải file tĩnh, chọn một trong hai cách:
   - **Cách 1 – Lab là dịch vụ riêng** (đơn giản nhất): deploy repo này lên Railway như bản demo, rồi trong `demand-planning/config.js` điền `LAB_URL: "https://<ten-dich-vu>.up.railway.app/lab"`.
   - **Cách 2 – Lab chung tên miền**: máy chủ web chung chuyển tiếp `demand-planning/lab/*` tới Streamlit (`--server.baseUrlPath lab`) và **bỏ tiền tố** `/demand-planning` trước khi chuyển. Mẫu cấu hình Caddy: khối `handle_path /demand-planning/*` trong `deploy/Caddyfile`. Khi đó để trống `LAB_URL` — trang tự tìm Lab ở `demand-planning/lab/`.

## 3. Quy ước dùng chung cho mọi module ERX

| Hạng mục | Quy ước |
| --- | --- |
| Ngôn ngữ | Thư mục `vi/` và `en/` cùng tên file. Nút **VI \| EN** ở góc phải thanh đầu trang, giữ nguyên trang, tham số và `#neo` khi chuyển |
| Ghi nhớ ngôn ngữ | `localStorage["erx.lang"] = "vi" \| "en"` — module nào cũng đọc/ghi cùng khóa này, nên người học chọn tiếng Anh một lần là cả website chung theo tiếng Anh |
| Thẻ HTML | `<html lang="vi\|en">` và `<link rel="alternate" hreflang=…>` trỏ sang trang tương ứng |
| Giao diện | Dùng `assets/css/erx-tokens.css` (màu, font, sáng/tối). Sáng/tối lưu ở `localStorage["erx_theme"]` |
| Lab / ứng dụng | Nhận tham số `?lang=vi\|en` trên URL |
| Hồ sơ module | Mỗi module có `module.json` (id, tên 2 thứ tiếng, trang, ngôn ngữ, module liên quan). Website chung có thể đọc file này để tự dựng menu |
| Tài liệu tải về | Nếu chưa có bản tiếng Anh, trang tiếng Anh ghi rõ *(Vietnamese)* cạnh liên kết |

## 4. Nối dữ liệu với các module khác (Production Planning, Procurement, Warehouse, Finance)

### 4.1 Nguyên tắc

Demand Planning sở hữu **nhu cầu đồng thuận chưa giới hạn năng lực**. Module cung ứng không sửa đè lên con số đó; họ trả lời bằng **kế hoạch cung ứng đã giới hạn**, và khoảng trống giữa hai con số được quyết ở S&OP. Vì vậy liên kết là một vòng hai chiều, không phải một file gửi đi một lần:

```
Demand Planning ── GET api/v1/demand-plan ──▶ Production Planning ──▶ (MRP) Procurement
       ▲                                              │
       └──────── POST api/v1/supply-response ◀────────┘      khoảng trống → Pre-S&OP → Executive S&OP
```

### 4.2 API (chạy cùng container, tiền tố `api/v1/`)

| Địa chỉ | Ai dùng | Nội dung |
| --- | --- | --- |
| `GET demand-plan` | Production Planning, Procurement, Finance | Nhu cầu chưa giới hạn 12 tháng theo mã × kênh × tháng (`level=item` để gộp kênh): `statistical`, `consensus_unconstrained`, `error_sigma`, `safety_stock`, `method`, `uom` |
| `GET master/items` | Production Planning, Procurement, Warehouse | `units_per_carton`, `pallet_cartons`, `shelf_life_days`, `lead_time_weeks`, `moq`, `supply_type`, `line` (mã dây chuyền L1…) |
| `GET rough-cut` | Production Planning | Nhu cầu so với công suất theo dây chuyền × tháng: `ok`, `overtime`, `short` |
| `POST supply-response` | Production Planning gửi | Thân: `{source_module, plan_version, rows:[{item, month, constrained_supply}]}`. Trả về thiếu, dư, fill rate, doanh thu và lãi gộp có rủi ro |
| `GET supply-response` | S&OP, Finance | Phản hồi cung ứng gần nhất |
| `GET capacity`, `GET inventory` | mọi module | Dữ liệu case dùng chung |
| `GET contract`, `GET health` | website chung | Hợp đồng dữ liệu từng trường; kiểm tra dịch vụ |

- Mặc định trả JSON; thêm `?format=csv` để lấy CSV. Tài liệu tương tác ở `api/docs`.
- Tên trường bằng tiếng Anh ở cả hai bản ngôn ngữ. Sản lượng tính bằng thùng trừ khi `uom` ghi khác; tháng `YYYY-MM`; trường `_m` là triệu đồng.
- `plan_version` (ví dụ `DP-2026-09-v1`) đổi khi lịch sử nhu cầu được nối thêm. Phản hồi cung ứng ghi nó trả lời phiên bản nào; nếu lệch, API trả kèm `warning`.
- Biến môi trường: `ERX_API_KEY` (đặt thì mọi lệnh POST phải có header `X-API-Key`), `ERX_CORS_ORIGINS` (danh sách tên miền được gọi API từ trình duyệt, mặc định `*`), `ERX_STATE_DIR` (nơi lưu phản hồi cung ứng; gắn Railway Volume vào đây nếu muốn giữ qua các lần deploy).

### 4.3 Module Production Planning cần làm gì để nối

1. Đọc `GET <dp>/api/v1/demand-plan?level=item` và `GET <dp>/api/v1/master/items`, trong đó `<dp>` là địa chỉ module Demand Planning (cùng tên miền: `/demand-planning`; khác dịch vụ: URL Railway của nó). Đặt địa chỉ này trong cấu hình của module, đừng viết cứng.
2. Lập MPS theo thuật toán của mình. Kết quả tối thiểu cần gửi lại: `item`, `month`, `constrained_supply`.
3. `POST <dp>/api/v1/supply-response`. Hiển thị phần trả về (khoảng trống, tiền) ở trang của mình nếu muốn.
4. Công bố API của chính mình theo cùng quy ước (`api/v1/…`, `contract`, `health`, `plan_version`) và khai trong `module.json` để Procurement và Warehouse nối tiếp.

File `examples/production_planning_client.py` làm đủ ba bước đầu trong 40 dòng, chỉ dùng thư viện chuẩn của Python.

### 4.4 Trong Lab và trên website

- **Lab → Liên kết Production Planning** (`lab/ext_pages/12_Lien_ket_PP.py`): xem số bàn giao, kiểm tra công suất thô theo dây chuyền, tải mẫu phản hồi, tải lên kế hoạch cung ứng (CSV) để xem khoảng trống. Trang này gọi cùng mã với API (`api/plan.py`).
- **Website → Liên kết module** (`lien-ket.html`): giải thích vòng bàn giao, bảng trạng thái đọc trực tiếp từ API.
- **Lab → Buổi 10** vẫn xuất file Excel bàn giao (sheet `Ban_giao_PP`) cho bài capstone của học viên.

### 4.5 Giới hạn hiện tại và hướng mở rộng

- Số `consensus_unconstrained` của API bằng số thống kê chọn theo sai số ngoài mẫu; điều chỉnh của học viên ở Buổi 10 chưa được ghi ngược vào API. Bước tiếp theo hợp lý: thêm `POST demand-plan/overrides` kèm giả định và người chịu trách nhiệm.
- Phản hồi cung ứng chỉ giữ bản gần nhất, trong thư mục tạm. Khi nhiều lớp dùng chung, cần cơ sở dữ liệu (Railway Postgres) và khóa theo lớp.
- Công suất chỉ có cho ba dây chuyền của case; các mã khác không bị giới hạn trong `rough-cut`.
- Chưa có đăng nhập người dùng. Khi website ERX chung có đăng nhập, đặt API sau cùng lớp xác thực đó.

Mọi module dùng chung bộ dữ liệu case **Mekong Bloom Foods** (`lab/data/`, từ điển dữ liệu `data_dictionary.csv`; dữ liệu tuần mô phỏng ở `lab/data_ext/`).

## 5. Sửa nội dung và dựng lại bản song ngữ

Nguồn tiếng Việt là bản gốc; bản tiếng Anh được **sinh tự động** từ bảng dịch, không sửa tay.

| Muốn sửa | Sửa ở đâu | Sau đó chạy |
| --- | --- | --- |
| Nội dung trang web | `src/pages/*.html` (tiếng Việt) và câu dịch trong `i18n/html_en.json` | `python3 tools/build_site.py` |
| Chữ trong trò chơi | `site/assets/js/games/*.js` và `i18n/js/<tên>.tsv` | `python3 tools/build_site.py` |
| Lab | `lab/home.py`, `lab/lab_pages/*.py`, `lab/dpkit/*.py` và `i18n/lab/*.tsv` | `python3 tools/build_lab.py` |
| Hai trang mới của Lab | `lab/ext_pages/*.py` — viết cả hai ngôn ngữ ngay trong file bằng `t("tiếng Việt", "English")` | không cần dựng lại |

Hai lệnh build kiểm tra và **báo lỗi nếu còn chữ tiếng Việt chưa dịch** trên trang tiếng Anh, hoặc câu dịch làm hỏng cấu trúc thẻ HTML. Cần Python 3.10+ và `pip install beautifulsoup4 pandas`.

Liên hệ module Demand Planning: Thư Nguyễn · info@erx.vn
