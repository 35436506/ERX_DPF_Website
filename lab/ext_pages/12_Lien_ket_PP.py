"""Liên kết với Production Planning / Production Planning link — the Demand → Supply handshake, in the Lab."""
import io

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ext_common import BRAND, INK, MUTED, fig_base, note, num, page, t
from api import plan as dp

page(None, t("Liên kết với Production Planning", "Link to Production Planning"),
     t("Module Demand Planning bàn giao <b>nhu cầu đồng thuận chưa giới hạn</b>; module Production Planning trả lời bằng <b>kế hoạch cung ứng đã giới hạn</b>; "
       "khoảng trống giữa hai con số là thứ cuộc họp S&OP phải quyết. Trang này chạy đúng vòng đó, bằng cùng dữ liệu mà API của module cung cấp.",
       "The Demand Planning module hands over the <b>unconstrained consensus demand</b>; the Production Planning module answers with a <b>constrained supply plan</b>; "
       "the gap between the two is what the S&OP meeting must decide. This page runs that loop on the same data the module's API serves."))


@st.cache_data(show_spinner="Demand plan…")
def _plan():
    df, meta = dp.demand_plan(); return df, meta, dp.rough_cut(), dp.line_names()


df, meta, rc, lines = _plan()
c = st.columns(4)
c[0].metric(t("Phiên bản kế hoạch", "Plan version"), meta["plan_version"]); c[1].metric(t("Chuỗi mã × kênh", "Item × channel series"), df.groupby(["item", "channel"]).ngroups)
c[2].metric(t("Tầm nhìn", "Horizon"), t(f"{meta['horizon_months']} tháng", f"{meta['horizon_months']} months")); c[3].metric(t("Mức phục vụ cho Safety Stock", "Service level for safety stock"), f"{meta['service_level']:.0%}")

st.subheader(t("1 · Demand Planning bàn giao gì", "1 · What Demand Planning hands over"))
it = st.selectbox(t("Xem một mã", "Inspect one item"), sorted(df.item.unique()), index=sorted(df.item.unique()).index("N01"))
x = df[df.item == it]
st.dataframe(x.pivot_table(index="month", columns="channel", values="consensus_unconstrained", aggfunc="sum").style.format("{:,.0f}"), width="stretch")
st.caption(t("Kèm theo mỗi dòng: σ sai số dự báo, Safety Stock, phương pháp. Số này không bị sửa theo công suất.", "Each row also carries forecast-error σ, safety stock and method. This number is never edited to fit capacity."))
st.download_button(t("⬇ Tải kế hoạch nhu cầu (CSV)", "⬇ Download the demand plan (CSV)"), df.to_csv(index=False).encode("utf-8-sig"), file_name=f"demand_plan_{meta['plan_version']}.csv", mime="text/csv")

st.subheader(t("2 · Kiểm tra công suất thô theo dây chuyền", "2 · Rough-cut capacity check by line"))
ln = st.radio(t("Dây chuyền", "Line"), sorted(rc.line.unique()), horizontal=True, format_func=lambda k: f"{k} · " + lines[k].split("(")[-1].rstrip(")"))
r = rc[rc.line == ln]
f = fig_base(t("Nhu cầu so với công suất (thùng/tháng)", "Demand against capacity (cartons/month)"), 340)
f.add_trace(go.Bar(x=r.month, y=r.consensus_unconstrained, name=t("Nhu cầu chưa giới hạn", "Unconstrained demand"), marker_color=["#D64545" if s == "short" else "#D9720B" if s == "overtime" else BRAND for s in r.status]))
f.add_trace(go.Scatter(x=r.month, y=r.regular_capacity, name=t("Công suất thường", "Regular capacity"), mode="lines", line=dict(color=INK, width=2)))
f.add_trace(go.Scatter(x=r.month, y=r.regular_capacity + r.overtime_capacity, name=t("Có tăng ca", "With overtime"), mode="lines", line=dict(color=MUTED, width=2, dash="dot")))
st.plotly_chart(f, width="stretch")
ST = {"ok": t("đủ", "ok"), "overtime": t("cần tăng ca", "needs overtime"), "short": t("thiếu", "short")}
n = rc.status.value_counts()
st.caption(t(f"Cả ba dây chuyền có dữ liệu công suất: {n.get('ok', 0)} tháng đủ, {n.get('overtime', 0)} tháng cần tăng ca, {n.get('short', 0)} tháng thiếu ngay cả khi tăng ca.",
             f"Across the three lines with capacity data: {n.get('ok', 0)} months ok, {n.get('overtime', 0)} need overtime, {n.get('short', 0)} are short even with overtime."))

