# Rencana Approach Review TOR/RAB, Ingestion, dan SFT

> **SUPERSEDED (27 Oktober 2026)** — Digantikan oleh `docs/prd.md`. Rekomendasi modular monolith dan tahapan SFT tetap dapat dirujuk; status "Docling/ingestion ditunda" tidak lagi berlaku.

Status: rekomendasi arsitektur turunan, diperbarui mengikuti keputusan pengguna; `.kiro` belum diubah. Keputusan terbaru menetapkan checklist manual ROCAN, satu rekomendasi kategorisasi Screening 2, vocabulary hasil, serta penundaan integrasi Docling/chunking.

## 1. Rekomendasi singkat

- Mulai dengan modular monolith: satu FastAPI backend, satu PostgreSQL, Celery worker terpisah sebagai deployment process, Redis, Qdrant, dan file storage. Pisahkan modul/domain dengan interface yang jelas.
- Jangan langsung memecah menjadi banyak microservices. Pipeline kerja dan batas integrasi sudah dapat diisolasi sebagai service/module dan Celery tasks. Pecah menjadi service deployable tersendiri hanya bila kebutuhan skala, tim, GPU/resource, availability, security boundary, atau deployment mengharuskannya.
- Gunakan checklist sebagai rubric/versioned contract. Pada MVP ROCAN mengisi item secara manual (tanpa parser/import XLSX); pertahankan kode tampilan dan relasi sub-checklist. Setiap item dipetakan ke jenis pemeriksaan, sumber data, metode dan bukti/feedback sesuai instruksi checklist.
- Integrasi Docling dan evaluasi/perbaikan chunking ditunda. Docling diketahui memiliki fitur chunking; batas pekerjaan internal versus konfigurasi/kemampuan Docling akan dicatat untuk evaluasi berikutnya, bukan dianggap keputusan implementasi saat ini.
- Jangan menaruh training SFT di runtime backend. Buat workspace training terpisah (misalnya `ml/` atau repo khusus) dengan dataset versioning, eksperimen, evaluasi, model artifacts dan model registry; runtime backend hanya memanggil model melalui provider interface/model serving API.

## 2. Approach review berbasis checklist

### 2.1 Ubah spreadsheet menjadi rubric yang dapat dieksekusi

Untuk setiap item yang ROCAN masukkan secara manual, simpan versi dan identitas internal stabil (`item_id`) beserta kode tampilan/sub-checklist, teks kriteria, kategori pemeriksaan, instruksi, serta field bukti/feedback yang memang disyaratkan item checklist. Field tidak harus sama untuk semua item. Parser/import XLSX tidak termasuk MVP.

Gunakan pemeriksaan deterministic untuk keberadaan bagian, format, perhitungan atau lookup jika aturan item memungkinkan; gunakan RAG+LLM hanya untuk interpretasi substansi yang membutuhkan konteks. Jangan menebak hasil ketika sumber/bukti yang disyaratkan checklist tidak tersedia: jelaskan masalah pada output dan gunakan status yang sesuai dengan perbedaan antara hasil penilaian dan kegagalan proses.

### 2.2 Pipeline review yang disarankan

1. ROCAN mengelola versi checklist dengan CRUD manual; setiap item memiliki internal ID, kode tampilan, kategori pemeriksaan, serta kolom/bukti sesuai item checklist.
2. Upload dan validasi TOR/RAB; simpan sumber asli dan metadata yang diperlukan.
3. Jalankan review per item yang aktif: rule deterministik jika sesuai, atau penilaian substansi yang sudah tersedia dan disepakati. Retrieval/dokumen acuan bergantung pada layanan yang sudah terintegrasi; Docling/chunking tetap ditunda.
4. Keluaran setiap pemeriksaan memakai status tepat: `Sesuai`, `Tidak Sesuai atau perlu revisi`, `Terjadi Kesalahan pada proses`. Simpan alasan dan bukti sesuai instruksi item, bukan schema evidence seragam tambahan.
5. Simpan Hasil_AI terpisah dari Hasil_Final. ROCAN memverifikasi/mengedit sebelum finalisasi.
6. Finalize, kirim notifikasi, tampilkan ke Satker dan dukung resubmisi versi baru.
7. Kumpulkan override/feedback untuk evaluasi; jangan otomatis memasukkannya sebagai data training.

### 2.2a Catatan tertunda: Docling dan chunking

