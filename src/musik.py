"""Pemutar musik latar di sidebar. Ganti assets/musik.mp3 untuk memakai lagu lain."""
from pathlib import Path

import streamlit as st

MUSIK = Path(__file__).resolve().parents[1] / "assets" / "musik.mp3"


def pasang_musik() -> None:
    if MUSIK.is_file():
        with st.sidebar:
            st.caption("Musik latar (tekan putar)")
            st.audio(str(MUSIK), format="audio/mpeg", loop=True)
