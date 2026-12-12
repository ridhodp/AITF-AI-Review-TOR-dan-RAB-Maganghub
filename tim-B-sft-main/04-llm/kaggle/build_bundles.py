#!/usr/bin/env python3
"""Build many Top-K bundles (format sama dengan `sft.zip`) untuk evaluasi LLM.

- Asli: setiap TOR masked di `01-source-data/tor/masked/`. Bila ada RAB dengan kode RO sama, ikut dibuat Top-K RAB
  + cek aplikasi (aritmetika, BAS, SBM) seperti `build_sft_rab.py`.
- Sintetis: salinan TOR/RAB asli dengan satu cacat disuntikkan. Label harapan untuk kriteria yang dirusak
  ditulis ke `synthetic_labels.json` (DI LUAR bundle, tidak boleh masuk prompt).

Prioritas S1 (GEN-II.*, GEN-IV.*). S2 (KAT-K*) ikut dibuat dari TOR yang sama.

    python build_bundles.py --chunks <corpus chunks.jsonl>
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import re
import zipfile
from collections import Counter
from pathlib import Path

import build_sft_rab as b

OUT = b.ROOT / "04-llm/data/bundles"
TOR_DIR = b.SRC / "tor/masked"
RAB_DIR = b.SRC / "rab/masked"
N_TOR_SYN = 10  # TOR asli yang dijadikan basis cacat TOR

TOR_DEFECTS = {  # kode -> (kriteria, pola bagian/teks yang dihapus)
    "HAPUS_RISIKO": ("GEN-II.B.2", r"risiko|mitigasi"),
    "HAPUS_KEBIJAKAN": ("GEN-II.A.1", r"rpjmn|renstra|\brkp\b|prioritas nasional|direktif|asta cita|arahan (presiden|menteri)"),
    "HAPUS_PELAKSANAAN": ("GEN-II.B.1", r"jadwal|waktu pelaksanaan|kurun waktu|tahapan|metode pelaksanaan|lokasi|tempat pelaksanaan"),
}
RAB_DEFECTS = {
    "RAB_LEWAT_SBM": "GEN-IV.C.1",
    "RAB_AKUN_SALAH": "GEN-IV.B.1",
    "RAB_TANPA_TOR": "GEN-IV.A.1",
}


def ro_of(name: str) -> str | None:
    m = re.match(r"(059\.[A-Z]{2}\.\d{4}\.[A-Z]{3}\.\d{3})", name)
    return m.group(1) if m else None


def tor_entries(sections, queries, screening, rid, tor_file, field="query"):
    docs = [s["teks"] for s in sections]
    meta = {"key": f"{rid} {tor_file}.json|0", "file": f"{rid} {tor_file}.json", "tor_index": 0}
    out = []
    for e in queries:
        hits = b.bm25(docs, e.get(field) or e["query"])
        out.append({"screening": screening, "korpus": "tor", "cakupan": "satu TOR", "chunking": "section_256",
                    "metode": "bm25", "tor": meta, "top_k_n": "5", "query_id": e["query_id"], "query": e["query"],
                    **({"query_tor": e["query_tor"]} if e.get("query_tor") else {}),
                    "skor_jenis": "bm25", "urutan_oleh": "bm25",
                    "top_k": [{"peringkat": n, "skor": s, "section_id": f"tor-{i}", "bagian": sections[i]["bagian"],
                               "tipe": "paragraph", "halaman": [sections[i]["halaman"]], "teks": sections[i]["teks"]}
                              for n, (i, s) in enumerate(hits, 1)]})
    return out


def rab_chunks_from_items(items):
    blocks = {}
    for it in items:
        blocks.setdefault((it["account_code"], it["account_name"]), []).append(it)
    chunks = []
    for (code, name), rows in blocks.items():
        text = "\n".join([f"{code} {name} {sum(r['total'] for r in rows):,}".replace(",", ".")] +
                         [f"{r['uraian']} {r['volume']} {r['unit_price']:,} {r['total']:,}".replace(",", ".") for r in rows])
        for i in range(0, len(text), 1100):
            chunks.append({"bagian": f"{code} {name}", "halaman": [rows[0]["page"]], "teks": text[i:i + 1100], "akun": code})
    return chunks


def rab_files(items, rab_chunks, rab_file, sbm, bas):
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
        r = b.sbm_rule(it, sbm)
        rules.append(r or {"rule_id": "SBM_CAP", "criterion_id": "GEN-IV.C.1", "rab_item_id": it["rab_item_id"],
                           "result": "NOT_CHECKED", "detail": f"{it['uraian'][:60]}: belum ada tabel SBM yang dipetakan"})
    for code, name in sorted({(i["account_code"], i["account_name"]) for i in items}):
        bb = bas.get(code)
        res = "FAIL" if not bb else "PASS" if b.name_ok(name, bb["name"]) else "WARN"
        rules.append({"rule_id": "BAS_CODE", "criterion_id": "GEN-IV.B.1", "rab_item_id": code, "result": res,
                      "detail": f"{code} '{name}' -> BAS: " + (f"'{bb['name']}' hal. {bb['page']}" if bb else "kode tidak ditemukan"),
                      "source": f"Kode Akun Standar Kep Dirjen PB 331 hal. {bb['page']}" if bb else ""})

    rab_s1 = []
    for qid, query in b.IV_QUERIES.items():
        focus = {r["rab_item_id"] for r in rules if r["criterion_id"] == qid and r["result"] in ("FAIL", "WARN")}
        focus_akun = {i["account_code"] for i in items if i["rab_item_id"] in focus} | (focus & {c["akun"] for c in rab_chunks})
        hits = b.bm25([c["teks"] for c in rab_chunks], query, k=len(rab_chunks))
        ranked = {i for i, _ in hits}
        hits += [(i, 0.0) for i in range(len(rab_chunks)) if i not in ranked]
        hits = sorted(hits, key=lambda h: (rab_chunks[h[0]]["akun"] not in focus_akun, -h[1]))[:5]
        rab_s1.append({"screening": "S1", "korpus": "rab", "cakupan": "satu RAB", "chunking": "akun_block",
                       "metode": "bm25 + blok akun bertemuan dulu", "rab": {"file": rab_file}, "top_k_n": "5",
                       "query_id": qid, "query": query, "skor_jenis": "bm25", "urutan_oleh": "temuan aturan, lalu bm25",
                       "top_k": [{"peringkat": n, "skor": s, "section_id": f"rab-{i}", "bagian": rab_chunks[i]["bagian"],
                                  "tipe": "table", "halaman": rab_chunks[i]["halaman"], "teks": rab_chunks[i]["teks"]}
                                 for n, (i, s) in enumerate(hits, 1)]})

    def ref_entry(qid, dokumen, snippets):
        return {"screening": "S1", "korpus": "dokumen_acuan", "dokumen": dokumen, "chunking": "page_window",
                "metode": "lookup_deterministik", "top_k_n": str(len(snippets)), "query_id": qid,
                "query": b.IV_QUERIES[qid], "skor_jenis": "-", "urutan_oleh": "temuan aturan dulu",
                "top_k": [{"peringkat": n, "skor": 1.0, "bagian": s["bagian"], "chunk_index": n, "halaman": [s["page"]],
                           "teks": s["teks"]} for n, s in enumerate(snippets, 1)]}

    bas_snips, seen = [], set()
    for c in sorted({i["account_code"] for i in items}):
        bb = bas.get(c)
        if bb and bb["teks"] not in seen:
            seen.add(bb["teks"])
            bas_snips.append({**bb, "bagian": f"BAS {c}"})
    sbm_rules = sorted((r for r in rules if r["rule_id"] == "SBM_CAP" and r.get("sbm_key")), key=lambda r: r["result"] != "FAIL")
    keys = list(dict.fromkeys(tuple(r["sbm_key"]) for r in sbm_rules))
    acuan = [ref_entry("GEN-IV.B.1", b.BAS_PDF.name, bas_snips[:5]),
             ref_entry("GEN-IV.C.1", b.SBM_PDF.name, [sbm[k] for k in keys[:5]])]
    return {"rab_s1_substansi.json": rab_s1, "acuan_s1_rab.json": acuan, "rab_items.json": items, "rab_rules.json": rules}


def write(rid, tor_file, sections, s1q, s2q, rab=None):
    files = {"tor_s1_substansi.json": tor_entries(sections, s1q + ([{"query_id": "GEN-IV.A.1", "query": b.IV_QUERIES["GEN-IV.A.1"]}] if rab else []),
                                                  "S1", rid, tor_file),
             "tor_s2_kategori.json": tor_entries(sections, s2q, "S2", rid, tor_file, field="query_tor")}
    files["tor_full.json"] = tor_full(sections, rid, tor_file)
    files.update(rab or {})
    path = OUT / f"sft-{rid}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, json.dumps(data, ensure_ascii=False, indent=1))
    return path


def tor_full(sections, rid, tor_file):
    """TOR utuh per bab (urutan asli). Dipakai notebook mode hybrid: TOR lengkap, RAB/acuan tetap Top-K."""
    babs = []
    for s in sections:
        if babs and babs[-1]["bagian"] == s["bagian"]:
            babs[-1]["teks"] += " " + s["teks"]
        else:
            babs.append({"bagian": s["bagian"], "halaman": [s["halaman"]], "teks": s["teks"]})
    return [{"korpus": "tor", "cakupan": "TOR utuh", "chunking": "per_bab", "tor": {"file": f"{rid} {tor_file}.json"},
             "bab": [{"section_id": f"bab-{i}", **x} for i, x in enumerate(babs, 1)]}]


def drop_sections(sections, pattern):
    rx = re.compile(pattern, re.I)
    kept = [s for s in sections if not rx.search(s["bagian"]) and not rx.search(s["teks"])]
    return kept, len(sections) - len(kept)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sft", default=str(Path.home() / "Downloads/sft.zip"))
    ap.add_argument("--chunks", required=True)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("sft-*.zip"):
        old.unlink()

    with zipfile.ZipFile(args.sft) as z:
        s1q = json.loads(z.read("tor_s1_substansi.json"))
        s2q = json.loads(z.read("tor_s2_kategori.json"))
    sbm = b.sbm_tables(b.chunk_pages(Path(args.chunks), b.SBM_PDF.name))
    bas = b.bas_index(b.chunk_pages(Path(args.chunks), b.BAS_PDF.name))

    rabs = {}
    for p in sorted(RAB_DIR.glob("*.pdf")):
        items, chunks = b.parse_rab(b.pages(p))
        if items:
            rabs.setdefault(ro_of(p.name), []).append((p, items, chunks))

    def pick_rab(ro, tor_name):
        cands = rabs.get(ro, [])
        if len(cands) > 1:  # kode RO sama dipakai >1 RAB: cocokkan kata kunci nama
            words = set(b.tokens(tor_name)) - {"tor", "layanan", "2026", "059", "masked"}
            cands = sorted(cands, key=lambda c: -len(words & set(b.tokens(c[0].name))))
        return cands[0] if cands else None

    manifest, labels, real = [], [], []
    for p in sorted(TOR_DIR.rglob("*.pdf")):
        ro = ro_of(p.name)
        if not ro:
            continue
        rid = ro if not any(m["review_id"] == ro for m in manifest) else f"{ro}-{len([m for m in manifest if m['review_id'].startswith(ro)]) + 1}"
        sections = b.tor_sections(b.pages(p))
        pair = pick_rab(ro, p.name)
        rab = rab_files(pair[1], pair[2], pair[0].name, sbm, bas) if pair else None
        path = write(rid, p.stem, sections, s1q, s2q, rab)
        manifest.append({"review_id": rid, "jenis": "asli", "tor": p.name, "rab": pair[0].name if pair else None,
                         "bundle": path.name, "tor_sections": len(sections)})
        real.append((rid, p, sections, pair))

    syn = 0
    for rid, p, sections, _ in real[:N_TOR_SYN]:
        for code, (crit, pat) in TOR_DEFECTS.items():
            kept, removed = drop_sections(sections, pat)
            if not removed or len(kept) < 5:
                continue
            syn += 1
            sid = f"SYN{syn:03d}.{code}.{rid}"
            path = write(sid, f"SINTETIS {code} {p.stem}", kept, s1q, s2q)
            manifest.append({"review_id": sid, "jenis": "sintetis", "basis": rid, "cacat": code, "tor": p.name,
                             "rab": None, "bundle": path.name, "tor_sections": len(kept), "bagian_dihapus": removed})
            labels.append({"review_id": sid, "item": crit, "label_harapan": "NOT_PASS", "cacat": code,
                           "alasan": f"{removed} potongan TOR yang memuat pola '{pat}' dihapus"})

    for rid, p, sections, pair in [r for r in real if r[3]]:
        rab_path, items0, _ = pair
        for code, crit in RAB_DEFECTS.items():
            items = copy.deepcopy(items0)
            if code == "RAB_LEWAT_SBM":
                checked = [i for i in items if b.sbm_rule(i, sbm)]
                if not checked:
                    continue
                for i in checked[:2]:
                    cap = int(re.search(r"SBM Rp([\d.]+)", b.sbm_rule(i, sbm)["detail"]).group(1).replace(".", ""))
                    i["unit_price"] = int(cap * 1.5)
                    i["total"] = i["unit_price"] * i["volume"]
            elif code == "RAB_AKUN_SALAH":
                tgt = items[0]["account_code"]
                for i in items:
                    if i["account_code"] == tgt:
                        i["account_code"] = "529999"
            else:
                last = len(items)
                for n, (u, v, h) in enumerate([("Pembelian kendaraan dinas operasional", 2, 450_000_000),
                                               ("Renovasi ruang rapat pimpinan", 1, 275_000_000)], 1):
                    items.append({"rab_item_id": f"RAB-{last + n:03d}", "account_code": "536111",
                                  "account_name": "Belanja Modal Lainnya", "uraian": u, "volume": v, "unit_price": h,
                                  "total": v * h, "destination": None, "page": items[-1]["page"], "line": u})
            syn += 1
            sid = f"SYN{syn:03d}.{code}.{rid}"
            rab = rab_files(items, rab_chunks_from_items(items), f"SINTETIS {code} {rab_path.name}", sbm, bas)
            path = write(sid, f"SINTETIS {code} {p.stem}", sections, s1q, s2q, rab)
            manifest.append({"review_id": sid, "jenis": "sintetis", "basis": rid, "cacat": code, "tor": p.name,
                             "rab": rab_path.name, "bundle": path.name, "tor_sections": len(sections)})
            labels.append({"review_id": sid, "item": crit, "label_harapan": "NOT_PASS", "cacat": code,
                           "alasan": {"RAB_LEWAT_SBM": "2 harga satuan dinaikkan 1,5x batas SBM",
                                      "RAB_AKUN_SALAH": "kode akun blok pertama diganti 529999 (tidak ada di BAS)",
                                      "RAB_TANPA_TOR": "ditambah belanja modal kendaraan & renovasi yang tidak ada di TOR"}[code]})

    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    (OUT.parent / "synthetic_labels.json").write_text(json.dumps(
        {"catatan": "Label harapan dokumen sintetis. JANGAN masuk prompt.", "items": labels}, ensure_ascii=False, indent=1))
    print("bundle:", len(manifest), Counter(m["jenis"] for m in manifest), "| dengan RAB:", sum(bool(m["rab"]) for m in manifest))
    print("cacat:", Counter(m.get("cacat") for m in manifest if m["jenis"] == "sintetis"))


if __name__ == "__main__":
    main()
