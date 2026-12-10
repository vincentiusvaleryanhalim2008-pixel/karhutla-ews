"""Karhutla EWS: pintu masuk. Jalankan: streamlit run app.py"""
import streamlit as st

st.set_page_config(page_title="Cek Asap Karhutla | Kelompok 5 Humaniora Digital UGM", page_icon="🔥",
                   layout="wide")

from src.musik import pasang_musik  # noqa: E402
from src.ui import footer_identitas, pasang_gaya, sidebar_identitas  # noqa: E402
from halaman import bandingkan, cek_asap, jam_terbaik, peta_api, prakiraan, tentang  # noqa: E402

pasang_gaya()
pasang_musik()

hal = st.navigation([
    st.Page(cek_asap.halaman, title="Cek Asap", icon="🔥", default=True, url_path="cek-asap"),
    st.Page(bandingkan.halaman, title="Bandingkan Kota", icon="⚖️", url_path="bandingkan"),
    st.Page(jam_terbaik.halaman, title="Jam Terbaik", icon="⏰", url_path="jam-terbaik"),
    st.Page(peta_api.halaman, title="Peta Titik Api", icon="🗺️", url_path="peta"),
    st.Page(prakiraan.halaman, title="Prakiraan 30 Hari", icon="📈", url_path="prakiraan"),
    st.Page(tentang.halaman, title="Cara Kerja & Tim", icon="💡", url_path="tentang"),
])
sidebar_identitas()
hal.run()
footer_identitas()
