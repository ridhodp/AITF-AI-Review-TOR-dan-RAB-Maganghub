#!/usr/bin/env python3
"""Gabung dataset v1 (200 TOR) dengan 200 TOR sintetis v2 menjadi dataset/v2/tor_screening.v2.jsonl, lalu validasi."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
V2 = DATA / "v2"
sys.path.insert(0, str(DATA.parent / "04-llm" / "src"))
import tor_experiment as te  # noqa: E402

PII = [("NIP", re.compile(r"(?<!\d)\d{18}(?!\d)")), ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
       ("PHONE", re.compile(r"(?<!\d)(?:\+62|62|0)8\d{8,11}(?!\d)")), ("FAKE_NAME", re.compile(r"Fiktif|fiktif@"))]
MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember")
ITEMS = (*te.S1_QUESTIONS, *te.S2_ITEMS)


def jsonl(path):
    return [json.loads(l) for l in Path(path).open(encoding="utf-8")]


def main():
    inputs = {r["id"]: r for r in jsonl(V2 / "inputs.jsonl")}
    answers = {r["id"]: r for r in jsonl(V2 / "teacher_raw.jsonl") if r["answer"]}
    meta = {m["document_id"]: m for m in jsonl(V2 / "synthetic_meta.jsonl")}
    new, conflicts, missing = [], [], []
    for rid, row in inputs.items():
        ans = answers.get(rid)
        if not ans:
            missing.append(rid)
            continue
        status = ans["answer"]["status"]
        for t in meta[row["document_id"]]["targets"]:
            if t["item"] != row["item"]:
                continue
            if t["scenario"] == "broken_table":
                text, evidence = json.dumps(ans["answer"], ensure_ascii=False), " ".join(e["text"] for e in row["evidence"])
                if any(m in text and m not in evidence for m in MONTHS):
                    conflicts.append({"id": rid, "scenario": t["scenario"], "expected": t["expected"], "teacher": status,
                                      "reason": "bulan di jawaban tidak ada di evidence"})
            elif t["expected"] != status:
                conflicts.append({"id": rid, "scenario": t["scenario"], "expected": t["expected"], "teacher": status,
                                  "reason": ans["answer"].get("reason")})
        new.append({"id": rid, "document_id": row["document_id"], "base_doc_id": row["base_doc_id"], "split": "train",
                    "screening": row["screening"], "item": row["item"], "label": status, "synthetic": True,
                    "scenario": row["scenario"], "source_doc_id": row["source_doc_id"],
                    "evidence_status": row["evidence_status"], "teacher_model": ans["model"],
                    "messages": row["messages"] + [{"role": "assistant", "content": json.dumps(ans["answer"], ensure_ascii=False)}]})
    old = jsonl(DATA / "tor_screening.v1.jsonl")
    rows = sorted(old + new, key=lambda r: r["id"])
    with (V2 / "tor_screening.v2.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    for part in ("train", "val", "test"):
        with (V2 / f"{part}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                if r["split"] == part:
                    f.write(json.dumps({"messages": r["messages"]}, ensure_ascii=False) + "\n")
    (V2 / "teacher_conflicts.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in conflicts))

    all_inputs = {**{r["id"]: r for r in jsonl(DATA / "inputs.jsonl")}, **inputs}
    errors, per_doc, base_split = [], defaultdict(set), defaultdict(set)
    train_real = {r["base_doc_id"].split("#")[0] for r in old if r["split"] == "train" and not r["synthetic"]}
    held_out = {r["base_doc_id"].split("#")[0] for r in old if r["split"] != "train"}
    errors += [("DUPLICATE_ID", i) for i, n in Counter(r["id"] for r in rows).items() if n > 1]
    for r in rows:
        per_doc[r["document_id"]].add(r["item"])
        msgs, evidence = r["messages"], all_inputs[r["id"]]["evidence"]
        question = re.search(r"KRITERIA [^:]+: (.*)", msgs[1]["content"]).group(1)
        if te.build_messages(r["document_id"], r["item"], question, evidence) != msgs[:2]:
            errors.append(("PROMPT_NOT_FROM_BUILD_MESSAGES", r["id"]))
        answer = te.parse_json(msgs[2]["content"])
        if te.verify(r["item"], answer, evidence):
            errors.append(("VERIFY_FAILED", r["id"]))
        if not answer or answer.get("status") != r["label"] or r["label"] not in te.CLASSES[r["screening"]]:
            errors.append(("LABEL", r["id"]))
        text = "\n".join(m["content"] for m in msgs)
        errors += [(f"PII_{name}", r["id"]) for name, pat in PII if pat.search(text)]
        if r["synthetic"] and r["split"] != "train":
            errors.append(("SYNTHETIC_OUTSIDE_TRAIN", r["id"]))
        if r["synthetic"] and r["base_doc_id"].split("#")[0] in held_out:
            errors.append(("BASE_LEAK", r["id"]))
    errors += [("ITEMS_INCOMPLETE", d) for d, items in per_doc.items() if items != set(ITEMS)]
    if len(rows) != 4400 or len(per_doc) != 400:
        errors.append(("SIZE", (len(rows), len(per_doc))))
    labels = {p: {i: dict(Counter(r["label"] for r in rows if r["split"] == p and r["item"] == i)) for i in ITEMS}
              for p in ("train", "val", "test")}
    low = [f"{i}:{k}:{v / sum(c.values()):.0%}" for i, c in labels["train"].items() for k, v in c.items() if v / sum(c.values()) < 0.3]
    stats = {"rows": len(rows), "documents": len(per_doc), "new_rows": len(new), "missing": len(missing),
             "split_rows": dict(Counter(r["split"] for r in rows)),
             "split_docs": {p: len({r["document_id"] for r in rows if r["split"] == p}) for p in ("train", "val", "test")},
             "synthetic_docs": len({r["document_id"] for r in rows if r["synthetic"]}),
             "evidence_status_new": dict(Counter(r["evidence_status"] for r in new)),
             "teacher_models_new": dict(Counter(r["teacher_model"] for r in new)),
             "conflicts": len(conflicts), "conflicts_by_scenario": dict(Counter((c["scenario"]) for c in conflicts)),
             "labels": labels, "train_minority_below_30pct": low,
             "validation_errors": dict(Counter(c for c, _ in errors))}
    (V2 / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in stats.items() if k != "labels"}, ensure_ascii=False, indent=1))
    print(json.dumps(labels["train"], ensure_ascii=False))
    for c, rid in errors[:20]:
        print(" ", c, rid)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
