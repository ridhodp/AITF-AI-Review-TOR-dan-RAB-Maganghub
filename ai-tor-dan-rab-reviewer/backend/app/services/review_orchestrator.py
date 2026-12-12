"""Orkestrator pipeline review T1–T8 (task 17.4, PRD §7.4).

Orkestrator hanya mengatur **urutan dan pencatatan**: tahap mana berjalan,
item checklist mana dikirim ke tahap mana, dan apa yang terjadi bila sebuah tahap
gagal. Isi penilaian ada di modul milik tim AI (``ingestion_tor_rab``,
``app.services.review``) yang saat ini masih stub.

Aturan kegagalan:

- **Ekstraksi gagal** → seluruh review ``gagal`` (kontrak §4.3). Tanpa isi
  dokumen tidak ada yang bisa dinilai; ROCAN dapat ``retry-review``.
- **Tahap penilaian gagal** → hanya item milik tahap itu yang menjadi
  ``Terjadi Kesalahan pada proses``; tahap lain tetap berjalan. Tahap yang
  bergantung pada tahap gagal ikut ``dilewati``.
- **Agregasi** memastikan setiap item checklist punya tepat satu hasil
  (Property 2), lalu pengajuan menjadi ``siap_diverifikasi``.

Setiap perubahan status tahap di-commit langsung agar ``GET /progress``
memperlihatkan kemajuan yang benar-benar terjadi.
"""
from __future__ import annotations

import copy
import logging
import os
import tempfile
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.hasil_review import HasilReview
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.review_run import (
    ExtractionKind,
    ExtractionResult,
    PipelineStage,
    PipelineStageEnum as Stage,
    PipelineStageStatus,
    ReviewRun,
)
from app.schemas.checklist import AI_METHODS
from app.schemas.result import ERROR_STATUS
from app.core.config import settings
from app.services import ingestion_tor_rab
from app.services.ingestion_tor_rab.errors import ExtractionFailed
from app.services.reference_tables.versions import tables_in_use
from app.services.category_service import redirect_recommendation
from app.services.file_storage import get_file_storage_service
from app.services.llm import get_llm_client
from app.services.review import format as review_format
from app.services.review import kategorisasi, references as review_references, substansi, tim_a, tim_b
from app.services.review import dev_extraction
from app.services.review.documents import Extraction, ExtractionFormatError, parse_extraction
from app.services.review_request_service import transition_status

logger = logging.getLogger(__name__)

STAGE_ORDER = list(Stage)
VALID_STATUSES = {"Sesuai", "Tidak Sesuai atau perlu revisi", ERROR_STATUS}
ITEM_META_FIELDS = ("item_id", "display_code", "section", "inspection_type", "method", "executor")
RESULT_FIELDS = ("status", "explanation", "recommendation", "evidence", "calculation", "error_reason")
# Disalin hanya bila diisi tahapnya: ``needs_check`` = hasil AI dipakai, tetapi ROCAN diminta memeriksanya (mis. tanpa bukti);
# ``aspects`` = hasil per aspek butir banyak aspek Tim B (mis. 5W+1H), untuk tampilan ringkas;
# ``detail_table`` = tabel rincian Tim A butir IV.B-D (pop-up "Rincian");
# ``references`` = acuan hasil pencarian yang dikirim ke model (item ``llm_rag``), hanya untuk ROCAN.
OPTIONAL_RESULT_FIELDS = ("needs_check", "aspects", "detail_table", "references")

STAGE_LABELS = {
    Stage.EXTRACTION: "ekstraksi dokumen",
    Stage.FORMAT_CHECK: "pemeriksaan format (Lapis A)",
    Stage.SECTIONING: "pemetaan bagian dokumen",
    Stage.REFERENCE_TABLE_CHECK: "pemeriksaan tabel acuan",
    Stage.RETRIEVAL: "pencarian dokumen acuan",
    Stage.SUBSTANCE_ASSESSMENT: "penilaian substansi",
    Stage.CATEGORIZATION: "kategorisasi (Screening 2)",
    Stage.AGGREGATION: "penggabungan hasil",
}

# Tahap yang hasilnya dipakai tahap lain. Bila salah satu prasyarat tidak selesai,
# tahap itu dilewati: menjalankannya dengan bahan kosong hanya menghasilkan penilaian palsu.
# Penilaian substansi tidak menunggu retrieval: butir Tim A dan Tim B tanpa dokumen acuan tidak memerlukannya.
# Hanya item ``llm_rag`` yang butuh hasil retrieval, dan ia menjadi error sendiri bila tahap itu tidak selesai.
DEPENDS_ON: dict[Stage, tuple[Stage, ...]] = {
    Stage.RETRIEVAL: (Stage.SECTIONING,),
    Stage.SUBSTANCE_ASSESSMENT: (Stage.SECTIONING,),
    # Kategorisasi hanya membaca TOR (prompt Tim B), jadi tidak menunggu pencarian dokumen acuan.
    Stage.CATEGORIZATION: (Stage.SECTIONING,),
}

