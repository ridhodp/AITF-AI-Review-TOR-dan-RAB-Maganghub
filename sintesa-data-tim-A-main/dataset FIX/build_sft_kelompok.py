#!/usr/bin/env python3
"""Dataset SFT format KELOMPOK (6 prompt per TOR) + kerusakan sintetis, termasuk penilaian induk I.M.1 & I.O.1.

Format baris (sama dengan dataset grok/chatgpt/haiku/gemini tim):
  system : kriteria kelompok (Latar Belakang / Strategi Pencapaian Keluaran / Penerima Manfaat /
           Kurun Waktu / Biaya / Manajemen Risiko)
  user   : "Kegiatan: ..\\nRincian Output: ..\\nVolume Rincian Output: ..\\n\\nButir dinilai: ..\\n\\nBagian: <kelompok>\\n<isi>"
  jawaban: {"I.M.2": {"logis":..,"alasan":..,"saran":..}, "I.M.3": {...}, "I.M.1": {...}}
  Induk (I.M.1 / I.O.1) logis  <=>  kedua sub-bagiannya logis.

Sumber TOR "benar": (1) dataset kelompok sintetis tim (semua label logis), (2) TOR asli dari sft/bahan.jsonl
(bagian yang lolos penyaringan, sama seperti build_sft_perunsur.py).

  1) python build_sft_kelompok.py plan --sintetis grok.jsonl chatgpt.jsonl haiku5.5.jsonl gemini.jsonl \\
         --bahan sft/bahan.jsonl --rekap REKAP_EVALUASI.xlsx --audit audit_review.csv --out kelompok_out
  2) python gen_alasan_kelompok.py --requests kelompok_out/alasan_requests.jsonl --out alasan_kelompok.jsonl
  3) python build_sft_kelompok.py assemble --out kelompok_out --alasan alasan_kelompok.jsonl
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import build_sft_perunsur as bp
import gen_alasan_kelompok as gk
import defect_tor as dt

GROUPS = [  # (nama bagian, anak, induk)
    ("Latar Belakang", ["I.M.2", "I.M.3"], "I.M.1"),
    ("Strategi Pencapaian Keluaran", ["I.O.2", "I.O.3"], "I.O.1"),
    ("Penerima Manfaat", ["I.N"], None),
    ("Kurun Waktu Pencapaian Keluaran", ["I.P"], None),
    ("Biaya yang Diperlukan", ["I.Q"], None),
    ("Manajemen Risiko", ["I.R"], None),
]
NAMA = dict(bp.UNSUR, **{"I.M.1": "Latar Belakang", "I.O.1": "Strategi Pencapaian Keluaran"})
KODE_OUT = {"I.N": "I.N.1"}                      # kode butir di format kelompok
KODE_IN = {v: k for k, v in KODE_OUT.items()}
CHILD_ITEMS = [u for _, ch, _ in GROUPS for u in ch]
GROUP_OF = {u: g for g, ch, _ in GROUPS for u in ch}


def out_code(u):
    return KODE_OUT.get(u, u)


def butir_codes(group):
    g = next(x for x in GROUPS if x[0] == group)
    return g[1] + ([g[2]] if g[2] else [])


def butir_line(group):
    return ", ".join(f"{out_code(u)} {NAMA[u]}" for u in butir_codes(group))


def group_body(group, bodies, tmpl=None):
    """bodies: {uid: teks}; anak yang None tidak ditulis (sub-bagian hilang). tmpl = gaya judul asli dokumen."""
    g = next(x for x in GROUPS if x[0] == group)
    if not g[2]:
        return bodies[g[1][0]]
    tmpl = tmpl or default_tmpl(g[1], random.Random(0))
    parts = [tmpl["pre"]] if tmpl.get("pre") else []
    for u in tmpl["order"]:
        if bodies.get(u) is None:
            continue
        parts.append(f"{tmpl['heads'][u]}\n{bodies[u]}")
    return "\n\n".join(parts) if parts else "-"


def user_text(ctx, group, bodies, tmpl=None):
    return (f"{bp.ctx_text(ctx)}\n\nButir dinilai: {butir_line(group)}\n\nBagian: {group}\n"
            f"{group_body(group, bodies, tmpl)}")


# ---------------------------------------------------------------------------
def audit_prompt(canon, u):
    """System prompt audit satu butir: kriteria butir itu dari prompt kelompok + aturan umum, jawab {logis, alasan}."""
    g = canon[GROUP_OF[u]]
    crit = next((l for l in g.split("\n") if l.startswith(f"- {out_code(u)} ")), f"- {NAMA[u]}")
    hdr = "Aturan umum:" if "Aturan umum:" in g else "Ketentuan:"
    rules = g.split(hdr, 1)[1].split("\nJawab", 1)[0].strip() if hdr in g else ""
    rules = "\n".join(l for l in rules.split("\n") if not l.lstrip().startswith(("1. Nilai hanya butir", "6. ")))
    return (f"Anda penilai kelengkapan dan kelogisan dokumen TOR/KAK instansi pemerintah Indonesia. "
            f"Nilai bagian {NAMA[u]} pada TOR berikut.\nKriteria:\n{crit}\nAturan umum:\n"
            f"Nilai hanya terhadap kriteria di atas; gaya bahasa, ejaan, atau panjang tulisan tidak membuat bagian tidak logis.\n"
            f"{rules}\nPeriksa dengan teliti dan jangan berasumsi: bila informasi yang disyaratkan kriteria tidak tertulis "
            f"jelas di isi bagian, nilai tidak logis.\n"
            f'Jawab HANYA dengan satu objek JSON: {{"logis": true atau false, "alasan": "<1-2 kalimat dengan kutipan bukti>"}}')


def load_sintetis(paths):
    """-> system prompt kanonik per kelompok, daftar dokumen {key, ctx, secs, orig_completion}"""
    sp = defaultdict(Counter)
    docs = {}
    stat = Counter()
    for p in paths:
        src = Path(p).stem
        for ln in open(p, encoding="utf-8"):
            if not ln.strip():
                continue
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:
                stat["json rusak"] += 1
                continue
            sysm, user = r["prompt"][0]["content"], r["prompt"][1]["content"]
            m = re.search(r"Nilai bagian ([^\n]*?)(?: beserta sub-bagiannya)?\.\s*\n", sysm)
            if not m:
                stat["kelompok tak dikenal"] += 1
                continue
            group = m.group(1).strip()
            sp[group][sysm] += 1
            head = user.split("\n\nButir dinilai:")[0]
            body = user.split("\nBagian: ", 1)[1].split("\n", 1)[1] if "\nBagian: " in user else ""
            comp = r.get("completion")
            if isinstance(comp, str):
                comp = [{"role": "assistant", "content": comp}]
            ans = None
            if comp:
                try:
                    ans = json.loads(comp[0]["content"])
                except Exception:
                    ans = None
            key = "sint:" + hashlib.sha1(head.encode()).hexdigest()[:12]
            d = docs.setdefault(key, {"key": key, "file": f"{src}:{head.splitlines()[0][10:70]}", "src": src,
                                      "ctx": parse_ctx(head), "secs": {}, "orig": {}, "skipped": {}})
            g = next(x for x in GROUPS if x[0] == group)
            if g[2]:
                sp_ = split_children(body, g[1])
                if sp_ is None:
                    stat["sub-bagian tak terbaca"] += 1
                    continue
                d["secs"].update(sp_[0])
                d.setdefault("tmpl", {})[group] = sp_[1]
            else:
                d["secs"][g[1][0]] = body.strip()
            if ans and all(isinstance(ans.get(out_code(u)), dict) for u in butir_codes(group)) \
                    and all(ans[out_code(u)].get("logis") is True for u in butir_codes(group)):
                d["orig"][group] = {"user": user.strip(), "ans": ans}
            else:
                stat["tanpa jawaban valid (alasan dibuat ulang)"] += 1
    canon = {g: c.most_common(1)[0][0] for g, c in sp.items()}
    return canon, list(docs.values()), stat


def parse_ctx(head):
    f = dict(re.findall(r"^(Kegiatan|Rincian Output|Volume Rincian Output):\s*(.*)$", head, re.M))
    vol = f.get("Volume Rincian Output", "").strip()
    m = re.match(r"\s*([\d.,]+)\s*(?:\([^)]*\)\s*)?(.*)", vol)
    return {"kegiatan": f.get("Kegiatan", bp.NOT_FOUND).strip() or bp.NOT_FOUND,
            "ro": f.get("Rincian Output", bp.NOT_FOUND).strip() or bp.NOT_FOUND,
            "volume": vol or bp.NOT_FOUND, "vol_num": m.group(1) if m else "", "satuan": (m.group(2) if m else vol).strip()}


def tor_groups(pool):
    """Kelompokkan TOR yang punya bagian identik (union-find, sama seperti bp.split_pool_grouped)."""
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
        comps[find(d["key"])].append(d)
    return sorted(comps.values(), key=lambda g: sorted(x["key"] for x in g)[0])


def split_test_asli(pool, ratios, args):
    """Test = HANYA TOR asli (sebagian kecil TOR asli). Val = hanya TOR sintetis (supaya TOR asli sisanya
    semua masuk train). Kelompok yang mencampur asli & sintetis tidak boleh masuk test."""
    rng = random.Random(args.seed)
    groups = tor_groups(pool)
    rng.shuffle(groups)
    n_asli = sum(d["src"] == "asli" for d in pool)
    target_test = round(n_asli * args.test_asli)
    n_sint = sum(d["src"] != "asli" for d in pool)
    target_val = round(n_sint * ratios[1] / (ratios[0] + ratios[1]))
    sp, cnt = {}, Counter()
    frozen = getattr(args, "frozen_test", None)
    for g in groups:
        only_asli = all(d["src"] == "asli" for d in g)
        no_asli = all(d["src"] != "asli" for d in g)
        if frozen is not None:
            # test dibekukan: TOR test lama (dan TOR yang sekelompok dengannya) tetap di test, TOR lain tidak boleh
            dest = "test" if any(d["file"] in frozen for d in g) else \
                "val" if no_asli and cnt["val"] + len(g) <= target_val + 1 else "train"
        elif only_asli and cnt["test"] + len(g) <= target_test + 1:
            dest = "test"
        elif no_asli and cnt["val"] + len(g) <= target_val + 1:
            dest = "val"
        else:
            dest = "train"
        cnt[dest] += len(g)
        for d in g:
            sp[d["key"]] = dest
    by = Counter((sp[d["key"]], d["src"] == "asli") for d in pool)
    print(f"Split test-asli: {len(groups)} kelompok TOR | train {cnt['train']} (asli {by[('train', True)]}) / "
          f"val {cnt['val']} (asli {by[('val', True)]}) / test {cnt['test']} (asli {by[('test', True)]})")
    return sp


def split_children(body, children):
    """Pecah isi kelompok jadi sub-bagian. Judul boleh bergaya apa pun ('## 1. X', 'I. X', 'a. X', 'X').
    -> ({uid: isi}, template{pre, heads{uid: baris judul asli}, order}) atau None"""
    pos = {}
    for m in re.finditer(r"^[ \t]*(?:#{1,4}[ \t]*)?(?:[\dA-Za-z]{1,4}[.)][ \t]*)?(.+?)[ \t]*:?[ \t]*$", body, re.M):
        for u in children:
            if u not in pos and m.group(1).strip().lower().rstrip(":") == NAMA[u].lower():
                pos[u] = m
    if len(pos) != len(children):
        return None
    order = sorted(children, key=lambda u: pos[u].start())
    out = {}
    for i, u in enumerate(order):
        end = pos[order[i + 1]].start() if i + 1 < len(order) else len(body)
        out[u] = body[pos[u].end():end].strip()
    tmpl = {"pre": body[:pos[order[0]].start()].strip(), "heads": {u: pos[u].group(0).strip() for u in order},
            "order": order}
    return out, tmpl


STYLES = ["## {n}. {name}", "{n}. {name}", "{a}. {name}", "{A}. {name}", "{R}. {name}", "{name}"]
ROMAN = ["I", "II", "III", "IV"]


def default_tmpl(children, rng):
    st = rng.choice(STYLES)
    heads = {u: st.format(n=i + 1, a="abcd"[i], A="ABCD"[i], R=ROMAN[i], name=NAMA[u]) for i, u in enumerate(children)}
    return {"pre": "", "heads": heads, "order": list(children)}


# ---------------------------------------------------------------------------
def dm_hapus_subbagian(*a, **k):      # penanda saja; ditangani langsung di plan()
    return None


def plan(args):
    bp.GAMBARAN_MODE = args.gambaran
    cfg = dt.load_config(None)
    canon, sint, sstat = load_sintetis(args.sintetis)
    if args.sysprompts:
        custom = json.load(open(args.sysprompts, encoding="utf-8"))
        for g in custom:
            if g not in canon:
                sys.exit(f"--sysprompts: kelompok tidak dikenal: {g}")
        canon.update(custom)
        print(f"System prompt diganti dari {args.sysprompts}: {', '.join(custom)}")
    missing = [g for g, _, _ in GROUPS if g not in canon]
    if missing:
        sys.exit(f"system prompt kelompok tidak ditemukan di file sintetis: {missing}")
    rep = [f"sintetis: {k} = {v}" for k, v in sstat.items()]
    # cek kriteria bagian sintetis (label asli semua logis)
    for d in sint:
        d["max_chars"] = args.max_section_chars
        for u in list(d["secs"]):
            b = d["secs"][u]
            if not bp.criterion_ok(u, b, d["ctx"]) and not args.trust_sintetis:
                del d["secs"][u]                      # label "logis" dari LLM diragukan -> kelompoknya tidak dipakai
                rep.append(f"{d['file']} | {u} dibuang: tidak lolos cek kriteria walau berlabel logis: {b[:100]!r}")
    real = []
    if args.bahan:
        a2 = argparse.Namespace(bahan=args.bahan, rekap=args.rekap, rekap_sheet=None, rekap_file_col="Nama File",
                                max_tidak=99, max_section_chars=args.max_section_chars)
        with contextlib.redirect_stdout(io.StringIO()):
            real, rrep = bp.collect_bahan(a2, cfg)
        for d in real:
            d["src"] = "asli"
            d["orig"] = {}
            trng = random.Random(f"{args.seed}|{d['key']}|gaya")
            d["tmpl"] = {g: default_tmpl(ch, trng) for g, ch, par in GROUPS if par}
        real = [d for d in real if d["secs"]]
        rep += rrep
    pool = sint + real
    # sections.jsonl: semua kandidat bagian benar (sebelum audit) -> bahan audit_benar.py
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "sections.jsonl", "w", encoding="utf-8") as f:
        for d in pool:
            for u, b in d["secs"].items():
                f.write(json.dumps({"sec_key": f"{d['key']}|{u}", "tor_asal": d["file"], "sumber": d["src"],
                                    "checklist_id": u, "unsur": NAMA[u], "system": audit_prompt(canon, u),
                                    "user": f"{bp.ctx_text(d['ctx'])}\n\nBagian: {NAMA[u]}\n{b}"},
                                   ensure_ascii=False) + "\n")
    if args.audit:
        excl = set()
        for path in args.audit:
            excl |= bp.load_audit_exclusions(path)
        n = 0
        for d in pool:
            for u in list(d["secs"]):
                if f"{d['key']}|{u}" in excl:
                    del d["secs"][u]
                    n += 1
        print(f"Audit: {n} bagian dibuang dari kandidat benar ({len(excl)} ditandai di {len(args.audit)} file audit).")
    # hanya TOR yang punya minimal satu kelompok lengkap (kalau tidak, versi TOR-nya tidak punya baris)
    pool = [d for d in pool if any(all(u in d["secs"] for u in ch) for _, ch, _ in GROUPS)]
    for d in pool:
        d["max_chars"] = args.max_section_chars
    ratios = [float(x) for x in args.split.split(",")]
    if args.bekukan_test:
        args.frozen_test = {json.loads(l)["tor_asal"] for l in open(Path(args.bekukan_test) / "test_meta.jsonl",
                                                                     encoding="utf-8") if l.strip()}
        missing_t = args.frozen_test - {d["file"] for d in pool}
        print(f"Test dibekukan: {len(args.frozen_test)} TOR dari {args.bekukan_test}"
              + (f" | PERINGATAN {len(missing_t)} TOR test lama tidak ada di pool: {sorted(missing_t)[:3]}" if missing_t else ""))
    if args.test_asli > 0:
        spmap = split_test_asli(pool, ratios, args)
    else:
        spmap = bp.split_pool_grouped(pool, ratios, args.seed)
    rng = random.Random(args.seed)
    bp.TARGETED["I.M.3"] = {("HAPUS_VOLUME" if args.gambaran == "angka" else "HAPUS_OBJEK"): bp.dm_hapus_volume,
                            "TUKAR_DOKUMEN": bp.dm_tukar_dokumen}

    versions = []
    for split in ("train", "val", "test"):
        if split == "test" and args.bekukan_test:
            continue                                   # baris test diambil dari dataset lama (dedup --test_dari)
        sp_pool = [d for d in pool if spmap[d["key"]] == split]
        n_docs = round(args.n_docs * ratios[("train", "val", "test").index(split)])
        if split == "test" and args.test_asli > 0:
            n_docs = args.n_test or 4 * len(sp_pool)      # default: 1 LOLOS + 3 REVISI per TOR asli
        n_docs -= n_docs % 2
        use, dmg_u, dmg_m = Counter(), Counter(), defaultdict(Counter)
        if args.versi_unik and not (split == "test" and args.test_asli > 0):
            # satu TOR = satu versi LOLOS + satu versi REVISI; versi REVISI merusak satu sub-bagian di SETIAP
            # kelompok yang lengkap -> tiap kelompok menghasilkan tepat 1 baris benar + 1 baris salah yang unik
            for j, d in enumerate(sorted(sp_pool, key=lambda x: x["key"])):
                versions.append({"doc_id": f"{split}-{2 * j:04d}", "split": split, "status": "LOLOS",
                                 "orig": d, "damage": {}})
                v = {"doc_id": f"{split}-{2 * j + 1:04d}", "split": split, "status": "REVISI", "orig": d, "damage": {}}
                for group, children, _ in GROUPS:
                    if not all(x in d["secs"] for x in children):
                        continue
                    cands = sorted(children, key=lambda u: (dmg_u[u], rng.random()))
                    for uid in cands:
                        ms = dict(bp.methods_for(uid))
                        if len(children) > 1:
                            ms["HAPUS_SUBBAGIAN"] = dm_hapus_subbagian
                        order = sorted(ms, key=lambda m: (dmg_m[uid][m] / bp.WEIGHT.get(
                            m, 2.0 if m != "HAPUS_SUBBAGIAN" else 0.7), rng.random()))
                        for m in order:
                            drng = random.Random(f"{args.seed}|{v['doc_id']}|{uid}|{m}")
                            if m == "HAPUS_SUBBAGIAN":
                                r = (None, {"hint": f"Sub-bagian {NAMA[uid]} tidak ada di dalam bagian {GROUP_OF[uid]}."})
                            else:
                                r = bp.call_damage(m, ms[m], uid, d["secs"][uid], d["ctx"], d, drng, sp_pool)
                            if r:
                                v["damage"][uid] = (m, r[0], r[1])
                                dmg_u[uid] += 1
                                dmg_m[uid][m] += 1
                                break
                        if uid in v["damage"]:
                            break
                if v["damage"]:
                    versions.append(v)
            continue
        for i in range(n_docs):
            d = min(sp_pool, key=lambda x: (use[x["key"]], rng.random()))
            use[d["key"]] += 1
            status = "REVISI" if i % 2 else "LOLOS"
            if split == "test" and args.test_asli > 0:
                # TOR asli: versi LOLOS cukup satu per TOR (versi LOLOS kedua = teks identik), sisanya REVISI
                status = "LOLOS" if use[d["key"]] == 1 else "REVISI"
            v = {"doc_id": f"{split}-{i:04d}", "split": split, "status": status,
                 "orig": d, "damage": {}}
            if v["status"] == "REVISI":
                k = rng.randint(args.k_min, args.k_max)
                # hanya butir yang kelompoknya lengkap (kelompok tak lengkap tidak menjadi baris)
                avail = [u for u in CHILD_ITEMS if all(x in d["secs"] for x in
                                                        next(g for g in GROUPS if g[0] == GROUP_OF[u])[1])]
                rng.shuffle(avail)
                avail.sort(key=lambda u: dmg_u[u])
                for uid in avail:
                    if len(v["damage"]) >= k:
                        break
                    ms = dict(bp.methods_for(uid))
                    if GROUP_OF[uid] in ("Latar Belakang", "Strategi Pencapaian Keluaran"):
                        ms["HAPUS_SUBBAGIAN"] = dm_hapus_subbagian
                    order = sorted(ms, key=lambda m: (dmg_m[uid][m] / bp.WEIGHT.get(m, 2.0 if m != "HAPUS_SUBBAGIAN" else 0.7),
                                                      rng.random()))
                    for m in order:
                        drng = random.Random(f"{args.seed}|{v['doc_id']}|{uid}|{m}")
                        if m == "HAPUS_SUBBAGIAN":
                            sib = [x for x in next(g for g in GROUPS if g[0] == GROUP_OF[uid])[1] if x != uid]
                            if any(x in v["damage"] and v["damage"][x][1] is None for x in sib):
                                continue          # jangan hapus kedua sub-bagian
                            r = (None, {"hint": f"Sub-bagian {NAMA[uid]} tidak ada di dalam bagian {GROUP_OF[uid]}."})
                        else:
                            r = bp.call_damage(m, ms[m], uid, d["secs"][uid], d["ctx"], d, drng, sp_pool)
                        if r:
                            v["damage"][uid] = (m, r[0], r[1])
                            dmg_u[uid] += 1
                            dmg_m[uid][m] += 1
                            break
                if not v["damage"]:
                    v["status"] = "LOLOS"          # TOR ini tak punya butir yang bisa dirusak
            versions.append(v)
        # jaga LOLOS:REVISI = 50:50 -> ubah LOLOS berlebih menjadi REVISI pada TOR lain yang bisa dirusak
        sv = [v for v in versions if v["split"] == split]
        extra = sum(v["status"] == "LOLOS" for v in sv) - len(sv) // 2
        for v in sv:
            if extra <= 0:
                break
            if v["status"] != "LOLOS":
                continue
            d = v["orig"]
            for uid in sorted(CHILD_ITEMS, key=lambda u: dmg_u[u]):
                if not all(x in d["secs"] for x in next(g for g in GROUPS if g[0] == GROUP_OF[uid])[1]):
                    continue
                ms = dict(bp.methods_for(uid))
                for m in sorted(ms, key=lambda m: dmg_m[uid][m] / bp.WEIGHT.get(m, 2.0)):
                    drng = random.Random(f"{args.seed}|{v['doc_id']}|{uid}|{m}|ekstra")
                    r = bp.call_damage(m, ms[m], uid, d["secs"][uid], d["ctx"], d, drng, sp_pool)
                    if r:
                        v["damage"][uid] = (m, r[0], r[1]); v["status"] = "REVISI"
                        dmg_u[uid] += 1; dmg_m[uid][m] += 1
                        break
                if v["damage"]:
                    extra -= 1
                    break

    # baris per kelompok
    rows = []
    for v in versions:
        d = v["orig"]
        for group, children, parent in GROUPS:
            if not all(u in d["secs"] for u in children):
                continue
            bodies, labels, metode, hints, changed = {}, {}, {}, {}, False
            for u in children:
                if u in v["damage"]:
                    m, nb, info = v["damage"][u]
                    bodies[u], labels[u], metode[u], hints[u] = nb, False, m, info.get("hint", "")
                    changed = True
                else:
                    bodies[u], labels[u], metode[u] = d["secs"][u], True, "ASLI"
            if parent:
                labels[parent] = all(labels[u] for u in children)
                metode[parent] = "INDUK"
                if not labels[parent]:
                    bad = [NAMA[u] for u in children if not labels[u]]
                    hints[parent] = f"Sub-bagian yang tidak logis/tidak ada: {', '.join(bad)}."
            o = d["orig"].get(group)
            if o and not changed:
                utext = o["user"]                         # teks asli persis -> jawaban asli bisa dipakai
            else:
                utext = user_text(d["ctx"], group, bodies, d.get("tmpl", {}).get(group))
            rows.append({"split": v["split"], "doc_id": v["doc_id"], "doc_status": v["status"], "tor_asal": d["file"],
                         "sumber": d["src"], "group": group, "labels": {out_code(u): labels[u] for u in labels},
                         "metode": {out_code(u): metode[u] for u in metode},
                         "hints": {out_code(u): h for u, h in hints.items()},
                         "system": canon[group], "user": utext,
                         "rusak": changed, "orig_key": d["key"]})
    # train: seimbang per kelompok (baris rusak : baris utuh = 1:1); val/test: dokumen utuh
    final = []
    for split in ("train", "val", "test"):
        rs = [r for r in rows if r["split"] == split]
        if split != "train":
            final += rs
            continue
        for group, _, _ in GROUPS:
            g = [r for r in rs if r["group"] == group]
            bad = [r for r in g if not all(r["labels"].values())]
            good = [r for r in g if all(r["labels"].values()) and r["doc_status"] == "LOLOS"]
            rng.shuffle(good)
            byk = defaultdict(list)
            for r in good:
                byk[r["orig_key"]].append(r)
            spread = []                                   # round-robin antar TOR asal
            while any(byk.values()) and len(spread) < len(bad):
                for k in list(byk):
                    if byk[k] and len(spread) < len(bad):
                        spread.append(byk[k].pop())
            final += bad + spread
    # jawaban: pakai jawaban asli dataset sintetis bila isi kelompok tidak berubah
    reqs, seen = {}, Counter()
    by_doc = {d["key"]: d for d in pool}
    for r in final:
        d = by_doc[r["orig_key"]]
        o = d["orig"].get(r["group"])
        if o and not r["rusak"] and o["user"] == r["user"] and not gk.check(
                {c: o["ans"][c] for c in r["labels"]}, {"user": r["user"], "labels": r["labels"], "metode": r["metode"]}):
            r["jawaban_asli"] = {c: o["ans"][c] for c in r["labels"]}
            r["alasan_key"] = None
            continue
        h = hashlib.sha1((r["group"] + "\n" + r["user"] + json.dumps(r["labels"])).encode()).hexdigest()[:16]
        vkey = f"{h}-{seen[h] % args.alasan_variants}"
        seen[h] += 1
        r["alasan_key"] = vkey
        if vkey not in reqs:
            reqs[vkey] = {"key": vkey, "group": r["group"], "system": r["system"], "user": r["user"],
                          "labels": r["labels"], "hints": r["hints"], "metode": r["metode"]}
    with open(out / "rows.jsonl", "w", encoding="utf-8") as f:
        for r in final:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out / "alasan_requests.jsonl", "w", encoding="utf-8") as f:
        for q in reqs.values():
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    with open(out / "docs.jsonl", "w", encoding="utf-8") as f:
        for v in versions:
            f.write(json.dumps({"doc_id": v["doc_id"], "split": v["split"], "status": v["status"],
                                "tor_asal": v["orig"]["file"], "sumber": v["orig"]["src"],
                                "rusak": {out_code(u): m for u, (m, _, _) in v["damage"].items()}},
                               ensure_ascii=False) + "\n")
    report(out, pool, spmap, versions, final, reqs, rep, args)


def report(out, pool, spmap, versions, rows, reqs, rep, args):
    L = []
    p = L.append
    src = Counter(d["src"] for d in pool)
    p(f"TOR sumber: {len(pool)} ({', '.join(f'{k} {v}' for k, v in src.items())}); "
      f"split train {sum(v == 'train' for v in spmap.values())} / val {sum(v == 'val' for v in spmap.values())} / "
      f"test {sum(v == 'test' for v in spmap.values())}")
    st = Counter((v["split"], v["status"]) for v in versions)
    p("Versi TOR: " + ", ".join(f"{s}: LOLOS {st[(s, 'LOLOS')]} / REVISI {st[(s, 'REVISI')]}" for s in ("train", "val", "test")))
    p("")
    p(f"{'butir':34s} {'split':5s} {'benar':>6s} {'salah':>6s}   metode salah")
    for code in [out_code(u) for g in GROUPS for u in butir_codes(g[0])]:
        for s in ("train", "val", "test"):
            c = Counter()
            mm = Counter()
            for r in rows:
                if r["split"] == s and code in r["labels"]:
                    c[r["labels"][code]] += 1
                    if not r["labels"][code]:
                        mm[r["metode"][code]] += 1
            p(f"{code + ' ' + NAMA[KODE_IN.get(code, code)]:34s} {s:5s} {c[True]:6d} {c[False]:6d}   "
              + ", ".join(f"{k}={v}" for k, v in mm.most_common()))
    p("")
    tot = Counter(r["split"] for r in rows)
    p("Total baris kelompok: " + ", ".join(f"{k}={v}" for k, v in tot.items()) + f" (semua {len(rows)})")
    p(f"Baris yang memakai jawaban asli dataset sintetis (tanpa API): {sum(r['alasan_key'] is None for r in rows)}")
    tin = sum(bp.est_tokens(q["system"]) + bp.est_tokens(q["user"]) + 450 for q in reqs.values())
    tout = 700 * len(reqs)
    p(f"PERMINTAAN KE OPENROUTER: {len(reqs)} request | perkiraan token input ~{tin / 1e6:.2f} juta, "
      f"output ~{tout / 1e6:.2f} juta | ~${tin / 1e6 * 0.10 + tout / 1e6 * 0.50:.2f}")
    lens = sorted(bp.est_tokens(r["system"]) + bp.est_tokens(r["user"]) + 300 for r in rows)
    p(f"Panjang baris (perkiraan token): median {lens[len(lens) // 2]}, p95 {lens[int(len(lens) * .95)]}, maks {lens[-1]}")
    p("")
    p("Catatan:")
    L += ["  " + x for x in rep]
    (out / "plan_report.txt").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L[:L.index("Catatan:")]))
    print(f"(catatan lengkap: {out / 'plan_report.txt'})")


def assemble(args):
    out = Path(args.out)
    rows = [json.loads(l) for l in open(out / "rows.jsonl", encoding="utf-8")]
    al = {}
    if args.alasan:
        for l in open(args.alasan, encoding="utf-8"):
            a = json.loads(l)
            if a.get("ok"):
                al[a["key"]] = a["items"]
    miss = [r for r in rows if r["alasan_key"] and r["alasan_key"] not in al]
    if miss and not args.allow_missing:
        sys.exit(f"{len(miss)} baris belum punya alasan. Jalankan gen_alasan_kelompok.py lagi atau pakai --allow_missing.")
    missing_docs = {(r["split"], r["doc_id"]) for r in miss if r["split"] != "train"}
    rng = random.Random(args.seed)
    by = defaultdict(list)
    for r in rows:
        if (r["split"], r["doc_id"]) in missing_docs:
            continue                      # dokumen val/test harus utuh
        if r["alasan_key"] and r["alasan_key"] not in al:
            continue
        items = r["jawaban_asli"] if r["alasan_key"] is None else al[r["alasan_key"]]
        ans = {}
        for c, lab in r["labels"].items():
            it = items[c]
            ans[c] = {"logis": lab, "alasan": it["alasan"], "saran": "" if lab else it["saran"]}
        row = {"prompt": [{"role": "system", "content": r["system"]}, {"role": "user", "content": r["user"]}],
               "completion": [{"role": "assistant", "content": json.dumps(ans, ensure_ascii=False)}]}
        meta = {k: r[k] for k in ("doc_id", "doc_status", "tor_asal", "sumber", "group", "labels", "metode")}
        by[r["split"]].append((row, meta))
    for s, items in by.items():
        rng.shuffle(items)
        with open(out / f"{s}.jsonl", "w", encoding="utf-8") as f, open(out / f"{s}_meta.jsonl", "w", encoding="utf-8") as g:
            for row, meta in items:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                g.write(json.dumps(meta, ensure_ascii=False) + "\n")
        c = Counter()
        for _, m in items:
            for k, v in m["labels"].items():
                c[(k, v)] += 1
        print(f"{s}: {len(items)} baris, {len({m['doc_id'] for _, m in items})} versi TOR -> {out / (s + '.jsonl')}")
        print("   " + "  ".join(f"{k}:{c[(k, True)]}/{c[(k, False)]}" for k in sorted({k for k, _ in c})))
    if miss:
        print(f"Dibuang karena belum ada alasan: {len(miss)} baris (+ seluruh baris dari {len(missing_docs)} versi TOR val/test terkait)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan")
    a.add_argument("--sintetis", nargs="+", required=True, help="file jsonl kelompok (grok/chatgpt/haiku/gemini)")
    a.add_argument("--bahan", help="sft/bahan.jsonl (TOR asli); kosongkan untuk hanya data sintetis")
    a.add_argument("--rekap")
    a.add_argument("--audit", nargs="+", help="satu atau beberapa CSV hasil audit_benar.py")
    a.add_argument("--out", default="kelompok_out")
    a.add_argument("--n_docs", type=int, default=3000)
    a.add_argument("--k_min", type=int, default=1)
    a.add_argument("--k_max", type=int, default=3)
    a.add_argument("--split", default="0.7,0.15,0.15")
    a.add_argument("--sysprompts", help="JSON {nama kelompok: system prompt} pengganti prompt bawaan dataset tim")
    a.add_argument("--test_asli", type=float, default=0.0,
                   help="mis. 0.35: test HANYA berisi TOR asli (35%% TOR asli), val hanya TOR sintetis")
    a.add_argument("--n_test", type=int, default=0, help="jumlah versi test (default 4 x jumlah TOR asli: 1 LOLOS + 3 REVISI per TOR)")
    a.add_argument("--gambaran", choices=["angka", "objek"], default="angka",
                   help="aturan Gambaran Umum: angka = wajib angka+satuan (sesuai system prompt dataset kelompok)")
    a.add_argument("--max_section_chars", type=int, default=8000)
    a.add_argument("--trust_sintetis", action="store_true",
                   help="pakai semua bagian sintetis walau tidak lolos cek kriteria (default: dibuang)")
    a.add_argument("--alasan_variants", type=int, default=2)
    a.add_argument("--versi_unik", action="store_true",
                   help="train/val: tiap TOR tepat 1 versi LOLOS + 1 versi REVISI (rusak 1 sub-bagian per kelompok); "
                        "--n_docs diabaikan untuk train/val. Test TOR asli tetap memakai --n_test.")
    a.add_argument("--bekukan_test", help="folder dataset lama (berisi test_meta.jsonl): TOR test-nya dipaksa tetap di test "
                                         "dan tidak dibuat baris test baru; pakai test lama lewat dedup_kelompok.py --test_dari")
    a.add_argument("--seed", type=int, default=42)
    b = sub.add_parser("assemble")
    b.add_argument("--out", default="kelompok_out")
    b.add_argument("--alasan")
    b.add_argument("--allow_missing", action="store_true")
    b.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    plan(args) if args.cmd == "plan" else assemble(args)


if __name__ == "__main__":
    main()