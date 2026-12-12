# QUICKSTART — uji sendiri pipeline sintesa dataset TOR berlabel

Bundel ini mandiri: tidak butuh PDF, tidak butuh jaringan, tidak butuh data asli.
Semua dokumen contoh adalah fiktif. Perintah tersedia untuk **Windows (PowerShell)**
dan **Linux/macOS (bash)**.

## 0. Siapkan environment (sekali)

**Windows (PowerShell):**

```powershell
cd tor-sintesa
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

> Di Windows nama perintahnya `python`, bukan `python3`. Kalau `python` juga
> tidak dikenali, instal Python dari python.org (centang "Add to PATH") atau
> jalankan `py -m venv .venv`.

**Linux / macOS:**

```bash
cd tor-sintesa
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Alternatif bila `pip` tidak tersedia (PEP 668 / tanpa modul pip) — pakai `uv`:

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

## 1. Jalankan seluruh rantai uji sekaligus

**Windows (PowerShell):**

```powershell
.\test_all.ps1
# bila diblokir ExecutionPolicy:
powershell -ExecutionPolicy Bypass -File .\test_all.ps1
# opsi: .\test_all.ps1 -Fresh  (hapus dulu hasil lama di out-dummy)
```

**Linux / macOS:**

```bash
./test_all.sh            # opsi: ./test_all.sh --fresh
```

Skrip ini menjalankan 7 pemeriksaan dan mencetak ringkasan PASS/FAIL:

| # | Pemeriksaan | Harapan |
|---|---|---|
| 1 | `check_masking.py --selftest` | gate masking andal |
| 2 | `check_masking.py --dir contoh-masked` | dokumen dummy DITERIMA |
| 3 | `ingest_masked.py --dir contoh-masked` | 3 basis terbaca |
| 4 | `generate_demo.py --basis-file basis.json` | 90 record, 50:50 |
| 5 | `validate.py --dir out-dummy` | 0 ERROR |
| 6 | `verify_fixtures.py` | semua cacat terbukti + 3 kontrol-negatif |
| 7 | dokumen CACAT | harus DITOLAK (bukan diterima) |

Semua harus lulus (exit 0). Kalau ada yang FAIL, pesan errornya menyebut
penyebabnya langsung.

## 2. Atau jalankan manual, satu per satu

**Windows (PowerShell):**

```powershell
$Py = ".venv\Scripts\python.exe"

# Gerbang masking: tolak dokumen bocor / angka ter-masking SEBELUM lanjut
& $Py check_masking.py --dir contoh-masked

# Dokumen dummy ter-masking -> basis.json
& $Py ingest_masked.py --dir contoh-masked --out basis.json

# Generate dataset dari basis tersebut
& $Py generate_demo.py --basis-file basis.json --out-dir out-dummy

# QA otomatis + lembar sampling blind untuk anotator
& $Py validate.py --dir out-dummy --sample-n 40 --sample-out out-dummy\samples --report out-dummy\qa-report.md

# Verifikasi independen
cd out-dummy; & ..\.venv\Scripts\python.exe ..\verify_fixtures.py --dir .; cd ..
```

**Linux / macOS:**

```bash
PY=.venv/bin/python

$PY check_masking.py --dir contoh-masked
$PY ingest_masked.py --dir contoh-masked --out basis.json
$PY generate_demo.py --basis-file basis.json --out-dir out-dummy
$PY validate.py --dir out-dummy --sample-n 40 \
    --sample-out out-dummy/samples --report out-dummy/qa-report.md
cd out-dummy && ../$PY ../verify_fixtures.py --dir . && cd ..
```

## 3. Uji dengan dokumen dummy buatan Anda sendiri

Taruh `.txt` di folder baru (mis. `masked-saya/`) dengan format ini — satu
bagian per baris, lalu blok `RAB`:

```
TERMS OF REFERENCE
Pelaksanaan <tema> Tahun <tahun>
1. Dasar Hukum: Keputusan Kepala [INSTANSI] Nomor [NOMOR_SURAT] ...
2. Latar Belakang: ...
3. Maksud dan Tujuan: ...
4. Kurun Waktu: kegiatan dilaksanakan selama <N> bulan ...
5. Sistem Pengadaan: ...
6. Sumber Dana: APBN tahun <tahun>.
7. Anggaran: total kegiatan adalah Rp<total> (sesuai rincian RAB terlampir).
8. Output: ...
RAB
<kode_akun>|<uraian>|<volume>|<satuan>|<harga_satuan>|<jumlah>
```

Tiga syarat konsistensi (kalau tidak dipenuhi, `ingest_masked.py` menolak —
ini disengaja, supaya dokumen yang belum siap ketahuan lebih awal):

