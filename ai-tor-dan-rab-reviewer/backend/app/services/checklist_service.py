"""Persistence helpers for manually managed versioned checklists.

Satu versi berisi dua jenis item di Screening 1:

- **Item bawaan Tim 1** (``builtin: true``): disalin dari tabel ``checklist_builtin_items``
  saat versi dibuat. ROCAN hanya mengubah ``enabled``; isian lainnya selalu dari salinan.
- **Item buatan ROCAN** (``builtin: false``): bebas ditambah/diubah/dihapus, tetapi hanya
  boleh diperiksa AI (``llm``/``llm_rag``) dan selalu oleh aplikasi.
"""
from __future__ import annotations

import copy
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.checklist_builtin_item import ChecklistBuiltinItem
from app.services.review.tim_a_criteria import TIM_A_CRITERIA
from app.models.checklist_version import ChecklistVersion
from app.models.review_run import ReviewRun
from app.schemas.checklist import has_enabled_items, item_problems
from app.services.checklist_order import sort_by_code


class ChecklistVersionInUse(Exception):
    """Versi ini sudah dipakai review; isinya tidak boleh diubah lagi."""


class ChecklistActive(Exception):
    """Versi yang sedang aktif tidak boleh dihapus."""


class ChecklistInvalid(ValueError):
    """Item melanggar aturan checklist. ``problems`` berisi kalimat untuk ROCAN."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


class ChecklistIncomplete(ValueError):
    """Versi belum bisa diaktifkan karena salah satu screening masih kosong."""

    def __init__(self, version: ChecklistVersion):
        empty = [] if has_enabled_items(version.screening_1_items) else ["Screening 1"]
        super().__init__(f"Checklist belum bisa diaktifkan: {' dan '.join(empty)} masih kosong")


def _normalize_items(items) -> list[dict[str, Any]]:
    """Item buatan ROCAN siap simpan: selalu diperiksa aplikasi dan selalu aktif."""
    normalized = []
    for item in items:
        # mode="json" agar UUID tersimpan sebagai string di kolom JSONB.
        data = item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
        data["item_id"] = data.get("item_id") or str(uuid4())
        data.update(executor="app", builtin=False, enabled=True)
        normalized.append(data)
    return normalized


# Pemeriksa item bawaan: hasil format berbasis aturan datang dari Lapis A Tim 1; tabel acuan dan butir
# yang dinilai LLM Tim A diperiksa aplikasi (T4 memanggil lookup Tim 1, kontrak §6).
def _builtin_executor(row) -> str:
    return "team1_lapis_a" if (row.inspection_type, row.method) == ("format_completeness", "rule") else "app"


def builtin_snapshot(db: Session) -> list[dict[str, Any]]:
    """Salinan item bawaan Tim 1 yang sedang tersedia, untuk disimpan di versi baru (semua aktif)."""
    rows = (
        db.query(ChecklistBuiltinItem).filter(ChecklistBuiltinItem.is_active.is_(True))
        .order_by(ChecklistBuiltinItem.position, ChecklistBuiltinItem.display_code).all()
    )
    return [
        {
            "item_id": str(row.id), "display_code": row.display_code, "section": row.section,
            "inspection_type": row.inspection_type, "method": row.method, "applies_to": row.applies_to,
            "executor": _builtin_executor(row), "criterion": row.criterion,
            "instructions": row.instructions, "pass_criteria": row.pass_criteria, "source": row.source,
            "parent_item_id": None, "evidence_requirements": row.evidence_requirements or {},
            "builtin": True, "enabled": True,
        }
        for row in rows
    ]


def _split_screening_one(items, builtin_ids: set[str]):
    """Pisahkan tanda aktif item bawaan dari item buatan ROCAN.

    Item ber-``item_id`` bawaan hanya menyumbang ``enabled``. Item ber-``builtin: true``
    yang tidak lagi ada di daftar bawaan (mis. disalin dari versi lama) dibuang.
    """
    toggles: dict[str, bool] = {}
    rocan = []
    for item in items or []:
        item_id = str(item.item_id)
        if item_id in builtin_ids:
            if item.enabled is not None:
                toggles[item_id] = item.enabled
        elif not item.builtin:
            rocan.append(item)
    return toggles, rocan


def _merge_screening_one(builtins: list[dict[str, Any]], toggles: dict[str, bool], rocan) -> list[dict[str, Any]]:
    """Item bawaan (tidak bisa dihapus) dan item buatan ROCAN, diurutkan menurut kode."""
    merged = [{**item, "enabled": toggles.get(item["item_id"], item.get("enabled", True))} for item in builtins]
    merged += _normalize_items(rocan)
    sort_by_code(merged)
    return merged


def version_in_use(db: Session, checklist_id) -> bool:
    """Apakah sudah ada review run yang menilai dengan versi checklist ini."""
    return db.scalar(select(ReviewRun.id).where(ReviewRun.checklist_version_id == checklist_id).limit(1)) is not None


def versions_in_use(db: Session, checklist_ids) -> set:
    """``id`` versi yang sudah dipakai review run, dicek dalam satu query untuk satu halaman."""
    ids = list(checklist_ids)
    if not ids:
        return set()
    return set(db.scalars(select(ReviewRun.checklist_version_id).where(ReviewRun.checklist_version_id.in_(ids)).distinct()))


def get_checklist(db: Session, checklist_id):
    return db.query(ChecklistVersion).filter(ChecklistVersion.id == checklist_id).first()


def checklists_query(db: Session):
    """Semua versi, terbaru dulu; id sebagai pemecah seri agar paginasi stabil."""
    return db.query(ChecklistVersion).order_by(ChecklistVersion.created_at.desc(), ChecklistVersion.id.desc())


def get_active_checklist(db: Session):
    return db.query(ChecklistVersion).filter(ChecklistVersion.is_active.is_(True)).first()


def _require_valid(screening_1_items, screening_2_items, other_ids: set[str] = frozenset()) -> None:
    problems = item_problems(screening_1_items, screening_2_items, other_ids)
    if problems:
        raise ChecklistInvalid(problems)


def _item_ids(items) -> set[str]:
    return {str(item["item_id"]) for item in items or [] if item.get("item_id")}


def create_checklist(db: Session, user, nama_versi: str, screening_1_items=None, screening_2_items=None,
                     activate: bool = False) -> ChecklistVersion:
    """Buat versi baru berisi semua item bawaan Tim 1 (aktif) ditambah item yang dikirim.

    Screening yang ``None`` hanya berisi item bawaan (Screening 1) atau kosong
    (Screening 2) dan bisa diisi lewat ``update_checklist_items``.
    """
    builtins = builtin_snapshot(db)
    builtin_ids = _item_ids(builtins)
    toggles, rocan = _split_screening_one(screening_1_items, builtin_ids)
    _require_valid(rocan if screening_1_items is not None else None, screening_2_items, other_ids=builtin_ids)
    version = ChecklistVersion(
        nama_versi=nama_versi.strip(),
        screening_1_items=_merge_screening_one(builtins, toggles, rocan),
        screening_2_items=_normalize_items(screening_2_items or []),
        created_by=user.id,
        is_active=False,
    )
    if activate:
        _require_complete(version)  # sebelum db.add, agar versi yang ditolak tidak ikut tersimpan
    db.add(version)
    if activate:
        activate_checklist(db, version)
    else:
        db.flush()
    db.commit()
    db.refresh(version)
    return version


def update_checklist_items(db: Session, checklist_id, screening_1_items=None, screening_2_items=None):
    """Ganti isi screening yang dikirim; screening yang ``None`` dibiarkan.

    Hasil review menyimpan ``item_id`` versi yang dipakai. Mengubah item setelah
    itu membuat hasil lama menunjuk ke kriteria yang artinya sudah berubah, jadi
    versi yang sudah dipakai ditolak; perubahan dibuat sebagai versi baru.

    Baris versi dikunci sampai commit, agar dua penyimpanan bersamaan (mis. satu
    hanya Screening 1, satu hanya Screening 2) tidak saling menimpa.
    """
    version = (
        db.query(ChecklistVersion).filter(ChecklistVersion.id == checklist_id)
        .with_for_update().populate_existing().first()
    )
    if version is None:
        return None
    if version_in_use(db, checklist_id):
        raise ChecklistVersionInUse()
    # Item bawaan yang disalin saat versi dibuat; tidak bisa dihapus, hanya diaktifkan/dinonaktifkan.
    builtins = [item for item in version.screening_1_items or [] if item.get("builtin")]
    builtin_ids = _item_ids(builtins)
    toggles, rocan = _split_screening_one(screening_1_items, builtin_ids)
    # item_id screening yang tidak dikirim tetap dihitung agar unik di kedua screening.
    kept = set(builtin_ids)
    if screening_1_items is None:
        kept |= _item_ids(version.screening_1_items)
    if screening_2_items is None:
        kept |= _item_ids(version.screening_2_items)
    _require_valid(rocan if screening_1_items is not None else None, screening_2_items, kept)
    if screening_1_items is not None:
        version.screening_1_items = _merge_screening_one(builtins, toggles, rocan)
    if screening_2_items is not None:
        version.screening_2_items = _normalize_items(screening_2_items)
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


def delete_checklist(db: Session, checklist_id) -> bool:
    """Hapus versi yang tidak aktif dan belum pernah dipakai review (mis. draf yang batal).

    Mengembalikan ``False`` bila versi tidak ada. Baris dikunci agar tidak bisa
    diedit di tengah penghapusan. Bila review run dibuat bersamaan, foreign key
    ``RESTRICT`` di ``review_runs`` membatalkan penghapusan.
    """
    version = (
        db.query(ChecklistVersion).filter(ChecklistVersion.id == checklist_id)
        .with_for_update().populate_existing().first()
    )
    if version is None:
        return False
    if version.is_active:
        raise ChecklistActive()
    if version_in_use(db, checklist_id):
        raise ChecklistVersionInUse()
    db.delete(version)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ChecklistVersionInUse() from exc
    return True


def _require_complete(version: ChecklistVersion) -> None:
    if not has_enabled_items(version.screening_1_items):
        raise ChecklistIncomplete(version)


def activate_checklist(db: Session, version: ChecklistVersion) -> ChecklistVersion:
    """Aktifkan satu versi yang lengkap; versi aktif lain dinonaktifkan.

    Lock advisory menjamin paling banyak satu versi aktif di PostgreSQL. Versi yang
    salah satu screening-nya kosong ditolak: review dengan checklist itu hanya
    menghasilkan Screening 1 atau Screening 2 yang semuanya gagal.
    """
    _require_complete(version)
    db.execute(text("SELECT pg_advisory_xact_lock(731920114)"))
    db.execute(update(ChecklistVersion).values(is_active=False))
    version.is_active = True
    db.add(version)
    db.flush()
    return version


# ---------------------------------------------------------------------------
# Kelola per item (halaman tabel, kontrak §3.7.1)
#
# ROCAN hanya melihat satu checklist yang berlaku. Versi tetap ada di belakang layar:
# perubahan pada versi yang sudah dipakai review disimpan sebagai salinan baru
# ("salin saat diubah"), agar hasil review lama tetap menunjuk kriteria yang dipakainya.
# ---------------------------------------------------------------------------

LOCAL_TZ = ZoneInfo("Asia/Jakarta")
_CHECKLIST_LOCK = 731920114  # sama dengan aktivasi: semua perubahan checklist diproses bergantian


class ChecklistItemNotFound(LookupError):
    """Item tidak ada di checklist yang berlaku."""


class ChecklistItemLocked(Exception):
    """Pemeriksaan bawaan hanya bisa diaktifkan atau dinonaktifkan; pesan kosong memakai pesan bawaan API."""


class ChecklistItemConflict(Exception):
    """Perubahan bertentangan dengan isi checklist yang berlaku (pesan aman ditampilkan)."""


def current_checklist(db: Session) -> ChecklistVersion | None:
    """Checklist yang berlaku: versi aktif, atau versi terbaru selama belum ada yang aktif."""
    return get_active_checklist(db) or checklists_query(db).first()


def missing_parts(screening_1_items) -> list[str]:
    """Yang masih kurang agar checklist bisa dipakai review.

    Screening 2 tidak dihitung: kriterianya ada di halaman Kategori, dan K4 selalu aktif.
    """
    return [] if has_enabled_items(screening_1_items) else ["belum ada item checklist yang aktif"]


def items_view(db: Session) -> dict[str, Any]:
    version = current_checklist(db)
    if version is None:
        return {"checklist_id": None, "is_active": False, "missing": missing_parts([]), "items": []}
    # Item kategorisasi lama (Screening 2) tidak ditampilkan: kategorisasi pindah ke halaman Kategori.
    items = [{**item, "screening": 1} for item in version.screening_1_items or []]
    missing = [] if version.is_active else missing_parts(version.screening_1_items)
    return {"checklist_id": version.id, "is_active": version.is_active, "missing": missing, "items": items}


def get_item(db: Session, item_id) -> dict[str, Any]:
    for item in items_view(db)["items"]:
        if item["item_id"] == str(item_id):
            return item
    raise ChecklistItemNotFound()


def _auto_name() -> str:
    return f"Checklist {datetime.now(LOCAL_TZ):%d-%m-%Y %H:%M}"


Change = Callable[[list[dict[str, Any]], list[dict[str, Any]]], None]


def _edit(db: Session, user, change: Change) -> None:
    """Terapkan ``change`` (mengubah salinan daftar Screening 1 dan 2) ke checklist yang berlaku.

    - Belum ada checklist: dibuat baru, berisi pemeriksaan bawaan.
    - Checklist sudah dipakai review: perubahan disimpan sebagai versi baru.
    - Lengkap setelah diubah: langsung menjadi checklist aktif.
    - Checklist aktif yang menjadi tidak lengkap: ditolak, agar review berikutnya tidak
      berjalan dengan checklist setengah kosong.
    """
    try:
        db.execute(text(f"SELECT pg_advisory_xact_lock({_CHECKLIST_LOCK})"))
        current = current_checklist(db)  # dibaca setelah mendapat kunci
        screening_1 = copy.deepcopy(current.screening_1_items or []) if current else builtin_snapshot(db)
        screening_2 = copy.deepcopy(current.screening_2_items or []) if current else []
        change(screening_1, screening_2)
        # Urutan item selalu mengikuti kode, di halaman Checklist maupun di hasil review.
        sort_by_code(screening_1)

        missing = missing_parts(screening_1)
        if missing and current is not None and current.is_active:
            raise ChecklistItemConflict(
                "Perubahan ditolak: checklist yang sedang dipakai akan menjadi tidak lengkap ("
                + "; ".join(missing) + ")"
            )
        if current is None or version_in_use(db, current.id):
            target = ChecklistVersion(nama_versi=_auto_name(), created_by=user.id, is_active=False,
                                      screening_1_items=screening_1, screening_2_items=screening_2)
            db.add(target)
        else:
            target = current
            # Tugaskan ulang agar perubahan di dalam JSONB benar-benar tersimpan.
            target.screening_1_items, target.screening_2_items = screening_1, screening_2
        if not missing and not target.is_active:
            activate_checklist(db, target)
        db.flush()
        db.commit()
    except Exception:
        db.rollback()
        raise


def _find(screening_1, item_id) -> int:
    for index, item in enumerate(screening_1):
        if item["item_id"] == str(item_id):
            return index
    raise ChecklistItemNotFound()


_REQUIREMENT_KEYS = ("tor_sections", "reference_types")


def _split_requirements(payload) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Isian item tanpa daftar bahan pemeriksaan; daftar yang terisi disimpan di ``evidence_requirements``."""
    fields = payload.model_dump(mode="json")
    chosen = {key: fields.pop(key, []) for key in _REQUIREMENT_KEYS}
    # Jenis pemeriksaan tidak diisi ROCAN: hanya label, diturunkan dari dokumen yang diperiksa. Petunjuk dan sumber aturan
    # tidak lagi diisi (rubrik ada di kriteria lolos), jadi nilai lama dibersihkan saat item disimpan ulang.
    fields.update(inspection_type="tor_rab_alignment" if fields["applies_to"] == "tor_rab" else "substance",
                  instructions=None, source=None)
    return fields, {key: value for key, value in chosen.items() if value}


