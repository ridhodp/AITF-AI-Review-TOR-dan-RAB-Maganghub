"""Aturan bisnis hasil review: membaca, mengedit hasil final, dan riwayatnya (kontrak §3.6).

Service ini tidak tahu soal HTTP. Pelanggaran aturan dilempar sebagai exception
khusus yang diterjemahkan router menjadi 404/409/422.

Aturan penting:
- ``hasil_ai`` tidak pernah ditulis di sini (PRD FR-VER-01).
- Penulisan mengunci baris ``review_requests`` lebih dulu, sehingga edit dan
  finalisasi pada pengajuan yang sama diproses bergantian.
- ``hasil_final`` adalah JSONB: SQLAlchemy tidak mendeteksi perubahan di dalam
  dict, jadi nilainya disalin, diubah, lalu ditugaskan ulang.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from sqlalchemy import select

from app.models.category import Category
from app.models.hasil_review import HasilFinalEdit, HasilReview
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.review_run import PipelineStageEnum, PipelineStageStatus, ReviewRun
from app.schemas.result import ERROR_STATUS, FinalizeRequest, ResultFinalUpdate

from app.services import review_orchestrator as orch
from app.services.review_request_service import transition_status

SATKER_ERROR_TEXT = "Butir ini belum dapat diperiksa secara otomatis."

FINAL_CATEGORY_FIELD = "final_category"
CATEGORY_NOTE_FIELD = "category_note"  # catatan ROCAN untuk kategori final, di hasil_final
FINALIZATION_FIELD = "finalization"
WITHOUT_AI_FIELD = "without_ai"
INTERNAL_FIELDS = {"checked", "review", "needs_check", "references"}


def satker_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Salinan item untuk Satker.

    - Alasan kesalahan teknis diganti kalimat umum.
    - Penanda kerja ROCAN dibuang: ``checked`` (sudah dinilai), ``review`` (tanda lama sebelum
      ``checked``), ``needs_check`` (hasil AI perlu diperiksa ROCAN), dan ``references`` (acuan hasil pencarian). Catatan ROCAN (``rocan_note``) tetap dikirim.
    """
    copies = [{key: value for key, value in item.items() if key not in INTERNAL_FIELDS} for item in items]
    return [{**item, "error_reason": SATKER_ERROR_TEXT} if item.get("error_reason") else item for item in copies]


REFERENCES_FIELD = "references"


def without_references(hasil: dict[str, Any] | None) -> dict[str, Any] | None:
    """Salinan hasil tanpa daftar acuan hasil pencarian, di butir maupun kategorisasi (``RAG_REFERENCES_DISPLAY=dikutip``).
    Acuan yang dikutip AI tetap ada di bukti."""
    if not isinstance(hasil, dict):
        return hasil
    shown = {**hasil, "items": [{key: value for key, value in item.items() if key != REFERENCES_FIELD}
                                for item in hasil.get("items") or []]}
    if isinstance(hasil.get("screening_2"), dict):
        shown["screening_2"] = {key: value for key, value in hasil["screening_2"].items() if key != REFERENCES_FIELD}
    return shown


class ResultNotFound(LookupError):
    """Pengajuan belum punya hasil review (pipeline belum selesai)."""


class ResultConflict(Exception):
    """Status atau revisi tidak mengizinkan operasi ini (409)."""


class ResultInvalid(ValueError):
    """Isi permintaan bertentangan dengan hasil yang tersimpan (422)."""


def get_result(request: ReviewRequest) -> HasilReview:
    hasil = request.hasil_review
    if hasil is None:
        raise ResultNotFound("Hasil review belum tersedia")
    return hasil


def final_items(hasil: HasilReview) -> list[dict[str, Any]]:
    """Item hasil final; bila pipeline belum membuat salinannya, mulai dari hasil AI."""
    source = hasil.hasil_final if hasil.hasil_final is not None else hasil.hasil_ai
    return list((source or {}).get("items", []))


def last_final_edit(hasil: HasilReview) -> HasilFinalEdit | None:
    edits = [e for e in hasil.edit_history if e.field != FINALIZATION_FIELD]
    return max(edits, key=lambda e: (e.revision, e.changed_at), default=None)


def lock_request(db: Session, request_id) -> ReviewRequest:
    """Kunci baris pengajuan sampai commit dan baca ulang nilainya dari database."""
    request = db.get(ReviewRequest, request_id, with_for_update=True, populate_existing=True)
    if request is None:
        raise ResultNotFound("Permintaan review tidak ditemukan")
    return request


def _require_verifiable(request: ReviewRequest) -> None:
    if request.status != ReviewRequestStatus.SIAP_DIVERIFIKASI:
        raise ResultConflict(
            f"Hasil hanya dapat diubah saat status siap_diverifikasi (status sekarang: {request.status.value})"
        )


