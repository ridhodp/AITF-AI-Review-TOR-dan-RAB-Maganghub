"""Memanggil model, mengulang hanya bila panggilannya gagal karena gangguan sementara.

Diulang (paling banyak ``MAX_ATTEMPTS`` percobaan, prompt sama): galat panggilan yang ``retryable``, yaitu waktu habis,
koneksi putus, 429, 5xx, dan jawaban kosong. Tidak diulang: galat 4xx lain (mis. 400 karena prompt melebihi konteks
model; hasilnya pasti sama) dan jawaban yang ditolak pembacanya (``InvalidAnswer``: bukan JSON, kunci kurang, PASS
tanpa bukti, ...). Jawaban yang ditolak langsung menjadi "Terjadi Kesalahan pada proses" dan tercatat di ``provenance``.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, TypeVar

from app.services.llm.client import LLMClient, LLMError

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 4
MAX_RECORDED_CHARS = 6000  # jawaban mentah yang disimpan di provenance per percobaan

T = TypeVar("T")


class InvalidAnswer(Exception):
    """Jawaban model tidak bisa dipakai; pesannya aman ditampilkan sebagai alasan gagal."""


def _record(attempts: list[dict[str, Any]] | None, raw: str | None, problem: str | None, **extra: Any) -> None:
    if attempts is None:
        return
    entry: dict[str, Any] = {"jawaban": raw[:MAX_RECORDED_CHARS] if raw is not None else None, "masalah": problem}
    attempts.append({**entry, **{key: value for key, value in extra.items() if value}})


def ask(client: LLMClient, system: str, user: str, read: Callable[[str], T], label: str,
        attempts: list[dict[str, Any]] | None = None, notes: Callable[[], dict[str, Any]] | None = None,
        schema: dict[str, Any] | None = None) -> T:
    """Hasil ``read(jawaban)``.

    Panggilan yang gagal karena gangguan sementara diulang paling banyak ``MAX_ATTEMPTS`` kali; galat terakhir dilempar
    bila semuanya gagal. ``read`` melempar ``InvalidAnswer`` untuk jawaban yang tidak bisa dipakai; itu tidak diulang.
    ``attempts`` (bila diberikan) diisi jawaban mentah dan masalah setiap percobaan, untuk ``provenance``;
    ``notes()`` menambah catatan dari pembaca (mis. bukti yang dibuang); ``schema`` diteruskan ke ``client.complete``.
    """
    for number in range(1, MAX_ATTEMPTS + 1):
        try:
            raw = client.complete(system, user, schema=schema)
        except LLMError as exc:
            _record(attempts, exc.raw, str(exc))
            if not exc.retryable or number == MAX_ATTEMPTS:
                raise
            logger.warning("%s: percobaan %d gagal (%s), diulang", label, number, exc)
            continue
        # Jawaban utuh yang berhenti tepat di batas panjang dipakai, tetapi dicatat (ruang konteks hampir habis).
        cut = {"berhenti_di_batas_panjang": True} if getattr(client, "stopped_at_limit", False) is True else {}
        try:
            result = read(raw)
        except InvalidAnswer as exc:
            _record(attempts, raw, str(exc), **cut, **(notes() if notes else {}))
            raise
        _record(attempts, raw, None, **cut, **(notes() if notes else {}))
        return result
    raise AssertionError("tidak tercapai")  # pragma: no cover