# Tahap yang dijalankan di thread lain begitu prasyaratnya (``DEPENDS_ON``) selesai, bersamaan dengan tahap-tahap
# berikutnya (tabel acuan, pencarian acuan, substansi), karena hanya menunggu model dan tidak memakai hasil tahap itu
# (lihat ``_start_alongside``). ``LLM_MAX_PARALLEL=1`` menjalankan semua tahap berurutan.
ALONGSIDE_SUBSTANCE = (Stage.CATEGORIZATION,)

# Tahap yang menilai item checklist; dilewati bila checklist tidak punya item untuknya.
ITEM_STAGES = (Stage.FORMAT_CHECK, Stage.REFERENCE_TABLE_CHECK, Stage.SUBSTANCE_ASSESSMENT)

UNROUTED_REASON = "Belum ada tahap pipeline yang memeriksa item ini"
STAGE_UNAVAILABLE_MESSAGE = "Tahap ini belum tersedia"
STAGE_ERROR_MESSAGE = "Terjadi kesalahan pada tahap ini"
NO_ITEMS_MESSAGE = "Tidak ada item checklist untuk tahap ini"
WORKER_LOST_MESSAGE = (
    "Review terhenti karena proses worker dimatikan, biasanya karena memori server habis; "
    "ROCAN dapat menjalankan ulang"
)
WORKER_RESTART_MESSAGE = "Review terhenti karena worker dimulai ulang (mis. saat deploy); ROCAN dapat menjalankan ulang"


def stage_for_item(item: Mapping[str, Any]) -> Stage | None:
    """Tahap yang menilai satu item checklist, atau ``None`` bila tidak ada.

    Item buatan ROCAN hanya diperiksa AI (``llm``/``llm_rag``), termasuk item format,
    sehingga selalu punya tahap. ``None`` tersisa untuk data lama yang dibuat sebelum
    aturan itu (``method = manual``, atau format tanpa Lapis A dengan ``rule``).
    """
    if item.get("method") == "manual":
        return None
    if item.get("executor") == "team1_lapis_a":
        return Stage.FORMAT_CHECK
    inspection_type = item.get("inspection_type")
    if inspection_type == "reference_table":
        return Stage.REFERENCE_TABLE_CHECK
    if inspection_type in ("substance", "tor_rab_alignment"):
        return Stage.SUBSTANCE_ASSESSMENT
    if inspection_type == "categorization":
        return Stage.CATEGORIZATION
    if item.get("method") in AI_METHODS:
        return Stage.SUBSTANCE_ASSESSMENT
    return None


class StageSkipped(Exception):
    """Dilempar tahap untuk menandai dirinya ``dilewati``. Pesannya harus aman ditampilkan.

    Contoh: ``format_check`` bernilai ``None`` pada jalur cadangan (FR-EXT-08),
    ``raise StageSkipped("hasil Lapis A tidak tersedia (jalur fallback)")``.
    """


@dataclass
class PipelineContext:
    """Bahan yang dioper dari satu tahap ke tahap berikutnya dalam satu run."""

    run: ReviewRun
    request: ReviewRequest
    screening_1: list[dict[str, Any]]
    # Kategori aktif saat review dimulai (code, name, description, traits, example, reference_types), dari run.provenance.
    screening_2: list[dict[str, Any]]
    extracted: dict[str, Any] | None = None
    # Hasil extract() yang sudah diperiksa (kontrak: docs/api/team-a-extraction.md).
    extraction: Extraction | None = None
    sections: list[dict[str, Any]] = field(default_factory=list)
    # Potongan dokumen acuan per item ``llm_rag`` (item_id -> Reference) dan alasan pencarian yang gagal.
    references: dict[str, list[review_references.Reference]] = field(default_factory=dict)
    retrieval_errors: dict[str, str] = field(default_factory=dict)
    # Versi komponen yang dipakai run ini; digabung ke ``run.provenance`` saat agregasi.
    provenance: dict[str, Any] = field(default_factory=dict)
    results: dict[Stage, list[dict[str, Any]]] = field(default_factory=dict)
    screening_2_result: dict[str, Any] | None = None
    # Tahap yang tidak selesai beserta alasan yang ditempelkan ke item miliknya.
    problems: dict[Stage, str] = field(default_factory=dict)

    def items_for(self, stage: Stage) -> list[dict[str, Any]]:
        return [item for item in self.screening_1 if stage_for_item(item) == stage]


StageFn = Callable[[Session, PipelineContext], None]


# ---------------------------------------------------------------------------
# Tahap bawaan: memanggil modul tim AI. Modul yang masih stub melempar NotImplementedError dan tercatat "belum tersedia".
# ---------------------------------------------------------------------------

