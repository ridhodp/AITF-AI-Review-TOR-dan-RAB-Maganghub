import unittest

from src.corpus import checklist_to_specs
from src.gt_eval import criterion_for, evaluate, score_query, shingles

GT = [{
    "query_id": "C02-Q2",
    "query": "belanja operasional rutin",
    "klaim": [
        {"no": 1, "sumber": [{"kutipan": "biaya operasional satuan kerja meliputi pembayaran gaji dan tunjangan"}]},
        {"no": 2, "sumber": [{"kutipan": "langganan daya dan jasa seperti telepon listrik dan internet"}]},
    ],
}]


class GtEvalTest(unittest.TestCase):
    def test_shingles_ignore_punctuation_and_case(self):
        self.assertEqual(shingles("A, b. C d!"), {"a b c d"})

    def test_full_and_partial_recall(self):
        hit1 = "Pasal 16: biaya operasional satuan kerja meliputi pembayaran gaji dan tunjangan pegawai."
        hit2 = "langganan daya dan jasa seperti telepon, listrik, dan internet kantor."
        both = score_query(GT[0], ["teks lain sama sekali", hit1, hit2], top_k=3)
        self.assertEqual(both["recall"], 1.0)
        self.assertEqual(both["mrr"], 0.5)
        one = score_query(GT[0], [hit1], top_k=3)
        self.assertEqual(one["recall"], 0.5)

    def test_hits_beyond_k_do_not_count(self):
        hit = "biaya operasional satuan kerja meliputi pembayaran gaji dan tunjangan"
        self.assertEqual(score_query(GT[0], ["x", "y", hit], top_k=2)["recall"], 0.0)

    def test_evaluate_uses_gt_query(self):
        seen = []
        result = evaluate(GT, lambda q: seen.append(q) or [], top_k=5)
        self.assertEqual(seen, ["belanja operasional rutin"])
        self.assertEqual(result["recall"], 0.0)

    def test_criterion_mapping(self):
        self.assertEqual(criterion_for("C04-Q3"), "C04-Q2")


class RetrievalQueryTest(unittest.TestCase):
    def test_checklist_carries_retrieval_query(self):
        _, s2 = checklist_to_specs({"screening2": [
            {"criterion_id": "C01-Q2", "question": "Q?", "rubric": "-", "retrieval_query": "PN dan penjabarannya"},
            {"criterion_id": "C02-Q2", "question": "Q2?", "rubric": "-"},
        ]})
        self.assertEqual(s2[0].retrieval_query, "PN dan penjabarannya")
        self.assertEqual(s2[1].retrieval_query, "")

    def test_reference_search_uses_retrieval_query(self):
        from src.schemas import CriterionSpec
        from src.screening import _build_input

        class Spy:
            top_k_rab = 0
            def __init__(self): self.calls = []
            def search_tor(self, q, review_id, top_k=5): self.calls.append(("tor", q)); return []
            def search_reference(self, q, top_k=6): self.calls.append(("ref", q)); return []
            def search_rab(self, q, top_k=4): return []

        class Db:
            def get_rab_items(self, r): return []
            def get_rule_results(self, r): return []

        spy = Spy()
        _build_input("R", CriterionSpec("C01-Q2", "Apakah PN?", "-", ["TOR"], "query acuan"), spy, Db())
        self.assertEqual(spy.calls, [("tor", "Apakah PN?"), ("ref", "query acuan")])


class EvidenceWindowTest(unittest.TestCase):
    def _ev(self, eid, role, text):
        from src.schemas import EvidenceItem
        return EvidenceItem(evidence_id=eid, chunk_id=eid, document_id="d", document_version_id="", rank=1,
                            score=1.0, text=text, source_file="f", page_numbers=[], headings=[], role=role,
                            authority="final", applicability="confirmed")

    def test_long_text_cut_to_verbatim_window(self):
        from src.schemas import CriterionSpec
        from src.screening import _window
        long = "awal " * 400 + "manajemen risiko dan mitigasi kegiatan " + "akhir " * 400
        out = _window([self._ev("R1", "REFERENCE", long)], CriterionSpec("X", "manajemen risiko", "-"), 200)
        self.assertLessEqual(len(out[0].text), 200)
        self.assertIn("manajemen risiko", out[0].text)
        self.assertIn(out[0].text, long)

    def test_budget_drops_reference_keeps_tor(self):
        from src.schemas import CriterionSpec
        from src.screening import _window
        items = [self._ev("T1", "TOR", "t" * 150), self._ev("R1", "REFERENCE", "r" * 150),
                 self._ev("T2", "TOR", "u" * 150)]
        out = _window(items, CriterionSpec("X", "q", "-"), 1000, budget=200)
        self.assertEqual([e.evidence_id for e in out], ["T1", "T2"])


if __name__ == "__main__":
    unittest.main()
