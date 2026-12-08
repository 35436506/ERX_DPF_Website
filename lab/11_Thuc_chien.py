"""Bộ công cụ thực chiến / Practitioner toolkit — bảy công cụ cho nội dung thiết kế lại của Buổi 1, 2, 5, 6, 7, 8, 9."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ext_common import BRAND, CAT, INK, MUTED, add_line, ext, fig_base, note, num, page, t

page(None, t("Bộ công cụ thực chiến", "Practitioner toolkit"),
     t("Bảy công cụ đi kèm phần nội dung mới của khóa: kênh phân phối và tồn nhà phân phối (NPP), khôi phục nhu cầu, Tết theo tuần, "
       "khuyến mãi, sản phẩm mới, theo dõi trong tháng, phân bổ khi thiếu. Dữ liệu tuần của 6 NPP × 5 mã là <b>dữ liệu mô phỏng</b>.",
       "Seven tools for the redesigned parts of the course: channel and distributor (NPP) inventory, demand unconstraining, Tết by week, "
       "promotions, new products, in-month tracking, allocation under shortage. The weekly data for 6 distributors × 5 SKUs is <b>simulated</b>."))
w = ext("weekly_sellin_sellout", ("week_start",))
SKUS = sorted(w.sku.unique())
tabs = st.tabs([t("1 · Kênh và tồn NPP", "1 · Channel & distributor stock"), t("2 · Khôi phục nhu cầu", "2 · Unconstraining"), t("3 · Tết theo tuần", "3 · Tết by week"),
                t("4 · Khuyến mãi", "4 · Promotion"), t("5 · Sản phẩm mới", "5 · New product"), t("6 · Trong tháng", "6 · In-month"), t("7 · Phân bổ", "7 · Allocation")])

# ------------------------------------------------------------------ 1. channel
with tabs[0]:
    st.caption(t("Buổi 1–2 · Sell-in = sell-out + thay đổi tồn kho của kênh.", "Sessions 1–2 · Sell-in = sell-out + change in channel inventory."))
    sku = st.selectbox(t("Mã hàng", "SKU"), SKUS, index=SKUS.index("N01"), key="c_sku")
    g = w[w.sku == sku].groupby("week_start").agg(si=("sell_in", "sum"), so=("sell_out", "sum"), st=("npp_stock_end", "sum"), me=("month_end_week", "max")).reset_index()
    f = fig_base(t(f"{sku} · sell-in và sell-out theo tuần (thùng)", f"{sku} · weekly sell-in and sell-out (cartons)"), 360)
    f.add_trace(go.Bar(x=g.week_start, y=g.si, name=t("Sell-in (công ty → NPP)", "Sell-in (company → distributor)"), marker_color="#C9CEC9"))
    add_line(f, g.week_start, g.so, t("Sell-out (NPP → điểm bán)", "Sell-out (distributor → outlet)"), BRAND)
    st.plotly_chart(f, width="stretch")
    m = w[w.sku == sku].groupby("month").agg(si=("sell_in", "sum"), so=("sell_out", "sum"), n=("week_start", "nunique"))
    lastw = w[(w.sku == sku) & (w.month_end_week == 1)].groupby("month").sell_in.sum()
    share = (lastw / m.si).mean(); even = (1 / m.n).mean()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(t("Tỷ trọng sell-in tuần cuối tháng", "Last-week share of monthly sell-in"), f"{share:.1%}", t(f"chia đều: {even:.1%}", f"if even: {even:.1%}"), delta_color="off")
    c2.metric("CV sell-in", num(m.si.std() / m.si.mean(), 2)); c3.metric("CV sell-out", num(m.so.std() / m.so.mean(), 2))
    c4.metric(t("Ngày tồn NPP hiện tại", "Current distributor days on hand"), num(g.st.iloc[-1] / (g.so.tail(4).mean() / 7), 1))
    st.subheader(t("Máy tính sell-in từ sell-out và tồn mục tiêu", "Sell-in calculator from sell-out and target stock"))
    a, b, c = st.columns(3)
    so_fc = a.number_input(t("Sell-out dự báo tháng tới (thùng)", "Sell-out forecast next month (cartons)"), 0, 500000, int(m.so.tail(3).mean()), 500)
    open_st = b.number_input(t("Tồn NPP đầu tháng (thùng)", "Opening distributor stock (cartons)"), 0, 500000, int(g.st.iloc[-1]), 500)
    doh = c.slider(t("Ngày tồn NPP mục tiêu cuối tháng", "Target days on hand at month end"), 3, 35, 14)
    target = so_fc / 30 * doh; si = so_fc + target - open_st
    st.metric(t("Sell-in dự báo", "Sell-in forecast"), num(max(si, 0)), t(f"{si / so_fc - 1:+.0%} so với sell-out", f"{si / so_fc - 1:+.0%} vs sell-out") if so_fc else None)
    note(t("Kéo ngày tồn mục tiêu từ 14 xuống 8: sell-in giảm mạnh dù sell-out không đổi. Đây là cơ chế khiến doanh thu công ty giảm khi kênh cắt tồn kho.",
           "Drag the target from 14 down to 8 days: sell-in drops sharply although sell-out is unchanged. This is how company revenue falls when the channel destocks."))

# ------------------------------------------------------------------ 2. unconstraining
with tabs[1]:
    st.caption(t("Buổi 2 · Tuần NPP hết hàng thì số bán bị 'cắt cụt'. Ước lượng từ các NPP còn hàng.", "Session 2 · A week with zero distributor stock is censored. Estimate it from distributors still in stock."))
    ev = {"B01": ("2025-05", "2025-02-03", "2025-05-05"), "S01": ("2026-01", "2025-10-06", "2026-01-05")}
    sku = st.radio(t("Sự kiện thiếu hàng", "Shortage event"), list(ev), horizontal=True, format_func=lambda s: f"{s} · {ev[s][0]}")
    mo, a0, a1 = ev[sku]
    b = w[w.sku == sku].sort_values(["npp", "week_start"]).reset_index(drop=True); b["cens"] = (b.npp_stock_end == 0)
    sh = b[(b.week_start >= a0) & (b.week_start < a1)].groupby("npp").sell_out.sum(); sh = sh / sh.sum()
    b["est"] = b.sell_out.astype(float)
    for wk, g in b[b.cens].groupby("week_start"):
        ok = b[(b.week_start == wk) & (~b.cens)]
        for i, r in g.iterrows():
            guess = sh[r.npp] * ok.sell_out.sum() / sh[ok.npp].sum() if len(ok) >= 2 else b[(b.npp == r.npp) & (b.week_start < wk) & (~b.cens)].tail(3).sell_out.mean()
            b.loc[i, "est"] = max(r.sell_out, guess)
    x = b[b.month == mo]; truth = x.sell_out.sum() + x.sell_out_lost.sum()
    rows = [(t("1. Sell-in của tháng", "1. Monthly sell-in"), x.sell_in.sum()), (t("2. Sell-out ghi nhận", "2. Recorded sell-out"), x.sell_out.sum()),
            (t("3. Sell-out + ước lượng tuần hết hàng", "3. Sell-out + estimate for stocked-out weeks"), x.est.sum())]
    cols = st.columns(3)
    for cc, (lab, v) in zip(cols, rows): cc.metric(lab, num(v))
    show = st.toggle(t("Hiện nhu cầu thật của bộ mô phỏng", "Reveal the simulation's true demand"))
    if show:
        st.dataframe(pd.DataFrame({t("Cách", "Method"): [r[0] for r in rows], t("Nhu cầu (thùng)", "Demand (cartons)"): [round(r[1]) for r in rows],
                                   t("Lệch so với thật", "Gap vs truth"): [f"{r[1] / truth - 1:+.0%}" for r in rows]}), hide_index=True, width="stretch")
        st.caption(t(f"Nhu cầu thật: {num(truth)} thùng. Ngoài đời không có con số này.", f"True demand: {num(truth)} cartons. In real life this number does not exist."))
    wk = b[(b.week_start >= pd.Timestamp(mo + "-01") - pd.Timedelta(weeks=4)) & (b.week_start <= pd.Timestamp(mo + "-01") + pd.Timedelta(weeks=9))].groupby("week_start").agg(si=("sell_in", "sum"), so=("sell_out", "sum"), est=("est", "sum"), n=("cens", "sum")).reset_index()
    f = fig_base(t("Quanh đợt thiếu hàng (thùng/tuần)", "Around the shortage (cartons/week)"), 340)
    f.add_trace(go.Bar(x=wk.week_start, y=wk.si, name="Sell-in", marker_color="#C9CEC9")); add_line(f, wk.week_start, wk.so, t("Sell-out ghi nhận", "Recorded sell-out"), INK)
    add_line(f, wk.week_start, wk.est, t("Nhu cầu ước lượng", "Estimated demand"), BRAND, dash="dot")
    st.plotly_chart(f, width="stretch")
    note(t("Cột sell-in vọt lên ngay sau khi có hàng lại là NPP nhập bù, không phải nhu cầu. Không đưa đỉnh này vào lịch sử.",
           "The sell-in spike right after supply returns is distributors refilling, not demand. Keep it out of the history."))

# ------------------------------------------------------------------ 3. Tet
with tabs[2]:
    st.caption(t("Buổi 5 · Mùng 1 Tết: 29/01/2025, 17/02/2026, 06/02/2027.", "Session 5 · Lunar New Year's Day: 29 Jan 2025, 17 Feb 2026, 6 Feb 2027."))
    TET = {2025: "2025-01-29", 2026: "2026-02-17", 2027: "2027-02-06"}
    c1, c2 = st.columns(2)
    sku = c1.selectbox(t("Mã hàng", "SKU"), SKUS, index=SKUS.index("S01"), key="t_sku")
    s = w[w.sku == sku].groupby("week_start")[["sell_in", "sell_out"]].sum().reset_index(); curves = {}
    for y in (2025, 2026):
        t0 = pd.Timestamp(TET[y]) - pd.Timedelta(days=pd.Timestamp(TET[y]).weekday()); xx = s.assign(rel=(s.week_start - t0).dt.days // 7)
        base = xx[(xx.rel >= -16) & (xx.rel <= -11)][["sell_in", "sell_out"]].mean(); xx = xx[(xx.rel >= -10) & (xx.rel <= 5)].set_index("rel")
        curves[y] = pd.DataFrame({"si": xx.sell_in / base.sell_in, "so": xx.sell_out / base.sell_out})
    avg = (curves[2025] + curves[2026]) / 2
    f = fig_base(t("Chỉ số so với mức nền, theo tuần so với Tết (0 = tuần có mùng 1)", "Index vs base level, by week relative to Tết (0 = the week of New Year's Day)"), 360)
    add_line(f, avg.index, avg.so, t("Sell-out bình quân", "Sell-out average"), BRAND, width=3); add_line(f, avg.index, avg.si, t("Sell-in bình quân", "Sell-in average"), CAT[1], width=3)
    for y, d in curves.items(): add_line(f, d.index, d.so, f"Sell-out {y}", MUTED, dash="dot", width=1)
    f.add_vline(x=0, line_dash="dash", line_color="#D64545"); st.plotly_chart(f, width="stretch")
    base27 = c2.number_input(t("Mức nền sell-out năm tới (thùng/tuần)", "Base sell-out next season (cartons/week)"), 100, 100000, int(s.sell_out.tail(8).mean()), 100)

    def by_month(y):
        t0 = pd.Timestamp(TET[y]) - pd.Timedelta(days=pd.Timestamp(TET[y]).weekday())
        d = pd.DataFrame({"m": [(t0 + pd.Timedelta(weeks=int(r))).strftime("%m") for r in avg.index], "v": (avg.so * base27).values})
        return d.groupby("m").v.sum().round()
    cmp = pd.DataFrame({t("Lịch Tết 17/02/2026", "Tết on 17 Feb 2026"): by_month(2026), t("Lịch Tết 06/02/2027", "Tết on 6 Feb 2027"): by_month(2027)}).fillna(0).astype(int)
    cmp.index.name = t("Tháng", "Month"); st.dataframe(cmp.loc[[m for m in ["11", "12", "01", "02", "03"] if m in cmp.index]], width="stretch")
    note(t("Cùng một đường Tết và cùng mức nền, chỉ đổi ngày Tết là tỷ trọng tháng 1 và tháng 2 đảo chiều. Dựng đường Tết trên sell-out; sell-in đi trước và giật mạnh hơn.",
           "Same Tết curve, same base level: moving the date alone flips the split between January and February. Build the curve on sell-out; sell-in leads it and swings harder."))

# ------------------------------------------------------------------ 4. promotion
with tabs[3]:
    st.caption(t("Buổi 6 · Tăng ròng = tăng gộp − sụt sau − ăn lạm; rồi quy ra lãi gộp.", "Session 6 · Net uplift = gross uplift − post-dip − cannibalisation; then convert to gross margin."))
    c = st.columns(4)
    base = c[0].number_input(t("Nền (thùng/tuần)", "Baseline (cartons/week)"), 100, 100000, 1600, 100); weeks = c[1].slider(t("Số tuần", "Weeks"), 1, 8, 5)
    upl = c[2].slider(t("Tăng thêm (%)", "Uplift (%)"), 0, 200, 40, 5) / 100; depth = c[3].slider(t("Mức ưu đãi (% giá)", "Offer depth (% of price)"), 0, 60, 45, 5) / 100
    c = st.columns(4)
    share = c[0].slider(t("Công ty chịu (% mức ưu đãi)", "Company-funded share (%)"), 0, 100, 50, 10) / 100; dip = c[1].slider(t("Sụt sau (% tăng gộp)", "Post-dip (% of gross)"), 0, 60, 15, 5) / 100
    can = c[2].slider(t("Ăn lạm (% tăng gộp)", "Cannibalisation (% of gross)"), 0, 60, 20, 5) / 100; price = c[3].number_input(t("Giá thuần (nghìn/thùng)", "Net price (k/carton)"), 10, 5000, 280, 10)
    c = st.columns(4)
    cost = c[0].number_input(t("Giá vốn (nghìn/thùng)", "Unit cost (k/carton)"), 5, 5000, 180, 10); cm = c[1].number_input(t("Lãi gộp mã bị ăn lạm (nghìn/thùng)", "Margin of cannibalised SKU (k/carton)"), 0, 2000, 126, 2)
    gross = base * upl * weeks; net = gross * (1 - dip - can); pp = price * (1 - depth * share)
    gm0 = base * weeks * (price - cost) / 1000
    gm1 = (base * (1 + upl) * weeks * (pp - cost) - gross * dip * (price - cost) - gross * can * cm) / 1000
    be = np.nan
    if pp > cost:
        be = (base * weeks * (price - cost) - base * weeks * (pp - cost)) / (base * weeks * (pp - cost) - base * weeks * dip * (price - cost) - base * weeks * can * cm) if (pp - cost) - dip * (price - cost) - can * cm > 0 else np.inf
    m = st.columns(4)
    m[0].metric(t("Tăng gộp (thùng)", "Gross uplift (cartons)"), num(gross)); m[1].metric(t("Tăng ròng (thùng)", "Net uplift (cartons)"), num(net), f"{(net / gross if gross else 0):.0%} " + t("của tăng gộp", "of gross"), delta_color="off")
    m[2].metric(t("Lãi gộp tăng thêm (triệu đồng)", "Incremental gross margin (VND m)"), num(gm1 - gm0), t("so với không chạy", "vs not running"), delta_color="off")
    m[3].metric(t("Mức tăng hòa vốn", "Break-even uplift"), "—" if not np.isfinite(be) else f"{be:.0%}")
    f = fig_base(t("Lãi gộp: không chạy và có chạy (triệu đồng)", "Gross margin: without and with the promotion (VND m)"), 300)
    f.add_trace(go.Bar(x=[t("Không chạy", "No promotion"), t("Có chạy", "With promotion")], y=[gm0, gm1], marker_color=[MUTED, BRAND if gm1 >= gm0 else "#D64545"], text=[num(gm0), num(gm1)], textposition="outside"))
    f.update_layout(showlegend=False); st.plotly_chart(f, width="stretch")
    note(t("Mức giảm giá áp lên <b>cả lượng nền</b> vốn vẫn bán được ở giá thường, nên bán thêm 40% chưa chắc bù nổi. Thử giảm mức ưu đãi hoặc phần công ty chịu để thấy điểm hòa vốn dịch chuyển.",
           "The discount applies to <b>the baseline volume too</b>, which would have sold at full price, so selling 40% more may not pay for it. Lower the offer depth or the funded share and watch the break-even move."))

# ------------------------------------------------------------------ 5. NPD
with tabs[4]:
    st.caption(t("Buổi 7 · Sell-in sản phẩm mới = lấp đầy kênh (do Sales phủ hàng) + bán lặp lại (do người mua).", "Session 7 · New-product sell-in = pipeline fill (driven by Sales distribution) + repeat (driven by shoppers)."))
    d = ext("npd_launch_weekly").copy()
    wk = st.slider(t("Đang đứng ở cuối tuần", "Standing at the end of week"), 3, 12, 4)
    seen = d[d.week <= wk]; dist = seen.actual_outlets.iloc[-1] / seen.plan_outlets.iloc[-1]
    rate = (seen.sell_out / seen.actual_outlets.shift(1)).iloc[1:].mean(); fill = seen.pipeline_fill.sum() / seen.actual_sell_in.sum()
    c = st.columns(4)
    c[0].metric(t("Độ phủ so với kế hoạch", "Distribution vs plan"), f"{dist:.0%}"); c[1].metric(t("Tốc độ bán (thùng/điểm/tuần)", "Rate of sale (cartons/outlet/week)"), num(rate, 3), t("giả định: 0,16", "assumed: 0.16"), delta_color="off")
    c[2].metric(t("Lấp đầy kênh trong sell-in", "Pipeline fill share of sell-in"), f"{fill:.0%}")
    a1, a2 = st.columns(2)
    dist_fc = a1.slider(t("Giả định độ phủ các tuần tới (% kế hoạch)", "Assumed distribution going forward (% of plan)"), 30, 120, int(round(dist * 100))) / 100
    rate_fc = a2.slider(t("Giả định tốc độ bán", "Assumed rate of sale"), 0.05, 0.25, float(round(rate, 3)), 0.005)
    d["out_fc"] = np.where(d.week <= wk, d.actual_outlets, d.plan_outlets * dist_fc)
    d["refc"] = d.out_fc.diff().clip(lower=0) + d.out_fc.shift(2) * rate_fc
    fut = d[d.week > wk]; reveal = st.toggle(t("Hiện thực tế các tuần sau", "Reveal the actuals"), key="npd_rev")
    c[3].metric(t("Dự báo lại phần còn lại", "Re-forecast, remaining weeks"), num(fut.refc.sum()), t(f"kế hoạch: {num(fut.marketing_plan_sell_in.sum())}", f"plan: {num(fut.marketing_plan_sell_in.sum())}"), delta_color="off")
    f = fig_base(t("Sell-in theo tuần (thùng)", "Weekly sell-in (cartons)"), 340)
    add_line(f, d.week, d.marketing_plan_sell_in, t("Kế hoạch Marketing", "Marketing plan"), MUTED, dash="dot"); add_line(f, seen.week, seen.actual_sell_in, t("Thực tế đến nay", "Actual to date"), INK, width=3)
    add_line(f, fut.week, fut.refc, t("Dự báo lại", "Re-forecast"), BRAND)
    if reveal:
        add_line(f, fut.week, fut.actual_sell_in, t("Thực tế sau đó", "Actual afterwards"), CAT[2])
        st.caption(t(f"Thực tế phần còn lại: {num(fut.actual_sell_in.sum())} thùng.", f"Actual, remaining weeks: {num(fut.actual_sell_in.sum())} cartons."))
    st.plotly_chart(f, width="stretch")
    note(t("Độ phủ là giả định của Sales, tốc độ bán là giả định của Marketing. Mỗi giả định cần một người chịu trách nhiệm và một mốc kiểm tra (tuần 4, tuần 8–12).",
           "Distribution is Sales' assumption, rate of sale is Marketing's. Each needs an owner and a checkpoint (week 4, weeks 8–12)."))

# ------------------------------------------------------------------ 6. in-month
with tabs[5]:
    st.caption(t("Buổi 8 · Sell-in dồn cuối tháng, nên đừng chia đều theo số tuần đã qua.", "Session 8 · Sell-in is back-loaded, so do not pro-rate by weeks elapsed."))
    fs = ext("forecast_snapshots_by_lag"); fs = fs[fs.lag == 1]
    nw = w.groupby("month").week_start.nunique(); months = [m for m in sorted(fs.target_month.unique()) if nw.get(m, 0) == 4]
    c1, c2, c3 = st.columns(3)
    mo = c1.selectbox(t("Tháng", "Month"), months, index=len(months) - 1); k = c2.slider(t("Số tuần đã qua", "Weeks elapsed"), 1, 3, 2); thr = c3.slider(t("Ngưỡng cảnh báo (±%)", "Alert threshold (±%)"), 5, 30, 15) / 100
    wk_all = w.groupby(["sku", "month", "week_start"]).sell_in.sum().reset_index(); wk_all["n"] = wk_all.groupby(["sku", "month"]).cumcount() + 1
    hist = wk_all[(wk_all.month < mo) & (wk_all.month.map(nw) == 4)]
    prof = hist[hist.n <= k].groupby(["sku", "month"]).sell_in.sum() / hist.groupby(["sku", "month"]).sell_in.sum(); prof = prof.groupby("sku").mean()
    cur = wk_all[wk_all.month == mo]; rows = []
    for s_ in SKUS:
        fc = float(fs[(fs.sku == s_) & (fs.target_month == mo)].consensus.iloc[0]); todate = cur[(cur.sku == s_) & (cur.n <= k)].sell_in.sum(); proj = todate / prof[s_]; r = proj / fc
        rows.append({t("Mã", "SKU"): s_, t("Dự báo tháng", "Monthly forecast"): fc, t("Sell-in đến nay", "Sell-in to date"): todate, t("Tỷ trọng lịch sử", "Historical share"): prof[s_],
                     t("Ước (chia đều)", "Projection (pro-rata)"): todate / (k / 4), t("Ước (lịch sử)", "Projection (history)"): proj, t("So với dự báo", "vs forecast"): r,
                     t("Cảnh báo", "Alert"): t("Nhanh – nguy cơ đứt hàng", "Fast – stock-out risk") if r > 1 + thr else t("Chậm – nguy cơ tồn", "Slow – excess risk") if r < 1 - thr else t("Bình thường", "Normal"),
                     t("Thực tế cả tháng", "Month actual"): cur[cur.sku == s_].sell_in.sum()})
    df = pd.DataFrame(rows); cols = list(df.columns)
    st.dataframe(df.style.format({cols[1]: "{:,.0f}", cols[2]: "{:,.0f}", cols[3]: "{:.1%}", cols[4]: "{:,.0f}", cols[5]: "{:,.0f}", cols[6]: "{:.2f}", cols[8]: "{:,.0f}"}), hide_index=True, width="stretch")
    note(t("So hai cột ước lượng với cột thực tế cả tháng: cách chia đều thường báo động giả ở đầu tháng. Cảnh báo chỉ có ích khi kèm người nhận và hành động trong 24–48 giờ.",
           "Compare both projections with the month actual: pro-rating usually raises false alarms early in the month. An alert only helps when it names a recipient and an action within 24–48 hours."))

# ------------------------------------------------------------------ 7. allocation
with tabs[6]:
    st.caption(t("Buổi 9 · Tháng 11/2026, dây chuyền mì gói bảo trì: nhu cầu vượt năng lực. So phương án bằng tiền.", "Session 9 · November 2026, the noodle line is under maintenance: demand exceeds capacity. Compare options in money."))
    d = ext("supply_scenario_2026_11").copy(); par = ext("supply_scenario_params").set_index("parameter").value
    NOTE_EN = {"Kênh truyền thống": "General trade", "Siêu thị (hợp đồng có phạt giao thiếu 5%)": "Modern trade (5% short-delivery penalty)", "Siêu thị – khuyến mãi đã in tờ rơi": "Modern trade – promotion already in the leaflet",
               "Siêu thị": "Modern trade", "Sản phẩm mới – đang phủ điểm bán": "New product – building distribution", "Sản phẩm mới": "New product"}
    d["note"] = d.note.map(lambda v: t(v, NOTE_EN.get(v, v))); d["margin"] = d.net_price_k - d.cost_k
    cap = float(par.regular_capacity + par.opening_stock_total); dem = float(d.unconstrained_demand.sum())
    c1, c2 = st.columns(2)
    ot = c1.slider(t("Tăng ca sử dụng (thùng)", "Overtime used (cartons)"), 0, int(par.overtime_capacity), 0, 100)
    rule = c2.radio(t("Quy tắc phân bổ", "Allocation rule"), ["fair", "prio", "manual"], horizontal=True,
                    format_func=lambda r: {"fair": t("Chia đều", "Fair share"), "prio": t("Ưu tiên cam kết, rồi theo lãi gộp", "Commitments first, then margin"), "manual": t("Tự nhập", "Manual")}[r])
    total = cap + ot
    if rule == "fair":
        alloc = np.floor(d.unconstrained_demand * min(1, total / dem))
    else:
        order = d.assign(k=d.priority_class.map({"A": 0, "B": 1})).sort_values(["k", "margin"], ascending=[True, False]).index; alloc = pd.Series(0.0, index=d.index); left = total
        for i in order: alloc[i] = min(d.unconstrained_demand[i], left); left -= alloc[i]
    view = pd.DataFrame({t("Mã", "SKU"): d.sku, t("Kênh", "Channel"): d.channel, t("Ghi chú", "Note"): d.note, t("Nhóm", "Class"): d.priority_class, t("Nhu cầu", "Demand"): d.unconstrained_demand, t("Phân bổ", "Allocation"): alloc.astype(int)})
    ac = t("Phân bổ", "Allocation")
    if rule == "manual":
        view = st.data_editor(view, hide_index=True, width="stretch", disabled=[c for c in view.columns if c != ac], key="alloc_ed")
    else:
        st.dataframe(view, hide_index=True, width="stretch")
    a = np.minimum(view[ac].astype(float).values, d.unconstrained_demand.values); short = d.unconstrained_demand.values - a
    gm = (a * d.margin.values).sum() / 1000; pen = (short * d.net_price_k.values * d.penalty_pct.values / 100).sum() / 1000; otc = ot * float(par.overtime_cost_k_per_carton) / 1000
    isA = (d.priority_class == "A").values
    m = st.columns(5)
    m[0].metric(t("Cung ứng / năng lực", "Supply / capacity"), f"{num(a.sum())} / {num(total)}", t("VƯỢT năng lực", "OVER capacity") if a.sum() > total + 0.5 else t("trong năng lực", "within capacity"), delta_color="inverse" if a.sum() > total + 0.5 else "off")
    m[1].metric("Fill rate", f"{a.sum() / dem:.1%}"); m[2].metric(t("Fill dòng có cam kết", "Fill, committed lines"), f"{a[isA].sum() / d.unconstrained_demand.values[isA].sum():.1%}")
    m[3].metric(t("Phạt + tăng ca (triệu đồng)", "Penalty + overtime (VND m)"), num(pen + otc, 1)); m[4].metric(t("Lãi gộp sau phạt, tăng ca", "Margin after penalty, overtime"), num(gm - pen - otc))
    note(t(f"Nhu cầu chưa giới hạn {num(dem)} thùng; năng lực thường cộng tồn đầu {num(cap)}; thiếu {num(dem - cap)} thùng. Hai quy tắc cho cùng fill rate nhưng khác lãi gộp và khác cam kết bị phá. "
           "Con số không cho thấy rủi ro mất chỗ trên kệ của kênh truyền thống: người trình phương án phải nói ra.",
           f"Unconstrained demand {num(dem)} cartons; regular capacity plus opening stock {num(cap)}; short by {num(dem - cap)}. Both rules give the same fill rate but different margin and different broken commitments. "
           "The numbers do not show the risk of losing shelf space in general trade: whoever presents the option must say it."))
