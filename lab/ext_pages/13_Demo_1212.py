"""Demo year-end 12/12 — ba câu hỏi, ba demo trực tiếp, rồi giới thiệu khóa.

Trang dành cho người trình bày: chữ to, mỗi màn một câu hỏi, khán giả đoán trước rồi mới lật đáp án.
Chạy riêng trên máy:   cd lab && streamlit run app.py   → chọn "Demo 12/12" ở cuối menu.
Mở thẳng trên web:     <link Railway>/lab/demo-1212
Số liệu: công ty mô phỏng Mekong Bloom Foods (lab/data, lab/data_ext), trừ vụ Masan được ghi nguồn.
"""
import io

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ext_common import BRAND, INK, MUTED, ext, fig_base, num, t

ORANGE, GREY, RED = "#D9720B", "#B9C2BC", "#D64545"

st.markdown("""<style>
.block-container{padding-top:1rem;max-width:1300px}
.q{font-size:2.3rem;line-height:1.2;font-weight:800;color:#1F2421;margin:.2rem 0 .6rem}
.q em{font-style:normal;color:#01AE42}
.kick{display:inline-block;background:#EAF7EF;color:#00703C;border-radius:14px;padding:3px 12px;font-size:.9rem;font-weight:700}
.big{background:#F4F7F5;border-radius:16px;padding:18px 20px;height:100%}
.big .l{color:#5F6661;font-size:1rem}
.big .v{font-size:2.6rem;font-weight:800;line-height:1.15;color:#1F2421}
.big .d{font-size:1.05rem;font-weight:700}
.big.good .v{color:#00703C} .big.bad .v{color:#D64545}
.ans{border-left:6px solid #01AE42;background:#EAF7EF;border-radius:0 14px 14px 0;padding:16px 20px;font-size:1.25rem;line-height:1.45;margin-top:.6rem}
.src{color:#76777B;font-size:.85rem;margin-top:.4rem}
div[data-testid="stTabs"] button p{font-size:1.05rem;font-weight:700}
.sess{background:#F4F7F5;border-radius:14px;padding:12px 14px;height:100%}
.sess b{color:#01AE42;font-size:1.3rem}
.sess div{font-weight:700;font-size:1rem;line-height:1.35;margin-top:2px}
</style>""", unsafe_allow_html=True)


def big(label, value, delta="", tone=""):
    color = {"good": "#00703C", "bad": RED}.get(tone, MUTED)
    st.markdown(f'<div class="big {tone}"><div class="l">{label}</div><div class="v">{value}</div>'
                f'<div class="d" style="color:{color}">{delta}</div></div>', unsafe_allow_html=True)


def pct(x, d=0, sign=False):
    s = num(x * 100, d) + "%"
    return ("+" + s if sign and x > 0 else s)


def question(kick, text):
    st.markdown(f'<span class="kick">{kick}</span><div class="q">{text}</div>', unsafe_allow_html=True)


def vote(key, options):
    st.radio(t("Khán giả đoán gì? (giơ tay, người trình bày bấm theo số đông)", "What does the audience think? (show of hands)"),
             options, horizontal=True, index=None, key=key)


tabs = st.tabs([t("① Doanh thu giảm: vì ai?", "① Revenue down: why?"), t("② Bán thêm 40% có lời?", "② 40% uplift, profitable?"),
                t("③ Thiếu hàng: cắt của ai?", "③ Short: who gets cut?"), t("④ Khóa học", "④ The course")])