Docling sudah menyediakan fitur chunking. Evaluasi integrasi Docling dan wacana memperbaiki mekanisme chunking ditunda sesuai keputusan saat ini. Belum dipilih apakah perbaikan nantinya dilakukan melalui konfigurasi Docling atau post-processing internal. Sebelum memulai pekerjaan tersebut, kumpulkan contoh chunk yang dianggap bermasalah, tetapkan kriteria kualitas dan bandingkan output terhadap dokumen sumber. Catatan ini bukan scope MVP maupun keputusan implementasi.

### 2.3 Evaluasi mutu

- Buat golden set 5–10 TOR/RAB yang dinilai domain expert sebelum klaim akurasi.
- Evaluasi per dimensi: ekstraksi, retrieval, aturan deterministik, kualitas penilaian item, kategori urgensi, citation/evidence fidelity, latency dan failure rate.
- Bandingkan sistem dengan reviewer; ukur agreement dan false positives/false negatives per tipe checklist.
- Uji retrieval terpisah dari model; kualitas jawaban buruk bisa berasal dari ekstraksi, chunking, indexing, retrieval, rubric, atau model.
- Human review wajib sebelum hasil disampaikan; sediakan override dan audit.

## 3. Batas komponen dan lokasi kode

### Tahap awal: modular monolith + worker terpisah

Catatan keputusan terbaru: CRUD checklist MVP manual khusus ROCAN; tidak ada parser XLSX. Gunakan status `Sesuai`, `Tidak Sesuai atau perlu revisi`, `Terjadi Kesalahan pada proses`. Screening 2 satu rekomendasi Kategori 1–4 dengan Kategori 4 sebagai fallback. Integrasi Docling dan evaluasi chunking ditunda.

```text
backend/
  app/
    api/                    # HTTP endpoints, auth, validation
    domain/                  # entities, rules, state transitions
    services/
      checklist/             # rubric loading/versioning/validation
      review/                # orchestration dan output validation
      docling_client/         # client external Docling API
      ingestion/              # normalize → metadata → embed → Qdrant indexing
      retrieval/              # interface retrieval/Qdrant adapter
      llm/                    # provider interface/factory
      storage/                # file storage abstraction
    tasks/                    # Celery entrypoints (thin wrappers)
  tests/

packages/                    # opsional; shared pure-Python contracts
  docling_contracts/          # adapter DTO untuk output Docling terverifikasi
  document_contracts/         # normalized records, provenance schema
  review_contracts/           # DTO/output schema/version

# Existing internal post-Docling ingestion code can live here as a package
# or remain a separate repository imported/pinned by the Celery worker.
ingestion/                    # internal normalize → metadata → embed → Qdrant
  src/
  tests/
  Dockerfile                  # optional only when separately deployed

ml/                           # training/evaluation offline; bukan API runtime
  data/                       # dataset manifests, sanitized/versioned
  configs/
  training/
  evaluation/
  model_cards/
  artifacts/                  # jangan commit file model besar; registry/storage
```

Folder aktual boleh menyesuaikan repo yang ada. Rincian integrasi Docling/pipeline di bagian ini adalah opsi arsitektur tahap lanjutan, bukan pekerjaan yang disetujui untuk MVP saat ini. Evaluasi kembali setelah keputusan melanjutkan ingestion dibuat.

Pertimbangan chunking dan pola integrasi di bagian ini adalah catatan untuk tahap lanjutan. Jangan mulai mengubah pipeline chunking pada scope MVP yang disepakati.

Prinsip integrasi di atas adalah opsi arsitektur untuk dipertimbangkan kembali jika ingestion dilanjutkan.


### Apa tetap di backend

- REST API, authentication/RBAC, upload authorization, job creation/status.
- DB metadata/version/audit, checklist contract, review orchestration, output validation.
- Abstraksi storage, LLM/retrieval clients, Celery task dispatch.
- Celery task boleh berada dalam backend repository sebagai entrypoint worker. Heavy ingestion code tidak harus berada di modul API; worker dapat memanggil package/service ingestion.

### Apa sebaiknya dipisah

