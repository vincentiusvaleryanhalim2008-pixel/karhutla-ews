"""Komponen tampilan ramah awam: ilustrasi SVG, kompas angin, skala angin, kategori udara.

Semua gambar dibuat sebagai SVG di dalam kode (tanpa unduhan gambar, tanpa hak cipta).
Ingin foto sungguhan? Taruh berkas assets/img/hero.jpg, otomatis dipakai di beranda.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "assets" / "style.css"
MATA_ANGIN = ["Utara", "Timur Laut", "Timur", "Tenggara", "Selatan", "Barat Daya", "Barat", "Barat Laut"]


def mata_angin(derajat: float) -> str:
    return MATA_ANGIN[int((derajat + 22.5) // 45) % 8]


def pasang_gaya() -> None:
    if CSS.exists():
        st.markdown(f"<style>{CSS.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


# ------------------------------------------------------------------ ilustrasi
HERO_SVG = """
<svg viewBox="0 0 1200 320" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <defs>
    <linearGradient id="langit" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#5b3a29"/><stop offset=".45" stop-color="#d9772b"/><stop offset="1" stop-color="#f6c36b"/>
    </linearGradient>
    <radialGradient id="mentari"><stop offset="0" stop-color="#fff3c4"/><stop offset="1" stop-color="#ffb347" stop-opacity="0"/></radialGradient>
    <filter id="kabut"><feGaussianBlur stdDeviation="14"/></filter>
  </defs>
  <rect width="1200" height="320" fill="url(#langit)"/>
  <circle cx="930" cy="190" r="150" fill="url(#mentari)"/>
  <circle cx="930" cy="190" r="46" fill="#fff0b8" opacity=".9"/>
  <g filter="url(#kabut)" fill="#4a3a33" opacity=".55">
    <ellipse cx="260" cy="120" rx="260" ry="46"/><ellipse cx="620" cy="80" rx="300" ry="38"/>
    <ellipse cx="980" cy="110" rx="240" ry="42"/><ellipse cx="430" cy="170" rx="220" ry="34"/>
  </g>
  <g stroke="#fff" stroke-opacity=".55" stroke-width="3" stroke-linecap="round" fill="none">
    <path d="M90 70 q60 -18 120 0 t120 0"/><path d="M420 40 q70 -20 140 0 t140 0"/>
    <path d="M760 62 q60 -16 120 0 t120 0"/>
  </g>
  <path d="M0 250 Q150 205 300 240 T600 235 T900 245 T1200 225 V320 H0Z" fill="#3b2b24"/>
  <g fill="#24352b">
    <path d="M0 290 Q200 250 400 285 T800 280 T1200 270 V320 H0Z"/>
  </g>
  <g fill="#1d2b22">
    <g id="pohon"><polygon points="60,292 80,236 100,292"/><polygon points="68,268 80,220 92,268"/></g>
    <use href="#pohon" x="110"/><use href="#pohon" x="250"/><use href="#pohon" x="420"/><use href="#pohon" x="540"/>
    <use href="#pohon" x="700"/><use href="#pohon" x="820"/><use href="#pohon" x="1000"/><use href="#pohon" x="1080"/>
  </g>
  <g>
    <path d="M610 262 q-8 -22 4 -40 q6 14 14 6 q8 18 -4 34z" fill="#ff7a1a"/>
    <path d="M616 262 q-4 -12 2 -22 q6 8 8 18z" fill="#ffd34d"/>
  </g>
</svg>
"""


def hero(judul: str, subjudul: str) -> None:
    foto = ROOT / "assets" / "img" / "hero.jpg"
    if foto.is_file():
        st.image(str(foto), use_container_width=True)
        st.markdown(f"## {judul}")
        st.markdown(subjudul)
        return
    st.markdown(
        f'<div class="hero">{HERO_SVG}<div class="hero-teks"><h1>{judul}</h1><p>{subjudul}</p></div></div>',
        unsafe_allow_html=True)


def kompas_svg(menuju: float, kecepatan: float | None, warna: str = "#1d6f8a") -> str:
    """Kompas: panah menunjuk ke arah angin BERTIUP (menuju)."""
    label = f"{kecepatan:.0f}" if kecepatan is not None else "-"
    return f"""
