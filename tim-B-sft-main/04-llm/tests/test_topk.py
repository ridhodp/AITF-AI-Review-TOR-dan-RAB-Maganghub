import json
import tempfile
import unittest
from pathlib import Path

from src.config import LLMConfig
from src.demo_model import DummyModel, RecordingModel
from src.schemas import CriterionSpec
from src.screening import _build_input, run_screening1, run_screening2
from src.topk import (
    S2_CATEGORY_GROUPS, TopKDatabaseAdapter, TopKFileRetrievalAdapter, load_topk, topk_checklist,
)

TOR = {"key": "X|0", "file": "059.GK.7657.CAA.001 TOR Peralatan.json", "tor_index": 0, "judul": "Uji", "cover": [""]}

def _hits(prefix, n=3):
    return [{"peringkat": i, "skor": 0.8, "section_id": f"TOR0-0{i}", "bagian": "Bagian", "tipe": "paragraph",
             "teks": f"{prefix} {i}: kegiatan pengadaan peralatan praktik mahasiswa dilaksanakan\nsesuai jadwal tahun anggaran berjalan."}
            for i in range(1, n + 1)]

def _ref_hits(n=2):
    return [{"peringkat": i, "skor": 0.84, "bagian": "BAB II", "chunk_index": 20 + i, "halaman": [5, 6],
             "teks": f"Acuan {i}: RO wajib tercantum dalam dokumen perencanaan yang berlaku dan memuat mitigasi risiko."}
            for i in range(1, n + 1)]

class TopKAdapterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        tor_s1 = [{"query_id": q, "query": "q", "tor": TOR, "top_k": _hits("TOR " + q)}
                  for q in ("GEN-II.A.1", "GEN-II.B.1", "GEN-II.B.2")]
        tor_s2 = [{"query_id": f"KAT-K{i}", "query": f"Pertanyaan K{i}?", "query_tor": f"Pertanyaan K{i}? Contoh: x.",
                   "tor": TOR, "top_k": _hits(f"TOR K{i}")} for i in range(1, 5)]
        ref_s1 = [{"query_id": q, "query": "q", "dokumen": "draft kepmen v3", "top_k": _ref_hits()}
                  for q in ("GEN-II.A.1", "GEN-II.B.1", "GEN-II.B.2")]
        (d / "tor_s1_substansi.json").write_text(json.dumps(tor_s1))
        (d / "tor_s2_kategori.json").write_text(json.dumps(tor_s2))
        (d / "acuan_s1_substansi_docling_kepmen.json").write_text(json.dumps(ref_s1))
        self.bundle = load_topk(d)
        xlsx = [CriterionSpec("II.A.1", "Selaras PN?", "r", ["TOR", "REFERENCE"]),
                CriterionSpec("II.C.1", "5W1H?", "r", ["TOR"]),
                CriterionSpec("II.C.2", "Risiko?", "r", ["TOR", "REFERENCE"]),
                CriterionSpec("IV.A.1", "RAB?", "r", ["TOR", "RAB"])]
        self.s1, self.s2 = topk_checklist(self.bundle, xlsx)
        self.retrieval = TopKFileRetrievalAdapter(self.bundle, self.s1, self.s2)
        self.database = TopKDatabaseAdapter(self.s1, self.s2)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mapping_and_channels(self):
        self.assertEqual([c.criterion_id for c in self.s1], ["II.A.1", "II.C.1", "II.C.2"])
        self.assertEqual([c.criterion_id for c in self.s2], ["KAT-K1", "KAT-K2", "KAT-K3", "KAT-K4"])
        self.assertIn("Contoh", self.s2[0].rubric)
        inp = _build_input("REV", self.s1[0], self.retrieval, self.database)
        self.assertEqual([e.evidence_id for e in inp.tor], ["TOR1", "TOR2", "TOR3"])
        self.assertTrue(inp.tor[0].text.startswith("TOR GEN-II.A.1"))
        self.assertEqual(inp.reference[0].authority, "draft")
        self.assertEqual(inp.reference[0].page_numbers, [5, 6])
        inp2 = _build_input("REV", self.s2[0], self.retrieval, self.database)
        self.assertTrue(inp2.tor[0].text.startswith("TOR K1"))
        self.assertEqual(inp2.reference, [])

    def test_pipeline_runs_with_dummy(self):
        config = LLMConfig()
        config.screening1_criteria = [c.criterion_id for c in self.s1]
        config.category_groups = dict(S2_CATEGORY_GROUPS)
        model = RecordingModel(DummyModel(), DummyModel.name)
        s1 = run_screening1(self.bundle.review_id, self.retrieval, self.database, model, config)
        self.assertEqual([r.status for r in s1], ["PASS", "PASS", "PASS"])
        s2 = run_screening2(self.bundle.review_id, self.retrieval, self.database, model, config)
        self.assertEqual(s2.recommended_category, 1)
        self.assertEqual(s2.question_results[0].technical_status, "")

class TrimQuotesTest(unittest.TestCase):
    def test_long_quote_trimmed_to_prefix(self):
        from src.screening import trim_quotes
        long = " ".join(f"w{i}" for i in range(60))
        out = json.loads(trim_quotes(json.dumps({"quotes": [{"evidence_id": "TOR1", "quote": long}]})))
        self.assertEqual(len(out["quotes"][0]["quote"].split()), 40)
        self.assertTrue(long.startswith(out["quotes"][0]["quote"]))
        self.assertTrue(out["quotes"][0]["trimmed"])

    def test_short_and_invalid_untouched(self):
        from src.screening import trim_quotes
        raw = '{"citations": [{"evidence_id": "TOR1", "quote": "pendek saja"}]}'
        self.assertEqual(trim_quotes(raw), raw)
        self.assertEqual(trim_quotes("bukan json"), "bukan json")

if __name__ == "__main__":
    unittest.main()
