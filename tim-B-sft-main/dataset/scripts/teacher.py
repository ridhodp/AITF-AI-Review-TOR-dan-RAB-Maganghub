#!/usr/bin/env python3
"""Langkah 7: jawaban model guru lewat 9Router lokal. Hanya input yang sudah dimasking yang dikirim.

Jawaban wajib lolos verify. Bila gagal, kesalahan dikirim balik untuk diperbaiki, lalu pindah model.
Hasil disimpan per baris di teacher_raw.jsonl, jadi bisa dilanjutkan bila terputus.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA.parent / "04-llm" / "src"))
import tor_experiment as te  # noqa: E402

URL = "http://127.0.0.1:20128/v1/chat/completions"
MODELS = os.environ.get("TEACHER_MODELS", "cx/gpt-5.6-terra,ag/gemini-3.8-flash-high,cx/gpt-5.6-luna").split(",")
WORKERS = int(os.environ.get("TEACHER_WORKERS", "8"))
OUT = DATA / "teacher_raw.jsonl"
LOCK = threading.Lock()


def api_key():
    for path in sorted(glob.glob(os.path.expanduser("~/.config/opencode/opencode.json*")), reverse=True):
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'20128[^}]*?"apiKey"\s*:\s*"([^"]+)"|"apiKey"\s*:\s*"([^"]+)"[^}]*?20128', text, re.S)
        if m:
            return m.group(1) or m.group(2)
    raise SystemExit("API key 9Router tidak ditemukan")


KEY = api_key()


def call(model, messages):
    body = json.dumps({"model": model, "messages": messages, "temperature": 0, "stream": False}).encode()
    req = urllib.request.Request(URL, body, {"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)["choices"][0]["message"]["content"]


def solve(row):
    log = []
    for model in MODELS:
        messages = list(row["messages"])
        for attempt in range(3):
            try:
                text = call(model, messages)
            except Exception as exc:  # model lambat atau error: pindah model
                log.append(f"{model}:{type(exc).__name__}")
                break
            parsed = te.parse_json(text)
            if parsed is not None:
                te.repair_answer(parsed, row["evidence"])  # mengubah parsed langsung
            errors = te.verify(row["item"], parsed, row["evidence"])
            if not errors:
                return {"id": row["id"], "model": model, "attempts": attempt + 1, "answer": parsed, "log": log}
            log.append(f"{model}:{','.join(errors)}")
            messages = messages + [{"role": "assistant", "content": text},
                                   {"role": "user", "content": f"Jawaban gagal diverifikasi: {', '.join(errors)}. "
                                    "Perbaiki. Kutipan wajib disalin persis dari evidence. Jawab JSON saja."}]
    return {"id": row["id"], "model": None, "answer": None, "log": log}


def main():
    rows = [json.loads(l) for l in (DATA / "inputs.jsonl").open(encoding="utf-8")]
    done = set()
    if OUT.exists():
        done = {json.loads(l)["id"] for l in OUT.open(encoding="utf-8") if json.loads(l)["answer"] is not None}
    todo = [r for r in rows if r["id"] not in done]
    if OUT.exists():  # buang baris gagal lama supaya dicoba ulang
        keep = [l for l in OUT.open(encoding="utf-8") if json.loads(l)["answer"] is not None]
        OUT.write_text("".join(keep), encoding="utf-8")
    n, total, fail = len(done), len(rows), 0
    with ThreadPoolExecutor(WORKERS) as pool, OUT.open("a", encoding="utf-8") as f:
        for res in pool.map(solve, todo):
            with LOCK:
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
                f.flush()
                n += 1
                fail += res["answer"] is None
                print(f"\r[{'█' * (20 * n // total):<20}] {100 * n // total}% {n}/{total} gagal {fail}",
                      end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)


if __name__ == "__main__":
    main()
