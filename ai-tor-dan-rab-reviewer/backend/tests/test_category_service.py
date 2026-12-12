"""Aturan pengalihan rekomendasi AI ke kategori aktif berikutnya."""
import pytest

from app.services.category_service import redirect_recommendation


@pytest.mark.parametrize("recommended, active, expected", [
    ("K3", ["K1", "K2", "K3", "K4"], "K3"),  # aktif: tidak berubah
    ("K3", ["K1", "K2", "K4"], "K4"),        # K3 nonaktif → K4
    ("K1", ["K2", "K3", "K4"], "K2"),        # K1 nonaktif → K2
    ("K2", ["K1", "K4"], "K4"),              # K2 dan K3 nonaktif → K4
    ("K1", [], "K4"),                        # K4 selalu aktif sebagai cadangan
    ("K4", [], "K4"),
    ("K2", ["K1", "K3", "K4"], "K3"),        # tidak pernah turun ke kategori di atasnya
])
def test_an_inactive_recommendation_moves_to_the_next_active_category(recommended, active, expected):
    assert redirect_recommendation(recommended, active) == expected


@pytest.mark.parametrize("recommended", [None, "K9", ""])
def test_missing_or_unknown_recommendations_are_left_as_they_are(recommended):
    assert redirect_recommendation(recommended, ["K4"]) == recommended
