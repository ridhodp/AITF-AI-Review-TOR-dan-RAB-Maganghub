# Laporan QA dataset sintetis TOR berlabel

## ERROR (0)

- tidak ada

## WARNING (14)

- defect 'HAPUS_UNSUR' 3 record < target 25 (n dataset 90 < 200, belum menggagalkan)
- defect 'HAPUS_DASAR_HUKUM' 3 record < target 15 (n dataset 90 < 200, belum menggagalkan)
- defect 'HAPUS_KURUN_WAKTU' 3 record < target 15 (n dataset 90 < 200, belum menggagalkan)
- defect 'ISI_PLACEHOLDER' 6 record < target 25 (n dataset 90 < 200, belum menggagalkan)
- defect 'URUTAN_UNSUR_TERTUKAR' 3 record < target 10 (n dataset 90 < 200, belum menggagalkan)
- defect 'MATA_ANGGARAN_HILANG' 3 record < target 20 (n dataset 90 < 200, belum menggagalkan)
- defect 'RAB_TOTAL_BEDA_NARASI' 6 record < target 30 (n dataset 90 < 200, belum menggagalkan)
- defect 'RAB_TIDAK_TERJUMLAH' 3 record < target 25 (n dataset 90 < 200, belum menggagalkan)
- defect 'HARGA_SATUAN_MELEBIHI_PLAFON' 3 record < target 15 (n dataset 90 < 200, belum menggagalkan)
- defect 'KODE_AKUN_TIDAK_VALID' 3 record < target 10 (n dataset 90 < 200, belum menggagalkan)
- defect 'GANTI_SATUAN' 3 record < target 15 (n dataset 90 < 200, belum menggagalkan)
- defect 'INKONSISTENSI_VOLUME' 3 record < target 15 (n dataset 90 < 200, belum menggagalkan)
- defect 'CACAT_TIPIS_DIGIT' 3 record < target 15 (n dataset 90 < 200, belum menggagalkan)
- defect 'INKONSISTENSI_KURUN_WAKTU' 3 record < target 10 (n dataset 90 < 200, belum menggagalkan)

## INFO (35)

- file: train.jsonl, dev.jsonl, test.jsonl
- total record: 90
- schema: 100% record lolos
- [tor-2026-101-hapus_unsur] slot wajib hilang ['08'] (by design, defect HAPUS_UNSUR)
- [tor-2026-101-hapus_kurun_waktu] slot 04 hilang (by design, defect HAPUS_KURUN_WAKTU)
- [tor-2026-102-hapus_unsur] slot wajib hilang ['06'] (by design, defect HAPUS_UNSUR)
- [tor-2026-102-hapus_kurun_waktu] slot 04 hilang (by design, defect HAPUS_KURUN_WAKTU)
- [tor-2026-103-hapus_unsur] slot wajib hilang ['06'] (by design, defect HAPUS_UNSUR)
- [tor-2026-103-hapus_kurun_waktu] slot 04 hilang (by design, defect HAPUS_KURUN_WAKTU)
- basis_id unik: 3 (tanpa kebocoran split: True)
- GLOBAL: n=90 | LOLOS=45 (50.0%) | REVISI=45 (50.0%) | deviasi maks 0.0%
- split:dev: n=30 | LOLOS=15 (50.0%) | REVISI=15 (50.0%) | deviasi maks 0.0%
- split:test: n=30 | LOLOS=15 (50.0%) | REVISI=15 (50.0%) | deviasi maks 0.0%
- split:train: n=30 | LOLOS=15 (50.0%) | REVISI=15 (50.0%) | deviasi maks 0.0%
- coverage HAPUS_UNSUR: 3 (target >= 25)
- coverage HAPUS_DASAR_HUKUM: 3 (target >= 15)
- coverage HAPUS_KURUN_WAKTU: 3 (target >= 15)
- coverage ISI_PLACEHOLDER: 6 (target >= 25)
- coverage URUTAN_UNSUR_TERTUKAR: 3 (target >= 10)
- coverage MATA_ANGGARAN_HILANG: 3 (target >= 20)
- coverage RAB_TOTAL_BEDA_NARASI: 6 (target >= 30)
- coverage RAB_TIDAK_TERJUMLAH: 3 (target >= 25)
- coverage HARGA_SATUAN_MELEBIHI_PLAFON: 3 (target >= 15)
- coverage KODE_AKUN_TIDAK_VALID: 3 (target >= 10)
- coverage GANTI_SATUAN: 3 (target >= 15)
- coverage INKONSISTENSI_VOLUME: 3 (target >= 15)
- coverage CACAT_TIPIS_DIGIT: 3 (target >= 15)
- coverage INKONSISTENSI_KURUN_WAKTU: 3 (target >= 10)
- REVISI multi-defect: 3 (6.7% dari REVISI)
- scan PII: bersih
- panjang teks (karakter): min 1158, median 1484, maks 1646
- near-duplicate >0.9: tidak ada
- sampling blind: 40 record -> out-dummy\samples\sampling-blind.csv
- kunci jawaban (jangan dibuka anotator): out-dummy\samples\sampling-kunci.csv
-   LOLOS=20, REVISI=20

## Kriteria selesai

- schema lolos: YA
- rasio dalam toleransi: YA
- tanpa near-duplicate: YA
- tanpa kebocoran split: YA
- tanpa PII: YA
- agreement manual (κ >= 0.8): DIUKUR TERPISAH lewat sampling-blind.csv