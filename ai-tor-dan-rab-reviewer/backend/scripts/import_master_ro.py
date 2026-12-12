"""Validate and import Master RO from Maldini's RO export and assignment data.

Use the Satker export with --mapping for confirmed assignments. Each mapping
row contains kode_lengkap, fiscal_year, unit_eselon1_code, and unit_eselon2_code.
Alternatively, --renja-csv with --fiscal-year takes unit codes,
names and assignments directly from RENJA. RO names and codes come
from the Maldini export in both modes.
Preview is the default. Applying inserts missing rows in one transaction.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import BaseModel, Field, StrictBool, TypeAdapter, ValidationError  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.models.master_ro import MasterRORow  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.schemas.master_ro import CodeLabelInput, MasterRORowInput  # noqa: E402
from app.schemas.unit import Eselon2Fields, Eselon2Input, UnitInput  # noqa: E402
from app.services import master_ro_service, unit_service  # noqa: E402


class SourceRO(BaseModel):
    kode_lengkap: str
    kode_program: str
    program: str
    kode_kegiatan: str
    kegiatan: str
    kode_kro: str
    kro: str
    kode_ro: str
    ro: str
    aktif: StrictBool

    def hierarchy(self) -> dict[str, CodeLabelInput]:
        return {
            "program": CodeLabelInput(code=self.kode_program, name=self.program),
            "activity": CodeLabelInput(code=self.kode_kegiatan, name=self.kegiatan),
            "kro": CodeLabelInput(code=self.kode_kro, name=self.kro),
            "ro": CodeLabelInput(code=self.kode_ro, name=self.ro),
        }


class SourceUnit(BaseModel):
    kode_uke1: str
    unit_kerja: str
    kode_uke2: str
    nama: str
    aktif: StrictBool


class Assignment(BaseModel, extra="forbid", str_strip_whitespace=True):
    kode_lengkap: str = Field(min_length=1, max_length=203)
    fiscal_year: int = Field(ge=2000, le=2100, strict=True)
    unit_eselon1_code: str = Field(min_length=1, max_length=50)
    unit_eselon2_code: str = Field(min_length=1, max_length=50)


RENJA_COLUMNS = ("program", "unit_eselon1", "kegiatan", "unit_eselon2", "kro", "ro")


def _renja_label(value: str, field: str, line: int) -> tuple[str, str]:
    code, separator, name = value.partition("-")
    code, name = code.strip(), " ".join(name.split())
    if not separator or not code or not name:
        raise ValueError(f"CSV RENJA baris {line}: {field} harus berisi kode dan nama")
    return code, name


def read_renja_assignments(path: Path, fiscal_year: int) -> tuple[list[SourceUnit], list[Assignment]]:
    """Read complete RENJA rows and reject conflicting duplicates."""
    units: dict[tuple[str, str], SourceUnit] = {}
    assignments: dict[tuple[str, str, str], Assignment] = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not set(RENJA_COLUMNS).issubset(reader.fieldnames or []):
            raise ValueError("CSV RENJA tidak memiliki semua kolom yang diperlukan")
        for raw in reader:
            line = reader.line_num
            row = {key: (raw[key] or "").strip() for key in RENJA_COLUMNS}
            # Exports also contain program/activity summary rows with no Satker, KRO or RO.
            if not any(row[key] for key in ("unit_eselon2", "kro", "ro")):
                continue
            if not all(row.values()):
                raise ValueError(f"CSV RENJA baris {line}: data RO tidak lengkap")

            def label(field: str) -> tuple[str, str]:
                return _renja_label(row[field], field, line)

            e1, e1_name = label("unit_eselon1")
            e2, e2_name = label("unit_eselon2")
            unit = SourceUnit(kode_uke1=e1, unit_kerja=e1_name, kode_uke2=e2, nama=e2_name, aktif=True)
            if units.setdefault((e1, e2), unit) != unit:
                raise ValueError(f"CSV RENJA baris {line}: nama unit berbeda untuk {e1} / {e2}")

            code = ".".join(label(field)[0] for field in ("program", "kegiatan", "kro", "ro"))
            assignment = Assignment(kode_lengkap=code, fiscal_year=fiscal_year, unit_eselon1_code=e1,
                                    unit_eselon2_code=e2)
            assignments.setdefault((code, e1, e2), assignment)
    return list(units.values()), list(assignments.values())


def read_source(path: Path, model):
    return TypeAdapter(list[model]).validate_json(path.read_text(encoding="utf-8-sig"))


def build_plan(ros, units, assignments):
    ro_by_code = {}
    for ro in ros:
        hierarchy = ro.hierarchy()
        full_code = ".".join(part.code for part in hierarchy.values())
        if ro.kode_lengkap != full_code or full_code in ro_by_code:
            raise ValueError(f"Kode lengkap tidak konsisten atau ganda: {ro.kode_lengkap}")
        ro_by_code[full_code] = (ro, hierarchy)

    e1_names, unit_names = {}, {}
    for unit in units:
        if not unit.aktif:
            continue
        parent = UnitInput(code=unit.kode_uke1, name=unit.unit_kerja)
        child = Eselon2Fields(code=unit.kode_uke2, name=unit.nama)
        key = (parent.code, child.code)
        if e1_names.setdefault(parent.code, parent.name) != parent.name or key in unit_names:
            raise ValueError(f"Kode unit ganda atau nama induk berbeda: {' / '.join(key)}")
        unit_names[key] = (parent.name, child.name)

    plan = []
    seen = set()
    for assignment in assignments:
        code = assignment.kode_lengkap
        pair = (assignment.unit_eselon1_code, assignment.unit_eselon2_code)
        key = (assignment.fiscal_year, code, pair)
        if code not in ro_by_code or pair not in unit_names or key in seen:
            raise ValueError(f"RO/Satker tidak dikenal atau pemetaan ganda: {code}, {' / '.join(pair)}")
        seen.add(key)
        source, hierarchy = ro_by_code[code]
        row = MasterRORowInput(**hierarchy, **assignment.model_dump(exclude={"kode_lengkap"}))
        plan.append((row, unit_names[pair], source.aktif))
    return plan, len(ro_by_code), len(unit_names)


def apply_plan(db: Session, username: str, plan, publish: bool) -> tuple[int, int]:
    """Add mapped units and RO rows. Preserve rows already present."""
    db.execute(select(func.pg_advisory_xact_lock(731920116)))
    actor = db.scalar(select(User).where(func.lower(User.username) == username.lower()))
    if actor is None or not actor.is_active or actor.role != UserRole.ROCAN:
        raise ValueError("Gunakan username ROCAN yang aktif")
    units = {u.code: u for u in unit_service.list_units(db)}
    pairs = {(u.code, child.code): child for u in units.values() for child in u.eselon2}
    added = skipped = 0
    for row, (e1_name, e2_name), active in plan:
        e1, e2 = row.unit_eselon1_code, row.unit_eselon2_code
        parent = units.get(e1)
        if parent is None:
            parent = units[e1] = unit_service.create_eselon1(db, UnitInput(code=e1, name=e1_name))
        child = pairs.get((e1, e2))
        if child is None:
            child = pairs[e1, e2] = unit_service.create_eselon2(
                db, Eselon2Input(eselon1_id=parent.id, code=e2, name=e2_name)
            )
        if parent.name.casefold() != e1_name.casefold() or child.name.casefold() != e2_name.casefold():
            raise ValueError(f"Nama unit berbeda dari data di database: {e1} / {e2}")
        existing = db.scalar(select(MasterRORow).filter_by(
            fiscal_year=row.fiscal_year, program_code=row.program.code, activity_code=row.activity.code,
            kro_code=row.kro.code, ro_code=row.ro.code, unit_eselon1_code=e1, unit_eselon2_code=e2,
        ))
        if existing:
            parts = ("program", "activity", "kro", "ro")
            if any(getattr(existing, f"{part}_name") != getattr(row, part).name for part in parts):
                raise ValueError(f"RO yang sudah ada berbeda dari sumber: {row.fiscal_year} {row.ro.code}")
            skipped += 1
            continue
        entry = master_ro_service.create_row(db, actor, row)
        entry.is_active = publish and active
        added += 1
    db.commit()
    return added, skipped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ro", type=Path)
    parser.add_argument("satker", type=Path, nargs="?")
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--mapping", type=Path)
    sources.add_argument("--renja-csv", type=Path)
    parser.add_argument("--fiscal-year", type=int)
    parser.add_argument("--username")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.renja_csv:
        if args.satker is not None or args.fiscal_year is None:
            parser.error("--renja-csv membutuhkan --fiscal-year dan memakai data Satker dari CSV")
    elif args.satker is None or args.fiscal_year is not None:
        parser.error("Berikan file Satker untuk mode JSON; --fiscal-year hanya untuk --renja-csv")
    if args.apply and (not (args.mapping or args.renja_csv) or not args.username):
        parser.error("--apply membutuhkan --mapping atau --renja-csv, serta --username")
    if args.publish and not args.apply:
        parser.error("--publish hanya dapat dipakai bersama --apply")
    try:
        ros = read_source(args.ro, SourceRO)
        if args.renja_csv:
            units, assignments = read_renja_assignments(args.renja_csv, args.fiscal_year)
        else:
            units = read_source(args.satker, SourceUnit)
            assignments = read_source(args.mapping, Assignment) if args.mapping else []
        plan, total_ros, total_units = build_plan(ros, units, assignments)
        mapped = len({a.kode_lengkap for a in assignments})
        print(f"{total_ros} RO sumber, {total_units} Satker aktif, {len(plan)} penempatan, {total_ros - mapped} RO belum dipetakan")
        if args.apply:
            if not plan:
                raise ValueError("Pemetaan kosong")
            with SessionLocal() as db:
                added, skipped = apply_plan(db, args.username, plan, args.publish)
            print(f"{added} baris ditambahkan, {skipped} sudah tersedia")
    except (OSError, ValueError, ValidationError, IntegrityError, unit_service.UnitConflict,
            master_ro_service.RowConflict, master_ro_service.UnitMissing) as exc:
        print(f"Impor gagal: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
