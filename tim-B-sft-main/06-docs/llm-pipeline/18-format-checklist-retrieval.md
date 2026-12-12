# Format input baru dari tim retrieval: checklist per butir (2026-11-17)

Tim retrieval sekarang mengirim **satu file per butir checklist per TOR** (`checklist_II.A.1.json`, `checklist_II.B.1.json`, `checklist_II.B.2.json`), menggantikan satu file per TOR berisi 12 query. Contoh pertama: TOR CAA.001 (STMM), di `01-source-data/checklist/`.

Adapter `04-llm/src/checklist_adapter.py` mengubah format baru ke format input v8.1. Prompt, verifier, dan `to_cases()`/`build_messages()` tidak berubah.

## 1. Struktur file

| | Sebelum (format v8, 1 file per TOR) | Sesudah (format checklist, 1 file per butir) |
|---|---|---|
| Kunci atas | `tor`, `judul`, `queries[]` | `tor`, `checklist{id, teks}`, `pengaturan`, `hasil_per_chunk_tor[]` |
| Per pertanyaan | `query_id`, `top_k[5]` {rank, section, jenis, skor, pages, text}, `acuan[]` | `query_id`, `query`, `section{judul, section_id, skor}` (satu bagian), `chunk_tor[]` {id, ukuran, text} |
| Acuan II.A.1 | Di level query: PKPN, SBPI PN 2027, direktif Presiden, Renstra | Di level chunk TOR: `top_k[3]` hasil reranker bge-reranker-v2-m3, plus `top_k_sebelum_rerank` |
| Penanda tabel | `jenis` = teks / tabel | Tidak ada. Adapter menebak dari pola baris `Kolom: isi;` |
| Pencarian | BM25 + SECTION_MAP (punya kita) | Hybrid e5-base + BM25 (RRF k=60), chunk 128 token, overlap 30 |
| ID query | `GEN-II.A.1`, `GEN-II.B.1-WHAT`, `GEN-II.B.2`, `KAT-K1..K4` | `II.A.1-klasifikasi`, `II.B.1-WHAT..HOW`, `II.B.2-RISIKO`. **K1-K4 belum ada** |

Pemetaan ID di adapter: `II.A.1-klasifikasi` → `GEN-II.A.1`, `II.B.1-{W}` → `GEN-II.B.1-{W}`, `II.B.2-RISIKO` → `GEN-II.B.2`.

## 2. Before/after input LLM (TOR CAA.001, prompt v8.1)

| Item | Sebelum: bagian TOR (jumlah evidence, token) | Sesudah: bagian TOR (jumlah evidence, token) |
|---|---|---|
| II.A.1 | Dasar Hukum, Gambaran Umum, Sampul + 4 acuan (5+4, 5.395) | Sampul saja + 3 potongan Renstra (1+3, 2.701) |
| WHAT | Sampul, Gambaran Umum, Ruang Lingkup (5, 1.636) | Gambaran Umum (4, 923) |
| WHY | Dasar Hukum, Gambaran Umum, Strategi (5, 1.560) | Gambaran Umum (4, 923) |
| WHO | Penerima Manfaat, Cost Benefit, Sampul, Dasar Hukum (5, 1.584) | Penerima Manfaat (1, 549) |
| WHEN | Strategi, **G. Timeline (tabel)**, Manajemen Risiko, Sampul (5, 1.593) | a) Metode Pelaksanaan (3, 703) |
| WHERE | Sampul, Gambaran Umum, Ruang Lingkup, Strategi, Biaya (5, 1.730) | a) Metode Pelaksanaan (3, 775) |
| HOW | Strategi, G. Timeline, Manajemen Risiko, Sampul (5, 1.570) | a) Metode Pelaksanaan (3, 680) |
| II.B.2 | Manajemen Risiko + 4 bagian lain (5, 2.008) | J. Manajemen Risiko, 2 baris tabel (2, 794) |

Input jadi 2-3 kali lebih pendek dan lebih fokus, tetapi **hanya satu bagian TOR per pertanyaan**.

