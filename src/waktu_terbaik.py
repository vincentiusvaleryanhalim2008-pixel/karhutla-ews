"""Mencari jam terbaik per kegiatan dari prakiraan AQI per jam. Murni pandas (tanpa streamlit).
Ambang adalah PANDUAN heuristik mengacu kategori US AQI, bukan standar medis."""
from __future__ import annotations

import pandas as pd

# tier = (ideal, masih_dapat_diterima): batas AQI. jam = (mulai, selesai_eksklusif) jam lokal.
AKTIVITAS = {
    "lari": dict(nama="Olahraga berat (lari, futsal)", ikon="🏃", durasi=1, tier=(50, 75), suhu_maks=32,
                 hujan_maks=50, jam=(4, 20)),
    "santai": dict(nama="Jalan santai / bersepeda", ikon="🚶", durasi=1, tier=(50, 100), suhu_maks=34,
                   hujan_maks=50, jam=(4, 21)),
    "anak": dict(nama="Anak bermain di luar", ikon="🧒", durasi=2, tier=(50, 75), suhu_maks=33,
                 hujan_maks=40, jam=(6, 18)),
    "jalan": dict(nama="Berangkat sekolah / kerja", ikon="🏫", durasi=1, tier=(100, 150), suhu_maks=99,
                  hujan_maks=100, jam=(5, 21)),
    "jemur": dict(nama="Menjemur pakaian", ikon="👕", durasi=4, tier=(100, 150), suhu_maks=99,
                  hujan_maks=20, jam=(8, 17)),
    "jendela": dict(nama="Membuka jendela / ventilasi", ikon="🪟", durasi=1, tier=(50, 100), suhu_maks=99,
                    hujan_maks=100, jam=(5, 21)),
}
TIER_LABEL = ("ideal", "masih dapat diterima, kelompok sensitif tetap hati-hati")


def _ok(d: pd.DataFrame, batas: float, a: dict) -> pd.Series:
    jam = d["waktu"].dt.hour
    ok = (d["aqi"] <= batas) & (jam >= a["jam"][0]) & (jam < a["jam"][1])
    ok &= d["suhu"].isna() | (d["suhu"] <= a["suhu_maks"])
    ok &= d["hujan"].isna() | (d["hujan"] <= a["hujan_maks"])
    return ok


def cari_jendela(df: pd.DataFrame, sekarang: pd.Timestamp, a: dict, horizon_jam: int = 48):
    """Jendela jam berurutan dengan AQI rata-rata terendah yang memenuhi syarat; coba tier ideal dulu."""
    awal = sekarang.floor("h")
    d = df[(df["waktu"] >= awal) & (df["waktu"] < awal + pd.Timedelta(hours=horizon_jam))].reset_index(drop=True)
    n = a["durasi"]
    for t, batas in enumerate(a["tier"]):
        ok = _ok(d, batas, a).values
        terbaik = None
        for i in range(len(d) - n + 1):
            w = d.iloc[i:i + n]
            if not ok[i:i + n].all():
                continue
            if (w["waktu"].diff().dropna() != pd.Timedelta(hours=1)).any():
                continue
            rata = float(w["aqi"].mean())
            if terbaik is None or rata < terbaik["aqi_rata"]:
                terbaik = {"mulai": w["waktu"].iloc[0], "selesai": w["waktu"].iloc[-1] + pd.Timedelta(hours=1),
                           "aqi_rata": rata, "tier": t, "tier_label": TIER_LABEL[t]}
        if terbaik:
            return terbaik
    return None


def label_hari(ts: pd.Timestamp, sekarang: pd.Timestamp) -> str:
    sel = (ts.normalize() - sekarang.normalize()).days
    return {0: "Hari ini", 1: "Besok", 2: "Lusa"}.get(sel, ts.strftime("%d/%m"))


def label_jendela(j: dict, sekarang: pd.Timestamp) -> str:
    return (f"{label_hari(j['mulai'], sekarang)}, {j['mulai']:%H.%M}–{j['selesai']:%H.%M}")


def terbersih_terkotor(df: pd.DataFrame, sekarang: pd.Timestamp, horizon_jam: int = 48, jam=(4, 21)):
    awal = sekarang.floor("h")
    d = df[(df["waktu"] >= awal) & (df["waktu"] < awal + pd.Timedelta(hours=horizon_jam))]
    d = d[(d["waktu"].dt.hour >= jam[0]) & (d["waktu"].dt.hour < jam[1])]
    if d.empty:
        return None, None
    return d.loc[d["aqi"].idxmin()], d.loc[d["aqi"].idxmax()]
