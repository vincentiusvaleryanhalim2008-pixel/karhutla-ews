"""Peta titik api se-Indonesia."""
import folium
import streamlit as st
from folium.plugins import HeatMap
from streamlit_folium import st_folium

from src.data_live import titik_api, umur_data_hari
from src.peta_dasar import peta_folium
from src.ui import hero


def halaman() -> None:
    hero("Di mana saja titik api saat ini?",
         "Peta titik panas yang terdeteksi satelit di seluruh Indonesia, 2 hari terakhir.")
    api, info = titik_api()
    umur = umur_data_hari(info)
    if api is None or api.empty:
        st.warning("Data titik api belum bisa diambil. Coba muat ulang beberapa saat lagi.")
        return
    if not info["live"] or (umur is not None and umur > 2):
        st.warning(f"Data satelit terbaru belum tersedia. Peta ini memakai data tersimpan tanggal "
                   f"**{info['tanggal']}**, jadi bukan kondisi hari ini.")

    c1, c2 = st.columns(2)
    c1.metric("Titik api terdeteksi", f"{len(api):,}".replace(",", "."))
    c2.metric("Tanggal data terbaru", info["tanggal"] or "-")

    m = peta_folium(location=(-2.5, 117.0), zoom_start=5)
    pakai = api.nlargest(6000, "frp") if "frp" in api else api.head(6000)
    HeatMap(pakai[["latitude", "longitude"]].values.tolist(), radius=11, blur=14, min_opacity=0.35).add_to(m)
    for r in api.nlargest(300, "frp").itertuples():
        folium.CircleMarker((r.latitude, r.longitude), radius=3, color="#b8230d", fill=True, fill_opacity=0.8,
                            tooltip=f"Titik api · intensitas panas {r.frp:.0f} MW").add_to(m)
    st_folium(m, height=560, use_container_width=True, returned_objects=[])
    st.caption("Warna makin pekat = makin banyak titik api berdekatan. Titik merah = 300 deteksi terpanas. "
               "Titik api adalah panas yang dilihat satelit, belum tentu kebakaran hutan (bisa juga pembakaran "
               "lahan terkendali atau industri). Satelit tidak bisa melihat menembus awan tebal.")
    st.markdown('<div class="info"><h4>Ingin tahu kondisi kotamu?</h4>'
                "<p>Buka halaman <b>Cek Asap</b> di menu kiri, lalu ketik nama kotamu.</p></div>",
                unsafe_allow_html=True)
