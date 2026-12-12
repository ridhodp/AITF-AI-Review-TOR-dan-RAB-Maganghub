# Kontrak Integrasi Tim 1 → Tim 2

> **SUPERSEDED (27 Oktober 2026)** — Kontrak ini (Tim 1 mengajukan review request) tidak berlaku. Acuan kontrak ekstraksi adalah `docs/api/schemas/team1-extraction.schema.json`; API Tim 1 diatur di `docs/api/contract.md` §4.

Status: DRAFT v1.0.0 untuk disepakati kedua tim. Ini kontrak pertukaran data review, bukan daftar endpoint internal aplikasi. Tim 1 menyediakan hasil ekstraksi/provenance dan akses file yang diotorisasi; Tim 2 menerima, memvalidasi, menyimpan request, lalu menjalankan review. Kontrak belum dianggap final hingga field, transport, autentikasi, dan retention disepakati.

Schema normatif: `tor-rab-review-request.schema.json` (JSON Schema Draft 2020-12).

## Alur dan transport usulan

1. Tim 1 menyiapkan dokumen TOR/RAB, metadata program, hasil ekstraksi (jika tersedia), page count, SHA-256 dan locator bukti.
2. Tim 1 mengirim payload JSON melalui `POST /api/integrations/v1/review-requests` menggunakan TLS dan service-to-service bearer credential. Endpoint ini **belum diimplementasikan** di backend; path adalah usulan integrasi, perlu disetujui dan dibangun.
3. File biner PDF tidak ditanam/base64 di JSON. `storage_ref` adalah opaque identifier yang hanya dapat diakses oleh kedua service melalui mekanisme storage yang disepakati. Alternatif transport multipart atau presigned URL perlu diputuskan bersama.
4. Tim 2 validasi JSON Schema, checksum file, akses, dan idempotency; respons penerimaan mengandung `integration_id`, `request_id`, `status`, dan `received_at`.
5. Tim 2 menjalankan review asynchronous; hasil sebaiknya dikirim melalui callback yang diamankan atau diambil Tim 1 dengan polling. Detail result callback adalah tahap kontrak lanjutan.

## Encoding dan aturan umum

- `Content-Type: application/json; charset=utf-8`; encoding UTF-8.
- Tanggal/waktu ISO 8601 RFC 3339 dengan timezone, contoh `2026-10-22T09:30:00+07:00`.
- Identitas request/dokumen UUID; hash berformat lowercase/uppercase hex SHA-256 64 karakter.
- Kode organisasi, satker, program, kegiatan, KRO, RO, indikator tetap string agar leading zero tidak hilang.
- Uang dan target numerik dikirim sebagai JSON number tanpa format pemisah ribuan; currency wajib `IDR` bila nilai uang dikirim.
- Field `null` berarti nilai diketahui belum tersedia/tidak berlaku; jangan menggantinya dengan string kosong atau mengarang nilai.
- Field `source_locator` menyatakan asal bukti, minimal document_id dan page; quote harus kutipan verbatim. Halaman dimulai dari 1.
- Unknown fields ditolak pada versi schema ini (`additionalProperties:false`) agar perbedaan kontrak terlihat. Untuk evolusi, publish versi baru atau buat aturan kompatibilitas eksplisit.

## Komponen payload

- `schema_version`: versi kontrak.
- `request_id`: idempotency key stabil dari Tim 1.
- `source`: sistem pengirim, tim, ID record sumber.
- `documents.tor` dan `documents.rab`: metadata PDF; konten biner di storage terkontrol.
- `program_context`: tahun anggaran, kementerian/lembaga, unit, program, kegiatan, KRO/RO, lokasi, penerima manfaat, tujuan, output.
- `budget_summary`: ringkasan nominal bila tersedia; sumber nilainya wajib locator.
- `extraction`: sistem/versi ekstraksi, status, waktu, warnings.
- `review_options`: jenis review/checklist yang diminta. Screening 2 menghasilkan satu rekomendasi kategorisasi Kategori 1–4; Kategori 4 adalah fallback. Hasil per pemeriksaan menggunakan status `Sesuai`, `Tidak Sesuai atau perlu revisi`, atau `Terjadi Kesalahan pada proses`. Bukti/lokasi mengikuti item checklist. Integrasi Docling/chunking ditunda; extraction artifact tidak diwajibkan oleh kontrak ini.

## Contoh payload

Contoh berikut memakai placeholder sintetis. Kode kementerian/unit belum diisi karena harus memakai kode sumber resmi dari Tim 1; jangan menebak kode hanya dari nama.

