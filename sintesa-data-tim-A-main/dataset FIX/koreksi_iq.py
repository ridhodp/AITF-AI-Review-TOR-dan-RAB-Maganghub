"""Koreksi butir I.Q (Biaya yang Diperlukan) di dataset kelompok 15k.

ATURAN I.Q YANG BERLAKU (KRITERIA 3, sejak 2026-11-25) — LOGIS bila semua terpenuhi:
  (1) bagian Biaya di TOR menyebut nilai TOTAL biaya dalam rupiah (rincian per komponen tanpa total = tidak logis);
  (2) Total Biaya RAB tersedia (RAB dilampirkan dan total terbaca); "tidak tersedia" = tidak logis;
  (3) total biaya di TOR sama dengan Total Biaya RAB.
  Pernyataan "RAB terlampir" / rujukan ke RAB TIDAK wajib.
Setiap baris I.Q mendapat blok "Data Pembanding RAB" di akhir prompt user (format sama dengan pipeline inference).

Langkah (dari dataset kelompok_out_15k_801010_iq2):
  1) python koreksi_iq.py kriteria3 --inp kelompok_out_15k_801010_iq2 --out iq_kriteria3
     -> iq_kriteria3/rows_fix.jsonl, iq_kriteria3/alasan_requests_3.jsonl, iq_kriteria3/laporan.txt
  2) python gen_alasan_kelompok.py --requests iq_kriteria3/alasan_requests_3.jsonl --out alasan_iq3.jsonl --limit 20   (uji)
     python gen_alasan_kelompok.py --requests iq_kriteria3/alasan_requests_3.jsonl --out alasan_iq3.jsonl --workers 8 (2x)
  3) python koreksi_iq.py terapkan3 --inp kelompok_out_15k_801010_iq2 --plan iq_kriteria3 --alasan alasan_iq3.jsonl \
                                    --out kelompok_out_15k_801010_iq3 --sysprompts sysprompts_kelompok.json

RIWAYAT (perintah lama, tidak dipakai lagi; disimpan agar hasil sebelumnya bisa direproduksi):
  - plan / assemble  : aturan versi 1 (nilai biaya + rujukan "RAB terlampir" wajib + sama dengan RAB bila tersedia).
  - perbaiki / terapkan : aturan versi 2 (syarat (1) menjadi nilai TOTAL; tambahan contoh NOMINAL_KOMPONEN_RAB).
"""
import argparse
import collections
import csv
import hashlib
import json
import random
import re
from pathlib import Path

SPLITS = ("train", "val", "test")
GROUP = "Biaya yang Diperlukan"
CODE = "I.Q"
COARSE = {"KOSONG", "SIMBOL", "TUKAR_UNSUR", "KOSONG_TABEL"}
P_TANPA, P_BEDA = 0.60, 0.25          # dari baris rusak kasar: 60% -> tanpa rujukan, 25% -> nominal beda, 15% tetap
P_NA = 0.08                           # porsi baris dengan "Total Biaya RAB: tidak tersedia"
RAB_HEAD = "Data Pembanding RAB (hasil ekstraksi RAB, bukan isi TOR):"
OLD1 = "(1) bagian Biaya menyebut nilai biaya/anggaran dalam rupiah; "
NEW1 = "(1) bagian Biaya menyebut nilai TOTAL biaya/anggaran dalam rupiah (rincian per komponen tanpa nilai total belum memenuhi); "

# ---------------------------------------------------------------- pembacaan nominal (SAMA dengan pipeline inference, bagian 19)
_COST_SCALE = {"ribu": 10 ** 3, "rb": 10 ** 3, "juta": 10 ** 6, "jt": 10 ** 6, "miliar": 10 ** 9, "milyar": 10 ** 9, "m": 10 ** 9,
               "triliun": 10 ** 12, "t": 10 ** 12}
_COST_NUM = r"(\d{1,3}(?:,\d{3}){2,}(?:\.\d+)?|\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"   # 14,221,000,000 | 14.221.000.000 | 14,5
_COST_SCALE_RE = r"(?:\s*(ribu|rb|juta|jt|miliar|milyar|triliun|M|T)\b)?"
_COST_RP_RE = re.compile(r"\bRp\.?\s*" + _COST_NUM + _COST_SCALE_RE, re.I)
_COST_WORD_RE = re.compile(_COST_NUM + r"\s*(ribu|juta|miliar|milyar|triliun)?\s*rupiah\b", re.I)
_COST_KEY_RE = re.compile(r"(sebesar|senilai|sejumlah|adalah|total|jumlah|pagu|alokasi(?:\s+anggaran)?|anggaran|biaya)\W{0,6}(?:\S+\W+){0,2}$", re.I)
_COST_BARE_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3}){2,})(?:,\d+)?(?![\d.])")


def _cost_value(num, scale):
    if re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}(?:\.\d+)?", num):          # pemisah ribuan koma (gaya Inggris)
        num = num.replace(",", "").split(".")[0]
    try:
        v = float(num.replace(".", "").replace(",", ".")) if "." in num or "," in num else float(num)
    except ValueError:
        return None
    if "." in num and "," not in num and not re.fullmatch(r"\d{1,3}(\.\d{3})+", num):
        return None
    if scale:
        v *= _COST_SCALE.get(scale.lower(), 1)
    return int(round(v)) if v > 0 else None


def parse_cost(text):
    t = re.sub(r"\s+", " ", (text or "").replace("\\|", " "))
    cands = []
    for rx in (_COST_RP_RE, _COST_WORD_RE):
        for m in rx.finditer(t):
            v = _cost_value(m.group(1), m.group(2))
            if v:
                cands.append((m.start(), v, t[max(0, m.start() - 60):m.start()]))
    if not cands:
        vals = [_cost_value(m.group(1), None) for m in _COST_BARE_RE.finditer(t)]
        vals = [v for v in vals if v and v >= 1_000_000]
        return max(vals) if vals else None
    cands.sort()
    key = [c for c in cands if _COST_KEY_RE.search(c[2])]
    return key[0][1] if key else max(v for _p, v, _c in cands)


_STRONG_RE = re.compile(r"(?:\btotal|\bjumlah|keseluruhan|seluruhnya|\bbiaya\s*:|\banggaran\s*:|\bpagu)\W{0,6}(?:\S+\W+){0,9}$", re.I)
_BREAKDOWN_RE = re.compile(r"^\W{0,8}(?:\([^)]{0,90}\)\W{0,4})?[^.;\n]{0,60}?(?:(?:terdiri\s+(?:atas|dari)|yang\s+terdiri|meliputi)\b|"
                           r"(?:dengan\s+rincian|digunakan\s+untuk|dialokasikan\s+untuk|sebagai\s+berikut|rinciannya)\W{0,3}"
                           r"(?:[^.\n]{0,25}?:|\s*(?:1|a)[.)]))", re.I)


def _strong(ctx):
    """Angka didahului kata total/jumlah/pagu/'Biaya:' yang BUKAN judul kolom tabel (tidak melewati baris pemisah '---')."""
    m = _STRONG_RE.search(ctx)
    return bool(m) and "---" not in m.group(0)


def _cost_cands(text):
    t = re.sub(r"\s+", " ", (text or "").replace("\\|", " "))
    out = []
    for rx in (_COST_RP_RE, _COST_WORD_RE):
        for m in rx.finditer(t):
            v = _cost_value(m.group(1), m.group(2))
            if v:
                out.append((m.start(), v, t[max(0, m.start() - 110):m.start()], t[m.end():m.end() + 160]))
    return sorted(out)


