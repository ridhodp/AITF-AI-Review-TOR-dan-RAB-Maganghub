"""Dashboard: ringkasan satu tahun anggaran.

ROCAN melihat semua pengajuan, data master, dan ringkasan per satuan kerja. Satker
hanya melihat pengajuannya sendiri (aturan yang sama dengan daftar pengajuan).
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import require_role
from app.models.user import UserRole
from app.schemas.dashboard import DashboardResponse
from app.services import dashboard_service as service

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("", response_model=DashboardResponse)
def get_dashboard(
    fiscal_year: int | None = Query(None, ge=2020, le=2100, description="Kosong = semua tahun anggaran"),
    user=Depends(require_role("rocan", "satker")),
    db: Session = Depends(get_db),
):
    """Pengajuan (versi terakhir tiap usulan), data master, per satuan kerja, dan usulan baru per hari (WIB)."""
    return service.summary(db, fiscal_year, satker_id=user.id if user.role == UserRole.SATKER else None)
