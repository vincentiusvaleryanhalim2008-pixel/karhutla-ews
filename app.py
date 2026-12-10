"""Beranda: ringkasan 5 tahap terpisah, status cakupan data, keterbatasan."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config as cfg
from src import data_loader as dl
from src import spatial_risk as sr

st.set_page_config(page_title="Jejak Asap: dari Krakatau ke Karhutla", page_icon="🌫️",
                   layout="wide", initial_sidebar_state="expanded")
dl.inject_css()

info = dl.muat_semua()
data = info["data"]
cak = dl.ringkas_cakupan(data.get("cakupan"))
opsional = dl.lapisan_opsional()

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown("### Jejak Asap")
    st.caption("Humaniora Digital: rantai bukti 5 tahap, dari abu Anak Krakatau ke karhutla Indonesia.")
    st.markdown(f"**Waktu acuan data:** {data['ref']:%d-%m-%Y %H:%M} WIB")
    if info["demo"]:
        st.error(dl.LABEL_DEMO)
    for berkas, label in [("pages/1_Cek_Zona_Bahaya.py", "Cek Zona Bahaya"),
                          ("pages/2_Peta_Koridor_Asap.py", "Peta Koridor Asap"),
                          ("pages/3_Prakiraan_30_Hari.py", "Prakiraan 30 Hari"),
                          ("pages/4_Humaniora_Digital.py", "Humaniora Digital")]:
        if Path(berkas).exists():
            st.page_link(berkas, label=label)

# ------------------------------------------------------------------ kepala
st.title("Dari abu gunung api ke asap kebakaran: mengikuti jejaknya satu tahap demi satu tahap")
st.markdown(
    '<p class="lead">Situs ini meminjam cara membaca persebaran abu Anak Krakatau '
    "(sumber, arah angin, wilayah yang dilalui) untuk melihat asap kebakaran hutan dan lahan "
    "di Indonesia. Setiap tahap punya data dan batasnya sendiri, dan tidak digabung menjadi satu angka.</p>",
    unsafe_allow_html=True,
)
dl.banner_demo(info)

# ------------------------------------------------------------------ status cakupan
st.header("Seberapa lengkap datanya hari ini")

t24 = dl.titik_terakhir(data, 24)
t72 = dl.titik_terakhir(data, 72)


def _tampil_titik(t):
    if t["n"] is None:
        return "tidak ada data"
    return f"≥ {dl.fmt_int(t['n'])}" if t["batas_bawah"] else dl.fmt_int(t["n"])


c1, c2, c3, c4 = st.columns(4)
if cak["tersedia"]:
    c1.metric("Hari data sah", f"{cak['n_ok']} dari {cak['n_hari']}",
              help="Hanya hari berstatus 'ok' yang dipakai menghitung. Hari ini selalu parsial.")
    c2.metric("Hari gagal diunduh", cak["n_gagal"] + cak["n_belum"],
              help="Hari gagal atau belum tersedia dibiarkan kosong, bukan dianggap nol deteksi.")
    c3.metric("Hari lengkap terakhir", dl.tgl_id(cak["tgl_lengkap_terakhir"]))
else:
    c1.metric("Hari data sah", "tidak ada data")
    c2.metric("Hari gagal diunduh", "tidak ada data")
    c3.metric("Hari lengkap terakhir", "tidak ada data")
c4.metric("Titik panas 72 jam terakhir", _tampil_titik(t72),
          help="Tanda ≥ berarti batas bawah: ada hari di jendela itu yang datanya tidak lengkap.")
st.caption(
    "Titik panas dihitung dari satelit VIIRS S-NPP, konfidensi rendah dibuang. "
    f"24 jam terakhir: {_tampil_titik(t24)}. Tanggal memakai WIB."
)

# grafik harian 60 hari terakhir; hari gagal = celah, bukan nol
cakupan_df = data.get("cakupan")
if cakupan_df is not None and len(cakupan_df):
    c = cakupan_df.copy()
    c["tanggal"] = pd.to_datetime(c["tanggal"])
    c = c.sort_values("tanggal").tail(60)
    c["n"] = pd.to_numeric(c["n_deteksi"], errors="coerce")
    hari_ini = pd.Timestamp(cfg.hari_ini_wib())
    penuh = c[(c["tanggal"] < hari_ini) & (c["status"].astype(str) == "ok")]
    parsial = c[(c["tanggal"] >= hari_ini) & (c["status"].astype(str) == "ok")]
    gagal = c[c["status"].astype(str) != "ok"]
    fig = go.Figure()
    fig.add_bar(x=penuh["tanggal"], y=penuh["n"], name="Hari lengkap", marker_color="#2B5F75")
    if len(parsial):
        fig.add_bar(x=parsial["tanggal"], y=parsial["n"], name="Hari ini (parsial)", marker_color="#9DB7C2")
    if len(gagal):
        fig.add_scatter(x=gagal["tanggal"], y=[0] * len(gagal), mode="markers", name="Data tidak ada",
                        marker=dict(symbol="x", size=9, color="#B4381C"))
    fig.update_layout(
        title="Jumlah deteksi titik panas per hari (60 hari terakhir)" + (" - DEMO" if info["demo"] else ""),
        height=300, margin=dict(l=10, r=10, t=50, b=10), bargap=0.15,
        yaxis_title="deteksi", legend=dict(orientation="h", y=-0.2),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig, use_container_width=True)
    if len(gagal):
        st.caption("Tanda ✕ menandai hari tanpa data: nilainya tidak diketahui, bukan nol.")
else:
    st.info("Tabel cakupan harian tidak tersedia, sehingga grafik harian tidak ditampilkan.")

with st.expander("Status berkas data"):
    st.dataframe(pd.DataFrame(dl.status_berkas(info)), hide_index=True, use_container_width=True)
    st.caption("Lapisan gambut, kepadatan penduduk (BPS), dan fasilitas (OSM) belum ada; "
               "bagian yang memakainya ditampilkan sebagai 'tidak tersedia', tidak diisi perkiraan.")

# ------------------------------------------------------------------ lima tahap
st.header("Lima tahap, masing-masing berdiri sendiri")
st.markdown("Lolos satu tahap tidak berarti lolos tahap berikutnya. Kuat-lemahnya bukti berbeda di setiap tahap.")

ada_hs = data.get("hs") is not None
ada_cuaca = data.get("cuaca") is not None and len(data["cuaca"]) > 0
tahap = [
    ("1. Titik panas",
     "Anomali panas dari satelit pada tanggal dan lokasi tertentu.",
     "Bukan kebakaran pasti, bukan luas terbakar, bukan paparan asap.",
     "ok" if ada_hs else "kosong", "Data harian tersedia" if ada_hs else "Tidak ada data"),
    ("2. Arah angin dan persebaran",
     "Ke mana angin membawa asap: rata-rata vektor angin harian lalu sektor sebaran dari tiap sumber.",
     "Bukan pengukuran asap. Angin hanya dari titik pusat provinsi, kasar.",
     "sebagian" if ada_cuaca else "kosong",
     "Cuaca provinsi tersedia, model sektor heuristik" if ada_cuaca else "Cuaca tidak ada, angin cadangan 315°"),
    ("3. Paparan wilayah",
     "Wilayah mana yang berada di jalur sebaran, diberi skor Hulu (dekat sumber) dan Hilir (searah angin), terpisah.",
     "Bukan jumlah orang terpapar. Skor belum dikalibrasi.",
     "sebagian",
     "Sebagian: lapisan gambut, penduduk, fasilitas "
     + ("lengkap" if all(opsional.values()) else "belum seluruhnya ada")),
    ("4. Kualitas udara permukaan",
     "PM2.5 dan AQI di lokasi yang Anda cari, diambil saat pencarian.",
     "Tidak ada riwayat. Data model, bukan stasiun ukur di lokasi Anda.",
     "sebagian", "Hanya nilai terkini saat lokasi dicari"),
    ("5. Dampak kesehatan",
     "Panduan umum menurut tingkat paparan.",
     "Bukan bukti sebab-akibat; ISPA punya banyak penyebab.",
     "kosong", "Tidak ada data kesehatan"),
]
label_chip = {"ok": "tersedia", "sebagian": "sebagian", "kosong": "kosong"}
kolom = st.columns(5)
for kol, (judul, ukur, bukan, st_, ket) in zip(kolom, tahap):
    with kol:
        st.markdown(
            f'<div class="tahap s-{st_}"><h4>{judul}</h4>'
            f'<span class="chip {st_}">{label_chip[st_]}</span>'
            f'<p class="ukur"><b>Mengukur:</b> {ukur}</p>'
            f'<p class="bukan"><b>Bukan:</b> {bukan}</p>'
            f'<p class="catatan">{ket}</p></div>',
            unsafe_allow_html=True,
        )

st.markdown("")
st.markdown(
    "**Kekuatan bukti dari kasus abu Anak Krakatau:** tahap 1-2 kuat, tahap 3-4 sebagian, "
    "tahap 5 hanya kesamaan waktu, bukan sebab-akibat. Pola yang sama dipakai di sini, "
    "dengan batas yang sama."
)

# ------------------------------------------------------------------ prakiraan ringkas status
metrik = info.get("metrik")
prak = info.get("prakiraan")
with st.expander("Status prakiraan 30 hari"):
    if prak is None or len(prak) == 0:
        st.write("Prakiraan 30 hari tidak tersedia.")
    else:
        n_ok = int((prak["status"].astype(str) == "ok").sum())
        n_prov = prak.loc[prak["status"].astype(str) == "ok", "provinsi"].nunique()
        st.write(f"Prakiraan tersedia untuk {n_prov} provinsi ({n_ok} baris berstatus ok). "
                 "Minggu ke-3 mencakup H+15 s.d. H+21 dan minggu ke-4 H+22 s.d. H+30; "
                 "kategori bersifat relatif per provinsi dan peluangnya belum diverifikasi.")
    if metrik is None:
        st.write("Metrik evaluasi model tidak tersedia.")
    else:
        st.write("Hasil evaluasi ditampilkan apa adanya, termasuk bila model tidak lebih baik "
                 "dari pembanding. Rincian ada di halaman Prakiraan 30 Hari.")

# ------------------------------------------------------------------ keterbatasan
st.header("Keterbatasan")
batas = list(getattr(sr, "KETERBATASAN_UMUM", []) or [])
batas += [
    "Titik panas bukan kebakaran pasti dan tidak mengukur luas terbakar atau paparan asap.",
    "Satelit hanya VIIRS S-NPP; awan dan jadwal lintasan membuat sebagian kejadian tidak terlihat. "
    "FIRMS tidak mengukur awan; cloud_cover_mean hanya catatan bias, bukan koreksi.",
    "Cuaca dan angin hanya di titik pusat provinsi, bukan di lokasi api.",
    "Tidak ada data historis kualitas udara maupun kesehatan; tahap 4-5 berupa estimasi dan panduan umum.",
    "Skor Hulu dan Hilir adalah heuristik yang belum dikalibrasi, sehingga tidak dijumlahkan menjadi satu angka.",
]
if metrik and metrik.get("keterbatasan"):
    batas += list(metrik["keterbatasan"])
seen = set()
for b in batas:
    if b not in seen:
        seen.add(b)
        st.markdown(f"- {b}")

st.caption("Situs ini bersifat informasi dan penelitian, bukan peringatan resmi. "
           "Untuk keputusan keselamatan, ikuti BMKG, BNPB, dan dinas kesehatan setempat.")