## 3. Before/after output (guru Gemini 3.8 Flash, prompt v8.1, semua lolos verifier)

| Item | Sebelum | Sesudah | Penyebab |
|---|---|---|---|
| II.A.1 | NOT_PASS | NOT_PASS | Sama. Acuan sekarang hanya Renstra (tabel matriks berantakan), tanpa PKPN/PN/direktif |
| WHAT | PASS | **NOT_PASS** | RO "Peralatan dan Fasilitas ... 3 Paket" ada di Sampul, Sampul tidak terambil |
| WHY | PASS | PASS | |
| WHO | PASS | PASS | |
| WHEN | PASS | **NOT_PASS** | Tabel G. Timeline (Januari-Desember 2026) tidak terambil |
| WHERE | PASS | **NOT_PASS** | Lokasi STMM ada di Sampul/Ruang Lingkup, tidak terambil |
| HOW | PASS | PASS | |
| II.B.2 | PASS | PASS | |
| **II.B.1 (agregat 6/6)** | **PASS** | **NOT_PASS** | 3 unsur gagal karena retrieval, bukan karena TOR |

Kesimpulan: format baru bisa langsung dipakai LLM, tetapi untuk CAA.001 ada 3 NOT_PASS palsu. Penyebabnya di sisi retrieval, yaitu satu bagian per pertanyaan dan bagian yang dipilih salah untuk WHEN/WHERE/WHAT.

## 4. Format output LLM yang disejajarkan

Keluaran per butir mengikuti kunci file retrieval, supaya rantainya lurus: `checklist_X.json` (retrieval) → LLM → `hasil_X.json`.

```json
{"tor": "CAA.001", "checklist": {"id": "II.B.2"},
 "hasil": {"bukti": [{"evidence_id": "TOR1", "bagian": "J. Manajemen Risiko", "isi": "..."}],
           "reasoning": "...", "status": "PASS", "recommendation": "-"}}
```

II.B.1: `hasil` = {`status` (PASS hanya bila 6/6), `unsur` {WHAT..HOW: jawaban v8.1}}. Fungsi: `to_output()` di adapter.

## 5. Usulan ke tim retrieval

1. **II.B.1: beberapa bagian per unsur**, bukan satu. Minimal tambahkan Sampul untuk WHAT/WHERE, dan tabel jadwal (Timeline/Workplan/Kurun Waktu) untuk WHEN. Ini juga sejalan dengan pipeline v9 (pemetaan bagian + jendela ≤2.000 token).
2. **Kirim penanda tabel** (`jenis` atau `is_table`) per chunk.
3. **II.A.1: acuan dari semua dokumen** (PKPN, PN 2027, direktif Presiden/Menteri, Renstra), dan chunk TOR dari Dasar Hukum + Gambaran Umum, bukan hanya Sampul.
4. **File checklist untuk S2** (K1-K4 + acuan Kepmen) dengan format yang sama.

## 6. Dampak ke rencana v9 (`17-rencana-hermes-v9.md`)

- **D2 (input LLM)** dibuat dengan format checklist ini, bukan format `queries` lama. Untuk TOR sintetis, chunk per bagian bisa dibuat sendiri dari `sections` dokumen (meniru format checklist), sampai retrieval bisa menjalankan pipeline mereka pada TOR sintetis.
- **Pemetaan bagian II.B.1** sebagian sudah dilakukan retrieval (`section` per unsur). Tim LLM tetap menyimpan SECTION_MAP sebagai cadangan dan untuk usulan poin 5.1.
- D1 (TOR sintetis) tidak berubah.

## 7. File lain: `04-llm/data/kelompok_out.zip`

