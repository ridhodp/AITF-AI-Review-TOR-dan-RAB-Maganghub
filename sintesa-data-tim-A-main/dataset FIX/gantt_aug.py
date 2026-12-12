"""Augmentasi tabel jadwal (Gantt) untuk kelompok Strategi (I.O.2/I.O.3/I.O.1) dan Kurun Waktu (I.P).

Tujuan: model membaca SEMUA bentuk tabel jadwal yang dihasilkan ekstraktor dan yang ditulis penyusun TOR:
  - kolom waktu berisi nomor bulan    | 1 | Penyusunan laporan | 1, 2, 3 |      ("1-3", "1 s.d. 3", "4, 7, 10")
  - kolom waktu berisi nama bulan     | ... | Jan, Feb |  /  | Februari - Maret |  /  | Januari s.d. April 2026 |
  - 12 kolom bulan bertanda           | ... | X |   | ✓ |  ...   (angka atau nama bulan di judul kolom)
  - judul dua baris (Tahun 2026 di atas, 1..12 di baris pertama)  — bentuk hasil ekstraksi sel gabungan
  - kolom triwulan bertanda           | TW I | TW II | TW III | TW IV |
  - baris per bulan                   | Bulan | Kegiatan |  -> | Februari - Maret | Pengumpulan data |
  - judul kelompok bertingkat tanpa bulan: A / 1 / a. / b. / -   (judul tidak wajib berisi bulan)
dan contoh NEGATIF di bentuk yang sama:
  - GANTT_TANPA_WAKTU  : tabel aktivitas lengkap tetapi seluruh sel waktunya kosong (mis. warna sel hilang saat ekstraksi)
  - GANTT_TANPA_TAHAPAN: (Strategi) kolom bulan terisi tetapi kolom aktivitas kosong

Setiap baris baru = salinan baris LOGIS yang tabelnya ditulis ulang; label dihitung dari isi, alasan dibuat ulang oleh LLM.
Baris baru tetap di split yang sama dengan baris asalnya (tidak ada kebocoran antar split).

Langkah:
  1) python gantt_aug.py plan --inp kelompok_out_15k_801010_iq3 --out gantt_plan --sysprompts sysprompts_kelompok_gantt.json
       -> gantt_plan/rows_aug.jsonl, gantt_plan/alasan_requests_gantt.jsonl, gantt_plan/contoh.md, gantt_plan/laporan.txt
  2) python gen_alasan_kelompok.py --requests gantt_plan/alasan_requests_gantt.jsonl --out alasan_gantt.jsonl --limit 20   (uji)
     python gen_alasan_kelompok.py --requests gantt_plan/alasan_requests_gantt.jsonl --out alasan_gantt.jsonl --workers 8 (2x)
  3) python gantt_aug.py terapkan --inp kelompok_out_15k_801010_iq3 --plan gantt_plan --alasan alasan_gantt.jsonl \
                                  --out kelompok_out_15k_801010_iq4 --sysprompts sysprompts_kelompok_gantt.json
     -> semua baris Strategi & Kurun Waktu memakai system prompt baru (+ aturan tabel jadwal), baris augmentasi ditambahkan.
"""
import argparse
import collections
import hashlib
import json
import random
import re
from pathlib import Path

import build_sft_perunsur as bp
from koreksi_iq import fix_typo

SPLITS = ("train", "val", "test")
G_STRAT = "Strategi Pencapaian Keluaran"
G_WAKTU = "Kurun Waktu Pencapaian Keluaran"
CODES = {G_STRAT: ["I.O.2", "I.O.3", "I.O.1"], G_WAKTU: ["I.P"]}
TIME_CODE = {G_STRAT: "I.O.3", G_WAKTU: "I.P"}

GANTT_RULE = (
    "- Tabel jadwal (Gantt) dapat berbentuk: kolom 'Bulan ke-'/'Waktu' berisi nomor atau nama bulan (1 = Januari s.d. "
    "12 = Desember; mis. '1, 2, 3', '1-3', 'Jan, Feb', 'Februari - Maret'); kolom per bulan atau triwulan yang ditandai "
    "(X, centang, angka, persen); atau baris per bulan. Semuanya keterangan waktu yang sah. Baris judul kelompok aktivitas "
    "(mis. bernomor 'A' atau '1' lalu diikuti sub-aktivitas '-', 'a.', 'b.') tidak wajib berisi bulan; yang dinilai waktu "
    "pada sub-aktivitasnya. Tabel jadwal yang seluruh sel waktunya kosong berarti tidak ada keterangan waktu.\n")
RULE_ANCHOR = "- Tabel rusak sehingga kriteria tak bisa dinilai"

