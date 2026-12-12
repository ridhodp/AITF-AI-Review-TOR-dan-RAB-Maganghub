"""
Abstraksi FileStorageService untuk menyimpan, mengambil, dan menghapus file.

Mendukung dua backend:
  - local   : simpan ke direktori lokal (FILE_STORAGE_PATH / subdirectory)
  - s3      : simpan ke bucket S3-compatible (boto3/aiobotocore tidak ada di
              requirements saat ini; kelas dikonfigurasi tapi perlu tambahan
              dependensi sebelum digunakan di production)

Path yang dikembalikan oleh save_file() dan diterima oleh get_file() /
delete_file() adalah **path relatif** (misal "tor_rab/2024/abc123.pdf").
Path absolut tidak pernah disimpan ke database.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings


# ---------------------------------------------------------------------------
# Protocol / Interface
# ---------------------------------------------------------------------------


class FileStorageService(ABC):
    """
    Interface abstrak untuk layanan penyimpanan file.

    Semua implementasi konkret harus mengimplementasikan ketiga metode ini.
    Path yang dioperasikan selalu bersifat *relatif* — tidak ada path absolut
    yang tersimpan ke atau keluar dari interface ini.
    """

    @abstractmethod
    def save_file(self, file: UploadFile, subdirectory: str) -> str:
        """
        Simpan *file* ke bawah *subdirectory* dan kembalikan path relatif.

        Args:
            file: UploadFile dari FastAPI (harus di-read sebelum dipanggil
                  jika berada di luar request context, atau stream masih terbuka).
            subdirectory: Sub-direktori logis, misal ``"tor_rab"`` atau
                          ``"doc_acuan"``.  Tidak boleh mengandung ``..``.

        Returns:
            Path relatif dari storage root ke file yang disimpan,
            menggunakan separator ``/``.  Contoh: ``"tor_rab/abc123_tor.pdf"``.

        Raises:
            ValueError: Jika *subdirectory* mengandung path traversal (``..``).
            OSError: Jika operasi tulis gagal (backend lokal).
        """

    @abstractmethod
    def get_file(self, relative_path: str) -> bytes:
        """
        Baca dan kembalikan isi file berdasarkan *relative_path*.

        Args:
            relative_path: Path yang sebelumnya dikembalikan oleh :meth:`save_file`.

        Returns:
            Isi file dalam bentuk bytes.

        Raises:
            FileNotFoundError: Jika file tidak ditemukan.
        """

    @abstractmethod
    def delete_file(self, relative_path: str) -> None:
        """
        Hapus file yang berada di *relative_path*.

        Args:
            relative_path: Path yang sebelumnya dikembalikan oleh :meth:`save_file`.

        Raises:
            FileNotFoundError: Jika file tidak ditemukan.
        """


# ---------------------------------------------------------------------------
# Implementasi backend: local
# ---------------------------------------------------------------------------


class LocalFileStorageService(FileStorageService):
    """
    Implementasi backend lokal.

    File disimpan di ``{storage_root}/{subdirectory}/{uuid}_{original_filename}``.
    Storage root diambil dari ``settings.FILE_STORAGE_PATH``.
    """

    def __init__(self, storage_root: str | None = None) -> None:
        root = storage_root or settings.FILE_STORAGE_PATH
        self._root = Path(root).resolve()

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def _validate_subdirectory(self, subdirectory: str) -> None:
        """Cegah path traversal di subdirectory."""
        if ".." in Path(subdirectory).parts:
            raise ValueError(
                f"Subdirectory tidak boleh mengandung path traversal: {subdirectory!r}"
            )

    def _absolute_path(self, relative_path: str) -> Path:
        """
        Ubah path relatif ke path absolut dan pastikan masih di bawah storage root.
        """
        absolute = (self._root / relative_path).resolve()
        # Bandingkan struktur folder, bukan teks: dengan startswith, folder bertetangga
        # seperti ``/app/storage_lain`` lolos sebagai "di dalam" ``/app/storage``.
        if not absolute.is_relative_to(self._root):
            raise ValueError(
                f"Path melarikan diri dari storage root: {relative_path!r}"
            )
        return absolute

    def _to_relative(self, absolute: Path) -> str:
        """Kembalikan path relatif dari storage root dengan separator ``/``."""
        return absolute.relative_to(self._root).as_posix()

    # ------------------------------------------------------------------
    # interface methods
    # ------------------------------------------------------------------

    def save_file(self, file: UploadFile, subdirectory: str) -> str:
        """
        Simpan file ke ``{storage_root}/{subdirectory}/{uuid}_{filename}``.

        Returns:
            Path relatif seperti ``"tor_rab/3f2a_dok.pdf"``.
        """
        self._validate_subdirectory(subdirectory)

        dest_dir = self._root / subdirectory
        dest_dir.mkdir(parents=True, exist_ok=True)

        # Buat nama file unik untuk mencegah tabrakan
        original_name = Path(file.filename or "upload").name
        unique_name = f"{uuid.uuid4().hex}_{original_name}"
        dest_path = dest_dir / unique_name

        # Baca dan tulis
        contents: bytes = file.file.read()
        dest_path.write_bytes(contents)

        return self._to_relative(dest_path)

    def get_file(self, relative_path: str) -> bytes:
        """
        Baca dan kembalikan isi file.

        Raises:
            FileNotFoundError: Jika file tidak ada.
        """
        abs_path = self._absolute_path(relative_path)
        if not abs_path.exists():
            raise FileNotFoundError(
                f"File tidak ditemukan: {relative_path!r}"
            )
        return abs_path.read_bytes()

    def delete_file(self, relative_path: str) -> None:
        """
        Hapus file dari storage lokal.

        Raises:
            FileNotFoundError: Jika file tidak ada.
        """
        abs_path = self._absolute_path(relative_path)
        if not abs_path.exists():
            raise FileNotFoundError(
                f"File tidak ditemukan: {relative_path!r}"
            )
        abs_path.unlink()


# ---------------------------------------------------------------------------
# Implementasi backend: S3-compatible (stub)
# ---------------------------------------------------------------------------


class S3FileStorageService(FileStorageService):
    """
    Stub implementasi S3-compatible.

    Kelas ini dikonfigurasi menggunakan ``settings.FILE_STORAGE_S3_*`` dan
    siap digunakan ketika ``boto3`` atau ``aiobotocore`` ditambahkan ke
    ``requirements.txt``.  Saat ini melempar :class:`NotImplementedError`
    sehingga developer sadar bahwa dependensi belum tersedia.

    Untuk mengaktifkan:
    1. Tambahkan ``boto3==<versi>`` ke ``requirements.txt``.
    2. Ganti blok ``raise NotImplementedError`` di setiap metode dengan
       implementasi boto3 yang sesungguhnya (lihat komentar di dalam).
    """

    def __init__(self) -> None:
        self._bucket = settings.FILE_STORAGE_S3_BUCKET
        self._endpoint_url = settings.FILE_STORAGE_S3_ENDPOINT_URL or None
        self._access_key = settings.FILE_STORAGE_S3_ACCESS_KEY
        self._secret_key = settings.FILE_STORAGE_S3_SECRET_KEY
        self._region = settings.FILE_STORAGE_S3_REGION

        # Uncomment setelah boto3 tersedia:
        # import boto3
        # self._client = boto3.client(
        #     "s3",
        #     endpoint_url=self._endpoint_url,
        #     aws_access_key_id=self._access_key,
        #     aws_secret_access_key=self._secret_key,
        #     region_name=self._region,
        # )

    def save_file(self, file: UploadFile, subdirectory: str) -> str:
        """Upload file ke S3 dan kembalikan object key (path relatif)."""
        # Implementasi contoh setelah boto3 tersedia:
        # original_name = Path(file.filename or "upload").name
        # unique_name = f"{uuid.uuid4().hex}_{original_name}"
        # key = f"{subdirectory}/{unique_name}"
        # contents = file.file.read()
        # self._client.put_object(Bucket=self._bucket, Key=key, Body=contents)
        # return key
        raise NotImplementedError(
            "S3FileStorageService belum diaktifkan. "
            "Tambahkan boto3 ke requirements.txt dan implementasikan metode ini."
        )

    def get_file(self, relative_path: str) -> bytes:
        """Ambil file dari S3 berdasarkan object key."""
        # response = self._client.get_object(Bucket=self._bucket, Key=relative_path)
        # return response["Body"].read()
        raise NotImplementedError(
            "S3FileStorageService belum diaktifkan. "
            "Tambahkan boto3 ke requirements.txt dan implementasikan metode ini."
        )

    def delete_file(self, relative_path: str) -> None:
        """Hapus object dari S3."""
        # self._client.delete_object(Bucket=self._bucket, Key=relative_path)
        raise NotImplementedError(
            "S3FileStorageService belum diaktifkan. "
            "Tambahkan boto3 ke requirements.txt dan implementasikan metode ini."
        )


# ---------------------------------------------------------------------------
# Factory / dependency injection
# ---------------------------------------------------------------------------


def get_file_storage_service() -> FileStorageService:
    """
    Factory function — kembalikan implementasi yang sesuai dengan
    ``settings.FILE_STORAGE_BACKEND``.

    Gunakan sebagai FastAPI dependency:

        from fastapi import Depends
        from app.services.file_storage import FileStorageService, get_file_storage_service

        @router.post("/upload")
        def upload(
            file: UploadFile,
            storage: FileStorageService = Depends(get_file_storage_service),
        ):
            path = storage.save_file(file, "tor_rab")
            ...
    """
    backend = settings.FILE_STORAGE_BACKEND
    if backend == "local":
        return LocalFileStorageService()
    if backend == "s3":
        return S3FileStorageService()
    raise ValueError(f"Backend storage tidak dikenal: {backend!r}")
