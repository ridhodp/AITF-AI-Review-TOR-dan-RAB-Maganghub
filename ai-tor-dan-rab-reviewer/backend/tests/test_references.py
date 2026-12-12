"""Pencarian dokumen acuan: potongan query, penggabungan hasil, dan penyaring jenis dokumen."""
import pytest

from app.services.review import references
from app.services.review.documents import parse_tor


def hit(chunk_id, score, **payload):
    base = {"document_id": "6f1c0a52-8d5e-4a0b-9d0e-3b2f6d8a1c11", "title": "PMK 41", "headings": ["Bab II", "Pasal 5"],
            "page_numbers": [17, 18], "category": "pmk", "chunk_text": f"isi {chunk_id}"}
    return {"chunk_id": chunk_id, "skor": score, "payload": {**base, **payload}}


TOR = parse_tor([{"section_title": "E. Biaya dan sumber anggaran", "context": "Rp. 437.750.000,- dari PNBP."},
                 {"section_title": "Latar Belakang", "context": "Program ini penting."}])


def test_a_reference_carries_document_section_and_pages():
    ref = references.from_hit(hit("c1", 0.9))

    assert (ref.title, ref.section, ref.pages, ref.category, ref.score) == ("PMK 41", "Bab II > Pasal 5", (17, 18), "pmk", 0.9)
    assert ref.text == "isi c1"


def test_an_item_searches_its_sections_and_document_types_and_drops_low_scores(monkeypatch):
    monkeypatch.setattr(references.settings, "RAG_TOP_K", 2)
    monkeypatch.setattr(references.settings, "RAG_MIN_SCORE", 0.3)
    seen = []

    def search(rows, **kwargs):
        seen.append((rows, kwargs))
        return [hit("c2", 0.9), hit("c3", 0.1)]

    item = {"evidence_requirements": {"tor_sections": ["biaya"], "reference_types": ["pmk", "perpres"]}}
    refs = references.retrieve_for_item(item, TOR, 2027, search=search)

    assert [(r.chunk_id, r.score) for r in refs] == [("c2", 0.9)]
    ((rows, kwargs),) = seen
    assert [row["section_title"] for row in rows] == ["E. Biaya dan sumber anggaran"]
    assert kwargs == {"categories": ["pmk", "perpres"], "fiscal_year": 2027, "limit": 2}


def test_an_item_without_a_document_type_searches_every_type_and_without_sections_uses_the_whole_tor():
    seen = []

    def search(rows, **kwargs):
        seen.append((rows, kwargs))
        return []

    assert references.retrieve_for_item({"evidence_requirements": {}}, TOR, None, search=search) == []
    assert seen[0][1]["categories"] is None and len(seen[0][0]) == 2


class _Points:
    """Qdrant: payload potongan per id (id angka dikirim sebagai angka)."""

    def __init__(self):
        self.asked = []

    def retrieve(self, collection, ids, with_payload):
        self.asked.append((collection, sorted(map(str, ids))))
        documents = {"a": "doc-pkpn", "b": "doc-pkpn-lampiran"}
        return [type("Point", (), {"id": i, "payload": {"document_id": documents[i]} if i in documents else {}})() for i in ids]


class _Screener:
    """Meniru bentuk hasil ``Screener.run`` untuk Screening 2."""

    checklists = {"K1": {}, "K2": {}}
    cfg = type("Cfg", (), {"acuan_collection": "doc_acuan"})()

    def __init__(self):
        self.client = _Points()

    def prepare(self, rows, name):
        return type("Context", (), {"name": name})()

    def run(self, ctx, butir):
        def top(chunk_id, score):
            pages = {"a": 12, "b": [3, 4], "c": None}[chunk_id]  # satu halaman, rentang halaman, tanpa halaman
            return {"id": chunk_id, "skor": score, "dokumen": "PKPN", "bagian": "Bab I", "halaman": pages, "text": "t" * 900}

        found = {"K1": [top("a", 0.2), top("b", 0.9), top("a", 0.8), top("c", 0.1)], "K2": []}
        return {cid: {"hasil_per_chunk_tor": [{"chunk_tor": [{"top_k": found[cid]}]}]} for cid in butir}


