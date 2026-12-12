from app.services.ingestion_data_acuan.pipeline import embedding_text, make_point_id, normalize_chunks


def test_normalize_preserves_short_chunks_and_provenance():
    payload = {"chunks": [
        {"chunk_index": 0, "text": "Pasal", "page_numbers": [1], "headings": ["Bab I"], "metadata": {"x": 1}},
        {"chunk_index": 1, "text": "Pasal", "page_numbers": [1], "headings": ["Bab I"]},
        {"chunk_index": 2, "text": "Pasal", "page_numbers": [1], "headings": ["Bab II"]},
        {"chunk_index": 3, "text": "Isi ayat", "page_numbers": [2]},
    ]}
    rows = normalize_chunks(payload, document_id="doc-1", title="Peraturan", category="Perpres")
    # Same text under another heading is another chunk (identical Renstra rows under different SK).
    assert [row["text"] for row in rows] == ["Bab I\nPasal", "Bab II\nPasal", "Isi ayat"]
    assert rows[0]["headings"] == ["Bab I"]
    assert rows[0]["source_metadata"] == {"x": 1}
    assert rows[0]["id"] == make_point_id("doc-1", 0)


def test_table_of_contents_chunks_are_dropped():
    toc = "1.1 Latar Belakang .......... 3\n1.2 Tujuan . . . . . . . . 5"
    rows = normalize_chunks({"chunks": [{"text": toc}, {"text": "Biaya rapat ... per orang"}]},
                            document_id="d", title="t", category="pmk")
    assert [row["text"] for row in rows] == ["Biaya rapat ... per orang"]


def test_year_is_stored_and_embedded_with_the_document_title():
    rows = normalize_chunks({"chunks": [{"text": "URAIAN: Konsumsi; BESARAN: Rp10", "headings": ["3. Rapat"]}]},
                            document_id="sbm-x", title="SBM Kota", category="sbm_bas", effective_year=2027, number="1/2026")
    assert (rows[0]["effective_year"], rows[0]["number"]) == (2027, "1/2026")
    assert embedding_text(rows[0]) == "SBM Kota, tahun 2027\n3. Rapat\nURAIAN: Konsumsi; BESARAN: Rp10"


def test_normalize_rejects_missing_chunks():
    import pytest
    with pytest.raises(ValueError, match="chunks list"):
        normalize_chunks({}, document_id="d", title="t", category="c")


def test_empty_or_blank_chunks_are_not_indexable():
    rows = normalize_chunks({"chunks": [{"text": "  "}]}, document_id="d", title="t", category="c")
    assert rows == []


class _RecordingQdrant:
    calls: list = []

    def __init__(self, **_):
        pass

    def collection_exists(self, _):
        return True

    def create_payload_index(self, **_):
        pass

    def upsert(self, collection_name, points):
        self.calls.append(("upsert", [p.id for p in points]))

    def delete(self, collection_name, points_selector, wait):
        self.calls.append(("delete", points_selector.filter))

    def close(self):
        pass


def test_reingest_upserts_before_deleting_only_stale_chunks(monkeypatch):
    from app.core.config import settings
    from app.services.ingestion_data_acuan import pipeline

    _RecordingQdrant.calls = []
    monkeypatch.setattr(pipeline, "QdrantClient", _RecordingQdrant)
    monkeypatch.setattr(pipeline, "embed_passages", lambda texts: [[0.0] * settings.QDRANT_VECTOR_SIZE for _ in texts])
    rows = normalize_chunks({"chunks": [{"text": "a"}, {"text": "b"}]}, document_id="doc-1", title="t", category="pmk")

    pipeline.upsert_chunks(rows)

    (op1, new_ids), (op2, flt) = _RecordingQdrant.calls
    assert (op1, op2) == ("upsert", "delete")
    assert flt.must[0].match.any == ["doc-1"]
    assert flt.must_not[0].has_id == new_ids


def test_screening_excludes_inactive_documents():
    from types import SimpleNamespace

    from qdrant_client import QdrantClient, models

    from app.services.retrieval.config import Config
    from app.services.retrieval.qdrant_acuan import AcuanRetriever, scroll_acuan

    cfg = Config()
    client = QdrantClient(":memory:")
    client.create_collection(cfg.acuan_collection, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
    # A chunk without doc_acuan_status was indexed before the field existed and must still match.
    docs = [{"doc_acuan_status": "active"}, {"doc_acuan_status": "inactive"}, {}]
    client.upsert(cfg.acuan_collection, points=[
        models.PointStruct(id=i, vector=[1.0, 0.0], payload={"category": "pkpn", "chunk_text": "x", **extra})
        for i, extra in enumerate(docs)])
    embedder = SimpleNamespace(dim=2, query=lambda _: [1.0, 0.0])

    assert sorted(i for i, _ in scroll_acuan(client, cfg)) == ["0", "2"]
    for categories in (None, ["pkpn"]):
        retriever = AcuanRetriever(client, embedder, cfg, categories=categories)
        assert sorted(h["payload"]["chunk_index"] for h in retriever.search("q", 10)) == ["0", "2"]


def test_item_search_filters_year_type_and_inactive_documents(monkeypatch):
    from types import SimpleNamespace

    from qdrant_client import QdrantClient, models

    from app.services.retrieval.retrieval_engine import Screener
    from app.services.retrieval.retrieval_screening1 import screening1

    docs = {"sbm-2026": ("sbm_bas", 2026), "sbm-2027": ("sbm_bas", 2027), "bas": ("sbm_bas", None),
            "renstra": ("renstra", 2025), "perpres": ("perpres", None), "mati": ("perpres", None)}
    client = QdrantClient(":memory:")
    embedder = SimpleNamespace(dim=2, query=lambda _: [1.0, 0.0], passages=lambda texts: [[1.0, 0.0] for _ in texts])
    from app.services.retrieval.config import Config
    cfg = Config()
    client.create_collection(cfg.acuan_collection, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
    client.upsert(cfg.acuan_collection, points=[
        models.PointStruct(id=i, vector=[1.0, 0.0], payload={
            "document_id": d, "category": c, "effective_year": y, "chunk_text": d, "title": d, "headings": [d],
            "doc_acuan_status": "inactive" if d == "mati" else "active"})
        for i, (d, (c, y)) in enumerate(docs.items())])
    screener = screening1(client=client, embedder=embedder, checklists={})
    assert isinstance(screener, Screener)
    rows = [{"section_title": "Biaya", "context": "honor narasumber"}]

    def found(**kwargs):
        return sorted(h["payload"]["document_id"] for h in screener.search("t", rows, limit=10, **kwargs))

    # BAS has no year and stays; the other year's SBM and the inactive document are dropped.
    assert found(fiscal_year=2027) == ["bas", "perpres", "renstra", "sbm-2027"]
    assert found(categories=["perpres"]) == ["perpres"]
    assert found(categories=["kepmen"]) == []


def test_index_rows_rejects_vectors_that_do_not_match_rows():
    import pytest
    from app.services.ingestion_data_acuan import pipeline

    rows = normalize_chunks({"chunks": [{"text": "a"}, {"text": "b"}]}, document_id="d", title="t", category="pmk")
    with pytest.raises(ValueError, match="1 vectors for 2 chunks"):
        pipeline.index_rows(rows, [[0.0]])
