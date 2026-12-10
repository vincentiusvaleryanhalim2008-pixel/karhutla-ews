"""Fungsi spasial inti (diekstrak dari notebook v8). Sudut dalam derajat, 0 = utara, searah jarum jam."""
from __future__ import annotations
import math

R_BUMI_KM = 6371.0

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_BUMI_KM * math.asin(math.sqrt(a))

def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Arah awal dari titik 1 ke titik 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360

def tujuan_km(lat: float, lon: float, arah: float, km: float) -> tuple[float, float]:
    """Titik yang dicapai setelah bergerak km ke arah 'arah'."""
    d = km / R_BUMI_KM; b = math.radians(arah); p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180

def selisih_sudut(a: float, b: float) -> float:
    """Selisih terkecil antar dua arah, 0..180."""
    return abs((a - b + 180) % 360 - 180)

def dalam_sektor(b: float, a: float, c: float) -> bool:
    """b di dalam sektor [a, c] (boleh melewati 360/0)."""
    return (a <= b <= c) if a <= c else (b >= a or b <= c)

def dalam_kerucut(bearing_dari_sumber: float, arah_menuju: float, setengah_lebar: float) -> bool:
    """Apakah lokasi (dilihat dari sumber di arah bearing_dari_sumber) ada di kerucut angin menuju arah_menuju +/- setengah_lebar."""
    return selisih_sudut(bearing_dari_sumber, arah_menuju) <= setengah_lebar

def arah_menuju_dari_asal(arah_asal: float) -> float:
    """Open-Meteo memberi arah ASAL angin; asap bergerak MENUJU +180."""
    return (arah_asal + 180) % 360

def rata_vektor_arah(arah_asal_list, kecepatan_list) -> tuple[float, float]:
    """Rata-rata VEKTOR (bukan rata-rata sudut): (arah_MENUJU, kecepatan rata-rata)."""
    u = sum(-s * math.sin(math.radians(d)) for d, s in zip(arah_asal_list, kecepatan_list))
    v = sum(-s * math.cos(math.radians(d)) for d, s in zip(arah_asal_list, kecepatan_list))
    n = max(len(arah_asal_list), 1)
    return (math.degrees(math.atan2(u, v)) + 360) % 360, math.hypot(u, v) / n