def total_tor(text):
    """Nilai biaya TOTAL di bagian Biaya, atau None bila tidak ada total yang bisa dipastikan.
    Urutan: (a) angka setelah total/jumlah/keseluruhan/'Biaya:'/'Anggaran:'/pagu (terbesar);
    (b) angka yang sama dengan jumlah angka lain di bagian ini (selisih <= 0,5%);
    (c) angka yang langsung diikuti rincian ('dengan rincian', 'terdiri dari', 'digunakan untuk: 1. ...');
    (d) satu-satunya angka berkata kunci biaya; (e) satu-satunya angka rupiah.
    Beberapa angka komponen tanpa total -> None."""
    cands = _cost_cands(text)
    if not cands:
        return None
    strong = [v for _p, v, c, _a in cands if _strong(c)]
    if strong:
        return max(strong)
    vals = sorted({v for _p, v, _c, _a in cands}, reverse=True)
    if len(vals) >= 3:
        top, rest = vals[0], sum(vals[1:])
        if abs(top - rest) <= 0.005 * top:
            return top
    brk = [v for _p, v, _c, a in cands if _BREAKDOWN_RE.search(a)]
    if len(set(brk)) == 1:
        return brk[0]
    keyed = {v for _p, v, c, _a in cands if _COST_KEY_RE.search(c)}
    if len(keyed) == 1:
        return keyed.pop()
    if not keyed and len(vals) == 1:
        return vals[0]
    return None


MASKED_COST = re.compile(r"\bRp\.?\s*\[MASKED|\[MASKED[^\]]*\]\s*rupiah", re.I)


def rp(v):
    return "Rp" + f"{int(v):,}".replace(",", ".")


# ---------------------------------------------------------------- deteksi rujukan RAB (per kalimat)
DOC_TERM = re.compile(r"\bRAB\b|\b(?:Rencana|Rancangan|Rincian)\s+Anggaran\s+Biaya\b", re.I)
REF_WORD = re.compile(r"lampir|sesuai|sebagaimana|dirinci|terinci|rincian|tercantum|tertuang|mengacu|merujuk|termuat|dijabarkan|"
                      r"dapat dilihat|selengkapnya", re.I)
RINCI_LAMPIR = re.compile(r"\b(?:rincian|perincian)\s+(?:biaya|anggaran|belanja|perhitungan)\b[^.\n]{0,80}?\b(?:ter|di)lampir|"
                          r"\blampiran\b[^.\n]{0,40}\b(?:biaya|anggaran)\b", re.I)
SENT_SPLIT = re.compile(r"(?<=[.;])\s+(?=[A-Z(\[])|\n")


NEAR_LAMPIR = re.compile(r"(?:\bRAB\b|\b(?:Rencana|Rancangan|Rincian)\s+Anggaran\s+Biaya\b)(?:(?!\n\n)[\s\S]){0,150}?\b(?:ter|di)lampir\w*",
                         re.I)


def ref_spans(body):
    """Kalimat (start, end, teks) yang merujuk RAB terlampir. Juga pola lintas baris: 'Rencana Anggaran Biaya (RAB) ...\nTh. 2026: Terlampir'."""
    out, pos = [], 0
    for m in NEAR_LAMPIR.finditer(body):
        if "\n" in m.group(0):
            out.append((m.start(), m.end(), m.group(0)))
    for part in SENT_SPLIT.split(body):
        i = body.find(part, pos)
        if i < 0:
            i = pos
        pos = i + len(part)
        s = part
        if (DOC_TERM.search(s) and REF_WORD.search(s)) or RINCI_LAMPIR.search(s):
            if not any(a <= i < b or i <= a < i + len(s) for a, b, _ in out):
                out.append((i, i + len(s), s))
    return sorted(out)


def has_ref(body):
    return bool(ref_spans(body))


# ---------------------------------------------------------------- sisip & hapus rujukan
SISIP_KALIMAT = [
    "{R} {V} {D}.", "{R} kegiatan ini {V} {D}.", "Adapun {r} {V} {D}.", "{R} per komponen {V} {D}.",
]
R_OPS = ["Rincian biaya", "Rincian penggunaan anggaran", "Perincian biaya", "Rincian perhitungan biaya", "Uraian rinci kebutuhan biaya",
         "Rincian kebutuhan anggaran"]
V_OPS = ["sebagaimana tercantum dalam", "dapat dilihat pada", "tertuang dalam", "mengacu pada", "sesuai dengan", "dijabarkan dalam",
         "termuat dalam", "disajikan dalam"]
D_OPS = ["Rencana Anggaran Biaya (RAB) terlampir", "RAB terlampir", "RAB yang dilampirkan pada Kerangka Acuan Kerja ini",
         "Rencana Anggaran Biaya yang terlampir", "lampiran Rencana Anggaran Biaya (RAB)", "RAB sebagai lampiran KAK ini",
         "Rencana Anggaran Biaya (RAB) yang menjadi lampiran dokumen ini", "Rancangan Anggaran Biaya sebagaimana terlampir"]
KLAUSA = [", dengan rincian sebagaimana {D}", ", dengan rincian biaya sesuai {D}", " sebagaimana dirinci dalam {D}",
          ", yang rinciannya tercantum dalam {D}", " (rincian biaya sesuai {D})", ", dengan rincian per komponen sesuai {D}"]


def _rng(*keys):
    return random.Random(int(hashlib.sha1("|".join(map(str, keys)).encode()).hexdigest(), 16))


def sisip_rujukan(body, key):
    """Versi benar TOR sintetis: tambah satu kalimat atau klausa rujukan RAB (bervariasi, deterministik per key)."""
    r = _rng("sisip", key)
    d = r.choice(D_OPS)
    lines = body.split("\n")
    text_idx = [i for i, l in enumerate(lines) if l.strip() and not l.strip().startswith("|")]
    cost_idx = [i for i in text_idx if _COST_RP_RE.search(lines[i]) or _COST_WORD_RE.search(lines[i])]
    if cost_idx and r.random() < 0.45:                        # klausa di kalimat nominal
        i = cost_idx[0]
        l = lines[i]
        m = None
        for mm in re.finditer(r"(?:Rp\.?\s*[\d.,]+[^.;\n]*?|rupiah\)?)(,-)?\.?(?=\s|$)", l):
            m = mm
            break
        if m:
            end = l.find(".", m.end() - 1)
            colon = l.find(":", m.end())
            if end < 0 or (0 <= colon < end) or l.rstrip().endswith(":"):
                m = None                                      # kalimat berlanjut ke daftar/tabel -> pakai kalimat terpisah
        if m:
            klausa = r.choice(KLAUSA).format(D=d)
            lines[i] = l[:end].rstrip(" ,") + klausa + (l[end:] if l[end:end + 1] == "." else "." + l[end:])
            return "\n".join(lines)
    kal = r.choice(SISIP_KALIMAT).format(R=r.choice(R_OPS), r=r.choice(R_OPS).lower(), V=r.choice(V_OPS), D=d)
    if cost_idx:                                              # sesudah paragraf nominal
        i = cost_idx[0]
        lines[i] = lines[i].rstrip() + " " + kal
    elif text_idx:
        i = text_idx[-1]
        lines[i] = lines[i].rstrip() + " " + kal
    else:                                                     # hanya tabel
        lines.append("")
        lines.append(kal)
    return "\n".join(lines)