@contextmanager
def _local_file(storage_key: str, suffix: str) -> Iterator[str]:
    """Salin PDF dari storage ke file sementara: ``extract()`` menerima path lokal."""
    content = get_file_storage_service().get_file(storage_key)
    handle, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(content)
        yield path
    finally:
        os.unlink(path)


def run_extraction(db: Session, ctx: PipelineContext) -> None:
    if settings.DEV_EXTRACTION_DIR:  # hanya uji lokal; PDF tidak dibaca
        logger.warning("Review run %s memakai berkas uji dari DEV_EXTRACTION_DIR, bukan ekstraksi Tim A", ctx.run.id)
        extracted = dev_extraction.extract_from_fixtures(settings.DEV_EXTRACTION_DIR, ctx.request.tor_filename)
    else:
        tables = tables_in_use(db)  # SBM/BAS untuk IV.B/IV.C: versi aktif ROCAN, selebihnya bawaan
        ctx.provenance["reference_tables"] = [
            {"jenis": table.table_type, "tahun": table.fiscal_year, "dasar_hukum": table.legal_basis,
             "versi": table.version_id or "bawaan"} for table in tables]
        with _local_file(ctx.request.tor_storage_key, ".pdf") as tor, _local_file(ctx.request.rab_storage_key, ".pdf") as rab:
            extracted = ingestion_tor_rab.extract(tor, rab, tables)
    extraction = parse_extraction(extracted)  # bentuk yang menyimpang dari kontrak menggagalkan tahap ini, bukan tahap hilir
    version = str(extracted.get("schema_version") or "")
    for kind in ExtractionKind:
        payload = extracted.get(kind.value)
        if payload is not None:
            db.add(ExtractionResult(run_id=ctx.run.id, kind=kind, schema_version=version, payload=payload))
    ctx.extracted = extracted
    ctx.extraction = extraction
    ctx.run.extraction_path = extraction.extraction_path
    ctx.provenance["extraction"] = {
        "path": extraction.extraction_path,
        "rab_parser_version": extraction.rab.parser_version if extraction.rab else None,
        "lapis_a_ruleset_version": extraction.format_check.ruleset_version if extraction.format_check else None,
        "warnings": list(extraction.warnings),
        # Identitas RO yang tertulis di TOR (dipakai prompt LLM Tim B); null bila TOR tidak memuatnya.
        "identitas": dict(extraction.identity.values) if extraction.identity else None,
        # Bahan penilaian I.M-I.R dari pipeline Tim A (pesan user per unit); disimpan agar scripts/replay_llm.py memakai pesan yang sama.
        "tim_a": extracted.get("tim_a"),
    }


def run_format_check(db: Session, ctx: PipelineContext) -> None:
    format_check = ctx.extraction.format_check if ctx.extraction else None
    if format_check is None:
        raise StageSkipped("hasil Lapis A tidak tersedia (jalur fallback)")
    ctx.results[Stage.FORMAT_CHECK] = review_format.run_format_check(format_check, ctx.items_for(Stage.FORMAT_CHECK),
                                                                  ctx.extraction.tor, ctx.extraction.rab)


def run_sectioning(db: Session, ctx: PipelineContext) -> None:
    """Catat bagian TOR yang akan dilihat tiap butir AI, dan butir yang judul bagiannya tidak ditemukan.

    Pemilihan bagian sendiri dilakukan saat butir dinilai (``TorDocument.select``); di sini hanya pemeriksaan awal
    agar ROCAN dan pengembang tahu butir mana yang bahannya meragukan (judul TOR tidak dikenali).
    """
    tor = ctx.extraction.tor if ctx.extraction else None
    unmatched: list[str] = []
    for item in ctx.items_for(Stage.SUBSTANCE_ASSESSMENT):
        keys = (item.get("evidence_requirements") or {}).get("tor_sections")
        if tor is None or not keys:
            continue
        selection = tor.select(keys)
        ctx.sections.append({"item_id": item.get("item_id"), "titles": [s.title for s in selection.sections], "fallback": selection.fallback})
        if selection.fallback:
            unmatched.append(item.get("display_code") or str(item.get("item_id")))
    ctx.provenance["sectioning"] = {"tor_available": tor is not None, "items_without_matching_section": unmatched}


def run_reference_table_check(db: Session, ctx: PipelineContext) -> None:
    """IV.B (BAS), IV.C (SBM), dan IV.D (batas biaya pendukung): dihitung Tim A bersama pemeriksaan format, dari ``format_check``."""
    format_check = ctx.extraction.format_check if ctx.extraction else None
    if format_check is None:
        raise StageSkipped("hasil pemeriksaan aturan Tim A tidak tersedia (jalur fallback)")
    ctx.results[Stage.REFERENCE_TABLE_CHECK] = review_format.run_format_check(format_check, ctx.items_for(Stage.REFERENCE_TABLE_CHECK),
                                                                           ctx.extraction.tor, ctx.extraction.rab)


