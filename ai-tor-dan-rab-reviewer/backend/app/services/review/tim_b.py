"""Penilaian checklist Screening 1 oleh LLM Tim B, dengan format prompt v8.4 model SFT Tim B (``prompt_v84``).

Dipakai untuk butir bawaan Tim B (``CHECKLISTS_SCREENING1``: II.A.1, II.B.1, II.B.2) dan item tambahan buatan ROCAN
ber-``method`` ``llm`` atau ``llm_rag``. Satu inference per aspek (``tim_b_aspects``): II.B.1 (5W+1H) enam inference
yang di-AND-kan; butir lain satu.

Pesan dirakit oleh ``prompt_v84.msgs_s1`` (salinan dari repo adapter Tim B), jadi bentuknya sama dengan data latih::

    TOR 059.WA.7428.EBA.956
    CHECKLIST II.B.1-WHEN: Apakah TOR menjelaskan kapan RO dilaksanakan?
    SYARAT LOLOS: ...
    [JENDELA 2/3: ...]
    <e id="T1" s="1. Tahapan dan Waktu Pelaksanaan">...</e>
    <e id="T2" s="1. Tahapan dan Waktu Pelaksanaan" t="tabel">Kolom: ...</e>
    <e id="R1" s="Renstra Komdigi 2025-2029" h="17">Matriks Kinerja: ...</e>

- ``T*``: potongan bagian TOR (paling panjang ``CHUNK_CHARS``; judul bagian hanya di atribut ``s``), lalu RAB sebagai
  potongan tabel ``s="RAB"``. RAB tidak ada di data latih; ``R*`` dipakai untuk dokumen acuan, jadi RAB memakai ``T*``.
- ``R*``: dokumen acuan item ``llm_rag``, sesudah semua ``T*``, dikirim di setiap jendela. Awal teksnya hanya tingkat
  terakhir jalur judul potongan itu (``Matriks Kinerja``), bukan jalur lengkap ``Bab > Bagian > ...``: data latih begitu.
- TOR yang lebih panjang dari ``WINDOW_CHARS`` dipecah menjadi beberapa jendela (satu inference per jendela). Aspek
  lolos bila salah satu jendela lolos (OR); jendela berikutnya tidak dinilai lagi.

Jawaban: ``{"bukti":[{"id","bagian","isi"}],"alasan","lolos","saran"}``. Bukti diperiksa: ``id`` harus dikenal, ``isi``
(kutipan) yang persis ada di bukti diterima apa adanya dan menentukan halaman; bila tidak persis, ``bagian`` harus
menunjuk bagian yang memang ada. Angka pada ``isi`` harus ada di bukti. ``lolos`` tanpa bukti TOR yang lolos pemeriksaan
tetap dihitung lolos, tetapi itemnya ditandai ``needs_check`` agar ROCAN memeriksanya (pengecekan kategori tetap menolaknya:
kategori yang lolos menjadi rekomendasi). Jawaban yang tidak bisa dipakai tidak diulang; aspek itu (dan itemnya) menjadi
``Terjadi Kesalahan pada proses``.

Jawaban dipaksa mengikuti skema JSON (``answer_schema``) di server LLM: kunci berurutan seperti data latih dan ``id``
bukti hanya bisa salah satu bukti yang dikirim. Isi ``isi`` tetap diperiksa seperti di atas.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Sequence
from uuid import UUID

from app.schemas.result import ERROR_STATUS
from app.core.config import get_settings
from app.services.llm import InvalidAnswer, LLMClient, LLMError, ask, merge_traces, parallel_map
from app.services.review import metode_pelaksanaan, page_sections, prompt_v84
from app.services.review.prompt_profiles import PromptProfile, profile_for
from app.services.review.answer import NEEDS_CHECK, normalize, parse_answer
from app.services.review.documents import (
    MIN_PAGE_QUOTE, RabDocument, TorDocument, TorSection, letters_and_digits, searchable, table_segments,
)
from app.services.review.evidence_codes import readable_codes
from app.services.review.headings import last_level, short_path
from app.services.review.references import Reference
from app.services.review.sections import ALL_TOR, matching_sections
from app.services.review.tim_a_criteria import TIM_A_CRITERIA
from app.services.review.tim_b_aspects import (
    METODE_CHARS, NEW_ITEM_NOTE, PAGE_TITLE_CHARS, RAB_SUMMARY_CHARS, RAB_SUMMARY_ITEMS, RAB_SUMMARY_NOTE, Aspect, aspects_for,
)

logger = logging.getLogger(__name__)

CHUNK_CHARS = 1_200  # potongan bukti per tag <e>, seperti data latih
WINDOW_CHARS = 8_000  # bukti TOR dan RAB per inference: sekitar 2.000 token (karakter / 4), seperti data latih
MAX_RAB_ROWS = 200
# Batas di skema JSON jawaban agar jawaban yang looping berhenti sebelum LLM_MAX_TOKENS habis. Longgar: ``bagian``
# bisa berupa nama dokumen acuan beserta bagiannya, ``isi`` paling panjang sekitar satu potongan bukti (CHUNK_CHARS).
MAX_BUKTI = 10
MAX_BAGIAN_CHARS = 1_000
MAX_ISI_CHARS = CHUNK_CHARS + 300
MAX_ALASAN_CHARS = 1_500
MAX_SARAN_CHARS = 800
MIN_CHECKED_DIGITS = 3  # angka 1-2 digit (jumlah, bulan) sering hasil menghitung, tidak diperiksa
MIN_SUBHEADING_CHARS = 4  # ``bagian`` sependek ini tidak dicari di dalam isi bukti



def prompt_profile(client: LLMClient) -> PromptProfile:
    """Profil prompt Screening 1 untuk model ini (``LLM_TEAM_B_PROMPT``; ``auto`` = mengikuti nama model)."""
    return profile_for(client.model, get_settings().LLM_TEAM_B_PROMPT)[0]


def prompt_trace(client: LLMClient) -> dict[str, Any]:
    """Model dan versi prompt untuk provenance; model yang tidak dikenal (profil bawaan dipakai) diberi catatan."""
    profile, known = profile_for(client.model, get_settings().LLM_TEAM_B_PROMPT)
    trace: dict[str, Any] = {"model": client.model, "prompt_version": profile.version}
    if not known:
        trace["catatan"] = f"Model tidak tercantum di profil prompt mana pun; memakai profil bawaan {profile.name}"
    return trace

_TAG = re.compile(r"</?\s*e\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_NUMBERING = re.compile(r"^\s*(?:[ivxlcdm]+|[a-z]|\d+(?:\.\d+)*)[.)]\s*", re.IGNORECASE)
_MARK_OK, _MARK_FAIL = "✔", "✘"


@dataclass(frozen=True)
class Block:
    """Satu bukti yang dikirim ke model (satu tag ``<e>``). ``id`` diberikan per jendela oleh ``windows``."""

    id: str
    source: str  # "tor", "rab", atau "reference_document"
    title: str  # atribut ``s``: judul bagian TOR, "RAB", atau nama dokumen acuan
    text: str
    document_id: str | None = None  # hanya bukti acuan
    pages: tuple[int, ...] = ()
    section: str = ""  # hanya bukti acuan: bagian dokumen tempat potongan itu berada (awal teks di prompt)
    page: int | None = None  # bukti TOR: halaman awal bagiannya, bila halaman kutipan tidak ditemukan
    is_table: bool = False  # atribut ``t="tabel"``
    chunk_id: str = ""  # hanya bukti acuan: potongan Qdrant-nya, untuk menandai acuan yang dikutip model

    @property
    def label(self) -> str:
        """Nama lengkap untuk tampilan dan pencocokan ``bagian``: dokumen acuan beserta bagiannya."""
        return f"{self.title} > {self.section}" if self.section else self.title

    @property
    def subsection(self) -> str:
        """Sub-bagian dokumen acuan di awal teks blok ``R*``: hanya tingkat terakhir jalur judulnya, seperti data latih."""
        return last_level(self.section)

    def for_prompt(self) -> dict[str, Any]:
        """Bentuk evidence ``prompt_v84``; isi dokumen tidak boleh menutup atau membuka tag evidence."""
        if self.source == "reference_document":
            return {"id": self.id, "dokumen": self.title, "sub": self.subsection,
                    "halaman": ", ".join(str(page) for page in self.pages), "teks": _escape(self.text)}
        return {"id": self.id, "bagian": self.title, "jenis": "tabel" if self.is_table else "teks", "teks": _escape(self.text)}


class MissingMaterial(Exception):
    """Bahan pemeriksaan tidak ada (mis. RAB belum terbaca); pesannya aman ditampilkan."""


def is_tim_b_item(item: dict[str, Any]) -> bool:
    """Item ``llm`` dan ``llm_rag``. Butir Tim A, pemeriksaan bawaan, dan kategorisasi bukan bagian ini."""
    return (
        item.get("enabled", True) and item.get("method") in ("llm", "llm_rag") and not item.get("builtin")
        and item.get("display_code") not in TIM_A_CRITERIA
        and item.get("inspection_type") not in ("reference_table", "categorization")
    )


# ---------------------------------------------------------------------------
# Bukti dan prompt
# ---------------------------------------------------------------------------

def _plain_title(title: str) -> str:
    """Judul bagian tanpa penomoran ("1.", "A.", "II.") untuk dicocokkan dengan kata kunci."""
    return normalize(_NUMBERING.sub("", title))


def sections_by_keywords(tor: TorDocument, keywords: Sequence[str]) -> tuple[list[TorSection], list[str]]:
    """``(bagian yang judulnya memuat salah satu kata kunci, kata kunci yang tidak cocok dengan bagian mana pun)``."""
    found: dict[int, TorSection] = {}
    missing = []
    for keyword in keywords:
        wanted = normalize(keyword)
        matches = [section for section in tor.sections if wanted and wanted in _plain_title(section.title)]
        if not matches:
            missing.append(keyword)
        for section in matches:
            found.setdefault(section.index, section)
    return [found[index] for index in sorted(found)], missing


def sections_from_pages(tor: TorDocument, titles: Sequence[str], selected: Sequence[TorSection]) -> list[TorSection]:
    """Bagian berjudul ``titles`` dari teks halaman TOR (``page_sections``), tambahan bagian ekstraktor ``selected``.

    Bagian yang isinya sudah termuat di ``selected`` atau di bagian halaman sebelumnya tidak diambil, agar tidak ada
    isi yang terkirim dua kali karena tambahan ini. Isi dipotong sampai ``PAGE_TITLE_CHARS`` (bawaan ``METODE_CHARS``).
    """
    if not titles or not tor.pages:
        return []
    seen = [letters_and_digits(section.text) for section in selected]
    found = []
    for title in titles:
        section = page_sections.find_section(tor, title)
        content = letters_and_digits(section.text) if section else ""
        if not content or any(content in text for text in seen):
            continue
        seen.append(content)
        found.append(replace(section, text=_cut(section.text, PAGE_TITLE_CHARS.get(title, METODE_CHARS))))
    return found


def _keyword_sections(tor: TorDocument, aspect: Aspect) -> tuple[list[TorSection], list[str]]:
    """Bagian aspek butir bawaan: hasil kata kunci judul ekstraktor, lalu tambahan dari teks halaman; ``(bagian, kata
    kunci yang tidak cocok)``."""
    sections, missing = sections_by_keywords(tor, aspect.section_keywords)
    return sections + sections_from_pages(tor, aspect.page_titles, sections), missing


def pieces(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Teks dipotong per baris sampai ``size`` karakter; baris yang lebih panjang dipotong di ``size``."""
    lines = []
    for line in (line.strip() for line in text.splitlines()):
        lines += [line[start:start + size] for start in range(0, len(line), size)] if line else []
    out, current = [], []
    for line in lines:
        if current and sum(len(part) + 1 for part in current) + len(line) > size:
            out.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        out.append("\n".join(current))
    return out