def _code(value) -> str:
    """Kode tampilan untuk dibandingkan: spasi di tepi dan huruf besar/kecil diabaikan."""
    return str(value or "").strip().upper()


# Kode butir Tim A dipakai pemeriksaan bawaan, walau belum diimpor ke checklist.
_TIM_A_CODES = {_code(code) for code in TIM_A_CRITERIA}


def _require_unique_code(screening_1: list[dict[str, Any]], code, own_id: str | None = None,
                         reserved: frozenset[str] | set[str] = frozenset()) -> None:
    """Kode item unik di satu checklist: dibandingkan dengan semua item, termasuk bawaan dan yang nonaktif.

    ``own_id``: item yang sedang diubah. Bila kodenya tidak diganti, item lama yang sudah terlanjur
    berkode kembar tetap bisa diubah. ``reserved``: kode lain yang tidak boleh dipakai (kode butir Tim A).
    """
    wanted = _code(code)
    if not wanted:
        return
    own = next((item for item in screening_1 if own_id is not None and item["item_id"] == own_id), None)
    if own is not None and _code(own.get("display_code")) == wanted:
        return
    for item in screening_1:
        if _code(item.get("display_code")) == wanted:
            owner = "pemeriksaan bawaan" if item.get("builtin") else "item lain"
            state = "" if item.get("enabled", True) else " (nonaktif)"
            raise ChecklistItemConflict(f"Kode {item.get('display_code')} sudah dipakai {owner}{state}; gunakan kode lain")
    if wanted in reserved:
        raise ChecklistItemConflict(f"Kode {str(code).strip()} sudah dipakai pemeriksaan bawaan; gunakan kode lain")


