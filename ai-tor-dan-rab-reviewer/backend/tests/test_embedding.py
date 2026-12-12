import threading

import httpx
import numpy as np
import pytest

from app.services import embedding


class _FakeModel:
    def __init__(self):
        self.seen = []

    def encode(self, texts, **_):
        self.seen.extend(texts)
        return np.zeros((len(texts), 3))


def test_prefixes_come_from_settings(monkeypatch):
    fake = _FakeModel()
    monkeypatch.setattr(embedding, "get_embedding_model", lambda: fake)
    monkeypatch.setattr(embedding.settings, "EMBEDDING_API_URL", "")
    monkeypatch.setattr(embedding.settings, "EMBEDDING_QUERY_PREFIX", "Instruct: x\nQuery:")
    monkeypatch.setattr(embedding.settings, "EMBEDDING_PASSAGE_PREFIX", "")

    embedding.embed_query("tarif hotel")
    embedding.embed_passages(["Pasal 1"])

    assert fake.seen == ["Instruct: x\nQuery:tarif hotel", "Pasal 1"]


# --- endpoint ---------------------------------------------------------------------------------------

class _Endpoint:
    """``httpx.post`` tiruan: jawaban berurutan (status atau galat), setiap permintaan dicatat."""

    def __init__(self, *replies, size=4):
        self.replies, self.size, self.requests = list(replies), size, []

    def __call__(self, url, json, headers, timeout):
        self.requests.append({"url": url, "json": json, "headers": headers})
        reply = self.replies.pop(0) if self.replies else 200
        if isinstance(reply, Exception):
            raise reply
        data = [{"index": i, "embedding": [3.0] + [0.0] * (self.size - 1)} for i in range(len(json["input"]))][::-1]
        return httpx.Response(reply, json={"data": data} if reply == 200 else {"error": "x"}, request=httpx.Request("POST", url))


@pytest.fixture
def remote(monkeypatch):
    for name, value in {"EMBEDDING_API_URL": "https://emb.test/v1/", "EMBEDDING_API_MODEL": "qwen3-embedding",
                        "EMBEDDING_API_KEY": "", "EMBEDDING_API_BATCH_SIZE": 2, "EMBEDDING_API_PARALLEL": 1, "QDRANT_VECTOR_SIZE": 4,
                        "EMBEDDING_QUERY_PREFIX": "Query:", "EMBEDDING_PASSAGE_PREFIX": ""}.items():
        monkeypatch.setattr(embedding.settings, name, value)
    monkeypatch.setattr(embedding, "get_embedding_model", lambda: pytest.fail("model lokal tidak boleh dimuat"))
    monkeypatch.setattr(embedding.time, "sleep", lambda seconds: None)

    def use(*replies):
        endpoint = _Endpoint(*replies)
        monkeypatch.setattr(embedding.httpx, "post", endpoint)
        return endpoint
    return use


def test_with_an_endpoint_texts_are_sent_in_batches_with_the_prefix_and_come_back_normalized(remote):
    endpoint = remote()

    vectors = embedding.embed_passages(["a", "b", "c"])
    query = embedding.embed_query("tarif hotel")

    assert [len(r["json"]["input"]) for r in endpoint.requests] == [2, 1, 1]
    assert endpoint.requests[0]["url"] == "https://emb.test/v1/embeddings"
    assert endpoint.requests[0]["json"]["model"] == "qwen3-embedding" and endpoint.requests[0]["headers"] == {}
    assert endpoint.requests[-1]["json"]["input"] == ["Query:tarif hotel"]
    assert vectors == [[1.0, 0.0, 0.0, 0.0]] * 3 and query == [1.0, 0.0, 0.0, 0.0]


def test_batches_are_sent_together_and_the_vectors_keep_the_order_of_the_texts(remote, monkeypatch):
    monkeypatch.setattr(embedding.settings, "EMBEDDING_API_PARALLEL", 3)
    started, others = [], threading.Condition()

    def endpoint(url, json, headers, timeout):
        with others:
            started.append(json["input"][0])
            others.notify_all()
            if json["input"][0] == "a":  # batch pertama menunggu dua batch lain berjalan, jadi selesai paling akhir
                assert others.wait_for(lambda: len(started) >= 3, timeout=5), "batch tidak dikirim bersamaan"
        data = [{"index": i, "embedding": [float(ord(text[0]))] + [1.0, 0.0, 0.0]} for i, text in enumerate(json["input"])]
        return httpx.Response(200, json={"data": data}, request=httpx.Request("POST", url))

    monkeypatch.setattr(embedding.httpx, "post", endpoint)

    vectors = embedding.embed_passages(list("abcdefg"))

    assert sorted(started) == ["a", "c", "e", "g"]
    assert [round(v[0] / v[1]) for v in vectors] == [ord(c) for c in "abcdefg"]


def test_a_batch_that_keeps_failing_fails_the_whole_embedding_even_when_sent_together(remote, monkeypatch):
    monkeypatch.setattr(embedding.settings, "EMBEDDING_API_PARALLEL", 4)
    remote(503, 503, 503)

    with pytest.raises(embedding.EmbeddingError, match="HTTP 503"):
        embedding.embed_passages(list("abcdefg"))


def test_the_api_key_is_sent_as_a_bearer_token(remote, monkeypatch):
    monkeypatch.setattr(embedding.settings, "EMBEDDING_API_KEY", "rahasia")
    endpoint = remote()

    embedding.embed_query("x")

    assert endpoint.requests[0]["headers"] == {"Authorization": "Bearer rahasia"}


def test_temporary_failures_are_retried_and_a_persistent_one_is_reported(remote):
    endpoint = remote(httpx.ConnectError("putus"), 503)
    assert embedding.embed_query("x") == [1.0, 0.0, 0.0, 0.0] and len(endpoint.requests) == 3

    remote(503, 503, 503)
    with pytest.raises(embedding.EmbeddingError, match="HTTP 503"):
        embedding.embed_query("x")

    endpoint = remote(400)
    with pytest.raises(embedding.EmbeddingError, match="menolak permintaan: HTTP 400"):
        embedding.embed_query("x")
    assert len(endpoint.requests) == 1  # 4xx tidak diulang


def test_vectors_of_the_wrong_size_are_rejected_so_they_never_reach_qdrant(remote, monkeypatch):
    monkeypatch.setattr(embedding.settings, "QDRANT_VECTOR_SIZE", 1024)
    remote()

    with pytest.raises(embedding.EmbeddingError, match="1024 dimensi"):
        embedding.embed_query("x")


def test_long_texts_are_cut_from_the_right_so_the_prefix_stays(remote, monkeypatch):
    class Tokenizer:
        def encode(self, text, add_special_tokens=False):
            return text.split()

        def decode(self, ids, skip_special_tokens=True):
            return " ".join(ids)

    monkeypatch.setattr(embedding, "get_tokenizer", lambda: Tokenizer())
    monkeypatch.setattr(embedding.settings, "EMBEDDING_MAX_SEQ_LENGTH", 6)
    endpoint = remote()

    embedding.embed_query("satu dua tiga empat lima enam tujuh")

    assert endpoint.requests[0]["json"]["input"] == ["Query:satu dua tiga empat"]  # 6 - 2 token khusus


def test_four_embedding_requests_are_sent_together_by_default():
    assert type(embedding.settings).model_fields["EMBEDDING_API_PARALLEL"].default == 4