def run_retrieval(db: Session, ctx: PipelineContext) -> None:
    """Cari potongan dokumen acuan per item ``llm_rag`` (Screening 1, jenis dokumen pilihan ROCAN). Kategorisasi mencari sendiri.

    Pencarian yang gagal untuk satu item hanya menjadi error item itu; tahap ini gagal bila semua pencarian gagal
    (mis. Qdrant tidak terjangkau), supaya tidak tampak berhasil padahal tidak ada hasil.
    """
    tor = ctx.extraction.tor if ctx.extraction else None
    items = [item for item in ctx.items_for(Stage.SUBSTANCE_ASSESSMENT) if item.get("method") == "llm_rag" and tim_b.is_tim_b_item(item)]
    if not items:
        return
    if tor is None:
        raise StageSkipped("TOR tidak berhasil diekstrak")
    fiscal_year = ctx.request.fiscal_year
    found: dict[str, list[str]] = {}
    for item in items:
        try:
            ctx.references[item["item_id"]] = review_references.retrieve_for_item(item, tor, fiscal_year)
            found[item.get("display_code") or str(item["item_id"])] = [ref.chunk_id for ref in ctx.references[item["item_id"]]]
        except Exception:
            logger.exception("Review run %s: pencarian acuan untuk %s gagal", ctx.run.id, item.get("display_code"))
            ctx.retrieval_errors[item["item_id"]] = "Pencarian dokumen acuan gagal"
    if len(ctx.retrieval_errors) == len(items):
        raise RuntimeError("semua pencarian dokumen acuan gagal")
    ctx.provenance["retrieval"] = {
        "items": found,
        # Pencarian berhasil tetapi kosong: item tetap dinilai dari TOR; dicatat agar ROCAN dan pengembang bisa menelusurinya.
        "items_without_references": [code for code, chunks in found.items() if not chunks],
    }


def run_substance(db: Session, ctx: PipelineContext) -> None:
    extraction = ctx.extraction
    client_a, client_b = get_llm_client("a"), get_llm_client("b")
    items = ctx.items_for(Stage.SUBSTANCE_ASSESSMENT)
    retrieval_errors = dict(ctx.retrieval_errors)
    if Stage.RETRIEVAL in ctx.problems:  # pencarian acuan tidak selesai: item llm_rag tidak punya rujukan
        retrieval_errors.update({item["item_id"]: ctx.problems[Stage.RETRIEVAL] for item in items if item.get("method") == "llm_rag"})
    # Jawaban mentah model tiap percobaan (dan bukti yang dibuang), per kode item Tim B atau "Tim A <bagian>":
    # untuk menelusuri hasil "Terjadi Kesalahan" atau bukti yang hilang tanpa mengulang reviu.
    answers: dict[str, Any] = {}
    ctx.results[Stage.SUBSTANCE_ASSESSMENT] = substansi.run_substance(
        items, extraction.tor if extraction else None, extraction.rab if extraction else None,
        ctx.request.hierarchy_snapshot or {}, client_a, client_b, ctx.references, retrieval_errors, answers,
        extraction.identity if extraction else None,
    )
    ctx.provenance["llm"] = {
        **ctx.provenance.get("llm", {}),
        "tim_a": {"model": client_a.model, "prompt_version": tim_a.PROMPT_VERSION} if client_a else None,
        "tim_b": tim_b.prompt_trace(client_b) if client_b else None,
        "jawaban": answers,
    }


def run_categorization(db: Session, ctx: PipelineContext) -> None:
    """Kategorisasi dengan adapter S2 Tim B, bukti dari TOR; potongan acuan Screening 2 sebagai konteks.

    Tidak bergantung pada tahap retrieval. Pencarian acuan yang gagal tidak menggagalkan kategorisasi, hanya dicatat.
    """
    client = kategorisasi.category_client()
    trace = {"model": client.model, "prompt_version": kategorisasi.PROMPT_VERSION} if client else None
    ctx.provenance.setdefault("llm", {})["kategorisasi"] = trace
    extraction = ctx.extraction
    references: dict[str, list[dict[str, Any]]] = {}
    if trace is not None and extraction and extraction.tor:
        strategic = [row for row in ctx.screening_2 if row.get("is_active", True) and not row.get("is_fallback")]
        try:
            references = review_references.retrieve_for_categories(strategic, extraction.tor)
            trace["acuan"] = {code: [ref["id"] for ref in refs] for code, refs in references.items()}
        except Exception:
            logger.exception("Review run %s: pencarian acuan kategorisasi gagal", ctx.run.id)
            trace["acuan_error"] = "Pencarian dokumen acuan gagal"
    ctx.screening_2_result = kategorisasi.run_categorization(
        ctx.request.proposal_category, ctx.screening_2, extraction.tor if extraction else None,
        ctx.request.hierarchy_snapshot or {}, trace, **({"references": references} if references else {}),
    )