# ------------------------------------------------------------------------------------------------- bulan
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
         "November", "Desember"]
BLN3 = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Ags", "Sep", "Okt", "Nov", "Des"]
_MON = [("jan", 1), ("feb", 2), ("peb", 2), ("mar", 3), ("apr", 4), ("mei", 5), ("may", 5), ("jun", 6), ("jul", 7),
        ("agu", 8), ("ags", 8), ("agt", 8), ("aug", 8), ("sep", 9), ("okt", 10), ("oct", 10), ("nov", 11), ("nop", 11),
        ("des", 12), ("dec", 12)]
MON_WORD = re.compile(r"\b(jan|feb|peb|mar|apr|mei|may|jun|jul|agu|ags|agt|aug|sep|okt|oct|nov|nop|des|dec)[a-z]*\b", re.I)
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "1": 1, "2": 2, "3": 3, "4": 4}
TW_RX = re.compile(r"\b(?:tw|triwulan|kuartal|q)\s*[-.]?\s*(iv|iii|ii|i|[1-4])\b", re.I)
RANGE_SEP = re.compile(r"^\s*(?:-|–|—|s\.?\s?d\.?|sampai(?:\s+dengan)?|hingga|to)\s*$", re.I)
NOT_MONTH_HDR = re.compile(r"minggu|pekan|hari|jam|tanggal", re.I)
TIME_HDR = re.compile(r"bulan|waktu|jadwal|periode|triwulan|timeline|pelaksanaan\s*\(|tahun\s*20\d\d|\b20\d\d\b", re.I)
ACT_HDR = re.compile(r"kegiatan|aktivitas|aktifitas|tahap|uraian|komponen|rincian|langkah|deskripsi|pekerjaan|program", re.I)
NO_HDR = re.compile(r"^(?:no\.?|nomor|#)$", re.I)
NUMBERING = re.compile(r"^(?:[A-Z]|[a-z]|[IVX]{1,4}|\d{1,2})[.)]?$|^[-•●▪*]$")


def month_of(tok: str):
    t = tok.strip().lower()
    for p, n in _MON:
        if t.startswith(p):
            return n
    return None


def header_month(cell: str):
    """Judul kolom satu bulan: '1'..'12', 'Jan', 'Januari', 'Bulan 3', 'M3'. None bila bukan."""
    c = cell.strip()
    m = re.fullmatch(r"(?:bulan\s*(?:ke-?\s*)?|m)?\s*(\d{1,2})", c, re.I)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(1))
    if re.fullmatch(r"[A-Za-z]{3,10}\.?(?:\s+20\d\d)?", c):
        return month_of(c)
    return None


def header_quarter(cell: str):
    m = TW_RX.fullmatch(cell.strip()) or TW_RX.search(cell.strip())
    if m and len(cell.strip()) <= 14:
        return ROMAN[m.group(1).lower()]
    return None


def parse_months(text: str):
    """Isi sel waktu -> himpunan bulan (1..12). None bila tidak ada keterangan bulan yang bisa dibaca."""
    s = re.sub(r"<br\s*/?>", ", ", text or "", flags=re.I)
    s = re.sub(r"\b20\d\d\b", " ", s)
    s = re.sub(r"\bke-?\s*", " ", s, flags=re.I)
    if NOT_MONTH_HDR.search(s):
        return None
    toks = []                                         # (start, end, kind, value)
    for m in TW_RX.finditer(s):
        q = ROMAN[m.group(1).lower()]
        toks.append((m.start(), m.end(), "q", q))
    if toks:                                          # 'Triwulan II - III': angka romawi lanjutan = triwulan
        for m in re.finditer(r"\b(iv|iii|ii|i)\b", s, re.I):
            if not any(a <= m.start() < b for a, b, *_ in toks):
                toks.append((m.start(), m.end(), "q", ROMAN[m.group(1).lower()]))
    for m in MON_WORD.finditer(s):
        if not any(a <= m.start() < b for a, b, *_ in toks):
            toks.append((m.start(), m.end(), "m", month_of(m.group(0))))
    for m in re.finditer(r"(?<![\d.,])(\d{1,2})(?![\d.,]*\d)(?!\s*%)", s):
        if not any(a <= m.start() < b for a, b, *_ in toks):
            v = int(m.group(1))
            if not 1 <= v <= 12:
                return None
            toks.append((m.start(), m.end(), "n", v))
    if not toks:
        return None
    toks.sort()
    rest = s
    for a, b, *_ in sorted(toks, reverse=True):
        rest = rest[:a] + " " + rest[b:]
    if re.search(r"[A-Za-z]{4,}", re.sub(r"\b(?:dan|s\.?\s?d|sampai|dengan|hingga|bulan|setiap|tiap|tahun|to)\b", " ",
                                         rest, flags=re.I)):
        return None                                   # ada kata lain -> bukan sel waktu murni
    out = set()
    prev = None
    for i, (a, b, kind, v) in enumerate(toks):
        span = list(range(3 * v - 2, 3 * v + 1)) if kind == "q" else [v]
        if prev is not None and RANGE_SEP.match(s[prev[1]:a]):
            lo = prev[3][-1] if isinstance(prev[3], list) else prev[3]
            hi = span[-1]
            if lo <= hi:
                out.update(range(lo, hi + 1))
        out.update(span)
        prev = (a, b, kind, span if kind == "q" else v)
    return out or None


