"""Pydantic schemas for manually managed, versioned checklists (kontrak §3.7)."""
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from app.services.ingestion_data_acuan.categories import VALID_CATEGORIES
from app.services.review.sections import TOR_SECTION_KEYS

InspectionType = Literal["format_completeness", "substance", "tor_rab_alignment", "reference_table", "categorization"]
CheckMethod = Literal["rule", "lookup", "llm_rag", "llm", "manual"]
CheckExecutor = Literal["team1_lapis_a", "app"]
# Dokumen yang diperiksa item: TOR, RAB, atau keduanya.
AppliesTo = Literal["tor", "rab", "tor_rab"]

# Item buatan ROCAN hanya diperiksa AI. ``rule`` dan ``lookup`` tertanam di modul Tim 1,
# jadi hanya dipakai item bawaan (tabel ``checklist_builtin_items``) yang tidak bisa dibuat ROCAN.
AI_METHODS = ("llm", "llm_rag")

# Wajib diisi untuk setiap item buatan ROCAN. Tipenya tetap opsional agar kekurangan di
# beberapa item bisa dilaporkan sekaligus dalam satu pesan (lihat item_problems).
# ``executor`` tidak perlu diisi: item buatan ROCAN selalu diperiksa aplikasi.
PLANNING_FIELDS = ("section", "method")


