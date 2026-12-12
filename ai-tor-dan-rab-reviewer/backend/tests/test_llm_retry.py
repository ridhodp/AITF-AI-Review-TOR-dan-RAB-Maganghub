"""Klien LLM: pesan galat dari server dan pengulangan jawaban yang tidak bisa dipakai."""
import pytest

from app.services.llm import InvalidAnswer, LLMError, ask
from app.services.llm.client import OpenAICompatibleClient, call_error
from app.services.llm.retry import MAX_RECORDED_CHARS


class StatusError(Exception):
    """Bentuk galat status SDK OpenAI: ``status_code``, ``body``, dan ``message``."""

    def __init__(self, status_code, body=None, message=""):
        super().__init__(message)
        self.status_code, self.body, self.message = status_code, body, message


class BadRequestError(StatusError):
    pass


@pytest.mark.parametrize("exc, message, retryable", [
    (BadRequestError(400, {"message": "This model's maximum context length is 8192 tokens."}),
     "Panggilan model gagal: BadRequestError (400): This model's maximum context length is 8192 tokens.", False),
    (StatusError(401, {"error": {"message": "Invalid API key"}}), "Panggilan model gagal: StatusError (401): Invalid API key", False),
    (StatusError(503, None, "Error code: 503\n  sibuk"), "Panggilan model gagal: StatusError (503): Error code: 503 sibuk", True),
    (StatusError(429, {}), "Panggilan model gagal: StatusError (429)", True),
    (TimeoutError("lama"), "Panggilan model gagal: TimeoutError", True),
])
def test_a_call_error_names_the_http_status_and_the_server_message(exc, message, retryable):
    error = call_error(exc)

    assert str(error) == message and error.retryable is retryable


def test_a_long_server_message_is_cut():
    assert str(call_error(StatusError(400, {"message": "x" * 500}))).endswith("x" * 200 + "…")


def test_the_client_wraps_sdk_status_errors():
    class Completions:
        def create(self, **kwargs):
            raise BadRequestError(400, {"message": "ditolak"})

    sdk = type("S", (), {"chat": type("Chat", (), {"completions": Completions()})()})()
    client = OpenAICompatibleClient("http://llm", "", "m", timeout=1, max_tokens=10, sdk=sdk)

    with pytest.raises(LLMError, match=r"BadRequestError \(400\): ditolak") as caught:
        client.complete("s", "u")
    assert caught.value.retryable is False


class Answers:
    model = "uji"

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def complete(self, system, user, schema=None):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def number(raw):
    if not raw.isdigit():
        raise InvalidAnswer(f"bukan angka: {raw}")
    return int(raw)


def test_ask_retries_a_passing_call_error_and_records_each_attempt():
    llm, attempts = Answers(LLMError("waktu habis"), "7"), []

    assert ask(llm, "s", "u", number, "uji", attempts, notes=lambda: {"catatan": "x"}) == 7
    assert llm.calls == 2
    assert attempts == [{"jawaban": None, "masalah": "waktu habis"}, {"jawaban": "7", "masalah": None, "catatan": "x"}]


def test_ask_does_not_retry_an_unusable_answer_or_an_error_that_repeats():
    attempts = []
    with pytest.raises(InvalidAnswer, match="bukan angka: a"):
        ask(Answers("a", "5"), "s", "u", number, "uji", attempts, notes=lambda: {"catatan": "x"})
    assert attempts == [{"jawaban": "a", "masalah": "bukan angka: a", "catatan": "x"}]
    with pytest.raises(LLMError, match="400"):
        ask(Answers(LLMError("400", retryable=False), "5"), "s", "u", number, "uji")


def test_ask_gives_up_after_four_failed_calls():
    llm = Answers(*[LLMError("habis")] * 4, "5")

    with pytest.raises(LLMError, match="habis"):
        ask(llm, "s", "u", number, "uji")
    assert llm.calls == 4


def test_a_long_answer_is_recorded_cut():
    attempts = []
    ask(Answers("9" * (MAX_RECORDED_CHARS + 10)), "s", "u", len, "uji", attempts)

    assert len(attempts[0]["jawaban"]) == MAX_RECORDED_CHARS