ROWS = [{"code": "K1", "reference_types": ["pkpn"], "tor_sections": ["rincian_output", "dasar_hukum"]},
        {"code": "K2", "reference_types": ["perpres"]}]


def test_category_references_keep_the_best_unique_chunks_and_are_shortened():
    found = references.retrieve_for_categories(ROWS, TOR, screener=_Screener())

    assert list(found) == ["K1"] and [r["id"] for r in found["K1"]] == ["b", "a"]
    assert len(found["K1"][0]["text"]) == references.CATEGORY_REFERENCE_CHARS
    assert [(r["pages"], r["score"]) for r in found["K1"]] == [([3, 4], 0.9), ([12], 0.8)]  # untuk tampilan ROCAN


def test_category_references_carry_their_document_so_rocan_can_open_it():
    screener = _Screener()
    found = references.retrieve_for_categories(ROWS, TOR, screener=screener)

    assert [r["document_id"] for r in found["K1"]] == ["doc-pkpn-lampiran", "doc-pkpn"]
    assert screener.client.asked == [("doc_acuan", ["a", "b"])]  # satu permintaan untuk semua potongan


def test_categories_without_reference_documents_are_not_searched():
    rows = [{"code": "K4", "is_fallback": True, "reference_types": ["pkpn"]}, {"code": "K9", "reference_types": []}]

    assert references.retrieve_for_categories(rows, TOR) == {}


def test_the_screening_2_search_follows_the_category_page():
    checklists = references.screening2_checklists([*ROWS, {"code": "K9", "reference_types": []}])

    assert list(checklists) == ["K1", "K2"]
    assert checklists["K1"]["acuan"] == ["pkpn"]
    # "rincian output" = sampul TOR (kueri khusus mesin Tim B); bagian lain dengan kata kunci judulnya.
    assert checklists["K1"]["queries"]["RINCIAN_OUTPUT"] == "rincian output"
    assert list(checklists["K1"]["queries"]) == list(checklists["K2"]["queries"]) == ["RINCIAN_OUTPUT", "LATAR_BELAKANG", "GAMBARAN_UMUM"]


