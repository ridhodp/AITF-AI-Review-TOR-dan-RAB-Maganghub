"""Bentuk respons ``GET /dashboard``."""
from datetime import date

from pydantic import BaseModel


class RequestCounts(BaseModel):
    """Versi terakhir setiap usulan. Total = lolos + tidak_lolos + dalam_proses."""

    total: int
    menunggu_verifikasi: int
    lolos: int
    tidak_lolos: int
    dalam_proses: int


class ActiveCount(BaseModel):
    total: int
    active: int
    inactive: int


class MasterDataCounts(BaseModel):
    checklist: ActiveCount
    reference_documents: ActiveCount
    categories: ActiveCount
    master_ro: ActiveCount


class UnitSummary(BaseModel):
    unit_eselon1_code: str | None
    unit_eselon1_name: str | None
    unit_eselon2_code: str | None
    unit_eselon2_name: str | None
    total: int
    lolos: int
    tidak_lolos: int
    dalam_proses: int


class DailyCount(BaseModel):
    date: date
    count: int


class DashboardResponse(BaseModel):
    fiscal_year: int | None  # None = semua tahun
    requests: RequestCounts
    # Hanya untuk ROCAN; Satker menerima null.
    master_data: MasterDataCounts | None
    units: list[UnitSummary] | None
    daily: list[DailyCount]
