# Brief: dataset screening TOR 200 dokumen

Brief ini untuk agen opencode. Kerjakan berurutan dan berhenti di setiap gerbang bila syaratnya belum terpenuhi.

## Tujuan

Buat satu dataset untuk Screening 1 dan Screening 2 dari 200 dokumen TOR:

| Komponen | Jumlah |
|---|---|
| TOR asli unik | Hasil hitung setelah deduplikasi, perkiraan awal 169 |
| TOR sintetis | `200 - jumlah TOR asli unik`, perkiraan 31 |
| Total dokumen | Tepat 200 |
| Baris | 11 per dokumen, jadi 2.200 |

Angka 169 berasal dari nama file. Hitung ulang dari isi dokumen, lalu sesuaikan jumlah TOR sintetis.

## Lokasi

```text
ROOT=/Users/rpurusa/Downloads/aitf
WORKTREE=$ROOT/.claude/worktrees/llm-section-review-c565e2
```

Kode terbaru hanya ada di `WORKTREE` dan belum di-commit. Jangan memakai kode `04-llm` di checkout utama.

### Data masukan

| Data | Lokasi |
|---|---|
| TOR masking 1 Oktober | `$ROOT/01-source-data/tor/masked/1 Oktober 2025/` |
| TOR masking 12, 14, 23 Oktober | `$ROOT/01-source-data/drive-sync/tor-masking-*/` |
| Pasangan TOR-RAB, hanya untuk cek file TOR tambahan | `$ROOT/01-source-data/drive-sync/pasangan-tor-rab/` |
| Panduan Pengecekan | `$ROOT/01-source-data/drive-sync/checklist-panduan/` |
| Acuan S1 dan S2 | `$ROOT/04-llm/sft/` |
| Acuan GEN-II.A.1 | `$WORKTREE/04-llm/experiments/reference_ii_a1.v1.json` |

Jangan memakai `tor/original` sebagai input model guru. Jangan memakai RAB sebagai input model.

### Kode yang dipakai ulang

| Fungsi | File |
|---|---|
| Ekstraksi, tabel, dan warna jadwal | `$WORKTREE/04-llm/src/tor_extract.py` |
| Chunk dan Top-5 | `$WORKTREE/04-llm/src/tor_rank.py` |
| Normalisasi input | `$WORKTREE/04-llm/src/retrieval_adapter.py` |
| Prompt, rubrik, verifier, gabungan 5W+1H | `$WORKTREE/04-llm/src/tor_experiment.py` |
| Contoh pembuatan input | `$WORKTREE/04-llm/src/build_tor_experiment.py` |

Jangan menyalin aturan ke file baru. Impor dari modul di atas supaya training dan deploy memakai aturan yang sama.

## Keputusan yang sudah tetap

- S1 punya 8 pertanyaan: `GEN-II.A.1`, `GEN-II.B.1-WHAT/WHY/WHO/WHEN/WHERE/HOW`, dan `GEN-II.B.2`.
- Output akhir S1 tetap 3. Gabungan GEN-II.B.1 dihitung kode dan tidak masuk data latih.
- S1 hanya PASS atau NOT_PASS. RO tanpa lokasi fisik boleh WHERE PASS bila alasannya jelas.
- S2 hanya K1, K2, K3 dengan MATCH atau NOT_MATCH. K4 adalah fallback bila ketiganya NOT_MATCH.
- RPJMN dan RKP bukan syarat penilaian.
- Evidence TOR selalu Top-5 walaupun skornya rendah. Bila dokumen punya kurang dari 5 chunk, ambil semua dan catat.
- Masking dilakukan setelah Top-K dan sebelum fixed input.
- GEN-II.A.1 memakai acuan PKPN, SBPI, Direktif, dan Renstra. K1-K3 memakai definisi Kepmen. 5W+1H dan II.B.2 memakai rubrik.

Peta section mengikuti Panduan Pengecekan:

| Aspek | Lokasi umum |
|---|---|
| What | Cover dan Latar Belakang - Gambaran Umum |
| Why | Latar Belakang - Dasar Hukum |
| Who | Penerima Manfaat |
| When | Strategi Pencapaian Keluaran dan Kurun Waktu |
| Where | Gambaran Umum atau Metode Pelaksanaan |
| How | Strategi Pencapaian Keluaran |
| Risiko | Sub bab Manajemen Risiko |
| Keterkaitan | Latar Belakang - Gambaran Umum |

