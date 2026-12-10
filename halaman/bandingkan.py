"""Bandingkan 2-3 lokasi berdampingan."""
import plotly.graph_objects as go
import streamlit as st

from src.analisis import ringkas_lokasi
from src.data_live import titik_api
from src.lokasi import pilih_lokasi
from src.ui import STATUS, STATUS_WARNA, hero, mata_angin

DEFAULT = ["Pekanbaru", "Palangka Raya", "Yogyakarta"]
GARIS = ["#d9531e", "#1d6f8a", "#6a994e"]


def _pil(level):
    if level is None:
        return '<span class="pil" style="background:#6b7880">Belum pasti</span>'
    return f'<span class="pil" style="background:{STATUS_WARNA[level]}">{STATUS[level]}</span>'


def halaman() -> None:
    hero("Bandingkan udara antar tempat",
         "Pilih dua atau tiga lokasi, lihat mana yang udaranya lebih baik sekarang.")
    jumlah = st.radio("Jumlah lokasi", [2, 3], horizontal=True)
    kol = st.columns(jumlah)
    lokasi = []
    for i, c in enumerate(kol):
        with c:
            lokasi.append(pilih_lokasi(f"cmp{i}", DEFAULT[i], f"Lokasi {i + 1}"))
    lokasi = [l for l in lokasi if l]
    if len(lokasi) < 2:
        st.info("Isi minimal dua lokasi yang valid.")
        return

    api, info = titik_api()
    R = [ringkas_lokasi(n, la, lo, api, info) for n, la, lo in lokasi]

    # ---- kesimpulan
    ber_aqi = [r for r in R if r["aqi"] is not None]
    if len(ber_aqi) >= 2:
        ber_aqi.sort(key=lambda r: r["aqi"])
        a, z = ber_aqi[0], ber_aqi[-1]
        selisih = z["aqi"] - a["aqi"]
        if selisih < 10:
            kal = f"Kualitas udara di semua lokasi **hampir sama** (AQI {a['aqi']:.0f}–{z['aqi']:.0f})."
        else:
            kal = (f"Udara paling baik di **{a['nama'].split(',')[0]}** (AQI {a['aqi']:.0f}), "
                   f"paling buruk di **{z['nama'].split(',')[0]}** (AQI {z['aqi']:.0f}).")
        st.success(kal)
    else:
        st.info("Data kualitas udara belum lengkap untuk perbandingan.")

    # ---- tabel
    min_aqi = min((r["aqi"] for r in R if r["aqi"] is not None), default=None)
    def sel(r, isi, terbaik=False):
        return f'<td class="{"terbaik" if terbaik else ""}">{isi}</td>'
    baris = []
    baris.append(("Status", [sel(r, _pil(r["level"])) for r in R]))
    baris.append(("Indeks udara (AQI)", [sel(
        r, (f'<span style="color:{r["ka"]["warna"]};font-weight:800">{r["aqi"]:.0f}</span> · {r["ka"]["label"]}'
            if r["aqi"] is not None else "tidak ada data"),
        terbaik=(r["aqi"] is not None and r["aqi"] == min_aqi)) for r in R]))
    baris.append(("Partikel halus PM2.5", [sel(r, f'{r["udara"]["pm2_5"]:.0f} µg/m³'
                                               if r["udara"] and r["udara"]["pm2_5"] is not None else "-") for r in R]))
    baris.append(("Angin", [sel(r, (f'{r["kec"]:.0f} km/jam, {r["info_angin"]["label"].lower()}<br>'
                                    f'dari {mata_angin(r["asal"])}') if r["cuaca"] else "-") for r in R]))
    baris.append(("Titik api terdekat", [sel(r, (f'{r["terdekat"]:.0f} km' if r["terdekat"] is not None
                                                 else "> 200 km") if r["api_segar"] else "data belum tersedia")
                                         for r in R]))
    baris.append(("Titik api di arah angin", [sel(r, (f'{r["n_hulu"]} titik' if r["n_hulu"] is not None else "-"))
                                              for r in R]))
    baris.append(("Suhu · kelembapan", [sel(r, (f'{r["cuaca"]["temperature_2m"]:.0f} °C · '
                                                f'{r["cuaca"]["relative_humidity_2m"]:.0f}%') if r["cuaca"] else "-")
                                        for r in R]))
    kepala = "".join(f"<th>{r['nama']}</th>" for r in R)
    isi = "".join(f'<tr><td class="baris">{b}</td>{"".join(c)}</tr>' for b, c in baris)
    st.markdown(f'<table class="banding"><tr><th></th>{kepala}</tr>{isi}</table>', unsafe_allow_html=True)
    st.caption("Sel hijau = nilai terbaik. Angin, udara, dan cuaca adalah perkiraan model untuk titik lokasi "
               "(resolusi sekitar 10 km), bukan alat ukur di tempat.")

    # ---- grafik
    st.markdown("## 📈 PM2.5 kemarin sampai besok")
    fig = go.Figure()
    for i, r in enumerate(R):
        if r["udara"] is not None and len(r["udara"]["per_jam"].dropna()):
            j = r["udara"]["per_jam"].dropna()
            fig.add_trace(go.Scatter(x=j["waktu"], y=j["pm2_5"], mode="lines", name=r["nama"].split(",")[0],
                                     line=dict(color=GARIS[i], width=3)))
    fig.update_layout(height=320, margin=dict(l=0, r=0, t=10, b=0), yaxis_title="µg/m³",
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      legend=dict(orientation="h", y=1.12))
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Garis lebih rendah = udara lebih bersih. Di atas sekitar 55 µg/m³ udara tidak sehat bagi semua orang.")

    st.markdown('<div class="info"><p>Ingin tahu <b>jam berapa</b> udara di salah satu lokasi ini paling bersih? '
                "Buka halaman <b>Jam Terbaik</b> di menu kiri.</p></div>", unsafe_allow_html=True)
