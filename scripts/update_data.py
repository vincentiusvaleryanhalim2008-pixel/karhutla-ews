#!/usr/bin/env python
"""Sprint 2: pipeline harian data karhutla (NASA FIRMS + Open-Meteo).

Keluaran (semua di cfg.DATA_DIR):
  firms_6m.parquet        deteksi mentah VIIRS S-NPP (SP + NRT), jendela tepat 180 hari WIB, incremental
  cakupan_harian.parquet  status unduh per hari WIB (ok | gagal_unduh | belum_tersedia)
  weather_6m.parquet      cuaca harian per provinsi: historis 180 hari + prakiraan 16 hari + fitur turunan

Jalankan:  python scripts/update_data.py [--force] [--hanya firms|cuaca] [--today YYYY-MM-DD]
Secret: FIRMS_MAP_KEY (wajib), OPEN_METEO_API_KEY (opsional) dari env/.env/Secrets. Tidak pernah dicetak.

Helper untuk web (tidak menyimpan massal): ambil_kualitas_udara(lat, lon).

Prinsip: hari tanpa data = KOSONG (gagal_unduh / belum_tersedia), bukan nol. Nol hanya sah bila unduhan sukses.
FIRMS tidak mengukur awan: nol deteksi saat berawan bukan bukti tidak ada api (proksi: cloud_cover_mean).
"""
from __future__ import annotations

import argparse
import io
import logging
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config as cfg  # noqa: E402

LOG = logging.getLogger("update_data")

# ---------- Parameter pipeline (bukan hasil data) ----------
KOLOM_FIRMS = ["latitude", "longitude", "acq_date", "acq_time", "frp", "confidence", "sumber", "tgl_wib"]
KOLOM_UNDUH = ["latitude", "longitude", "acq_date", "acq_time", "frp", "confidence"]
KUNCI_DEDUP = ["latitude", "longitude", "acq_date", "acq_time"]
AMBANG_HARI_KERING_MM = 1.0     # hari kering: hujan < 1 mm (konvensi umum CDD)
WARMUP_CUACA_HARI = 30          # unduh ekstra sebelum jendela agar rolling 7/14 hari dan HTH terisi
ARSIP_TERLAMBAT_HARI = 5        # arsip Open-Meteo terlambat sekitar 5 hari
PRAKIRAAN_HARI = 16
OM_BATCH = 10                   # lokasi per permintaan Open-Meteo
JEDA_FIRMS_DETIK = 1.0
TIMEZONE_OM = "Asia/Bangkok"    # UTC+7, sama dengan WIB (konvensi notebook)

# ---------- Penjaga rahasia ----------
_RAHASIA: set[str] = set()


def _bersihkan(teks: str) -> str:
    for s in _RAHASIA:
        if s:
            teks = teks.replace(s, "***")
    return teks


class _FilterRahasia(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = _bersihkan(record.getMessage())
        record.args = ()
        return True


class GagalUnduh(Exception):
    """Unduhan gagal setelah retry. Pesan TIDAK boleh memuat URL berkunci."""


def _http_get(url: str, params: dict | None = None, label: str = "request",
              timeout: int = 90, percobaan: int = 4) -> requests.Response:
    """GET dengan retry + exponential backoff. Hanya mencatat label dan kode status, tidak pernah URL."""
    jeda, terakhir = 3.0, "tidak diketahui"
    for i in range(1, percobaan + 1):
        try:
            r = requests.get(url, params=params, timeout=timeout,
                             headers={"User-Agent": cfg.user_agent_nominatim()})
            if r.status_code == 200:
                return r
            terakhir = f"HTTP {r.status_code}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break                                   # kesalahan permanen (mis. 400/401/403): jangan retry
        except requests.RequestException as e:          # pesan exception bisa memuat URL: catat nama kelasnya saja
            terakhir = type(e).__name__
        if i < percobaan:
            LOG.warning("%s gagal (%s); ulang %d/%d dalam %.0f dtk", label, terakhir, i, percobaan - 1, jeda)
            time.sleep(jeda)
            jeda *= 2
    raise GagalUnduh(f"{label}: {terakhir}")


def _tulis_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)                                    # atomik: tidak ada file setengah jadi