class ChecklistItemInput(BaseModel):
    """Satu item checklist.

    - ``section``: bagian checklist klien tempat item berada (untuk tampilan).
    - ``method``: cara memeriksa. Item buatan ROCAN hanya ``llm`` atau ``llm_rag``.
    - ``executor``: siapa yang memeriksa; item buatan ROCAN selalu ``app``.
    - ``enabled``: hanya untuk item bawaan Tim 1, yang ROCAN bisa aktifkan/nonaktifkan.
      Isian lain item bawaan diabaikan dan selalu diambil dari daftar Tim 1.
    - ``builtin``: tanda dari respons server; item ber-``builtin: true`` yang sudah tidak
      ada di daftar Tim 1 (mis. disalin dari versi lama) dibuang.
    """

    item_id: UUID | None = None
    display_code: str | None = Field(default=None, max_length=100)
    section: str | None = Field(default=None, max_length=255)
    inspection_type: InspectionType
    method: CheckMethod | None = None
    executor: CheckExecutor | None = None
    criterion: str = Field(min_length=1)
    instructions: str | None = None
    pass_criteria: str | None = None
    source: str | None = None
    parent_item_id: UUID | None = None
    evidence_requirements: dict[str, Any] = Field(default_factory=dict)
    applies_to: AppliesTo | None = None
    enabled: bool | None = None
    builtin: bool = False

    @field_validator("section", "display_code")
    @classmethod
    def blank_to_none(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None


def _label(item: ChecklistItemInput, screening: int, position: int) -> str:
    return item.display_code or f"Screening {screening} item ke-{position}"


def item_problems(
    screening_1: list[ChecklistItemInput] | None,
    screening_2: list[ChecklistItemInput] | None,
    other_ids: set[str] = frozenset(),
) -> list[str]:
    """Semua masalah kelengkapan dan aturan, sebagai kalimat yang bisa ditampilkan ke ROCAN.

    ``None`` = screening itu tidak dikirim. ``other_ids`` = ``item_id`` screening yang
    tersimpan tetapi tidak dikirim (termasuk item bawaan Tim 1), agar keunikan tetap
    terjaga di kedua screening. Item bawaan dipisahkan pemanggil sebelum fungsi ini,
    jadi semua item di sini adalah buatan ROCAN.
    """
    problems: list[str] = []
    seen_ids: set[str] = set(other_ids)
    seen_codes: set[str] = set()
    for screening, items in ((1, screening_1 or []), (2, screening_2 or [])):
        for position, item in enumerate(items, start=1):
            label = _label(item, screening, position)
            problems.extend(_rocan_item_problems(item, label))
            if item.item_id is not None:
                if str(item.item_id) in seen_ids:
                    problems.append(f"{label}: item_id {item.item_id} dipakai lebih dari sekali")
                seen_ids.add(str(item.item_id))
            code = (item.display_code or "").strip().upper()
            if code:
                # Kode tampilan unik di satu checklist (huruf besar/kecil dan spasi diabaikan).
                if code in seen_codes:
                    problems.append(f"{label}: kode {item.display_code} dipakai lebih dari sekali")
                seen_codes.add(code)
    return problems


def _rocan_item_problems(item: ChecklistItemInput, label: str) -> list[str]:
    problems = []
    missing = [field for field in PLANNING_FIELDS if getattr(item, field) is None]
    if missing:
        problems.append(f"{label} belum diisi: {', '.join(missing)}")
    if item.method is not None and item.method not in AI_METHODS:
        problems.append(f"{label}: cara memeriksa hanya AI (llm) atau AI dengan dokumen acuan (llm_rag)")
    if item.executor == "team1_lapis_a":
        problems.append(f"{label}: pemeriksa team1_lapis_a hanya untuk pemeriksaan bawaan")
    if item.inspection_type == "reference_table":
        problems.append(f"{label}: jenis tabel acuan hanya untuk pemeriksaan bawaan")
    return problems


class _ChecklistItems(BaseModel):
    """Kedua screening opsional: ``null``/tidak dikirim = belum diisi (POST) atau tidak diubah (PUT).

    Daftar yang dikirim mengganti seluruh isi screening itu. Daftar kosong ditolak:
    pakai ``null`` untuk menyatakan "belum diisi".
    """

    model_config = ConfigDict(extra="forbid")

    screening_1_items: list[ChecklistItemInput] | None = None
    screening_2_items: list[ChecklistItemInput] | None = None

    @field_validator("screening_1_items")
    @classmethod
    def validate_screening_one(cls, items):
        if items is None:
            return items
        if not items:
            raise ValueError("Screening 1 tidak boleh berupa daftar kosong; kirim null bila belum diisi")
        if any(item.inspection_type == "categorization" for item in items):
            raise ValueError("Item kategorisasi harus berada di Screening 2")
        return items

    @field_validator("screening_2_items")
    @classmethod
    def validate_screening_two(cls, items):
        if items is None:
            return items
        if len(items) != 1 or items[0].inspection_type != "categorization":
            raise ValueError("Screening 2 harus berupa satu pemeriksaan kategorisasi")
        return items


class ChecklistVersionCreate(_ChecklistItems):
    nama_versi: str = Field(min_length=1, max_length=255)
    # Langsung aktifkan; ditolak 422 bila salah satu screening belum diisi.
    activate: bool = False


class ChecklistItemsUpdate(_ChecklistItems):
    @model_validator(mode="after")
    def require_a_change(self):
        if self.screening_1_items is None and self.screening_2_items is None:
            raise ValueError("Tidak ada perubahan: isi screening_1_items dan/atau screening_2_items")
        return self


class ChecklistVersionResponse(BaseModel):
    """Satu versi checklist beserta statusnya untuk tampilan ROCAN.

    - ``is_complete``: Screening 1 punya item aktif, jadi versi ini boleh diaktifkan. Kriteria
      Screening 2 dikelola di halaman Kategori (``/categories``), bukan di checklist.
    - ``in_use``: sudah dipakai review; isinya terkunci dan versi tidak bisa dihapus.
    """

    id: UUID
    nama_versi: str
    screening_1_items: list[dict[str, Any]] | None
    screening_2_items: list[dict[str, Any]] | None
    is_active: bool
    in_use: bool
    created_by: UUID
    created_at: datetime

    @computed_field
    @property
    def is_complete(self) -> bool:
        return has_enabled_items(self.screening_1_items)


def has_enabled_items(items: list[dict[str, Any]] | None) -> bool:
    """Ada item yang akan diperiksa: item yang dinonaktifkan tidak dihitung."""
    return any(item.get("enabled", True) for item in items or [])


# --- Kelola per item (halaman tabel; kontrak §3.7.1) ---------------------------------

# Kategorisasi (Screening 2) dikelola di halaman Kategori, tidak lagi sebagai item checklist.
class ChecklistItemWrite(BaseModel):
    """Isian satu item buatan ROCAN. ``PUT`` mengganti semua isian ini sekaligus."""

    model_config = ConfigDict(extra="forbid")

    # Wajib dan unik (lihat ``checklist_service._require_unique_code``): pengenal butir di prompt, provenance, dan hasil review.
    # Item lama tanpa kode tetap terbaca; kode baru diminta saat item itu diubah.
    display_code: str = Field(min_length=1, max_length=100)
    section: str = Field(min_length=1, max_length=255)
    method: Literal["llm", "llm_rag"]
    applies_to: AppliesTo
    criterion: str = Field(min_length=1)
    pass_criteria: str | None = None
    # Bagian TOR yang dikirim ke AI sebagai evidence (kunci dari ``section_options``); disimpan di
    # ``evidence_requirements.tor_sections``. Wajib bila item memeriksa TOR.
    tor_sections: list[str] = Field(default_factory=list)
    # Data acuan: kategori dokumen acuan yang menjadi filter pencarian chunk di Qdrant untuk item ``llm_rag``
    # (kunci dari ``DOC_ACUAN_CATEGORIES``); kosong = semua kategori.
    reference_types: list[str] = Field(default_factory=list)

    @field_validator("reference_types")
    @classmethod
    def known_reference_types(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(VALID_CATEGORIES))
        if unknown:
            raise ValueError(f"Jenis dokumen acuan tidak dikenal: {', '.join(unknown)}")
        return list(dict.fromkeys(value))

    @field_validator("tor_sections")
    @classmethod
    def known_sections(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - TOR_SECTION_KEYS)
        if unknown:
            raise ValueError(f"Bagian TOR tidak dikenal: {', '.join(unknown)}")
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def tor_items_need_sections(self):
        if self.applies_to in ("tor", "tor_rab") and not self.tor_sections:
            raise ValueError("Pilih minimal satu bagian TOR yang diperiksa")
        if self.reference_types and self.method != "llm_rag":
            raise ValueError("Jenis dokumen acuan hanya untuk pemeriksaan AI dengan dokumen acuan")
        if self.method == "llm_rag" and self.applies_to == "rab":
            raise ValueError("Pemeriksaan dengan dokumen acuan mencari acuan dari isi TOR; pilih TOR atau TOR & RAB")
        if not self.pass_criteria:
            raise ValueError("Kriteria lolos wajib diisi: itulah rubrik yang dipakai AI untuk menilai")
        return self

    @field_validator("pass_criteria")
    @classmethod
    def blank_to_none(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None

    @field_validator("display_code", "section", "criterion")
    @classmethod
    def strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("wajib diisi")
        return value


class ChecklistItemStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class ChecklistItemsView(BaseModel):
    """Checklist yang berlaku beserta semua item Screening 1 sesuai urutan.

    Setiap item memuat ``screening`` (selalu 1). ``missing`` menjelaskan yang masih kurang
    agar checklist bisa dipakai review (kosong bila ``is_active``).
    """

    checklist_id: UUID | None
    is_active: bool
    missing: list[str]
    items: list[dict[str, Any]]
