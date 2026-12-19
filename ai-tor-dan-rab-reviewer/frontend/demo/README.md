# Data mode demo (portofolio)

Jawaban API rekaman dari stack lokal berisi **data contoh** (akun, pengajuan, dan PDF fiktif; hasil reviu dibuat
`backend/scripts/seed_review_result_dummy.py`). Dipakai hanya oleh `npm run build:demo`, yang menyalin folder ini ke
`dist-demo/demo/`. Build produksi (`npm run build`) tidak memuatnya; `scripts/check-no-mock.mjs` menolak build bila
penanda `__DEMO_MODE__` ikut masuk.

- `data.json`: `{ roles: { satker | rocan | super_admin: { "GET /path?query-terurut": { status, data, headers? } | { status, file, type, name? } } } }`
- `files/`: PDF TOR dan RAB fiktif yang dirujuk `file`.

Di mode demo, `src/demo/adapter.ts` menjawab semua request: login memakai akun di `src/demo/accounts.ts`
(tombol "Masuk sebagai ..." di halaman Masuk), GET diputar ulang dari rekaman, dan semua aksi tulis ditolak dengan
pesan "Ini mode demo: perubahan tidak disimpan."

## Menerbitkan ke Vercel

```bash
cd frontend && npm run build:demo
cd ../landing && npm ci --ignore-scripts && npm run build
# rakit situs: aplikasi sebagai app.html (agar "/" bisa diarahkan ke landing), landing di /jeli
rm -rf ../site && cp -r ../frontend/dist-demo ../site && mv ../site/index.html ../site/app.html
cp -r dist ../site/jeli && cp ../deploy/demo-portofolio/vercel.json ../site/
cd ../site && vercel deploy --prod
```
