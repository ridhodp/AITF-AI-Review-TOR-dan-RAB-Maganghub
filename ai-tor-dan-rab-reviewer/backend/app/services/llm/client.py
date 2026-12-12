from __future__ import annotations

import json
import re
from typing import Any, Literal, Protocol

from app.core.config import get_settings


# Model berpikir (mis. Qwen3) menulis penalarannya di antara <think> dan </think> sebelum jawaban.
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def strip_thinking(text: str) -> str:
    """Jawaban tanpa blok penalaran. Penalaran yang tidak sempat ditutup (jawaban terpotong) berarti belum ada jawaban."""
    text = _THINK.sub("", text)
    return text.split("<think>", 1)[0] if "<think>" in text else text


class LLMError(Exception):
    """Panggilan model gagal (jaringan, waktu habis, galat server, atau jawaban kosong); pesannya aman ditampilkan.

    ``retryable``: mencoba lagi bisa berhasil (waktu habis, koneksi, 429, 5xx, jawaban kosong). Galat 4xx lain
    (mis. 400 karena prompt melebihi konteks model, 401 kunci salah) selalu berulang sama, jadi tidak diulang.
    """

    def __init__(self, message: str, retryable: bool = True, raw: str | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.raw = raw  # jawaban yang sempat ditulis model (mis. terpotong), untuk provenance


_MAX_DETAIL = 200


def _detail(exc: Exception) -> str:
    """Pesan singkat dari server LLM (mis. "maximum context length is 8192 tokens"), satu baris."""
    body = getattr(exc, "body", None)
    message: Any = None
    if isinstance(body, dict):
        error = body.get("error")
        message = body.get("message") or (error.get("message") if isinstance(error, dict) else error)
    text = " ".join(str(message or getattr(exc, "message", "") or "").split())
    return text if len(text) <= _MAX_DETAIL else text[:_MAX_DETAIL] + "…"


def call_error(exc: Exception) -> LLMError:
    """``LLMError`` dari galat SDK: nama galat, kode HTTP, dan pesan server bila ada."""
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    if not isinstance(status, int):
        return LLMError(f"Panggilan model gagal: {name}")
    detail = _detail(exc)
    message = f"Panggilan model gagal: {name} ({status})" + (f": {detail}" if detail else "")
    return LLMError(message, retryable=status == 429 or status >= 500)


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def complete_json(text: str) -> bool:
    """Jawaban berisi satu objek JSON yang tertutup utuh (boleh di dalam pagar kode)."""
    body = _FENCE.sub("", text.strip())
    start = body.find("{")
    if start < 0:
        return False
    try:
        _, end = json.JSONDecoder().raw_decode(body[start:])
    except ValueError:
        return False
    return not body[start + end:].strip()


def truncation_error(usage: Any, max_tokens: int, raw: str | None = None) -> LLMError:
    """Galat jawaban terpotong. Bila jawaban berhenti sebelum ``max_tokens``, yang penuh adalah batas konteks server
    (masukan + jawaban, ``--max-model-len`` vLLM): masukannya terlalu panjang, bukan ``LLM_MAX_TOKENS`` yang terlalu kecil."""
    prompt, completion = getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None)
    if isinstance(completion, int) and isinstance(prompt, int) and completion < max_tokens:
        return LLMError(f"Isi yang dikirim terlalu panjang untuk model: masukan {prompt:,} token sehingga jawaban terpotong "
                        f"setelah {completion:,} token (batas konteks server LLM tercapai)".replace(",", "."), retryable=False, raw=raw)
    return LLMError("Jawaban model terpotong karena melebihi batas panjang jawaban (LLM_MAX_TOKENS)", retryable=False, raw=raw)


class LLMClient(Protocol):
    model: str

    def complete(self, system: str, user: str, schema: dict[str, Any] | None = None) -> str:
        """Jawaban teks model untuk satu pasangan prompt sistem dan pengguna; ``schema``: skema JSON jawaban bila ada."""


class OpenAICompatibleClient:
    """Memanggil ``chat.completions`` pada server kompatibel OpenAI (vLLM, Ollama, atau layanan lain)."""

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float, max_tokens: int, sdk: Any = None,
                 disable_thinking: bool = False, json_schema: bool = True):
        if sdk is None:
            from openai import OpenAI  # impor lambat: paket besar, hanya dibutuhkan saat dipakai

            # Server lokal sering tanpa kunci, sedangkan SDK menolak kunci kosong.
            sdk = OpenAI(base_url=base_url, api_key=api_key or "tidak-dipakai", timeout=timeout, max_retries=1)
        self._sdk = sdk
        self.model = model
        self._max_tokens = max_tokens
        self._disable_thinking = disable_thinking
        self._json_schema = json_schema
        self.stopped_at_limit = False  # jawaban terakhir berhenti di batas panjang (tetapi JSON-nya utuh)

    def complete(self, system: str, user: str, schema: dict[str, Any] | None = None) -> str:
        extra: dict[str, Any] = {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}} if self._disable_thinking else {}
        if schema is not None and self._json_schema:
            # Server (vLLM/SGLang) hanya mengizinkan token yang sesuai skema: model kecil kadang menutup objek terlalu
            # cepat atau menambah nama butir pada kunci; dengan skema keduanya tidak mungkin terjadi.
            extra["response_format"] = {"type": "json_schema", "json_schema": {"name": "jawaban", "schema": schema}}
        try:
            response = self._sdk.chat.completions.create(
                model=self.model, temperature=0, max_tokens=self._max_tokens,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], **extra,
            )
        except Exception as exc:  # SDK melempar banyak jenis galat; semuanya berarti panggilan gagal
            raise call_error(exc) from exc
        text = strip_thinking((response.choices[0].message.content or "") if response.choices else "")
        self.stopped_at_limit = bool(response.choices) and getattr(response.choices[0], "finish_reason", None) == "length"
        if self.stopped_at_limit and not complete_json(text):
            # Server berhenti karena batas panjang di tengah jawaban: JSON terpotong, dan mengulang hasilnya sama.
            # Jawaban yang sudah tertutup utuh tetap dipakai (seperti pipeline Tim A): model sempat menulis seluruh JSON,
            # hanya token penutup percakapannya yang tidak muat.
            raise truncation_error(getattr(response, "usage", None), self._max_tokens, text or None)
        if not text.strip():
            raise LLMError("Model tidak memberi jawaban")
        return text.strip()


def get_llm_client(team: Literal["a", "b"], model: str | None = None) -> LLMClient | None:
    """Klien untuk tim itu, atau ``None`` bila alamat atau nama modelnya belum diisi.

    ``model``: model lain di server tim yang sama (mis. adapter kategorisasi Tim B); kosong = model tim itu.
    """
    settings = get_settings()
    base_url = getattr(settings, f"LLM_TEAM_{team.upper()}_BASE_URL")
    model = model or getattr(settings, f"LLM_TEAM_{team.upper()}_MODEL")
    if not base_url or not model:
        return None
    return OpenAICompatibleClient(
        base_url, getattr(settings, f"LLM_TEAM_{team.upper()}_API_KEY"), model,
        timeout=settings.LLM_TIMEOUT_SECONDS, max_tokens=settings.LLM_MAX_TOKENS, disable_thinking=settings.LLM_DISABLE_THINKING,
        json_schema=settings.LLM_JSON_SCHEMA,
    )
