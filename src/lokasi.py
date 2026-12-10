"""Pemilih lokasi bersama: ketik nama tempat (kota, kabupaten, kecamatan, desa)."""
import requests
import streamlit as st

from src.data_live import cari_tempat


def pilih_lokasi(key: str, default: str, label: str):
    """Return (nama_tampil, lat, lon) atau None."""
    st.session_state.setdefault(key, default)
    st.text_input(label, key=key, placeholder="kota, kabupaten, kecamatan, atau desa")
    nama = st.session_state[key].strip()
    if not nama:
        return None
    try:
        tempat = cari_tempat(nama)
    except requests.RequestException:
        st.error("Pencarian tempat sedang bermasalah.")
        return None
    if not tempat:
        st.warning(f"'{nama}' tidak ditemukan.")
        return None
    t = tempat[0]
    if len(tempat) > 1:
        t = st.selectbox("Maksud kamu yang mana?", tempat, key=key + "_pilih",
                         format_func=lambda x: f"{x['name']}, {x.get('admin2') or x.get('admin1', '')}")
    wilayah = ", ".join(x for x in (t["name"], t.get("admin2"), t.get("admin1")) if x)
    return wilayah, float(t["latitude"]), float(t["longitude"])
