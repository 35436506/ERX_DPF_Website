"""Dùng chung cho mọi trang của Forecasting Lab: dữ liệu (cache), giao diện, biểu đồ."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from dpkit_en import data as dpdata  # noqa: E402

DATA_DIR = HERE / "data"
INK, MUTED, GRID, BRAND = "#1F2421", "#76777B", "#E6E8E6", "#01AE42"
CAT = ["#008A3A", "#2563C9", "#D9720B", "#8E44AD", "#C2185B"]
TEST_MONTHS = 6

AI_PROMPTS = {
    1: ("Explain the difference between demand, forecast, plan and target, with examples from [your industry].",
        "compare with the 4 definitions on the Session 1 slides; AI often mixes up 'forecast' and 'target'."),
    2: ("Write an Excel formula that flags values outside Q1 − 1.5×IQR to Q3 + 1.5×IQR for column C.",
        "run the formula on 5 rows with known answers and compare with k = 1.5 on this page."),
    3: ("The same portfolio shows MAPE 25% and WMAPE 12%. Explain the gap and which number to report to my manager.",
        "recompute both metrics for the selected series on this page; a correct answer must mention low-volume items."),
    4: ("Write a recursive Simple Exponential Smoothing formula for Excel with α in cell B1, and explain what a large α means.",
        "enter this page's optimal α in the Excel file; the test forecast must match the Lab within ±0.2 percentage points."),
    5: ("List the Lunar New Year (Tết) dates from 2020 to 2028 and the month in which the 3-week pre-Tết shopping window falls.",
        "check against the official lunar calendar and the tet_pre_share column in the data; AI often gets Tết dates wrong."),
    6: ("Read this regression coefficient table [paste table] and write 3 sentences for Marketing without statistical jargon.",
        "each sentence must match one coefficient and p-value in the table on the 'Coefficients & fit' tab."),
    7: ("My software reports the best-fit model is [model name]. List 5 questions I should ask before trusting the result.",
        "re-score with out-of-sample error on the 'Best fit in vs out of sample' and 'Machine learning vs statistics' tabs."),
    8: ("From these meeting notes [paste notes], write Demand Review minutes with: agreed numbers, assumptions, owners, risks.",
        "every number in the minutes must exist in the FVA table or the assumption log; AI must not add new numbers."),
    9: ("Explain to the CFO why raising the service level from 95% to 99% grows inventory capital faster, with a numeric example.",
        "recompute the example with NORM.S.INV or the 'Safety Stock & ROP' tab on this page."),
    10: ("Shorten this S&OP report [paste report] into 5 bullet points for the leadership team, keeping every number unchanged.",
         "compare every number in the 5 bullets with the original report."),
}

SESSIONS = {
    1: "Why forecast & the forecasting hierarchy",
    2: "Understanding and cleaning data",
    3: "First forecast & measuring error",
    4: "Exponential Smoothing & rolling forecasts",
    5: "Seasonality & the Tết effect",
    6: "Regression, price & promotions",
    7: "Choosing models by portfolio",
    8: "Demand Review & FVA",
    9: "Inventory, early warning & S&OP",
    10: "Capstone workbench",
}


def page(session: int | None, title: str, intro: str = ""):
    st.markdown(
        """<style>
        .block-container{padding-top:1.4rem;max-width:1250px}
        h1,h2,h3{color:#1F2421}
        .erx-tag{display:inline-block;background:#EAF7EF;color:#00703C;border-radius:14px;padding:2px 10px;font-size:0.8rem;font-weight:600}
        .erx-note{background:#F2F7F3;border-left:0;border-radius:8px;padding:10px 14px;color:#1F2421;font-size:0.92rem}
        div[data-testid="stMetricValue"]{color:#1F2421}
        </style>""", unsafe_allow_html=True)
    with st.sidebar:
        logo = HERE / "assets" / "ERX_Logo_color.png"
        if logo.exists():
            st.image(str(logo), width=150)
        st.caption("Science of Demand Planning · Forecasting Lab")
        st.caption("Data: Mekong Bloom Foods (a fictional company)")
        st.caption("Instructor: Thư Nguyễn · info@erx.vn")
    tag = f"Session {session} · " if session else ""
    st.markdown(f'<span class="erx-tag">{tag}ERX Forecasting Lab</span>', unsafe_allow_html=True)
    st.title(title)
    if intro:
        st.markdown(f'<div class="erx-note">{intro}</div>', unsafe_allow_html=True)
        st.write("")
    if session in AI_PROMPTS:
        prompt, check = AI_PROMPTS[session]
        with st.expander("🤖 AI prompt of the session — and how to check it"):
            st.code(prompt, language=None, wrap_lines=True)
            st.markdown(f"**How to check:** {check}")
            st.caption("Rule: never paste real, non-anonymised company data into public AI tools. "
                       "Every number AI gives must be reproducible in Excel or on the Lab.")


@st.cache_data(show_spinner=False)
def load_all() -> dict[str, pd.DataFrame]:
    return dpdata.load(DATA_DIR)


def series_keys(include_discontinued: bool = False) -> list[str]:
    dc = load_all()["demand_clean"]
    keys = (dc["item"] + "|" + dc["channel"]).drop_duplicates().tolist()
    return [k for k in keys if include_discontinued or not k.startswith("N06")]


def label(key: str) -> str:
    m = load_all()["sku_master"].drop_duplicates("planning_item").set_index("planning_item")
    it, ch = key.split("|")
    name = m.loc[it, "name"].replace(" (PET bottle – old code)", "") if it in m.index else it
    return f"{it} · {name} · {ch}"


def clean_series(key: str, col: str = "demand") -> pd.Series:
    dc = load_all()["demand_clean"]
    it, ch = key.split("|")
    s = dc[(dc["item"] == it) & (dc["channel"] == ch)].set_index("month")[col].dropna()
    s.index = pd.PeriodIndex(s.index, freq="M")
    return s


def raw_series(key: str, col: str = "shipments") -> pd.Series:
    D = load_all()
    it, ch = key.split("|")
    return dpdata.series(D["sales_history"], it, ch, col, D["sku_master"])


def pick_series(label_txt="Choose an SKU × channel series", default="N01|GT", key=None, options=None) -> str:
    opts = options or series_keys()
    idx = opts.index(default) if default in opts else 0
    return st.selectbox(label_txt, opts, index=idx, format_func=label, key=key)


def fig_base(title: str = "", height: int = 380, ytitle: str = "") -> go.Figure:
    f = go.Figure()
    f.update_layout(template="plotly_white", height=height, title=dict(text=title, font=dict(size=15, color=INK)),
                    margin=dict(l=10, r=10, t=50, b=10), hovermode="x unified",
                    legend=dict(orientation="h", y=-0.18, font=dict(color=MUTED)),
                    font=dict(family="Be Vietnam Pro, Arial, sans-serif", color=INK),
                    yaxis=dict(title=ytitle, gridcolor=GRID, zeroline=False), xaxis=dict(gridcolor=GRID))
    return f


def add_line(f, x, y, name, color=INK, dash=None, width=2, mode="lines"):
    xs = list(x)
    if xs and not isinstance(xs[0], (int, float, np.integer, np.floating)):
        xs = [str(v) for v in xs]
    f.add_trace(go.Scatter(x=xs, y=y, name=name, mode=mode,
                           line=dict(color=color, width=width, dash=dash), marker=dict(size=7)))
    return f


def shade_test(f, x_all, n_test=TEST_MONTHS, label_txt="Test"):
    xs = [str(v) for v in x_all]
    f.add_vrect(x0=xs[-n_test], x1=xs[-1], fillcolor="#EAF7EF", opacity=0.7, line_width=0,
                annotation_text=label_txt, annotation_position="top left", annotation_font_color=MUTED)
    return f


def metric_table(rows: list[dict], extra_fmt: dict | None = None) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    fmt = {c: "{:.1f}" for c in df.columns if c.endswith("%")}
    fmt.update({c: "{:,.0f}" for c in ("ME", "MAE", "RMSE") if c in df.columns})
    fmt.update({"MASE": "{:.2f}"} if "MASE" in df.columns else {})
    fmt.update(extra_fmt or {})
    return df.style.format(fmt, na_rep="–")


def note(txt: str):
    st.markdown(f'<div class="erx-note">{txt}</div>', unsafe_allow_html=True)


def months_str(idx) -> list[str]:
    return [str(v) for v in idx]


def fmt_num(x, d=0):
    try:
        return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return str(x)


def np_float(x):
    return float(np.asarray(x, dtype=float))


# ---------------------------------------------------------------- English edition
# (appended by tools/build_lab.py) — translate Vietnamese values in the case data at load time
import json as _json  # noqa: E402

_DATA_EN = _json.loads((HERE / "i18n_data_en.json").read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def load_all() -> dict[str, pd.DataFrame]:  # noqa: F811
    out = {}
    for k, df in dpdata.load(DATA_DIR).items():
        df = df.copy()
        for c in df.columns:
            if not pd.api.types.is_numeric_dtype(df[c]):
                df[c] = df[c].map(lambda v: _DATA_EN.get(v, v) if isinstance(v, str) else v)
        out[k] = df
    return out


def fmt_num(x, d=0):  # noqa: F811
    try:
        return f"{x:,.{d}f}"
    except (TypeError, ValueError):
        return str(x)
