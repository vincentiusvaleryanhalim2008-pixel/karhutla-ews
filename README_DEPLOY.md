# Panduan Deploy: Karhutla EWS (Humaniora Digital)

Alur: **GitHub Actions** mengunduh data tiap hari dan men-commit file parquet → **Streamlit Community Cloud** membaca file itu dan menampilkan web.

## 0. Peringatan wajib sebelum mulai

1. **Ganti MAP_KEY FIRMS yang pernah tertanam di notebook lama.** Anggap key itu sudah bocor. Minta key baru di <https://firms.modaps.eosdis.nasa.gov/api/map_key/> dan jangan pernah menaruhnya di kode.
2. Jangan upload notebook `.ipynb` lama ke repo publik.
3. `.env` tidak boleh ikut ke GitHub (sudah ada di `.gitignore`). Sebelum push, jalankan `git status` dan pastikan `.env` tidak muncul.
4. **Data demo vs nyata:** bila file parquet belum ada, web menampilkan banner **"DEMO, bukan data nyata"**. Banner itu harus hilang setelah langkah 5 selesai. Jangan mengutip angka dari mode demo.

## 1. Struktur folder yang harus ada

> Keempat halaman sudah lengkap di folder `pages/`.

```
karhutla-ews/
├── .github/workflows/daily_update.yml
├── .streamlit/config.toml
├── assets/style.css
├── pages/1_Cek_Zona_Bahaya.py  2_Peta_Koridor_Asap.py  3_Prakiraan_30_Hari.py  4_Humaniora_Digital.py
├── scripts/update_data.py
├── src/config.py  geo_utils.py  forecast_30d.py  spatial_risk.py  data_loader.py
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README_DEPLOY.md
```

Folder `data/` dibuat otomatis oleh pipeline.

## 2. Coba di komputer sendiri (disarankan)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
# isi FIRMS_MAP_KEY di .env, lalu:
python scripts/update_data.py      # unduh FIRMS + cuaca (run pertama paling lama)
python -m src.forecast_30d         # bangun prakiraan + metrics.json
streamlit run app.py
```

Jalankan semua perintah dari **folder induk proyek**, bukan dari subfolder.

## 3. Unggah ke GitHub

1. Buat repo baru di GitHub (publik paling mudah untuk Streamlit gratis).
2. Disarankan pakai **git** atau GitHub Desktop, bukan seret-lepas di web, karena folder tersembunyi (`.github`, `.streamlit`, `.gitignore`) sering terlewat saat seret-lepas.

```bash
git init
git add .
git status                          # cek: tidak ada .env / notebook
git commit -m "Versi awal"
git branch -M main
git remote add origin https://github.com/USERNAME/NAMA-REPO.git
git push -u origin main
```

## 4. Isi Secrets GitHub

Repo → **Settings → Secrets and variables → Actions → New repository secret**:

| Nama | Wajib | Keterangan |
|---|---|---|
| `FIRMS_MAP_KEY` | Ya | key FIRMS baru |
| `NOMINATIM_USER_AGENT` | Disarankan | mis. `karhutla-ews/1.0 (emailmu@contoh.com)` |
| `OPEN_METEO_API_KEY` | Tidak | kosongkan bila memakai API gratis |

Lalu **Settings → Actions → General → Workflow permissions** → pilih **Read and write permissions** (agar workflow bisa commit parquet).

## 5. Jalankan workflow pertama

1. Tab **Actions** → bila diminta, aktifkan workflows.
2. Pilih **Pembaruan Data Harian** → **Run workflow** → centang **force** → jalankan.
3. Tunggu selesai (run pertama mengunduh 180 hari). Buka log; pastikan tidak ada galat merah.
4. Cek folder `data/` di repo. Harus ada: `firms_6m.parquet`, `cakupan_harian.parquet`, `weather_6m.parquet`, `forecast_30d.parquet`, `metrics.json` (workflow membangun prakiraan setelah unduhan).
5. Jadwal otomatis berjalan tiap hari 21:00 UTC (04:00 WIB). Catatan: GitHub dapat menonaktifkan jadwal otomatis pada repo yang lama tidak aktif; bila itu terjadi, aktifkan lagi di tab Actions.

Catatan ukuran repo: commit parquet harian akan menambah ukuran riwayat repo. Bila sudah terasa berat, pindahkan data ke branch terpisah atau GitHub Releases.

## 6. Verifikasi GeoJSON 38 provinsi

`GEOJSON_38_URLS` di `src/config.py` **belum diverifikasi**. Buka URL-nya di browser:

- Bila file GeoJSON terunduh, aman.
- Bila 404 / gagal (atau log Actions menyebut poligon gagal dimuat): unduh sendiri GeoJSON 38 provinsi, simpan **persis dengan nama `data/provinsi38.geojson`**, lalu commit. Program otomatis memakainya (tanpa pengaturan tambahan), baik di Actions maupun lokal. Alternatifnya, isi `GEO38_LOCAL_PATH` di `.env`.
- Bila poligon 4 provinsi baru Papua tidak ada, program menggabungkan "Papua (gabungan)". Wilayah tidak ditebak.

## 7. Deploy ke Streamlit Community Cloud

1. Masuk ke <https://share.streamlit.io> dengan akun GitHub.
2. **Create app** → pilih repo, branch `main`, file utama `app.py`.
3. **Advanced settings** → Python 3.11. Di kolom **Secrets** isi (format TOML):

```toml
NOMINATIM_USER_AGENT = "karhutla-ews/1.0 (emailmu@contoh.com)"
OPEN_METEO_API_KEY = ""   # opsional, kosongkan bila tidak ada
```

   Web hanya membaca parquet, jadi **`FIRMS_MAP_KEY` tidak perlu** ditaruh di Streamlit. Makin sedikit secret, makin kecil risikonya.
4. Klik **Deploy**. Build pertama bisa beberapa menit karena `geopandas` dan `lightgbm`. Bila gagal, baca log build.
5. Setelah selesai, URL live berbentuk `https://NAMA-APP.streamlit.app`. Aplikasi gratis bisa "tidur" bila lama tidak dibuka dan perlu beberapa detik untuk bangun.
6. Setiap commit data harian memicu pembaruan app. Cache data web dihapus tiap 1 jam.

