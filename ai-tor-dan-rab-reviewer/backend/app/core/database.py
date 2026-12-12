"""
Konfigurasi koneksi database SQLAlchemy.
Menyediakan engine, session factory, dan Base declarative untuk semua ORM models.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings

engine = create_engine(
    settings.DATABASE_URL,
    pool_size=settings.DATABASE_POOL_SIZE,
    max_overflow=settings.DATABASE_MAX_OVERFLOW,
    pool_pre_ping=True,  # Verifikasi koneksi sebelum digunakan
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class untuk semua SQLAlchemy ORM models."""
    pass


def enum_values(enum_cls) -> list[str]:
    """Label enum di database = VALUE member Python, bukan NAME-nya.

    Default SQLAlchemy ``Enum(UserRole)`` menyimpan NAME (``"SUPER_ADMIN"``),
    sedangkan tipe enum PostgreSQL di migration berisi VALUE (``"super_admin"``).
    Pakai di setiap kolom enum: ``Enum(UserRole, ..., values_callable=enum_values)``.
    """
    return [member.value for member in enum_cls]


def get_db():
    """
    FastAPI dependency untuk mendapatkan sesi database.
    Menjamin sesi ditutup setelah request selesai.

    Contoh penggunaan:
        from fastapi import Depends
        from sqlalchemy.orm import Session
        from app.core.database import get_db

        @router.get("/items")
        def list_items(db: Session = Depends(get_db)):
            return db.query(Item).all()
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