def _require_category(db: Session, code: str) -> None:
    if db.get(Category, code) is None:
        raise ResultInvalid("Kategori final tidak ditemukan")


def update_final(db: Session, request_id, user, body: ResultFinalUpdate) -> HasilReview:
    """Terapkan edit ROCAN ke ``hasil_final`` dan catat setiap field yang berubah.

    Edit yang tidak mengubah nilai apa pun tidak menaikkan revisi dan tidak
    dicatat di riwayat.
    """
    request = lock_request(db, request_id)
    hasil = get_result(request)
    _require_verifiable(request)
    if body.expected_revision != hasil.final_revision:
        raise ResultConflict(
            f"Hasil sudah diubah pengguna lain (revisi {hasil.final_revision}); muat ulang lalu ulangi"
        )

    final = copy.deepcopy(hasil.hasil_final) if hasil.hasil_final is not None else {}
    final["items"] = copy.deepcopy(final_items(hasil))
    by_id = {str(item.get("item_id")): item for item in final["items"]}
    ai_status = {str(item.get("item_id")): item.get("status") for item in (hasil.hasil_ai or {}).get("items", [])}

    changes: list[tuple[Any, str, Any, Any, str | None]] = []  # (item_id, field, old, new, reason)
    for edit in body.items:
        item = by_id.get(str(edit.item_id))
        if item is None:
            raise ResultInvalid(f"Item {edit.item_id} tidak ada pada hasil review ini")

        requested: dict[str, Any] = {}
        if "status" in edit.model_fields_set:
            requested["status"] = edit.status
            requested["checked"] = True
            if item.get("error_reason"):
                # Alasan kesalahan proses tidak berlaku lagi setelah ROCAN menilai item ini.
                requested["error_reason"] = None
        if "rocan_note" in edit.model_fields_set:
            requested["rocan_note"] = edit.rocan_note

        updated = [(field, item.get(field), new) for field, new in requested.items() if new != item.get(field)]
        for field, _, new in updated:
            item[field] = new
        ai = ai_status.get(str(edit.item_id))
        if item.get("checked") and ai != ERROR_STATUS and item.get("status") != ai and not item.get("rocan_note"):
            # Tidak setuju dengan AI harus beralasan; item yang gagal dinilai AI tidak punya penilaian untuk dibantah.
            raise ResultInvalid(f"rocan_note wajib diisi karena penilaian ROCAN pada item {edit.item_id} berbeda dari hasil AI")
        # Catatan ROCAN menjadi alasan di riwayat untuk perubahan lain pada item yang sama.
        reason = item.get("rocan_note")
        changes += [(edit.item_id, field, old, new, None if field == "rocan_note" else reason) for field, old, new in updated]

    if "category_note" in body.model_fields_set:
        old_note, new_note = final.get(CATEGORY_NOTE_FIELD), body.category_note or None
        if new_note != old_note:
            final[CATEGORY_NOTE_FIELD] = new_note
            changes.append((None, CATEGORY_NOTE_FIELD, old_note, new_note, None))

    if body.final_category is not None and body.final_category != hasil.final_category:
        _require_category(db, body.final_category)
        old = hasil.final_category if hasil.final_category else None
        changes.append((None, FINAL_CATEGORY_FIELD, old, body.final_category, None))
        hasil.final_category = body.final_category

    if not changes:
        return hasil

    revision = hasil.final_revision + 1
    hasil.hasil_final = final  # tugaskan ulang agar JSONB benar-benar tersimpan
    hasil.final_revision = revision
    now = datetime.now(timezone.utc)
    for item_id, field, old, new, reason in changes:
        hasil.edit_history.append(HasilFinalEdit(
            revision=revision, item_id=item_id, field=field, old_value=old, new_value=new,
            change_reason=reason, changed_by=user.id, changed_at=now,
        ))
    db.flush()
    return hasil