DEFAULT_STAGES: dict[Stage, StageFn] = {
    Stage.EXTRACTION: run_extraction,
    Stage.FORMAT_CHECK: run_format_check,
    Stage.SECTIONING: run_sectioning,
    Stage.REFERENCE_TABLE_CHECK: run_reference_table_check,
    Stage.RETRIEVAL: run_retrieval,
    Stage.SUBSTANCE_ASSESSMENT: run_substance,
    Stage.CATEGORIZATION: run_categorization,
}


# ---------------------------------------------------------------------------
# Agregasi (T8)
# ---------------------------------------------------------------------------

def _error_item(base: dict[str, Any], reason: str) -> dict[str, Any]:
    return {**base, "status": ERROR_STATUS, "explanation": "", "evidence": [], "calculation": None, "error_reason": reason}


def _missing_reason(stage: Stage | None, ctx: PipelineContext) -> str:
    if stage is None:
        return UNROUTED_REASON
    if stage in ctx.problems:
        return ctx.problems[stage]
    return f"Item tidak ada pada hasil tahap {STAGE_LABELS[stage]}"


def _stage_results_by_item(ctx: PipelineContext) -> dict[str, dict[str, Any]]:
    """Hasil per ``item_id``. Hanya hasil dari tahap pemilik item yang dipakai."""
    owner = {str(item.get("item_id")): stage_for_item(item) for item in ctx.screening_1}
    produced: dict[str, dict[str, Any]] = {}
    for stage, results in ctx.results.items():
        for result in results:
            item_id = str(result.get("item_id"))
            if owner.get(item_id) != stage:
                logger.warning("Run %s: tahap %s mengembalikan item %s yang bukan miliknya; diabaikan",
                               ctx.run.id, stage.value, item_id)
            elif item_id in produced:
                logger.warning("Run %s: item %s dinilai lebih dari sekali; hasil pertama dipakai", ctx.run.id, item_id)
            else:
                produced[item_id] = result
    return produced


def build_hasil_ai(ctx: PipelineContext, now: datetime) -> dict[str, Any]:
    """Tepat satu ``ResultItem`` untuk setiap item Screening 1, ditambah ``screening_2``."""
    produced = _stage_results_by_item(ctx)
    items = []
    for item in ctx.screening_1:
        base = {name: item.get(name) for name in ITEM_META_FIELDS}
        stage = stage_for_item(item)
        result = produced.get(str(item.get("item_id")))
        if result is None:
            items.append(_error_item(base, _missing_reason(stage, ctx)))
        elif result.get("status") not in VALID_STATUSES:
            items.append(_error_item(base, f"Hasil tahap {STAGE_LABELS[stage]} tidak valid"))
        else:
            merged = {**base, **{name: result.get(name) for name in RESULT_FIELDS}}
            merged.update({name: result[name] for name in OPTIONAL_RESULT_FIELDS if result.get(name)})
            merged["evidence"] = merged["evidence"] or []
            if merged["status"] == ERROR_STATUS and not merged["error_reason"]:
                merged["error_reason"] = f"Tahap {STAGE_LABELS[stage]} tidak menyebutkan alasan"
            items.append(merged)

    claimed = ctx.request.proposal_category
    screening_2 = ctx.screening_2_result
    if not screening_2 or screening_2.get("status") not in VALID_STATUSES:
        reason = ctx.problems.get(Stage.CATEGORIZATION, f"Hasil tahap {STAGE_LABELS[Stage.CATEGORIZATION]} tidak valid")
        screening_2 = {"claimed_category": claimed, "recommended_category": None, "status": ERROR_STATUS,
                       "explanation": "", "evidence": [], "error_reason": reason}
    else:
        screening_2 = _redirect_inactive({**screening_2, "claimed_category": claimed}, ctx)
    return {"items": items, "screening_2": screening_2, "generated_at": now.isoformat()}


def _redirect_inactive(screening_2: dict[str, Any], ctx: PipelineContext) -> dict[str, Any]:
    """Rekomendasi ke kategori yang nonaktif saat review dimulai dialihkan ke kategori aktif berikutnya.

    Model AI bisa saja masih mengenal kategori yang sudah dinonaktifkan ROCAN. Rekomendasi
    aslinya tetap dicatat (``ai_recommended_category``), dan status kesesuaian dengan klaim
    Satker dihitung ulang dari kategori hasil pengalihan. Memakai salinan kategori di
    ``run.provenance``, jadi run lama tanpa salinan tidak dialihkan.
    """
    categories = (ctx.run.provenance or {}).get("categories")
    recommended = screening_2.get("recommended_category")
    if not categories or screening_2.get("status") == ERROR_STATUS:
        return screening_2
    active = [category["code"] for category in categories if category.get("is_active", True)]
    if any("is_fallback" in category for category in categories):
        if recommended not in active:
            return {**screening_2, "recommended_category": None, "status": ERROR_STATUS, "evidence": [],
                    "explanation": "", "error_reason": "Rekomendasi tidak termasuk kategori yang dinilai"}
        status = "Sesuai" if recommended == screening_2["claimed_category"] else "Tidak Sesuai atau perlu revisi"
        return {**screening_2, "status": status}
    redirected = redirect_recommendation(recommended, active)
    if redirected == recommended:
        return screening_2
    claimed = screening_2["claimed_category"]
    return {
        **screening_2,
        "ai_recommended_category": recommended,
        "recommended_category": redirected,
        "redirect_reason": f"{recommended} sedang nonaktif; dialihkan ke {redirected}",
        "status": "Sesuai" if redirected == claimed else "Tidak Sesuai atau perlu revisi",
    }


