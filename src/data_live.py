"""Data langsung untuk halaman web. Gagal = None/kosong (bukan nol), key tidak pernah dicetak."""
from __future__ import annotations

import io
from datetime import timedelta

import pandas as pd
import requests
import streamlit as st

from src import config as cfg

TZ_OM = "Asia/Jakarta"


@st.cache_data(ttl=86400, show_spinner=False)
def cari_tempat(nama: str) -> list:
    r = requests.get("https://geocoding-api.open-meteo.com/v1/search", timeout=20,
                     params={"name": nama, "count": 6, "language": "id", "countryCode": "ID"})
    r.raise_for_status()
    return r.json().get("results", [])


@st.cache_data(ttl=900, show_spinner=False)
def cuaca_sekarang(lat: float, lon: float) -> dict | None:
    try:
        r = requests.get(cfg.URL_OM_PRAKIRAAN, timeout=25, params={
            "latitude": lat, "longitude": lon, "timezone": TZ_OM,
            "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,"
                       "wind_direction_10m,wind_gusts_10m"})
        r.raise_for_status()
        return r.json()["current"]
    except (requests.RequestException, KeyError, ValueError):
        return None


@st.cache_data(ttl=900, show_spinner=False)
def angin_kisi(lat: float, lon: float) -> list:
    """Angin di kisi 5x5 sekitar lokasi untuk panah di peta. [] bila gagal."""
    kisi = [(lat + i * 0.6, lon + j * 0.6) for i in range(-2, 3) for j in range(-2, 3)]
    try:
        r = requests.get(cfg.URL_OM_PRAKIRAAN, timeout=30, params={
            "latitude": ",".join(f"{a:.3f}" for a, _ in kisi),
            "longitude": ",".join(f"{b:.3f}" for _, b in kisi),
            "current": "wind_speed_10m,wind_direction_10m"})
        r.raise_for_status()
        return [(a, b, x["current"]["wind_direction_10m"], x["current"]["wind_speed_10m"])
                for (a, b), x in zip(kisi, r.json())]
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return []


@st.cache_data(ttl=900, show_spinner=False)
def udara(lat: float, lon: float) -> dict | None:
    """Estimasi model (Open-Meteo/CAMS), bukan sensor di lokasi."""
    try:
        r = requests.get(cfg.URL_OM_UDARA, timeout=25, params={
            "latitude": lat, "longitude": lon, "timezone": TZ_OM, "past_days": 1, "forecast_days": 1,
            "current": "pm2_5,pm10,us_aqi", "hourly": "pm2_5"})
        r.raise_for_status()
        js = r.json()
        cur = js.get("current") or {}
        h = js.get("hourly") or {}
        jam = pd.DataFrame({"waktu": pd.to_datetime(h.get("time", [])), "pm2_5": h.get("pm2_5", [])})
        return {"pm2_5": cur.get("pm2_5"), "pm10": cur.get("pm10"), "aqi": cur.get("us_aqi"),
                "waktu": cur.get("time"), "per_jam": jam}
    except (requests.RequestException, KeyError, ValueError):
        return None


