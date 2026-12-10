"""Menampilkan peta interaktif hasil Colab (arsip, bukan data harian)."""
from pathlib import Path

import streamlit as st

from src.peta_dasar import ESRI, url_dasar

FOLDER = Path(__file__).resolve().parents[1] / "assets" / "peta"
PETA = {
    "Abu Anak Krakatau dan arah angin": (
        "abu_krakatau.html",
        "Sektor dan garis arah adalah rata-rata angin 10 m selama 8 hari: perkiraan kasar, "
        "bukan sebaran abu terukur. Angin harian dan angin di lapisan atas bisa berbeda, "
        "sehingga wilayah di luar sektor tetap bisa melaporkan abu."),
    "Titik panas karhutla": (
        "karhutla.html",
        "Titik panas adalah deteksi satelit, bukan kepastian kebakaran atau paparan asap."),
}


def tampilkan_peta(tinggi: int = 600) -> None:
    st.subheader("Peta interaktif")
    pilihan = st.radio("Pilih peta", list(PETA), horizontal=True)
    nama, catatan = PETA[pilihan]
    path = FOLDER / nama
    if not path.is_file():
        st.warning(f"File peta belum ada: assets/peta/{nama}")
        return
    html = path.read_text(encoding="utf-8")
    url, attr = url_dasar()
    if url != ESRI:  # pakai CARTO bila key tersedia; key tidak disimpan di repo
        html = html.replace(ESRI, url).replace("Tiles &copy; Esri", attr)
    if hasattr(st, "iframe"):
        st.iframe(html, height=tinggi)
    else:  # Streamlit lama
        import streamlit.components.v1 as components
        components.html(html, height=tinggi)
    st.caption(catatan + " Arahkan kursor atau klik objek untuk rincian; gunakan +/- untuk zoom.")
