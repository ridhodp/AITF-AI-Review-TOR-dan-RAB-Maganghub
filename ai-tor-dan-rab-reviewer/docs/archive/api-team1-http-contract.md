# [ARSIP] Kontrak API HTTP Service Tim 1 (model service terpisah)

> SUPERSEDED - 1 November 2026.
>
> Model integrasi Tim 1 diubah dari **service HTTP terpisah** menjadi **modul in-repo**
> (`backend/app/services/ingestion_tor_rab/`): backend meng-`import` dan memanggil fungsi
> `extract()` dan `index()` milik Tim 1 langsung dalam satu proses, bukan lewat HTTP.
>
> Akibatnya seluruh kontrak HTTP di bawah ini (endpoint `/v1/jobs`, polling, serta callback
> HMAC `/integrations/team1/job-events`) **tidak lagi berlaku**. Kontrak *data* hasil ekstraksi
> (`docs/api/schemas/team1-extraction.schema.json`) **tetap berlaku** sebagai bentuk keluaran
> fungsi `extract()`. Interface modul yang berlaku ada di `docs/api/contract.md` section 4.
>
> Disimpan sebagai riwayat seandainya Tim 1 kembali memilih model service HTTP.

---

### 3.13 Callback dari Tim 1 (service-to-service, opsional)

Hanya dipakai bila Tim 1 mendukung callback (§4.5). Tidak diakses browser dan tidak memakai token pengguna.

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Baru | `POST /integrations/team1/job-events` | Signature HMAC Tim 1 | Header `X-Team1-Signature: sha256=<hex HMAC body>`, `X-Team1-Timestamp`; body `{"job_id": "string", "review_request_id": "uuid", "status": "succeeded|partially_succeeded|failed", "occurred_at": "RFC3339"}` | 204. Signature tidak valid atau timestamp di luar toleransi 5 menit → 401. Callback hanya pemberitahuan; aplikasi tetap mengambil hasil melalui `GET` (§4.3). |

---

---

## 4. API Service Tim 1 (ekstraksi TOR/RAB + Lapis A)

Disediakan Tim 1, dipanggil worker aplikasi (PRD K-13, K-15). Bagian ini adalah **usulan Tim 2 untuk disepakati bersama Tim 1** **[OQ-03]**; payload ekstraksi sudah mengikuti kontrak data yang disepakati (PRD K-19).

### 4.1 Konvensi

| Topik | Aturan |
|---|---|
| Base URL | Konfigurasi `TEAM1_BASE_URL`; path di bawah relatif terhadap base URL dan memakai prefix `/v1`. |
| Autentikasi | `Authorization: Bearer *** token>` (konfigurasi `TEAM1_API_TOKEN` = `[REDACTED]`). Token tidak pernah dikirim ke browser atau dicatat di log. |
| Transport | HTTPS. Jaringan internal bila memungkinkan. |
| Korelasi | Header `X-Request-ID` (UUID) di setiap panggilan; Tim 1 mencantumkannya di log. |
| Timeout | Connect 10 detik; read 60 detik untuk upload, 15 detik untuk polling. **[Usulan]** |
| Satuan kerja | Satu job = satu pasangan TOR + RAB dari satu run review. |
| Kontrak hasil ekstraksi | [`schemas/team1-extraction.schema.json`](schemas/team1-extraction.schema.json) — salinan `Kontrak_Data_Tim1_Tim2/skema_ekstraksi.schema.json` draft v1.0. Satu JSON per dokumen. |
| Kontrak hasil Lapis A | [`schemas/team1-format-check.schema.json`](schemas/team1-format-check.schema.json) — **usulan** Tim 2 **[OQ-04]**. |

### 4.2 Endpoint yang disediakan Tim 1