def create_item(db: Session, user, payload) -> str:
    """Tambah satu item buatan ROCAN; kembalikan ``item_id`` barunya."""
    fields, requirements = _split_requirements(payload)
    item = {
        "item_id": str(uuid4()), **fields, "executor": "app", "parent_item_id": None,
        "evidence_requirements": requirements, "builtin": False, "enabled": True,
    }

    def change(screening_1, screening_2):
        _require_unique_code(screening_1, item.get("display_code"), reserved=_TIM_A_CODES)
        screening_1.append(item)

    _edit(db, user, change)
    return item["item_id"]


def update_item(db: Session, user, item_id, payload) -> None:
    """Ganti isian item buatan ROCAN; status aktif, urutan, dan ``item_id`` tetap."""
    def change(screening_1, screening_2):
        index = _find(screening_1, item_id)
        if screening_1[index].get("builtin"):
            raise ChecklistItemLocked()
        fields, chosen = _split_requirements(payload)
        _require_unique_code(screening_1, fields.get("display_code"), own_id=screening_1[index]["item_id"],
                             reserved=_TIM_A_CODES)
        # Kunci lain di evidence_requirements (mis. dari impor) dipertahankan; yang dikelola formulir diganti.
        requirements = {key: value for key, value in (screening_1[index].get("evidence_requirements") or {}).items()
                        if key not in _REQUIREMENT_KEYS}
        screening_1[index] = {**screening_1[index], **fields, "evidence_requirements": {**requirements, **chosen}, "executor": "app"}

    _edit(db, user, change)


