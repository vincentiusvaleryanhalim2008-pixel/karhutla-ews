"""Sprint 3: prakiraan jumlah DETEKSI titik panas (bukan kebakaran, asap, atau dampak).

Jalankan dari akar proyek: python -m src.forecast_30d
Keluaran: cfg.PATH_PRAKIRAAN (parquet) dan cfg.PATH_METRIK (json).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import geopandas as gpd
import lightgbm as lgb
import numpy as np
import pandas as pd
import requests

from src import config as cfg

CUACA = ["precipitation_sum", "relative_humidity_2m_mean", "temperature_2m_max",
         "wind_speed_10m_max", "wind_direction_10m_dominant", "cloud_cover_mean",
         "hth", "hujan_7d", "hujan_14d"]
GABUNG = "Papua (gabungan)"
PAPUA_BARU = {"papuaselatan", "papuatengah", "papuapegunungan", "papuabaratdaya"}
MINGGU = {"minggu_3": (15, 21), "minggu_4": (22, 30)}
N_UJI, N_LIPAT, MIN_LATIH = 60, 4, 100


def label_risiko() -> list[str]:
    lab = [k if isinstance(k, str) else k[0] for k in cfg.KATEGORI_RISIKO]
    if len(lab) == 4 and all(isinstance(x, str) for x in lab):
        return lab
    return ["Rendah", "Waspada", "Siaga", "Awas"]


# ---------- Provinsi ----------
def _kunci(nama: str) -> str:
    k = re.sub(r"[^a-z]", "", str(nama).lower())
    alias = {"diaceh": "aceh", "nanggroeacehdarussalam": "aceh", "dkijakarta": "jakarta",
             "daerahkhususibukotajakarta": "jakarta", "diyogyakarta": "yogyakarta",
             "daerahistimewayogyakarta": "yogyakarta"}
    k = k.removeprefix("provinsi")
    return alias.get(k, k)


def muat_poligon() -> tuple[gpd.GeoDataFrame, str]:
    """Muat poligon provinsi (lokal dulu, lalu URL). Gagal total = berhenti, tidak menebak."""
    data_dir = Path(cfg.DATA_DIR)
    unduhan = data_dir / "provinsi38.geojson"
    lokal = os.getenv("GEO38_LOCAL_PATH") or getattr(cfg, "GEO38_LOCAL_PATH", None)
    path = next((Path(p) for p in (lokal, unduhan) if p and Path(p).is_file()), None)
    if path is None:
        urls = cfg.GEOJSON_38_URLS
        for url in [urls] if isinstance(urls, str) else urls:
            try:
                r = requests.get(url, timeout=60)
                r.raise_for_status()
                r.json()["features"]
                data_dir.mkdir(parents=True, exist_ok=True)
                unduhan.write_bytes(r.content)
                path = unduhan
                break
            except Exception as e:
                print(f"[geo] satu sumber GeoJSON gagal ({type(e).__name__})")
    if path is None:
        raise RuntimeError("Poligon provinsi tidak tersedia. Isi GEO38_LOCAL_PATH.")

    g = gpd.read_file(path)
    g = g.set_crs(4326) if g.crs is None else g.to_crs(4326)
    resmi = {_kunci(n): n for n in cfg.PUSAT_PROV}
    skor = {c: g[c].map(lambda v: _kunci(v) in resmi).sum()
            for c in g.columns if c != "geometry"}
    if not skor or max(skor.values()) < 20:
        raise RuntimeError("Kolom nama provinsi di GeoJSON tidak dikenali.")
    nama = g[max(skor, key=skor.get)].astype(str)
    kunci = nama.map(_kunci)
    g["provinsi"] = [resmi.get(k, n.title()) for k, n in zip(kunci, nama)]
    if not PAPUA_BARU <= set(kunci):
        g.loc[kunci.str.contains("papua|irianjaya"), "provinsi"] = GABUNG
    sidik = hashlib.md5(path.read_bytes()).hexdigest()[:10]
    return g[["provinsi", "geometry"]], sidik


def tetapkan_provinsi(firms: pd.DataFrame) -> pd.DataFrame:
    """Spatial join + cadangan poligon terdekat <= 5 km. Hasil per koordinat di-cache."""
    poli, sidik = muat_poligon()
    cache_path = Path(cfg.DATA_DIR) / f"cache_provinsi_{sidik}.parquet"
    kol = ["latitude", "longitude"]
    unik = firms[kol].drop_duplicates()
    cache = (pd.read_parquet(cache_path) if cache_path.is_file()
             else pd.DataFrame(columns=kol + ["provinsi"]).astype({c: float for c in kol}))
    baru = unik.merge(cache, on=kol, how="left", indicator=True)
    baru = baru.loc[baru["_merge"] == "left_only", kol].reset_index(drop=True)
    if len(baru):
        t = gpd.GeoDataFrame(baru, geometry=gpd.points_from_xy(baru.longitude, baru.latitude), crs=4326)
        j = gpd.sjoin(t, poli, how="left", predicate="intersects")
        baru["provinsi"] = j.loc[~j.index.duplicated(), "provinsi"]
        luput = baru.index[baru.provinsi.isna()]
        if len(luput):
            # EPSG:3857 cukup akurat di dekat khatulistiwa untuk ambang 5 km
            n = gpd.sjoin_nearest(t.loc[luput].to_crs(3857), poli.to_crs(3857),
                                  how="left", max_distance=5000)
            n = n.loc[~n.index.duplicated(), "provinsi"]
            baru.loc[n.index, "provinsi"] = n
        cache = pd.concat([cache, baru], ignore_index=True) if len(cache) else baru
        cache.to_parquet(cache_path, index=False)
    return firms.merge(cache, on=kol, how="left")


# ---------- Panel & fitur ----------
def susun_panel(firms: pd.DataFrame, cakupan: pd.DataFrame):
    """Tabel tanggal x provinsi. Hari tidak sah = NaN, bukan nol."""
    hari_ini = pd.Timestamp(cfg.hari_ini_wib())
    c = cakupan.assign(tanggal=pd.to_datetime(cakupan.tanggal).dt.normalize())
    ok = c.loc[(c.status == "ok") & (c.tanggal < hari_ini), "tanggal"]
    if ok.empty:
        raise RuntimeError("Tidak ada hari berstatus ok.")
    f = firms[firms.confidence.str.lower() != "l"].copy()
    f["tanggal"] = pd.to_datetime(f.tgl_wib).dt.normalize()
    f = f[f.tanggal.isin(ok)]
    f = tetapkan_provinsi(f)
    luar = int(f.provinsi.isna().sum())
    tab = f.dropna(subset=["provinsi"]).groupby(["tanggal", "provinsi"]).size().unstack()
    idx = pd.date_range(c.tanggal.min(), ok.max())
    tab = tab.reindex(idx)
    sah = idx.isin(ok) & (tab.sum(axis=1) > 0).to_numpy()  # semua provinsi 0 = gagal data
    tab = tab.fillna(0.0)
    tab.loc[~sah] = np.nan
    median = tab.median()
    dipakai = sorted(median[median >= 5].index)
    if not dipakai:
        raise RuntimeError("Tidak ada provinsi dengan median harian >= 5 titik.")
    info = {"hari_sah": int(sah.sum()), "titik_di_luar_poligon": luar,
            "provinsi_dipakai": dipakai,
            "provinsi_dikeluarkan": sorted(set(tab.columns) - set(dipakai))}
    return tab[dipakai], info


def fitur_asal(panel: pd.DataFrame) -> pd.DataFrame:
    """Fitur yang sudah diketahui pada tanggal asal (indeks: tanggal, provinsi)."""
    lg = np.log1p(panel)
    blok = {f"lag{k}": lg.shift(k) for k in (0, 1, 2, 6)}
    for w in (3, 7, 14):
        blok[f"rata{w}"] = lg.rolling(w, min_periods=max(2, int(w * 0.6))).mean()
    blok["sd7"] = lg.rolling(7, min_periods=4).std()
    X = pd.DataFrame({k: v.stack(future_stack=True) for k, v in blok.items()})
    X.index.names = ["asal", "provinsi"]
    X["y0"] = panel.stack(future_stack=True).to_numpy()
    X["b7"] = panel.rolling(7, min_periods=4).mean().stack(future_stack=True).to_numpy()
    X["kode"] = pd.Categorical(X.index.get_level_values(1), categories=panel.columns).codes
    return X.reset_index()


def data_horizon(X, panel, cuaca, horizon, cuaca_target: bool) -> pd.DataFrame:
    """Baris langsung multi-horizon. cuaca_target=False memakai cuaca tanggal asal."""
    y = panel.stack(future_stack=True).rename("y").rename_axis(["target", "provinsi"]).reset_index()
    d = pd.concat([X.assign(h=h, target=X.asal + pd.Timedelta(days=h)) for h in horizon],
                  ignore_index=True)
    d = d.merge(y, on=["target", "provinsi"], how="left")
    d["akhir"] = d.target
    kunci = "target" if cuaca_target else "asal"
    d = d.merge(cuaca.rename(columns={"tanggal": kunci}), on=[kunci, "provinsi"], how="left")
    sudut = 2 * np.pi * d.target.dt.dayofyear / 365.25
    d["sin_doy"], d["cos_doy"] = np.sin(sudut), np.cos(sudut)
    return d


def data_minggu(X, panel, cuaca, awal: int, akhir: int) -> pd.DataFrame:
    """Target = total jendela h awal..akhir; perlu >= 80% hari sah."""
    n = akhir - awal + 1
    roll = panel.rolling(n, min_periods=int(np.ceil(0.8 * n))).mean() * n
    d = data_horizon(X, roll, cuaca, [akhir], cuaca_target=False)
    d["h"] = n
    return d


FITUR = ["lag0", "lag1", "lag2", "lag6", "rata3", "rata7", "rata14", "sd7", "kode",
         "h", "sin_doy", "cos_doy"] + CUACA


# ---------- Model ----------
def latih_prediksi(latih: pd.DataFrame, uji: pd.DataFrame, n_hari: int = 1) -> np.ndarray:
    """Kuantil (skala hitungan). Target dilatih per hari lalu log1p."""
    latih = latih.dropna(subset=["y"])
    hasil = []
    for q in cfg.KUANTIL:
        m = lgb.train(
            dict(objective="quantile", alpha=q, learning_rate=0.03, num_leaves=15,
                 min_data_in_leaf=20, feature_fraction=0.8, lambda_l2=1.0,
                 seed=42, verbosity=-1),
            lgb.Dataset(latih[FITUR], np.log1p(latih.y / n_hari), categorical_feature=["kode"]),
            num_boost_round=300)
        hasil.append(np.expm1(m.predict(uji[FITUR])) * n_hari)
    return np.sort(np.clip(np.array(hasil).T, 0, None), axis=1)


def backtest(d: pd.DataFrame, akhir_data: pd.Timestamp, n_hari: int = 1) -> pd.DataFrame:
    """Rolling-origin: latih hanya target yang sudah diketahui sebelum lipatan uji."""
    mulai = akhir_data - pd.Timedelta(days=N_UJI - 1)
    lebar = N_UJI // N_LIPAT
    keluar = []
    for i in range(N_LIPAT):
        a = mulai + pd.Timedelta(days=i * lebar)
        b = a + pd.Timedelta(days=lebar)
        latih = d[(d.akhir < a) & d.y.notna()]
        uji = d[(d.akhir >= a) & (d.akhir < b) & d.y.notna() & d.y0.notna()]
        if len(latih) < MIN_LATIH or uji.empty:
            continue
        p = latih_prediksi(latih, uji, n_hari)
        keluar.append(uji[["asal", "provinsi", "h", "y", "y0", "b7"]].assign(
            lo=p[:, 0], med=p[:, 1], hi=p[:, 2], lipat=i))
    return pd.concat(keluar, ignore_index=True) if keluar else pd.DataFrame()


def ringkas(r: pd.DataFrame, n_hari: int = 1) -> dict:
    if r.empty:
        return {"status": "data_tidak_cukup"}
    r = r.dropna(subset=["y0", "b7"])
    if r.empty:
        return {"status": "data_tidak_cukup"}
    mae = lambda p: round(float(np.mean(np.abs(r.y - p))), 2)
    m = {"status": "ok", "n": len(r), "n_lipat": int(r.lipat.nunique()),
         "mae_model": mae(r.med), "mae_persisten": mae(r.y0 * n_hari),
         "mae_rata7": mae(r.b7 * n_hari),
         "cakupan_q10_q90": round(float(((r.y >= r.lo) & (r.y <= r.hi)).mean()), 3)}
    m["lebih_baik_dari_pembanding"] = m["mae_model"] < min(m["mae_persisten"], m["mae_rata7"])
    return m


def ambang(panel: pd.DataFrame, n: int) -> dict:
    """Ambang relatif per provinsi: persentil 50/75/90 total n hari dalam jendela data."""
    tot = panel.rolling(n, min_periods=int(np.ceil(0.8 * n))).mean() * n
    return {p: tot[p].dropna().quantile([0.5, 0.75, 0.9]).to_numpy() for p in panel}


def peluang(med: float, residu: np.ndarray, batas: np.ndarray) -> np.ndarray:
    """Peluang kategori dari median + sebaran galat log hasil backtest."""
    sim = np.clip(np.expm1(np.log1p(med) + residu), 0, None)
    hit = np.bincount(np.searchsorted(batas, sim, side="left"), minlength=4)
    return (hit + 0.5) / (hit.sum() + 2)  # penghalusan: tidak pernah 0 atau 1


# ---------- Pipeline ----------
def jalankan() -> tuple[pd.DataFrame, dict]:
    firms = pd.read_parquet(cfg.PATH_FIRMS)
    cakupan = pd.read_parquet(cfg.PATH_CAKUPAN)
    w = pd.read_parquet(cfg.PATH_CUACA)
    w["tanggal"] = pd.to_datetime(w.tanggal).dt.normalize()
    cuaca = w[["tanggal", "provinsi"] + CUACA].drop_duplicates(["tanggal", "provinsi"])
    cuaca = cuaca.astype({c: float for c in CUACA})

    panel, info = susun_panel(firms, cakupan)
    akhir = panel.dropna(how="all").index.max()
    panel = panel.loc[:akhir]
    X = fitur_asal(panel)
    asal = X[X.asal == akhir]
    lab = label_risiko()

    # Hari 1-14
    hs = range(1, cfg.H_HARIAN + 1)
    d = data_horizon(X, panel, cuaca, hs, cuaca_target=True)
    d0 = data_horizon(X, panel, cuaca, hs, cuaca_target=False)
    bt, bt0 = backtest(d, akhir), backtest(d0, akhir)
    met_h = {}
    for h in (1, 7, 14):
        met_h[f"H+{h}"] = {
            "cuaca_target_aktual_optimistis": ringkas(bt[bt.h == h] if len(bt) else bt),
            "tanpa_cuaca_depan_konservatif": ringkas(bt0[bt0.h == h] if len(bt0) else bt0)}

    depan = d[d.asal == akhir].sort_values(["provinsi", "h"])
    p = latih_prediksi(d, depan)
    baris = [dict(provinsi=r.provinsi, jenis="harian", tanggal_mulai=r.target,
                  tanggal_akhir=r.target, h_awal=r.h, h_akhir=r.h, jumlah_hari=1,
                  q10=q[0], q50=q[1], q90=q[2], status="ok")
             for r, q in zip(depan.itertuples(), p)]

    # Minggu 3 dan 4
    met_m = {}
    for nama, (a, b) in MINGGU.items():
        n = b - a + 1
        dm = data_minggu(X, panel, cuaca, a, b)
        r = backtest(dm, akhir, n)
        met_m[nama] = ringkas(r, n)
        met_m[nama]["jendela_h"] = [a, b]
        u = dm[dm.asal == akhir]
        cukup = len(r) > 0 and dm.y.notna().sum() >= MIN_LATIH
        pm = latih_prediksi(dm, u, n) if cukup else np.full((len(u), 3), np.nan)
        residu = (np.log1p(r.y) - np.log1p(r.med)).to_numpy() if cukup else None
        batas = ambang(panel, n)
        for prov, q in zip(u.provinsi, pm):
            row = dict(provinsi=prov, jenis=nama,
                       tanggal_mulai=akhir + pd.Timedelta(days=a),
                       tanggal_akhir=akhir + pd.Timedelta(days=b),
                       h_awal=a, h_akhir=b, jumlah_hari=n, q10=q[0], q50=q[1], q90=q[2],
                       status="ok" if cukup else "data_tidak_cukup",
                       ambang_waspada=batas[prov][0], ambang_siaga=batas[prov][1],
                       ambang_awas=batas[prov][2])
            if cukup:
                pr = peluang(q[1], residu, batas[prov])
                row.update({f"p_{x.lower()}": v for x, v in zip(lab, pr)})
                row["kategori"] = lab[int(pr.argmax())]
            baris.append(row)

    kolom = (["provinsi", "jenis", "tanggal_mulai", "tanggal_akhir", "h_awal", "h_akhir",
              "jumlah_hari", "q10", "q50", "q90", "status", "kategori"]
             + [f"p_{x.lower()}" for x in lab]
             + ["ambang_waspada", "ambang_siaga", "ambang_awas"])
    out = pd.DataFrame(baris).reindex(columns=kolom)
    out["tanggal_asal"] = akhir
    out["punya_cuaca"] = out.provinsi.isin(w.provinsi.unique())

    tertinggal = (pd.Timestamp(cfg.hari_ini_wib()) - akhir).days - 1
    metrik = {
        "dibuat_wib": str(cfg.hari_ini_wib()), "tanggal_asal": str(akhir.date()),
        "hari_data_tertinggal": int(tertinggal), **info,
        "satuan": "jumlah deteksi VIIRS S-NPP (konfidensi n/h) per provinsi",
        "harian": met_h, "mingguan": met_m,
        "keterbatasan": [
            "Jendela 180 hari: musiman tidak teramati penuh.",
            "Titik panas bukan kebakaran pasti, luas terbakar, paparan asap, atau dampak kesehatan.",
            "Backtest bercuaca target memakai cuaca aktual, bukan prakiraan: hasilnya optimistis.",
            "Cuaca hanya di satu titik pusat provinsi; awan dapat menurunkan deteksi.",
            "Jendela uji minggu 3-4 saling tumpang tindih; sampel independen sangat sedikit.",
            "Kategori relatif terhadap riwayat provinsi sendiri; peluangnya belum diverifikasi.",
            "Prakiraan per kabupaten belum dibuat: tidak ada poligon kabupaten.",
        ],
    }
    return out, metrik


def main() -> int:
    try:
        out, metrik = jalankan()
    except (RuntimeError, FileNotFoundError) as e:
        print(f"[prakiraan] gagal: {e}")
        return 1
    Path(cfg.PATH_PRAKIRAAN).parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(cfg.PATH_PRAKIRAAN, index=False)
    Path(cfg.PATH_METRIK).write_text(
        json.dumps(metrik, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[prakiraan] {len(out)} baris, {len(metrik['provinsi_dipakai'])} provinsi, "
          f"asal {metrik['tanggal_asal']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
