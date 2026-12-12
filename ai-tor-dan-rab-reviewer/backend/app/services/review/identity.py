"""Identitas RO untuk prompt LLM Tim B (item checklist dan pengecekan kategori).

Dua sumber ditulis berdampingan:

- **Master RO** (``hierarchy_snapshot`` pengajuan): data resmi yang dipilih Satker dan divalidasi server.
- **Menurut TOR** (``identitas`` hasil ekstraksi Tim A): yang benar-benar tertulis di TOR. Bisa kosong, dan bisa
  berbeda dengan Master RO; perbedaannya sendiri berguna bagi model.

Prompt LLM Tim A tidak memakai modul ini: identitasnya mengikuti data latih Tim A (``tim_a.identity``).
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.services.review.documents import NOT_FOUND, TOR_IDENTITY_FIELDS, RabDocument, TorIdentity


def _coded(code: Any, name: Any) -> str:
    text = " ".join(str(part).strip() for part in (code, name) if part is not None and str(part).strip())
    return text or NOT_FOUND


def identity_block(snapshot: Mapping[str, Any] | None, rab: RabDocument | None, tor: TorIdentity | None) -> str:
    """Blok ``IDENTITAS RO`` untuk prompt: Master RO, volume dari RAB, lalu identitas menurut TOR bila ada."""
    snapshot = snapshot or {}
    volume = rab.volume_ro()[0] if rab is not None else ""
    lines = [
        "IDENTITAS RO (Master RO)",
        f"Program: {_coded(snapshot.get('program_code'), snapshot.get('program_name'))}",
        f"Kegiatan: {_coded(snapshot.get('activity_code'), snapshot.get('activity_name'))}",
        f"KRO: {_coded(snapshot.get('kro_code'), snapshot.get('kro_name'))}",
        f"Rincian Output: {_coded(snapshot.get('ro_code'), snapshot.get('ro_name'))}",
        f"Volume Rincian Output (RAB): {volume or NOT_FOUND}",
    ]
    if tor is not None and tor.values:
        labels = dict(TOR_IDENTITY_FIELDS)
        lines.append("IDENTITAS MENURUT TOR")
        lines += [f"{labels[key]}: {text}" for key, text in tor.values]
    return "\n".join(lines)