KLAUSA_RX = re.compile(r"(?:,\s*|\s+)(?:dengan\s+|yang\s+|dan\s+)?(?:\(\s*)?(?:rincian|sebagaimana|sesuai|yang\s+rinciannya|terinci|dirinci)"
                       r"[^.;\n]*$", re.I)


def hapus_rujukan(body):
    """Hapus rujukan RAB: klausa di akhir kalimat nominal dibuang; kalimat rujukan yang berdiri sendiri dibuang utuh."""
    spans = ref_spans(body)
    out = body
    for s0, s1, s in sorted(spans, reverse=True):
        seg = out[s0:s1]
        has_cost = bool(_COST_RP_RE.search(seg) or _COST_WORD_RE.search(seg) or MASKED_COST.search(seg))
        if has_cost:
            # potong dari awal klausa rujukan sampai akhir kalimat
            core = seg.rstrip()
            endp = core[-1] if core and core[-1] in ".;" else ""
            core = core[:-1] if endp else core
            m = None
            for mm in DOC_TERM.finditer(core):
                m = mm
            if not m:
                m = RINCI_LAMPIR.search(core)
            cut = None
            if m:
                head = core[:m.start()]
                km = list(re.finditer(r",\s*|\s+(?=(?:dengan|sebagaimana|sesuai|yang\s+rinciannya|serta)\b)|\s*\(", head))
                if km:
                    cut = km[-1].start()
            if cut is None:
                return None
            new = core[:cut].rstrip(" ,(") + (endp or ".")
            if re.search(r"\b(?:sebagaimana|sesuai|dengan)\s*$", new[:-1]):
                return None
            out = out[:s0] + new + out[s1:]
        else:
            out = out[:s0] + out[s1:]
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out if out and not has_ref(out) else None


def geser_nominal(n, key):
    """Nominal RAB yang berbeda dari n: kadang selisih kecil (satu digit tengah), kadang 5-30%."""
    r = _rng("geser", key)
    s = str(n)
    if len(s) >= 7 and r.random() < 0.5:
        for _ in range(10):
            pos = r.randint(1, len(s) - 4)
            d = r.choice([x for x in "0123456789" if x != s[pos]])
            m = int(s[:pos] + d + s[pos + 1:])
            if m != n and m > 0:
                return m
    f = r.choice([-1, 1]) * r.uniform(0.05, 0.30)
    m = int(round(n * (1 + f), -3))
    return m if m != n and m > 0 else n + 1_000_000


# ---------------------------------------------------------------- prompt
KRITERIA_LAMA = re.compile(r"- I\.Q Biaya yang Diperlukan:.*?(?=\nKetentuan:)", re.S)
KRITERIA_BARU = (   # versi 2 (LAMA: rujukan RAB wajib) — diganti KRITERIA_3 di bawah
    "- I.Q Biaya yang Diperlukan: LOGIS bila semua syarat terpenuhi: (1) bagian Biaya menyebut nilai TOTAL biaya/anggaran dalam rupiah (rincian per komponen tanpa nilai total belum memenuhi); "
    "(2) bagian Biaya menyatakan bahwa rincian biaya mengacu pada RAB terlampir (mis. 'RAB terlampir', 'Rencana/Rancangan Anggaran "
    "Biaya sebagaimana terlampir', 'rincian biaya sesuai RAB yang dilampirkan'); (3) bila Total Biaya RAB tersedia, nilai biaya di TOR "
    "sama dengan Total Biaya RAB. TIDAK LOGIS bila salah satu syarat tidak terpenuhi. Menyebut sumber dana (DIPA, PNBP, rupiah murni) "
    "atau komponen biaya tanpa rujukan RAB belum memenuhi syarat (2). Bila Total Biaya RAB \"tidak tersedia\", nilai syarat (1) dan (2) "
    "saja dan sebut di alasan bahwa RAB tidak tersedia untuk dibandingkan.\n"
    "- Data Pembanding RAB berasal dari ekstraksi RAB, bukan isi TOR: jangan dikutip sebagai bukti isi TOR; boleh disebut nilainya.")


def new_system(old):
    s, n = KRITERIA_LAMA.subn(KRITERIA_BARU, old)
    if n != 1:
        raise SystemExit("Kriteria I.Q lama tidak ditemukan di system prompt; periksa format.")
    s = s.replace("Istilah: RO = Rincian Output", "Istilah: RAB = Rencana Anggaran Biaya; RO = Rincian Output")
    return s


def split_user(user):
    head, rest = user.split("\nBagian: ", 1)
    sec, body = rest.split("\n", 1) if "\n" in rest else (rest, "")
    body = body.split("\n\n" + RAB_HEAD, 1)[0]
    return head + "\nBagian: " + sec + "\n", body


def make_user(prefix, body, rab):
    val = rp(rab) if rab else "tidak tersedia (RAB tidak dilampirkan)"
    return prefix + body.rstrip() + f"\n\n{RAB_HEAD}\nTotal Biaya RAB: {val}"


# ---------------------------------------------------------------- label dari syarat
HINT_KASAR = {"KOSONG": "isi bagian hanya penanda kosong, tidak ada nilai biaya maupun rujukan RAB",
              "SIMBOL": "isi bagian berupa karakter acak sehingga tidak terbaca sebagai uraian biaya",
              "TUKAR_UNSUR": "isi bagian membahas hal lain, bukan biaya yang diperlukan",
              "KOSONG_TABEL": "tabel tanpa isi, tidak ada nilai biaya"}


def nilai(body, rab, metode, trust_c1=False):
    """-> (label, hint). trust_c1: syarat (1) dianggap terpenuhi (label lama benar = nilai biaya ada)."""
    if metode in HINT_KASAR:
        return False, HINT_KASAR[metode]
    n = total_tor(body)
    ada_angka = parse_cost(body) is not None
    # syarat (1): harus ada nilai TOTAL. trust_c1 hanya dipakai bila tak satu pun angka terbaca (mis. nominal ditulis tak lazim).
    c1 = n is not None or bool(MASKED_COST.search(body)) or (trust_c1 and not ada_angka)
    c2 = has_ref(body)
    c3 = True
    if rab and n is not None and n != rab:
        c3 = False
    hints = []
    if not c1:
        hints.append("hanya menyebut rincian biaya per komponen tanpa nilai total" if ada_angka
                     else "tidak menyebut nilai biaya dalam rupiah")
    if not c2:
        hints.append("tidak ada pernyataan bahwa rincian biaya mengacu pada RAB terlampir")
    if not c3:
        hints.append(f"nilai biaya di bagian ini {rp(n)} berbeda dengan Total Biaya RAB {rp(rab)}")
    if not rab:
        hints.append("Total Biaya RAB tidak tersedia untuk dibandingkan") if hints else None
    ok = c1 and c2 and c3
    return ok, "; ".join(hints)


