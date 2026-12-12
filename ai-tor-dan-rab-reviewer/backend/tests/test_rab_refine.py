"""Perapian RAB dengan rab_llm_refine Tim A: pemanggilan model lewat klien aplikasi, hasil parser bila LLM gagal."""
import json
import threading
import time

import pytest

from app.core.config import get_settings
from app.services.ingestion_tor_rab import rab_refine, tima
from app.services.llm.client import LLMError

REFINE = tima._load().refine


def _rab(items, node="Belanja Jasa"):
    return {"parser_version": "1.23-ekstraksi", "metadata": {}, "peringatan": [],
            "struktur": [{"tipe": "akun", "kode": "522131", "uraian": node, "jumlah_tercantum": 1000, "items": items, "children": []}]}


def _item(uraian, rincian, volume, satuan="OB"):
    return {"uraian": uraian, "rincian_perhitungan": rincian, "volume": volume, "satuan": satuan, "harga_satuan": 100, "jumlah": 100 * volume}


GLUED = _item("Tenaga Ahli Hukum 1 ORG 5 BLN", "5 OB", 5)  # dua tafsiran sah: LLM memilih


class FakeClient:
    model = "qwen3-8b"

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def complete(self, system, user, schema=None):
        self.calls.append({"system": system, "user": json.loads(user), "schema": schema})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_a_clean_rab_is_left_alone_without_calling_the_model():
    rab = _rab([_item("Konsumsi rapat", "10 ORG x 3 KALI", 30, "OK")])
    client = FakeClient()

    refined = rab_refine.refine_rab(REFINE, rab, warnings := [], client)

    assert refined["struktur"] == rab["struktur"] and refined["koreksi_llm"]["dipanggil"] is False
    assert client.calls == [] and warnings == []


def test_rows_with_one_valid_reading_are_fixed_by_the_rules_of_tim_a_without_the_model():
    rab = _rab([_item("Laporan", "2 ORG 3 HR", 6, "OH")], node="Belanja Jasa Konsultan VOLUME SBU")

    refined = rab_refine.refine_rab(REFINE, rab, [], FakeClient())

    assert refined["struktur"][0]["uraian"] == "Belanja Jasa Konsultan"
    assert refined["struktur"][0]["items"][0]["rincian_perhitungan"] == "2 ORG x 3 HR"
    assert rab["struktur"][0]["uraian"] == "Belanja Jasa Konsultan VOLUME SBU"  # hasil parser tidak diubah di tempat


def test_the_model_picks_a_reading_through_the_app_client_with_the_prompt_and_schema_of_tim_a():
    client = FakeClient('{"pilihan":[{"id":"struktur/0/items/0","no":2}]}')

    refined = rab_refine.refine_rab(REFINE, _rab([GLUED]), warnings := [], client)

    item = refined["struktur"][0]["items"][0]
    assert (item["uraian"], item["rincian_perhitungan"], item["volume"], item["jumlah"]) == ("Tenaga Ahli Hukum", "1 ORG x 5 BLN", 5, 500)
    [call] = client.calls
    assert call["system"] == REFINE.CHOOSE_SYSTEM
    assert call["user"]["baris"][0]["id"] == "struktur/0/items/0" and len(call["user"]["baris"][0]["opsi"]) == 2
    assert call["schema"]["properties"]["pilihan"]["items"]["properties"]["id"]["enum"] == ["struktur/0/items/0"]
    assert refined["koreksi_llm"]["model"] == "qwen3-8b" and refined["koreksi_llm"]["dipanggil"] is True
    assert warnings == []


def test_a_row_without_a_reading_gets_a_free_patch_locked_to_its_path_and_text_fields():
    rab = _rab([_item("Konsumsi rapat", "10 ORG x 2 KALI", 30, "OK")])  # hasil kali rincian bukan volume, tanpa tafsiran
    client = FakeClient('{"patches":[]}')

    refined = rab_refine.refine_rab(REFINE, rab, [], client)

    [call] = client.calls
    assert call["system"] == REFINE.SYSTEM and call["user"]["kandidat"][0]["path"] == "struktur/0/items/0"
    patch = call["schema"]["properties"]["patches"]["items"]["properties"]
    assert patch["path"]["enum"] == ["struktur/0/items/0"] and set(patch["field"]["enum"]) == {"uraian", "rincian_perhitungan", "satuan"}
    assert refined["struktur"] == rab["struktur"]


