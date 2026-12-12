"""Urutan kode item checklist (app.services.checklist_order)."""
import pytest

from app.services.checklist_order import code_key, sort_by_code


def test_codes_sort_by_roman_section_then_letter_then_number():
    codes = ["IV.A.1", "II.A.1", "I.M.10", "III.L.1", "I.M.2", "I.A.1", "II.B.2", "I.T.1", "IV.D.1", "II.B.1"]

    assert sorted(codes, key=code_key) == [
        "I.A.1", "I.M.2", "I.M.10", "I.T.1", "II.A.1", "II.B.1", "II.B.2", "III.L.1", "IV.A.1", "IV.D.1",
    ]


@pytest.mark.parametrize("smaller, larger", [
    ("I.M.1", "II.A.1"),   # titik tidak boleh diabaikan: I.M.1 tetap di bagian I
    ("III.Z.9", "IV.A.1"),
    ("IV.D.1", "IX.A.1"),
    ("I.I.1", "I.J.1"),    # huruf kedua bukan angka Romawi
    ("I.H.1", "I.I.1"),
    ("IV.A.1", "V.A.1"),   # IV = 4, bukan 6
    ("V.A.1", "IX.A.1"),   # menurut nilai Romawi, bukan abjad ("IX" < "V" secara abjad)
    ("IX.A.1", "X.A.1"),
    (" ii.b.1 ", "II.B.2"),  # spasi dan huruf kecil diabaikan
    ("IV.A.1", "S2.1"),    # kode tanpa bagian Romawi setelah yang berbagian Romawi
    ("Z.9", ""),           # tanpa kode paling akhir
    ("Z.9", None),
])
def test_order_of_pairs(smaller, larger):
    assert code_key(smaller) < code_key(larger)


def test_sort_keeps_items_without_a_code_last_and_stable():
    items = [{"display_code": None, "n": 1}, {"display_code": "II.A.1"}, {"display_code": "", "n": 2},
             {"display_code": "I.A.1"}]

    sort_by_code(items)

    assert [item.get("display_code") for item in items] == ["I.A.1", "II.A.1", None, ""]
