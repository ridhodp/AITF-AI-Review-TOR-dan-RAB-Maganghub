"""Doclingo, the campus Docling service (https://dts-lab.web.id/doclingo): PDF/DOCX  DoclingDocument.

Doclingo has no page-range option and converts one job at a time on a shared GPU with 8 GB, so a
400+ page PDF failed as one job. PDFs are split here into parts of ``DOCLING_PAGES_PER_PART`` pages and the
parts are joined with DoclingDocument.concatenate, which renumbers them into the original page numbers.

Bagian-bagian diunggah sebanyak yang diterima Doclingo, lalu dipantau bersama. Doclingo mengantre job berurutan, jadi
bagian-bagian satu dokumen dikerjakan berturut-turut, tidak masing-masing mengantre lagi di belakang job pengguna lain
(antarmuka web Doclingo juga mengunggah banyak job sekaligus; ``maxBatchJobs`` di ``api/config``).

Antrean Doclingo terbatas (8 job). Dokumen panjang (PMK 541 halaman = 11 bagian) bisa melebihinya, dan job dari
percobaan sebelumnya atau pengguna lain ikut memenuhinya. Unggahan yang ditolak karena penuh (HTTP 503 ``busy``, atau
429) bukan galat dokumen: bagian itu menunggu giliran dan diunggah lagi begitu ada bagian lain yang selesai, atau setelah
``DOCLING_BUSY_RETRY_SECONDS``. Hanya bila selama ``DOCLING_BUSY_TIMEOUT_SECONDS`` tidak satu bagian pun diterima dan tidak
ada bagian kita yang sedang dikerjakan, konversi menyerah (galat sementara, task Celery mengulang).

A part that Doclingo reports as failed (mis. GPU kehabisan memori pada halaman lanskap berisi matriks besar) is split
in half and both halves are submitted again, down to a single page. Only a page that fails on its own fails the
document, and the message names that page. Waktu antre dan proses tiap bagian dicatat di log.

Hasil unduhan biasanya satu DoclingDocument JSON, tetapi untuk sebagian berkas (mis. PDF 1 halaman berukuran 2 MB)
Doclingo mengirim ZIP: ``manifest.json`` dan ``document.json`` per bagian (``parts``, menurut ``order``). Keduanya
diterima; bagian-bagian ZIP disambung seperti bagian buatan kita sendiri. Hasil yang tidak bisa dibaca menggagalkan
dokumen tanpa diulang: mengulang tidak mengubah bentuk hasilnya, dan antrean dokumen lain tidak ikut tertahan.
"""
from __future__ import annotations

import io
import json
import logging
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import httpx
import pypdfium2 as pdfium
from docling_core.types.doc import DoclingDocument

from app.core.config import settings

logger = logging.getLogger(__name__)

JOB_TIMEOUT_SECONDS = 30 * 60  # satu bagian sejak Doclingo mulai mengerjakannya
BUSY_STATUSES = (429, 503)  # Doclingo penuh: tolak sementara, bukan kesalahan dokumen


class DoclingoError(RuntimeError):
    """Konversi gagal. ``retryable`` False berarti mengulang seluruh dokumen tidak akan menolong."""

    retryable = True


class PageFailed(DoclingoError):
    """Satu halaman tetap gagal walau dikirim sendirian."""

    retryable = False


class UnreadableResult(DoclingoError):
    """Hasil Doclingo bukan JSON DoclingDocument atau ZIP bagian-bagiannya yang lengkap."""

    retryable = False


class DoclingoBusy(DoclingoError):
    """Doclingo menolak job baru karena antreannya penuh. Sementara: layak dicoba lagi sebentar lagi."""


@dataclass
class _Job:
    start: int  # indeks halaman pertama (0-based)
    end: int  # indeks setelah halaman terakhir
    name: str
    id: str
    submitted: float
    started: float | None = None

    @property
    def pages(self) -> int:
        return self.end - self.start


def _slice(pdf: pdfium.PdfDocument, start: int, end: int) -> bytes:
    part = pdfium.PdfDocument.new()
    part.import_pages(pdf, list(range(start, end)))
    buffer = io.BytesIO()
    part.save(buffer)
    return buffer.getvalue()


def _ranges(total: int) -> list[tuple[int, int]]:
    """Rentang halaman (awal, akhir) per job; berurutan mulai halaman pertama, seperti yang dibutuhkan concatenate."""
    size = max(1, settings.DOCLING_PAGES_PER_PART)
    return [(start, min(start + size, total)) for start in range(0, total, size)]


