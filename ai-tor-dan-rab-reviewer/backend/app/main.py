"""
Entrypoint aplikasi FastAPI — Sistem Ulasan TOR dan RAB.

File ini hanya merakit aplikasi: membuat instance, memasang middleware, dan
mendaftarkan router. Endpoint didefinisikan di ``app/api/``.
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import health
from app.api.router import api_router
from app.core.config import settings

# Doc-acuan ingestion routes are deferred and intentionally not registered.

API = settings.API_V1_PREFIX

DOCS = settings.ENABLE_API_DOCS

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    # Dokumentasi bawaan FastAPI, dihasilkan otomatis dari router (kontrak §3.12).
    # Dimatikan di produksi lewat ENABLE_API_DOCS=false: ketiga URL lalu menjawab 404.
    docs_url=f"{API}/docs" if DOCS else None,           # Swagger UI — bisa mencoba endpoint langsung
    redoc_url=f"{API}/redoc" if DOCS else None,         # ReDoc — tampilan baca
    openapi_url=f"{API}/openapi.json" if DOCS else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    # Browser menyembunyikan header respons lintas origin kecuali yang diizinkan di sini.
    expose_headers=["X-Total-Count"],
)

# Seluruh endpoint publik: /api/v1/...
app.include_router(api_router, prefix=API)

# Alias tanpa versi untuk health probe internal (kontrak §1): /health
app.include_router(health.router, include_in_schema=False)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Pydantic's input can contain passwords or binary multipart values.
    details = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": details})


@app.get("/", include_in_schema=False)
def root() -> dict:
    """Berikan petunjuk singkat bagi pengunjung yang membuka root URL."""
    info = {"app": settings.APP_NAME, "status": "ok"}
    if DOCS:
        info["docs"] = f"{API}/docs"
    return info
