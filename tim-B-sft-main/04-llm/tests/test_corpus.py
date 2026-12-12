import unittest

from src.corpus import BM25Index, ChecklistDatabaseAdapter, CorpusRetrievalAdapter, checklist_to_specs, tokenize


CHUNKS = [
    {"chunk_id": "TOR-1", "document_id": "D1", "document_version_id": "D1-v1", "role": "TOR",
     "text": "Risiko keterlambatan pelaksanaan kegiatan perlu mitigasi", "source_file": "tor.pdf",
     "page_numbers": [1], "headings": ["Manajemen Risiko"]},
    {"chunk_id": "REF-1", "document_id": "D2", "document_version_id": "D2-v1", "role": "REFERENCE",
     "text": "Standar biaya masukan mengatur batas harga satuan", "source_file": "sbm.pdf",
     "page_numbers": [10], "headings": []},
    {"chunk_id": "RAB-1", "document_id": "D3", "document_version_id": "D3-v1", "role": "RAB",
     "text": "Kode akun 521119 belanja barang operasional", "source_file": "rab.pdf",
     "page_numbers": [2], "headings": []},
]

CHECKLIST = {
    "screening1": [
        {"criterion_id": "II.C.2", "question": "Manajemen risiko?", "rubric": "Identifikasi risiko",
         "required_roles": ["TOR", "REFERENCE"]},
    ],
    "screening2": [
        {"criterion_id": "C01-Q2", "question": "Prioritas nasional?", "rubric": "-",
         "required_roles": ["TOR"]},
    ],
}


class TokenizeTest(unittest.TestCase):
    def test_drops_stopwords(self):
        self.assertEqual(tokenize("Risiko dan mitigasi yang baik"), ["risiko", "mitigasi", "baik"])


class BM25Test(unittest.TestCase):
    def test_ranks_matching_document_first(self):
        index = BM25Index([tokenize(c["text"]) for c in CHUNKS])
        hits = index.search("risiko keterlambatan", 3)
        self.assertEqual(hits[0][0], 0)

    def test_empty_query_returns_nothing(self):
        index = BM25Index([tokenize(c["text"]) for c in CHUNKS])
        self.assertEqual(index.search("dan yang", 3), [])


class CorpusRetrievalAdapterTest(unittest.TestCase):
    def setUp(self):
        self.adapter = CorpusRetrievalAdapter(CHUNKS, top_k_tor=3, top_k_reference=3)

    def test_tor_search_only_returns_tor(self):
        items = self.adapter.search_tor("risiko", "REV-1")
        self.assertTrue(items)
        self.assertTrue(all(item.role == "TOR" for item in items))
        self.assertEqual(items[0].evidence_id, "TOR-1")

    def test_reference_search_excludes_rab(self):
        items = self.adapter.search_reference("kode akun belanja", top_k=3)
        self.assertTrue(all(item.role == "REFERENCE" for item in items))

    def test_rab_search_returns_rab_role(self):
        items = self.adapter.search_rab("kode akun belanja", top_k=3)
        self.assertTrue(items)
        self.assertTrue(all(item.role == "RAB" for item in items))

    def test_respects_top_k_cap(self):
        items = self.adapter.search_reference("standar biaya", top_k=99)
        self.assertLessEqual(len(items), 3)


class ChecklistTest(unittest.TestCase):
    def test_converts_to_specs(self):
        s1, s2 = checklist_to_specs(CHECKLIST)
        self.assertEqual(s1[0].criterion_id, "II.C.2")
        self.assertEqual(s1[0].required_roles, ["TOR", "REFERENCE"])
        self.assertEqual(s2[0].criterion_id, "C01-Q2")

    def test_database_adapter_selects_screening(self):
        s1, s2 = checklist_to_specs(CHECKLIST)
        db = ChecklistDatabaseAdapter(s1, s2)
        self.assertEqual(db.get_checklist("screening1"), s1)
        self.assertEqual(db.get_checklist("screening2"), s2)
        self.assertEqual(db.get_checklist("other"), s2)


if __name__ == "__main__":
    unittest.main()
