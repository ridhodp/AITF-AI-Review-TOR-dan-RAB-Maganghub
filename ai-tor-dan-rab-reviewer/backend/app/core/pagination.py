"""Paginasi endpoint daftar (kontrak §1).

Client mengirim ``limit`` dan ``offset``; body tetap berupa array, dan jumlah
total sebelum dipotong dikirim di header ``X-Total-Count``.

Pemakaian di router::

    def list_items(page: Page = Depends(), response: Response, ...):
        query = ...
        return paginate(query, page, response)
"""
from dataclasses import dataclass

from fastapi import Query, Response
from sqlalchemy.orm import Query as OrmQuery

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
TOTAL_COUNT_HEADER = "X-Total-Count"


@dataclass
class Page:
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description=f"Jumlah baris per halaman (maks {MAX_LIMIT})")
    offset: int = Query(0, ge=0, description="Jumlah baris yang dilewati")


def paginate(query: OrmQuery, page: Page, response: Response) -> list:
    """Hitung total, set header ``X-Total-Count``, lalu kembalikan satu halaman.

    ``query`` harus sudah berurutan secara stabil (urutan unik), supaya baris
    tidak muncul dua kali atau terlewat saat berpindah halaman.
    """
    response.headers[TOTAL_COUNT_HEADER] = str(query.order_by(None).count())
    return query.limit(page.limit).offset(page.offset).all()