# ---------------------------------------------------------------------------
# Jalannya run
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _set(db: Session, row: PipelineStage, status: PipelineStageStatus, message: str | None = None,
         at: datetime | None = None) -> None:
    """``at``: waktu tahap selesai bila bukan sekarang (tahap yang dijalankan bersamaan dan selesai lebih dulu)."""
    now = at or _now()
    if status == PipelineStageStatus.BERJALAN:
        row.started_at = now
    else:
        row.finished_at = now
    row.status = status
    row.message = message
    db.commit()


def _claim(db: Session, run_id) -> ReviewRun | None:
    """Kunci pengajuan dan pastikan run ini memang boleh dijalankan sekarang.

    Celery bisa mengantar tugas yang sama lebih dari sekali. Run hanya dijalankan
    bila belum ada tahap yang dimulai, run belum selesai, dan run ini adalah run
    terbaru pengajuan yang sedang ``dalam_proses``.
    """
    run = db.get(ReviewRun, run_id)
    if run is None:
        logger.warning("Review run %s tidak ditemukan", run_id)
        return None
    request = db.get(ReviewRequest, run.review_request_id, with_for_update=True, populate_existing=True)
    fresh = all(stage.status == PipelineStageStatus.MENUNGGU for stage in run.stages)
    if not _is_current(db, run, request) or not fresh:
        logger.warning("Review run %s dilewati: sudah berjalan atau bukan run aktif", run_id)
        db.rollback()
        return None
    return run


def _is_current(db: Session, run: ReviewRun, request: ReviewRequest) -> bool:
    """Run ini belum selesai dan merupakan run terbaru pengajuan yang sedang ``dalam_proses``."""
    latest = db.scalar(
        select(ReviewRun.id).where(ReviewRun.review_request_id == request.id)
        .order_by(ReviewRun.started_at.desc(), ReviewRun.id.desc()).limit(1)
    )
    return request.status == ReviewRequestStatus.DALAM_PROSES and run.finished_at is None and latest == run.id


def _abort_run(db: Session, run: ReviewRun, message: str | None = None) -> None:
    """Hentikan run yang tidak bisa dilanjutkan dan jadikan pengajuan ``gagal``.

    Tahap ``berjalan`` menjadi ``gagal``, tahap ``menunggu`` menjadi ``dilewati``.
    ``message`` (aman ditampilkan) ditempel ke tahap yang sedang berjalan, atau ke
    tahap pertama bila run belum sempat memulai tahap apa pun.
    """
    now = _now()
    running = [row for row in run.stages if row.status == PipelineStageStatus.BERJALAN]
    for row in run.stages:
        if row.status in (PipelineStageStatus.MENUNGGU, PipelineStageStatus.BERJALAN):
            row.status = PipelineStageStatus.GAGAL if row.status == PipelineStageStatus.BERJALAN else PipelineStageStatus.DILEWATI
            row.finished_at = now
    if message:
        for row in running or [min(run.stages, key=lambda r: STAGE_ORDER.index(r.stage))]:
            row.message = message
    _finish_run(db, run, ReviewRequestStatus.GAGAL)


def fail_interrupted_runs(db: Session, message: str, run_id=None) -> int:
    """Gagalkan run yang pasti tidak berjalan lagi karena proses worker-nya mati.

    Tugas Celery sudah di-ack saat diterima, jadi bila worker mati di tengah review
    tidak ada yang melanjutkan atau menandainya; tanpa ini pengajuan tertahan di
    ``dalam_proses`` selamanya dan ``retry-review`` (hanya dari ``gagal``) tidak bisa dipakai.

    - ``run_id`` diisi (proses worker yang menjalankan run ini mati): run itu
      digagalkan, walau belum sempat memulai tahap apa pun.
    - ``run_id`` kosong (worker baru menyala): hanya run yang punya tahap
      ``berjalan``. Run yang semua tahapnya ``menunggu`` masih antre di Redis dan
      akan dijalankan worker, jadi tidak disentuh.

    Run lama yang sudah digantikan run baru tidak disentuh. Mengembalikan jumlah run yang digagalkan.
    """
    query = db.query(ReviewRun).filter(ReviewRun.finished_at.is_(None))
    if run_id is not None:
        query = query.filter(ReviewRun.id == run_id)
    else:
        query = query.filter(ReviewRun.stages.any(PipelineStage.status == PipelineStageStatus.BERJALAN))
    failed = 0
    for run_ref in query.all():
        request = db.get(ReviewRequest, run_ref.review_request_id, with_for_update=True, populate_existing=True)
        run = db.get(ReviewRun, run_ref.id, populate_existing=True)
        if not _is_current(db, run, request):
            db.rollback()
            continue
        logger.warning("Review run %s dihentikan: %s", run.id, message)
        _abort_run(db, run, message)
        failed += 1
    return failed


