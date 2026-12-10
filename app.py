"""Karhutla EWS: pintu masuk. Jalankan: streamlit run app.py"""
import streamlit as st

st.set_page_config(page_title="Cek Asap Karhutla", page_icon="🔥", layout="wide")

from src.musik import pasang_musik  # noqa: E402
from src.ui import pasang_gaya  # noqa: E402
from halaman import cek_asap, peta_api, prakiraan, tentang  # noqa: E402

pasang_gaya()
pasang_musik()

hal = st.navigation([
    st.Page(cek_asap.halaman, title="Cek Asap", icon="🔥", default=True, url_path="cek-asap"),
    st.Page(peta_api.halaman, title="Peta Titik Api", icon="🗺️", url_path="peta"),
    st.Page(prakiraan.halaman, title="Prakiraan 30 Hari", icon="📈", url_path="prakiraan"),
    st.Page(tentang.halaman, title="Cara Kerja", icon="💡", url_path="tentang"),
])
hal.run()
