# ParkInsight — Pemantauan & Prediksi Parkir Triguna UIN Jakarta

Repository ini terdiri dari:
- `frontend/` — Next.js App Router + Tailwind CSS + Recharts
- `backend/` — FastAPI + SQLite + inferensi model Random Forest
- `ml/` — Notebook KDD & artefak model terlatih

## Panduan Deploy Fullstack Gratis (Demo: Railway Trial + Vercel)

### 1. Deploy Backend ke Railway (Gratis 30-Day Trial / USD 5 Kredit, 1 GB RAM)
> Catatan: Backend memuat 6 model Random Forest + `pandas` + `scikit-learn` (~570–584 MB RAM), sehingga butuh host dengan RAM >= 1 GB seperti Railway Trial.

1. Pastikan seluruh kode (`backend/`, `Dockerfile`, `.dockerignore`, `ml/kdd/artifacts/...`) sudah di-push ke GitHub.
2. Buka [Railway](https://railway.com/) dan login memakai akun GitHub.
3. Klik **New Project → Deploy from GitHub Repo**, lalu pilih repository `parkinsight`.
4. Railway otomatis membaca `Dockerfile` di root repo dan mulai melakukan build.
5. Buka tab **Variables** pada service backend di Railway, lalu tambahkan (opsional untuk keamanan demo):
   - `PARKINSIGHT_ADMIN_USER` = `admin` (atau sesuai keinginan)
   - `PARKINSIGHT_ADMIN_PASS` = password baru
   - `PARKINSIGHT_AUTH_SECRET` = string acak panjang
   - `PARKINSIGHT_CORS_ORIGIN_REGEX` = `https://.*\.vercel\.app` (sudah aktif secara default)
6. Buka tab **Settings → Networking → Generate Domain** untuk mendapatkan URL publik (contoh: `https://parkinsight-production.up.railway.app`).
7. Cek endpoint health di browser: `https://<domain-railway-kamu>/api/v1/health` (pastikan `"status": "ok"` dan `"loaded_models": 6`).

### 2. Deploy Frontend ke Vercel (Gratis)
1. Buka [Vercel](https://vercel.com/) lalu login dengan GitHub.
2. Klik **Add New... → Project**, lalu **Import** repository `parkinsight`.
3. Pada **Root Directory**, klik **Edit** dan pilih **`frontend`**.
4. Pada **Environment Variables**, tambahkan:
   - `NEXT_PUBLIC_USE_MOCK` = `false`
   - `NEXT_PUBLIC_API_URL` = `https://<domain-railway-kamu>/api/v1`
5. Klik **Deploy** dan tunggu hingga selesai.
