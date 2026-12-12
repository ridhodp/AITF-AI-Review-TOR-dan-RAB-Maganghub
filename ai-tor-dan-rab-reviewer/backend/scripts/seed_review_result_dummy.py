"""Isi hasil review AI contoh agar halaman Verifikasi bisa dicoba tanpa pipeline AI.

Hanya untuk development dan demo. Selama ekstraksi Tim 1 dan penilaian substansi
masih stub, review asli selalu berakhir ``gagal``, sehingga ROCAN tidak pernah
sampai ke halaman Verifikasi. Skrip ini menjalankan **orkestrator asli**
(``run_review``) dengan tahap tiruan, jadi bentuk ``hasil_ai``/``hasil_final``,
tahap pipeline, dan perubahan status sama persis dengan jalur asli. Worker Celery
tidak diperlukan.

Isi penilaian palsu dan diberi penanda "(contoh)": item bergantian Sesuai,
Tidak Sesuai, dan sesekali Terjadi Kesalahan; kategori direkomendasikan ke
kategori aktif berikutnya. Run ditandai ``"dummy": true`` di ``provenance``.

Pengajuan yang bisa dipakai:
- ``menunggu_review`` atau ``gagal``: dibuatkan run baru (butuh checklist aktif).
- ``dalam_proses``: run yang belum mulai dipakai langsung; run yang macet di
  tengah digagalkan dulu, lalu dibuatkan run baru.

Contoh (dari root repository, tanpa worker dan tanpa rebuild):
    docker compose run --rm --no-deps -v "$PWD/backend:/app" api \\
        python scripts/seed_review_result_dummy.py --konfirmasi
    ... python scripts/seed_review_result_dummy.py --konfirmasi --request-id <uuid>

Tanpa ``--request-id`` dipakai pengajuan terbaru yang berstatus salah satu di atas.
``--konfirmasi`` wajib: proyek ini tidak punya penanda lingkungan production, jadi
skrip tidak boleh bisa berjalan tanpa disengaja.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.models.review_request import ReviewRequest, ReviewRequestStatus  # noqa: E402
from app.models.review_run import PipelineStageEnum as Stage, PipelineStageStatus, ReviewRun  # noqa: E402
from app.schemas.result import ERROR_STATUS  # noqa: E402
from app.services import review_orchestrator as orch  # noqa: E402
from app.services.review_trigger import ReviewScheduler  # noqa: E402

USABLE = (ReviewRequestStatus.MENUNGGU_REVIEW, ReviewRequestStatus.DALAM_PROSES, ReviewRequestStatus.GAGAL)
NOT_OK = "Tidak Sesuai atau perlu revisi"
INTERRUPTED_MESSAGE = "Run dihentikan dan diganti hasil contoh (seed_review_result_dummy)"


class SeedError(Exception):
    """Pengajuan tidak bisa diisi hasil contoh; pesannya ditampilkan ke pengguna."""


# ---------------------------------------------------------------------------
# Tahap tiruan
# ---------------------------------------------------------------------------

def dummy_verdict(item: dict[str, Any], position: int) -> dict[str, Any]:
    """Penilaian contoh untuk satu item. ``position`` = urutan item di checklist (mulai 0)."""
    question = item.get("criterion") or item.get("display_code") or "item ini"
    base = {"item_id": item["item_id"], "calculation": None, "error_reason": None}
    if position % 9 == 7:
        return {**base, "status": ERROR_STATUS, "explanation": "", "recommendation": None, "evidence": [],
                "error_reason": "(contoh) Model tidak memberikan jawaban yang valid"}
    quote = {"source": "tor", "page": position % 5 + 1, "quote": f"(contoh) Kutipan dokumen untuk {item.get('display_code')}"}
    if position % 4 == 1:
        return {**base, "status": NOT_OK, "evidence": [quote],
                "explanation": f"(contoh) Dokumen belum memenuhi: {question}",
                "recommendation": "(contoh) Lengkapi bagian ini sesuai kriteria checklist."}
    return {**base, "status": "Sesuai", "evidence": [quote], "recommendation": None,
            "explanation": f"(contoh) Dokumen sudah memenuhi: {question}"}


def _extraction(db: Session, ctx: orch.PipelineContext) -> None:
    ctx.extracted = {"schema_version": "dummy", "tor": {}, "rab": {}, "format_check": None}


def _nothing(db: Session, ctx: orch.PipelineContext) -> None:
    pass


def _by_owner(stage: Stage):
    def run(db: Session, ctx: orch.PipelineContext) -> None:
        position = {item["item_id"]: index for index, item in enumerate(ctx.screening_1)}
        ctx.results[stage] = [dummy_verdict(item, position[item["item_id"]]) for item in ctx.items_for(stage)]
    return run


def _categorization(db: Session, ctx: orch.PipelineContext) -> None:
    """Rekomendasikan kategori aktif setelah klaim Satker (atau klaimnya sendiri bila tidak ada)."""
    codes = [category["code"] for category in ctx.screening_2]
    claimed = ctx.request.proposal_category
    claimed = getattr(claimed, "value", claimed)
    following = codes[codes.index(claimed) + 1:] if claimed in codes else codes
    recommended = following[0] if following else claimed
    ctx.screening_2_result = {
        "recommended_category": recommended,
        "status": "Sesuai" if recommended == claimed else NOT_OK,
        "explanation": "(contoh) Rekomendasi kategori dari data contoh, bukan dari model AI.",
        "evidence": [],
    }


DUMMY_STAGES: dict[Stage, orch.StageFn] = {
    Stage.EXTRACTION: _extraction,
    Stage.FORMAT_CHECK: _by_owner(Stage.FORMAT_CHECK),
    Stage.SECTIONING: _nothing,
    Stage.REFERENCE_TABLE_CHECK: _by_owner(Stage.REFERENCE_TABLE_CHECK),
    Stage.RETRIEVAL: _nothing,
    Stage.SUBSTANCE_ASSESSMENT: _by_owner(Stage.SUBSTANCE_ASSESSMENT),
    Stage.CATEGORIZATION: _categorization,
}


# ---------------------------------------------------------------------------
# Memilih pengajuan dan run
# ---------------------------------------------------------------------------

def find_request(db: Session, request_id: str | None) -> ReviewRequest:
    if request_id:
        request = db.get(ReviewRequest, request_id)
        if request is None:
            raise SeedError(f"Pengajuan {request_id} tidak ditemukan")
        if request.status not in USABLE:
            raise SeedError(f"Status pengajuan {request.status.value}; hanya bisa dari "
                            + ", ".join(status.value for status in USABLE))
        return request
    request = db.scalar(select(ReviewRequest).where(ReviewRequest.status.in_(USABLE))
                        .order_by(ReviewRequest.submitted_at.desc()).limit(1))
    if request is None:
        raise SeedError("Tidak ada pengajuan berstatus " + ", ".join(status.value for status in USABLE))
    return request


def _latest_run(db: Session, request: ReviewRequest) -> ReviewRun | None:
    return db.scalar(select(ReviewRun).where(ReviewRun.review_request_id == request.id)
                     .order_by(ReviewRun.started_at.desc(), ReviewRun.id.desc()).limit(1))


def prepare_run(db: Session, request: ReviewRequest) -> ReviewRun:
    """Run yang siap dijalankan orkestrator: belum selesai dan semua tahapnya ``menunggu``."""
    if request.status == ReviewRequestStatus.DALAM_PROSES:
        run = _latest_run(db, request)
        if run is not None and all(stage.status == PipelineStageStatus.MENUNGGU for stage in run.stages):
            return _mark_dummy(db, run)
        if run is not None:
            # Macet di tengah: gagalkan dengan cara yang sama seperti saat worker mati.
            orch.fail_interrupted_runs(db, INTERRUPTED_MESSAGE, run_id=run.id)
            db.refresh(request)
    run = ReviewScheduler().create_run(db, request)
    if run is None:  # create_run tidak mengubah apa pun bila checklist aktif belum ada
        raise SeedError("Belum ada checklist aktif; isi halaman Checklist atau jalankan scripts/import_checklist.py")
    db.flush()
    return _mark_dummy(db, run)


def _mark_dummy(db: Session, run: ReviewRun) -> ReviewRun:
    run.provenance = {**(run.provenance or {}), "dummy": True}  # ditugaskan ulang agar JSONB tersimpan
    db.commit()
    return run


def seed(db: Session, request_id: str | None = None) -> dict[str, Any]:
    """Isi hasil contoh untuk satu pengajuan. Mengembalikan ringkasan untuk dicetak."""
    request = find_request(db, request_id)
    run = prepare_run(db, request)
    orch.run_review(db, run.id, DUMMY_STAGES)
    db.refresh(request)
    if request.status != ReviewRequestStatus.SIAP_DIVERIFIKASI:
        raise SeedError(f"Run contoh tidak selesai (status {request.status.value}); lihat log di atas")
    counts: dict[str, int] = {}
    for item in request.hasil_review.hasil_ai["items"]:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"request_id": str(request.id), "title": request.title, "counts": counts,
            "screening_2": request.hasil_review.hasil_ai["screening_2"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isi hasil review AI contoh (development/demo).")
    parser.add_argument("--request-id", help="ID pengajuan (bawaan: pengajuan terbaru yang bisa dipakai)")
    parser.add_argument("--konfirmasi", action="store_true",
                        help="Wajib: menyatakan sadar bahwa hasil AI yang ditulis adalah data palsu")
    args = parser.parse_args(argv)
    if not args.konfirmasi:
        print("Ditolak: skrip ini menulis hasil AI PALSU. Tambahkan --konfirmasi bila memang disengaja.",
              file=sys.stderr)
        return 2

    db = SessionLocal()
    try:
        summary = seed(db, args.request_id)
    except SeedError as exc:
        print(f"Gagal: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    counts = ", ".join(f"{status}: {total}" for status, total in sorted(summary["counts"].items()))
    s2 = summary["screening_2"]
    print(f"Pengajuan \"{summary['title']}\" ({summary['request_id']}) sekarang siap_diverifikasi.")
    print(f"Item: {counts}")
    print(f"Kategori: klaim {s2.get('claimed_category')}, rekomendasi {s2.get('recommended_category')} ({s2.get('status')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