def chunks(section: TorSection, size: int = CHUNK_CHARS) -> list[tuple[bool, str]]:
    """Isi bagian sebagai potongan ``(tabel?, teks)``: teks dan tabel tidak dicampur dalam satu potongan."""
    return [(is_table, piece) for is_table, text in table_segments(section.text) for piece in pieces(text, size)]


def _cut(text: str, limit: int) -> str:
    """Awal ``text`` sampai ``limit`` karakter, dipotong di akhir baris bila ada baris yang cukup panjang."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    newline = head.rfind("\n")
    return (head[:newline] if newline > limit // 2 else head).rstrip() + " ..."


def _tor_sections(item: dict[str, Any], aspect: Aspect, tor: TorDocument) -> list[TorSection]:
    """Bagian TOR untuk satu aspek. IV.A.1: hanya bagian Metode Pelaksanaan, dipotong sampai ``METODE_CHARS`` agar muat
    bersama RAB di satu jendela."""
    if item.get("display_code") in RAB_SUMMARY_ITEMS:
        section = metode_pelaksanaan.find_section(tor)
        return [replace(section, text=_cut(section.text, METODE_CHARS))] if section and section.text.strip() else []
    if aspect.section_keywords:
        return _keyword_sections(tor, aspect)[0]
    keys = (item.get("evidence_requirements") or {}).get("tor_sections") or [ALL_TOR]
    selection = tor.select(keys)
    if selection.fallback:
        logger.info("Item %s: judul bagian tidak cocok, seluruh TOR dikirim", item.get("display_code"))
    return list(selection.sections)


COVER_TITLE = "Sampul"  # nama sampul TOR di data latih Tim B (EXP05)


def evidence_title(title: str) -> str:
    """Judul bagian di atribut ``s``: sampul TOR ("Kerangka Acuan Kerja / Term of Reference", identitas RO) ditulis
    "Sampul" seperti data latih; bagian lain apa adanya."""
    return COVER_TITLE if "rincian_output" in matching_sections(title) else title


def build_evidence(item: dict[str, Any], aspect: Aspect, tor: TorDocument | None, rab: RabDocument | None,
                   references: Sequence[Reference] = (), rab_text: str | None = None) -> list[Block]:
    """Bukti satu aspek, berurutan: potongan bagian TOR, potongan RAB (tabel), lalu dokumen acuan.

    ``id`` di sini sementara; ``windows`` membagi bukti per jendela dan memberi ``T1``, ... dan ``R1``, ....
    """
    applies_to = item.get("applies_to") or "tor"
    blocks: list[Block] = []
    if applies_to in ("tor", "tor_rab"):
        if tor is None:
            raise MissingMaterial("TOR tidak tersedia untuk diperiksa")
        for section in _tor_sections(item, aspect, tor):
            page = tor.page_of_section(section)
            title = evidence_title(section.title)
            for is_table, piece in chunks(section):
                blocks.append(Block(f"T{len(blocks) + 1}", "tor", title, piece, page=page, is_table=is_table))
    if applies_to in ("rab", "tor_rab"):
        if rab is None:
            raise MissingMaterial("RAB tidak tersedia untuk diperiksa")
        text = rab_text if rab_text is not None else rab.render_for_tim_b(MAX_RAB_ROWS)[0]
        for piece in pieces(text):
            blocks.append(Block(f"T{len(blocks) + 1}", "rab", "RAB", piece, is_table=True))
    for number, ref in enumerate(references, start=1):
        blocks.append(Block(f"R{number}", "reference_document", ref.title, ref.text, document_id=ref.document_id,
                            pages=ref.pages, section=ref.section or "", chunk_id=ref.chunk_id))
    return blocks


def windows(blocks: Sequence[Block], size: int = WINDOW_CHARS) -> list[list[Block]]:
    """Bukti per inference: TOR dan RAB dibagi sampai ``size`` karakter per jendela, dokumen acuan ikut di setiap
    jendela. ``id`` dinomori ulang per jendela (``T1``, ... lalu ``R1``, ...), seperti data latih."""
    documents = [block for block in blocks if block.source != "reference_document"]
    references = [block for block in blocks if block.source == "reference_document"]
    groups: list[list[Block]] = [[]]
    used = 0
    for block in documents:
        if groups[-1] and used + len(block.text) > size:
            groups.append([])
            used = 0
        groups[-1].append(block)
        used += len(block.text)
    return [[replace(block, id=f"T{number}") for number, block in enumerate(group, start=1)]
            + [replace(block, id=f"R{number}") for number, block in enumerate(references, start=1)] for group in groups]


def _escape(text: str) -> str:
    """Isi dokumen tidak boleh menutup atau membuka tag evidence."""
    return _TAG.sub(lambda match: match.group(0).replace("<", "&lt;"), text)


def ro_code(snapshot: Mapping[str, Any]) -> str:
    """Kode RO lengkap dari Master RO pengajuan, mis. ``059.WA.7428.EBA.956``."""
    parts = [str(snapshot.get(key) or "").strip() for key in ("program_code", "activity_code", "kro_code", "ro_code")]
    return ".".join(part for part in parts if part)


def answer_schema(blocks: Sequence[Block]) -> dict[str, Any]:
    """Skema JSON jawaban: kunci dan urutannya seperti data latih Tim B; ``id`` bukti hanya bukti yang dikirim."""
    finding = {
        "type": "object",
        "properties": {"id": {"enum": [block.id for block in blocks]}, "bagian": {"type": "string", "maxLength": MAX_BAGIAN_CHARS},
                       "isi": {"type": "string", "maxLength": MAX_ISI_CHARS}},
        "required": ["id", "bagian", "isi"], "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"bukti": {"type": "array", "items": finding, "maxItems": MAX_BUKTI},
                       "alasan": {"type": "string", "maxLength": MAX_ALASAN_CHARS}, "lolos": {"type": "boolean"},
                       "saran": {"type": "string", "maxLength": MAX_SARAN_CHARS}},
        "required": ["bukti", "alasan", "lolos", "saran"], "additionalProperties": False,
    }


def user_prompt(snapshot: Mapping[str, Any], code: str, aspect: Aspect, blocks: Sequence[Block],
                window: tuple[int, int] | None = None) -> str:
    """Pesan pengguna dari ``prompt_v84.msgs_s1``; ``window`` = ``(i, k)`` bila bukti dipecah menjadi beberapa jendela."""
    checklist = {"kode": aspect.label(code), "pertanyaan": aspect.question, "syarat_lolos": aspect.criteria}
    jendela = window if window and window[1] > 1 else None
    return prompt_v84.msgs_s1(ro_code(snapshot), checklist, [block.for_prompt() for block in blocks], jendela)[1]["content"]


# ---------------------------------------------------------------------------
# Memeriksa jawaban
# ---------------------------------------------------------------------------

def _digits(text: str) -> set[str]:
    return {re.sub(r"[.,]", "", number) for number in _NUMBER.findall(text)}


_LOGGED_CHARS = 80  # nilai dari jawaban model yang ditulis ke log dipotong; isi dokumen tidak ditulis


def _short(value: Any) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= _LOGGED_CHARS else text[:_LOGGED_CHARS] + "…"


def _accepted_names(block: Block) -> set[str]:
    """Nilai ``bagian`` yang diterima persis: judul bukti, label lengkapnya, dan jalur bagian dokumen acuan
    (juga ``dokumen, bagian`` seperti di data latih)."""
    names = {normalize(block.title), normalize(block.label)}
    for section in {block.section, block.subsection}:  # model menyalin sub-bagian di prompt; jalur lengkap juga diterima
        if section.strip():
            names |= {normalize(section), normalize(f"{block.title}, {section}")}
    return names


def _known_part(bagian: Any, block: Block) -> bool:
    """``bagian`` menunjuk tempat yang memang ada di bukti itu: nama persis, atau teks (min. 4 karakter) yang tertulis
    di judul, jalur bagian, atau isi bukti (mis. sub-judul "Dasar Hukum" di dalam Latar Belakang)."""
    wanted = normalize(str(bagian or ""))
    if wanted in _accepted_names(block):
        return True
    if len(wanted) < MIN_SUBHEADING_CHARS:
        return False
    wanted = searchable(wanted)
    return any(wanted in searchable(text) for text in (block.title, block.section, block.text))


_ELLIPSIS = re.compile(r"^(?:\.{3}|…)\s*|\s*(?:\.{3}|…)$")


def _trim_ellipsis(text: str) -> str:
    """Kutipan tanpa "..." di awal/akhir yang ditulis model untuk menandai potongan kalimat."""
    return _ELLIPSIS.sub("", text.strip()).strip()


def _verbatim(text: str, block: Block) -> bool:
    wanted = searchable(text)
    return len(wanted) >= MIN_PAGE_QUOTE and wanted in searchable(block.text)


def check_finding(finding: Any, blocks: dict[str, Block], tor: TorDocument | None = None) -> tuple[dict[str, Any] | None, str]:
    """``(Evidence, "")`` bila bukti lolos pemeriksaan, selain itu ``(None, alasan)`` untuk log dan provenance.

    ``isi`` yang persis ada di bukti menjadi ``quote`` (dan menentukan halaman); bila tidak persis tetapi ``bagian``
    menunjuk bagian yang ada, ``isi`` disimpan sebagai ``summary``.
    """
    if not isinstance(finding, dict):
        return None, "bukan objek"
    evidence_id = str(finding.get("id") or "").strip()
    block = blocks.get(evidence_id)
    if block is None:
        return None, f"id {_short(evidence_id) or '(kosong)'} tidak dikenal"
    isi = finding.get("isi")
    if not isinstance(isi, str) or not isi.strip():
        return None, "isi kosong"
    isi = _trim_ellipsis(isi) or isi
    quoted = _verbatim(isi, block)
    if not quoted and not _known_part(finding.get("bagian"), block):
        return None, f'bagian "{_short(finding.get("bagian") or "")}" tidak cocok dengan "{_short(block.label)}"'
    # Angka boleh berasal dari judul atau jalur bagian dokumen acuan (mis. "Renstra 2025-2029").
    evidence_numbers = _digits("\n".join((block.text, block.title, block.section)))
    missing = [number for number in _digits(isi) if len(number) >= MIN_CHECKED_DIGITS and number not in evidence_numbers]
    if missing:
        return None, f"angka {', '.join(sorted(missing))} tidak ada di bukti"
    evidence: dict[str, Any] = {"source": block.source, "section": block.title}
    evidence["quote" if quoted else "summary"] = isi.strip()
    if quoted and block.source == "tor" and tor is not None:
        evidence["quote"] = tor.cased(evidence["quote"])
    if block.source == "tor":
        page = (tor.page_of(isi) if quoted and tor is not None else None) or block.page
        if page:
            evidence["page"] = page
        if quoted and tor is not None:
            tor.mark_figure(evidence)
    if block.source == "reference_document":
        if block.section:
            # Nama dokumen lalu dua tingkat terakhir bagiannya ("Renstra — 3.2 Sasaran > a. Sasaran 1"), bukan rantai lengkap.
            evidence["section"] = f"{block.title} — {short_path(block.section)}"
            # Asal lengkapnya ditampilkan di bawah judul pendek, hanya bila memang ada tingkat yang dipotong.
            full = short_path(block.section, keep=None)
            if full != short_path(block.section):
                evidence["section_path"] = full
        if len(block.pages) == 1:
            evidence["page"] = block.pages[0]
        try:
            evidence["document_id"] = str(UUID(str(block.document_id)))
        except ValueError:
            pass
    return evidence, ""


@dataclass
class AspectResult:
    key: str
    lolos: bool
    alasan: str
    saran: str = ""
    evidence: list[dict[str, Any]] = field(default_factory=list)
    unproven: bool = False  # lolos tanpa bukti TOR yang lolos pemeriksaan
    title: str = ""  # nama aspek untuk pengguna; kosong = ``key``
    cited: set[str] = field(default_factory=set)  # ``chunk_id`` acuan yang dikutip sebagai bukti yang sah

    @property
    def name(self) -> str:
        return self.title or self.key


def readable_ids(text: str, blocks: Sequence[Block]) -> str:
    """Kode bukti di prompt (``T3``, ``R1–R5``) diganti nama yang dipahami pengguna: bagian TOR, RAB, atau dokumen acuan.

    Kode itu hanya berlaku dalam satu inference, jadi tanpa penggantian pengguna tidak tahu maksudnya. Aturannya
    (deret, rentang, kata pengantar, kode yang dibiarkan) ada di ``evidence_codes``.
    """
    return readable_codes(text, blocks)


def read_answer(item: dict[str, Any], aspect: Aspect, raw: str, blocks: Sequence[Block], tor: TorDocument | None = None,
                dropped: list[str] | None = None, allow_unproven: bool = False) -> AspectResult:
    """Hasil satu aspek dari jawaban model; ``InvalidAnswer`` bila jawabannya tidak bisa dipakai.

    ``dropped`` (bila diberikan) diisi bukti yang dibuang beserta alasannya, untuk ``provenance``.
    ``allow_unproven``: ``lolos`` tanpa bukti TOR yang sah dipakai (``unproven``) alih-alih ditolak.
    """
    try:
        answer = parse_answer(raw)
    except ValueError as exc:
        raise InvalidAnswer("Jawaban model bukan JSON yang valid") from exc
    lolos, alasan = answer.get("lolos"), answer.get("alasan")
    if not isinstance(lolos, bool) or not isinstance(alasan, str) or not alasan.strip():
        raise InvalidAnswer("Jawaban model tidak memuat lolos dan alasan yang sah")

    by_id = {block.id: block for block in blocks}
    findings = answer.get("bukti")
    valid: list[dict[str, Any]] = []
    cited: set[str] = set()
    label = aspect.label(item.get("display_code") or str(item.get("item_id")))
    for finding in findings if isinstance(findings, list) else []:
        evidence, reason = check_finding(finding, by_id, tor)
        if evidence is None:
            # Jejak untuk menelusuri bukti yang hilang: docker compose logs celery_worker | grep dibuang
            evidence_id = _short(finding.get("id") or "?") if isinstance(finding, dict) else "?"
            logger.info("Item %s: bukti %s dibuang (%s)", label, evidence_id, reason)
            if dropped is not None:
                dropped.append(f"{evidence_id}: {reason}")
        else:
            if evidence["source"] == "reference_document":
                cited.add(by_id[str(finding["id"]).strip()].chunk_id)
            if evidence not in valid:
                valid.append(evidence)
    unproven = False
    if lolos:
        needs_tor = (item.get("applies_to") or "tor") in ("tor", "tor_rab")
        if not valid or (needs_tor and not any(e["source"] == "tor" for e in valid)):
            if not allow_unproven:
                raise InvalidAnswer("Jawaban model menyatakan lolos tanpa bukti TOR yang dapat diperiksa")
            unproven = True
    saran = answer.get("saran")
    saran = readable_ids(without_instructions(saran), blocks) if isinstance(saran, str) and not lolos else ""
    return AspectResult(aspect.key, lolos, readable_ids(without_instructions(alasan), blocks), saran, valid, unproven, aspect.title,
                        cited)


_INSTRUCTIONS = tuple(
    re.compile(r"(?:bukti\s*:?\s*)?" + re.escape(sentence.strip()), re.IGNORECASE)
    for note in (RAB_SUMMARY_NOTE, NEW_ITEM_NOTE)
    for sentence in re.split(r"(?<=\.)\s+", re.sub(r"^\s*Bukti:\s*", "", note)) if sentence.strip()
)


def without_instructions(text: str) -> str:
    """Teks tanpa kalimat instruksi prompt yang disalin model (``RAB_SUMMARY_NOTE``, ``NEW_ITEM_NOTE``, dengan atau tanpa label
    ``Bukti:``); instruksi itu bukan untuk pengguna."""
    for pattern in _INSTRUCTIONS:
        text = pattern.sub("", text)
    return re.sub(r"\s+([.;,])", r"\1", re.sub(r"\s{2,}", " ", text)).strip(" ;")


# ---------------------------------------------------------------------------
# Aspek, item, dan seluruh item
# ---------------------------------------------------------------------------

def _missing_sections(keywords: Sequence[str]) -> AspectResult:
    names = ", ".join(f"'{word}'" for word in keywords)
    return AspectResult("", False, f"Bagian {names} tidak ditemukan di TOR.",
                        f"Tambahkan bagian {names} di TOR.")


def review_aspect(item: dict[str, Any], aspect: Aspect, tor: TorDocument | None, rab: RabDocument | None,
                  snapshot: Mapping[str, Any], client: LLMClient, references: Sequence[Reference] = (),
                  trace: dict[str, Any] | None = None, rab_text: str | None = None) -> AspectResult:
    """Inference per jendela bukti; aspek lolos bila salah satu jendela lolos (OR), jendela sesudahnya tidak dinilai.
    Bila tidak ada yang lolos, hasil jendela pertama dipakai. Bila tidak satu pun bagian TOR untuk aspek ini ditemukan,
    aspek langsung tidak lolos tanpa LLM.

    Melempar ``MissingMaterial``, ``LLMError``, atau ``InvalidAnswer``; ditangani ``review_item``.
    """
    code = item.get("display_code") or str(item["item_id"])
    if aspect.section_keywords and tor is not None and (item.get("applies_to") or "tor") != "rab":
        sections, missing = _keyword_sections(tor, aspect)
        if not sections:
            result = _missing_sections(missing)
            result.key = aspect.key
            return result
    if code in RAB_SUMMARY_ITEMS and tor is not None and not tor.pages:
        raise MissingMaterial("Teks halaman TOR tidak tersedia untuk mencari bagian Metode Pelaksanaan")
    if code in RAB_SUMMARY_ITEMS and tor is not None and metode_pelaksanaan.find_section(tor) is None:
        result = _missing_sections([metode_pelaksanaan.TITLE])
        result.key = aspect.key
        return result
    blocks = build_evidence(item, aspect, tor, rab, references, rab_text)
    if not blocks:
        raise MissingMaterial("Tidak ada isi dokumen yang bisa diperiksa")
    groups = windows(blocks)
    first: AspectResult | None = None
    for number, group in enumerate(groups, start=1):
        result = _ask_window(item, aspect, code, group, (number, len(groups)), tor, snapshot, client, trace)
        if result.lolos:
            return result
        first = first or result
    return first


def _ask_window(item: dict[str, Any], aspect: Aspect, code: str, blocks: list[Block], window: tuple[int, int],
                tor: TorDocument | None, snapshot: Mapping[str, Any], client: LLMClient, trace: dict[str, Any] | None) -> AspectResult:
    dropped: list[str] = []

    def read(raw: str) -> AspectResult:
        dropped.clear()
        return read_answer(item, aspect, raw, blocks, tor, dropped, allow_unproven=True)

    label = aspect.label(code) + (f" jendela {window[0]}/{window[1]}" if window[1] > 1 else "")
    attempts = trace.setdefault(label, []) if trace is not None else None
    return ask(client, prompt_profile(client).system, user_prompt(snapshot, code, aspect, blocks, window), read, f"Item {label}",
               attempts, lambda: {"bukti_dibuang": list(dropped)}, schema=answer_schema(blocks))


def _error(item: dict[str, Any], reason: str) -> dict[str, Any]:
    return {"item_id": item["item_id"], "status": ERROR_STATUS, "explanation": "", "recommendation": "",
            "evidence": [], "calculation": None, "error_reason": reason}


def combine(item: dict[str, Any], results: Sequence[AspectResult]) -> dict[str, Any]:
    """Hasil item dari hasil setiap aspeknya: lolos hanya bila semua aspek lolos (AND).

    Butir banyak aspek: ``aspects`` (kode, lolos, alasan) untuk tampilan ringkas; ``explanation`` berisi ringkasan tanda
    lalu alasan aspek yang tidak lolos; saran dan bukti digabung, bukti diberi ``aspect``.
    Item "Sesuai" dengan aspek yang lolos tanpa bukti TOR mendapat ``needs_check`` (menyebut aspeknya bila banyak aspek).
    """
    passed = all(result.lolos for result in results)
    if len(results) == 1:
        [only] = results
        explanation, recommendation, evidence = only.alasan, only.saran, list(only.evidence)
        aspects = None
    else:
        failed = [result for result in results if not result.lolos]
        summary = " · ".join(f"{result.name} {_MARK_OK if result.lolos else _MARK_FAIL}" for result in results)
        explanation = "\n".join([summary, *(f"{result.name}: {result.alasan}" for result in failed)])
        recommendation = "; ".join(f"{result.name}: {result.saran}" for result in failed if result.saran)
        evidence = []
        for result in results:
            for entry in result.evidence:
                tagged = {**entry, "aspect": result.name}
                if tagged not in evidence:
                    evidence.append(tagged)
        aspects = [{"kode": result.name, "lolos": result.lolos, "alasan": result.alasan} for result in results]
    combined = {
        "item_id": item["item_id"], "status": "Sesuai" if passed else "Tidak Sesuai atau perlu revisi",
        "explanation": explanation, "recommendation": recommendation, "evidence": evidence,
        "calculation": None, "error_reason": None,
    }
    if aspects is not None:
        combined["aspects"] = aspects
    unproven = [result.name for result in results if result.unproven]
    if passed and unproven:
        keys = [key for key in unproven if key]
        combined["needs_check"] = f"{NEEDS_CHECK} (aspek {', '.join(keys)})" if keys else NEEDS_CHECK
    return combined


def _rab_summary_jobs(item: dict[str, Any], rab: RabDocument | None,
                      texts: dict[tuple[str, str], tuple[str, str]]) -> list[tuple[Aspect, str]]:
    """IV.A.1: daftar nama komponen RAB; dibagi ke beberapa inference (di-AND-kan) hanya bila daftarnya terlalu panjang."""
    if item.get("display_code") not in RAB_SUMMARY_ITEMS or rab is None:
        return []
    [base] = aspects_for(item, texts)
    batches: list[list[str]] = [[]]
    for line in rab.component_names() or ["(RAB tidak memuat komponen)"]:
        if batches[-1] and sum(len(part) + 1 for part in batches[-1]) + len(line) > RAB_SUMMARY_CHARS:
            batches.append([])
        batches[-1].append(line)
    criteria = base.criteria + RAB_SUMMARY_NOTE
    if len(batches) == 1:
        return [(Aspect("", base.question, criteria), "\n".join(batches[0]))]
    return [(Aspect(str(number), base.question, criteria, title=_batch_title(batch, number, len(batches))), "\n".join(batch))
            for number, batch in enumerate(batches, start=1)]


_COMPONENT_CODE = re.compile(r"^(\d{3})\b")


def _batch_title(lines: Sequence[str], number: int, total: int) -> str:
    """Nama kelompok RAB untuk pengguna: kode komponen pertama dan terakhirnya, atau nomor kelompok."""
    codes = [match.group(1) for match in map(_COMPONENT_CODE.match, lines) if match]
    if not codes:
        return f"Kelompok RAB {number} dari {total}"
    return f"Komponen RAB {codes[0]}" if codes[0] == codes[-1] else f"Komponen RAB {codes[0]}-{codes[-1]}"


def _jobs(item: dict[str, Any], rab: RabDocument | None, client: LLMClient) -> list[tuple[Aspect, str | None]]:
    texts = prompt_profile(client).texts
    return _rab_summary_jobs(item, rab, texts) or [(aspect, None) for aspect in aspects_for(item, texts)]


def _judge_aspect(item: dict[str, Any], job: tuple[Aspect, str | None], tor: TorDocument | None, rab: RabDocument | None,
                  snapshot: Mapping[str, Any], client: LLMClient, references: Sequence[Reference]) -> tuple[Any, dict[str, Any]]:
    """Satu aspek: ``(AspectResult atau galat yang ditangani, jejak aspek ini)``. Galat lain dilempar seperti biasa."""
    aspect, rab_text = job
    local: dict[str, Any] = {}  # jejak sendiri per aspek: thread tidak menulis ke dict yang sama
    try:
        return review_aspect(item, aspect, tor, rab, snapshot, client, references, local, rab_text), local
    except (MissingMaterial, LLMError, InvalidAnswer) as exc:
        return exc, local


def found_references(references: Sequence[Reference], results: Sequence[AspectResult]) -> list[dict[str, Any]]:
    """Acuan hasil pencarian persis seperti yang dikirim ke model (``R1``, ..., teks utuh), untuk ROCAN melihat perilaku
    model. ``cited``: dikutip model sebagai bukti yang sah di salah satu aspek."""
    cited = set().union(*(result.cited for result in results))
    return [{"code": f"R{number}", "title": ref.title, "section": ref.section, "pages": list(ref.pages),
             "score": round(ref.score, 3), "text": ref.text,
             "document_id": ref.document_id, "cited": ref.chunk_id in cited}
            for number, ref in enumerate(references, start=1)]


def _finish_item(item: dict[str, Any], jobs: Sequence[tuple[Aspect, str | None]],
                 outcomes: Sequence[tuple[Any, dict[str, Any]]], references: Sequence[Reference] = ()
                 ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Hasil item dan jejak yang disimpan, dibaca dalam urutan aspek seperti bila dinilai berurutan.
    Item yang dinilai dengan acuan mendapat ``references`` (``found_references``).

    Bahan yang tidak ada (``MissingMaterial``) membuat item "Terjadi Kesalahan"; jejak aspek sesudahnya tidak disimpan,
    sama dengan penilaian berurutan yang berhenti di situ.
    """
    results, errors, traces = [], [], []
    for (aspect, _), (outcome, local) in zip(jobs, outcomes):
        traces.append(local)
        if isinstance(outcome, MissingMaterial):
            return _error(item, str(outcome)), traces
        if isinstance(outcome, (LLMError, InvalidAnswer)):
            errors.append(f"{aspect.key}: {outcome}" if aspect.key else str(outcome))
        else:
            results.append(outcome)
    if errors:
        return _error(item, "; ".join(errors)), traces
    combined = combine(item, results)
    if references:
        combined["references"] = found_references(references, results)
    return combined, traces


