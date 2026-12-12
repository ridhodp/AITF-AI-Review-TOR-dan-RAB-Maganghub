import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "dummy_retrieval.jsonl"


class PipelineTest(unittest.TestCase):
    def test_dummy_cases_produce_expected_verified_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "results.jsonl"
            run = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "src.run",
                    "--input",
                    str(DATA),
                    "--output",
                    str(output),
                ],
                cwd=ROOT,
                text=True,
                capture_output=True,
            )

            self.assertEqual(run.returncode, 0, run.stderr)
            rows = [json.loads(line) for line in output.read_text().splitlines()]
            self.assertEqual(
                [row["evaluation"]["status"] for row in rows],
                ["PASS", "NOT_PASS", "INSUFFICIENT_EVIDENCE"],
            )
            self.assertTrue(all(row["verification"]["valid"] for row in rows))

    def test_verifier_rejects_unknown_evidence_id(self):
        from src.verifier import verify

        case = {
            "case_id": "CASE-1",
            "criterion": {"id": "II.C.2"},
            "hits": [{"id": "ev-1", "role": "TOR"}],
        }
        evaluation = {
            "case_id": "CASE-1",
            "criterion_id": "II.C.2",
            "status": "PASS",
            "reason": "Risiko dan mitigasi tersedia.",
            "recommendation": "Pertahankan.",
            "evidence_ids": ["made-up"],
            "confidence": 0.9,
        }

        result = verify(case, evaluation)

        self.assertFalse(result["valid"])
        self.assertIn("UNKNOWN_EVIDENCE_ID", result["errors"])


if __name__ == "__main__":
    unittest.main()
