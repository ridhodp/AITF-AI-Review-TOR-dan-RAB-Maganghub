"""Penilaian butir TOR I.M sampai I.R oleh LLM Tim A.

Model di-fine-tune dengan format prompt yang tetap (dataset ``train``): satu panggilan per bagian TOR dengan
semua butir bagian itu, jawaban JSON ``{kode: {logis, alasan, saran}}``. Prompt di sini disusun sama persis
dengan "Lampiran Prompt Model I.M-I.R" Tim A versi 1.1; mengubah kata-katanya menjauhkan model dari yang pernah
dipelajarinya. Kegiatan, Rincian Output, dan volumenya diisi dari hasil parsing TOR (identitas), seperti spesifikasi
itu; bila tidak terbaca, dari Master RO pengajuan (kegiatan, RO) dan RAB (volume). Bagian Biaya membawa "Total Biaya
RAB" sebagai data pembanding: alokasi dana RAB, sama dengan data latih Tim A (bukan jumlah total tabel RAB, yang tidak
selalu tercantum).

Jawaban dipaksa mengikuti skema JSON (``answer_schema``) di server LLM: model kecil ini kadang menutup objek terlalu
cepat atau menambah nama butir pada kuncinya.

Bila ekstraksi membawa bahan Tim A (``TorDocument.tim_a``, dari ``tor_rab_checklist`` Tim A), pesan user yang dikirim
adalah pesan Tim A apa adanya, dan butir diputus dengan aturan gabungan Tim A (``merge_results``): butir yang judulnya
tidak terdeteksi atau isinya kosong tidak dinilai model; induk I.M.1/I.O.1 hanya Sesuai bila judulnya ada, model menilai
logis, semua sub-bagiannya Sesuai, dan sub-bagian itu berada di dalam induk; I.Q tidak Sesuai bila total biaya TOR berbeda
dengan alokasi dana RAB atau alokasi itu tidak tersedia (``cek_biaya_rab``). Tanpa bahan itu (hasil ekstraksi lama),
prompt disusun dari bagian TOR seperti sebelumnya.

Hasil dipetakan ke ``ResultItem``: ``logis`` -> status, ``alasan`` -> penjelasan, ``saran`` -> saran perbaikan.
Bukti = kutipan di dalam ``alasan`` (petik apa pun) yang ada di teks bagian; bila tidak ada, potongan alasan minimal
``FRAGMENT_MIN_WORDS`` kata yang persis ada di TOR (model sering mengutip tanpa petik). Butir "Sesuai" tanpa bukti
tetap "Sesuai" dengan ``needs_check`` agar ROCAN memeriksanya sendiri. Butir induk berbukti anak-anaknya.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Sequence

from app.schemas.result import ERROR_STATUS
from app.core.config import get_settings
from app.services.llm import InvalidAnswer, LLMClient, LLMError, ask, merge_traces, parallel_map
from app.services.review.answer import NEEDS_CHECK, normalize, parse_answer
from app.services.review.documents import (NOT_FOUND, RabDocument, TimAField, TimAMaterial, TorDocument, TorIdentity, plain_for_tim_a,
                                           rupiah)
from app.services.review.tim_a_criteria import TIM_A_CRITERIA

logger = logging.getLogger(__name__)

PROMPT_VERSION = "tim-a-v1.2"  # v1.2: pesan dan aturan gabungan dari tor_rab_checklist Tim A
RAB_BAGIAN = "I.Q"  # bagian Biaya: membandingkan total biaya TOR dengan alokasi dana RAB ("Total Biaya RAB" di prompt)
RAB_TOTAL_MISSING = "tidak tersedia (RAB tidak dilampirkan)"  # sama dengan data latih (rab_block Tim A)
MAX_CONTENT_CHARS = 12_000  # data latih berisi bagian sampai ~12 ribu karakter
MISSING_SECTION = "-"  # bagian yang tidak ada di TOR ditulis "-" pada data latih (210 contoh)
QUOTE_MIN_CHARS = 8
# Batas panjang di skema JSON jawaban: server LLM menghentikan teks yang berulang tanpa henti (model kecil kadang looping
# sampai LLM_MAX_TOKENS habis). Jauh di atas jawaban normal (alasan 1-3 kalimat, saran satu kalimat).
MAX_ALASAN_CHARS = 800
MAX_SARAN_CHARS = 500
FRAGMENT_MIN_WORDS = 6  # potongan alasan tanpa petik baru dianggap kutipan bila sepanjang ini; frasa umum lebih pendek
_QUOTED = re.compile(r"'([^'\n]+)'|\"([^\"\n]+)\"|\u2018([^\u2019\n]+)\u2019|\u201c([^\u201d\n]+)\u201d")
_EDGE = " .,;:!?()'\"\u2018\u2019\u201c\u201d"

_HEADER = ("Anda penilai TOR/KAK (Kerangka Acuan Kerja) Kementerian Komunikasi dan Digital berdasarkan checklist reviu "
           "PMK 41/2026. Nilai bagian {title} pada TOR berikut.")
_TERMS = "RO = Rincian Output, yaitu barang/jasa yang dihasilkan kegiatan (lihat identitas); volume = jumlah dan satuan RO."
_TERMS_RAB = "RAB = Rencana Anggaran Biaya; "  # hanya bagian Biaya
_TERMS_KL = (" K/L = Kementerian/Lembaga, di sini Kementerian Komunikasi dan Digital. Internal K/L = unit kerja, pegawai, atau satker "
             "di lingkungan kementerian; eksternal K/L = pihak di luar kementerian, misalnya K/L lain, pemerintah daerah, "
             "masyarakat, pelaku usaha, atau lembaga pendidikan.")
_RULES = (
    "Ketentuan:\n"
    "- Nilai isi terhadap kriteria saja, bukan gaya bahasa, ejaan, atau panjang. [MASKED ...] dihitung sebagai isi. "
    "Tabel sama sahnya dengan paragraf.\n"
    "- Tabel rusak sehingga kriteria tak bisa dinilai: logis false, alasan \"Tabel tidak terbaca.\", "
    "saran \"Perbaiki struktur tabel.\"\n"
    "- Bila RO \"(tidak ditemukan)\", nilai keterkaitan dari nama kegiatan dan sebut hal ini di alasan.\n"
    "- Alasan 1-3 kalimat dengan kutipan bukti 5-10 kata persis dari isi bagian dalam petik tunggal '...'. "
    "Saran: satu kalimat perbaikan bila tidak logis, \"\" bila logis. Bahasa Indonesia baku.\n"
    "Jawab HANYA satu objek JSON berkunci kode butir sesuai urutan \"Butir dinilai\": "
    "{\"<kode>\": {\"logis\": true/false, \"alasan\": \"...\", \"saran\": \"...\"}}."
)
_PARENT_RULE = "LOGIS hanya bila"
_CODE = re.compile(r"I\.[A-Z](?:\.\d)?")


def _is_parent(entry: dict[str, Any]) -> bool:
    return entry["rule"].startswith(_PARENT_RULE)


def groups() -> dict[str, list[str]]:
    """``bagian`` -> kode checklist butirnya, urut seperti di data latih: anak dulu, induk terakhir."""
    result: dict[str, list[str]] = {}
    for code, entry in TIM_A_CRITERIA.items():
        result.setdefault(entry["bagian"], []).append(code)
    return {bagian: sorted(codes, key=lambda c: (_is_parent(TIM_A_CRITERIA[c]), c)) for bagian, codes in result.items()}


def bagian_title(bagian: str) -> str:
    """Judul bagian di prompt: nama butir induk, atau butir tunggalnya."""
    codes = groups()[bagian]
    return TIM_A_CRITERIA[codes[-1]]["name"]


def system_prompt(bagian: str) -> str:
    codes = groups()[bagian]
    lines = []
    for code in codes:
        entry = TIM_A_CRITERIA[code]
        text = f"{entry['description']}. {entry['rule']}" if entry["description"] else entry["rule"]
        lines.append(f"- {entry['tim_a_code']} {entry['name']}: {text}")
        lines += [f"- {note}" for note in entry.get("notes", ())]
    terms = "Istilah: " + (_TERMS_RAB if bagian == RAB_BAGIAN else "") + _TERMS + (_TERMS_KL if bagian == "I.N" else "")
    return "\n".join([_HEADER.format(title=bagian_title(bagian)), terms, "Kriteria:", *lines, _RULES])


def user_prompt(bagian: str, kegiatan: str, ro: str, volume: str, content: str, rab_total: str = RAB_TOTAL_MISSING) -> str:
    """``rab_total`` ("Total Biaya RAB" = alokasi dana RAB, lihat ``rab_total()``) hanya dipakai bagian Biaya."""
    codes = groups()[bagian]
    judged = ", ".join(f"{TIM_A_CRITERIA[c]['tim_a_code']} {TIM_A_CRITERIA[c]['name']}" for c in codes)
    text = (f"Kegiatan: {kegiatan}\nRincian Output: {ro}\nVolume Rincian Output: {volume}\n\n"
            f"Butir dinilai: {judged}\n\nBagian: {bagian_title(bagian)}\n{content}")
    if bagian == RAB_BAGIAN:
        text += rab_block(rab_total)
    return text


def rab_block(rab_total: str) -> str:
    """Blok pembanding di akhir pesan I.Q, sama dengan ``rab_block`` Tim A."""
    return f"\n\nData Pembanding RAB (hasil ekstraksi RAB, bukan isi TOR):\nTotal Biaya RAB: {rab_total}"


_ANSWER_ITEM = {
    "type": "object",
    "properties": {"logis": {"type": "boolean"}, "alasan": {"type": "string", "maxLength": MAX_ALASAN_CHARS},
                   "saran": {"type": "string", "maxLength": MAX_SARAN_CHARS}},
    "required": ["logis", "alasan", "saran"], "additionalProperties": False,
}


def answer_schema(bagian: str, codes: Sequence[str] | None = None) -> dict[str, Any]:
    """Skema JSON jawaban satu bagian: tepat kunci butir ``Butir dinilai`` (kode model), masing-masing logis/alasan/saran."""
    codes = list(codes) if codes is not None else [TIM_A_CRITERIA[code]["tim_a_code"] for code in groups()[bagian]]
    return {"type": "object", "properties": {code: _ANSWER_ITEM for code in codes}, "required": codes,
            "additionalProperties": False}


def identity(snapshot: dict[str, Any], rab: RabDocument | None, tor_identity: TorIdentity | None = None) -> tuple[str, str, str]:
    """``(kegiatan, RO, volume)``: dari identitas TOR hasil parsing; cadangannya Master RO pengajuan dan volume RAB."""
    parsed = dict(tor_identity.values) if tor_identity else {}
    kegiatan = parsed.get("kegiatan") or (snapshot.get("activity_name") or "").strip() or NOT_FOUND
    ro = parsed.get("rincian_output") or (snapshot.get("ro_name") or "").strip() or NOT_FOUND
    if parsed.get("volume"):
        volume = " ".join(part for part in (parsed["volume"], parsed.get("satuan")) if part)
    else:
        volume = rab.volume_ro()[0] if rab is not None else NOT_FOUND
    return kegiatan, ro, volume


def rab_total(rab: RabDocument | None) -> str:
    """"Total Biaya RAB" untuk bagian Biaya: alokasi dana RAB, atau "tidak tersedia".

    Tim A melatih model dengan alokasi dana. Jumlah total tabel RAB tidak dipakai, juga tidak sebagai cadangan:
    RAB tanpa alokasi dana dinilai "tidak tersedia".
    """
    allocation = rab.allocation() if rab is not None else None
    return rupiah(allocation) if allocation is not None else RAB_TOTAL_MISSING


# ---------------------------------------------------------------------------
# Membaca jawaban model
# ---------------------------------------------------------------------------

def _fragments(reason: str, haystack: str) -> list[str]:
    """Potongan terpanjang alasan (minimal ``FRAGMENT_MIN_WORDS`` kata, tidak bertumpuk) yang persis ada di teks."""
    words, found, start = reason.split(), [], 0
    while start + FRAGMENT_MIN_WORDS <= len(words):
        for end in range(len(words), start + FRAGMENT_MIN_WORDS - 1, -1):
            fragment = " ".join(words[start:end]).strip(_EDGE)
            if normalize(fragment) in haystack:
                found.append(fragment)
                start = end
                break
        else:
            start += 1
    return found


def verified_quotes(reason: str, content: str) -> list[str]:
    """Bukti pada alasan yang benar-benar ada di teks bagian (spasi, tanda hubung, dan huruf besar dinormalkan).

    Kutipan berpetik (``'...'``, ``"..."``, petik miring) lebih dulu; bila tidak ada yang cocok, potongan alasan tanpa
    petik (``_fragments``).
    """
    haystack = normalize(content)
    quotes = [next(group for group in match.groups() if group is not None).strip(_EDGE) for match in _QUOTED.finditer(reason)]
    matched = [q for q in dict.fromkeys(quotes) if len(q) >= QUOTE_MIN_CHARS and normalize(q) in haystack]
    return matched or _fragments(reason, haystack)


def _error(item: dict[str, Any], reason: str) -> dict[str, Any]:
    return {"item_id": item["item_id"], "status": ERROR_STATUS, "explanation": "", "recommendation": "",
            "evidence": [], "calculation": None, "error_reason": reason}


def _verdict(item: dict[str, Any], answer: Any, content: str) -> dict[str, Any]:
    if not isinstance(answer, dict) or not isinstance(answer.get("logis"), bool) or not isinstance(answer.get("alasan"), str):
        return _error(item, "Jawaban model untuk butir ini tidak sesuai format")
    quotes = verified_quotes(answer["alasan"], content)
    result = {
        "item_id": item["item_id"], "status": "Sesuai" if answer["logis"] else "Tidak Sesuai atau perlu revisi",
        "explanation": answer["alasan"].strip(), "recommendation": str(answer.get("saran") or "").strip(),
        "evidence": [{"source": "tor", "quote": quote} for quote in quotes], "calculation": None, "error_reason": None,
    }
    if answer["logis"] and not quotes:
        # Model 4B ini sering meringkas alih-alih mengutip: penilaiannya dipakai, tetapi ROCAN diminta memeriksanya.
        result["needs_check"] = NEEDS_CHECK
    return result


def _children(entry: dict[str, Any]) -> set[str]:
    return set(_CODE.findall(entry["rule"]))


def _enforce_parents(results: dict[str, dict[str, Any]], by_tim_a_code: dict[str, dict[str, Any]]) -> None:
    """Butir induk hanya logis bila semua anaknya logis; aturan ini pasti, jadi tidak bergantung pada model.

    Induk tidak mengutip TOR (ia menilai anak-anaknya), jadi induk yang "Sesuai" berbukti anak-anaknya dan perlu
    diperiksa ROCAN hanya bila ada anak yang perlu diperiksa.
    """
    for code, entry in TIM_A_CRITERIA.items():
        item = by_tim_a_code.get(entry["tim_a_code"])
        if not _is_parent(entry) or item is None or results[item["item_id"]]["status"] != "Sesuai":
            continue
        result = results[item["item_id"]]
        kids = {child: results[kid["item_id"]] for child in sorted(_children(entry)) if (kid := by_tim_a_code.get(child))}
        failing = [child for child, kid in kids.items() if kid["status"] != "Sesuai"]
        if failing:
            result["status"] = "Tidak Sesuai atau perlu revisi"
            result["explanation"] += f" (Butir {', '.join(failing)} belum memenuhi, sehingga butir ini belum memenuhi.)"
            result.pop("needs_check", None)
        elif kids:
            result["evidence"] = result["evidence"] or [evidence for kid in kids.values() for evidence in kid["evidence"]]
            result.pop("needs_check", None)
            if any(kid.get("needs_check") for kid in kids.values()):
                result["needs_check"] = NEEDS_CHECK


# ---------------------------------------------------------------------------
# Satu bagian dan seluruh item
# ---------------------------------------------------------------------------

def content_for(bagian: str, tor: TorDocument) -> tuple[str, bool]:
    """Isi bagian untuk prompt dan apakah terpotong. Bagian yang tidak ditemukan ditulis ``-`` seperti data latih."""
    keys = {key for code in groups()[bagian] for key in TIM_A_CRITERIA[code]["tor_sections"]}
    selection = tor.select(keys, max_chars=MAX_CONTENT_CHARS)
    if selection.fallback:
        return MISSING_SECTION, False
    return "\n\n".join(plain_for_tim_a(section.text) for section in selection.sections), selection.truncated


# ---------------------------------------------------------------------------
# Bahan dan aturan gabungan Tim A (tor_rab_checklist)
# ---------------------------------------------------------------------------

NOT_MET = "Tidak Sesuai atau perlu revisi"


def _not_met(item: dict[str, Any], reason: str, advice: str) -> dict[str, Any]:
    return {"item_id": item["item_id"], "status": NOT_MET, "explanation": reason, "recommendation": advice,
            "evidence": [], "calculation": None, "error_reason": None}


def _rule_result(item: dict[str, Any], field: TimAField | None, label: str) -> dict[str, Any] | None:
    """Keputusan aturan Tim A untuk butir yang tidak dikirim ke model; ``None`` bila butir ini dinilai model."""
    if field is not None and field.judged:
        return None
    if field is not None and field.label_found:
        return _not_met(item, f'Label {label} ditemukan, tetapi isinya kosong atau "-".', f"Lengkapi isi {label}.")
    if field is not None and field.present:
        return _not_met(item, f"Informasi terkait {label} ditemukan di TOR, tetapi label/judul {label} tidak ada, "
                              "sehingga butir ini tidak dinilai model.", f"Cantumkan bagian {label} dengan judul yang jelas.")
    return _not_met(item, f"Label atau bagian {label} tidak terdeteksi di TOR.", f"Tambahkan bagian {label} dengan judul yang jelas.")


def _lenient(answer: dict[str, Any], codes: Sequence[str]) -> dict[str, Any]:
    """Seperti ``parse_unit_answer`` Tim A: jawaban tanpa kunci kode berlaku untuk semua butir; ``logis`` berupa teks dibaca."""
    if "logis" in {str(key).strip().lower() for key in answer}:
        answer = {code: answer for code in codes}
    words = {"true": True, "false": False, "logis": True, "tidak logis": False}
    fixed = {}
    for code, value in answer.items():
        if isinstance(value, dict):
            value = {str(key).strip().lower(): part for key, part in value.items()}
            if isinstance(value.get("logis"), str):
                value["logis"] = words.get(value["logis"].strip().lower(), value["logis"])
        fixed[code] = value
    return fixed


def _parent_result(item: dict[str, Any], field: TimAField | None, label: str, own: dict[str, Any] | None,
                   kids: dict[str, dict[str, Any]], kid_fields: dict[str, TimAField | None]) -> dict[str, Any]:
    """Induk I.M.1/I.O.1 menurut ``merge_results`` Tim A.

    ``own``: penilaian model untuk induk (``None`` bila model tidak dipanggil). Galat sub-bagian atau jawaban induk yang
    tidak terbaca ("Perlu Dicek" di Tim A) menjadi galat, kecuali induk sudah pasti tidak memenuhi.
    """
    if field is None or not field.label_found or not field.present:
        return _not_met(item, f"Label atau bagian {label} tidak terdeteksi di TOR.", f"Tambahkan bagian {label} dengan judul yang jelas.")
    reasons, advice, evidence = [], [], []
    if own is not None and own["status"] == NOT_MET:
        reasons.append(own["explanation"])
        advice.append(own["recommendation"])
        evidence = own["evidence"]
    names = {code: (kid_fields.get(code).label if kid_fields.get(code) else code) for code in kids}
    bad = [names[code] for code, kid in kids.items() if kid["status"] == NOT_MET]
    pending = [names[code] for code, kid in kids.items() if kid["status"] == ERROR_STATUS]
    outside = [names[code] for code, kid_field in kid_fields.items() if kid_field and kid_field.label_found and kid_field.inside_parent is False]
    if bad:
        reasons.append(f"Sub-bagian yang belum memenuhi: {', '.join(bad)}.")
        advice.append(f"Perbaiki {', '.join(bad)}.")
    if outside:
        reasons.append(f"{' dan '.join(outside)} ditemukan di luar {label}.")
        advice.append(f"Pindahkan {' dan '.join(outside)} ke dalam {label}.")
    if reasons:
        result = _not_met(item, " ".join(r for r in reasons if r), " ".join(a for a in advice if a))
        result["evidence"] = evidence
        return result
    if own is None or own["status"] == ERROR_STATUS:
        return _error(item, (own or {}).get("error_reason") or "Model tidak menjawab butir ini")
    if pending:
        return _error(item, f"Sub-bagian yang belum dapat dinilai: {', '.join(pending)}.")
    sub = " serta ".join(names.values())
    result = dict(own)
    result["explanation"] = " ".join(x for x in (own["explanation"], f"Sub-bagian {sub} memenuhi dan berada di dalam {label}.") if x)
    result["evidence"] = own["evidence"] or [evidence for kid in kids.values() for evidence in kid["evidence"]]
    result.pop("needs_check", None)
    if any(kid.get("needs_check") for kid in kids.values()):
        result["needs_check"] = NEEDS_CHECK
    return result


def _check_cost(result: dict[str, Any], tor_cost: int | None, allocation: int | float | None) -> None:
    """``cek_biaya_rab`` Tim A: total biaya TOR berbeda dengan alokasi dana RAB, atau alokasi itu tidak tersedia, berarti I.Q
    tidak memenuhi (menimpa penilaian model)."""
    def fail(note: str, advice: str) -> None:
        explanation = result["explanation"] if result["status"] != ERROR_STATUS else ""
        result.update(status=NOT_MET, explanation=" ".join(x for x in (explanation, note) if x), recommendation=advice,
                      error_reason=None)
        result.pop("needs_check", None)

    if allocation and tor_cost:
        if int(tor_cost) != int(allocation):
            fail(f"Biaya di TOR {rupiah(tor_cost)} berbeda dengan total RAB {rupiah(allocation)}.",
                 f"Samakan nilai biaya di TOR dengan total RAB ({rupiah(allocation)}) atau perbarui RAB.")
    elif not allocation and result["status"] != NOT_MET:
        fail("Total Biaya RAB tidak tersedia (RAB tidak dilampirkan atau RO tidak cocok), sehingga total biaya TOR tidak dapat "
             "dicocokkan.", "Lampirkan RAB dengan Rincian Output yang sama agar total biayanya dapat dicocokkan dengan TOR.")


def review_group_tim_a(bagian: str, items: Sequence[dict[str, Any]], material: TimAMaterial, tor: TorDocument,
                       rab: RabDocument | None, client: LLMClient, trace: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Satu bagian dengan bahan Tim A: pesan user Tim A apa adanya, lalu aturan gabungan ``merge_results`` Tim A.

    Semua butir bagian dinilai (juga yang dinonaktifkan, karena induk bergantung pada anaknya); yang dikembalikan hanya
    butir aktif.
    """
    codes = [TIM_A_CRITERIA[code]["tim_a_code"] for code in groups()[bagian]]
    by_code = {TIM_A_CRITERIA[item["display_code"]]["tim_a_code"]: item for item in items}
    entries = {TIM_A_CRITERIA[code]["tim_a_code"]: TIM_A_CRITERIA[code] for code in groups()[bagian]}
    stand_in = {code: by_code.get(code) or {"item_id": code} for code in codes}
    labels = {code: (material.field(code).label if material.field(code) else entries[code]["name"]) for code in codes}
    parents = [code for code in codes if _is_parent(entries[code])]
    results: dict[str, dict[str, Any]] = {}
    for code in codes:
        if code not in parents and (decided := _rule_result(stand_in[code], material.field(code), labels[code])) is not None:
            results[code] = decided
    asked = [code for code in codes if code not in results and (code not in parents or _parent_judgeable(material.field(code)))]
    answers: dict[str, dict[str, Any]] = {}
    unit = material.unit_for(codes)
    allocation = rab.allocation() if rab is not None else None
    compared = rupiah(allocation) if allocation is not None else RAB_TOTAL_MISSING
    if asked and unit is None:
        answers = {code: _error(stand_in[code], "Bahan prompt Tim A untuk bagian ini tidak tersedia") for code in asked}
    elif asked:
        content = unit.content

        def read(raw: str) -> None:
            try:
                answer = _lenient(parse_answer(raw), unit.codes)
            except ValueError as exc:
                logger.warning("Jawaban Tim A bagian %s bukan JSON yang valid", bagian)
                raise InvalidAnswer("Jawaban model bukan JSON yang valid") from exc
            for code in asked:
                answers[code] = (_verdict(stand_in[code], answer[code], content) if code in answer
                                 else _error(stand_in[code], "Model tidak menjawab butir ini"))
            unanswered = [code for code in asked if answers[code]["status"] == ERROR_STATUS]
            if unanswered:
                raise InvalidAnswer(f"Butir {', '.join(unanswered)} belum terjawab dengan sah")

        message = unit.message + (rab_block(compared) if RAB_BAGIAN in unit.codes else "")
        attempts = trace.setdefault(f"Tim A {bagian}", []) if trace is not None else None

        def notes() -> dict[str, Any]:
            extra = {"total_biaya_rab": compared, "biaya_tor": material.tor_cost} if bagian == RAB_BAGIAN else {}
            return {"sumber_prompt": "tor_rab_checklist", **extra}

        try:
            ask(client, system_prompt(bagian), message, read, f"Tim A bagian {bagian}", attempts, notes,
                schema=answer_schema(bagian, unit.codes))
        except (LLMError, InvalidAnswer) as exc:
            for code in asked:
                answers.setdefault(code, _error(stand_in[code], str(exc)))
    for code in codes:
        if code not in parents and code not in results:
            results[code] = answers[code]
    for code in parents:
        kids = {kid: results[kid] for kid in sorted(_children(entries[code])) if kid in results}
        results[code] = _parent_result(stand_in[code], material.field(code), labels[code], answers.get(code), kids,
                                       {kid: material.field(kid) for kid in kids})
    if RAB_BAGIAN in results:
        _check_cost(results[RAB_BAGIAN], material.tor_cost, allocation)
    for result in results.values():
        for evidence in result["evidence"]:
            if evidence.get("quote"):  # model kadang menulis kutipan huruf kecil semua
                evidence["quote"] = tor.cased(evidence["quote"])
            if page := tor.page_of(evidence.get("quote")):
                evidence["page"] = page
            tor.mark_figure(evidence)
    return [results[code] for code in codes if code in by_code]