<svg viewBox="0 0 200 200" width="170" height="170" xmlns="http://www.w3.org/2000/svg" role="img"
     aria-label="Kompas arah angin">
  <circle cx="100" cy="100" r="92" fill="#fff" stroke="#d8dedc" stroke-width="3"/>
  <circle cx="100" cy="100" r="70" fill="#f1f6f5" stroke="#e3eae8"/>
  <g font-family="sans-serif" font-size="14" font-weight="700" fill="#5b6b72" text-anchor="middle">
    <text x="100" y="24">U</text><text x="180" y="105">T</text><text x="100" y="187">S</text><text x="20" y="105">B</text>
  </g>
  <g transform="rotate({menuju:.0f} 100 100)">
    <polygon points="100,34 118,100 100,90 82,100" fill="{warna}"/>
    <polygon points="100,166 112,104 100,110 88,104" fill="#b9c6cb"/>
  </g>
  <circle cx="100" cy="100" r="22" fill="#fff" stroke="{warna}" stroke-width="2"/>
  <text x="100" y="101" text-anchor="middle" font-family="sans-serif" font-size="15" font-weight="800" fill="#24323a">{label}</text>
  <text x="100" y="114" text-anchor="middle" font-family="sans-serif" font-size="8" fill="#5b6b72">km/jam</text>
