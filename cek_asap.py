"""Beranda: Cek Asap di Sekitarmu."""
import folium
import numpy as np
import plotly.graph_objects as go
import requests
import streamlit as st
from streamlit_folium import st_folium

from src.data_live import (angin_kisi, cari_tempat, cuaca_sekarang, titik_api, udara, umur_data_hari)
from src.geo_utils import tujuan_km
from src.peta_dasar import peta_folium
from src.ui import (STATUS, hero, info_angin, kartu, angka_besar, kartu_status, kategori_aqi, kompas_svg,
                    mata_angin, skala_angin_html)

CONTOH = ["Palangka Raya", "Pekanbaru", "Jambi", "Pontianak", "Palembang", "Banjarmasin"]


def _hav(lat, lon, la, lo):
    p1, p2 = np.radians(lat), np.radians(la)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lo - lon) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(a))


def _bearing(lat, lon, la, lo):
    p1, p2, dl = np.radians(lat), np.radians(la), np.radians(lo - lon)
    x = np.sin(dl) * np.cos(p2)
    y = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl)
    return (np.degrees(np.arctan2(x, y)) + 360) % 360


def _pilih(nama):
    st.session_state["q"] = nama


def halaman() -> None:
    hero("Apakah udara di tempatmu aman hari ini?",
         "Ketik nama kotamu. Kami cek titik api, arah dan kekuatan angin, serta kualitas udara.")

    st.session_state.setdefault("q", "Palangka Raya")
    st.text_input("🔍 Nama kota atau kabupaten", key="q", placeholder="contoh: Pekanbaru")
    kol = st.columns(len(CONTOH))
    for c, n in zip(kol, CONTOH):
        c.button(n, on_click=_pilih, args=(n,), use_container_width=True)

    nama = st.session_state["q"].strip()
    if not nama:
        st.info("Ketik nama kota untuk mulai.")
        return
    try:
        tempat = cari_tempat(nama)
    except requests.RequestException:
        st.error("Pencarian tempat sedang bermasalah. Coba lagi sebentar.")
        return
    if not tempat:
        st.warning("Tempat tidak ditemukan. Coba nama kota lain atau ejaan berbeda.")
        return
    t = tempat[0]
    if len(tempat) > 1:
        t = st.selectbox("Maksud kamu yang mana?", tempat,
                         format_func=lambda x: f"{x['name']}, {x.get('admin1', '')}")
    lat, lon = float(t["latitude"]), float(t["longitude"])
    wilayah = f"{t['name']}, {t.get('admin1', '')}".strip(", ")

    cu = cuaca_sekarang(lat, lon)
    ud = udara(lat, lon)
    api, info_api = titik_api()
    umur = umur_data_hari(info_api)
    api_segar = api is not None and umur is not None and umur <= 2

    # ---------------------------------------------------------------- hitung titik api
    n10 = n25 = n50 = n_hulu = 0
    terdekat = hulu_dekat = None
    dekat = None
    asal = cu["wind_direction_10m"] if cu else None
    kec = cu["wind_speed_10m"] if cu else None
    if api_segar:
        d = _hav(lat, lon, api["latitude"].values, api["longitude"].values)
        m = d <= 200
        dekat = api[m].assign(km=d[m]).nsmallest(500, "km")
        n10, n25, n50 = int((d <= 10).sum()), int((d <= 25).sum()), int((d <= 50).sum())
        terdekat = float(d.min()) if len(d) and d.min() <= 200 else None
        if asal is not None and len(dekat):
            b = _bearing(lat, lon, dekat["latitude"].values, dekat["longitude"].values)
            sel = np.abs((b - asal + 180) % 360 - 180)
            hulu = dekat[(sel <= 30) & (dekat["km"] > 10).values]
            n_hulu = len(hulu)
            hulu_dekat = float(hulu["km"].min()) if n_hulu else None

    # ---------------------------------------------------------------- status utama
    lv_api = None
    if api_segar:
        lv_api = 2 if n10 else (1 if (n25 or n_hulu) else 0)
    aqi = ud["aqi"] if ud else None
    ka = kategori_aqi(aqi)
    lv_udara = ka["level"] if ka else None
    ada = [x for x in (lv_api, lv_udara) if x is not None]
    level = max(ada) if ada else None

    alasan = []
    if api_segar:
        if n10:
            alasan.append(f"ada {n10} titik api dalam 10 km")
        elif n25:
            alasan.append(f"ada {n25} titik api dalam 25 km")
        if n_hulu:
            alasan.append(f"ada {n_hulu} titik api di arah datangnya angin")
        if not alasan:
            alasan.append("tidak ada titik api dalam 25 km maupun di arah datangnya angin")
    if ka:
        alasan.append(f"kualitas udara: {ka['label'].lower()}")
    kalimat = {0: "Kondisi saat ini baik. Tidak ada tanda bahaya asap di sekitarmu.",
               1: "Ada titik api di sekitar atau di arah datangnya angin. Pantau terus dan siapkan masker.",
               2: "Risiko asap cukup tinggi. Kurangi kegiatan di luar dan siapkan masker N95/KN95.",
               3: "Udara tidak sehat. Utamakan tetap di dalam ruangan dan lindungi diri.",
               None: "Data belum cukup untuk menilai. Cek lagi sebentar."}[level]
    rincian = f"{wilayah}: " + "; ".join(alasan) + "." if alasan else ""
    if not api_segar:
        tgl = info_api.get("tanggal")
        rincian += (f" Data titik api terbaru belum tersedia (data tersimpan terakhir: {tgl}), "
                    "jadi status ini hanya berdasarkan kualitas udara." if tgl else
                    " Data titik api belum tersedia.")
    kartu_status(level, kalimat, rincian)

    # ---------------------------------------------------------------- kartu angin + titik api
    k1, k2 = st.columns(2)
    with k1:
        if cu:
            ia = info_angin(kec)
            menuju = (asal + 180) % 360
            eta = ""
            if hulu_dekat and kec and kec >= 3:
                jam = hulu_dekat / kec
                eta = (f'<div class="ket">🔥 Titik api terdekat di arah datangnya angin: '
                       f'<b>{hulu_dekat:.0f} km</b>. Bila angin bertahan, asapnya bisa tiba '
                       f'sekitar <b>{jam:.0f} jam</b> lagi (perkiraan kasar).</div>')
            gust = cu.get("wind_gusts_10m")
            isi = (f'<div class="tengah">{kompas_svg(menuju, kec)}</div>'
                   f'<div class="ket" style="text-align:center">Angin datang dari <b>{mata_angin(asal)}</b>, '
                   f'bertiup ke <b>{mata_angin(menuju)}</b><br>Kecepatan <b>{kec:.0f} km/jam</b>'
                   + (f' · hembusan hingga {gust:.0f} km/jam' if gust else "") + "</div>"
                   + skala_angin_html(kec) + eta)
            kartu("Angin sekarang", isi, "💨")
        else:
            kartu("Angin sekarang", '<div class="ket">Data angin belum tersedia.</div>', "💨")
    with k2:
        if api_segar:
            ket = (f"dalam 10 km: <b>{n10}</b> · 25 km: <b>{n25}</b> · 50 km: <b>{n50}</b>"
                   f"<br>Titik api = deteksi panas oleh satelit, belum tentu kebakaran besar.")
            nilai = f"{terdekat:.0f}" if terdekat is not None else "> 200"
            sumber = ("Data satelit NASA, 2 hari terakhir." if info_api["live"] else
                      f"Data tersimpan tanggal {info_api['tanggal']}.")
            kartu("Titik api terdekat", angka_besar(nilai, "km", ket) +
                  f'<div class="ket" style="margin-top:.5rem">🛰️ {sumber}</div>', "🔥")
        else:
            kartu("Titik api terdekat",
                  '<div class="ket">Data satelit terbaru belum bisa diambil. Coba muat ulang nanti.</div>', "🔥")

    k3, k4 = st.columns(2)
    with k3:
        if ud and aqi is not None:
            pm = ud["pm2_5"]
            kartu("Kualitas udara", f'<div class="angka" style="color:{ka["warna"]}">{aqi:.0f}'
                  f'<span class="satuan"> indeks AQI</span></div>'
                  f'<div style="font-weight:700;color:{ka["warna"]}">{ka["label"]}</div>'
                  f'<div class="ket">Partikel halus PM2.5: <b>{pm:.0f} µg/m³</b>'
                  f'<br>Perkiraan model satelit/atmosfer, bukan alat ukur di depan rumahmu.</div>', "🌫️")
        else:
            kartu("Kualitas udara", '<div class="ket">Data kualitas udara belum tersedia.</div>', "🌫️")
    with k4:
        if cu:
            kering = cu["relative_humidity_2m"] < 60 and cu["precipitation"] == 0
            tip = ("Udara kering dan tidak hujan: api lebih mudah menyebar." if kering else
                   "Lembap atau hujan: membantu menekan api dan asap.")
            kartu("Cuaca sekarang",
                  f'<div class="angka">{cu["temperature_2m"]:.0f}<span class="satuan"> °C</span></div>'
                  f'<div class="ket">Kelembapan <b>{cu["relative_humidity_2m"]:.0f}%</b> · '
                  f'Hujan <b>{cu["precipitation"]:.1f} mm</b><br>{tip}</div>', "🌡️")
        else:
            kartu("Cuaca sekarang", '<div class="ket">Data cuaca belum tersedia.</div>', "🌡️")

    # ---------------------------------------------------------------- peta
    st.markdown("## 🗺️ Peta sekitarmu")
    m = peta_folium(location=(lat, lon), zoom_start=8)
    folium.Marker((lat, lon), tooltip="Lokasimu", icon=folium.Icon(color="blue", icon="home")).add_to(m)
    for km, warna in ((10, "#cf3a1f"), (25, "#e8851a"), (50, "#d6a400")):
        folium.Circle((lat, lon), radius=km * 1000, color=warna, weight=2, fill=False,
                      tooltip=f"Jarak {km} km").add_to(m)
    if asal is not None:
        pts = [(lat, lon)] + [tujuan_km(lat, lon, asal + a, 200) for a in range(-30, 31, 6)]
        folium.Polygon(pts, color="#d9531e", weight=1, fill=True, fill_opacity=0.10,
                       tooltip="Dari arah sini angin datang (200 km)").add_to(m)
    if dekat is not None:
        for r in dekat.itertuples():
            folium.CircleMarker((r.latitude, r.longitude), radius=5, color="#b8230d", fill=True,
                                fill_opacity=0.85, tooltip=f"Titik api, {r.km:.0f} km dari lokasimu").add_to(m)
    for y, x, a, v in angin_kisi(lat, lon):
        ke = (a + 180) % 360
        ikon = (f'<div style="font-size:20px;color:#1d6f8a;width:20px;text-align:center;'
                f'transform:rotate({ke - 90:.0f}deg)">➤</div>')
        folium.Marker((y, x), tooltip=f"Angin ke {mata_angin(ke)}, {v:.0f} km/jam",
                      icon=folium.DivIcon(html=ikon, icon_size=(20, 20), icon_anchor=(10, 10))).add_to(m)
    st_folium(m, height=480, use_container_width=True, returned_objects=[])
    st.caption("🔴 titik api · ➤ panah biru = arah angin bertiup · area oranye = dari arah mana angin datang · "
               "lingkaran = jarak 10/25/50 km dari lokasimu.")

    # ---------------------------------------------------------------- grafik udara
    if ud and len(ud["per_jam"].dropna()):
        st.markdown("## 📈 Kadar partikel halus (PM2.5), kemarin sampai besok")
        j = ud["per_jam"].dropna()
        fig = go.Figure(go.Scatter(x=j["waktu"], y=j["pm2_5"], mode="lines", fill="tozeroy",
                                   line=dict(color="#d9531e", width=3), name="PM2.5"))
        fig.update_layout(height=280, margin=dict(l=0, r=0, t=10, b=0), yaxis_title="µg/m³",
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", showlegend=False)
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Semakin tinggi garis, semakin banyak partikel halus di udara. "
                   "Di atas sekitar 55 µg/m³ udara dianggap tidak sehat bagi semua orang.")

    # ---------------------------------------------------------------- panduan
    st.markdown("## 🩺 Apa yang sebaiknya kamu lakukan?")
    saran = ka["saran"] if ka else ["Pantau kondisi udara dan ikuti arahan BMKG/BPBD setempat."]
    if level in (2, 3) and not (ka and ka["level"] >= 2):
        saran = saran + ["Ada titik api di dekatmu: siapkan masker N95/KN95 dan pantau kabar setempat."]
    st.markdown('<div class="info hangat"><h4>Saran untuk saat ini</h4>'
                + "".join(f"<p>• {s}</p>" for s in saran) + "</div>", unsafe_allow_html=True)

    with st.expander("Bagaimana status di atas ditentukan?"):
        st.markdown(
            "- **Titik api**: satelit NASA mendeteksi titik panas. Bila ada dalam 10 km → *Siaga*; "
            "dalam 25 km atau di arah datangnya angin (dalam 200 km) → *Waspada*.\n"
            "- **Kualitas udara**: indeks AQI > 100 → *Siaga*, > 150 → *Berbahaya*.\n"
            "- Status akhir mengikuti yang **paling tinggi** dari keduanya.\n"
            "- Satelit bisa melewatkan api (tertutup awan atau asap), jadi \"Aman\" bukan jaminan. "
            "Selalu ikuti arahan BMKG dan BPBD setempat.")
