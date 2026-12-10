"""Prakiraan 30 hari, bahasa awam."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config as cfg
from src.data_live import muat_metrik, muat_prakiraan
from src.ui import hero

WARNA_KAT = {"Rendah": "#2e9d57", "Waspada": "#d6a400", "Siaga": "#e8751a", "Awas": "#cf3a1f"}
ARTI_KAT = {"Rendah": "Jumlah titik api diperkirakan di bawah kebiasaan provinsi ini.",
            "Waspada": "Mulai lebih banyak dari biasanya. Pantau terus.",
            "Siaga": "Diperkirakan banyak titik api dibanding kebiasaan provinsi ini.",
            "Awas": "Diperkirakan sangat banyak dibanding kebiasaan provinsi ini."}


def _kepercayaan(metrik) -> str | None:
    """Kalimat jujur dari hasil uji ulang (skenario konservatif harian + mingguan)."""
    if not metrik:
        return None
    hasil = []
    for h in metrik.get("harian", {}).values():
        r = h.get("tanpa_cuaca_depan_konservatif")
        if r and r.get("status") == "ok":
            hasil.append(bool(r.get("lebih_baik_dari_pembanding")))
    for r in metrik.get("mingguan", {}).values():
        if r and r.get("status") == "ok":
            hasil.append(bool(r.get("lebih_baik_dari_pembanding")))
    if not hasil:
        return None
    baik, n = sum(hasil), len(hasil)
    kal = (f"Saat diuji ulang pada data masa lalu, prakiraan ini lebih jitu daripada tebakan sederhana "
           f"(misalnya \"sama seperti kemarin\") pada **{baik} dari {n}** jangka waktu yang diuji.")
    if baik < n:
        kal += " Pada sisanya hasilnya tidak lebih baik, jadi anggap sebagai gambaran kasar saja."
    return kal


def halaman() -> None:
    hero("Perkiraan titik api 30 hari ke depan",
         "Gambaran kapan titik api diperkirakan makin banyak, per provinsi.")

    st.markdown(
        '<div class="info"><h4>🤖 Di mana machine learning dipakai?</h4>'
        "<p>Komputer mempelajari pola dari ±6 bulan data: jumlah titik api harian, hujan, kelembapan, suhu, dan angin "
        "di tiap provinsi. Dari pola itu, model <b>LightGBM</b> (salah satu teknik machine learning) menebak jumlah "
        "titik api hari-hari ke depan, <b>beserta rentang kemungkinannya</b> (bukan satu angka pasti).</p>"
        "<p>Ini bukan bola kristal: yang diperkirakan adalah <b>jumlah titik api yang terlihat satelit</b>, "
        "bukan luas kebakaran, bukan asap, dan bukan jumlah penderita sakit.</p></div>",
        unsafe_allow_html=True)

    prak = muat_prakiraan()
    if prak is None or prak.empty:
        st.warning("Data prakiraan belum tersedia. Coba lagi nanti.")
        return

    asal = pd.to_datetime(prak["tanggal_asal"].iloc[0]).date()
    umur = (cfg.hari_ini_wib() - asal).days
    if umur > 7:
        st.warning(f"⏳ Prakiraan ini dihitung dari data sampai **{asal.day}/{asal.month}/{asal.year}**. "
                   "Pembaruan data terbaru sedang diproses, jadi tanggal di grafik mungkin sebagian sudah lewat.")

    prov = sorted(prak["provinsi"].unique())
    awal = prov.index("Kalimantan Tengah") if "Kalimantan Tengah" in prov else 0
    pilih = st.selectbox("📍 Pilih provinsi", prov, index=awal)
    p = prak[prak["provinsi"] == pilih]

    # ---- 14 hari harian
    h = p[(p["jenis"] == "harian") & (p["status"] == "ok")].sort_values("tanggal_mulai")
    st.markdown(f"## 📅 14 hari ke depan: {pilih}")
    if h.empty:
        st.info("Data provinsi ini belum cukup untuk membuat prakiraan harian.")
    else:
        x = pd.to_datetime(h["tanggal_mulai"])
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=x, y=h["q90"], mode="lines", line=dict(width=0), hoverinfo="skip",
                                 showlegend=False))
        fig.add_trace(go.Scatter(x=x, y=h["q10"], mode="lines", line=dict(width=0), fill="tonexty",
                                 fillcolor="rgba(217,83,30,.18)", name="rentang kemungkinan",
                                 hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=x, y=h["q50"], mode="lines+markers", name="perkiraan tengah",
                                 line=dict(color="#d9531e", width=4), marker=dict(size=7),
                                 hovertemplate="%{x|%d %b}: sekitar %{y:.0f} titik api<extra></extra>"))
        fig.update_layout(height=340, margin=dict(l=0, r=0, t=10, b=0), yaxis_title="titik api per hari",
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                          legend=dict(orientation="h", y=1.12))
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Garis = perkiraan tengah. Area oranye = rentang yang kemungkinan besar mencakup "
                   "angka sebenarnya. Makin lebar areanya, makin tidak pasti.")

    # ---- minggu 3-4
    st.markdown("## 🗓️ Gambaran minggu ke-3 dan ke-4")
    kol = st.columns(2)
    for c, (jenis, judul) in zip(kol, (("minggu_3", "Minggu ke-3 (hari ke-15 s/d 21)"),
                                       ("minggu_4", "Minggu ke-4 (hari ke-22 s/d 30)"))):
        r = p[p["jenis"] == jenis]
        with c:
            if r.empty or r.iloc[0]["status"] != "ok" or pd.isna(r.iloc[0]["kategori"]):
                c.markdown(f'<div class="kartu minggu"><div class="kartu-judul">{judul}</div>'
                           '<div class="ket">Data belum cukup.</div></div>', unsafe_allow_html=True)
                continue
            r = r.iloc[0]
            kat = str(r["kategori"])
            st.markdown(
                f'<div class="kartu minggu"><div class="kartu-judul">{judul}</div>'
                f'<span class="kat" style="background:{WARNA_KAT.get(kat, "#6b7880")}">{kat}</span>'
                f'<div class="ket">{ARTI_KAT.get(kat, "")}</div>'
                f'<div class="ket">Perkiraan sekitar <b>{r["q50"]:.0f}</b> titik api dalam seminggu '
                f'(kisaran {r["q10"]:.0f} sampai {r["q90"]:.0f}).</div></div>', unsafe_allow_html=True)
    st.caption("Kategori dibandingkan dengan kebiasaan provinsi itu sendiri, bukan antarprovinsi. "
               "Untuk 2 minggu terakhir kami hanya memberi gambaran garis besar karena prakiraan harian "
               "sejauh itu tidak bisa dipercaya.")

    # ---- perbandingan provinsi
    st.markdown("## 🏆 Provinsi dengan perkiraan titik api terbanyak di minggu ke-3")
    w3 = prak[(prak["jenis"] == "minggu_3") & (prak["status"] == "ok")].nlargest(8, "q50")
    if len(w3):
        w3 = w3.sort_values("q50")
        fig2 = go.Figure(go.Bar(x=w3["q50"], y=w3["provinsi"], orientation="h", marker_color="#d9531e",
                                hovertemplate="%{y}: sekitar %{x:.0f} titik api<extra></extra>"))
        fig2.update_layout(height=320, margin=dict(l=0, r=0, t=10, b=0), xaxis_title="titik api per minggu",
                           paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig2, use_container_width=True)

    # ---- seberapa bisa dipercaya
    st.markdown("## 🎯 Seberapa bisa dipercaya?")
    kal = _kepercayaan(muat_metrik())
    st.markdown('<div class="info abu"><p>' + (kal or "Hasil uji ulang belum tersedia.") + "</p>"
                "<p>Model hanya melihat 6 bulan data dan cuaca satu titik per provinsi, sehingga pola musim "
                "penuh belum teramati. Gunakan sebagai <b>gambaran umum</b>, bukan jadwal pasti. "
                "Untuk keputusan keselamatan, ikuti BMKG dan BPBD.</p></div>", unsafe_allow_html=True)
