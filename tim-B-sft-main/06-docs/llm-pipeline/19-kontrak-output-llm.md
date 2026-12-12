# Kontrak output LLM untuk backend dan frontend (usulan, 2026-11-17)

Status: **usulan Tim LLM (Radis), belum disepakati** dengan tim LLM lain, backend, dan frontend.

## 1. Pembagian butir Screening 1

| Tim | Butir (kode Excel resmi) | Isi |
|---|---|---|
| Tim LLM lain (`kelompok_out`) | I.M.1-3, I.N.1, I.O.1-3, I.P.1, I.Q.1, I.R.1 | Kelengkapan dan kelogisan bagian TOR |
| **Tim LLM kita** | S1: **II.A.1, II.B.1 (5W+1H), II.B.2 (manajemen risiko)** | Kualitas program |
| **Tim LLM kita** | S2: **K1-K4** (berurutan sampai MATCH pertama) | Kategori RO |
| Belum ada pemilik | I.A-I.L (identitas sampul), I.S-I.T (penanggung jawab, NIP), II.B.1-4 Excel (kerangka logis, SMART), III, IV (RAB) | Perlu dipastikan di rapat |

## 2. Yang tidak sejalan sekarang (before)

| Hal | Tim kita | Tim lain | Excel resmi |
|---|---|---|---|
| Kode kelengkapan | - | `I.P`, `I.Q`, `I.R` | `I.P.1`, `I.Q.1`, `I.R.1` |
| Nilai | `status`: PASS / NOT_PASS (S2: MATCH / NOT_MATCH) | `logis`: true / false | lolos / tidak |
| Penjelasan | `reasoning` | `alasan` (dengan kutipan '...') | - |
| Saran | `recommendation` ("-" bila lolos) | `saran` ("" bila lolos) | contoh feedback |
| Bukti | `bukti` [{evidence_id, bagian, isi}], dicek verifier | tidak ada; kutipan diselipkan di `alasan` | - |
| Butir induk | II.B.1 = 6 unsur, agregat 6/6 di luar model | I.M.1 dan I.O.1 dinilai model dalam satu panggilan | - |
| Satuan panggilan | 1 butir/unsur per panggilan | 1 kelompok bagian (1-3 butir) per panggilan | - |

Kalau backend menerima keduanya apa adanya, frontend harus memahami dua format, dua sistem kode, dan dua cara menulis bukti.

## 3. Pilihan

| | A. Normalizer setelah model (**rekomendasi**) | B. Semua model menjawab format yang sama |
|---|---|---|
| Cara | Tiap tim tetap melatih dengan formatnya sendiri. Lapisan kecil `output_contract.py` mengubah jawaban ke kontrak | Kedua tim menulis ulang data latih dan melatih ulang |
| Biaya | Kecil, tidak perlu melatih ulang | Besar, data `kelompok_out` dan `sft_v9` diubah |
| Risiko | Normalizer harus diperbarui bila format model berubah | Format seragam sejak awal |
| Verifier bukti | Tetap jalan untuk tim kita | Bisa dipakai kedua tim, tetapi tim lain butuh `bukti` ber-ID |

Rekomendasi A. Yang dibutuhkan backend dan frontend adalah satu kontrak. Format internal model boleh berbeda.

## 4. Kontrak per butir (after)

```json
{
  "kode": "II.B.1",
  "nama": "Rincian Output dalam aspek 5W+1H",
  "lolos": false,
  "alasan": "Unsur belum terpenuhi: WHAT, WHEN, WHERE.",
  "saran": "Tambahkan kurun waktu pencapaian keluaran ...",
  "bukti": [],
  "sub": [
    {"kode": "II.B.1-WHY", "nama": "WHY", "lolos": true,
     "alasan": "Gambaran Umum memuat alasan kebutuhan RO ...", "saran": "",
     "bukti": [{"bagian": "2. Gambaran Umum", "kutipan": "Kebutuhan talenta digital ..."}], "sub": []}
  ]
}
```

| Field | Tipe | Aturan |
|---|---|---|
| `kode` | string | Kode butir (tim kita: II.A.1, II.B.1, II.B.2). Sub-unsur: `II.B.1-WHAT`; anak kelengkapan: `I.M.2` di dalam `sub` milik `I.M.1` |
| `nama` | string | Nama butir untuk ditampilkan |
| `lolos` | bool | PASS / logis true → true |
| `alasan` | string | 1-3 kalimat |
| `saran` | string | "" bila lolos |
| `bukti` | list {bagian, kutipan} | Tim kita: dari `bukti`. Tim lain: kutipan '...' yang diambil dari `alasan` |
| `sub` | list butir | II.B.1 → 6 unsur; I.M.1 → I.M.2, I.M.3; I.O.1 → I.O.2, I.O.3 |

## 5. Kontrak per TOR

```json
{
  "tor_id": "CAA.001",
  "screening_1": {
    "kelengkapan": [ "butir I.M.1, I.N.1, I.O.1, I.P.1, I.Q.1, I.R.1 ..." ],
    "kualitas":    [ "butir II.A.1, II.B.1, II.B.2" ],
    "lolos": false
  },
  "screening_2": "satu butir S2, lihat 5.1"
}
```