Dataset SFT tim LLM lain yang mengerjakan **butir Screening 1 sisanya** (kelengkapan I.*). Penyelarasan output ada di `19-kontrak-output-llm.md`. Isinya:
- Menilai kelengkapan dan kelogisan bagian TOR, butir I.M.1-3 (Latar Belakang, Dasar Hukum, Gambaran Umum), I.N.1 (Penerima Manfaat), I.O.1-3 (Strategi, Metode, Tahapan dan Waktu), I.P (Kurun Waktu), I.Q (Biaya), I.R (Manajemen Risiko).
- 778 TOR sumber (159 asli, sisanya sintetis grok/chatgpt/haiku/gemini). Split per TOR: 542/118/118. Baris: train 3.919, val 2.540, test 2.389. Median 914 token, maks 4.629.
- Format: `prompt` (system + user berisi satu bagian TOR) dan `completion` `{"I.N.1": {"logis": true/false, "alasan": "...", "saran": "..."}}`.

Kaitannya dengan kita: unsur I.N.1 ≈ WHO, I.O.3/I.P ≈ WHEN, I.O.2 ≈ HOW, I.R ≈ II.B.2. Formatnya juga sepadan: logis ↔ status, alasan ↔ reasoning, saran ↔ recommendation. Bedanya, mereka tidak punya `bukti` ber-ID sehingga tidak bisa dicek verifier kita. **Tidak dicampur ke data latih kita** sebelum Radis memutuskan. Bisa dipakai sebagai pembanding atau tambahan baris penilai setelah dikonversi.

## 8. Pembaruan dari tim retrieval (Drive, 2026-11-20 malam)

Folder Drive retrieval (id `1SirK15...`) berisi 17 TOR: CAA.001 (S1 + S2) dan 16 TOR asli baru (S1 saja), dibuat 20-11 pukul 21.00-22.53. Folder `*-trash` berisi versi lama.

| Hal | 17-11 | 20-11 |
|---|---|---|
| Embedding | e5-base, hybrid RRF | Qwen3-Embedding-0.6B, dense + BM25 berbobot (0,75/0,25), tanpa reranker |
| Query | Teks pertanyaan | Judul bagian TOR (Docling), satu bagian per query |
| Chunk TOR | 128 token | S1 200 token, S2 500 token, overlap 30 |
| II.A.1 | Chunk dari Sampul, acuan Renstra saja | Chunk dari Gambaran Umum (usulan 5.3 diikuti); filter acuan pkpn, pn, renstra, direktif_presiden; 5 acuan per chunk |
| II.B.1 | Satu bagian per unsur | Masih satu bagian per unsur. WHEN kini mengambil Timeline/Tahapan (CAA.001: G. Timeline). WHAT dan WHY sama-sama Gambaran Umum; WHERE dan HOW sama-sama Metode Pelaksanaan; Sampul tidak dipakai |
| S2 | Belum ada | **Ada** (CAA.001): `checklist_K1..K3.json`, query per jenis bagian (`K1-DASAR_HUKUM`, `K1-LATAR_BELAKANG`, `K2-KURUN_WAKTU`, `K3-RINCIAN_OUTPUT`, ...), 10 acuan per chunk dari kategori yang difilter. K4 tidak ada (fallback) |
| Penanda tabel | Tidak ada | Masih tidak ada |
| `tor` | Kode TOR | Nama file (panjang), kecuali CAA.001 |

Masalah untuk tim LLM:
1. **Query unsur hilang** bila bagian tidak ditemukan: mis. FAE.001 tanpa WHAT/WHY/WHO dan tanpa file II.A.1, 009 tanpa WHAT/WHY, BAH-102 dan PEF tanpa WHERE/HOW, PFA/SCA.012/SCA.017 tanpa WHEN. Empat file II.B.2 kosong (`hasil_per_chunk_tor: []`). Perlu kesepakatan: query hilang = "bagian tidak ada" (LLM menilai dengan fallback/NOT_PASS), bukan error.
2. **Acuan II.A.1 terlalu banyak**: 5 acuan per chunk tanpa batas total; TOR 011 punya 73 acuan unik (±10 ribu kata), 71 di antaranya Renstra. Adapter perlu menyaring (mis. Top-3 unik menurut skor, minimal satu per kategori) agar muat batas 1.200 token acuan (dok. 21).
3. **Adapter S2**: `checklist_adapter.py` sudah membaca file S1 baru tanpa error, tetapi query S2 (`K1-*`) belum dipetakan ke `KAT-K1`; chunk dan acuan beberapa query satu kategori harus digabung.
4. Usulan 5.1 (beberapa bagian per unsur, Sampul untuk WHAT/WHERE) dan 5.2 (penanda tabel) belum diikuti.