- Training SFT dan eksperimen: dipisah dari backend production.
- Model serving/GPU: service tersendiri jika model lokal butuh GPU, autoscaling, lifecycle/deployment sendiri.
- Ingestion service: pisahkan deployment bila resource-heavy/OCR, banyak format, kebutuhan retry/scale independen, atau kodenya dimiliki tim lain. Kalau tidak, worker/module terpisah memadai.
- PostgreSQL dan Qdrant tetap penyimpanan berbeda sesuai design saat ini, dengan relasi chunk-document menggunakan ID/payload; tidak perlu layanan CRUD tambahan tanpa alasan.

## 4. Posisi SFT

SFT (Supervised Fine-Tuning) adalah tahap melatih model pada pasangan input-target terkurasi untuk mengubah perilaku/format jawaban. Ia bukan cara mengindeks dokumen acuan dan bukan pengganti RAG.

Tahapan yang direkomendasikan:
1. Mulai tanpa SFT: gunakan LLM provider interface, prompt/rubric berversi, deterministic rules dan RAG.
2. Kumpulkan kasus produksi yang telah ditinjau ahli; pisahkan AI output, edit/override ROCAN, dan final approved label.
3. Sanitasi data sensitif, hak penggunaan, lisensi, representasi, dan kualitas label.
4. Buat dataset instruction/response yang konsisten; jangan menganggap seluruh log atau dokumen user boleh jadi training data.
5. Split train/validation/test berdasarkan dokumen/program/waktu untuk mencegah leakage; sediakan golden set evaluasi terpisah yang tidak dipakai training.
6. Baseline evaluasi dahulu. Jalankan SFT/LoRA sebagai eksperimen offline setelah contoh berkualitas cukup dan failure mode memang berasal dari perilaku model (bukan retrieval/extraction/rubric).
7. Simpan config, base model, dataset version/hash, adapter, metrik dan model card; lakukan approval dan safety review.
8. Deploy model/adapter melalui model serving endpoint; aplikasi memanggil endpoint via `LLMService` interface. Tetap dukung rollback ke model/provider sebelumnya.

Lokasi yang disarankan: `ml/training/` untuk script/config, dataset di storage terkendali/versioned (bukan folder source atau git), artifact di model registry/object storage; serving dapat berada pada service `model-serving/` atau platform model internal. Backend hanya berisi adapter client dan konfigurasi provider.

SFT bukan requirement MVP aktif di task list saat ini. Jangan mulai training sebelum tersedia dataset ahli yang sah, baseline/evaluation, keputusan model, dan persetujuan data.

## 5. Apakah perlu microservices?

### Rekomendasi sekarang

Tidak perlu memecah seluruh aplikasi menjadi microservices. Pakai modular monolith pada backend dan deployment process terpisah untuk API dan Celery workers. Ini memberi batas domain dan scaling worker tanpa menanggung kompleksitas distributed transactions, observability, network failures, API versioning, deployment pipeline ganda, dan debugging lintas service.

### Kandidat ekstraksi service kemudian

1. Ingestion/Docling adapter: jika CPU/RAM/OCR-heavy, perlu scaling dan retry sendiri, atau punya ownership terpisah.
2. Model serving: jika model custom/SFT butuh GPU, framework/runtime sendiri, autoscaling, atau kebijakan isolasi.
3. Notification delivery: umumnya tetap task worker; ekstrak hanya jika kebutuhan throughput/ownership mandiri.

### Kriteria keputusan

Ekstrak komponen hanya jika ada bukti: profil resource berbeda, bottleneck independen, release cadence berbeda, isolasi keamanan/data, kebutuhan availability/scale khusus, tim pemilik berbeda, atau interface stabil serta observability operasional tersedia. Sebelum itu, gunakan module boundaries dan Celery queue khusus (`ingestion`, `review`, `email`) tanpa menambah service network.

## 6. Rencana bertahap

### Phase 0 — Audit kontrak dan data
- Audit seluruh item workbook/checklist aktual: sheet, headers, contoh baris, tipe, duplikasi/ambiguity.
- Cocokkan semua kriteria dengan requirement dan design; jangan ubah `.kiro` tanpa izin.
- Tinjau kode ingestion yang sudah dimiliki: dependencies, format, endpoints, schema output, tests, provenance, resource profile, idempotency.
- Tetapkan role matrix, data classification, deployment/data legality, LLM provider, golden set owner.
- Deliverable: rubric mapping + architecture decision record (ADR); blocker/assumption dicatat.