# =====================================================================================================  ①
with tabs[0]:
    question(t("Câu hỏi 1 · 3 phút", "Question 1"),
             t("Doanh thu quý này giảm 15%.<br>Người tiêu dùng <em>mua ít đi</em>, hay nhà phân phối <em>nhập ít đi</em>?",
               "Revenue is down 15% this quarter.<br>Are consumers <em>buying less</em>, or distributors <em>stocking less</em>?"))
    vote("v1", [t("Người tiêu dùng mua ít đi", "Consumers buy less"), t("Nhà phân phối nhập ít đi", "Distributors stock less"), t("Không biết", "Not sure")])

    w = ext("weekly_sellin_sellout", ("week_start",))
    g = w[w.sku == "N01"].groupby("month").agg(so=("sell_out", "sum")).reset_index()
    so_month = float(round(g.so.tail(6).mean(), -2))
    st.markdown("---")
    c1, c2 = st.columns([1, 2])
    with c1:
        st.markdown(t("**Mì gói N01 · một tháng bình thường**", "**Noodles N01 · a normal month**"))
        so = st.number_input(t("Người tiêu dùng mua (thùng/tháng)", "Consumers buy (cartons/month)"), 1000, 500000, int(so_month), 1000)
        doh = st.slider(t("Nhà phân phối muốn giữ bao nhiêu ngày tồn kho cuối tháng?", "Days of stock distributors keep at month end"), 4, 20, 14,
                        help=t("Bắt đầu ở 14 ngày, kéo dần xuống 8.", "Start at 14, then drag to 8."))
        price = st.number_input(t("Giá bán thuần (nghìn đồng/thùng)", "Net price (k VND/carton)"), 10, 2000, 118, 1)
    open_stock = so / 30 * 14
    si = so + so / 30 * doh - open_stock
    chg = si / so - 1
    with c2:
        a, b = st.columns(2)
        with a:
            big(t("Người tiêu dùng mua", "Consumers buy"), f"{num(so)} " + t("thùng", "ctn"), t("không đổi", "unchanged"))
        with b:
            big(t("Công ty bán được (doanh thu)", "Company sells (revenue)"), f"{num(si)} " + t("thùng", "ctn"),
                f"{pct(chg, sign=True)} · {num((si - so) * price / 1000)} " + t("triệu đồng", "VND m"), "bad" if chg < -0.005 else ("good" if chg > 0.005 else ""))
        f = fig_base("", 260)
        f.add_trace(go.Bar(x=[t("Người tiêu dùng mua", "Consumers buy"), t("Công ty bán cho nhà phân phối", "Company sells to distributors")],
                           y=[so, si], marker_color=[BRAND, RED if chg < -0.005 else INK], text=[num(so), num(si)], textposition="outside"))
        f.update_layout(showlegend=False, yaxis=dict(range=[0, max(so, si) * 1.25]))
        st.plotly_chart(f, width="stretch")
    if st.toggle(t("Lật đáp án", "Reveal"), key="r1"):
        st.markdown(t(
            '<div class="ans"><b>Công ty bán cho nhà phân phối (sell-in) = người tiêu dùng mua (sell-out) + thay đổi tồn kho của kênh.</b><br>'
            'Nhà phân phối chỉ cần giảm vài ngày tồn kho là doanh thu công ty tụt hai con số, dù người mua không đổi. '
            'Quý 2/2025, doanh thu Masan Consumer giảm khoảng 15% khi nhà bán lẻ và nhà phân phối cắt tồn kho trước quy định thuế mới.</div>'
            '<div class="src">Nguồn vụ Masan: VnExpress, 2025. Số mì gói N01 là dữ liệu mô phỏng của khóa.</div>',
            '<div class="ans"><b>Company sales to distributors (sell-in) = consumer purchases (sell-out) + change in channel stock.</b><br>'
            'A few days less distributor stock cuts company revenue by double digits while consumers buy the same. '
            'In Q2 2025 Masan Consumer revenue fell about 15% as retailers and distributors cut stock ahead of new tax rules.</div>'
            '<div class="src">Masan: VnExpress, 2025. N01 figures are the course\'s simulated data.</div>'), unsafe_allow_html=True)
        wk = w[(w.sku == "N01")].groupby("week_start").agg(si=("sell_in", "sum"), so=("sell_out", "sum")).reset_index().tail(26)
        f = fig_base(t("Còn hằng tuần thì sao: N01, 26 tuần gần nhất", "And week by week: N01, last 26 weeks"), 300)
        f.add_trace(go.Bar(x=wk.week_start, y=wk.si, name=t("Công ty bán (sell-in)", "Company sells (sell-in)"), marker_color=GREY))
        f.add_trace(go.Scatter(x=wk.week_start, y=wk.so, name=t("Người tiêu dùng mua (sell-out)", "Consumers buy (sell-out)"), line=dict(color=BRAND, width=3)))
        st.plotly_chart(f, width="stretch")
        st.caption(t("Cột xám vọt lên ở tuần cuối mỗi tháng: Sales chạy doanh số. Đường xanh gần như phẳng. Buổi 1 và 2 của khóa học dạy cách đọc và làm sạch hai chuỗi số này.",
                     "Grey bars spike in the last week of each month: sales pushing volume. The green line stays flat. Sessions 1–2 teach how to read and clean both series."))

