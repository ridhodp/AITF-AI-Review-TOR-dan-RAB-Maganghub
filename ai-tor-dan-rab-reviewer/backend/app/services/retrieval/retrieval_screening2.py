from app.services.retrieval.config import SCREENING2
from app.services.retrieval.retrieval_engine import Screener, categories_in_order


def screening2(checklists=None, **kw):
    """Screener Screening 2. `checklists` (mis. dari backend) menggantikan bawaan config.py bila diisi."""
    profil = {**SCREENING2, **({"checklists": checklists} if checklists is not None else {})}
    return Screener(**{**profil, **kw})


def iter_kategori(screener, ctx):
    for cid in categories_in_order(screener.checklists):
        yield cid, screener.run(ctx, [cid]).get(cid)


def run_semua_kategori(screener, ctx):
    """Semua kategori K1 -> K4 tanpa berhenti di yang cocok; format sama dengan keluaran recode:
    {"tor": nama, "screening2": {"dicek": {id_kategori: hasil}}}.

    Keputusan kategori diambil LLM dari seluruh hasil ini; retrieval hanya menyediakan bukti.
    """
    return {"tor": ctx.name, "screening2": {"dicek": dict(iter_kategori(screener, ctx))}}