def _finish_run(db: Session, run: ReviewRun, status: ReviewRequestStatus) -> None:
    request = db.get(ReviewRequest, run.review_request_id, with_for_update=True, populate_existing=True)
    transition_status(request, status)
    run.finished_at = _now()
    db.commit()


def run_review(db: Session, run_id, stages: Mapping[Stage, StageFn] = DEFAULT_STAGES) -> None:
    """Jalankan satu run dari awal sampai ``siap_diverifikasi`` atau ``gagal``."""
    run = _claim(db, run_id)
    if run is None:
        return
    try:
        _execute(db, run, stages)
    except Exception:
        # Kesalahan di orkestrator sendiri (bukan di tahap): jangan biarkan pengajuan
        # tertahan di dalam_proses, karena retry-review hanya berlaku dari gagal.
        logger.exception("Orkestrator review run %s gagal", run_id)
        db.rollback()
        _abort_run(db, db.get(ReviewRun, run_id, populate_existing=True))


def _detached(ctx: PipelineContext) -> PipelineContext:
    """Salinan konteks untuk tahap di thread lain: tanpa objek ORM (sesi database tidak boleh dipakai dari thread lain)
    dan dengan ``provenance`` sendiri, digabung kembali oleh ``_adopt``."""
    run = SimpleNamespace(id=ctx.run.id)
    request = SimpleNamespace(id=ctx.request.id, proposal_category=ctx.request.proposal_category,
                              hierarchy_snapshot=copy.deepcopy(ctx.request.hierarchy_snapshot))
    return replace(ctx, run=run, request=request, provenance={}, screening_2_result=None, problems=dict(ctx.problems))


def _adopt(ctx: PipelineContext, done: PipelineContext) -> None:
    """Ambil hasil tahap yang dijalankan bersamaan: hasil kategorisasi dan provenance-nya."""
    ctx.screening_2_result = done.screening_2_result
    for key, value in done.provenance.items():
        if isinstance(value, dict) and isinstance(ctx.provenance.get(key), dict):
            ctx.provenance[key].update(value)
        else:
            ctx.provenance[key] = value


def _start_alongside(db: Session, ctx: PipelineContext, rows: Mapping[Stage, PipelineStage], stages: Mapping[Stage, StageFn],
                     launched: set[Stage], pool: ThreadPoolExecutor) -> dict[Stage, tuple[Future, PipelineContext]]:
    """Mulai tahap ``ALONGSIDE_SUBSTANCE`` yang belum dimulai dan semua prasyaratnya sudah selesai, masing-masing di thread sendiri.

    Fungsi tahap menerima ``db=None`` dan konteks terpisah; status tahap tetap ditulis oleh thread utama. Tahap yang
    prasyaratnya gagal atau dilewati tidak dimulai; ia dilewati saat gilirannya tiba.
    """
    new = {}
    for stage in ALONGSIDE_SUBSTANCE:
        if stage in launched or any(rows[dep].status != PipelineStageStatus.SELESAI for dep in DEPENDS_ON.get(stage, ())):
            continue
        own = _detached(ctx)

        def work(stage=stage, own=own) -> datetime:
            stages[stage](None, own)
            return _now()

        _set(db, rows[stage], PipelineStageStatus.BERJALAN)
        new[stage] = (pool.submit(work), own)
        launched.add(stage)
    return new


def _record_failure(db: Session, ctx: PipelineContext, run: ReviewRun, row: PipelineStage, unfinished: set[Stage],
                    exc: Exception) -> None:
    stage = row.stage
    unavailable = isinstance(exc, NotImplementedError)
    if unavailable:
        logger.warning("Review run %s: tahap %s belum tersedia", run.id, stage.value)
    else:
        logger.exception("Review run %s: tahap %s gagal", run.id, stage.value, exc_info=exc)
    message = STAGE_UNAVAILABLE_MESSAGE if unavailable else STAGE_ERROR_MESSAGE
    if isinstance(exc, ExtractionFormatError):
        message = f"Hasil ekstraksi tidak sesuai kontrak: {exc}"  # pesannya sengaja aman ditampilkan
    elif isinstance(exc, ExtractionFailed):
        message = str(exc)  # mis. PDF rusak atau terkunci; pesannya sengaja aman ditampilkan
    _set(db, row, PipelineStageStatus.GAGAL, message)
    unfinished.add(stage)
    ctx.problems[stage] = f"Tahap {STAGE_LABELS[stage]} gagal: {message.lower()}"


