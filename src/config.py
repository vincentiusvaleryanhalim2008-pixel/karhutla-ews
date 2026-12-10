"""Konfigurasi terpusat. Tidak ada secret di sini: semua dibaca dari env / .env / Streamlit Secrets."""
from __future__ import annotations
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:          # python-dotenv opsional saat deploy (Secrets sudah di env)
    pass

# ---------- Zona waktu dan jendela data ----------
TZ = ZoneInfo("Asia/Jakarta")
ROLLING_DAYS = 180              # jendela tepat 180 hari ke belakang dari hari eksekusi (WIB)
FIRMS_MAX_HARI = 10             # maks hari per permintaan FIRMS
SP_MIN_UMUR_HARI = 45           # data lebih tua dari ini -> VIIRS_SNPP_SP; yang lebih baru -> VIIRS_SNPP_NRT
SUMBER_SP, SUMBER_NRT = "VIIRS_SNPP_SP", "VIIRS_SNPP_NRT"

def hari_ini_wib() -> date:
    return datetime.now(TZ).date()

def jendela_data(today: date | None = None) -> tuple[date, date]:
    """(awal, akhir) inklusif: tepat ROLLING_DAYS hari berakhir di 'today' (WIB)."""
    t = today or hari_ini_wib()
    return t - timedelta(days=ROLLING_DAYS - 1), t

def batas_sp_nrt(today: date | None = None) -> date:
    """Tanggal <= batas ini diambil dari SP; setelahnya dari NRT."""
    return (today or hari_ini_wib()) - timedelta(days=SP_MIN_UMUR_HARI)

# ---------- Path ----------
ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("DATA_DIR") or ROOT / "data")
PATH_FIRMS = DATA_DIR / "firms_6m.parquet"          # satu baris per deteksi
PATH_CAKUPAN = DATA_DIR / "cakupan_harian.parquet"  # status unduh per hari (membedakan kosong vs nol)
PATH_CUACA = DATA_DIR / "weather_6m.parquet"        # harian per provinsi (historis + prakiraan 16 hari)
PATH_PRAKIRAAN = DATA_DIR / "forecast_30d.parquet"
PATH_METRIK = DATA_DIR / "metrics.json"             # hasil backtesting untuk web

# ---------- Skema data (kontrak antar-modul) ----------
SKEMA_FIRMS = {  # firms_6m.parquet
    "latitude": "float64", "longitude": "float64",
    "acq_date": "str YYYY-MM-DD (UTC)", "acq_time": "int HHMM (UTC)",
    "frp": "float64 (MW)", "confidence": "str l|n|h", "sumber": "SP|NRT",
    "tgl_wib": "datetime64[ns] (tanggal WIB = UTC+7, normalisasi)",
}
SKEMA_CAKUPAN = {  # cakupan_harian.parquet
    "tanggal": "datetime64[ns] (WIB)",
    "status": "ok | gagal_unduh | belum_tersedia",   # 'ok' dengan 0 deteksi = nol titik panas SAH
    "n_deteksi": "int",
}
# Awan tidak terukur oleh FIRMS: nol deteksi saat langit berawan BUKAN bukti tidak ada api.
# Proksi di Open-Meteo: cloud_cover_mean (ditampilkan sebagai catatan bias, bukan koreksi).

