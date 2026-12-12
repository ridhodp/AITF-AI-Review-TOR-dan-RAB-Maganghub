"""Score reference retrieval against the chunking team's ground truth.

GT file: GT-DokumenAcuan-fix.json (one entry per query: query_id, query, klaim[].sumber[].kutipan).
Scoring mirrors the chunking team's notebook (build-query-collection.ipynb) so numbers are comparable:
  - a claim is supported when >= FACT_COVER of one of its quotes' 4-grams appear in the top-K union
  - a hit is relevant when it covers >= CHUNK_COVER of any quote's 4-grams
Evaluation only: nothing from the GT may reach a prompt.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

FACT_COVER = 0.6
CHUNK_COVER = 0.3

def _words(text: str) -> list[str]:
    return re.sub(r"[^\w\s]", " ", text or "").lower().split()

def shingles(text: str, n: int = 4) -> set[str]:
    words = _words(text)
    return {" ".join(words[i:i + n]) for i in range(max(1, len(words) - n + 1))}

def coverage(evidence: set[str], text: set[str]) -> float:
    return len(evidence & text) / len(evidence) if evidence else 0.0

def load_gt(path: str | Path) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))

def criterion_for(query_id: str) -> str:
    """GT ids are C04-Q3 etc.; our Screening 2 criteria are C04-Q2. Match on the C-number."""
    return query_id.split("-")[0] + "-Q2"

def score_query(entry: dict, hit_texts: list[str], top_k: int) -> dict:
    claims = {k["no"]: [shingles(s["kutipan"]) for s in k["sumber"]] for k in entry["klaim"]}
    evidence = [sh for lst in claims.values() for sh in lst]
    hit_sh = [shingles(t) for t in hit_texts[:top_k]]
    union = set().union(*hit_sh) if hit_sh else set()
    supported = [no for no, lst in claims.items() if any(coverage(ev, union) >= FACT_COVER for ev in lst)]
    relevant = [any(coverage(ev, h) >= CHUNK_COVER for ev in evidence) for h in hit_sh]
    first = next((rank for rank, ok in enumerate(relevant, 1) if ok), None)
    return {
        "query_id": entry["query_id"],
        "claims": len(claims),
        "supported": supported,
        "recall": len(supported) / len(claims) if claims else 0.0,
        "precision": sum(relevant) / top_k if top_k else 0.0,
        "mrr": 1 / first if first else 0.0,
        "hits": len(hit_sh),
    }

def evaluate(gt: list[dict], search: Callable[[str], list[str]], top_k: int) -> dict:
    """`search(query) -> hit texts` ranked. Uses the GT query text, as the chunking team does."""
    rows = [score_query(entry, search(entry["query"]), top_k) for entry in gt]
    n = len(rows) or 1
    return {
        "top_k": top_k,
        "recall": round(sum(r["recall"] for r in rows) / n, 3),
        "precision": round(sum(r["precision"] for r in rows) / n, 3),
        "mrr": round(sum(r["mrr"] for r in rows) / n, 3),
        "queries": rows,
    }
