import json
import tempfile
import unittest
from pathlib import Path

from src import tor_experiment as te


def hit(text):
    return {"bagian": "Bagian", "halaman": [1], "teks": text}


QUOTE = "Kontrak dilaksanakan Maret sampai November 2026 untuk pengujian eksperimen."


def make_cases(bases=("DOC1", "DOC2")):
    cases = []
    for base in bases:
        for item in te.S1_QUESTIONS + te.S2_ITEMS:
            cases.append({"review_id": base, "criterion": {"id": item, "question": f"Pertanyaan {item}?", "rubric": "r"},
                          "evidence": [{"evidence_id": "TOR1", "role": "TOR", "source": "G. Timeline", "pages": [], "text": QUOTE},
                                       {"evidence_id": "REF1", "role": "REFERENCE", "source": "s", "pages": [], "text": "Acuan."}],
                          "metadata": {"evidence_status": "OK"}})
    return cases


def make_labels(bases=("DOC1", "DOC2")):
    labels = {}
    for base in bases:
        labels.update({(base, i): "PASS" for i in te.S1_ITEMS})
        labels.update({(base, "KAT-K1"): "NOT_MATCH", (base, "KAT-K2"): "MATCH", (base, "KAT-K3"): "NOT_MATCH"})
    return labels


BUKTI = {"evidence_id": "TOR1", "bagian": "G. Timeline", "isi": "Kontrak Maret sampai November 2026"}


def s1_answer(**change):
    return json.dumps({"bukti": [dict(BUKTI)], "reasoning": "Waktu disebut.", "status": "PASS", "recommendation": "-", **change})


