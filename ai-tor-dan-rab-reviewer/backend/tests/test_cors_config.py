"""Tests for FastAPI health endpoint and production CORS policy wiring."""
from fastapi.testclient import TestClient

from app.main import app
from tests.paths import API


def test_swagger_ui_is_served_under_version_prefix():
    response = TestClient(app).get(f"{API}/docs")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "swagger-ui" in response.text
    assert f"{API}/openapi.json" in response.text


def test_redoc_is_served_under_version_prefix():
    response = TestClient(app).get(f"{API}/redoc")
    assert response.status_code == 200
    assert "redoc" in response.text.lower()
    assert f"{API}/openapi.json" in response.text


def test_openapi_endpoint_remains_available():
    response = TestClient(app).get(f"{API}/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert f"{API}/auth/login" in paths
    assert "/health" not in paths  # alias tanpa versi tidak ditampilkan di dokumentasi


def test_unversioned_docs_are_not_exposed():
    client = TestClient(app)
    for path in ("/docs", "/redoc", "/openapi.json", f"{API}/docs/data"):
        assert client.get(path).status_code == 404, path


def test_health_endpoint_is_available():
    response = TestClient(app).get(f"{API}/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_compat_health_endpoint_is_available():
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_root_endpoint_describes_api():
    response = TestClient(app).get("/")

    assert response.status_code == 200
    assert response.json()["docs"] == f"{API}/docs"


def test_cors_preflight_allows_configured_frontend_origin():
    response = TestClient(app).options(
        f"{API}/auth/login",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "POST" in response.headers["access-control-allow-methods"]


def test_total_count_header_is_readable_by_browser_frontends():
    # Tanpa Access-Control-Expose-Headers, JavaScript di browser tidak bisa membaca X-Total-Count.
    from app.core.config import settings

    origin = settings.CORS_ALLOWED_ORIGINS[0]
    response = TestClient(app).get(f"{API}/health", headers={"Origin": origin})

    assert "x-total-count" in response.headers["access-control-expose-headers"].lower()


def test_api_docs_can_be_disabled_for_production(monkeypatch):
    # main.py membaca ENABLE_API_DOCS saat aplikasi dirakit, jadi modulnya dimuat ulang.
    import importlib

    import app.main as main_module
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_API_DOCS", False)
    try:
        prod = TestClient(importlib.reload(main_module).app)
        for path in (f"{API}/docs", f"{API}/redoc", f"{API}/openapi.json"):
            assert prod.get(path).status_code == 404, path
        assert "docs" not in prod.get("/").json()
        assert prod.get(f"{API}/health").status_code == 200  # API tetap jalan
    finally:
        monkeypatch.setattr(settings, "ENABLE_API_DOCS", True)
        importlib.reload(main_module)
