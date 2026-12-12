# 03 — Retrieval

Owner: Tim Extraction/Chunking.

Input: query checklist. Output target: Top-K TOR dan Top-K dokumen acuan dengan lineage.

```text
query → similarity search → rank/score → Top-K → handoff LLM
```

Ground truth hanya untuk evaluasi Recall@K/Precision@K/MRR. Field jawaban, klaim, dan `is_evidence` dilarang masuk prompt produksi.
