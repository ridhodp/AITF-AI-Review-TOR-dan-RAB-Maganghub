import unittest
from types import SimpleNamespace

from src import tor_extract as tx


def table(rows):
    cells = [[(x, y, x + 1, y + 1) if value is not None else None for x, value in enumerate(row)] for y, row in enumerate(rows)]
    return SimpleNamespace(extract=lambda: rows, rows=[SimpleNamespace(cells=c) for c in cells])


class ExtractTest(unittest.TestCase):
    def test_month_range(self):
        self.assertEqual(tx.month_range([3, 4, 5, 9]), "Maret sampai Mei, September")

    def test_schedule_uses_fill_not_guess(self):
        rows = [["No", "Aktivitas", "2026"] + [None] * 11, [None, None] + [str(n) for n in range(1, 13)],
                ["1", "Serah terima"] + [""] * 12, ["2", "Tanpa warna"] + [""] * 12]
        rect = lambda x, y: {"x0": x, "x1": x + 1, "top": y, "bottom": y + 1, "non_stroking_color": (1, .75, 0)}
        fills = [rect(2 + i, 1) for i in range(12)]  # warna header
        for rect_item in fills:
            rect_item["non_stroking_color"] = (.7, .8, .9)
        fills += [rect(4, 2), rect(5, 2), rect(6, 2)]  # Maret sampai Mei
        lines = tx.schedule_rows(table(rows), fills)
        self.assertEqual(lines, ["Jadwal pelaksanaan 2026.", "Serah terima: Maret sampai Mei.", "Tanpa warna: jadwal tidak terbaca."])

    def test_non_schedule_table_ignored(self):
        self.assertIsNone(tx.schedule_rows(table([["Kegiatan", "Manfaat"], ["a", "b"]]), []))

    def test_table_row_continuation_merged(self):
        header, body = tx.table_rows([["No", "Risiko"], ["1", "Pengadaan"], ["", "terlambat"]])
        self.assertEqual(tx.row_sentence(header, body[0]), "No: 1; Risiko: Pengadaan terlambat.")

    def test_clean_removes_overlapping_masks(self):
        self.assertEqual(tx.clean("awal [MASKE D DATA] akhir"), "awal akhir")
        self.assertEqual(tx.clean("[MAS KED PIC]"), "[MASKED PIC]")


if __name__ == "__main__":
    unittest.main()
