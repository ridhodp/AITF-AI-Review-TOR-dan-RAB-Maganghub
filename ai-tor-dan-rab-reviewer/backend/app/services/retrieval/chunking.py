"""Chunking TOR: bersihkan rows ekstraktor lalu potong PER SECTION (maks. cfg.tor_chunk[0] token, overlap cfg.tor_chunk[1]).

Aturan:
- Satu section = satu chunk bila muat; bila lebih, dipotong per ~maks token dan SETIAP potongan diawali judul section.
- Tabel [table]...[/table] dijaga utuh. Hanya tabel yang sendirian melebihi anggaran yang dipotong: per baris utuh,
  header diulang, tiap potongan tetap dibungkus [table]...[/table] dan diawali judul section.

Masukan: list baris ekstraktor, tiap baris {"section_title": str, "context": str} (field "type" dan "page_numbers" opsional).
    blocks = load_tor_blocks("CAA.001", rows)
    nodes = build_tor_nodes(blocks, cfg)       # list TextNode; teks node = judul + isi
"""
import logging
import re
from pathlib import Path

from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.schema import TextNode
from llama_index.core.utils import get_tokenizer

logger = logging.getLogger(__name__)


# ====================================================================================================
# 1. MUAT & BERSIHKAN TOR
# ====================================================================================================

NOISE = [re.compile(p, re.I | re.S) for p in (
    r"^\[Tanda tangan:.*\]$",
    r"^time schedule$",
    r"^\|\s*Rp\.?\s*\|.*Disburs\w*.*$",
)]


MASK = re.compile(r"\s*\[MASKED [^\]]*\]", re.I)


RO_RE = re.compile(r"^(?:Rincian Output|Keluaran \(Output\)|Output):\s*(.+)$", re.M)


KEG_RE = re.compile(r"^Kegiatan:\s*(.+)$", re.M)


def clean(text):
    return MASK.sub("", (text or "").strip()).strip()


def is_cover(text):
    return "Program:" in text and "Kegiatan:" in text


RO_USUL = re.compile(r"(?:mengusulkan|mengajukan|usulan)\s+Rincian Output\s+(.{3,120}?)\s+(?:sebagai|untuk|guna|agar|yang|dalam|dengan)\b", re.I)


RO_AKAN = re.compile(r"Rincian Output\s+(?!:)(.{3,80}?)\s+akan\b", re.I)


def ro_from_text(rows):
    """Nama RO dari isi TOR (tanpa cover) -> str | None. Kode angka ('Rincian Output: 101') hanya jadi cadangan terakhir."""
    for rx in (RO_USUL, RO_AKAN):
        for r in rows:
            m = rx.search(r["text"])
            if m:
                return m.group(1).strip()
    for r in rows:
        m = RO_RE.search(r["text"])
        if m:
            return m.group(1).strip() if not m.group(1).strip().isdigit() else f"Rincian Output {m.group(1).strip()}"
    return None


def add_tor_title(rows):
    """Judul tiap TOR dari cover (Rincian Output, atau Kegiatan); tanpa cover -> dari isi (ro_from_text); lalu nama file."""
    titles = {}
    for r in rows:
        if r["is_cover"]:
            m = RO_RE.search(r["text"]) or KEG_RE.search(r["text"])
            if m:
                titles.setdefault((r["file"], r["tor_index"]), m.group(1).strip())
    for key in {(r["file"], r["tor_index"]) for r in rows} - set(titles):
        t = ro_from_text([r for r in rows if (r["file"], r["tor_index"]) == key])
        if t:
            titles[key] = t
    for r in rows:
        r["tor_title"] = titles.get((r["file"], r["tor_index"])) or Path(r["file"]).stem[:60]
    return rows


_HEADING = re.compile(r"^\s*#+\s*", re.M)


_TABLE_TAG = re.compile(r"\[/?table\]", re.I)


def _norm(text):
    """Pembanding duplikasi: tanpa penanda heading (#), tag [table], spasi/baris baru, dan huruf besar-kecil."""
    return " ".join(_TABLE_TAG.sub(" ", _HEADING.sub("", text)).lower().split())


def drop_duplicate_children(rows, min_chars=100):
    """Baris yang seluruh isinya sudah ada di baris lain yang LEBIH PANJANG (induk) dibuang; baris induk dipertahankan.
    Judul baris yang dibuang disimpan di `alias` induknya, sehingga pencarian judul ('dasar hukum') tetap menemukan induk.
    Baris kembar persis: yang pertama dipertahankan. Dibandingkan per (file, tor_index)."""
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault((r["file"], r["tor_index"]), []).append(i)
    norm, drop = {i: _norm(r["text"]) for i, r in enumerate(rows)}, {}
    for idx in groups.values():
        for i in idx:
            if len(norm[i]) < min_chars:
                continue
            parents = [j for j in idx if j != i and norm[i] in norm[j] and (len(norm[j]) > len(norm[i]) or (norm[j] == norm[i] and j < i))]
            if parents:
                drop[i] = max(parents, key=lambda j: (len(norm[j]), -j))
    for i, j in drop.items():
        root = j
        while root in drop:
            root = drop[root]
        rows[root].setdefault("alias", [])
        for t in [rows[i]["section_title"], *rows[i].get("alias", [])]:
            if t and t != rows[root]["section_title"] and t not in rows[root]["alias"]:
                rows[root]["alias"].append(t)
        logger.info(f"  duplikat dibuang: {rows[i]['section_title']!r} (isi sudah ada di {rows[root]['section_title']!r})")
    return [r for i, r in enumerate(rows) if i not in drop]