Jawaban bisa tersebar di seluruh TOR, jadi peta ini hanya petunjuk.

## Langkah kerja

### 1. Inventaris dan deduplikasi

1. Daftarkan semua PDF TOR dari data masukan, hitung SHA-256, dan ekstrak teksnya.
2. Tandai duplikat bila hash sama atau teks setelah normalisasi sangat mirip.
3. Pisahkan satu PDF yang memuat beberapa TOR, misalnya `059.GK.7450.DCA.002`.
4. Beri `base_doc_id` yang sama untuk TOR 2026 dan 2027 dari RO yang sama.
5. Tulis `dataset/inventory.csv` dengan path, hash, kode RO, tahun, status, dan alasan bila ditolak.

**Gerbang 1:** laporkan jumlah TOR unik dan jumlah TOR sintetis yang dibutuhkan.

### 2. Ekstraksi

Jalankan `tor_extract.py` pada semua TOR unik. Buat `pdfplumber` di virtual environment.

Tandai dokumen yang bermasalah: PDF scan, teks kosong, tidak punya section, atau jadwal tertulis `jadwal tidak terbaca`. Perbaiki bila bisa, misalnya dengan OCR. Jangan menebak isi.

**Gerbang 2:** cek manual jadwal pada minimal 10 PDF berbeda dan catat hasilnya di `dataset/extraction_audit.md`. Hentikan bila ada bulan yang salah.

### 3. Split

Bagi per `base_doc_id` sebelum membuat data sintetis:

| Split | TOR asli | Sintetis |
|---|---|---|
| Train | Sisanya | Semua |
| Validation | 15 | Tidak boleh |
| Test | 20 | Tidak boleh |

Sebarkan unit kerja, tahun, dan jenis RO. TOR sumber sintetis wajib berasal dari train.

### 4. TOR sintetis

Buat TOR sintetis dengan mengubah TOR asli di train, bukan mengarang dari nol. Setiap dokumen mencatat `source_doc_id` dan `scenario`.

| Skenario | Perubahan | Label yang diharapkan |
|---|---|---|
| `section_removed` | Hapus Risiko, Timeline, atau Penerima Manfaat | NOT_PASS pada aspek itu |
| `weakened_content` | Buat isi menjadi kabur tanpa data konkret | NOT_PASS pada aspek itu |
| `evidence_elsewhere` | Pindahkan bukti ke section tidak biasa | PASS |
| `no_physical_location` | RO penyusunan dokumen atau dukungan manajemen | WHERE PASS |
| `broken_table` | Jadwal tidak terbaca | Tidak boleh mengarang bulan |
| `k1_positive`, `k1_negative` | Tambah atau hapus ciri K1 | K1 sesuai perubahan |
| `k2_positive`, `k2_negative` | Tambah atau hapus ciri K2 | K2 sesuai perubahan |
| `k3_positive`, `k3_negative` | Tambah atau hapus ciri K3 | K3 sesuai perubahan |

Aturan:

- Setiap skenario punya minimal 2 dokumen.
- Satu TOR sumber dipakai paling banyak 2 kali.
- Fakta, angka, peraturan, dan program yang ditambahkan harus ditandai fiktif di metadata dan tidak boleh diklaim nyata.
- Ubah sesedikit mungkin supaya sisa TOR tetap realistis.
- Sisipkan nama, NIP, email, dan telepon palsu pada sebagian TOR untuk menguji Presidio. Pakai data yang jelas fiktif.

### 5. Presidio

Buat tahap masking untuk evidence TOR setelah Top-5:

- Masking nama orang, NIP, email, dan nomor telepon.
- Jangan masking nama unit, program, atau peraturan. Jangan masking dokumen acuan.
- Tambahkan recognizer NIP dan telepon Indonesia.
- Placeholder konsisten per dokumen, misalnya `[PERSON_1]`.
- Peta placeholder tidak boleh masuk dataset.
- Bila masking gagal, dokumen dihentikan.

