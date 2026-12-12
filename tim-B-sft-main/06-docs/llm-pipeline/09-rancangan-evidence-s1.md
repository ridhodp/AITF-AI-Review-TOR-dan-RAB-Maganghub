# Rancangan Evidence dan Fixed Input Screening 1

Status: `PROPOSED`, belum diuji pada data. Dibuat: 2026-11-05.

Dokumen ini mencatat rancangan setelah Workshop 2, panduan lokasi bukti II.B, dan
`nilai_llm_semua.xlsx`. Bila berbeda, dokumen ini menggantikan rancangan evidence pada
`07-pipeline-end-to-end.md` sampai rancangan disepakati dan dokumen itu diperbarui.

## 1. Alur

```text
Training
Sumber → Adapter → Fixed input → Validasi → Presidio → Rakit prompt + checklist
→ Claude → Verifier + cek manusia → Dataset SFT → LoRA → Evaluasi → Adapter LoRA

Deploy
Sumber → Adapter → Fixed input → Validasi → Presidio → Rakit prompt + checklist
→ Qwen + LoRA → Verifier → Output kandidat → Backend → ROCAN
```

Bagian dari adapter sampai rakit prompt harus sama di training dan deploy. Presidio saat
deploy tetap dipasang sampai evaluasi membandingkan hasil dengan dan tanpa Presidio.

## 2. Jalur evidence per query

| Query | Jalur | Bukti | Role wajib untuk PASS/NOT_PASS |
|---|---|---|---|
| `GEN-II.A.1` | Pasangan TOR-acuan | Pasangan terpilih per kelompok acuan | TOR, REFERENCE bila ada pasangan |
| `GEN-II.B.1` | Bagian TOR | Bagian sesuai peta 5W+1H | TOR |
| `GEN-II.B.2` | Bagian TOR | Bab Manajemen Risiko | TOR |

Screening 1 hanya memakai Bagian II. `GEN-IV.*` tidak dikerjakan, dan Screening 2 hanya memakai
TOR dan acuan (arahan Tim LLM, 2026-11-05). RAB dan hasil rule tidak masuk input LLM.

### `GEN-II.A.1`

```text
Query dari TOR → Kandidat per kelompok → LLM pemilih pasangan → LLM penilai checklist
```

- Kelompok acuan: RKP, Renstra, PKPN, Direktif, SBPI.
- RPJMN tidak dipakai. Teks query masih perlu diperbarui.
- LLM pemilih dan LLM penilai adalah dua langkah terpisah dengan log masing-masing.
- Kelompok tanpa pasangan terkait tetap dicatat, tidak dihilangkan diam-diam.

### `GEN-II.B.1`

| Unsur | Bagian TOR |
|---|---|
| What, why | Latar Belakang (Gambaran Umum) |
| Who | Penerima Manfaat |
| When | Strategi Pencapaian Keluaran (Tahapan dan Waktu Pelaksanaan), Kurun Waktu Pencapaian Keluaran |
| Where | Strategi Pencapaian Keluaran (Metode Pelaksanaan) |
| How | Strategi Pencapaian Keluaran (Metode Pelaksanaan, Tahapan dan Waktu Pelaksanaan) |

RO tanpa lokasi fisik, misalnya penyusunan kebijakan atau sebagian dukungan manajemen, tidak
otomatis `NOT_PASS` hanya karena unsur `where` tidak ada.

### `GEN-II.B.2`

Bukti diambil dari Bab Manajemen Risiko di TOR. Ketentuannya belum diatur pada PMK 41/2026,
jadi acuan tidak wajib dikutip.

### Bagian TOR yang tidak ditemukan

Pembedaan berikut wajib ada supaya masalah ekstraksi tidak menjadi `NOT_PASS` palsu:

| Kondisi | Hasil awal |
|---|---|
| Bagian ditemukan | Dinilai LLM |
| Ekstraksi dokumen utuh berhasil dan bagian memang tidak ada | Bagian TOR lain dikirim sebagai evidence, lalu dinilai LLM |
| Ekstraksi gagal atau kualitasnya tidak cukup | `technical_status: INPUT_INSUFFICIENT`, `status: null`, tanpa fallback otomatis |

## 3. Fixed input `aitf.llm-input.v2`

Satu berkas mewakili satu review. Checklist ditambahkan saat merakit prompt.