# ---------------------------------------------------------------- plan
def load(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def cmd_plan(a):
    inp, out = Path(a.inp), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    groups = collections.defaultdict(list)          # (split, tor_asal, prefix) -> [(idx, row, meta)]
    for s in SPLITS:
        for idx, (r, m) in enumerate(zip(load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl"))):
            if m["group"] != GROUP:
                continue
            prefix, body = split_user(r["prompt"][1]["content"])
            groups[(s, m["tor_asal"], prefix)].append({"split": s, "idx": idx, "row": r, "meta": m, "prefix": prefix, "body": body})
    sys_old = next(iter(groups.values()))[0]["row"]["prompt"][0]["content"]
    sys_new = new_system(sys_old)
    plan, stat, audit = [], collections.Counter(), []
    for gkey, items in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        s, tor, prefix = gkey
        asli = items[0]["meta"].get("sumber") == "asli"
        pos = [x for x in items if x["meta"]["labels"][CODE]]
        neg = [x for x in items if not x["meta"]["labels"][CODE]]
        base = pos[0] if pos else None
        n_ref = total_tor(base["body"]) if base else None
        r = _rng("grp", s, tor, prefix)
        rab = None if r.random() < P_NA else n_ref

        new_pos_body = None
        base_ref = has_ref(base["body"]) if base else False
        for x in pos:
            ref = has_ref(x["body"])
            audit.append({"split": s, "sumber": "asli" if asli else "sintetis", "tor": tor[:80], "ada_rujukan": int(ref),
                          "kalimat_rujukan": " || ".join(t.strip()[:160] for _, _, t in ref_spans(x["body"])),
                          "cuplikan_lampir_atau_rab": " || ".join(m.group(0).strip()[:160] for m in re.finditer(
                              r"[^.\n]{0,70}(?:lampir|\bRAB\b|anggaran biaya)[^.\n]{0,70}", x["body"], re.I))[:500]})
            if ref or asli:
                body, how = x["body"], ("ada_rujukan" if ref else "asli_tanpa_rujukan")
            else:
                body, how = sisip_rujukan(x["body"], f"{s}|{tor}|{prefix}"), "sintetis_disisipi"
            lab, hint = nilai(body, rab, "ASLI", trust_c1=True)
            if how == "sintetis_disisipi" and not lab:
                stat["PERINGATAN sisipan gagal terbaca"] += 1
            new_pos_body = body if new_pos_body is None else new_pos_body
            plan.append({**_rowinfo(x, sys_new, prefix, body, rab, lab, "ASLI" if lab else "TANPA_RUJUKAN_RAB", hint), "asal": how})
            stat[f"benar_lama -> {how} -> {'logis' if lab else 'tidak'}"] += 1
        used = set()
        for x in neg:
            met = x["meta"]["metode"][CODE]
            body, newm = x["body"], met
            # TOR asli tanpa rujukan: versi "benar"-nya sendiri sudah jadi contoh TANPA_RUJUKAN -> baris rusak dibiarkan.
            # Tiap jenis kerusakan baru paling banyak sekali per TOR (hindari prompt kembar).
            if met in COARSE and base is not None and not (asli and not base_ref):
                u = r.random()
                if u < P_TANPA:
                    if base_ref:
                        cand, m2 = hapus_rujukan(base["body"]), "HAPUS_RUJUKAN_RAB"
                    else:
                        cand, m2 = base["body"], "TANPA_RUJUKAN_RAB"     # teks sintetis aslinya (sebelum disisipi)
                    if cand and m2 not in used:
                        body, newm = cand, m2
                elif u < P_TANPA + P_BEDA and rab and total_tor(new_pos_body) == rab and "NOMINAL_BEDA_RAB" not in used:
                    body, newm = new_pos_body, "NOMINAL_BEDA_RAB"
            used.add(newm)
            rab_x = geser_nominal(rab, f"{s}|{tor}|{prefix}|{x['idx']}") if newm == "NOMINAL_BEDA_RAB" else rab
            lab, hint = nilai(body, rab_x, newm, trust_c1=newm in ("TANPA_RUJUKAN_RAB", "HAPUS_RUJUKAN_RAB", "NOMINAL_BEDA_RAB"))
            if lab:                                   # baris rusak yang ternyata memenuhi semua syarat -> buang (jarang)
                stat[f"rusak_lama {met} -> memenuhi syarat, DIBUANG"] += 1
                continue
            plan.append({**_rowinfo(x, sys_new, prefix, body, rab_x, False, newm, hint), "asal": f"rusak:{met}"})
            stat[f"rusak_lama {met} -> {newm}"] += 1
    with open(out / "rows_iq.jsonl", "w", encoding="utf-8") as f:
        for p in plan:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    with open(out / "alasan_requests_iq.jsonl", "w", encoding="utf-8") as f:
        for p in plan:
            f.write(json.dumps({"key": p["key"], "system": p["system"], "user": p["user"], "labels": {CODE: p["label"]},
                                "metode": {CODE: p["metode"]}, "hints": {CODE: p["hint"]} if p["hint"] else {}},
                               ensure_ascii=False) + "\n")
    with open(out / "audit_rujukan.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(audit[0]))
        w.writeheader()
        w.writerows(audit)
    lab = collections.Counter((p["split"], p["label"]) for p in plan)
    met = collections.Counter((p["split"], p["metode"]) for p in plan)
    lines = [f"Baris I.Q: {len(plan)} (sebelumnya {sum(len(v) for v in groups.values())})", "",
             "Asal -> hasil:"] + [f"  {k}: {v}" for k, v in sorted(stat.items())] + ["", "Label per split (logis/tidak):"]
    for s in SPLITS:
        t, f_ = lab[(s, True)], lab[(s, False)]
        lines.append(f"  {s:5s}: {t}/{f_}  ({t / max(1, t + f_):.0%} logis)")
    lines += ["", "Metode per split:"] + [f"  {s} {m}: {v}" for (s, m), v in sorted(met.items())]
    lines += ["", f"Total Biaya RAB 'tidak tersedia': {sum(1 for p in plan if not p['rab'])}",
              f"Perkiraan request alasan: {len(plan)}"]
    (out / "laporan.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nCek manual audit_rujukan.csv: baris ada_rujukan=0 yang kolom cuplikannya terlihat merujuk RAB -> pola perlu ditambah.")


def _rowinfo(x, sys_new, prefix, body, rab, label, metode, hint):
    key = f"iq|{x['split']}|{x['idx']}"
    return {"key": key, "split": x["split"], "idx": x["idx"], "system": sys_new, "user": make_user(prefix, body, rab),
            "rab": rab, "label": label, "metode": metode, "hint": hint, "meta": x["meta"]}


# ---------------------------------------------------------------- assemble
def cmd_assemble(a):
    inp, out = Path(a.inp), Path(a.out)
    plan = load(Path(a.plan) / "rows_iq.jsonl")
    al = {}
    for l in open(a.alasan, encoding="utf-8"):
        try:
            o = json.loads(l)
        except json.JSONDecodeError:
            continue
        if o.get("ok"):
            al[o["key"]] = o["items"]
    missing = [p for p in plan if p["key"] not in al]
    if missing and not a.allow_missing:
        raise SystemExit(f"{len(missing)} baris I.Q belum punya alasan. Jalankan ulang gen_alasan_kelompok.py atau pakai --allow_missing.")
    by = collections.defaultdict(list)
    for p in plan:
        by[(p["split"], p["idx"])].append(p)
    # versi dokumen yang kini punya baris tidak logis -> REVISI
    revisi, baru_revisi = set(), set()
    for p in plan:
        if not p["label"] and p["key"] in al:
            for d in p["meta"].get("docs") or [{"doc_id": p["meta"]["doc_id"], "doc_status": p["meta"]["doc_status"]}]:
                revisi.add(d["doc_id"])
                if d.get("doc_status") == "LOLOS":
                    baru_revisi.add(d["doc_id"])
    # val/test: versi dokumen yang kehilangan baris I.Q (alasan belum ada) dibuang utuh, agar evaluasi tingkat dokumen tetap benar
    drop_docs = set()
    for p in missing:
        if p["split"] != "train":
            for d in p["meta"].get("docs") or [{"doc_id": p["meta"]["doc_id"]}]:
                drop_docs.add(d["doc_id"])
    out.mkdir(parents=True, exist_ok=True)
    stat = collections.Counter()
    for s in SPLITS:
        rows, metas = load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl")
        with open(out / f"{s}.jsonl", "w", encoding="utf-8") as fr, open(out / f"{s}_meta.jsonl", "w", encoding="utf-8") as fm:
            for idx, (r, m) in enumerate(zip(rows, metas)):
                if m["group"] == GROUP:
                    for p in by.get((s, idx), []):
                        if p["key"] not in al:
                            stat[f"{s} dibuang (tanpa alasan)"] += 1
                            continue
                        row = {"prompt": [{"role": "system", "content": p["system"]}, {"role": "user", "content": p["user"]}],
                               "completion": [{"role": "assistant", "content": json.dumps({CODE: al[p["key"]][CODE]}, ensure_ascii=False)}]}
                        mm = dict(p["meta"], labels={CODE: p["label"]}, metode={CODE: p["metode"]}, rab_pembanding=p["rab"],
                                  asal_iq=p["asal"])
                        _revisi(mm, revisi)
                        if not _keep(mm, drop_docs):
                            stat[f"{s} dibuang (versi dokumen tidak lengkap)"] += 1
                            continue
                        fr.write(json.dumps(row, ensure_ascii=False) + "\n")
                        fm.write(json.dumps(mm, ensure_ascii=False) + "\n")
                        stat[f"{s} I.Q"] += 1
                    continue
                _revisi(m, revisi)
                if not _keep(m, drop_docs):
                    stat[f"{s} dibuang (versi dokumen tidak lengkap)"] += 1
                    continue
                fr.write(json.dumps(r, ensure_ascii=False) + "\n")
                fm.write(json.dumps(m, ensure_ascii=False) + "\n")
                stat[f"{s} lain"] += 1
    # cek: prompt kembar
    seen = collections.defaultdict(set)
    for s in SPLITS:
        for r in load(out / f"{s}.jsonl"):
            seen[json.dumps(r["prompt"], ensure_ascii=False)].add(s)
    dup_x = sum(len(v) > 1 for v in seen.values())
    for k, v in sorted(stat.items()):
        print(f"  {k}: {v}")
    print(f"Versi dokumen LOLOS yang berubah menjadi REVISI karena I.Q: {len(baru_revisi)}")
    print(f"Prompt sama di dua split: {dup_x} (harus 0)")
    sp = json.load(open(a.sysprompts, encoding="utf-8")) if a.sysprompts and Path(a.sysprompts).exists() else None
    if sp is not None:
        sp[GROUP] = plan[0]["system"]
        json.dump(sp, open(out / "sysprompts_kelompok.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("sysprompts_kelompok.json (I.Q baru) ditulis ke", out)
    print("Selesai ->", out)


def _keep(m, drop_docs):
    """Buang versi dokumen yang tidak lengkap dari daftar docs; baris dibuang bila tidak tersisa versi dokumen."""
    if not drop_docs or not m.get("docs"):
        return m.get("doc_id") not in drop_docs
    m["docs"] = [d for d in m["docs"] if d["doc_id"] not in drop_docs]
    if not m["docs"]:
        return False
    if m.get("doc_id") in drop_docs:
        m["doc_id"], m["doc_status"] = m["docs"][0]["doc_id"], m["docs"][0]["doc_status"]
    return True


def _revisi(m, revisi):
    if m.get("doc_id") in revisi:
        m["doc_status"] = "REVISI"
    for d in m.get("docs") or []:
        if d["doc_id"] in revisi:
            d["doc_status"] = "REVISI"


# ---------------------------------------------------------------- perbaikan pasca-koreksi (total biaya & typo)
TYPO_FIX = [(r"\bterstersedia\b", "tersedia"), (r"\bbbbagian\b", "bagian"), (r"\bbbagian\b", "bagian"), (r"\bBbagian\b", "Bagian"),
            (r"\bbbahwa\b", "bahwa"), (r"\bbbertajuk\b", "bertajuk"), (r"\bttujuh\b", "tujuh"), (r"\beksesutif\b", "eksekutif"),
            (r"\bsehhowever\b", "namun"), (r"\bberserta\b", "beserta"), (r"\bvolumen\b", "volume"), (r"\bPerlengkapi\b", "Lengkapi"),
            (r"\bperlengkapi\b", "lengkapi"), (r"di bawah heading\b", "di bawah judul"), (r"\bheading\b", "judul"),
            (r"sebagai placeholder\b", "sebagai isian sementara"), (r"\bplaceholder\b", "isian sementara"),
            (r"penanda masking\b", "penanda penyamaran data")]


def fix_typo(text):
    n = 0
    for a, b in TYPO_FIX:
        text, k = re.subn(a, b, text)
        n += k
    return text, n


def cmd_perbaiki(a):
    """Hitung ulang semua baris I.Q dengan aturan terbaru (total biaya, rujukan RAB, kecocokan dengan RAB).
    Baris yang angka RAB-nya, labelnya, atau syarat yang gagal berubah -> alasan dibuat ulang."""
    inp, out = Path(a.inp), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    groups = collections.defaultdict(list)
    typo_rows = 0
    for s in SPLITS:
        for idx, (r, m) in enumerate(zip(load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl"))):
            if fix_typo(r["completion"][0]["content"])[1]:
                typo_rows += 1
            if m["group"] != GROUP:
                continue
            prefix, body = split_user(r["prompt"][1]["content"])
            groups[(s, m["tor_asal"], prefix)].append({"split": s, "idx": idx, "row": r, "meta": m, "prefix": prefix, "body": body})
    sys_new = None
    fixes, stat = [], collections.Counter()
    for (s, tor, prefix), items in sorted(groups.items(), key=lambda kv: kv[0]):
        base = next((x for x in items if x["meta"].get("asal_iq") in ("ada_rujukan", "sintetis_disisipi", "asli_tanpa_rujukan")), None)
        n_new = total_tor(base["body"]) if base else None
        final = {}                                             # label & RAB akhir versi benar (base)
        for x in items:
            m = x["meta"]
            if x is base:
                final = {"lab": m["labels"][CODE], "rab": m.get("rab_pembanding")}
            sys_new = sys_new or upgrade_system(x["row"]["prompt"][0]["content"])
            met, rab_old, lab_old = m["metode"][CODE], m.get("rab_pembanding"), m["labels"][CODE]
            if met == "NOMINAL_BEDA_RAB":
                if n_new is None:
                    fixes.append({"split": s, "idx": x["idx"], "drop": True, "meta": m})
                    stat["NOMINAL_BEDA_RAB dibuang (total TOR tidak ada/ambigu)"] += 1
                    continue
                rab = rab_old if (rab_old and rab_old != n_new and parse_cost(base["body"]) == n_new) else \
                    geser_nominal(n_new, f"{s}|{tor}|{prefix}|{x['idx']}")
            else:
                rab = None if (rab_old is None or n_new is None) else n_new
            trust = met in ("ASLI", "TANPA_RUJUKAN_RAB", "HAPUS_RUJUKAN_RAB", "NOMINAL_BEDA_RAB")
            lab, hint = nilai(x["body"], rab, met, trust_c1=trust)
            _lo, hint_old = nilai(x["body"], rab_old, met, trust_c1=trust) if met not in HINT_KASAR else (None, hint)
            if not lab_old and lab:                            # baris rusak yang ternyata memenuhi semua syarat -> buang
                fixes.append({"split": s, "idx": x["idx"], "drop": True, "meta": m})
                stat["rusak jadi memenuhi syarat, dibuang"] += 1
                continue
            berubah_syarat = ("tanpa nilai total" in hint) and ("tanpa nilai total" not in (hint_old or "") or lab_old)
            if x is base:
                final = {"lab": lab, "rab": rab}
            if lab == lab_old and rab == rab_old and not berubah_syarat:
                continue
            new_met = met
            if met == "ASLI" and not lab:
                new_met = ("TANPA_TOTAL_BIAYA" if "tanpa nilai total" in hint else
                           "TANPA_RUJUKAN_RAB" if not has_ref(x["body"]) else "NOMINAL_BEDA_RAB")
            user = make_user(prefix, x["body"], rab)
            key = f"iqfix|{s}|{x['idx']}|" + hashlib.sha1((user + str(lab) + hint).encode()).hexdigest()[:10]
            fixes.append({"split": s, "idx": x["idx"], "drop": False, "key": key, "user": user, "rab": rab, "label": lab,
                          "metode": new_met, "hint": hint, "meta": m, "label_lama": lab_old})
            stat[f"{'asli' if m.get('sumber') == 'asli' else 'sintetis'}: label {lab_old} -> {lab}"
                 + (" (tanpa total)" if "tanpa nilai total" in hint else "")] += 1
        # ---- tambahan: RAB = salah satu KOMPONEN (tidak logis) + pasangan RAB = total (logis) bila belum ada
        if getattr(a, "komponen", True) and base is not None and n_new and final.get("lab"):
            comps = sorted({v for _p, v, _c, _a in _cost_cands(base["body"]) if 1_000_000 <= v < n_new})
            neg_meta = next((x["meta"] for x in items if not x["meta"]["labels"][CODE]), None)
            if comps and (neg_meta is not None or s == "train"):
                c = _rng("komp", s, tor, prefix).choice(comps)
                lab, _h = nilai(base["body"], c, "NOMINAL_KOMPONEN_RAB", trust_c1=True)
                if not lab:
                    hint = (f"nilai total di bagian ini {rp(n_new)} berbeda dengan Total Biaya RAB {rp(c)}; "
                            f"{rp(c)} hanya salah satu rincian komponen di bagian ini, bukan nilai totalnya")
                    mm = dict(neg_meta) if neg_meta else dict(base["meta"], doc_id=f"{s}-komp-{base['idx']}", doc_status="REVISI",
                                                                  docs=[{"doc_id": f"{s}-komp-{base['idx']}", "doc_status": "REVISI"}])
                    user = make_user(prefix, base["body"], c)
                    fixes.append({"split": s, "idx": base["idx"], "add": True, "drop": False,
                                  "key": "iqadd|" + hashlib.sha1((user + "False").encode()).hexdigest()[:12],
                                  "user": user, "rab": c, "label": False, "metode": "NOMINAL_KOMPONEN_RAB", "hint": hint,
                                  "meta": dict(mm, asal_iq="tambah_komponen")})
                    stat["TAMBAH: RAB = komponen (tidak logis)"] += 1
                    if final.get("rab") is None:                   # pasangan minimal: teks sama, RAB = total -> logis
                        user = make_user(prefix, base["body"], n_new)
                        fixes.append({"split": s, "idx": base["idx"], "add": True, "drop": False,
                                      "key": "iqadd|" + hashlib.sha1((user + "True").encode()).hexdigest()[:12],
                                      "user": user, "rab": n_new, "label": True, "metode": "ASLI", "hint": "",
                                      "meta": dict(base["meta"], asal_iq="tambah_total")})
                        stat["TAMBAH: RAB = total (logis, pasangan)"] += 1
    for p in fixes:
        p["system"] = sys_new
    with open(out / "rows_fix.jsonl", "w", encoding="utf-8") as f:
        f.write(json.dumps({"_system_iq": sys_new}, ensure_ascii=False) + "\n")
        for p in fixes:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    with open(out / "alasan_requests_fix.jsonl", "w", encoding="utf-8") as f:
        for p in fixes:
            if not p["drop"]:
                f.write(json.dumps({"key": p["key"], "system": p["system"], "user": p["user"], "labels": {CODE: p["label"]},
                                    "metode": {CODE: p["metode"]}, "hints": {CODE: p["hint"]} if p["hint"] else {}},
                                   ensure_ascii=False) + "\n")
    for k, v in sorted(stat.items()):
        print(f"  {k}: {v}")
    print(f"Baris I.Q yang alasannya dibuat ulang: {sum(1 for p in fixes if not p['drop'])}")
    print(f"Baris (semua kelompok) dengan typo yang akan diperbaiki otomatis: {typo_rows}")
    print("System prompt I.Q diperbarui di SEMUA baris I.Q saat 'terapkan' (syarat (1) = nilai TOTAL).")


def upgrade_system(sys_text):
    if NEW1 in sys_text:
        return sys_text
    if OLD1 not in sys_text:
        raise SystemExit("Kriteria I.Q di system prompt tidak dikenali; periksa format.")
    return sys_text.replace(OLD1, NEW1)


def cmd_terapkan(a):
    inp, out = Path(a.inp), Path(a.out)
    allp = load(Path(a.plan) / "rows_fix.jsonl")
    sys_iq = allp[0].get("_system_iq")
    fixes = {(p["split"], p["idx"]): p for p in allp[1:] if not p.get("add")}
    adds = collections.defaultdict(list)
    for p in allp[1:]:
        if p.get("add"):
            adds[(p["split"], p["idx"])].append(p)
    al = {}
    for l in open(a.alasan, encoding="utf-8"):
        try:
            o = json.loads(l)
        except json.JSONDecodeError:
            continue
        if o.get("ok"):
            al[o["key"]] = o["items"]
    drop_docs, stat, revisi = set(), collections.Counter(), set()
    for p in fixes.values():
        if not p["drop"] and p["key"] in al and not p["label"]:
            for d in p["meta"].get("docs") or [{"doc_id": p["meta"]["doc_id"]}]:
                revisi.add(d["doc_id"])
        if p["drop"] or p["key"] not in al:
            if p["split"] != "train":
                for d in p["meta"].get("docs") or [{"doc_id": p["meta"]["doc_id"]}]:
                    drop_docs.add(d["doc_id"])
    out.mkdir(parents=True, exist_ok=True)
    for s in SPLITS:
        rows, metas = load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl")
        with open(out / f"{s}.jsonl", "w", encoding="utf-8") as fr, open(out / f"{s}_meta.jsonl", "w", encoding="utf-8") as fm:
            for idx, (r, m) in enumerate(zip(rows, metas)):
                p = fixes.get((s, idx))
                if p is not None:
                    if p["drop"] or p["key"] not in al:
                        stat[f"{s} dibuang"] += 1
                        continue
                    r = {"prompt": [{"role": "system", "content": p["system"]}, {"role": "user", "content": p["user"]}],
                         "completion": [{"role": "assistant", "content": json.dumps({CODE: al[p["key"]][CODE]}, ensure_ascii=False)}]}
                    m = dict(m, labels={CODE: p["label"]}, metode={CODE: p["metode"]}, rab_pembanding=p["rab"])
                    stat[f"{s} I.Q diperbarui"] += 1
                elif m["group"] == GROUP and sys_iq:
                    r = dict(r, prompt=[{"role": "system", "content": sys_iq}, r["prompt"][1]])
                _revisi(m, revisi)
                if not _keep(m, drop_docs):
                    stat[f"{s} dibuang (versi dokumen tidak lengkap)"] += 1
                    continue
                c, k = fix_typo(r["completion"][0]["content"])
                if k:
                    r = dict(r, completion=[{"role": "assistant", "content": c}])
                    stat[f"{s} typo diperbaiki"] += 1
                fr.write(json.dumps(r, ensure_ascii=False) + "\n")
                fm.write(json.dumps(m, ensure_ascii=False) + "\n")
                for q in adds.get((s, idx), []):
                    if q["key"] not in al:
                        stat[f"{s} tambahan tanpa alasan (dilewati)"] += 1
                        continue
                    mq = dict(q["meta"], labels={CODE: q["label"]}, metode={CODE: q["metode"]}, rab_pembanding=q["rab"])
                    if not _keep(mq, drop_docs):
                        continue
                    rq = {"prompt": [{"role": "system", "content": sys_iq or r["prompt"][0]["content"]}, {"role": "user", "content": q["user"]}],
                          "completion": [{"role": "assistant", "content": fix_typo(json.dumps({CODE: al[q["key"]][CODE]}, ensure_ascii=False))[0]}]}
                    fr.write(json.dumps(rq, ensure_ascii=False) + "\n")
                    fm.write(json.dumps(mq, ensure_ascii=False) + "\n")
                    stat[f"{s} baris tambahan {q['metode']}"] += 1
    for k, v in sorted(stat.items()):
        print(f"  {k}: {v}")
    if sys_iq:
        sp_path = Path(a.sysprompts)
        if sp_path.exists():
            sp = json.load(open(sp_path, encoding="utf-8"))
            sp[GROUP] = sys_iq
            json.dump(sp, open(out / "sysprompts_kelompok.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # cek akhir
    seen, bad_doc = collections.defaultdict(set), 0
    for s in SPLITS:
        docs = collections.defaultdict(list)
        for r, m in zip(load(out / f"{s}.jsonl"), load(out / f"{s}_meta.jsonl")):
            seen[json.dumps(r["prompt"], ensure_ascii=False)].add(s)
            for d in m.get("docs") or []:
                docs[d["doc_id"]].append((d["doc_status"], all(m["labels"].values())))
        bad_doc += sum(1 for v in docs.values() if (v[0][0] == "LOLOS") != all(x[1] for x in v))
    print(f"Prompt sama di dua split: {sum(len(v) > 1 for v in seen.values())} (harus 0) | versi dokumen tidak konsisten: {bad_doc} (harus 0)")
    print("Selesai ->", out)


# ================================================================ KRITERIA 3 (2026-11-25)
# Syarat I.Q baru: (1) ada TOTAL biaya di TOR, (2) ada Total Biaya RAB, (3) keduanya sama. Rujukan "RAB terlampir" TIDAK wajib.
KRITERIA_3 = (
    "- I.Q Biaya yang Diperlukan: LOGIS bila semua syarat terpenuhi: (1) bagian Biaya menyebut nilai TOTAL biaya/anggaran dalam rupiah "
    "(rincian per komponen tanpa nilai total belum memenuhi); (2) Total Biaya RAB tersedia pada Data Pembanding RAB; (3) nilai total "
    "biaya di TOR sama dengan Total Biaya RAB. TIDAK LOGIS bila salah satu syarat tidak terpenuhi, termasuk bila Total Biaya RAB "
    "\"tidak tersedia\". Pernyataan 'RAB terlampir' atau rujukan lain ke RAB tidak wajib dan tidak memengaruhi penilaian.\n"
    "- Data Pembanding RAB berasal dari ekstraksi RAB, bukan isi TOR: jangan dikutip sebagai bukti isi TOR; boleh disebut nilainya.")


def system_3(old):
    s, n = KRITERIA_LAMA.subn(lambda _m: KRITERIA_3, old)
    if n != 1:
        raise SystemExit("Kriteria I.Q tidak ditemukan di system prompt; periksa format.")
    if "Istilah: RAB = " not in s:
        s = s.replace("Istilah: RO = Rincian Output", "Istilah: RAB = Rencana Anggaran Biaya; RO = Rincian Output")
    return s


def nilai_3(body, rab, metode, trust_c1=False):
    """-> (label, hint) menurut KRITERIA_3."""
    if metode in HINT_KASAR:
        return False, HINT_KASAR[metode].replace(" maupun rujukan RAB", "")
    n = total_tor(body)
    ada_angka = parse_cost(body) is not None
    c1 = n is not None or bool(MASKED_COST.search(body)) or (trust_c1 and not ada_angka)
    c2 = bool(rab)
    c3 = not (c2 and n is not None and n != rab)
    hints = []
    if not c1:
        hints.append("hanya menyebut rincian biaya per komponen tanpa nilai total" if ada_angka
                     else "tidak menyebut nilai biaya dalam rupiah")
    if not c2:
        hints.append("Total Biaya RAB tidak tersedia (RAB tidak dilampirkan) sehingga total biaya TOR tidak dapat dicocokkan dengan RAB")
    if not c3:
        hints.append(f"nilai total biaya di bagian ini {rp(n)} berbeda dengan Total Biaya RAB {rp(rab)}")
    return c1 and c2 and c3, "; ".join(hints)


METODE_3 = {"TANPA_RUJUKAN_RAB": "TANPA_RUJUKAN_LOGIS", "HAPUS_RUJUKAN_RAB": "TANPA_RUJUKAN_LOGIS"}


def cmd_kriteria3(a):
    """Semua baris I.Q dinilai ulang dengan KRITERIA_3 dan alasannya dibuat ulang (system prompt baru di semua baris I.Q)."""
    inp, out = Path(a.inp), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sys_new, fixes, stat = None, [], collections.Counter()
    for s in SPLITS:
        for idx, (r, m) in enumerate(zip(load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl"))):
            if m["group"] != GROUP:
                continue
            sys_new = sys_new or system_3(r["prompt"][0]["content"])
            prefix, body = split_user(r["prompt"][1]["content"])
            met, rab, lab_old = m["metode"][CODE], m.get("rab_pembanding"), m["labels"][CODE]
            trust = met in ("ASLI", "TANPA_RUJUKAN_RAB", "HAPUS_RUJUKAN_RAB", "NOMINAL_BEDA_RAB", "NOMINAL_KOMPONEN_RAB")
            lab, hint = nilai_3(body, rab, met, trust_c1=trust)
            new_met = METODE_3.get(met, met) if lab else met
            if not lab and met in ("ASLI", "TANPA_RUJUKAN_RAB", "HAPUS_RUJUKAN_RAB"):
                new_met = ("RAB_TIDAK_ADA" if not rab and "tanpa nilai total" not in hint and "tidak menyebut nilai" not in hint
                           else "TANPA_TOTAL_BIAYA" if "tanpa nilai total" in hint else met)
            if met == "NOMINAL_KOMPONEN_RAB" and lab:            # komponen = total? (seharusnya tidak terjadi)
                stat["PERINGATAN komponen jadi logis"] += 1
            user = make_user(prefix, body, rab)
            key = f"iq3|{s}|{idx}|" + hashlib.sha1((user + str(lab) + hint).encode()).hexdigest()[:10]
            fixes.append({"split": s, "idx": idx, "drop": False, "key": key, "user": user, "rab": rab, "label": lab,
                          "metode": new_met, "hint": hint, "meta": m, "label_lama": lab_old})
            stat[f"{s}: {lab_old} -> {lab}"] += 1
            stat[f"{s} metode akhir {new_met} = {lab}"] += 1
    with open(out / "rows_fix.jsonl", "w", encoding="utf-8") as f:
        f.write(json.dumps({"_system_iq": sys_new}, ensure_ascii=False) + "\n")
        for p in fixes:
            p["system"] = sys_new
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    with open(out / "alasan_requests_3.jsonl", "w", encoding="utf-8") as f:
        for p in fixes:
            f.write(json.dumps({"key": p["key"], "system": p["system"], "user": p["user"], "labels": {CODE: p["label"]},
                                "metode": {CODE: p["metode"]}, "hints": {CODE: p["hint"]} if p["hint"] else {}},
                               ensure_ascii=False) + "\n")
    rep = [f"  {k}: {v}" for k, v in sorted(stat.items())]
    rep.append(f"Baris I.Q yang alasannya dibuat ulang: {len(fixes)}")
    print("\n".join(rep)); open(out / "laporan.txt", "w", encoding="utf-8").write("\n".join(rep) + "\n")


def cmd_terapkan3(a):
    """Pasang alasan baru + system prompt baru, lalu HITUNG ULANG status dokumen (LOLOS bila semua butir di versi dokumen logis)."""
    inp, out = Path(a.inp), Path(a.out)
    allp = load(Path(a.plan) / "rows_fix.jsonl")
    sys_iq = allp[0]["_system_iq"]
    fixes = {(p["split"], p["idx"]): p for p in allp[1:]}
    al = {}
    for l in open(a.alasan, encoding="utf-8"):
        try:
            o = json.loads(l)
        except json.JSONDecodeError:
            continue
        if o.get("ok") and o["key"] in {p["key"] for p in fixes.values()}:
            al[o["key"]] = o["items"]
    miss = [p for p in fixes.values() if p["key"] not in al]
    if miss and not a.allow_missing:
        raise SystemExit(f"{len(miss)} baris I.Q belum punya alasan. Jalankan ulang gen_alasan (retry) atau pakai --allow_missing.")
    stat = collections.Counter()
    data = {}
    drop_docs = {d["doc_id"] for p in miss if p["split"] != "train" for d in (p["meta"].get("docs") or [{"doc_id": p["meta"]["doc_id"]}])}
    for s in SPLITS:
        rows = []
        for idx, (r, m) in enumerate(zip(load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl"))):
            p = fixes.get((s, idx))
            if p is not None:
                if p["key"] not in al:
                    stat[f"{s} I.Q tanpa alasan dibuang"] += 1
                    continue
                c, _k = fix_typo(json.dumps({CODE: al[p["key"]][CODE]}, ensure_ascii=False))
                r = {"prompt": [{"role": "system", "content": sys_iq}, {"role": "user", "content": p["user"]}],
                     "completion": [{"role": "assistant", "content": c}]}
                m = dict(m, labels={CODE: p["label"]}, metode={CODE: p["metode"]}, rab_pembanding=p["rab"])
                stat[f"{s} I.Q diperbarui"] += 1
            if not _keep(m, drop_docs):
                stat[f"{s} dibuang (versi dokumen tidak lengkap)"] += 1
                continue
            rows.append((r, m))
        # status dokumen dihitung ulang dari label semua baris versi dokumen tsb
        ok = collections.defaultdict(lambda: True)
        for r, m in rows:
            for d in m.get("docs") or [{"doc_id": m["doc_id"]}]:
                ok[d["doc_id"]] &= all(m["labels"].values())
        for r, m in rows:
            for d in m.get("docs") or []:
                st = "LOLOS" if ok[d["doc_id"]] else "REVISI"
                if d["doc_status"] != st:
                    stat[f"{s} status dokumen {d['doc_status']} -> {st}"] += 1
                d["doc_status"] = st
            m["doc_status"] = "LOLOS" if ok[m["doc_id"]] else "REVISI"
        data[s] = rows
    out.mkdir(parents=True, exist_ok=True)
    for s, rows in data.items():
        with open(out / f"{s}.jsonl", "w", encoding="utf-8") as fr, open(out / f"{s}_meta.jsonl", "w", encoding="utf-8") as fm:
            for r, m in rows:
                fr.write(json.dumps(r, ensure_ascii=False) + "\n")
                fm.write(json.dumps(m, ensure_ascii=False) + "\n")
    sp_path = Path(a.sysprompts)
    if sp_path.exists():
        sp = json.load(open(sp_path, encoding="utf-8")); sp[GROUP] = sys_iq
        json.dump(sp, open(out / "sysprompts_kelompok.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # ---- cek akhir
    seen = collections.defaultdict(set)
    lab = collections.Counter()
    salah_kutip = 0
    for s, rows in data.items():
        for r, m in rows:
            seen[json.dumps(r["prompt"], ensure_ascii=False)].add(s)
            if m["group"] == GROUP:
                lab[(s, m["labels"][CODE])] += 1
                a_ = json.loads(r["completion"][0]["content"])[CODE]
                if a_["logis"] != m["labels"][CODE]:
                    salah_kutip += 1
    for k, v in sorted(stat.items()):
        print(f"  {k}: {v}")
    for s in SPLITS:
        print(f"  {s}: baris {len(data[s])} | I.Q logis {lab[(s, True)]} / tidak {lab[(s, False)]}")
    print(f"Prompt sama di dua split: {sum(len(v) > 1 for v in seen.values())} (harus 0) | "
          f"label jawaban != label meta: {salah_kutip} (harus 0)")
    print("Selesai ->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--inp", required=True)
    p.add_argument("--out", required=True)
    q = sub.add_parser("assemble")
    q.add_argument("--inp", required=True)
    q.add_argument("--plan", required=True)
    q.add_argument("--alasan", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--sysprompts", default="sysprompts_kelompok.json")
    q.add_argument("--allow_missing", action="store_true")
    r = sub.add_parser("perbaiki")
    r.add_argument("--inp", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--tanpa_komponen", dest="komponen", action="store_false",
                   help="jangan tambah contoh 'RAB = salah satu komponen' (default: ditambah)")
    t = sub.add_parser("terapkan")
    t.add_argument("--inp", required=True)
    t.add_argument("--plan", required=True)
    t.add_argument("--alasan", required=True)
    t.add_argument("--out", required=True)
    t.add_argument("--sysprompts", default="sysprompts_kelompok.json")
    k3 = sub.add_parser("kriteria3", help="I.Q: total TOR + total RAB + sama; rujukan RAB tidak wajib")
    k3.add_argument("--inp", required=True)
    k3.add_argument("--out", required=True)
    t3 = sub.add_parser("terapkan3")
    t3.add_argument("--inp", required=True)
    t3.add_argument("--plan", required=True)
    t3.add_argument("--alasan", required=True)
    t3.add_argument("--out", required=True)
    t3.add_argument("--sysprompts", default="sysprompts_kelompok.json")
    t3.add_argument("--allow_missing", action="store_true")
    a = ap.parse_args()
    {"plan": cmd_plan, "assemble": cmd_assemble, "perbaiki": cmd_perbaiki, "terapkan": cmd_terapkan,
     "kriteria3": cmd_kriteria3, "terapkan3": cmd_terapkan3}[a.cmd](a)


if __name__ == "__main__":
    main()