**Gerbang 3:** ukur recall data palsu di `dataset/presidio_report.md`. NIP dan email wajib 100%. Nama orang minimal 95%, dan laporkan semua kasus yang lolos.

Verifier mencocokkan kutipan dengan teks yang sudah dimasking.

### 6. Fixed input

Untuk setiap dokumen dan 11 pertanyaan: chunk, ambil Top-5, masking, lalu bentuk input lewat adapter. Prompt harus dibuat dengan `build_messages`.

### 7. Jawaban model guru

Agen menjadi model guru. Nilai dari evidence dalam input, bukan dari skenario saja. Bila jawaban berbeda dari label skenario, jangan dipaksa, masukkan ke `dataset/teacher_conflicts.jsonl`.

Format jawaban mengikuti `SYSTEM_S1` dan `SYSTEM_S2`:

- Kunci status wajib ada.
- Kutipan PASS dan MATCH harus disalin persis dari evidence dan benar-benar membuktikan alasan.
- `TIDAK_DITEMUKAN` dan NOT_MATCH tanpa kutipan.
- Alasan menjelaskan isi TOR, bukan proses menilai.
- Rekomendasi `-` bila PASS, dan konkret bila NOT_PASS.
- Paling banyak 3 temuan.

Semua jawaban harus lolos `verify`. Jangan melemahkan verifier supaya lolos. Label silver lama di `consolidated_gt.json` tidak boleh dipakai.

Jawaban model guru bernilai `label_source: teacher` dan bukan golden. Validation dan test baru menjadi `human` setelah dinilai manusia.

### 8. Output

Tulis satu JSONL di `dataset/tor_screening.v1.jsonl`, satu baris per pertanyaan:

```json
{
  "case_id": "doc-001__GEN-II.B.1-WHEN",
  "document_id": "doc-001",
  "base_doc_id": "059.GK.7657.CAA.001",
  "screening": "S1",
  "item": "GEN-II.B.1-WHEN",
  "split": "train",
  "source": "real",
  "source_doc_id": null,
  "scenario": null,
  "label_source": "teacher",
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "{\"reason\":\"...\",\"findings\":[],\"recommendation\":\"-\",\"status\":\"PASS\"}"}
  ],
  "status": "PASS",
  "versions": {"prompt": "...", "extractor": "...", "ranker": "...", "masking": "..."}
}
```

Gunakan `source`: `real` atau `synthetic`. Tulis juga `dataset/README.md` dan `dataset/stats.json`.

## Pemeriksaan akhir

Buat `dataset/validate_dataset.py` dan tes. Dataset selesai hanya bila semua syarat ini lolos:

- Tepat 200 dokumen dan 2.200 baris, tanpa `case_id` ganda.
- Setiap dokumen punya tepat 11 pertanyaan.
- Tidak ada `base_doc_id` atau `source_doc_id` yang bocor antar split.
- Validation dan test hanya `real`.
- Semua jawaban lolos `verify`.
- Tidak ada NIP, email, telepon, nama palsu uji, atau footer BSrE di `messages`.
- Semua prompt di bawah 8.000 token.
- `stats.json` memuat sebaran status per pertanyaan, split, dan source.
- Semua tes lama di `04-llm/tests/` tetap lolos.

Laporkan bila ada item yang kelasnya kurang dari 30% di train. Jangan menambah dokumen melewati 200 tanpa persetujuan.

## Batasan

- Jangan melakukan commit atau push kecuali diminta.
- Jangan menjalankan `git add .`. Folder `04-llm/BDC_recovery_curated/` berisi data pribadi di luar proyek.
- Jangan menulis token atau API key di kode dan dokumen.
- Jangan mengirim TOR yang belum dimasking ke layanan luar.
- Jangan mengubah file sumber di `01-source-data`.
- Ruang disk sekitar 2 GB. Laporkan bila kebutuhan melebihi 1 GB.

## Laporan akhir

Laporkan jumlah TOR yang diterima dan ditolak, jumlah sintetis per skenario, sebaran label, hasil validator, hasil Presidio, jumlah konflik model guru, dan daftar validation serta test untuk dinilai manusia.