```json
{
  "schema_version": "aitf.llm-input.v2",
  "review_id": "REV-001",
  "tor_sections": [
    {
      "section_id": "TOR-S01",
      "canonical_section": "manajemen_risiko",
      "title": "Manajemen Risiko",
      "pages": [4],
      "text": "..."
    }
  ],
  "reference_pairs": [
    {
      "pair_id": "P1",
      "reference_group": "Renstra",
      "decision": "terkait",
      "level": "kuat",
      "rank": 1,
      "score": 0.53,
      "tor_section_id": "TOR-S01",
      "tor_text": "...",
      "reference": {
        "chunk_id": "renstra-lamp-0211",
        "document": "renstra_narasi",
        "path": "...",
        "pages": [105],
        "authority": "final",
        "text": "..."
      }
    }
  ],
  "metadata": {
    "extraction_status": "ok",
    "retrieval_version": "..."
  }
}
```

Skema final dan contoh terbaru ada di `04-llm/contracts/schemas/llm-input.v2.schema.json` dan
`04-llm/contracts/examples/llm-input-v2.json`. Bila contoh di atas berbeda, file skema yang berlaku.
Adapter menyesuaikan output tiap tim ke skema ini.

### Kontrak per screening

`aitf.llm-input.v2` adalah data per review setelah adapter. Dari situ dibuat satu input per query:
`screening1-input.v1` dan `screening2-input.v1`. Hasilnya `screening1-result.v1` dan
`screening2-result.v1`. Skemanya ada di `04-llm/contracts/schemas/`.

| Query | Bukti wajib dikutip | Bukti pendukung | RAB |
|---|---|---|---|
| `GEN-II.A.1` | TOR, acuan bila ada pasangan | - | Tidak |
| `GEN-II.B.1` | TOR | - | Tidak |
| `GEN-II.B.2` | TOR | - | Tidak |
| `KAT-K1` sampai `KAT-K3` | TOR | Acuan | Tidak |

Status substantif S1: `PASS` atau `NOT_PASS`. S2: `MATCH` atau `NOT_MATCH`. Kegagalan teknis dan
bukti tidak cukup dicatat di `technical_status` dengan `status: null`, bukan menjadi status substantif.

S2 berurutan K1, K2, K3 dan berhenti saat `MATCH`. K4 hanya bila K1 sampai K3 semuanya `NOT_MATCH`.
Bila ada kegagalan teknis sebelum `MATCH`, `recommended_category` bernilai `null`.

### Presidio

| Disamarkan | Tidak disamarkan |
|---|---|
| `tor_sections[].text` | ID, skor, peringkat, halaman |
| `reference_pairs[].tor_text` | Nomor peraturan dan angka |

Teks acuan tidak disamarkan kecuali uji sampel menemukan data pribadi. Satu orang mendapat
placeholder yang sama dalam satu review. Verifier mengecek kutipan pada teks tersamar.

## 4. Golden set

- `nilai_llm_semua.xlsx` menjadi kandidat golden set II.A setelah `cek_manusia` diisi.
- Prioritas cek: Renstra, baris `ragu`, dan baris dengan kolom `masalah`.
- Label II.B perlu dibuat terpisah oleh manusia.
- Golden set tidak ikut training.

## 5. Yang perlu dikonfirmasi

| Item | Pihak |
|---|---|
| Contoh output retrieval dan pemilik langkah LLM pemilih pasangan | Tim Top-K / retrieval |
| Status Bagian IV dan pemeriksaan TOR-RAB: dibatalkan, dipindah, atau ditunda | Pemilik produk |
| Format dataset per kriteria atau per TOR | Pemilik contoh Workshop 2 |
| Teks query `GEN-II.A.1` tanpa RPJMN dan kelompok acuannya | Biro / pemilik checklist |
| Model dasar: `Qwen2.5-3B-Instruct` atau `qwen3-8k` | Tim LLM |
| Pengiriman teks tersamar ke Claude | Pemilik data |

## 6. Smoke test berikutnya

1. Pencarian bagian TOR berhasil pada beberapa format TOR.
2. Adapter menghasilkan fixed input yang lolos validasi.
3. Presidio tidak mengubah angka, nomor peraturan, dan ID.
4. Kutipan dari teks tersamar lolos verifier.
5. Prompt tiap query tetap di bawah batas memori GPU.