## 8. Troubleshooting singkat

| Gejala | Cek |
|---|---|
| Banner DEMO tetap muncul | Folder `data/` di repo kosong? Workflow gagal? Nama file sama dengan di langkah 5? |
| Workflow merah: secret kosong | Langkah 4, nama secret harus persis `FIRMS_MAP_KEY` |
| Workflow tidak bisa push | Workflow permissions harus Read and write |
| Parquet tidak ter-commit | `.gitignore` menolak `data/*.parquet`; workflow memakai `git add -f`, jangan diubah |
| Build Streamlit gagal di geopandas | Lihat log; pastikan Python 3.11 dan `requirements.txt` utuh |
| Blok FIRMS "bukan CSV" | Key salah atau kuota habis; coba lagi nanti |
| Hari berstatus gagal_unduh | Normal bila sesekali; tidak dihitung sebagai nol |

## 9. Yang belum diuji

- Halaman Streamlit belum pernah dijalankan end-to-end dengan data asli (ditulis tanpa Streamlit, Plotly, Folium di lingkungan penulis).
- Halaman 2 mengasumsikan kolom ringkasan matriks dan isi kolom `peran` sesuai kontrak `spatial_risk`; bila beda, sesuaikan halaman, bukan modul.
- Halaman 4 menampilkan struktur `paparan_manusia`, `klaster`, dan `keterbatasan` secara generik; bila nama kunci berbeda dari kontrak, bagian itu tampil "tidak ada data".
- `forecast_30d` dan `spatial_risk` belum diuji bersama data FIRMS/cuaca nyata dari pipeline.
- `GEOJSON_38_URLS` belum diverifikasi; `URL_NOMINATIM` mungkin perlu akhiran `/search`.
- Berkas opsional (gambut, kepadatan BPS, fasilitas OSM) belum ada; Indeks Paparan Manusia dan porsi gambut akan tampil "tidak tersedia" sampai berkas disediakan.
- Skor Hulu/Hilir dan matriks koridor adalah heuristik yang belum dikalibrasi.

## 10. Atribusi dan etika pemakaian

- Data titik panas: NASA FIRMS (VIIRS S-NPP). Cuaca dan kualitas udara estimasi: Open-Meteo; API gratisnya untuk pemakaian non-komersial dan perlu atribusi.
- Nominatim (OpenStreetMap): wajib User-Agent jelas dan maksimal 1 permintaan per detik.
- Sertakan disclaimer: aplikasi ini bukan peringatan resmi. Rujuk BMKG, BNPB, dan dinas kesehatan setempat.
