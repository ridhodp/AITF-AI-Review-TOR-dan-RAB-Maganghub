"""Menjalankan beberapa panggilan model sekaligus dengan thread, hasil tetap berurutan.

Panggilan model hanya menunggu HTTP, dan server vLLM melayani beberapa permintaan sekaligus (continuous batching),
jadi thread mempercepat tahap yang berisi banyak panggilan. Fungsi yang dijalankan tidak boleh memakai sesi database.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

T = TypeVar("T")
R = TypeVar("R")


def parallel_map(fn: Callable[[T], R], items: Iterable[T], max_workers: int) -> list[R]:
    """``[fn(item) for item in items]`` dengan paling banyak ``max_workers`` thread; urutan hasil = urutan ``items``.

    ``max_workers <= 1`` atau satu item: berurutan tanpa thread (perilaku lama persis). Galat dilempar ulang apa adanya,
    galat item paling awal lebih dulu, setelah semua tugas yang sudah berjalan selesai.
    """
    items = list(items)
    if max_workers <= 1 or len(items) <= 1:
        return [fn(item) for item in items]
    with ThreadPoolExecutor(max_workers=min(max_workers, len(items)), thread_name_prefix="llm") as pool:
        futures = [pool.submit(fn, item) for item in items]
    return [future.result() for future in futures]


def merge_traces(trace: dict[str, Any] | None, parts: Iterable[dict[str, Any]]) -> None:
    """Gabungkan jejak tiap tugas ke ``trace`` sesuai urutan tugas, seperti bila dijalankan berurutan.

    Nilai jejak berupa daftar percobaan; kunci yang sama di beberapa tugas disambung.
    """
    if trace is None:
        return
    for part in parts:
        for key, value in part.items():
            if isinstance(value, list) and isinstance(trace.get(key), list):
                trace[key].extend(value)
            else:
                trace[key] = value
