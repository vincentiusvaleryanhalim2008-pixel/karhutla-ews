"""Halaman 4: Humaniora Digital.

Empat tab: Indeks Paparan Manusia, Klaster api persisten, Jembatan Krakatau -> Karhutla,
Cara Membaca & Mengkritisi Data. Skrip Streamlit (tidak untuk di-import).
Prinsip: tanpa data = "tidak ada data"/"tidak tersedia", bukan nol; tidak ada klaim sebab-akibat.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Humaniora Digital", layout="wide")   # harus perintah Streamlit pertama

import folium  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
from streamlit_folium import st_folium  # noqa: E402

from src import config as cfg  # noqa: E402
from src.peta_humaniora import tampilkan_peta  # noqa: E402
from src.peta_dasar import peta_folium  # noqa: E402
from src import data_loader as dl  # noqa: E402
from src import spatial_risk as sr  # noqa: E402

TIDAK_ADA = "tidak ada data"


# ---------------------------------------------------------------- helper lokal
def _num(x):
    try:
        v = float(x)
        return None if np.isnan(v) else v
    except (TypeError, ValueError):
        return None


def _f(x, d=1) -> str:
    v = _num(x)
    return TIDAK_ADA if v is None else f"{v:.{d}f}"


def _nilai(v) -> str:
    if v is None:
        return TIDAK_ADA
    if isinstance(v, float):
        return TIDAK_ADA if np.isnan(v) else f"{v:.2f}"
    if isinstance(v, dict):
        return "; ".join(f"{a}={_nilai(b)}" for a, b in v.items()) or TIDAK_ADA
    if isinstance(v, (list, tuple, set)):
        return ", ".join(_nilai(i) for i in v) or TIDAK_ADA
    return str(v)


def _tabel_kv(d: dict | None) -> pd.DataFrame:
    return pd.DataFrame([{"Parameter": str(k), "Nilai": _nilai(v)} for k, v in (d or {}).items()],
                        columns=["Parameter", "Nilai"])


def _daftar(x) -> list[str]:
    if not x:
        return []
    if isinstance(x, str):
        return [x]
    return [str(i) for i in x]


@st.cache_data(show_spinner="Menghitung risiko dan overlay lokasi ...", ttl=900)
def _hitung(_data, kunci: str, lat: float, lon: float):
    """kunci = ciri berkas data (agar cache ikut berubah saat data berubah); _data tidak di-hash."""
    return sr.cek_risiko_lokasi(lat, lon, data=_data)


# ---------------------------------------------------------------- kepala halaman
dl.inject_css()
info = dl.muat_semua()
dl.banner_demo(info)

st.title("Humaniora Digital")
st.markdown(
    '<p class="lead">Membaca data karhutla sebagai rantai bukti yang terpisah-pisah, meminjam logika dari kasus abu '
    'Anak Krakatau, sambil menunjukkan di mana bukti kuat dan di mana belum ada.</p>',
    unsafe_allow_html=True,
)

tampilkan_peta()

# ---------------------------------------------------------------- pemilihan lokasi
st.markdown("##### Lokasi acuan untuk tab 1 dan 2")
c1, c2, c3 = st.columns([2, 2, 2])
mode = c1.radio("Cara memilih", ["Titik tengah provinsi (kasar)", "Koordinat sendiri"], key="h4_mode")
nama_prov = None
if mode.startswith("Titik"):
    daftar_prov = sorted(cfg.PUSAT_PROV)
    idx = daftar_prov.index("Kalimantan Tengah") if "Kalimantan Tengah" in daftar_prov else 0
    nama_prov = c2.selectbox("Provinsi", daftar_prov, index=idx, key="h4_prov")
    lat, lon = cfg.PUSAT_PROV[nama_prov]
    c3.caption("Titik tengah provinsi hanya perkiraan kasar, bukan lokasi api atau permukiman.")
else:
    lat = c2.number_input("Lintang", min_value=float(cfg.BBOX_IDN[1]), max_value=float(cfg.BBOX_IDN[3]),
                          value=-1.68, step=0.1, format="%.4f", key="h4_lat")
    lon = c3.number_input("Bujur", min_value=float(cfg.BBOX_IDN[0]), max_value=float(cfg.BBOX_IDN[2]),
                          value=113.38, step=0.1, format="%.4f", key="h4_lon")

hasil = None
try:
    hasil = _hitung(info["data"], repr(dl.status_berkas(info)), float(lat), float(lon))
except Exception as e:   # tampilkan jenis galat saja
    st.error(f"Perhitungan untuk lokasi ini gagal ({type(e).__name__}). Tab 3 dan 4 tetap bisa dibaca.")

t1, t2, t3, t4 = st.tabs([
    "Indeks Paparan Manusia", "Klaster api persisten", "Jembatan Krakatau → Karhutla", "Cara Membaca & Mengkritisi Data",
])

# ================================================================= TAB 1
with t1:
    st.subheader("Indeks Paparan Manusia")
    st.markdown(
        "Ini overlay **kerentanan** (kepadatan penduduk dan fasilitas di sekitar lokasi). Ini **bukan** ukuran paparan asap, "
        "bukan konsentrasi polutan, dan bukan risiko kesehatan yang terukur."
    )
    lap = dl.lapisan_opsional()
    if lap:
        st.dataframe(pd.DataFrame([{"Lapisan opsional": k, "Status": "tersedia" if v else "tidak tersedia"}
                                   for k, v in lap.items()]), hide_index=True)
    if hasil is None:
        st.info("Belum ada hasil perhitungan untuk lokasi ini.")
    else:
        pm = hasil.get("paparan_manusia") or {}
        status = pm.get("status", "tidak_tersedia")
        indeks = _num(pm.get("indeks"))
        if status == "tidak_tersedia" or indeks is None:
            st.warning(
                "Indeks tidak tersedia: berkas kepadatan penduduk (BPS) dan/atau fasilitas (OSM) belum ada di folder data, "
                "jadi tidak ada angka yang ditampilkan. Angka tidak diperkirakan atau dikarang."
            )
        else:
            m1, m2 = st.columns(2)
            m1.metric("Indeks (0-100)", f"{indeks:.0f}" + (" (batas bawah)" if status == "sebagian" else ""))
            m2.metric("Tingkat", str(pm.get("tingkat") or TIDAK_ADA).capitalize())
            st.progress(min(max(indeks / 100.0, 0.0), 1.0))
            if status == "sebagian":
                st.caption("Status sebagian: hanya sebagian lapisan tersedia, sehingga angka ini batas bawah, bukan nilai penuh.")
        k1, k2 = st.columns(2)
        with k1:
            st.markdown("**Kepadatan penduduk**")
            tb = _tabel_kv(pm.get("kepadatan"))
            st.dataframe(tb, hide_index=True) if len(tb) else st.caption(TIDAK_ADA)
        with k2:
            st.markdown("**Fasilitas sekitar**")
            tb = _tabel_kv(pm.get("fasilitas"))
            st.dataframe(tb, hide_index=True) if len(tb) else st.caption(TIDAK_ADA)
        for c in _daftar(pm.get("catatan")):
            st.caption(c)

# ================================================================= TAB 2
with t2:
    st.subheader("Klaster api persisten")
    st.markdown(
        f"Titik panas dikelompokkan (DBSCAN ruang-waktu). Klaster **persisten** = terdeteksi pada minimal "
        f"{cfg.DBSCAN_MIN_HARI_PERSISTEN} hari berbeda; selain itu **transien**. Persisten tidak otomatis berarti kebakaran: "
        "sumber panas tetap non-karhutla juga bisa muncul sebagai klaster, dan satu klaster bukan luas area terbakar."
    )
    if hasil is None:
        st.info("Belum ada hasil perhitungan untuk lokasi ini.")
    else:
        kl = hasil.get("klaster") or {}
        meta = kl.get("meta") or {}
        daftar = kl.get("daftar") or []
        a, b, c, d = st.columns(4)
        a.metric("Klaster total", "—" if meta.get("n_klaster_total") is None else int(meta["n_klaster_total"]))
        b.metric("Persisten", "—" if meta.get("n_persisten") is None else int(meta["n_persisten"]))
        c.metric("Transien", "—" if meta.get("n_transien") is None else int(meta["n_transien"]))
        d.metric("Lapisan gambut", "tersedia" if meta.get("gambut") == "tersedia" else "tidak tersedia")
        st.caption(f"Status data klaster: {meta.get('status', TIDAK_ADA)}. Hari berstatus ok: "
                   f"{_f(meta.get('hari_ok'), 0)} dari {_f(meta.get('hari_diperlukan'), 0)} yang diperlukan "
                   f"(jendela {_f(meta.get('jendela_hari'), 0)} hari).")
        punya_gambut = meta.get("gambut") == "tersedia"

        baris = []
        for k in daftar:
            nh = _num(k.get("n_hari"))
            persisten = nh is not None and nh >= cfg.DBSCAN_MIN_HARI_PERSISTEN
            baris.append({
                "Klaster": k.get("klaster"),
                "Jenis": "persisten" if persisten else "transien",
                "Jarak dari lokasi (km)": _num(k.get("jarak_km")),
                "Titik": _num(k.get("n_titik")),
                "Hari terdeteksi": nh,
                "FRP total (MW)": _num(k.get("frp_total")),
                "Aktif": "ya" if k.get("aktif") else "tidak",
                "Terakhir terlihat": str(k.get("terakhir_terlihat") or TIDAK_ADA),
                "Porsi gambut": _f(k.get("porsi_gambut"), 2) if punya_gambut else "tidak tersedia",
            })

        if not daftar:
            if meta.get("status") in (None, "tanpa_data", "sebagian"):
                st.warning("Data tidak cukup untuk menyimpulkan ada atau tidaknya klaster. Ini berbeda dari 'tidak ada klaster'.")
            else:
                st.info("Tidak ada klaster pada hari berstatus ok. Ini bukan bukti tidak ada api: awan, lintasan satelit, "
                        "dan api kecil dapat luput dari deteksi.")
        else:
            st.dataframe(pd.DataFrame(baris), hide_index=True)

        peta = peta_folium(location=[lat, lon], zoom_start=8)
        folium.Marker([lat, lon], tooltip="Lokasi acuan", icon=folium.Icon(color="blue")).add_to(peta)
        for km in cfg.RADIUS_HULU_KM:
            folium.Circle([lat, lon], radius=km * 1000, color="#2B5F75", weight=1, fill=False,
                          tooltip=f"Radius {km} km").add_to(peta)
        for k, r in zip(daftar, baris):
            la, lo = _num(k.get("latitude")), _num(k.get("longitude"))
            if la is None or lo is None:
                continue
            persisten = r["Jenis"] == "persisten"
            ukuran = 5 + min(13, 2 * np.sqrt(max(_num(k.get("n_titik")) or 1, 1)))
            folium.CircleMarker(
                [la, lo], radius=float(ukuran), color="#B23A2E" if persisten else "#6B7A86",
                fill=True, fill_opacity=0.6,
                tooltip=f"Klaster {k.get('klaster')} ({r['Jenis']}), {_f(k.get('jarak_km'))} km",
            ).add_to(peta)
        st_folium(peta, height=480, returned_objects=[], key="h4_peta", use_container_width=True)
        st.caption("Merah = persisten, abu = transien. Ukuran lingkaran mengikuti jumlah titik, bukan luas api.")

# ================================================================= TAB 3
with t3:
    st.subheader("Jembatan Krakatau → Karhutla")
    st.markdown(
        "Kasus abu Anak Krakatau dipakai sebagai **cetak biru cara berpikir**: memisahkan bukti per tahap dan jujur tentang "
        "tahap mana yang benar-benar didukung data. Dari Krakatau yang dipinjam hanyalah **logika sektor jarak × arah angin** "
        "dan disiplin rantai bukti. **Bukan model penyebaran abu**, dan angka-angkanya tidak dipindahkan."
    )
    st.dataframe(pd.DataFrame([
        {"Tahap": "1. Sumber / titik panas", "Padanan Krakatau (konseptual)": "Peristiwa sumber abu",
         "Padanan karhutla di aplikasi ini": "Titik panas VIIRS S-NPP (bukan api pasti, bukan luas)",
         "Kekuatan bukti di Krakatau": "Kuat"},
        {"Tahap": "2. Arah angin / persebaran", "Padanan Krakatau (konseptual)": "Arah dan kecepatan angin menuju wilayah",
         "Padanan karhutla di aplikasi ini": "Angin model Open-Meteo di titik tengah provinsi (kasar); cadangan arah 315° bila gagal unduh",
         "Kekuatan bukti di Krakatau": "Kuat"},
        {"Tahap": "3. Paparan wilayah", "Padanan Krakatau (konseptual)": "Wilayah di sektor angin",
         "Padanan karhutla di aplikasi ini": "Skor Hilir heuristik (sektor × jarak), belum dikalibrasi",
         "Kekuatan bukti di Krakatau": "Sebagian"},
        {"Tahap": "4. Kualitas udara permukaan", "Padanan Krakatau (konseptual)": "Indikator udara permukaan",
         "Padanan karhutla di aplikasi ini": "Hanya estimasi model Open-Meteo saat lokasi dicari; tanpa data historis di pipeline",
         "Kekuatan bukti di Krakatau": "Sebagian"},
        {"Tahap": "5. Dampak kesehatan", "Padanan Krakatau (konseptual)": "Pola kasus kesehatan",
         "Padanan karhutla di aplikasi ini": "Tidak ada data kesehatan; hanya panduan umum",
         "Kekuatan bukti di Krakatau": "Hanya kesamaan waktu, bukan sebab-akibat"},
    ]), hide_index=True)

    st.markdown("**Temuan Krakatau:** tahap 1-2 kuat, tahap 3-4 sebagian, tahap 5 hanya kesamaan waktu (bukan sebab-akibat). "
                "Karena itu karhutla tidak boleh diperlakukan seolah tahap 5 sudah terbukti.")

    st.markdown("**Logika sektor yang dipinjam** (parameter adalah asumsi, bukan hasil data):")
    st.latex(r"\text{bobot hulu}=e^{-d/%d}\cdot\max\!\big(0,\cos(\beta-\theta)\big)" % int(cfg.SKALA_JARAK_KM))
    st.latex(r"\text{skor hilir}=\text{porsi sektor yang mencakup wilayah}\cdot e^{-d/%d}" % int(cfg.SKALA_ABU_KM))
    st.caption("d = jarak (km); β = arah dari sumber ke wilayah; θ = arah MENUJU angin (= arah asal + 180°, dirata-ratakan sebagai vektor).")

    x = np.linspace(0, 1000, 101)
    fig = go.Figure()
    fig.add_scatter(x=x, y=np.exp(-x / cfg.SKALA_JARAK_KM), mode="lines", name=f"Hulu: skala {cfg.SKALA_JARAK_KM:.0f} km")
    fig.add_scatter(x=x, y=np.exp(-x / cfg.SKALA_ABU_KM), mode="lines", name=f"Hilir: skala {cfg.SKALA_ABU_KM:.0f} km")
    fig.update_layout(height=320, xaxis_title="Jarak (km)", yaxis_title="Bobot relatif (0-1)",
                      margin=dict(l=10, r=10, t=30, b=10), title="Ilustrasi peluruhan jarak (parameter asumsi)")
    st.plotly_chart(fig, key="h4_peluruhan")

    st.markdown("**Status wilayah pada halaman abu Krakatau:**")
    st.dataframe(pd.DataFrame([
        {"Status": "A", "Arti": "Dilaporkan terdampak"},
        {"Status": "B", "Arti": "Hanya terdeteksi di atmosfer"},
        {"Status": "C", "Arti": "Belum terverifikasi silang"},
        {"Status": "D", "Arti": "Pembanding"},
    ]), hide_index=True)
    st.caption("Aplikasi karhutla ini tidak memberi label A-D pada wilayah mana pun: tidak ada laporan dampak terverifikasi di dalam pipeline.")

# ================================================================= TAB 4
with t4:
    st.subheader("Cara Membaca & Mengkritisi Data")
    st.markdown("""
