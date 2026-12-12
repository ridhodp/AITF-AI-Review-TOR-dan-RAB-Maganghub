"""Server LLM tiruan kompatibel OpenAI, untuk menguji pipeline review tanpa model Tim A dan Tim B.

HANYA UNTUK UJI. Jawabannya aturan sederhana, bukan penilaian: bentuknya dijamin lolos pemeriksaan pipeline
(kutipan benar-benar ada di teks, ID bukti dikenal, JSON sah), sehingga seluruh alur dari unggah sampai halaman
verifikasi dapat dicoba. Mutu penilaian baru dapat dinilai dengan model sungguhan. Setiap penjelasan memuat
"(jawaban tiruan)" supaya tidak tertukar dengan hasil asli.

Pemakaian (dari folder backend)::

    python scripts/fake_llm_server.py --port 8089                 # jawaban normal
    python scripts/fake_llm_server.py --port 8089 --mode bad_json # uji jalur gagal

lalu isi ``LLM_TEAM_A_BASE_URL`` dan ``LLM_TEAM_B_BASE_URL`` dengan ``http://localhost:8089/v1`` dan nama model apa saja.
Mode: ``ok``, ``bad_json`` (bukan JSON), ``empty`` (jawaban kosong), ``http_error`` (HTTP 500), ``slow`` (tunda 5 detik).
"""
from __future__ import annotations

import argparse
import json
import re
import time
import zlib
from typing import Any

from fastapi import FastAPI, HTTPException

MODES = ("ok", "bad_json", "empty", "http_error", "slow")
MARK = "(jawaban tiruan)"
_PARENT = re.compile(r"^- (I\.[A-Z]\.\d) .*?LOGIS hanya bila (.*?) keduanya LOGIS", re.MULTILINE)
_BLOCK = re.compile(r'<e id="([^"]+)" s="([^"]*)"[^>]*>(.*?)</e>', re.DOTALL)


def _first_quote(content: str, words: int = 8) -> str | None:
    """Kata-kata pertama dari baris biasa pertama; dijamin muncul persis di ``content``."""
    for line in content.splitlines():
        line = line.strip().lstrip("#").strip()
        if line.startswith("|") or "'" in line:
            continue
        parts = line.split(" ")
        if len([p for p in parts if p]) >= words:
            quote = " ".join(parts[:words])
            if len(quote) >= 8 and quote in content:
                return quote
    return None


def _tim_a(system: str, user: str) -> str:
    judged = re.search(r"^Butir dinilai: (.*)$", user, re.MULTILINE).group(1)
    order = [part.strip().split(" ", 1)[0] for part in judged.split(", ")]
    content = user.split("\nBagian: ", 1)[1].split("\n", 1)[1]
    parents = {code: re.findall(r"I\.[A-Z]\.\d", children) for code, children in _PARENT.findall(system)}
    quote = _first_quote(content)
    answers: dict[str, dict[str, Any]] = {}
    for code in order:
        if code in parents:
            continue
        if content.strip() in ("", "-") or quote is None:
            answers[code] = {"logis": False, "alasan": f"Bagian ini tidak ditemukan atau tidak berisi teks yang dapat dinilai. {MARK}",
                             "saran": "Tambahkan bagian ini pada TOR."}
        else:
            answers[code] = {"logis": True, "alasan": f"Bagian memuat '{quote}' sebagai isi yang relevan. {MARK}", "saran": ""}
    for code, children in parents.items():
        if code in order:
            ok = all(answers.get(child, {}).get("logis") for child in children)
            reason = f"Butir turunan terpenuhi, antara lain '{quote}'." if ok and quote else "Butir turunan belum seluruhnya terpenuhi."
            answers[code] = {"logis": ok, "alasan": f"{reason} {MARK}", "saran": "" if ok else "Lengkapi butir turunan yang belum memenuhi."}
    return json.dumps({code: answers[code] for code in order}, ensure_ascii=False)


