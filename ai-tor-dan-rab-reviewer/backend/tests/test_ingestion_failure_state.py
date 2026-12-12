"""Status dokumen acuan setelah satu percobaan ingest gagal: tidak tampak "gagal" selama task masih mengulang."""
import pytest

from app.models.reference_document import ReferenceDocumentStatus as S
from app.services.ingestion_data_acuan.doclingo import DoclingoBusy, DoclingoError, PageFailed
from app.tasks.ingestion_task import RETRY_DELAY_SECONDS, failure_state

MAX_RETRIES = 3  # sama dengan @celery_app.task(max_retries=3)


@pytest.mark.parametrize("attempt", [0, 1, 2])
def test_a_temporary_failure_keeps_the_document_processing_while_retries_remain(attempt):
    status, message, will_retry = failure_state(DoclingoBusy("Doclingo 503 untuk x.pdf: sibuk"), attempt, MAX_RETRIES)

    assert (status, will_retry) == (S.PROCESSING, True)
    assert f"Percobaan {attempt + 1} dari 4 gagal" in message
    assert f"{RETRY_DELAY_SECONDS} detik" in message
    assert "DoclingoBusy" in message  # alasan aslinya tetap tercatat


def test_the_last_attempt_marks_the_document_failed_without_a_retry_note():
    status, message, will_retry = failure_state(DoclingoError("Doclingo 503 untuk x.pdf: sibuk"), MAX_RETRIES, MAX_RETRIES)

    assert (status, will_retry) == (S.FAILED, False)
    assert message.startswith("DoclingoError: Doclingo 503")
    assert "mencoba lagi" not in message


def test_a_failure_that_retrying_cannot_fix_is_failed_straight_away():
    status, message, will_retry = failure_state(PageFailed("halaman 7 selalu gagal"), 0, MAX_RETRIES)

    assert (status, will_retry) == (S.FAILED, False)
    assert "halaman 7" in message


def test_a_very_long_message_is_cut_to_fit_the_column():
    _, message, _ = failure_state(DoclingoError("x" * 10_000), MAX_RETRIES, MAX_RETRIES)

    assert len(message) == 4000
