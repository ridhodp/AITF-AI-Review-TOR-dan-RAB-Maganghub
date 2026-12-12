import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / 'pipeline.py'
spec = importlib.util.spec_from_file_location('extractor_pipeline', MODULE_PATH)
pipeline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pipeline)
make_point_id = pipeline.make_point_id
normalize_chunks = pipeline.normalize_chunks
write_raw_response = pipeline.write_raw_response
extract_hierarchical = pipeline.extract_hierarchical


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
    def raise_for_status(self):
        pass
    def json(self):
        return self.payload


def test_async_poll_reads_docling_task_status_field(tmp_path, monkeypatch):
    pdf = tmp_path / 'input.pdf'
    pdf.write_bytes(b'%PDF-1.4 test')
    monkeypatch.setattr(pipeline, 'OUTPUT_DIR', tmp_path / 'out')
    monkeypatch.setattr(pipeline, 'DOCLING_BASE_URL', 'https://docling.test')
    monkeypatch.setattr(pipeline, 'MAX_FILE_BYTES', 1000)
    monkeypatch.setattr(pipeline.requests, 'post', lambda *a, **k: FakeResponse({'task_id': 'task-1'}))
    responses = iter([
        FakeResponse({'task_id': 'task-1', 'task_status': 'started'}),
        FakeResponse({'task_id': 'task-1', 'task_status': 'success'}),
        FakeResponse({'chunks': [{'filename': 'input.pdf', 'chunk_index': 0,
                                  'text': 'Pasal 1', 'page_numbers': [1]}],
                      'status': 'success', 'processing_time': 1.0}),
    ])
    monkeypatch.setattr(pipeline.requests, 'get', lambda *a, **k: next(responses))
    result = extract_hierarchical(pdf, document_id='DOC-1', title='Test',
                                  category='Lainnya', use_async=True,
                                  timeout=10, poll_interval=0)
    assert result['chunk_count'] == 1
    assert result['chunks'][0]['text'] == 'Pasal 1'


def test_make_point_id_returns_qdrant_accepted_uuid():
    point_id = make_point_id("DOC-1", 3)
    assert str(__import__('uuid').UUID(point_id)) == point_id


def test_normalize_chunks_preserves_provenance_and_metadata():
    api = {"chunks": [{
        "filename": "act.pdf", "chunk_index": 3, "text": "Pasal 2 isi",
        "headings": ["Pasal 2"], "page_numbers": [4, 5],
        "doc_items": ["#/texts/1"], "metadata": {"origin": {"binary_hash": 123}},
    }]}
    rows = normalize_chunks(api, document_id="DOC-1", title="Act", category="Perpres")
    assert rows == [{
        "id": make_point_id("DOC-1", 3), "document_id": "DOC-1", "title": "Act",
        "category": "Perpres", "source_file": "act.pdf", "chunk_index": 3,
        "text": "Pasal 2 isi", "headings": ["Pasal 2"], "page_numbers": [4, 5],
        "doc_items": ["#/texts/1"], "source_metadata": {"origin": {"binary_hash": 123}},
    }]


def test_normalize_chunks_discards_blank_and_duplicate_text_only():
    api = {"chunks": [
        {"filename": "a.pdf", "chunk_index": 0, "text": "  ", "page_numbers": [1]},
        {"filename": "a.pdf", "chunk_index": 1, "text": "SALINAN", "page_numbers": [1]},
        {"filename": "a.pdf", "chunk_index": 2, "text": "SALINAN", "page_numbers": [1]},
        {"filename": "a.pdf", "chunk_index": 3, "text": "Isi penting", "page_numbers": [2]},
    ]}
    rows = normalize_chunks(api, document_id="DOC-2", title="T", category="Lainnya")
    assert [r["text"] for r in rows] == ["SALINAN", "Isi penting"]
    assert [r["chunk_index"] for r in rows] == [1, 3]


def test_write_raw_response_is_valid_json(tmp_path: Path):
    path = tmp_path / "response.json"
    write_raw_response(path, {"chunks": [], "status": "success"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"chunks": [], "status": "success"}
