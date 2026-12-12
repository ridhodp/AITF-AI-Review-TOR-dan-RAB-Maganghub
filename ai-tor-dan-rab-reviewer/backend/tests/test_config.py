"""
Unit tests untuk app/core/config.py.
Memverifikasi bahwa Settings dapat di-inisialisasi dan semua field memiliki
nilai default yang valid.
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


class TestSettingsDefaults:
    """Verifikasi nilai default Settings yang digunakan di development."""

    @pytest.fixture(autouse=True)
    def valid_jwt_secret(self, monkeypatch):
        monkeypatch.setenv("JWT_SECRET", "test-secret-for-config-tests-123456")
        get_settings.cache_clear()
        yield
        get_settings.cache_clear()
        monkeypatch.delenv("JWT_SECRET", raising=False)
        get_settings.cache_clear()

    def _settings(self, **overrides):
        return Settings(JWT_SECRET="test-secret-for-config-tests-123456", **overrides)


    def test_settings_instantiates_with_defaults(self):
        """Settings harus dapat di-inisialisasi tanpa environment variables apapun."""
        s = self._settings()
        assert s is not None

    def test_database_url_has_default(self):
        s = self._settings()
        assert "postgresql" in s.DATABASE_URL

    def test_redis_url_has_default(self):
        s = self._settings()
        assert s.REDIS_URL.startswith("redis://")

    def test_qdrant_url_has_default(self):
        s = self._settings()
        assert s.QDRANT_URL.startswith("http")

    def test_jwt_algorithm_is_hs256(self):
        s = self._settings()
        assert s.JWT_ALGORITHM == "HS256"

    def test_max_file_size_mb_positive(self):
        s = self._settings()
        assert s.MAX_FILE_SIZE_MB > 0

    def test_llm_and_retrieval_settings_have_usable_defaults(self):
        s = self._settings()
        assert s.LLM_TIMEOUT_SECONDS > 0 and s.LLM_MAX_TOKENS > 0
        assert s.RAG_TOP_K > 0 and 0 <= s.RAG_MIN_SCORE < 1

    def test_deferred_docling_url_defaults_to_empty(self, monkeypatch):
        # Uji nilai default di kode, bukan isi .env mesin yang menjalankan test:
        # abaikan env var (dari env_file docker compose) dan file .env.
        monkeypatch.delenv("DOCLING_BASE_URL", raising=False)
        assert self._settings(_env_file=None).DOCLING_BASE_URL == ""

    def test_embedding_model_name_set(self):
        s = self._settings(_env_file=None)
        assert s.EMBEDDING_MODEL_NAME == "Qwen/Qwen3-Embedding-0.6B"
        assert s.EMBEDDING_PASSAGE_PREFIX == ""
        assert s.EMBEDDING_MAX_SEQ_LENGTH == 1024  # baris tabel terpanjang (~820 token) tetap satu chunk
        assert s.EMBEDDING_BATCH_SIZE == 2  # batch 32 membuat worker CPU (batas 6 GiB) kena OOM
        assert s.EMBEDDING_QUERY_PREFIX.startswith("Instruct: ") and s.EMBEDDING_QUERY_PREFIX.endswith("\nQuery:")

    def test_qdrant_vector_size(self):
        """Dimensi vektor harus sesuai dengan Qwen3-Embedding-0.6B (1024 dim, OQ-02 diputuskan)."""
        s = self._settings(_env_file=None)
        assert s.QDRANT_VECTOR_SIZE == 1024
        assert s.QDRANT_COLLECTION_NAME == "doc_acuan_qwen3"

    def test_rag_references_show_everything_unless_overridden(self, monkeypatch):
        monkeypatch.delenv("RAG_REFERENCES_DISPLAY", raising=False)
        assert self._settings().RAG_REFERENCES_DISPLAY == "semua"
        monkeypatch.setenv("RAG_REFERENCES_DISPLAY", "dikutip")
        assert self._settings().RAG_REFERENCES_DISPLAY == "dikutip"

    def test_max_file_size_bytes_property(self):
        s = Settings(MAX_FILE_SIZE_MB=10)
        assert s.max_file_size_bytes == 10 * 1024 * 1024


class TestSettingsValidation:
    """Verifikasi bahwa validators Settings berfungsi dengan benar."""

    def test_invalid_max_file_size_zero_raises(self):
        with pytest.raises(ValidationError):
            Settings(MAX_FILE_SIZE_MB=0)

    def test_invalid_max_file_size_too_large_raises(self):
        with pytest.raises(ValidationError):
            Settings(MAX_FILE_SIZE_MB=501)

    def test_old_env_with_max_resubmisi_is_still_accepted(self):
        """Batas resubmisi dicabut (PRD K-35). .env lama yang masih memuat MAX_RESUBMISI tidak boleh membuat start gagal."""
        s = Settings(MAX_RESUBMISI=3)
        assert not hasattr(s, "MAX_RESUBMISI")

    def test_unknown_rag_references_display_raises(self):
        with pytest.raises(ValidationError):
            Settings(RAG_REFERENCES_DISPLAY="semuaa")

    def test_jwt_secret_too_short_raises(self):
        with pytest.raises(ValidationError):
            Settings(JWT_SECRET="tooshort")

    def test_jwt_secret_exactly_32_chars_accepted(self):
        secret = "a" * 32
        s = Settings(JWT_SECRET=secret)
        assert s.JWT_SECRET == secret


class TestGetSettings:
    """Verifikasi behavior get_settings() cache."""

    def test_get_settings_returns_settings_instance(self):
        s = get_settings()
        assert isinstance(s, Settings)

    def test_get_settings_is_cached(self):
        """Dua panggilan berturut-turut harus mengembalikan objek yang sama."""
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2
