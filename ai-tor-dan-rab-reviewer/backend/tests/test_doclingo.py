"""Doclingo client against a fake server: long PDFs go in parts and come back with their real page numbers."""
import io
import json
import zipfile
from urllib.parse import unquote

import httpx
import pypdfium2 as pdfium
import pytest
from docling_core.types.doc import BoundingBox, DoclingDocument, ProvenanceItem, Size

from app.services.ingestion_data_acuan import doclingo


def _pdf(path, pages):
    pdf = pdfium.PdfDocument.new()
    for _ in range(pages):
        pdf.new_page(100, 100)
    pdf.save(path)
    return path


def _converted(name, pages):
    """What Doclingo returns for one part: its pages numbered from 1, one text per page."""
    doc = DoclingDocument(name=name)
    for page in range(1, pages + 1):
        doc.add_page(page_no=page, size=Size(width=100, height=100))
        doc.add_text(label="text", text=f"{name} hal {page}",
                     prov=ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 0)))
    return doc.export_to_dict()


class FakeDoclingo:
    def __init__(self, job_status="done", convert_status=202, max_pages=None, bad_page_text=None,
                 max_active=None, busy_status=503, busy_first=0, download=None):
        self.uploads, self.jobs = [], {}
        # antrean penuh: tolak (503/429) bila sudah ada max_active job belum diunduh, atau pada busy_first unggahan pertama
        self.max_active, self.busy_status, self.busy_first = max_active, busy_status, busy_first
        self.attempts = self.busy_rejections = self.peak_active = 0
        self.job_status, self.convert_status = job_status, convert_status
        self.max_pages = max_pages  # job dengan halaman lebih banyak gagal, seperti GPU yang kehabisan memori
        self.bad_page_text = bad_page_text  # nama bagian yang selalu gagal, walau satu halaman
        self.download = download  # isi unduhan selain JSON (mis. ZIP), dari job

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer kunci-agen"
        assert request.url.path.startswith("/doclingo/api/")  # the service's base path is kept
        if request.method == "POST":
            if self.convert_status != 202:
                return httpx.Response(self.convert_status, json={"error": {"code": "x", "message": "ditolak"}})
            self.attempts += 1
            active = sum(1 for j in self.jobs.values() if not j.get("downloaded"))
            if self.attempts <= self.busy_first or (self.max_active is not None and active >= self.max_active):
                self.busy_rejections += 1
                return httpx.Response(self.busy_status, json={"error": {"code": "busy", "message": "Server sedang sibuk. Coba lagi sebentar lagi."}})
            assert dict(request.url.params) == {"format": "json", "extract_images": "false"}
            name = unquote(request.headers["X-Filename"])
            pages = len(pdfium.PdfDocument(request.content)) if request.content.startswith(b"%PDF") else 1
            self.uploads.append((name, pages))
            job = f"job{len(self.jobs)}"
            self.jobs[job] = {"name": name, "pages": pages, "polls": 0}
            self.peak_active = max(self.peak_active, active + 1)
            return httpx.Response(202, json={"jobId": job})
        job = self.jobs[request.url.path.split("/jobs/")[1].split("/")[0]]
        if request.url.path.endswith("/download"):
            job["downloaded"] = True
            if self.download is not None:
                return httpx.Response(200, content=self.download(job), headers={"content-type": "application/zip"})
            return httpx.Response(200, json=_converted(job["name"], job["pages"]))
        job["polls"] += 1
        status = "running" if job["polls"] == 1 else self.job_status
        too_big = self.max_pages is not None and job["pages"] > self.max_pages
        if status == "done" and (too_big or (self.bad_page_text and self.bad_page_text == job["name"])):
            status = "error"
        return httpx.Response(200, json={"status": status, "error": "konversi gagal" if status == "error" else None})


@pytest.fixture
def fake(monkeypatch):
    def install(server):
        client = httpx.Client
        monkeypatch.setattr(doclingo.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(server), **kw))
        return server

    monkeypatch.setattr(doclingo.settings, "DOCLING_BASE_URL", "https://doclingo.example/doclingo/")
    monkeypatch.setattr(doclingo.settings, "DOCLING_API_KEY", "kunci-agen")
    monkeypatch.setattr(doclingo.time, "sleep", lambda _: None)
    return install