**Apa yang sebenarnya diukur**
- **Titik panas satelit bukan kebakaran pasti**, bukan luas terbakar, bukan paparan asap, dan bukan penyebab tunggal ISPA.
- **Bias awan dan lintasan satelit:** VIIRS hanya melihat lokasi pada saat melintas (sekitar dua kali sehari). Awan tebal, asap pekat, dan api kecil atau singkat di antara lintasan bisa luput. Proksi awan (*cloud_cover_mean*) hanya catatan bias, bukan koreksi.
- **Nol vs kosong:** hari tanpa data (gagal unduh / belum tersedia) ditandai kosong, bukan nol. Nol titik panas hanya sah bila unduhan sukses, dan nol saat berawan bukan bukti tanpa api.
- **Konfidensi 'l' (rendah) dibuang** dari perhitungan. Ini pilihan metodologis yang memengaruhi jumlah.
- **Titik tengah provinsi kasar:** cuaca dan angin diambil di satu titik per provinsi, tidak mewakili seluruh wilayah.
- **Skor Hulu dan Hilir bersifat heuristik** dan belum dikalibrasi terhadap kejadian nyata. Keduanya ditampilkan terpisah dan tidak digabung jadi satu angka.
- **Kualitas udara dan kesehatan:** pipeline tidak menyimpan data kualitas udara historis maupun data kesehatan karhutla. PM2.5/AQI yang tampil adalah estimasi model, bukan sensor di lokasi.
- **Korelasi waktu bukan sebab-akibat:** dua hal yang naik bersamaan tidak membuktikan yang satu menyebabkan yang lain.
""")

    st.markdown("**Checklist pertanyaan kritis untuk pembaca**")
    for i, q in enumerate([
        "Apakah angka ini hasil pengukuran, hasil model, atau asumsi/parameter?",
        "Berapa hari data yang berstatus ok di balik angka ini, dan adakah hari kosong?",
        "Apakah nol di sini benar-benar nol, atau data tidak ada?",
        "Bisakah awan atau lintasan satelit menjelaskan perbedaan antar-hari atau antar-wilayah?",
        "Apakah hubungan antar-tahap (api → angin → paparan → udara → kesehatan) punya bukti di tiap sambungannya?",
        "Apakah model lebih baik dari pembanding sederhana (persisten, rata-rata 7 hari)? Lihat tabel metrik halaman Prakiraan.",
        "Apakah ada penjelasan lain (musim, gambut, sumber panas non-karhutla) untuk pola yang tampak?",
        "Untuk keputusan keselamatan, apakah sudah dicek ke sumber resmi setempat (BMKG, BNPB, dinas kesehatan)?",
    ]):
        st.checkbox(q, key=f"h4_cek_{i}")

    st.markdown("**Kondisi data yang sedang dipakai**")
    st.dataframe(pd.DataFrame(dl.status_berkas(info)), hide_index=True)
    cak = (info.get("data") or {}).get("cakupan")
    if cak is not None:
        st.markdown("Ringkasan cakupan harian")
        st.dataframe(_tabel_kv(dl.ringkas_cakupan(cak)), hide_index=True)
    else:
        st.caption("Cakupan harian: tidak ada data.")

    batas = _daftar(getattr(sr, "KETERBATASAN_UMUM", None))
    batas += _daftar((hasil or {}).get("keterbatasan"))
    batas += _daftar((info.get("metrik") or {}).get("keterbatasan"))
    if batas:
        st.markdown("**Keterbatasan yang dicatat modul analisis**")
        for t in dict.fromkeys(batas):   # hilangkan duplikat, urutan tetap
            st.markdown(f"- {t}")

st.divider()
st.caption("Bukan peringatan resmi. Untuk keputusan keselamatan, rujuk BMKG, BNPB, dan dinas kesehatan setempat. "
           "Sumber data: NASA FIRMS (VIIRS S-NPP) dan Open-Meteo.")