def fake_generate(messages):
    user = messages[1]["content"]
    if "KAT-K2" in user:
        text = json.dumps({"bukti": [dict(BUKTI)], "reasoning": "Cocok.", "status": "MATCH", "recommendation": "-"})
    elif "KAT-" in user:
        text = json.dumps({"bukti": [], "reasoning": "Tidak.", "status": "NOT_MATCH", "recommendation": "-"})
    else:
        text = s1_answer()
    return {"text": text, "input_tokens": len(user) // 4, "output_tokens": 20, "peak_vram_mb": 1000}


class TorExperimentTest(unittest.TestCase):
    def test_full_experiment_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp) / "results.jsonl"
            cases = make_cases()
            te.run_experiment(fake_generate, cases, results, progress=lambda _: None)
            self.assertEqual(len(results.read_text().splitlines()), 22)
            te.run_experiment(fake_generate, cases, results, progress=lambda _: None)
            self.assertEqual(len(results.read_text().splitlines()), 22)
            summary = te.evaluate(results, make_labels())
            self.assertEqual(summary["screening1"]["accuracy"], 1.0)
            self.assertEqual(summary["screening2"]["macro_f1"], 1.0)
            self.assertEqual(summary["category"]["accuracy"], 1.0)
            self.assertEqual(summary["operational"]["first_pass_rate"], 1.0)
            self.assertEqual(len(te.metric_rows(summary)), 1)

    def test_missing_evidence_skips_model(self):
        def never(_):
            raise AssertionError("model tidak boleh dipanggil")
        case = make_cases(("DOC1",))[0]
        case["metadata"]["evidence_status"] = "EVIDENCE_NOT_RETRIEVED"
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp) / "results.jsonl"
            te.run_experiment(never, [case], results, progress=lambda _: None)
            row = json.loads(results.read_text())
            te.evaluate(results, {})
        self.assertEqual(row["technical_status"], "EVIDENCE_NOT_RETRIEVED")
        self.assertIsNone(row["status"])

    def test_human_review_compares_model_and_silver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            results = root / "results.jsonl"
            cases = make_cases(("DOC1",))
            te.run_experiment(fake_generate, cases, results, progress=lambda _: None)
            self.assertEqual(len(te.review_cases(results, cases)), 11)
            self.assertNotIn("silver", te.review_cases(results, cases)[0])
            path = root / "human_review.jsonl"
            base = {"review_id": "DOC1", "item": "GEN-II.A.1", "evidence_sufficient": "TIDAK", "citations_ok": "TIDAK"}
            te.save_review(path, {**base, "human_status": "PASS"})
            te.save_review(path, {**base, "human_status": "NOT_PASS", "note": "koreksi"})
            te.save_review(path, {**base, "item": "GEN-II.B.2", "human_status": "TIDAK_BISA_DINILAI"})
            reviews = te.load_reviews(path)
            self.assertEqual(reviews[("DOC1", "GEN-II.A.1")]["human_status"], "NOT_PASS")
            report = te.review_summary(results, reviews, make_labels(("DOC1",)))
            self.assertEqual(report["reviewed"], 2)
            self.assertEqual(report["cannot_assess"], 1)
            self.assertEqual(report["human_vs_model"]["S1"], {"n": 1, "agree": 0, "rate": 0.0})
            self.assertEqual(report["human_vs_silver"]["S1"]["agree"], 0)
            self.assertEqual(report["disagreements"][0]["note"], "koreksi")

    def test_footer_removed(self):
        footer = ('Catatan : - UU ITE No 11 Tahun 2008 Pasal 5 ayat 1 "Informasi Elektronik dan/atau Dokumen Elektronik '
                  'dan/atau hasil cetaknya merupakan alat bukti hukum yang sah." - Dokumen ini telah ditandatangani '
                  'secara elektronik menggunakan sertifikat elektronik yang diterbitkan BSrE [MASKED DATA]')
        self.assertEqual(te.clean_evidence_text("G. Manajemen Resiko " + footer + " Risiko A"), "G. Manajemen Resiko Risiko A")
        self.assertEqual(te.clean_evidence_text(footer), "")

    def test_retry_names_rejected_bukti_and_keeps_prompt_short(self):
        seen = []

        def bad_then_good(messages):
            seen.append(messages)
            isi = "Kontrak Januari 2027" if len(seen) == 1 else BUKTI["isi"]
            return {"text": s1_answer(bukti=[{**BUKTI, "isi": isi}]), "input_tokens": 1, "output_tokens": 1, "peak_vram_mb": 1}

        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "G. Timeline", "text": QUOTE}]
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        row = te.run_one(bad_then_good, "D", "GEN-II.B.1-WHEN", messages, evidence)
        self.assertEqual(row["technical_status"], "OK")
        self.assertFalse(row["first_pass"])
        self.assertEqual([m["role"] for m in seen[1]], ["system", "user"])
        self.assertIn("Kontrak Januari 2027", seen[1][1]["content"])

    def test_retry_cannot_change_status(self):
        answers = iter([s1_answer(bukti=[{**BUKTI, "isi": "Kontrak Januari"}]),
                        s1_answer(status="NOT_PASS", recommendation="Tambah jadwal.")])

        def flip(_):
            return {"text": next(answers), "input_tokens": 1, "output_tokens": 1, "peak_vram_mb": 1}

        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "G. Timeline", "text": QUOTE}]
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        row = te.run_one(flip, "D", "GEN-II.B.2", messages, evidence)
        self.assertEqual(row["technical_status"], "VERIFICATION_FAILED")
        self.assertIsNone(row["status"])
        self.assertIn("STATUS_CHANGED", row["attempts"][1]["errors"])

    def test_long_bukti_is_only_counted(self):
        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "G. Timeline", "text": QUOTE}]
        parsed = json.loads(s1_answer(bukti=[{**BUKTI, "isi": " ".join(["kata"] * 41)}]))
        self.assertEqual(te.verify("GEN-II.B.2", parsed, evidence), [])
        self.assertEqual(te.long_bukti_count(parsed), 1)

    def test_bukti_is_paraphrase_but_facts_must_exist(self):
        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "G. Timeline", "text": "Biaya Rp 4.340.402.000 pada bulan Mei 202 6"}]
        ok = {"bukti": [{"evidence_id": "TOR1", "bagian": "Timeline", "isi": "Anggaran 4.340.402.000 dipakai mulai Mei 2026"}],
              "reasoning": "x", "status": "PASS", "recommendation": "-"}
        self.assertEqual(te.verify("GEN-II.B.1-WHEN", ok, evidence), [])
        bad = json.loads(json.dumps(ok))
        bad["bukti"][0]["isi"] = "Anggaran dipakai mulai Juni 2026"
        self.assertIn("FACT_NOT_IN_EVIDENCE", te.verify("GEN-II.B.1-WHEN", bad, evidence))
        bad["bukti"][0].update(isi="Anggaran", bagian="Manajemen Risiko")
        self.assertIn("BAGIAN_MISMATCH", te.verify("GEN-II.B.1-WHEN", bad, evidence))

    def test_s2_bukti_must_be_tor(self):
        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "s", "text": QUOTE}, {"evidence_id": "REF1", "role": "REFERENCE", "source": "Kepmen", "text": "b"}]
        parsed = {"bukti": [{"evidence_id": "REF1", "bagian": "Kepmen", "isi": "definisi"}], "reasoning": "x", "status": "MATCH", "recommendation": "-"}
        self.assertEqual(te.verify("KAT-K1", parsed, evidence), ["MATCH_WITHOUT_BUKTI", "WRONG_ROLE"])

    def test_b1_aspects_reduce_to_one_output(self):
        def row(item, status):
            return {"review_id": "D", "item": item, "screening": "S1", "status": status, "raw_status": status or "PASS"}
        rows = [row(i, "PASS") for i in te.B1_QUESTIONS]
        self.assertEqual(te.final_rows(rows)[0]["status"], "PASS")
        rows[3]["status"] = rows[3]["raw_status"] = "NOT_PASS"
        self.assertEqual(te.final_rows(rows)[0]["status"], "NOT_PASS")
        rows[3] = row(te.B1_QUESTIONS[3], None)
        final = te.final_rows(rows)[0]
        self.assertIsNone(final["status"])
        self.assertEqual(final["raw_status"], "PASS")
        self.assertEqual(final["failed_aspects"], [te.B1_QUESTIONS[3]])

    def test_negative_answers_need_recommendation_not_bukti(self):
        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "s", "text": QUOTE}]
        s2 = {"bukti": [], "reasoning": "x", "status": "NOT_MATCH", "recommendation": "-"}
        self.assertEqual(te.verify("KAT-K1", s2, evidence), [])
        s1 = {"bukti": [], "reasoning": "x", "status": "NOT_PASS", "recommendation": "-"}
        self.assertEqual(te.verify("GEN-II.B.1-WHEN", s1, evidence), ["MISSING_RECOMMENDATION"])
        s1["recommendation"] = "Tambahkan jadwal bulanan."
        self.assertEqual(te.verify("GEN-II.B.1-WHEN", s1, evidence), [])

    def test_repair_fixes_id_from_bagian_old_reason_key_and_string_bukti(self):
        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "A", "text": "lain"},
                    {"evidence_id": "TOR2", "role": "TOR", "source": "G. Timeline", "text": QUOTE}]
        parsed = {"reason": "x", "bukti": [json.dumps({"evidence_id": "TOR9", "bagian": "G. Timeline", "isi": "Kontrak"})]}
        self.assertEqual(te.repair_answer(parsed, evidence), 3)
        self.assertEqual((parsed["bukti"][0]["evidence_id"], parsed["reasoning"]), ("TOR2", "x"))

    def test_prompt_mentions_reference_rule_only_with_reference(self):
        tor = {"evidence_id": "TOR1", "role": "TOR", "source": "s", "text": "t"}
        ref = {"evidence_id": "REF1", "role": "REFERENCE", "source": "s", "text": "r"}
        self.assertNotIn("Evidence REF adalah acuan", te.build_messages("D", "GEN-II.B.1-WHO", "q", [tor])[0]["content"])
        self.assertIn("Evidence REF adalah acuan", te.build_messages("D", "GEN-II.A.1", "q", [tor, ref])[0]["content"])

    def test_tidy_sets_pass_recommendation(self):
        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "G. Timeline", "text": QUOTE}]
        parsed = {"bukti": [dict(BUKTI)], "reasoning": "x", "status": "PASS", "recommendation": "saran"}
        te.repair_answer(parsed, evidence)
        self.assertEqual(parsed["recommendation"], "-")

    def test_retry_note_for_missing_status_is_specific(self):
        note = te.rejection_note("KAT-K1", {"reasoning": "x"}, ["INVALID_STATUS"], [])
        self.assertIn("MATCH atau NOT_MATCH", note)

    def test_input_too_long_not_retried(self):
        calls = []

        def too_long(_):
            calls.append(1)
            raise te.InputTooLong(8000, 7000)

        row = te.run_one(too_long, "D", "GEN-II.B.1", [], [])
        self.assertEqual(len(calls), 1)
        self.assertEqual(row["technical_status"], "INPUT_TOO_LONG")
        self.assertEqual(row["input_tokens"], 8000)

    def test_rejects_unknown_evidence_id(self):
        evidence = [{"evidence_id": "TOR1", "role": "TOR", "source": "G. Timeline", "text": QUOTE}]
        parsed = json.loads(s1_answer(bukti=[{**BUKTI, "evidence_id": "TOR7"}]))
        self.assertEqual(te.verify("GEN-II.B.2", parsed, evidence), ["PASS_WITHOUT_BUKTI", "UNKNOWN_EVIDENCE_ID"])

    def test_oom_recorded_without_retry(self):
        calls = []

        def oom(_):
            calls.append(1)
            raise RuntimeError("CUDA out of memory")

        row = te.run_one(oom, "D", "GEN-II.B.1", [], [])
        self.assertEqual(len(calls), 1)
        self.assertTrue(row["oom"])
        self.assertEqual(row["technical_status"], "MODEL_ERROR")
        self.assertIsNone(row["status"])

    def test_failure_counts_as_wrong(self):
        rows = [{"review_id": "D", "item": "GEN-II.B.1", "status": None}]
        result = te.classification(rows, {("D", "GEN-II.B.1"): "PASS"}, te.CLASSES["S1"])
        self.assertEqual(result["accuracy"], 0.0)
        self.assertEqual(result["confusion_matrix"]["PASS"]["FAILED"], 1)

    def test_category_rules(self):
        self.assertEqual(te._category(["NOT_MATCH", "MATCH", None]), 2)
        self.assertEqual(te._category(["NOT_MATCH"] * 3), 4)
        self.assertIsNone(te._category(["NOT_MATCH", None, "MATCH"]))


if __name__ == "__main__":
    unittest.main()