def test_long_pdf_is_converted_in_parts_and_keeps_its_page_numbers(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 2)
    server = fake(FakeDoclingo())

    doc = doclingo.convert_document(_pdf(tmp_path / "PMPPN 4 2026.pdf", 5))

    assert server.uploads == [("PMPPN 4 2026-hal1.pdf", 2), ("PMPPN 4 2026-hal3.pdf", 2), ("PMPPN 4 2026-hal5.pdf", 1)]
    assert sorted(doc.pages) == [1, 2, 3, 4, 5]
    assert [(t.text, t.prov[0].page_no) for t in doc.texts] == [
        ("PMPPN 4 2026-hal1.pdf hal 1", 1), ("PMPPN 4 2026-hal1.pdf hal 2", 2),
        ("PMPPN 4 2026-hal3.pdf hal 1", 3), ("PMPPN 4 2026-hal3.pdf hal 2", 4),
        ("PMPPN 4 2026-hal5.pdf hal 1", 5),
    ]


def test_short_pdf_is_one_job(fake, tmp_path):
    server = fake(FakeDoclingo())

    doc = doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 3))

    assert server.uploads == [("pmk.pdf", 3)]
    assert sorted(doc.pages) == [1, 2, 3]


@pytest.mark.parametrize("server, message", [
    (FakeDoclingo(convert_status=401), "DOCLING_API_KEY"),
    (FakeDoclingo(job_status="error"), "konversi gagal"),
])
def test_failures_are_reported(fake, tmp_path, server, message):
    fake(server)
    with pytest.raises(doclingo.DoclingoError, match=message):
        doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 1))


def _zip(job, parts=None, manifest=None, status="complete", whole="complete"):
    """Unduhan ZIP Doclingo: ``manifest.json`` dan ``document.json`` per bagian; tiap bagian bernomor halaman dari 1."""
    parts = parts or [(1, job["pages"])]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        entries = []
        for order, (first, last) in enumerate(parts, 1):
            name = f"parts/{first:04d}-{last:04d}/document.json"
            archive.writestr(name, json.dumps(_converted(f"bagian {order}", last - first + 1)))
            entries.append({"order": order, "range": [first, last], "status": status, "files": {"json": name}})
        if manifest is not False:
            archive.writestr("manifest.json", json.dumps(manifest or {"version": 1, "status": whole, "parts": entries[::-1]}))
    return buffer.getvalue()


def test_a_result_sent_as_a_zip_is_read(fake, tmp_path):
    fake(FakeDoclingo(download=_zip))

    doc = doclingo.convert_document(_pdf(tmp_path / "8 kluster.pdf", 1))

    assert [(t.text, t.prov[0].page_no) for t in doc.texts] == [("bagian 1 hal 1", 1)]


def test_the_parts_of_a_zip_are_joined_in_their_order_with_their_page_numbers(fake, tmp_path):
    fake(FakeDoclingo(download=lambda job: _zip(job, parts=[(1, 2), (3, 3)])))

    doc = doclingo.convert_document(_pdf(tmp_path / "pkpn.pdf", 3))

    assert sorted(doc.pages) == [1, 2, 3]
    assert [(t.text, t.prov[0].page_no) for t in doc.texts] == [("bagian 1 hal 1", 1), ("bagian 1 hal 2", 2), ("bagian 2 hal 1", 3)]


@pytest.mark.parametrize("download, message", [
    (lambda job: b"\x8a bukan json", "tidak bisa dibaca"),
    (lambda job: b"PK\x03\x04 rusak", "tidak bisa dibaca"),
    (lambda job: _zip(job, manifest=False), "tidak bisa dibaca"),
    (lambda job: _zip(job, status="error"), "tidak lengkap"),
    (lambda job: _zip(job, whole="partial"), "tidak lengkap"),
    (lambda job: _zip(job, manifest={"version": 1, "status": "complete", "parts": []}), "tidak lengkap"),
], ids=["bukan-json", "zip-rusak", "tanpa-manifest", "bagian-gagal", "belum-selesai", "tanpa-bagian"])
def test_a_result_that_cannot_be_read_fails_the_document_without_retrying(fake, tmp_path, download, message):
    fake(FakeDoclingo(download=download))

    with pytest.raises(doclingo.UnreadableResult, match=message) as failure:
        doclingo.convert_document(_pdf(tmp_path / "8 kluster.pdf", 1))
    assert failure.value.retryable is False and "8 kluster.pdf" in str(failure.value)


def test_missing_key_fails_before_calling_doclingo(monkeypatch, tmp_path):
    monkeypatch.setattr(doclingo.settings, "DOCLING_BASE_URL", "https://doclingo.example")
    monkeypatch.setattr(doclingo.settings, "DOCLING_API_KEY", "")
    with pytest.raises(doclingo.DoclingoError, match="DOCLING_API_KEY"):
        doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 1))



