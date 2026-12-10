"""Halaman 3: Prakiraan 30 Hari + transparansi error backtesting. Skrip Streamlit, tidak untuk di-import."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

st.set_page_config(page_title="Prakiraan 30 Hari | Karhutla EWS", page_icon="📈", layout="wide")

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from src import data_loader as dl

TIDAK_ADA = "tidak ada data"
SKENARIO = [("cuaca_target_aktual_optimistis", "cuaca hari target aktual (optimistis)"),
            ("tanpa_cuaca_depan_konservatif", "tanpa cuaca ke depan (konservatif)")]
MINGGU = [("minggu_3", "Minggu 3 (H15-21)"), ("minggu_4", "Minggu 4 (H22-30)")]


def _f(x, d=1):
    try:
        if x is None or pd.isna(x):
            return TIDAK_ADA
        s = f"{float(x):,.{d}f}"
    except (TypeError, ValueError):
        return TIDAK_ADA
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _ya_tidak(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return TIDAK_ADA
    return "Ya" if bool(v) else "Tidak"


def _persen(v):
    try:
        if v is None or pd.isna(v):
            return TIDAK_ADA
        v = float(v)
    except (TypeError, ValueError):
        return TIDAK_ADA
    return f"{_f(v * 100 if v <= 1 else v, 0)}%"


def _baris_metrik(metrik):
    """Semua hasil backtesting apa adanya (termasuk yang tidak lebih baik dari pembanding)."""
    rows = []
    harian = (metrik or {}).get("harian") or {}
    for H in ("H+1", "H+7", "H+14"):
        for kunci, lab in SKENARIO:
            rows.append((f"Harian {H}", lab, (harian.get(H) or {}).get(kunci) or {}))
    mingguan = (metrik or {}).get("mingguan") or {}
    for kunci, lab in MINGGU:
        r = mingguan.get(kunci) or {}
        rows.append((lab, "agregat mingguan", r))
    out = []
    for hor, sk, r in rows:
        out.append({"Horizon": hor, "Skenario": sk, "Status": r.get("status", TIDAK_ADA), "n uji": r.get("n"),
                    "Lipat": r.get("n_lipat"), "MAE model": r.get("mae_model"), "MAE persisten": r.get("mae_persisten"),
                    "MAE rata-rata 7 hari": r.get("mae_rata7"), "Cakupan q10-q90": _persen(r.get("cakupan_q10_q90")),
                    "Lebih baik dari pembanding": _ya_tidak(r.get("lebih_baik_dari_pembanding"))})
    return pd.DataFrame(out)


def _daftar(x):
    if x is None:
        return []
    return [str(i) for i in x] if isinstance(x, (list, tuple)) else [str(x)]


def _provinsi_tanpa_data(prak):
    h = prak[prak["jenis"] == "harian"]
    return {p for p, g in h.groupby("provinsi") if not (g["status"] == "ok").any()}


# ---------------------------------------------------------------- halaman
dl.inject_css()
info = dl.muat_semua()
dl.banner_demo(info)

st.title("Prakiraan 30 Hari dan Transparansi Error")
st.markdown('<p class="lead">Hari 1 sampai 14 diprakirakan per hari dengan rentang ketidakpastian 10 sampai 90%. '
            'Hari 15 sampai 30 hanya diringkas per minggu dengan kategori relatif, karena prakiraan harian sejauh itu tidak jujur secara ilmiah.</p>',
            unsafe_allow_html=True)
st.info("Yang diprakirakan adalah **jumlah deteksi titik panas satelit**, bukan luas terbakar, bukan asap, dan bukan kasus ISPA. "
        "Titik panas hanya tahap 1 dari rantai lima tahap.")

prak = info.get("prakiraan")
metrik = info.get("metrik")

# ----- prakiraan per provinsi
if prak is None or len(prak) == 0:
    st.warning(f"Prakiraan: {TIDAK_ADA}. Berkas forecast_30d.parquet belum tersedia atau kosong.")
else:
    prak = prak.copy()
    for c in ("tanggal_mulai", "tanggal_akhir", "tanggal_asal"):
        if c in prak:
            prak[c] = pd.to_datetime(prak[c], errors="coerce")
    tanpa = _provinsi_tanpa_data(prak)
    h_ok = prak[(prak["jenis"] == "harian") & (prak["status"] == "ok")]
    urut = h_ok.groupby("provinsi")["q50"].sum().sort_values(ascending=False).index.tolist()
    provs = urut + sorted(set(prak["provinsi"]) - set(urut))
    p = st.selectbox("Provinsi", provs, format_func=lambda x: f"{x} ({TIDAK_ADA})" if x in tanpa else x)
    d = prak[prak["provinsi"] == p]
    asal = d["tanggal_asal"].dropna().max() if "tanggal_asal" in d else pd.NaT
    st.caption(f"Prakiraan dihitung dari data sampai {dl.tgl_id(asal) if pd.notna(asal) else TIDAK_ADA}. "
               "Urutan provinsi: dari total median harian terbesar.")

    h = d[(d["jenis"] == "harian") & (d["status"] == "ok")].sort_values("tanggal_mulai")
    st.subheader(f"Harian, 14 hari ke depan: {p}")
    if h.empty:
        st.warning(f"{p}: {TIDAK_ADA}. Data historis provinsi ini tidak cukup untuk model, jadi tidak ada angka yang ditampilkan.")
    else:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=h["tanggal_mulai"], y=h["q90"], mode="lines", line=dict(width=0), hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=h["tanggal_mulai"], y=h["q10"], mode="lines", line=dict(width=0), fill="tonexty",
                                 fillcolor="rgba(43,95,117,0.18)", name="rentang 10-90%", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=h["tanggal_mulai"], y=h["q50"], mode="lines+markers", line=dict(color="#2B5F75", width=2.5),
                                 name="median (q50)", customdata=np.stack([h["q10"], h["q90"]], axis=-1),
                                 hovertemplate="%{x|%d %b}<br>median %{y:.0f}<br>rentang %{customdata[0]:.0f} - %{customdata[1]:.0f}<extra></extra>"))
        fig.update_yaxes(title="jumlah deteksi titik panas per hari", rangemode="tozero")
        fig.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h", y=1.1))
        st.plotly_chart(fig, use_container_width=True)
        if "punya_cuaca" in h and not h["punya_cuaca"].fillna(False).all():
            st.caption("Sebagian hari prakiraan dibuat tanpa data cuaca ke depan; rentangnya sebaiknya dibaca lebih lebar dari yang tergambar.")
        with st.expander("Tabel harian"):
            t = h[["tanggal_mulai", "q10", "q50", "q90"]].rename(columns={"tanggal_mulai": "Tanggal", "q10": "q10", "q50": "q50 (median)", "q90": "q90"})
            t["Tanggal"] = t["Tanggal"].map(dl.tgl_id)
            st.dataframe(t, use_container_width=True, hide_index=True)

    st.subheader(f"Mingguan, hari 15 sampai 30: {p}")
    m = d[d["jenis"].isin(["minggu_3", "minggu_4"])].sort_values("jenis")
    if m.empty or not (m["status"] == "ok").any():
        st.warning(f"{p}: {TIDAK_ADA} untuk prakiraan mingguan.")
    else:
        kiri, kanan = st.columns([1, 1])
        ok = m[m["status"] == "ok"]
        lab = {"minggu_3": "Minggu 3 (H15-21)", "minggu_4": "Minggu 4 (H22-30)"}
        with kiri:
            fb = go.Figure(go.Bar(x=[lab[j] for j in ok["jenis"]], y=ok["q50"], marker_color="#2B5F75",
                                  error_y=dict(type="data", symmetric=False, array=(ok["q90"] - ok["q50"]).values,
                                               arrayminus=(ok["q50"] - ok["q10"]).values),
                                  hovertemplate="%{x}<br>median %{y:.0f}<extra></extra>"))
            fb.update_yaxes(title="total deteksi per minggu", rangemode="tozero")
            fb.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10))
            st.plotly_chart(fb, use_container_width=True)
            st.caption("Batang = median, garis = rentang 10-90%.")
        with kanan:
            kolom_p = [("p_rendah", "Rendah", "#9ca3af"), ("p_waspada", "Waspada", "#fcbf49"), ("p_siaga", "Siaga", "#f77f00"), ("p_awas", "Awas", "#d62828")]
            fp = go.Figure()
            for k, nm, w in kolom_p:
                if k in ok:
                    fp.add_trace(go.Bar(y=[lab[j] for j in ok["jenis"]], x=ok[k] * 100, name=nm, orientation="h", marker_color=w,
                                        hovertemplate=f"{nm}: " + "%{x:.0f}%<extra></extra>"))
            fp.update_layout(barmode="stack", height=320, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h", y=1.15))
            fp.update_xaxes(title="peluang kategori (%), belum diverifikasi", range=[0, 100])
            fp.update_yaxes(autorange="reversed")
            st.plotly_chart(fp, use_container_width=True)
        tab = []
        for r in m.itertuples():
            tab.append({"Minggu": lab.get(r.jenis, r.jenis), "Periode": f"{dl.tgl_id(r.tanggal_mulai)} - {dl.tgl_id(r.tanggal_akhir)}" if pd.notna(r.tanggal_mulai) else TIDAK_ADA,
                        "Status": r.status, "Median (q50)": _f(r.q50, 0), "Rentang q10-q90": f"{_f(r.q10, 0)} - {_f(r.q90, 0)}" if r.status == "ok" else TIDAK_ADA,
                        "Kategori relatif": (r.kategori if r.status == "ok" and isinstance(r.kategori, str) else TIDAK_ADA),
                        "Ambang waspada/siaga/awas": f"{_f(getattr(r, 'ambang_waspada', None), 0)} / {_f(getattr(r, 'ambang_siaga', None), 0)} / {_f(getattr(r, 'ambang_awas', None), 0)}"})
        st.dataframe(pd.DataFrame(tab), use_container_width=True, hide_index=True)
        st.caption("Kategori bersifat **relatif terhadap provinsi itu sendiri** (ambang dari sebarannya), bukan skala bahaya nasional. "
                   "Peluang kategori belum diverifikasi dan belum dikalibrasi.")

# ----- metrik backtesting
st.subheader("Seberapa baik model ini? (backtesting apa adanya)")
if not metrik:
    st.warning(f"Metrik backtesting: {TIDAK_ADA}. Tanpa metrik, prakiraan di atas tidak boleh dianggap teruji.")
else:
    if metrik.get("demo"):
        st.caption("Metrik ini bagian dari data DEMO, bukan hasil uji nyata.")
    tm = _baris_metrik(metrik)
    ok_rows = tm[tm["Status"] == "ok"]
    ya = int((ok_rows["Lebih baik dari pembanding"] == "Ya").sum())
    tdk = int((ok_rows["Lebih baik dari pembanding"] == "Tidak").sum())
    st.markdown(f"Dari **{len(ok_rows)}** hasil uji yang valid, model lebih baik dari pembanding pada **{ya}** dan tidak lebih baik pada **{tdk}**. "
                f"Sisanya ({len(tm) - len(ok_rows)} baris) {TIDAK_ADA}.")
    if tdk:
        st.warning("Pada sebagian horizon model tidak mengalahkan tebakan sederhana (persisten atau rata-rata 7 hari). "
                   "Itu hasil yang sah dan ditampilkan apa adanya.")
    st.dataframe(tm, use_container_width=True, hide_index=True,
                 column_config={"MAE model": st.column_config.NumberColumn(format="%.1f"),
                                "MAE persisten": st.column_config.NumberColumn(format="%.1f"),
                                "MAE rata-rata 7 hari": st.column_config.NumberColumn(format="%.1f")})
    st.caption("Sel angka yang kosong = tidak ada data. MAE = rata-rata galat absolut, dalam deteksi per provinsi per hari (harian) atau per minggu (mingguan); lebih rendah lebih baik. "
               "Cakupan q10-q90 yang ideal sekitar 80%. Skenario “optimistis” memakai cuaca hari target yang sebenarnya, jadi tidak mencerminkan kondisi prakiraan nyata; "
               "skenario “konservatif” tanpa cuaca ke depan lebih dekat ke penggunaan sebenarnya.")
    meta = [("Dibuat (WIB)", metrik.get("dibuat_wib")), ("Tanggal asal data", metrik.get("tanggal_asal")),
            ("Hari data tertinggal", metrik.get("hari_data_tertinggal")), ("Hari sah dipakai", metrik.get("hari_sah")),
            ("Titik di luar poligon", metrik.get("titik_di_luar_poligon")), ("Satuan", metrik.get("satuan"))]
    st.caption(" | ".join(f"{k}: {v if v not in (None, '') else TIDAK_ADA}" for k, v in meta))
    dipakai, keluar = metrik.get("provinsi_dipakai"), metrik.get("provinsi_dikeluarkan")
    if keluar:
        st.caption(f"Provinsi dikeluarkan dari model ({len(keluar)}): {', '.join(map(str, keluar))}. Untuk provinsi ini tidak ada prakiraan.")
    if dipakai:
        st.caption(f"Provinsi dipakai: {len(dipakai)}.")

# ----- keterbatasan
st.subheader("Keterbatasan")
st.markdown(
    "- **Yang diprakirakan hanya deteksi satelit**, bukan luas terbakar, asap, atau dampak kesehatan.\n"
    "- **Satu musim, sekitar 180 hari data.** Model belum pernah melihat musim lain; lonjakan mendadak sulit diramal.\n"
    "- **Awan** menutupi deteksi dan tidak diukur oleh FIRMS: angka rendah bukan bukti tanpa api.\n"
    "- **Cuaca hanya di titik tengah provinsi** (kasar), bukan per kabupaten.\n"
    "- **M3 = hari 15 sampai 21, M4 = hari 22 sampai 30.** Kategori relatif per provinsi; peluang belum diverifikasi.")
for k in _daftar((metrik or {}).get("keterbatasan")):
    st.markdown(f"- {k}")
with st.expander("Status berkas data"):
    st.dataframe(pd.DataFrame(dl.status_berkas(info)), use_container_width=True, hide_index=True)
