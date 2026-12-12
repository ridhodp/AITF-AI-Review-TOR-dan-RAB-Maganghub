import unittest

from src.schemas import EvidenceItem, CriterionSpec, ReviewContext, LLMInput
from src.prompts import (
    build_screening1_prompt, build_screening2_prompt,
    SCREENING1_SYSTEM, SCREENING2_SYSTEM,
)


def _ev(eid, role="TOR"):
    return EvidenceItem(
        evidence_id=eid, chunk_id=f"c-{eid}", document_id="DOC-1",
        document_version_id="DOC-1-v1", rank=1, score=0.9,
        text="Risiko keterlambatan ditangani melalui pemeriksaan berkala.",
        source_file="tor.pdf", page_numbers=[5], headings=["Manajemen Risiko"],
        role=role, authority="final", applicability="confirmed",
    )


def _inp():
    return LLMInput(
        review=ReviewContext(review_id="REV-001"),
        criterion=CriterionSpec("II.C.2", "Apakah ada risiko?", "Terdapat risiko dan mitigasi.", ["TOR"]),
        tor=[_ev("TOR1")],
        reference=[_ev("REF1", "REFERENCE")],
        allowed_evidence_ids=["TOR1", "REF1"],
    )


class Screening1PromptTest(unittest.TestCase):
    def test_contains_criterion_and_rubric(self):
        sys, usr = build_screening1_prompt(_inp())
        self.assertIn("II.C.2", usr)
        self.assertIn("Apakah ada risiko?", usr)
        self.assertIn("Terdapat risiko dan mitigasi.", usr)

    def test_contains_evidence_ids(self):
        _, usr = build_screening1_prompt(_inp())
        self.assertIn("TOR1", usr)
        self.assertIn("REF1", usr)

    def test_contains_json_instruction(self):
        _, usr = build_screening1_prompt(_inp())
        self.assertIn("BUKAN array", usr)
        self.assertIn("confidence", usr)

    def test_contains_evidence_metadata(self):
        _, usr = build_screening1_prompt(_inp())
        self.assertIn("tor.pdf", usr)
        self.assertIn("hal. 5", usr)
        self.assertIn("Manajemen Risiko", usr)
        self.assertIn("authority=final", usr)

    def test_system_prompt_is_screening1(self):
        sys, _ = build_screening1_prompt(_inp())
        self.assertEqual(sys, SCREENING1_SYSTEM)
        self.assertIn("PASS", sys)
        self.assertIn("NOT_PASS", sys)

    def test_empty_evidence_no_crash(self):
        inp = _inp()
        inp.tor, inp.reference = [], []
        sys, usr = build_screening1_prompt(inp)
        self.assertIn("II.C.2", usr)


class Screening2PromptTest(unittest.TestCase):
    def test_contains_query_id_and_schema(self):
        sys, usr = build_screening2_prompt(_inp(), "C01-Q2")
        self.assertIn("C01-Q2", usr)
        self.assertIn("MATCH", usr)
        self.assertIn("NO_MATCH", usr)

    def test_system_differs_from_s1(self):
        sys2, _ = build_screening2_prompt(_inp(), "C01-Q2")
        self.assertEqual(sys2, SCREENING2_SYSTEM)
        self.assertNotEqual(SCREENING1_SYSTEM, SCREENING2_SYSTEM)

    def test_contains_evidence(self):
        _, usr = build_screening2_prompt(_inp(), "C01-Q2")
        self.assertIn("TOR1", usr)
        self.assertIn("Risiko keterlambatan", usr)


if __name__ == "__main__":
    unittest.main()
