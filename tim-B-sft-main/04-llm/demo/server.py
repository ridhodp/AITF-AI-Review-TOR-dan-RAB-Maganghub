#!/usr/bin/env python3
"""AITF LLM Evaluator — Interactive Review Demo Server (Standard Library Only).

Usage:
  python3 server.py [--port 8080]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import urllib.parse
import zipfile
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DEMO_DIR.parent
BUNDLES_DIR = PROJECT_ROOT / "data" / "bundles"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
S1_GT_DIR = OUTPUTS_DIR / "gt-v1"
S2_GT_DIR = OUTPUTS_DIR / "gt-s2"
SYN_FILE = PROJECT_ROOT / "data" / "synthetic_labels.json"


def load_all_bundles():
    bundles = sorted(glob.glob(str(BUNDLES_DIR / "sft-*.zip")))
    by_id = {}
    for b in bundles:
        fn = Path(b).name
        with zipfile.ZipFile(b) as z:
            names = z.namelist()
            tor_sub = json.loads(z.read("tor_s1_substansi.json").decode("utf-8")) if "tor_s1_substansi.json" in names else []
            rid = tor_sub[0]["tor"]["file"].split(" ")[0] if tor_sub else fn.replace("sft-", "").replace(".zip", "")
            has_rab = "rab_items.json" in names
            is_syn = fn.startswith("sft-SYN")
            defect_type = fn.split(".")[1] if is_syn else ""
            satker_title = tor_sub[0]["tor"]["file"] if tor_sub else rid
            by_id[rid] = {
                "review_id": rid,
                "filename": fn,
                "path": b,
                "has_rab": has_rab,
                "is_syn": is_syn,
                "defect_type": defect_type,
                "title": satker_title,
                "files": names,
            }
    return by_id


BUNDLES_INDEX = load_all_bundles()


def load_cached_teacher_labels():
    # Load S1
    s1_labels = {}
    for p in S1_GT_DIR.glob("labels_*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            lbl = d.get("labeler") or p.stem
            for it in d.get("items", []):
                if it.get("output"):
                    s1_labels.setdefault(it["review_id"], {}).setdefault(it["item"], {})[lbl] = it
        except Exception:
            pass

    # Load S2
    s2_labels = {}
    for p in S2_GT_DIR.glob("labels_*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            lbl = d.get("labeler") or p.stem
            for it in d.get("items", []):
                if it.get("output"):
                    s2_labels.setdefault(it["review_id"], {}).setdefault(it["item"], {})[lbl] = it
        except Exception:
            pass

    syn = {}
    if SYN_FILE.exists():
        try:
            for x in json.loads(SYN_FILE.read_text(encoding="utf-8")).get("items", []):
                syn[(x["review_id"], x["item"])] = x
        except Exception:
            pass

    return s1_labels, s2_labels, syn


S1_LABELS, S2_LABELS, SYN_MAP = load_cached_teacher_labels()


def get_bundle_data(bundle_info: dict) -> dict:
    with zipfile.ZipFile(bundle_info["path"]) as z:
        res = {}
        for n in z.namelist():
            if n.endswith(".json"):
                try:
                    res[n] = json.loads(z.read(n).decode("utf-8"))
                except Exception:
                    pass
        return res


def compute_s2_waterfall(rid: str, s2_items: dict) -> dict:
    # Evaluate K1 -> K2 -> K3 -> K4
    order = ["KAT-K1", "KAT-K2", "KAT-K3"]
    waterfall = []
    recommended = 0
    basis = ""
    has_insufficient = False

    for idx, qid in enumerate(order, 1):
        qdata = s2_items.get(qid, {})
        # Pick 3.8 then 2.5 then any
        teacher_keys = sorted(qdata.keys(), key=lambda x: (0 if "3.8" in x else 1 if "2.5" in x else 2))
        pref = qdata[teacher_keys[0]] if teacher_keys else None
        st = pref["status"] if pref else "INSUFFICIENT_EVIDENCE"
        cites = pref["output"].get("citations", []) if (pref and pref.get("output")) else []
        reason = pref["output"].get("reason", "") if (pref and pref.get("output")) else ""

        entry = {
            "query_id": qid,
            "category": idx,
            "status": st,
            "reason": reason,
            "citations": cites,
            "teacher_votes": {m: it["status"] for m, it in qdata.items()},
        }
        waterfall.append(entry)

        if recommended == 0:
            if st == "MATCH":
                recommended = idx
                basis = f"{qid}: MATCH"
            elif st == "INSUFFICIENT_EVIDENCE":
                has_insufficient = True
                basis = f"{qid}: INSUFFICIENT_EVIDENCE, perlu reviu manual"

    if recommended == 0 and not has_insufficient:
        recommended = 4
        basis = "K1–K3 NO_MATCH; fallback Kategori 4"

    return {
        "recommended_category": recommended,
        "basis": basis,
        "has_insufficient": has_insufficient,
        "waterfall": waterfall,
    }


class DemoHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DEMO_DIR), **kwargs)

    def do_GET(self):
        global S1_LABELS, S2_LABELS, SYN_MAP
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/reviews":
            self.send_json(list(BUNDLES_INDEX.values()))
            return

        if path.startswith("/api/review/"):
            rid = urllib.parse.unquote(path[len("/api/review/"):])
            if rid not in BUNDLES_INDEX:
                self.send_error(404, f"Review ID {rid} not found")
                return

            # Refresh labels cache dynamically
            S1_LABELS, S2_LABELS, SYN_MAP = load_cached_teacher_labels()

            b_info = BUNDLES_INDEX[rid]
            raw_bundle = get_bundle_data(b_info)

            # S1 extraction
            s1_items_data = S1_LABELS.get(rid, {})
            s1_processed = []
            for item_id, teachers in sorted(s1_items_data.items()):
                syn_info = SYN_MAP.get((rid, item_id))
                pref_key = next((m for m in ["ag/gemini-3.8-flash", "ag/gemini-2.5-flash"] if m in teachers), list(teachers.keys())[0] if teachers else None)
                pref_item = teachers[pref_key] if pref_key else {}
                out = pref_item.get("output") or {}

                s1_processed.append({
                    "item_id": item_id,
                    "status": pref_item.get("status") or out.get("status", "NOT_PASS"),
                    "gold_status": syn_info["label_harapan"] if syn_info else None,
                    "is_synthetic_defect": bool(syn_info),
                    "analysis": out.get("analysis", ""),
                    "reason": out.get("reason", ""),
                    "recommendation": out.get("recommendation", ""),
                    "confidence": out.get("confidence", 0.0),
                    "citations": out.get("citations", []),
                    "verifier_errors": pref_item.get("verifier_errors", []),
                    "latency_s": pref_item.get("latency_s", 0.0),
                    "teacher_votes": {m: it["status"] for m, it in teachers.items()},
                })

            # S2 extraction
            s2_items_data = S2_LABELS.get(rid, {})
            s2_eval = compute_s2_waterfall(rid, s2_items_data)

            # Evidence full text extraction
            evidence_map = {}
            tor_full = (raw_bundle.get("tor_full.json") or [{}])[0].get("bab", [])
            for idx, b in enumerate(tor_full, 1):
                evidence_map[f"TOR{idx}"] = {
                    "id": f"TOR{idx}",
                    "role": "TOR",
                    "title": b.get("bagian", f"Bab {idx}"),
                    "pages": b.get("halaman", []),
                    "text": b.get("teks", ""),
                }

            rab_items = raw_bundle.get("rab_items.json", [])
            if rab_items:
                # Group by account
                blocks = {}
                for it in rab_items:
                    blocks.setdefault((it["account_code"], it["account_name"]), []).append(it)
                rp = lambda x: f"{x:,}".replace(",", ".")
                for n, ((code, name), rows) in enumerate(blocks.items(), 1):
                    evidence_map[f"RAB{n}"] = {
                        "id": f"RAB{n}",
                        "role": "RAB",
                        "title": f"Akun {code} - {name}",
                        "pages": sorted({r["page"] for r in rows if r.get("page")}),
                        "text": f"{code} {name} total {rp(sum(r['total'] for r in rows))}\n" +
                                "\n".join([f"{r['rab_item_id']} {r['uraian']} | vol {r['volume']} | harga {rp(r['unit_price'])} | jumlah {rp(r['total'])}" for r in rows]),
                    }

            # App rules / deterministic checks
            rules = raw_bundle.get("rab_rules.json", [])

            self.send_json({
                "bundle_info": b_info,
                "screening1": s1_processed,
                "screening2": s2_eval,
                "app_checks": rules,
                "evidence_sources": evidence_map,
            })
            return

        if path == "/api/stats":
            S1_LABELS, S2_LABELS, SYN_MAP = load_cached_teacher_labels()

            s1_count = sum(len(items) for items in S1_LABELS.values())
            s2_count = sum(len(items) for items in S2_LABELS.values())

            # Agreement check on S1
            s1_agree = 0
            s1_total_paired = 0
            for rid, items in S1_LABELS.items():
                for it, teachers in items.items():
                    if "ag/gemini-3.8-flash" in teachers and "ag/gemini-2.5-flash" in teachers:
                        s1_total_paired += 1
                        if teachers["ag/gemini-3.8-flash"]["status"] == teachers["ag/gemini-2.5-flash"]["status"]:
                            s1_agree += 1

            # Agreement check on S2
            s2_agree = 0
            s2_total_paired = 0
            for rid, items in S2_LABELS.items():
                for it, teachers in items.items():
                    if "ag/gemini-3.8-flash" in teachers and "ag/gemini-2.5-flash" in teachers:
                        s2_total_paired += 1
                        if teachers["ag/gemini-3.8-flash"]["status"] == teachers["ag/gemini-2.5-flash"]["status"]:
                            s2_agree += 1

            self.send_json({
                "total_bundles": len(BUNDLES_INDEX),
                "s1_evaluated_items": s1_count,
                "s2_evaluated_items": s2_count,
                "s1_paired": s1_total_paired,
                "s1_agreement_pct": round(100.0 * s1_agree / s1_total_paired, 1) if s1_total_paired else 0.0,
                "s2_paired": s2_total_paired,
                "s2_agreement_pct": round(100.0 * s2_agree / s2_total_paired, 1) if s2_total_paired else 0.0,
                "gemini_38_s2_done": sum(1 for items in S2_LABELS.values() for it, teachers in items.items() if "ag/gemini-3.8-flash" in teachers),
                "gemini_25_s2_done": sum(1 for items in S2_LABELS.values() for it, teachers in items.items() if "ag/gemini-2.5-flash" in teachers),
            })
            return

        super().do_GET()

    def send_json(self, data):
        blob = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(blob)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(blob)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    server = HTTPServer(("127.0.0.1", args.port), DemoHandler)
    print(f"AITF Review Demo server listening at http://127.0.0.1:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down demo server.")


if __name__ == "__main__":
    main()
