"""Health check (kontrak §3.12).

Dipasang dua kali di ``main.py``: di bawah prefix versi (``/api/v1/health``) dan
sebagai alias tanpa versi (``/health``) untuk probe Docker/load balancer.

- ``/health``: liveness, yaitu proses aplikasi hidup.
- ``/health/ready``: readiness, yaitu dependensi yang dibutuhkan bisa dihubungi.
"""
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait

import httpx
import redis as redis_lib
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.core.database import engine

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])

# Layanan di jaringan Docker yang sama (Postgres, Redis, Qdrant) seharusnya menjawab
# cepat; lambat berarti ada masalah. Docling kampus dihubungi lewat internet dan biasa
# menjawab 0,6–1,5 detik, jadi diberi waktu lebih agar tidak sering tampil degraded.
TIMEOUT_SECONDS = 2.0
EXTERNAL_TIMEOUT_SECONDS = 5.0
OK, DOWN, UNKNOWN = "ok", "down", "unknown"


@router.get("/health")
def health_check() -> dict:
    """Liveness: aplikasi hidup dan bisa melayani request."""
    return {"status": "ok", "app": settings.APP_NAME, "version": settings.APP_VERSION}


# ---------------------------------------------------------------------------
# Readiness
# ---------------------------------------------------------------------------

def check_postgres() -> str:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return OK


def check_redis() -> str:
    client = redis_lib.from_url(
        settings.REDIS_URL, socket_connect_timeout=TIMEOUT_SECONDS, socket_timeout=TIMEOUT_SECONDS
    )
    try:
        client.ping()
    finally:
        client.close()
    return OK


def _http_ok(url: str, headers: dict | None = None, timeout: float | None = None) -> str:
    response = httpx.get(url, headers=headers, timeout=timeout or TIMEOUT_SECONDS)
    response.raise_for_status()
    return OK


def check_qdrant() -> str:
    headers = {"api-key": settings.QDRANT_API_KEY} if settings.QDRANT_API_KEY else None
    return _http_ok(f"{settings.QDRANT_URL.rstrip('/')}/readyz", headers)


def check_docling() -> str:
    if not settings.DOCLING_BASE_URL:
        return UNKNOWN  # belum dikonfigurasi
    return _http_ok(f"{settings.DOCLING_BASE_URL.rstrip('/')}/healthz", None, EXTERNAL_TIMEOUT_SECONDS)  # tanpa kunci


def check_team1() -> str:
    # Modul Tim 1 ada di dalam repo (bukan layanan HTTP), jadi tidak ada yang bisa
    # di-ping. Memastikannya bekerja berarti menjalankan ekstraksi sungguhan.
    return UNKNOWN


# Tanpa PostgreSQL dan Redis, login pun tidak bisa: aplikasi dianggap tidak siap.
# Dependensi lain hanya memengaruhi pipeline review, jadi cukup "degraded".
CRITICAL: dict[str, Callable[[], str]] = {"postgres": check_postgres, "redis": check_redis}
OPTIONAL: dict[str, Callable[[], str]] = {"qdrant": check_qdrant, "team1": check_team1, "docling": check_docling}


# Kegagalan jaringan yang wajar terjadi (layanan lambat atau mati): cukup satu baris
# log. Error lain berarti kemungkinan bug, jadi traceback lengkap tetap dicatat.
EXPECTED_FAILURES = (
    httpx.TransportError,          # timeout, koneksi ditolak, DNS
    httpx.HTTPStatusError,         # layanan menjawab 4xx/5xx
    redis_lib.exceptions.ConnectionError,
    redis_lib.exceptions.TimeoutError,
    OperationalError,              # PostgreSQL tidak bisa dihubungi
)


def _run(name: str, check: Callable[[], str]) -> str:
    try:
        return check()
    except EXPECTED_FAILURES as exc:
        # Hanya nama jenis error: pesannya bisa memuat URL beserta kredensial.
        logger.warning("Health check %s gagal: %s", name, type(exc).__name__)
        return DOWN
    except Exception:
        # Detail error (host, kredensial di URL) hanya ke log, tidak ke response publik.
        logger.warning("Health check %s gagal karena error tak terduga", name, exc_info=True)
        return DOWN


def _run_all(checks: dict[str, Callable[[], str]]) -> dict[str, str]:
    """Jalankan semua cek bersamaan; yang belum selesai dalam batas waktu dianggap down.

    Koneksi PostgreSQL tidak punya timeout sendiri, jadi server database yang
    menggantung tidak boleh membuat endpoint ini ikut menggantung.
    """
    pool = ThreadPoolExecutor(max_workers=len(checks), thread_name_prefix="health")
    futures = {name: pool.submit(_run, name, fn) for name, fn in checks.items()}
    # Satu detik lebih lama dari batas terpanjang, agar cek yang wajar sempat selesai.
    wait(futures.values(), timeout=max(TIMEOUT_SECONDS, EXTERNAL_TIMEOUT_SECONDS) + 1)
    pool.shutdown(wait=False, cancel_futures=True)  # thread yang menggantung tidak ditunggu
    results = {}
    for name, future in futures.items():
        if future.done():
            results[name] = future.result()
        else:
            logger.warning("Health check %s melewati batas waktu", name)
            results[name] = DOWN
    return results


@router.get(
    "/health/ready",
    responses={503: {"description": "PostgreSQL atau Redis tidak dapat dihubungi"}},
)
def readiness_check() -> JSONResponse:
    """**Readiness**: apakah dependensi aplikasi bisa dihubungi.

    - `down` (503): PostgreSQL atau Redis gagal; login dan semua fitur terganggu.
    - `degraded` (200): Qdrant atau Docling gagal; pipeline review terganggu.
    - `ok` (200): semua yang bisa dicek berjalan. `unknown` berarti tidak bisa
      dicek atau belum dikonfigurasi, dan tidak menurunkan status.
    """
    checks = _run_all({**CRITICAL, **OPTIONAL})
    if any(checks[name] == DOWN for name in CRITICAL):
        status, code = "down", 503
    elif DOWN in checks.values():
        status, code = "degraded", 200
    else:
        status, code = "ok", 200
    return JSONResponse(status_code=code, content={"status": status, "checks": checks})