def review_item(item: dict[str, Any], tor: TorDocument | None, rab: RabDocument | None, snapshot: Mapping[str, Any],
                client: LLMClient, references: Sequence[Reference] = (), trace: dict[str, Any] | None = None) -> dict[str, Any]:
    """Semua aspek satu item (paralel sampai ``LLM_MAX_PARALLEL``). Aspek yang gagal diproses membuat item
    "Terjadi Kesalahan" beserta aspek dan alasannya.

    ``trace``: kode aspek -> percobaan (jawaban mentah, masalah, bukti dibuang), untuk ``provenance``.
    """
    jobs = _jobs(item, rab, client)
    outcomes = parallel_map(lambda job: _judge_aspect(item, job, tor, rab, snapshot, client, references), jobs,
                            get_settings().LLM_MAX_PARALLEL)
    result, traces = _finish_item(item, jobs, outcomes, references)
    merge_traces(trace, traces)
    return result


def review_tim_b(items: Sequence[dict[str, Any]], tor: TorDocument | None, rab: RabDocument | None, snapshot: Mapping[str, Any],
                 client: LLMClient | None, references: Mapping[str, Sequence[Reference]] | None = None,
                 trace: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Nilai item ``llm`` dan ``llm_rag`` yang aktif.

    ``references``: item_id -> potongan acuan hasil retrieval. Pencarian yang berhasil tetapi tidak menghasilkan potongan
    bukan error: item dinilai dari bukti TOR saja. Error hanya bila pencarian gagal (ditangani pemanggil).
    """
    pending = [item for item in items if is_tim_b_item(item)]
    if client is None:
        return [_error(item, "LLM Tim B belum dikonfigurasi") for item in pending]
    refs = references or {}
    # Semua aspek semua item dalam satu antrean (mis. II.B.1 = 6 aspek), lalu dikelompokkan lagi per item.
    jobs = {item["item_id"]: _jobs(item, rab, client) for item in pending}
    flat = [(item, job) for item in pending for job in jobs[item["item_id"]]]
    outcomes = parallel_map(lambda entry: _judge_aspect(entry[0], entry[1], tor, rab, snapshot, client,
                                                        refs.get(entry[0]["item_id"], ())), flat,
                            get_settings().LLM_MAX_PARALLEL)
    results, position = [], 0
    for item in pending:
        count = len(jobs[item["item_id"]])
        result, traces = _finish_item(item, jobs[item["item_id"]], outcomes[position:position + count],
                                      refs.get(item["item_id"], ()))
        merge_traces(trace, traces)
        results.append(result)
        position += count
    return results