def _tim_b(system: str, user: str) -> str:
    """Format SFT Tim B: bukti {id, bagian, isi (kutipan)}, alasan, lolos, saran."""
    blocks = _BLOCK.findall(user)
    checklist = re.search(r"^CHECKLIST .*$", user, re.MULTILINE).group(0)
    findings = []
    for evidence_id, title, text in blocks[:3]:
        line = next((row.strip() for row in text.splitlines() if row.strip() and not row.startswith("Kolom:")), "")
        if line:
            findings.append({"id": evidence_id, "bagian": title, "isi": line[:200]})
    has_tor = any(f["id"].startswith("T") for f in findings)
    passes = has_tor and zlib.crc32(checklist.encode()) % 3 != 0  # sekitar dua pertiga lolos, supaya hasilnya bervariasi
    if passes:
        return json.dumps({"bukti": findings, "alasan": f"Evidence memenuhi syarat lolos. {MARK}", "lolos": True, "saran": ""},
                          ensure_ascii=False)
    return json.dumps({"bukti": [], "alasan": f"Evidence belum memenuhi syarat lolos. {MARK}", "lolos": False,
                       "saran": "Tambahkan penjelasan yang memenuhi syarat lolos pada bagian terkait."}, ensure_ascii=False)


def _tim_b_s2(user: str) -> str:
    """Format S2 Tim B: semua kategori sekaligus; kategori pertama terbukti dengan baris pertama bukti T pertama."""
    codes = re.findall(r"^(K\d+) ", user.split("KATEGORI (urut):", 1)[1].split("\nSISA:", 1)[0], re.MULTILINE)
    fallback = re.search(r"^SISA: (K\d+)", user, re.MULTILINE).group(1)
    tor = [(evidence_id, title, text) for evidence_id, title, text in _BLOCK.findall(user) if evidence_id.startswith("T")]
    line = next((row.strip() for row in tor[0][2].splitlines() if row.strip()), "") if tor else ""
    first = codes[0] if line and zlib.crc32(user.encode()) % 2 == 0 else None  # sebagian TOR masuk kategori pertama
    traits = {code: {"ada": code == first, "bukti": [{"id": tor[0][0], "bagian": tor[0][1], "isi": line[:200]}] if code == first else []}
              for code in codes}
    return json.dumps({"ciri": traits, "alasan": f"Ciri {'kategori ' + first if first else 'kategori tidak'} terbukti. {MARK}",
                       "kategori": first or fallback}, ensure_ascii=False)


def answer(system: str, user: str) -> str:
    """Jawaban tiruan menurut jenis prompt: Tim A (butir TOR), Tim B S1 (satu checklist), atau Tim B S2 (kategori)."""
    if system.startswith("Anda penilai TOR/KAK"):
        return _tim_a(system, user)
    if system.startswith("Anda reviewer TOR pemerintah"):
        return _tim_b(system, user)
    if system.startswith("Anda reviewer kategori"):
        return _tim_b_s2(user)
    return "{}"


def create_app(mode: str = "ok") -> FastAPI:
    if mode not in MODES:
        raise ValueError(f"mode harus salah satu dari {', '.join(MODES)}")
    app = FastAPI(title="LLM tiruan (hanya untuk uji)")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "mode": mode}

    @app.post("/v1/chat/completions")
    def chat(body: dict[str, Any]) -> dict[str, Any]:
        if mode == "http_error":
            raise HTTPException(status_code=500, detail="galat tiruan")
        if mode == "slow":
            time.sleep(5)
        messages = body.get("messages") or []
        system = next((m["content"] for m in messages if m.get("role") == "system"), "")
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        if mode == "bad_json":
            text = "ini bukan json"
        elif mode == "empty":
            text = ""
        else:
            text = answer(system, user)
        return {"id": "fake-llm", "object": "chat.completion", "model": body.get("model", "fake"),
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}

    return app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8089)
    parser.add_argument("--mode", choices=MODES, default="ok")
    args = parser.parse_args(argv)
    import uvicorn

    uvicorn.run(create_app(args.mode), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
