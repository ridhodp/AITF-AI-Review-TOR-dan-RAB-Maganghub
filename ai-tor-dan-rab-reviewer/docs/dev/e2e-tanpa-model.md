# Uji end-to-end tanpa model Tim A dan Tim B

Panduan menjalankan seluruh alur review (unggah, pipeline, hasil, verifikasi) selagi model LLM Tim A dan Tim B serta modul ekstraksi Tim A belum tersedia. **Hanya untuk uji lokal**: jangan dipakai di produksi.

## Yang dibuktikan dan yang tidak

| Terbukti | Tidak terbukti |
|---|---|
| Unggah, antrean, tahap pipeline, progres, dan status berjalan benar | **Mutu penilaian.** Jawaban tiruan berupa aturan sederhana, bukan penilaian |
| Prompt Tim A dan Tim B dibentuk benar dan jawabannya lolos pemeriksaan (kutipan, ID bukti, JSON) | Perilaku model sungguhan (jawaban tidak rapi, kutipan salah, waktu respons) |
| Hasil tampil di halaman Satker (K-32) dan halaman verifikasi ROCAN, termasuk saran dan bukti | Ekstraksi dari PDF nyata: PDF yang diunggah tidak dibaca |
| Jalur gagal (JSON rusak, model mati, jawaban kosong) | Retrieval bermutu: bergantung pada dokumen acuan yang sudah diingest |

Tiga bagian bekerja sama:

```
PDF (tidak dibaca) ──► DEV_EXTRACTION_DIR: tor.json, rab.json, format_check.json   (menggantikan extract() Tim A)
prompt Tim A / Tim B ──► fake-llm (backend/scripts/fake_llm_server.py)               (menggantikan model)
```

## Jalur A: server LLM tiruan (tanpa model apa pun)

1. Siapkan `.env` seperti biasa (lihat `README.md`). Isi `LLM_TEAM_*` tidak perlu: override mengisinya.
2. Jalankan seluruh tumpukan dengan override uji:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d --build
   ```

   Ini menambah layanan `fake-llm`, mengarahkan `LLM_TEAM_A_*` dan `LLM_TEAM_B_*` ke sana, dan memasang `docs/api/examples/team-a` sebagai sumber ekstraksi (`DEV_EXTRACTION_DIR=/dev-extraction`).

3. Siapkan data (sekali):

   ```bash
   docker compose exec api python scripts/create_superadmin.py            # akun Super Admin
   docker compose exec api python scripts/seed_master_ro_dummy.py         # Master RO contoh + unit
   docker compose exec api python scripts/import_checklist.py --username <rocan>   # checklist klien + kategori
   ```

   Lalu masuk sebagai Super Admin dan buat satu akun ROCAN dan satu akun Satker (pilih unit dari Master RO contoh).

4. Sebagai **Satker**: ajukan program dan unggah dua PDF apa saja yang sah (isinya tidak dibaca). Buka detail pengajuan dan amati progres tahap demi tahap.
5. Setelah status `siap_diverifikasi`, hasil AI langsung terbaca di halaman detail Satker (dengan penanda belum diverifikasi). Sebagai **ROCAN**, buka halaman verifikasi, terima atau tolak per butir, ubah saran, lalu finalisasi.

### Hasil yang diharapkan dengan berkas contoh

| Butir | Hasil | Sebabnya |
|---|---|---|
| I.A.1, I.S.1, III.K.1 (Lapis A) | sesuai, tidak sesuai, dan error | Isi `format-check.example.json` |
| Butir Lapis A lain (Bagian I, III) | `Terjadi Kesalahan pada proses`: "Item tidak ada pada hasil Lapis A" | Contoh hanya memuat tiga butir |
| I.M, I.P, I.Q (Tim A) | sesuai | TOR contoh memuat Latar Belakang, Kurun Waktu, Biaya |
| I.N, I.O, I.R (Tim A) | tidak sesuai | TOR contoh tidak memuat bagian itu; prompt menerima `-` |
| Item `llm` (Tim B), mis. IV.A | sesuai atau tidak sesuai bergantian | Jawaban tiruan bervariasi menurut teks kriteria |
| Item `llm_rag` (Bagian II) | dinilai bila Qdrant dapat dicari | Lihat catatan retrieval di bawah |
| IV.B, IV.C, IV.D | `Terjadi Kesalahan pada proses` | Lookup BAS/SBM Tim A belum ada |
| Kategorisasi | K4 (cadangan) | Jawaban tiruan menolak kategori lain |

**Catatan retrieval.** Pencarian dokumen acuan butuh koleksi Qdrant. Tanpa dokumen acuan yang pernah diingest, koleksi mungkin belum ada sehingga pencarian gagal dan item `llm_rag` berstatus error (itu perilaku yang benar: yang error adalah pencariannya). Untuk mencoba jalur lengkap, unggah satu dokumen acuan lewat halaman Dokumen Acuan (butuh `DOCLING_BASE_URL` dan kuncinya). Pencarian yang berhasil tetapi kosong bukan error.

### Memakai TOR dan RAB nyata Tim A

Letakkan keluaran Tim A di satu folder (`tor.json`, `rab.json`, opsional `format_check.json`), lalu:

```bash
DEV_EXTRACTION_HOST_DIR=/jalur/ke/folder docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d
```

Sub-folder bernama sama dengan berkas TOR yang diunggah (tanpa `.pdf`) diutamakan, jadi beberapa TOR dapat diuji bergantian dengan hanya mengganti nama berkas unggahan. Periksa dulu bentuknya dengan:

```bash
python scripts/check_extraction.py --tor tor.json --rab rab.json
```

### Menguji jalur gagal

Jalankan server tiruan dengan mode lain, lalu ajukan ulang (atau `retry-review`):

| Mode | Perilaku | Hasil yang diharapkan di pipeline |
|---|---|---|
| `bad_json` | jawaban bukan JSON | butir menjadi `Terjadi Kesalahan pada proses`: "Jawaban model bukan JSON yang valid" |
| `empty` | jawaban kosong | "Model tidak memberi jawaban" |
| `http_error` | HTTP 500 | "Panggilan model gagal" |
| `slow` | tunda 5 detik | memeriksa batas waktu dan progres |

Di Docker, ubah `command` layanan `fake-llm` menjadi `[..., "--mode", "bad_json"]`. Di luar Docker:

```bash
cd backend && python scripts/fake_llm_server.py --port 8089 --mode bad_json
# lalu LLM_TEAM_A_BASE_URL=http://localhost:8089/v1 dan LLM_TEAM_A_MODEL=apa-saja
```

## Jalur B: model umum sebagai pengganti sementara

Klien memakai API kompatibel OpenAI, jadi model umum bisa dipasang pada **kedua** tim hanya lewat `.env` (tanpa override uji):

```env
# Ollama di komputer Anda (dari dalam Docker)
LLM_TEAM_A_BASE_URL=http://host.docker.internal:11434/v1
LLM_TEAM_A_MODEL=qwen2.5:7b-instruct
LLM_TEAM_B_BASE_URL=http://host.docker.internal:11434/v1
LLM_TEAM_B_MODEL=qwen2.5:7b-instruct

