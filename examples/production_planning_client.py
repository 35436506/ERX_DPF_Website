"""Ví dụ: module Production Planning nói chuyện với module Demand Planning qua API.
Example: how a Production Planning module talks to the Demand Planning module.

Chỉ dùng thư viện chuẩn của Python. Chạy / run:
    python examples/production_planning_client.py https://<ten-dich-vu>.up.railway.app
    python examples/production_planning_client.py https://erx.example.com/demand-planning      (khi gắn dưới đường dẫn con)
Nếu dịch vụ đặt biến ERX_API_KEY, truyền khóa qua biến môi trường cùng tên.

Bước 1  đọc nhu cầu chưa giới hạn (GET demand-plan) và dữ liệu gốc (GET master/items)
Bước 2  đọc công suất (GET capacity) và lập một MPS thô: trong mỗi dây chuyền × tháng, nếu nhu cầu vượt công suất thường
        thì cắt đều theo tỷ lệ. Module Production Planning thật sẽ thay bước này bằng thuật toán của mình
        (ưu tiên theo lãi gộp, sản xuất trước, tăng ca, cỡ mẻ, MOQ…).
Bước 3  gửi kế hoạch đã giới hạn (POST supply-response) và nhận lại khoảng trống quy ra tiền.
"""
import json
import os
import sys
import urllib.request
from collections import defaultdict

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080").rstrip("/") + "/api/v1"


def call(path, payload=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Content-Type": "application/json", "X-API-Key": os.environ.get("ERX_API_KEY", "")})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


plan = call("/demand-plan?level=item")                       # 1. demand
items = {r["planning_item"]: r for r in call("/master/items")["rows"]}
cap = {(r["line_id"], r["month"]): r["regular_capacity"] for r in call("/capacity")["rows"]}
print("Plan", plan["meta"]["plan_version"], "·", plan["count"], "rows")

load = defaultdict(float)                                    # 2. rough MPS: fair-share cut where a line is over regular capacity
for r in plan["rows"]:
    line = items.get(r["item"], {}).get("line") or ""
    load[(line, r["month"])] += r["consensus_unconstrained"]
supply = []
for r in plan["rows"]:
    line = items.get(r["item"], {}).get("line") or ""
    c = cap.get((line, r["month"]))
    k = min(1.0, c / load[(line, r["month"])]) if c and load[(line, r["month"])] else 1.0
    supply.append({"item": r["item"], "month": r["month"], "constrained_supply": round(r["consensus_unconstrained"] * k)})

res = call("/supply-response", {"source_module": "production-planning", "plan_version": plan["meta"]["plan_version"], "rows": supply})   # 3. answer
t = res["totals"]
print(f"Demand {t['demand']:,} · supply {t['supply']:,} · fill rate {t['fill_rate']:.1%} · margin at risk {t['margin_at_risk_m']:,} m VND")
for r in sorted(res["rows"], key=lambda x: -x["margin_at_risk_m"])[:5]:
    print(f"  {r['item']} {r['month']}: short {r['shortfall']:,} cartons, margin at risk {r['margin_at_risk_m']:,} m")
