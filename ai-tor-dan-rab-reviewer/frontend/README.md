# Frontend: Reviu TOR dan RAB

Antarmuka web untuk Satker, ROCAN, dan Super Admin. React 19, TypeScript, Vite,
React Router, TanStack Query, react-hook-form, zustand. CSS biasa dengan token di
`src/index.css`; tanpa pustaka UI.

Desain dan cakupan: [`docs/superpowers/specs/2026-11-10-frontend-design.md`](../docs/superpowers/specs/2026-11-10-frontend-design.md).

## Menjalankan

```bash
npm install
npm run dev        # http://localhost:5173 (atau port lain yang dicetak Vite)
npm test           # Vitest
npm run lint
npm run build
```

Di `npm run dev`, panggilan `/api` diteruskan dev server ke backend di
`http://localhost:8000` (`vite.config.ts`), jadi CORS dan nomor port tidak berpengaruh.
Build lain memakai `VITE_API_BASE_URL` (bawaan `http://localhost:8000`); image Docker
mengosongkannya dan nginx yang meneruskan `/api/v1/`. Semua panggilan memakai prefix
`/api/v1`.

`npm run dev` juga menyalakan **data contoh** untuk fitur yang endpoint-nya belum ada
di backend. Ditandai banner "Mode data contoh"; matikan dengan
`VITE_MOCK_API=false`. Build produksi menolak jalan bila kode data contoh ikut
ter-build. Rincian dan langkah menyambung ke backend:
[`docs/frontend/integrasi-backend.md`](../docs/frontend/integrasi-backend.md).

## Halaman

| Route | Peran | Isi |
|---|---|---|
| `/masuk` | semua | Login username dan kata sandi |
| `/pengajuan` | Satker, ROCAN | Daftar pengajuan; antrean per status untuk ROCAN |
| `/pengajuan/baru` | Satker | Form pengajuan |
| `/pengajuan/:id` | Satker (pemilik), ROCAN | Rincian, berkas, riwayat versi, hasil final, kirim revisi |
| `/pengajuan/:id/verifikasi` | ROCAN | Editor hasil, riwayat perubahan, finalisasi |
| `/checklist` | ROCAN | Versi checklist dan itemnya |
| `/dokumen-acuan` | ROCAN | Unggah dan status pemrosesan dokumen acuan |
| `/master-ro` | ROCAN | Baris Master RO per tahun: tambah, salin, ubah, hapus, tampilkan/sembunyikan, terbitkan tahun |
| `/akun` | Super Admin | Kelola akun |

Penjaga route di frontend hanya untuk tampilan; kontrol akses ada di backend.

## Yang menunggu backend

Status per endpoint (asli, data contoh, atau overlay) dicatat di
[`docs/frontend/integrasi-backend.md`](../docs/frontend/integrasi-backend.md) dan dijaga
tes `src/api/mock/__tests__/record.test.ts`.

## Struktur

```text
src/
  api/         client.ts (axios + refresh token) dan satu berkas per resource
  api/mock/    data contoh khusus `npm run dev` (route, penyimpanan, pipeline tiruan)
  hooks/       useAuth.ts (sesi, disimpan di sessionStorage)
  components/  Shell, RequireRole, StatusMark, FileUploader, bagian editor hasil
  pages/       satu berkas per route, tes di __tests__/
  index.css    token warna dan tipografi, gaya bersama
```

Tes halaman me-mock `src/api/client` (`vi.mock('../../api/client')` memakai
`src/api/__mocks__/client.ts`).