def test_a_failing_model_keeps_the_parsed_row_and_says_so():
    client = FakeClient(LLMError("Panggilan model gagal: APITimeoutError"))

    refined = rab_refine.refine_rab(REFINE, _rab([GLUED]), warnings := [], client)

    assert refined["struktur"][0]["items"][0] == GLUED
    assert refined["koreksi_llm"]["galat"] == ["Panggilan model gagal: APITimeoutError"]
    assert warnings == ["RAB: 1 panggilan LLM untuk merapikan baris gagal; baris itu memakai hasil parser apa adanya"]


def test_without_a_configured_model_the_rules_still_apply_and_nothing_is_reported():
    rab = _rab([GLUED, _item("Laporan", "2 ORG 3 HR", 6, "OH")])

    refined = rab_refine.refine_rab(REFINE, rab, warnings := [], None)

    assert refined["struktur"][0]["items"][0] == GLUED
    assert refined["struktur"][0]["items"][1]["rincian_perhitungan"] == "2 ORG x 3 HR"
    assert warnings == [] and refined["koreksi_llm"]["model"] is None


def test_a_crash_in_the_refinement_returns_the_parsed_rab(monkeypatch):
    def broken(doc, dry_run=False):
        doc["struktur"] = []
        raise RuntimeError("rusak")

    monkeypatch.setattr(REFINE, "refine", broken)
    rab = _rab([GLUED])

    refined = rab_refine.refine_rab(REFINE, rab, warnings := [], FakeClient())

    assert refined is rab and rab["struktur"][0]["items"] == [GLUED]
    assert warnings == ["RAB: perapian baris gagal; hasil parser dipakai apa adanya"]


def test_the_model_call_of_tim_a_is_restored_afterwards(monkeypatch):
    original = REFINE.call_llm
    rab_refine.refine_rab(REFINE, _rab([GLUED]), [], FakeClient('{"pilihan":[]}'))
    assert REFINE.call_llm is original

    monkeypatch.setattr(rab_refine, "parallel_map", lambda fn, items, workers: 1 / 0)
    rab_refine.refine_rab(REFINE, _rab([GLUED]), [], FakeClient('{"pilihan":[]}'))
    assert REFINE.call_llm is original


class PickingClient:
    """Memilih opsi 2 untuk setiap baris; mencatat permintaan dan berapa yang berjalan bersamaan."""
    model = "qwen3-8b"

    def __init__(self, delay=0.05):
        self.delay, self.calls, self.running, self.peak, self.lock = delay, [], 0, 0, threading.Lock()

    def complete(self, system, user, schema=None):
        with self.lock:
            self.calls.append(user)
            self.running += 1
            self.peak = max(self.peak, self.running)
        time.sleep(self.delay)
        with self.lock:
            self.running -= 1
        return json.dumps({"pilihan": [{"id": row["id"], "no": 2} for row in json.loads(user)["baris"]]})


def _many_glued(n=20):  # 20 baris pilihan = 3 permintaan (Tim A: 8 baris per permintaan)
    return _rab([dict(GLUED) for _ in range(n)])


def test_the_requests_of_tim_a_are_sent_together_once_each_with_the_same_result_as_one_by_one(monkeypatch):
    monkeypatch.setattr(get_settings(), "LLM_MAX_PARALLEL", 1)
    alone = PickingClient(delay=0)
    expected = rab_refine.refine_rab(REFINE, _many_glued(), [], alone)

    monkeypatch.setattr(get_settings(), "LLM_MAX_PARALLEL", 4)
    together = PickingClient()
    refined = rab_refine.refine_rab(REFINE, _many_glued(), warnings := [], together)

    assert together.peak == 3 and alone.peak == 1
    assert sorted(together.calls) == sorted(alone.calls) and len(together.calls) == 3  # tiap permintaan sekali saja
    assert refined == expected and warnings == []
    assert {item["rincian_perhitungan"] for item in refined["struktur"][0]["items"]} == {"1 ORG x 5 BLN"}