def test_a_part_that_fails_is_split_in_half_until_it_converts_and_keeps_its_page_numbers(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 4)
    server = fake(FakeDoclingo(max_pages=1))

    doc = doclingo.convert_document(_pdf(tmp_path / "renstra.pdf", 5))

    assert server.uploads == [
        ("renstra-hal1.pdf", 4), ("renstra-hal5.pdf", 1),  # semua bagian awal diunggah sekaligus
        ("renstra-hal1.pdf", 2), ("renstra-hal3.pdf", 2),  # bagian yang gagal dibelah
        ("renstra-hal1.pdf", 1), ("renstra-hal2.pdf", 1), ("renstra-hal3.pdf", 1), ("renstra-hal4.pdf", 1),
    ]
    assert sorted(doc.pages) == [1, 2, 3, 4, 5]
    assert [t.prov[0].page_no for t in doc.texts] == [1, 2, 3, 4, 5]
    assert [t.text for t in doc.texts][2] == "renstra-hal3.pdf hal 1"


def test_a_short_pdf_that_fails_as_one_job_is_split_too(fake, tmp_path):
    server = fake(FakeDoclingo(max_pages=2))

    doc = doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 3))

    assert server.uploads == [("pmk.pdf", 3), ("pmk-hal1.pdf", 1), ("pmk-hal2.pdf", 2)]
    assert sorted(doc.pages) == [1, 2, 3]


def test_a_single_page_that_keeps_failing_names_the_page(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 4)
    fake(FakeDoclingo(max_pages=1, bad_page_text="renstra-hal3.pdf"))

    with pytest.raises(doclingo.DoclingoError, match="halaman 3 dari renstra.pdf"):
        doclingo.convert_document(_pdf(tmp_path / "renstra.pdf", 4))


def test_a_rejected_upload_is_not_retried_in_smaller_parts(fake, tmp_path):
    server = fake(FakeDoclingo(convert_status=401))

    with pytest.raises(doclingo.DoclingoError, match="DOCLING_API_KEY"):
        doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 4))

    assert server.uploads == []


def test_all_parts_are_submitted_before_any_is_waited_for(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 2)
    server = fake(FakeDoclingo())
    seen_at_first_wait = []
    monkeypatch.setattr(doclingo.time, "sleep", lambda _: seen_at_first_wait.append(len(server.uploads)))

    doclingo.convert_document(_pdf(tmp_path / "renstra.pdf", 6))

    assert seen_at_first_wait[0] == 3  # tiga bagian sudah antre sebelum menunggu yang pertama


def test_the_part_size_comes_from_the_settings(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 50)
    server = fake(FakeDoclingo())

    doclingo.convert_document(_pdf(tmp_path / "renstra.pdf", 120))

    assert server.uploads == [("renstra-hal1.pdf", 50), ("renstra-hal51.pdf", 50), ("renstra-hal101.pdf", 20)]


def test_a_page_that_always_fails_is_not_worth_retrying_the_document(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 2)
    fake(FakeDoclingo(max_pages=1, bad_page_text="renstra-hal2.pdf"))

    with pytest.raises(doclingo.DoclingoError) as failure:
        doclingo.convert_document(_pdf(tmp_path / "renstra.pdf", 2))

    assert failure.value.retryable is False


def test_the_waiting_and_processing_time_of_each_part_is_logged(fake, monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 2)
    fake(FakeDoclingo())

    with caplog.at_level("INFO", logger=doclingo.__name__):
        doclingo.convert_document(_pdf(tmp_path / "renstra.pdf", 3))

    messages = [record.getMessage() for record in caplog.records]
    assert any(m.startswith("Doclingo renstra-hal1.pdf (2 halaman): antre") for m in messages)
    assert any(m.startswith("Doclingo renstra.pdf: 3 halaman dalam 2 job") for m in messages)


