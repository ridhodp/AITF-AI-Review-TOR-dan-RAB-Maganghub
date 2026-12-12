"""Item yang ditambahkan ROCAN lewat halaman Checklist benar-benar dinilai LLM Tim B dengan isian yang dipilihnya."""
import json
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.user import User, UserRole
from app.services import checklist_service
from app.services.review import references, tim_b
from app.services.review.documents import parse_tor
from app.services.review_orchestrator import Stage, stage_for_item
from tests.paths import API

TOR = parse_tor([
    {"section_title": "Latar Belakang", "context": "Layanan BMN mendukung seluruh unit kerja."},
    {"section_title": "Biaya yang Diperlukan", "context": "Biaya sebesar Rp 437.750.000 dari PNBP."},
    {"section_title": "Manajemen Risiko", "context": "Risiko: kurangnya kemampuan SDM."},
])


class LLM:
    model = "tim-b"

    def __init__(self):
        self.calls = []

    def complete(self, system, user, schema=None):
        self.calls.append(user)
        return json.dumps({"bukti": [{"id": "T1", "bagian": "Biaya yang Diperlukan", "isi": "Biaya sebesar Rp 437.750.000"}],
                           "alasan": "Biaya disebut.", "lolos": True, "saran": ""})


def test_an_item_added_on_the_checklist_page_is_judged_with_what_rocan_chose(db_session):
    rocan = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(rocan)
    db_session.commit()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: rocan
    try:
        response = TestClient(app).post(f"{API}/checklist/items", json={
            "display_code": "II.C.1", "section": "II. Kualitas program", "method": "llm_rag", "applies_to": "tor",
            "criterion": "Apakah biaya disebut dalam rupiah?", "pass_criteria": "Ada nilai rupiah.",
            "tor_sections": ["biaya"], "reference_types": ["pmk"],
        })
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
    assert response.status_code == 201, response.text

    [item] = [row for row in checklist_service.current_checklist(db_session).screening_1_items if row["display_code"] == "II.C.1"]
    assert stage_for_item(item) == Stage.SUBSTANCE_ASSESSMENT and tim_b.is_tim_b_item(item)

    searched = []

    def search(rows, categories, fiscal_year, limit):
        searched.append((rows, categories, fiscal_year))
        return [{"chunk_id": "c1", "skor": 0.9,
                 "payload": {"title": "PMK 62/2023", "headings": ["Bab II"], "page_numbers": [4], "chunk_text": "Biaya sesuai standar."}}]

    refs = references.retrieve_for_item(item, TOR, 2027, search)
    llm = LLM()
    [result] = tim_b.review_tim_b([item], TOR, None, {"ro_code": "001", "ro_name": "Layanan BMN"}, llm, {item["item_id"]: refs})

    assert searched and all(categories == ["pmk"] and year == 2027 for _, categories, year in searched)
    assert all([row["section_title"] for row in rows] == ["Biaya yang Diperlukan"] for rows, _, _ in searched)  # hanya bagian Biaya
    [prompt] = llm.calls
    assert prompt.startswith("TOR 001\nCHECKLIST II.C.1: Apakah biaya disebut dalam rupiah?\nSYARAT LOLOS: Ada nilai rupiah.\n")
    assert 's="Biaya yang Diperlukan"' in prompt and 's="Latar Belakang"' not in prompt
    assert '<e id="R1" s="PMK 62/2023" h="4">Bab II: Biaya sesuai standar.</e>' in prompt
    assert (result["status"], result["evidence"][0]["quote"]) == ("Sesuai", "Biaya sebesar Rp 437.750.000")
