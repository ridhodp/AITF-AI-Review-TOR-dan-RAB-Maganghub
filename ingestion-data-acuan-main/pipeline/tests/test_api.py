import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient

from api import app, make_unique_document_id


def test_health_returns_ok():
    with TestClient(app) as client:
        response = client.get('/health')
    assert response.status_code == 200
    assert response.json()['status'] == 'ok'


def test_ingest_rejects_non_pdf():
    with TestClient(app) as client:
        response = client.post('/v1/ingest', data={
            'title': 'Test', 'category': 'Lainnya'
        }, files={'file': ('test.txt', b'not pdf', 'text/plain')})
    assert response.status_code == 415


def test_generated_ids_are_unique_for_same_filename():
    first = make_unique_document_id('same.pdf')
    second = make_unique_document_id('same.pdf')
    assert first != second
    assert first.startswith('doc-same-')


def test_requested_id_is_only_a_prefix(monkeypatch):
    monkeypatch.setattr('api.document_id_exists', lambda _doc_id: False)
    resolved = make_unique_document_id('file.pdf', requested_id='DOC-1')
    assert resolved.startswith('DOC-1-')
    assert resolved != 'DOC-1'


def test_ingest_always_assigns_and_returns_unique_id(monkeypatch):
    submitted = {}
    def fake_submit(path, metadata):
        submitted.update(metadata)
        return {'job_id': 'job-test', 'status': 'queued'}
    monkeypatch.setattr('api.submit_job', fake_submit)
    with TestClient(app) as client:
        response = client.post('/v1/ingest', data={
            'document_id': 'DOC-MANUAL', 'title': 'Test', 'category': 'Lainnya'
        }, files={'file': ('test.pdf', b'%PDF-1.4 fake', 'application/pdf')})
    assert response.status_code == 202
    assert response.json()['document_id'].startswith('DOC-MANUAL-')
    assert submitted['document_id'] == response.json()['document_id']
    assert response.json()['status_url'] == '/v1/jobs/job-test'
