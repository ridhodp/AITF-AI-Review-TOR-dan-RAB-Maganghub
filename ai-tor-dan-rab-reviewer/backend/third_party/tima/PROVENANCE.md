# Asal-usul kode Tim A

Folder ini berisi salinan **tanpa perubahan** dari repositori Tim A (`https://github.com/TIM-A-AITF/All-TimA`).
Aplikasi hanya memanggilnya lewat `app/services/ingestion_tor_rab/tima.py`. Jangan mengedit berkasnya di sini:
perbaikan dikerjakan Tim A, lalu salinan ini diganti dan SHA di bawah diperbarui.

| Folder di sini | Berkas | Sumber di repositori Tim A | Commit |
|---|---|---|---|
| `ekstraktor/` | `tor_extractor.py` (`2026-12-04.perbaikan-v23.8+integrasi.4`: NIP 18 digit sebelum nomor halaman, digit NIP yang menempel) | `Ekstraktor-TOR-RAB/` | `0804dcf` (cabang `update-endpoint-pipeline`, 2026-12-04) |
| `ekstraktor/` | `ExtractorRAB.py` (1.23-ekstraksi: 1.22 + penghapusan huruf ganda yang lebih cepat dari `33ee429`) | `Ekstraktor-TOR-RAB/` | `635f7ae` (`main`, 2026-12-07) |
| `ekstraktor/` | `rab_llm_refine.py` (perapian baris RAB yang mencurigakan: aturan, lalu LLM memilih tafsiran atau menulis patch yang divalidasi) | `Ekstraktor-TOR-RAB/` | `635f7ae` (`main`, 2026-12-07); isinya sama di `a100f03` |
| `checklist/` | `checklist_rab.py` (`rab-only-checklist-v3.5.0` + alasan III.L.1 untuk NIP yang bukan 18 digit) | `Checklist-Rule-TOR-RAB/` | `4bf965d` (cabang `update-endpoint-pipeline`, 2026-12-04); isinya sama di `0804dcf` |
| `checklist/` | `checklist_common.py`, `checklist_tor.py`, `wilayah_indonesia.csv` | `Checklist-Rule-TOR-RAB/` | `7f30cc81fbacd67b1a6e36813f8add25f3ada9ec` (`integrate_v1`); isinya sama di `0aae5dd` |
| `checklist/` | `tor_rab_checklist.py` (penilai I.M–I.R: prompt persis data latih, `merge_results`, `cek_biaya_rab`; I.T wajib NIP 18 digit, `_nip_invalid`) | `Checklist-Rule-TOR-RAB/` | `0804dcf` (cabang `update-endpoint-pipeline`, 2026-12-04) |
| `checklist/rules/` | `rules_config.json`, `KEP-331-2021_Lampiran_II_hal_tercetak_62-122.json`, `sbm_override.json` | `Checklist-Rule-TOR-RAB/rules/` | `7f30cc81fbacd67b1a6e36813f8add25f3ada9ec` |
| `tabel_acuan/` | `sbm_extractor.py`, `ekstrak_segmen_beban.py` (ekstraktor PDF SBM dan BAS KEP-331) | `Checklist-Rule-TOR-RAB/ekstraktor-sbm-bas-rule/` | `9e35df0422` (cabang `update-endpoint-pipeline`, 2026-11-29; isi berkas dari `665384756c`) |
| `checklist/rules/` | `sbm_2026.json`, `sbm_2027.json` (perbaikan besaran, judul, satuan, dan provinsi; tarif uang harian rapat fullboard 2026) | `Checklist-Rule-TOR-RAB/rules/` | `529bf7b9c0` (cabang `update-endpoint-pipeline`, 2026-12-03); akhir baris CRLF diubah ke LF |

Folder `Checklist-Rule-TOR-RAB` dihapus dari `main` Tim A pada commit `2de29bf`, jadi bagian `checklist/` diambil dari riwayatnya.
Minta Tim A memulihkannya dan memberi tag rilis, lalu kunci ke tag itu.

Di cabang `update-endpoint-pipeline` (`bc1deb8`) folder itu ada lagi: isi `checklist/` dan `checklist/rules/` di sana sama dengan
salinan ini (berkas JSON hanya berbeda akhir baris CRLF), kecuali `sbm_override.json` yang tidak ada di cabang itu (opsional).
`bc1deb8` masih cabang fitur; setelah Tim A menggabungkannya ke `main` dan memberi tag, kunci semua salinan ke tag itu.

Dari `tor_rab_checklist.py` aplikasi hanya memakai `build_units` (pesan user per unit) dan `total_tor` saat ekstraksi;
pemanggilan model, pembacaan jawaban, dan aturan gabungannya diikuti di `app/services/review/tim_a.py` (memakai klien LLM aplikasi).

