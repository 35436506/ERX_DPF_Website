import numpy as np
import streamlit as st

from dpkit_en import baseline, metrics
import pandas as pd
import plotly.graph_objects as go

from lab_common_en import CAT, INK, add_line, fig_base, load_all, metric_table, note, page, pick_series, clean_series, shade_test

page(3, "Your first forecast and measuring error",
     "Three benchmark methods (Naive, Seasonal Naive, MA) and six metrics. Every model in later sessions must beat these benchmarks on TEST data.")
c1, c2, c3 = st.columns([2, 1, 1])
with c1:
    key = pick_series(default="B01|GT")
with c2:
    n_test = st.slider("Test months", 3, 12, 6)
with c3:
    n_ma = st.slider("MA: months", 2, 12, 3)
y = clean_series(key)
tr, te = y.values[:-n_test], y.values[-n_test:]
fcs = {"Naive": baseline.naive(tr, n_test), "Seasonal Naive": baseline.seasonal_naive(tr, n_test, 12),
       f"MA({n_ma})": baseline.moving_average(tr, n_test, n_ma)}

f = fig_base(f"{key} — train {len(tr)} months, test {n_test} months", 400)
add_line(f, y.index, y.values, "Actual", INK)
for (nm, fc), colr in zip(fcs.items(), CAT):
    add_line(f, y.index[-n_test:], fc, nm, colr, mode="lines+markers")
shade_test(f, y.index, n_test)
st.plotly_chart(f, width="stretch")

rows = [{"Method": nm, **{k: v for k, v in metrics.summary(te, fc, tr).items()}} for nm, fc in fcs.items()]
st.dataframe(metric_table(rows), hide_index=True, width="stretch")
c1, c2 = st.columns(2)
with c1:
    note("<b>Each metric answers one question.</b> ME/Bias: skewed to one side? · MAE: off by how many units? · RMSE: penalises large errors "
         "(used for Safety Stock) · MAPE: off by what % (biased for small items) · WMAPE: volume-weighted % · MASE: how much better than Naive (<1 means better).")
with c2:
    note("<b>The MAPE trap:</b> choose H02|GT or K04|MT to see MAPE 'explode' because some actual months are tiny or zero. "
         "There is no 'standard MAPE' for every SKU — comparing with that SKU's own Naive benchmark is the fair test.")
with st.expander("Why not split train/test at random?"):
    st.write("Time series have an order. A random split lets the model 'see' later months when forecasting earlier ones — results that look good but are fake. "
             "Always split by time: the first part to estimate, the last part hidden for scoring.")

with st.expander("Formulas of the six metrics (e = actual − forecast)"):
    st.latex(r"ME=\frac{1}{n}\sum e_t \qquad MAE=\frac{1}{n}\sum |e_t| \qquad RMSE=\sqrt{\frac{1}{n}\sum e_t^2}")
    st.latex(r"MAPE=\frac{100}{n}\sum \left|\frac{e_t}{A_t}\right| \qquad WMAPE=100\,\frac{\sum |e_t|}{\sum A_t} \qquad MASE=\frac{MAE}{MAE_{Naive,\,train}}")
    st.caption("Course convention: e = actual − forecast, so a negative ME means the forecast is HIGHER than actual.")

st.markdown("#### How much does the error cost?")
st.write("A carton short loses gross margin; a carton over costs holding and expiry risk. The two costs are rarely equal, "
         "so the forecast with the lowest WMAPE is not always the cheapest.")
_m = load_all()["sku_master"].drop_duplicates("planning_item").set_index("planning_item")
_it = key.split("|")[0]
_price, _cost = (float(_m.loc[_it, "price_k"]), float(_m.loc[_it, "cost_k"])) if _it in _m.index else (100.0, 70.0)
c1, c2 = st.columns(2)
cu = c1.slider("1 carton short: lost gross margin (VND thousand)", 0.0, float(max(_price, 50)), float(round(_price - _cost, 0)), 1.0)
co = c2.slider("1 carton over: holding, markdown, expiry (VND thousand)", 0.0, float(max(_cost, 50)), float(round(_cost * 0.25, 0)), 1.0)
crow = []
for nm, fc in fcs.items():
    short = np.maximum(te - fc, 0).sum()
    over = np.maximum(fc - te, 0).sum()
    crow.append({"Method": nm, "WMAPE%": metrics.wmape(te, fc), "Cartons short": short, "Cartons over": over,
                 "Cost (VND million)": (short * cu + over * co) / 1000})
cdf = pd.DataFrame(crow)
fc_ = go.Figure(go.Bar(x=cdf["Method"], y=cdf["Cost (VND million)"], marker_color=CAT[:len(cdf)],
                        text=[f"{v:,.0f} m" for v in cdf["Cost (VND million)"]], textposition="outside"))
fc_.update_layout(template="plotly_white", height=300, margin=dict(t=30, l=10, r=10, b=10), title="Cost of error over the test months")
c1, c2 = st.columns([1, 1.2])
c1.plotly_chart(fc_, width="stretch")
c2.dataframe(cdf.style.format({"WMAPE%": "{:.1f}", "Cartons short": "{:,.0f}", "Cartons over": "{:,.0f}", "Cost (VND million)": "{:,.1f}"}),
             hide_index=True, width="stretch")
best_acc, best_cost = cdf.loc[cdf["WMAPE%"].idxmin(), "Method"], cdf.loc[cdf["Cost (VND million)"].idxmin(), "Method"]
if best_acc != best_cost:
    note(f"Most accurate is <b>{best_acc}</b>, but cheapest is <b>{best_cost}</b>: its errors lean towards the cheaper side. "
         "This is why a Demand Planner reports Bias, not just WMAPE.")
else:
    note(f"At these costs, <b>{best_acc}</b> is both the most accurate and the cheapest. Raise the shortage cost: does the ranking change?")
