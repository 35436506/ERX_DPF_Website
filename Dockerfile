# ERX Demand Planning — website học viên + Forecasting Lab + API liên kết module, trong một container.
# Railway tự nhận Dockerfile này. Chạy thử trên máy:  docker build -t erx-dpf . && docker run -p 8080:8080 erx-dpf
FROM caddy:2.8.4-alpine AS caddy

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# libgomp1: thư viện OpenMP mà LightGBM cần (ảnh python:slim không có sẵn)
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY lab/requirements.txt /app/lab/requirements.txt
RUN pip install -r /app/lab/requirements.txt
COPY --from=caddy /usr/bin/caddy /usr/bin/caddy
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY deploy/start.sh /start.sh
COPY lab /app/lab
COPY api /app/api
COPY site /srv/site
RUN chmod +x /start.sh
ENV PORT=8080
EXPOSE 8080
CMD ["/start.sh"]
