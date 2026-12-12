# 04 — LLM

Owner: Tim Radish.

```text
Checklist + Top-K TOR + Top-K acuan + RAB/rule bila relevan
→ Qwen → structured result → strict verifier → candidate ROCAN
```

Scope Screening 1: `II.A.1`, `II.C.1`, `II.C.2`, dan Bagian IV penuh (`IV.A.1`, `IV.B.1`, `IV.C.1`). Screening 2 mengevaluasi 12 pertanyaan secara sequential per kelompok kategori.

## Jalankan test dan build notebook

```bash
PYTHONPATH=04-llm:04-llm/src python3 -m unittest discover -s 04-llm/tests -v
python3 04-llm/src/build_notebook_v2.py
```

Notebook aktif: `notebooks/AITF_End_to_End_Kaggle_v2.ipynb`.
