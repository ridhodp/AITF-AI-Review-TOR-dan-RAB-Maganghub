#!/usr/bin/env python3
"""Smoke v8: 3 TOR asli -> input format tim retrieval (1 file per TOR) -> jawaban guru v8 lewat 9Router.

Kode prompt dan verifier diambil dari cell bertag 'core' di notebook AITF_LLM_v3, jadi prompt guru sama persis
dengan prompt di notebook. Jalankan dengan venv yang punya presidio (`.venv-dataset`).
"""
from __future__ import annotations

import json
import re
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
WT = DATA.parent
NB = WT / "04-llm" / "notebooks" / "AITF_LLM_v3.ipynb"
SFT = Path("/Users/rpurusa/Downloads/aitf/04-llm/sft")
OUT = DATA / "v8_smoke"
sys.path[:0] = [str(WT / "04-llm" / "src"), str(Path(__file__).parent)]
from build_tor_experiment import QUERY_TERMS, SECTION_MAP, REFERENCE_A1  # noqa: E402
from tor_rank import chunk_section, rank_chunks  # noqa: E402
from pii_mask import DocMasker  # noqa: E402

core = {}
exec("".join(next(c for c in json.loads(NB.read_text())["cells"] if "core" in c["metadata"].get("tags", []))["source"]), core)

DOCS = {  # dokumen asli (val/test) dengan karakteristik berbeda
    "7657.CAA.001__2026__fc83ed54": "Pengadaan sarana kampus; jadwal tabel berwarna; lokasi hanya tersirat (Yogyakarta di Dasar Hukum)",
    "4492.EBD.002__2026__9cd63f8a": "Dukungan manajemen (pemantauan dan evaluasi internal); tanpa lokasi fisik; bukti kategori di Perpres",
    "7440.RDS.002__2027__1059b23e": "OM Government Cloud; dokumen panjang dengan banyak tabel; tanpa tabel jadwal",
}
SECTION_MAP = {**SECTION_MAP, "KAT-K4": ["sampul", "gambaran umum", "dasar hukum"]}
ROW = re.compile(r"^[^:;\n]{1,60}: [^\n]*;|: (?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember|jadwal tidak terbaca)", re.M)


def build_input(doc_id):
    doc = json.loads((DATA / "extracted" / f"{doc_id}.json").read_text(encoding="utf-8"))
    masker = DocMasker()
    sections = [{**s, "teks": masker.mask(s["teks"])} for s in doc["sections"]]  # teks mentah; pembersihan di notebook (prepare)
    chunks = []
    for s in sections:
        tabular = bool({"table", "schedule"} & set(s["jenis"]))
        chunks += [{**c, "jenis": "tabel" if tabular and ROW.search(c["teks"]) else "teks"} for c in chunk_section(s)]
    a1 = json.loads(REFERENCE_A1.read_text(encoding="utf-8"))
    s2 = {r["query_id"]: r for r in json.loads((SFT / "acuan_s2_kategori_docling_kepmen.json").read_text(encoding="utf-8"))}
    queries = []
    for item in core["S1"] + core["S2"]:
        question, rubric = core["Q"][item]
        hits = rank_chunks(chunks, f"{question} {rubric} {QUERY_TERMS.get(item, '')}", SECTION_MAP[item], k=5)
        acuan = ([{"rank": i, "dokumen": h["dokumen"], "text": h["text"]} for i, h in enumerate(a1, 1)] if item == "GEN-II.A.1" else
                 [{"rank": i, "dokumen": "Kepmen", "text": h["teks"]} for i, h in enumerate(s2[item]["top_k"], 1)] if item in s2 else [])
        queries.append({"query_id": item, "query": question,
                        "top_k": [{"rank": i, "section": h["bagian"], "jenis": h["jenis"], "skor": h["skor"], "pages": h["halaman"], "text": h["teks"]}
                                  for i, h in enumerate(hits, 1)],
                        "acuan": acuan})
    return {"tor": doc_id, "judul": Path(doc["path"]).name, "karakteristik": DOCS[doc_id], "queries": queries}


def call(msgs, models=("ag/claude-opus-5-5", "ag/claude-sonnet-5-5", "ag/gemini-3.8-flash-high")):
    import teacher
    for model in models:  # 9Router kadang 503: pindah model
        try:
            return teacher.call(model, msgs), model
        except Exception as exc:
            print("lewati", model, type(exc).__name__, file=sys.stderr)
    raise RuntimeError("semua model guru gagal")


def solve(case):
    messages, ev = core["build_messages"](case, "v8")
    msgs, ans, errors = messages, None, ["NOT_RUN"]
    for attempt in range(1, 4):
        text, model = call(msgs)
        ans = core["parse_json"](text)
        errors = core["verify"](case["item"], ans, ev)
        if not errors:
            break
        msgs = [messages[0], {"role": "user", "content": messages[1]["content"] + "\n\n" + core["retry_note"](case["item"], ans, errors, ev)}]
    return {"review_id": case["review_id"], "item": case["item"], "model": model, "attempts": attempt, "errors": errors,
            "status": None if errors else ans["status"], "answer": ans, "messages": messages}


def main():
    (OUT / "inputs").mkdir(parents=True, exist_ok=True)
    tors = [build_input(d) for d in DOCS]
    for t in tors:
        (OUT / "inputs" / f"{t['tor']}.json").write_text(json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")
    cases = [c for t in tors for c in core["to_cases"](t)]
    with ThreadPoolExecutor(12) as pool:
        rows = list(pool.map(solve, cases))
    with open(OUT / "teacher_v8.jsonl", "w", encoding="utf-8") as f, open(OUT / "smoke_v8.jsonl", "w", encoding="utf-8") as g:
        for r in rows:
            f.write(json.dumps({k: v for k, v in r.items() if k != "messages"}, ensure_ascii=False) + "\n")
            if r["status"]:
                g.write(json.dumps({"review_id": r["review_id"], "item": r["item"], "label": r["status"],
                                    "messages": r["messages"] + [{"role": "assistant", "content": json.dumps(r["answer"], ensure_ascii=False)}]},
                                   ensure_ascii=False) + "\n")
    with zipfile.ZipFile(OUT / "smoke_v8.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for p in [*sorted((OUT / "inputs").glob("*.json")), OUT / "teacher_v8.jsonl", OUT / "smoke_v8.jsonl"]:
            z.write(p, p.relative_to(OUT))
    failed = [(r["review_id"][:12], r["item"], r["errors"]) for r in rows if r["errors"]]
    print(len(rows), "kasus; gagal", len(failed), failed)
    print({s: sum(r["status"] == s for r in rows) for s in ("PASS", "NOT_PASS", "MATCH", "NOT_MATCH")})


if __name__ == "__main__":
    main()
