"""Validation shared by document upload endpoints."""
import re
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException, UploadFile

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_UNSAFE_FILENAME = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
_OFFICE_ENTRY = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}


def contains_control_chars(value: str) -> bool:
    return _CONTROL.search(value) is not None


def clean_text(value: str, label: str, *, required: bool = True) -> str:
    value = value.strip()
    if required and not value:
        raise HTTPException(status_code=422, detail=f"{label} wajib diisi")
    if contains_control_chars(value):
        raise HTTPException(status_code=422, detail=f"{label} mengandung karakter kontrol")
    return value


def validate_upload_name(file: UploadFile) -> None:
    filename = file.filename or ""
    if not filename or len(filename.encode("utf-8")) > 200 or _UNSAFE_FILENAME.search(filename):
        raise HTTPException(status_code=422, detail="Nama berkas tidak valid")


def validate_office_archive(contents: bytes, suffix: str, size_limit: int) -> None:
    """Check the package type and bound unpacked size without extracting it."""
    try:
        with ZipFile(BytesIO(contents)) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            if _OFFICE_ENTRY[suffix] not in names or "[Content_Types].xml" not in names:
                raise BadZipFile
            if any(entry.flag_bits & 1 for entry in entries):
                raise HTTPException(status_code=422, detail="Dokumen Office terenkripsi tidak didukung")
            if sum(entry.file_size for entry in entries) > size_limit * 5:
                raise HTTPException(status_code=413, detail="Isi dokumen Office melebihi batas setelah diekstrak")
    except BadZipFile as exc:
        raise HTTPException(status_code=422, detail="Isi file tidak sesuai dengan format Office") from exc