Butir diurutkan menurut kode, sehingga frontend menampilkan urutan yang sama dengan Excel.

### 5.1 Screening 2 (revisi 2026-11-19)

Arahan Radis: output S1 dan S2 boleh berbeda, tetapi sedikit saja. Karena itu S2 memakai **bentuk butir yang sama dengan S1**, dengan satu field tambahan `kategori`. Langkah K1-K4 yang dijalankan masuk ke `sub`, sama seperti 6 unsur II.B.1. Frontend bisa memakai komponen tampilan butir yang sama untuk S1 dan S2.

```json
{
  "kode": "KAT", "nama": "Kategori Rincian Output",
  "kategori": "K3",
  "lolos": true,
  "alasan": "RO terkait Renstra namun bukan K1/K2.", "saran": "",
  "bukti": [{"bagian": "2. Gambaran Umum", "kutipan": "..."}],
  "sub": [
    {"kode": "KAT-K1", "nama": "K1 RO Wajib", "lolos": false, "alasan": "...", "saran": "", "bukti": [], "sub": []},
    {"kode": "KAT-K2", "nama": "K2 RO Prioritas Strategis", "lolos": false, "...": "..."},
    {"kode": "KAT-K3", "nama": "K3 RO Strategis/Diskresioner", "lolos": true, "...": "..."}
  ]
}
```

| Hal | Butir S1 | Butir S2 |
|---|---|---|
| Kunci | kode, nama, lolos, alasan, saran, bukti, sub | sama, **+ `kategori`** |
| `lolos` | Kriteria terpenuhi | Ada kategori yang MATCH |
| `alasan`, `bukti` | Dari jawaban butir | Dari langkah K yang MATCH |
| `sub` | II.B.1: 6 unsur; I.M.1/I.O.1: anak | Langkah K1..Kn sampai MATCH pertama |
| Semua NOT_MATCH | - | `kategori: null`, `lolos: false`, alasan "perlu dicek reviewer" (sementara; aturan final masih keputusan dok. 20 §8 no. 4) |

Fungsi: `dari_v8_kategori()` di `output_contract.py`. Diuji pada jawaban guru CAA.001 (K1-K4 semua NOT_MATCH, jadi `kategori: null`) dan satu kasus buatan MATCH di K3.

## 6. Uji

`04-llm/src/output_contract.py`:
- `dari_v8()` dan `dari_v8_5w1h()` untuk jawaban tim kita.
- `dari_v8_kategori()` untuk jawaban S2 K1-K4.
- `dari_logis()` untuk jawaban tim lain.
- `dokumen()` untuk menggabungkan per TOR.

Dicoba pada jawaban guru CAA.001 (II.A.1, 6 unsur 5W+1H, II.B.2) dan satu contoh tiap kelompok dari `kelompok_out/train.jsonl`. Semua berubah ke kontrak tanpa error:
- kelengkapan: I.M.1 (sub I.M.2, I.M.3), I.N.1, I.O.1 (sub I.O.2, I.O.3), I.P.1, I.Q.1, I.R.1
- kualitas: II.A.1, II.B.1 (6 sub), II.B.2

## 7. Keputusan yang perlu disepakati

1. Kode tim kita tetap II.A.1, II.B.1, II.B.2 (sama dengan retrieval). Kode tim lain I.P/I.Q/I.R dinormalisasi ke I.P.1/I.Q.1/I.R.1.
2. Pilihan A (normalizer) atau B (format model seragam).
3. Siapa pemilik butir I.A-I.L, I.S-I.T, II.B.1-4 Excel, III, dan IV.
4. ~~Bentuk Screening 2 untuk frontend~~ Diputuskan 2026-11-19: bentuk butir S1 + `kategori`, langkah K di `sub` (5.1). Yang masih terbuka: aturan bila K1-K4 semua NOT_MATCH.
5. Apakah backend perlu `skor`/keyakinan, `model`, dan `versi_prompt` per butir untuk audit.

## 8. Revisi 2026-11-21: sumber bukti dan halaman acuan

Tiap bukti mendapat `sumber`: `"TOR"` (kutipan dari TOR) atau `"acuan"` (dokumen acuan hasil retrieval, mis. Renstra, PKPN). Untuk acuan, `bagian` berisi "nama dokumen, bagian, hlm. N", dan `alasan` menyebut halaman acuan yang dirujuk (prompt v8.2).

```json
"bukti": [
  {"sumber": "TOR", "bagian": "2. Gambaran Umum", "kutipan": "Program DTS mendukung peningkatan talenta digital ..."},
  {"sumber": "acuan", "bagian": "Renstra Komdigi 2025-2029, N. Digital Talent Scholarship, hlm. 17", "kutipan": "Sasaran: meningkatnya jumlah talenta digital ..."}
]
```
Bukti tim lain (`dari_logis`) selalu `sumber: "TOR"`.