# =====================================================================================================  ②
with tabs[1]:
    question(t("Câu hỏi 2 · 9 phút", "Question 2"),
             t("Khuyến mãi giúp <em>bán thêm 40%</em>.<br>Công ty có lời không?", "A promotion lifts sales <em>by 40%</em>.<br>Does the company make money?"))
    vote("v2", [t("Có lời", "Yes"), t("Hòa", "Break even"), t("Lỗ", "Loss")])
    st.markdown("---")
    c = st.columns(4)
    base = c[0].number_input(t("Bán bình thường (thùng/tuần)", "Normal sales (cartons/week)"), 100, 100000, 1600, 100)
    weeks = c[1].slider(t("Số tuần khuyến mãi", "Promotion weeks"), 1, 8, 5)
    upl = c[2].slider(t("Bán thêm (%)", "Uplift (%)"), 0, 200, 40, 5) / 100
    depth = c[3].slider(t("Mức ưu đãi (% giá)", "Offer depth (% of price)"), 0, 60, 45, 5) / 100
    with st.expander(t("Giả định khác (mặc định theo bánh snack K01 trong khóa học)", "Other assumptions (default: snack K01 from the course)")):
        e = st.columns(5)
        share = e[0].slider(t("Công ty chịu (% ưu đãi)", "Company-funded share (%)"), 0, 100, 50, 10) / 100
        dip = e[1].slider(t("Tháng sau sụt (% phần bán thêm)", "Post-dip (% of uplift)"), 0, 60, 15, 5) / 100
        can = e[2].slider(t("Ăn lạm mã khác (% phần bán thêm)", "Cannibalisation (% of uplift)"), 0, 60, 20, 5) / 100
        price = e[3].number_input(t("Giá (nghìn/thùng)", "Price (k/carton)"), 10, 5000, 280, 10, key="p2")
        cost = e[4].number_input(t("Giá vốn (nghìn/thùng)", "Cost (k/carton)"), 5, 5000, 180, 10)
        cm = 126
    pp = price * (1 - depth * share)
    gross = base * upl * weeks
    gm0 = base * weeks * (price - cost) / 1000
    gm1 = (base * (1 + upl) * weeks * (pp - cost) - gross * dip * (price - cost) - gross * can * cm) / 1000
    inc = gm1 - gm0
    slope = (pp - cost) - dip * (price - cost) - can * cm
    need = (price - pp) / slope if slope > 0 else np.inf
    a, b, cc = st.columns(3)
    with a:
        big(t("Bán thêm", "Extra volume"), f"+{num(gross)} " + t("thùng", "ctn"), "+" + pct(upl), "good")
    with b:
        big(t("Lãi gộp tăng thêm", "Incremental gross margin"), f"{num(inc)} " + t("triệu", "m"), t("so với không chạy", "vs no promotion"), "good" if inc >= 0 else "bad")
    with cc:
        big(t("Phải bán thêm bao nhiêu mới hòa vốn", "Uplift needed to break even"),
            t("Không có mức nào", "None") if not np.isfinite(need) else pct(need),
            t("vì giảm giá áp lên cả lượng bán bình thường", "because the discount hits baseline volume too") if not np.isfinite(need) or need > upl else t("đã vượt điểm hòa vốn", "above break-even"),
            "bad" if not np.isfinite(need) or need > upl else "good")
    if st.toggle(t("Lật đáp án", "Reveal"), key="r2"):
        f = go.Figure(go.Waterfall(
            x=[t("Không chạy", "No promo"), t("Giảm giá trên lượng bình thường", "Discount on baseline"), t("Lãi từ phần bán thêm", "Margin on extra"),
               t("Tháng sau sụt", "Post-dip"), t("Ăn lạm mã khác", "Cannibalisation"), t("Có chạy", "With promo")],
            measure=["absolute", "relative", "relative", "relative", "relative", "total"],
            y=[gm0, -base * weeks * (price - pp) / 1000, gross * (pp - cost) / 1000, -gross * dip * (price - cost) / 1000, -gross * can * cm / 1000, 0],
            connector=dict(line=dict(color=GREY)), increasing=dict(marker=dict(color=BRAND)), decreasing=dict(marker=dict(color=RED)),
            totals=dict(marker=dict(color=INK)), textposition="outside",
            text=[num(v) for v in (gm0, -base * weeks * (price - pp) / 1000, gross * (pp - cost) / 1000, -gross * dip * (price - cost) / 1000, -gross * can * cm / 1000, gm1)]))
        f.update_layout(template="plotly_white", height=360, margin=dict(l=10, r=10, t=40, b=10), showlegend=False,
                        title=t("Lãi gộp đi đâu (triệu đồng)", "Where the margin goes (VND m)"), font=dict(family="Be Vietnam Pro, Arial"))
        st.plotly_chart(f, width="stretch")
        st.markdown(t(
            '<div class="ans"><b>Bán thêm chưa chắc là lời.</b> Mức giảm giá áp lên <b>cả lượng hàng vẫn bán được ở giá thường</b>, '
            'tháng sau bán sụt vì người mua đã trữ, và mã cùng kệ bán chậm lại. Thử kéo mức ưu đãi xuống 20%: điểm hòa vốn hiện ra.<br>'
            'Buổi 6 của khóa: tách từng phần của một đợt khuyến mãi và mang con số này vào cuộc họp với Marketing.</div>',
            '<div class="ans"><b>Selling more is not the same as earning more.</b> The discount applies to <b>volume that would have sold at full price</b>, '
            'next month dips because shoppers stocked up, and neighbouring SKUs slow down. Drag the depth down to 20%: a break-even appears.<br>'
            'Session 6 splits a promotion into these parts and takes the number to the Marketing meeting.</div>'), unsafe_allow_html=True)