Di `65cea64` sempat `checklist_common.py` dihapus dan `checklist_rab.py` berupa ekspor notebook yang berjalan saat diimpor;
di `0aae5dd` keduanya sudah berupa modul lagi. Hasil `checklist_rab.py` v3.2.0 untuk RAB contoh sama dengan v3.1.0
(fungsi yang dihapus Tim A, mis. `cek_konsistensi_ivc`, tidak dipakai aplikasi).

Pembaruan 2026-12-03 (`checklist_rab.py` v3.5.0, ekstraktor `33ee429`, SBM `529bf7b`): untuk dua RAB contoh hanya IV.C yang
berubah (status butir tetap; baris rincian lebih tepat, mis. uang harian rapat fullboard kini punya padanan, "Laporan Akhir"
tidak lagi dipadankan ke honor komite penelitian), dan bagian TOR contoh tidak berubah. Ekstraksi RAB kira-kira dua kali lebih cepat.

Pembaruan 2026-12-04 (pengecekan panjang NIP, `4bf965d` dan `0804dcf`): NIP harus 18 digit; NIP tersamar ("Masked") lolos.
Di RAB, `checklist_rab` sudah menolak NIP tidak valid; kini alasannya menyebut jumlah digitnya. Di TOR, aturan itu hanya ada di
`merge_results` (`_nip_invalid`), yang tidak dipanggil aplikasi, jadi `tima.require_standard_nip` menerapkannya pada I.T.1 dengan
kalimat Tim A.

Pembaruan 2026-12-07 (`ExtractorRAB.py` 1.23 dan `rab_llm_refine.py`, `main` `635f7ae`): dibandingkan dengan 1.21 pada empat RAB contoh,
total anggaran dan jumlah baris tetap; 1.23 memisahkan faktor yang menempel di uraian ("... 1 ORG 5 BLN" -> rincian "1 ORG x 5 BLN") dan
membuang label kolom di judul akun ("Belanja Jasa Konsultan VOLUME SBU"). Satu kemunduran 1.23 ("Ketua 1 org x" dengan rincian "10 bln")
diperbaiki aturan `rab_llm_refine` tanpa LLM. `app/services/ingestion_tor_rab/rab_refine.py` menjalankan `refine` sesudah `parse_rab`,
dengan `call_llm` Tim A dialihkan ke klien LLM aplikasi (server Tim A, model `LLM_RAB_REFINE_MODEL`, bawaan `qwen3-8b` tanpa adapter,
thinking mati, skema JSON, 1500 token). LLM yang gagal atau belum dikonfigurasi: baris itu tetap hasil parser.

Kurs USD/IDR untuk uang harian luar negeri diambil `checklist_rab.py` dari internet (`KURS_OTOMATIS`, `KURS_SUMBER`,
`KURS_TIMEOUT_SEC`; lihat `.env.example`). Tim A menyimpannya sekali per proses, jadi `tima.py` mengosongkan simpanan itu
sebelum tiap RAB dinilai (`fresh_exchange_rate`).

Ekstraktor `tabel_acuan/` dipanggil `app/services/reference_tables/extraction.py` saat ROCAN mengunggah PDF SBM/BAS di
halaman Dokumen Acuan. Hasilnya menggantikan JSON di `checklist/rules/` setelah diaktifkan ROCAN (`tima.use_reference_tables`);
JSON di `checklist/rules/` tetap menjadi tabel bawaan. BAS diekstrak dari segmen **Belanja** (`--section BELANJA`; bawaan
skrip adalah Beban) dengan `--fix-ocr`, ditambah koreksi OCR aplikasi (`reference_tables/bas_ocr.py`). Temuan untuk Tim A
(31.1 a/b/c tidak menjadi induk tabel, nomor lokal, salah baca OCR yang belum dikoreksi) sudah disampaikan terpisah.

Yang sengaja tidak dibawa: katalog SBM hasil olahan (dibangun ulang otomatis dalam kurang dari satu detik dari `sbm_2026/2027.json`),
adaptor model SFT (`Model-Checklist-Engine`), layanan FastAPI dan pemasangan TOR-RAB (`app/`), serta klien VLM.

## Yang perlu diselesaikan

- **Lisensi.** Repositori Tim A tidak memuat berkas LICENSE. Dapatkan izin tertulis Tim A sebelum dipakai di luar program ini.
- **Dependensi:** `poppler-utils` (`pdftotext`, untuk `ekstrak_segmen_beban.py`; lihat `backend/Dockerfile`), `pdfplumber`, `pytesseract`, `thefuzz`, `requests` (diimpor `tor_extractor.py` sejak v23.8), `babel` dan `geonamescache` (diimpor `checklist_rab.py` sejak v3.2; lihat `backend/requirements.txt`) dan biner Tesseract dengan bahasa `ind` (lihat `backend/Dockerfile`).
  `id-location-ner` tidak dipasang; Tim A menyediakan cadangan deteksi provinsi.
- **Kode berstatus global.** Pemanggilan diserialkan satu per satu di `tima.py`; jangan memanggilnya paralel dari thread yang sama.
