"""CompactAI Streamlit entry point.

    python -m streamlit run frontend/app.py

``?replay=<run_id>`` opens Replay Mode directly (PDF §8.2 step 7).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # `streamlit run frontend/app.py` puts only frontend/ on sys.path
    sys.path.insert(0, str(ROOT))

import streamlit as st

from frontend.components.sidebar import sidebar
from frontend.navigation import SECTIONS, build_pages
from frontend.settings import ASSETS


def main() -> None:
    st.set_page_config(page_title="CompactAI", page_icon=str(ASSETS / "compactai_mark.svg"), layout="wide")
    pages = build_pages()
    st.session_state["cai_pages"] = pages
    navigation = st.navigation({section: [pages[k] for k in keys] for section, keys in SECTIONS.items()})
    replay_id = st.query_params.get("replay")
    if replay_id and navigation.url_path == pages["home"].url_path:
        # http://host/?replay=<run_id> opens Replay Mode (the default page itself is served at "/").
        st.switch_page(pages["replay"], query_params={"replay": replay_id})
    sidebar()
    navigation.run()


main()