| Method & path | Request | Respons |
|---|---|---|
| `GET /v1/health` | — | 200 `{"status": "ok", "version": "string", "extraction_schema_version": "1.0", "lapis_a_ruleset_version": "string"}` |
| `POST /v1/jobs` | multipart: `tor_file` (PDF), `rab_file` (PDF), `metadata` (string JSON, lihat di bawah). Header `Idempotency-Key: <review_request_id>:<run_id>`. | 202 `{"job_id": "string", "status": "queued"}`. Idempotency-Key sama → job yang sama dikembalikan (200/202), bukan job baru. |
| `GET /v1/jobs/{job_id}` | — | 200 `JobStatus` |
| `GET /v1/jobs/{job_id}/extractions/{kind}` | `kind` = `tor` atau `rab` | 200 JSON sesuai `team1-extraction.schema.json`. Belum siap → 409. |
| `GET /v1/jobs/{job_id}/format-check` | — | 200 JSON sesuai `team1-format-check.schema.json`. Belum siap → 409. |
| `GET /v1/jobs/{job_id}/assets/{path}` | `path` = nilai `gambar[].path` atau `tanda_tangan[].path_crop` | 200 `image/png`. Dipakai untuk menampilkan crop tanda tangan kepada ROCAN. |
| `DELETE /v1/jobs/{job_id}` | — | 204. Dipanggil aplikasi setelah seluruh hasil tersimpan; Tim 1 menghapus berkas dan hasil job. Kebijakan retensi menunggu **[OQ-01]**. |

`metadata` pada `POST /v1/jobs`:

```json
{
  "review_request_id": "uuid",
  "run_id": "uuid",
  "request_version": 1,
  "fiscal_year": 2026,
  "hierarchy": {
    "program": {"code": "059.GH", "name": "..."},
    "activity": {"code": "4511", "name": "..."},
    "kro": {"code": "PBM", "name": "..."},
    "ro": {"code": "001", "name": "..."}
  },
  "tor_sha256": "hex",
  "rab_sha256": "hex",
  "callback_url": "https://<host aplikasi>/api/v1/integrations/team1/job-events | null"
}
```

Data yang **tidak** dikirim ke Tim 1: identitas pengguna (NIP, nama, email), hasil review, dan data pengajuan lain di luar yang tercantum.

`JobStatus`:

```json
{
  "job_id": "string",
  "status": "queued|running|succeeded|partially_succeeded|failed",
  "stages": {
    "extraction_tor": {"status": "queued|running|succeeded|failed", "error": null},
    "extraction_rab": {"status": "queued|running|succeeded|failed", "error": null},
    "format_check": {"status": "queued|running|succeeded|failed|skipped", "error": null}
  },
  "created_at": "RFC3339",
  "updated_at": "RFC3339",
  "error": {"code": "string", "message": "string"}
}
```

`partially_succeeded` = ekstraksi minimal satu dokumen berhasil, tetapi ada tahap lain yang gagal. `error` hanya diisi pada kegagalan.

### 4.3 Alur pemanggilan oleh worker aplikasi

1. `GET /v1/health`. Gagal → jalur utama dianggap tidak tersedia (§4.7).
2. `POST /v1/jobs` dengan `Idempotency-Key`. Simpan `job_id` ke run.
3. Polling `GET /v1/jobs/{job_id}` dengan jeda 5 detik (naik bertahap sampai 30 detik) sampai status akhir atau batas waktu total job. Bila callback aktif, callback mempercepat pengambilan hasil, tetapi polling tetap menjadi sumber kebenaran. **[Usulan]**
4. Ambil `extractions/tor`, `extractions/rab`, dan `format-check` untuk tahap yang `succeeded`.
5. Validasi setiap JSON terhadap schema (§4.4). Simpan sebagai `ExtractionResult` dan hasil Lapis A.
6. Ambil aset tanda tangan yang dirujuk, simpan di storage aplikasi.
7. `DELETE /v1/jobs/{job_id}`.

Timeout di sisi aplikasi tidak berarti job Tim 1 gagal: sebelum membuat job baru, worker memeriksa status job lama dengan `job_id` atau `Idempotency-Key` yang sama.

### 4.4 Validasi keluaran ekstraksi

Aplikasi wajib (PRD FR-EXT-03, FR-EXT-04):

