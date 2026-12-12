# Landing page Jeli

Situs statis satu halaman yang tampil di `/` (halaman utama). Aplikasi tetap di `/masuk` dan rute lainnya. Maskot Jeli dibuat dengan Three.js dari geometri dasar dan shader bulu, tanpa model atau tekstur dari luar.

## Arah desain

- **Konsep:** Jeli adalah inspektur berbulu yang menemani pengunjung. Satu Jeli 3D menetap di layar dan berpindah posisi serta pose mengikuti guliran: berdiri di hero, mengintip dari tepi, memegang kaca pembesar saat "Jeli memeriksa", dan bersorak di penutup.
- **Tipografi:** Bricolage Grotesque (tampilan dan isi) dan JetBrains Mono (label dan angka), dibundel sendiri. Ukuran fluid dengan `clamp()`.
- **Warna:** biru langit (seperti latar acuan karakter), biru tua, dan satu aksen kuning dari tanduk Jeli. Semua warna `oklch()`, tanpa hitam atau putih murni.
- **Ritme:** hero penuh layar dengan kata raksasa, pita miring, manifesto yang menyala per kata, bagian "Cara kerja" yang lengket (sticky) dan bercerita lewat dokumen contoh, bento tak seragam, angka besar, daftar editorial, dan penutup.
- **Gerak:** hanya `transform` dan `opacity`. Guliran halus memakai Lenis. Kursor kuning khusus untuk penunjuk halus (mouse).

## Perintah

```bash
npm ci                 # pasang dependensi
npm run dev            # server pengembangan (http://localhost:5180/jeli/)
npm run build          # hasil produksi di dist/
```

Skrip bantu (butuh Playwright dan Chromium: `npx playwright install chromium`). Penggambaran 3D di Chromium tanpa GPU lambat, jadi skrip menunggu animasi masuk selesai:

| Perintah | Fungsinya |
|---|---|
| `node scripts/shot.mjs <berkas.png> [lebar] [tinggi] [1=penuh]` | Tangkapan layar halaman setelah loader selesai. |
| `node scripts/scroll-shots.mjs <awalan> [lebar] [tinggi] [bagian,...]` | Tangkapan layar tiap bagian (manifesto, story0 sampai story3, fitur, hasil, kendali, cta) untuk memeriksa posisi dan pose Jeli. Atur `WAIT` (ms) bila perlu menunggu lebih lama. |
| `node scripts/poster.mjs` | Membuat ulang `public/jeli-poster.webp` (gambar cadangan, juga tampil selagi 3D dimuat). Jalankan setiap penampilan karakter berubah. |
| `node scripts/pose-shots.mjs [awalan]` | Memotret wajah dan pose Jeli dari dekat (idle, kaca pembesar, bersorak) untuk memeriksa ekspresi. |
| `node scripts/fallback-test.mjs` | Menguji halaman tanpa WebGL dan dengan "kurangi gerakan". |
| `node scripts/nginx-test.mjs` | Menguji `frontend/nginx.conf` yang sebenarnya (rute, header, CSP) dengan nginx lokal. Butuh `npm run build` dulu dan nginx unduhan di `.nginx-test/nginx-1.27.3`. |
| `python scripts/make_logo.py` | Membuat ulang logo SVG di `public/` (butuh `pip install fonttools`). |

## Struktur

| Berkas | Isinya |
|---|---|
| `index.html` | Seluruh konten halaman (Bahasa Indonesia). |
| `src/style.css` | Token desain dan semua gaya. |
| `src/main.js` | Penyusun: loader, pemuatan 3D, urutan tampil. |
| `src/ui.js` | Pecah teks, muncul saat digulir, manifesto, penghitung, header, menu, kursor, Lenis. |
| `src/story.js` | Bagian "Cara kerja": kemajuan guliran menentukan langkah aktif dan pose Jeli. |
| `src/stage.js` | Keadaan Jeli (posisi, ukuran, pose) per bagian, dicampur saat berpindah. Ponsel punya tabel sendiri. |
| `src/jeli.js` | Maskot 3D: bentuk, bulu, animasi, pose. Diimpor terpisah supaya teks tampil lebih dulu. |
| `public/` | Logo dan favicon (SVG), gambar cadangan Jeli, `boot.js`, `noscript.css`. |

## Cara tayang

`frontend/Dockerfile` membangun landing page di tahap `landing-build` (konteks `landing-src` dari `docker-compose.yml`), lalu menyalinnya ke `/usr/share/nginx/html/jeli`. `frontend/nginx.conf` melayani:

- `/` menampilkan `jeli/index.html` dengan header keamanan dan CSP ketat.
- `/jeli/assets/*` di-cache lama (nama berkas memuat hash isi).
- Rute lain tetap dijawab aplikasi (SPA).
- Kompresi gzip menyala untuk HTML, JS, CSS, dan SVG (landing page dan aplikasi). Poster `.webp` dan font `.woff2` tidak dikompres karena sudah terkompres, dan JSON dari API sengaja tidak dikompres. Terukur lewat `nginx-test.mjs`: JS 487 KB menjadi 125 KB, CSS 32 KB menjadi 7 KB, HTML 12 KB menjadi 4 KB.

Karena CI men-deploy `main` ke VPS, landing page ikut tayang saat PR digabung.

## Keamanan

- Statis: tanpa backend, tanpa cookie, tanpa pelacak, tanpa permintaan ke pihak luar. Font, Three.js, dan Lenis dibundel sendiri.
- CSP: `default-src 'self'`, tanpa skrip atau gaya inline. Tetap berlaku bila menambah fitur: jangan memakai `style="..."` atau `<script>` inline, dan jangan memuat dari CDN. Mengubah gaya lewat `element.style` di JavaScript diperbolehkan. Skrip sinkron kecil `public/boot.js` dipakai karena berkas luar lolos CSP.
- Dependensi dikunci `package-lock.json`, dan CI menjalankan `npm audit` untuk dependensi produksi.
- Tautan "Masuk" ke `/masuk` memakai HTTPS bila situs disajikan lewat HTTPS. Pasang HSTS di server setelah ada domain dan sertifikat.

## Aksesibilitas dan performa

- `prefers-reduced-motion`: tanpa loader, tanpa guliran halus, Jeli diam, dan semua konten langsung terlihat.
- Tanpa WebGL atau tanpa JavaScript, gambar cadangan Jeli tetap tampil dan semua teks terbaca.
- Three.js dimuat terpisah setelah teks dan tombol tampil. Jumlah lapisan bulu turun otomatis di perangkat lemah, dan animasi berhenti saat tab tidak terlihat.
- Di ponsel, Jeli hanya tampil di hero dan penutup agar tidak menutupi teks, dan bagian "Cara kerja" menampilkan semua langkah tanpa pin.
- Kontras teks diperiksa terhadap AA. Langkah yang tidak aktif di "Cara kerja" sengaja lebih redup.
