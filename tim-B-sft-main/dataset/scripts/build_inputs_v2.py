#!/usr/bin/env python3
"""Input untuk 200 TOR sintetis v2, per dokumen dalam proses paralel. Alurnya sama dengan build_inputs.py."""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
V2 = DATA / os.environ.get("DATASET_DIR", "v2")  # v3: DATASET_DIR=v3 SYNTH_SUBDIR=docs
SUBDIR = os.environ.get("SYNTH_SUBDIR", "synthetic")
SFT = Path("/Users/rpurusa/Downloads/aitf/04-llm/sft")
sys.path[:0] = [str(DATA.parent / "04-llm" / "src"), str(Path(__file__).parent)]
import tor_experiment as te  # noqa: E402
from build_tor_experiment import QUERY_TERMS, SECTION_MAP, TOP_K, REFERENCE_A1  # noqa: E402
from retrieval_adapter import build_case  # noqa: E402
from tor_rank import chunk_section, rank_chunks  # noqa: E402
from pii_mask import DocMasker, find  # noqa: E402

REFS = {r["query_id"]: r for n in ("acuan_s1_substansi_docling_kepmen.json", "acuan_s2_kategori_docling_kepmen.json")
        for r in json.loads((SFT / n).read_text(encoding="utf-8"))}
S2Q = {r["query_id"]: r["query"] for r in json.loads((SFT / "tor_s2_kategori.json").read_text(encoding="utf-8"))}
A1 = json.loads(REFERENCE_A1.read_text(encoding="utf-8"))


def build_doc(path):
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    did, masker = doc["document_id"], DocMasker()
    sections = [{**s, "teks": masker.mask(te.clean_evidence_text(s["teks"]))} for s in doc["sections"]]
    if any(find(s["teks"]) for s in sections):
        return did, None
    chunks = [c for s in sections for c in chunk_section(s)]
    bab = [{"bagian": s["bagian"], "halaman": s["halaman"], "teks": s["teks"]} for s in sections]
    rows = []
    for item in (*te.S1_QUESTIONS, *te.S2_ITEMS):
        question = te.OVERRIDE_QUERY.get(item) or S2Q.get(item) or REFS[item]["query"]
        hits = []
        if item == "GEN-II.A.1":
            hits = [{"skor": round(1 - r / 10, 2), "dokumen": h.get("dokumen", "Acuan"), "text": h.get("text") or h.get("teks")}
                    for r, h in enumerate(A1, 1)]
        elif item in te.S2_ITEMS:
            hits = [{"skor": round(1 - r / 10, 2), "dokumen": "Kepmen", "text": h["teks"]}
                    for r, h in enumerate(REFS[item]["top_k"], 1)]
        chosen = rank_chunks(chunks, f"{question} {te.RUBRIC[item]} {QUERY_TERMS.get(item, '')}", SECTION_MAP[item], k=TOP_K)
        results = [{"query_id": item, "query": question, "curated": True,
                    "section": {"judul": c["bagian"], "skor": c["skor"], "peringkat_chunk": i},
                    "chunk_tor": [{"text": c["teks"], "top_k": hits if i == 1 else []}]}
                   for i, c in enumerate(chosen, 1)]
        case = build_case(did, item, results, bab)
        case["metadata"].update(masked=True, ready_for_llm=True)
        rows.append({"id": f"{did}::{item}", "document_id": did, "base_doc_id": doc["base_doc_id"], "split": "train",
                     "screening": "S1" if te.is_s1(item) else "S2", "item": item, "synthetic": True,
                     "scenario": doc["scenario"], "source_doc_id": doc["source_doc_id"], "evidence": case["evidence"],
                     "evidence_status": case["metadata"]["evidence_status"],
                     "messages": te.build_messages(did, item, case["criterion"]["question"], case["evidence"])})
    return did, rows


def main():
    paths = sorted((V2 / SUBDIR).glob("*.json"))
    workers = int(os.environ.get("BUILD_WORKERS", "6"))
    results, stopped, n = {}, [], 0
    with ProcessPoolExecutor(workers) as pool:
        for fut in as_completed([pool.submit(build_doc, str(p)) for p in paths]):
            did, rows = fut.result()
            n += 1
            if rows is None:
                stopped.append(did)
            else:
                results[did] = rows
            print(f"\r{n}/{len(paths)}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    with (V2 / "inputs.jsonl").open("w", encoding="utf-8") as f:
        for did in sorted(results):
            for r in results[did]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("baris", sum(map(len, results.values())), "dokumen dihentikan", stopped)


if __name__ == "__main__":
    main()
