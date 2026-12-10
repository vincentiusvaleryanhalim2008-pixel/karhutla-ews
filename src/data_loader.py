"""Pemuat data untuk UI Streamlit (Sprint 5).

- Membaca parquet lewat spatial_risk.muat_data (dibungkus st.cache_data).
- Bila data nyata tidak ada: fallback sampel berlabel "DEMO, bukan data nyata".
- Tanpa data = None/NaN, bukan nol.
"""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from src import config as cfg
from src import spatial_risk as sr

LABEL_DEMO = "DEMO, bukan data nyata"
ROOT = Path(cfg.ROOT)
DATA_DIR = Path(cfg.DATA_DIR)
CSS_PATH = ROOT / "assets" / "style.css"

BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
         "Agustus", "September", "Oktober", "November", "Desember"]

BERKAS_OPSIONAL = {
    "Lahan gambut": ["gambut.geojson"],
    "Kepadatan penduduk (BPS)": ["kepadatan_bps.parquet", "kepadatan_bps.csv"],
    "Fasilitas kesehatan/sekolah (OSM)": ["fasilitas_osm.parquet", "fasilitas_osm.csv"],
}


# ---------------------------------------------------------------- util tampilan
def tgl_id(ts) -> str:
    """Tanggal gaya Indonesia; 'tidak ada data' bila kosong."""
    if ts is None or pd.isna(ts):
        return "tidak ada data"
    ts = pd.Timestamp(ts)
    return f"{ts.day} {BULAN[ts.month - 1]} {ts.year}"


def fmt_int(x) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)) or x is pd.NA:
        return "tidak ada data"
    return f"{int(x):,}".replace(",", ".")


def inject_css() -> None:
    from src.musik import pasang_musik
    pasang_musik()
    if CSS_PATH.exists():
        st.markdown(f"<style>{CSS_PATH.read_text(encoding='utf-8')}</style>",
                    unsafe_allow_html=True)


