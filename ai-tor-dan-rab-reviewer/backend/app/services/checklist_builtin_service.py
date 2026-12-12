"""Daftar pemeriksaan bawaan (tabel ``checklist_builtin_items``): validasi dan impor.

Dipakai ``scripts/import_checklist_builtin_items.py`` (berkas JSON dari Tim 1) dan
``scripts/import_checklist.py`` (checklist klien).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator, model_validator
from sqlalchemy.orm import Session

from app.models.checklist_builtin_item import ChecklistBuiltinItem
from app.services.review.sections import TOR_SECTION_KEYS


class BuiltinItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_code: str = Field(min_length=1, max_length=100)
    section: str = Field(min_length=1, max_length=255)
    inspection_type: Literal["format_completeness", "reference_table"]
    method: Literal["rule", "lookup", "llm"]
    applies_to: Literal["tor", "rab", "tor_rab"]
    criterion: str = Field(min_length=1)
    instructions: str | None = None
    pass_criteria: str | None = None
    source: str | None = None
    evidence_requirements: dict[str, Any] = Field(default_factory=dict)

    @field_validator("display_code", "section", "criterion")
    @classmethod
    def strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("tidak boleh kosong")
        return value

    @model_validator(mode="after")
    def method_matches_type(self):
        # Format/kelengkapan lewat aturan Lapis A, atau LLM Tim A untuk butir yang modelnya sudah dilatih
        # (I.M-I.R). Tabel acuan lewat lookup (BAS, SBM) atau perhitungan aturan (mis. batas 30% biaya pendukung).
        allowed = ("lookup", "rule") if self.inspection_type == "reference_table" else ("rule", "llm")
        if self.method not in allowed:
            raise ValueError(f"inspection_type {self.inspection_type} memakai method {' atau '.join(allowed)}")
        unknown = set(self.evidence_requirements.get("tor_sections", [])) - TOR_SECTION_KEYS
        if unknown:
            raise ValueError(f"Bagian TOR tidak dikenal: {', '.join(sorted(unknown))}")
        return self


_ITEMS = TypeAdapter(list[BuiltinItemInput])


class InvalidFile(ValueError):
    """Berkas tidak valid; pesannya aman ditampilkan."""


@dataclass
class Summary:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    deactivated: int = 0

    def __str__(self) -> str:
        return (f"{self.added} ditambah, {self.updated} diperbarui, {self.unchanged} tidak berubah, "
                f"{self.deactivated} dinonaktifkan")


def _describe(error: dict) -> str:
    """Mis. ``item ke-3 method: Input should be 'rule' or 'lookup'``."""
    index, *path = error["loc"] or ("?",)
    where = f"item ke-{index + 1}" if isinstance(index, int) else "berkas"
    return f"{where} {'.'.join(map(str, path))}: {error['msg']}".replace("  ", " ")


def parse(raw: Any) -> list[BuiltinItemInput]:
    try:
        items = _ITEMS.validate_python(raw)
    except ValidationError as exc:
        raise InvalidFile("Berkas tidak valid: " + "; ".join(_describe(err) for err in exc.errors())) from exc
    codes = [item.display_code for item in items]
    duplicates = sorted({code for code in codes if codes.count(code) > 1})
    if duplicates:
        raise InvalidFile(f"display_code dipakai lebih dari sekali: {', '.join(duplicates)}")
    return items


_FIELDS = ("section", "inspection_type", "method", "applies_to", "criterion", "instructions", "pass_criteria",
           "source", "evidence_requirements")


def import_items(db: Session, items: list[BuiltinItemInput], dry_run: bool = False,
                 deactivate_missing: bool = True) -> Summary:
    """Sinkronkan tabel dengan daftar ``items``. Commit kecuali ``dry_run``.

    ``deactivate_missing=False`` untuk impor sebagian (mis. dari workbook klien): item lain
    tidak disentuh dan item baru diletakkan setelah item yang sudah ada.
    """
    summary = Summary()
    rows = db.query(ChecklistBuiltinItem).all()
    existing = {row.display_code: row for row in rows}
    offset = 0 if deactivate_missing else max((row.position for row in rows), default=0)
    for index, item in enumerate(items, start=1):
        values = {field: getattr(item, field) for field in _FIELDS}
        row = existing.pop(item.display_code, None)
        position = index + offset if row is None or deactivate_missing else row.position
        if row is None:
            db.add(ChecklistBuiltinItem(display_code=item.display_code, position=position, is_active=True, **values))
            summary.added += 1
            continue
        target = {**values, "position": position, "is_active": True}
        if all(getattr(row, field) == value for field, value in target.items()):
            summary.unchanged += 1
            continue
        for field, value in target.items():
            setattr(row, field, value)
        summary.updated += 1
    for row in existing.values() if deactivate_missing else ():
        if row.is_active:
            row.is_active = False
            summary.deactivated += 1
    if dry_run:
        db.rollback()
    else:
        db.commit()
    return summary
