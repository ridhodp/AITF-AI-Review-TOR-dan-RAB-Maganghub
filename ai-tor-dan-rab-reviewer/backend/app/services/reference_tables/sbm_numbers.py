"""Nomor butir SBM lengkap untuk pemeriksa IV.C Tim A.

PMK 32/2025 (SBM 2026) menomori butir secara lokal: di bawah ``31.1`` tercetak ``a.``, ``b.``, ``c.``, dan di bawah
``28.1`` tercetak ``1. ACEH``. JSON SBM menyimpan nomor lokal itu di ``no``, dan ``checklist_rab`` memakainya apa adanya
sebagai "No SBM", sehingga hasil IV.C menampilkan ``a, b, c``. Modul ini membuat salinan JSON dengan nomor lengkap
(``31.1.a``, ``28.1.1``) tanpa mengubah berkas aslinya maupun kode Tim A.

Yang disambung hanya nomor pendek (satu angka atau satu huruf) di bawah induk bernomor angka. Nomor yang sudah lengkap
(``25.1.12``), butir teratas, dan butir di bawah lampiran berhuruf (``A`` > ``1``) tidak diubah. Hanya kunci ``no`` yang
diubah; ``kode`` baris tabel (mis. nomor urut provinsi) dibiarkan.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

_SHORT = re.compile(r"(?:\d+|[A-Za-z])[.)]?")
_NUMBERED_PARENT = re.compile(r"\d+(?:\.[0-9A-Za-z]+)*")


def full_number(parent: str, number: str) -> str:
    """Nomor *number* di bawah *parent*: ``("31.1", "a") -> "31.1.a"``, ``("28.1", "1.") -> "28.1.1"``."""
    if parent and _NUMBERED_PARENT.fullmatch(parent) and _SHORT.fullmatch(number):
        return f"{parent}.{number.rstrip('.)')}"
    return number


def with_full_numbers(node: Any, parent: str = "") -> int:
    """Lengkapi nomor ``no`` di *node* (di tempat); kembalikan jumlah nomor yang diubah."""
    if isinstance(node, list):
        return sum(with_full_numbers(child, parent) for child in node)
    if not isinstance(node, dict):
        return 0
    changed = 0
    current = parent
    number = str(node.get("no") or "").strip()
    if number:
        current = full_number(parent, number)
        if current != number:
            node["no"] = current
            changed = 1
    for key, value in node.items():
        if key != "no" and isinstance(value, (dict, list)):
            changed += with_full_numbers(value, current)
    return changed


def numbered_copy(source: Path, folder: Path) -> Path:
    """Salinan *source* bernomor lengkap di *folder* (dipakai ulang selama isinya sama); *source* bila tidak ada yang diubah.

    Nama salinan memuat checksum isi sumber, jadi tabel yang diganti ROCAN selalu mendapat salinan baru dan katalog SBM
    Tim A (yang juga memakai checksum berkas) dibangun ulang.
    """
    raw = source.read_bytes()
    target = folder / f"sbm-bernomor-{hashlib.sha256(raw).hexdigest()[:20]}.json"
    if target.is_file():
        return target
    data = json.loads(raw)
    if not with_full_numbers(data):
        return source
    folder.mkdir(parents=True, exist_ok=True)
    # Ditulis ke berkas sementara lalu dipindah: worker lain yang membaca bersamaan tidak melihat berkas setengah jadi.
    handle, temporary = tempfile.mkstemp(dir=folder, suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    os.replace(temporary, target)
    return target
