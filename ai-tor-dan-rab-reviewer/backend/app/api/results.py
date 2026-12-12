"""Endpoint hasil review untuk verifikasi ROCAN dan tampilan Satker (kontrak §3.6).

Router ini hanya mengurus HTTP: siapa yang boleh, dan menerjemahkan exception
service menjadi kode status. Aturannya ada di ``app.services.result_service``.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rbac import get_current_user, require_role
from app.models.hasil_review import HasilReview
from app.models.review_request import ReviewRequestStatus
from app.models.user import UserRole
from app.schemas.result import (
    ERROR_STATUS,
    FinalizeRequest,
    HasilFinal,
    ResultEditEntry,
    ResultFinalUpdate,
    ReviewResultResponse,
    SatkerResultResponse,
)
from app.services import result_service
from app.services.result_service import ResultConflict, ResultInvalid, ResultNotFound
from app.services.review_request_service import get_readable_request

router = APIRouter(prefix="/review-requests", tags=["review-results"])

_NOT_AVAILABLE = "Hasil review belum tersedia"
_ERRORS = {
    401: {"description": "Token tidak ada atau tidak valid"},
    403: {"description": "Peran tidak diizinkan"},
    404: {"description": "Pengajuan tidak ditemukan / bukan milik Anda, atau hasil belum tersedia"},
}


def _hasil_final(hasil: HasilReview) -> HasilFinal:
    last = result_service.last_final_edit(hasil)
    return HasilFinal(
        items=result_service.final_items(hasil),
        final_category=hasil.final_category,
        category_note=(hasil.hasil_final or {}).get(result_service.CATEGORY_NOTE_FIELD),
        revision=hasil.final_revision,
        updated_by=last.changed_by if last else None,
        updated_at=last.changed_at if last else None,
    )


def _finalization_note(hasil: HasilReview) -> str | None:
    """Catatan ROCAN saat finalisasi (baris riwayat ``finalization``); dilihat ROCAN dan Satker."""
    entry = next((e for e in reversed(hasil.edit_history) if e.field == result_service.FINALIZATION_FIELD), None)
    return entry.change_reason if entry else None


def _rocan_view(hasil: HasilReview) -> ReviewResultResponse:
    run = hasil.run
    hasil_ai, final = hasil.hasil_ai, _hasil_final(hasil)
    if settings.RAG_REFERENCES_DISPLAY == "dikutip":
        hasil_ai = result_service.without_references(hasil_ai)
        final.items = result_service.without_references({"items": final.items})["items"]
    return ReviewResultResponse(
        review_request_id=hasil.review_request_id,
        run_id=run.id,
        checklist_version_id=run.checklist_version_id,
        extraction_path=run.extraction_path,
        provenance=run.provenance,
        hasil_ai=hasil_ai,
        hasil_final=final,
        decision=hasil.decision,
        finalized_at=hasil.finalized_at,
        finalization_note=_finalization_note(hasil),
    )


def _criteria(hasil: HasilReview) -> dict[str, str]:
    """Teks pertanyaan butir dari versi checklist yang dipakai review ini. Satker tidak membaca endpoint checklist
    (khusus ROCAN), jadi pertanyaan butir hasilnya sendiri dikirim bersama hasil."""
    version = getattr(hasil.run, "checklist_version", None)
    rows = getattr(version, "screening_1_items", None) or []
    return {str(row["item_id"]): row["criterion"] for row in rows
            if isinstance(row, dict) and row.get("item_id") and isinstance(row.get("criterion"), str) and row["criterion"].strip()}


def _with_criteria(items: list[dict], criteria: dict[str, str]) -> list[dict]:
    return [{**item, "criterion": criteria[key]} if (key := str(item.get("item_id"))) in criteria else item for item in items]


AI_CATEGORY_FIELDS = ("claimed_category", "recommended_category", "status", "explanation", "evidence")
AI_CATEGORY_ERROR_TEXT = "Kategori belum dapat ditentukan secara otomatis."


def _ai_category(hasil: HasilReview) -> dict | None:
    """Rekomendasi kategori AI untuk Satker; alasan teknis kegagalan diganti kalimat umum."""
    screening_2 = (hasil.hasil_ai or {}).get("screening_2")
    if not isinstance(screening_2, dict):
        return None
    category = {name: screening_2.get(name) for name in AI_CATEGORY_FIELDS}
    category["evidence"] = category["evidence"] or []
    if category["status"] == ERROR_STATUS:
        category.update(recommended_category=None, explanation=AI_CATEGORY_ERROR_TEXT, evidence=[])
    return category


def _satker_view(hasil: HasilReview, request) -> SatkerResultResponse:
    criteria = _criteria(hasil)
    if hasil.finalized_at is not None:
        final = _hasil_final(hasil)
        final.items = _with_criteria(result_service.satker_items(final.items), criteria)
        return SatkerResultResponse(
            review_request_id=hasil.review_request_id, verified=True, hasil_final=final,
            decision=hasil.decision, finalized_at=hasil.finalized_at, finalization_note=_finalization_note(hasil),
            ai_category=_ai_category(hasil),
        )
    if request.status != ReviewRequestStatus.SIAP_DIVERIFIKASI:
        raise HTTPException(status_code=404, detail=_NOT_AVAILABLE)
    # Belum diverifikasi: tampilkan hasil AI apa adanya, bukan suntingan ROCAN yang belum final.
    ai_items = (hasil.hasil_ai or {}).get("items", [])
    return SatkerResultResponse(
        review_request_id=hasil.review_request_id, verified=False,
        hasil_final=HasilFinal(items=_with_criteria(result_service.satker_items(ai_items), criteria), final_category=None,
                               revision=0, updated_by=None, updated_at=None),
        decision=None, finalized_at=None, ai_category=_ai_category(hasil),
    )


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


@router.get(
    "/{request_id}/result",
    response_model=ReviewResultResponse | SatkerResultResponse,
    responses=_ERRORS,
)
def get_result(request_id: UUID, user=Depends(get_current_user), db: Session = Depends(get_db)):
    """**Hasil review satu pengajuan.**

    - ROCAN: hasil AI dan hasil final berdampingan, beserta provenance.
    - Satker pemilik: tanpa hasil AI mentah dan provenance. Sejak status `siap_diverifikasi`
      Satker melihat hasil AI apa adanya (`verified = false`, tanpa kategori final); setelah
      finalisasi yang tampil hasil final dan keputusan (`verified = true`). Di luar itu 404.
    """
    request = get_readable_request(db, request_id, user)
    try:
        hasil = result_service.get_result(request)
    except ResultNotFound as exc:
        raise _not_found(exc)

    if user.role == UserRole.ROCAN:
        return _rocan_view(hasil)
    return _satker_view(hasil, request)


@router.patch(
    "/{request_id}/result/final",
    response_model=ReviewResultResponse,
    responses={
        **_ERRORS,
        409: {"description": "Status bukan siap_diverifikasi, atau expected_revision tidak cocok"},
        422: {"description": "Item tidak ada, status selain Sesuai/Tidak Sesuai, rocan_note kosong saat berbeda dari AI, atau isi tidak valid"},
    },
)
def update_final_result(
    request_id: UUID,
    body: ResultFinalUpdate,
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    """**Simpan penilaian ROCAN sebagai draf** (optimistic concurrency).

    Kirim `expected_revision` sesuai `hasil_final.revision` yang terakhir dibaca.
    Bila pengguna lain sudah menyimpan lebih dulu, permintaan ditolak 409 dan
    perlu dimuat ulang. Per item ROCAN mengirim `status` (`Sesuai` atau `Tidak Sesuai
    atau perlu revisi`; item menjadi `checked`) dan/atau `rocan_note`. Tulisan AI tidak
    bisa diubah. `rocan_note` wajib bila penilaian ROCAN berbeda dari hasil AI.
    Setiap perubahan tercatat di riwayat.
    """
    get_readable_request(db, request_id, user)
    try:
        hasil = result_service.update_final(db, request_id, user, body)
    except ResultNotFound as exc:
        raise _not_found(exc)
    except ResultConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ResultInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db.commit()
    db.refresh(hasil)
    return _rocan_view(hasil)


@router.get(
    "/{request_id}/result/history",
    response_model=list[ResultEditEntry],
    responses=_ERRORS,
)
def get_result_history(request_id: UUID, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Riwayat perubahan hasil final**, dari yang paling lama."""
    request = get_readable_request(db, request_id, user)
    try:
        hasil = result_service.get_result(request)
    except ResultNotFound as exc:
        raise _not_found(exc)
    return sorted(hasil.edit_history, key=lambda e: (e.revision, e.changed_at))