def delete_item(db: Session, user, item_id) -> None:
    """Hapus item buatan ROCAN dari checklist yang berlaku (versi lama tetap utuh). Pemeriksaan bawaan hanya bisa dinonaktifkan."""
    def change(screening_1, screening_2):
        index = _find(screening_1, item_id)
        if screening_1[index].get("builtin"):
            raise ChecklistItemLocked("Pemeriksaan bawaan tidak bisa dihapus; nonaktifkan saja")
        if any(item.get("parent_item_id") == str(item_id) for item in screening_1):
            raise ChecklistItemConflict("Item ini masih punya sub-item; hapus sub-itemnya lebih dulu")
        del screening_1[index]

    _edit(db, user, change)


def set_item_status(db: Session, user, item_id, enabled: bool) -> None:
    """Aktifkan atau nonaktifkan item mana pun."""
    def change(screening_1, screening_2):
        index = _find(screening_1, item_id)
        screening_1[index] = {**screening_1[index], "enabled": enabled}

    _edit(db, user, change)


def add_new_builtin_items(db: Session, user) -> int:
    """Tambahkan pemeriksaan bawaan yang tersedia tetapi belum ada di checklist yang berlaku.

    Pemeriksaan bawaan disalin otomatis hanya saat checklist pertama dibuat; setelah
    daftar bawaan bertambah (mis. diimpor skrip), fungsi ini menambahkannya di akhir
    Screening 1 dalam keadaan aktif. Mengembalikan jumlah item yang ditambahkan.
    """
    added: list[dict[str, Any]] = []

    def change(screening_1, screening_2):
        present = {item["item_id"] for item in screening_1}
        added.extend(item for item in builtin_snapshot(db) if item["item_id"] not in present)
        # Pemeriksaan bawaan baru tidak boleh menduplikasi kode item yang sudah ada (mis. salinan buatan ROCAN).
        for item in added:
            _require_unique_code(screening_1, item.get("display_code"))
        screening_1.extend(added)

    current = current_checklist(db)
    if current is None:
        return 0  # checklist pertama akan menyalin semua pemeriksaan bawaan sendiri
    present = {item["item_id"] for item in current.screening_1_items or []}
    if all(item["item_id"] in present for item in builtin_snapshot(db)):
        return 0  # tidak ada yang baru: jangan membuat versi baru tanpa perubahan
    _edit(db, user, change)
    return len(added)