def _check(response: httpx.Response, filename: str) -> httpx.Response:
    if response.status_code < 400:
        return response
    try:
        message = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = response.text[:300]
    if response.status_code == 401:
        message = "kunci Doclingo (DOCLING_API_KEY) ditolak atau belum diisi"
    error = DoclingoBusy if response.status_code in BUSY_STATUSES else DoclingoError
    raise error(f"Doclingo {response.status_code} untuk {filename}: {message}")


def _upload(client: httpx.Client, filename: str, content: bytes) -> str:
    response = client.post("/api/convert", params={"format": "json", "extract_images": "false"},
                           headers={"X-Filename": quote(filename)}, content=content)
    return _check(response, filename).json()["jobId"]


def _upload_when_free(client: httpx.Client, filename: str, content: bytes) -> str:
    """Satu unggahan yang menunggu bila Doclingo penuh (untuk berkas yang tidak dipecah)."""
    waiting_since = time.monotonic()
    while True:
        try:
            return _upload(client, filename, content)
        except DoclingoBusy as busy:
            if time.monotonic() - waiting_since > settings.DOCLING_BUSY_TIMEOUT_SECONDS:
                raise DoclingoError(f"Doclingo tetap penuh selama {settings.DOCLING_BUSY_TIMEOUT_SECONDS // 60} menit: {busy}") from busy
            logger.info("Doclingo penuh untuk %s; mencoba lagi dalam %s detik", filename, settings.DOCLING_BUSY_RETRY_SECONDS)
            time.sleep(settings.DOCLING_BUSY_RETRY_SECONDS)


def _read_result(content: bytes, filename: str) -> DoclingDocument:
    """Hasil unduhan Doclingo: JSON DoclingDocument, atau ZIP berisi ``manifest.json`` dan bagian-bagiannya."""
    try:
        if not content.startswith(b"PK"):
            return DoclingDocument.model_validate_json(content)
        archive = zipfile.ZipFile(io.BytesIO(content))
        manifest = json.loads(archive.read("manifest.json"))
        parts = sorted(manifest["parts"], key=lambda part: part["order"])
        if manifest.get("status") != "complete" or not parts or any(part.get("status") != "complete" for part in parts):
            raise UnreadableResult(f"Hasil Doclingo untuk {filename} tidak lengkap")
        docs = [DoclingDocument.model_validate_json(archive.read(part["files"]["json"])) for part in parts]
    except (zipfile.BadZipFile, KeyError, TypeError, ValueError) as exc:  # termasuk JSON dan skema yang tidak valid
        raise UnreadableResult(f"Hasil Doclingo untuk {filename} tidak bisa dibaca ({type(exc).__name__}: {exc})"[:500]) from exc
    return docs[0] if len(docs) == 1 else DoclingDocument.concatenate(docs)


def _download(client: httpx.Client, job: str, filename: str) -> DoclingDocument:
    return _read_result(_check(client.get(f"/api/jobs/{job}/download"), filename).content, filename)


def _convert_one(client: httpx.Client, filename: str, content: bytes) -> DoclingDocument:
    """Satu berkas utuh (DOCX dan sejenisnya) sebagai satu job."""
    job = _upload_when_free(client, filename, content)
    deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
    while True:
        time.sleep(settings.DOCLING_POLL_INTERVAL_SECONDS)
        state = _check(client.get(f"/api/jobs/{job}"), filename).json()
        if state["status"] == "done":
            return _download(client, job, filename)
        if state["status"] == "error":
            raise DoclingoError(f"Doclingo gagal mengonversi {filename}: {state.get('error')}")
        if time.monotonic() > deadline:
            raise DoclingoError(f"Doclingo belum selesai mengonversi {filename} setelah {JOB_TIMEOUT_SECONDS // 60} menit")


def convert_document(path: str | Path) -> DoclingDocument:
    """Convert a PDF or DOCX through Doclingo; long PDFs go as parts that are submitted together."""
    if not settings.DOCLING_BASE_URL or not settings.DOCLING_API_KEY:
        error = DoclingoError("DOCLING_BASE_URL dan DOCLING_API_KEY (kunci agen Doclingo) wajib diisi")
        error.retryable = False
        raise error
    path = Path(path)
    with httpx.Client(base_url=settings.DOCLING_BASE_URL.rstrip("/"), timeout=settings.DOCLING_REQUEST_TIMEOUT_SECONDS,
                      headers={"Authorization": f"Bearer {settings.DOCLING_API_KEY}"}) as client:
        if path.suffix.lower() != ".pdf":
            return _convert_one(client, path.name, path.read_bytes())
        return _convert_pdf(client, path)


