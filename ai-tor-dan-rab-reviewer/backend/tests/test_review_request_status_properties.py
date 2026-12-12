"""Property tests for the ReviewRequest status state machine."""
from hypothesis import given, strategies as st
import pytest

from app.models.review_request import ReviewRequestStatus
from app.services.review_request_service import InvalidStatusTransition, transition_status

ALL = list(ReviewRequestStatus)
VALID = {
    (ReviewRequestStatus.MENUNGGU_REVIEW, ReviewRequestStatus.DALAM_PROSES),
    (ReviewRequestStatus.DALAM_PROSES, ReviewRequestStatus.SIAP_DIVERIFIKASI),
    (ReviewRequestStatus.DALAM_PROSES, ReviewRequestStatus.GAGAL),
    (ReviewRequestStatus.SIAP_DIVERIFIKASI, ReviewRequestStatus.SELESAI_REVISI),
    (ReviewRequestStatus.SIAP_DIVERIFIKASI, ReviewRequestStatus.SELESAI_DISETUJUI),
    (ReviewRequestStatus.SELESAI_REVISI, ReviewRequestStatus.MENUNGGU_REVIEW),
    (ReviewRequestStatus.GAGAL, ReviewRequestStatus.DALAM_PROSES),
    # Verifikasi tanpa AI (kontrak §3.6)
    (ReviewRequestStatus.GAGAL, ReviewRequestStatus.SIAP_DIVERIFIKASI),
}

@given(source=st.sampled_from(ALL), target=st.sampled_from(ALL))
def test_only_declared_status_transitions_are_applied(source, target):
    record = type('Request', (), {'status': source})()
    if (source, target) in VALID:
        transition_status(record, target)
        assert record.status == target
    else:
        with pytest.raises(InvalidStatusTransition):
            transition_status(record, target)
        assert record.status == source


# --- transition_status_by_id -------------------------------------------------

from unittest.mock import MagicMock  # noqa: E402
from uuid import uuid4  # noqa: E402

from app.services.review_request_service import transition_status_by_id  # noqa: E402


def _db_returning(record):
    """Fake Session whose query(...).filter(...).with_for_update().first() returns record."""
    db = MagicMock()
    db.query.return_value.filter.return_value.with_for_update.return_value.first.return_value = record
    return db


def test_by_id_applies_valid_transition_and_flushes():
    record = type('Request', (), {'status': ReviewRequestStatus.MENUNGGU_REVIEW})()
    db = _db_returning(record)

    result = transition_status_by_id(db, uuid4(), ReviewRequestStatus.DALAM_PROSES)

    assert result is record
    assert record.status == ReviewRequestStatus.DALAM_PROSES
    db.query.return_value.filter.return_value.with_for_update.assert_called_once()
    db.flush.assert_called_once()
    db.commit.assert_not_called()


def test_by_id_rejects_invalid_transition_without_flush():
    record = type('Request', (), {'status': ReviewRequestStatus.MENUNGGU_REVIEW})()
    db = _db_returning(record)

    with pytest.raises(InvalidStatusTransition):
        transition_status_by_id(db, uuid4(), ReviewRequestStatus.SELESAI_DISETUJUI)

    assert record.status == ReviewRequestStatus.MENUNGGU_REVIEW
    db.flush.assert_not_called()


def test_by_id_raises_lookup_error_when_missing():
    db = _db_returning(None)

    with pytest.raises(LookupError):
        transition_status_by_id(db, uuid4(), ReviewRequestStatus.DALAM_PROSES)
