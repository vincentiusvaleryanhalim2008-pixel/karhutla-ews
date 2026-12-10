"""Jam terbaik per kegiatan dari prakiraan AQI per jam."""
import plotly.graph_objects as go
import streamlit as st

from src.data_live import prakiraan_jam
from src.lokasi import pilih_lokasi
from src.ui import KATEGORI_AQI, hero, kategori_aqi
from src.waktu_terbaik import AKTIVITAS, cari_jendela, label_hari, label_jendela, terbersih_terkotor


def halaman() -> None:
    hero("Jam berapa udara paling bersih?",
         "Pilih tempatmu, lihat waktu terbaik untuk olahraga, anak bermain, menjemur, dan lainnya.")
    lok = pilih_lokasi("q_jam", "Palangka Raya", "📍 Lokasi (kota, kabupaten, kecamatan, desa)")
    if not lok:
        return
    nama, lat, lon = lok
    data = prakiraan_jam(lat, lon)
    if data is None:
        st.warning("Prakiraan udara per jam belum bisa diambil. Coba lagi sebentar.")
        return
    df, now, zona = data["df"], data["sekarang"], data["zona"]
    st.caption(f"Semua jam memakai waktu lokal ({zona}). Prakiraan 48 jam ke depan untuk **{nama}**.")

    bersih, kotor = terbersih_terkotor(df, now)
    if bersih is not None:
        c1, c2 = st.columns(2)
        kb, kk = kategori_aqi(bersih["aqi"]), kategori_aqi(kotor["aqi"])
        c1.markdown(f'<div class="kartu"><div class="kartu-judul">✨ Paling bersih (jam 04–21)</div>'
                    f'<div class="angka" style="color:{kb["warna"]}">{bersih["aqi"]:.0f}'
                    f'<span class="satuan"> AQI</span></div><div class="ket">{label_hari(bersih["waktu"], now)}, '
                    f'{bersih["waktu"]:%H.%M} · {kb["label"]}</div></div>', unsafe_allow_html=True)
        c2.markdown(f'<div class="kartu"><div class="kartu-judul">😷 Paling kotor (jam 04–21)</div>'
                    f'<div class="angka" style="color:{kk["warna"]}">{kotor["aqi"]:.0f}'
                    f'<span class="satuan"> AQI</span></div><div class="ket">{label_hari(kotor["waktu"], now)}, '
                    f'{kotor["waktu"]:%H.%M} · {kk["label"]}</div></div>', unsafe_allow_html=True)

    st.markdown("## 🗓️ Waktu terbaik untuk tiap kegiatan")
    hasil = {k: cari_jendela(df, now, a) for k, a in AKTIVITAS.items()}
    kunci = list(AKTIVITAS)
    for baris in (kunci[:3], kunci[3:]):
        kol = st.columns(3)
        for c, k in zip(kol, baris):
            a, j = AKTIVITAS[k], hasil[k]
            with c:
                if j:
                    kat = kategori_aqi(j["aqi_rata"])
                    catatan = ("Kondisi ideal." if j["tier"] == 0 else
                               "Masih dapat diterima; kelompok sensitif tetap hati-hati.")
                    st.markdown(
                        f'<div class="kegiatan"><div class="nm">{a["ikon"]} {a["nama"]}</div>'
                        f'<div class="wkt">{label_jendela(j, now)}</div>'
                        f'<div class="sub">AQI rata-rata <b style="color:{kat["warna"]}">{j["aqi_rata"]:.0f}</b> '
                        f'({kat["label"]}) · durasi {a["durasi"]} jam<br>{catatan}</div></div>',
                        unsafe_allow_html=True)
                else:
                    st.markdown(
                        f'<div class="kegiatan"><div class="nm">{a["ikon"]} {a["nama"]}</div>'
                        f'<div class="wkt" style="color:#cf3a1f">Belum ada waktu yang cocok</div>'
                        f'<div class="sub">Dalam 48 jam ke depan syarat udara/cuaca tidak terpenuhi. '
                        f'Sebaiknya lakukan di dalam ruangan atau tunda.</div></div>', unsafe_allow_html=True)

    st.markdown("## 📊 Grafik kualitas udara per jam")
    pilih = st.selectbox("Sorot waktu terbaik untuk:", ["(tidak ada)"] + kunci,
                         format_func=lambda k: k if k == "(tidak ada)" else f'{AKTIVITAS[k]["ikon"]} {AKTIVITAS[k]["nama"]}')
    awal = now.floor("h")
    d = df[(df["waktu"] >= awal) & (df["waktu"] < awal + __import__("pandas").Timedelta(hours=48))]
    warna = [kategori_aqi(v)["warna"] for v in d["aqi"]]
    fig = go.Figure(go.Bar(
        x=d["waktu"], y=d["aqi"], marker_color=warna,
        customdata=d[["pm2_5", "suhu", "hujan"]].values,
        hovertemplate="%{x|%a %H.%M}<br>AQI %{y:.0f}<br>PM2.5 %{customdata[0]:.0f} µg/m³"
                      "<br>Suhu %{customdata[1]:.0f} °C · peluang hujan %{customdata[2]:.0f}%<extra></extra>"))
    for batas, lab in ((50, "Baik"), (100, "Sedang"), (150, "Tidak sehat (rentan)")):
        fig.add_hline(y=batas, line_dash="dot", line_color="#9aa7ab", annotation_text=lab,
                      annotation_position="top left", annotation_font_size=10)
    if pilih != "(tidak ada)" and hasil[pilih]:
        j = hasil[pilih]
        fig.add_vrect(x0=j["mulai"], x1=j["selesai"], fillcolor="#1d6f8a", opacity=0.22, line_width=2,
                      line_color="#1d6f8a", annotation_text="waktu terbaik", annotation_position="top")
    fig.update_layout(height=380, margin=dict(l=0, r=0, t=20, b=0), yaxis_title="Indeks udara (AQI)",
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", bargap=0.1)
    st.plotly_chart(fig, use_container_width=True)
    legenda = " ".join(f'<span class="pil" style="background:{w}">{l}</span>'
                       for _, l, w, _, _ in KATEGORI_AQI[:5])
    st.markdown(legenda, unsafe_allow_html=True)
    st.caption("Batang = indeks udara tiap jam. Makin rendah makin bersih. Arahkan kursor untuk melihat PM2.5, suhu, "
               "dan peluang hujan.")

    st.markdown(
        '<div class="info abu"><h4>Catatan</h4><p>Ini <b>prakiraan model atmosfer</b> (Open-Meteo/CAMS), '
        "bukan hasil machine learning situs ini dan bukan pengukuran sensor. Prakiraan bisa meleset, apalagi saat "
        "ada kebakaran mendadak. Ambang AQI tiap kegiatan adalah panduan sederhana mengacu kategori US AQI; "
        "penderita asma, jantung, ibu hamil, lansia, dan anak-anak sebaiknya lebih berhati-hati dan mengikuti "
        "saran dokter.</p></div>", unsafe_allow_html=True)