def finalize(db: Session, request_id, user, body: FinalizeRequest) -> HasilReview:
    """Kunci keputusan ROCAN dan pindahkan status pengajuan ke ``selesai_*``.

    Setelah ini ``hasil_final`` tidak bisa diedit lagi karena status sudah bukan
    ``siap_diverifikasi``. Keputusan, kategori, dan catatan dicatat sebagai satu
    baris riwayat ``finalization``. Notifikasi dan sampel kurasi tidak dibuat di
    sini (notifikasi di luar scope; kurasi = task 19).
    """
    request = lock_request(db, request_id)
    hasil = get_result(request)
    if request.status != ReviewRequestStatus.SIAP_DIVERIFIKASI:
        raise ResultConflict(
            f"Hasil hanya dapat difinalisasi saat status siap_diverifikasi (status sekarang: {request.status.value})"
        )
    category = body.final_category or hasil.final_category
    if not category:
        raise ResultInvalid("Kategori final belum ditetapkan; pilih di bagian Pengecekan kategori lalu simpan draf")
    _require_category(db, category)
    unassessed = [str(item.get("display_code") or item.get("item_id"))
                  for item in final_items(hasil) if item.get("status") == ERROR_STATUS]
    if unassessed:
        # Satker tidak boleh menerima "Terjadi Kesalahan": item yang gagal dinilai AI wajib dinilai ROCAN.
        raise ResultInvalid("Item berikut gagal dinilai AI dan belum dinilai ROCAN: " + ", ".join(unassessed))

    if hasil.hasil_final is None:
        # Satker hanya melihat hasil_final, jadi pastikan salinannya ada sebelum dibuka.
        hasil.hasil_final = {"items": copy.deepcopy(final_items(hasil))}

    now = datetime.now(timezone.utc)
    hasil.edit_history.append(HasilFinalEdit(
        revision=hasil.final_revision, item_id=None, field=FINALIZATION_FIELD,
        old_value={"final_category": hasil.final_category if hasil.final_category else None},
        new_value={"decision": body.decision.value, "final_category": category},
        change_reason=body.note, changed_by=user.id, changed_at=now,
    ))
    hasil.decision = body.decision
    hasil.final_category = category
    hasil.finalized_by = user.id
    hasil.finalized_at = now
    # Nilai FinalDecision sengaja sama dengan status tujuan (selesai_revisi / selesai_disetujui).
    transition_status(request, ReviewRequestStatus(body.decision.value))
    db.flush()
    return hasil


def _failure_reason(run: ReviewRun) -> str:
    """Kalimat alasan untuk setiap item: tahap yang gagal dan pesannya, dari run yang gagal."""
    order = list(PipelineStageEnum)
    stages = sorted(run.stages, key=lambda stage: order.index(stage.stage))
    failed = next((s for s in stages if s.status == PipelineStageStatus.GAGAL), None)
    # Gagal dijadwalkan: tidak ada tahap gagal, pesannya ditempel di tahap pertama.
    noted = failed or next((s for s in stages if s.message), None)
    if noted is None:
        where = "Review AI gagal"
    else:
        where = f"Review AI gagal pada tahap {orch.STAGE_LABELS[noted.stage]}"
        if noted.message:
            where += f" ({noted.message.rstrip('.')})"
    return f"{where}; item dinilai ROCAN tanpa AI."


def start_without_ai(db: Session, request_id, user) -> HasilReview:
    """Mulai verifikasi tanpa AI untuk pengajuan ``gagal``.

    Hasil review dibuat dari run terakhir yang gagal (checklist dan kategori yang sama
    dengan saat review dimulai), lewat agregasi orkestrator: setiap item menjadi
    ``Terjadi Kesalahan pada proses`` dengan alasan kegagalan, sehingga ROCAN wajib
    menilainya sebelum finalisasi. ``hasil_ai`` berisi hasil apa adanya: AI tidak menilai apa pun.
    Pengajuan menjadi ``siap_diverifikasi``; ``retry-review`` tidak berlaku lagi.
    """
    request = lock_request(db, request_id)
    if request.status != ReviewRequestStatus.GAGAL:
        raise ResultConflict(
            f"Verifikasi tanpa AI hanya untuk pengajuan berstatus gagal (status sekarang: {request.status.value})"
        )
    # Status gagal hanya dicapai dari run yang gagal, dan hasil review hanya dibuat oleh run yang berhasil:
    # pengajuan gagal selalu punya run dan belum punya hasil.
    run = db.scalar(select(ReviewRun).where(ReviewRun.review_request_id == request.id)
                    .order_by(ReviewRun.started_at.desc(), ReviewRun.id.desc()).limit(1))

    reason = _failure_reason(run)
    ctx = orch.PipelineContext(
        run=run, request=request,
        screening_1=[item for item in run.checklist_version.screening_1_items or [] if item.get("enabled", True)],
        screening_2=[c for c in (run.provenance or {}).get("categories", []) if c.get("is_active", True)],
    )
    # Tidak ada tahap yang menghasilkan apa pun: setiap item (dan Screening 2) membawa alasan yang sama.
    ctx.problems = {stage: reason for stage in PipelineStageEnum}
    hasil_ai = orch.build_hasil_ai(ctx, datetime.now(timezone.utc))
    hasil = HasilReview(
        review_request_id=request.id, run_id=run.id,
        hasil_ai=hasil_ai, hasil_final={"items": copy.deepcopy(hasil_ai["items"])},
    )
    db.add(hasil)
    hasil.edit_history.append(HasilFinalEdit(
        revision=0, item_id=None, field=WITHOUT_AI_FIELD, old_value=None, new_value=True,
        change_reason=reason, changed_by=user.id, changed_at=datetime.now(timezone.utc),
    ))
    transition_status(request, ReviewRequestStatus.SIAP_DIVERIFIKASI)
    request.verified_without_ai = True
    db.flush()
    return hasil
