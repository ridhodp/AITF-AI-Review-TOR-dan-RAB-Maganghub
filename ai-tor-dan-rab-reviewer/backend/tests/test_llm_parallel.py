"""Panggilan model bersamaan (LLM_MAX_PARALLEL): hasil dan jejak sama dengan berurutan, batas thread dipatuhi."""
import json
import random
import threading
import time

import pytest

from app.core.config import get_settings
from app.services.llm import LLMError
from app.services.llm.parallel import merge_traces, parallel_map
from app.services.review import substansi, tim_a, tim_b
from tests.test_tim_a import item as tim_a_item, tor as tim_a_tor, verdict
from tests.test_tim_b import SNAPSHOT, answer, item as tim_b_item, tor as tim_b_tor

ERROR = "Terjadi Kesalahan pada proses"


class Counting:
    """Mencatat berapa panggilan aktif bersamaan; jeda acak supaya urutan selesai berbeda dari urutan kirim."""

    def __init__(self):
        self.lock, self.active, self.peak, self.threads = threading.Lock(), 0, 0, set()

    def __enter__(self):
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
            self.threads.add(threading.get_ident())
        time.sleep(random.uniform(0.001, 0.02))

    def __exit__(self, *_):
        with self.lock:
            self.active -= 1


class FakeLLM:
    model = "uji"

    def __init__(self, reply, counter=None):
        self.reply, self.counter = reply, counter or Counting()

    def complete(self, system, user, schema=None):
        with self.counter:
            result = self.reply(system, user)
        if isinstance(result, Exception):
            raise result
        return result if isinstance(result, str) else json.dumps(result)


@pytest.fixture
def parallel(monkeypatch):
    def use(value):
        monkeypatch.setattr(get_settings(), "LLM_MAX_PARALLEL", value)
    return use


# --- helper ----------------------------------------------------------------------------------------------

def test_parallel_map_keeps_the_order_and_never_exceeds_the_limit():
    counter = Counting()

    def work(n):
        with counter:
            return n * 2

    assert parallel_map(work, range(20), 3) == [n * 2 for n in range(20)]
    assert counter.peak <= 3 and len(counter.threads) > 1


def test_one_worker_or_one_item_runs_in_the_calling_thread():
    seen = set()
    parallel_map(lambda n: seen.add(threading.get_ident()), range(5), 1)
    parallel_map(lambda n: seen.add(threading.get_ident()), [1], 4)
    assert seen == {threading.get_ident()}


def test_the_error_of_the_earliest_item_is_raised_after_the_others_finish():
    finished = []

    def work(n):
        time.sleep(0.01 * (5 - n))
        if n in (1, 3):
            raise ValueError(f"gagal {n}")
        finished.append(n)

    with pytest.raises(ValueError, match="gagal 1"):
        parallel_map(work, range(5), 5)
    assert sorted(finished) == [0, 2, 4]


def test_traces_are_merged_in_task_order_and_lists_with_the_same_key_are_joined():
    trace = {"a": [1]}
    merge_traces(trace, [{"b": [2]}, {"a": [3], "c": [4]}])
    merge_traces(None, [{"x": [1]}])
    assert trace == {"a": [1, 3], "b": [2], "c": [4]} and list(trace) == ["a", "b", "c"]


# --- Tim A, Tim B, dan keduanya: hasil dan jejak sama dengan berurutan ----------------------------------

def tim_a_reply(system, user):
    codes = [part.split(" ", 1)[0] for part in user.split("Butir dinilai: ", 1)[1].split("\n", 1)[0].split(", ")]
    return {code: verdict(True, f"Bagian {code} memenuhi.") for code in codes}


def tim_b_reply(system, user):
    code = next(line for line in user.splitlines() if line.startswith("CHECKLIST ")).split()[1].rstrip(":")
    if code.startswith("II.C.3"):
        return LLMError("Panggilan model gagal: waktu habis", retryable=False)
    return answer(lolos=False, bukti=[], alasan=f"{code} belum dijelaskan.", saran="Tambah.")


TIM_A_ITEMS = [tim_a_item(code) for code in ("I.M.1", "I.M.2", "I.M.3", "I.N.1", "I.P.1", "I.Q.1", "I.R.1")]
TIM_B_ITEMS = [tim_b_item(code) for code in ("II.C.1", "II.C.2", "II.C.3", "II.C.4", "II.C.5")] + [tim_b_item("II.B.1")]


def run_tim_a(trace):
    return tim_a.review_tim_a(TIM_A_ITEMS, tim_a_tor(), {}, None, FakeLLM(tim_a_reply), trace)


def run_tim_b(trace):
    return tim_b.review_tim_b(TIM_B_ITEMS, tim_b_tor(), None, SNAPSHOT, FakeLLM(tim_b_reply), trace=trace)