# =====================================================================================================  ③
with tabs[2]:
    question(t("Câu hỏi 3 · 9 phút", "Question 3"),
             t("Tháng 11, dây chuyền mì bảo trì 6 ngày, <em>thiếu 14% hàng</em>.<br>Chia đều cho mọi kênh, hay ưu tiên khách có cam kết?",
               "November: the noodle line is down 6 days, <em>14% short</em>.<br>Cut everyone equally, or protect committed customers?"))
    vote("v3", [t("Chia đều cho công bằng", "Cut equally"), t("Ưu tiên cam kết", "Protect commitments"), t("Tăng ca", "Overtime")])
    st.markdown("---")
    d = ext("supply_scenario_2026_11").copy(); par = ext("supply_scenario_params").set_index("parameter").value
    NOTE_EN = {"Kênh truyền thống": "General trade", "Siêu thị (hợp đồng có phạt giao thiếu 5%)": "Modern trade (5% penalty)",
               "Siêu thị – khuyến mãi đã in tờ rơi": "Modern trade – promo in leaflet", "Siêu thị": "Modern trade",
               "Sản phẩm mới – đang phủ điểm bán": "New product – building distribution", "Sản phẩm mới": "New product"}
    d["margin"] = d.net_price_k - d.cost_k
    cap = float(par.regular_capacity + par.opening_stock_total); dem = float(d.unconstrained_demand.sum()); otmax = float(par.overtime_capacity)

    def alloc(rule, total):
        if rule == "fair":
            return (d.unconstrained_demand * min(1, total / dem)).round()
        order = d.assign(k=d.priority_class.map({"A": 0, "B": 1})).sort_values(["k", "margin"], ascending=[True, False]).index
        s = pd.Series(0.0, index=d.index); left = total
        for i in order:
            s[i] = min(d.unconstrained_demand[i], left); left -= s[i]
        return s

    def score(a, ot):
        short = d.unconstrained_demand - a
        gm = (a * d.margin).sum() / 1000; pen = (short * d.net_price_k * d.penalty_pct / 100).sum() / 1000; otc = ot * float(par.overtime_cost_k_per_carton) / 1000
        A = d.priority_class == "A"
        return dict(fill=a.sum() / dem, fillA=a[A].sum() / d.unconstrained_demand[A].sum(), pen=pen, otc=otc, net=gm - pen - otc)

    opts = {t("Chia đều", "Cut equally"): ("fair", 0.0), t("Ưu tiên cam kết", "Protect commitments"): ("prio", 0.0), t("Tăng ca + ưu tiên", "Overtime + commitments"): ("prio", otmax)}
    pick = st.radio(t("Chọn phương án", "Choose an option"), list(opts), horizontal=True, key="pick3")
    rule, ot = opts[pick]
    a = alloc(rule, cap + ot); s = score(a, ot)
    k = st.columns(4)
    with k[0]:
        big(t("Giao đủ (fill rate)", "Fill rate"), pct(s["fill"], 1), t(f"nhu cầu {num(dem)} thùng", f"demand {num(dem)} ctn"))
    with k[1]:
        big(t("Khách có cam kết", "Committed customers"), pct(s["fillA"]), t("siêu thị có phạt, khuyến mãi đã in, sản phẩm mới", "penalties, printed promo, new product"),
            "good" if s["fillA"] > 0.99 else "bad")
    with k[2]:
        big(t("Phạt + tăng ca", "Penalty + overtime"), f"{num(s['pen'] + s['otc'])} " + t("triệu", "m"), "")
    with k[3]:
        big(t("Lãi gộp còn lại", "Margin left"), f"{num(s['net'])} " + t("triệu", "m"), "")
    view = pd.DataFrame({t("Mã", "SKU"): d.sku, t("Kênh", "Channel"): d.channel, t("Ghi chú", "Note"): d.note.map(lambda v: t(v, NOTE_EN.get(v, v))),
                         t("Nhu cầu", "Demand"): d.unconstrained_demand, t("Được giao", "Allocated"): a.astype(int),
                         t("Tỷ lệ", "Share"): (a / d.unconstrained_demand).map(pct)})
    st.dataframe(view, hide_index=True, width="stretch")
    if st.toggle(t("Lật đáp án", "Reveal"), key="r3"):
        res = {n: score(alloc(r, cap + o), o) for n, (r, o) in opts.items()}
        f = fig_base(t("Lãi gộp sau phạt và tăng ca (triệu đồng)", "Margin after penalty and overtime (VND m)"), 300)
        f.add_trace(go.Bar(x=list(res), y=[v["net"] for v in res.values()], marker_color=[GREY, BRAND, INK],
                           text=[f"{num(v['net'])}<br>fill {pct(v['fill'], 1)}" for v in res.values()], textposition="outside"))
        lo = min(v["net"] for v in res.values())
        f.update_layout(showlegend=False, yaxis=dict(range=[lo * 0.9, max(v["net"] for v in res.values()) * 1.04]))
        st.plotly_chart(f, width="stretch")
        st.caption(t("Trục dọc không bắt đầu từ 0 để thấy rõ phần chênh.", "The vertical axis does not start at 0, to show the gap."))
        n = list(res.values())
        st.markdown(t(
            f'<div class="ans"><b>"Chia đều" nghe công bằng nhưng đắt nhất.</b> Hai phương án đầu giao đủ cùng {pct(n[0]["fill"], 1)}, '
            f'nhưng lãi gộp chênh {num(n[1]["net"] - n[0]["net"])} triệu, vì chia đều làm vỡ hợp đồng có phạt, đợt khuyến mãi đã in tờ rơi và sản phẩm mới. '
            f'Tăng ca thêm {num(otmax)} thùng mang về thêm {num(n[2]["net"] - n[1]["net"])} triệu.<br>'
            'Buổi 9 của khóa: dựng phương án, quy ra tiền và trình một trang trong cuộc họp S&amp;OP.</div>',
            f'<div class="ans"><b>"Cut equally" sounds fair and costs the most.</b> The first two options have the same {pct(n[0]["fill"], 1)} fill rate, '
            f'yet margin differs by {num(n[1]["net"] - n[0]["net"])}m, because equal cuts break penalty contracts, a printed promotion and a new launch. '
            f'Overtime of {num(otmax)} cartons adds {num(n[2]["net"] - n[1]["net"])}m more.<br>'
            'Session 9: build options, put money on them, present one page at S&amp;OP.</div>'), unsafe_allow_html=True)

