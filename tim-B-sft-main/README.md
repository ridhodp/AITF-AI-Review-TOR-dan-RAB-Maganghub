# AITF Workspace

```text
01-source-data → 02-ingestion → 03-retrieval → 04-llm → 05-backend → 06-docs
```

| Tahap | Owner | Isi |
|---|---|---|
| [01-source-data](01-source-data/README.md) | Extraction/Chunking | Checklist, TOR, RAB, acuan, template |
| [02-ingestion](02-ingestion/README.md) | Extraction/Chunking | Docling → chunks → E5 → Qdrant |
| [03-retrieval](03-retrieval/README.md) | Extraction/Chunking | Query dan Top-K evidence |
| [04-llm](04-llm/README.md) | Tim Radish | Evaluator, prompt, verifier, notebook |
| [05-backend](05-backend/README.md) | Tim Radish/integrasi | Backend dan kontrak service |
| [06-docs](06-docs/README.md) | Tim Radish | Workflow dan keputusan lintas tim |
| [archive](archive/README.md) | Retensi | Artefak lama; tidak untuk dihapus |

Repository private `ingestion-data-acuan` tetap menjadi sumber canonical kode ingestion dokumen acuan.
