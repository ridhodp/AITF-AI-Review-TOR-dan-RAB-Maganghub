import json
import unittest

from src.adapter import StubDatabaseAdapter, StubRetrievalAdapter
from src.config import LLMConfig
from src.demo_model import DummyModel, RecordingModel
from src.envelope import review_envelope
from src.schemas import CriterionSpec, EvidenceItem
from src.screening import run_screening1, run_screening2


def _ev(eid, role, text):
    return EvidenceItem(evidence_id=eid, chunk_id=eid, document_id="D", document_version_id="D-v1",
                        rank=1, score=1.0, text=text, source_file="x.pdf", page_numbers=[1],
                        headings=[], role=role, authority="final", applicability="confirmed")


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        tor = _ev("TOR1", "TOR", "Rincian output ini menjelaskan apa, siapa, kapan, di mana, mengapa dan bagaimana kegiatan dilaksanakan oleh biro.")
        ref = _ev("REF1", "REFERENCE", "Prioritas nasional mencakup penguatan infrastruktur digital dan transformasi layanan pemerintahan.")
        self.retrieval = StubRetrievalAdapter([tor], [ref])
        self.database = StubDatabaseAdapter(checklist=[
            CriterionSpec("II.C.1", "Apakah 5W+1H dijelaskan?", "Ada 5W+1H.", ["TOR"]),
            CriterionSpec("C01-Q2", "Apakah RO prioritas nasional?", "Ada dukungan PN.", ["TOR"]),
        ])
        self.config = LLMConfig()
        self.config.screening1_criteria = ["II.C.1"]
        self.config.category_groups = {1: ["C01-Q2"]}

    def test_dummy_passes_verifier_and_envelope_is_complete(self):
        model = RecordingModel(DummyModel(), DummyModel.name)
        s1 = run_screening1("REV-T", self.retrieval, self.database, model, self.config)
        s2 = run_screening2("REV-T", self.retrieval, self.database, model, self.config)
        self.assertEqual(s1[0].status, "PASS")
        self.assertEqual(s1[0].technical_status, "")
        self.assertEqual(s2.recommended_category, 1)

        env = review_envelope("REV-T", s1, s2, {"model": model.name, **model.summary()})
        self.assertEqual(env["schema_version"], "aitf.review-envelope.v1")
        self.assertTrue(env["candidate_only"] and env["human_review_required"])
        self.assertEqual(env["screening1"][0]["criterion_id"], "II.C.1")
        self.assertEqual(env["screening2"]["recommended_category"], 1)
        self.assertEqual(env["run"]["calls"], 2)
        json.dumps(env)

    def test_recording_model_logs_each_call(self):
        model = RecordingModel(DummyModel(), "dummy")
        run_screening1("REV-T", self.retrieval, self.database, model, self.config)
        self.assertEqual(model.calls[0]["item"], "II.C.1")
        self.assertFalse(model.calls[0]["retry"])
        self.assertEqual(model.summary()["calls"], 1)


if __name__ == "__main__":
    unittest.main()
