"""Master RO: query dropdown pengajuan dan kelola baris oleh ROCAN (kontrak §3.3).

Master RO adalah satu tabel ``master_ro_rows`` per tahun anggaran. Baris baru
tersembunyi (``is_active = False``) sampai ROCAN mengaktifkannya; dropdown hanya
membaca baris aktif. Unit dicocokkan sebagai pasangan Eselon I + II, karena kode
Eselon II hanya unik di dalam Eselon I-nya.

Hierarki dalam satu tahun: Program menentukan Kegiatan, Kegiatan menentukan KRO, KRO menentukan RO. Kode Program dan
Kegiatan unik dalam setahun (satu Kegiatan milik satu Program); kode KRO hanya unik di dalam Kegiatannya, dan kode RO
di dalam KRO-nya. Setiap kode punya satu nama. Form ROCAN dijaga ``check_hierarchy``; ``rename_node`` mengubah kode
atau nama satu Program/Kegiatan/KRO/RO untuk semua barisnya sekaligus.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import case, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Query, Session

from app.core.search import contains_text
from app.models.master_ro import MasterRORow
from app.models.review_request import ReviewRequest
from app.models.user import User
from app.schemas.master_ro import (
    CodeLabel,
    CodeLabelInput,
    StructureNode,
    FiscalYearOption,
    MasterRORowAdmin,
    MasterRORowCreate,
    MasterRORowInput,
    MasterRORowResponse,
)
from app.services import unit_service

UNIQUE_VIOLATION = "23505"
_HIERARCHY = ("program", "activity", "kro", "ro")
_PARTS = (*_HIERARCHY, "unit_eselon1", "unit_eselon2")
LEVEL_LABEL = {"program": "Program", "activity": "Kegiatan", "kro": "KRO", "ro": "RO"}
# Kode yang unik dalam setahun tanpa melihat induk (Program; Kegiatan karena satu Kegiatan milik satu Program).
_YEAR_UNIQUE = ("program", "activity")


class RowNotFound(LookupError):
    pass


class RowConflict(Exception):
    """Kombinasi kembar, atau baris sudah dipakai pengajuan (409)."""


class UnitMissing(Exception):
    """Pasangan unit tidak ada di daftar satuan kerja (422)."""


@dataclass(frozen=True)
class UnitFilter:
    """Filter unit; ``None`` berarti tidak disaring pada tingkat itu."""

    eselon1: str | None = None
    eselon2: str | None = None


# --- dropdown ---------------------------------------------------------------------

def fiscal_years(db: Session, include_hidden: bool = False) -> list[FiscalYearOption]:
    """Tahun anggaran yang punya baris aktif, terbaru dulu. ``include_hidden``: juga tahun yang semua barisnya tersembunyi."""
    active = func.sum(case((MasterRORow.is_active.is_(True), 1), else_=0))
    query = select(MasterRORow.fiscal_year, active, func.count()).group_by(MasterRORow.fiscal_year)
    if not include_hidden:
        query = query.having(active > 0)
    rows = db.execute(query.order_by(MasterRORow.fiscal_year.desc())).all()
    return [FiscalYearOption(fiscal_year=year, active_row_count=active_count, row_count=count) for year, active_count, count in rows]


def has_active_rows(db: Session, fiscal_year: int) -> bool:
    return db.scalar(select(exists().where(MasterRORow.fiscal_year == fiscal_year, MasterRORow.is_active.is_(True))))


def _conditions(fiscal_year: int, unit: UnitFilter, **codes: str) -> list:
    conditions = [MasterRORow.fiscal_year == fiscal_year, MasterRORow.is_active.is_(True)]
    if unit.eselon1 is not None:
        conditions.append(MasterRORow.unit_eselon1_code == unit.eselon1)
    if unit.eselon2 is not None:
        conditions.append(MasterRORow.unit_eselon2_code == unit.eselon2)
    for column, value in codes.items():
        conditions.append(getattr(MasterRORow, column) == value)
    return conditions


def _distinct(db: Session, code_col, name_col, conditions: list) -> list[CodeLabel]:
    # Satu kode satu entri. Bila nama untuk kode yang sama berbeda antarbaris,
    # dipilih yang terkecil secara alfabet agar hasilnya stabil.
    rows = db.execute(
        select(code_col, func.min(name_col)).where(*conditions).group_by(code_col).order_by(code_col)
    ).all()
    return [CodeLabel(code=code, name=name) for code, name in rows]


def programs(db: Session, fiscal_year: int, unit: UnitFilter) -> list[CodeLabel]:
    return _distinct(db, MasterRORow.program_code, MasterRORow.program_name, _conditions(fiscal_year, unit))


def activities(db: Session, fiscal_year: int, unit: UnitFilter, program_code: str) -> list[CodeLabel]:
    return _distinct(
        db, MasterRORow.activity_code, MasterRORow.activity_name,
        _conditions(fiscal_year, unit, program_code=program_code),
    )


def kros(db: Session, fiscal_year: int, unit: UnitFilter, program_code: str, activity_code: str) -> list[CodeLabel]:
    return _distinct(
        db, MasterRORow.kro_code, MasterRORow.kro_name,
        _conditions(fiscal_year, unit, program_code=program_code, activity_code=activity_code),
    )


def _code_label(row: MasterRORow, part: str) -> CodeLabel:
    return CodeLabel(code=getattr(row, f"{part}_code"), name=getattr(row, f"{part}_name"))


def to_response(row: MasterRORow) -> MasterRORowResponse:
    return MasterRORowResponse(
        id=row.id, fiscal_year=row.fiscal_year,
        **{part: _code_label(row, part) for part in _PARTS},
    )


def ros(
    db: Session, fiscal_year: int, unit: UnitFilter,
    program_code: str, activity_code: str, kro_code: str,
) -> list[MasterRORowResponse]:
    rows = db.scalars(
        select(MasterRORow)
        .where(*_conditions(fiscal_year, unit, program_code=program_code, activity_code=activity_code, kro_code=kro_code))
        .order_by(MasterRORow.ro_code, MasterRORow.id)
    ).all()
    return [to_response(row) for row in rows]


# --- kelola baris (ROCAN) -------------------------------------------------------

def in_use(db: Session, row_id) -> bool:
    return db.scalar(select(exists().where(ReviewRequest.master_ro_row_id == row_id)))


def to_admin(db: Session, row: MasterRORow) -> MasterRORowAdmin:
    creator = db.get(User, row.created_by) if row.created_by else None  # sesi menyimpan akun yang sama, jadi tidak diulang per baris
    return MasterRORowAdmin(
        **to_response(row).model_dump(), is_active=row.is_active, in_use=in_use(db, row.id),
        created_by=row.created_by, created_by_username=creator.username if creator else None, created_at=row.created_at, updated_at=row.updated_at,
    )


SEARCHED_COLUMNS = (
    MasterRORow.program_code, MasterRORow.program_name, MasterRORow.activity_code, MasterRORow.activity_name,
    MasterRORow.kro_code, MasterRORow.kro_name, MasterRORow.ro_code, MasterRORow.ro_name,
    MasterRORow.unit_eselon1_name, MasterRORow.unit_eselon2_name,
)


def admin_query(db: Session, fiscal_year: int | None, is_active: bool | None, q: str | None = None) -> Query:
    """Baris untuk halaman Master RO. ``q``: kode atau nama Program, Kegiatan, KRO, RO, atau nama unit (sebagian kata)."""
    query = db.query(MasterRORow)
    if q:  # hanya spasi = pola "%%", cocok dengan semua
        query = query.filter(contains_text(q, SEARCHED_COLUMNS))
    if fiscal_year is not None:
        query = query.filter(MasterRORow.fiscal_year == fiscal_year)
    if is_active is not None:
        query = query.filter(MasterRORow.is_active.is_(is_active))
    # Urut sesuai hierarki agar mudah dibaca; id sebagai pemecah seri untuk paginasi.
    return query.order_by(
        MasterRORow.fiscal_year.desc(), MasterRORow.program_code, MasterRORow.activity_code,
        MasterRORow.kro_code, MasterRORow.ro_code, MasterRORow.unit_eselon1_code,
        MasterRORow.unit_eselon2_code, MasterRORow.id,
    )


def _apply(db: Session, row: MasterRORow, body: MasterRORowInput) -> None:
    e1, e2 = body.unit_eselon1_code, body.unit_eselon2_code
    names = unit_service.unit_names(db, e1, e2)
    if names is None:
        raise UnitMissing(f"Unit Eselon I {e1} / Eselon II {e2} tidak ditemukan di daftar satuan kerja")
    row.fiscal_year = body.fiscal_year
    for part in _HIERARCHY:
        value = getattr(body, part)
        setattr(row, f"{part}_code", value.code)
        setattr(row, f"{part}_name", value.name)
    row.unit_eselon1_code, row.unit_eselon1_name = e1, names[0]
    row.unit_eselon2_code, row.unit_eselon2_name = e2, names[1]


def _flush_or_conflict(db: Session) -> None:
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, "pgcode", None) == UNIQUE_VIOLATION:
            raise RowConflict(
                "Kombinasi tahun, Program, Kegiatan, KRO, RO, dan Unit Eselon I/II ini sudah ada"
            ) from exc
        raise


def _code(part: str):
    return getattr(MasterRORow, f"{part}_code")


def _name(part: str):
    return getattr(MasterRORow, f"{part}_name")


def _scope(part: str, codes: dict[str, str]) -> list:
    """Kondisi kode induk yang menentukan arti kode *part* (kosong untuk Program dan Kegiatan)."""
    if part in _YEAR_UNIQUE:
        return []
    parents = _HIERARCHY[:_HIERARCHY.index(part)]
    return [_code(parent) == codes[parent] for parent in parents]


def _first(db: Session, fiscal_year: int, exclude: tuple, *conditions) -> MasterRORow | None:
    query = select(MasterRORow).where(MasterRORow.fiscal_year == fiscal_year, *conditions)
    if exclude:
        query = query.where(MasterRORow.id.notin_(exclude))
    return db.scalars(query.limit(1)).first()


def check_hierarchy(db: Session, fiscal_year: int, parts: dict[str, CodeLabelInput], exclude: tuple = ()) -> None:
    """Tolak hierarki yang bertentangan dengan baris lain di tahun yang sama (``exclude``: baris yang sedang diubah)."""
    codes = {part: value.code for part, value in parts.items()}
    other = _first(db, fiscal_year, exclude, _code("activity") == codes["activity"], _code("program") != codes["program"])
    if other is not None:
        raise RowConflict(f"Kegiatan {codes['activity']} sudah terdaftar di Program {other.program_code} pada tahun "
                          f"{fiscal_year}, bukan Program {codes['program']}")
    for part in _HIERARCHY:
        same = [*_scope(part, codes), _code(part) == codes[part]]
        other = _first(db, fiscal_year, exclude, *same, _name(part) != parts[part].name)
        if other is not None:
            raise RowConflict(f"{LEVEL_LABEL[part]} {codes[part]} sudah bernama \"{getattr(other, f'{part}_name')}\" "
                              f"pada tahun {fiscal_year}; pilih dari daftar, atau ubah namanya untuk semua baris lewat "
                              f"Ubah {LEVEL_LABEL[part]}")


def structure(db: Session, fiscal_year: int) -> list[StructureNode]:
    """Pohon Program → Kegiatan → KRO → RO satu tahun, termasuk baris tersembunyi, dengan jumlah baris per simpul."""
    columns = [column for part in _HIERARCHY for column in (_code(part), func.min(_name(part)))]
    rows = db.execute(
        select(*columns, func.count()).where(MasterRORow.fiscal_year == fiscal_year)
        .group_by(*(_code(part) for part in _HIERARCHY)).order_by(*(_code(part) for part in _HIERARCHY))
    ).all()
    roots: list[StructureNode] = []
    for row in rows:
        siblings, count = roots, row[-1]
        for depth in range(len(_HIERARCHY)):
            code, name = row[2 * depth], row[2 * depth + 1]
            node = siblings[-1] if siblings and siblings[-1].code == code else None
            if node is None:
                node = StructureNode(code=code, name=name, row_count=0, children=[])
                siblings.append(node)
            node.row_count += count
            siblings = node.children
    return roots


def rename_node(db: Session, fiscal_year: int, level: str, path: list[str], code: str, name: str) -> int:
    """Ganti kode dan/atau nama satu Program/Kegiatan/KRO/RO (``path``: kode dari Program sampai tingkat itu) untuk semua
    barisnya di tahun itu, termasuk yang sudah dipakai pengajuan (pengajuan menyimpan salinan hierarkinya sendiri).
    Kode baru yang sudah ada ditolak, tidak digabung. Kembalikan jumlah baris yang berubah."""
    parts = _HIERARCHY[:_HIERARCHY.index(level) + 1]
    codes = dict(zip(parts, path))
    matches = [MasterRORow.fiscal_year == fiscal_year, *(_code(part) == codes[part] for part in parts)]
    if not db.scalar(select(exists().where(*matches))):
        raise RowNotFound(f"{LEVEL_LABEL[level]} {codes[level]} tidak ditemukan pada tahun {fiscal_year}")
    if code != codes[level] and _first(db, fiscal_year, (), *_scope(level, codes), _code(level) == code) is not None:
        raise RowConflict(f"{LEVEL_LABEL[level]} {code} sudah ada pada tahun {fiscal_year}")
    try:
        return db.execute(update(MasterRORow).where(*matches).values({f"{level}_code": code, f"{level}_name": name})).rowcount
    except IntegrityError as exc:
        db.rollback()
        raise RowConflict(f"{LEVEL_LABEL[level]} {code} bertabrakan dengan baris yang sudah ada") from exc


def get_row(db: Session, row_id) -> MasterRORow:
    row = db.get(MasterRORow, row_id)
    if row is None:
        raise RowNotFound("Baris Master RO tidak ditemukan")
    return row


def _require_unused(db: Session, row: MasterRORow, action: str) -> None:
    if in_use(db, row.id):
        raise RowConflict(
            f"Baris ini sudah dipakai pengajuan sehingga tidak bisa {action}; nonaktifkan agar tidak tampil di dropdown"
        )


def create_row(db: Session, user, body: MasterRORowInput) -> MasterRORow:
    row = MasterRORow(created_by=user.id, is_active=False)
    _apply(db, row, body)
    db.add(row)
    _flush_or_conflict(db)
    return row


def create_rows(db: Session, user, body: MasterRORowCreate) -> list[MasterRORow]:
    """Satu baris per satuan kerja; bila ada yang gagal (kembar, tidak dikenal) tidak ada yang tersimpan."""
    check_hierarchy(db, body.fiscal_year, {part: getattr(body, part) for part in _HIERARCHY})
    base = body.model_dump(exclude={"units"})
    try:
        return [create_row(db, user, MasterRORowInput(**base, **unit.model_dump())) for unit in body.units]
    except Exception:
        db.rollback()
        raise


def update_row(db: Session, row_id, body: MasterRORowInput) -> MasterRORow:
    row = get_row(db, row_id)
    _require_unused(db, row, "diubah")
    check_hierarchy(db, body.fiscal_year, {part: getattr(body, part) for part in _HIERARCHY}, exclude=(row.id,))
    _apply(db, row, body)
    _flush_or_conflict(db)
    return row


def delete_row(db: Session, row_id) -> None:
    row = get_row(db, row_id)
    _require_unused(db, row, "dihapus")
    db.delete(row)
    db.flush()


def set_active(db: Session, row_id, active: bool) -> MasterRORow:
    row = get_row(db, row_id)
    row.is_active = active
    db.flush()
    return row


def set_all_active(db: Session, active: bool, fiscal_year: int | None = None) -> int:
    """Aktifkan atau sembunyikan semua baris (satu tahun, atau semua tahun bila ``fiscal_year`` kosong).

    Hanya baris yang statusnya berbeda yang diubah; kembalikan jumlah yang berubah. Pengajuan yang sudah memakai
    baris itu tidak terpengaruh (hierarki disalin ke pengajuan).
    """
    conditions = [MasterRORow.is_active.is_(not active)]
    if fiscal_year is not None:
        conditions.append(MasterRORow.fiscal_year == fiscal_year)
    return db.execute(update(MasterRORow).where(*conditions).values(is_active=active)).rowcount


def activate_year(db: Session, fiscal_year: int) -> int:
    """Aktifkan semua baris tersembunyi pada satu tahun; kembalikan jumlah yang berubah."""
    return set_all_active(db, True, fiscal_year)


def row_counts(db: Session, fiscal_year: int | None = None) -> tuple[int, int]:
    """(jumlah baris aktif, jumlah seluruh baris), untuk satu tahun atau semua tahun."""
    query = select(func.count()).select_from(MasterRORow)
    if fiscal_year is not None:
        query = query.where(MasterRORow.fiscal_year == fiscal_year)
    return db.scalar(query.where(MasterRORow.is_active.is_(True))) or 0, db.scalar(query) or 0
