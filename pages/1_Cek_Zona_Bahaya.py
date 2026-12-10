# -*- coding: utf-8 -*-
"""Halaman 1: Cek Zona Bahaya.

Tahap 1-2 (titik panas + arah angin) -> skor Hulu dan Hilir TERPISAH.
Tahap 4 (PM2.5/AQI) dipanggil live hanya saat pengguna mencari lokasi.
Tahap 3 & 5: estimasi model / panduan umum, bukan pengukuran.
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import folium
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from streamlit_folium import st_folium

from src import config as cfg
from src.peta_dasar import peta_folium  # noqa: E402
from src import data_loader as dl
from src import geo_utils as gu
from src import spatial_risk as sr

st.set_page_config(page_title="Cek Zona Bahaya", page_icon="🌫️", layout="wide")
dl.inject_css()

TIDAK_ADA = "tidak ada data"
LABEL_STATUS = {
    "ok": "Data lengkap",
    "sebagian": "Data sebagian (batas bawah)",
    "tanpa_data": "Tidak ada data",
}
KELAS_BADGE = {
    "Aman": "aman", "Waspada": "waspada", "Siaga": "siaga", "Berbahaya": "berbahaya",
}
PANDUAN = {
    "Aman": "Tidak ada sinyal kuat dari titik panas dan arah angin saat ini. Aktivitas normal; tetap pantau kualitas udara setempat.",
    "Waspada": "Ada sinyal awal. Pantau kualitas udara, kurangi aktivitas fisik berat di luar ruangan bila udara terasa berasap, dan siapkan masker.",
    "Siaga": "Sinyal cukup kuat. Batasi aktivitas luar ruangan, tutup jendela saat berasap, gunakan masker N95/KN95 bila perlu keluar, dan perhatikan kelompok rentan (anak, lansia, ibu hamil, penderita asma/penyakit jantung-paru).",
    "Berbahaya": "Sinyal sangat kuat. Hindari aktivitas luar ruangan, tetap di dalam ruangan dengan udara bersih bila memungkinkan, gunakan masker N95/KN95 bila terpaksa keluar, dan ikuti arahan otoritas setempat. Cari pertolongan medis bila ada sesak napas atau gejala berat.",
    "Tidak ada data": "Data tidak cukup untuk menilai. Jangan anggap aman; rujuk informasi resmi dan kondisi udara setempat.",
}
BATAS_AQI = [
    (50, "Baik"), (100, "Sedang"), (150, "Tidak sehat bagi kelompok sensitif"),
    (200, "Tidak sehat"), (300, "Sangat tidak sehat"), (10**9, "Berbahaya"),
]


# ----------------------------------------------------------------- util
def _f(x, d=2):
    try:
        if x is None or pd.isna(x):
            return TIDAK_ADA
        return f"{float(x):.{d}f}"
    except Exception:
        return TIDAK_ADA


def _ambil(d, k):
    """Ambil nilai dari dict dengan kunci int atau str."""
    if not isinstance(d, dict):
        return None
    for kk in (k, str(k)):
        if kk in d:
            return d[kk]
    return None


def _badge_html(teks):
    kelas = KELAS_BADGE.get(teks, "tanpa-data")
    return f'<span class="badge {kelas}">{teks}</span>'


def _skor_teks(blok):
    if not blok:
        return TIDAK_ADA
    s = blok.get("skor")
    if s is None or pd.isna(s):
        return TIDAK_ADA
    t = f"{float(s):.0f} / 100"
    if blok.get("status") == "sebagian":
        t = f"≥ {t} (batas bawah)"
    return t


def _kategori_aqi(aqi):
    if aqi is None or pd.isna(aqi):
        return TIDAK_ADA
    for batas, nama in BATAS_AQI:
        if aqi <= batas:
            return nama
    return TIDAK_ADA


def _catatan(daftar):
    for c in daftar or []:
        st.caption(f"• {c}")


# ------------------------------------------------------------- pencarian
@st.cache_data(ttl=86400, show_spinner=False)
def _geocode(q):
    url = cfg.URL_NOMINATIM
    if "search" not in url:
        url = url.rstrip("/") + "/search"
    r = requests.get(
        url,
        params={"q": q, "format": "json", "limit": 5, "countrycodes": "id"},
        headers={"User-Agent": cfg.user_agent_nominatim()},
        timeout=10,
    )
    r.raise_for_status()
    minlon, minlat, maxlon, maxlat = cfg.BBOX_IDN
    hasil = []
    for it in r.json():
        try:
            la, lo = float(it["lat"]), float(it["lon"])
        except Exception:
            continue
        if minlat <= la <= maxlat and minlon <= lo <= maxlon:
            hasil.append({"label": it.get("display_name", f"{la:.4f}, {lo:.4f}"),
                          "lat": la, "lon": lo})
    return hasil


def _cari_nominatim(q):
    """Maks 1 permintaan/detik; hanya dipanggil saat tombol ditekan."""
    jeda = time.time() - st.session_state.get("_nom_t", 0.0)
    if jeda < 1.1:
        time.sleep(1.1 - jeda)
    try:
        out = _geocode(q)
    except Exception:
        st.session_state["_nom_t"] = time.time()
        return None
    st.session_state["_nom_t"] = time.time()
    return out


@st.cache_data(ttl=600, show_spinner=False)
def _udara_live(lat, lon):
    try:
        from scripts.update_data import ambil_kualitas_udara
        return ambil_kualitas_udara(lat, lon)
    except Exception:
        return None


# ---------------------------------------------------------------- peta
def _kerucut(lat, lon, menuju, setengah, km, n=24):
    pts = [(lat, lon)]
    for i in range(n + 1):
        b = (menuju - setengah + 2 * setengah * i / n) % 360
        pts.append(gu.tujuan_km(lat, lon, b, km))
    return pts


def _penanda_klaster(m, daftar, maks=60):
    for k in (daftar or [])[:maks]:
        try:
            aktif = bool(k.get("aktif", True))
            folium.CircleMarker(
                (k["latitude"], k["longitude"]), radius=5,
                color="#B23A2B" if aktif else "#888888", fill=True, fill_opacity=0.7,
                tooltip=f"Klaster {k.get('klaster')}: {k.get('n_titik')} titik, "
                        f"{_f(k.get('jarak_km'), 0)} km, {'aktif' if aktif else 'tidak aktif'}",
            ).add_to(m)
        except Exception:
            continue


def _peta_hulu(lat, lon, daftar):
    m = peta_folium(location=(lat, lon), zoom_start=9)
    folium.Marker((lat, lon), tooltip="Lokasi Anda").add_to(m)
    for km in cfg.RADIUS_HULU_KM:
        folium.Circle((lat, lon), radius=km * 1000, color="#2B5F75", weight=2,
                      fill=False, tooltip=f"Cincin {km} km").add_to(m)
    _penanda_klaster(m, daftar)
    return m


def _peta_hilir(lat, lon, angin, daftar):
    m = peta_folium(location=(lat, lon), zoom_start=6)
    folium.Marker((lat, lon), tooltip="Lokasi Anda").add_to(m)
    menuju = (angin or {}).get("arah_menuju")
    if menuju is not None and not pd.isna(menuju):
        setengah = float(cfg.SEKTOR_SETENGAH_LEBAR_DERAJAT[-1])
        pts = _kerucut(lat, lon, float(menuju), setengah, 300.0)
        folium.Polygon(pts, color="#B5651D", weight=2, fill=True, fill_opacity=0.15,
                       tooltip="Sektor abu/asap (300 km, ±30°)").add_to(m)
        folium.PolyLine([(lat, lon), gu.tujuan_km(lat, lon, float(menuju), 300.0)],
                        color="#B5651D", weight=2, dash_array="6").add_to(m)
        m.fit_bounds([(min(p[0] for p in pts), min(p[1] for p in pts)),
                      (max(p[0] for p in pts), max(p[1] for p in pts))])
    _penanda_klaster(m, daftar)
    return m


# ------------------------------------------------------------ prakiraan
def _grafik_harian(df):
    d = df[df["jenis"] == "harian"].sort_values("tanggal_mulai")
    ok = d[d["status"] == "ok"]
    if ok.empty:
        st.info(f"Prakiraan harian 14 hari: {TIDAK_ADA}.")
        return
    x = pd.to_datetime(ok["tanggal_mulai"])
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=ok["q90"], mode="lines", line=dict(width=0),
                             showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=x, y=ok["q10"], mode="lines", line=dict(width=0),
                             fill="tonexty", fillcolor="rgba(43,95,117,0.2)",
                             name="Rentang q10–q90"))
    fig.add_trace(go.Scatter(x=x, y=ok["q50"], mode="lines+markers",
                             line=dict(color="#2B5F75"), name="Median (q50)"))
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=30, b=10),
                      title="Prakiraan harian 14 hari (jumlah deteksi titik panas)",
                      yaxis_title="Jumlah deteksi", legend=dict(orientation="h"))
    st.plotly_chart(fig, use_container_width=True)
    if len(ok) < len(d):
        st.caption(f"{len(d) - len(ok)} hari lain: {TIDAK_ADA} (data tidak cukup).")


def _grafik_mingguan(df):
    w = df[df["jenis"].isin(["minggu_3", "minggu_4"])].sort_values("tanggal_mulai")
    if w.empty:
        st.info(f"Prakiraan mingguan: {TIDAK_ADA}.")
        return
    ok = w[w["status"] == "ok"]
    if not ok.empty:
        lab = [f"{'M3 (H15-21)' if j == 'minggu_3' else 'M4 (H22-30)'}" for j in ok["jenis"]]
        fig = go.Figure(go.Bar(
            x=lab, y=ok["q50"], marker_color="#2B5F75",
            error_y=dict(type="data", symmetric=False,
                         array=(ok["q90"] - ok["q50"]).clip(lower=0),
                         arrayminus=(ok["q50"] - ok["q10"]).clip(lower=0)),
        ))
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=30, b=10),
                          title="Prakiraan mingguan (median dan rentang q10–q90)",
                          yaxis_title="Jumlah deteksi")
        st.plotly_chart(fig, use_container_width=True)
    baris = []
    for _, r in w.iterrows():
        if r["status"] != "ok":
            baris.append({"Periode": r["jenis"], "Kategori": TIDAK_ADA})
            continue
        baris.append({
            "Periode": "M3 (H15-21)" if r["jenis"] == "minggu_3" else "M4 (H22-30)",
            "Mulai": str(r["tanggal_mulai"])[:10], "Akhir": str(r["tanggal_akhir"])[:10],
            "Kategori (relatif provinsi)": r.get("kategori"),
            "P rendah": _f(r.get("p_rendah")), "P waspada": _f(r.get("p_waspada")),
            "P siaga": _f(r.get("p_siaga")), "P awas": _f(r.get("p_awas")),
        })
    st.dataframe(pd.DataFrame(baris), hide_index=True, use_container_width=True)
    st.caption("Kategori bersifat relatif per provinsi; peluang belum diverifikasi.")


def _baris_metrik(grup, skenario, res):
    res = res or {}
    lebih = res.get("lebih_baik_dari_pembanding")
    return {
        "Horizon": grup, "Skenario": skenario, "Status": res.get("status", TIDAK_ADA),
        "n": dl.fmt_int(res.get("n")), "MAE model": _f(res.get("mae_model")),
        "MAE persisten": _f(res.get("mae_persisten")), "MAE rata-7": _f(res.get("mae_rata7")),
        "Cakupan q10–q90": _f(res.get("cakupan_q10_q90")),
        "Lebih baik dari pembanding": TIDAK_ADA if lebih is None else ("Ya" if lebih else "Tidak"),
    }


def _tampil_metrik(m):
    if not m:
        st.info(f"Metrik evaluasi: {TIDAK_ADA}.")
        return
    nama = {"cuaca_target_aktual_optimistis": "Optimistis (cuaca target aktual)",
            "tanpa_cuaca_depan_konservatif": "Konservatif (tanpa cuaca ke depan)"}
    rows = []
    for h, skn in (m.get("harian") or {}).items():
        for k, res in (skn or {}).items():
            rows.append(_baris_metrik(f"Harian {h}", nama.get(k, k), res))
    for k, res in (m.get("mingguan") or {}).items():
        rows.append(_baris_metrik(k.replace("_", " ").title(), "—", res))
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("Hasil yang tidak lebih baik dari pembanding ditampilkan apa adanya.")
    _catatan(m.get("keterbatasan"))


# ================================================================= halaman
st.title("Cek Zona Bahaya")
st.markdown(
    '<p class="lead">Tahap 1–2 (titik panas dan arah angin) dinilai terpisah sebagai '
    'skor <b>Hulu</b> (asap datang ke Anda) dan <b>Hilir</b> (asap menuju wilayah). '
    'Titik panas bukan kebakaran pasti dan bukan pengukuran paparan asap.</p>',
    unsafe_allow_html=True,
)

info = dl.muat_semua()
dl.banner_demo(info)

# -------- input lokasi
mode = st.radio("Cara memilih lokasi",
                ["Pilih wilayah (ketik untuk mencari)", "Cari nama tempat", "Koordinat"],
                horizontal=True)

if mode.startswith("Pilih"):
    nama = st.selectbox("Wilayah (provinsi fokus)", sorted(cfg.PUSAT_PROV.keys()),
                        index=None, placeholder="Ketik nama provinsi…")
    st.caption("Titik acuan adalah pusat provinsi (kasar), bukan lokasi tepat Anda.")
    if st.button("Cek wilayah", type="primary", disabled=nama is None):
        la, lo = cfg.PUSAT_PROV[nama]
        st.session_state["lokasi"] = {"lat": float(la), "lon": float(lo),
                                      "label": f"{nama} (pusat provinsi)"}
elif mode.startswith("Cari"):
    q = st.text_input("Nama tempat atau alamat", placeholder="mis. Pekanbaru, Riau")
    if st.button("Cari", disabled=not q.strip()):
        out = _cari_nominatim(q.strip())
        if out is None:
            st.error("Pencarian tempat gagal. Coba lagi nanti atau pakai koordinat.")
        elif not out:
            st.warning("Tempat tidak ditemukan di wilayah Indonesia.")
        st.session_state["kandidat"] = out or []
    kand = st.session_state.get("kandidat") or []
    if kand:
        pilih = st.selectbox("Hasil pencarian", range(len(kand)),
                             format_func=lambda i: kand[i]["label"])
        if st.button("Gunakan lokasi ini", type="primary"):
            c = kand[pilih]
            st.session_state["lokasi"] = {"lat": c["lat"], "lon": c["lon"], "label": c["label"]}
else:
    c1, c2 = st.columns(2)
    minlon, minlat, maxlon, maxlat = cfg.BBOX_IDN
    la = c1.number_input("Lintang", min_value=minlat, max_value=maxlat, value=-2.0,
                         step=0.1, format="%.4f")
    lo = c2.number_input("Bujur", min_value=minlon, max_value=maxlon, value=113.0,
                         step=0.1, format="%.4f")
    if st.button("Cek koordinat", type="primary"):
        st.session_state["lokasi"] = {"lat": float(la), "lon": float(lo),
                                      "label": f"{la:.4f}, {lo:.4f}"}

lokasi = st.session_state.get("lokasi")
if not lokasi:
    st.info("Pilih atau cari lokasi lalu tekan tombol untuk melihat hasil.")
    st.stop()

lat, lon = lokasi["lat"], lokasi["lon"]
st.subheader(f"Hasil untuk: {lokasi['label']}")

try:
    hasil = sr.cek_risiko_lokasi(lat, lon, data=info["data"])
except Exception:
    st.error("Perhitungan risiko gagal. Pastikan berkas data di folder data/ tersedia.")
    st.stop()

hulu = hasil.get("hulu") or {}
hilir = hasil.get("hilir") or {}
angin = hasil.get("angin") or {}
badge = hasil.get("badge", "Tidak ada data")

# -------- badge
st.markdown(f"{_badge_html(badge)} &nbsp; <span class='chip'>Acuan: "
            f"{dl.tgl_id(hasil.get('waktu_acuan_wib'))} WIB</span>", unsafe_allow_html=True)
st.caption(hasil.get("badge_catatan")
           or "Badge = kategori tertinggi antara skor Hulu dan Hilir; skor heuristik belum dikalibrasi.")

# -------- skor terpisah
kh, kl = st.columns(2)
with kh:
    st.markdown("#### Hulu: asap datang ke lokasi")
    st.metric("Skor Hulu", _skor_teks(hulu))
    st.write(f"Kategori: **{hulu.get('kategori') or TIDAK_ADA}** · "
             f"Status: {LABEL_STATUS.get(hulu.get('status'), TIDAK_ADA)}")
    jum = hulu.get("jumlah") or {}
    tabel = []
    for km in cfg.RADIUS_HULU_KM:
        tabel.append({
            "Cincin": f"≤ {km} km",
            "24 jam": dl.fmt_int(_ambil(jum.get("24j"), km)),
            "72 jam": dl.fmt_int(_ambil(jum.get("72j"), km)),
        })
    st.dataframe(pd.DataFrame(tabel), hide_index=True, use_container_width=True)
    jt = hulu.get("jarak_terdekat_km") or {}
    tf = hulu.get("total_frp") or {}
    st.caption(f"Titik terdekat: 24j {_f(jt.get('24j'), 1)} km · 72j {_f(jt.get('72j'), 1)} km. "
               f"Total FRP: 24j {_f(tf.get('24j'), 1)} · 72j {_f(tf.get('72j'), 1)} MW.")
    for j, v in (hulu.get("status_jendela") or {}).items():
        if isinstance(v, dict) and v.get("status") != "ok":
            st.caption(f"Jendela {j}: hari data sah {dl.fmt_int(v.get('hari_ok'))} dari "
                       f"{dl.fmt_int(v.get('hari_diperlukan'))} (batas bawah).")
    _catatan(hulu.get("catatan"))

with kl:
    st.markdown("#### Hilir: asap menuju wilayah")
    st.metric("Skor Hilir", _skor_teks(hilir))
    st.write(f"Kategori: **{hilir.get('kategori') or TIDAK_ADA}** · "
             f"Status: {LABEL_STATUS.get(hilir.get('status'), TIDAK_ADA)}")
    par = hilir.get("parameter_utama") or {}
    st.caption(f"Parameter utama: radius {_f(par.get('radius_km'), 0)} km, "
               f"setengah lebar sektor {_f(par.get('setengah_lebar_derajat'), 1)}°. "
               f"Klaster persisten aktif: {dl.fmt_int(hilir.get('n_klaster_persisten_aktif'))}.")
    sens = hilir.get("sensitivitas") or {}
    if sens:
        st.dataframe(pd.DataFrame([{"Skenario": k.replace("_", " · "), "Skor": _f(v, 0)}
                                   for k, v in sens.items()]),
                     hide_index=True, use_container_width=True)
        st.caption("Analisis sensitivitas: skor berubah menurut radius dan lebar sektor.")
    _catatan(hilir.get("catatan"))

with st.expander("Klaster penyumbang skor Hilir"):
    kp = hilir.get("klaster_penyumbang") or []
    if kp:
        st.dataframe(pd.DataFrame(kp), hide_index=True, use_container_width=True)
    else:
        st.write(TIDAK_ADA if hilir.get("status") == "tanpa_data" else "Tidak ada klaster penyumbang.")

# -------- angin
st.markdown("#### Angin (tahap 2)")
if angin.get("arah_menuju") is None or pd.isna(angin.get("arah_menuju")):
    st.warning(f"Arah angin: {TIDAK_ADA}.")
else:
    st.write(f"Angin menuju **{_f(angin.get('arah_menuju'), 0)}°** "
             f"(asal {_f(angin.get('arah_asal'), 0)}°), kecepatan {_f(angin.get('kecepatan'), 1)}. "
             f"Acuan: {angin.get('provinsi_acuan') or TIDAK_ADA} "
             f"({_f(angin.get('jarak_ke_pusat_km'), 0)} km dari pusat).")
    if angin.get("cadangan"):
        st.warning("Angin gagal diunduh; memakai arah cadangan 315° (bukan data nyata).")
_catatan([angin.get("catatan")] if angin.get("catatan") else [])

# -------- peta
st.markdown("#### Mini-peta")
daftar_klaster = ((hasil.get("klaster") or {}).get("daftar")) or []
tab1, tab2 = st.tabs(["Hulu: cincin 10/25/50 km", "Hilir: kerucut sektor 300 km"])
with tab1:
    st_folium(_peta_hulu(lat, lon, daftar_klaster), height=380, use_container_width=True,
              returned_objects=[], key="peta_hulu")
with tab2:
    st_folium(_peta_hilir(lat, lon, angin, daftar_klaster), height=380, use_container_width=True,
              returned_objects=[], key="peta_hilir")
st.caption("Titik merah = klaster titik panas aktif; abu-abu = tidak aktif. "
           "Titik panas bukan kebakaran pasti.")

# -------- kualitas udara live
st.markdown("#### Kualitas udara permukaan (tahap 4, live)")
udara = _udara_live(round(lat, 2), round(lon, 2))
if not udara:
    st.info(f"PM2.5/AQI live: {TIDAK_ADA} (layanan tidak dapat dijangkau).")
else:
    u1, u2, u3 = st.columns(3)
    u1.metric("PM2.5 (µg/m³)", _f(udara.get("pm2_5"), 1))
    u2.metric("PM10 (µg/m³)", _f(udara.get("pm10"), 1))
    aqi = udara.get("us_aqi")
    u3.metric("US AQI", _f(aqi, 0), _kategori_aqi(aqi), delta_color="off")
    st.caption(f"Waktu data: {udara.get('waktu') or TIDAK_ADA}. Nilai berasal dari model/grid "
               "kualitas udara, bukan sensor di lokasi Anda; sertakan pengecekan sumber resmi.")
    pj = udara.get("per_jam")
    if isinstance(pj, pd.DataFrame) and not pj.empty and "pm2_5" in pj:
        fig = go.Figure(go.Scatter(x=pj["waktu"], y=pj["pm2_5"], mode="lines",
                                   line=dict(color="#2B5F75")))
        fig.update_layout(height=240, margin=dict(l=10, r=10, t=30, b=10),
                          title="PM2.5 per jam (48 jam)", yaxis_title="µg/m³")
        st.plotly_chart(fig, use_container_width=True)
    if udara.get("catatan"):
        st.caption(str(udara["catatan"]))

# -------- prakiraan
st.markdown("#### Prakiraan titik panas provinsi terdekat (14 hari + 30 hari)")
prov = angin.get("provinsi_acuan")
prak = info.get("prakiraan")
if not prov:
    st.info(f"Provinsi acuan: {TIDAK_ADA}.")
elif prak is None or len(prak) == 0:
    st.info(f"Prakiraan: {TIDAK_ADA}.")
else:
    sub = prak[prak["provinsi"] == prov]
    if sub.empty:
        st.info(f"Prakiraan untuk {prov}: {TIDAK_ADA}.")
    else:
        st.caption(f"Provinsi acuan: {prov} (terdekat dari lokasi; bukan prakiraan titik tepat Anda).")
        _grafik_harian(sub)
        _grafik_mingguan(sub)
with st.expander("Seberapa andal prakiraan ini? (evaluasi model)"):
    _tampil_metrik(info.get("metrik"))

# -------- paparan manusia
st.markdown("#### Paparan wilayah (tahap 3, estimasi)")
pm = hasil.get("paparan_manusia") or {}
if pm.get("status") in (None, "tidak_tersedia"):
    st.info(f"Indeks paparan manusia: {TIDAK_ADA} (data kepadatan/fasilitas belum tersedia).")
else:
    st.write(f"Indeks: **{_f(pm.get('indeks'), 0)} / 100** · Tingkat: "
             f"**{pm.get('tingkat') or TIDAK_ADA}** · Status: {pm.get('status')}")
_catatan([pm.get("catatan")] if pm.get("catatan") else [])

# -------- panduan kesehatan
st.markdown("#### Panduan kesehatan umum (tahap 5)")
st.write(PANDUAN.get(badge, PANDUAN["Tidak ada data"]))
st.caption("Panduan umum, bukan diagnosis. Dampak kesehatan tidak diukur di sini; "
           "kesamaan waktu dengan asap bukan bukti sebab-akibat.")

# -------- keterbatasan & disclaimer
with st.expander("Keterbatasan dan status data"):
    _catatan(hasil.get("catatan"))
    _catatan(hasil.get("keterbatasan"))
    try:
        st.dataframe(pd.DataFrame(dl.status_berkas(info)), hide_index=True,
                     use_container_width=True)
    except Exception:
        pass

st.markdown(
    '<div class="catatan"><b>Disclaimer:</b> Alat ini hanya untuk informasi dan penelitian. '
    'Skor Hulu/Hilir adalah heuristik yang belum dikalibrasi. Titik panas satelit (VIIRS S-NPP) '
    'bukan kebakaran pasti, luas terbakar, paparan asap, maupun penyebab tunggal ISPA. '
    'Cuaca/angin dihitung di titik pusat provinsi (kasar). Untuk keputusan keselamatan, '
    'ikuti informasi resmi BMKG, KLHK, dan otoritas kesehatan setempat.</div>',
    unsafe_allow_html=True,
)
