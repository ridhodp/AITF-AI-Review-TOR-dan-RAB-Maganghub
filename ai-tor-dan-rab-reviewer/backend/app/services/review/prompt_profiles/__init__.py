"""Profil prompt Screening 1 Tim B: system prompt serta pertanyaan dan syarat lolos butir bawaan, sesuai adapter.

Setiap adapter dilatih dengan teks prompt tertentu, jadi prompt mengikuti model yang dipakai (``LLM_TEAM_B_MODEL``):

- ``exp05``: ``llm_config.json`` (EXP05), adapter ``allscreen``.
- ``exp06``: ``llm_config_exp06.json`` (EXP06, salinan persis config integrasi Tim B), adapter ``allscreen7des`` (nama
  adapter EXP06 di server vLLM). Sama dengan EXP05 kecuali syarat lolos II.A.1: TOR harus searah dengan dokumen acuan R*.
- ``v84``: ``tor_screen1_v84.json``, adapter ``tor-screen1`` (prompt sebelum allscreen).

``LLM_TEAM_B_PROMPT=auto`` memilih profil yang mencantumkan nama model; model yang tidak tercantum memakai ``exp05``
(perilaku sebelum ada profil) dan tercatat di provenance. ``LLM_TEAM_B_PROMPT=<nama profil>`` memaksa profil itu.
Profil baru: tambahkan file JSON berstruktur sama dengan ``llm_config.json`` (``system.S1`` dan ``s1_checklist``),
daftarkan di ``PROFILES``, dan tambahkan namanya ke ``LLM_TEAM_B_PROMPT`` di ``app.core.config``.
Format pesan (``TOR``/``CHECKLIST``/``<e id>``) sama untuk semua profil.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from app.services.review import llm_config

DEFAULT = "exp05"


@dataclass(frozen=True)
class PromptProfile:
    name: str
    system: str
    texts: dict[tuple[str, str], tuple[str, str]] = field(repr=False)
    adapters: tuple[str, ...]

    @property
    def version(self) -> str:
        """Versi prompt di provenance."""
        return f"tim-b-{self.name}"


def _load(name: str, path: Path, adapters: tuple[str, ...]) -> PromptProfile:
    config = json.loads(path.read_text(encoding="utf-8"))
    return PromptProfile(name, config["system"]["S1"], llm_config.s1_texts(config), adapters)


_HERE = Path(__file__).parent
PROFILES: dict[str, PromptProfile] = {profile.name: profile for profile in (
    _load("exp05", _HERE.parent / "llm_config.json", ("allscreen",)),
    _load("exp06", _HERE / "llm_config_exp06.json", ("allscreen7des",)),
    _load("v84", _HERE / "tor_screen1_v84.json", ("tor-screen1",)),
)}


def profile_for(model: str | None, choice: str = "auto") -> tuple[PromptProfile, bool]:
    """Profil untuk ``model``: ``choice`` bila bukan ``auto``, selain itu profil yang mencantumkan nama model (huruf
    besar/kecil diabaikan). Nilai kedua False bila model tidak dikenal sehingga dipakai profil bawaan."""
    if choice != "auto":
        return PROFILES[choice], True
    wanted = (model or "").strip().lower()
    found = next((profile for profile in PROFILES.values() if wanted in profile.adapters), None)
    return (found, True) if found else (PROFILES[DEFAULT], False)
