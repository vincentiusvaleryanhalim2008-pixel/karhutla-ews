"""Halaman 2: Peta Koridor Asap (Pengirim vs Penerima). Skrip Streamlit, tidak untuk di-import."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

st.set_page_config(page_title="Peta Koridor Asap | Karhutla EWS", page_icon="🌫️", layout="wide")

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import folium
from streamlit_folium import st_folium

from src import config as cfg
from src import data_loader as dl
from src import spatial_risk as sr

TIDAK_ADA = "tidak ada data"


def _f(x, d=1):
    """Format angka gaya Indonesia; 'tidak ada data' bila kosong."""
    try:
        if x is None or pd.isna(x):
            return TIDAK_ADA
        s = f"{float(x):,.{d}f}"
    except (TypeError, ValueError):
        return TIDAK_ADA
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _daftar(x):
    if x is None:
        return []
    return [str(i) for i in x] if isinstance(x, (list, tuple)) else [str(x)]


def _siapkan_matriks(M, semua=False):
    """Buang baris/kolom tanpa skor positif (kecuali semua=True), urutkan dari jumlah terbesar. NaN tetap NaN."""
    M = M.astype(float)
    if semua:
        return M
    baris = M.sum(axis=1, skipna=True)
    kolom = M.sum(axis=0, skipna=True)
    M = M.loc[baris[baris > 0].sort_values(ascending=False).index, kolom[kolom > 0].sort_values(ascending=False).index]
    return M


def _tepi(M, pusat, top_n):
    """Pasangan pengirim->penerima (tanpa diagonal) dengan skor > 0, terbesar dulu."""
    out = []
    for p in M.index:
        for q in M.columns:
            if p == q or p not in pusat or q not in pusat:
                continue
            v = M.loc[p, q]
            if pd.notna(v) and float(v) > 0:
                out.append((p, q, float(v)))
    out.sort(key=lambda e: -e[2])
    return out[:top_n]


def _warna_peran(peran):
    t = str(peran).lower()
    if "pengirim" in t and "penerima" in t:
        return "#7c3aed"
    if "pengirim" in t:
        return "#d62828"
    if "penerima" in t:
        return "#1d4ed8"
    return "#6c757d"


@st.cache_data(show_spinner="Menghitung matriks pengirim-penerima...", ttl=3600)
def _hitung_matriks(_data, kunci):
    return sr.matriks_pengirim_penerima(data=_data)


def _peta(M, ringkasan, top_n):
    fm = folium.Map(location=[-2.5, 115.0], zoom_start=5, tiles="OpenStreetMap", control_scale=True)
    tepi = _tepi(M, cfg.PUSAT_PROV, top_n)
    if tepi:
        smaks = tepi[0][2]
        g = folium.FeatureGroup(name="Koridor pengirim → penerima (skor relatif)", show=True).add_to(fm)
        for p, q, s in tepi:
            la1, lo1 = cfg.PUSAT_PROV[p]
            la2, lo2 = cfg.PUSAT_PROV[q]
            garis = folium.PolyLine([(la1, lo1), (la2, lo2)], color="#d62828", weight=1.5 + 6 * s / smaks,
                                    opacity=0.30 + 0.55 * s / smaks,
                                    tooltip=f"{p} → {q}: skor relatif {_f(s, 2)}").add_to(g)
            try:
                from folium.plugins import PolyLineTextPath
                PolyLineTextPath(garis, "      ►      ", repeat=True, offset=6,
                                 attributes={"fill": "#7f1d1d", "font-size": "13"}).add_to(g)
            except Exception:
                pass
    if ringkasan is not None and len(ringkasan):
        g2 = folium.FeatureGroup(name="Provinsi (ukuran = titik panas dalam jendela, warna = peran)", show=True).add_to(fm)
        n_maks = pd.to_numeric(ringkasan.get("n_titik_72j"), errors="coerce").max() if "n_titik_72j" in ringkasan else np.nan
        for prov, r in ringkasan.iterrows():
            if prov not in cfg.PUSAT_PROV:
                continue
            n = pd.to_numeric(r.get("n_titik_72j"), errors="coerce")
            rad = 5 + 18 * np.sqrt(n / n_maks) if pd.notna(n) and pd.notna(n_maks) and n_maks > 0 else 5
            html = (f"<b>{prov}</b><br>Peran: {r.get('peran', TIDAK_ADA)}<br>Titik panas (jendela): {_f(n, 0)}<br>"
                    f"Kirim ke luar (skor relatif): {_f(r.get('kirim_ke_luar'), 2)}<br>Terima dari luar (skor relatif): {_f(r.get('terima_dari_luar'), 2)}<br>"
                    f"<i>Titik tengah provinsi perkiraan, bukan lokasi api.</i>")
            folium.CircleMarker(cfg.PUSAT_PROV[prov], radius=float(rad), color="white", weight=1.5, fill=True,
                                fill_color=_warna_peran(r.get("peran")), fill_opacity=0.85, tooltip=prov,
                                popup=folium.Popup(html, max_width=300)).add_to(g2)
    leg = ("<div><span style='color:#d62828'>●</span> pengirim &nbsp; <span style='color:#1d4ed8'>●</span> penerima &nbsp; "
           "<span style='color:#7c3aed'>●</span> keduanya &nbsp; <span style='color:#6c757d'>●</span> lainnya/tanpa data</div>"
           "<div style='margin-top:4px;color:#64748b'>Garis = skor relatif antar titik tengah provinsi, BUKAN lintasan atau konsentrasi asap.</div>")
    fm.get_root().html.add_child(folium.Element(
        f"<div style='position:fixed;bottom:12px;left:12px;z-index:9999;background:white;padding:6px 10px;font-size:11px;"
        f"border-radius:6px;box-shadow:0 1px 4px #0004;max-width:320px'>{leg}</div>"))
    folium.LayerControl(collapsed=True).add_to(fm)
    return fm, len(tepi)


# ---------------------------------------------------------------- halaman
dl.inject_css()
info = dl.muat_semua()
dl.banner_demo(info)

st.title("Peta Koridor Asap: Pengirim vs Penerima")
st.markdown('<p class="lead">Provinsi mana yang titik panasnya berpotensi “mengirim” asap ke provinsi lain, dan provinsi mana yang berpotensi '
            '“menerima”, menurut jarak dan arah angin. Angkanya skor relatif antar provinsi, bukan ukuran konsentrasi asap.</p>',
            unsafe_allow_html=True)
st.info("Halaman ini hanya menjangkau tahap 1 sampai 3 (titik panas, arah angin, paparan wilayah menurut sektor). "
        "Kualitas udara permukaan (tahap 4) dan dampak kesehatan (tahap 5) tidak diukur di sini.")

data = info.get("data") or {}
hs = data.get("hs")
kunci = (str(data.get("ref")), None if hs is None else len(hs), bool(info.get("demo")))
try:
    matriks, ringkasan, meta = _hitung_matriks(data, kunci)
except Exception as e:
    matriks, ringkasan, meta = None, None, {"status": "gagal_hitung", "catatan": [f"Perhitungan gagal: {type(e).__name__}"]}
meta = meta or {}

jam = meta.get("jam")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Jendela titik panas", f"{_f(jam, 0)} jam" if jam is not None else TIDAK_ADA)
c2.metric("Titik dipakai", dl.fmt_int(meta.get("n_titik")))
c3.metric("Titik tanpa provinsi", dl.fmt_int(meta.get("n_titik_tanpa_provinsi")))
c4.metric("Penerima dgn angin cadangan", dl.fmt_int(meta.get("n_penerima_angin_cadangan")))
status = meta.get("status")
if status and status != "ok":
    st.warning(f"Status perhitungan: **{status}**. Hasil di bawah (jika ada) hanya sebagian atau batas bawah.")
for c in _daftar(meta.get("catatan")):
    st.caption(c)

if matriks is None or len(matriks) == 0:
    st.info(f"Matriks pengirim-penerima: {TIDAK_ADA}. Ini berarti perhitungan tidak bisa dilakukan dengan data yang ada, "
            "bukan berarti tidak ada api atau asap.")
    with st.expander("Status berkas data"):
        st.dataframe(pd.DataFrame(dl.status_berkas(info)), use_container_width=True, hide_index=True)
    st.stop()

tab_peta, tab_matriks, tab_peran, tab_baca = st.tabs(["Peta koridor", "Matriks", "Peran per provinsi", "Cara membaca & batas"])

with tab_peta:
    n_tepi_maks = len(_tepi(matriks, cfg.PUSAT_PROV, 10_000))
    if n_tepi_maks == 0:
        st.info("Tidak ada pasangan pengirim → penerima dengan skor di atas nol pada jendela ini. "
                "Ini bukan bukti tidak ada api; periksa cakupan data di tab terakhir.")
    top_n = st.slider("Jumlah koridor terkuat yang digambar", 5, max(6, min(60, n_tepi_maks or 6)), min(20, max(5, n_tepi_maks or 5)))
    fm, n_gbr = _peta(matriks, ringkasan, top_n)
    st_folium(fm, height=580, use_container_width=True, returned_objects=[], key="peta_koridor")
    st.caption(f"{n_gbr} koridor digambar. Ketebalan garis = skor relatif; panah menunjuk arah pengirim → penerima. "
               "Posisi memakai titik tengah provinsi (kasar), bukan lokasi api.")

with tab_matriks:
    semua = st.checkbox("Tampilkan semua provinsi (termasuk yang tanpa skor)", value=False)
    Z = _siapkan_matriks(matriks, semua)
    if Z.empty:
        st.info("Tidak ada baris atau kolom dengan skor di atas nol. Sel kosong berarti tidak ada data, bukan nol.")
    else:
        fig = go.Figure(go.Heatmap(z=Z.values, x=list(Z.columns), y=list(Z.index), colorscale="YlOrRd", zmin=0, hoverongaps=False,
                                   colorbar=dict(title="skor relatif"),
                                   hovertemplate="Pengirim: %{y}<br>Penerima: %{x}<br>Skor relatif: %{z:.2f}<extra></extra>"))
        fig.update_yaxes(autorange="reversed", title="pengirim (sumber titik panas)")
        fig.update_xaxes(title="penerima (di hilir angin)", tickangle=-45)
        fig.update_layout(height=max(380, 28 * len(Z.index) + 170), margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Warna lebih tua = skor relatif lebih tinggi. Sel yang kosong = tidak ada data. Skor belum dikalibrasi dan belum diuji terhadap kejadian asap nyata.")

with tab_peran:
    if ringkasan is None or len(ringkasan) == 0:
        st.info(f"Ringkasan peran: {TIDAK_ADA}.")
    else:
        if "peran" in ringkasan:
            hit = ringkasan["peran"].fillna(TIDAK_ADA).value_counts()
            st.markdown(" · ".join(f"**{k}**: {v} provinsi" for k, v in hit.items()))
        nama = {"n_titik_72j": "Titik panas (jendela)", "kirim_ke_luar": "Kirim ke luar (relatif)", "lokal": "Lokal (relatif)",
                "terima_dari_luar": "Terima dari luar (relatif)", "peran": "Peran"}
        tabel = ringkasan[[c for c in nama if c in ringkasan.columns]].rename(columns=nama)
        if "Kirim ke luar (relatif)" in tabel:
            tabel = tabel.sort_values("Kirim ke luar (relatif)", ascending=False)
        cfgk = {c: st.column_config.NumberColumn(format="%.2f") for c in tabel.columns if c not in ("Peran", "Titik panas (jendela)")}
        st.dataframe(tabel, use_container_width=True, column_config=cfgk)
        st.caption("Sel kosong = tidak ada data. “Peran” adalah ringkasan skor relatif, bukan fakta lapangan.")

with tab_baca:
    st.markdown(
        "- **Skor relatif.** Angka hanya membandingkan pasangan provinsi pada jendela yang sama. Bukan µg/m³, bukan peluang asap sampai.\n"
        "- **Heuristik belum dikalibrasi.** Rumus mengikuti logika sektor abu Anak Krakatau (jarak dan arah angin) dan belum diuji terhadap data asap nyata.\n"
        "- **Titik tengah provinsi kasar.** Pengirim dan penerima diwakili satu titik per provinsi; angin juga diambil di titik itu. Provinsi luas bisa meleset.\n"
        "- **Angin cadangan.** Bila data angin gagal, arah tetap dipakai sebagai cadangan; jumlahnya ditampilkan di atas.\n"
        "- **Titik panas bukan api pasti.** Satelit mendeteksi anomali panas; awan bisa menutupi, dan nol deteksi saat berawan bukan bukti tanpa api.\n"
        "- **Tidak membuktikan asap sampai** ke provinsi penerima, apalagi dampak kesehatan.")
    for k in _daftar(getattr(sr, "KETERBATASAN_UMUM", None)):
        st.markdown(f"- {k}")
    with st.expander("Status berkas data"):
        st.dataframe(pd.DataFrame(dl.status_berkas(info)), use_container_width=True, hide_index=True)