def _convert_pdf(client: httpx.Client, path: Path) -> DoclingDocument:
    pdf = pdfium.PdfDocument(path.read_bytes())
    total = len(pdf)
    began = time.monotonic()

    def submit(start: int, end: int) -> _Job:
        whole = (start, end) == (0, total)
        name = path.name if whole else f"{path.stem}-hal{start + 1}.pdf"
        content = path.read_bytes() if whole else _slice(pdf, start, end)
        return _Job(start, end, name, _upload(client, name, content), time.monotonic())

    waiting = _ranges(total)  # belum diterima Doclingo (antrean penuh), berurutan menurut halaman
    pending: list[_Job] = []  # sudah diterima, belum selesai
    converted: dict[int, DoclingDocument] = {}
    # Bagian-bagian kita mengantre berurutan, jadi batas total ikut jumlah bagian.
    overall_deadline = began + JOB_TIMEOUT_SECONDS * len(waiting)
    last_progress = began  # terakhir ada bagian yang diterima atau selesai
    next_try = began  # paling cepat kapan mengunggah lagi setelah ditolak karena penuh
    busy_logged = False

    def fill() -> None:
        """Unggah bagian yang menunggu sampai Doclingo menolak (penuh); sisanya menunggu giliran."""
        nonlocal last_progress, next_try, busy_logged
        while waiting and time.monotonic() >= next_try:
            start, end = waiting[0]
            try:
                job = submit(start, end)
            except DoclingoBusy as busy:
                next_try = time.monotonic() + settings.DOCLING_BUSY_RETRY_SECONDS
                if not busy_logged:
                    logger.info("Doclingo penuh: %d bagian %s menunggu giliran (%s)", len(waiting), path.name, busy)
                    busy_logged = True
                return
            waiting.pop(0)
            pending.append(job)
            last_progress, busy_logged = time.monotonic(), False

    fill()
    while pending or waiting:
        time.sleep(settings.DOCLING_POLL_INTERVAL_SECONDS)
        still: list[_Job] = []
        freed = False
        for job in pending:
            state = _check(client.get(f"/api/jobs/{job.id}"), job.name).json()
            now = time.monotonic()
            if state["status"] in ("running", "done", "error") and job.started is None:
                job.started = now
            if state["status"] == "done":
                converted[job.start] = _download(client, job.id, job.name)
                freed, last_progress = True, now
                logger.info("Doclingo %s (%d halaman): antre %.0f detik, proses %.0f detik",
                            job.name, job.pages, job.started - job.submitted, now - job.started)
            elif state["status"] == "error":
                if job.pages == 1:
                    raise PageFailed(f"Doclingo gagal mengonversi halaman {job.start + 1} dari {path.name}: {state.get('error')}")
                middle = (job.start + job.end) // 2
                logger.warning("Doclingo gagal pada %s (%d halaman): %s; dibelah menjadi dua bagian",
                               job.name, job.pages, state.get("error"))
                waiting += [(job.start, middle), (middle, job.end)]
                freed = True
            elif job.started is not None and now - job.started > JOB_TIMEOUT_SECONDS:
                raise DoclingoError(f"Doclingo belum selesai mengonversi {job.name} setelah {JOB_TIMEOUT_SECONDS // 60} menit")
            elif now > overall_deadline:
                raise DoclingoError(f"Doclingo belum mulai mengonversi {job.name}; antrean terlalu lama")
            else:
                still.append(job)
        pending = sorted(still, key=lambda job: job.start)
        waiting.sort()
        if freed:  # ada slot kosong di antrean Doclingo: coba lagi sekarang juga
            next_try = began
        fill()
        if waiting and not pending and time.monotonic() - last_progress > settings.DOCLING_BUSY_TIMEOUT_SECONDS:
            raise DoclingoError(f"Doclingo tetap penuh selama {settings.DOCLING_BUSY_TIMEOUT_SECONDS // 60} menit; "
                                f"{len(waiting)} bagian dari {path.name} belum bisa diunggah")
    docs = [converted[start] for start in sorted(converted)]
    logger.info("Doclingo %s: %d halaman dalam %d job, %.0f detik", path.name, total, len(docs), time.monotonic() - began)
    return docs[0] if len(docs) == 1 else DoclingDocument.concatenate(docs)
