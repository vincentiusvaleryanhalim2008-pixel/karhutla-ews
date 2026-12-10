# -*- coding: utf-8 -*-
"""Sprint 4: risiko spasial karhutla (hulu vs hilir), klaster persisten,
matriks pengirim/penerima asap, dan overlay paparan manusia.

Prinsip (anti-overclaim):
- Titik panas BUKAN kebakaran pasti / luas terbakar / paparan asap / penyebab ISPA.
- Tanpa data = None / status, BUKAN nol. Nol sah hanya bila hari-hari jendela berstatus 'ok'.
- Skor Hulu dan Hilir TERPISAH. Bobot/ambang di bawah adalah HEURISTIK belum dikalibrasi.
- Angin hanya dari titik PUSAT_PROV (kasar). Cadangan 315 hanya bila angin tak tersedia.
- Gambut / BPS / OSM opsional: bila berkas tak ada -> status 'tidak_tersedia' (tidak dikarang).

Pemakaian:  from src.spatial_risk import cek_risiko_lokasi
CLI:        python -m src.spatial_risk -2.2 113.9 [--today YYYY-MM-DD] [--matriks]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from src import config as cfg
from src import geo_utils as gu

# ---------------------------------------------------------------- konstanta heuristik
KATEGORI_BADGE = ("Aman", "Waspada", "Siaga", "Berbahaya")
AMBANG_SKOR = (10.0, 35.0, 65.0)      # batas Aman|Waspada|Siaga|Berbahaya (skor 0-100)
SKALA_HULU_LOKAL_KM = 25.0            # peluruhan jarak skor hulu
S0_HULU = 5.0                         # saturasi skor hulu
S0_HILIR = 3.0                        # saturasi skor hilir
JENDELA_KLASTER_HARI = 7
DBSCAN_EPS_KM = 5.0
DBSCAN_KM_PER_HARI = 2.0              # 1 hari ~ 2 km pada ruang ST (celah <=2 hari masih tersambung)
DBSCAN_MIN_TITIK = 3
JARAK_MAKS_BPS_KM = 75.0
RADIUS_FASILITAS_KM = 5.0
REF_KEPADATAN = 15000.0               # /km2, normalisasi log
REF_FASILITAS = 50.0                  # jumlah, normalisasi log

KETERBATASAN_UMUM = [
    "Titik panas adalah deteksi satelit VIIRS S-NPP, bukan kebakaran pasti, luas terbakar, atau paparan asap.",
    "Skor dan ambang adalah heuristik yang belum dikalibrasi terhadap PM2.5/kesehatan; bukan prediksi kualitas udara.",
    "Angin diambil dari titik pusat provinsi terdekat (kasar), bukan angin di lokasi api atau lokasi pengguna.",
    "Tidak ada data historis kualitas udara/kesehatan di repo: tahap 4-5 hanya estimasi model dan panduan umum.",
]


# ---------------------------------------------------------------- utilitas umum
def _tz():
    tz = getattr(cfg, "TZ", "Asia/Jakarta")
    if isinstance(tz, str):
        from zoneinfo import ZoneInfo
        return ZoneInfo(tz)
    return tz


def _waktu_acuan(today=None) -> datetime:
    """Waktu acuan WIB (naive). today lampau -> akhir hari itu (untuk uji/rerun)."""
    now = datetime.now(_tz()).replace(tzinfo=None)
    if today is None:
        return now
    d = pd.Timestamp(today).date()
    if d == now.date():
        return now
    return datetime(d.year, d.month, d.day, 23, 59, 59)


def _hav(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(lon2) - np.radians(lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def _bear(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(lon2) - np.radians(lon1)
    x = np.sin(dl) * np.cos(p2)
    y = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl)
    return (np.degrees(np.arctan2(x, y)) + 360.0) % 360.0


def _selisih(a, b):
    return np.abs(((np.asarray(a) - np.asarray(b) + 180.0) % 360.0) - 180.0)


def _f(x, nd=2):
    """float python aman JSON; NaN/None -> None."""
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return round(v, nd)


def _kategori(skor):
    if skor is None:
        return None
    for i, b in enumerate(AMBANG_SKOR):
        if skor < b:
            return KATEGORI_BADGE[i]
    return KATEGORI_BADGE[-1]


def _hari_lengkap(ref: datetime, jam: float) -> list:
    """Hari WIB lengkap (< hari ref) yang tercakup jendela `jam` jam ke belakang."""
    hari0 = pd.Timestamp(ref).normalize()
    n = int(math.ceil(jam / 24.0))
    return [hari0 - pd.Timedelta(days=k) for k in range(1, n + 1)]


def _kelengkapan(cakupan, hari_list):
    if not hari_list:
        return 0, 0
    if cakupan is None:
        return 0, len(hari_list)
    ok = set(cakupan.loc[cakupan["status"] == "ok", "tanggal"])
    return sum(1 for h in hari_list if h in ok), len(hari_list)


def _status(n_ok, n_perlu):
    if n_perlu == 0 or n_ok == 0:
        return "tanpa_data"
    return "ok" if n_ok >= n_perlu else "sebagian"


def _path_opsional(env, nama_default):
    return Path(os.getenv(env) or (Path(cfg.DATA_DIR) / nama_default))


def _baca_tabel(path: Path):
    try:
        if not path.exists():
            return None
        if path.suffix.lower() == ".csv":
            return pd.read_csv(path)
        return pd.read_parquet(path)
    except Exception:
        return None


# ---------------------------------------------------------------- pemuatan data
def muat_hotspot():
    """Titik panas non-'l' dengan waktu_wib & hari_wib. None bila berkas tak ada/rusak."""
    p = Path(cfg.PATH_FIRMS)
    if not p.exists():
        return None
    try:
        df = pd.read_parquet(p)
    except Exception:
        return None
    if "confidence" in df.columns:
        df = df[df["confidence"].astype(str).str.lower() != "l"]
    df = df.copy()
    df["acq_time"] = pd.to_numeric(df["acq_time"], errors="coerce")
    df = df.dropna(subset=["acq_time", "latitude", "longitude", "acq_date"])
    jam = df["acq_time"].astype(int)
    utc = (pd.to_datetime(df["acq_date"].astype(str))
           + pd.to_timedelta(jam // 100, unit="h")
           + pd.to_timedelta(jam % 100, unit="m"))
    df["waktu_wib"] = utc + pd.Timedelta(hours=7)
    df["hari_wib"] = df["waktu_wib"].dt.normalize()
    df["frp"] = pd.to_numeric(df.get("frp"), errors="coerce")
    return df.reset_index(drop=True)


def muat_cakupan():
    p = Path(cfg.PATH_CAKUPAN)
    if not p.exists():
        return None
    try:
        df = pd.read_parquet(p)
        df["tanggal"] = pd.to_datetime(df["tanggal"]).dt.normalize()
        return df
    except Exception:
        return None


def muat_cuaca():
    p = Path(cfg.PATH_CUACA)
    if not p.exists():
        return None
    try:
        df = pd.read_parquet(p)
        df["tanggal"] = pd.to_datetime(df["tanggal"]).dt.normalize()
        return df
    except Exception:
        return None


def muat_data(today=None) -> dict:
    """Muat semua parquet sekali (cocok dibungkus st.cache_data di UI)."""
    return {"ref": _waktu_acuan(today), "hs": muat_hotspot(),
            "cakupan": muat_cakupan(), "cuaca": muat_cuaca()}


# ---------------------------------------------------------------- angin
def _angin_provinsi(cuaca, ref_date) -> dict:
    """{provinsi: (arah_menuju, kecepatan)} dari rata-rata VEKTOR 2 hari terakhir (<= ref_date)."""
    hasil = {}
    if cuaca is None or cuaca.empty:
        return hasil
    k_arah, k_kec = "wind_direction_10m_dominant", "wind_speed_10m_max"
    if k_arah not in cuaca.columns or k_kec not in cuaca.columns:
        return hasil
    r = pd.Timestamp(ref_date).normalize()
    sub = cuaca[(cuaca["tanggal"] <= r) & (cuaca["tanggal"] >= r - pd.Timedelta(days=1))]
    sub = sub.dropna(subset=[k_arah, k_kec])
    for prov, g in sub.groupby("provinsi"):
        try:
            arah, kec = gu.rata_vektor_arah(g[k_arah].tolist(), g[k_kec].tolist())
        except Exception:
            continue
        if arah is None or kec is None or np.isnan(arah) or np.isnan(kec):
            continue
        hasil[prov] = (float(arah), float(kec))
    return hasil


def angin_lokasi(lat, lon, angin_prov: dict) -> dict:
    nama = list(cfg.PUSAT_PROV)
    jarak = sorted((gu.haversine_km(lat, lon, *cfg.PUSAT_PROV[n]), n) for n in nama)
    for d, n in jarak[:3]:
        if n in angin_prov:
            arah, kec = angin_prov[n]
            return {"arah_menuju": _f(arah, 1), "kecepatan": _f(kec, 1),
                    "arah_asal": _f((arah + 180.0) % 360.0, 1),
                    "sumber": "cuaca_provinsi_terdekat", "cadangan": False,
                    "provinsi_acuan": n, "jarak_ke_pusat_km": _f(d, 0),
                    "catatan": "Rata-rata vektor angin 10 m (2 hari) di titik pusat provinsi; kasar."}
    return {"arah_menuju": float(cfg.ARAH_MENUJU_DEFAULT), "kecepatan": None,
            "arah_asal": _f((cfg.ARAH_MENUJU_DEFAULT + 180.0) % 360.0, 1),
            "sumber": "cadangan_default", "cadangan": True,
            "provinsi_acuan": None, "jarak_ke_pusat_km": None,
            "catatan": f"Data angin tidak tersedia; memakai arah cadangan {cfg.ARAH_MENUJU_DEFAULT} derajat. "
                       "Skor Hilir kurang andal."}


# ---------------------------------------------------------------- RISIKO HULU
def hitung_hulu(lat, lon, hs, cakupan, ref) -> dict:
    jam_list = tuple(cfg.JAM_HULU)
    radii = tuple(cfg.RADIUS_HULU_KM)
    r_maks = max(radii)
    out = {"status": "tanpa_data", "skor": None, "kategori": None,
           "jarak_terdekat_km": {}, "jumlah": {}, "total_frp": {}, "status_jendela": {}, "catatan": []}
    if hs is None or hs.empty:
        out["catatan"].append("Data titik panas tidak tersedia; skor Hulu dikosongkan (bukan nol).")
        return out

    d = _hav(lat, lon, hs["latitude"].values, hs["longitude"].values)
    umur = (pd.Timestamp(ref) - hs["waktu_wib"]).dt.total_seconds().values / 3600.0
    frp = hs["frp"].fillna(0.0).values

    for jam in jam_list:
        k = f"{int(jam)}j"
        m = (umur >= 0) & (umur <= jam)
        dm = d[m]
        n_ok, n_perlu = _kelengkapan(cakupan, _hari_lengkap(ref, jam))
        st = _status(n_ok, n_perlu)
        out["status_jendela"][k] = {"status": st, "hari_ok": n_ok, "hari_diperlukan": n_perlu}
        ada = len(dm) > 0
        out["jarak_terdekat_km"][k] = _f(dm.min(), 1) if ada else None
        jml = {int(r): int((dm <= r).sum()) for r in radii}
        # nol hanya sah bila jendela 'ok'; selain itu hanya batas bawah
        out["jumlah"][k] = jml if (st == "ok" or ada) else {int(r): None for r in radii}
        tf = float(frp[m][dm <= r_maks].sum())
        out["total_frp"][k] = _f(tf, 1) if (st == "ok" or tf > 0) else None
        if st != "ok":
            out["catatan"].append(
                f"Jendela {k}: cakupan unduhan {n_ok}/{n_perlu} hari lengkap -> angka adalah batas bawah.")

    jam_maks = max(jam_list)
    m72 = (umur >= 0) & (umur <= jam_maks) & (d <= r_maks)
    st72 = out["status_jendela"][f"{int(jam_maks)}j"]["status"]
    out["status"] = st72
    if m72.any():
        w_t = np.where(umur[m72] <= min(jam_list), 1.0, 0.5)
        intens = float((w_t * np.exp(-d[m72] / SKALA_HULU_LOKAL_KM) * np.log1p(frp[m72])).sum())
        skor = 100.0 * (1.0 - math.exp(-intens / S0_HULU))
        out["skor"] = _f(skor, 1)
    elif st72 == "ok":
        out["skor"] = 0.0
        out["catatan"].append(
            f"Tidak ada titik panas terdeteksi <= {r_maks} km dalam {int(jam_maks)} jam. "
            "Ini bukan jaminan bebas api (satelit punya celah liputan, awan, dan tutupan asap).")
    else:
        out["catatan"].append("Tidak ada deteksi, tetapi cakupan data tidak lengkap -> skor dikosongkan.")
    out["kategori"] = _kategori(out["skor"])
    return out


# ---------------------------------------------------------------- GAMBUT (opsional)
@lru_cache(maxsize=2)
def _muat_gambut(path_str: str):
    p = Path(path_str)
    if not p.exists():
        return None
    try:
        import geopandas as gpd
        g = gpd.read_parquet(p) if p.suffix.lower() == ".parquet" else gpd.read_file(p)
        g = g.set_crs(4326) if g.crs is None else g.to_crs(4326)
        return g[["geometry"]]
    except Exception:
        return None


def _porsi_gambut(titik: pd.DataFrame):
    """Series porsi titik di atas gambut per klaster, atau None bila data gambut tak ada."""
    g = _muat_gambut(str(_path_opsional("GAMBUT_PATH", "gambut.geojson")))
    if g is None or titik.empty:
        return None
    try:
        import geopandas as gpd
        t = titik.reset_index(drop=True)
        pts = gpd.GeoDataFrame(t[["klaster"]], geometry=gpd.points_from_xy(t["longitude"], t["latitude"]),
                               crs=4326)
        j = gpd.sjoin(pts, g, how="left", predicate="within")
        j = j[~j.index.duplicated(keep="first")]
        j["di_gambut"] = j["index_right"].notna()
        return j.groupby("klaster")["di_gambut"].mean()
    except Exception:
        return None


# ---------------------------------------------------------------- KLASTER PERSISTEN
def klaster_persisten(lat, lon, hs, ref):
    """DBSCAN spatio-temporal (x,y km + hari) di sekitar lokasi.
    Return (klaster_df, titik_df, meta). Klaster persisten = >= DBSCAN_MIN_HARI_PERSISTEN hari WIB berbeda."""
    kolom = ["klaster", "latitude", "longitude", "n_titik", "n_hari", "frp_total",
             "pertama_terlihat", "terakhir_terlihat", "aktif", "jarak_km", "bearing_ke_lokasi",
             "porsi_gambut", "dominan_gambut"]
    kosong = pd.DataFrame(columns=kolom)
    meta = {"status": "tanpa_data", "n_klaster_total": 0, "n_persisten": 0, "n_transien": 0,
            "gambut": "tidak_tersedia", "jendela_hari": JENDELA_KLASTER_HARI}
    if hs is None or hs.empty:
        return kosong, pd.DataFrame(), meta

    mulai = pd.Timestamp(ref) - pd.Timedelta(days=JENDELA_KLASTER_HARI)
    R = max(cfg.RADIUS_HILIR_KM) + 25.0
    sub = hs[(hs["waktu_wib"] >= mulai) & (hs["waktu_wib"] <= pd.Timestamp(ref))].copy()
    if not sub.empty:
        sub["_d"] = _hav(lat, lon, sub["latitude"].values, sub["longitude"].values)
        sub = sub[sub["_d"] <= R].reset_index(drop=True)
    meta["status"] = "ok"
    if len(sub) < DBSCAN_MIN_TITIK:
        return kosong, pd.DataFrame(), meta

    from sklearn.cluster import DBSCAN
    lat0, lon0 = sub["latitude"].mean(), sub["longitude"].mean()
    x = (sub["longitude"] - lon0) * 111.32 * math.cos(math.radians(lat0))
    y = (sub["latitude"] - lat0) * 110.57
    t = (sub["hari_wib"] - sub["hari_wib"].min()).dt.days * DBSCAN_KM_PER_HARI
    sub["klaster"] = DBSCAN(eps=DBSCAN_EPS_KM, min_samples=DBSCAN_MIN_TITIK).fit_predict(
        np.column_stack([x, y, t]))

    min_hari = int(cfg.DBSCAN_MIN_HARI_PERSISTEN)
    jam_aktif = max(cfg.JAM_HULU)
    rec = []
    for k, g in sub[sub["klaster"] >= 0].groupby("klaster"):
        meta["n_klaster_total"] += 1
        n_hari = int(g["hari_wib"].nunique())
        if n_hari < min_hari:
            meta["n_transien"] += 1
            continue
        terakhir = g["waktu_wib"].max()
        clat, clon = float(g["latitude"].mean()), float(g["longitude"].mean())
        rec.append({
            "klaster": int(k), "latitude": clat, "longitude": clon, "n_titik": int(len(g)),
            "n_hari": n_hari, "frp_total": float(g["frp"].fillna(0).sum()),
            "pertama_terlihat": g["waktu_wib"].min(), "terakhir_terlihat": terakhir,
            "aktif": bool((pd.Timestamp(ref) - terakhir).total_seconds() / 3600.0 <= jam_aktif),
            "jarak_km": float(gu.haversine_km(lat, lon, clat, clon)),
            "bearing_ke_lokasi": float(gu.bearing_deg(clat, clon, lat, lon)),
        })
    meta["n_persisten"] = len(rec)
    if not rec:
        return kosong, pd.DataFrame(), meta
    kdf = pd.DataFrame(rec)
    titik = sub[sub["klaster"].isin(kdf["klaster"])].copy()

    porsi = _porsi_gambut(titik)
    if porsi is not None:
        meta["gambut"] = "tersedia"
        kdf["porsi_gambut"] = kdf["klaster"].map(porsi)
        kdf["dominan_gambut"] = kdf["porsi_gambut"] >= 0.5
    else:
        kdf["porsi_gambut"] = np.nan
        kdf["dominan_gambut"] = None
    return kdf[kolom].sort_values("jarak_km").reset_index(drop=True), titik, meta


# ---------------------------------------------------------------- RISIKO HILIR
def hitung_hilir(lat, lon, klaster, arah_menuju, status_klaster, meta_klaster) -> dict:
    radii = tuple(cfg.RADIUS_HILIR_KM)
    lebar = tuple(cfg.SEKTOR_SETENGAH_LEBAR_DERAJAT)
    r_hulu = max(cfg.RADIUS_HULU_KM)
    out = {"status": status_klaster, "skor": None, "kategori": None,
           "parameter_utama": {"radius_km": max(radii), "setengah_lebar_derajat": max(lebar)},
           "sensitivitas": {}, "klaster_penyumbang": [], "n_klaster_persisten_aktif": 0, "catatan": []}
    if status_klaster == "tanpa_data":
        out["catatan"].append("Data titik panas/cakupan tidak tersedia; skor Hilir dikosongkan (bukan nol).")
        return out
    aktif = klaster[klaster["aktif"]] if len(klaster) else klaster
    out["n_klaster_persisten_aktif"] = int(len(aktif))
    out["catatan"].append(
        f"Hanya klaster persisten (>= {cfg.DBSCAN_MIN_HARI_PERSISTEN} hari) yang aktif <= {max(cfg.JAM_HULU)} jam "
        f"dan berjarak > {r_hulu} km (di dalam {r_hulu} km dihitung sebagai Hulu) yang menyumbang skor Hilir.")
    if status_klaster != "ok":
        out["catatan"].append("Cakupan unduhan 7 hari tidak lengkap -> skor Hilir adalah batas bawah.")

    def _skor(R, hw, simpan=False):
        s, sumbang = 0.0, []
        for _, c in aktif.iterrows():
            d = c["jarak_km"]
            if not (r_hulu < d <= R):
                continue
            b = c["bearing_ke_lokasi"]
            if not gu.dalam_kerucut(b, arah_menuju, hw):
                continue
            theta = float(gu.selisih_sudut(b, arah_menuju))
            w = math.exp(-d / float(cfg.SKALA_ABU_KM)) * max(0.0, math.cos(math.radians(theta))) \
                * math.log1p(c["frp_total"])
            s += w
            if simpan:
                sumbang.append({"klaster": int(c["klaster"]), "latitude": _f(c["latitude"], 4),
                                "longitude": _f(c["longitude"], 4), "jarak_km": _f(d, 1),
                                "n_titik": int(c["n_titik"]), "n_hari": int(c["n_hari"]),
                                "frp_total": _f(c["frp_total"], 1), "selisih_arah_derajat": _f(theta, 1),
                                "porsi_gambut": _f(c["porsi_gambut"], 2), "bobot": _f(w, 4)})
        return s, sumbang

    for R in radii:
        for hw in lebar:
            s, _ = _skor(R, hw)
            ada = s > 0
            sk = 100.0 * (1.0 - math.exp(-s / S0_HILIR)) if ada else (0.0 if status_klaster == "ok" else None)
            out["sensitivitas"][f"{int(R)}km_{hw:g}deg"] = _f(sk, 1)

    s, sumbang = _skor(max(radii), max(lebar), simpan=True)
    out["klaster_penyumbang"] = sorted(sumbang, key=lambda z: -z["bobot"])
    if s > 0:
        out["skor"] = _f(100.0 * (1.0 - math.exp(-s / S0_HILIR)), 1)
    elif status_klaster == "ok":
        out["skor"] = 0.0
        out["catatan"].append("Tidak ada klaster api persisten di hulu angin dalam sektor. "
                              "Bukan jaminan udara bersih (asap dari luar radius/jangkauan data tidak terhitung).")
    else:
        out["catatan"].append("Tidak ada klaster di sektor, tetapi cakupan tidak lengkap -> skor dikosongkan.")
    out["kategori"] = _kategori(out["skor"])
    return out


# ---------------------------------------------------------------- PAPARAN MANUSIA (opsional)
def overlay_kerentanan(lat, lon) -> dict:
    """Indeks Paparan Manusia 0-100 dari kepadatan BPS + faskes/sekolah OSM.
    Berkas opsional (tidak dikarang): DATA_DIR/kepadatan_bps.parquet|csv (nama, latitude, longitude,
    kepadatan_km2) dan DATA_DIR/fasilitas_osm.parquet|csv (jenis faskes|sekolah, latitude, longitude).
    Override path: BPS_PATH, OSM_PATH."""
    out = {"status": "tidak_tersedia", "indeks": None, "tingkat": None,
           "kepadatan": {"status": "tidak_tersedia"}, "fasilitas": {"status": "tidak_tersedia"},
           "catatan": []}
    komp = []

    bps = _baca_tabel(_path_opsional("BPS_PATH", "kepadatan_bps.parquet"))
    if bps is None:
        bps = _baca_tabel(_path_opsional("BPS_PATH", "kepadatan_bps.csv"))
    if bps is not None and {"latitude", "longitude", "kepadatan_km2"} <= set(bps.columns) and len(bps):
        bps = bps.dropna(subset=["latitude", "longitude", "kepadatan_km2"])
        if len(bps):
            d = _hav(lat, lon, bps["latitude"].values, bps["longitude"].values)
            i = int(np.argmin(d))
            if d[i] <= JARAK_MAKS_BPS_KM:
                k = float(bps["kepadatan_km2"].iloc[i])
                n = min(1.0, math.log1p(max(k, 0.0)) / math.log1p(REF_KEPADATAN))
                out["kepadatan"] = {"status": "ok", "kepadatan_km2": _f(k, 1), "norm": _f(n, 3),
                                    "wilayah_terdekat": str(bps["nama"].iloc[i]) if "nama" in bps else None,
                                    "jarak_ke_titik_data_km": _f(d[i], 1)}
                komp.append(n)
            else:
                out["kepadatan"] = {"status": "di_luar_jangkauan",
                                    "jarak_ke_titik_data_km": _f(d[i], 1)}

    osm = _baca_tabel(_path_opsional("OSM_PATH", "fasilitas_osm.parquet"))
    if osm is None:
        osm = _baca_tabel(_path_opsional("OSM_PATH", "fasilitas_osm.csv"))
    if osm is not None and {"latitude", "longitude", "jenis"} <= set(osm.columns):
        d = _hav(lat, lon, osm["latitude"].values, osm["longitude"].values)
        dalam = osm[d <= RADIUS_FASILITAS_KM]
        jenis = dalam["jenis"].astype(str).str.lower()
        n_f, n_s = int((jenis == "faskes").sum()), int((jenis == "sekolah").sum())
        n = min(1.0, math.log1p(n_f + n_s) / math.log1p(REF_FASILITAS))
        out["fasilitas"] = {"status": "ok", "radius_km": RADIUS_FASILITAS_KM, "n_faskes": n_f,
                            "n_sekolah": n_s, "norm": _f(n, 3)}
        komp.append(n)

    if komp:
        idx = 100.0 * float(np.mean(komp))
        out["indeks"] = _f(idx, 1)
        out["tingkat"] = "rendah" if idx < 33 else ("sedang" if idx < 66 else "tinggi")
        out["status"] = "lengkap" if len(komp) == 2 else "sebagian"
        if len(komp) == 1:
            out["catatan"].append("Hanya satu komponen tersedia; indeks sebagian.")
        out["catatan"].append("Indeks menggambarkan potensi jumlah/kelompok orang terpapar (heuristik), "
                              "bukan paparan asap aktual.")
    else:
        out["catatan"].append("Data BPS dan OSM belum ada di repo; Indeks Paparan Manusia dikosongkan.")
    return out


# ---------------------------------------------------------------- API UTAMA
def cek_risiko_lokasi(lat: float, lon: float, today=None, data: dict | None = None) -> dict:
    """Risiko Hulu dan Hilir terpisah untuk satu koordinat. Return dict siap JSON."""
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Koordinat tidak valid.")
    data = data or muat_data(today)
    ref, hs, cak, cuaca = data["ref"], data["hs"], data["cakupan"], data["cuaca"]

    catatan = []
    b = cfg.BBOX_IDN
    if not (b[0] <= lon <= b[2] and b[1] <= lat <= b[3]):
        catatan.append("Lokasi di luar kotak batas Indonesia; data titik panas/angin mungkin tidak relevan.")

    angin = angin_lokasi(lat, lon, _angin_provinsi(cuaca, ref.date() if hasattr(ref, "date") else ref))
    hulu = hitung_hulu(lat, lon, hs, cak, ref)

    kdf, _titik, kmeta = klaster_persisten(lat, lon, hs, ref)
    if hs is None or hs.empty:
        st_kl = "tanpa_data"
    else:
        n_ok, n_perlu = _kelengkapan(cak, _hari_lengkap(ref, JENDELA_KLASTER_HARI * 24))
        st_kl = _status(n_ok, n_perlu)
        kmeta["status"] = st_kl
        kmeta["hari_ok"], kmeta["hari_diperlukan"] = n_ok, n_perlu
    hilir = hitung_hilir(lat, lon, kdf, angin["arah_menuju"], st_kl, kmeta)
    if angin["cadangan"]:
        hilir["catatan"].append("Memakai arah angin cadangan (data angin gagal diunduh).")

    klaster_out = []
    for _, c in kdf.iterrows():
        klaster_out.append({
            "klaster": int(c["klaster"]), "latitude": _f(c["latitude"], 4), "longitude": _f(c["longitude"], 4),
            "jarak_km": _f(c["jarak_km"], 1), "n_titik": int(c["n_titik"]), "n_hari": int(c["n_hari"]),
            "frp_total": _f(c["frp_total"], 1), "aktif": bool(c["aktif"]),
            "terakhir_terlihat": str(c["terakhir_terlihat"]),
            "porsi_gambut": _f(c["porsi_gambut"], 2)})

    manusia = overlay_kerentanan(lat, lon)

    kat = [k for k in (hulu["kategori"], hilir["kategori"]) if k]
    badge = max(kat, key=KATEGORI_BADGE.index) if kat else "Tidak ada data"

    return {
        "lokasi": {"lat": lat, "lon": lon},
        "waktu_acuan_wib": ref.strftime("%Y-%m-%d %H:%M"),
        "badge": badge,
        "badge_catatan": "Badge = kategori tertinggi antara Hulu dan Hilir; skor keduanya tetap terpisah.",
        "hulu": hulu,
        "hilir": hilir,
        "angin": angin,
        "klaster": {"meta": kmeta, "daftar": klaster_out},
        "paparan_manusia": manusia,
        "catatan": catatan,
        "keterbatasan": KETERBATASAN_UMUM + (
            [] if kmeta.get("gambut") == "tersedia"
            else ["Overlay gambut tidak tersedia (berkas belum ada); tidak ada penilaian gambut."]),
    }


# ---------------------------------------------------------------- MATRIKS PENGIRIM vs PENERIMA
def matriks_pengirim_penerima(today=None, data: dict | None = None):
    """Matriks skor transfer asap (provinsi asal titik panas -> pusat provinsi penerima), 72 jam terakhir.
    sel = sum_titik FRP * exp(-jarak/SKALA_JARAK_KM) * max(0, cos(bearing - arah_menuju_titik)).
    Return (matriks DataFrame|None, ringkasan DataFrame|None, meta dict). Skor relatif, bukan konsentrasi asap."""
    data = data or muat_data(today)
    ref, hs, cak, cuaca = data["ref"], data["hs"], data["cakupan"], data["cuaca"]
    receivers = list(cfg.PUSAT_PROV)
    jam = max(cfg.JAM_HULU)
    meta = {"status": "tanpa_data", "jam": int(jam), "n_titik": 0, "n_titik_tanpa_provinsi": 0,
            "n_penerima_angin_cadangan": 0,
            "catatan": ["Penerima = titik pusat provinsi (kasar); skor relatif, bukan PM2.5.",
                        "Angin per titik = angin provinsi fokus terdekat."]}
    if hs is None or hs.empty:
        meta["catatan"].append("Data titik panas tidak tersedia.")
        return None, None, meta

    n_ok, n_perlu = _kelengkapan(cak, _hari_lengkap(ref, jam))
    meta["status"] = _status(n_ok, n_perlu)
    meta["hari_ok"], meta["hari_diperlukan"] = n_ok, n_perlu
    umur = (pd.Timestamp(ref) - hs["waktu_wib"]).dt.total_seconds() / 3600.0
    sub = hs[(umur >= 0) & (umur <= jam)].reset_index(drop=True)
    meta["n_titik"] = int(len(sub))
    if sub.empty:
        mat = pd.DataFrame(columns=receivers, dtype=float)
        if meta["status"] != "ok":
            meta["catatan"].append("Tidak ada deteksi dengan cakupan tidak lengkap: tidak dapat dibuktikan nol.")
        return mat, None, meta

    try:
        from src.forecast_30d import tetapkan_provinsi
        sub = tetapkan_provinsi(sub)
    except Exception as e:  # poligon/geopandas bermasalah
        meta["status"] = "gagal_poligon"
        meta["catatan"].append(f"Penetapan provinsi gagal: {type(e).__name__}.")
        return None, None, meta
    meta["n_titik_tanpa_provinsi"] = int(sub["provinsi"].isna().sum())
    sub = sub.dropna(subset=["provinsi"]).reset_index(drop=True)
    if sub.empty:
        return None, None, meta

    clat = np.array([cfg.PUSAT_PROV[n][0] for n in receivers])
    clon = np.array([cfg.PUSAT_PROV[n][1] for n in receivers])
    angin_prov = _angin_provinsi(cuaca, ref.date())
    arah_c = np.array([angin_prov[n][0] if n in angin_prov else float(cfg.ARAH_MENUJU_DEFAULT)
                       for n in receivers])
    meta["n_penerima_angin_cadangan"] = int(sum(1 for n in receivers if n not in angin_prov))

    la, lo = sub["latitude"].values[:, None], sub["longitude"].values[:, None]
    d = _hav(la, lo, clat[None, :], clon[None, :])
    brg = _bear(la, lo, clat[None, :], clon[None, :])
    arah_h = arah_c[d.argmin(axis=1)]
    sel = _selisih(brg, arah_h[:, None])
    w = (sub["frp"].fillna(0.0).values[:, None] * np.exp(-d / float(cfg.SKALA_JARAK_KM))
         * np.clip(np.cos(np.radians(sel)), 0.0, None))

    wdf = pd.DataFrame(w, columns=receivers)
    wdf["pengirim"] = sub["provinsi"].values
    mat = wdf.groupby("pengirim").sum()
    n_titik = sub.groupby("provinsi").size()

    prov_all = sorted(set(mat.index) | set(receivers))
    rows = []
    for p in prov_all:
        kirim = float(mat.loc[p].drop(labels=[p], errors="ignore").sum()) if p in mat.index else 0.0
        lokal = float(mat.loc[p, p]) if (p in mat.index and p in mat.columns) else (
            0.0 if p in mat.index else None)
        terima = float(mat[p].drop(labels=[p], errors="ignore").sum()) if p in mat.columns else None
        if terima is None:
            peran = "bukan penerima terpetakan"
        elif kirim > terima * 1.5:
            peran = "pengirim dominan"
        elif terima > kirim * 1.5:
            peran = "penerima dominan"
        else:
            peran = "seimbang/campuran"
        rows.append({"provinsi": p, "n_titik_72j": int(n_titik.get(p, 0)), "kirim_ke_luar": kirim,
                     "lokal": lokal, "terima_dari_luar": terima, "peran": peran})
    ring = pd.DataFrame(rows).set_index("provinsi")
    if meta["status"] != "ok":
        meta["catatan"].append("Cakupan unduhan 72 jam tidak lengkap -> skor adalah batas bawah.")
    return mat, ring, meta


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Cek risiko spasial karhutla (Hulu vs Hilir).")
    ap.add_argument("lat", type=float)
    ap.add_argument("lon", type=float)
    ap.add_argument("--today", default=None, help="YYYY-MM-DD (uji/rerun)")
    ap.add_argument("--matriks", action="store_true", help="cetak juga ringkasan matriks pengirim/penerima")
    a = ap.parse_args(argv)
    data = muat_data(a.today)
    hasil = cek_risiko_lokasi(a.lat, a.lon, a.today, data)
    print(json.dumps(hasil, ensure_ascii=False, indent=2, default=str))
    if a.matriks:
        _m, ring, meta = matriks_pengirim_penerima(a.today, data)
        print(json.dumps(meta, ensure_ascii=False, indent=2, default=str))
        if ring is not None:
            print(ring.round(2).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
