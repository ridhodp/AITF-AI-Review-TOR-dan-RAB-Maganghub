#!/usr/bin/env python3
"""Build `sft-<ro>.zip`: a stand-in for the retrieval team's `sft.zip` for one TOR+RAB pair.

`sft.zip` (retrieval team) covers TOR 059.GK.7657.CAA.001, which has no RAB in our data.
This bundle covers a pair that has both TOR and RAB, in the same JSON shape, plus RAB:

  tor_s1_substansi.json   TOR top-k for GEN-II.* and GEN-IV.A.1 (BM25 over TOR sections)
  tor_s2_kategori.json    TOR top-k for KAT-K1..K4 (same queries as sft.zip)
  rab_s1_substansi.json   RAB top-k (one chunk per account block) for GEN-IV.*
  acuan_s1_rab.json       BAS / SBM snippets for GEN-IV.B.1 / GEN-IV.C.1 (looked up by account code / item)
  rab_items.json          parsed RAB lines
  rab_rules.json          deterministic checks (arithmetic, BAS, SBM). The LLM reads these; it never recomputes them.

Reference files for II.* and S2 (Kepmen v3) are not duplicated: they do not depend on the TOR,
so the notebook reuses them from `sft.zip`.

Demo-only. Production gets these from the Top-K API and the app's table checks.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import zipfile
from collections import Counter
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "01-source-data"
RO = "059.WA.4485.AEC.001"
TOR_PDF = SRC / "tor/masked/1 Oktober 2025/059.WA.4485.AEC.001 TOR_Kerjasama_ok.pdf"
RAB_PDF = SRC / "rab/masked/059.WA.4485.AEC.001 RAB Kerjasama PI 2026.pdf"
SBM_PDF = SRC / "reference/04. Tabel SBM dan Bagan Akun standar/SBM 2026 - PMK 032 2025.pdf"
BAS_PDF = SRC / "reference/04. Tabel SBM dan Bagan Akun standar/KODE AKUN STANDAR KEP DIRJEN PERBENDAHARAAN 331.pdf"

IV_QUERIES = {
    "GEN-IV.A.1": "Apakah RAB sudah menjelaskan kebutuhan anggaran dari TOR, berupa rincian biaya komponen "
                  "yang menggambarkan kegiatan dalam TOR?",
    "GEN-IV.B.1": "Apakah penulisan kodefikasi dan klasifikasi belanja (kode akun) pada RAB sudah sesuai "
                  "Bagan Akun Standar (BAS)?",
    "GEN-IV.C.1": "Apakah harga satuan pada RAB tidak melebihi Standar Biaya Masukan (SBM) tahun anggaran berjalan?",
}
CITY_PROVINCE = {"bandung": "JAWA BARAT", "cikarang": "JAWA BARAT", "bekasi": "JAWA BARAT", "bogor": "JAWA BARAT",
                 "surabaya": "JAWA TIMUR", "yogyakarta": "D.I. YOGYAKARTA", "bali": "B A L I", "serpong": "B A N T E N"}
SATKER_PROVINCE = "D.K.I. JAKARTA"  # RAB ditandatangani di Jakarta


def num(s: str) -> int:
    return int(s.replace(".", "").split(",")[0])


def pages(path: Path) -> list[str]:
    return [p.extract_text() or "" for p in PdfReader(str(path)).pages]


def chunk_pages(chunks_path: Path, source_file: str) -> list[str]:
    """Page texts from the corpus `chunks.jsonl` (already extracted); avoids re-parsing 600-page PDFs."""
    by_page: dict[int, list[str]] = {}
    for line in chunks_path.open(encoding="utf-8"):
        d = json.loads(line)
        if d["source_file"] == source_file and d["page_numbers"]:
            by_page.setdefault(d["page_numbers"][0], []).append(d["text"])
    n = max(by_page, default=0)
    return [" ".join(by_page.get(p, [])) for p in range(1, n + 1)]


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2]


def bm25(docs: list[str], query: str, k: int = 5) -> list[tuple[int, float]]:
    tf = [Counter(tokens(d)) for d in docs]
    lens = [sum(t.values()) for t in tf]
    avg = sum(lens) / max(len(lens), 1)
    df = Counter(w for t in tf for w in t)
    idf = {w: math.log(1 + (len(docs) - c + 0.5) / (c + 0.5)) for w, c in df.items()}
    scores = []
    for i, t in enumerate(tf):
        s = sum(idf[w] * t[w] * 2.4 / (t[w] + 1.4 * (0.25 + 0.75 * lens[i] / avg)) for w in tokens(query) if t.get(w))
        if s > 0:
            scores.append((i, round(s, 4)))
    return sorted(scores, key=lambda x: -x[1])[:k]


# ---------- TOR ----------
HEADING = re.compile(r"^\s*(?:[A-Z]\.|[0-9]{1,2}\.)\s+\S")


def tor_sections(texts: list[str], max_words: int = 256) -> list[dict]:
    blocks, cur, page_of = [], {"bagian": "Sampul", "lines": [], "page": 1}, []
    for pno, text in enumerate(texts, 1):
        for line in text.splitlines():
            if HEADING.match(line) and len(line.split()) <= 14 and cur["lines"]:
                blocks.append(cur)
                cur = {"bagian": line.strip(), "lines": [], "page": pno}
            cur["lines"].append(line.strip())
    blocks.append(cur)
    out = []
    for b in blocks:
        words = " ".join(x for x in b["lines"] if x).split()
        for i in range(0, len(words), max_words):
            out.append({"bagian": b["bagian"][:80], "halaman": b["page"], "teks": " ".join(words[i:i + max_words])})
    return [s for s in out if len(s["teks"].split()) >= 8]


def tor_entries(sections, queries, screening, field="query"):
    docs = [s["teks"] for s in sections]
    meta = {"key": f"{RO} {TOR_PDF.stem}.json|0", "file": f"{RO} {TOR_PDF.stem}.json", "tor_index": 0}
    out = []
    for e in queries:
        hits = bm25(docs, e.get(field) or e["query"])
        out.append({"screening": screening, "korpus": "tor", "cakupan": "satu TOR", "chunking": "section_256",
                     "metode": "bm25", "tor": meta, "top_k_n": "5", "query_id": e["query_id"], "query": e["query"],
                     **({"query_tor": e["query_tor"]} if e.get("query_tor") else {}),
                     "skor_jenis": "bm25", "urutan_oleh": "bm25",
                     "top_k": [{"peringkat": n, "skor": s, "section_id": f"tor-{i}", "bagian": sections[i]["bagian"],
                                "tipe": "paragraph", "halaman": [sections[i]["halaman"]], "teks": sections[i]["teks"]}
                               for n, (i, s) in enumerate(hits, 1)]})
    return out


# ---------- RAB ----------
AKUN = re.compile(r"^(5\d{5})\s+(.+?)\s+([\d.]+)\s*$")
ITEM = re.compile(r"^(.*?\D)\s+([\d.]+)\s+([\d.]+(?:,\d+)?)\s+([\d.]+(?:,\d+)?)\s*$")
DEST = re.compile(r"(?:Tiket|Transport)\s+Jakarta\s*-\s*([A-Za-z]+)", re.I)


def parse_rab(texts: list[str]) -> tuple[list[dict], list[dict]]:
    items, blocks, akun, block, dest = [], [], None, None, None
    for pno, text in enumerate(texts, 1):
        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", raw).strip()
            m = AKUN.match(line)
            if m:
                akun = {"code": m.group(1), "name": m.group(2).strip(), "total": num(m.group(3))}
                block = {"akun": akun, "page": pno, "lines": [raw.strip()]}
                blocks.append(block)
                dest = None
                continue
            d = DEST.search(line)
            if d:
                dest = d.group(1).lower()
            m = ITEM.match(line)
            if m and akun:
                uraian = re.sub(r"^[a-e]\s+", "", m.group(1)).strip()
                vol, price, total = num(m.group(2)), num(m.group(3)), num(m.group(4))
                items.append({"rab_item_id": f"RAB-{len(items) + 1:03d}", "account_code": akun["code"],
                              "account_name": akun["name"], "uraian": uraian, "volume": vol, "unit_price": price,
                              "total": total, "destination": dest, "page": pno, "line": line})
                block["lines"].append(raw.strip())
            elif block and line:
                block["lines"].append(raw.strip())
    chunks = []
    for b in blocks:
        text = "\n".join(b["lines"])
        for i in range(0, len(text), 1100):
            chunks.append({"bagian": f"{b['akun']['code']} {b['akun']['name']}", "halaman": [b["page"]],
                           "teks": text[i:i + 1100], "akun": b["akun"]["code"]})
    return items, chunks


# ---------- rules (deterministic; the app's job, not the LLM's) ----------
def window(text: str, start: int, end: int, before: int = 450, after: int = 150) -> str:
    a, b = max(0, start - before), min(len(text), end + after)
    while a > 0 and not text[a - 1].isspace():
        a -= 1
    while b < len(text) and not text[b].isspace():
        b += 1
    return text[a:b].strip()


def row_values(text: str, label: str, n: int) -> tuple[list[int], int, int] | None:
    m = re.search(re.escape(label) + r"\s+(?:OH|OP|OJ|Orang/Kali)?\s*((?:Rp[\d.]+\s*){%d})" % n, text)
    if not m:
        return None
    return [num(v) for v in re.findall(r"Rp([\d.]+)", m.group(1))], m.start(), m.end()


def sbm_tables(sbm: list[str]) -> dict:
    """Pull the few SBM 2026 rows this RAB needs, each with its page and a verbatim snippet."""
    tables = {}

    def find(key, title_re, label, n):
        for pno, text in enumerate(sbm, 1):
            flat = re.sub(r"\s+", " ", text)
            if re.search(title_re, flat):
                r = row_values(flat, label, n)
                if r:
                    tables[key] = {"values": r[0], "page": pno, "teks": window(flat, r[1], r[2]),
                                   "bagian": re.search(title_re, flat).group(0)[:90]}
                    return

    for prov in set(CITY_PROVINCE.values()) | {SATKER_PROVINCE}:
        find(("uang_harian", prov), r"28\.1 Uang Harian Perjalanan Dinas Dalam Negeri", prov, 3)
        find(("hotel", prov), r"SATUAN BIAYA PENGINAPAN PERJALANAN DINAS DALAM NEGERI", prov, 4)
    find(("konsumsi", SATKER_PROVINCE), r"SATUAN BIAYA KONSUMSI RAPAT/PERTEMUAN", "38.2.13 " + SATKER_PROVINCE, 2)
    find(("narasumber", "eselon iii"), r"9\.1 Honorarium Narasumber", "Pejabat Eselon III ke bawah/yang disetarakan", 1)
    return tables


def sbm_rule(item: dict, tables: dict) -> dict | None:
    u, prov = item["uraian"].lower(), CITY_PROVINCE.get(item["destination"] or "")
    cap = key = None
    if item["account_code"] == "524111" and u.startswith("uang harian") and prov:
        key, col = ("uang_harian", prov), 0
    elif u.startswith("hotel") and prov:
        col = 3 if "golongan iii" in u else 1 if "eselon ii " in u + " " and "eselon iii" not in u else 2
        key = ("hotel", prov)
    elif u.startswith("konsumsi rapat"):
        key, col = ("konsumsi", SATKER_PROVINCE), None
    elif u.startswith("narasumber eselon iii"):
        key, col = ("narasumber", "eselon iii"), 0
    else:
        return None
    t = tables.get(key)
    if not t:
        return None
    cap = sum(t["values"]) if col is None else t["values"][col]
    ok = item["unit_price"] <= cap
    return {"rule_id": "SBM_CAP", "criterion_id": "GEN-IV.C.1", "rab_item_id": item["rab_item_id"],
            "result": "PASS" if ok else "FAIL",
            "detail": f"{item['uraian'][:60]} Rp{item['unit_price']:,} {'<=' if ok else '>'} SBM Rp{cap:,} "
                      f"({key[0]} {key[1]}{'' if col is None else f' kolom {col + 1}'})".replace(",", "."),
            "source": f"SBM 2026 (PMK 32/2025) hal. {t['page']}", "sbm_key": list(key)}


def bas_index(bas: list[str]) -> dict:
    out = {}
    for pno, text in enumerate(bas, 1):
        flat = re.sub(r"\s+", " ", text)
        if "URAIAN AKUN" not in flat.upper():
            continue
        codes = list(re.finditer(r"\b5\d{3,5}\b", flat))
        for m, nxt in zip(codes, codes[1:] + [None]):
            if len(m.group(0)) != 6:
                continue
            name = flat[m.end():nxt.start() if nxt else len(flat)].strip()
            name = " ".join(name.split()[:12])
            if not re.match(r"[A-Za-z]", name):
                continue
            out.setdefault(m.group(0), {"name": name, "page": pno,
                                        "teks": window(flat, m.start(), m.end() + len(name), 300, 300)})
    return out


def name_ok(rab_name: str, bas_name: str) -> bool:
    fix = lambda s: set(tokens(s.replace("Peijalanan", "Perjalanan").replace("Belanj a", "Belanja")))
    return fix(rab_name) <= fix(bas_name)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sft", default=str(Path.home() / "Downloads/sft.zip"))
    ap.add_argument("--out", default=str(ROOT / "04-llm/data/sft-aec001.zip"))
    ap.add_argument("--chunks", required=True, help="corpus chunks.jsonl (has SBM/BAS page text)")
    args = ap.parse_args()

    with zipfile.ZipFile(args.sft) as z:
        s1_queries = json.loads(z.read("tor_s1_substansi.json"))
        s2_queries = json.loads(z.read("tor_s2_kategori.json"))

    sections = tor_sections(pages(TOR_PDF))
    iv_queries = [{"query_id": q, "query": t} for q, t in IV_QUERIES.items()]
    tor_s1 = tor_entries(sections, s1_queries + iv_queries[:1], "S1")
    tor_s2 = tor_entries(sections, s2_queries, "S2", field="query_tor")

    items, rab_chunks = parse_rab(pages(RAB_PDF))
    chunks = Path(args.chunks)
    sbm = sbm_tables(chunk_pages(chunks, SBM_PDF.name))
    bas = bas_index(chunk_pages(chunks, BAS_PDF.name))

    rules = []
    for it in items:
        ok = it["volume"] * it["unit_price"] == it["total"]
        rules.append({"rule_id": "ARITHMETIC", "criterion_id": "GEN-IV.A.1", "rab_item_id": it["rab_item_id"],
                      "result": "PASS" if ok else "FAIL",
                      "detail": f"{it['uraian'][:60]}: {it['volume']} x {it['unit_price']:,} "
                                f"{'=' if ok else '!='} {it['total']:,}".replace(",", ".")})
        factors = [int(x) for x in re.findall(r"(\d+)\s*(?:orang|OK|OP|kali|hari|keg|jam|Rim|buah)", it["uraian"], re.I)]
        if len(factors) >= 2 and math.prod(factors) != it["volume"]:
            rules.append({"rule_id": "RINCIAN_VOLUME", "criterion_id": "GEN-IV.A.1", "rab_item_id": it["rab_item_id"],
                          "result": "FAIL", "detail": f"{it['uraian'][:60]}: rincian {' x '.join(map(str, factors))} = "
                                                      f"{math.prod(factors)}, volume tertulis {it['volume']}"})
        r = sbm_rule(it, sbm)
        rules.append(r or {"rule_id": "SBM_CAP", "criterion_id": "GEN-IV.C.1", "rab_item_id": it["rab_item_id"],
                           "result": "NOT_CHECKED", "detail": f"{it['uraian'][:60]}: belum ada tabel SBM yang dipetakan"})
    for code, name in sorted({(i["account_code"], i["account_name"]) for i in items}):
        b = bas.get(code)
        res = "FAIL" if not b else "PASS" if name_ok(name, b["name"]) else "WARN"
        rules.append({"rule_id": "BAS_CODE", "criterion_id": "GEN-IV.B.1", "rab_item_id": code, "result": res,
                      "detail": f"{code} '{name}' -> BAS: " + (f"'{b['name']}' hal. {b['page']}" if b else "kode tidak ditemukan"),
                      "source": f"Kode Akun Standar Kep Dirjen PB 331 hal. {b['page']}" if b else ""})

    rab_meta = {"file": RAB_PDF.name}
    rab_s1, acuan = [], []
    for qid, query in IV_QUERIES.items():
        focus = {r["rab_item_id"] for r in rules if r["criterion_id"] == qid and r["result"] == "FAIL"}
        focus_akun = {i["account_code"] for i in items if i["rab_item_id"] in focus} | (focus & {c["akun"] for c in rab_chunks})
        hits = bm25([c["teks"] for c in rab_chunks], query, k=len(rab_chunks))
        hits = sorted(hits, key=lambda h: (rab_chunks[h[0]]["akun"] not in focus_akun, -h[1]))[:5]
        rab_s1.append({"screening": "S1", "korpus": "rab", "cakupan": "satu RAB", "chunking": "akun_block",
                       "metode": "bm25 + blok akun bertemuan dulu", "rab": rab_meta, "top_k_n": "5", "query_id": qid,
                       "query": query, "skor_jenis": "bm25", "urutan_oleh": "temuan aturan, lalu bm25",
                       "top_k": [{"peringkat": n, "skor": s, "section_id": f"rab-{i}", "bagian": rab_chunks[i]["bagian"],
                                  "tipe": "table", "halaman": rab_chunks[i]["halaman"], "teks": rab_chunks[i]["teks"]}
                                 for n, (i, s) in enumerate(hits, 1)]})

    def ref_entry(qid, dokumen, snippets):
        return {"screening": "S1", "korpus": "dokumen_acuan", "dokumen": dokumen, "chunking": "page_window",
                "metode": "lookup_deterministik", "top_k_n": str(len(snippets)), "query_id": qid,
                "query": IV_QUERIES[qid], "skor_jenis": "-", "urutan_oleh": "temuan aturan dulu",
                "top_k": [{"peringkat": n, "skor": 1.0, "bagian": s["bagian"], "chunk_index": n, "halaman": [s["page"]],
                           "teks": s["teks"]} for n, s in enumerate(snippets, 1)]}

    codes = sorted({i["account_code"] for i in items})
    bas_snips, seen = [], set()
    for c in codes:
        b = bas.get(c)
        if b and b["teks"] not in seen:
            seen.add(b["teks"])
            bas_snips.append({**b, "bagian": f"BAS {c}"})
    acuan.append(ref_entry("GEN-IV.B.1", BAS_PDF.name, bas_snips[:5]))
    sbm_rules = sorted((r for r in rules if r["rule_id"] == "SBM_CAP" and r.get("sbm_key")),
                       key=lambda r: r["result"] != "FAIL")
    keys = list(dict.fromkeys(tuple(r["sbm_key"]) for r in sbm_rules))
    acuan.append(ref_entry("GEN-IV.C.1", SBM_PDF.name, [sbm[k] for k in keys[:5]]))

    files = {"tor_s1_substansi.json": tor_s1, "tor_s2_kategori.json": tor_s2, "rab_s1_substansi.json": rab_s1,
             "acuan_s1_rab.json": acuan, "rab_items.json": items, "rab_rules.json": rules}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, json.dumps(data, ensure_ascii=False, indent=1))
    print(out, {k: len(v) for k, v in files.items()})
    print("rules:", Counter((r["rule_id"], r["result"]) for r in rules))
    for r in rules:
        if r["result"] in ("FAIL", "WARN"):
            print("  ", r["rule_id"], r["result"], r["detail"])


if __name__ == "__main__":
    main()
