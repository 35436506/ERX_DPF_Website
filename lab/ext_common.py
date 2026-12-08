"""Shared helpers for the bilingual extension pages (lab/ext_pages). These pages carry both languages inline
— t("tiếng Việt", "English") — so they are NOT processed by tools/build_lab.py. The language is read on every
call, because Streamlit keeps imported modules alive between sessions."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import lab_common as _vi  # noqa: E402
import lab_common_en as _en  # noqa: E402
from lab_common import BRAND, CAT, INK, MUTED  # noqa: E402,F401

EXT = HERE / "data_ext"


def lang() -> str:
    return st.session_state.get("lang", "vi")


def _lc():
    return _en if lang() == "en" else _vi


def t(vi: str, en: str) -> str:
    return en if lang() == "en" else vi


def page(*a, **k):
    return _lc().page(*a, **k)


def note(txt: str):
    return _lc().note(txt)


def fig_base(*a, **k):
    return _lc().fig_base(*a, **k)


def add_line(*a, **k):
    return _lc().add_line(*a, **k)


def num(x, d=0) -> str:
    s = f"{x:,.{d}f}"
    return s if lang() == "en" else s.replace(",", "X").replace(".", ",").replace("X", ".")


@st.cache_data(show_spinner=False)
def ext(name: str, dates: tuple = ()) -> pd.DataFrame:
    return pd.read_csv(EXT / f"{name}.csv", encoding="utf-8-sig", parse_dates=list(dates))