```json
{
  "schema_version": "1.0.0",
  "request_id": "b7b639f1-9d05-4c4c-a9ba-fb2015a53f62",
  "submitted_at": "2026-10-22T09:30:00+07:00",
  "source": {
    "system": "sistem-ekstraksi-tim-1",
    "team": "team_1",
    "record_id": "SRC-2026-000123",
    "source_url": null,
    "submitted_by": "user-123"
  },
  "documents": {
    "tor": {
      "document_id": "8d1c0cc4-890f-4c7a-a823-e23b0d84112b",
      "document_type": "tor",
      "file_name": "contoh-tor.pdf",
      "media_type": "application/pdf",
      "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "page_count": 12,
      "storage_ref": "object://authorized-bucket/opaque-id-tor",
      "extracted_text_ref": null,
      "source_system_document_id": "TOR-123"
    },
    "rab": {
      "document_id": "72bcd83e-a174-4e87-9a7c-e0fca1d99f12",
      "document_type": "rab",
      "file_name": "contoh-rab.pdf",
      "media_type": "application/pdf",
      "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
      "page_count": 8,
      "storage_ref": "object://authorized-bucket/opaque-id-rab",
      "extracted_text_ref": null,
      "source_system_document_id": "RAB-123"
    }
  },
  "program_context": {
    "fiscal_year": 2026,
    "ministry": {"code": null, "name": "Nama Kementerian sesuai sumber resmi", "unit_code": null, "unit_name": null},
    "unit": {"code": null, "name": "Nama unit/satker sesuai sumber resmi", "unit_code": null, "unit_name": null},
    "program": {"code": "WAJIB_DIISI_DARI_SUMBER", "name": "Nama program sesuai sumber"},
    "activity": {"code": null, "name": "Nama kegiatan sesuai sumber"},
    "kro": {"code": null, "name": "Nama KRO sesuai sumber"},
    "ro": {"code": null, "name": "Nama RO sesuai sumber"},
    "location": null,
    "beneficiaries": null,
    "objective": "Tujuan kegiatan sebagaimana tertulis di TOR",
    "outputs": [
      {
        "code": null,
        "name": "Output sesuai TOR",
        "indicator": "Indikator sesuai sumber",
        "target": 1,
        "unit": "dokumen",
        "source_locator": {"document_id": "8d1c0cc4-890f-4c7a-a823-e23b0d84112b", "page": 3, "section": "Output", "table": null, "row": null, "cell": null, "quote": "Kutipan persis yang mendukung nilai output"}
      }
    ]
  },
  "budget_summary": {
    "currency": "IDR",
    "total_amount": 125000000,
    "supporting_cost_amount": null,
    "source_locator": {"document_id": "72bcd83e-a174-4e87-9a7c-e0fca1d99f12", "page": 2, "section": "Ringkasan RAB", "table": "Rincian biaya", "row": 1, "cell": "Total", "quote": "TOTAL Rp125.000.000"}
  },
  "extraction": {"system": "docling-campus-adapter", "system_version": "0.1.0", "status": "completed", "extracted_at": "2026-10-22T09:20:00+07:00", "warnings": [], "language": "id"},
  "review_options": {"checklist_version": null, "requested_review_types": ["format_completeness", "substance", "tor_rab_alignment", "categorization"]}
}
```

Sebelum dipakai sebagai contoh validasi final, Tim 1 harus mengisi kode kementerian/unit/program dari data resmi; placeholder `WAJIB_DIISI_DARI_SUMBER` di atas sengaja menunjukkan nilai yang harus diganti.

## Acknowledgement response (usulan)

```json
{
  "integration_id": "a3a14c7c-ef12-49af-9e71-0033f693542c",
  "request_id": "b7b639f1-9d05-4c4c-a9ba-fb2015a53f62",
  "status": "accepted",
  "received_at": "2026-10-22T09:30:01+07:00",
  "status_url": "/api/integrations/v1/review-requests/a3a14c7c-ef12-49af-9e71-0033f693542c"
}
```

Acknowledge/error schema dan callback review-result belum menjadi interface backend; perlu ditambahkan setelah kedua tim menyepakatinya.

## Keputusan yang perlu dikonfirmasi antar-tim

1. Apakah Tim 1 mengirim dokumen biner, object-storage reference, atau hasil ekstraksi terstruktur; siapa pemilik dan penyedia storage?
2. Apakah Tim 2 menerima PDF mentah dan melakukan OCR/ekstraksi ulang, atau menggunakan extraction artifact Tim 1? Perlu field/schema teks/chunk dan locator rinci bila memilih opsi kedua.
3. Sumber otoritatif dan format kode K/L, unit/satker, program, kegiatan, KRO, RO, BAS, dan tahun anggaran.
4. Apakah `program_context` berupa data hasil ekstraksi atau metadata yang diisi/ditetapkan pengguna? Sertakan provenance/confidence ekstraksi jika dibutuhkan.
5. Batas ukuran, tipe dan jumlah dokumen, retention/penghapusan, klasifikasi data, callback vs polling, service authentication, timeout, retry, idempotency, serta error envelope.
6. Definisi unit output/target, lokasi SBM, komponen biaya pendukung, dan nominal angka: angka final sebaiknya tetap dibaca/diuji dari dokumen sumber oleh Tim 2, bukan dipercaya hanya dari ringkasan JSON.

Jangan mengirim kredensial, data pribadi, atau dokumen ke endpoint sampai kebijakan akses dan lingkungan integrasi disetujui.