def _parent_judgeable(field: TimAField | None) -> bool:
    """Induk dinilai model bila judulnya terdeteksi dan isinya ada (``merge_results`` memakai jawaban induk saat itu)."""
    return field is not None and field.label_found and field.present


def review_group(bagian: str, items: Sequence[dict[str, Any]], tor: TorDocument, snapshot: dict[str, Any],
                 rab: RabDocument | None, client: LLMClient, trace: dict[str, Any] | None = None,
                 tor_identity: TorIdentity | None = None) -> list[dict[str, Any]]:
    """Nilai butir aktif satu bagian dengan satu panggilan model (diulang hanya bila panggilannya gagal, ``llm.ask``).

    Butir yang tidak dijawab dengan sah (kunci hilang, format salah) menjadi error untuk butir itu saja.
    ``trace``: "Tim A <bagian>" -> jawaban mentah dan masalahnya, untuk ``provenance``.
    """
    if tor.tim_a is not None:
        return review_group_tim_a(bagian, items, tor.tim_a, tor, rab, client, trace)
    content, truncated = content_for(bagian, tor)
    kegiatan, ro, volume = identity(snapshot, rab, tor_identity)
    if truncated:
        logger.info("Bagian %s dipotong menjadi %d karakter", bagian, MAX_CONTENT_CHARS)
    by_code = {TIM_A_CRITERIA[item["display_code"]]["tim_a_code"]: item for item in items}
    results: dict[str, dict[str, Any]] = {}

    def read(raw: str) -> None:
        try:
            answer = parse_answer(raw)
        except ValueError as exc:
            logger.warning("Jawaban Tim A bagian %s bukan JSON yang valid", bagian)
            raise InvalidAnswer("Jawaban model bukan JSON yang valid") from exc
        for tim_a_code, item in by_code.items():
            results[item["item_id"]] = (_verdict(item, answer[tim_a_code], content) if tim_a_code in answer
                                        else _error(item, "Model tidak menjawab butir ini"))
        unanswered = [code for code, item in by_code.items() if results[item["item_id"]]["status"] == ERROR_STATUS]
        if unanswered:  # dicatat di provenance; butir lain tetap dipakai
            raise InvalidAnswer(f"Butir {', '.join(unanswered)} belum terjawab dengan sah")

    attempts = trace.setdefault(f"Tim A {bagian}", []) if trace is not None else None
    compared = rab_total(rab)
    notes = (lambda: {"total_biaya_rab": compared, "sumber": "alokasi_dana"}) if bagian == RAB_BAGIAN else None
    try:
        ask(client, system_prompt(bagian), user_prompt(bagian, kegiatan, ro, volume, content, compared), read,
            f"Tim A bagian {bagian}", attempts, notes, schema=answer_schema(bagian))
    except (LLMError, InvalidAnswer) as exc:
        # Butir yang tidak terbaca (panggilan gagal, jawaban bukan JSON) memakai alasan galat itu;
        # butir yang terbaca tetap membawa hasil atau alasannya sendiri.
        for item in items:
            results.setdefault(item["item_id"], _error(item, str(exc)))
    _enforce_parents(results, by_code)
    for result in results.values():  # halaman kutipan yang sudah terbukti ada di TOR, untuk tombol "Lihat hal."
        for evidence in result["evidence"]:
            if evidence.get("quote"):  # model kadang menulis kutipan huruf kecil semua
                evidence["quote"] = tor.cased(evidence["quote"])
            if page := tor.page_of(evidence.get("quote")):
                evidence["page"] = page
            tor.mark_figure(evidence)
    return [results[item["item_id"]] for item in items]


def review_tim_a(items: Sequence[dict[str, Any]], tor: TorDocument, snapshot: dict[str, Any], rab: RabDocument | None,
                 client: LLMClient | None, trace: dict[str, Any] | None = None,
                 tor_identity: TorIdentity | None = None) -> list[dict[str, Any]]:
    """Nilai semua butir Tim A yang aktif; satu panggilan per bagian. Butir lain diabaikan."""
    pending: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        entry = TIM_A_CRITERIA.get(item.get("display_code") or "")
        if entry is not None and item.get("enabled", True):
            pending.setdefault(entry["bagian"], []).append(item)
    if client is None:
        return [_error(item, "LLM Tim A belum dikonfigurasi") for group in pending.values() for item in group]

    def judge(entry: tuple[str, list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        local: dict[str, Any] = {}  # jejak sendiri per bagian: thread tidak menulis ke dict yang sama
        bagian, group = entry
        return review_group(bagian, group, tor, snapshot, rab, client, local, tor_identity), local

    done = parallel_map(judge, list(pending.items()), get_settings().LLM_MAX_PARALLEL)
    merge_traces(trace, (local for _, local in done))
    return [result for results, _ in done for result in results]
