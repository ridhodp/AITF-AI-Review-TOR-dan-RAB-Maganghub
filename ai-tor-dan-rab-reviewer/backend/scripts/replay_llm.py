"""Putar ulang penilaian LLM satu item checklist dari reviu terakhir suatu pengajuan, tanpa menyimpan apa pun.

Untuk menelusuri item yang "Terjadi Kesalahan" atau buktinya hilang: skrip memakai hasil ekstraksi yang tersimpan dari
run terakhir (TOR, RAB, identitas), menyusun prompt yang sama dengan pipeline, memanggil model (dengan pengulangan
seperti pipeline), lalu mencetak:

1. prompt sistem dan pengguna,
2. jawaban mentah model setiap percobaan beserta masalahnya,
3. bukti yang dibuang dan alasannya, lalu hasil akhir.

Item Tim B (``llm``/``llm_rag`` buatan ROCAN) dan butir Tim A (I.M-I.R; satu bagian sekaligus) didukung. Untuk item
``llm_rag`` potongan dokumen acuan dicari lagi di Qdrant (hasilnya bisa berbeda bila dokumen acuan sudah berubah).
Database hanya dibaca; hasil tidak ditulis ke mana pun.

Contoh (dari root repository, di server yang menjalankan aplikasi):
    docker compose exec api python scripts/replay_llm.py <id-pengajuan> II.B.1
    docker compose exec api python scripts/replay_llm.py <id-pengajuan> II.B.1 --tanpa-prompt
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.models.review_run import ExtractionResult, ReviewRun  # noqa: E402
from app.services.llm import get_llm_client  # noqa: E402
from app.services.review import references as review_references  # noqa: E402
from app.services.review import tim_a, tim_b  # noqa: E402
from app.services.review.documents import Extraction, parse_extraction  # noqa: E402
from app.services.review.tim_a_criteria import TIM_A_CRITERIA  # noqa: E402
from app.services.review.tim_b_aspects import aspects_for  # noqa: E402

LINE = "-" * 100


def latest_run(db, request_id: str) -> ReviewRun:
    run = db.scalars(select(ReviewRun).where(ReviewRun.review_request_id == request_id)
                     .order_by(ReviewRun.started_at.desc()).limit(1)).first()
    if run is None:
        sys.exit(f"Pengajuan {request_id} belum punya run reviu.")
    return run


def stored_extraction(db, run: ReviewRun) -> Extraction:
    rows = db.scalars(select(ExtractionResult).where(ExtractionResult.run_id == run.id)).all()
    if not rows:
        sys.exit("Run terakhir tidak punya hasil ekstraksi tersimpan (ekstraksi gagal?).")
    extracted: dict[str, Any] = {"schema_version": rows[0].schema_version, "extraction_path": run.extraction_path or "team1",
                                 "warnings": [], "tor": None, "rab": None, "format_check": None,
                                 "identitas": ((run.provenance or {}).get("extraction") or {}).get("identitas"),
                                 "tim_a": ((run.provenance or {}).get("extraction") or {}).get("tim_a")}
    for row in rows:
        extracted[row.kind.value] = row.payload
    return parse_extraction(extracted)


def show_attempts(trace: dict[str, Any]) -> None:
    for key, attempts in trace.items():
        for number, attempt in enumerate(attempts, start=1):
            print(f"{LINE}\nPERCOBAAN {number} ({key}): {attempt.get('masalah') or 'dipakai'}\n{LINE}")
            print(attempt.get("jawaban") if attempt.get("jawaban") is not None else "(tidak ada jawaban)")
            for reason in attempt.get("bukti_dibuang") or []:
                print(f"  bukti dibuang: {reason}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("request_id", help="ID pengajuan (UUID di alamat /pengajuan/<id>)")
    parser.add_argument("kode", help="kode item checklist, mis. II.B.1 atau I.M.2")
    parser.add_argument("--tanpa-prompt", action="store_true", help="jangan cetak prompt")
    args = parser.parse_args()

    with SessionLocal() as db:
        run = latest_run(db, args.request_id)
        extraction = stored_extraction(db, run)
        snapshot = run.review_request.hierarchy_snapshot or {}
        fiscal_year = run.review_request.fiscal_year
        checklist = list(run.checklist_version.screening_1_items or [])
        run_label = f"Run {run.id} ({run.started_at:%Y-%m-%d %H:%M})"
    items = [item for item in checklist if item.get("display_code") == args.kode]
    if not items:
        sys.exit(f"Item {args.kode} tidak ada di versi checklist run terakhir.")
    item, tor, rab = items[0], extraction.tor, extraction.rab
    trace: dict[str, Any] = {}
    print(f"{run_label}, item {args.kode}")

    if args.kode in TIM_A_CRITERIA:
        client = get_llm_client("a")
        if client is None or tor is None:
            sys.exit("LLM Tim A belum dikonfigurasi atau TOR tidak terbaca.")
        bagian = TIM_A_CRITERIA[args.kode]["bagian"]
        group = [entry for entry in checklist
                 if TIM_A_CRITERIA.get(entry.get("display_code") or "", {}).get("bagian") == bagian and entry.get("enabled", True)]
        if not args.tanpa_prompt:
            print(f"{LINE}\nSISTEM\n{LINE}\n{tim_a.system_prompt(bagian)}")
            if tor.tim_a is not None:  # pesan Tim A (tor_rab_checklist); butir tanpa judul diputus aturan
                unit = tor.tim_a.unit_for(TIM_A_CRITERIA[code]["tim_a_code"] for code in tim_a.groups()[bagian])
                user = "(tidak dikirim ke model: semua butir diputus aturan)" if unit is None else (
                    unit.message + (tim_a.rab_block(tim_a.rab_total(rab)) if tim_a.RAB_BAGIAN in unit.codes else ""))
            else:
                content, _ = tim_a.content_for(bagian, tor)
                user = tim_a.user_prompt(bagian, *tim_a.identity(snapshot, rab, extraction.identity), content, tim_a.rab_total(rab))
            print(f"{LINE}\nPENGGUNA\n{LINE}\n{user}")
        results = tim_a.review_group(bagian, group, tor, snapshot, rab, client, trace, extraction.identity)
    else:
        if not tim_b.is_tim_b_item(item):
            sys.exit(f"Item {args.kode} bukan item LLM (cara periksa: {item.get('method')}).")
        client = get_llm_client("b")
        if client is None:
            sys.exit("LLM Tim B belum dikonfigurasi.")
        references = []
        if item.get("method") == "llm_rag" and tor is not None:
            references = review_references.retrieve_for_item(item, tor, fiscal_year)
            print(f"Potongan acuan: {len(references)}")
        if not args.tanpa_prompt:
            profile = tim_b.prompt_profile(client)
            print(f"{LINE}\nSISTEM (profil {profile.name})\n{LINE}\n{profile.system}")
            for aspect in aspects_for(item, profile.texts):  # satu prompt per aspek (II.B.1: 5W+1H)
                blocks = tim_b.build_evidence(item, aspect, tor, rab, references)
                print(f"{LINE}\nPENGGUNA ({aspect.label(args.kode)})\n{LINE}\n{tim_b.user_prompt(snapshot, args.kode, aspect, blocks)}")
        results = [tim_b.review_item(item, tor, rab, snapshot, client, references, trace)]

    show_attempts(trace)
    print(f"{LINE}\nHASIL\n{LINE}")
    for result in results:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
