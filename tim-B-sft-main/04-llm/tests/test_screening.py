import json
import re
import unittest

from src.config import LLMConfig
from src.schemas import EvidenceItem, CriterionSpec
from src.adapter import StubRetrievalAdapter, StubDatabaseAdapter
from src.screening import run_screening1, run_screening2


def _ev(eid, role="TOR"):
    return EvidenceItem(
        evidence_id=eid, chunk_id=f"c-{eid}", document_id="DOC-1",
        document_version_id="DOC-1-v1", rank=1, score=0.9,
        text="Risiko keterlambatan ditangani melalui pemeriksaan berkala.",
        source_file="tor.pdf", role=role, authority="object", applicability="confirmed",
    )


S1_CHECKLIST = [
    CriterionSpec("II.A.1", "Selaras PN?", "Rubrik PN", ["TOR"]),
    CriterionSpec("II.C.1", "Indikator?", "Rubrik indikator", ["TOR"]),
    CriterionSpec("II.C.2", "Risiko?", "Rubrik risiko", ["TOR"]),
    CriterionSpec("IV.A.1", "Anggaran?", "Rubrik anggaran", ["TOR", "RAB"]),
    CriterionSpec("IV.B.1", "SBM?", "Rubrik SBM", ["TOR"]),
    CriterionSpec("IV.C.1", "BAS?", "Rubrik BAS", ["TOR"]),
]

S2_CHECKLIST = [
    CriterionSpec("C01-Q2", "PN?", "Rubrik PN", ["TOR"]),
    CriterionSpec("C02-Q2", "Belanja operasional?", "Rubrik operasional", ["TOR"]),
    CriterionSpec("C03-Q2", "Layanan publik?", "Rubrik layanan", ["TOR"]),
    CriterionSpec("C04-Q2", "Pemeliharaan aset?", "Rubrik aset", ["TOR"]),
    CriterionSpec("C05-Q2", "PNBP?", "Rubrik PNBP", ["TOR"]),
    CriterionSpec("C06-Q2", "Kontrak jamak?", "Rubrik kontrak", ["TOR"]),
    CriterionSpec("C07-Q2", "Dukungan manajemen?", "Rubrik dukungan", ["TOR"]),
    CriterionSpec("C08-Q2", "Inpres?", "Rubrik inpres", ["TOR"]),
    CriterionSpec("C09-Q2", "Prioritas Menteri?", "Rubrik menteri", ["TOR"]),
    CriterionSpec("C10-Q2", "Visi misi Presiden?", "Rubrik presiden", ["TOR"]),
    CriterionSpec("C11-Q2", "Renstra?", "Rubrik renstra", ["TOR"]),
    CriterionSpec("C12-Q2", "Pembatasan belanja?", "Rubrik pembatasan", ["TOR"]),
]


class MockModel:
    def __init__(self, responses=None):
        self._responses = responses or {}
        self._loaded = True
        self.calls: list[tuple[str, str]] = []

    @property
    def loaded(self):
        return self._loaded

    def generate(self, system, user, prefill="{"):
        self.calls.append((system, user))
        for key, resp in self._responses.items():
            if key in user:
                out = json.dumps(resp) if isinstance(resp, dict) else resp
                return out, 100
        return json.dumps({
            "case_id": "test", "criterion_id": "test",
            "status": "PASS", "analysis": "ok", "reason": "ok",
            "recommendation": "", "evidence_ids": [], "quotes": [],
            "confidence": 0.7,
        }), 100


class UnloadedModel:
    @property
    def loaded(self):
        return False

    def generate(self, system, user, prefill="{"):
        raise RuntimeError("not loaded")


class Screening1Test(unittest.TestCase):
    def test_processes_all_criteria_in_scope(self):
        config = LLMConfig()
        db = StubDatabaseAdapter(checklist=S1_CHECKLIST)
        ret = StubRetrievalAdapter(tor_results=[_ev("TOR1")], reference_results=[_ev("REF1", "REFERENCE")])
        model = MockModel()
        results = run_screening1("REV-001", ret, db, model, config)
        self.assertEqual(len(results), len(config.screening1_criteria))
        self.assertTrue(all(r.review_id == "REV-001" for r in results))

    def test_unloaded_model_produces_model_error(self):
        config = LLMConfig()
        db = StubDatabaseAdapter(checklist=S1_CHECKLIST)
        ret = StubRetrievalAdapter()
        results = run_screening1("REV-001", ret, db, UnloadedModel(), config)
        self.assertTrue(all(r.status == "" and r.technical_status == "MODEL_ERROR" for r in results))


