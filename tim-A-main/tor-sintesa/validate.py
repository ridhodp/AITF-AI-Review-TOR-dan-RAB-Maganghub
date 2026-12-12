#!/usr/bin/env python3
"""
validate.py — QA otomatis dataset sintetis TOR berlabel (LOLOS | REVISI).

Lapis 1 dari tahap 6: dijalankan SEBELUM sampling manual.
Menjalankan seluruh ambang di injeksi.yaml + schema.json.

Pakai:
    python validate.py --dir .                          # cari train/dev/test.jsonl
    python validate.py --jsonl train.jsonl test.jsonl
    python validate.py --dir . --sample-n 40 --sample-out samples/
    python validate.py --dir . --report qa-report.md --strict

Exit code 0 = tidak ada ERROR, 1 = ada ERROR (WARN tidak menggagalkan).
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

# Windows: konsol cp1252 bisa menggagalkan cetakan karakter non-ASCII.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ERRORS: list[str] = []
WARNS: list[str] = []
INFO: list[str] = []


def err(msg: str) -> None:
    ERRORS.append(msg)


def warn(msg: str) -> None:
    WARNS.append(msg)


def rupiah(n) -> str:
    try:
        return f"{int(n):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(n)


# --------------------------------------------------------------------------
# IO
# --------------------------------------------------------------------------
def load_config(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_records(paths: list[Path]) -> list[dict]:
    records = []
    for path in paths:
        with path.open(encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as exc:
                    err(f"{path.name}:{lineno} JSON tidak valid: {exc}")
                    continue
                rec["__file"] = path.name
                rec["__line"] = lineno
                records.append(rec)
    return records


def discover_jsonl(directory: Path) -> list[Path]:
    found = [directory / f"{s}.jsonl" for s in ("train", "dev", "test")]
    found = [p for p in found if p.exists()]
    if not found:
        found = sorted(directory.glob("*.jsonl"))
    return found


# --------------------------------------------------------------------------
# MinHash near-duplicate (implementasi murni, tanpa dependensi eksternal)
# --------------------------------------------------------------------------
_MERSENNE = (1 << 61) - 1


def _shingles(text: str, k: int) -> set[int]:
    tokens = re.findall(r"\w+", text.lower())
    if len(tokens) < k:
        return {hash(" ".join(tokens)) & 0xFFFFFFFF}
    return {hash(" ".join(tokens[i:i + k])) & 0xFFFFFFFF for i in range(len(tokens) - k + 1)}


def _minhash(shingles: set[int], num_perm: int, seed: int) -> tuple[int, ...]:
    if not shingles:
        return tuple([0] * num_perm)
    rng = random.Random(seed)
    coeffs = [(rng.randrange(1, _MERSENNE), rng.randrange(0, _MERSENNE)) for _ in range(num_perm)]
    sig = []
    for a, b in coeffs:
        sig.append(min(((a * s + b) % _MERSENNE) for s in shingles))
    return tuple(sig)


def jaccard(a: tuple[int, ...], b: tuple[int, ...]) -> float:
    if not a or not b:
        return 0.0
    return sum(1 for x, y in zip(a, b) if x == y) / len(a)


def find_near_duplicates(records: list[dict], cfg: dict) -> list[tuple]:
    qa = cfg["qa"]
    num_perm, k = qa["minhash_num_perm"], qa["shingle_k"]
    threshold = qa["kemiripan_maks_jaccard"]

    sigs = []
    for i, rec in enumerate(records):
        sh = _shingles(rec.get("teks", ""), k)
        sigs.append((i, _minhash(sh, num_perm, seed=i + 1)))

    # LSH banding sederhana supaya tidak O(n^2) penuh
    bands = 16
    rows = max(1, num_perm // bands)
    buckets: dict[tuple, list[int]] = defaultdict(list)
    for idx, sig in sigs:
        for b in range(bands):
            key = (b, hash(sig[b * rows:(b + 1) * rows]))
            buckets[key].append(idx)

    pairs = set()
    for members in buckets.values():
        if len(members) < 2:
            continue
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                pairs.add((min(members[i], members[j]), max(members[i], members[j])))

    # Pasangan satu basis_id memang mirip by-design (varian basis yang sama,
    # masking identik) — dilaporkan sebagai INFO, bukan ERROR.
    hits, intra = [], []
    sig_map = dict(sigs)
    for i, j in pairs:
        sim = jaccard(sig_map[i], sig_map[j])
        if sim <= threshold:
            continue
        a, b = records[i], records[j]
        ba = (a.get("meta") or {}).get("basis_id")
        bb = (b.get("meta") or {}).get("basis_id")
        if ba and ba == bb:
            intra.append((sim, a, b))
        else:
            hits.append((sim, a, b))
    for sim, a, b in intra[:10]:
        INFO.append(f"kemiripan intra-basis {sim:.3f}: {a.get('id')} ~ {b.get('id')} (varian satu basis, wajar)")
    if len(intra) > 10:
        INFO.append(f"... dan {len(intra) - 10} pasangan intra-basis lainnya")
    return sorted(hits, key=lambda t: -t[0])


# --------------------------------------------------------------------------
# Cek per record
# --------------------------------------------------------------------------
PLACEHOLDER_PATTERNS = {
    "TIDAK_LENGKAP", "-", "belum diisi", "TBD", "N/A",
}


def check_record(rec: dict, cfg: dict) -> None:
    rid = rec.get("id", f"<{rec.get('__file')}:{rec.get('__line')}>")
    label = rec.get("label")
    defect_codes = {d.get("kode") for d in rec.get("defect", [])}
    defect_by_code = defaultdict(list)
    for d in rec.get("defect", []):
        defect_by_code[d.get("kode")].append(d)

    # --- katalog defect dikenal & mode cocok ---
    katalog = {d["kode"]: d for d in cfg["defect"]}
    for d in rec.get("defect", []):
        kode = d.get("kode")
        if kode not in katalog:
            err(f"[{rid}] defect '{kode}' tidak ada di katalog injeksi.yaml")
        elif d.get("mode") != katalog[kode]["mode"]:
            warn(f"[{rid}] defect '{kode}' mode '{d.get('mode')}' != katalog '{katalog[kode]['mode']}'")

    # --- unsur: kode vs key, status vs isi ---
    unsur = rec.get("unsur", {})
    for key, slot in unsur.items():
        if slot.get("kode") != key:
            err(f"[{rid}] unsur key '{key}' != kode '{slot.get('kode')}'")
        isi = (slot.get("isi") or "").strip()
        status = slot.get("status")
        if status == "TERISI" and not isi:
            err(f"[{rid}] unsur {key} status TERISI tapi isi kosong")
        if status == "TERISI" and isi in PLACEHOLDER_PATTERNS:
            err(f"[{rid}] unsur {key} status TERISI tapi isi placeholder ('{isi}')")
        if status == "PLACEHOLDER" and isi not in PLACEHOLDER_PATTERNS:
            warn(f"[{rid}] unsur {key} status PLACEHOLDER tapi isi '{isi[:40]}' bukan pola placeholder standar")

    # slot wajib hilang -> harus ada defect yang menjelaskan
    wajib = {s["kode"] for s in cfg["unsur"]["slot"] if s.get("wajib", cfg["unsur"]["default_wajib"])}
    hilang = wajib - set(unsur.keys())
    if hilang:
        if "HAPUS_UNSUR" in defect_codes:
            INFO.append(f"[{rid}] slot wajib hilang {sorted(hilang)} (by design, defect HAPUS_UNSUR)")
        elif "HAPUS_KURUN_WAKTU" in defect_codes and hilang <= {"04"}:
            INFO.append(f"[{rid}] slot 04 hilang (by design, defect HAPUS_KURUN_WAKTU)")
        elif {"HAPUS_DASAR_HUKUM", "HAPUS_KURUN_WAKTU"} & defect_codes:
            warn(f"[{rid}] slot wajib hilang {sorted(hilang)} dijelaskan defect sub-bagian "
                 f"{sorted({'HAPUS_DASAR_HUKUM', 'HAPUS_KURUN_WAKTU'} & defect_codes)} — cek apakah maksudnya sub-bagian saja")
        else:
            err(f"[{rid}] slot wajib hilang {sorted(hilang)} tapi tidak ada defect HAPUS_* yang menjelaskan")

    # --- RAB ---
    rab = rec.get("rab") or {}
    total, items = rab.get("total"), rab.get("mata_anggaran") or []
    jumlah_sum = sum(int(i.get("jumlah", 0)) for i in items)

    # Defect yang MEMANG memutus penjumlahan: RAB_TIDAK_TERJUMLAH (sengaja
    # dirusak), MATA_ANGGARAN_HILANG (baris hilang, total header tetap),
    # CACAT_TIPIS_DIGIT (rab.total digeser satu digit). Ketiganya dikecualikan
    # dari cek sum; defect lain tidak boleh memutus penjumlahan.
    kode_pemutus_jumlah = {"RAB_TIDAK_TERJUMLAH", "MATA_ANGGARAN_HILANG", "CACAT_TIPIS_DIGIT"}
    if not (kode_pemutus_jumlah & defect_codes) and total is not None and items:
        if jumlah_sum != total:
            err(f"[{rid}] sum(mata_anggaran)={rupiah(jumlah_sum)} != rab.total={rupiah(total)} "
                f"tapi tidak ada defect RAB_TIDAK_TERJUMLAH")

    if "MATA_ANGGARAN_HILANG" not in defect_codes and items:
        min_rows = katalog.get("MATA_ANGGARAN_HILANG", {}).get("params", {}).get("baris_minimal_tersisa", 3)
        if len(items) < min_rows:
            warn(f"[{rid}] hanya {len(items)} baris mata anggaran (minimum {min_rows})")

    for idx, item in enumerate(items):
        vol, harga, jml = item.get("volume"), item.get("harga_satuan"), item.get("jumlah")
        if None in (vol, harga, jml):
            continue
        if "RAB_TIDAK_TERJUMLAH" not in defect_codes and "CACAT_TIPIS_DIGIT" not in defect_codes:
            if abs(round(float(vol) * int(harga)) - int(jml)) > 0:
                err(f"[{rid}] baris RAB #{idx}: volume*harga_satuan != jumlah")

        plafon = cfg["rab"]["batas_harga_satuan"]["satuan_default"]
        for khusus in cfg["rab"]["batas_harga_satuan"]["satuan_khusus"]:
            if item.get("satuan") == khusus["satuan"]:
                plafon = khusus["plafon"]
                break
        if int(harga) > plafon and "HARGA_SATUAN_MELEBIHI_PLAFON" not in defect_codes:
            err(f"[{rid}] baris RAB #{idx}: harga_satuan {rupiah(harga)} > plafon {rupiah(plafon)} "
                f"tanpa defect HARGA_SATUAN_MELEBIHI_PLAFON")

        if "KODE_AKUN_TIDAK_VALID" not in defect_codes:
            valid = cfg["rab"]["kode_akun_valid"]
            if valid and item.get("kode_akun") not in valid:
                err(f"[{rid}] baris RAB #{idx}: kode_akun '{item.get('kode_akun')}' tidak ada di register BAS")

    # --- label vs defect ---
    if label == "LOLOS":
        if rec.get("defect"):
            err(f"[{rid}] label LOLOS tapi ada {len(rec['defect'])} defect")
        if rec.get("catatan_revisi") is not None:
            err(f"[{rid}] label LOLOS tapi catatan_revisi terisi (harus null)")
        for key, slot in unsur.items():
            if slot.get("status") != "TERISI":
                err(f"[{rid}] label LOLOS tapi unsur {key} status {slot.get('status')}")
    elif label == "REVISI":
        if not rec.get("defect"):
            err(f"[{rid}] label REVISI tapi defect kosong")

        catatan = rec.get("catatan_revisi") or ""
        qa = cfg["qa"]
        if len(catatan.strip()) < qa["catatan_revisi_min_karakter"]:
            err(f"[{rid}] catatan_revisi terlalu pendek (<{qa['catatan_revisi_min_karakter']} karakter)")
        if qa.get("catatan_revisi_wajib_sebut_angka"):
            for d in rec.get("defect", []):
                baru = d.get("nilai_baru")
                if isinstance(baru, (int, float)) and not isinstance(baru, bool):
                    polos = str(int(baru))
                    terformat = rupiah(baru)
                    if polos not in catatan and terformat not in catatan:
                        err(f"[{rid}] catatan_revisi tidak menyebut nilai_baru "
                            f"{terformat} dari defect {d.get('kode')}")

    # --- meta ---
    meta = rec.get("meta") or {}
    if not meta.get("basis_id"):
        err(f"[{rid}] meta.basis_id kosong (wajib, menentukan split)")
    if not meta.get("generator"):
        warn(f"[{rid}] meta.generator kosong (jejak reproducibility)")


# --------------------------------------------------------------------------
# Cek lintas record
# --------------------------------------------------------------------------
def check_split_leakage(records: list[dict]) -> None:
    basis_splits: dict[str, set] = defaultdict(set)
    for rec in records:
        meta = rec.get("meta") or {}
        basis, split = meta.get("basis_id"), meta.get("split")
        if basis and split:
            basis_splits[basis].add(split)
    leaked = {b: s for b, s in basis_splits.items() if len(s) > 1}
    for basis, splits in leaked.items():
        err(f"KEBOCORAN SPLIT: basis_id '{basis}' muncul di {sorted(splits)}")
    INFO.append(f"basis_id unik: {len(basis_splits)} (tanpa kebocoran split: {not leaked})")


def check_balance(records: list[dict], cfg: dict) -> None:
    target = cfg["label"]["rasio_target"]
    tol = cfg["label"]["toleransi_persen"] / 100.0
    total_target = sum(target.values())

    def report(scope: str, subset: list[dict]) -> None:
        if not subset:
            warn(f"{scope}: tidak ada record")
            return
        counts = Counter(r.get("label") for r in subset)
        n = len(subset)
        rasio = {k: counts.get(k, 0) / n for k in target}
        target_share = {k: v / total_target for k, v in target.items()}
        dev = max(abs(rasio[k] - target_share[k]) for k in target)
        line = " | ".join(f"{k}={counts.get(k, 0)} ({rasio[k]:.1%})" for k in target)
        min_n = cfg["qa"].get("min_n_untuk_cek_rasio", 0)
        if n < min_n:
            INFO.append(f"{scope}: n={n} < {min_n} — rasio tidak diuji (granularitas 1/{n} "
                        f"lebih kasar dari toleransi {tol:.0%}); {line}")
            return
        INFO.append(f"{scope}: n={n} | {line} | deviasi maks {dev:.1%}")
        if dev > tol:
            err(f"{scope}: rasio {line} menyimpang {dev:.1%} dari target {target} (toleransi {tol:.0%})")

    report("GLOBAL", records)
    by_split = defaultdict(list)
    for rec in records:
        by_split[(rec.get("meta") or {}).get("split", "?")].append(rec)
    for split, subset in sorted(by_split.items()):
        report(f"split:{split}", subset)


def check_defect_coverage(records: list[dict], cfg: dict) -> None:
    revisi = [r for r in records if r.get("label") == "REVISI"]
    counts = Counter(d.get("kode") for r in revisi for d in r.get("defect", []))
    for d in cfg["defect"]:
        kode = d["kode"]
        c = counts.get(kode, 0)
        INFO.append(f"coverage {kode}: {c} (target >= {d['minimal_per_dataset']})")
        if c == 0:
            warn(f"defect '{kode}' tidak terwakili sama sekali di dataset")
        elif c < d["minimal_per_dataset"]:
            if len(records) >= cfg["coverage"]["berlaku_mulai_n"]:
                err(f"defect '{kode}' hanya {c} record, target {d['minimal_per_dataset']}")
            else:
                warn(f"defect '{kode}' {c} record < target {d['minimal_per_dataset']} "
                     f"(n dataset {len(records)} < {cfg['coverage']['berlaku_mulai_n']}, belum menggagalkan)")

    terwakili = sum(1 for d in cfg["defect"] if counts.get(d["kode"], 0) > 0)
    minimal = cfg["coverage"]["tipe_cacat_minimal_terwakili"]
    if terwakili < minimal:
        warn(f"hanya {terwakili} tipe defect terwakili (minimal {minimal})")

    # cacat ganda: REVISI dengan >1 defect
    multi = sum(1 for r in revisi if len(r.get("defect", [])) > 1)
    INFO.append(f"REVISI multi-defect: {multi} ({multi / len(revisi):.1%} dari REVISI)" if revisi else "REVISI: 0")
    if revisi and multi / len(revisi) > 0.35:
        warn(f"{multi / len(revisi):.1%} record REVISI punya >1 defect — model bisa belajar pola gabungan, bukan tiap cacat")


def check_pii(records: list[dict], cfg: dict) -> None:
    patterns = [(p["nama"], re.compile(p["regex"])) for p in cfg["qa"]["pii_pattern"]]
    terlarang = cfg["qa"].get("pii_nama_terlarang") or []
    hits = Counter()
    for rec in records:
        blob = (rec.get("teks") or "") + "\n" + (rec.get("catatan_revisi") or "")
        for nama, rx in patterns:
            for m in rx.finditer(blob):
                hits[f"{nama}:{m.group(0)}"] += 1
        for nama in terlarang:
            if nama and nama.lower() in blob.lower():
                hits[f"nama_terlarang:{nama}"] += 1
    for key, c in hits.most_common(20):
        err(f"PII terdeteksi {c}x: {key}")
    if not hits:
        INFO.append("scan PII: bersih")


def check_teks_panjang(records: list[dict]) -> None:
    lengths = sorted(len(r.get("teks") or "") for r in records)
    if not lengths:
        return
    n = len(lengths)
    INFO.append(f"panjang teks (karakter): min {lengths[0]}, median {lengths[n // 2]}, maks {lengths[-1]}")
    if lengths[0] < 200:
        warn(f"ada record dengan teks sangat pendek ({lengths[0]} karakter) — cek ekstraksi")


# --------------------------------------------------------------------------
# Sampling manual (blind) untuk tahap 6 lapis 2
# --------------------------------------------------------------------------
def write_sample(records: list[dict], n: int, outdir: Path, seed: int) -> None:
    """Sampling blind terstratifikasi: separuh LOLOS, separuh REVISI
    (REVISI diusahakan mencakup setiap kode defect)."""
    outdir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    per_kelas = max(1, n // 2)

    def ambil(pool: list[dict], jumlah: int) -> list[dict]:
        rng.shuffle(pool)
        return pool[:jumlah]

    sample = ambil([r for r in records if r.get("label") == "LOLOS"], per_kelas)

    revisi_pool = [r for r in records if r.get("label") == "REVISI"]
    per_kode: dict[str, list[dict]] = defaultdict(list)
    for r in revisi_pool:
        per_kode[r["defect"][0]["kode"]].append(r)

    kuota = max(1, per_kelas // max(1, len(per_kode)))
    revisi_sample: list[dict] = []
    for kode in sorted(per_kode):
        revisi_sample.extend(ambil(per_kode[kode], kuota))

    # top-up: lengkapi kuota REVISI dari sisa pool (tanpa duplikat)
    terpilih = {r.get("id") for r in revisi_sample}
    sisa = [r for r in revisi_pool if r.get("id") not in terpilih]
    revisi_sample.extend(ambil(sisa, max(0, per_kelas - len(revisi_sample))))
    revisi_sample = revisi_sample[:per_kelas]

    sample.extend(revisi_sample)
    rng.shuffle(sample)

    blind = outdir / "sampling-blind.csv"
    key = outdir / "sampling-kunci.csv"
    with blind.open("w", newline="", encoding="utf-8") as fb, \
            key.open("w", newline="", encoding="utf-8") as fk:
        wb = csv.writer(fb)
        wk = csv.writer(fk)
        wb.writerow(["no", "id", "teks", "anotator_1", "anotator_2", "catatan_anotator"])
        wk.writerow(["no", "id", "label_asli", "defect_kode", "lokasi", "nilai_asli", "nilai_baru"])
        for i, rec in enumerate(sample, 1):
            wb.writerow([i, rec.get("id"), (rec.get("teks") or "")[:20000], "", "", ""])
            d = (rec.get("defect") or [{}])[0]
            wk.writerow([i, rec.get("id"), rec.get("label"), d.get("kode", ""),
                         d.get("lokasi", ""), d.get("nilai_asli", ""), d.get("nilai_baru", "")])

    INFO.append(f"sampling blind: {len(sample)} record -> {blind}")
    INFO.append(f"kunci jawaban (jangan dibuka anotator): {key}")
    INFO.append(f"  LOLOS={sum(1 for r in sample if r.get('label') == 'LOLOS')}, "
                f"REVISI={sum(1 for r in sample if r.get('label') == 'REVISI')}")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="QA dataset sintetis TOR berlabel")
    ap.add_argument("--dir", type=Path, default=None, help="direktori berisi train/dev/test.jsonl")
    ap.add_argument("--jsonl", type=Path, nargs="*", default=None, help="file JSONL eksplisit")
    ap.add_argument("--config", type=Path, default=Path(__file__).with_name("injeksi.yaml"))
    ap.add_argument("--schema", type=Path, default=Path(__file__).with_name("schema.json"))
    ap.add_argument("--sample-n", type=int, default=0, help="buat sampling manual blind sebanyak N")
    ap.add_argument("--sample-out", type=Path, default=Path("samples"))
    ap.add_argument("--report", type=Path, default=None, help="tulis laporan markdown ke path ini")
    ap.add_argument("--strict", action="store_true", help="WARN juga menggagalkan (exit 1)")
    args = ap.parse_args()

    cfg = load_config(args.config)
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    paths = args.jsonl if args.jsonl else discover_jsonl(args.dir or Path("."))
    if not paths:
        print("Tidak ada file JSONL ditemukan.", file=sys.stderr)
        return 2

    records = load_records(paths)
    if not records:
        print("Dataset kosong.", file=sys.stderr)
        return 2

    INFO.append(f"file: {', '.join(p.name for p in paths)}")
    INFO.append(f"total record: {len(records)}")

    # 1. schema
    schema_bad = 0
    for rec in records:
        clean = {k: v for k, v in rec.items() if not k.startswith("__")}
        for e in validator.iter_errors(clean):
            schema_bad += 1
            lokasi = "/".join(str(p) for p in e.absolute_path) or "(root)"
            err(f"[{rec.get('id', rec['__file'] + ':' + str(rec['__line']))}] schema: {lokasi}: {e.message}")
            if schema_bad > 40:
                break
        if schema_bad > 40:
            err("... error schema dipotong (lebih dari 40)")
            break
    if schema_bad == 0:
        INFO.append("schema: 100% record lolos")

    # 2. per record
    for rec in records:
        check_record(rec, cfg)

    # 3. lintas record
    check_split_leakage(records)
    check_balance(records, cfg)
    check_defect_coverage(records, cfg)
    check_pii(records, cfg)
    check_teks_panjang(records)

    # 4. near-duplicate
    dupes = find_near_duplicates(records, cfg)
    if dupes:
        for sim, a, b in dupes[:20]:
            err(f"NEAR-DUPLICATE {sim:.3f}: {a.get('id')} ({a.get('meta', {}).get('split')}) "
                f"~ {b.get('id')} ({b.get('meta', {}).get('split')})")
    else:
        INFO.append(f"near-duplicate >{cfg['qa']['kemiripan_maks_jaccard']}: tidak ada")

    # 5. sampling manual
    if args.sample_n:
        write_sample(records, args.sample_n, args.sample_out, cfg["split"]["seed"])

    # 6. laporan
    lines = ["# Laporan QA dataset sintetis TOR berlabel", ""]
    lines += [f"## ERROR ({len(ERRORS)})", ""] + ([f"- {m}" for m in ERRORS] or ["- tidak ada"])
    lines += ["", f"## WARNING ({len(WARNS)})", ""] + ([f"- {m}" for m in WARNS] or ["- tidak ada"])
    lines += ["", f"## INFO ({len(INFO)})", ""] + [f"- {m}" for m in INFO]
    lines += ["", "## Kriteria selesai", "",
              f"- schema lolos: {'YA' if schema_bad == 0 else 'TIDAK'}",
              f"- rasio dalam toleransi: {'YA' if not any('menyimpang' in e for e in ERRORS) else 'TIDAK'}",
              f"- tanpa near-duplicate: {'YA' if not any('NEAR-DUPLICATE' in e for e in ERRORS) else 'TIDAK'}",
              f"- tanpa kebocoran split: {'YA' if not any('KEBOCORAN SPLIT' in e for e in ERRORS) else 'TIDAK'}",
              f"- tanpa PII: {'YA' if not any('PII terdeteksi' in e for e in ERRORS) else 'TIDAK'}",
              "- agreement manual (κ >= 0.8): DIUKUR TERPISAH lewat sampling-blind.csv"]
    laporan = "\n".join(lines)

    print(laporan)
    if args.report:
        args.report.write_text(laporan, encoding="utf-8")
        print(f"\n[laporan ditulis ke {args.report}]")

    if ERRORS:
        return 1
    if args.strict and WARNS:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
