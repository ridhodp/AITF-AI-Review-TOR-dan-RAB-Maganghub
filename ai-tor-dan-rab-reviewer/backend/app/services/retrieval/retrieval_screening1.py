from functools import lru_cache

from app.services.retrieval.config import SCREENING1
from app.services.retrieval.retrieval_engine import Screener


def screening1(checklists=None, **kw):
    """Screener Screening 1. `checklists` (mis. dari backend) menggantikan bawaan config.py bila diisi."""
    profil = {**SCREENING1, **({"checklists": checklists} if checklists is not None else {})}
    return Screener(**{**profil, **kw})


@lru_cache(maxsize=1)
def pencari_acuan():
    """Screener tanpa checklist bawaan, untuk item checklist dari database (`Screener.search`).

    Aman disimpan: mode dense menyaring di Qdrant pada tiap pencarian, jadi dokumen yang baru dinonaktifkan langsung hilang.
    """
    return screening1(checklists={})
