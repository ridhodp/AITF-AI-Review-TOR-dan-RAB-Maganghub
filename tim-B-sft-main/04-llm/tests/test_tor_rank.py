import unittest

from src import tor_rank as tr


def chunk(title, text):
    return {"bagian": title, "halaman": [1], "teks": text}


class RankTest(unittest.TestCase):
    def test_always_top_k_even_with_zero_score(self):
        chunks = [chunk(f"S{i}", f"isi {i}") for i in range(7)]
        result = tr.rank_chunks(chunks, "kata lain sama sekali", k=5)
        self.assertEqual(len(result), 5)
        self.assertEqual(result[0]["skor"], 0)

    def test_fewer_chunks_than_k(self):
        self.assertEqual(len(tr.rank_chunks([chunk("A", "isi")], "isi", k=5)), 1)

    def test_section_bonus_lifts_expected_section(self):
        chunks = [chunk("J. Manajemen Risiko", "tabel"), chunk("Lain", "tabel")]
        self.assertEqual(tr.rank_chunks(chunks, "zzz", ["manajemen ris"], k=1)[0]["bagian"], "J. Manajemen Risiko")

    def test_chunking_keeps_lines_intact(self):
        line = " ".join(["kata"] * 80)
        chunks = tr.chunk_section({"bagian": "A", "halaman": [1], "teks": f"A\n{line}\n{line}"})
        self.assertEqual([c["teks"] for c in chunks], [line, line])


if __name__ == "__main__":
    unittest.main()