- menolak JSON yang tidak valid terhadap `team1-extraction.schema.json`;
- memeriksa `schema_version` mayor = `1`; versi mayor lain → tidak valid;
- memeriksa `dokumen.jenis` sesuai `kind` yang diminta; `TIDAK_DIKENALI` menghentikan pemrosesan dokumen tersebut;
- memeriksa `dokumen.hash` = SHA-256 berkas yang dikirim;
- memperlakukan `peringatan[]` sebagai wajib ada (boleh kosong);
- memakai `halaman[].nomor` sebagai nomor halaman fisik untuk seluruh bukti;
- tidak memakai angka dari tabel dengan `jumlah_kolom_konsisten = false` untuk keputusan otomatis (PRD FR-TBL-05);
- menandai dokumen dengan `kualitas_ekstraksi.skor < 0.7` untuk perhatian ROCAN (ambang dari deskripsi schema; bukan nilai yang divalidasi pada data kita).

### 4.5 Callback (opsional)

Bila Tim 1 mendukung callback, Tim 1 memanggil `POST /api/v1/integrations/team1/job-events` (§3.13) saat job mencapai status akhir. Shared secret HMAC dikonfigurasi di kedua sisi (`TEAM1_CALLBACK_SECRET` = `[REDACTED]`). Callback tidak membawa hasil; hasil tetap diambil dengan `GET`.

### 4.6 Pemetaan hasil Lapis A ke checklist

- `items[].item_code` dicocokkan dengan `display_code` item checklist aktif yang ber-`executor = team1_lapis_a`.
- Item checklist `team1_lapis_a` yang tidak ada di hasil Lapis A → `Terjadi Kesalahan pada proses`, `error_reason` "Item tidak ada pada hasil Lapis A".
- `item_code` dari Tim 1 yang tidak ada di checklist aktif → diabaikan untuk Hasil_AI dan dicatat di log integrasi.
- `bukti[]` dipetakan ke `evidence[]` (`source` = `tor`/`rab`, `page`, `block_id`, `table_id`, `quote`).
- Pemetaan 38 item Lapis A ke kode checklist klien disepakati bersama Tim 1 **[OQ-04]**.

### 4.7 Kegagalan dan fallback

Jalur utama dianggap **gagal** bila salah satu terjadi **[Usulan, OQ-05]**:

- `GET /v1/health` gagal atau timeout;
- `POST /v1/jobs` gagal dengan timeout, error koneksi, atau 5xx setelah 3 percobaan dengan backoff eksponensial;
- job tidak mencapai status akhir dalam batas waktu total (default 30 menit);
- keluaran ekstraksi tidak valid menurut §4.4 (selain `TIDAK_DIKENALI`).

Pada kondisi tersebut worker beralih ke **fallback Docling** (§5.3) untuk dokumen yang belum berhasil, mencatat `extraction_path = docling_fallback`, dan menandai item Lapis A sesuai PRD FR-EXT-08 **[OQ-06]**.

Bukan alasan fallback: Tim 1 melaporkan dokumen `TIDAK_DIKENALI` atau kegagalan ekstraksi karena isi dokumen; tahap `extraction` untuk dokumen tersebut `gagal` dan item terkait `Terjadi Kesalahan pada proses`. Bila kedua dokumen gagal, status pengajuan menjadi `gagal` (PRD FR-PIPE-04).

Kode respons Tim 1 dan perlakuannya:

| Kode | Perlakuan aplikasi |
|---|---|
| 400 / 413 / 415 / 422 | Tidak diulang. Tahap `extraction` gagal dengan pesan aman. |
| 401 / 403 | Tidak diulang. Dicatat sebagai kesalahan konfigurasi; dianggap jalur utama gagal. |
| 404 | Job tidak ditemukan; buat job baru dengan Idempotency-Key yang sama. |
| 409 | Hasil belum siap; lanjutkan polling. |
| 429 | Diulang setelah `Retry-After` (atau backoff). |
| 5xx / timeout | Diulang dengan backoff; setelah batas → fallback. |

---