st.subheader(t("3 · Production Planning trả lời: kế hoạch cung ứng đã giới hạn", "3 · Production Planning answers: the constrained supply plan"))
lm = dp.line_map(); d = df.groupby(["item", "month"], as_index=False).consensus_unconstrained.sum(); d["line"] = d.item.map(lm)
tot = d.dropna(subset=["line"]).groupby(["line", "month"]).consensus_unconstrained.transform("sum")
capm = rc.set_index(["line", "month"]).regular_capacity
d["cap"] = [capm.get((l, m)) if isinstance(l, str) else None for l, m in zip(d.line, d.month)]
d["constrained_supply"] = d.consensus_unconstrained
mask = d.line.notna() & d.cap.notna()
d.loc[mask, "constrained_supply"] = (d.loc[mask, "consensus_unconstrained"] * (d.loc[mask, "cap"] / tot[mask]).clip(upper=1)).round()
template = d[["item", "month", "constrained_supply"]]
a, b = st.columns(2)
a.download_button(t("⬇ Tải mẫu phản hồi (chia đều theo công suất thường)", "⬇ Download a response template (fair share of regular capacity)"), template.to_csv(index=False).encode("utf-8"), file_name="supply_response_template.csv", mime="text/csv")
up = b.file_uploader(t("Tải kế hoạch cung ứng (CSV: item, month, constrained_supply)", "Upload a supply plan (CSV: item, month, constrained_supply)"), type="csv")
rows = template.to_dict("records")
if up is not None:
    try:
        rows = pd.read_csv(io.BytesIO(up.getvalue())).to_dict("records")
    except Exception as e:  # noqa: BLE001
        st.error(t(f"Không đọc được file: {e}", f"Could not read the file: {e}"))
try:
    res = dp.evaluate_supply(rows)
except ValueError as e:
    st.error(str(e)); st.stop()
tt = res["totals"]; m = st.columns(5)
m[0].metric(t("Nhu cầu (thùng)", "Demand (cartons)"), num(tt["demand"])); m[1].metric(t("Cung ứng", "Supply"), num(tt["supply"])); m[2].metric("Fill rate", f"{tt['fill_rate']:.1%}")
m[3].metric(t("Doanh thu có rủi ro (triệu đồng)", "Revenue at risk (VND m)"), num(tt["revenue_at_risk_m"])); m[4].metric(t("Lãi gộp có rủi ro (triệu đồng)", "Gross margin at risk (VND m)"), num(tt["margin_at_risk_m"]))
g = pd.DataFrame(res["rows"]); g = g[g.shortfall > 0].sort_values("margin_at_risk_m", ascending=False).head(15)
st.dataframe(g.rename(columns={"item": t("Mã", "Item"), "month": t("Tháng", "Month"), "consensus_unconstrained": t("Nhu cầu", "Demand"), "constrained_supply": t("Cung ứng", "Supply"), "shortfall": t("Thiếu", "Shortfall"),
                               "excess": t("Dư", "Excess"), "fill_rate": "Fill rate", "revenue_at_risk_m": t("Doanh thu rủi ro (tr.đ)", "Revenue at risk (m)"), "margin_at_risk_m": t("Lãi gộp rủi ro (tr.đ)", "Margin at risk (m)")}),
             hide_index=True, width="stretch")
if res["unknown_items"]:
    st.warning(t("Mã không có trong kế hoạch nhu cầu: ", "Items not in the demand plan: ") + ", ".join(res["unknown_items"]))
note(t("Khi chưa tải file, trang dùng phương án mẫu 'chia đều theo công suất thường'. Bảng trên là danh sách 15 dòng thiếu có lãi gộp rủi ro lớn nhất: đây chính là đầu vào của Pre-S&OP.",
       "Until a file is uploaded the page uses the sample 'fair share of regular capacity' plan. The table lists the 15 shortfalls with the largest margin at risk: exactly the input a Pre-S&OP meeting needs."))

st.subheader(t("4 · Cùng dữ liệu này qua API", "4 · The same data through the API"))
st.markdown(t("Module khác đọc và ghi qua các địa chỉ sau (cùng tên miền với website, tiền tố `api/v1/`). Tài liệu tương tác: `api/docs`.",
              "Other modules read and write through these endpoints (same host as the website, prefix `api/v1/`). Interactive documentation: `api/docs`."))
st.code("GET  api/v1/demand-plan?level=item&format=csv      # " + t("nhu cầu chưa giới hạn, σ, Safety Stock", "unconstrained demand, σ, safety stock") + "\n"
        "GET  api/v1/master/items                            # " + t("đơn vị tính, quy cách, hạn dùng, MOQ, dây chuyền", "unit of measure, pack size, shelf life, MOQ, line") + "\n"
        "GET  api/v1/rough-cut                               # " + t("nhu cầu so với công suất theo dây chuyền", "demand against capacity by line") + "\n"
        "POST api/v1/supply-response                         # " + t("Production Planning gửi kế hoạch đã giới hạn, nhận lại khoảng trống", "Production Planning posts the constrained plan, gets the gap back") + "\n"
        "GET  api/v1/contract                                # " + t("mô tả từng trường dữ liệu", "field-by-field data contract"), language="text")
