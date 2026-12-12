# 02 — Ingestion

Owner: Tim Extraction/Chunking. Implementasi canonical berada di repository private `ingestion-data-acuan`.

```text
PDF acuan → POST /v1/ingest → Docling hierarchical chunk
→ chunks.jsonl + metadata.json → multilingual-e5-small
→ Qdrant reference_documents
```

Status: ingestion PDF, chunk normalization, embedding, Qdrant indexing, dan API job tersedia. Excel, corpus TOR, PostgreSQL, version registry, dan retrieval endpoint belum terbukti terintegrasi.
