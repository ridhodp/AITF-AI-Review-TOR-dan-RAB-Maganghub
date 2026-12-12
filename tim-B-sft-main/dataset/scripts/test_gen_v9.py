import random, unittest
import gen_v9 as g

def doc(texts, row_id="V9-X0001"):
    return {"document_id": row_id, "sections": [{"bagian": b, "halaman": [1], "teks": t, "jenis": j} for b, t, j in texts]}

class SamplerTest(unittest.TestCase):
    def test_rows(self):
        rows = g.build_manifest_rows("T", 60, "default", 7, [])
        self.assertEqual(len(rows), 60)
        for r in rows:
            nnp = sum(1 for v in r["label"].values() if v in ("NOT_PASS",))
            self.assertLessEqual(nnp, 3 + (1 if r["varian"] else 0) * 3)
            self.assertIn("kategori_akhir", r["label"])
            if r["where"] in ("tersirat_unit", "dampak_nasional", "lapangan_tanpa_lokasi", "tidak_dapat_ditentukan"):
                self.assertTrue(r["skala"])
        ids = [r["document_id"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)))

class AcuanTest(unittest.TestCase):
    def test_parse(self):
        a = g.Acuan()
        self.assertEqual(len(a.pkpn), 8)
        self.assertEqual(len(a.pn), 8)
        self.assertGreater(len(a.direktif), 10)
        self.assertGreater(len(a.renstra), 50)
        self.assertIn("Kategori 1", a.kat)

class CheckTest(unittest.TestCase):
    def row(self, **kw):
        r = {"document_id": "V9-X0001", "panjang": "pendek", "pii_palsu": False, "artefak": [], "risk": "tidak_ada",
             "when": "samar", "who": "ada", "where": "lokasi_disebut", "a1": "umum_saja", "kategori": "K3_renstra",
             "jadwal": "kalimat"}
        r.update(kw)
        return r

    def mk(self, extra=""):
        body = ("kata " * 700) + " 059.AB.9123.CDE.001 " + extra
        return doc([("Sampul", "KAK", ["text"]), ("Latar Belakang", body, ["text"])])

    def test_ok(self):
        self.assertEqual(g.check_format(self.mk(), self.row()), [])

    def test_email_forbidden(self):
        self.assertTrue(g.check_format(self.mk("a@b.com"), self.row()))

    def test_forbidden_word(self):
        self.assertTrue(g.check_format(self.mk("ini skenario"), self.row()))

    def test_risk_absent(self):
        self.assertTrue(g.check_case(self.mk("ada risiko besar"), self.row()))
        self.assertEqual(g.check_case(self.mk(), self.row()), [])

    def test_when_absent(self):
        self.assertTrue(g.check_case(self.mk("bulan Maret"), self.row(when="tidak_ada")))

    def test_where_no_place(self):
        self.assertTrue(g.check_case(self.mk("di Jakarta"), self.row(where="tersirat_unit")))

    def test_kepmen(self):
        self.assertTrue(g.check_case(self.mk("Keputusan Menteri Nomor 945"), self.row()))

class SimTest(unittest.TestCase):
    def test_jaccard(self):
        a = g.shingles("satu dua tiga empat lima enam tujuh")
        self.assertAlmostEqual(g.jaccard(a, a), 1.0)
        self.assertEqual(g.jaccard(a, g.shingles("x y z q w e r t")), 0.0)

if __name__ == "__main__":
    unittest.main()