# ------------------------------------------------------------------------------------------------- tabel
def rows_of(ls):
    return [bp.cells(l) for l in ls if not bp.is_sep(l)]


def is_mark(c: str) -> bool:
    c = c.strip()
    return c not in ("", "-", "–", "0", "0%")


def _run(vals, need):
    """Kolom berurutan dengan nilai naik 1 per kolom (1..12 atau TW I..IV); run terpanjang bila >= need."""
    best, cur = {}, {}
    for j in sorted(vals):
        v = vals[j]
        if v and cur and j == max(cur) + 1 and v == cur[max(cur)] + 1:
            cur[j] = v
        else:
            cur = {j: v} if v else {}
        if len(cur) > len(best):
            best = dict(cur)
    return best if len(best) >= need else {}


def _pick_act_col(header, data, skip):
    cand = [j for j in range(len(header)) if j not in skip and not NO_HDR.match(header[j].strip())]
    if not cand:
        return None
    named = [j for j in cand if ACT_HDR.search(header[j])]
    pool = named or cand
    return max(pool, key=lambda j: sum(len(r[j]) if j < len(r) else 0 for r in data))


def _entry(row, act_cols, no_col):
    no = row[no_col].strip() if no_col is not None and no_col < len(row) else ""
    parts = [row[j].strip() for j in act_cols if j < len(row) and row[j].strip()]
    if len(parts) >= 2 and NUMBERING.match(parts[0]):          # sub-nomor di kolom tersendiri ("|  | a | Koordinasi |")
        no = (no + " " + parts[0]).strip() if not no else parts[0]
        parts = parts[1:]
    return no, " ".join(parts)


def parse_schedule(ls):
    """Tabel markdown -> {"entries": [{no, text, months, extras}], "extra_names": [...], "kind": ..., "year": ...} atau None."""
    rows = rows_of(ls)
    if len(rows) < 3:
        return None
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    header, data = rows[0], rows[1:]
    if any(NOT_MONTH_HDR.search(h) for h in header):
        return None
    year = next((m.group(0) for h in header + data[0] for m in [re.search(r"\b20\d\d\b", h)] if m), None)

    # A. kolom per bulan / triwulan (judul di baris 1 atau di baris data pertama)
    for hrow, body in ((header, data), (data[0], data[1:])):
        mcols = _run({j: header_month(c) for j, c in enumerate(hrow)}, 6)
        qcols = _run({j: header_quarter(c) for j, c in enumerate(hrow)}, 3)
        cols, kind = None, None
        if len(mcols) >= 6 and len(set(mcols.values())) == len(mcols):
            cols, kind = {j: [v] for j, v in mcols.items()}, "kolom-bulan"
        elif len(qcols) >= 3 and len(set(qcols.values())) == len(qcols):
            cols, kind = {j: list(range(3 * q - 2, 3 * q + 1)) for j, q in qcols.items()}, "kolom-triwulan"
        if not cols:
            continue
        first = min(cols)
        left = [j for j in range(first) if j not in cols]
        no_col = next((j for j in left if NO_HDR.match(header[j].strip())), None)
        act_cols = [j for j in left if j != no_col]
        extra = [j for j in range(ncol) if j not in cols and j not in left and j != no_col]
        ents = []
        if hrow is not header:                         # judul dua baris: teks kiri di baris bulan = judul kelompok
            no, text = _entry(hrow, act_cols, no_col)
            if text:
                ents.append({"no": no, "text": text, "months": [], "extras": [hrow[j] for j in extra]})
        for r in body:
            no, text = _entry(r, act_cols, no_col)
            ms = sorted({m for j, mm in cols.items() if is_mark(r[j]) for m in mm})
            if not text and not ms:
                continue
            ents.append({"no": no, "text": text, "months": ms, "extras": [r[j] for j in extra]})
        return _finish(ents, [header[j] for j in extra], kind, year)

    # B. satu kolom waktu (nomor/nama bulan, rentang, triwulan) — termasuk "baris per bulan"
    for tj, h in enumerate(header):
        if not TIME_HDR.search(h) or ACT_HDR.search(h) and not re.search(r"bulan|waktu|jadwal", h, re.I):
            continue
        vals = [r[tj].strip() for r in data]
        parsed = [parse_months(v) if v else None for v in vals]
        filled = [v for v in vals if v]
        okn = sum(p is not None for p in parsed)
        if len(filled) < 2 or okn < max(2, 0.6 * len(filled)):
            continue
        if any(v and p is None and v not in ("-",) for v, p in zip(vals, parsed)):
            continue                                  # ada sel waktu yang tidak terbaca -> jangan diubah
        no_col = next((j for j in range(ncol) if j != tj and NO_HDR.match(header[j].strip())), None)
        aj = _pick_act_col(header, data, {tj, no_col})
        if aj is None:
            return None
        sub = [j for j in range(ncol) if j not in (tj, no_col, aj) and j < aj and all(NUMBERING.match(r[j].strip()) or
                                                                                       not r[j].strip() for r in data)]
        act_cols = sub + [aj]
        extra = [j for j in range(ncol) if j not in (tj, no_col) and j not in act_cols]
        ents = []
        for r, p in zip(data, parsed):
            no, text = _entry(r, act_cols, no_col)
            if not text and not p:
                continue
            ents.append({"no": no, "text": text, "months": sorted(p or []), "extras": [r[j] for j in extra]})
        kind = "baris-per-bulan" if tj < aj else "kolom-waktu"
        return _finish(ents, [header[j] for j in extra], kind, year or next(
            (m.group(0) for m in [re.search(r"\b20\d\d\b", header[tj])] if m), None))
    return None


