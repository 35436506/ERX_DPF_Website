"""Máy học (LightGBM) so với thống kê (ETS) trên cùng một danh mục, cùng điểm cắt train/test.

Một mô hình LightGBM "toàn cục" học chung trên mọi chuỗi SKU × channel (mỗi chuỗi được chia cho mức trung bình
train của chính nó để cùng thang đo), forecasts đệ quy 1 → h months từ điểm cắt. ETS được chọn cho từng chuỗi theo
sai số TRONG mẫu, giống cách phần mềm APS báo 'best-fit'. Mọi con số đều chấm trên các months test chưa dùng để học.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import baseline, metrics, smoothing

LAGS = (1, 2, 3, 6, 12)
EXOG = ("tet_pre", "tet_post", "promo_depth")


def _lgb():
    import lightgbm as lgb  # nhập muộn để các trang khác không phụ thuộc
    return lgb


def ets_insample(y: np.ndarray, h: int, m: int = 12) -> tuple[str, np.ndarray]:
    """Chọn SES / Damped Holt / Holt-Winters theo In-sample WMAPE (như phần mềm APS), trả về tên và forecasts h kỳ."""
    cands = {
        "SES": lambda: smoothing.ses(y, h),
        "Damped Holt": lambda: smoothing.holt(y, h, damped=True),
        "Multiplicative Holt-Winters": lambda: smoothing.holt_winters(y, h, m, "mul"),
        "Additive Holt-Winters": lambda: smoothing.holt_winters(y, h, m, "add"),
    }
    best, best_err, best_fc = None, np.inf, None
    for name, fn in cands.items():
        try:
            r = fn()
        except Exception:
            continue
        err = metrics.wmape(y[m:], np.asarray(r.fitted)[m:])
        if np.isfinite(err) and err < best_err:
            best, best_err, best_fc = name, err, np.asarray(r.forecast, dtype=float)
    if best is None:
        return "Naive", baseline.naive(y, h)
    return best, np.maximum(best_fc, 0)


def _exog_table(calendar: pd.DataFrame, promo: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    cal = calendar[["month", "month_num", "tet_pre_share", "tet_post_share"]].rename(
        columns={"tet_pre_share": "tet_pre", "tet_post_share": "tet_post"})
    pr = promo[promo["status"].isin(["Completed", "Approved"])]
    pr = pr.groupby(["sku", "channel", "month"], as_index=False)["depth"].max().rename(
        columns={"sku": "item", "depth": "promo_depth"})
    return cal, pr


def _feature_row(hist: np.ndarray, t: int, month_num: int, exog: dict, codes: dict, use_exog: bool) -> dict:
    """Đặc trưng cho months t, chỉ dùng hist[:t] (không nhìn tương lai)."""
    row = {f"lag{l}": hist[t - l] for l in LAGS}
    row["roll3"] = float(np.mean(hist[t - 3:t]))
    row["roll12"] = float(np.mean(hist[t - 12:t]))
    row["month_num"] = month_num
    row.update(codes)
    if use_exog:
        row.update(exog)
    return row


def global_gbm_vs_ets(demand: pd.DataFrame, calendar: pd.DataFrame, promo: pd.DataFrame, master: pd.DataFrame,
                      n_test: int = 6, use_exog: bool = True, exclude=("N06",), seed: int = 7) -> dict:
    """Chạy cả danh mục. Trả về dict: 'series' (bảng từng chuỗi), 'forecasts', 'importance', 'months'."""
    lgb = _lgb()
    cal, pr = _exog_table(calendar, promo)
    cat_map = master.drop_duplicates("planning_item").set_index("planning_item")["category"].to_dict()
    d = demand[~demand["item"].isin(exclude)].copy()
    d = d.merge(cal, on="month", how="left").merge(pr, on=["item", "channel", "month"], how="left")
    d["promo_depth"] = d["promo_depth"].fillna(0.0)
    d[["tet_pre", "tet_post"]] = d[["tet_pre", "tet_post"]].fillna(0.0)

    keys = sorted((d["item"] + "|" + d["channel"]).unique())
    item_code = {k: i for i, k in enumerate(sorted(d["item"].unique()))}
    cat_code = {c: i for i, c in enumerate(sorted(set(cat_map.values())))}
    ch_code = {c: i for i, c in enumerate(sorted(d["channel"].unique()))}

    store, rows = {}, []
    for key in keys:
        it, ch = key.split("|")
        g = d[(d["item"] == it) & (d["channel"] == ch)].sort_values("month")
        y = g["demand"].to_numpy(dtype=float)
        if len(y) < 12 + n_test + 6:
            continue
        tr = y[:-n_test]
        scale = max(float(np.mean(tr)), 1.0)
        codes = {"item_id": item_code[it], "channel_id": ch_code[ch], "category_id": cat_code.get(cat_map.get(it), -1)}
        ex = g[list(EXOG)].to_numpy(dtype=float)
        mn = g["month_num"].to_numpy(dtype=int)
        store[key] = dict(y=y, scale=scale, codes=codes, ex=ex, mn=mn, months=g["month"].tolist())
        ys = y / scale
        for t in range(12, len(tr)):
            r = _feature_row(ys, t, mn[t], dict(zip(EXOG, ex[t])), codes, use_exog)
            r["target"] = ys[t]
            rows.append(r)

    train = pd.DataFrame(rows)
    feats = [c for c in train.columns if c != "target"]
    cat_feats = [c for c in ("item_id", "channel_id", "category_id", "month_num") if c in feats]
    model = lgb.LGBMRegressor(n_estimators=400, learning_rate=0.03, num_leaves=15, min_child_samples=10,
                              subsample=0.9, subsample_freq=1, colsample_bytree=0.9, random_state=seed, verbose=-1)
    model.fit(train[feats], train["target"], categorical_feature=cat_feats)

    out, fcs = [], {}
    for key, s in store.items():
        y, scale, n = s["y"], s["scale"], len(s["y"])
        tr, te = y[:-n_test], y[-n_test:]
        hist = list(tr / scale)
        ml = []
        for h in range(n_test):
            t = len(tr) + h
            r = _feature_row(np.asarray(hist), t, s["mn"][t], dict(zip(EXOG, s["ex"][t])), s["codes"], use_exog)
            p = float(model.predict(pd.DataFrame([r])[feats])[0])
            p = max(p, 0.0)
            hist.append(p)
            ml.append(p * scale)
        ml = np.asarray(ml)
        ets_name, ets = ets_insample(tr, n_test)
        snaive = baseline.seasonal_naive(tr, n_test, 12)
        fcs[key] = {"actual": te, "LightGBM": ml, "ETS": ets, "Seasonal Naive": snaive, "history": y,
                    "months": s["months"]}
        w = {"ETS": metrics.wmape(te, ets), "LightGBM": metrics.wmape(te, ml), "Seasonal Naive": metrics.wmape(te, snaive)}
        out.append({"series": key, "ETS picked": ets_name, "WMAPE ETS": w["ETS"], "WMAPE LightGBM": w["LightGBM"],
                    "WMAPE Seasonal Naive": w["Seasonal Naive"], "Bias% LightGBM": metrics.bias_pct(te, ml) * 100,
                    "Bias% ETS": metrics.bias_pct(te, ets) * 100, "Winner": "LightGBM" if w["LightGBM"] < w["ETS"] else "ETS",
                    "test_volume": float(te.sum())})
    imp = pd.DataFrame({"feature": feats, "gain": model.booster_.feature_importance("gain")})
    imp["share"] = imp["gain"] / imp["gain"].sum()
    return {"series": pd.DataFrame(out), "forecasts": fcs, "importance": imp.sort_values("share", ascending=False),
            "n_train_rows": len(train)}


def portfolio_wmape(fcs: dict, method: str, keys=None) -> float:
    keys = keys or list(fcs)
    a = np.concatenate([fcs[k]["actual"] for k in keys])
    f = np.concatenate([fcs[k][method] for k in keys])
    return metrics.wmape(a, f)
