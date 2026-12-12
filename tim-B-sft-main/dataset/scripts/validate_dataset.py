#!/usr/bin/env python3
"""Validasi tor_screening.v1.jsonl. Keluar dengan kode 1 bila ada pelanggaran."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA.parent / "04-llm" / "src"))
import tor_experiment as te  # noqa: E402

PII = [("NIP", re.compile(r"(?<!\d)\d{18}(?!\d)")), ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
       ("PHONE", re.compile(r"(?<!\d)(?:\+62|62|0)8\d{8,11}(?!\d)"))]
ITEMS = (*te.S1_QUESTIONS, *te.S2_ITEMS)


def main():
    rows = [json.loads(l) for l in (DATA / "tor_screening.v1.jsonl").open(encoding="utf-8")]
    inputs = {r["id"]: r for r in map(json.loads, (DATA / "inputs.jsonl").open(encoding="utf-8"))}
    errors = []
    def err(code, rid):
        errors.append((code, rid))
    if len(rows) != 2200:
        err("ROW_COUNT", len(rows))
    ids = Counter(r["id"] for r in rows)
    errors += [("DUPLICATE_ID", i) for i, n in ids.items() if n > 1]
    per_doc = defaultdict(set)
    base_split = defaultdict(set)
    for r in rows:
        per_doc[r["document_id"]].add(r["item"])
        if not r["synthetic"]:
            base_split[r["base_doc_id"].split("#")[0]].add(r["split"])
        msgs = r["messages"]
        if [m["role"] for m in msgs] != ["system", "user", "assistant"]:
            err("ROLES", r["id"])
            continue
        expected = te.build_messages(r["document_id"], r["item"],
                                     re.search(r"KRITERIA [^:]+: (.*)", msgs[1]["content"]).group(1),
                                     inputs[r["id"]]["evidence"])
        if expected != msgs[:2]:
            err("PROMPT_NOT_FROM_BUILD_MESSAGES", r["id"])
        answer = te.parse_json(msgs[2]["content"])
        if te.verify(r["item"], answer, inputs[r["id"]]["evidence"]):
            err("VERIFY_FAILED", r["id"])
        if answer and answer.get("status") != r["label"]:
            err("LABEL_MISMATCH", r["id"])
        if r["label"] not in te.CLASSES[r["screening"]]:
            err("INVALID_LABEL", r["id"])
        text = "\n".join(m["content"] for m in msgs)
        for name, pat in PII:
            if pat.search(text):
                err(f"PII_{name}", r["id"])
        if r["synthetic"] and r["split"] != "train":
            err("SYNTHETIC_OUTSIDE_TRAIN", r["id"])
    errors += [("ITEMS_INCOMPLETE", d) for d, items in per_doc.items() if items != set(ITEMS)]
    errors += [("BASE_LEAK", b) for b, s in base_split.items() if len(s) > 1]
    docs = {p: {r["document_id"] for r in rows if r["split"] == p and not r["synthetic"]} for p in ("val", "test")}
    if len(docs["val"]) != 15 or len(docs["test"]) != 20:
        err("SPLIT_SIZE", {k: len(v) for k, v in docs.items()})
    if len(per_doc) != 200:
        err("DOC_COUNT", len(per_doc))
    summary = Counter(c for c, _ in errors)
    print("baris", len(rows), "dokumen", len(per_doc), "pelanggaran", dict(summary) or 0)
    for c, rid in errors[:20]:
        print(" ", c, rid)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