def _finish(ents, extra_names, kind, year):
    timed = [e for e in ents if e["months"] and e["text"]]
    if len(timed) < 2 or len(ents) > 40:
        return None
    # baris tanpa bulan harus judul kelompok (diikuti baris berbulan) — selain itu tabel tidak konsisten
    for i, e in enumerate(ents):
        if not e["months"] and not any(x["months"] for x in ents[i + 1:i + 6]):
            return None
    return {"entries": ents, "extra_names": extra_names, "kind": kind, "year": year}


# ------------------------------------------------------------------------------------------------- render
def fmt_months(ms, style):
    if not ms:
        return ""
    runs, cur = [], [ms[0]]
    for m in ms[1:]:
        if m == cur[-1] + 1:
            cur.append(m)
        else:
            runs.append(cur)
            cur = [m]
    runs.append(cur)
    if style == "num_list":
        return ", ".join(str(m) for m in ms)
    if style == "num_range":
        return ", ".join(str(r[0]) if len(r) == 1 else f"{r[0]}-{r[-1]}" for r in runs)
    if style == "num_sd":
        return ", ".join(str(r[0]) if len(r) == 1 else f"{r[0]} s.d. {r[-1]}" for r in runs)
    if style == "bln3_list":
        return ", ".join(BLN3[m - 1] for m in ms)
    if style == "bln_range":
        return ", ".join(BULAN[r[0] - 1] if len(r) == 1 else f"{BULAN[r[0] - 1]} - {BULAN[r[-1] - 1]}" for r in runs)
    if style == "bln_sd":
        return ", ".join(BULAN[r[0] - 1] if len(r) == 1 else f"{BULAN[r[0] - 1]} s.d. {BULAN[r[-1] - 1]}" for r in runs)
    raise ValueError(style)


MARKS = ["X", "x", "✓", "√", "v", "■", "●", "1"]


def _numbering(ents, rng, group_title):
    """Nomor/teks per baris; opsional bungkus dengan judul kelompok 'A <judul>' dan sub-nomor a./b./-."""
    out = [dict(e) for e in ents]
    if group_title and rng.random() < 0.45 and not any(not e["months"] for e in ents):
        top = rng.choice(["A", "1", "1.", "I"])
        style = rng.choice(["abc", "dash", "num"])
        sub = []
        in_text = rng.random() < 0.5                     # satu gaya per tabel: sub-nomor di kolom teks atau kolom No
        for i, e in enumerate(out):
            mark = {"abc": f"{chr(97 + i % 26)}.", "dash": "-", "num": f"{i + 1}."}[style]
            txt = re.sub(r"^\s*(?:\d{1,2}[.)]|[a-zA-Z][.)]|[-•])\s+", "", e["text"])
            if in_text:
                sub.append(dict(e, no="", text=f"{mark} {txt}"))
            else:
                sub.append(dict(e, no=mark, text=txt))
        out = [{"no": top, "text": group_title, "months": [], "extras": [""] * len(ents[0]["extras"])}] + sub
    return out