class Screening2Test(unittest.TestCase):
    def _run(self, responses):
        config = LLMConfig()
        db = StubDatabaseAdapter(checklist=S2_CHECKLIST)
        ret = StubRetrievalAdapter(tor_results=[_ev("TOR1")])
        model = MockModel(responses)
        return run_screening2("REV-001", ret, db, model, config), model

    def test_short_circuit_on_category1_match(self):
        responses = {"C01-Q2": {"query_id": "C01-Q2", "criterion_id": "C01-Q2",
                                "status": "MATCH", "reason": "PN match",
                                "citations": [{"evidence_id": "TOR1", "quote": "Risiko keterlambatan"}],
                                "confidence": 0.9}}
        result, model = self._run(responses)
        self.assertEqual(result.recommended_category, 1)
        self.assertIn("C01-Q2", result.category_basis)
        evaluated_qids = {r.query_id for r in result.question_results}
        self.assertTrue(evaluated_qids <= {"C01-Q2", "C02-Q2", "C03-Q2"})

    def test_continues_on_all_no_match(self):
        responses = {}
        for qid in ["C01-Q2", "C02-Q2", "C03-Q2", "C04-Q2", "C05-Q2", "C06-Q2",
                     "C07-Q2", "C08-Q2", "C09-Q2", "C10-Q2", "C11-Q2", "C12-Q2"]:
            responses[qid] = {"query_id": qid, "criterion_id": qid,
                              "status": "NO_MATCH", "reason": "no",
                              "citations": [], "confidence": 0.7}
        result, _ = self._run(responses)
        self.assertEqual(result.recommended_category, 4)
        self.assertEqual(len(result.question_results), 12)
        self.assertFalse(result.has_insufficient)

    def test_insufficient_evidence_prevents_category4_fallback(self):
        responses = {}
        for qid in ["C01-Q2", "C02-Q2", "C03-Q2"]:
            responses[qid] = {"query_id": qid, "criterion_id": qid,
                              "status": "INSUFFICIENT_EVIDENCE", "reason": "no data",
                              "citations": [], "confidence": 0.3}
        for qid in ["C04-Q2", "C05-Q2", "C06-Q2", "C07-Q2", "C08-Q2", "C09-Q2",
                     "C10-Q2", "C11-Q2", "C12-Q2"]:
            responses[qid] = {"query_id": qid, "criterion_id": qid,
                              "status": "NO_MATCH", "reason": "no",
                              "citations": [], "confidence": 0.7}
        result, _ = self._run(responses)
        self.assertEqual(result.recommended_category, 0)
        self.assertTrue(result.has_insufficient)

    def test_evaluates_all_questions_in_matching_group(self):
        responses = {
            "C01-Q2": {"query_id": "C01-Q2", "criterion_id": "C01-Q2",
                       "status": "NO_MATCH", "reason": "no",
                       "citations": [], "confidence": 0.7},
            "C02-Q2": {"query_id": "C02-Q2", "criterion_id": "C02-Q2",
                       "status": "NO_MATCH", "reason": "no",
                       "citations": [], "confidence": 0.7},
            "C03-Q2": {"query_id": "C03-Q2", "criterion_id": "C03-Q2",
                       "status": "MATCH", "reason": "layanan publik",
                       "citations": [{"evidence_id": "TOR1", "quote": "Risiko keterlambatan"}],
                       "confidence": 0.85},
        }
        result, model = self._run(responses)
        self.assertEqual(result.recommended_category, 1)
        cat1_qids = {r.query_id for r in result.question_results if r.query_id in ["C01-Q2", "C02-Q2", "C03-Q2"]}
        self.assertEqual(cat1_qids, {"C01-Q2", "C02-Q2", "C03-Q2"})


if __name__ == "__main__":
    unittest.main()
