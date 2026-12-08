"""ERX Demand Planning — integration API.

Other ERX modules (Production Planning, Procurement, Warehouse, Finance) read the demand plan from here
and post their answer back. Served by the same container as the website and the Lab:
    /api/v1/...      JSON (or CSV with ?format=csv)
    /api/docs        interactive documentation (OpenAPI)
Environment:
    ERX_API_KEY           optional. When set, POST requests must send header  X-API-Key: <value>
    ERX_CORS_ORIGINS      optional. Comma-separated origins allowed to call the API from a browser (default: *)
    ERX_STATE_DIR         optional. Folder for the last supply response (default: /tmp/erx-dp). Mount a Railway volume to keep it.
"""
from __future__ import annotations

import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from fastapi import Body, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from . import plan

app = FastAPI(title="ERX Demand Planning · Integration API", version=plan.CONTRACT_VERSION,
              description="Demand → Supply handshake for the ERX learning platform (case data: Mekong Bloom Foods, simulated).",
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in os.environ.get("ERX_CORS_ORIGINS", "*").split(",")],
                   allow_methods=["GET", "POST"], allow_headers=["*"])
STATE = Path(os.environ.get("ERX_STATE_DIR", "/tmp/erx-dp")); STATE.mkdir(parents=True, exist_ok=True)
P = "/api/v1"


@app.on_event("startup")
def _warm_up():
    """Compute the demand plan in the background so the first caller does not wait ~10 s."""
    import threading
    threading.Thread(target=plan.demand_plan, daemon=True).start()


def _out(df: pd.DataFrame, fmt: str, meta: dict | None = None):
    if fmt == "csv":
        return PlainTextResponse(df.to_csv(index=False), media_type="text/csv; charset=utf-8")
    return {"meta": meta or {}, "count": len(df), "rows": json.loads(df.to_json(orient="records", force_ascii=False))}


@app.get(P + "/health", tags=["meta"])
def health():
    return {"status": "ok", "module": "demand-planning", "contract_version": plan.CONTRACT_VERSION}


@app.get(P + "/contract", tags=["meta"])
def contract():
    """The data contract: what this module provides, what it expects back, field by field."""
    return json.loads((Path(__file__).parent / "contract.json").read_text(encoding="utf-8"))


@app.get(P + "/demand-plan", tags=["provides"])
def demand_plan(level: str = Query("item_channel", pattern="^(item|item_channel)$"), item: str | None = None,
                month_from: str | None = None, month_to: str | None = None, format: str = Query("json", pattern="^(json|csv)$")):
    """Unconstrained consensus demand for the next 12 months, with forecast-error σ and safety stock."""
    df, meta = plan.demand_plan()
    if item:
        df = df[df["item"] == item]
    if month_from:
        df = df[df["month"] >= month_from]
    if month_to:
        df = df[df["month"] <= month_to]
    if level == "item":
        df = df.groupby(["item", "month", "uom"], as_index=False).agg(statistical=("statistical", "sum"), consensus_unconstrained=("consensus_unconstrained", "sum"),
                                                                    error_sigma=("error_sigma", lambda s: round(float((s ** 2).sum() ** 0.5))), safety_stock=("safety_stock", "sum"))
    return _out(df, format, meta)


@app.get(P + "/master/items", tags=["provides"])
def items(format: str = Query("json", pattern="^(json|csv)$")):
    """Planning items with unit of measure, pack size, shelf life, lead time, MOQ and the capacity line they run on."""
    m = plan.master()
    cols = [c for c in ["sku", "planning_item", "name", "category", "uom", "units_per_carton", "pallet_cartons", "shelf_life_days", "lead_time_weeks", "moq", "supply_type", "status", "line"] if c in m.columns]
    return _out(m[cols], format)


@app.get(P + "/capacity", tags=["shared case data"])
def capacity(format: str = Query("json", pattern="^(json|csv)$")):
    c = plan.tables()["capacity"].copy(); names = {v: k for k, v in plan.line_names().items()}; c.insert(1, "line_id", c["line"].map(names))
    return _out(c, format)


@app.get(P + "/inventory", tags=["shared case data"])
def inventory(format: str = Query("json", pattern="^(json|csv)$")):
    return _out(plan.tables()["inventory_snapshot"], format)


@app.get(P + "/rough-cut", tags=["provides"])
def rough_cut(format: str = Query("json", pattern="^(json|csv)$")):
    """Demand against line capacity per month: ok / overtime / short. Lines without capacity data are left out."""
    return _out(plan.rough_cut(), format, {"lines": plan.line_names()})


@app.post(P + "/supply-response", tags=["consumes"])
def supply_response(payload: dict = Body(..., examples=[{"source_module": "production-planning", "plan_version": "DP-2026-09-v1",
                                                         "rows": [{"item": "N01", "month": "2026-11", "constrained_supply": 52000}]}]),
                    x_api_key: str | None = Header(default=None)):
    """Production Planning posts the constrained supply plan; the answer is the gap in cartons and in money."""
    key = os.environ.get("ERX_API_KEY")
    if key and x_api_key != key:
        raise HTTPException(401, "missing or wrong X-API-Key")
    try:
        res = plan.evaluate_supply(payload.get("rows", []))
    except ValueError as e:
        raise HTTPException(422, str(e))
    res["received_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds"); res["source_module"] = str(payload.get("source_module", "unknown"))[:60]
    if payload.get("plan_version") and payload["plan_version"] != res["plan_version"]:
        res["warning"] = f"response refers to {payload['plan_version']}, current demand plan is {res['plan_version']}"
    (STATE / "supply_response.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return res


@app.get(P + "/supply-response", tags=["consumes"])
def last_supply_response():
    f = STATE / "supply_response.json"
    if not f.exists():
        raise HTTPException(404, "no supply response has been posted yet")
    return json.loads(f.read_text(encoding="utf-8"))