def render(sched, fmt, rng, year, neg=None, group_title=None):
    """neg: None | 'waktu' (kosongkan semua sel waktu) | 'tahapan' (kosongkan teks aktivitas)."""
    ents = _numbering(sched["entries"], rng, group_title) if neg != "tahapan" else [dict(e) for e in sched["entries"]]
    xn = sched["extra_names"]
    act_h = rng.choice(["Aktivitas/Sub Aktivitas", "Uraian Kegiatan", "Tahapan Kegiatan", "Kegiatan", "Aktivitas/Sub-aktivitas"])
    use_no = any(e["no"] for e in ents) or rng.random() < 0.5
    y = year or "2026"

    def act(e):
        return "" if neg == "tahapan" else e["text"]

    def months(e):
        return [] if neg == "waktu" else e["months"]

    autonum = use_no and not any(e["no"] for e in ents)          # nomor otomatis hanya bila tabel asal tanpa nomor

    def left(e, i):
        no = str(i + 1) if autonum else e["no"]
        return ([no] if use_no else []) + [act(e)] + list(e["extras"])

    lh = (["No"] if use_no else []) + [act_h] + xn
    lines = []
    if fmt.startswith("col_"):                                   # satu kolom waktu
        style = fmt[4:]
        th = rng.choice([f"Bulan ke- ({y})", f"Bulan ke ({y})", f"Bulan ({y})", "Waktu Pelaksanaan (Bulan ke-)",
                         f"Jadwal Pelaksanaan {y}", f"Waktu Pelaksanaan {y}"])
        if style.startswith("bln"):
            th = rng.choice([f"Waktu Pelaksanaan ({y})", f"Bulan ({y})", f"Jadwal {y}", "Waktu"])
        lines.append(bp.join_cells(lh + [th]))
        lines.append(bp.join_cells(["---"] * (len(lh) + 1)))
        for i, e in enumerate(ents):
            lines.append(bp.join_cells(left(e, i) + [fmt_months(months(e), style)]))
    elif fmt in ("grid_num", "grid_bln", "grid_2row"):          # 12 kolom bulan bertanda
        mark = rng.choice(MARKS)
        mh = [str(m) for m in range(1, 13)] if fmt != "grid_bln" else BLN3
        if fmt == "grid_2row":
            lines.append(bp.join_cells(lh + [f"Tahun {y}"] * 12))
            lines.append(bp.join_cells(["---"] * (len(lh) + 12)))
            lines.append(bp.join_cells([""] * len(lh) + mh))
        else:
            lines.append(bp.join_cells(lh + mh))
            lines.append(bp.join_cells(["---"] * (len(lh) + 12)))
        for i, e in enumerate(ents):
            ms = set(months(e))
            lines.append(bp.join_cells(left(e, i) + [mark if m in ms else "" for m in range(1, 13)]))
    elif fmt == "grid_tw":                                       # kolom triwulan
        mark = rng.choice(MARKS[:6])
        th = rng.choice([["TW I", "TW II", "TW III", "TW IV"], ["Triwulan I", "Triwulan II", "Triwulan III", "Triwulan IV"],
                         ["Q1", "Q2", "Q3", "Q4"]])
        lines.append(bp.join_cells(lh + th))
        lines.append(bp.join_cells(["---"] * (len(lh) + 4)))
        for i, e in enumerate(ents):
            qs = {(m - 1) // 3 + 1 for m in months(e)}
            lines.append(bp.join_cells(left(e, i) + [mark if q in qs else "" for q in range(1, 5)]))
    elif fmt == "rows_bln":                                      # baris per bulan
        if neg:
            return None
        th = rng.choice(["Bulan", "Waktu", f"Bulan ({y})"])
        lines.append(bp.join_cells([th, act_h] + xn))
        lines.append(bp.join_cells(["---"] * (2 + len(xn))))
        for e in ents:
            if not e["months"]:
                continue
            lines.append(bp.join_cells([fmt_months(e["months"], rng.choice(["bln_range", "bln_sd"])), e["text"]]
                                       + list(e["extras"])))
    else:
        raise ValueError(fmt)
    return lines


FORMATS = ["col_num_list", "col_num_range", "col_num_sd", "col_bln3_list", "col_bln_range", "col_bln_sd",
           "grid_num", "grid_bln", "grid_2row", "grid_tw", "rows_bln"]
W_POS = [3, 2, 1, 2, 1, 1, 2, 1, 2, 1, 1]                     # bentuk 'Bulan ke-' berangka paling sering di ekstraktor
NEG_FORMATS = ["col_num_list", "col_num_range", "col_bln3_list", "grid_num", "grid_bln", "grid_2row", "grid_tw"]


# ------------------------------------------------------------------------------------------------- util
def load(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def split_user(user):
    head, rest = user.split("\nBagian: ", 1)
    sec, body = rest.split("\n", 1) if "\n" in rest else (rest, "")
    return head + "\nBagian: " + sec + "\n", body


def group_of(m):
    return m["group"].replace(" (judul tidak ditemukan)", "")


def sys_gantt(old):
    if GANTT_RULE in old:
        return old
    if old.count(RULE_ANCHOR) != 1:
        raise SystemExit("Penanda aturan tabel tidak ditemukan di system prompt.")
    return old.replace(RULE_ANCHOR, GANTT_RULE + RULE_ANCHOR)


def kegiatan_of(prefix):
    m = re.search(r"^Rincian Output: (.+)$", prefix, re.M)
    ro = m.group(1).strip() if m else ""
    if not ro or ro == "(tidak ditemukan)":
        m = re.search(r"^Kegiatan: (.+)$", prefix, re.M)
        ro = m.group(1).strip() if m else ""
    return ro if ro and ro != "(tidak ditemukan)" and len(ro) <= 140 else None


def rest_without(body, ls):
    blk = "\n".join(ls)
    return body.replace(blk, "", 1)


HINT_TANPA_WAKTU = {"I.O.3": "Tabel tahapan memuat daftar aktivitas, tetapi seluruh sel waktu/bulan pelaksanaannya kosong, "
                             "sehingga tidak ada keterangan waktu.",
                    "I.O.1": "Sub-bagian yang tidak logis/tidak ada: Tahapan dan Waktu Pelaksanaan.",
                    "I.P": "Tabel jadwal tidak memuat satu pun bulan pelaksanaan (seluruh sel waktunya kosong) dan tidak ada "
                           "keterangan rentang atau lama waktu lain."}
HINT_TANPA_TAHAPAN = {"I.O.3": "Kolom bulan pelaksanaan terisi, tetapi kolom aktivitas/tahapan kosong sehingga tidak ada urutan "
                               "tahapan yang dijadwalkan.",
                      "I.O.1": "Sub-bagian yang tidak logis/tidak ada: Tahapan dan Waktu Pelaksanaan."}


# ------------------------------------------------------------------------------------------------- plan
def cmd_plan(a):
    inp, out = Path(a.inp), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sp = json.load(open(a.sysprompts, encoding="utf-8"))
    for g in (G_STRAT, G_WAKTU):
        if GANTT_RULE not in sp[g]:
            sp[g] = sys_gantt(sp[g])
    stat, plan, seen = collections.Counter(), [], set()
    contoh = collections.defaultdict(list)
    for s in SPLITS:
        rows, metas = load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl")
        for r in rows:
            seen.add(r["prompt"][1]["content"])
        for idx, (r, m) in enumerate(zip(rows, metas)):
            g = group_of(m)
            if g not in CODES or m.get("aug"):
                continue
            stat[f"{s} {g[:8]} baris"] += 1
            if not all(m["labels"].values()):
                continue
            prefix, body = split_user(r["prompt"][1]["content"])
            sched, tbl = None, None
            for kind, ls in bp.blocks(body):
                if kind == "table":
                    sched = parse_schedule(ls)
                    if sched:
                        tbl = ls
                        break
            if not sched:
                continue
            stat[f"{s} {g[:8]} sumber tabel jadwal ({sched['kind']})"] += 1
            rng = random.Random(int(hashlib.sha1(f"{a.seed}|{s}|{idx}".encode()).hexdigest(), 16))
            year = sched["year"] or (re.findall(r"\b20\d\d\b", body) or [None])[0] or rng.choice(["2026", "2027"])
            title = kegiatan_of(prefix)
            rest = rest_without(body, tbl)
            todo = []
            if rng.random() < a.p_pos:
                fmts = [f for f in FORMATS if not (sched["kind"] == "kolom-bulan" and f == "grid_num")]
                todo.append(("pos", rng.choices(fmts, weights=[W_POS[FORMATS.index(f)] for f in fmts])[0]))
            if rng.random() < a.p_neg:
                todo.append(("waktu", rng.choice(NEG_FORMATS)))
            if g == G_STRAT and rng.random() < a.p_tahapan:
                todo.append(("tahapan", rng.choice(NEG_FORMATS[:3])))
            for jenis, fmt in todo:
                neg = None if jenis == "pos" else jenis
                lines = render(sched, fmt, rng, year, neg=neg, group_title=title)
                if not lines:
                    continue
                new_body = body.replace("\n".join(tbl), "\n".join(lines), 1)
                labels = dict(m["labels"])
                metode = {c: ("INDUK" if c == "I.O.1" else "ASLI") for c in CODES[g]}
                hints = {}
                tc = TIME_CODE[g]
                if jenis == "pos":
                    if not bp.has_time(new_body):
                        stat["lewat: positif tidak terbaca has_time"] += 1
                        continue
                    metode[tc] = "GANTT_FORMAT"
                elif jenis == "waktu":
                    if bp.has_time(new_body) or (g == G_WAKTU and bp.STRONG_TIME_RX.search(rest)):
                        stat["lewat: negatif tanpa waktu (waktu masih ada di teks lain)"] += 1
                        continue
                    labels[tc] = False
                    metode[tc] = "GANTT_TANPA_WAKTU"
                    hints[tc] = HINT_TANPA_WAKTU[tc]
                else:
                    if bp.has_steps(rest) or any(bp.LIST_LINE.match(l) for l in rest.split("\n")):
                        stat["lewat: negatif tanpa tahapan (tahapan ada di teks lain)"] += 1
                        continue
                    labels[tc] = False
                    metode[tc] = "GANTT_TANPA_TAHAPAN"
                    hints[tc] = HINT_TANPA_TAHAPAN[tc]
                if g == G_STRAT:
                    labels["I.O.1"] = labels["I.O.2"] and labels["I.O.3"]
                    if not labels["I.O.1"]:
                        hints["I.O.1"] = HINT_TANPA_WAKTU["I.O.1"]
                user = prefix + new_body
                if len(user) + len(sp[g]) > a.max_chars:        # jaga di bawah MAX_LEN 6144 token (±2,3 karakter/token)
                    stat["lewat: terlalu panjang"] += 1
                    continue
                if user in seen:
                    stat["lewat: prompt sudah ada"] += 1
                    continue
                seen.add(user)
                key = f"gantt|{s}|{idx}|{jenis}|" + hashlib.sha1(user.encode()).hexdigest()[:10]
                doc_id = f"gantt-{s}-{idx}-{jenis}"
                st = "LOLOS" if all(labels.values()) else "REVISI"
                meta = dict(m, labels=labels, metode=metode, aug="gantt", format=fmt, asal_idx=idx,
                            doc_id=doc_id, doc_status=st, docs=[{"doc_id": doc_id, "doc_status": st}])
                plan.append({"split": s, "key": key, "system": sp[g], "user": user, "meta": meta, "hints": hints})
                stat[f"{s} TAMBAH {metode[tc]} ({fmt})"] += 1
                stat[f"{s} TAMBAH {metode[tc]}"] += 1
                if len(contoh[(metode[tc], fmt)]) < 1:
                    contoh[(metode[tc], fmt)].append((m["tor_asal"], "\n".join(tbl), "\n".join(lines), labels))
    with open(out / "rows_aug.jsonl", "w", encoding="utf-8") as f:
        f.write(json.dumps({"_sysprompts": sp}, ensure_ascii=False) + "\n")
        for p in plan:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    with open(out / "alasan_requests_gantt.jsonl", "w", encoding="utf-8") as f:
        for p in plan:
            f.write(json.dumps({"key": p["key"], "system": p["system"], "user": p["user"], "labels": p["meta"]["labels"],
                                "metode": p["meta"]["metode"], "hints": p["hints"]}, ensure_ascii=False) + "\n")
    with open(out / "contoh.md", "w", encoding="utf-8") as f:
        for (met, fmt), xs in sorted(contoh.items()):
            for tor, old, new, lab in xs:
                f.write(f"## {met} · {fmt}\nTOR: {tor}\nLabel: {lab}\n\nSEBELUM:\n{old}\n\nSESUDAH:\n{new}\n\n")
    rep = [f"  {k}: {v}" for k, v in sorted(stat.items())] + [f"Baris tambahan (perlu alasan): {len(plan)}"]
    print("\n".join(rep))
    open(out / "laporan.txt", "w", encoding="utf-8").write("\n".join(rep) + "\n")


# ------------------------------------------------------------------------------------------------- terapkan
def cmd_terapkan(a):
    inp, out = Path(a.inp), Path(a.out)
    allp = load(Path(a.plan) / "rows_aug.jsonl")
    sp = allp[0]["_sysprompts"]
    if a.sysprompts and Path(a.sysprompts).exists():
        sp_file = json.load(open(a.sysprompts, encoding="utf-8"))
        for g in (G_STRAT, G_WAKTU):
            if sys_gantt(sp_file[g]) != sp[g]:
                raise SystemExit(f"System prompt {g} di {a.sysprompts} berbeda dengan saat plan: jalankan plan ulang.")
        sp = {k: (sp[k] if k in (G_STRAT, G_WAKTU) else v) for k, v in sp_file.items()}
    plan = allp[1:]
    keys = {p["key"] for p in plan}
    al = {}
    for l in open(a.alasan, encoding="utf-8"):
        try:
            o = json.loads(l)
        except json.JSONDecodeError:
            continue
        if o.get("ok") and o["key"] in keys:
            al[o["key"]] = o["items"]
    miss = [p for p in plan if p["key"] not in al]
    if miss and not a.allow_missing:
        raise SystemExit(f"{len(miss)} baris augmentasi belum punya alasan. Jalankan ulang gen_alasan atau pakai --allow_missing.")
    stat = collections.Counter()
    data = {}
    for s in SPLITS:
        rows = []
        for r, m in zip(load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl")):
            g = group_of(m)
            if g in (G_STRAT, G_WAKTU):
                new = sys_gantt(r["prompt"][0]["content"])
                if new != r["prompt"][0]["content"]:
                    stat[f"{s} system prompt diganti"] += 1
                r["prompt"][0]["content"] = new
            rows.append((r, m))
        for p in plan:
            if p["split"] != s:
                continue
            if p["key"] not in al:
                stat[f"{s} augmentasi tanpa alasan dibuang"] += 1
                continue
            items = {c: al[p["key"]][c] for c in p["meta"]["labels"]}
            c, _k = fix_typo(json.dumps(items, ensure_ascii=False))
            rows.append(({"prompt": [{"role": "system", "content": p["system"]}, {"role": "user", "content": p["user"]}],
                          "completion": [{"role": "assistant", "content": c}]}, p["meta"]))
            stat[f"{s} augmentasi {p['meta']['metode'][TIME_CODE[group_of(p['meta'])]]}"] += 1
        data[s] = rows
    out.mkdir(parents=True, exist_ok=True)
    for s, rows in data.items():
        with open(out / f"{s}.jsonl", "w", encoding="utf-8") as fr, open(out / f"{s}_meta.jsonl", "w", encoding="utf-8") as fm:
            for r, m in rows:
                fr.write(json.dumps(r, ensure_ascii=False) + "\n")
                fm.write(json.dumps(m, ensure_ascii=False) + "\n")
    json.dump(sp, open(out / "sysprompts_kelompok.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # ---- cek akhir
    where = collections.defaultdict(set)
    dup_in, salah, sys_beda, tor_split = 0, 0, 0, collections.defaultdict(set)
    for s, rows in data.items():
        seen = set()
        for r, m in rows:
            k = json.dumps(r["prompt"], ensure_ascii=False)
            dup_in += k in seen
            seen.add(k)
            where[k].add(s)
            tor_split[m["tor_asal"]].add(s)
            ans = json.loads(r["completion"][0]["content"])
            salah += any(ans[c]["logis"] != v for c, v in m["labels"].items())
            g = group_of(m)
            sys_beda += r["prompt"][0]["content"] != sp[g]
    for k, v in sorted(stat.items()):
        print(f"  {k}: {v}")
    for s in SPLITS:
        print(f"  {s}: {len(data[s])} baris")
    print(f"Prompt sama di dua split: {sum(len(v) > 1 for v in where.values())} (harus 0) | prompt kembar dalam split: {dup_in} "
          f"(harus 0) | label jawaban != label meta: {salah} (harus 0) | system prompt != sysprompts: {sys_beda} (harus 0) | "
          f"TOR di >1 split: {sum(len(v) > 1 for v in tor_split.values())} (harus 0)")
    print("Selesai ->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--sysprompts", required=True)
    p.add_argument("--p_pos", type=float, default=0.8, help="peluang satu versi positif per tabel jadwal")
    p.add_argument("--p_neg", type=float, default=0.4, help="peluang satu versi negatif tanpa waktu per tabel jadwal")
    p.add_argument("--p_tahapan", type=float, default=0.1, help="peluang negatif tanpa tahapan (Strategi)")
    p.add_argument("--seed", default="gantt1")
    p.add_argument("--max_chars", type=int, default=12500, help="batas panjang system+user (data lama maks ±12.700)")
    t = sub.add_parser("terapkan")
    t.add_argument("--inp", required=True)
    t.add_argument("--plan", required=True)
    t.add_argument("--alasan", required=True)
    t.add_argument("--out", required=True)
    t.add_argument("--sysprompts", default="")
    t.add_argument("--allow_missing", action="store_true")
    a = ap.parse_args()
    {"plan": cmd_plan, "terapkan": cmd_terapkan}[a.cmd](a)


if __name__ == "__main__":
    main()
