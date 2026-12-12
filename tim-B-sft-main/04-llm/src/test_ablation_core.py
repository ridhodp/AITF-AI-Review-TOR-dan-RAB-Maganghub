"""Tes inti pipeline v4 (prompt v8.3, jendela, operator penggabung). Jalankan: python test_ablation_core.py"""
import unittest
import ablation_core as C


def ans(status, bukti=None, reasoning="r"):
    return {"bukti": bukti or [], "reasoning": reasoning, "status": status, "recommendation": "-" if status in C.POSITIF else "tambah"}


B1 = [{"evidence_id": "TOR1", "bagian": "G. Timeline", "isi": "Januari"}]
B2 = [{"evidence_id": "TOR5", "bagian": "Metode", "isi": "Maret"}]


class T(unittest.TestCase):
    def test_jendela(self):
        ev = [{"ukuran": n} for n in (1500, 800, 400, 3000)]
        self.assertEqual([len(w) for w in C.windows(ev, 2000)], [1, 2, 1])
        q = {"item": "GEN-II.B.1-WHO", "chunk_tor": [], "acuan": [], "fallback": True, "query": ""}
        self.assertEqual(C.plan("x", q, 2000)["win"], [[]])

    def test_or(self):
        out, err, tanda = C.gabung("GEN-II.B.1-WHEN", [(ans("NOT_PASS"), []), (ans("PASS", B1), []), (ans("PASS", B2), [])])
        self.assertEqual(out["status"], "PASS"); self.assertEqual(len(out["bukti"]), 2); self.assertEqual(tanda, [])

    def test_saringan(self):
        out, _, tanda = C.gabung("GEN-II.B.1-WHEN", [(ans("NOT_PASS"), []), (ans("PASS", B1), ["FACT_NOT_IN_EVIDENCE"])])
        self.assertEqual(out["status"], "NOT_PASS"); self.assertIn("jawaban positif ditolak saringan bukti", tanda)

    def test_and_k4(self):
        self.assertEqual(C.gabung("KAT-K4", [(ans("MATCH", B1), []), (ans("NOT_MATCH"), [])])[0]["status"], "NOT_MATCH")
        self.assertEqual(C.gabung("KAT-K4", [(ans("MATCH", B1), []), (ans("MATCH", B2), [])])[0]["status"], "MATCH")

    def test_tanda_ii_a1(self):
        _, _, tanda = C.gabung("GEN-II.A.1", [(ans("PASS", B1), []), (ans("NOT_PASS", reasoning="Klaim bertentangan dengan acuan"), [])])
        self.assertTrue(tanda and tanda[0].startswith("cek reviewer"))

    def test_satu_jendela_apa_adanya(self):
        a = ans("PASS", B1)
        self.assertEqual(C.gabung("GEN-II.B.2", [(a, ["X"])]), (a, ["X"], []))

    def test_prompt_v83(self):
        self.assertEqual(C.PROMPT_VERSI, "v8.3")
        self.assertIn("boleh lebih dari tiga", C.SYSTEM_S1)
        self.assertNotIn("judul bagian evidence", C.SYSTEM_S1)
        self.assertIn("Cukup satu keterkaitan", C.Q["GEN-II.A.1"][1])
        self.assertIn("masyarakat umum, tetap dihitung", C.Q["GEN-II.B.1-WHO"][1])
        m = C.msgs_penilai("x", "GEN-II.B.1-WHEN", [{"evidence_id": "TOR1", "source": "a", "jenis": "teks", "text": "t"}], [], (2, 3))
        self.assertIn("JENDELA 2 dari 3", m[1]["content"])
        self.assertNotIn("JENDELA", C.msgs_penilai("x", "GEN-II.B.1-WHEN", [], [], (1, 1))[1]["content"])

    def test_s2_satu_call(self):
        ev = [{"evidence_id": "TOR1", "role": "TOR", "source": "Gambaran Umum", "jenis": "teks", "text": "Mendukung sasaran Renstra Komdigi 2025"}]
        bk = [{"evidence_id": "TOR1", "bagian": "Gambaran Umum", "isi": "Mendukung sasaran Renstra"}]
        a = {"ciri": {"K1": {"ada": False, "bukti": [], "alasan": "-"}, "K2": {"ada": True, "bukti": [], "alasan": "x"},
                      "K3": {"ada": True, "bukti": bk, "alasan": "Renstra"}}, "reasoning": "r", "kategori": "K2"}
        err = C.verify_s2(a, ev)
        self.assertIn("K2_TANPA_BUKTI", err)
        per_k, kat, tanda = C.gabung_s2([(a, err)])
        self.assertEqual(kat, "K3"); self.assertEqual(per_k["KAT-K3"]["status"], "MATCH"); self.assertEqual(per_k["KAT-K1"]["status"], "NOT_MATCH")
        self.assertTrue(any("berbeda" in t for t in tanda))
        kosong = {"ciri": {k: {"ada": False, "bukti": [], "alasan": "-"} for k in ("K1", "K2", "K3")}, "reasoning": "r", "kategori": "K4"}
        self.assertEqual(C.gabung_s2([(kosong, [])])[1], "K4")
        self.assertEqual(C.verify_s2(None, ev), ["PARSE_FAILED"])

    def test_bagian_judul_dalam_potongan(self):
        e = {"TOR1": {"evidence_id": "TOR1", "role": "TOR", "source": "Sampul", "text": "2. Latar Belakang\nIsi"}}
        self.assertNotIn("BAGIAN_MISMATCH", C.bukti_errors("GEN-II.B.1-WHY", {"evidence_id": "TOR1", "bagian": "2. Latar Belakang", "isi": "Isi"}, e))


if __name__ == "__main__":
    unittest.main()
