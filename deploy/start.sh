#!/bin/sh
# Khởi động các tiến trình trong container:
#   - Cổng đăng nhập Google (nội bộ :8100)
#   - API liên kết module (nội bộ :8000), nếu có thư mục /app/api
#   - Forecasting Lab (nội bộ :8501)
#   - Máy chủ web Caddy (cổng công khai $PORT do Railway cấp)
set -e
export PORT="${PORT:-8080}"

cd /app/lab
uvicorn erx_auth_gate:app --host 127.0.0.1 --port 8100 --no-access-log &

if [ -d /app/api ]; then
  cd /app
  uvicorn api.main:app --host 127.0.0.1 --port 8000 --no-access-log &
fi

cd /app/lab
streamlit run app.py \
  --server.port 8501 --server.address 127.0.0.1 \
  --server.baseUrlPath lab --server.headless true \
  --browser.gatherUsageStats false &

exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
