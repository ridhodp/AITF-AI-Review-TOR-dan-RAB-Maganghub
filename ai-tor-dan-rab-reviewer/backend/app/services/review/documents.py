"""Adapter hasil ekstraksi Tim A: TOR (daftar bagian) dan RAB (pohon anggaran).

Bentuk mentah dari Tim A:

- TOR: ``[{"section_title": str, "context": str}, ...]``. Bab induk memuat teks anak-anaknya (``## a. ...``),
  dan anaknya juga muncul sebagai record sendiri. Tabel berupa markdown di antara ``[table]`` dan ``[/table]``.
- RAB: ``{"parser_version", "metadata", "struktur", "peringatan"}``; item ada di simpul ``akun``.

Kode penilaian tidak boleh bergantung pada bentuk mentah itu: semuanya lewat ``TorDocument`` dan ``RabDocument``.
Perubahan format Tim A cukup diikuti di berkas ini.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Sequence

from app.services.review.answer import normalize
from app.services.review.sections import ALL_TOR, matching_sections

SUPPORTED_RAB_MAJOR = "1."
NOT_FOUND = "(tidak ditemukan)"  # nilai identitas yang tidak terbaca; dataset Tim A memuat kasus ini

_TABLE_BLOCK = re.compile(r"\[table\]\n?(.*?)\n?\[/table\]", re.DOTALL)


class ExtractionFormatError(ValueError):
    """Hasil ekstraksi tidak berbentuk seperti yang disepakati; pesannya aman ditampilkan."""


# ---------------------------------------------------------------------------
# TOR
# ---------------------------------------------------------------------------

def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _cells(line: str) -> list[str]:
    parts = line.strip().strip("|").split("|")
    return [re.sub(r"\s+", " ", re.sub(r";?\s*<br>\s*", "; ", part)).strip() for part in parts]


def render_table(markdown: str) -> str:
    """Tabel markdown -> ``Kolom: nilai; Kolom: nilai`` per baris, untuk prompt LLM Tim B.

    Baris induk (nomor terisi, kolom nilai kosong, mis. ``Persiapan Awal`` pada jadwal) tidak hilang:
    ia ditulis apa adanya dan namanya ikut sebagai ``Kelompok`` pada baris anak di bawahnya, supaya
    jadwal tetap terbaca per kegiatan. Sel kosong tidak ditulis; baris yang seluruhnya kosong dibuang.
    """
    lines = [line for line in markdown.strip().splitlines() if line.strip().startswith("|")]
    rows = [_cells(line) for line in lines]
    rows = [row for row in rows if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in row if cell)]
    if not rows:
        return ""
    header, body = rows[0], rows[1:]
    out = ["Kolom: " + " | ".join(header)]
    group = ""
    for row in body:
        row = (row + [""] * len(header))[: len(header)]
        if not any(row):
            continue
        is_group = len(header) >= 3 and bool(row[0]) and not any(row[2:])
        if is_group:
            group = next((cell for cell in row[1:] if cell), row[0])
        elif row[0]:
            group = ""
        pairs = [f"{name}: {value}" for name, value in zip(header, row) if value]
        if group and not is_group:
            pairs.insert(0, f"Kelompok: {group}")
        out.append("; ".join(pairs))
    return "\n".join(out)


def render_for_tim_b(text: str) -> str:
    """Isi bagian untuk Tim B: tabel diubah ke ``Kolom: nilai``, teks lain apa adanya."""
    return _TABLE_BLOCK.sub(lambda match: render_table(match.group(1)), text).strip()


def table_segments(text: str) -> list[tuple[bool, str]]:
    """Isi bagian dipisah menjadi ``(tabel?, teks untuk Tim B)`` berurutan; tabel diubah ke ``Kolom: nilai``."""
    segments, position = [], 0
    for match in _TABLE_BLOCK.finditer(text):
        before = text[position:match.start()].strip()
        if before:
            segments.append((False, before))
        table = render_table(match.group(1))
        if table:
            segments.append((True, table))
        position = match.end()
    rest = text[position:].strip()
    if rest:
        segments.append((False, rest))
    return segments


def plain_for_tim_a(text: str) -> str:
    """Isi bagian untuk Tim A: dataset latihnya memakai tabel markdown tanpa penanda ``[table]``."""
    return _TABLE_BLOCK.sub(lambda match: match.group(1).strip(), text).strip()


@dataclass(frozen=True)
class TorSection:
    index: int
    title: str
    text: str
    # Opsional dari ekstraktor; diteruskan ke chunking retrieval (halaman chunk TOR).
    type: str = ""
    pages: tuple = ()

    @property
    def is_table(self) -> bool:
        return self.text.lstrip().startswith("[table]")


@dataclass(frozen=True)
class Selection:
    """Bagian TOR yang terpilih untuk satu item atau satu panggilan, urut seperti di dokumen."""

    sections: tuple[TorSection, ...]
    # Tidak ada judul yang cocok, jadi seluruh TOR dikirim: lebih baik daripada bukti kosong.
    fallback: bool = False
    truncated: bool = False


MIN_PAGE_QUOTE = 8  # kutipan tanpa label lebih pendek (mis. "12") terlalu umum untuk menunjuk satu halaman
MIN_PAGE_LABEL = 4  # label bukti lebih pendek dari ini tidak dipakai untuk mencari nilai di sampingnya
NEAR_LABEL = 80  # nilai berlabel dicari paling jauh sejauh ini (huruf dan angka) sesudah labelnya
PAGE_PIECE = 24  # potongan kutipan terpendek yang dianggap pasti sama dengan dokumen; frasa umum lebih pendek
_MARKUP = re.compile(r"\[/?table\]|[|*#]+")
_NOT_ALNUM = re.compile(r"[\W_]+")
_ALNUM = re.compile(r"[^\W_]")


def searchable(text: str) -> str:
    """Teks untuk mencari kutipan di halaman PDF: tanda markdown dan pemisah sel dibuang, lalu dinormalkan."""
    return normalize(_MARKUP.sub(" ", text))


def letters_and_digits(text: str) -> str:
    """Hanya huruf dan angka: kata terpecah, pemenggalan, tanda baca, dan pemisah sel tidak lagi berpengaruh."""
    return _NOT_ALNUM.sub("", normalize(text))


def label_forms(label: str | None) -> list[str]:
    """Bentuk label untuk dicari (huruf dan angka saja): lengkap dulu, lalu dipendekkan dari belakang per kata, minimal
    ``MIN_PAGE_LABEL`` huruf. Nama isian checklist ("Volume Rincian Output") sering ditulis lebih pendek di dokumen
    ("Volume/Target")."""
    words = (label or "").split()
    forms = [letters_and_digits(" ".join(words[:count])) for count in range(len(words), 0, -1)]
    return list(dict.fromkeys(form for form in forms if len(form) >= MIN_PAGE_LABEL))


def _longest_piece(text: str, wanted: str) -> int:
    """Panjang potongan terpanjang ``wanted`` (minimal ``PAGE_PIECE``) yang persis ada di ``text``; 0 bila tidak ada."""
    best, step = 0, PAGE_PIECE // 2
    for offset in range(0, len(wanted) - PAGE_PIECE + 1, step):
        at = text.find(wanted[offset:offset + PAGE_PIECE])
        if at < 0:
            continue
        left = 0
        while offset - left > 0 and at - left > 0 and wanted[offset - left - 1] == text[at - left - 1]:
            left += 1
        right = PAGE_PIECE
        while offset + right < len(wanted) and at + right < len(text) and wanted[offset + right] == text[at + right]:
            right += 1
        best = max(best, left + right)
    return best


def page_of(pages: Sequence[TorPage], quote: str | None, label: str | None = None) -> int | None:
    """Halaman PDF (TOR atau RAB) yang memuat ``quote``, bertingkat dari yang paling pasti (sama dengan penampil PDF):

    0. bukti berlabel (``label``, mis. "Volume Rincian Output"): nilai sependek apa pun tepat sesudah labelnya;
       label lengkap dulu, lalu dipendekkan per kata ("Volume Rincian", "Volume");
    1. persis (spasi, huruf besar/kecil, dan tanda markdown diabaikan);
    2. huruf dan angka saja (kata terpecah, pemenggalan, tanda baca);
    3. halaman dengan potongan kutipan terpanjang (minimal ``PAGE_PIECE`` huruf) yang persis ada di sana;
    4. bila semua gagal: halaman satu-satunya tempat kutipan muncul sebagai kata utuh, bila di seluruh dokumen
       kutipan itu muncul tepat sekali ("50" tidak cocok di "500.000" atau "2050").

    Kutipan tanpa label lebih pendek dari ``MIN_PAGE_QUOTE`` tidak dicari. Ini hanya petunjuk awal: penampil PDF
    mencari ulang di PDF asli dan membuka halaman tempat sorotannya ditemukan.
    """
    value = letters_and_digits(quote or "")
    nearest: tuple[int, int] | None = None  # (jarak nilai dari label, halaman): label di daftar isi tidak menang
    for mark in label_forms(label) if value else ():
        for page in pages:
            at = page.compact.find(mark)
            while at >= 0:
                start = at + len(mark)
                gap = page.compact.find(value, start, start + NEAR_LABEL)
                if gap >= 0 and (nearest is None or gap - start < nearest[0]):
                    nearest = (gap - start, page.number)
                at = page.compact.find(mark, at + 1)
    if nearest is not None:
        return nearest[1]
    wanted = searchable(quote or "")
    if len(wanted) >= MIN_PAGE_QUOTE:
        if page := next((page.number for page in pages if wanted in page.text), None):
            return page
        if page := next((page.number for page in pages if value in page.compact), None):
            return page
        pieces = [(_longest_piece(page.compact, value), page.number) for page in pages]
        longest = max((length for length, _ in pieces), default=0)
        if longest:
            return next(number for length, number in pieces if length == longest)
    return _only_page_of(pages, wanted)


def _only_page_of(pages: Sequence[TorPage], wanted: str) -> int | None:
    """Halaman tempat ``wanted`` muncul sebagai kata utuh, bila di seluruh dokumen ia muncul tepat sekali."""
    if not _ALNUM.search(wanted):
        return None
    word = re.compile(rf"(?<![^\W_]){re.escape(wanted)}(?![^\W_])")
    found = [(page.number, len(word.findall(page.text))) for page in pages]
    hits = [(number, count) for number, count in found if count]
    return hits[0][0] if len(hits) == 1 and hits[0][1] == 1 else None


_LETTER = re.compile(r"[^\W\d_]")
_FIGURE_LINE = re.compile(r"^\[Deskripsi otomatis[^\]]*\].*$", re.M)  # deskripsi VLM gambar (``tor_extractor._fig_md``)
_TOKEN = re.compile(r"\w+|[^\w\s]")
_GAP = r"(?:[\s|]|\*\*|__|`)*"  # spasi, baris baru, pemisah sel tabel, dan tanda tebal/kode markdown di antara kata
_QUOTE_MARKUP = re.compile(r"\*\*|__|`|\s*\|\s*")


@dataclass(frozen=True)
class TorPage:
    """Teks satu halaman fisik PDF TOR atau RAB (``tor_halaman``/``rab_halaman`` hasil ekstraksi), sudah siap dicari."""

    number: int
    text: str
    compact: str = field(default="", compare=False)  # huruf dan angka saja; diisi otomatis
    # Teks asli per baris (judul dan penomorannya utuh), untuk menemukan bagian Metode Pelaksanaan (IV.A.1).
    raw: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        if not self.compact:
            object.__setattr__(self, "compact", letters_and_digits(self.text))


@dataclass(frozen=True)
class TorDocument:
    sections: tuple[TorSection, ...]
    pages: tuple[TorPage, ...] = ()
    # Bahan penilaian I.M-I.R dari pipeline Tim A (``tim_a`` hasil ekstraksi); ``None``: prompt disusun aplikasi.
    tim_a: TimAMaterial | None = None

    def page_of(self, quote: str | None, label: str | None = None) -> int | None:
        """Halaman yang memuat ``quote`` (lihat ``page_of``)."""
        return page_of(self.pages, quote, label)

    def from_figure(self, quote: str | None) -> bool:
        """Kutipan hanya ada di deskripsi otomatis (VLM) sebuah gambar, bukan di teks TOR.

        Ekstraktor menulis deskripsi itu sebagai baris ``[Deskripsi otomatis, perlu verifikasi] …`` di bawah ``[Gambar]``.
        Kutipan yang juga ada di teks biasa (mis. keterangan gambar) bukan kutipan gambar.
        """
        wanted = searchable(quote or "")
        if not _ALNUM.search(wanted):
            return False
        in_figure = in_text = False
        for section in self.sections:
            in_figure = in_figure or wanted in searchable("\n".join(_FIGURE_LINE.findall(section.text)))
            in_text = in_text or wanted in searchable(_FIGURE_LINE.sub("", section.text))
        return in_figure and not in_text

    def mark_figure(self, evidence: dict[str, Any]) -> None:
        """Bukti TOR yang mengutip deskripsi gambar: kutipan VLM tidak ditampilkan, cukup "Gambar" dan halamannya."""
        if evidence.get("quote") and self.from_figure(evidence["quote"]):
            del evidence["quote"]
            evidence["figure"] = True

    def cased(self, quote: str) -> str:
        """Kutipan model yang ditulis huruf kecil semua diganti teks aslinya di TOR (huruf besar/kecil seperti dokumen).

        Kutipan dicari kata demi kata tanpa membedakan huruf besar/kecil; spasi, baris baru, dan tanda markdown/tabel di
        antaranya boleh berbeda. Kutipan yang sudah berhuruf besar, atau yang tidak ditemukan, dikembalikan apa adanya.
        """
        if not quote or quote != quote.lower() or not _LETTER.search(quote):
            return quote
        tokens = _TOKEN.findall(quote)
        if not tokens:
            return quote
        pattern = re.compile(_GAP.join(re.escape(token) for token in tokens), re.I)
        for section in self.sections:
            if match := pattern.search(section.text):
                return " ".join(_QUOTE_MARKUP.sub(" ", match.group(0)).split())
        return quote

    def page_of_section(self, section: TorSection) -> int | None:
        """Halaman tempat bagian itu dimulai: dari baris-baris awalnya yang benar-benar ada di PDF.

        Baris yang tidak ditemukan dilewati, mis. "Rincian Output: …" yang ditambahkan ekstraktor di awal Latar Belakang.
        """
        tried = 0
        for line in section.text.splitlines():
            lead = " ".join(searchable(line).split()[:8])
            if len(lead) < MIN_PAGE_QUOTE:
                continue
            if page := self.page_of(lead):
                return page
            tried += 1
            if tried >= 5:
                break
        return None

    def select(self, keys: Iterable[str], max_chars: int | None = None) -> Selection:
        """Bagian yang cocok dengan kunci ``tor_sections`` suatu item (lihat ``sections.TOR_SECTIONS``).

        ``seluruh_tor`` memilih semuanya. Tanpa judul yang cocok, seluruh TOR dikirim dan ``fallback`` menyala.
        Bagian yang teksnya sudah termuat penuh di bagian terpilih lain dibuang (bab induk memuat anaknya).
        """
        wanted = set(keys)
        if ALL_TOR in wanted:
            chosen, fallback = list(self.sections), False
        else:
            chosen = [section for section in self.sections if matching_sections(section.title) & wanted]
            fallback = not chosen
            if fallback:
                chosen = list(self.sections)
        chosen = _drop_contained(chosen)
        truncated = False
        if max_chars is not None and sum(len(section.text) for section in chosen) > max_chars:
            # shortcut: potong rata per bagian, dari belakang; tabel yang terpotong tetap terbaca baris awalnya.
            limit = max(500, max_chars // max(len(chosen), 1))
            chosen = [replace(section, text=section.text[:limit]) if len(section.text) > limit else section for section in chosen]
            truncated = True
        return Selection(tuple(chosen), fallback, truncated)


def _drop_contained(sections: list[TorSection]) -> list[TorSection]:
    normalized = [_squash(section.text) for section in sections]
    kept = []
    for i, section in enumerate(sections):
        contained = any(
            i != j and normalized[i] in normalized[j] and (len(normalized[i]) < len(normalized[j]) or j < i)
            for j in range(len(sections))
        )
        if not contained:
            kept.append(section)
    return kept


def parse_tor(payload: Any) -> TorDocument:
    if not isinstance(payload, list) or not payload:
        raise ExtractionFormatError("Hasil ekstraksi TOR kosong atau bukan daftar bagian")
    sections = []
    for index, record in enumerate(payload):
        if not isinstance(record, dict) or not isinstance(record.get("section_title"), str) or not isinstance(record.get("context"), str):
            raise ExtractionFormatError(f"Bagian TOR ke-{index + 1} tidak punya section_title dan context berupa teks")
        if record["context"].strip():
            pages = record.get("page_numbers")
            sections.append(TorSection(index, record["section_title"].strip(), record["context"].strip(), str(record.get("type") or ""),
                                       tuple(pages) if isinstance(pages, list) else (() if pages is None else (pages,))))
    if not sections:
        raise ExtractionFormatError("Semua bagian TOR hasil ekstraksi kosong")
    return TorDocument(tuple(sections))


# ---------------------------------------------------------------------------
# RAB
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RabItem:
    uraian: str | None
    rincian_perhitungan: str | None
    volume: int | float | None
    satuan: str | None
    harga_satuan: int | float | None
    jumlah: int | float | None
    rumus_uraian: str | None
    akun: str | None = None
    akun_uraian: str | None = None
    komponen: str | None = None
    kelompok: tuple[str, ...] = ()


@dataclass(frozen=True)
class RabDocument:
    parser_version: str
    metadata: dict[str, Any]
    warnings: tuple[str, ...]
    items: tuple[RabItem, ...]
    ro_nodes: tuple[dict[str, Any], ...]
    total: dict[str, Any] = field(default_factory=dict)  # ``total`` hasil parser: alokasi_dana, jumlah_total_tercantum
    pages: tuple[TorPage, ...] = ()  # ``rab_halaman``: teks PDF RAB per halaman
    # Nama komponen ("kode uraian") urut seperti di dokumen, termasuk komponen tanpa rincian belanja (IV.A.1).
    components: tuple[str, ...] = ()

    def page_of(self, quote: str | None, label: str | None = None) -> int | None:
        """Halaman yang memuat ``quote``, dengan cara yang sama dengan TOR (lihat ``page_of``)."""
        return page_of(self.pages, quote, label)

    def total_cost(self) -> int | float | None:
        """Jumlah total biaya yang tercantum di RAB (``total``; parser lama: di ``metadata``)."""
        value = self.total.get("jumlah_total_tercantum", self.metadata.get("jumlah_total_tercantum"))
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    def allocation(self) -> int | float | None:
        """Alokasi dana RAB (kop "Alokasi Dana" atau nilai di judul "Rincian Anggaran"; ``total``, parser lama: ``metadata``).

        Kosong atau 0 dianggap tidak ada.
        """
        value = self.total.get("alokasi_dana", self.metadata.get("alokasi_dana"))
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None

    def volume_ro(self) -> tuple[str, str]:
        """Volume RO untuk identitas prompt Tim A: ``(teks, sumber)``; sumber ``header``, ``suboutput``, atau ``tidak_ada``.

        Header ``Volume`` di kop RAB sering tidak terbaca parser (``metadata.volume`` kosong). Cadangannya
        ``volume_suboutput`` pada simpul RO, yang belum dikonfirmasi Tim A sebagai volume RO dan tanpa satuan.
        """
        volume = self.metadata.get("volume")
        if volume is not None:
            return " ".join(part for part in (_number(volume), self.metadata.get("satuan_ukur")) if part), "header"
        for node in self.ro_nodes:
            if node.get("volume_suboutput") is not None:
                return _number(node["volume_suboutput"]), "suboutput"
        return NOT_FOUND, "tidak_ada"

    def component_names(self) -> list[str]:
        """Nama komponen RAB ("kode uraian") urut seperti di dokumen, satu per komponen (bukti IV.A.1)."""
        return list(dict.fromkeys(self.components))

    def render_for_tim_b(self, max_rows: int = 200) -> tuple[str, bool]:
        """RAB sebagai bukti untuk Tim B: ringkasan kop lalu tabel ``Kolom: nilai`` per item; ``(teks, terpotong)``."""
        meta = self.metadata
        head = [
            f"{label}: {value}" for label, value in (
                ("Tahun anggaran", meta.get("tahun_anggaran")),
                ("Rincian Output", meta.get("ro_tabel") or next((f"{n.get('kode', '')} {n.get('uraian', '')}".strip() for n in self.ro_nodes), None)),
                ("Alokasi dana", _rupiah(meta.get("alokasi_dana"))),
                ("Jumlah total tercantum", _rupiah(self.total_cost())),
            ) if value
        ]
        columns = ["Akun", "Komponen", "Kelompok", "Uraian", "Rincian Perhitungan", "Volume", "Satuan", "Harga Satuan", "Jumlah"]
        lines = [*head, "Kolom: " + " | ".join(columns)]
        for item in self.items[:max_rows]:
            values = [
                " ".join(part for part in (item.akun, item.akun_uraian) if part), item.komponen, " > ".join(item.kelompok),
                item.uraian, item.rincian_perhitungan, None if item.volume is None else _number(item.volume), item.satuan,
                _rupiah(item.harga_satuan), _rupiah(item.jumlah),
            ]
            lines.append("; ".join(f"{name}: {value}" for name, value in zip(columns, values) if value))
        omitted = len(self.items) - max_rows
        if omitted > 0:
            lines.append(f"({omitted} baris lainnya tidak ditampilkan)")
        return "\n".join(lines), omitted > 0


def _rupiah(value: int | float | None) -> str | None:
    return None if value is None else "Rp" + _number(value)


def rupiah(value: int | float) -> str:
    """Nilai rupiah seperti di RAB, mis. ``Rp587.384.000``."""
    return "Rp" + _number(value)


def _number(value: int | float) -> str:
    if isinstance(value, float) and not value.is_integer():
        return str(value).replace(".", ",")
    return f"{int(value):,}".replace(",", ".")


def _walk(node: dict[str, Any], akun: dict[str, Any] | None, komponen: str | None, kelompok: tuple[str, ...],
          items: list[RabItem], ro_nodes: list[dict[str, Any]], components: list[str]) -> None:
    tipe = node.get("tipe")
    if tipe == "ro":
        ro_nodes.append(node)
    elif tipe == "komponen":
        komponen = " ".join(part for part in (node.get("kode"), node.get("uraian")) if part) or None
        if komponen:
            components.append(komponen)
    elif tipe == "akun":
        akun = node
    elif node.get("uraian") or node.get("label"):
        kelompok = (*kelompok, str(node.get("uraian") or node.get("label")))
    for item in node.get("items") or []:
        items.append(RabItem(
            uraian=item.get("uraian"), rincian_perhitungan=item.get("rincian_perhitungan"), volume=item.get("volume"),
            satuan=item.get("satuan"), harga_satuan=item.get("harga_satuan"), jumlah=item.get("jumlah"),
            rumus_uraian=item.get("rumus_uraian"), akun=(akun or {}).get("kode"), akun_uraian=(akun or {}).get("uraian"),
            komponen=komponen, kelompok=kelompok,
        ))
    for child in node.get("children") or []:
        _walk(child, akun, komponen, kelompok, items, ro_nodes, components)


def parse_rab(payload: Any) -> RabDocument:
    if not isinstance(payload, dict) or not isinstance(payload.get("metadata"), dict) or not isinstance(payload.get("struktur"), list):
        raise ExtractionFormatError("Hasil ekstraksi RAB tidak memuat metadata dan struktur")
    version = str(payload.get("parser_version") or "")
    if not version.startswith(SUPPORTED_RAB_MAJOR):
        raise ExtractionFormatError(f"Versi parser RAB {version or '(kosong)'} belum didukung")
    items: list[RabItem] = []
    ro_nodes: list[dict[str, Any]] = []
    components: list[str] = []
    for root in payload["struktur"]:
        if not isinstance(root, dict):
            raise ExtractionFormatError("Struktur RAB berisi simpul yang bukan objek")
        _walk(root, None, None, (), items, ro_nodes, components)
    total = payload.get("total") if isinstance(payload.get("total"), dict) else {}
    return RabDocument(version, payload["metadata"], tuple(payload.get("peringatan") or ()), tuple(items), tuple(ro_nodes), total,
                       components=tuple(components))

# ---------------------------------------------------------------------------
# Hasil Lapis A (format_check)
# ---------------------------------------------------------------------------

FORMAT_STATUSES = ("Sesuai", "Tidak Sesuai atau perlu revisi", "Terjadi Kesalahan pada proses")


@dataclass(frozen=True)
class FormatCheckItem:
    item_code: str
    status: str
    alasan: str
    bukti: tuple[dict[str, Any], ...] = ()
    saran: str = ""
    rincian: dict[str, Any] | None = None  # tabel rincian Tim A (IV.B-D), lihat ``tima.detail_table``


@dataclass(frozen=True)
class FormatCheck:
    ruleset_version: str
    items: tuple[FormatCheckItem, ...]
    warnings: tuple[dict[str, Any], ...]

    def by_code(self) -> dict[str, FormatCheckItem]:
        return {item.item_code: item for item in self.items}


def parse_format_check(payload: Any) -> FormatCheck:
    """Hasil pemeriksaan format berbasis aturan Tim A (butir Bagian I kecuali I.M-I.R, Bagian III, IV.B-D)."""
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ExtractionFormatError("Hasil Lapis A tidak memuat daftar items")
    version = payload.get("ruleset_version")
    if not isinstance(version, str) or not version.strip():
        raise ExtractionFormatError("Hasil Lapis A tidak memuat ruleset_version")
    items, seen = [], set()
    for index, entry in enumerate(payload["items"], start=1):
        if not isinstance(entry, dict) or not isinstance(entry.get("item_code"), str) or not entry["item_code"].strip():
            raise ExtractionFormatError(f"Butir Lapis A ke-{index} tidak punya item_code")
        code = entry["item_code"].strip()
        if entry.get("status") not in FORMAT_STATUSES:
            raise ExtractionFormatError(f"Butir Lapis A {code}: status harus salah satu dari {', '.join(FORMAT_STATUSES)}")
        if not isinstance(entry.get("alasan"), str):
            raise ExtractionFormatError(f"Butir Lapis A {code}: alasan harus berupa teks")
        if code in seen:
            raise ExtractionFormatError(f"Butir Lapis A {code} muncul lebih dari sekali")
        seen.add(code)
        if not isinstance(entry.get("saran", ""), str):
            raise ExtractionFormatError(f"Butir Lapis A {code}: saran harus berupa teks")
        rincian = entry.get("rincian")
        if rincian is not None and not (isinstance(rincian, dict) and isinstance(rincian.get("tables"), list)):
            raise ExtractionFormatError(f"Butir Lapis A {code}: rincian harus berupa objek dengan daftar tables")
        items.append(FormatCheckItem(code, entry["status"], entry["alasan"], tuple(entry.get("bukti") or ()), entry.get("saran", "").strip(),
                                     rincian))
    return FormatCheck(version.strip(), tuple(items), tuple(payload.get("peringatan") or ()))

# ---------------------------------------------------------------------------
# Pembungkus: hasil extract()
# ---------------------------------------------------------------------------

# --- identitas RO menurut TOR (opsional; untuk prompt LLM Tim B) ---------------------------------

MAX_IDENTITY_CHARS = 300  # isian identitas berupa satu nilai; teks panjang berarti ekstraksi salah tangkap

# (kunci di ``identitas`` hasil ekstraksi, label di prompt)
TOR_IDENTITY_FIELDS = (
    ("program", "Program"),
    ("kegiatan", "Kegiatan"),
    ("klasifikasi_rincian_output", "Klasifikasi Rincian Output"),
    ("rincian_output", "Rincian Output"),
    ("volume", "Volume Rincian Output"),
    ("satuan", "Satuan Rincian Output"),
)


@dataclass(frozen=True)
class TorIdentity:
    """Isian identitas yang terbaca dari TOR; hanya yang berisi."""

    values: tuple[tuple[str, str], ...] = ()


def parse_identity(value: Any) -> TorIdentity | None:
    """``identitas`` dari ``extract()``: objek berisi teks (opsional). Kunci lain dan isian kosong diabaikan."""
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ExtractionFormatError("identitas harus berupa objek")
    values = []
    for key, _ in TOR_IDENTITY_FIELDS:
        text = value.get(key)
        if isinstance(text, (str, int, float)) and not isinstance(text, bool):
            text = " ".join(str(text).split())[:MAX_IDENTITY_CHARS]
            if text:
                values.append((key, text))
    return TorIdentity(tuple(values)) if values else None


def parse_pages(value: Any, key: str = "tor_halaman") -> tuple[TorPage, ...]:
    """``tor_halaman``/``rab_halaman`` dari ``extract()`` (opsional): ``[{"halaman": int, "teks": str}]``; halaman kosong
    diabaikan."""
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ExtractionFormatError(f"{key} harus berupa daftar")
    pages = []
    for entry in value:
        if (not isinstance(entry, Mapping) or not isinstance(entry.get("halaman"), int) or isinstance(entry.get("halaman"), bool)
                or entry["halaman"] < 1 or not isinstance(entry.get("teks"), str)):
            raise ExtractionFormatError(f"Setiap {key} berisi halaman (bilangan mulai 1) dan teks")
        if entry["teks"].strip():
            pages.append(TorPage(entry["halaman"], searchable(entry["teks"]), raw=entry["teks"]))
    return tuple(sorted(pages, key=lambda page: page.number))


# --- bahan penilaian I.M-I.R dari pipeline Tim A (opsional) -------------------------------------

TIM_A_CODES = ("I.M.1", "I.M.2", "I.M.3", "I.N.1", "I.O.1", "I.O.2", "I.O.3", "I.P", "I.Q", "I.R")


@dataclass(frozen=True)
class TimAField:
    """Status satu butir I.M.1-I.R menurut ekstraktor Tim A (``sft_material``)."""

    label: str
    label_found: bool  # judul/label bagian terdeteksi
    present: bool  # isi bagian ditemukan (dengan atau tanpa judul)
    filled: bool  # isinya tidak kosong
    inside_parent: bool | None = None  # sub-bagian I.M.2/I.M.3/I.O.2/I.O.3 berada di dalam induknya; None: tidak berlaku

    @property
    def judged(self) -> bool:
        """Dikirim ke model: judul terdeteksi dan isinya ada (``_judged`` Tim A)."""
        return self.label_found and self.present and self.filled


@dataclass(frozen=True)
class TimAUnit:
    """Satu panggilan model Tim A: kode butir urut "Butir dinilai" dan pesan user persis seperti data latih."""

    codes: tuple[str, ...]
    message: str  # I.Q: tanpa blok "Data Pembanding RAB"

    @property
    def content(self) -> str:
        """Isi bagian di pesan (sesudah baris "Bagian: ..."), untuk memeriksa kutipan jawaban model."""
        head, _, rest = self.message.partition("\nBagian: ")
        return rest.partition("\n")[2] if rest else head


@dataclass(frozen=True)
class TimAMaterial:
    units: tuple[TimAUnit, ...]
    fields: tuple[tuple[str, TimAField], ...]
    tor_cost: int | None = None  # total biaya di bagian Biaya TOR, bila dapat dipastikan

    def field(self, code: str) -> TimAField | None:
        return dict(self.fields).get(code)

    def unit_for(self, codes: Iterable[str]) -> TimAUnit | None:
        wanted = set(codes)
        return next((unit for unit in self.units if wanted & set(unit.codes)), None)


def _flag(entry: Mapping[str, Any], key: str) -> bool:
    value = entry.get(key)
    if not isinstance(value, bool):
        raise ExtractionFormatError(f"tim_a.butir.*.{key} harus true/false")
    return value


def parse_tim_a(value: Any) -> TimAMaterial | None:
    """``tim_a`` dari ``extract()`` (opsional): ``{"unit": [{"kode": [...], "pesan": str}], "butir": {...}, "biaya_tor"}``."""
    if value is None:
        return None
    if not isinstance(value, Mapping) or not isinstance(value.get("unit"), list) or not isinstance(value.get("butir"), Mapping):
        raise ExtractionFormatError("tim_a harus berisi unit (daftar) dan butir (objek)")
    units = []
    for entry in value["unit"]:
        codes = entry.get("kode") if isinstance(entry, Mapping) else None
        if (not isinstance(codes, list) or not codes or not all(code in TIM_A_CODES for code in codes)
                or not isinstance(entry.get("pesan"), str) or not entry["pesan"].strip()):
            raise ExtractionFormatError("Setiap tim_a.unit berisi kode (kode butir I.M.1-I.R) dan pesan")
        units.append(TimAUnit(tuple(codes), entry["pesan"]))
    fields = []
    for code, entry in value["butir"].items():
        if code not in TIM_A_CODES or not isinstance(entry, Mapping):
            raise ExtractionFormatError(f"tim_a.butir berisi kode yang tidak dikenal: {code}")
        inside = entry.get("di_dalam_induk")
        fields.append((code, TimAField(str(entry.get("label") or code), _flag(entry, "label_ditemukan"), _flag(entry, "ada"),
                                       _flag(entry, "terisi"), inside if isinstance(inside, bool) else None)))
    cost = value.get("biaya_tor")
    cost = cost if isinstance(cost, int) and not isinstance(cost, bool) and cost > 0 else None
    return TimAMaterial(tuple(units), tuple(fields), cost)


SUPPORTED_SCHEMA_MAJOR = "2."
EXTRACTION_PATHS = ("team1", "docling_fallback")
_REQUIRED_KEYS = ("schema_version", "tor", "rab", "format_check", "extraction_path", "warnings")


@dataclass(frozen=True)
class Extraction:
    """Hasil ``extract()`` yang sudah diperiksa; dokumen yang gagal diekstrak bernilai ``None``."""

    tor: TorDocument | None
    rab: RabDocument | None
    format_check: FormatCheck | None
    extraction_path: str
    warnings: tuple[str, ...]
    identity: TorIdentity | None = None


def parse_extraction(result: Any) -> Extraction:
    """Periksa dict dari ``extract()`` (kontrak: docs/api/team-a-extraction.md) dan baca tiap bagiannya."""
    if not isinstance(result, dict):
        raise ExtractionFormatError("Hasil ekstraksi bukan objek")
    missing = [key for key in _REQUIRED_KEYS if key not in result]
    if missing:
        raise ExtractionFormatError(f"Hasil ekstraksi tidak memuat: {', '.join(missing)}")
    if not str(result["schema_version"]).startswith(SUPPORTED_SCHEMA_MAJOR):
        raise ExtractionFormatError(f"schema_version {result['schema_version']} belum didukung")
    if result["extraction_path"] not in EXTRACTION_PATHS:
        raise ExtractionFormatError(f"extraction_path harus salah satu dari {', '.join(EXTRACTION_PATHS)}")
    if not isinstance(result["warnings"], list) or not all(isinstance(w, str) for w in result["warnings"]):
        raise ExtractionFormatError("warnings harus berupa daftar teks")
    if result["tor"] is None and result["rab"] is None:
        raise ExtractionFormatError("TOR dan RAB sama-sama tidak berhasil diekstrak")
    return Extraction(
        tor=None if result["tor"] is None else replace(parse_tor(result["tor"]), pages=parse_pages(result.get("tor_halaman")),
                                                       tim_a=parse_tim_a(result.get("tim_a"))),
        rab=None if result["rab"] is None else replace(parse_rab(result["rab"]),
                                                       pages=parse_pages(result.get("rab_halaman"), "rab_halaman")),
        format_check=None if result["format_check"] is None else parse_format_check(result["format_check"]),
        extraction_path=result["extraction_path"], warnings=tuple(result["warnings"]),
        identity=parse_identity(result.get("identitas")),
    )