def group_blocks(rows):
    """Baris berurutan dengan section_title sama -> satu blok. Return [((file, tor_index, title), [rows])]."""
    blocks = []
    for r in rows:
        key = (r["file"], r["tor_index"], r["section_title"])
        if blocks and blocks[-1][0] == key:
            blocks[-1][1].append(r)
        else:
            blocks.append((key, [r]))
    return blocks


def _pages(value):
    """`page_numbers` dari ekstraktor (3, "3", atau [3, 4]) -> list int; tidak ada -> []."""
    values = value if isinstance(value, list) else [value]
    return [int(v) for v in values if str(v).strip().isdigit()]


def parse_rows(name, data):
    """Rows ekstraktor [{section_title, context}] -> baris internal. Satu TOR per panggilan (tor_index = 0)."""
    out = []
    for row in data:
        text = clean(row.get("context"))
        if not text or any(p.match(text) for p in NOISE):
            continue
        out.append({"file": name, "tor_index": 0, "section_title": row.get("section_title") or "",
                    "type": row.get("type") or "paragraph", "is_cover": is_cover(text), "text": text, "pages": _pages(row.get("page_numbers"))})
    return out


def load_tor_blocks(name, data):
    """-> blok [((file, tor_index, judul), [baris])] setelah pembersihan dan pembuangan baris child yang duplikat."""
    rows = add_tor_title(drop_duplicate_children(parse_rows(name, data)))
    blocks = group_blocks(rows)
    logger.info(f"TOR: {name} | {len(rows)} baris, {len(blocks)} blok")
    return blocks


# ====================================================================================================
# 2. CHUNKING PER SECTION (maks. cfg.tor_chunk[0] token, overlap cfg.tor_chunk[1])
# ====================================================================================================

_tokenize = get_tokenizer()
SEP_ROW = r"^\|[\s:\-|]+\|$"
TABLE = re.compile(r"\[table\].*?(?:\[/table\]|\[table\])", re.S | re.I)   # penutup [table] (salah ketik) ikut ditoleransi
_TABLE_OPEN = re.compile(r"^\s*\[table\]\s*", re.I)
_TABLE_CLOSE = re.compile(r"\s*\[/?table\]\s*$", re.I)


def n_tokens(text):
    return len(_tokenize(text))


def split_text(text, size, overlap):
    """Potong teks per kalimat sampai <= size token, dengan overlap."""
    return [c for c in SentenceSplitter(chunk_size=size, chunk_overlap=overlap).split_text(text) if c.strip()]


def _wrap_table(lines):
    return "[table]\n" + "\n".join(lines) + "\n[/table]"


def _table_lines(table):
    """Isi tabel -> baris (header, pemisah, data). Lanjutan teks tanpa '|' menempel ke baris sebelumnya."""
    inner = _TABLE_CLOSE.sub("", _TABLE_OPEN.sub("", table))
    lines = []
    for line in inner.split("\n"):
        if not line.strip():
            continue
        if lines and not line.lstrip().startswith("|"):
            lines[-1] += " " + line.strip()
        else:
            lines.append(line.strip())
    return lines


def split_table_rows(table, budget):
    """Tabel > budget token -> potongan per BARIS utuh (tidak pernah di tengah sel). Header (+ baris pemisah) diulang
    di tiap potongan dan tiap potongan dibungkus [table]...[/table]. Satu baris yang sendirian > budget tetap utuh."""
    lines = _table_lines(table)
    head = lines[:2] if len(lines) > 1 and re.match(SEP_ROW, lines[1]) else lines[:1]
    rows = lines[len(head):]
    base = n_tokens("\n".join(head)) + 4
    out, cur, cur_tok = [], [], base
    for r in rows:
        t = n_tokens(r)
        if cur and cur_tok + t > budget:
            out.append(_wrap_table(head + cur))
            cur, cur_tok = [], base
        cur.append(r)
        cur_tok += t
    if cur:
        out.append(_wrap_table(head + cur))
    return out or [_wrap_table(lines)]


