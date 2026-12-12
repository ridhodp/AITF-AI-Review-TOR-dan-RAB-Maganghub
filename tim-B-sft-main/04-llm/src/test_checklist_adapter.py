"""Tes adapter retrieval -> input LLM dengan data buatan. Jalankan: python test_checklist_adapter.py"""
import json, os, tempfile, unittest
import checklist_adapter as A
import ablation_core as C


def q(qid, judul, texts, acuan=()):
    return {"query_id": qid, "query": judul, "section": {"judul": judul},
            "chunk_tor": [{"id": f"2000#{i}", "ukuran": 2000, "text": t, "top_k": list(acuan)} for i, t in enumerate(texts, 1)]}


def ac(i, dok, skor, hal, n=400):
    return {"id": f"a{i}", "dokumen": dok, "bagian": f"Bab {i}", "halaman": hal, "pasal": None, "skor": skor, "text": "kata " * n}


def write(root, tor, run, butir, hasil):
    d = os.path.join(root, tor, run); os.makedirs(d, exist_ok=True)
    json.dump({"tor": tor, "checklist": {"id": butir}, "pengaturan": {}, "hasil_per_chunk_tor": hasil},
              open(os.path.join(d, f"{tor}_checklist_{butir}.json"), "w"))


class T(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        acuan = [ac(1, "Renstra", 0.9, 5), ac(2, "Renstra", 0.8, [6, 7]), ac(3, "PKPN", 0.7, 12), ac(4, "Renstra", 0.6, 8)]
        tor = "059.GB.4495.SCA.099 TOR Uji"
        write(self.root, tor, "screening1_20261120-2200", "II.B.1", [q("II.B.1-WHAT", "Lama", ["lama"])])
        write(self.root, tor, "screening1_20261120-2300", "II.A.1", [q("II.A.1-klasifikasi", "2. Gambaran Umum", ["gu satu", "gu dua"], acuan)])
        write(self.root, tor, "screening1_20261120-2300", "II.B.1", [q("II.B.1-WHY", "2. Gambaran Umum", ["gu satu"]), q("II.B.1-HOW", "Metode", ["metode"])])
        write(self.root, tor, "screening1_20261120-2300", "II.B.2", [])
        write(self.root, tor, "screening2_20261120-2310", "K1", [q("K1-DASAR_HUKUM", "1. Dasar Hukum", ["dh"]), q("K1-LATAR_BELAKANG", "C. Ruang Lingkup", ["rl"])])
        write(self.root, "trash-x", "screening1_20261120-2359", "II.B.1", [])
        self.x = A.load_retrieval(A.latest_runs(self.root)[tor])

    def test_run_terbaru_dan_kode(self):
        self.assertEqual(self.x["tor"], "059.GB.4495.SCA.099")
        self.assertNotIn("lama", [c["text"] for q in self.x["items"].values() for c in q["chunk_tor"]])

    def test_unsur_hilang(self):
        it = self.x["items"]
        self.assertEqual(it["GEN-II.B.1-WHAT"]["status"], "DARI_GEN-II.B.1-WHY")
        self.assertEqual(it["GEN-II.B.1-WHERE"]["status"], "DARI_GEN-II.B.1-HOW")
        self.assertEqual(it["GEN-II.B.1-WHO"]["status"], "TIDAK_DITEMUKAN")
        self.assertEqual(it["GEN-II.B.2"]["chunk_tor"], [])
        self.assertIn("II.B.2: file tanpa hasil", self.x["catatan"])

    def test_acuan_dan_halaman(self):
        a = self.x["items"]["GEN-II.A.1"]["acuan"]
        self.assertLessEqual(sum(len(z["text"]) // 4 for z in a), 1200 + 500)
        self.assertEqual([z["dokumen"] for z in a[:2]], ["Renstra", "PKPN"])  # bergiliran antardokumen
        self.assertEqual((A.halaman([6, 7]), A.halaman(5), A.halaman(None)), ("6-7", "5", ""))
        tor, ref = C.evidence_of(self.x["items"]["GEN-II.A.1"])
        self.assertIn("Halaman: 5", ref[0]["text"])

    def test_s2_gabung_dan_k4(self):
        it = self.x["items"]
        self.assertEqual(len(it["KAT-K1"]["chunk_tor"]), 2)
        self.assertEqual(it["KAT-K4"]["status"], "DARI_K1_K3")
        p = C.plan("x", it["GEN-II.B.1-WHO"], 2000)
        self.assertIn(C.TANPA_TOR, C.msgs_penilai("x", "GEN-II.B.1-WHO", p["win"][0], p["ref"])[1]["content"])


if __name__ == "__main__":
    unittest.main()