# atau layanan berbayar
LLM_TEAM_A_BASE_URL=https://api.openai.com/v1
LLM_TEAM_A_API_KEY=sk-...
LLM_TEAM_A_MODEL=gpt-4o-mini
```

Server vLLM dengan Qwen3 (mis. model dasar sebelum SFT): tambahkan `LLM_DISABLE_THINKING=true`. Tanpa itu model menulis blok `<think>` yang panjang
dan pada prompt yang sulit bisa mengulang penalaran sampai token habis tanpa pernah menulis JSON (teramati pada butir I.O dengan batas 4000 token).
Dengan opsi ini jawaban langsung berupa JSON. Blok `<think>` yang tetap muncul dibuang klien. Jangan dipakai pada layanan yang menolak
parameter `chat_template_kwargs` (mis. OpenAI).

Panggilan Tim A mengirim skema JSON jawabannya (`response_format` `json_schema`), sehingga server hanya mengizinkan JSON berkunci butir yang benar.
Tanpa skema, model SFT Tim A teramati menutup objek terlalu cepat (butir terakhir hilang) dan menulis kunci `"I.R Manajemen Risiko"`.
Bila server LLM menolak parameter ini (galat 400), set `LLM_JSON_SCHEMA=false`.

Catatan:

- Prompt Tim A disusun untuk model yang sudah dilatih; model umum biasanya tetap mengikuti petunjuknya, tetapi hasilnya **tidak mewakili mutu model Tim A**. Pakailah untuk melihat bentuk jawaban dan perilaku pipeline pada jawaban yang lebih "liar" daripada server tiruan.
- Layanan eksternal menerima isi TOR dan RAB. Pakailah hanya dokumen contoh bermasking sampai kebijakan data diputuskan (PRD OQ-01).
- Model kecil sering gagal pada pemeriksaan ketat (kutipan harus persis, `bagian` harus sama dengan judul bukti). Itu justru yang diuji: butir yang gagal menjadi `Terjadi Kesalahan pada proses`, tidak menjadi tebakan.

## Setelah selesai

- Hapus override: `docker compose -f docker-compose.yml up -d` (tanpa `docker-compose.e2e.yml`). `DEV_EXTRACTION_DIR` harus kosong di produksi; bila terisi, worker mencatat peringatan pada setiap review dan `run.provenance.extraction.warnings` memuat kalimat "berkas uji".
- Hasil review dari uji ini tidak boleh dipakai sebagai data kurasi atau bukti mutu.
