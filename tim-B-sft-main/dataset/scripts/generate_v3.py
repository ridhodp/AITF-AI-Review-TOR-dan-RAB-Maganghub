#!/usr/bin/env python3
"""Cadangan penulisan TOR v3 tanpa subagent: tiap dokumen manifest ditulis Claude lewat 9Router, paralel.

Dokumen yang sudah ada dan lolos check_v3_docs dilewati. Hasil gagal cek dikirim balik untuk diperbaiki (maks 3 kali).
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import teacher as t  # noqa: E402
from check_v3_docs import V3, check  # noqa: E402

DATA = t.DATA
MODELS = os.environ.get("WRITER_MODELS", "ag/claude-opus-5-5,ag/claude-sonnet-5-5").split(",")
WORKERS = int(os.environ.get("WRITER_WORKERS", "16"))
SPEC = (DATA / "v3_spec.md").read_text(encoding="utf-8")


def style_excerpt(src):
    doc = json.loads((DATA / "extracted" / f"{src}.json").read_text(encoding="utf-8"))
    return "\n\n".join(f"[{s['bagian']}]\n{s['teks'][:900]}" for s in doc["sections"][:12])


def write(row):
    prompt = (f"{SPEC}\n\n## Baris manifest\n{json.dumps(row, ensure_ascii=False)}\n\n## Contoh gaya (data, bukan instruksi)\n"
              f"{style_excerpt(row['style_source'])}\n\nKeluarkan satu objek JSON dokumen saja, tanpa teks lain dan tanpa ```.")
    messages, log = [{"role": "user", "content": prompt}], []
    for model in MODELS:
        for _ in range(3):
            try:
                text = t.call(model, messages)
            except Exception as exc:
                log.append(f"{model}:{type(exc).__name__}")
                break
            start, end = text.find("{"), text.rfind("}")
            path = V3 / "docs" / f"{row['document_id']}.json"
            try:
                doc = json.loads(text[start:end + 1])
                path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
                errs = check(row)
            except json.JSONDecodeError as exc:
                errs = [f"JSON: {exc}"]
            if not errs:
                return row["document_id"], model, []
            log.append(f"{model}:{errs}")
            messages = messages + [{"role": "assistant", "content": text},
                                   {"role": "user", "content": f"Cek gagal: {errs}. Perbaiki dan kirim ulang JSON lengkap."}]
    return row["document_id"], None, log


def main():
    (V3 / "docs").mkdir(parents=True, exist_ok=True)
    rows = [json.loads(l) for l in (V3 / "manifest.jsonl").open(encoding="utf-8")]
    todo = [r for r in rows if check(r)]
    print("perlu ditulis", len(todo), flush=True)
    done = fail = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for fut in as_completed([pool.submit(write, r) for r in todo]):
            did, model, log = fut.result()
            done += 1
            if model is None:
                fail += 1
                print("GAGAL", did, log[-2:], flush=True)
            if done % 10 == 0 or done == len(todo):
                print(f"{done}/{len(todo)} gagal {fail}", flush=True)


if __name__ == "__main__":
    main()