@st.cache_data(ttl=1800, show_spinner="Mengambil titik api terbaru dari satelit...")
def titik_api() -> tuple[pd.DataFrame | None, dict]:
    """(DataFrame titik api, info). Utama: satelit NASA 2 hari terakhir (butuh FIRMS_MAP_KEY).
    Cadangan: berkas tersimpan (ditandai lama). Gagal total -> (None, info)."""
    key = cfg.get_secret("FIRMS_MAP_KEY")
    area = ",".join(str(x) for x in cfg.BBOX_IDN)
    if key:
        hasil = []
        for satelit in ("VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT", "VIIRS_SNPP_NRT"):
            try:
                r = requests.get(f"{cfg.URL_FIRMS}/area/csv/{key}/{satelit}/{area}/2", timeout=60)
                if r.ok and r.text.startswith("latitude"):
                    hasil.append(pd.read_csv(io.StringIO(r.text), dtype={"confidence": str}))
            except requests.RequestException:
                pass  # pesan galat memuat URL berkunci: jangan dicetak
        if hasil:
            df = pd.concat(hasil, ignore_index=True)
            df = df[df["confidence"].astype(str).str.lower() != "l"]
            df = df.drop_duplicates(subset=["latitude", "longitude", "acq_date", "acq_time"])
            return df, {"live": True, "tanggal": str(pd.to_datetime(df["acq_date"]).max().date())}
    try:  # cadangan: berkas hasil pipeline harian
        df = pd.read_parquet(cfg.PATH_FIRMS, columns=["latitude", "longitude", "acq_date", "frp", "confidence"])
        df = df[df["confidence"].astype(str).str.lower() != "l"]
        tgl = pd.to_datetime(df["acq_date"])
        akhir = tgl.max()
        df = df[tgl >= akhir - pd.Timedelta(days=1)]
        return df, {"live": False, "tanggal": str(akhir.date())}
    except Exception:
        return None, {"live": False, "tanggal": None}


def umur_data_hari(info: dict) -> int | None:
    if not info.get("tanggal"):
        return None
    return (cfg.hari_ini_wib() - pd.Timestamp(info["tanggal"]).date()).days


@st.cache_data(ttl=3600, show_spinner=False)
def muat_prakiraan() -> pd.DataFrame | None:
    try:
        return pd.read_parquet(cfg.PATH_PRAKIRAAN)
    except Exception:
        return None


@st.cache_data(ttl=3600, show_spinner=False)
def muat_metrik() -> dict | None:
    import json
    try:
        return json.loads(cfg.PATH_METRIK.read_text(encoding="utf-8"))
    except Exception:
        return None


@st.cache_data(ttl=1800, show_spinner=False)
def prakiraan_jam(lat: float, lon: float) -> dict | None:
    """Prakiraan AQI + PM2.5 per jam (3 hari) dan suhu/peluang hujan per jam, waktu lokal lokasi.
    Perkiraan model CAMS/Open-Meteo, bukan sensor. None bila data udara gagal."""
    from datetime import datetime, timedelta, timezone
    try:
        ru = requests.get(cfg.URL_OM_UDARA, timeout=30, params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 3,
            "hourly": "us_aqi,pm2_5"})
        ru.raise_for_status()
        ju = ru.json()
        h = ju["hourly"]
        df = pd.DataFrame({"waktu": pd.to_datetime(h["time"]), "aqi": h["us_aqi"], "pm2_5": h["pm2_5"]})
        off = int(ju.get("utc_offset_seconds", 0))
    except (requests.RequestException, KeyError, ValueError):
        return None
    df["suhu"] = float("nan")
    df["hujan"] = float("nan")
    try:
        rc = requests.get(cfg.URL_OM_PRAKIRAAN, timeout=30, params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 3,
            "hourly": "temperature_2m,precipitation_probability"})
        rc.raise_for_status()
        hc = rc.json()["hourly"]
        cw = pd.DataFrame({"waktu": pd.to_datetime(hc["time"]), "suhu": hc["temperature_2m"],
                           "hujan": hc["precipitation_probability"]})
        df = df.drop(columns=["suhu", "hujan"]).merge(cw, on="waktu", how="left")
    except (requests.RequestException, KeyError, ValueError):
        pass
    df = df.dropna(subset=["aqi"]).reset_index(drop=True)
    if df.empty:
        return None
    sekarang = pd.Timestamp((datetime.now(timezone.utc) + timedelta(seconds=off)).replace(tzinfo=None))
    jam = off // 3600
    zona = {7: "WIB", 8: "WITA", 9: "WIT"}.get(jam, f"UTC{jam:+d}")
    return {"df": df, "sekarang": sekarang, "zona": zona}