## 9. Adapter v2 (2026-11-21) untuk format retrieval terbaru

Unggahan terbaru (20-11, 23.04-23.28) memakai **chunk 2.000 token, overlap 100**: satu chunk kira-kira satu bab utuh, sehingga satu query umumnya 1 chunk (median ±540 token untuk II.B.1, ±1.280 untuk II.A.1, maks ±2.300). Ada 19 TOR; 16 TOR punya lebih dari satu run.

`04-llm/src/checklist_adapter.py` ditulis ulang. Tim retrieval tidak perlu mengubah apa pun; adapter yang menyesuaikan.

| Langkah | Aturan |
|---|---|
| Pilih file | Run terbaru per TOR dan per screening (`screening1_<waktu>`, `screening2_<waktu>`); folder `*-trash` dilewati (`latest_runs`) |
| Kode TOR | Diambil dari nama file (mis. `059.GB.4495.SCA.012`, `7437.BAH.U00`, `AAG-001`); nama lengkap tetap di `tor_nama` |
| Query S1 | `II.A.1-klasifikasi` → GEN-II.A.1, `II.B.1-WHAT` → GEN-II.B.1-WHAT, `II.B.2-RISIKO` → GEN-II.B.2 |
| Query S2 | `K1-DASAR_HUKUM`, `K1-LATAR_BELAKANG`, ... digabung ke KAT-K1 (chunk unik, acuan unik). KAT-K4 dibuat dari gabungan chunk K1-K3 dengan acuan definisi Kepmen K4 |
| Unsur hilang | Diisi dari unsur saudara (WHAT/WHY ↔ II.A.1 Gambaran Umum, WHERE ↔ HOW), status `DARI_<item>`. Bila tetap kosong: status `TIDAK_DITEMUKAN`, LLM menerima "(Retrieval tidak menemukan bagian TOR untuk kriteria ini.)" dan menilai NOT_PASS dengan rekomendasi |
| Acuan | Unik per id, urut skor, bergiliran antardokumen, sampai 1.200 token (II.A.1) atau 1.000 token (S2). Pada 19 TOR: 4-7 acuan dari 1-3 dokumen (sebelumnya 21-73) |
| Halaman acuan | `halaman` (angka atau daftar) ditulis "213" atau "212-213" dan ikut ke evidence: atribut `halaman=` di tag dan baris `Bagian:`/`Halaman:` di isi |
| Penanda tabel | Ditebak dari pola baris `Kolom: nilai;` (retrieval belum mengirim `jenis`) |

Hasil pada 19 TOR (run terbaru): 156 pertanyaan; 21 berstatus `TIDAK_DITEMUKAN` (2 TOR tanpa file II.A.1, 5 II.B.2 kosong, sisanya unsur 5W+1H). Prompt terpanjang ±3.800 token. Dengan B 2.000, 147 pertanyaan 1 jendela dan 9 pertanyaan 2 jendela; dengan B ≥ 4.000 semuanya 1 jendela.

**Prompt v8.2** (`ablation_core.py`, `PROMPT_VERSI`): v8.1 + aturan acuan. S1: bila acuan dipakai, reasoning menyebut dokumen, bagian, dan halaman acuan (mis. "Renstra Komdigi 2025-2029, Matriks Kinerja, hlm. 5"); bukti dari acuan memakai `REF` dengan bagian "nama dokumen, bagian, hlm. N". S2: halaman acuan disebut di reasoning saja (bukti S2 tetap hanya dari TOR).

**Kontrak output** (dok. 19): tiap bukti mendapat `sumber` = "TOR" atau "acuan", sehingga frontend bisa menampilkan rujukan halaman dokumen acuan terpisah dari kutipan TOR.

Tes: `04-llm/src/test_checklist_adapter.py` (data buatan: run terbaru, kode TOR, unsur hilang, acuan dan halaman, gabung S2 dan K4).
