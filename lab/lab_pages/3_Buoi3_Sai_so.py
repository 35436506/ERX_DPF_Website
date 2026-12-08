import numpy as np
import streamlit as st

from dpkit import baseline, metrics
import pandas as pd
import plotly.graph_objects as go

from lab_common import CAT, INK, add_line, fig_base, load_all, metric_table, note, page, pick_series, clean_series, shade_test

page(3, "Dự báo đầu tiên và đo sai số",
     "Ba phương pháp mốc (Naive, Seasonal Naive, MA) và sáu thước đo. Mọi mô hình ở các buổi sau phải thắng các mốc này trên dữ liệu TEST.")
c1, c2, c3 = st.columns([2, 1, 1])
with c1:
    key = pick_series(default="B01|GT")
with c2:
    n_test = st.slider("Số tháng test", 3, 12, 6)
with c3:
    n_ma = st.slider("MA: số tháng", 2, 12, 3)
y = clean_series(key)
tr, te = y.values[:-n_test], y.values[-n_test:]
fcs = {"Naive": baseline.naive(tr, n_test), "Seasonal Naive": baseline.seasonal_naive(tr, n_test, 12),
       f"MA({n_ma})": baseline.moving_average(tr, n_test, n_ma)}

f = fig_base(f"{key} — train {len(tr)} tháng, test {n_test} tháng", 400)
add_line(f, y.index, y.values, "Thực tế", INK)
for (nm, fc), colr in zip(fcs.items(), CAT):
    add_line(f, y.index[-n_test:], fc, nm, colr, mode="lines+markers")
shade_test(f, y.index, n_test)
st.plotly_chart(f, width="stretch")

rows = [{"Phương pháp": nm, **{k: v for k, v in metrics.summary(te, fc, tr).items()}} for nm, fc in fcs.items()]
st.dataframe(metric_table(rows), hide_index=True, width="stretch")
c1, c2 = st.columns(2)
with c1:
    note("<b>Mỗi thước đo trả lời một câu hỏi.</b> ME/Bias: lệch về một phía? · MAE: sai bao nhiêu đơn vị? · RMSE: phạt sai số lớn "
         "(dùng cho Safety Stock) · MAPE: sai bao nhiêu % (thiên lệch ở mã nhỏ) · WMAPE: % có trọng số sản lượng · MASE: tốt hơn Naive bao nhiêu (<1 là tốt hơn).")
with c2:
    note("<b>Bẫy MAPE:</b> chọn H02|GT hoặc K04|MT để xem MAPE 'nổ' vì có tháng thực tế rất nhỏ hoặc bằng 0. "
         "Không có 'MAPE chuẩn' cho mọi SKU — so với mốc Naive của chính SKU đó mới công bằng.")
with st.expander("Vì sao không chia train/test ngẫu nhiên?"):
    st.write("Chuỗi thời gian có thứ tự. Chia ngẫu nhiên cho mô hình 'nhìn thấy' tháng sau để dự báo tháng trước — kết quả đẹp giả. "
             "Luôn cắt theo thời gian: phần đầu để ước lượng, phần cuối giấu đi để chấm.")

with st.expander("Công thức sáu thước đo (e = thực tế − dự báo)"):
    st.latex(r"ME=\frac{1}{n}\sum e_t \qquad MAE=\frac{1}{n}\sum |e_t| \qquad RMSE=\sqrt{\frac{1}{n}\sum e_t^2}")
    st.latex(r"MAPE=\frac{100}{n}\sum \left|\frac{e_t}{A_t}\right| \qquad WMAPE=100\,\frac{\sum |e_t|}{\sum A_t} \qquad MASE=\frac{MAE}{MAE_{Naive,\,train}}")
    st.caption("Quy ước của khoá: e = thực tế − dự báo, nên ME âm nghĩa là dự báo đang CAO hơn thực tế.")

st.markdown("#### Sai số tốn bao nhiêu tiền?")
st.write("Thiếu một thùng mất lãi gộp; dư một thùng tốn tiền giữ hàng và rủi ro hết hạn. Hai chi phí này hiếm khi bằng nhau, "
         "nên dự báo có WMAPE thấp nhất chưa chắc là dự báo rẻ nhất.")
_m = load_all()["sku_master"].drop_duplicates("planning_item").set_index("planning_item")
_it = key.split("|")[0]
_price, _cost = (float(_m.loc[_it, "price_k"]), float(_m.loc[_it, "cost_k"])) if _it in _m.index else (100.0, 70.0)
c1, c2 = st.columns(2)
cu = c1.slider("Thiếu 1 thùng: mất lãi gộp (nghìn đ)", 0.0, float(max(_price, 50)), float(round(_price - _cost, 0)), 1.0)
co = c2.slider("Dư 1 thùng: giữ hàng, giảm giá, hết hạn (nghìn đ)", 0.0, float(max(_cost, 50)), float(round(_cost * 0.25, 0)), 1.0)
crow = []
for nm, fc in fcs.items():
    short = np.maximum(te - fc, 0).sum()
    over = np.maximum(fc - te, 0).sum()
    crow.append({"Phương pháp": nm, "WMAPE%": metrics.wmape(te, fc), "Thùng thiếu": short, "Thùng dư": over,
                 "Chi phí (triệu đ)": (short * cu + over * co) / 1000})
cdf = pd.DataFrame(crow)
fc_ = go.Figure(go.Bar(x=cdf["Phương pháp"], y=cdf["Chi phí (triệu đ)"], marker_color=CAT[:len(cdf)],
                        text=[f"{v:,.0f} tr" for v in cdf["Chi phí (triệu đ)"]], textposition="outside"))
fc_.update_layout(template="plotly_white", height=300, margin=dict(t=30, l=10, r=10, b=10), title="Chi phí sai số trên các tháng test")
c1, c2 = st.columns([1, 1.2])
c1.plotly_chart(fc_, width="stretch")
c2.dataframe(cdf.style.format({"WMAPE%": "{:.1f}", "Thùng thiếu": "{:,.0f}", "Thùng dư": "{:,.0f}", "Chi phí (triệu đ)": "{:,.1f}"}),
             hide_index=True, width="stretch")
best_acc, best_cost = cdf.loc[cdf["WMAPE%"].idxmin(), "Phương pháp"], cdf.loc[cdf["Chi phí (triệu đ)"].idxmin(), "Phương pháp"]
if best_acc != best_cost:
    note(f"Chính xác nhất là <b>{best_acc}</b>, nhưng rẻ nhất là <b>{best_cost}</b>: sai số của nó lệch về phía rẻ hơn. "
         "Đây là lý do Demand Planner báo cả Bias, không chỉ WMAPE.")
else:
    note(f"Ở mức chi phí này, <b>{best_acc}</b> vừa chính xác nhất vừa rẻ nhất. Thử kéo chi phí thiếu hàng lên cao: thứ tự có đổi không?")