def test_a_failed_request_sent_ahead_is_reported_like_a_direct_call():
    client = FakeClient(LLMError("Panggilan model gagal: APITimeoutError"), '{"pilihan":[]}', '{"pilihan":[]}')

    refined = rab_refine.refine_rab(REFINE, _many_glued(), warnings := [], client)

    assert len(client.calls) == 3 and refined["koreksi_llm"]["galat"] == ["Panggilan model gagal: APITimeoutError"]
    assert warnings == ["RAB: 1 panggilan LLM untuk merapikan baris gagal; baris itu memakai hasil parser apa adanya"]


def test_a_request_that_was_not_sent_ahead_is_sent_directly(monkeypatch):
    monkeypatch.setattr(rab_refine, "_prefetch", lambda module, result, client: {})
    client = PickingClient(delay=0)

    refined = rab_refine.refine_rab(REFINE, _many_glued(), [], client)

    assert len(client.calls) == 3 and client.peak == 1
    assert {item["rincian_perhitungan"] for item in refined["struktur"][0]["items"]} == {"1 ORG x 5 BLN"}


def test_when_recording_the_requests_fails_they_are_sent_one_by_one(monkeypatch):
    real = REFINE.refine
    runs = []

    def flaky(doc, dry_run=False):
        runs.append(1)
        if len(runs) == 1:
            raise RuntimeError("rusak saat merekam")
        return real(doc, dry_run)

    monkeypatch.setattr(REFINE, "refine", flaky)
    client = PickingClient(delay=0)

    refined = rab_refine.refine_rab(REFINE, _many_glued(), warnings := [], client)

    assert len(runs) == 2 and len(client.calls) == 3 and warnings == []
    assert refined["struktur"][0]["items"][0]["rincian_perhitungan"] == "1 ORG x 5 BLN"


@pytest.mark.parametrize(("base_url", "model"), [("", "qwen3-8b"), ("http://llm.test/v1", "")])
def test_no_client_without_the_server_or_the_model(monkeypatch, base_url, model):
    monkeypatch.setattr(get_settings(), "LLM_TEAM_A_BASE_URL", base_url)
    monkeypatch.setattr(get_settings(), "LLM_RAB_REFINE_MODEL", model)
    assert rab_refine.refine_client() is None


def test_the_client_uses_the_server_of_tim_a_with_the_settings_of_tim_a(monkeypatch):
    monkeypatch.setattr(get_settings(), "LLM_TEAM_A_BASE_URL", "http://llm.test/v1")
    monkeypatch.setattr(get_settings(), "LLM_TEAM_A_MODEL", "allscreen7des")
    monkeypatch.setattr(get_settings(), "LLM_DISABLE_THINKING", False)

    client = rab_refine.refine_client()

    assert client.model == "qwen3-8b"  # bawaan: Qwen3-8B tanpa adapter, bukan model Tim A
    assert (client._max_tokens, client._disable_thinking, client._json_schema) == (1500, True, True)


def test_the_parsed_rab_goes_through_the_refinement_before_the_checklist(monkeypatch, tmp_path):
    seen = []
    crab = type("Crab", (), {"_KURS": {}, "evaluate_document": staticmethod(lambda document, name: seen.append(("cek", document["metadata"])) or [])})
    fake = type("Tima", (), {"rab": type("Rab", (), {"parse_rab": staticmethod(lambda path, detect_sig: {"metadata": {"asal": "parser"}}),
                                                     "compact_rab": staticmethod(lambda result: {})}),
                             "crab": crab, "refine": REFINE})
    monkeypatch.setattr(tima, "refine_rab", lambda module, result, warnings, client: seen.append(("rapi", module)) or {**result, "metadata": {"asal": "rapi"}})

    result, _ = tima._extract_rab(fake, str(tmp_path / "rab.pdf"), [])

    assert seen == [("rapi", REFINE), ("cek", {"asal": "rapi"})] and result["metadata"] == {"asal": "rapi"}
