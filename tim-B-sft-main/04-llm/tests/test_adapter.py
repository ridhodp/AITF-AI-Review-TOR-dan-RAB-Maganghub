import unittest

from src.schemas import EvidenceItem, CriterionSpec, RabItem
from src.adapter import StubRetrievalAdapter, StubDatabaseAdapter, RetrievalAdapter


def _ev(eid, role="TOR"):
    return EvidenceItem(
        evidence_id=eid, chunk_id=f"c-{eid}", document_id="DOC-1",
        document_version_id="DOC-1-v1", rank=1, score=0.9,
        text="sample", source_file="tor.pdf", role=role,
    )


class StubRetrievalTest(unittest.TestCase):
    def test_returns_preset_tor(self):
        stub = StubRetrievalAdapter(tor_results=[_ev("T1"), _ev("T2")])
        hits = stub.search_tor("query", "REV-1")
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[0].evidence_id, "T1")

    def test_respects_top_k(self):
        stub = StubRetrievalAdapter(tor_results=[_ev(f"T{i}") for i in range(10)])
        self.assertEqual(len(stub.search_tor("q", "r", top_k=3)), 3)

    def test_empty_when_no_presets(self):
        stub = StubRetrievalAdapter()
        self.assertEqual(stub.search_tor("q", "r"), [])
        self.assertEqual(stub.search_reference("q"), [])


class StubDatabaseTest(unittest.TestCase):
    def test_returns_preset_checklist(self):
        cl = [CriterionSpec("II.C.2", "q", "r")]
        stub = StubDatabaseAdapter(checklist=cl)
        self.assertEqual(stub.get_checklist("screening1"), cl)

    def test_returns_preset_rab(self):
        rab = [RabItem("R1", "Sewa", 1, "paket", 1e6, 1e6)]
        stub = StubDatabaseAdapter(rab_items=rab)
        self.assertEqual(stub.get_rab_items("REV-1"), rab)


class AbstractAdapterTest(unittest.TestCase):
    def test_cannot_instantiate_abstract(self):
        with self.assertRaises(TypeError):
            RetrievalAdapter()


if __name__ == "__main__":
    unittest.main()
