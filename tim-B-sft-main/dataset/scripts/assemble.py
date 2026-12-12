#!/usr/bin/env python3
"""Langkah 8: gabung input + jawaban guru menjadi tor_screening.v1.jsonl, konflik skenario, dan stats.json."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
# Pertanyaan yang dipengaruhi tiap skenario dan label yang diharapkan.
SCENARIO_ITEM = {
    "section_removed": {"Manajemen Risiko": "GEN-II.B.2", "Timeline": "GEN-II.B.1-WHEN",
                        "Penerima Manfaat": "GEN-II.B.1-WHO"},
    "weakened_content": "GEN-II.B.1-WHO", "evidence_elsewhere": "GEN-II.B.1-WHO",
    "no_physical_location": "GEN-II.B.1-WHERE",
    "k1_positive": "KAT-K1", "k1_negative": "KAT-K1", "k2_positive": "KAT-K2", "k2_negative": "KAT-K2",
    "k3_positive": "KAT-K3", "k3_negative": "KAT-K3",
}
MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember")


def expected(meta, item):
    target = SCENARIO_ITEM.get(meta["scenario"])
    if isinstance(target, dict):
        target = target.get(meta["aspect"])
    return meta["expected"] if target == item else None


def main():
    inputs = {r["id"]: r for r in map(json.loads, (DATA / "inputs.jsonl").open(encoding="utf-8"))}
    answers = {r["id"]: r for r in map(json.loads, (DATA / "teacher_raw.jsonl").open(encoding="utf-8")) if r["answer"]}
    meta = {m["document_id"]: m for m in map(json.loads, (DATA / "synthetic_meta.jsonl").read_text().splitlines())}
    rows, conflicts, missing = [], [], []
    for rid, row in inputs.items():
        ans = answers.get(rid)
        if not ans:
            missing.append(rid)
            continue
        status = ans["answer"]["status"]
        m = meta.get(row["document_id"])
        if m:
            want = expected(m, row["item"])
            if want and want != status:
                conflicts.append({"id": rid, "scenario": m["scenario"], "expected": want, "teacher": status,
                                  "reason": ans["answer"].get("reason")})
            if m["scenario"] == "broken_table" and row["item"].endswith("WHEN"):
                quotes = json.dumps(ans["answer"], ensure_ascii=False)
                evidence = " ".join(e["text"] for e in row["evidence"])
                if any(mo in quotes and mo not in evidence for mo in MONTHS):
                    conflicts.append({"id": rid, "scenario": "broken_table", "expected": "tanpa bulan karangan",
                                      "teacher": status, "reason": "bulan di jawaban tidak ada di evidence"})
        rows.append({"id": rid, "document_id": row["document_id"], "base_doc_id": row["base_doc_id"],
                     "split": row["split"], "screening": row["screening"], "item": row["item"],
                     "label": status, "synthetic": row["synthetic"], "scenario": row["scenario"],
                     "source_doc_id": row["source_doc_id"], "evidence_status": row["evidence_status"],
                     "teacher_model": ans["model"],
                     "messages": row["messages"] + [{"role": "assistant",
                                                     "content": json.dumps(ans["answer"], ensure_ascii=False)}]})
    rows.sort(key=lambda r: r["id"])
    with (DATA / "tor_screening.v1.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    for part in ("train", "val", "test"):
        with (DATA / f"{part}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                if r["split"] == part:
                    f.write(json.dumps({"messages": r["messages"]}, ensure_ascii=False) + "\n")
    (DATA / "teacher_conflicts.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in conflicts))
    labels = {p: {i: dict(Counter(r["label"] for r in rows if r["split"] == p and r["item"] == i))
                  for i in sorted({r["item"] for r in rows})} for p in ("train", "val", "test")}
    low = [f"{i}:{k}" for i, c in labels["train"].items() for k, v in c.items() if v / sum(c.values()) < 0.3]
    stats = {"rows": len(rows), "missing": len(missing), "documents": len({r["document_id"] for r in rows}),
             "split_rows": dict(Counter(r["split"] for r in rows)),
             "split_docs": {p: len({r["document_id"] for r in rows if r["split"] == p}) for p in ("train", "val", "test")},
             "synthetic_docs": len({r["document_id"] for r in rows if r["synthetic"]}),
             "scenarios": dict(Counter(m["scenario"] for m in meta.values())),
             "evidence_status": dict(Counter(r["evidence_status"] for r in rows)),
             "teacher_models": dict(Counter(r["teacher_model"] for r in rows)),
             "conflicts": len(conflicts), "labels": labels, "train_minority_below_30pct": low,
             "val_docs": sorted({r["document_id"] for r in rows if r["split"] == "val"}),
             "test_docs": sorted({r["document_id"] for r in rows if r["split"] == "test"})}
    (DATA / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: stats[k] for k in ("rows", "missing", "split_rows", "conflicts", "teacher_models",
                                            "train_minority_below_30pct")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