</svg>"""


# ------------------------------------------------------------------ skala angin
SKALA_ANGIN = [  # (batas atas km/jam, label, level 0-5, arti untuk asap)
    (5, "Hampir tenang", 0, "Asap cenderung menumpuk dekat sumbernya dan bisa bertahan lama di sekitar sana."),
    (12, "Lemah", 1, "Asap bergeser pelan. Udara di dekat titik api bisa tetap berasap berjam-jam."),
    (20, "Sedang", 2, "Asap terbawa cukup jauh ke arah angin bertiup, bisa melintasi beberapa kota dalam sehari."),
    (30, "Cukup kencang", 3, "Asap menyebar cepat dan jauh. Wilayah searah angin bisa terdampak dalam hitungan jam."),
    (50, "Kencang", 4, "Asap tersapu sangat cepat dan menyebar luas. Api juga lebih mudah merembet."),
    (10_000, "Sangat kencang", 5, "Kondisi ekstrem: asap dan api dapat bergerak sangat cepat. Ikuti arahan petugas."),
]


def info_angin(kmh: float | None):
    if kmh is None:
        return None
    for batas, label, level, arti in SKALA_ANGIN:
        if kmh < batas:
            return {"label": label, "level": level, "arti": arti}
    return None


def skala_angin_html(kmh: float | None) -> str:
    info = info_angin(kmh)
    if info is None:
        return ""
    segmen = "".join(
        f'<span class="seg{" aktif" if i <= info["level"] else ""}" title="{s[1]}"></span>'
        for i, s in enumerate(SKALA_ANGIN))
    return (f'<div class="skala">{segmen}</div>'
            f'<div class="skala-ket"><b>{info["label"]}</b>. {info["arti"]}</div>')


# ------------------------------------------------------------------ kualitas udara (skala US AQI)
KATEGORI_AQI = [  # (batas atas, label, warna, level badge 0-3, saran)
    (50, "Baik", "#2e9d57", 0, ["Udara aman untuk beraktivitas di luar."]),
    (100, "Sedang", "#d6a400", 0,
     ["Umumnya aman. Orang yang sangat sensitif (asma, jantung) sebaiknya memantau gejala."]),
    (150, "Tidak sehat untuk kelompok rentan", "#e8851a", 2,
     ["Anak-anak, lansia, ibu hamil, dan penderita asma/jantung: kurangi kegiatan di luar.",
      "Pakai masker N95/KN95 bila harus keluar."]),
    (200, "Tidak sehat", "#d9421f", 3,
     ["Semua orang: batasi olahraga dan kegiatan di luar ruangan.",
      "Pakai masker N95/KN95 (masker kain tidak cukup). Tutup jendela.",
      "Bila sesak, batuk terus-menerus, atau mata sangat perih, hubungi puskesmas/dokter."]),
    (300, "Sangat tidak sehat", "#8e2a8a", 3,
     ["Tetap di dalam ruangan, tutup rapat jendela, nyalakan penjernih udara bila ada.",
      "Keluar hanya bila penting, dengan masker N95/KN95."]),
    (10_000, "Berbahaya", "#6b1b2a", 3,
     ["Tetap di dalam ruangan. Ikuti arahan BPBD/dinas kesehatan setempat.",
      "Cari pertolongan medis bila ada gangguan napas."]),
]


def kategori_aqi(aqi: float | None):
    if aqi is None:
        return None
    for batas, label, warna, level, saran in KATEGORI_AQI:
        if aqi <= batas:
            return {"label": label, "warna": warna, "level": level, "saran": saran}
    return None


# ------------------------------------------------------------------ komponen HTML
STATUS = ["Aman", "Waspada", "Siaga", "Berbahaya"]
STATUS_WARNA = ["#2e9d57", "#d6a400", "#e8751a", "#cf3a1f"]
STATUS_IKON = ["✅", "⚠️", "🟠", "🚨"]


def kartu_status(level: int | None, kalimat: str, rincian: str = "") -> None:
    if level is None:
        warna, nama, ikon = "#6b7880", "Belum bisa dipastikan", "❔"
    else:
        warna, nama, ikon = STATUS_WARNA[level], STATUS[level], STATUS_IKON[level]
    st.markdown(
        f'<div class="status" style="--w:{warna}"><div class="status-ikon">{ikon}</div>'
        f'<div><div class="status-nama">{nama}</div><div class="status-kal">{kalimat}</div>'
        f'<div class="status-rinci">{rincian}</div></div></div>', unsafe_allow_html=True)


def kartu(judul: str, isi_html: str, ikon: str = "") -> None:
    st.markdown(f'<div class="kartu"><div class="kartu-judul">{ikon} {judul}</div>{isi_html}</div>',
                unsafe_allow_html=True)


def angka_besar(nilai: str, satuan: str = "", ket: str = "") -> str:
    return (f'<div class="angka">{nilai}<span class="satuan"> {satuan}</span></div>'
            f'<div class="ket">{ket}</div>')


# ------------------------------------------------------------------ identitas tim
JUDUL_TUGAS = "Dampak Abu Vulkanik Gunung Anak Krakatau terhadap Kesehatan Masyarakat yang Terdampak"
MATKUL = "Tugas Humaniora Digital"
INSTANSI = "Fakultas Teknik, Universitas Gadjah Mada"
DOSEN = "Prof. Ir. Nazrul Effendy, S.T., M.T., Ph.D., IPM., ASEAN Eng."
KELOMPOK = "Kelompok 5"
TIM = ["Muchammad Nabil Zamzami", "Nathan Kenzie", "Raden Darryl Aditya Putra",
       "Rakha Jayeswara", "Tristan Septyan Chaniago", "Vincentius Valeryan Halim"]


def kartu_identitas() -> None:
    anggota = "".join(f"<li>{n}</li>" for n in TIM)
    st.markdown(
        f'<div class="identitas"><div class="id-atas">{MATKUL} · {INSTANSI}</div>'
        f'<div class="id-judul">{JUDUL_TUGAS}</div>'
        f'<div class="id-dosen">Dosen pengampu: <b>{DOSEN}</b></div>'
        f'<div class="id-kel">{KELOMPOK}</div><ol class="id-tim">{anggota}</ol></div>',
        unsafe_allow_html=True)


def sidebar_identitas() -> None:
    with st.sidebar:
        st.markdown(
            f'<div class="side-id"><b>{KELOMPOK}</b><br>{MATKUL}<br>{INSTANSI}<br>'
            f'Dosen: {DOSEN}</div>', unsafe_allow_html=True)


def footer_identitas() -> None:
    st.markdown(
        f'<div class="footer-id">{MATKUL} · {INSTANSI} · Dosen: {DOSEN}<br>'
        f'{KELOMPOK}: {", ".join(TIM)}</div>', unsafe_allow_html=True)