def _segments(text):
    """Teks section -> [("text"|"table", isi)]; tabel dinormalkan jadi [table]\\n...\\n[/table] (penanda selalu seimbang)."""
    segs, pos = [], 0
    for m in TABLE.finditer(text):
        if text[pos:m.start()].strip():
            segs.append(("text", text[pos:m.start()].strip()))
        segs.append(("table", _wrap_table(_table_lines(m.group(0)))))
        pos = m.end()
    if text[pos:].strip():
        segs.append(("text", text[pos:].strip()))
    return segs


def chunk_section(title, text, size, overlap):
    """Satu section = satu chunk bila muat (<= size token termasuk judul). Bila lebih: dipotong per ~size token, tiap potongan
    diawali judul section. Tabel [table]...[/table] dijaga utuh; hanya tabel yang sendirian > anggaran yang dipotong
    (per baris utuh, header diulang). Teks dipotong per kalimat dengan overlap."""
    head = (title or "").strip()
    budget = max(size - n_tokens(head) - 4, 64)
    segs = _segments(text)
    whole = "\n".join(s for _, s in segs)
    if n_tokens(whole) <= budget:
        pieces = [whole]
    else:
        pieces, cur, cur_tok = [], [], 0

        def flush():
            nonlocal cur, cur_tok
            if cur:
                pieces.append("\n".join(cur))
            cur, cur_tok = [], 0

        def add(s, new=False):
            nonlocal cur_tok
            t = n_tokens(s)
            if new or (cur and cur_tok + t > budget):
                flush()
            cur.append(s)
            cur_tok += t

        for kind, seg in segs:
            if kind == "table":
                if n_tokens(seg) <= budget:
                    add(seg)
                else:
                    flush()
                    pieces.extend(split_table_rows(seg, budget))
            else:
                for i, part in enumerate(split_text(seg, budget, overlap)):
                    add(part, new=i > 0)   # potongan teks berurutan selalu chunk sendiri agar overlap tidak terduplikasi
        flush()
    return [f"{head}\n{p}" if head else p for p in pieces]


def _compact(text):
    """Teks tanpa spasi dan tag [table], agar potongan chunk bisa dicari lagi di teks baris asalnya."""
    return "".join(_TABLE_TAG.sub("", text).split())


def piece_pages(pieces, units):
    """Halaman tiap potongan (hasil chunk_section atas `units`) -> list [list int]. Hanya baris yang teksnya masuk
    ke potongan itu yang dihitung. Baris tanpa halaman tidak menyumbang apa pun."""
    whole, owner = "", []
    for u in units:
        t = _compact(u["text"])
        whole += t
        owner += [u["pages"]] * len(t)
    out, cursor = [], 0
    for piece, head in pieces:
        body = piece[len(head) + 1:] if head else piece
        pages, first = set(), None
        for line in filter(None, map(_compact, body.split("\n"))):
            pos = whole.find(line, cursor)
            if pos < 0:                      # header tabel yang diulang ada sebelum cursor
                pos = whole.find(line)
            if pos < 0:
                continue
            first = pos if first is None else first
            for i in range(pos, pos + len(line)):
                pages.update(owner[i])
        cursor = cursor if first is None else max(cursor, first)
        out.append(sorted(pages))
    return out


def _node(text, file, tor_index, block_no, title, units, kind, pages):
    meta = {
        "file": file, "section_id": f"TOR{tor_index}-{block_no:02d}",
        "section_title": title, "tor_index": tor_index, "tor_title": units[0]["tor_title"], "type": kind, "pages": pages,
        "alias_judul": " | ".join(dict.fromkeys(a for u in units for a in u.get("alias", []))),   # judul baris duplikat yang dibuang
    }
    # judul sudah ada di dalam teks chunk, jadi tidak ada metadata yang ikut di-embed
    return TextNode(text=text, metadata=meta, excluded_embed_metadata_keys=list(meta), excluded_llm_metadata_keys=list(meta))


def chunk_blocks(blocks, size, overlap):
    nodes, block_no = [], {}
    for (file, tor_index, title), units in blocks:
        block_no[(file, tor_index)] = block_no.get((file, tor_index), 0) + 1
        pieces = [(u["text"], "cover", u["pages"]) for u in units if u["is_cover"]]   # cover tetap utuh, chunk sendiri
        rest = [u for u in units if not u["is_cover"]]
        if rest:
            texts = chunk_section(title, "\n".join(u["text"] for u in rest), size, overlap)
            head = (title or "").strip()
            pieces += [(t, "paragraph", p) for t, p in zip(texts, piece_pages([(t, head) for t in texts], rest))]
        nodes += [_node(t, file, tor_index, block_no[(file, tor_index)], title, units, k, p) for t, k, p in pieces]
    return nodes


def build_tor_nodes(blocks, cfg):
    nodes = chunk_blocks(blocks, *cfg.tor_chunk)
    logger.info(f"{len(nodes)} chunk TOR (section, maks {cfg.tor_chunk[0]} token)")
    return nodes