### Phase 1 — Checklist MVP dan kontrak review
- Buat CRUD checklist manual khusus role ROCAN, versioning dan aktivasi tunggal; XLSX parser/import tidak termasuk MVP.
- Tetapkan kategori pemeriksaan, parent/sub-checklist, field evidence/feedback sesuai masing-masing item, serta vocabulary status yang disepakati.
- Screening 2 menghasilkan satu rekomendasi Kategori 1–4 dengan Kategori 4 sebagai fallback.
- Uji API/DB/frontend untuk CRUD checklist, otorisasi, output per item dan audit.
- Integrasi Docling serta evaluasi/perbaikan chunking ditunda hingga ada persetujuan/scope lanjutan.

### Phase lanjutan — Ingestion contract (ditunda)
- Jika scope ingestion disetujui kelak, definisikan schema normalized section/chunk, provenance dan end-to-end integration berdasarkan output Docling terukur.
- Evaluasi chunking dengan contoh bermasalah dan kriteria kualitas sebelum mengubahnya.
- Uji task async durable, retry, Qdrant payload/status, dan deactivation sebelum menyatakan integrasi siap.

### Phase 2 — Review MVP berbasis rubric
- Deterministic checker untuk kriteria yang dapat dihitung/lookup.
- Retriever interface dan evaluasi query terhadap golden set.
- LLM provider interface, prompt builder, strict schema + citation validator.
- Simpan Hasil_AI immutable dan progress; test semua checklist item tercakup.
- Human verification editor, diff, audit log, finalization, notification.

### Phase 3 — Integrasi frontend dan acceptance
- Login/refresh/logout, role-based routing/guard.
- Upload, dashboard/list/detail, checklist/doc-acuan management, editor review, SSE/progress, notifications.
- Integration/E2E tests: Satker submit → ROCAN review → edit/finalize → Satker sees result/resubmit.
- Security tests: unauthorized, cross-role, cross-user data isolation, invalid uploads.

### Phase 4 — SFT (opsional/fase lanjut)
- Kumpulkan approved examples; data governance approval.
- Baseline/error analysis; lakukan SFT/LoRA eksperimen offline hanya jika sesuai masalah.
- Bandingkan dengan baseline dan golden test; approval, model registry dan rollback.

### Phase 5 — Production readiness
- Deployment, secret management, backups/restore, monitoring, rate limits, audit, retention, incident runbook, capacity and load test.
- Security/privacy review dan sign-off stakeholder.

## 7. Acceptance gates per fase

- Gate 0: setiap checklist row punya kategori, metode, expected output dan bukti; unresolved ambiguity ditandai.
- Gate 1: ingestion menghasilkan chunk dengan provenance tervalidasi; retrieval menemukan dokumen yang diinginkan; test idempotensi/retry lulus.
- Gate 2: hasil mencakup semua item; citasi dapat diverifikasi; schema valid; Hasil_AI immutable; golden-set baseline tersedia.
- Gate 3: seluruh alur per role berjalan dari browser melalui API ke DB/storage/queue; RBAC dan isolation lulus.
- Gate 4: model SFT hanya dipromosikan jika mengungguli baseline pada evaluasi yang disetujui dan tidak merusak kategori lain.
- Gate 5: operasi dan keamanan disetujui; backup/restore dan monitoring dibuktikan.

## 8. Keputusan yang perlu diminta dari stakeholder

1. Apakah kode ingestion khusus milik tim saat ini, dan bentuknya package Python, API service, atau script/worker?
2. Apakah Docling HTTP API yang disebut dalam `.kiro` tetap layanan ekstraksi resmi, atau kode internal mengambil alih? Jika berbeda, perlu izin untuk menyelaraskan spec.
3. Di mana dokumen boleh diproses/disimpan dan apakah cloud LLM dilarang?
4. Apa provider/model LLM dan apakah custom model akan disajikan sebagai endpoint?
5. Siapa domain expert dan kapan golden set tersedia?
6. Apakah SFT diminta untuk deliverable MVP atau eksplisit fase berikutnya?
7. Apa target jumlah dokumen, ukuran, concurrency, latency, dan retensi?

Sampai keputusan tersebut terjawab, rekomendasi aman ialah modular monolith + Celery workers, ingestion dipisah secara package/boundary dan dapat dideploy terpisah nanti, tidak melakukan SFT sekarang, serta menjalankan review checklist dengan deterministic checks terlebih dahulu dan RAG+LLM hanya untuk judgment yang memang memerlukan interpretasi.