# =====================================================================================================  ④
with tabs[3]:
    question(t("Science of Demand Planning", "Science of Demand Planning"),
             t("10 buổi, 10 câu hỏi như vừa rồi.", "10 sessions, 10 questions like these."))
    Q = [t("Bạn dự báo người mua, hay dự báo nhà phân phối?", "Forecasting shoppers, or distributors?"),
         t("Tháng thiếu hàng, nhu cầu thật là bao nhiêu?", "What was real demand in a stock-out month?"),
         t("MAPE 20% là tốt hay xấu?", "Is 20% MAPE good or bad?"),
         t("Sai số đẹp, sao nhà máy vẫn thiếu bao bì?", "Good accuracy, still short of packaging?"),
         t("Tết sớm 11 ngày, tháng 1 gấp đôi?", "Tết 11 days earlier: January doubles?"),
         t("Bán thêm 40% mà vẫn lỗ?", "40% uplift and still losing money?"),
         t("Sản phẩm mới bán tốt 4 tuần, có thật tốt?", "New product strong for 4 weeks: really?"),
         t("Sales chỉnh số có làm dự báo tốt hơn?", "Do Sales overrides help?"),
         t("Thiếu 14% công suất, cắt của ai?", "14% short: who gets cut?"),
         t("Bạn trình gì trước hội đồng S&OP?", "What do you present at S&OP?")]
    for row in (Q[:5], Q[5:]):
        cols = st.columns(5)
        for i, (c_, q) in enumerate(zip(cols, row)):
            c_.markdown(f'<div class="sess"><b>{Q.index(q) + 1}</b><div>{q}</div></div>', unsafe_allow_html=True)
        st.write("")
    l, r = st.columns([3, 2])
    with l:
        st.markdown(t(
            "- **Tháng 3/2027**, 10 buổi × 3 giờ trực tuyến, mỗi tuần 1 buổi vào cuối tuần\n"
            "- Excel, Forecasting Lab, 4 tình huống liên phòng ban, 6 trò chơi mô phỏng\n"
            "- Không cần biết Python; ai biết Python dùng thêm code mỗi buổi\n"
            "- **Giá ra mắt 5.900.000 đ** (niêm yết 7.900.000 đ) khi đăng ký đến 31/01/2027\n"
            "- Giảng viên: **Thư Nguyễn**",
            "- **March 2027**, 10 sessions × 3 hours online, one weekend session per week\n"
            "- Excel, Forecasting Lab, 4 cross-functional cases, 6 simulation games\n"
            "- No Python needed; Python users get extra code each session\n"
            "- **Launch price 5,900,000 VND** (list 7,900,000) until 31 Jan 2027\n"
            "- Instructor: **Thư Nguyễn**"))
    with r:
        link = st.text_input(t("Link đăng ký (dán vào để tạo mã QR)", "Registration link (paste to make a QR code)"), "")
        if link.strip():
            try:
                import segno
                buf = io.BytesIO(); segno.make(link.strip(), error="m").save(buf, kind="png", scale=10, border=2)
                st.image(buf.getvalue(), width=260)
            except ImportError:
                st.info(t("Cài thêm thư viện segno để tạo mã QR: pip install segno", "Install segno for QR codes: pip install segno"))
