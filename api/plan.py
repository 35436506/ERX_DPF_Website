"""Demand plan + master data that the Demand Planning module exposes to the other ERX modules.

Everything is computed from the same case data and the same `dpkit` formulas the Lab uses, so the
numbers a Production Planning module pulls from the API match what learners see in Session 10.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path(__file__).resolve().parent.parent / "lab"
sys.path.insert(0, str(LAB))
from dpkit import baseline, evaluation, intermittent, inventory, smoothing  # noqa: E402
from dpkit import data as dpdata  # noqa: E402

DATA_DIR = LAB / "data"
TEST_MONTHS, HORIZON, SERVICE_LEVEL = 6, 12, 0.95
CONTRACT_VERSION = "1.0"
UOM_EN = {"thùng": "carton", "hộp": "box", "bao": "bag", "can": "can", "lô": "batch"}
METHOD_EN = (("nhân", "multiplicative"), ("cộng", "additive"), ("tắt dần", "damped"), ("α=0,1", "alpha=0.1"))


def _method_en(name: str) -> str:
    for a, b in METHOD_EN:
        name = name.replace(a, b)
    return name


@lru_cache(maxsize=1)
def tables() -> dict[str, pd.DataFrame]:
    return dpdata.load(DATA_DIR)


def _lib_for(y):
    lib = evaluation.method_library(12)
    if np.mean(y == 0) > 0.25:
        lib = {"SBA": lambda yy, h: intermittent.croston(yy, h, 0.1, "sba")["forecast"],
               "SES(0.1)": lambda yy, h: smoothing.ses(yy, h, alpha=0.1).forecast,
               "Naive": lambda yy, h: baseline.naive(yy, h)}
    if len(y) < 24:
        lib = {k: v for k, v in lib.items() if "Winters" not in k and "Seasonal" not in k}
    return lib


def master() -> pd.DataFrame:
    m = tables()["sku_master"].copy()
    lines = line_map()
    m["line"] = m["planning_item"].map(lines).fillna("")
    return m


def line_map() -> dict[str, str]:
    """planning item → capacity line id, parsed from capacity.csv ('Dây chuyền mì gói (N01,N02,…)')."""
    out = {}
    for i, name in enumerate(sorted(tables()["capacity"]["line"].unique()), 1):
        for it in re.findall(r"[A-Z]\d{2}N?", name):
            out[it] = f"L{i}"
    return out


def line_names() -> dict[str, str]:
    return {f"L{i}": n for i, n in enumerate(sorted(tables()["capacity"]["line"].unique()), 1)}


@lru_cache(maxsize=1)
def demand_plan() -> tuple[pd.DataFrame, dict]:
    """Unconstrained consensus demand for the next 12 months, per planning item × channel."""
    D = tables(); dc = D["demand_clean"]; m = D["sku_master"].drop_duplicates("planning_item").set_index("planning_item")
    last = pd.Period(dc["month"].max(), freq="M"); fut = pd.period_range(last + 1, periods=HORIZON, freq="M")
    rows = []
    import warnings
    warnings.simplefilter("ignore"); np.seterr(all="ignore")
    for (it, ch), g in dc.groupby(["item", "channel"]):
        if it in m.index and str(m.loc[it, "status"]).startswith("Ngừng"):
            continue
        s = g.set_index("month")["demand_ex_event" if "demand_ex_event" in g else "demand"].dropna()
        y = s.values.astype(float)
        if len(y) < 12 or y[-6:].sum() == 0:
            continue
        lib = _lib_for(y)
        try:
            best, _ = evaluation.best_fit(y, TEST_MONTHS, 12, lib)
        except Exception:
            best = "Naive" if "Naive" in lib else next(iter(lib))
        fn = lib[best]
        fc = np.maximum(np.asarray(fn(y, HORIZON), dtype=float), 0)
        errs = [y[t] - float(np.asarray(fn(y[:t], 1))[0]) for t in range(len(y) - 12, len(y))]
        sigma = float(np.sqrt(np.mean(np.square(errs))))
        lt = float(m.loc[it, "lead_time_weeks"]) / 4.33 if it in m.index else 0.7
        ss = float(inventory.safety_stock(sigma, lt, SERVICE_LEVEL))
        for i, mo in enumerate(fut):
            rows.append(dict(item=it, channel=ch, month=str(mo), statistical=round(float(fc[i])), consensus_unconstrained=round(float(fc[i])),
                             error_sigma=round(sigma), safety_stock=round(ss), method=_method_en(best), uom=UOM_EN.get(str(m.loc[it, "uom"]), str(m.loc[it, "uom"])) if it in m.index else ""))
    df = pd.DataFrame(rows)
    meta = dict(plan_version=f"DP-{last}-v1", contract_version=CONTRACT_VERSION, generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                history_until=str(last), horizon_months=HORIZON, service_level=SERVICE_LEVEL, demand_type="unconstrained",
                note="Statistical baseline selected out-of-sample per series; consensus equals statistical until a Demand Review overrides it.")
    return df, meta


def rough_cut() -> pd.DataFrame:
    """Demand vs capacity per line and month — the first question Production Planning will ask."""
    df, _ = demand_plan(); lm = line_map(); cap = tables()["capacity"].copy(); names = {v: k for k, v in line_names().items()}
    d = df.assign(line=df["item"].map(lm)).dropna(subset=["line"]).groupby(["line", "month"], as_index=False)["consensus_unconstrained"].sum()
    cap["line_id"] = cap["line"].map(names)
    out = d.merge(cap[["line_id", "month", "regular_capacity", "overtime_capacity"]], left_on=["line", "month"], right_on=["line_id", "month"], how="left").drop(columns="line_id")
    out["gap_regular"] = out["regular_capacity"] - out["consensus_unconstrained"]
    out["gap_with_overtime"] = out["gap_regular"] + out["overtime_capacity"]
    out["status"] = np.where(out["gap_regular"] >= 0, "ok", np.where(out["gap_with_overtime"] >= 0, "overtime", "short"))
    return out


def prices() -> pd.DataFrame:
    m = tables()["sku_master"].drop_duplicates("planning_item")
    return m[["planning_item", "price_k", "cost_k"]].rename(columns={"planning_item": "item"})


def evaluate_supply(rows: list[dict]) -> dict:
    """Compare a constrained supply plan (item, month, constrained_supply[, channel]) with the unconstrained demand."""
    df, meta = demand_plan(); s = pd.DataFrame(rows)
    if s.empty or not {"item", "month", "constrained_supply"} <= set(s.columns):
        raise ValueError("rows need: item, month, constrained_supply (channel optional)")
    s["constrained_supply"] = pd.to_numeric(s["constrained_supply"], errors="coerce")
    if s["constrained_supply"].isna().any() or (s["constrained_supply"] < 0).any():
        raise ValueError("constrained_supply must be a non-negative number")
    d = df.groupby(["item", "month"], as_index=False)["consensus_unconstrained"].sum()
    s = s.groupby(["item", "month"], as_index=False)["constrained_supply"].sum()
    unknown = sorted(set(s["item"]) - set(d["item"]))
    x = d.merge(s, on=["item", "month"], how="inner").merge(prices(), on="item", how="left")
    if x.empty:
        raise ValueError("no (item, month) pair matches the current demand plan")
    x["served"] = x[["consensus_unconstrained", "constrained_supply"]].min(axis=1)
    x["shortfall"] = (x["consensus_unconstrained"] - x["constrained_supply"]).clip(lower=0)
    x["excess"] = (x["constrained_supply"] - x["consensus_unconstrained"]).clip(lower=0)
    x["fill_rate"] = (x["served"] / x["consensus_unconstrained"].replace(0, np.nan)).round(3)
    x["revenue_at_risk_m"] = (x["shortfall"] * x["price_k"] / 1000).round(1)
    x["margin_at_risk_m"] = (x["shortfall"] * (x["price_k"] - x["cost_k"]) / 1000).round(1)
    tot = dict(demand=int(x["consensus_unconstrained"].sum()), supply=int(x["constrained_supply"].sum()), shortfall=int(x["shortfall"].sum()), excess=int(x["excess"].sum()),
               fill_rate=round(float(x["served"].sum() / x["consensus_unconstrained"].sum()), 3), revenue_at_risk_m=round(float(x["revenue_at_risk_m"].sum()), 1),
               margin_at_risk_m=round(float(x["margin_at_risk_m"].sum()), 1))
    cols = ["item", "month", "consensus_unconstrained", "constrained_supply", "shortfall", "excess", "fill_rate", "revenue_at_risk_m", "margin_at_risk_m"]
    return dict(plan_version=meta["plan_version"], totals=tot, unknown_items=unknown, rows=x[cols].to_dict("records"))
