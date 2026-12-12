# Query Substansi

## Fungsi query

Query mengarahkan retrieval. Query bukan evidence dan tidak diberikan sebagai jawaban ground truth.

```text
Query checklist ↔ chunk TOR → Top-K TOR
Query checklist ↔ chunk acuan → Top-K acuan
```

LLM baru membandingkan Top-K TOR/RAB dengan Top-K acuan.

## Query ground-truth yang tersedia

| ID | Query | Status awal |
|---|---|---|
| `C01-Q2` | Prioritas Nasional dan penjabarannya ke program, kegiatan, dan proyek K/L | `needs_review` karena RPJMN/RKP tidak diekstrak |
| `C02-Q2` | Belanja operasional rutin: gaji, tunjangan, langganan daya | `active_candidate` |
| `C03-Q2` | Layanan publik wajib yang disediakan berkelanjutan dan pendanaannya | `active_candidate` |
| `C04-Q3` | Pemeliharaan aset/sistem vital yang diwajibkan dan dipakai lintas instansi | `needs_agreement` untuk ID `Q3` |
| `C05-Q2` | Pengelolaan PNBP oleh kementerian/lembaga | `active_candidate` |
| `C06-Q2` | Kontrak tahun jamak dan kewajiban pekerjaan berjalan | `active_candidate` |
| `C07-Q2` | Dukungan manajemen dan pelayanan internal kementerian | `active_candidate` |
| `C08-Q2` | Pelaksanaan Inpres, Perpres, atau arahan Presiden | `active_candidate` |
| `C09-Q2` | Program/kegiatan prioritas Menteri | `active_candidate` |
| `C10-Q2` | Visi, misi, dan program prioritas Presiden | `needs_review` karena RPJMN tidak diekstrak |
| `C11-Q2` | Tujuan dan sasaran strategis kementerian lima tahunan | `active_candidate` dari Renstra Excel |
| `C12-Q2` | Pembatasan belanja yang tidak berdampak langsung pada kinerja | `active_candidate` |

## Pemisahan query

Setiap criterion sebaiknya memiliki:

```json
{
  "question": "Pertanyaan untuk reviewer dan LLM",
  "tor_query": "Fakta apa yang dicari di TOR",
  "reference_query_ids": ["C07-Q2"],
  "required_roles": ["TOR", "REFERENCE"]
}
```

Mapping `criterion_id → query_id` wajib disimpan dan disetujui. LLM tidak memilih query sendiri.

## Larangan leakage

Field evaluasi berikut tidak masuk input produksi LLM:

- `answer`;
- `klaim`;
- kutipan ground truth;
- `is_evidence`;
- Recall@K, Precision@K, MRR.
