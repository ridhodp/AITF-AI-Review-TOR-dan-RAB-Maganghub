"""Kode bukti prompt Tim B (``T3``, ``R1``) di alasan dan saran model diganti nama yang dipahami pengguna.

Kode hanya berlaku di satu prompt: ``T*`` adalah potongan TOR (atau RAB), ``R*`` potongan dokumen acuan. Satu bagian
TOR atau satu dokumen acuan bisa terdiri dari beberapa potongan, jadi kode digabung per bagian/dokumen, dan dokumen acuan
diberi halamannya. Bentuk yang ditangani:

- kode tunggal (``R1``), deret (``R1, R2, dan R3``, ``R1/R2``, ``T1 & T3``), dan rentang (``R1–R5``, ``R1 s.d. R5``,
  ``R5-R1``); rentang hanya mencakup kode yang benar-benar dikirim;
- ``T*``/``R*`` harfiah (semua potongan TOR/acuan);
- kata pengantar yang ditulis model (``Acuan R1``, ``bagian T1``, ``TOR (T2)``) tidak diulang;
- kode di awal kalimat menjadi huruf kapital.

Yang dibiarkan: kode yang tidak dikirim ke model, bentuk lain (``T1.2``, ``TW1``, ``RT1``, ``r1``), dan kode yang mengikuti
kata periode seperti "Triwulan T1" atau "Tahap T2".
"""
from __future__ import annotations

import re
from typing import Any, Sequence

_CODE = r"[TR](?:\d+|\*)"
_RANGE_SEP = r"\s*(?:[-–—]|s\.\s?d\.?|sampai(?:\s+dengan)?|hingga)\s*"
_LIST_SEP = r"\s*(?:,\s*(?:(?:dan|atau|serta)\s+)?|[/&+]|(?:dan|atau|serta)\b)\s*"
# Kata pengantar yang sudah menyebut jenisnya. "bukti"/"kode" tidak termasuk: "tidak ada bukti R1" berubah makna tanpanya.
_LEAD = (r"(?:(?:dokumen|potongan|chunk)\s+)?(?:acuan|referensi)"
         r"|(?:potongan|chunk)(?:\s+(?:TOR|RAB))?|bagian(?:\s+TOR)?|TOR|RAB")
_PATTERN = re.compile(
    rf"(?:(?<!\w)(?P<lead>(?i:{_LEAD}))\s*(?P<open>\()?\s*)?"
    rf"(?<![\w.*])(?P<run>{_CODE}(?:(?:{_RANGE_SEP}|{_LIST_SEP}){_CODE})*)(?![\w*]|\.\d)"
    r"(?(open)\s*\))"
)
_CODE_IN_RUN = re.compile(_CODE)
_IS_RANGE = re.compile(rf"^{_RANGE_SEP}$")
# "Triwulan T1", "Tahap T2": huruf + angka itu penanda periode, bukan kode bukti.
_PERIOD_WORD = re.compile(r"(?i)\b(?:triwulan|tahap|termin|kuartal|semester|fase|periode)\s*$")
_SENTENCE_START = re.compile(r"(?:^|[.!?]\s+|\n\s*)$")
_LEADS_FOR = {"T": re.compile(r"(?i)^(?:bagian(?:\s+TOR)?|TOR|RAB|(?:potongan|chunk)(?:\s+(?:TOR|RAB))?)$"),
              "R": re.compile(r"(?i)^(?:(?:dokumen|potongan|chunk)\s+)?(?:acuan|referensi)$|^(?:potongan|chunk)$")}

ALL_TOR, ALL_REFERENCES = "TOR", "dokumen acuan yang diperiksa"


def join(parts: Sequence[str]) -> str:
    """``a``, ``a dan b``, ``a, b, dan c``."""
    if len(parts) <= 2:
        return " dan ".join(parts)
    return ", ".join(parts[:-1]) + ", dan " + parts[-1]


def page_text(pages: Sequence[int]) -> str:
    """Halaman unik dan urut; halaman berurutan dirangkum (``17–18``)."""
    runs: list[list[int]] = []
    for page in sorted(set(pages)):
        if runs and page == runs[-1][1] + 1:
            runs[-1][1] = page
        else:
            runs.append([page, page])
    return join([f"{start}–{end}" if end != start else str(start) for start, end in runs])