@pytest.mark.parametrize("run", [run_tim_a, run_tim_b], ids=["tim_a", "tim_b"])
def test_results_and_trace_are_identical_with_and_without_parallel_calls(parallel, run):
    parallel(1)
    serial_trace = {}
    serial = run(serial_trace)
    parallel(4)
    parallel_trace = {}
    concurrent = run(parallel_trace)

    assert concurrent == serial
    assert parallel_trace == serial_trace and list(parallel_trace) == list(serial_trace)


def test_a_failing_tim_b_item_is_an_error_and_the_others_are_still_judged(parallel):
    parallel(4)

    results = {result["item_id"]: result for result in run_tim_b({})}

    assert results["id-II.C.3"]["status"] == ERROR and "waktu habis" in results["id-II.C.3"]["error_reason"]
    assert all(r["status"] != ERROR for key, r in results.items() if key != "id-II.C.3")


def test_tim_b_never_sends_more_calls_at_once_than_the_limit(parallel):
    parallel(2)
    llm = FakeLLM(tim_b_reply)

    tim_b.review_tim_b(TIM_B_ITEMS, tim_b_tor(), None, SNAPSHOT, llm)

    assert llm.counter.peak <= 2


def test_with_one_parallel_call_no_thread_is_used(parallel):
    parallel(1)
    a, b = FakeLLM(tim_a_reply), FakeLLM(tim_b_reply)

    tim_a.review_tim_a(TIM_A_ITEMS, tim_a_tor(), {}, None, a)
    tim_b.review_tim_b(TIM_B_ITEMS, tim_b_tor(), None, SNAPSHOT, b)

    assert a.counter.threads | b.counter.threads == {threading.get_ident()}


def test_tim_a_and_tim_b_run_at_the_same_time_and_keep_tim_a_first(parallel):
    parallel(2)
    started = {}
    both = threading.Barrier(2, timeout=5)  # macet bila Tim B baru mulai setelah Tim A selesai

    def reply(team, inner):
        def call(system, user):
            if team not in started:
                started[team] = True
                both.wait()
            return inner(system, user)
        return call

    items = [{**TIM_A_ITEMS[0], "builtin": True}, TIM_B_ITEMS[0]]
    trace = {}
    results = substansi.run_substance(items, tim_a_tor(), None, SNAPSHOT, FakeLLM(reply("a", tim_a_reply)),
                                      FakeLLM(reply("b", tim_b_reply)), trace=trace)

    assert [r["item_id"] for r in results] == ["id-I.M.1", "id-II.C.1"]
    assert list(trace) == ["Tim A I.M", "II.C.1"]


def test_with_one_parallel_call_tim_a_and_tim_b_run_one_after_the_other(parallel):
    parallel(1)
    order = []
    a = FakeLLM(lambda system, user: order.append("a") or tim_a_reply(system, user))
    b = FakeLLM(lambda system, user: order.append("b") or tim_b_reply(system, user))

    substansi.run_substance([{**TIM_A_ITEMS[0], "builtin": True}, TIM_B_ITEMS[0]], tim_a_tor(), None, SNAPSHOT, a, b)

    assert order == ["a", "b"] and a.counter.threads | b.counter.threads == {threading.get_ident()}


def test_the_aspects_of_one_item_are_asked_at_the_same_time(parallel):
    parallel(4)
    llm = FakeLLM(tim_b_reply)

    [result] = tim_b.review_tim_b([tim_b_item("II.B.1")], tim_b_tor(), None, SNAPSHOT, llm)

    assert llm.counter.peak > 1 and [a["kode"] for a in result["aspects"]] == ["WHAT", "WHY", "WHO", "WHEN", "WHERE", "HOW"]


def test_review_item_alone_gives_the_same_result_and_trace_as_review_tim_b(parallel):
    parallel(4)
    alone_trace, batch_trace = {}, {}

    alone = tim_b.review_item(tim_b_item("II.B.1"), tim_b_tor(), None, SNAPSHOT, FakeLLM(tim_b_reply), trace=alone_trace)
    [batch] = tim_b.review_tim_b([tim_b_item("II.B.1")], tim_b_tor(), None, SNAPSHOT, FakeLLM(tim_b_reply), trace=batch_trace)

    assert alone == batch and alone_trace == batch_trace and list(alone_trace)[0] == "II.B.1-WHAT"


def test_a_missing_rab_still_makes_the_item_an_error_without_calling_the_model(parallel):
    parallel(4)
    llm = FakeLLM(tim_b_reply)

    [result] = tim_b.review_tim_b([tim_b_item("II.C.1", applies_to="tor_rab")], tim_b_tor(), None, SNAPSHOT, llm)

    assert result["error_reason"] == "RAB tidak tersedia untuk diperiksa" and llm.counter.peak == 0
