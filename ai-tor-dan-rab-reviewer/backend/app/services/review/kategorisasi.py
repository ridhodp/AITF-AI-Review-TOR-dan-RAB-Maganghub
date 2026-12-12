"""Pengecekan kategori RO (Screening 2) dengan format prompt S2 adapter Tim B (EXP05, ``llm_config.json``).

Satu inference per jendela TOR menilai semua kategori strategis sekaligus. Pesan dirakit ``prompt_v84.msgs_s2``;
system prompt dan baris BUKAN CIRI dari ``llm_config.json`` (``llm_config.SYSTEM_S2``)::

    TOR <kode RO>
    KATEGORI (urut):
    K1 <nama>: <ciri>. Contoh: <contoh>
    K2 <nama>: <ciri>.
    SISA: K4 <nama>: <ciri>. Contoh: <contoh>   (ciri dan contoh hanya bila diisi)
    BUKAN CIRI: ...
    [JENDELA i/k: ...]
    <e id="T1" s="<bagian TOR>">...</e>
    <e id="R1" s="<dokumen acuan>"><bagian>: ...</e>

Jawaban: ``{"ciri":{"K1":{"ada":false,"bukti":[]},...},"alasan":"...","kategori":"K2"}``. Bukti hanya ``T*`` (dokumen
acuan bukan bukti) dan diperiksa seperti bukti Screening 1; ``ada=true`` tanpa bukti TOR yang lolos pemeriksaan membuat
jawaban tidak bisa dipakai. Kategori akhir diputuskan kode, bukan ``kategori`` dari model: kategori pertama dalam urutan
yang cirinya ada di salah satu jendela (OR), selain itu kategori cadangan. Jendela diproses berurutan dan berhenti
begitu kategori pertama terbukti.

Nama, ciri (``traits``, digabung "; "), contoh RO (``example``), dan jenis dokumen acuan diisi ROCAN di halaman
Kategori. Kode di prompt adalah nomor tampilan (``display_code``), sama dengan yang dilihat ROCAN. Salinan kategori
dari run sebelum migrasi 0019 masih memakai ``criteria``.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Mapping, Sequence

from app.core.config import get_settings
from app.schemas.result import ERROR_STATUS
from app.services.llm import InvalidAnswer, LLMClient, LLMError, ask, get_llm_client
from app.services.review import llm_config, prompt_v84, tim_b
from app.services.review.answer import parse_answer
from app.services.review.documents import TorDocument
from app.services.review.references import Reference
from app.services.review.tim_b_aspects import Aspect

logger = logging.getLogger(__name__)

# System prompt dan baris BUKAN CIRI dari llm_config.json (EXP05), sama dengan data latih adapter allscreen. Yang dikirim
# ke model adalah ``system_prompt(kategori)``: sama persis dengan teks ini selama kategori latih aktif dan urutannya default.
SYSTEM_PROMPT = llm_config.SYSTEM_S2
_CATEGORY_CODE = re.compile(r"\bK\d+\b")
_CLAUSE_END = re.compile(r"(\. |; )")
PROMPT_VERSION = "kategori-s2-exp05"
NOT_A_TRAIT = llm_config.NOT_A_TRAIT
_MAX_EXPLANATION = 5_000
_ITEM = {"item_id": "kategorisasi", "display_code": "S2", "applies_to": "tor", "evidence_requirements": {"tor_sections": []}}


def trait_lines(category: Mapping[str, Any]) -> list[str]:
    """Ciri satu kategori (``traits``; salinan lama: ``criteria[].question`` dipecah pada " / ")."""
    if "traits" in category:
        return [str(trait).strip() for trait in category.get("traits") or [] if str(trait).strip()]
    lines = []
    for row in category.get("criteria") or []:
        lines += [part.strip() for part in str(row.get("question") or "").split(" / ") if part.strip()]
    return lines


def example(category: Mapping[str, Any]) -> str:
    """Contoh RO (``example``; salinan lama: ``criteria[].detail`` digabung)."""
    if "example" in category:
        return str(category.get("example") or "").strip()
    return " ".join(str(row.get("detail") or "").strip() for row in category.get("criteria") or [] if str(row.get("detail") or "").strip())


def label(category: Mapping[str, Any]) -> str:
    """Nomor yang dilihat ROCAN (K4 untuk kategori baru sebelum cadangan), bukan kode tersimpan."""
    return str(category.get("display_code") or category["code"])


def system_prompt(categories: Sequence[Mapping[str, Any]]) -> str:
    """System prompt S2 llm_config untuk kategori yang dinilai, dengan kode mengikuti urutan ROCAN.

    Baris aturan yang menyebut kode kategori (mis. "- K1 ada bila RO itu sendiri wajib ...") ditulis untuk kategori latih
    (kode tersimpan dan nama di ``s2_kategori``), bukan untuk nomor urut. Kode di baris itu diganti nomor tampilan kategori
    tersebut sekarang, dan baris aturan satu kategori disusun urut K1..Kn seperti baris KATEGORI. Aturan untuk kategori yang tidak aktif atau sudah diganti nama dibuang: satu baris bila baris itu
    hanya tentang satu kategori, satu klausa bila baris menyebut beberapa kategori (baris Program Dukungan Manajemen).
    Kategori baru buatan ROCAN tidak punya aturan; cirinya hanya dari isian di halaman Kategori.
    """
    labels = {str(row["code"]): label(row) for row in categories if row.get("is_active", True)
              and str(row.get("name") or "").strip() == llm_config.S2_CATEGORIES.get(str(row["code"]), {}).get("name")}

    def relabel(text: str) -> str | None:
        codes = _CATEGORY_CODE.findall(text)
        return _CATEGORY_CODE.sub(lambda match: labels[match[0]], text) if all(code in labels for code in codes) else None

    lines: list[str] = []
    rules: list[str] = []  # baris aturan satu kategori, disusun urut nomor K sekarang di tempat baris aturan pertama
    rules_at = None
    for line in llm_config.SYSTEM_S2.split("\n"):
        codes = set(_CATEGORY_CODE.findall(line))
        if len(codes) == 1:
            rules_at = len(lines) if rules_at is None else rules_at
            if (kept := relabel(line)) is not None:
                rules.append(kept)
            continue
        kept = relabel(line) if not codes else _keep_clauses(line, relabel)
        if kept is not None:
            lines.append(kept)
    if rules_at is not None:
        rules.sort(key=lambda line: int(_CATEGORY_CODE.search(line)[0][1:]))
        lines[rules_at:rules_at] = rules
    return "\n".join(lines)


def _keep_clauses(line: str, relabel) -> str | None:
    """Baris aturan beberapa kategori: kepala sampai ": " tetap, klausa (dipisah ". " atau "; ") dibuang satu per satu."""
    head, _, body = line.partition(": ")
    parts = _CLAUSE_END.split(body)
    clauses = list(zip(parts[0::2], parts[1::2] + [""]))  # (klausa, pemisah sesudahnya)
    kept: list[list[str]] = []
    any_code = False
    for clause, end in clauses:
        text = relabel(clause)
        if text is None:
            if kept and end == ". ":
                kept[-1][1] = ". "  # klausa terakhir sebelum titik dibuang: kalimat tetap ditutup titik
            continue
        any_code = any_code or bool(_CATEGORY_CODE.search(clause))
        kept.append([text, end])
    if not any_code:
        return None
    if kept[-1][1]:
        kept[-1][1] = "."  # klausa penutup baris dibuang: kalimat terakhir yang tersisa ditutup titik
    return f"{head}: " + "".join(text + end for text, end in kept)


_CODE_RANGE = re.compile(r"\bK1-K\d+\b")


def _range(text: str, codes: Sequence[str]) -> str:
    """Rentang "K1-K3" di ciri kategori cadangan ditulis ulang menjadi K1 sampai kategori strategis terakhir sekarang.

    Ciri K4 latih berbunyi "otomatis bila K1-K3 tidak terbukti"; dengan kategori default tetap "K1-K3"."""
    if not codes:
        return text
    return _CODE_RANGE.sub(codes[0] if len(codes) == 1 else f"{codes[0]}-{codes[-1]}", text)


def registry(strategic: Sequence[Mapping[str, Any]], fallback: Mapping[str, Any]) -> dict[str, Any]:
    """Isian ``screening_2`` untuk ``prompt_v84.msgs_s2``."""
    return {
        "kategori": [{"kode": label(row), "nama": str(row.get("name") or "").strip(), "ciri": "; ".join(trait_lines(row)),
                      "contoh": example(row)} for row in strategic],
        "sisa": {"kode": label(fallback), "nama": str(fallback.get("name") or "").strip(),
                 "ciri": _range("; ".join(trait_lines(fallback)), [label(row) for row in strategic]),
                 "contoh": example(fallback)},
        "bukan_ciri": NOT_A_TRAIT,
    }


def _references(rows: Sequence[Mapping[str, Any]]) -> list[Reference]:
    """Potongan acuan Screening 2 (``references.retrieve_for_categories``) sebagai bukti ``R1``, ... di prompt."""
    # Tanpa halaman: blok R* di prompt S2 tetap tanpa atribut ``h`` (halaman hanya untuk tampilan, ``found_references``).
    return [Reference(chunk_id=str(row.get("id") or ""), document_id=None, title=str(row.get("title") or "Dokumen acuan"),
                      section=str(row.get("section") or ""), pages=(), text=str(row.get("text") or ""), score=0.0)
            for row in rows]


def found_references(strategic: Sequence[Mapping[str, Any]], references: Mapping[str, Sequence[Mapping[str, Any]]]) -> list[dict[str, Any]]:
    """Acuan yang dikirim ke model, urut seperti ``R1``, ... di prompt, beserta kode kategorinya, untuk ROCAN. Acuan S2 tidak
    bisa dikutip sebagai bukti (``answer_schema``), jadi tidak ada yang ``cited``. ``document_id`` untuk membuka berkasnya."""
    rows = [(row["code"], hit) for row in strategic for hit in references.get(row["code"], ())]
    return [{"code": f"R{number}", "category": category, "title": str(hit.get("title") or "Dokumen acuan"),
             "section": str(hit.get("section") or ""), "pages": list(hit.get("pages") or []),
             "score": round(hit["score"], 3) if isinstance(hit.get("score"), (int, float)) else None,
             "text": str(hit.get("text") or ""), "document_id": hit.get("document_id"), "cited": False}
            for number, (category, hit) in enumerate(rows, start=1)]


def answer_schema(codes: Sequence[str], fallback: str, blocks: Sequence[tim_b.Block]) -> dict[str, Any]:
    """Skema jawaban S2: ``ciri`` untuk setiap kode, bukti hanya ``T*`` yang dikirim; kunci berurutan seperti data latih."""
    finding = {
        "type": "object",
        "properties": {"id": {"enum": [block.id for block in blocks if block.source != "reference_document"]},
                       "bagian": {"type": "string", "maxLength": tim_b.MAX_BAGIAN_CHARS},
                       "isi": {"type": "string", "maxLength": tim_b.MAX_ISI_CHARS}},
        "required": ["id", "bagian", "isi"], "additionalProperties": False,
    }
    trait = {"type": "object", "properties": {"ada": {"type": "boolean"},
                                              "bukti": {"type": "array", "items": finding, "maxItems": tim_b.MAX_BUKTI}},
             "required": ["ada", "bukti"], "additionalProperties": False}
    return {
        "type": "object",
        "properties": {"ciri": {"type": "object", "properties": {code: trait for code in codes}, "required": list(codes),
                                "additionalProperties": False},
                       "alasan": {"type": "string", "maxLength": tim_b.MAX_ALASAN_CHARS},
                       "kategori": {"enum": [*codes, fallback]}},
        "required": ["ciri", "alasan", "kategori"], "additionalProperties": False,
    }


def read_answer(raw: str, codes: Sequence[str], blocks: Sequence[tim_b.Block], tor: TorDocument | None,
                dropped: list[str]) -> tuple[dict[str, list[dict[str, Any]]], str]:
    """``(kode -> bukti TOR yang lolos pemeriksaan untuk ciri yang ada, alasan)``; ``InvalidAnswer`` bila tidak bisa dipakai."""
    try:
        answer = parse_answer(raw)
    except ValueError as exc:
        raise InvalidAnswer("Jawaban model bukan JSON yang valid") from exc
    traits, alasan = answer.get("ciri"), answer.get("alasan")
    if not isinstance(traits, dict) or not isinstance(alasan, str) or not alasan.strip():
        raise InvalidAnswer("Jawaban model tidak memuat ciri dan alasan yang sah")
    by_id = {block.id: block for block in blocks if block.source != "reference_document"}
    found: dict[str, list[dict[str, Any]]] = {}
    for code in codes:
        entry = traits.get(code)
        if not isinstance(entry, dict) or not isinstance(entry.get("ada"), bool):
            raise InvalidAnswer(f"Jawaban model tidak menilai ciri {code}")
        if not entry["ada"]:
            continue
        valid: list[dict[str, Any]] = []
        for finding in entry.get("bukti") if isinstance(entry.get("bukti"), list) else []:
            evidence, reason = tim_b.check_finding(finding, by_id, tor)
            if evidence is None:
                evidence_id = str(finding.get("id") or "?")[:20] if isinstance(finding, dict) else "?"
                logger.info("Kategorisasi %s: bukti %s dibuang (%s)", code, evidence_id, reason)
                dropped.append(f"{code} {evidence_id}: {reason}")
            elif evidence not in valid:
                valid.append(evidence)
        if not valid:
            raise InvalidAnswer(f"Jawaban model menyatakan ciri {code} ada tanpa bukti TOR yang dapat diperiksa")
        found[code] = valid
    return found, tim_b.readable_ids(alasan.strip(), blocks)


def _result(claimed: str, recommended: str | None, explanation: str, evidence=(), checked=()) -> dict[str, Any]:
    status = "Sesuai" if claimed == recommended else "Tidak Sesuai atau perlu revisi"
    result = {"claimed_category": claimed, "recommended_category": recommended,
              "status": status if recommended is not None else ERROR_STATUS,
              "explanation": explanation[:_MAX_EXPLANATION] if recommended is not None else "", "evidence": list(evidence),
              "error_reason": explanation if recommended is None else None}
    if checked:
        result["checked"] = list(checked)  # kategori yang diperiksa: kode, nomor tampilan, lolos, alasan
    return result


def category_client() -> LLMClient | None:
    """Klien Tim B dengan adapter kategorisasi (``LLM_TEAM_B_CATEGORY_MODEL``), atau model Tim B bila kosong."""
    return get_llm_client("b", get_settings().LLM_TEAM_B_CATEGORY_MODEL or None)


def _first_quote(evidence: Sequence[Mapping[str, Any]]) -> str:
    entry = evidence[0]
    return str(entry.get("quote") or entry.get("summary") or "")


def run_categorization(claimed_category: str, categories: Sequence[dict[str, Any]], tor: TorDocument | None,
                       snapshot: Mapping[str, Any] | None = None, trace: dict[str, Any] | None = None,
                       references: Mapping[str, Sequence[Mapping[str, Any]]] | None = None) -> dict[str, Any]:
    """Kategori yang disarankan untuk pengajuan dan apakah sama dengan kategori yang dipilih Satker.

    ``snapshot``: Master RO pengajuan (kode RO di kepala prompt). ``references``: kode kategori -> potongan acuan.
    ``trace``: diisi untuk ``provenance`` (percobaan per jendela dan hasil setiap kategori).
    """
    active = [row for row in categories if row.get("is_active", True)]
    # Salinan kategori dari sebelum migrasi katalog tidak punya penanda cadangan.
    if active and not any("is_fallback" in row for row in active):
        active = [{**row, "is_fallback": row["code"] == "K4"} for row in active]
    fallback = [row for row in active if row.get("is_fallback")]
    strategic = [row for row in active if not row.get("is_fallback")]
    if len(fallback) != 1:
        return _result(claimed_category, None, "Kategori cadangan belum tersedia")
    rest = fallback[0]
    if not strategic:
        return _result(claimed_category, rest["code"], "Seluruh kategori sebelum RO Non-Strategis tidak aktif")
    if any(not trait_lines(row) for row in strategic):
        return _result(claimed_category, None, "Kriteria kategori belum lengkap")
    if tor is None or not tor.sections:
        return _result(claimed_category, None, "Teks TOR tidak tersedia untuk kategorisasi")
    client = category_client()
    if client is None:
        return _result(claimed_category, None, "LLM Tim B belum dikonfigurasi")

    codes = [label(row) for row in strategic]
    s2 = registry(strategic, rest)
    system = system_prompt(active)
    acuan = [ref for row in strategic for ref in _references((references or {}).get(row["code"], ()))]
    result = _judge(claimed_category, strategic, rest, codes, s2, system, acuan, tor, snapshot, client, trace)
    if acuan:
        result["references"] = found_references(strategic, references or {})
    return result


def _judge(claimed_category: str, strategic: Sequence[Mapping[str, Any]], rest: Mapping[str, Any], codes: Sequence[str],
           s2: dict[str, Any], system: str, acuan: Sequence[Reference], tor: TorDocument, snapshot: Mapping[str, Any] | None,
           client: LLMClient, trace: dict[str, Any] | None) -> dict[str, Any]:
    """Penilaian per jendela bukti dan hasilnya (tanpa ``references``)."""
    groups = tim_b.windows(tim_b.build_evidence(_ITEM, Aspect("", "", ""), tor, None, acuan))
    found: dict[str, list[dict[str, Any]]] = {}
    reasons: dict[str, str] = {}
    first_reason = ""
    for number, group in enumerate(groups, start=1):
        window = (number, len(groups)) if len(groups) > 1 else None
        name = f"jendela {number}/{len(groups)}" if window else "S2"
        attempts = trace.setdefault("percobaan", {}).setdefault(name, []) if trace is not None else None
        dropped: list[str] = []

        def read(raw: str, group=group, dropped=dropped):
            dropped.clear()
            return read_answer(raw, codes, group, tor, dropped)

        user = prompt_v84.msgs_s2(tim_b.ro_code(snapshot or {}), s2, [block.for_prompt() for block in group], window)[1]["content"]
        try:
            window_found, alasan = ask(client, system, user, read, f"Kategorisasi {name}", attempts,
                                       lambda dropped=dropped: {"bukti_dibuang": list(dropped)},
                                       schema=answer_schema(codes, label(rest), group))
        except (LLMError, InvalidAnswer) as exc:
            reason = f"{name}: {exc}" if window else str(exc)
            return _result(claimed_category, None, reason)
        first_reason = first_reason or alasan
        for code, evidence in window_found.items():
            if code not in found:
                found[code], reasons[code] = evidence, alasan
        if codes[0] in found:  # kategori pertama terbukti: jendela berikutnya tidak bisa mengubah hasilnya
            break

    checked = [{"code": row["code"], "display_code": code, "lolos": code in found,
                "alasan": f"Ciri terbukti: '{_first_quote(found[code])}'." if code in found else "Ciri tidak terbukti di TOR."}
               for row, code in zip(strategic, codes)]
    if trace is not None:
        trace["dinilai"] = checked
    chosen = next(((row, code) for row, code in zip(strategic, codes) if code in found), None)
    if chosen:
        row, code = chosen
        return _result(claimed_category, row["code"], reasons[code], found[code], checked)
    names = ", ".join(codes)
    explanation = f"Ciri kategori {names} tidak terbukti di TOR, jadi kategorinya {label(rest)} {rest.get('name') or ''}".strip() + "."
    return _result(claimed_category, rest["code"], f"{explanation} {first_reason}".strip(), checked=checked)