# ---------- Wilayah ----------
BBOX_IDN = (95.0, -11.5, 141.5, 6.5)   # barat, selatan, timur, utara
PROV_FOKUS = [
    "Aceh", "Sumatera Utara", "Sumatera Barat", "Riau", "Jambi", "Sumatera Selatan", "Bengkulu", "Lampung",
    "Kepulauan Bangka Belitung", "Kalimantan Barat", "Kalimantan Tengah", "Kalimantan Selatan",
    "Kalimantan Timur", "Kalimantan Utara", "Papua", "Papua Barat", "Papua Selatan", "Papua Tengah",
    "Papua Pegunungan", "Papua Barat Daya",
]
# Titik perkiraan tengah provinsi (lat, lon): kasar, BUKAN lokasi api.
PUSAT_PROV = {
    "Kalimantan Barat": (-0.28, 111.47), "Kalimantan Tengah": (-1.68, 113.38), "Kalimantan Selatan": (-3.09, 115.28),
    "Kalimantan Timur": (0.54, 116.42), "Kalimantan Utara": (2.73, 116.95),
    "Papua": (-4.27, 138.08), "Papua Selatan": (-6.90, 139.50), "Papua Tengah": (-3.90, 136.30),
    "Papua Pegunungan": (-4.20, 139.00), "Papua Barat": (-1.30, 133.20), "Papua Barat Daya": (-1.00, 131.50),
    "Sumatera Selatan": (-3.30, 104.20), "Jambi": (-1.60, 102.70), "Riau": (0.50, 101.70), "Lampung": (-4.90, 105.00),
    "Sumatera Utara": (2.10, 99.50), "Sumatera Barat": (-0.90, 100.40), "Aceh": (4.20, 96.90), "Bengkulu": (-3.80, 102.30),
    "Kepulauan Bangka Belitung": (-2.70, 106.50),
}
GEOJSON_38_URLS = [  # dicoba berurutan; URL belum diverifikasi, sediakan GEO38_LOCAL_PATH bila gagal
     "https://raw.githubusercontent.com/denyherianto/indonesia-geojson-topojson-maps-with-38-provinces/main/GeoJSON/indonesia-38-provinces.geojson",
]
GEO38_LOCAL_PATH = os.getenv("GEO38_LOCAL_PATH") or None

# ---------- Parameter metodologi (ASUMSI/parameter, bukan hasil data) ----------
ARAH_MENUJU_DEFAULT = 315.0     # cadangan kalau angin gagal diunduh (musim kemarau, angin dari tenggara)
SKALA_JARAK_KM = 800.0          # peluruhan pengaruh antarprovinsi (notebook ML-4)
SKALA_ABU_KM = 300.0            # peluruhan skor sektor (notebook ML-6)
RADIUS_HULU_KM = (10, 25, 50)   # risiko api langsung
JAM_HULU = (24, 72)             # jendela hotspot terkini
RADIUS_HILIR_KM = (150, 300)    # jarak klaster api yang dipertimbangkan untuk asap
SEKTOR_SETENGAH_LEBAR_DERAJAT = (22.5, 30.0)
DBSCAN_MIN_HARI_PERSISTEN = 3
H_HARIAN, H_MINGGUAN = 14, (3, 4)
KUANTIL = (0.1, 0.5, 0.9)
KATEGORI_STATUS = ["Aman", "Waspada", "Siaga", "Berbahaya"]   # badge lokasi (halaman 1)
KATEGORI_RISIKO = ["Rendah", "Waspada", "Siaga", "Awas"]      # risiko minggu 3-4 (forecast)

# ---------- Endpoint ----------
URL_FIRMS = "https://firms.modaps.eosdis.nasa.gov/api"
URL_OM_ARSIP = "https://archive-api.open-meteo.com/v1/archive"
URL_OM_PRAKIRAAN = "https://api.open-meteo.com/v1/forecast"
URL_OM_UDARA = "https://air-quality-api.open-meteo.com/v1/air-quality"
URL_NOMINATIM = "https://nominatim.openstreetmap.org/search"
OM_HARIAN = ["precipitation_sum", "relative_humidity_2m_mean", "temperature_2m_max",
             "wind_speed_10m_max", "wind_direction_10m_dominant", "cloud_cover_mean"]
OM_UDARA_JAM = ["pm2_5", "pm10", "us_aqi"]

# ---------- Secret ----------
def get_secret(nama: str, wajib: bool = False) -> str | None:
    """Urutan: env/.env -> Streamlit Secrets. Nilai TIDAK PERNAH dicetak."""
    v = os.getenv(nama)
    if not v:
        try:
            import streamlit as st
            v = st.secrets.get(nama)
        except Exception:
            v = None
    if wajib and not v:
        raise RuntimeError(f"Secret '{nama}' belum diisi. Lihat .env.example (lokal) atau Secrets (GitHub/Streamlit).")
    return v or None

def firms_key() -> str:
    return get_secret("FIRMS_MAP_KEY", wajib=True)

def user_agent_nominatim() -> str:
    return get_secret("NOMINATIM_USER_AGENT") or "karhutla-ews/1.0"
