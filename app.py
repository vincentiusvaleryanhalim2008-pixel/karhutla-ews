"""Cek Asap: satu halaman, data langsung (FIRMS NOAA-20/21 + Open-Meteo)."""
import io
import math

import folium
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

from src import config as cfg
from src.geo_utils import bearing_deg, haversine_km, selisih_sudut, tujuan_km
from src.musik import pasang_musik
from src.peta_dasar import peta_folium

MATA_ANGIN = ["Utara", "Timur Laut", "Timur", "Tenggara", "Selatan", "Barat Daya", "Barat", "Barat Laut"]


def mata_angin(d: float) -> str:
    return MATA_ANGIN[int((d + 22.5) // 45) % 8]


@st.cache_data(ttl=86400, show_spinner=False)
def cari_tempat(nama: str) -> list:
    r = requests.get("https://geocoding-api.open-meteo.com/v1/search", timeout=20,
                     params={"name": nama, "count": 5, "language": "id", "countryCode": "ID"})
    r.raise_for_status()
    return r.json().get("results", [])


@st.cache_data(ttl=1800, show_spinner="Mengambil titik api terbaru...")
def titik_api() -> pd.DataFrame:
    """Gagal atau kosong se-Indonesia = galat (tidak di-cache, tidak dianggap aman)."""
    key = cfg.get_secret("FIRMS_MAP_KEY")
    if not key:
        raise RuntimeError("FIRMS_MAP_KEY belum diisi di Secrets.")
    area = ",".join(str(x) for x in cfg.BBOX_IDN)
    hasil = []
    for satelit in ("VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"):
        try:
            r = requests.get(f"{cfg.URL_FIRMS}/area/csv/{key}/{satelit}/{area}/2", timeout=60)
            if r.ok and r.text.startswith("latitude"):
                hasil.append(pd.read_csv(io.StringIO(r.text), dtype={"confidence": str}))
        except requests.RequestException:
            pass  # pesan galat memuat URL berkunci, jangan dicetak
    df = pd.concat(hasil) if hasil else pd.DataFrame()
    if df.empty:
        raise RuntimeError("Data titik api sedang tidak bisa diambil.")
    return df[df.confidence.str.lower() != "l"]


@st.cache_data(ttl=900, show_spinner=False)
def angin(lat: float, lon: float) -> list:
    """Angin saat ini di kisi 5x5 sekitar lokasi; indeks 12 = lokasi itu sendiri."""
    kisi = [(lat + i * 0.6, lon + j * 0.6) for i in range(-2, 3) for j in range(-2, 3)]
    r = requests.get(cfg.URL_OM_PRAKIRAAN, timeout=30, params={
        "latitude": ",".join(f"{a:.3f}" for a, _ in kisi),
        "longitude": ",".join(f"{b:.3f}" for _, b in kisi),
        "current": "wind_speed_10m,wind_direction_10m"})
    r.raise_for_status()
    return [(a, b, x["current"]["wind_direction_10m"], x["current"]["wind_speed_10m"])
            for (a, b), x in zip(kisi, r.json())]


def halaman() -> None:
    st.title("🔥 Cek Asap di Sekitarmu")
    nama = st.text_input("Ketik nama kota atau kabupaten", "Palangka Raya")
    try:
        tempat = cari_tempat(nama.strip())
    except requests.RequestException:
        st.error("Pencarian tempat sedang bermasalah. Coba lagi sebentar.")
        return
    if not tempat:
        st.warning("Tempat tidak ditemukan. Coba nama lain.")
        return
    t = st.selectbox("Pilih lokasi", tempat,
                     format_func=lambda x: f"{x['name']}, {x.get('admin1', '')}")
    lat, lon = t["latitude"], t["longitude"]

    try:
        w = angin(lat, lon)
    except (requests.RequestException, KeyError, TypeError):
        w = None
    try:
        api = titik_api()
    except RuntimeError as e:
        api = None
        st.info(f"⚪ Status belum bisa ditentukan. {e}")

    dekat = pd.DataFrame()
    if api is not None:
        a = api.copy()
        a["km"] = [haversine_km(lat, lon, y, x) for y, x in zip(a.latitude, a.longitude)]
        dekat = a[a.km <= 200].nsmallest(600, "km")
        kiriman = 0
        if w:
            asal = w[12][2]
            kiriman = sum(selisih_sudut(bearing_deg(lat, lon, y, x), asal) <= 30
                          for y, x in zip(dekat.latitude, dekat.longitude))
        n10, n25 = int((dekat.km <= 10).sum()), int((dekat.km <= 25).sum())
        if n10:
            st.error(f"🔴 **BAHAYA.** Ada {n10} titik api dalam 10 km. Kurangi aktivitas luar dan pakai masker.")
        elif n25 or kiriman:
            st.warning("🟡 **WASPADA.** Ada titik api di dekatmu atau di arah datangnya angin. Siapkan masker.")
        elif w:
            st.success("🟢 **RELATIF AMAN.** Tidak ada titik api dekat atau dari arah angin.")
        else:
            st.info("⚪ Tidak ada titik api dalam 25 km, tetapi data angin belum tersedia.")

    c1, c2, c3 = st.columns(3)
    c1.metric("Angin bertiup ke", mata_angin((w[12][2] + 180) % 360) if w else "-")
    c2.metric("Kecepatan angin", f"{w[12][3]:.0f} km/jam" if w else "-")
    c3.metric("Titik api terdekat",
              "-" if api is None else (f"{dekat.km.min():.0f} km" if len(dekat) else "> 200 km"))

    m = peta_folium(location=(lat, lon), zoom_start=8)
    folium.Marker((lat, lon), tooltip="Lokasimu").add_to(m)
    for km, warna in ((10, "#d33"), (25, "#e6a100")):
        folium.Circle((lat, lon), radius=km * 1000, color=warna, weight=2, fill=False).add_to(m)
    for r in dekat.itertuples():
        folium.CircleMarker((r.latitude, r.longitude), radius=4, color="#d7301f", fill=True,
                            fill_opacity=0.8, tooltip=f"Titik api, {r.km:.0f} km").add_to(m)
    for y, x, asal, v in w or []:
        ke = (asal + 180) % 360
        ikon = (f'<div style="font-size:20px;color:#1d5f8a;width:20px;text-align:center;'
                f'transform:rotate({ke - 90:.0f}deg)">➤</div>')
        folium.Marker((y, x), tooltip=f"Angin ke {mata_angin(ke)}, {v:.0f} km/jam",
                      icon=folium.DivIcon(html=ikon, icon_size=(20, 20), icon_anchor=(10, 10))).add_to(m)
    st_folium(m, height=520, use_container_width=True, returned_objects=[])
    st.caption("🔴 titik api (2 hari terakhir) · ➤ arah angin sekarang. "
               "Satelit bisa melewatkan api, jadi ikuti arahan BMKG/BPBD.")

    with st.expander("Tentang situs ini"):
        st.write("Proyek Humaniora Digital Kelompok 5. Cara melacak abu Anak Krakatau "
                 "(sumber, arah angin, wilayah) dipakai untuk membaca asap kebakaran hutan.")


st.set_page_config(page_title="Cek Asap", page_icon="🔥", layout="centered")
pasang_musik()
# st.navigation membuat folder pages/ lama tidak tampil lagi
st.navigation([st.Page(halaman, title="Cek Asap")]).run()