def _baca_parquet(path: Path) -> pd.DataFrame | None:
    if path.exists():
        try:
            return pd.read_parquet(path)
        except Exception as e:
            LOG.error("Gagal membaca %s (%s); dianggap belum ada", path.name, type(e).__name__)
    return None


# =====================================================================
# FIRMS
# =====================================================================
def _firms_kosong() -> pd.DataFrame:
    return pd.DataFrame({
        "latitude": pd.Series(dtype="float64"), "longitude": pd.Series(dtype="float64"),
        "acq_date": pd.Series(dtype="object"), "acq_time": pd.Series(dtype="int64"),
        "frp": pd.Series(dtype="float64"), "confidence": pd.Series(dtype="object"),
        "sumber": pd.Series(dtype="object"), "tgl_wib": pd.Series(dtype="datetime64[ns]"),
    })


def _tambah_tgl_wib(df: pd.DataFrame) -> pd.DataFrame:
    """tgl_wib = tanggal (UTC + 7 jam). acq_time FIRMS = UTC HHMM."""
    t = df["acq_time"].astype("int64")
    utc = (pd.to_datetime(df["acq_date"], format="%Y-%m-%d")
           + pd.to_timedelta(t // 100, unit="h") + pd.to_timedelta(t % 100, unit="m"))
    df["tgl_wib"] = (utc + pd.Timedelta(hours=7)).dt.normalize().astype("datetime64[ns]")
    return df


def unduh_firms_blok(key: str, sumber: str, mulai_utc: date, n_hari: int) -> pd.DataFrame:
    """Satu permintaan FIRMS Area API (<= FIRMS_MAX_HARI hari, tanggal UTC). Mengembalikan deteksi mentah.
    Blok sukses tanpa deteksi -> DataFrame kosong (sah). Kegagalan -> GagalUnduh."""
    barat, selatan, timur, utara = cfg.BBOX_IDN
    url = (f"{cfg.URL_FIRMS}/area/csv/{key}/{sumber}/{barat},{selatan},{timur},{utara}/"
           f"{n_hari}/{mulai_utc.isoformat()}")
    r = _http_get(url, label=f"FIRMS {sumber} {mulai_utc}+{n_hari}h")
    teks = r.text.strip()
    if not teks:
        return _firms_kosong().iloc[:, :6]
    if not teks.startswith("latitude"):
        # Kunci tidak valid / kuota transaksi habis: FIRMS membalas teks biasa, bukan CSV
        raise GagalUnduh(f"FIRMS {sumber} {mulai_utc}: balasan bukan CSV (cek kunci/kuota)")
    df = pd.read_csv(io.StringIO(teks), dtype={"confidence": str, "acq_date": str})
    hilang = [c for c in KOLOM_UNDUH if c not in df.columns]
    if hilang:
        raise GagalUnduh(f"FIRMS {sumber}: kolom hilang {hilang}")
    df = df[KOLOM_UNDUH].copy()
    for c in ("latitude", "longitude", "frp"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["acq_time"] = pd.to_numeric(df["acq_time"], errors="coerce")
    df["confidence"] = df["confidence"].astype(str).str.strip().str.lower()
    df = df.dropna(subset=["latitude", "longitude", "acq_date", "acq_time"])
    df["acq_time"] = df["acq_time"].astype("int64")
    return df.reset_index(drop=True)


def _unduh_blok(key: str, sumber: str, mulai: date, n: int):
    """-> (DataFrame | None, sumber_dipakai). None = gagal (tidak boleh ditulis ke cache).
    Jika SP kosong (belum diproses), coba NRT; kosong di keduanya dicatat apa adanya + peringatan."""
    try:
        df = unduh_firms_blok(key, sumber, mulai, n)
    except GagalUnduh as e:
        LOG.error("Blok gagal: %s", e)
        return None, sumber
    if df.empty and sumber == cfg.SUMBER_SP:
        LOG.warning("SP kosong untuk %s+%dh (mungkin belum diproses); mencoba NRT", mulai, n)
        time.sleep(JEDA_FIRMS_DETIK)
        try:
            df2 = unduh_firms_blok(key, cfg.SUMBER_NRT, mulai, n)
        except GagalUnduh as e:
            LOG.error("Cadangan NRT gagal: %s", e)
            return None, sumber                          # tidak bisa memastikan -> anggap gagal, bukan nol
        if not df2.empty:
            return df2, cfg.SUMBER_NRT
    if df.empty:
        LOG.warning("Blok %s+%dh sukses tetapi 0 deteksi se-Indonesia; dicatat 'ok' (sesuai kontrak), periksa manual", mulai, n)
    return df, sumber


def rencana_blok(tgl_utc, batas_sp: date) -> list[tuple[str, date, int]]:
    """Kelompokkan tanggal UTC menjadi blok berurutan satu sumber, maks FIRMS_MAX_HARI hari.
    -> [(sumber, tanggal_mulai, n_hari)]. SP untuk tanggal <= batas_sp, NRT setelahnya."""
    blok: list[tuple[str, date, int]] = []
    run: list[tuple[date, str]] = []

    def tutup():
        for i in range(0, len(run), cfg.FIRMS_MAX_HARI):
            potong = run[i:i + cfg.FIRMS_MAX_HARI]
            blok.append((potong[0][1], potong[0][0], len(potong)))

    for d in sorted(set(tgl_utc)):
        s = cfg.SUMBER_SP if d <= batas_sp else cfg.SUMBER_NRT
        if run and (d - run[-1][0]).days == 1 and run[-1][1] == s:
            run.append((d, s))
        else:
            tutup()
            run = [(d, s)]
    tutup()
    return blok


def perbarui_firms(today: date, force: bool = False) -> bool:
    """Incremental: unduh hanya hari yang belum ada / gagal / masih NRT. True bila minimal sebagian sukses."""
    key = cfg.firms_key()
    _RAHASIA.add(key)
    awal, akhir = cfg.jendela_data(today)
    batas = cfg.batas_sp_nrt(today)
    kemarin = today - timedelta(days=1)
    utc_maks = min(akhir, datetime.now(timezone.utc).date())
    hari_wib = [awal + timedelta(days=i) for i in range((akhir - awal).days + 1)]

    firms_lama, cak_lama = _baca_parquet(cfg.PATH_FIRMS), _baca_parquet(cfg.PATH_CAKUPAN)
    if firms_lama is None or cak_lama is None:
        force, firms_lama, cak_lama = True, _firms_kosong(), pd.DataFrame(columns=["tanggal", "status", "n_deteksi"])
    status_lama: dict[date, str] = {}
    if not force:
        status_lama = {t.date(): s for t, s in zip(pd.to_datetime(cak_lama["tanggal"]), cak_lama["status"])}
    if not firms_lama.empty:
        firms_lama["tgl_wib"] = pd.to_datetime(firms_lama["tgl_wib"]).astype("datetime64[ns]")

    # Hari WIB yang masih NRT padahal sudah layak SP (mis. SP dulu kosong) diunduh ulang
    nrt_tua: set[date] = set()
    if not firms_lama.empty:
        nrt_tua = set(pd.DatetimeIndex(firms_lama.loc[firms_lama["sumber"] == "NRT", "tgl_wib"].unique()).date)

    perlu = [d for d in hari_wib
             if force or status_lama.get(d) != "ok"
             or d >= batas - timedelta(days=2)           # NRT + margin 2 hari agar peralihan NRT->SP tertangkap
             or (d in nrt_tua and d <= batas)]
    utc_perlu = sorted({u for d in perlu for u in (d - timedelta(days=1), d)
                        if awal - timedelta(days=1) <= u <= utc_maks})   # 1 hari WIB = 2 tanggal UTC
    blok = rencana_blok(utc_perlu, batas)
    LOG.info("FIRMS: %d hari WIB perlu diunduh, %d tanggal UTC, %d permintaan", len(perlu), len(utc_perlu), len(blok))

    utc_ok: set[date] = set()
    baru: list[pd.DataFrame] = []
    n_gagal = 0
    for sumber, mulai, n in blok:
        df, dipakai = _unduh_blok(key, sumber, mulai, n)
        if df is None:
            n_gagal += 1
        else:
            utc_ok |= {mulai + timedelta(days=i) for i in range(n)}
            if not df.empty:
                df = df.copy()
                df["sumber"] = "SP" if dipakai == cfg.SUMBER_SP else "NRT"
                baru.append(df)
        time.sleep(JEDA_FIRMS_DETIK)

    # ---- gabung ke cache: ganti HANYA tanggal UTC yang sukses diunduh; blok gagal tidak menyentuh cache ----
    firms = firms_lama[~firms_lama["acq_date"].isin({d.isoformat() for d in utc_ok})] if utc_ok else firms_lama
    bagian = [firms] + [_tambah_tgl_wib(b) for b in baru]
    firms = pd.concat([b for b in bagian if not b.empty], ignore_index=True) if any(not b.empty for b in bagian) else _firms_kosong()
    if not firms.empty:
        firms = firms.drop_duplicates(subset=KUNCI_DEDUP, keep="last")
        firms = firms[(firms["tgl_wib"] >= pd.Timestamp(awal)) & (firms["tgl_wib"] <= pd.Timestamp(akhir))]  # pangkas ke 180 hari
        firms = firms.sort_values(["tgl_wib", "acq_time", "latitude", "longitude"])
    firms = firms[KOLOM_FIRMS].reset_index(drop=True)
    firms = firms.astype({"latitude": "float64", "longitude": "float64", "acq_time": "int64", "frp": "float64"})

    # ---- cakupan harian ----
    hitung = firms.groupby(firms["tgl_wib"].dt.date).size().to_dict() if not firms.empty else {}
    perlu_set = set(perlu)
    baris = []
    for d in hari_wib:
        if d in perlu_set:
            if d > kemarin:
                status = "belum_tersedia"                # hari berjalan: NRT belum lengkap, bukan hari penuh
            elif all(u in utc_ok for u in (d - timedelta(days=1), d)):
                status = "ok"
            elif status_lama.get(d) == "ok":
                status = "ok"                            # unduh ulang gagal tetapi data lama pernah lengkap
            else:
                status = "gagal_unduh"
        else:
            status = status_lama.get(d, "gagal_unduh")
        baris.append({"tanggal": pd.Timestamp(d), "status": status,
                      "n_deteksi": hitung.get(d, 0) if status == "ok" else pd.NA})   # kosong != nol
    cak = pd.DataFrame(baris)
    cak["tanggal"] = cak["tanggal"].astype("datetime64[ns]")
    cak["n_deteksi"] = cak["n_deteksi"].astype("Int64")

    _tulis_parquet(firms, cfg.PATH_FIRMS)
    _tulis_parquet(cak, cfg.PATH_CAKUPAN)
    rk = cak["status"].value_counts().to_dict()
    LOG.info("FIRMS selesai: %d deteksi tersimpan; cakupan %s; blok gagal %d/%d", len(firms), rk, n_gagal, len(blok))
    return not (blok and n_gagal == len(blok))


# =====================================================================
# Open-Meteo
# =====================================================================
def _om_key() -> str | None:
    k = cfg.get_secret("OPEN_METEO_API_KEY")
    if k:
        _RAHASIA.add(k)
    return k


def _om_url(url: str) -> str:
    if not _om_key():
        return url
    return (url.replace("://api.", "://customer-api.").replace("://archive-api.", "://customer-archive-api.")
               .replace("://air-quality-api.", "://customer-air-quality-api."))


def _om_get(url: str, params: dict, label: str, percobaan: int = 4):
    p = dict(params)
    k = _om_key()
    if k:
        p["apikey"] = k
    return _http_get(_om_url(url), p, label=label, percobaan=percobaan).json()


def _unduh_om_harian(url: str, lokasi: list[tuple[str, float, float]], extra: dict, label: str) -> dict[str, pd.DataFrame]:
    hasil: dict[str, pd.DataFrame] = {}
    for i in range(0, len(lokasi), OM_BATCH):
        sub = lokasi[i:i + OM_BATCH]
        params = {"latitude": ",".join(str(la) for _, la, _ in sub), "longitude": ",".join(str(lo) for _, _, lo in sub),
                  "daily": ",".join(cfg.OM_HARIAN), "timezone": TIMEZONE_OM, **extra}
        js = _om_get(url, params, label=f"Open-Meteo {label}")
        if isinstance(js, dict):
            js = [js]
        if len(js) != len(sub):
            raise GagalUnduh(f"Open-Meteo {label}: jumlah lokasi tidak cocok")
        for (nama, _, _), item in zip(sub, js):
            d = item.get("daily")
            if not d or "time" not in d:
                raise GagalUnduh(f"Open-Meteo {label}: tanpa data harian untuk {nama}")
            df = pd.DataFrame(d).rename(columns={"time": "tanggal"})
            df["tanggal"] = pd.to_datetime(df["tanggal"])
            for v in cfg.OM_HARIAN:
                df[v] = pd.to_numeric(df[v], errors="coerce") if v in df.columns else np.nan
            hasil[nama] = df[["tanggal"] + cfg.OM_HARIAN]
        time.sleep(0.5)
    return hasil


def _fitur_turunan(df: pd.DataFrame) -> pd.DataFrame:
    """df: satu provinsi, urut tanggal harian tanpa celah. Tambah hth, hujan_7d, hujan_14d, doy, sin/cos."""
    p = df["precipitation_sum"]
    hth, n = [], 0
    for v in p.to_numpy():
        if np.isnan(v):
            hth.append(np.nan)
            n = 0                                        # data hilang memutus hitungan (tidak ditebak)
        else:
            n = n + 1 if v < AMBANG_HARI_KERING_MM else 0
            hth.append(n)
    df["hth"] = hth                                      # Hari Tanpa Hujan berturut (CDD); kiri-tersensor pada awal warm-up
    df["hujan_7d"] = p.rolling(7, min_periods=7).sum()
    df["hujan_14d"] = p.rolling(14, min_periods=14).sum()
    df["doy"] = df["tanggal"].dt.dayofyear
    df["sin_doy"] = np.sin(2 * np.pi * df["doy"] / 365.25)
    df["cos_doy"] = np.cos(2 * np.pi * df["doy"] / 365.25)
    return df


def perbarui_cuaca(today: date) -> bool:
    """Arsip (<= today-6) + forecast API (sisanya + 16 hari ke depan) per provinsi (titik PUSAT_PROV).
    Semua-atau-tidak-sama-sekali: jika ada yang gagal, file lama dibiarkan."""
    awal, _ = cfg.jendela_data(today)
    mulai = awal - timedelta(days=WARMUP_CUACA_HARI)
    akhir_arsip = today - timedelta(days=ARSIP_TERLAMBAT_HARI + 1)
    lokasi = [(n, *cfg.PUSAT_PROV[n]) for n in cfg.PROV_FOKUS if n in cfg.PUSAT_PROV]
    try:
        arsip = _unduh_om_harian(cfg.URL_OM_ARSIP, lokasi,
                                 {"start_date": mulai.isoformat(), "end_date": akhir_arsip.isoformat()}, "arsip")
        prak = _unduh_om_harian(cfg.URL_OM_PRAKIRAAN, lokasi,
                                {"past_days": ARSIP_TERLAMBAT_HARI + 2, "forecast_days": PRAKIRAAN_HARI}, "prakiraan")
    except GagalUnduh as e:
        LOG.error("Cuaca gagal, file lama dipertahankan: %s", e)
        return False

    tgl_penuh = pd.date_range(mulai, today + timedelta(days=PRAKIRAAN_HARI - 1), freq="D")
    batas_arsip = pd.Timestamp(akhir_arsip)
    hasil = []
    for nama, la, lo in lokasi:
        a = arsip[nama][arsip[nama]["tanggal"] <= batas_arsip].assign(sumber_cuaca="arsip")
        p = prak[nama][prak[nama]["tanggal"] > batas_arsip].assign(sumber_cuaca="forecast_api")
        df = (pd.concat([a, p]).drop_duplicates("tanggal", keep="first")
                .set_index("tanggal").reindex(tgl_penuh))
        df.index.name = "tanggal"
        df["sumber_cuaca"] = df["sumber_cuaca"].fillna("kosong")
        df = _fitur_turunan(df.reset_index())
        df = df[df["tanggal"] >= pd.Timestamp(awal)].copy()      # buang warm-up
        df.insert(1, "provinsi", nama)
        df.insert(2, "lat", la)
        df.insert(3, "lon", lo)
        hasil.append(df)
    cuaca = pd.concat(hasil, ignore_index=True)
    cuaca["is_prakiraan"] = cuaca["tanggal"] > pd.Timestamp(today)
    cuaca["tanggal"] = cuaca["tanggal"].astype("datetime64[ns]")
    cuaca = cuaca.sort_values(["provinsi", "tanggal"]).reset_index(drop=True)
    kosong = int((cuaca["sumber_cuaca"] == "kosong").sum())
    if kosong:
        LOG.warning("Cuaca: %d baris provinsi-hari tanpa data (NaN, tidak diisi)", kosong)
    _tulis_parquet(cuaca, cfg.PATH_CUACA)
    LOG.info("Cuaca selesai: %d baris, %d provinsi, %s s/d %s", len(cuaca), len(lokasi),
             cuaca["tanggal"].min().date(), cuaca["tanggal"].max().date())
    return True


def ambil_kualitas_udara(lat: float, lon: float) -> dict | None:
    """Helper live (hanya saat pengguna mencari lokasi; tidak disimpan massal).
    -> {'waktu','pm2_5','pm10','us_aqi','per_jam': DataFrame(48 jam), 'catatan'} atau None bila gagal.
    ESTIMASI MODEL (Open-Meteo/CAMS), bukan pengukuran sensor di lokasi."""
    params = {"latitude": lat, "longitude": lon, "current": ",".join(cfg.OM_UDARA_JAM),
              "hourly": ",".join(cfg.OM_UDARA_JAM), "past_days": 1, "forecast_days": 1, "timezone": TIMEZONE_OM}
    try:
        js = _om_get(cfg.URL_OM_UDARA, params, label="Open-Meteo udara", percobaan=2)
    except GagalUnduh as e:
        LOG.warning("Kualitas udara tidak tersedia: %s", e)
        return None
    cur = js.get("current") or {}
    per_jam = None
    h = js.get("hourly")
    if h and "time" in h:
        per_jam = pd.DataFrame(h).rename(columns={"time": "waktu"})
        per_jam["waktu"] = pd.to_datetime(per_jam["waktu"])
    return {
        "waktu": cur.get("time"),
        "pm2_5": cur.get("pm2_5"), "pm10": cur.get("pm10"), "us_aqi": cur.get("us_aqi"),
        "per_jam": per_jam,
        "catatan": "Estimasi model Open-Meteo Air Quality (CAMS), bukan pengukuran sensor di lokasi; "
                   "bukan bukti sebab-akibat dengan titik panas atau dampak kesehatan.",
    }


# =====================================================================
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pembaruan data harian karhutla")
    ap.add_argument("--force", action="store_true", help="unduh ulang seluruh jendela 180 hari")
    ap.add_argument("--hanya", choices=["firms", "cuaca"], help="jalankan satu bagian saja")
    ap.add_argument("--today", help="YYYY-MM-DD (WIB), untuk uji")
    a = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for h in logging.getLogger().handlers:
        h.addFilter(_FilterRahasia())

    today = date.fromisoformat(a.today) if a.today else cfg.hari_ini_wib()
    cfg.DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG.info("Hari ini (WIB): %s; jendela %s s/d %s", today, *cfg.jendela_data(today))

    gagal: list[str] = []
    if a.hanya != "cuaca":
        try:
            if not perbarui_firms(today, a.force):
                gagal.append("firms")
        except Exception as e:                           # termasuk RuntimeError kunci kosong
            LOG.error("FIRMS berhenti: %s: %s", type(e).__name__, e)
            gagal.append("firms")
    if a.hanya != "firms":
        try:
            if not perbarui_cuaca(today):
                gagal.append("cuaca")
        except Exception as e:
            LOG.error("Cuaca berhenti: %s: %s", type(e).__name__, e)
            gagal.append("cuaca")
    if gagal:
        LOG.error("Bagian gagal: %s", ", ".join(gagal))
        return 1
    LOG.info("Selesai tanpa kegagalan fatal.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
