"""Tentang: cara kerja dalam bahasa awam + kisah Anak Krakatau."""
import streamlit as st

from src.peta_humaniora import tampilkan_peta
from src.ui import DOSEN, hero, kartu_identitas

LANGKAH = [
    ("🛰️", "Satelit melihat titik panas", "Satelit NASA memotret panas di permukaan bumi beberapa kali sehari."),
    ("💨", "Angin menentukan ke mana asap pergi", "Arah dan kekuatan angin memberi tahu wilayah mana yang berpotensi kejatuhan asap."),
    ("📍", "Kami cek wilayahmu", "Jarak dan arah dari titik api ke lokasimu dihitung."),
    ("🌫️", "Kualitas udara diperiksa", "Kadar partikel halus (PM2.5) diperkirakan dari model atmosfer."),
    ("🩺", "Panduan kesehatan", "Saran sederhana menyesuaikan tingkat kualitas udara."),
]


def halaman() -> None:
    hero("Bagaimana situs ini bekerja?",
         "Dari satelit di langit sampai saran untuk kamu di rumah.")

    kartu_identitas()

    st.markdown("## Lima langkah, satu per satu")
    for i, (ikon, judul, ket) in enumerate(LANGKAH, 1):
        st.markdown(f'<div class="langkah"><div class="no">{i}</div><div><b>{ikon} {judul}</b>'
                    f"<span>{ket}</span></div></div>", unsafe_allow_html=True)
    st.caption("Tiap langkah dinilai terpisah. Adanya titik api tidak otomatis berarti udara kotor, "
               "dan udara kotor tidak otomatis berarti orang jatuh sakit.")

    st.markdown("## 🤖 Peran machine learning")
    st.markdown(
        '<div class="info"><p><b>Machine learning</b> = komputer belajar pola dari data lama, lalu memakai pola itu '
        "untuk menebak yang akan datang.</p>"
        "<ul><li><b>Yang dipelajari:</b> ±6 bulan jumlah titik api per provinsi bersama hujan, kelembapan, "
        "suhu, dan angin.</li>"
        "<li><b>Yang dihasilkan:</b> perkiraan jumlah titik api 14 hari ke depan beserta rentang "
        "ketidakpastiannya, dan gambaran minggu ke-3 dan ke-4.</li>"
        "<li><b>Yang tidak dilakukan:</b> menebak luas kebakaran, kadar asap, atau jumlah orang sakit. "
        "Status di halaman Cek Asap dihitung dari data nyata hari ini dengan aturan sederhana, bukan ML.</li></ul>"
        "<p>Kami juga menguji model pada data masa lalu dan menampilkan hasilnya apa adanya, termasuk saat model "
        "tidak lebih baik dari tebakan sederhana.</p></div>", unsafe_allow_html=True)

    st.markdown("## 🌋 Dari mana idenya?")
    st.write("Proyek ini adalah tugas mata kuliah Humaniora Digital (Fakultas Teknik UGM, dosen pengampu "+DOSEN+") dengan judul \"Dampak Abu Vulkanik Gunung Anak Krakatau terhadap Kesehatan Masyarakat yang Terdampak\". Kami meminjam cara melacak abu letusan "
             "Anak Krakatau (sumbernya di mana, angin bertiup ke mana, wilayah mana yang dilewati) "
             "untuk membaca asap kebakaran hutan.")
    with st.expander("Lihat peta abu Anak Krakatau dan peta titik panas"):
        tampilkan_peta()

    st.markdown("## ⚠️ Hal yang perlu kamu ketahui")
    st.markdown(
        '<div class="info hangat"><ul>'
        "<li>Titik api adalah <b>panas yang dilihat satelit</b>, bukan kepastian kebakaran.</li>"
        "<li>Satelit bisa melewatkan api yang tertutup awan atau asap tebal.</li>"
        "<li>Angin dan kualitas udara adalah perkiraan model untuk daerahmu, bukan alat ukur di depan rumah.</li>"
        "<li>Situs ini alat bantu, <b>bukan pengganti</b> peringatan resmi BMKG, BPBD, atau nasihat dokter.</li>"
        "</ul></div>", unsafe_allow_html=True)

    st.markdown("## 📚 Sumber data")
    st.markdown("- Titik api: NASA FIRMS (satelit VIIRS)\n- Angin dan cuaca: Open-Meteo\n"
                "- Kualitas udara: Open-Meteo Air Quality (model CAMS)\n- Peta: OpenStreetMap, Esri\n"
                "- Dibuat oleh Kelompok 5, Humaniora Digital, Fakultas Teknik UGM")
