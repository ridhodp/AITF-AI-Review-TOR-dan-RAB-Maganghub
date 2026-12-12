"""
Konfigurasi aplikasi menggunakan Pydantic Settings.
Semua environment variables dibaca dari file .env atau environment sistem.
"""

from functools import lru_cache
from typing import Literal

from pydantic import PositiveFloat, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Konfigurasi terpusat untuk seluruh aplikasi.
    Nilai default bersifat development-friendly; override via .env di production.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # -------------------------------------------------------------------------
    # Aplikasi
    # -------------------------------------------------------------------------
    APP_NAME: str = "Sistem Ulasan TOR dan RAB"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    # Swagger/ReDoc/openapi.json. Matikan di produksi (docker-compose.prod.yml) agar
    # daftar endpoint tidak terbuka untuk publik.
    ENABLE_API_DOCS: bool = True
    # Prefix seluruh endpoint publik (kontrak §1, PRD K-22). Satu-satunya tempat
    # versi API ditulis; router hanya menyebut nama resource-nya.
    API_V1_PREFIX: str = "/api/v1"

    # -------------------------------------------------------------------------
    # Database PostgreSQL
    # -------------------------------------------------------------------------
    DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/tor_rab_db"
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20

    # -------------------------------------------------------------------------
    # Redis
    # -------------------------------------------------------------------------
    REDIS_URL: str = "redis://localhost:6379/0"

    # Batas percobaan login yang gagal per username (app.services.login_throttle).
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # -------------------------------------------------------------------------
    # Qdrant Vector Database
    # -------------------------------------------------------------------------
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = ""
    # Nama ikut model: vektor 1024 dim tidak bisa ditulis ke collection e5 lama (768), yang disimpan untuk rollback.
    QDRANT_COLLECTION_NAME: str = "doc_acuan_qwen3"
    QDRANT_VECTOR_SIZE: int = 1024  # harus sama dengan dimensi EMBEDDING_MODEL_NAME

    # -------------------------------------------------------------------------
    # LLM (API kompatibel OpenAI). Tim A: butir TOR I.M-I.R; Tim B: substansi dan kategorisasi.
    # Kosong = belum dikonfigurasi; butir yang membutuhkannya diberi status "Terjadi Kesalahan pada proses".
    # -------------------------------------------------------------------------
    LLM_TEAM_A_BASE_URL: str = ""
    LLM_TEAM_A_API_KEY: str = ""
    LLM_TEAM_A_MODEL: str = ""
    LLM_TEAM_B_BASE_URL: str = ""
    LLM_TEAM_B_API_KEY: str = ""
    LLM_TEAM_B_MODEL: str = ""
    # Prompt Screening 1 Tim B (app.services.review.prompt_profiles): auto = mengikuti LLM_TEAM_B_MODEL (allscreen -> exp05,
    # allscreen7des -> exp06, tor-screen1 -> v84; model lain -> exp05); exp05 / exp06 / v84 = paksa profil itu.
    LLM_TEAM_B_PROMPT: Literal["auto", "exp05", "exp06", "v84"] = "auto"
    # Model (adapter) Tim B untuk pengecekan kategori (Screening 2), mis. tor-screen2; kosong = LLM_TEAM_B_MODEL.
    LLM_TEAM_B_CATEGORY_MODEL: str = ""
    # Model di server Tim A untuk merapikan baris RAB yang mencurigakan (rab_llm_refine Tim A, sesudah parser): Qwen3-8B
    # tanpa adapter, model bawaan Tim A. Kosong = tanpa LLM (hanya perapian berbasis aturan; sisanya hasil parser).
    LLM_RAB_REFINE_MODEL: str = "qwen3-8b"
    LLM_TIMEOUT_SECONDS: int = 180  # sama dengan generation.timeout llm_config.json (EXP05)
    # Panggilan model yang dikirim bersamaan per tim (bagian Tim A, item Tim B, perapian baris RAB); 1 = berurutan seperti dulu.
    # Sesuaikan dengan kapasitas server vLLM (max_num_seqs); Tim A dan Tim B berjalan bersamaan, masing-masing dengan batas ini.
    LLM_MAX_PARALLEL: int = 4
    # HANYA UNTUK UJI: folder berkas hasil ekstraksi (tor.json, rab.json, format_check.json) yang dipakai menggantikan
    # modul ekstraksi Tim A selama belum terisi. Kosong di produksi.
    DEV_EXTRACTION_DIR: str = ""
    LLM_MAX_TOKENS: int = 2048  # sama dengan generation.max_tokens llm_config.json (EXP05)
    # Matikan mode berpikir model (Qwen3: chat_template_kwargs.enable_thinking=false) agar token tidak habis untuk penalaran.
    # Hanya untuk server vLLM/SGLang; layanan lain bisa menolak parameter ini. Blok <think> yang tetap muncul dibuang klien.
    LLM_DISABLE_THINKING: bool = False
    # Jawaban yang punya skema (sekarang Tim A) dipaksa mengikuti skema JSON-nya di server (response_format json_schema):
    # kunci dan bentuk JSON selalu benar. Matikan bila server LLM tidak mendukung json_schema (galat 400).
    LLM_JSON_SCHEMA: bool = True
    # Tampilan acuan hasil pencarian (RAG) untuk ROCAN: "semua" = daftar lipat semua acuan yang dikirim ke model, yang
    # dikutip bertanda "dikutip AI"; "dikutip" = hanya acuan yang dikutip AI, di daftar bukti. Data tersimpan tetap lengkap.
    RAG_REFERENCES_DISPLAY: Literal["semua", "dikutip"] = "semua"

    # Deskripsi gambar TOR pada tahap ekstraksi. Isi URL lengkap chat completions untuk mengaktifkan.
    VLM_ENDPOINT_URL: str = ""
    VLM_MODEL_ID: str = "Qwen3VL"
    VLM_API_KEY: str = ""
    VLM_TIMEOUT_SECONDS: PositiveFloat = 30

    # -------------------------------------------------------------------------
    # JWT Autentikasi
    # -------------------------------------------------------------------------
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # -------------------------------------------------------------------------
    # File Storage
    # -------------------------------------------------------------------------
    FILE_STORAGE_BACKEND: Literal["local", "s3"] = "local"
    FILE_STORAGE_PATH: str = "./storage"  # Path lokal relatif terhadap root backend
    # Konfigurasi S3-compatible (opsional, aktif jika FILE_STORAGE_BACKEND=s3)
    FILE_STORAGE_S3_BUCKET: str = ""
    FILE_STORAGE_S3_ENDPOINT_URL: str = ""
    FILE_STORAGE_S3_ACCESS_KEY: str = ""
    FILE_STORAGE_S3_SECRET_KEY: str = ""
    FILE_STORAGE_S3_REGION: str = "us-east-1"

    # -------------------------------------------------------------------------
    # Batasan Upload File
    # -------------------------------------------------------------------------
    MAX_FILE_SIZE_MB: int = 20  # Batas ukuran file TOR/RAB upload dalam MB (OQ-08: dikunci)
    # Dokumen acuan lebih besar (lampiran RPJMN 24-58 MB); batas layanan Docling ±100 MB (PRD §9).
    REFERENCE_DOCUMENT_MAX_FILE_SIZE_MB: int = 100

    # -------------------------------------------------------------------------
    # Draf Pengajuan (jumlah resubmisi tidak dibatasi; PRD K-35)
    # -------------------------------------------------------------------------
    MAX_DRAF_PENGAJUAN: int = 20  # Draf pengajuan (baru + revisi) per Satker; membatasi PDF terbengkalai di storage

    # -------------------------------------------------------------------------
    # Pencarian dokumen acuan (RAG) untuk item ``llm_rag`` dan kategorisasi
    # -------------------------------------------------------------------------
    RAG_TOP_K: int = 5  # potongan acuan (R*) yang dikirim ke model per item: top 5
    RAG_MIN_SCORE: float = 0.0  # potongan di bawah skor ini dibuang

    # -------------------------------------------------------------------------
    # Doclingo, layanan Docling kampus (https://dts-lab.web.id/doclingo): konversi PDF/DOCX dokumen acuan.
    # Kunci agen (Bearer) dari admin Doclingo; tanpa kunci, API menjawab 401 karena login Google aktif.
    # -------------------------------------------------------------------------
    DOCLING_BASE_URL: str = ""
    DOCLING_API_KEY: str = ""
    DOCLING_POLL_INTERVAL_SECONDS: float = 3.0
    DOCLING_REQUEST_TIMEOUT_SECONDS: int = 300  # unggah dan unduh satu bagian dokumen
    # Halaman per job Doclingo. Bagian yang gagal dibelah dua otomatis, jadi angka besar aman tetapi bisa membuang
    # waktu satu percobaan gagal (100 halaman selalu gagal pada Renstra yang penuh matriks lanskap).
    DOCLING_PAGES_PER_PART: int = 50
    # Antrean Doclingo terbatas (8 job; penuh -> 503 busy). Bagian yang ditolak karena penuh menunggu giliran dan diunggah
    # lagi, tidak menggagalkan dokumen. Menyerah (galat sementara, task diulang) bila selama batas ini tidak satu bagian
    # pun diterima dan tidak ada bagian kita yang sedang dikerjakan.
    DOCLING_BUSY_RETRY_SECONDS: float = 10.0
    DOCLING_BUSY_TIMEOUT_SECONDS: int = 20 * 60

    # -------------------------------------------------------------------------
    # Embedding Model
    # -------------------------------------------------------------------------
    # OQ-02: Qwen3 dipilih dari eval retrieval chunk TOR -> dokumen acuan (Nov 2026). Ganti model lewat .env:
    # prefix, QDRANT_VECTOR_SIZE dan QDRANT_COLLECTION_NAME harus ikut berubah, lalu re-ingest.
    # Query prefix = prompt "query" bawaan model, persis yang dipakai saat eval; ubah hanya setelah eval ulang.
    EMBEDDING_MODEL_NAME: str = "Qwen/Qwen3-Embedding-0.6B"  # 1024 dim
    EMBEDDING_QUERY_PREFIX: str = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"
    EMBEDDING_PASSAGE_PREFIX: str = ""
    # Batas per chunk, bukan ukuran chunk (teks naratif tetap 400 token di HybridChunker). Pada 512, 136 dari 934
    # baris Renstra (maks 816 token dengan jalur seksinya) terpotong jadi beberapa jendela; 1024 menjaga 1 baris = 1 chunk.
    EMBEDDING_MAX_SEQ_LENGTH: int = 1024
    # Memori embedding di CPU naik dengan batch x panjang chunk^2. Diukur di worker VPS (batas 6 GiB, model fp32 ~2,9 GB):
    # batch 32 OOM (SIGKILL) untuk Perpres 39 (chunk ~450 token); untuk chunk 1024 token batch 8 OOM, batch 4 5,2 GB,
    # batch 2 4,1 GB. Batch 2 juga tidak lebih lambat di CPU (1,02 dtk/chunk vs 1,18 pada batch 8). GPU (Kaggle) boleh lebih besar.
    EMBEDDING_BATCH_SIZE: int = 2
    # Endpoint /v1/embeddings (kompatibel OpenAI) dengan model yang sama, mis. https://emp4tblznugs.aitalent.web.id/v1.
    # Kosong = model dijalankan di worker (CPU). Model harus sama dengan EMBEDDING_MODEL_NAME agar koleksi Qdrant cocok.
    EMBEDDING_API_URL: str = ""
    EMBEDDING_API_MODEL: str = "qwen3-embedding"
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_API_TIMEOUT_SECONDS: int = 60
    EMBEDDING_API_BATCH_SIZE: int = 32
    # Permintaan embedding yang dikirim sekaligus; 1 = berurutan. 960 potongan (uji Des 2026): 24 dtk berurutan, 7 dtk pada 4.
    EMBEDDING_API_PARALLEL: int = 4

    # -------------------------------------------------------------------------
    # Celery Task Queue
    # -------------------------------------------------------------------------
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    CELERY_TASK_MAX_RETRIES: int = 3
    CELERY_TASK_RETRY_DELAY_SECONDS: int = 60

    # -------------------------------------------------------------------------
    # CORS (untuk development; batasi di production)
    # -------------------------------------------------------------------------
    CORS_ALLOWED_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # -------------------------------------------------------------------------
    # Validators
    # -------------------------------------------------------------------------
    @field_validator("MAX_FILE_SIZE_MB")
    @classmethod
    def validate_max_file_size(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("MAX_FILE_SIZE_MB harus lebih besar dari 0")
        if v > 500:
            raise ValueError("MAX_FILE_SIZE_MB tidak boleh melebihi 500 MB")
        return v

    @field_validator("JWT_SECRET")
    @classmethod
    def validate_jwt_secret(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("JWT_SECRET harus minimal 32 karakter untuk keamanan")
        return v

    @field_validator("CORS_ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_cors_allowed_origins(cls, value):
        """Allow CORS origins as JSON array or comma-separated env string."""
        if isinstance(value, str):
            import json
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                pass
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def max_file_size_bytes(self) -> int:
        """Batas ukuran file dalam bytes."""
        return self.MAX_FILE_SIZE_MB * 1024 * 1024

    @property
    def celery_broker(self) -> str:
        """URL broker Celery (alias dari CELERY_BROKER_URL)."""
        return self.CELERY_BROKER_URL

    @property
    def celery_backend(self) -> str:
        """URL result backend Celery (alias dari CELERY_RESULT_BACKEND)."""
        return self.CELERY_RESULT_BACKEND


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Mengembalikan instance Settings yang di-cache.
    Gunakan fungsi ini di seluruh aplikasi sebagai dependency FastAPI
    atau import langsung.

    Contoh sebagai FastAPI dependency:
        from fastapi import Depends
        from app.core.config import Settings, get_settings

        @app.get("/info")
        def info(settings: Settings = Depends(get_settings)):
            return {"app": settings.APP_NAME}
    """
    return Settings()


# Instance global yang siap digunakan langsung
settings: Settings = get_settings()
