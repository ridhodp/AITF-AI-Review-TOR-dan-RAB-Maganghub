"""Skrip hasil review contoh ke PostgreSQL sungguhan, lewat orkestrator asli."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.models.review_request import ReviewRequestStatus
from app.models.review_run import PipelineStageStatus as St
from app.schemas.result import ERROR_STATUS
from app.services import review_orchestrator as orch
from tests.integration.test_review_orchestrator import build_review_run, item

pytestmark = pytest.mark.integration

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "seed_review_result_dummy.py"
_spec = importlib.util.spec_from_file_location("seed_review_result_dummy", _SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

# Sembilan item AI: posisi 1 dan 5 Tidak Sesuai, posisi 7 Terjadi Kesalahan, sisanya Sesuai.
AI_ITEMS = [item(f"II.{n}", "substance", "llm", "app") for n in range(9)]
DISABLED = {**item("II.X", "substance", "llm", "app"), "enabled": False}


def seed(db, request):
    return script.seed(db, str(request.id))


def test_stuck_fresh_run_becomes_ready_with_mixed_results(db_session):
    request, run = build_review_run(db_session, AI_ITEMS + [DISABLED])

    summary = seed(db_session, request)

    db_session.refresh(request)
    assert request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI
    assert summary["counts"] == {"Sesuai": 6, "Tidak Sesuai atau perlu revisi": 2, ERROR_STATUS: 1}
    hasil = request.hasil_review
    assert hasil.run_id == run.id  # run yang macet dipakai langsung, tidak dibuat baru
    assert [i["display_code"] for i in hasil.hasil_ai["items"]] == [f"II.{n}" for n in range(9)]  # yang nonaktif tidak ikut
    assert hasil.hasil_final["items"] == hasil.hasil_ai["items"]
    by_code = {i["display_code"]: i for i in hasil.hasil_ai["items"]}
    assert by_code["II.1"]["explanation"].startswith("(contoh)") and by_code["II.1"]["recommendation"]
    assert by_code["II.7"]["error_reason"].startswith("(contoh)")
    assert by_code["II.0"]["evidence"][0]["source"] == "tor"
    s2 = hasil.hasil_ai["screening_2"]
    assert (s2["claimed_category"], s2["recommended_category"], s2["status"]) == ("K2", "K3", "Tidak Sesuai atau perlu revisi")
    assert run.provenance["dummy"] is True
    # Tahap tanpa item (format, tabel acuan) dilewati seperti di jalur asli; tidak ada yang gagal.
    assert {stage.status for stage in run.stages} == {St.SELESAI, St.DILEWATI}


def test_failed_request_gets_a_new_run_and_keeps_the_old_one(db_session):
    request, old = build_review_run(db_session, AI_ITEMS)
    orch.fail_interrupted_runs(db_session, "worker mati", run_id=old.id)
    db_session.refresh(request)
    assert request.status == ReviewRequestStatus.GAGAL

    seed(db_session, request)

    db_session.refresh(request)
    assert request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI
    assert request.hasil_review.run_id != old.id
    assert len(request.review_runs) == 2


def test_run_stuck_midway_is_failed_first_then_replaced(db_session):
    request, old = build_review_run(db_session, AI_ITEMS)
    old.stages[0].status = St.BERJALAN
    db_session.commit()

    seed(db_session, request)

    db_session.refresh(old)
    assert old.finished_at is not None and old.stages[0].status == St.GAGAL
    assert old.stages[0].message == script.INTERRUPTED_MESSAGE
    assert request.hasil_review.run_id != old.id


def test_without_active_checklist_nothing_changes(db_session):
    request, old = build_review_run(db_session, AI_ITEMS)
    orch.fail_interrupted_runs(db_session, "worker mati", run_id=old.id)
    old.checklist_version.is_active = False
    db_session.commit()

    with pytest.raises(script.SeedError, match="checklist aktif"):
        seed(db_session, request)

    db_session.refresh(request)
    assert request.status == ReviewRequestStatus.GAGAL
    assert len(request.review_runs) == 1


def test_request_already_reviewed_is_refused(db_session):
    request, _ = build_review_run(db_session, AI_ITEMS)
    seed(db_session, request)

    with pytest.raises(script.SeedError, match="siap_diverifikasi"):
        seed(db_session, request)


def test_default_picks_the_newest_usable_request(db_session):
    older, _ = build_review_run(db_session, AI_ITEMS)
    newer, _ = build_review_run(db_session, AI_ITEMS)
    now = datetime.now(timezone.utc)
    older.submitted_at, newer.submitted_at = now - timedelta(hours=1), now
    db_session.commit()

    assert script.find_request(db_session, None).id == newer.id


def test_main_refuses_without_konfirmasi(capsys, monkeypatch):
    # main() memakai database kerja; bila pengaman jebol, test harus gagal tanpa menyentuhnya.
    def no_database():
        raise AssertionError("database dibuka tanpa --konfirmasi")
    monkeypatch.setattr(script, "SessionLocal", no_database)

    assert script.main([]) == 2
    assert "--konfirmasi" in capsys.readouterr().err