@pytest.mark.parametrize("numeric_ids", [False, True])  # potongan acuan lama memakai ID angka, yang baru UUID
def test_the_built_in_butir_follow_screening_1_whatever_the_item_selects(numeric_ids, monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from qdrant_client import QdrantClient, models

    from app.services.retrieval.config import CHECKLISTS_SCREENING1, Config
    from app.services.retrieval.retrieval_screening1 import screening1

    # Semua kategori acuan II.A.1 harus muat (batas bawaan RAG_TOP_K lebih kecil dari jumlahnya).
    monkeypatch.setattr(references.settings, "RAG_TOP_K", len(CHECKLISTS_SCREENING1["II.A.1"]["acuan"]) + 1)
    cfg = Config()
    client = QdrantClient(":memory:")
    client.create_collection(cfg.acuan_collection, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
    categories = [*CHECKLISTS_SCREENING1["II.A.1"]["acuan"], "pmk"]
    ids = {category: (number if numeric_ids else str(uuid4())) for number, category in enumerate(categories, start=1)}
    client.upsert(cfg.acuan_collection, points=[
        models.PointStruct(id=ids[c], vector=[1.0, 0.0], payload={"category": c, "chunk_text": c, "title": c, "document_id": c,
                                                                "headings": ["Bab"], "page_numbers": [3]})
        for c in categories])
    queries = []
    embedder = SimpleNamespace(dim=2, query=lambda text: queries.append(text) or [1.0, 0.0],
                               passages=lambda texts: [[1.0, 0.0] for _ in texts])
    tor = parse_tor([{"section_title": "Dasar Hukum", "context": "Perpres layanan", "page_numbers": [2]},
                     {"section_title": "Manajemen Risiko", "context": "Risiko SDM"}])
    screener = screening1(checklists={"II.A.1": CHECKLISTS_SCREENING1["II.A.1"]}, client=client, embedder=embedder)
    item = {"display_code": "II.A.1", "evidence_requirements": {"tor_sections": ["seluruh_tor"], "reference_types": []}}

    refs = references.retrieve_for_item(item, tor, 2027, screener=screener)

    assert sorted(r.category for r in refs) == sorted(CHECKLISTS_SCREENING1["II.A.1"]["acuan"])  # pmk tidak dicari
    assert refs[0].document_id and refs[0].pages == (3,)
    assert queries == ["Dasar Hukum\nPerpres layanan"]  # hanya section yang judulnya cocok
    # II.B.1 dan II.B.2 tidak memakai acuan: tidak ada pencarian sama sekali.
    assert references.retrieve_for_item({"display_code": "II.B.1"}, tor, 2027) == []
    assert references.retrieve_for_item({"display_code": "II.B.2"}, tor, 2027) == []


def test_screening_gets_the_sections_with_their_type_and_pages():
    tor = parse_tor([{"section_title": "Latar Belakang", "context": "isi", "type": "paragraph", "page_numbers": [1, 2]}])

    assert references._rows(tor.sections) == [
        {"section_title": "Latar Belakang", "context": "isi", "type": "paragraph", "page_numbers": [1, 2]}]


def test_every_retrieval_profile_uses_dense_search():
    from app.services.retrieval.config import SCREENING1, SCREENING2

    assert SCREENING1["cfg"].search_mode == "dense"
    assert SCREENING2["cfg"].search_mode == "dense"
    assert SCREENING2["cfg"].min_score == 0.45  # ambang skor dense tetap sama seperti saat hybrid
    assert (SCREENING1["cfg"].max_per_dokumen, SCREENING2["cfg"].max_per_dokumen) == (3, 0)


def _hasil(*chunks):
    """Bentuk hasil ``Screener.run`` satu butir: satu query, beberapa chunk TOR dengan ``top_k`` masing-masing."""
    return {"hasil_per_chunk_tor": [{"chunk_tor": [{"top_k": list(top)} for top in chunks]}]}


def _narasi(chunk_id, score):
    return {"id": chunk_id, "skor": score, "peringkat_dense": 1, "peringkat_bm25": None}


def _rujukan(chunk_id, score=None):
    return {"id": chunk_id, "skor": score, "peringkat_dense": None, "peringkat_bm25": None}


def test_the_reference_slot_of_screening_1_survives_merging_and_the_score_floor():
    result = _hasil([_narasi("a", 0.9), _narasi("b", 0.8), _narasi("c", 0.7), _narasi("d", 0.6), _rujukan("pn7", 0.3)],
                    [_narasi("e", 0.95), _narasi("a", 0.5), _narasi("f", 0.2), _narasi("g", 0.1), _rujukan("pn7", 0.3)])

    hits = references._top_hits(result, 5, rujukan_slot=1, min_score=0.4)

    # narasi diurut ulang lintas chunk TOR dan disaring ambang; rujukan tetap satu, di posisi terakhir
    assert [h["id"] for h in hits] == ["e", "a", "b", "c", "pn7"]
    # tanpa slot rujukan (perilaku lama) item rujukan tidak ikut
    assert [h["id"] for h in references._top_hits(result, 5, min_score=0.4)] == ["e", "a", "b", "c", "d"]


def test_without_a_reference_five_narrative_hits_and_a_reference_already_chosen_is_not_repeated():
    result = _hasil([_narasi("a", 0.9), _narasi("b", 0.8), _narasi("c", 0.7), _narasi("d", 0.6), _narasi("e", 0.5)])
    assert [h["id"] for h in references._top_hits(result, 5, rujukan_slot=1)] == ["a", "b", "c", "d", "e"]

    result = _hasil([_narasi("a", 0.9), _narasi("b", 0.8), _narasi("c", 0.7), _narasi("d", 0.6), _rujukan("a"), _rujukan("p")])
    hits = references._top_hits(result, 5, rujukan_slot=1)
    assert [h["id"] for h in hits] == ["a", "b", "c", "d", "p"] and len({h["id"] for h in hits}) == 5


def test_a_reference_hit_without_a_score_is_kept_with_score_zero():
    assert references.from_hit({"chunk_id": "p", "skor": None, "payload": {}}).score == 0.0