class _Clock:
    """Waktu palsu: sleep memajukan jam, sehingga batas waktu dapat diuji tanpa menunggu."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_a_full_doclingo_makes_the_remaining_parts_wait_instead_of_failing_the_document(fake, monkeypatch, tmp_path):
    """Antrean Doclingo terbatas (8 job). Bagian yang ditolak (503 busy) menunggu giliran lalu diunggah, urut halaman."""
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 1)
    server = fake(FakeDoclingo(max_active=2))

    doc = doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 5))

    assert server.busy_rejections >= 1  # Doclingo memang sempat menolak
    assert server.peak_active <= 2
    assert [name for name, _ in server.uploads] == [f"pmk-hal{n}.pdf" for n in range(1, 6)]
    assert sorted(doc.pages) == [1, 2, 3, 4, 5]
    assert [t.prov[0].page_no for t in doc.texts] == [1, 2, 3, 4, 5]


@pytest.mark.parametrize("busy_status", [503, 429])
def test_busy_rejections_are_waited_out_for_both_busy_statuses(fake, monkeypatch, tmp_path, busy_status):
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 1)
    server = fake(FakeDoclingo(max_active=1, busy_status=busy_status))

    doc = doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 3))

    assert server.busy_rejections >= 1
    assert sorted(doc.pages) == [1, 2, 3]


def test_the_parts_that_were_accepted_are_kept_while_the_others_wait(fake, monkeypatch, tmp_path):
    """Tidak ada unggah ulang: tiap bagian diunggah tepat sekali walau ada penolakan di tengah."""
    monkeypatch.setattr(doclingo.settings, "DOCLING_PAGES_PER_PART", 1)
    server = fake(FakeDoclingo(max_active=2))

    doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 6))

    names = [name for name, _ in server.uploads]
    assert len(names) == len(set(names)) == 6


def test_it_gives_up_when_doclingo_stays_full_and_the_failure_is_retryable(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(doclingo, "time", _Clock())
    monkeypatch.setattr(doclingo.settings, "DOCLING_BUSY_TIMEOUT_SECONDS", 60)
    server = fake(FakeDoclingo(max_active=0))  # selalu penuh

    with pytest.raises(doclingo.DoclingoError, match="tetap penuh") as failure:
        doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 3))

    assert failure.value.retryable is True  # task Celery boleh mengulang
    assert server.busy_rejections >= 2  # sempat mencoba beberapa kali, tidak langsung menyerah
    assert server.uploads == []


def test_waiting_for_a_free_slot_does_not_hammer_doclingo(fake, monkeypatch, tmp_path):
    clock = _Clock()
    monkeypatch.setattr(doclingo, "time", clock)
    monkeypatch.setattr(doclingo.settings, "DOCLING_BUSY_RETRY_SECONDS", 10.0)
    monkeypatch.setattr(doclingo.settings, "DOCLING_POLL_INTERVAL_SECONDS", 3.0)
    monkeypatch.setattr(doclingo.settings, "DOCLING_BUSY_TIMEOUT_SECONDS", 100)
    server = fake(FakeDoclingo(max_active=0))

    with pytest.raises(doclingo.DoclingoError, match="tetap penuh"):
        doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 3))

    # sekitar 100 detik menunggu dengan jeda 10 detik: sepuluhan percobaan, bukan puluhan (pemantauan tiap 3 detik)
    assert 5 <= server.busy_rejections <= 15


def test_a_file_that_is_not_split_also_waits_when_doclingo_is_full(fake, tmp_path):
    server = fake(FakeDoclingo(busy_first=2))
    docx = tmp_path / "pmk.docx"
    docx.write_bytes(b"PK-docx")

    doc = doclingo.convert_document(docx)

    assert server.busy_rejections == 2
    assert server.uploads == [("pmk.docx", 1)]
    assert sorted(doc.pages) == [1]


def test_a_rejected_key_is_still_not_treated_as_busy(fake, tmp_path):
    server = fake(FakeDoclingo(convert_status=401))

    with pytest.raises(doclingo.DoclingoError) as failure:
        doclingo.convert_document(_pdf(tmp_path / "pmk.pdf", 2))

    assert not isinstance(failure.value, doclingo.DoclingoBusy)
    assert server.busy_rejections == 0


def test_a_541_page_pmk_fits_through_doclingos_8_job_queue(fake, tmp_path):
    """Kasus nyata: PMK 41/2026 (541 halaman) = 11 bagian, lebih banyak dari antrean Doclingo (8 job).
    Dulu bagian ke-9 ditolak 503 dan seluruh dokumen gagal; tiap percobaan ulang mengulang dari awal dan makin penuh."""
    server = fake(FakeDoclingo(max_active=8))

    doc = doclingo.convert_document(_pdf(tmp_path / "PMK 41 2026.pdf", 541))

    assert len(server.uploads) == 11
    assert server.busy_rejections >= 1
    assert server.peak_active <= 8
    assert len(doc.pages) == 541

