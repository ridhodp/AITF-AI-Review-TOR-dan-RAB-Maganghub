"""Perapian hasil parser RAB dengan ``rab_llm_refine`` Tim A (sesudah ``ExtractorRAB.parse_rab``).

Tim A mendeteksi baris yang mencurigakan dengan aturan; tafsiran yang tunggal diterapkan tanpa LLM, beberapa tafsiran
dipilih LLM, dan baris tanpa tafsiran diberi patch oleh LLM. Setiap patch divalidasi ketat (angka tidak pernah diubah) dan
dicatat di ``koreksi_llm``. Modul Tim A dipakai apa adanya; hanya pemanggilan modelnya (``call_llm``) dialihkan ke klien LLM
aplikasi: server Tim A (``LLM_TEAM_A_BASE_URL``) dengan model ``LLM_RAB_REFINE_MODEL`` (Qwen3-8B tanpa adapter), thinking
mati, jawaban dikunci skema JSON, dan batas 1500 token seperti Tim A.

LLM yang gagal atau belum dikonfigurasi tidak menggagalkan ekstraksi: baris itu memakai hasil parser apa adanya.

Tim A mengirim permintaan ke model satu per satu (paling banyak 8 baris per permintaan). Agar tidak saling menunggu,
perapian dijalankan dua kali: putaran pertama hanya merekam permintaan yang akan dikirim Tim A (isinya ditentukan hasil
parser, bukan jawaban sebelumnya), lalu semua permintaan dikirim sekaligus (``LLM_MAX_PARALLEL``); putaran kedua memakai
jawaban itu. Permintaan yang tidak terekam tetap dikirim langsung, jadi rekaman yang meleset hanya memperlambat.
"""
from __future__ import annotations

import copy
import json
import logging
from types import ModuleType
from typing import Any

from app.core.config import get_settings
from app.services.llm.client import LLMClient, LLMError, OpenAICompatibleClient
from app.services.llm.parallel import parallel_map

logger = logging.getLogger(__name__)

MAX_TOKENS = 1500  # sama dengan rab_llm_refine.call_llm


def refine_client() -> LLMClient | None:
    """Klien model perapi RAB, atau ``None`` bila server Tim A atau nama modelnya kosong."""
    settings = get_settings()
    if not settings.LLM_TEAM_A_BASE_URL or not settings.LLM_RAB_REFINE_MODEL:
        return None
    return OpenAICompatibleClient(settings.LLM_TEAM_A_BASE_URL, settings.LLM_TEAM_A_API_KEY, settings.LLM_RAB_REFINE_MODEL,
                                  timeout=settings.LLM_TIMEOUT_SECONDS, max_tokens=MAX_TOKENS, disable_thinking=True, json_schema=True)


Request = tuple[str, str, str]  # system, user, skema JSON (teks)


class _Recorded(Exception):
    """Jawaban putaran perekaman: Tim A mencatatnya sebagai galat lalu lanjut ke permintaan berikutnya."""


def _request(module: ModuleType, messages: list[dict], suspects: list[dict] | None, schema: dict | None) -> Request:
    return messages[0]["content"], messages[1]["content"], json.dumps(schema or module.patch_schema(suspects))


def _prefetch(module: ModuleType, result: dict[str, Any], client: LLMClient) -> dict[Request, Any]:
    """Jawaban (teks atau galat) untuk setiap permintaan yang akan dikirim perapian Tim A, diminta sekaligus."""
    requests: list[Request] = []

    def record(messages: list[dict], suspects: list[dict] | None, timeout: int = 120, schema: dict | None = None) -> dict:
        requests.append(_request(module, messages, suspects, schema))
        raise _Recorded("direkam")

    module.call_llm = record
    try:
        module.refine(copy.deepcopy(result))
    except Exception:
        logger.exception("Perekaman permintaan perapian RAB gagal; permintaan dikirim satu per satu")
        return {}

    def ask(request: Request) -> Any:
        system, user, schema = request
        try:
            return client.complete(system, user, json.loads(schema))
        except Exception as exc:  # galat diteruskan ke Tim A pada putaran kedua, seperti bila dipanggil langsung
            return exc

    return dict(zip(requests, parallel_map(ask, requests, get_settings().LLM_MAX_PARALLEL)))


def refine_rab(module: ModuleType, result: dict[str, Any], warnings: list[str], client: LLMClient | None = None) -> dict[str, Any]:
    """Hasil ``parse_rab`` yang sudah dirapikan (salinan; ``result`` tidak diubah), dengan jejak di ``koreksi_llm``.

    ``module``: ``rab_llm_refine`` Tim A. Bila perapian gagal seluruhnya, ``result`` dikembalikan apa adanya.
    """
    answers: dict[Request, Any] = {}

    def call_llm(messages: list[dict], suspects: list[dict] | None, timeout: int = 120, schema: dict | None = None) -> dict:
        if client is None:
            raise LLMError("Model perapi RAB belum dikonfigurasi")
        request = _request(module, messages, suspects, schema)
        text = answers[request] if request in answers else client.complete(request[0], request[1], json.loads(request[2]))
        if isinstance(text, Exception):
            raise text
        return module._parse_content(text)

    original = module.call_llm
    try:
        if client is not None:
            answers = _prefetch(module, result, client)
        module.call_llm = call_llm  # choose_with_llm dan refine memanggil call_llm milik modul
        refined = module.refine(copy.deepcopy(result))
    except Exception:
        logger.exception("Perapian RAB gagal")
        warnings.append("RAB: perapian baris gagal; hasil parser dipakai apa adanya")
        return result
    finally:
        module.call_llm = original
    log = refined.get("koreksi_llm") or {}
    if log.get("dipanggil"):
        log["model"] = client.model if client is not None else None  # Tim A mengisinya dari LLM_MODEL
    if log.get("galat") and client is not None:  # tanpa model yang dikonfigurasi, LLM memang sengaja tidak dipakai
        warnings.append(f"RAB: {len(log['galat'])} panggilan LLM untuk merapikan baris gagal; baris itu memakai hasil parser apa adanya")
    return refined
