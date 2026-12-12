import json
import tempfile
import unittest
from pathlib import Path

from src import retrieval_adapter as ra

FOOTER = ('Catatan :\n- UU ITE No 11 Tahun 2008 Pasal 5 ayat 1\n"Informasi Elektronik dan/atau Dokumen Elektronik dan/atau '
          'hasil cetaknya merupakan alat bukti hukum yang sah."\n- Dokumen ini telah ditandatangani secara elektronik '
          'menggunakan sertifikat elektronik yang diterbitkan iOTENTIK/BSrE')


def hit(text, score):
    return {"skor": score, "dokumen": "Renstra", "text": text}


def result(query_id, title, text, hits=()):
    return {"query_id": query_id, "query": "q", "section": {"judul": title},
            "chunk_tor": [{"text": text, "top_k": list(hits)}]}


def write(root, name, results):
    Path(root, name).write_text(json.dumps({"tor": "059.X.1 TOR.json", "hasil_per_chunk_tor": results}))


class AdapterTest(unittest.TestCase):
    def run_case(self, results, sections=None):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, "a.json", results)
            return ra.adapt(tmp, sections)

    def case(self, output, question):
        return next(c for c in output["cases"] if c["criterion"]["id"] == question)

    def test_wrong_section_without_table_is_not_a_finding(self):
        output = self.run_case([result("II.B.2-RISIKO", "1. Dasar Hukum", "Isi hukum.")])
        case = self.case(output, "GEN-II.B.2")
        self.assertEqual(case["metadata"]["evidence_status"], "EVIDENCE_NOT_RETRIEVED")
        self.assertEqual(case["evidence"], [])

    def test_table_section_recovered_with_fragments(self):
        sections = [{"bagian": "J. Manajemen Risiko", "halaman": [6], "teks": "No Risiko"},
                    {"bagian": "1. Menyusun timeline", "halaman": [6], "teks": "Mitigasi"},
                    {"bagian": "K. Lain", "halaman": [7], "teks": "Bukan"}]
        output = self.run_case([result("II.B.2-RISIKO", "1. Dasar Hukum", "Isi hukum.")], sections)
        case = self.case(output, "GEN-II.B.2")
        self.assertEqual(case["metadata"]["evidence_status"], "PARTIAL")
        self.assertEqual(case["evidence"][0]["text"], "No Risiko\nMitigasi")
        self.assertEqual(case["evidence"][0]["provenance"], "TOR_SECTION_FALLBACK")

    def test_references_deduplicated_and_thresholded(self):
        hits = [hit("Sama", .2), hit("Sama", .2), hit("Rendah", .01)]
        output = self.run_case([result("II.A.1-klasifikasi", "1. Dasar Hukum", "Teks.", hits)])
        references = [e for e in self.case(output, "GEN-II.A.1")["evidence"] if e["role"] == "REFERENCE"]
        self.assertEqual([r["text"] for r in references], ["Sama"])

    def test_b1_ignores_retrieved_references(self):
        output = self.run_case([result("II.B.1-WHO", "B. Penerima Manfaat", "Pegawai.", [hit("Honorarium", .9)])])
        case = self.case(output, "GEN-II.B.1-WHO")
        self.assertEqual([e["role"] for e in case["evidence"]], ["TOR"])
        self.assertEqual(case["metadata"]["evidence_status"], "OK")

    def test_footer_removed_duplicate_chunk_merged(self):
        output = self.run_case([result("II.B.1-WHY", "2. Gambaran Umum", "Alasan. " + FOOTER),
                                result("II.B.1-WHY", "2. Gambaran Umum", "Alasan. " + FOOTER)])
        evidence = self.case(output, "GEN-II.B.1-WHY")["evidence"]
        self.assertEqual([e["text"] for e in evidence], ["Alasan."])

    def test_missing_question_and_bad_file_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "rusak.json").write_text("{")
            write(tmp, "a.json", [result("II.B.1-WHO", "B. Penerima Manfaat", "Pegawai."), result("III.X", "A", "B")])
            output = ra.adapt(tmp)
        self.assertEqual({i["code"] for i in output["file_issues"]}, {"INVALID_FILE", "UNKNOWN_QUERY"})
        how = self.case(output, "GEN-II.B.1-HOW")
        self.assertEqual(how["metadata"]["evidence_status"], "EVIDENCE_NOT_RETRIEVED")
        self.assertIn("QUESTION_NOT_IN_RETRIEVAL", [i["code"] for i in how["metadata"]["issues"]])

    def test_curated_input_keeps_selected_section_and_s2(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "k.json").write_text(json.dumps({
                "tor": "059.X.1 TOR.json", "pengaturan": {"pencarian": {"mode": "llm_curated"}},
                "hasil_per_chunk_tor": [result("KAT-K1", "Sampul", "RO wajib.", [hit("Definisi", .9)])]}))
            Path(tmp, "w.json").write_text(json.dumps({
                "tor": "059.X.1 TOR.json", "pengaturan": {"pencarian": {"mode": "llm_curated"}},
                "hasil_per_chunk_tor": [result("II.B.1-WHAT", "C. Ruang Lingkup", "Isi.")]}))
            output = ra.adapt(tmp)
        k1 = self.case(output, "KAT-K1")
        self.assertEqual([e["role"] for e in k1["evidence"]], ["TOR", "REFERENCE"])
        self.assertEqual(k1["criterion"]["question"], "q")
        self.assertEqual(self.case(output, "GEN-II.B.1-WHAT")["evidence"][0]["text"], "Isi.")

    def test_two_documents_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, "a.json", [])
            Path(tmp, "b.json").write_text(json.dumps({"tor": "lain", "hasil_per_chunk_tor": []}))
            with self.assertRaises(ValueError):
                ra.adapt(tmp)


if __name__ == "__main__":
    unittest.main()
