"""
Tests untuk FileStorageService (task 7.1).

Mencakup:
  - Unit tests untuk LocalFileStorageService
  - Test validasi path traversal
  - Test factory get_file_storage_service()
"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.services.file_storage import (
    LocalFileStorageService,
    S3FileStorageService,
    get_file_storage_service,
)


# ---------------------------------------------------------------------------
# Helper: buat UploadFile mock yang menyerupai FastAPI UploadFile
# ---------------------------------------------------------------------------


def _make_upload_file(filename: str, content: bytes) -> MagicMock:
    """Kembalikan mock yang cukup untuk dipakai LocalFileStorageService."""
    uf = MagicMock()
    uf.filename = filename
    uf.file = io.BytesIO(content)
    return uf


# ---------------------------------------------------------------------------
# LocalFileStorageService — save_file
# ---------------------------------------------------------------------------


class TestLocalSaveFile:
    def test_returns_relative_path_not_absolute(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file("dokumen.pdf", b"konten pdf")
        result = svc.save_file(uf, "tor_rab")

        # Harus berupa path relatif (tidak dimulai dengan '/')
        assert not Path(result).is_absolute()

    def test_saved_path_starts_with_subdirectory(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file("file.pdf", b"data")
        result = svc.save_file(uf, "doc_acuan")

        assert result.startswith("doc_acuan/")

    def test_filename_preserved_in_path(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file("laporan.pdf", b"data")
        result = svc.save_file(uf, "uploads")

        assert "laporan.pdf" in result

    def test_file_contents_written_correctly(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        payload = b"%PDF-1.4 test content"
        uf = _make_upload_file("test.pdf", payload)
        rel_path = svc.save_file(uf, "tor_rab")

        written = (tmp_path / rel_path).read_bytes()
        assert written == payload

    def test_creates_subdirectory_if_not_exists(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file("f.pdf", b"x")
        svc.save_file(uf, "subdir/nested")

        assert (tmp_path / "subdir" / "nested").is_dir()

    def test_two_saves_produce_unique_paths(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf1 = _make_upload_file("same.pdf", b"a")
        uf2 = _make_upload_file("same.pdf", b"b")

        path1 = svc.save_file(uf1, "tor_rab")
        path2 = svc.save_file(uf2, "tor_rab")

        assert path1 != path2

    def test_path_separator_is_forward_slash(self, tmp_path):
        """Path relatif harus menggunakan '/' bukan '\\' agar portabel."""
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file("x.pdf", b"y")
        result = svc.save_file(uf, "subdir")

        assert "\\" not in result

    def test_path_traversal_in_subdirectory_rejected(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file("x.pdf", b"y")
        with pytest.raises(ValueError, match="path traversal"):
            svc.save_file(uf, "../outside")

    def test_none_filename_handled(self, tmp_path):
        """Jika filename None, harus tetap berjalan tanpa error."""
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file(None, b"data")
        # Seharusnya tidak melempar exception
        result = svc.save_file(uf, "misc")
        assert result.startswith("misc/")


# ---------------------------------------------------------------------------
# LocalFileStorageService — get_file
# ---------------------------------------------------------------------------


class TestLocalGetFile:
    def test_get_returns_saved_content(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        payload = b"konten dokumen pdf"
        uf = _make_upload_file("doc.pdf", payload)
        rel_path = svc.save_file(uf, "tor_rab")

        retrieved = svc.get_file(rel_path)
        assert retrieved == payload

    def test_get_nonexistent_raises_file_not_found(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        with pytest.raises(FileNotFoundError):
            svc.get_file("tidak_ada/file.pdf")

    def test_get_path_traversal_rejected(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        with pytest.raises(ValueError):
            svc.get_file("../etc/passwd")


# ---------------------------------------------------------------------------
# LocalFileStorageService — delete_file
# ---------------------------------------------------------------------------


class TestLocalDeleteFile:
    def test_delete_removes_file(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file("hapus.pdf", b"isi")
        rel_path = svc.save_file(uf, "tor_rab")

        svc.delete_file(rel_path)

        assert not (tmp_path / rel_path).exists()

    def test_delete_nonexistent_raises_file_not_found(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        with pytest.raises(FileNotFoundError):
            svc.delete_file("tidak_ada/file.pdf")

    def test_delete_then_get_raises_file_not_found(self, tmp_path):
        svc = LocalFileStorageService(storage_root=str(tmp_path))
        uf = _make_upload_file("siklus.pdf", b"data")
        rel_path = svc.save_file(uf, "misc")
        svc.delete_file(rel_path)

        with pytest.raises(FileNotFoundError):
            svc.get_file(rel_path)


# ---------------------------------------------------------------------------
# S3FileStorageService — stub behavior
# ---------------------------------------------------------------------------


class TestS3Stub:
    def test_save_raises_not_implemented(self):
        svc = S3FileStorageService()
        uf = _make_upload_file("f.pdf", b"x")
        with pytest.raises(NotImplementedError):
            svc.save_file(uf, "bucket")

    def test_get_raises_not_implemented(self):
        svc = S3FileStorageService()
        with pytest.raises(NotImplementedError):
            svc.get_file("any/path.pdf")

    def test_delete_raises_not_implemented(self):
        svc = S3FileStorageService()
        with pytest.raises(NotImplementedError):
            svc.delete_file("any/path.pdf")


# ---------------------------------------------------------------------------
# Factory function
# ---------------------------------------------------------------------------


class TestGetFileStorageService:
    def test_local_backend_returns_local_service(self, monkeypatch):
        import app.services.file_storage as fs_module

        monkeypatch.setattr(fs_module.settings, "FILE_STORAGE_BACKEND", "local")
        svc = get_file_storage_service()
        assert isinstance(svc, LocalFileStorageService)

    def test_s3_backend_returns_s3_service(self, monkeypatch):
        import app.services.file_storage as fs_module

        monkeypatch.setattr(fs_module.settings, "FILE_STORAGE_BACKEND", "s3")
        svc = get_file_storage_service()
        assert isinstance(svc, S3FileStorageService)

    def test_unknown_backend_raises_value_error(self, monkeypatch):
        import app.services.file_storage as fs_module

        monkeypatch.setattr(fs_module.settings, "FILE_STORAGE_BACKEND", "gcs")
        with pytest.raises(ValueError, match="Backend storage tidak dikenal"):
            get_file_storage_service()


def test_sibling_folder_with_similar_name_is_not_inside_storage_root(tmp_path):
    # Dengan pemeriksaan startswith teks, "/x/storage_lain" lolos sebagai bagian dari "/x/storage".
    root = tmp_path / "storage"
    root.mkdir()
    sibling = tmp_path / "storage_lain"
    sibling.mkdir()
    (sibling / "rahasia.txt").write_bytes(b"jangan terbaca")
    svc = LocalFileStorageService(storage_root=str(root))

    with pytest.raises(ValueError):
        svc.get_file("../storage_lain/rahasia.txt")
    with pytest.raises(ValueError):
        svc.delete_file("../storage_lain/rahasia.txt")
    assert (sibling / "rahasia.txt").exists()
