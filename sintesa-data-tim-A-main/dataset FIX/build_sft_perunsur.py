#!/usr/bin/env python3
"""Dataset SFT per unsur (I.M.2 - I.R) dari TOR asli + kerusakan sintetis.

Satu baris jsonl = satu unsur dari satu versi TOR, format identik dengan dataset tim:
  {"prompt":[{"role":"system",...},{"role":"user","content":"Kegiatan: ...\\nRincian Output: ...\\n
   Volume Rincian Output: ...\\n\\nBagian: <unsur>\\n<isi bagian>"}],
   "completion":[{"role":"assistant","content":"{\\"alasan\\": ..., \\"logis\\": ..., \\"saran\\": ...}"}]}

Alur (3 langkah, OpenRouter hanya di langkah 2):
  1) python build_sft_perunsur.py plan --bahan sft/bahan.jsonl --rekap REKAP_EVALUASI.xlsx \\
         --sysprompts sysprompts.json --out perunsur_out --n_docs 3000
     (--bahan = keluaran ekstraktor: section + context per unsur dan identitas per dokumen.
      Bagian I.M-I.R yang berstatus TIDAK di kolom 'Detail Kriteria TIDAK' rekap tidak dipakai sebagai "benar".)
     -> perunsur_out/rows.jsonl, alasan_requests.jsonl, plan_report.txt (+ perkiraan token & jumlah request)
  2) python gen_alasan_perunsur.py --requests perunsur_out/alasan_requests.jsonl --out alasan.jsonl
  3) python build_sft_perunsur.py assemble --out perunsur_out --alasan alasan.jsonl
     -> perunsur_out/train.jsonl, val.jsonl, test.jsonl (+ *_meta.jsonl)

Desain:
  * 3.000 versi TOR: LOLOS:REVISI = 50:50. Versi REVISI merusak 1-3 unsur (default).
  * Unsur yang dirusak dibagi rata antar-unsur; metode kerusakan dibagi rata di dalam tiap unsur.
  * Baris "benar" per unsur diambil sebanyak baris "salah" unsur itu (benar:salah = 50:50 per unsur),
    diutamakan dari versi LOLOS.
  * Split per TOR asal (semua versi dari satu TOR asal ada di split yang sama) -> tidak bocor.
  * Label "benar" hanya dipakai bila isi bagian lolos cek heuristik kriteria unsur itu
    (yang tidak lolos dibuang & dilaporkan), supaya label tidak bertentangan dengan system prompt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import defect_tor as dt

# ---------------------------------------------------------------------------
UNSUR = {  # checklist_id -> nama "Bagian" (harus sama dengan key sysprompts.json)
    "I.M.2": "Dasar Hukum",
    "I.M.3": "Gambaran Umum",
    "I.N": "Penerima Manfaat",
    "I.O.2": "Metode Pelaksanaan",
    "I.O.3": "Tahapan dan Waktu Pelaksanaan",
    "I.P": "Kurun Waktu Pencapaian Keluaran",
    "I.Q": "Biaya yang Diperlukan",
    "I.R": "Manajemen Risiko",
}
UIDS = list(UNSUR)
NOT_FOUND = "(tidak ditemukan)"
FL = re.I | re.M

# ---------------------------------------------------------------------------
# Pola kriteria
MONTHS = (r"januari|februari|pebruari|maret|april|mei|juni|juli|agustus|september|oktober|nopember|november|desember|"
          r"jan|feb|mar|apr|jun|jul|agu|agt|aug|sep|sept|okt|oct|nov|des|dec")
TIME_RX = re.compile(
    rf"\b(?:{MONTHS})\b|\bbulan\b|\bminggu\b|\bpekan\b|\bhari\b|\btriwulan\b|\bcaturwulan\b|\bsemester\b|"
    r"\bTW\s?(?:[IV]{1,3}|[1-4])\b|\bQ[1-4]\b|\btahun\b|\b20\d{2}\b|\bjadwal\b|\bperiode\b|\btanggal\b|"
    r"\bs\.?\s?d\.?\b|\bsampai dengan\b|\bhingga\b|\bdurasi\b|\bselama\b|\bjangka waktu\b|\btimeline\b|\bM\d{1,2}\b|"
    r"\bbulanan\b|\btahunan\b|\bmingguan\b|\bharian\b", re.I)
# waktu "kuat" = rentang/durasi/titik waktu yang nyata (dipakai untuk cek kriteria, bukan sekadar kata "bulan")
STRONG_TIME_RX = re.compile(
    rf"\b(?:{MONTHS})\b|\b\d+\s*(?:\([a-z ]+\)\s*)?(?:bulan|minggu|pekan|hari|tahun)\b|"
    r"\b(?:satu|dua|tiga|empat|enam|dua belas|sebelas|sepuluh)\s+(?:bulan|minggu|hari|tahun)\b|"
    r"\b(?:TW|triwulan|caturwulan|semester)\s?(?:[IV]{1,3}|[1-4]|pertama|kedua|ketiga|keempat)\b|\bQ[1-4]\b|"
    r"\b20\d{2}\b|\bs\.?\s?d\.?\b|\bsampai dengan\b|\bM\d{1,2}\b|\btanggal\s+\d", re.I)
METODE_RX = re.compile(r"swakelola|kontraktual|\bkontrak\b|penyedia(?!an)|pihak\s*(?:ke)?[- ]?(?:3|tiga|ketiga)|pengadaan|"
                       r"konsultan(?!si)|jasa konsultansi|e-?katalog|\btender\b|\blelang\b|outsourc|alih\s*daya|vendor|seleksi umum", re.I)
REG_RX = re.compile(r"\bpasal\s+\d+|undang[- ]undang|\bUU\b|\bperaturan\b|\bPP\b|perpres|permen|\bkeputusan\b|kepmen|\binpres\b|"
                    r"instruksi presiden|surat edaran|\bperka\b|\bperdirjen\b|\bperpu\b|\bqanun\b|"
                    r"nomor\s+\S+\s+tahun\s+\d{4}|no\.?\s*\d+\s*(?:/|tahun)", re.I)
AMOUNT_RX = re.compile(r"\bRp\.?\s*(?:Rp\.?\s*)?\d[\d.,]*(?:\s*,?-)?|\b\d{1,3}(?:\.\d{3}){2,}(?:,\d+)?\b|"
                       r"\(\s*[a-z ]*(?:ribu|juta|miliar|milyar|triliun)[a-z ]*(?:rupiah)?\s*\)|"
                       r"\b\d+(?:[.,]\d+)?\s*(?:juta|miliar|milyar|triliun)\b", re.I)
RISK_RX = re.compile(r"risiko|resiko|risk|kendala|hambatan|ancaman|gangguan|kegagalan|keterlambatan|terlambat|"
                     r"tidak tercapai|kurang(?:nya)?\b|kerusakan|kebocoran|penyalahgunaan|force majeure|bencana", re.I)
WHO_RX = re.compile(r"masyarakat|warga|pegawai|\bASN\b|aparatur|pejabat|pimpinan|instansi|kementerian|lembaga|"
                    r"pemerintah|pemda|satuan kerja|satker|\bunit\b|direktorat|ditjen|sekretariat|\bbadan\b|dinas|"
                    r"penyelenggara|operator|pelaku|industri|perusahaan|UMKM|pengguna|publik|stakeholder|pemangku|"
                    r"mitra|peserta|siswa|pelajar|mahasiswa|guru|kelompok|komunitas|penyandang|perempuan|\banak\b|"
                    r"lansia|petani|nelayan|koperasi|\bdesa\b|daerah|provinsi|kabupaten|\bkota\b|negara|"
                    r"\bKPI\b|BUMN|pemohon|pelanggan|konsumen|wajib bayar|tenaga|karyawan|personel|internal|eksternal|"
                    r"pihak|penerima|orang\s*tua|\busia\b|difabel|disabilitas|penduduk|keluarga|\bibu\b|pemuda|remaja|"
                    r"wartawan|jurnalis|dosen|tenaga kependidikan|pengajar|widyaiswara|penyuluh|aparat|wisatawan|"
                    r"pengunjung|pemirsa|pendengar|pembaca|warganet|netizen|kreator|startup|talenta|lulusan|"
                    r"pencari kerja|pekerja|buruh|pedagang|pengusaha|pelanggan|nasabah|santri|guru|lembaga\b|"
                    r"komunitas|organisasi|asosiasi|sekolah|perguruan tinggi|universitas|rumah tangga|kelompok rentan", re.I)
LIST_LINE = re.compile(r"^\s*(?:\d{1,2}[.)]|[a-zA-Z][.)]|[-•●▪*➢o]|\(\w{1,3}\))\s+\S")
STOP = set("""dan atau yang untuk dengan pada dalam dari ke di oleh serta bagi atas sebagai secara tahun layanan kegiatan
pengelolaan penyelenggaraan pelaksanaan program bidang sektor kementerian komunikasi digital informatika badan
direktorat umum nasional republik indonesia""".split())


def alnum_len(s: str) -> int:
    return len(re.sub(r"[^0-9A-Za-z]", "", s))


def is_table(ln: str) -> bool:
    return ln.lstrip().startswith("|")


def is_sep(ln: str) -> bool:
    return bool(dt.SEP_ROW.match(ln))


def cells(ln: str) -> list[str]:
    s = ln.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def join_cells(cs: list[str]) -> str:
    return "| " + " | ".join(cs) + " |"


def blocks(body: str) -> list[tuple[str, list[str]]]:
    """Pecah isi menjadi blok ('text'|'table', baris)."""
    out: list[tuple[str, list[str]]] = []
    for ln in body.split("\n"):
        kind = "table" if is_table(ln) else "text"
        if out and out[-1][0] == kind:
            out[-1][1].append(ln)
        else:
            out.append((kind, [ln]))
    return out


def unblocks(bs: list[tuple[str, list[str]]]) -> str:
    return tidy("\n".join("\n".join(ls) for _, ls in bs))


EMPTY_MARK = re.compile(r"^\s*(?:\d{1,2}[.)]|[a-zA-Z][.)]|[-•●▪*➢]|\(\w{1,3}\))\s*$")


def tidy(s: str) -> str:
    ls = [l for l in s.split("\n") if not EMPTY_MARK.match(l)]
    # tabel tanpa baris data (hanya header + pemisah) dibuang, kecuali memang disengaja (KOSONG_TABEL memakai baris kosong)
    out, i = [], 0
    while i < len(ls):
        if is_table(ls[i]):
            j = i
            while j < len(ls) and is_table(ls[j]):
                j += 1
            blk = ls[i:j]
            if not (len(blk) <= 2 and any(is_sep(x) for x in blk)):
                out += blk
            i = j
        else:
            out.append(ls[i])
            i += 1
    s = "\n".join(out)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def table_data_rows(ls: list[str]) -> list[int]:
    """Indeks baris data (setelah baris pemisah; baris yang mengulang header dilewati)."""
    sep = next((i for i, l in enumerate(ls) if is_sep(l)), None)
    if sep is None:
        return list(range(1, len(ls)))
    hdr = [c.lower() for c in cells(ls[0])]
    return [i for i in range(sep + 1, len(ls)) if [c.lower() for c in cells(ls[i])] != hdr]


def header_rows(ls: list[str]) -> list[int]:
    sep = next((i for i, l in enumerate(ls) if is_sep(l)), None)
    hdr = [c.lower() for c in cells(ls[0])]
    rows = list(range(0, sep if sep is not None else 1))
    rows += [i for i in range((sep or 0) + 1, len(ls)) if [c.lower() for c in cells(ls[i])] == hdr]
    # baris sub-header angka bulan (mis. "| No | ... | 10 | 11 | 12 | 1 | 2 |")
    if sep is not None:
        for i in range(sep + 1, min(sep + 3, len(ls))):
            cs = cells(ls[i])
            nums = sum(bool(re.fullmatch(r"\d{1,2}|20\d{2}", c)) for c in cs)
            if nums >= 4 and nums >= 0.5 * len(cs) and max(alnum_len(c) for c in cs) <= 12:
                rows.append(i)
    return sorted(set(rows))


def split_sentences(line: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.;!?])\s+(?=[A-Z0-9(\"“])", line) if s]


def drop_sentences(body: str, rx: re.Pattern, keep_tables: bool = True) -> str:
    out = []
    for kind, ls in blocks(body):
        if kind == "table":
            out.append((kind, ls))
            continue
        nl = []
        for ln in ls:
            ss = [s for s in split_sentences(ln) if not rx.search(s)]
            if ss:
                nl.append(" ".join(ss))
            elif not ln.strip():
                nl.append("")
        out.append((kind, nl))
    return unblocks(out)


# ---------------------------------------------------------------------------
# Konteks header & ekstraksi bagian
CODE_PREFIX = re.compile(r"^\s*(?:\d{3}\.\w{2}\.\w{1,4}|\d{4}(?:\.\w{3})?(?:\.\d{3})?|[A-Z]{3}[.\-]?\d{3}|\d{3})"
                         r"\s*[-–.:/]\s*")


def clean_value(v: str) -> str:
    v = re.sub(r"\s*\|\s*$", "", v.replace("\n", " ")).strip(" |:\t")
    v = re.sub(r"\s+", " ", v)
    for _ in range(2):
        v = CODE_PREFIX.sub("", v)
    v = v.strip(" -–|")
    if alnum_len(v) < 3 or not re.search(r"[A-Za-z]{3}", v) or re.search(r"[^\w\s.,()/&'’\-–:;%+]", v):
        return NOT_FOUND
    if re.fullmatch(r"(?i)\.+|-+|tbd|xxx|\[.*\]", v):
        return NOT_FOUND
    return v


def unit_value(text: str, u) -> str:
    if u is None:
        return ""
    return text[u.label_end:u.end]


def header_ctx(text: str, units: dict) -> dict:
    keg = clean_value(unit_value(text, units.get("I.F")))
    ro = clean_value(unit_value(text, units.get("I.J")))
    vol_raw = unit_value(text, units.get("I.K")).strip(" |:\n\t")
    sat = clean_value(unit_value(text, units.get("I.L")))
    m = re.search(r"\d[\d.,]*", vol_raw)
    vol = m.group(0) if m else ""
    if vol and sat != NOT_FOUND:
        volume = f"{vol} {sat}"
    elif vol:
        volume = vol
    else:
        volume = NOT_FOUND
    return {"kegiatan": keg, "ro": ro, "volume": volume, "vol_num": vol, "satuan": "" if sat == NOT_FOUND else sat}


def ctx_text(ctx: dict) -> str:
    return (f"Kegiatan: {ctx['kegiatan']}\nRincian Output: {ctx['ro']}\n"
            f"Volume Rincian Output: {ctx['volume']}")


def cut_cba(text: str, start: int, end: int, cfg: dict) -> int:
    for rx in cfg["heading_patterns"].get("cba", []):
        m = re.search(r"^[ \t]*#*[ \t]*(?:[A-Za-z0-9]{1,3}[.)][ \t]*)?" + rx, text[start:end], FL)
        if m:
            end = start + m.start()
    return end


NOISE_LINE = re.compile(r"^\s*(?:\d{1,3}|\[Gambar[^\]]*\]|Gambar\s*\d*\s*:.*|Halaman\s+\d+.*|-\s*\d+\s*-)\s*$", re.I)


def clean_body(b: str) -> str:
    ls = [l for l in b.split("\n") if not NOISE_LINE.match(l)]
    ls = [re.sub(r"^#{1,6}\s*", "", l) for l in ls]
    return tidy("\n".join(ls))


def bad_extraction(b: str) -> str:
    if alnum_len(b) < 25:
        return "isi terlalu pendek"
    if b.rstrip().endswith(":") and len(b) < 250:
        return "isi terpotong (berakhir dengan titik dua)"
    lines = [l for l in b.split("\n") if l.strip()]
    intro = re.compile(r"(?:sebagai berikut|berikut ini|antara lain|meliputi|yaitu|adalah)\s*[.:]?\s*$", re.I)
    caption = re.compile(r"^\s*(?:tabel|gambar|grafik|bagan)\s*[\d.]*\s*[:.]", re.I)
    if lines and all(intro.search(l.strip()) or l.rstrip().endswith(":") or caption.match(l) for l in lines):
        return "isi terpotong (hanya kalimat pengantar, daftarnya tidak terekstrak)"
    toc = sum(bool(re.search(r"(?:\.{3,}|…)\s*\d+\s*$|\s\d{1,3}\s*$", l)) and len(l) < 120 for l in lines)
    if lines and toc / len(lines) > 0.5:
        return "mirip daftar isi"
    sym = len(re.findall(r"[^\w\s.,;:()\-–/%'\"“”‘’|&+*#\[\]<>=!?•●▪➢…°]", b))
    if sym > 0.05 * len(b):
        return "banyak karakter aneh"
    return ""


OTHER_HEAD = {
    "latar": r"latar\s+belakang", "risiko": r"(?:manajemen\s+)?(?:risiko|resiko)\b[^.\n]{0,150}(?:antara lain\s*:?|:)\s*$|identifikasi\s+risiko",
    "penerima": r"penerima\s+manfaat", "dasar": r"dasar\s+hukum", "gambaran": r"gambaran\s+umum",
    "metode": r"metode\s+pelaksanaan", "kurun": r"kurun\s+waktu", "biaya": r"biaya\b",
    "tahapan": r"tahapan\s+(?:dan\s+)?waktu",
}
OWN_HEAD = {"I.M.2": "dasar", "I.M.3": "gambaran", "I.N": "penerima", "I.O.2": "metode", "I.O.3": "tahapan",
            "I.P": "kurun", "I.Q": "biaya", "I.R": "risiko"}


def wrong_section(uid: str, b: str) -> str:
    """Isi diawali judul unsur lain (mis. Tahapan berisi 'Risiko Layanan ...' / 'A. Latar Belakang') -> salah potong."""
    own = OTHER_HEAD.get(OWN_HEAD.get(uid, ""), "")
    if own and re.search(own, b, re.I):          # judul unsur sendiri ada di dalam isi -> isinya tetap ada
        return ""
    first = next((l for l in b.split("\n") if l.strip()), "")
    first = re.sub(r"^\s*(?:[A-Za-z0-9]{1,3}[.)]\s*)+", "", first).strip()
    for k, rx in OTHER_HEAD.items():
        if k != OWN_HEAD.get(uid) and re.match(rx, first, re.I) and (k == "risiko" or len(first) < 80):
            return f"isi diawali judul bagian lain ({k}) - kemungkinan salah potong"
    return ""


def extract(text: str, cfg: dict, name: str, max_chars: int) -> tuple[dict, dict, dict]:
    units, an = dt.locate_units(text, cfg, name)
    ctx = header_ctx(text, units)
    secs, skipped = {}, {}
    for uid in UIDS:
        u = units.get(uid)
        if u is None:
            skipped[uid] = "tidak ditemukan locator"
            continue
        end = u.end
        if uid == "I.Q":
            end = cut_cba(text, u.label_end, end, cfg)
        b = clean_body(text[u.label_end:end])
        why = bad_extraction(b)
        if not why and len(b) > max_chars:
            why = f"lebih dari {max_chars} karakter"
        if not why and not criterion_ok(uid, b, ctx):
            why = "tidak lolos cek kriteria (label benar diragukan)"
        if why:
            skipped[uid] = why
        else:
            secs[uid] = b
    return ctx, secs, skipped


# ---------------------------------------------------------------------------
# Cek kriteria (heuristik; dipakai untuk menyaring benar & memverifikasi kerusakan)
def ro_words(ctx: dict) -> set[str]:
    src = " ".join(v for v in (ctx["ro"], ctx["kegiatan"]) if v != NOT_FOUND)
    return {w for w in re.findall(r"[a-z]{4,}", src.lower()) if w not in STOP}


def ro_overlap(body: str, ctx: dict) -> float:
    ws = ro_words(ctx)
    if not ws:
        return 0.0
    low = body.lower()
    return sum(w in low for w in ws) / len(ws)


GAMBARAN_MODE = "objek"      # "objek": cukup objek keluaran disebut | "angka": wajib angka + satuan volume


def volume_ok(b: str, ctx: dict) -> bool:
    """Aturan lama Gambaran Umum: ada angka volume (atau angka + satuan) di teks."""
    low = b.lower()
    vn = ctx.get("vol_num") or ""
    if len(vn) > 1 and re.search(rf"(?<![\d.,]){re.escape(vn)}(?![\d.,]*\d)", b):
        return True
    ws = [w for w in re.findall(r"[a-z]{3,}", (ctx.get("satuan") or "").lower()) if w not in SAT_STOP]
    num = (r"(?:\d[\d.,]*|satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh|sebelas|dua belas|"
           r"seratus|seribu|(?:dua|tiga|empat|lima)\s+(?:puluh|ratus|ribu))")
    return any(re.search(rf"\b{num}\s*(?:\([a-z0-9 ]+\)\s*)?{re.escape(w)}", low) for w in ws[:1])


SAT_STOP = {"jumlah", "yang", "dalam", "dan", "di", "fasilitasi", "pembentukan"}


def object_words(ctx: dict) -> set:
    ws = {w for w in re.findall(r"[a-z]{3,}", (ctx.get("satuan") or "").lower()) if w not in SAT_STOP}
    if not ws:                                   # satuan kosong -> pakai kata nama RO
        ws = ro_words(ctx)
    return ws


def object_ok(b: str, ctx: dict) -> bool:
    ws = object_words(ctx)
    low = b.lower()
    if ws:
        return any(re.search(rf"\b{re.escape(w)}", low) for w in ws)
    vn = ctx.get("vol_num") or ""
    return bool(vn) and len(vn) > 1 and vn in b or alnum_len(b) >= 200


def has_time(b: str) -> bool:
    """Waktu nyata: di teks/isi tabel (bukan hanya judul kolom), atau sel kolom bulan yang benar-benar terisi."""
    parts = []
    for kind, ls in blocks(b):
        if kind == "text":
            parts += ls
        else:
            hrs = set(header_rows(ls))
            tc = set(time_cols(ls))
            for i in table_data_rows(ls):
                if i in hrs:
                    continue
                parts.append(" | ".join(c for j, c in enumerate(cells(ls[i])) if j not in tc))
    return bool(STRONG_TIME_RX.search("\n".join(parts))) or month_columns(b)


def month_columns(b: str) -> bool:
    """Ada tabel jadwal yang sel kolom waktunya terisi (bukan tabel dengan kolom bulan kosong semua)."""
    for kind, ls in blocks(b):
        if kind != "table":
            continue
        tc = time_cols(ls)
        if not tc:
            continue
        hrs = set(header_rows(ls))
        for i in table_data_rows(ls):
            if i in hrs:
                continue
            cs = cells(ls[i])
            if any(j < len(cs) and cs[j].strip() not in ("", "-") for j in tc):
                return True
    return False


STEP_RX = re.compile(r"\b(?:diawali|dimulai|dilanjutkan|kemudian|selanjutnya|lalu|setelah itu|diakhiri|terakhir|"
                     r"tahap(?:an)?\s+(?:pertama|kedua|ketiga|awal|akhir|I{1,3}V?|[1-5])|bertahap|berurutan|terurut|"
                     r"(?:dibagi|terbagi|terdiri)\s+(?:menjadi|atas|dari|dalam)\s+(?:beberapa|dua|tiga|empat|lima|\d)\s+(?:tahap|gelombang|fase))\b", re.I)
_BLN = r"(?:Jan(?:uari)?|Feb(?:ruari)?|Mar(?:et)?|Apr(?:il)?|Mei|Jun(?:i)?|Jul(?:i)?|Agu(?:stus)?|Agt|Sep(?:tember)?|Okt(?:ober)?|Nov(?:ember)?|Des(?:ember)?|Triwulan\s+[IV1-4]+|Kuartal\s+[IV1-4]+)"
PAREN_TIME_RX = re.compile(r"\(\s*(?:" + _BLN + r"(?:\s+\d{4})?\s*(?:-|–|—|s\.?d\.?|sampai|hingga)\s*)?" + _BLN + r"(?:\s+\d{4})?\s*\)", re.I)


def has_steps(b: str) -> bool:
    n = 0
    for kind, ls in blocks(b):
        if kind == "table":
            n += sum(alnum_len(" ".join(cells(ls[i]))) > 8 for i in table_data_rows(ls))
        else:
            n += sum(bool(LIST_LINE.match(l)) for l in ls)
            n += 2 * (max((l.count(",") for l in ls), default=0) >= 3)
            txt = "\n".join(ls)
            n += len(STEP_RX.findall(txt))
            # tahapan prosa: "tahap A (Maret 2026), ... tahap B (April - Agustus 2026)"
            n += 2 * (len(PAREN_TIME_RX.findall(txt)) >= 2)
    return n >= 2


def risk_content(b: str) -> bool:
    for kind, ls in blocks(b):
        if kind == "table":
            hdr = set(header_rows(ls))
            for i in table_data_rows(ls):
                if i in hdr:
                    continue
                txt = " ".join(c for c in cells(ls[i]) if not re.fullmatch(r"[\dA-Z]{0,3}\.?|R\d+|\[MASKED[^\]]*\]", c))
                if alnum_len(txt) >= 15:
                    return True
        elif RISK_RX.search("\n".join(ls)) and alnum_len("\n".join(ls)) > 40:
            return True
    return False


def criterion_ok(uid: str, b: str, ctx: dict) -> bool:
    if alnum_len(b) < 10:
        return False
    if uid == "I.O.2":
        return bool(METODE_RX.search(b))
    if uid == "I.Q":
        return bool(AMOUNT_RX.search(b))
    if uid == "I.R":
        return risk_content(b) and bool(RISK_RX.search(b) or len(b) > 200)
    if uid == "I.M.2":
        return bool(REG_RX.search(b))
    if uid == "I.M.3":
        # aturan tim: cukup menyebut objek/keluaran yang menjadi volume (sesuai satuan), angka tidak wajib
        ro_ok = ro_overlap(b, ctx) >= 0.3 if ro_words(ctx) else True   # RO hanya berupa kode -> tidak dinilai
        if GAMBARAN_MODE == "angka":
            return ro_ok and volume_ok(b, ctx)
        return ro_ok and object_ok(b, ctx)
    if uid == "I.O.3":
        return has_time(b) and has_steps(b)
    if uid == "I.P":
        return has_time(b)
    if uid == "I.N":
        return bool(WHO_RX.search(b))
    return True


# ---------------------------------------------------------------------------
# Manipulasi tabel waktu
TIME_HDR = re.compile(rf"^(?:\d{{1,2}}|20\d{{2}}(?:\s*/\s*\d{{1,2}})?|(?:{MONTHS})\.?|bulan.*|tw\s?\S*|triwulan.*|q[1-4]|minggu.*|m\d{{1,2}}|"
                      rf"waktu.*|jadwal.*|tahun.*|periode.*|tanggal.*|semester.*|jangka waktu.*|target waktu.*|"
                      rf"pelaksanaan \(bulan.*|durasi.*|kurun.*)$", re.I)


def time_cols(ls: list[str]) -> list[int]:
    hrs = header_rows(ls)
    ncol = max(len(cells(l)) for l in ls)
    cols = set()
    for c in range(ncol):
        hdr_cells = [cells(ls[i])[c] if c < len(cells(ls[i])) else "" for i in hrs]
        if any(h and TIME_HDR.match(h) for h in hdr_cells):
            cols.add(c)
            continue
        data = [cells(ls[i])[c] for i in table_data_rows(ls) if i not in hrs and c < len(cells(ls[i]))]
        data = [d for d in data if d]
        if data and sum(bool(re.fullmatch(rf"(?:{MONTHS})\.?(?:\s*[-–]\s*(?:{MONTHS}))?(?:\s*20\d{{2}})?", d, re.I))
                        or bool(re.fullmatch(r"(?:TW|Q)\s?\S{1,3}|\d{1,2}\s*bulan|minggu\s*\S+", d, re.I))
                        for d in data) / len(data) >= 0.5:
            cols.add(c)
    # kolom kosong bertajuk kosong yang mengapit kolom waktu (header gabungan "2027 |  |  |")
    if cols:
        lo, hi = min(cols), max(cols)
        for c in range(lo, ncol):
            hdr_cells = [cells(ls[i])[c] if c < len(cells(ls[i])) else "" for i in hrs]
            if all(not h for h in hdr_cells) or c in cols:
                if c >= lo:
                    cols.add(c)
            else:
                if c > hi:
                    break
    return sorted(cols)


def drop_time_columns(ls: list[str]) -> list[str] | None:
    tc = time_cols(ls)
    if not tc:
        return ls
    ncol = max(len(cells(l)) for l in ls)
    keep = [c for c in range(ncol) if c not in tc]
    if not keep:
        return None
    out = []
    for l in ls:
        cs = cells(l)
        cs += [""] * (ncol - len(cs))
        if is_sep(l):
            out.append(join_cells(["---"] * len(keep)))
        else:
            out.append(join_cells([cs[c] for c in keep]))
    return out


def remove_time(b: str) -> str:
    out = []
    for kind, ls in blocks(b):
        if kind == "table":
            nl = drop_time_columns(ls)
            if nl is None:
                continue
            # baris sub-header angka bulan yang tersisa
            nl = [l for l in nl if not (sum(bool(re.fullmatch(r"\d{1,2}|20\d{2}", c)) for c in cells(l)) >= 4)]
            # isi sel yang memuat keterangan waktu -> hapus kalimatnya
            nl2 = []
            for l in nl:
                if is_sep(l):
                    nl2.append(l)
                    continue
                cs = [" ".join(s for s in split_sentences(c) if not TIME_RX.search(s)) for c in cells(l)]
                nl2.append(join_cells(cs))
            out.append((kind, nl2))
        else:
            out.append((kind, ls))
    return drop_sentences(unblocks(out), TIME_RX)


# ---------------------------------------------------------------------------
# Kerusakan per unsur.  fn(body, ctx, doc, rng, pool) -> (body_baru, info) | None
PLACEHOLDERS = ["-", "[diisi kemudian]", "TBD", "............", "Akan dilengkapi.", "xxx", "(belum diisi)",
                "Menyesuaikan.", "Terlampir.", "Lihat lampiran."]


def dm_kosong(b, ctx, doc, rng, pool):
    # sisakan kalimat pengantar (bila ada) + penanda kosong -> realistis
    first = b.split("\n")[0].strip()
    intro = first if first.endswith(":") and len(first) < 160 and not criterion_ok_any(first) else ""
    ph = rng.choice(PLACEHOLDERS)
    return (f"{intro}\n{ph}" if intro else ph), {"hint": "Bagian hanya berisi penanda isian, tanpa isi substantif."}


def criterion_ok_any(s: str) -> bool:
    return bool(METODE_RX.search(s) or AMOUNT_RX.search(s) or REG_RX.search(s) or TIME_RX.search(s))


def dm_simbol(b, ctx, doc, rng, pool):
    n = max(20, min(len(b) // 4, 160))
    s = dt.gen_symbols(rng, n, dt.SYMBOLS)
    return s, {"hint": "Bagian berisi deretan karakter acak yang tidak bermakna."}


SIBLING = {"I.M.2": {"I.M.3"}, "I.M.3": {"I.M.2"}, "I.O.2": {"I.O.3"}, "I.O.3": {"I.O.2"}}


def dm_tukar_unsur(b, ctx, doc, rng, pool, uid=None):
    # jangan ambil isi saudara satu kelompok (I.M.2<->I.M.3, I.O.2<->I.O.3): bila digabung HAPUS_SUBBAGIAN,
    # isi sub-bagian lain hanya pindah judul dan labelnya jadi ambigu
    sib = SIBLING.get(uid, set())
    cands = [(o, ob) for o, ob in doc["secs"].items() if o != uid and o not in sib and not criterion_ok(uid, ob, ctx)
             and len(ob) <= doc["max_chars"]]
    if not cands:
        return None
    o, ob = rng.choice(cands)
    return ob, {"hint": f"Isi bagian ini sebenarnya membahas {UNSUR[o]}, bukan {UNSUR[uid]}.", "from": o}


def dm_tukar_dokumen(b, ctx, doc, rng, pool, uid=None):
    cands = []
    for other in pool:
        if other["key"] == doc["key"] or uid not in other["secs"]:
            continue
        ob = other["secs"][uid]
        if ro_words(ctx) and ro_overlap(ob, ctx) == 0 and ro_overlap(ob, other["ctx"]) >= 0.3:
            cands.append((other, ob))
    if not cands:
        return None
    other, ob = rng.choice(cands)
    what = other["ctx"]["ro"] if other["ctx"]["ro"] != NOT_FOUND else other["ctx"]["kegiatan"]
    return ob, {"hint": f"Isi bagian ini menjelaskan kegiatan lain ({what}), tidak terkait Rincian Output TOR ini.",
                "from_doc": other["key"]}


def dm_hapus_metode(b, ctx, doc, rng, pool):
    nb = drop_sentences(b, METODE_RX)
    nb = "\n".join(l for l in nb.split("\n") if not (is_table(l) and METODE_RX.search(l)))
    return (nb, {"hint": "Bagian menjelaskan langkah kerja tetapi tidak menyebut swakelola maupun kontraktual/penyedia."}) \
        if alnum_len(nb) >= 60 else None


def dm_hapus_nominal(b, ctx, doc, rng, pool):
    nb = re.sub(r"(?:\b(?:sebesar|senilai|sejumlah|total(?:nya)?|yaitu|adalah)\s+)?" + AMOUNT_RX.pattern, "", b,
                flags=re.I)
    nb = re.sub(r"\(\s*\)", "", nb)
    nb = re.sub(r"\s+([,.;])", r"\1", nb)
    nb = re.sub(r"[ \t]{2,}", " ", nb)
    nb = "\n".join(l for l in nb.split("\n") if not (is_table(l) and re.fullmatch(r"[|\s,.\-:]*", l)))
    return (tidy(nb), {"hint": "Bagian tidak mencantumkan nilai biaya (rupiah) sama sekali."}) \
        if alnum_len(nb) >= 30 else None


def dm_hapus_regulasi(b, ctx, doc, rng, pool):
    ls = [l for l in b.split("\n") if not REG_RX.search(l)]
    nb = drop_sentences(tidy("\n".join(ls)), REG_RX)
    return (nb, {"hint": "Bagian tidak menyebut satu pun peraturan perundang-undangan."}) if alnum_len(nb) >= 20 else None


def dm_hapus_angka_volume(b, ctx, doc, rng, pool):
    """Aturan angka: kalimat yang menyebut angka volume (angka + satuan) dibuang; penjelasan RO tetap ada."""
    ws = [w for w in re.findall(r"[a-z]{3,}", (ctx.get("satuan") or "").lower()) if w not in SAT_STOP][:1]
    pats = [rf"\d[\d.,]*\s*(?:\([a-z ]+\)\s*)?{re.escape(w)}" for w in ws]
    if len(ctx.get("vol_num") or "") > 1:
        pats.append(rf"(?<![\d.,]){re.escape(ctx['vol_num'])}(?![\d.,]*\d)")
    if not pats:
        return None
    rx = re.compile("|".join(pats), re.I)
    nb = drop_sentences(b, rx)
    nb = "\n".join(l for l in nb.split("\n") if not (is_table(l) and rx.search(l)))
    nb = tidy(nb)
    if alnum_len(nb) < 80 or criterion_ok("I.M.3", nb, ctx):
        return None
    return nb, {"hint": "Bagian menjelaskan kegiatan/keluaran tetapi tidak menyebut volume atau target (angka dan satuan)."}


def dm_hapus_volume(b, ctx, doc, rng, pool):
    """Gambaran Umum hanya berisi latar umum: kalimat yang menyebut objek keluaran (satuan) / angka volume dibuang."""
    if GAMBARAN_MODE == "angka":
        return dm_hapus_angka_volume(b, ctx, doc, rng, pool)
    ws = object_words(ctx)
    if not ws:
        return None
    pats = [rf"\b{re.escape(w)}" for w in ws]
    if len(ctx.get("vol_num") or "") > 1:
        pats.append(rf"(?<![\d.,]){re.escape(ctx['vol_num'])}(?![\d.,]*\d)")
    rx = re.compile("|".join(pats), re.I)
    nb = drop_sentences(b, rx)
    nb = "\n".join(l for l in nb.split("\n") if not (is_table(l) and rx.search(l)))
    nb = tidy(nb)
    if alnum_len(nb) < 120 or criterion_ok("I.M.3", nb, ctx):
        return None
    return nb, {"hint": "Bagian hanya berisi latar belakang umum dan tidak menyinggung keluaran/objek Rincian Output "
                        f"({ctx.get('satuan') or ctx.get('ro')}) yang dihasilkan."}


def dm_hapus_waktu(b, ctx, doc, rng, pool, uid=None):
    nb = remove_time(b)
    if has_time(nb) or alnum_len(nb) < 60:
        return None
    if uid == "I.O.3":
        if not has_steps(nb):
            return None
        return nb, {"hint": "Tahapan kegiatan ada, tetapi tidak ada keterangan waktu/jadwal pelaksanaannya."}
    return nb, {"hint": "Bagian tidak memuat keterangan rentang atau durasi waktu pencapaian keluaran."}


def dm_hapus_siapa(b, ctx, doc, rng, pool):
    out = []
    for kind, ls in blocks(b):
        if kind == "table":
            hrs = header_rows(ls)
            ncol = max(len(cells(l)) for l in ls)
            who = [c for c in range(ncol) if any(c < len(cells(ls[i])) and
                                                   re.search(r"penerima|pihak|sasaran|stakeholder|kelompok|siapa",
                                                             cells(ls[i])[c], re.I) for i in hrs)]
            keep = [c for c in range(ncol) if c not in who and not re.fullmatch(r"no\.?|#", (cells(ls[0]) + [""] * ncol)[c], re.I)]
            if not keep:
                continue
            nl = []
            for l in ls:
                cs = cells(l) + [""] * ncol
                nl.append(join_cells(["---"] * len(keep)) if is_sep(l) else join_cells([cs[c] for c in keep]))
            out.append((kind, nl))
        else:
            out.append((kind, ls))
    nb = drop_sentences(unblocks(out), WHO_RX)
    nb = "\n".join(l for l in nb.split("\n") if not (is_table(l) and not is_sep(l) and WHO_RX.search(l)))
    nb = tidy(nb)
    if WHO_RX.search(nb) or alnum_len(nb) < 40:
        return None
    return nb, {"hint": "Bagian hanya menyebut manfaat, tanpa menyebut siapa penerima manfaatnya."}


def dm_kosong_tabel(b, ctx, doc, rng, pool):
    for kind, ls in blocks(b):
        if kind == "table" and any(is_sep(l) for l in ls):
            sep = next(i for i, l in enumerate(ls) if is_sep(l))
            ncol = len(cells(ls[0]))
            rows = ls[:sep + 1] + [join_cells([""] * ncol) for _ in range(rng.randint(1, 3))]
            return "\n".join(rows), {"hint": "Tabel manajemen risiko hanya berisi judul kolom tanpa satu pun risiko."}
    return None


GENERIC = {"KOSONG": dm_kosong, "SIMBOL": dm_simbol, "TUKAR_UNSUR": dm_tukar_unsur}
TARGETED = {
    "I.O.2": {"HAPUS_METODE": dm_hapus_metode},
    "I.Q": {"HAPUS_NOMINAL": dm_hapus_nominal},
    "I.M.2": {"HAPUS_REGULASI": dm_hapus_regulasi},
    "I.M.3": {"HAPUS_OBJEK": dm_hapus_volume, "TUKAR_DOKUMEN": dm_tukar_dokumen},
    "I.O.3": {"HAPUS_WAKTU": dm_hapus_waktu, "TUKAR_DOKUMEN": dm_tukar_dokumen},
    "I.P": {"HAPUS_WAKTU": dm_hapus_waktu},
    # HAPUS_PENERIMA tidak dipakai: penerima bisa ditulis dengan sangat banyak cara (media, UKE I, orang tua, ...),
    # sehingga sisa teksnya sering masih menyebut penerima -> label "tidak logis" jadi salah.
    "I.N": {},
    "I.R": {"KOSONG_TABEL": dm_kosong_tabel},
}
WEIGHT = {"KOSONG": 0.6, "SIMBOL": 0.5, "TUKAR_UNSUR": 1.0, "TUKAR_DOKUMEN": 1.5}  # metode tertarget: 2.0


def methods_for(uid: str) -> dict:
    m = dict(GENERIC)
    m.update(TARGETED.get(uid, {}))
    return m


MARK = re.compile(r"^(\s*)(\d{1,2}|[a-zA-Z])([.)])(\s+)")


def renumber(b: str) -> str:
    """Rapikan penomoran setelah ada butir yang hilang (a., c. -> a., b.) agar tidak jadi petunjuk label."""
    num = alpha = 0
    out = []
    for ln in b.split("\n"):
        m = MARK.match(ln)
        if m and not is_table(ln):
            tok = m.group(2)
            if tok.isdigit():
                num += 1
                alpha = 0
                new = str(num)
            else:
                alpha += 1
                new = chr((96 if tok.islower() else 64) + min(alpha, 26))
            ln = m.group(1) + new + m.group(3) + m.group(4) + ln[m.end():]
        out.append(ln)
    return "\n".join(out)


def call_damage(name, fn, uid, b, ctx, doc, rng, pool):
    if name in ("TUKAR_UNSUR", "TUKAR_DOKUMEN", "HAPUS_WAKTU"):
        r = fn(b, ctx, doc, rng, pool, uid=uid)
    else:
        r = fn(b, ctx, doc, rng, pool)
    if r is None:
        return None
    nb, info = r
    nb = nb.strip() if name in ("KOSONG", "SIMBOL", "KOSONG_TABEL") else tidy(nb)
    if name.startswith("HAPUS_") and renumber(b) == b:     # hanya bila penomoran asli memang urut
        nb = renumber(nb)
    if not nb or nb == b or (name not in ("KOSONG", "SIMBOL", "TUKAR_DOKUMEN") and criterion_ok(uid, nb, ctx)):
        return None
    return nb, info


# ---------------------------------------------------------------------------
# Augmentasi yang mempertahankan label (dipakai pada benar & salah agar format bukan petunjuk label)
BULLETS = ["-", "•", "●", "▪"]


def aug_format(b: str, rng: random.Random) -> str:
    style = rng.choice(["num", "alpha", "bullet", "plain"])
    out, k = [], 0
    for ln in b.split("\n"):
        m = LIST_LINE.match(ln)
        if m and not is_table(ln):
            rest = re.sub(r"^\s*(?:\d{1,2}[.)]|[a-zA-Z][.)]|[-•●▪*➢o]|\(\w{1,3}\))\s+", "", ln)
            k += 1
            pre = {"num": f"{k}.", "alpha": f"{chr(96 + min(k, 26))}.", "bullet": rng.choice(BULLETS), "plain": ""}[style]
            out.append((pre + " " + rest).strip())
        else:
            if not LIST_LINE.match(ln):
                k = 0
            out.append(ln)
    s = "\n".join(out)
    if rng.random() < 0.3:
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    if rng.random() < 0.3:
        s = re.sub(r"\n\n+", "\n", s)
    return tidy(s)


def aug_pangkas(uid: str, b: str, ctx: dict, rng: random.Random) -> str | None:
    """Positif sulit: sisakan bagian minimal yang tetap memenuhi kriteria (aturan 5 system prompt)."""
    bs = blocks(b)
    if uid == "I.R":
        for kind, ls in bs:
            if kind == "table" and any(is_sep(l) for l in ls):
                d = [i for i in table_data_rows(ls) if i not in header_rows(ls)]
                if len(d) >= 2:
                    sep = next(i for i, l in enumerate(ls) if is_sep(l))
                    return "\n".join(ls[:sep + 1] + [ls[i] for i in d[:rng.randint(1, 2)]])
        return None
    if uid == "I.M.2":
        rx = REG_RX
        lines = [l for l in b.split("\n") if l.strip()]
        hits = [l for l in lines if rx.search(l) and not is_table(l)]
        if len(hits) >= 2:
            intro = [lines[0]] if lines[0].rstrip().endswith(":") and lines[0] not in hits else []
            return tidy("\n".join(intro + hits[:rng.randint(1, 2)]))
        return None
    rx = {"I.O.2": METODE_RX, "I.Q": AMOUNT_RX, "I.P": STRONG_TIME_RX}.get(uid)
    if rx is not None:
        sents = [s for kind, ls in bs if kind == "text" for l in ls for s in split_sentences(l) if s.strip()]
        hits = [s for s in sents if rx.search(s)]
        if hits and len(sents) > len(hits) + 1:
            i = sents.index(hits[0])
            return tidy(" ".join(sents[max(0, i - 1): i + 2]))
        return None
    if uid == "I.O.3":
        for kind, ls in bs:
            if kind == "table" and any(is_sep(l) for l in ls) and time_cols(ls):
                d = [i for i in table_data_rows(ls) if i not in header_rows(ls)]
                if len(d) > 4:
                    sep = next(i for i, l in enumerate(ls) if is_sep(l))
                    extra = [ls[i] for i in header_rows(ls) if i > sep]
                    return "\n".join(ls[:sep + 1] + extra + [ls[i] for i in d[:3]])
        return None
    if uid == "I.M.3":
        paras = [p for p in re.split(r"\n\s*\n|\n", b) if p.strip()]
        keep = [p for p in paras if criterion_ok("I.M.3", p, ctx)]
        if keep and len(paras) > len(keep) + 1:
            return tidy("\n".join(keep[:2]))
        return None
    return None


def make_benar(uid, b, ctx, rng, max_chars):
    r = rng.random()
    if r < 0.30:
        p = aug_pangkas(uid, b, ctx, rng)
        if p and criterion_ok(uid, p, ctx) and alnum_len(p) >= 25:
            return p, "PANGKAS"
    if r < 0.65:
        f = aug_format(b, rng)
        if criterion_ok(uid, f, ctx):
            return f, "FORMAT"
    return b, "ASLI"


# ---------------------------------------------------------------------------
def load_sysprompts(path: str) -> dict:
    sp = json.load(open(path, encoding="utf-8"))
    miss = [n for n in UNSUR.values() if n not in sp]
    if miss:
        sys.exit(f"sysprompts.json tidak punya unsur: {miss}")
    return sp


def extract_sysprompts(train_jsonl: str, out: str) -> None:
    sp = {}
    for ln in open(train_jsonl, encoding="utf-8"):
        r = json.loads(ln)
        u = r["prompt"][-1]["content"]
        m = re.search(r"^Bagian:\s*(.+)$", u, re.M)
        if m:
            sp.setdefault(m.group(1).strip(), r["prompt"][0]["content"])
    json.dump(sp, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(sp)} system prompt -> {out}: {list(sp)}")


def collect(args, cfg) -> list[dict]:
    files = dt.discover(args.input_dir, args.recursive)
    files = [f for f in files if not re.search(r"_DEFECT|_METADATA", f.name, re.I)]
    if args.rekap:
        rk = dt.load_rekap_complete(args.rekap, args.rekap_sheet, args.rekap_file_col, args.rekap_tidak_col)
        files, _ = dt.filter_by_rekap(files, rk, args.max_tidak)
    pool, rep = [], []
    import contextlib, io
    for f in files:
        try:
            _, _, text = dt.load_tor(f)
        except Exception as e:  # noqa: BLE001
            rep.append(f"{f.name}: gagal dibaca ({e})")
            continue
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            ctx, secs, skipped = extract(text, cfg, f.name, args.max_section_chars)
        key = dt._rekap_key(f.name)
        pool.append({"key": key, "file": f.name, "ctx": ctx, "secs": secs, "skipped": skipped,
                     "max_chars": args.max_section_chars})
        for uid, why in skipped.items():
            rep.append(f"{f.name} | {uid} {UNSUR[uid]} dilewati: {why}")
    # duplikat nama (mis. versi _vlm) -> satu grup
    return pool, rep


KODE_MAP = {"I.M.2": "I.M.2", "I.M.3": "I.M.3", "I.N": "I.N", "I.N.1": "I.N", "I.O.2": "I.O.2", "I.O.3": "I.O.3",
            "I.P": "I.P", "I.P.1": "I.P", "I.Q": "I.Q", "I.Q.1": "I.Q", "I.R": "I.R", "I.R.1": "I.R"}


def load_rekap_detail(path: str, sheet, file_col: str) -> dict:
    """{kunci_file: {"tidak": set(unit), "n_tidak": int}} dari kolom 'Detail Kriteria TIDAK' REKAP_EVALUASI."""
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet] if sheet else wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [("" if c is None else str(c).strip()) for c in rows[0]]
    fi = hdr.index(file_col)
    di = next(i for i, h in enumerate(hdr) if h.lower().startswith("detail kriteria tidak"))
    out = {}
    for r in rows[1:]:
        if not r[fi]:
            continue
        units = {KODE_MAP.get(x.strip(), x.strip()) for x in str(r[di] or "").split(",") if x.strip()}
        out[dt._rekap_key(str(r[fi]))] = {"tidak": units, "n_tidak": len(units)}
    return out


def id_value(v) -> str:
    v = re.sub(r"\s+", " ", str(v or "")).strip(" |:")
    return v


def ctx_from_identitas(i: dict) -> dict:
    keg = id_value(i.get("kegiatan")) or NOT_FOUND
    ro = id_value(i.get("rincian_output")) or NOT_FOUND
    vol, sat = id_value(i.get("volume")), id_value(i.get("satuan"))
    volume = f"{vol} {sat}".strip() or NOT_FOUND
    m = re.search(r"\d[\d.,]*", vol)
    return {"kegiatan": keg, "ro": ro, "volume": volume, "vol_num": m.group(0) if m else "", "satuan": sat}


def collect_bahan(args, cfg):
    """Sumber = sft/bahan.jsonl hasil ekstraktor tim (section + context per unsur, identitas per dokumen)."""
    detail = load_rekap_detail(args.rekap, args.rekap_sheet, args.rekap_file_col) if args.rekap else {}
    docs = {}
    for ln in open(args.bahan, encoding="utf-8"):
        x = json.loads(ln)
        d = docs.setdefault(x["doc_id"], {"ctx": ctx_from_identitas(x.get("identitas") or {}), "items": {}})
        uid = KODE_MAP.get(x["kode"])
        if uid:
            d["items"][uid] = x
    pool, rep = [], []
    for doc_id, d in docs.items():
        key = dt._rekap_key(doc_id)
        det = detail.get(key)
        if args.rekap and det is None:
            rep.append(f"{doc_id}: tidak ada di rekap, dilewati")
            continue
        if args.rekap and det["n_tidak"] > args.max_tidak:
            rep.append(f"{doc_id}: TIDAK={det['n_tidak']} > --max_tidak, dilewati")
            continue
        secs, skipped = {}, {}
        for uid in UIDS:
            x = d["items"].get(uid)
            if x is None or not x.get("present"):
                skipped[uid] = "tidak ada (present=false)"
                continue
            if det and uid in det["tidak"]:
                skipped[uid] = "berstatus TIDAK di rekap"
                continue
            b = x.get("context") or ""
            if uid == "I.Q":
                b = b[:cut_cba(b, 0, len(b), cfg)]
            b = clean_body(b)
            why = bad_extraction(b) or wrong_section(uid, b)
            if not why and len(b) > args.max_section_chars:
                why = f"lebih dari {args.max_section_chars} karakter"
            if not why and not criterion_ok(uid, b, d["ctx"]):
                why = "tidak lolos cek kriteria (label benar diragukan)"
            if why:
                skipped[uid] = why
            else:
                secs[uid] = b
        pool.append({"key": key, "file": doc_id, "ctx": d["ctx"], "secs": secs, "skipped": skipped,
                     "max_chars": args.max_section_chars})
        for uid, why in skipped.items():
            rep.append(f"{doc_id} | {uid} {UNSUR[uid]} dilewati: {why}")
    return pool, rep


def load_audit_exclusions(path: str) -> set:
    """audit_review.csv dari audit_benar.py: baris dibuang kecuali kolom keputusan = simpan/benar/logis/ok."""
    import csv
    raw = open(path, encoding="utf-8-sig").read()
    delim = ";" if raw.split("\n", 1)[0].count(";") > raw.split("\n", 1)[0].count(",") else ","
    keep = {"simpan", "benar", "logis", "ok", "ya", "pakai"}
    out = set()
    for r in csv.DictReader(raw.splitlines(), delimiter=delim):
        if (r.get("keputusan") or "").strip().lower() not in keep:
            out.add(r["sec_key"].strip())
    return out


def split_pool(pool, ratios, seed):
    rng = random.Random(seed)
    keys = sorted({d["key"] for d in pool})
    rng.shuffle(keys)
    n = len(keys)
    n_val = max(1, round(n * ratios[1])) if n >= 3 else 0
    n_test = max(1, round(n * ratios[2])) if n >= 3 else 0
    sp = {}
    for i, k in enumerate(keys):
        sp[k] = "test" if i < n_test else "val" if i < n_test + n_val else "train"
    return sp


def split_pool_grouped(pool, ratios, seed):
    """Split per KELOMPOK TOR: TOR yang punya satu saja bagian identik (mis. versi 2026 & 2027 dari kegiatan yang sama,
    atau versi PI/FE) dimasukkan ke split yang sama, supaya teks test tidak pernah terlihat saat training."""
    par = {d["key"]: d["key"] for d in pool}

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    idx = defaultdict(list)
    for d in pool:
        for uid, b in d["secs"].items():
            if len(b) >= 150:
                idx[(uid, re.sub(r"\s+", " ", b[:300]))].append(d["key"])
    for ks in idx.values():
        for k in ks[1:]:
            par[find(k)] = find(ks[0])
    comps = defaultdict(list)
    for d in pool:
        comps[find(d["key"])].append(d["key"])
    groups = sorted(comps.values(), key=lambda g: sorted(g)[0])
    rng = random.Random(seed)
    rng.shuffle(groups)
    n = len(pool)
    target = {"test": round(n * ratios[2]), "val": round(n * ratios[1])}
    cnt = Counter()
    sp = {}
    for g in groups:
        dest = "train"
        for s in ("test", "val"):
            if cnt[s] + len(g) <= target[s] + 1:
                dest = s
                break
        cnt[dest] += len(g)
        for k in g:
            sp[k] = dest
    print(f"Split per kelompok TOR (bagian identik = satu kelompok): {len(groups)} kelompok, "
          f"terbesar {max(len(g) for g in groups)} TOR -> " + ", ".join(f"{s} {cnt[s]}" for s in ("train", "val", "test")))
    return sp


def plan(args):
    cfg = dt.load_config(args.config)
    sysp = load_sysprompts(args.sysprompts)
    pool, rep = collect_bahan(args, cfg) if args.bahan else collect(args, cfg)
    all_secs = [(d, dict(d["secs"])) for d in pool]      # sebelum audit, untuk sections.jsonl
    if args.audit:
        excl = load_audit_exclusions(args.audit)
        n = 0
        for d in pool:
            for uid in list(d["secs"]):
                if f"{d['key']}|{uid}" in excl:
                    del d["secs"][uid]
                    d["skipped"][uid] = "ditandai audit (tidak logis)"
                    rep.append(f"{d['file']} | {uid} {UNSUR[uid]} dilewati: ditandai audit")
                    n += 1
        print(f"Audit: {n} bagian dibuang dari kandidat benar ({len(excl)} ditandai di {args.audit}).")
    pool = [d for d in pool if d["secs"]]
    if not pool:
        sys.exit("Tidak ada TOR yang bisa dipakai.")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    ratios = [float(x) for x in args.split.split(",")]
    spmap = split_pool_grouped(pool, ratios, args.seed) if args.group_split else split_pool(pool, ratios, args.seed)
    rng = random.Random(args.seed)

    rows, docs = [], []
    for split in ("train", "val", "test"):
        sp_pool = [d for d in pool if spmap[d["key"]] == split]
        if not sp_pool:
            continue
        n_docs = round(args.n_docs * ratios[["train", "val", "test"].index(split)])
        n_docs -= n_docs % 2
        use_doc = Counter()
        dmg_u = Counter()                       # unsur dirusak per split
        dmg_m = defaultdict(Counter)            # metode per unsur
        salah_n = Counter()
        sdocs = []
        # batas unsur rusak: baris benar unsur itu (dari versi yang tidak merusaknya) harus cukup
        cover = Counter(u for d in sp_pool for u in d["secs"])
        cap = {u: int(n_docs * cover[u] / len(sp_pool) / 2 * 0.95) for u in UIDS}
        for i in range(n_docs):
            d = min(sp_pool, key=lambda x: (use_doc[x["key"]], rng.random()))
            use_doc[d["key"]] += 1
            status = "REVISI" if i % 2 else "LOLOS"
            doc = {"doc_id": f"{split}-{i:04d}", "split": split, "status": status, "orig": d, "damage": {}}
            if status == "REVISI":
                k = rng.randint(args.k_min, args.k_max)
                avail = [u for u in d["secs"] if dmg_u[u] < cap[u]]
                rng.shuffle(avail)
                avail.sort(key=lambda u: dmg_u[u])
                for uid in avail:
                    if len(doc["damage"]) >= k:
                        break
                    ms = methods_for(uid)
                    order = sorted(ms, key=lambda m: (dmg_m[uid][m] / WEIGHT.get(m, 2.0), rng.random()))
                    for m in order:
                        drng = random.Random(f"{args.seed}|{doc['doc_id']}|{uid}|{m}")
                        # TUKAR_DOKUMEN hanya mengambil bagian dari TOR di split yang sama (tidak bocor antar split)
                        r = call_damage(m, ms[m], uid, d["secs"][uid], d["ctx"], d, drng, sp_pool)
                        if r:
                            nb, info = r
                            if drng.random() < 0.35 and m not in ("SIMBOL", "KOSONG"):
                                fb = aug_format(nb, drng)
                                if not criterion_ok(uid, fb, d["ctx"]):
                                    nb = fb
                            doc["damage"][uid] = (m, nb, info)
                            dmg_u[uid] += 1
                            dmg_m[uid][m] += 1
                            salah_n[uid] += 1
                            break
                if not doc["damage"]:
                    doc["status"] = "LOLOS"     # tidak ada unsur yang bisa dirusak (jarang)
            sdocs.append(doc)
        # baris salah
        for doc in sdocs:
            d = doc["orig"]
            for uid, (m, nb, info) in doc["damage"].items():
                rows.append(mkrow(doc, uid, nb, False, m, info, sysp))
        # baris benar: per unsur sebanyak salah, utamakan LOLOS & sebar antar dokumen/TOR asal
        # (untuk val/test dengan --eval_full, pemilihan ini tetap dijalankan agar urutan acak sama, tapi barisnya
        #  diganti dengan SEMUA unsur utuh dari setiap versi TOR -> dokumen utuh untuk evaluasi tingkat dokumen)
        full = args.eval_full and split in ("val", "test")
        per_doc = Counter()
        per_orig = defaultdict(Counter)
        for uid in UIDS:
            need = salah_n[uid]
            cands = [doc for doc in sdocs if uid in doc["orig"]["secs"] and uid not in doc["damage"]]
            for _ in range(need):
                if not cands:
                    break
                doc = min(cands, key=lambda x: (x["status"] != "LOLOS", per_orig[uid][x["orig"]["key"]],
                                                per_doc[x["doc_id"]], rng.random()))
                cands.remove(doc)
                per_doc[doc["doc_id"]] += 1
                per_orig[uid][doc["orig"]["key"]] += 1
                brng = random.Random(f"{args.seed}|{doc['doc_id']}|{uid}|benar")
                nb, aug = make_benar(uid, doc["orig"]["secs"][uid], doc["orig"]["ctx"], brng, args.max_section_chars)
                if not full:
                    rows.append(mkrow(doc, uid, nb, True, aug, {"hint": ""}, sysp))
        if full:
            for doc in sdocs:
                for uid in UIDS:
                    if uid in doc["orig"]["secs"] and uid not in doc["damage"]:
                        rows.append(mkrow(doc, uid, doc["orig"]["secs"][uid], True, "ASLI", {"hint": ""}, sysp))
        docs += sdocs

    # kunci alasan: konten identik berbagi alasan, maks --alasan_variants versi berbeda
    seen = Counter()
    reqs = {}
    for r in rows:
        h = hashlib.sha1((r["unsur"] + "\n" + r["user"] + "\n" + str(r["label"])).encode()).hexdigest()[:16]
        v = seen[h] % args.alasan_variants
        seen[h] += 1
        r["alasan_key"] = f"{h}-{v}"
        if r["alasan_key"] not in reqs:
            reqs[r["alasan_key"]] = {"key": r["alasan_key"], "unsur": r["unsur"], "system": r["system"],
                                     "user": r["user"], "logis": r["label"], "hint": r["info"].get("hint", ""),
                                     "metode": r["metode"], "variant": v}
    with open(out / "sections.jsonl", "w", encoding="utf-8") as f:     # bahan audit_benar.py
        for d, secs in all_secs:
            for uid, b in secs.items():
                f.write(json.dumps({"sec_key": f"{d['key']}|{uid}", "tor_asal": d["file"], "checklist_id": uid,
                                    "unsur": UNSUR[uid], "system": sysp[UNSUR[uid]],
                                    "user": f"{ctx_text(d['ctx'])}\n\nBagian: {UNSUR[uid]}\n{b}"},
                                   ensure_ascii=False) + "\n")
    with open(out / "rows.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out / "alasan_requests.jsonl", "w", encoding="utf-8") as f:
        for q in reqs.values():
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    with open(out / "docs.jsonl", "w", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps({"doc_id": d["doc_id"], "split": d["split"], "status": d["status"],
                                "tor_asal": d["orig"]["file"],
                                "rusak": {u: m for u, (m, _, _) in d["damage"].items()}}, ensure_ascii=False) + "\n")
    write_doc_eval(out, docs, sysp, args)
    report(out, pool, rep, docs, rows, reqs, spmap, args)


def write_doc_eval(out, docs, sysp, args):
    """Set evaluasi TINGKAT DOKUMEN (tanpa alasan, tanpa API): untuk sebagian versi TOR di split test,
    SEMUA unsur yang tersedia dimasukkan (yang rusak + yang utuh). Dokumen diprediksi LOLOS bila semua unsurnya
    diprediksi logis. Disimpan di doc_eval_test.jsonl, satu baris = satu versi TOR."""
    rng = random.Random(f"{args.seed}|doc_eval")
    test = [d for d in docs if d["split"] == "test"]
    lol = [d for d in test if d["status"] == "LOLOS"]
    rev = [d for d in test if d["status"] == "REVISI"]
    rng.shuffle(lol)
    rng.shuffle(rev)
    n = min(args.doc_eval_n // 2, len(lol), len(rev))
    pick = lol[:n] + rev[:n]
    n_items = 0
    with open(out / "doc_eval_test.jsonl", "w", encoding="utf-8") as f:
        for d in pick:
            items = []
            for uid, body in d["orig"]["secs"].items():
                logis = uid not in d["damage"]
                if not logis:
                    body = d["damage"][uid][1]
                name = UNSUR[uid]
                items.append({"checklist_id": uid, "unsur": name, "logis": logis,
                              "metode": "ASLI" if logis else d["damage"][uid][0],
                              "prompt": [{"role": "system", "content": sysp[name]},
                                         {"role": "user", "content": f"{ctx_text(d['orig']['ctx'])}\n\nBagian: {name}\n{body}"}]})
            n_items += len(items)
            f.write(json.dumps({"doc_id": d["doc_id"], "status": d["status"], "tor_asal": d["orig"]["file"],
                                "items": items}, ensure_ascii=False) + "\n")
    print(f"Evaluasi tingkat dokumen: {len(pick)} versi TOR test ({n} LOLOS / {n} REVISI), {n_items} unsur "
          f"-> {out / 'doc_eval_test.jsonl'} (tidak butuh API)")


def mkrow(doc, uid, body, label, metode, info, sysp):
    name = UNSUR[uid]
    user = f"{ctx_text(doc['orig']['ctx'])}\n\nBagian: {name}\n{body}"
    return {"split": doc["split"], "doc_id": doc["doc_id"], "doc_status": doc["status"], "tor_asal": doc["orig"]["file"],
            "checklist_id": uid, "unsur": name, "label": label, "metode": metode, "info": info,
            "system": sysp[name], "user": user}


def est_tokens(s: str) -> int:
    return int(len(s) / 3.3) + 1


def report(out, pool, rep, docs, rows, reqs, spmap, args):
    L = []
    p = L.append
    p(f"TOR asal terpakai: {len(pool)}  (train {sum(v == 'train' for v in spmap.values())}, "
      f"val {sum(v == 'val' for v in spmap.values())}, test {sum(v == 'test' for v in spmap.values())})")
    cov = Counter(u for d in pool for u in d["secs"])
    p("Bagian yang lolos ekstraksi & cek kriteria per unsur (dari TOR asal): " +
      ", ".join(f"{UNSUR[u]}={cov[u]}" for u in UIDS))
    st = Counter((d["split"], d["status"]) for d in docs)
    p("Versi TOR: " + ", ".join(f"{s}: LOLOS {st[(s, 'LOLOS')]} / REVISI {st[(s, 'REVISI')]}" for s in ("train", "val", "test")))
    p("")
    p(f"{'unsur':34s} {'split':5s} {'benar':>6s} {'salah':>6s}   metode salah")
    for uid in UIDS:
        for s in ("train", "val", "test"):
            rs = [r for r in rows if r["checklist_id"] == uid and r["split"] == s]
            b = sum(r["label"] for r in rs)
            m = Counter(r["metode"] for r in rs if not r["label"])
            p(f"{UNSUR[uid]:34s} {s:5s} {b:6d} {len(rs) - b:6d}   " + ", ".join(f"{k}={v}" for k, v in m.most_common()))
    tot = Counter(r["split"] for r in rows)
    p("")
    p("Total baris: " + ", ".join(f"{k}={v}" for k, v in tot.items()) + f"  (semua {len(rows)})")
    aug = Counter(r["metode"] for r in rows if r["label"])
    p("Variasi baris benar: " + ", ".join(f"{k}={v}" for k, v in aug.items()))
    uniq = len({(r["unsur"], r["user"]) for r in rows})
    p(f"Isi unik (unsur+teks): {uniq} dari {len(rows)} baris")
    tin = sum(est_tokens(q["system"]) + est_tokens(q["user"]) + 260 for q in reqs.values())
    tout = 400 * len(reqs)          # termasuk token "berpikir" (effort low)
    p("")
    p(f"PERMINTAAN KE OPENROUTER (langkah 2): {len(reqs)} request")
    p(f"  perkiraan token input  ~{tin / 1e6:.2f} juta, output ~{tout / 1e6:.2f} juta")
    p(f"  perkiraan biaya @ ${args.price_in}/M in, ${args.price_out}/M out: "
      f"~${tin / 1e6 * args.price_in + tout / 1e6 * args.price_out:.2f} (belum termasuk request ulang yg gagal validasi)")
    tr = [est_tokens(r["system"]) + est_tokens(r["user"]) for r in rows]
    tr.sort()
    if tr:
        p(f"Panjang prompt per baris (perkiraan token): median {tr[len(tr) // 2]}, p95 {tr[int(len(tr) * .95)]}, maks {tr[-1]}")
    p("")
    p("Bagian yang dilewati:")
    L += ["  " + x for x in rep]
    txt = "\n".join(L)
    (out / "plan_report.txt").write_text(txt, encoding="utf-8")
    print("\n".join(L[: L.index("Bagian yang dilewati:")]))
    print(f"(daftar bagian yang dilewati: {len(rep)} baris di {out / 'plan_report.txt'})")


# ---------------------------------------------------------------------------
def assemble(args):
    out = Path(args.out)
    rows = [json.loads(l) for l in open(out / "rows.jsonl", encoding="utf-8")]
    al = {}
    for l in open(args.alasan, encoding="utf-8"):
        a = json.loads(l)
        if a.get("ok"):
            al[a["key"]] = a
    miss = [r for r in rows if r["alasan_key"] not in al]
    if miss and not args.allow_missing:
        sys.exit(f"{len(miss)} baris belum punya alasan (dari {len({r['alasan_key'] for r in miss})} request). "
                 f"Jalankan gen_alasan_perunsur.py lagi (hanya yang belum ada yang dikirim), "
                 f"atau tambahkan --allow_missing untuk membuang baris itu.")
    rng = random.Random(args.seed)
    by = defaultdict(list)
    for r in rows:
        if r["alasan_key"] not in al:
            continue
        a = al[r["alasan_key"]]
        comp = json.dumps({"alasan": a["alasan"], "logis": r["label"], "saran": "" if r["label"] else a["saran"]},
                          ensure_ascii=False)
        by[r["split"]].append(({"prompt": [{"role": "system", "content": r["system"]},
                                           {"role": "user", "content": r["user"]}],
                                "completion": [{"role": "assistant", "content": comp}]},
                               {k: r[k] for k in ("doc_id", "doc_status", "tor_asal", "checklist_id", "unsur",
                                                   "label", "metode")}))
    for s, items in by.items():
        rng.shuffle(items)
        with open(out / f"{s}.jsonl", "w", encoding="utf-8") as f, \
                open(out / f"{s}_meta.jsonl", "w", encoding="utf-8") as g:
            for row, meta in items:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                g.write(json.dumps(meta, ensure_ascii=False) + "\n")
        c = Counter((m["unsur"], m["label"]) for _, m in items)
        print(f"{s}: {len(items)} baris -> {out / (s + '.jsonl')}")
        for u in UNSUR.values():
            print(f"   {u:34s} benar {c[(u, True)]:4d}  salah {c[(u, False)]:4d}")
    if miss:
        print(f"Dibuang karena belum ada alasan: {len(miss)} baris")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan")
    a.add_argument("--bahan", help="sft/bahan.jsonl dari ekstraktor (DISARANKAN; section+context per unsur)")
    a.add_argument("--input_dir", help="alternatif lama: folder JSON {'context': teks utuh}, dipecah dgn locator")
    a.add_argument("--recursive", action="store_true")
    a.add_argument("--rekap", help="REKAP_EVALUASI.xlsx; hanya TOR dengan TIDAK <= --max_tidak")
    a.add_argument("--rekap_sheet")
    a.add_argument("--rekap_file_col", default="Nama File")
    a.add_argument("--rekap_tidak_col", default="TIDAK")
    a.add_argument("--max_tidak", type=int, default=99,
                   help="lewati dokumen dengan jumlah butir TIDAK di rekap > nilai ini (default: semua dokumen; "
                        "butir I.M-I.R yang TIDAK tetap dibuang per bagian)")
    a.add_argument("--config")
    a.add_argument("--sysprompts", required=True, help="json {nama unsur: system prompt}")
    a.add_argument("--audit", help="audit_review.csv hasil audit_benar.py; bagian yang ditandai tidak dipakai sbg benar")
    a.add_argument("--out", default="perunsur_out")
    a.add_argument("--n_docs", type=int, default=3000)
    a.add_argument("--k_min", type=int, default=1, help="min unsur rusak per TOR REVISI")
    a.add_argument("--k_max", type=int, default=3)
    a.add_argument("--split", default="0.7,0.15,0.15")
    a.add_argument("--max_section_chars", type=int, default=10000)
    a.add_argument("--alasan_variants", type=int, default=2,
                   help="maks versi alasan berbeda untuk isi yang identik (hemat request)")
    a.add_argument("--group_split", type=int, default=1,
                   help="1 = TOR yang berbagi bagian identik dimasukkan ke split yang sama (cegah kebocoran)")
    a.add_argument("--eval_full", type=int, default=1,
                   help="1 = val/test berisi dokumen utuh (semua unsur setiap versi TOR); 0 = seimbang per unsur seperti train")
    a.add_argument("--doc_eval_n", type=int, default=100,
                   help="jumlah versi TOR test (50:50) untuk evaluasi tingkat dokumen; semua unsurnya dimasukkan")
    a.add_argument("--price_in", type=float, default=0.10, help="USD per juta token input (cek openrouter)")
    a.add_argument("--price_out", type=float, default=0.50)
    a.add_argument("--seed", type=int, default=42)
    b = sub.add_parser("assemble")
    b.add_argument("--out", default="perunsur_out")
    b.add_argument("--alasan", required=True)
    b.add_argument("--allow_missing", action="store_true")
    b.add_argument("--seed", type=int, default=42)
    c = sub.add_parser("sysprompts", help="ambil system prompt per unsur dari train.jsonl tim")
    c.add_argument("--train", required=True)
    c.add_argument("--out", default="sysprompts.json")
    args = ap.parse_args()
    if args.cmd == "plan":
        if not (args.bahan or args.input_dir):
            sys.exit("isi --bahan sft/bahan.jsonl (atau --input_dir untuk format lama)")
        plan(args)
    elif args.cmd == "assemble":
        assemble(args)
    else:
        extract_sysprompts(args.train, args.out)


if __name__ == "__main__":
    main()