@router.post(
    "/{request_id}/finalize",
    response_model=ReviewResultResponse,
    responses={
        **_ERRORS,
        409: {"description": "Status bukan siap_diverifikasi (mis. sudah difinalisasi)"},
        422: {"description": "decision atau final_category tidak valid, atau ada item gagal dinilai AI yang belum dinilai ROCAN"},
    },
)
def finalize_result(
    request_id: UUID,
    body: FinalizeRequest,
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    """**Finalisasi oleh ROCAN.**

    Status pengajuan berpindah ke `selesai_revisi` atau `selesai_disetujui`
    sesuai `decision`, lalu hasil final terkunci dan terlihat oleh Satker.
    `note` disimpan di riwayat (`field = "finalization"`).
    """
    get_readable_request(db, request_id, user)
    try:
        hasil = result_service.finalize(db, request_id, user, body)
    except ResultNotFound as exc:
        raise _not_found(exc)
    except ResultConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ResultInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db.commit()
    db.refresh(hasil)
    return _rocan_view(hasil)


@router.post(
    "/{request_id}/verification-without-ai",
    response_model=ReviewResultResponse,
    status_code=201,
    responses={
        **_ERRORS,
        409: {"description": "Status pengajuan bukan gagal"},
    },
)
def start_verification_without_ai(
    request_id: UUID,
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    """**Verifikasi tanpa AI** untuk pengajuan `gagal` (khusus ROCAN).

    Dipakai bila review AI gagal (mis. tahap AI belum tersedia) dan ROCAN memilih
    menilai sendiri alih-alih menjalankan ulang. Hasil review dibuat dari checklist
    run yang gagal; setiap item berstatus `Terjadi Kesalahan pada proses` dengan
    alasan kegagalannya dan wajib dinilai ROCAN sebelum finalisasi. Pengajuan menjadi
    `siap_diverifikasi`. Tercatat di riwayat (`field = "without_ai"`).
    """
    get_readable_request(db, request_id, user)
    try:
        hasil = result_service.start_without_ai(db, request_id, user)
    except ResultNotFound as exc:
        raise _not_found(exc)
    except ResultConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    db.commit()
    db.refresh(hasil)
    return _rocan_view(hasil)