def _execute(db: Session, run: ReviewRun, stages: Mapping[Stage, StageFn]) -> None:
    pool = ThreadPoolExecutor(max_workers=len(ALONGSIDE_SUBSTANCE), thread_name_prefix="tahap")
    try:
        _execute_stages(db, run, stages, pool)
    finally:
        pool.shutdown(wait=False)  # run gagal di orkestrator: tahap yang masih berjalan dibiarkan, hasilnya dibuang


def _execute_stages(db: Session, run: ReviewRun, stages: Mapping[Stage, StageFn], pool: ThreadPoolExecutor) -> None:
    checklist = run.checklist_version
    ctx = PipelineContext(
        run=run,
        request=run.review_request,
        # Item bawaan Tim 1 yang dinonaktifkan ROCAN tidak diperiksa dan tidak masuk hasil.
        screening_1=[item for item in checklist.screening_1_items or [] if item.get("enabled", True)],
        # Kriteria Screening 2 dari halaman Kategori: hanya kategori yang aktif saat run dibuat.
        screening_2=[category for category in (run.provenance or {}).get("categories", []) if category.get("is_active", True)],
    )
    rows = {row.stage: row for row in run.stages}
    unfinished: set[Stage] = set()  # gagal atau dilewati
    alongside: dict[Stage, tuple[Future, PipelineContext]] = {}
    launched: set[Stage] = set()  # tahap yang sudah dimulai di thread lain (juga yang hasilnya sudah diambil)

    for stage in STAGE_ORDER[:-1]:  # agregasi dijalankan terpisah di bawah
        row = rows[stage]
        if settings.LLM_MAX_PARALLEL > 1:  # mis. kategorisasi dimulai begitu pemetaan bagian selesai
            alongside.update(_start_alongside(db, ctx, rows, stages, launched, pool))
        if stage in alongside:
            future, own = alongside.pop(stage)
            try:
                finished_at = future.result()
            except StageSkipped as skipped:
                _skip(db, ctx, row, unfinished, str(skipped))
            except Exception as exc:
                _record_failure(db, ctx, run, row, unfinished, exc)
            else:
                _adopt(ctx, own)
                _set(db, row, PipelineStageStatus.SELESAI, at=finished_at)
            continue
        blocked = [dep for dep in DEPENDS_ON.get(stage, ()) if dep in unfinished]
        if blocked:
            _skip(db, ctx, row, unfinished, f"tahap {STAGE_LABELS[blocked[0]]} tidak selesai")
            continue
        if stage in ITEM_STAGES and not ctx.items_for(stage):
            _set(db, row, PipelineStageStatus.DILEWATI, NO_ITEMS_MESSAGE)
            unfinished.add(stage)
            continue

        _set(db, row, PipelineStageStatus.BERJALAN)
        try:
            stages[stage](db, ctx)
        except StageSkipped as skipped:
            db.rollback()
            _skip(db, ctx, row, unfinished, str(skipped))
        except Exception as exc:
            db.rollback()
            _record_failure(db, ctx, run, row, unfinished, exc)
            if stage == Stage.EXTRACTION:
                for later in STAGE_ORDER[STAGE_ORDER.index(stage) + 1:]:
                    _set(db, rows[later], PipelineStageStatus.DILEWATI, "Dilewati karena ekstraksi dokumen gagal")
                _finish_run(db, run, ReviewRequestStatus.GAGAL)
                return
        else:
            _set(db, row, PipelineStageStatus.SELESAI)

    row = rows[Stage.AGGREGATION]
    _set(db, row, PipelineStageStatus.BERJALAN)
    hasil_ai = build_hasil_ai(ctx, _now())
    run.provenance = {**(run.provenance or {}), **ctx.provenance}  # tugaskan ulang agar JSONB tersimpan
    db.add(HasilReview(
        review_request_id=ctx.request.id, run_id=run.id,
        hasil_ai=hasil_ai, hasil_final={"items": copy.deepcopy(hasil_ai["items"])},
    ))
    row.status = PipelineStageStatus.SELESAI
    row.finished_at = _now()
    _finish_run(db, run, ReviewRequestStatus.SIAP_DIVERIFIKASI)


def _skip(db: Session, ctx: PipelineContext, row: PipelineStage, unfinished: set[Stage], reason: str) -> None:
    """Tandai tahap ``dilewati``; ``reason`` ditampilkan di progres dan di item milik tahap ini."""
    _set(db, row, PipelineStageStatus.DILEWATI, f"Dilewati: {reason}")
    unfinished.add(row.stage)
    ctx.problems[row.stage] = f"Tahap {STAGE_LABELS[row.stage]} dilewati: {reason}"
