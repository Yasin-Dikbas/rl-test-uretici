"""Application entry point: ``streamlit run app.py``."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent / "src"))

from rltest.ui import pages  # noqa: E402

st.set_page_config(page_title="RL Test Üretici", page_icon=":material/science:", layout="wide")
navigation = st.navigation(
    [
        st.Page(pages.analysis_page, title="Kod analizi", icon=":material/code:", default=True),
        st.Page(pages.batch_page, title="Toplu test", icon=":material/dataset:", url_path="batch"),
        st.Page(pages.model_page, title="RL modeli", icon=":material/insights:", url_path="model"),
    ]
)
navigation.run()
