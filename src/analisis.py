"""Ringkasan kondisi satu lokasi (dipakai halaman Bandingkan Kota). Logika status sama dengan Cek Asap."""
from __future__ import annotations

import numpy as np

from src.data_live import cuaca_sekarang, udara, umur_data_hari
from src.ui import info_angin, kategori_aqi


def _hav(lat, lon, la, lo):
    p1, p2 = np.radians(lat), np.radians(la)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lo - lon) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(a))


def _bearing(lat, lon, la, lo):
    p1, p2, dl = np.radians(lat), np.radians(la), np.radians(lo - lon)
    x = np.sin(dl) * np.cos(p2)
    y = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl)
    return (np.degrees(np.arctan2(x, y)) + 360) % 360


def ringkas_lokasi(nama: str, lat: float, lon: float, api, info_api: dict) -> dict:
    cu, ud = cuaca_sekarang(lat, lon), udara(lat, lon)
    umur = umur_data_hari(info_api)
    segar = api is not None and umur is not None and umur <= 2
    r = {"nama": nama, "lat": lat, "lon": lon, "cuaca": cu, "udara": ud, "api_segar": segar,
         "terdekat": None, "n25": None, "n_hulu": None, "level": None}
    asal = cu["wind_direction_10m"] if cu else None
    kec = cu["wind_speed_10m"] if cu else None
    r["asal"], r["kec"], r["info_angin"] = asal, kec, info_angin(kec)
    n10 = n25 = n_hulu = 0
    if segar:
        d = _hav(lat, lon, api["latitude"].values, api["longitude"].values)
        m = d <= 200
        dk = api[m].assign(km=d[m])
        n10, n25 = int((d <= 10).sum()), int((d <= 25).sum())
        r["terdekat"] = float(d.min()) if d.min() <= 200 else None
        if asal is not None and len(dk):
            b = _bearing(lat, lon, dk["latitude"].values, dk["longitude"].values)
            sel = np.abs((b - asal + 180) % 360 - 180)
            n_hulu = int(((sel <= 30) & (dk["km"] > 10).values).sum())
        r["n25"], r["n_hulu"] = n25, n_hulu
    lv_api = (2 if n10 else (1 if (n25 or n_hulu) else 0)) if segar else None
    aqi = ud["aqi"] if ud else None
    ka = kategori_aqi(aqi)
    ada = [x for x in (lv_api, ka["level"] if ka else None) if x is not None]
    r["level"] = max(ada) if ada else None
    r["aqi"], r["ka"] = aqi, ka
    return r