def test_an_answer_cut_by_the_token_limit_is_reported_as_such_and_not_retried():
    class Completions:
        def create(self, **kwargs):
            choice = type("C", (), {"finish_reason": "length", "message": type("M", (), {"content": '{"bukti": [{"id": "R1"'})()})()
            return type("R", (), {"choices": [choice]})()

    sdk = type("S", (), {"chat": type("Chat", (), {"completions": Completions()})()})()

    with pytest.raises(LLMError, match="terpotong") as caught:
        OpenAICompatibleClient("http://llm", "", "m", timeout=1, max_tokens=10, sdk=sdk).complete("s", "u")
    assert caught.value.retryable is False


@pytest.mark.parametrize("usage, expected", [
    ({"prompt_tokens": 7860, "completion_tokens": 332}, "Isi yang dikirim terlalu panjang untuk model: masukan 7.860 token sehingga "
     "jawaban terpotong setelah 332 token (batas konteks server LLM tercapai)"),
    ({"prompt_tokens": 900, "completion_tokens": 1500}, "Jawaban model terpotong karena melebihi batas panjang jawaban (LLM_MAX_TOKENS)"),
    (None, "Jawaban model terpotong karena melebihi batas panjang jawaban (LLM_MAX_TOKENS)"),
])
def test_a_full_server_context_is_told_apart_from_the_answer_limit(usage, expected):
    class Completions:
        def create(self, **kwargs):
            choice = type("C", (), {"finish_reason": "length", "message": type("M", (), {"content": '{"I.O.2": {'})()})()
            return type("R", (), {"choices": [choice], "usage": type("U", (), usage)() if usage else None})()

    sdk = type("S", (), {"chat": type("Chat", (), {"completions": Completions()})()})()

    with pytest.raises(LLMError) as caught:
        OpenAICompatibleClient("http://llm", "", "m", timeout=1, max_tokens=1500, sdk=sdk).complete("s", "u")
    assert str(caught.value) == expected and caught.value.retryable is False


def length_sdk(content, usage=None):
    class Completions:
        def create(self, **kwargs):
            choice = type("C", (), {"finish_reason": "length", "message": type("M", (), {"content": content})()})()
            return type("R", (), {"choices": [choice], "usage": type("U", (), usage)() if usage else None})()

    return type("S", (), {"chat": type("Chat", (), {"completions": Completions()})()})()


@pytest.mark.parametrize("content", ['{"I.O.2": {"logis": true, "alasan": "x", "saran": ""}}',
                                     '```json\n{"a": 1}\n```', '<think>pikir</think>\n{"a": {"b": [1, 2]}}'])
def test_a_complete_json_answer_stopped_at_the_limit_is_used_like_tim_a_does(content):
    # Contoh nyata: jawaban I.O 332 token tepat mengisi sisa konteks 8.192; token penutup percakapan tidak muat.
    client = OpenAICompatibleClient("http://llm", "", "m", timeout=1, max_tokens=1500, sdk=length_sdk(content))
    attempts: list = []

    assert ask(client, "s", "u", lambda raw: raw, "uji", attempts) == content.split("</think>")[-1].strip()
    assert attempts[0]["berhenti_di_batas_panjang"] is True and attempts[0]["masalah"] is None


@pytest.mark.parametrize("content", ['{"I.O.2": {"logis": true, "alasan": "terpot', '{"a": 1} lanjut', "", "<think>belum selesai"])
def test_an_answer_cut_in_the_middle_is_still_an_error_and_keeps_what_was_written(content):
    client = OpenAICompatibleClient("http://llm", "", "m", timeout=1, max_tokens=1500,
                                    sdk=length_sdk(content, {"prompt_tokens": 7860, "completion_tokens": 332}))
    attempts: list = []

    with pytest.raises(LLMError, match="terlalu panjang"):
        ask(client, "s", "u", lambda raw: raw, "uji", attempts)
    assert attempts[0]["jawaban"] == (content.split("<think>")[0] or None)


def test_a_normal_answer_is_not_marked_as_stopped_at_the_limit():
    attempts: list = []
    ask(Answers('{"a": 1}'), "s", "u", lambda raw: raw, "uji", attempts)

    assert "berhenti_di_batas_panjang" not in attempts[0]
