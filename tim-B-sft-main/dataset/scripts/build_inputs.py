#!/usr/bin/env python3
"""Langkah 6: 200 dokumen x 11 pertanyaan. Chunk, Top-5, masking, adapter, lalu build_messages."""
from __future__ import annotations

import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
WT = DATA.parent
SFT = Path("/Users/rpurusa/Downloads/aitf/04-llm/sft")
sys.path.insert(0, str(WT / "04-llm" / "src"))
import tor_experiment as te  # noqa: E402
from build_tor_experiment import QUERY_TERMS, SECTION_MAP, TOP_K, FILE_NAMES, REFERENCE_A1  # noqa: E402
from retrieval_adapter import build_case  # noqa: E402
from tor_rank import chunk_section, rank_chunks  # noqa: E402
from pii_mask import DocMasker, find  # noqa: E402


def main():
    refs = {r["query_id"]: r for n in ("acuan_s1_substansi_docling_kepmen.json", "acuan_s2_kategori_docling_kepmen.json")
            for r in json.loads((SFT / n).read_text(encoding="utf-8"))}
    s2q = {r["query_id"]: r["query"] for r in json.loads((SFT / "tor_s2_kategori.json").read_text(encoding="utf-8"))}
    a1 = json.loads(REFERENCE_A1.read_text(encoding="utf-8"))
    split = json.loads((DATA / "split.json").read_text())
    meta = {m["document_id"]: m for m in map(json.loads, (DATA / "synthetic_meta.jsonl").read_text().splitlines())}
    docs = [(p, split[p.stem]) for p in sorted((DATA / "extracted").glob("*.json"))]
    docs += [(p, "train") for p in sorted((DATA / "synthetic").glob("*.json"))]
    out, stopped = [], []
    for n, (path, part) in enumerate(docs, 1):
        doc = json.loads(path.read_text(encoding="utf-8"))
        did = doc["document_id"]
        masker = DocMasker()
        sections = [{**s, "teks": masker.mask(te.clean_evidence_text(s["teks"]))} for s in doc["sections"]]
        if any(find(s["teks"]) for s in sections):
            stopped.append(did)
            continue
        chunks = [c for s in sections for c in chunk_section(s)]
        bab = [{"bagian": s["bagian"], "halaman": s["halaman"], "teks": s["teks"]} for s in sections]
        for item in (*te.S1_QUESTIONS, *te.S2_ITEMS):
            question = te.OVERRIDE_QUERY.get(item) or s2q.get(item) or refs[item]["query"]
            hits = []
            if item == "GEN-II.A.1":
                hits = [{"skor": round(1 - r / 10, 2), "dokumen": h.get("dokumen", "Acuan"), "text": h.get("text") or h.get("teks")}
                        for r, h in enumerate(a1, 1)]
            elif item in te.S2_ITEMS:
                hits = [{"skor": round(1 - r / 10, 2), "dokumen": "Kepmen", "text": h["teks"]}
                        for r, h in enumerate(refs[item]["top_k"], 1)]
            chosen = rank_chunks(chunks, f"{question} {te.RUBRIC[item]} {QUERY_TERMS.get(item, '')}", SECTION_MAP[item], k=TOP_K)
            results = [{"query_id": item, "query": question, "curated": True,
                        "section": {"judul": c["bagian"], "skor": c["skor"], "peringkat_chunk": i},
                        "chunk_tor": [{"text": c["teks"], "top_k": hits if i == 1 else []}]}
                       for i, c in enumerate(chosen, 1)]
            case = build_case(did, item, results, bab)
            case["metadata"].update(masked=True, ready_for_llm=True)
            out.append({"id": f"{did}::{item}", "document_id": did, "base_doc_id": doc["base_doc_id"],
                        "split": part, "screening": "S1" if te.is_s1(item) else "S2", "item": item,
                        "synthetic": did in meta, "scenario": meta.get(did, {}).get("scenario"),
                        "source_doc_id": meta.get(did, {}).get("source_doc_id"),
                        "evidence": case["evidence"], "evidence_status": case["metadata"]["evidence_status"],
                        "messages": te.build_messages(did, item, case["criterion"]["question"], case["evidence"])})
        print(f"\r[{'█' * (20 * n // len(docs)):<20}] {n}/{len(docs)}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    with (DATA / "inputs.jsonl").open("w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("baris", len(out), "dokumen dihentikan", stopped)


if __name__ == "__main__":
    main()
