#!/usr/bin/env python3
"""Ekstrak TOR PDF menjadi section teks, termasuk tabel dan jadwal berwarna.

    python3 04-llm/src/tor_extract.py TOR.pdf --output hasil.json

Warna dibaca dari kotak isi di PDF, jadi tidak ada bulan yang ditebak.
Butuh pdfplumber. Baris jadwal tanpa sel berwarna ditulis "jadwal tidak terbaca".
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember")
HEADING = re.compile(r"^(?:[A-Z]\.\s+\S.*|[12]\.\s*(?:Dasar Hukum|Gambaran Umum|Penerima Manfaat|Ruang Lingkup|"
                     r"Metode Pelaksanaan|Tahapan dan Waktu Pelaksanaan)\b.*)$")
LIGHT = 0.97
FOOTER = re.compile(r"Catatan\s*:\s*-?\s*UU\s*ITE.*?(?:BSrE|$)(?:\s*\[MASKED DATA\])*", re.IGNORECASE | re.DOTALL)


def clean(text):
    """Rapikan spasi dan buang penanda masking DATA yang menumpuk di atas teks. [MASKED PIC] tetap ada."""
    text = str(text or "").replace("\u00ad", "-")
    text = re.sub(r"\[\s*MAS\s*KE\s*D", "[MASKED", text)
    text = re.sub(r"\[MASKED\s+\[MASKED", "[MASKED", text)
    text = re.sub(r"\[MASKED\s+DATA[^\]]*\]?|\[MASKED\s+SATKER\s*\]|\[MASKE\b|^D DATA\]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def month_range(indexes):
    """[3, 4, 5, 9] -> 'Maret sampai Mei, September'."""
    parts, start = [], None
    for position, index in enumerate(indexes):
        if start is None:
            start = index
        if position + 1 == len(indexes) or indexes[position + 1] != index + 1:
            parts.append(MONTHS[start - 1] if start == index else f"{MONTHS[start - 1]} sampai {MONTHS[index - 1]}")
            start = None
    return ", ".join(parts)


def _is_coloured(rect):
    color = rect.get("non_stroking_color")
    if not rect.get("fill") or color is None:
        return False
    values = color if isinstance(color, (list, tuple)) else (color,)
    if not all(isinstance(v, (int, float)) for v in values):  # pola/pattern, bukan warna isi
        return False
    if len(values) == 4:  # CMYK: tinta nol berarti putih
        return any(v > 1 - LIGHT for v in values)
    return any(v < LIGHT for v in values)


def _filled_colour(rects, bbox):
    """Warna kotak yang menutup titik tengah sel."""
    x, y = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    for rect in rects:
        if rect["x0"] <= x <= rect["x1"] and rect["top"] <= y <= rect["bottom"]:
            return rect.get("non_stroking_color")
    return None


def schedule_rows(table, rects):
    """Mengembalikan baris teks bila tabel berisi kolom bulan 1-12, selain itu None."""
    rows = table.extract()
    month_row = next((i for i, row in enumerate(rows)
                      if [clean(c) for c in row if clean(c)][-12:] == [str(n) for n in range(1, 13)]), None)
    if month_row is None:
        return None
    labels = {clean(c): i for i, c in enumerate(rows[month_row]) if clean(c)}
    columns = {n: labels[str(n)] for n in range(1, 13)}
    year = next((m.group(0) for row in rows[:month_row + 1] for c in row for m in [re.search(r"20\d\d", clean(c))] if m), "")
    header_colour = {_filled_colour(rects, table.rows[month_row].cells[c]) for c in columns.values()}
    month_columns = set(columns.values())
    name_column = next((i for row in rows[:month_row + 1] for i, c in enumerate(row)
                        if re.search(r"ktivitas|egiatan|tahapan|uraian|pekerjaan", clean(c), re.I)), None)
    if name_column is None:  # kolom teks terpanjang di luar kolom bulan
        widths = {i: sum(len(clean(r[i])) for r in rows[month_row + 1:] if i < len(r))
                  for i in range(len(rows[month_row])) if i not in month_columns}
        name_column = max(widths, key=widths.get) if widths else 0
    lines = [f"Jadwal pelaksanaan {year}.".replace(" .", ".")]
    for row_index in range(month_row + 1, len(rows)):
        cells = table.rows[row_index].cells
        name = clean(rows[row_index][name_column])
        if not name:
            continue
        filled = []
        for month, column in columns.items():
            if cells[column] is None:
                continue
            colour = _filled_colour(rects, cells[column])
            if colour is not None and colour not in header_colour:
                filled.append(month)
        lines.append(f"{name}: {month_range(filled)}." if filled else f"{name}: jadwal tidak terbaca.")
    return lines


def table_rows(rows):
    """(header, baris). Baris tanpa nomor adalah lanjutan baris sebelumnya, misalnya sel yang terpotong halaman."""
    rows = [[clean(c) for c in row] for row in rows]
    rows = [row for row in rows if any(row)]
    if not rows:
        return [], []
    header, body = rows[0], []
    for row in rows[1:]:
        if row == header:
            continue
        if body and not row[0]:
            merge_row(body[-1], row)
        else:
            body.append(row)
    return header, body


def merge_row(target, row):
    for index, value in enumerate(row):
        if value and index < len(target):
            target[index] = f"{target[index]} {value}".strip()


def row_sentence(header, row):
    parts = [f"{header[i] or 'Kolom ' + str(i + 1)}: {value}" for i, value in enumerate(row) if value and i < len(header)]
    return "; ".join(parts).rstrip(".") + "."


def page_blocks(page):
    """Blok dalam urutan baca: (posisi, jenis, isi). Kotak satu kolom hanya bingkai teks, jadi tidak dianggap tabel."""
    rects = [r for r in page.rects if _is_coloured(r)]
    tables = [t for t in page.find_tables()
              if max((sum(bool(clean(c)) for c in r) for r in t.extract()), default=0) > 1]
    boxes = [t.bbox for t in tables]

    def outside(obj):
        if obj.get("object_type") != "char":
            return True
        x, y = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
        return not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes)

    blocks = [(line["top"], "text", line["text"]) for line in page.filter(outside).extract_text_lines()]
    for table in tables:
        schedule = schedule_rows(table, rects)
        blocks.append((table.bbox[1], "schedule", schedule) if schedule is not None
                      else (table.bbox[1], "table", table_rows(table.extract())))
    return sorted(blocks, key=lambda b: b[0])


def extract(path):
    import pdfplumber
    sections = [{"bagian": "Sampul", "halaman": [], "teks": [], "jenis": set()}]
    open_table = None  # tabel yang bisa berlanjut ke halaman berikutnya
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            for _, kind, content in page_blocks(page):
                if kind == "text":
                    line = clean(content)
                    if not line:
                        continue
                    if HEADING.match(line) and len(line) < 90:
                        sections.append({"bagian": line, "halaman": [], "teks": [], "jenis": set()})
                        open_table = None
                    lines = [line]
                elif kind == "schedule":
                    lines, open_table = content, None
                else:
                    header, body = content
                    if open_table and header == open_table["header"] and body and not body[0][0]:
                        merge_row(open_table["last"], body[0])
                        open_table["entry"]["value"] = row_sentence(header, open_table["last"])
                        body = body[1:]
                    lines = []
                    for row in body:
                        entry = {"value": row_sentence(header, row)}
                        sections[-1]["teks"].append(entry)
                        open_table = {"header": header, "last": row, "entry": entry}
                    sections[-1]["jenis"].add("table")
                    if number not in sections[-1]["halaman"]:
                        sections[-1]["halaman"].append(number)
                current = sections[-1]
                current["teks"].extend(lines)
                if lines:
                    current["jenis"].add(kind)
                    if number not in current["halaman"]:
                        current["halaman"].append(number)
    for section in sections:
        section["teks"] = [t["value"] if isinstance(t, dict) else t for t in section["teks"]]
    result = []
    for section in sections:
        text = FOOTER.sub(" ", "\n".join(section["teks"]))
        text = re.sub(r"[ \t]{2,}", " ", text).strip()
        if text:
            result.append({"bagian": section["bagian"], "halaman": section["halaman"], "teks": text,
                           "jenis": sorted(section["jenis"])})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    data = extract(args.pdf)
    Path(args.output).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for section in data:
        print(section["halaman"], section["jenis"], section["bagian"][:60], len(section["teks"]))
