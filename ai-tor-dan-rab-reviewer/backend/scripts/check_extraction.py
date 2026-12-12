"""Periksa hasil ekstraksi Tim A terhadap yang dibaca aplikasi, sebelum diserahkan.

Pemakaian (dari folder backend)::

    python scripts/check_extraction.py --tor tor.json --rab rab.json [--format-check format_check.json]

Yang diperiksa: bentuk tiap berkas (sama dengan yang dibaca pipeline), bagian TOR yang terpilih untuk setiap
butir I.M-I.R dan untuk setiap pilihan dropdown checklist, ringkasan RAB beserta volume RO, kecocokan hitungan
RAB (volume x harga = jumlah; parser Tim A memang tidak menghitung), dan hasil Lapis A. Kode keluar 1 bila ada
berkas yang tidak sah.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.review import tim_a  # noqa: E402
from app.services.review.documents import ExtractionFormatError, parse_format_check, parse_rab, parse_tor  # noqa: E402
from app.services.review.sections import TOR_SECTIONS  # noqa: E402


def _load(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_tor(path: str) -> bool:
    tor = parse_tor(_load(path))
    print(f"TOR: {len(tor.sections)} bagian")
    for section in tor.sections:
        print(f"  {'[tabel] ' if section.is_table else ''}{section.title}  ({len(section.text)} karakter)")
    print("Bagian untuk LLM Tim A (satu panggilan per bagian):")
    for bagian in tim_a.groups():
        content, truncated = tim_a.content_for(bagian, tor)
        state = "TIDAK DITEMUKAN (dikirim '-')" if content == tim_a.MISSING_SECTION else f"{len(content)} karakter" + (", dipotong" if truncated else "")
        print(f"  {bagian} {tim_a.bagian_title(bagian)}: {state}")
    print("Pilihan dropdown checklist:")
    for key, (label, _) in TOR_SECTIONS.items():
        selection = tor.select([key])
        found = "tidak ditemukan" if selection.fallback else ", ".join(s.title for s in selection.sections)
        print(f"  {label}: {found}")
    return True


def check_rab(path: str) -> bool:
    rab = parse_rab(_load(path))
    volume, source = rab.volume_ro()
    print(f"RAB: parser {rab.parser_version}, {len(rab.items)} item, volume RO {volume!r} (sumber: {source})")
    for warning in rab.warnings:
        print(f"  peringatan parser: {warning}")
    wrong = [item for item in rab.items if None not in (item.volume, item.harga_satuan, item.jumlah)
             and abs(item.volume * item.harga_satuan - item.jumlah) > 0.5]
    for item in wrong:
        print(f"  HITUNGAN TIDAK COCOK: {item.uraian}: {item.volume} x {item.harga_satuan} != {item.jumlah}")
    print(f"  hitungan item: {len(rab.items) - len(wrong)} cocok, {len(wrong)} tidak cocok")
    return True


def check_format(path: str) -> bool:
    check = parse_format_check(_load(path))
    print(f"Lapis A: aturan {check.ruleset_version}, {len(check.items)} butir")
    for status in sorted({item.status for item in check.items}):
        print(f"  {status}: {sum(item.status == status for item in check.items)}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tor")
    parser.add_argument("--rab")
    parser.add_argument("--format-check", dest="format_check")
    args = parser.parse_args(argv)
    if not (args.tor or args.rab or args.format_check):
        parser.error("sebutkan minimal satu berkas")
    failed = False
    for label, path, check in (("TOR", args.tor, check_tor), ("RAB", args.rab, check_rab), ("Lapis A", args.format_check, check_format)):
        if not path:
            continue
        try:
            check(path)
        except (ExtractionFormatError, OSError, json.JSONDecodeError) as exc:
            print(f"{label} TIDAK SAH: {exc}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
