"""GET /health dan /health/ready (task 12.3, kontrak §3.12)."""
import logging

import pytest
from fastapi.testclient import TestClient

from app.api import health
from app.main import app
from tests.paths import API

ALL_SERVICES = ["postgres", "redis", "qdrant", "team1", "docling"]


def ok():
    return health.OK


def fail():
    raise ConnectionError("postgresql://admin:rahasia@db-internal:5432 refused")


@pytest.fixture
def client(monkeypatch):
    for name in health.CRITICAL:
        monkeypatch.setitem(health.CRITICAL, name, ok)
    for name in ("qdrant", "docling"):
        monkeypatch.setitem(health.OPTIONAL, name, ok)
    return TestClient(app)


def ready(client, path=f"{API}/health/ready"):
    response = client.get(path)
    return response.status_code, response.json()


def test_liveness_still_works(client):
    assert client.get("/health").json()["status"] == "ok"


@pytest.mark.parametrize("path", [f"{API}/health/ready", "/health/ready"])
def test_all_reachable_is_ok_on_versioned_and_alias_path(client, path):
    code, body = ready(client, path)

    assert code == 200
    assert body["status"] == "ok"
    assert list(body["checks"]) == ALL_SERVICES
    assert body["checks"]["team1"] == "unknown"


@pytest.mark.parametrize("service", ["postgres", "redis"])
def test_critical_dependency_down_returns_503(client, monkeypatch, service):
    monkeypatch.setitem(health.CRITICAL, service, fail)

    code, body = ready(client)

    assert code == 503
    assert body["status"] == "down"
    assert body["checks"][service] == "down"


@pytest.mark.parametrize("service", ["qdrant", "docling"])
def test_optional_dependency_down_is_degraded_but_200(client, monkeypatch, service):
    monkeypatch.setitem(health.OPTIONAL, service, fail)

    code, body = ready(client)

    assert code == 200
    assert body["status"] == "degraded"
    assert body["checks"][service] == "down"


def test_error_details_are_logged_not_returned(client, monkeypatch, caplog):
    monkeypatch.setitem(health.CRITICAL, "postgres", fail)

    with caplog.at_level(logging.WARNING, logger="app.api.health"):
        response = client.get(f"{API}/health/ready")

    assert "rahasia" not in response.text and "db-internal" not in response.text
    assert "postgres" in caplog.text


def test_docling_is_unknown_when_not_configured(monkeypatch):
    monkeypatch.setattr(health.settings, "DOCLING_BASE_URL", "")

    assert health.check_docling() == "unknown"


def test_docling_and_qdrant_probe_expected_urls(monkeypatch):
    calls = []

    def fake_get(url, headers=None, timeout=None):
        calls.append((url, headers, timeout))
        return type("R", (), {"raise_for_status": lambda self: None})()

    monkeypatch.setattr(health.httpx, "get", fake_get)
    monkeypatch.setattr(health.settings, "DOCLING_BASE_URL", "https://docling.example/")
    monkeypatch.setattr(health.settings, "QDRANT_URL", "http://qdrant:6333")
    monkeypatch.setattr(health.settings, "QDRANT_API_KEY", "kunci")

    assert health.check_docling() == "ok"
    assert health.check_qdrant() == "ok"
    assert calls == [
        ("https://docling.example/healthz", None, health.EXTERNAL_TIMEOUT_SECONDS),
        ("http://qdrant:6333/readyz", {"api-key": "kunci"}, health.TIMEOUT_SECONDS),
    ]


def test_readiness_is_public_and_hidden_alias_not_in_schema(client):
    paths = client.get(f"{API}/openapi.json").json()["paths"]

    assert f"{API}/health/ready" in paths
    assert "/health/ready" not in paths


def test_hanging_dependency_is_reported_down_within_time_limit(client, monkeypatch):
    import threading
    import time

    release = threading.Event()
    monkeypatch.setattr(health, "TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(health, "EXTERNAL_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setitem(health.CRITICAL, "postgres", lambda: release.wait(10) or health.OK)

    started = time.monotonic()
    code, body = ready(client)
    elapsed = time.monotonic() - started
    release.set()

    assert code == 503
    assert body["checks"]["postgres"] == "down"
    assert body["checks"]["redis"] == "ok"
    assert elapsed < 3


def _records(caplog, name):
    return [r for r in caplog.records if r.name == "app.api.health" and name in r.getMessage()]


def test_expected_network_failure_logs_one_line_without_traceback(caplog):
    import httpx

    def timeout():
        raise httpx.ReadTimeout("timed out for https://user:rahasia@docling.example/health")

    with caplog.at_level(logging.WARNING, logger="app.api.health"):
        assert health._run("docling", timeout) == "down"

    [record] = _records(caplog, "docling")
    assert record.getMessage() == "Health check docling gagal: ReadTimeout"
    assert record.exc_info is None
    assert "rahasia" not in caplog.text


def test_unexpected_error_still_logs_full_traceback(caplog):
    def bug():
        raise KeyError("bug di kode")

    with caplog.at_level(logging.WARNING, logger="app.api.health"):
        assert health._run("qdrant", bug) == "down"

    [record] = _records(caplog, "qdrant")
    assert record.exc_info is not None



def test_docling_gets_a_longer_timeout_than_internal_services():
    # Docling kampus lewat internet biasa menjawab 0,6–1,5 detik; layanan internal tetap ketat.
    assert health.EXTERNAL_TIMEOUT_SECONDS == 5.0
    assert health.TIMEOUT_SECONDS == 2.0


def test_slow_docling_within_five_seconds_is_still_ok(client, monkeypatch):
    import threading

    # 3,5 detik: melewati batas total lama (±3 detik), masih di dalam batas baru (±6 detik).
    monkeypatch.setitem(health.OPTIONAL, "docling", lambda: threading.Event().wait(3.5) or health.OK)

    code, body = ready(client)

    assert code == 200
    assert body["checks"]["docling"] == "ok"