1. `volume * harga_satuan == jumlah` pada setiap baris RAB
2. `sum(jumlah) == total` yang tertulis di slot 07
3. jumlah baris bersatuan `bulan` == durasi di slot 04

Lalu ulangi langkah 1 atau 2 dengan `--dir masked-saya`.

## 3b. Alur dokumen nyata: DOCX/PDF -> basis -> dataset (jalur utama)

Untuk dokumen TOR/RAB asli (DOCX, XLSX, PDF, gambar) pakai extractor tim:

```bash
# 1. Ekstraksi dokumen -> markdown beranotasi (teks + tabel + section)
$PY tor_extractor.py docs-nyata docs-nyata/md

# 2. Markdown -> basis terstruktur (baris RAB daun, slot unsur 01-08)
$PY build_basis_from_md.py --dir docs-nyata/md --out docs-nyata/basis.json

# 3. Dataset sintetis berlabel dari basis dokumen nyata
$PY generate_demo.py --basis-file docs-nyata/basis.json --out-dir docs-nyata/out

# 4. QA
$PY validate.py --dir docs-nyata/out
```

`docs-nyata/` berisi 2 dokumen contoh tim; ganti dengan dokumen produksi
(ter-masking). Catatan:

- Jalur OCR (halaman scan) butuh binary Tesseract — opsional; DOCX/XLSX/PDF
  native berjalan penuh tanpa itu. Lihat `requirements.txt`.
- `build_basis_from_md.py` menegakkan konsistensi angka (volume×harga==jumlah,
  sum baris daun vs total narasi ≤ selisih 25%) dan MENOLAK dokumen yang tidak
  konsisten — pesan penolakannya menyebut alasannya.
- Dokumen asli tidak pernah diubah; varian adalah dokumen sintetis yang
  dirender ulang dari slot. Varian REVISI = contoh "tidak lolos", varian
  LOLOS = contoh "lolos" — inilah "dokumen pendukung domain" untuk WS1.

## 4. Yang paling penting untuk Anda cek

Uji rantai ini dengan data yang **sengaja dirusak**, dan pastikan ia menolak.
Pipeline yang hanya menerima apa pun tidak membuktikan apa-apa.

Buat file `tor-2026-201.txt` berisi:

```
TERMS OF REFERENCE
Pelaksanaan Modernisasi Arsip Tahun 2026
1. Dasar Hukum: Keputusan Kepala Dinas Arsip Daerah Nomor 900/2026.
4. Kurun Waktu: kegiatan dilaksanakan selama 4 bulan.
7. Anggaran: total kegiatan adalah Rp80.000.000 (sesuai rincian RAB terlampir).
RAB
522131|Jasa konsultansi|4|bulan|20.000.000|80.000.000
521211|Rapat koordinasi|2|kali|5.000.000|10.000.000
```

(File ini sengaja cacat: tanpa placeholder sama sekali, dan sum RAB 90 juta ≠ total 80 juta.)

**Windows (PowerShell):**

```powershell
& $Py check_masking.py --file tor-2026-201.txt                                   # harus exit 1
& $Py ingest_masked.py --file tor-2026-201.txt --out x.json                      # harus exit 1
```

**Linux / macOS:**

```bash
$PY check_masking.py --file tor-2026-201.txt        # harus exit 1
$PY ingest_masked.py --file tor-2026-201.txt --out x.json   # harus exit 1
```

Yang pertama menolak karena tidak ada placeholder (dokumen belum di-masking);
yang kedua menolak karena `sum(baris)=90.000.000 != total 80.000.000` dan
jumlah baris `bulan` (1) tidak cocok dengan durasi (4 bulan).

## 5. Bacaan yang disarankan, berurutan

1. `README.md` — isi direktori, aturan yang mengikat, TODO sebelum produksi
2. `masking-policy.yaml` — kebijakan masking; bagian `dilarang_masking` dan
   `konsekuensi_kalau_mask` menjelaskan kenapa angka anggaran tidak boleh dihapus
3. `injeksi.yaml` — katalog 14 kode defect, aturan label, rasio target, ambang QA
4. `schema.json` — kontrak record JSONL
5. `peta-checklist-reviu.yaml` — pemetaan checklist revu resmi → katalog defect
6. `pipeline-sintesa-tor.html` — bagan pipeline (buka di browser)

## Catatan

- Label hanya dua kelas: `LOLOS` dan `REVISI`. `TIDAK_LENGKAP` adalah *mode
  defect*, bukan kelas label.
- Rasio target 1:1, toleransi 2%. Split dilakukan per `basis_id`, bukan per
  record — ini yang mencegah kebocoran train/test.
- Semua nama, instansi, dan angka di bundel ini fiktif. Jangan pernah memasukkan
  data asli yang belum ter-masking ke dalam repositori dataset.