def banner_demo(info: dict) -> None:
    """Banner wajib di semua halaman yang memakai data sampel."""
    if not info.get("demo"):
        return
    alasan = info.get("alasan") or "Berkas data nyata belum ditemukan."
    st.markdown(
        f'<div class="banner-demo"><strong>{LABEL_DEMO.upper()}</strong><br>'
        f"Angka, peta, dan grafik di halaman ini berasal dari sampel acak untuk menguji tampilan. "
        f"Jangan dipakai untuk keputusan apa pun. ({alasan})</div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- data sampel
def _buat_demo():
    rng = np.random.default_rng(20260101)
    hari_ini = pd.Timestamp(cfg.hari_ini_wib())
    ref = pd.Timestamp.now(tz=cfg.TZ).tz_localize(None).floor("min")
    tanggal = pd.date_range(hari_ini - pd.Timedelta(days=cfg.ROLLING_DAYS - 1), hari_ini, freq="D")
    gagal = set(rng.choice(np.arange(5, len(tanggal) - 3), size=4, replace=False).tolist())

    nama = list(cfg.PUSAT_PROV.keys())
    pusat = np.array([cfg.PUSAT_PROV[n] for n in nama])
    musim = 1 + 2.5 * np.exp(-((np.arange(len(tanggal)) - len(tanggal) * 0.7) ** 2) / 900)

    baris, stat, n_det = [], [], []
    for i, t in enumerate(tanggal):
        if i in gagal:
            stat.append("gagal_unduh"); n_det.append(pd.NA); continue
        n = int(rng.poisson(10 * musim[i]))
        stat.append("ok"); n_det.append(n)
        for _ in range(n):
            k = rng.integers(len(nama))
            lat = pusat[k, 0] + rng.normal(0, 0.6)
            lon = pusat[k, 1] + rng.normal(0, 0.6)
            jam = float(rng.uniform(0, 24 if t < hari_ini else max(ref.hour, 1)))
            baris.append((lat, lon, t + pd.Timedelta(hours=jam), float(rng.lognormal(2.0, 0.8)),
                          str(rng.choice(["n", "h"], p=[0.7, 0.3]))))
    cakupan = pd.DataFrame({"tanggal": tanggal, "status": stat,
                            "n_deteksi": pd.array(n_det, dtype="Int64")})
    hs = pd.DataFrame(baris, columns=["latitude", "longitude", "waktu_wib", "frp", "confidence"])
    utc = hs["waktu_wib"] - pd.Timedelta(hours=7)
    hs["acq_date"] = utc.dt.strftime("%Y-%m-%d")
    hs["acq_time"] = (utc.dt.hour * 100 + utc.dt.minute).astype(int)
    hs["sumber"] = "SP"
    hs["tgl_wib"] = hs["waktu_wib"].dt.normalize()
    hs["hari_wib"] = hs["tgl_wib"]

    # cuaca sampel: s/d hari ini + 15
    tgl_c = pd.date_range(tanggal[0], hari_ini + pd.Timedelta(days=15), freq="D")
    bag = []
    for n, (la, lo) in cfg.PUSAT_PROV.items():
        d = pd.DataFrame({"tanggal": tgl_c, "provinsi": n, "lat": la, "lon": lo})
        d["precipitation_sum"] = rng.gamma(0.6, 5, len(d))
        d["relative_humidity_2m_mean"] = rng.uniform(55, 90, len(d))
        d["temperature_2m_max"] = rng.uniform(28, 35, len(d))
        d["wind_speed_10m_max"] = rng.uniform(8, 28, len(d))
        d["wind_direction_10m_dominant"] = rng.normal(140, 35, len(d)) % 360
        d["cloud_cover_mean"] = rng.uniform(20, 90, len(d))
        d["hujan_7d"] = d["precipitation_sum"].rolling(7, min_periods=1).sum()
        d["hujan_14d"] = d["precipitation_sum"].rolling(14, min_periods=1).sum()
        d["hth"] = (d["precipitation_sum"] < 1).astype(int).groupby(
            (d["precipitation_sum"] >= 1).cumsum()).cumsum()
        d["doy"] = d["tanggal"].dt.dayofyear
        d["sin_doy"] = np.sin(2 * np.pi * d["doy"] / 365.25)
        d["cos_doy"] = np.cos(2 * np.pi * d["doy"] / 365.25)
        d["is_prakiraan"] = d["tanggal"] > hari_ini
        d["sumber_cuaca"] = np.where(d["is_prakiraan"], "forecast_api", "arsip")
        bag.append(d)
    cuaca = pd.concat(bag, ignore_index=True)

    # prakiraan sampel
    kat = list(cfg.KATEGORI_RISIKO) if len(getattr(cfg, "KATEGORI_RISIKO", [])) >= 4 else \
        ["Rendah", "Waspada", "Siaga", "Awas"]
    fr = []
    for n in nama:
        base = float(rng.uniform(2, 25))
        for h in range(1, cfg.H_HARIAN + 1):
            t = hari_ini + pd.Timedelta(days=h)
            q50 = base * rng.uniform(0.7, 1.3)
            fr.append(dict(provinsi=n, jenis="harian", tanggal_mulai=t, tanggal_akhir=t,
                           h_awal=h, h_akhir=h, jumlah_hari=1, q10=q50 * 0.4, q50=q50,
                           q90=q50 * 2.1, status="ok", kategori=None))
        for jenis, (a, b) in zip(["minggu_3", "minggu_4"], [(15, 21), (22, 30)]):
            q50 = base * 7 * rng.uniform(0.7, 1.3)
            fr.append(dict(provinsi=n, jenis=jenis, tanggal_mulai=hari_ini + pd.Timedelta(days=a),
                           tanggal_akhir=hari_ini + pd.Timedelta(days=b), h_awal=a, h_akhir=b,
                           jumlah_hari=b - a + 1, q10=q50 * 0.4, q50=q50, q90=q50 * 2.1,
                           status="ok", kategori=str(rng.choice(kat))))
    prak = pd.DataFrame(fr)
    prak["tanggal_asal"] = hari_ini
    prak["punya_cuaca"] = True
    prak["demo"] = True

    metrik = {"dibuat_wib": str(ref), "tanggal_asal": str(hari_ini.date()),
              "satuan": "jumlah deteksi", "demo": True,
              "keterbatasan": [f"{LABEL_DEMO}: metrik evaluasi model tidak tersedia."]}
    data = {"ref": ref.to_pydatetime(), "hs": hs, "cakupan": cakupan, "cuaca": cuaca}
    return data, prak, metrik


# ---------------------------------------------------------------- pemuatan nyata
def _sidik_berkas() -> tuple:
    """Tanda perubahan berkas -> kunci cache (tanpa hash datetime ref)."""
    hasil = []
    for p in (cfg.PATH_FIRMS, cfg.PATH_CAKUPAN, cfg.PATH_CUACA, cfg.PATH_PRAKIRAAN, cfg.PATH_METRIK):
        p = Path(p)
        hasil.append(int(p.stat().st_mtime) if p.exists() else 0)
    return tuple(hasil)


@st.cache_data(show_spinner="Memuat data…", ttl=3600)
def _muat_cached(sidik: tuple) -> dict:
    alasan, data = None, None
    try:
        data = sr.muat_data()
    except Exception as e:  # jangan cetak pesan (bisa memuat path/URL)
        alasan = f"Gagal memuat data nyata ({type(e).__name__})"
    if data is None or data.get("hs") is None:
        alasan = alasan or "Berkas titik panas (firms_6m.parquet) belum ada."
        d, prak, metrik = _buat_demo()
        return {"data": d, "prakiraan": prak, "metrik": metrik, "demo": True, "alasan": alasan}

    prak, metrik = None, None
    try:
        if Path(cfg.PATH_PRAKIRAAN).exists():
            prak = pd.read_parquet(cfg.PATH_PRAKIRAAN)
    except Exception:
        prak = None
    try:
        if Path(cfg.PATH_METRIK).exists():
            metrik = json.loads(Path(cfg.PATH_METRIK).read_text(encoding="utf-8"))
    except Exception:
        metrik = None
    return {"data": data, "prakiraan": prak, "metrik": metrik, "demo": False, "alasan": None}


def muat_semua() -> dict:
    """{'data','prakiraan','metrik','demo','alasan'} - data kompatibel dgn spatial_risk."""
    return _muat_cached(_sidik_berkas())


def muat_prakiraan():
    return muat_semua()["prakiraan"]


def muat_metrik():
    return muat_semua()["metrik"]


# ---------------------------------------------------------------- ringkasan
def status_berkas(info: dict) -> list[dict]:
    """Status berkas utama dan lapisan opsional. Opsional yang tak ada = tidak tersedia."""
    out = []
    if info.get("demo"):
        out.append({"Berkas": "Semua berkas utama", "Status": LABEL_DEMO, "Diperbarui": "-"})
    else:
        for nama, p in [("Titik panas (FIRMS)", cfg.PATH_FIRMS), ("Cakupan harian", cfg.PATH_CAKUPAN),
                        ("Cuaca 20 provinsi", cfg.PATH_CUACA), ("Prakiraan 30 hari", cfg.PATH_PRAKIRAAN),
                        ("Metrik model", cfg.PATH_METRIK)]:
            p = Path(p)
            if p.exists():
                w = pd.Timestamp(p.stat().st_mtime, unit="s", tz="UTC").tz_convert(cfg.TZ)
                out.append({"Berkas": nama, "Status": "ada", "Diperbarui": w.strftime("%d-%m-%Y %H:%M WIB")})
            else:
                out.append({"Berkas": nama, "Status": "tidak ada", "Diperbarui": "-"})
    for nama, kandidat in BERKAS_OPSIONAL.items():
        ada = any((DATA_DIR / k).exists() for k in kandidat)
        out.append({"Berkas": nama + " (opsional)", "Status": "ada" if ada else "tidak tersedia",
                    "Diperbarui": "-"})
    return out


def lapisan_opsional() -> dict:
    return {n: any((DATA_DIR / k).exists() for k in ks) for n, ks in BERKAS_OPSIONAL.items()}


def ringkas_cakupan(cakupan) -> dict:
    if cakupan is None or len(cakupan) == 0:
        return {"tersedia": False}
    c = cakupan.copy()
    c["tanggal"] = pd.to_datetime(c["tanggal"])
    s = c["status"].astype(str)
    ok = c[s == "ok"]
    kemarin = pd.Timestamp(cfg.hari_ini_wib()) - pd.Timedelta(days=1)
    lengkap = ok[ok["tanggal"] <= kemarin]
    n_det = pd.to_numeric(ok["n_deteksi"], errors="coerce")
    return {
        "tersedia": True, "n_hari": len(c), "n_ok": int((s == "ok").sum()),
        "n_gagal": int((s == "gagal_unduh").sum()), "n_belum": int((s == "belum_tersedia").sum()),
        "tgl_awal": c["tanggal"].min(), "tgl_akhir": c["tanggal"].max(),
        "tgl_lengkap_terakhir": lengkap["tanggal"].max() if len(lengkap) else None,
        "n_deteksi_ok": int(n_det.sum()) if len(ok) else None,
    }


def titik_terakhir(data: dict, jam: int) -> dict:
    """Jumlah deteksi (non-'l') dalam `jam` jam terakhir. batas_bawah=True bila ada hari
    tidak 'ok' di jendela itu (selain hari ini yang memang parsial) atau cakupan tak ada."""
    hs, ref, cak = data.get("hs"), data["ref"], data.get("cakupan")
    if hs is None:
        return {"n": None, "batas_bawah": True}
    n = int((hs["waktu_wib"] >= pd.Timestamp(ref) - timedelta(hours=jam)).sum())
    if cak is None or len(cak) == 0:
        return {"n": n, "batas_bawah": True}
    c = cak.copy(); c["tanggal"] = pd.to_datetime(c["tanggal"])
    awal = (pd.Timestamp(ref) - timedelta(hours=jam)).normalize()
    hari_ini = pd.Timestamp(ref).normalize()
    jendela = c[(c["tanggal"] >= awal) & (c["tanggal"] < hari_ini)]
    tdk_ok = bool(len(jendela) == 0 or (jendela["status"].astype(str) != "ok").any())
    return {"n": n, "batas_bawah": tdk_ok}