def _entries(run: str, by_id: dict[str, Any]) -> list[tuple[str, Any]]:
    """Isi satu deret kode: ``("block", Block)``, ``("all", "T"|"R")``, atau ``("raw", kode)``, urut seperti ditulis."""
    codes = list(_CODE_IN_RUN.finditer(run))
    entries: list[tuple[str, Any]] = []

    def single(code: str) -> tuple[str, Any]:
        if code.endswith("*"):
            return ("all", code[0])
        return ("block", by_id[code]) if code in by_id else ("raw", code)

    for index, match in enumerate(codes):
        code = match.group(0)
        if index and _IS_RANGE.match(run[codes[index - 1].end():match.start()]) and code[0] == codes[index - 1].group(0)[0]:
            start = codes[index - 1].group(0)
            if "*" in start + code:
                entries.append(("all", code[0]))
                continue
            low, high = sorted((int(start[1:]), int(code[1:])))
            # Hanya kode yang dikirim; rentang tanpa satu pun kode yang dikirim tetap ditulis apa adanya ("R7–R9").
            inside = [("block", by_id[f"{code[0]}{n}"]) for n in range(low, high + 1) if f"{code[0]}{n}" in by_id]
            if inside:
                entries.extend(inside)
            else:
                entries[-1] = ("raw", run[codes[index - 1].start():match.end()])
            continue
        entries.append(single(code))
    return entries


def _render(entries: Sequence[tuple[str, Any]]) -> str:
    """Satu frasa per jenis (bagian TOR, RAB, dokumen acuan), urut menurut kemunculan pertamanya."""
    order: list[str] = []
    tor: list[str] = []
    references: dict[str, tuple[str, list[int]]] = {}
    raw: list[str] = []
    wildcard: set[str] = set()
    for kind, value in entries:
        if kind == "all":
            key = "tor" if value == "T" else "ref"
            wildcard.add(key)
        elif kind == "raw":
            key = "raw"
            if value not in raw:
                raw.append(value)
        elif value.source == "rab":
            key = "rab"
        elif value.source == "reference_document":
            key = "ref"
            document = value.document_id or value.title
            title, pages = references.setdefault(document, (value.title, []))
            pages.extend(value.pages)
        else:
            key = "tor"
            if value.title.strip() not in tor:
                tor.append(value.title.strip())
        if key not in order:
            order.append(key)
    if "tor" in wildcard and "rab" in order:  # T* mencakup potongan RAB
        order.remove("rab")
    phrases = []
    for key in order:
        if key == "tor":
            phrases.append(ALL_TOR if "tor" in wildcard else "bagian TOR " + join([f"'{title}'" for title in tor]))
        elif key == "rab":
            phrases.append("RAB")
        elif key == "ref":
            phrases.append(ALL_REFERENCES if "ref" in wildcard else "dokumen acuan " + join(
                [f"'{title}'" + (f" (hal. {page_text(pages)})" if pages else "") for title, pages in references.values()]))
        else:
            phrases.extend(raw)
    return join(phrases)


def readable_codes(text: str, blocks: Sequence[Any]) -> str:
    """``text`` dengan kode bukti diganti nama bagian TOR, "RAB", atau dokumen acuan beserta halamannya."""
    by_id = {block.id: block for block in blocks}

    def replace(match: re.Match[str]) -> str:
        before = text[:match.start()]
        lead = match.group("lead")
        if lead is None and _PERIOD_WORD.search(before):
            return match.group(0)
        entries = _entries(match.group("run"), by_id)
        if not any(kind != "raw" for kind, _ in entries):
            return match.group(0)
        name = _render(entries)
        kinds = {("T" if value == "T" else "R") if kind == "all" else
                 ("R" if value.source == "reference_document" else "T") for kind, value in entries if kind != "raw"}
        if lead is not None and not all(_LEADS_FOR[kind].match(lead) for kind in kinds):
            # Kata pengantar tidak cocok dengan jenis kodenya (mis. "TOR R1"): kata itu dipertahankan.
            prefix = match.group(0)[:match.start("run") - match.start()]
            suffix = match.group(0)[match.end("run") - match.start():]
            name = prefix + name + suffix
        elif _SENTENCE_START.search(before):
            name = name[:1].upper() + name[1:]
        return name

    return _PATTERN.sub(replace, text)
