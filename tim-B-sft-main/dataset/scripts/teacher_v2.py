#!/usr/bin/env python3
"""Jawaban guru paralel untuk input v2. Baris ditulis saat selesai, jadi bisa dilanjutkan bila terputus.

Catatan WHERE hanya dikirim ke guru. Prompt di dataset tetap sama dengan build_messages (prompt deploy).
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import teacher as t  # noqa: E402
te = t.te

V2 = t.DATA / os.environ.get("DATASET_DIR", "v2")
OUT = V2 / "teacher_raw.jsonl"
MODELS = os.environ.get("TEACHER_MODELS", "ag/claude-sonnet-5-5,ag/gemini-3.8-flash-high,cx/gpt-5.6-terra").split(",")
WORKERS = int(os.environ.get("TEACHER_WORKERS", "24"))
LIMIT = int(os.environ.get("TEACHER_LIMIT", "0"))
WHERE_NOTE = ("\n\nCatatan penilai: simpulkan sendiri sifat RO dari klasifikasi dan kegiatannya. TOR tidak harus menulis "
              "bahwa RO tidak butuh lokasi. RO dukungan manajemen, penyusunan dokumen, kebijakan atau regulasi, perencanaan, "
              "dan administrasi internal berstatus PASS, dengan reason yang menyebut sifat itu dan kutipan yang menunjukkannya. "
              "Kegiatan lapangan atau untuk publik yang lokasinya tidak disebut berstatus NOT_PASS.")


def teacher_messages(row):
    msgs = [dict(m) for m in row["messages"]]
    if row["item"].endswith("WHERE"):
        msgs[0]["content"] += WHERE_NOTE
    return msgs


def solve(row):
    log = []
    for model in MODELS:
        messages = teacher_messages(row)
        for attempt in range(3):
            try:
                text = t.call(model, messages)
            except Exception as exc:  # model lambat atau error: pindah model
                log.append(f"{model}:{type(exc).__name__}")
                break
            parsed = te.parse_json(text)
            if parsed is not None:
                te.repair_answer(parsed, row["evidence"])
            errors = te.verify(row["item"], parsed, row["evidence"])
            if not errors:
                return {"id": row["id"], "model": model, "attempts": attempt + 1, "answer": parsed, "log": log}
            log.append(f"{model}:{','.join(errors)}")
            messages = messages + [{"role": "assistant", "content": text},
                                   {"role": "user", "content": f"Jawaban gagal diverifikasi: {', '.join(errors)}. "
                                    "Perbaiki. Kutipan wajib disalin persis dari evidence. Jawab JSON saja."}]
    return {"id": row["id"], "model": None, "answer": None, "log": log}


def main():
    rows = [json.loads(l) for l in (V2 / "inputs.jsonl").open(encoding="utf-8")]
    keep = []
    if OUT.exists():
        keep = [l for l in OUT.open(encoding="utf-8") if json.loads(l)["answer"] is not None]
        OUT.write_text("".join(keep), encoding="utf-8")
    done = {json.loads(l)["id"] for l in keep}
    todo = [r for r in rows if r["id"] not in done]
    if LIMIT:
        todo = todo[:LIMIT]
    n, fail = 0, 0
    with ThreadPoolExecutor(WORKERS) as pool, OUT.open("a", encoding="utf-8") as f:
        for fut in as_completed([pool.submit(solve, r) for r in todo]):
            res = fut.result()
            f.write(json.dumps(res, ensure_ascii=False) + "\n")
            f.flush()
            n += 1
            fail += res["answer"] is None
            if n % 50 == 0 or n == len(todo):
                print(f"{n}/{len(todo)} gagal {fail}", flush=True)


if __name__ == "__main__":
    main()
