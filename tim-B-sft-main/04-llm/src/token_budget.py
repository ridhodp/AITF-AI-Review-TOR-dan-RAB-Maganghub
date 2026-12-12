"""Distribusi token per pertanyaan (bagian tim kita: II.A.1, II.B.1 6 unsur, II.B.2, K1-K4) dan simulasi ambang jendela.

Pemakaian: python token_budget.py <tokenizer.json> <out_dir> <dir_tor_json> [<dir_tor_json> ...]
Tiap dir berisi TOR hasil ekstraksi ({document_id, sections[{bagian, teks}]}).
Keluar: <out_dir>/token_budget.json (angka mentah) dan token_budget.md (tabel).
"""
import glob, json, math, os, re, sys, statistics
from tokenizers import Tokenizer

# Pemetaan bagian = SECTION_MAP (build_tor_experiment.py) + usulan dok. 20: Sampul untuk WHERE, K4 sama dengan K3.
MAP = {
    "II.A.1": ["sampul", "dasar hukum", "gambaran umum|latar belakang$", r"\bkpi\b"],
    "WHAT": ["sampul", "gambaran umum", "ruang lingkup|coverage"],
    "WHY": ["dasar hukum", "gambaran umum"],
    "WHO": ["penerima manfaat"],
    "WHEN": ["timeline|workplan|kurun waktu|tahapan dan waktu", "strategi pencapaian"],
    "WHERE": ["sampul", "gambaran umum", "strategi pencapaian|metode pelaksanaan", "ruang lingkup|coverage"],
    "HOW": ["strategi pencapaian|metode pelaksanaan"],
    "II.B.2": ["manajemen ris"],
    "K1": ["sampul", "dasar hukum", "ruang lingkup|coverage", "biaya dan sumber"],
    "K2": ["sampul", "dasar hukum", "gambaran umum", r"\bkpi\b", "biaya dan sumber"],
    "K3": ["sampul", "gambaran umum", "ruang lingkup|coverage", r"\bkpi\b"],
}
MAP["K4"] = MAP["K3"]
# Usulan pemetaan luas (2026-11-20): menangkap judul bab yang bervariasi (judul_variasi v9 dan TOR asli).
MAP_LUAS = {**MAP,
    "WHY": ["dasar hukum|landasan|yuridis|regulasi|pijakan|latar belakang|dasar pemikiran|pendahuluan", "gambaran umum"],
    "WHO": ["penerima manfaat|sasaran|kelompok penerima|pengguna|manfaat"],
    "WHEN": ["timeline|workplan|kurun waktu|tahapan|jadwal|waktu pelaksanaan", "strategi pencapaian"],
    "HOW": ["strategi pencapaian|metode|mekanisme|pelaksanaan kegiatan|cara pelaksanaan"],
    "II.B.2": ["risiko"]}
if os.environ.get("MAP") == "luas":
    MAP = MAP_LUAS
# Token tetap per panggilan di luar evidence TOR (diukur dari prompt v8.1 smoke dan jawaban guru, lihat ukur_overhead()).
ACUAN = {"II.A.1": 1200, "K1": 1000, "K2": 1000, "K3": 1000, "K4": 1000}
BUDGETS = [1000, 1500, 2000, 3000, 4000, 5000, 6000, 8000, 10000, 12000, 16000]


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(math.ceil(p / 100 * len(xs))) - 1)] if xs else 0


def windows(lens, b):
    """Greedy: bagian berurutan dimasukkan ke jendela <= b; bagian > b dipecah."""
    n, cur = 0, 0
    for L in lens:
        if L > b:
            if cur: n, cur = n + 1, 0
            n += math.ceil(L / b)
        elif cur + L > b:
            n, cur = n + 1, L
        else:
            cur += L
    return n + (1 if cur else 0)


def main():
    tok = Tokenizer.from_file(sys.argv[1]); out = sys.argv[2]; dirs = sys.argv[3:]
    T = lambda s: len(tok.encode(s).ids)
    res = {}
    for d in dirs:
        name = os.path.basename(os.path.normpath(d.rstrip("/").replace("/docs", "")))
        rows = []
        for p in sorted(glob.glob(os.path.join(d, "*.json"))):
            doc = json.load(open(p))
            secs = [(s["bagian"].lower(), T(s["teks"])) for s in doc["sections"]]
            r = {"id": doc.get("document_id", os.path.basename(p)), "total": sum(n for _, n in secs), "q": {}}
            for q, pats in MAP.items():
                lens = [n for b, n in secs if any(re.search(pt, b) for pt in pats)]
                r["q"][q] = lens
            rows.append(r)
        res[name] = rows
        print(name, len(rows), "dok", flush=True)
    json.dump(res, open(os.path.join(out, "token_budget.json"), "w"))

    md = ["# Distribusi token per pertanyaan (tokenizer Qwen2.5)", ""]
    for name, rows in res.items():
        tot = [r["total"] for r in rows]
        md += [f"## {name} ({len(rows)} TOR)", "",
               f"TOR utuh: median {pct(tot,50)}, p90 {pct(tot,90)}, p95 {pct(tot,95)}, maks {max(tot)} token.", "",
               "| Pertanyaan | Tanpa bagian cocok | Median | p75 | p90 | p95 | p99 | Maks |", "|---|---|---|---|---|---|---|---|"]
        for q in MAP:
            xs = [sum(r["q"][q]) for r in rows if r["q"][q]]
            miss = sum(1 for r in rows if not r["q"][q]) / len(rows)
            md.append(f"| {q} | {miss:.0%} | {pct(xs,50)} | {pct(xs,75)} | {pct(xs,90)} | {pct(xs,95)} | {pct(xs,99)} | {max(xs) if xs else 0} |")
        md += ["", "### Simulasi ambang jendela B (token evidence TOR per panggilan)", "",
               "| B | % pertanyaan 1 jendela | % <=2 jendela | Maks jendela | Rata-rata panggilan per TOR* | Token diproses per TOR (median) |",
               "|---|---|---|---|---|---|"]
        for b in BUDGETS:
            w = [windows(r["q"][q], b) for r in rows for q in MAP if r["q"][q]]
            calls, toks = [], []
            for r in rows:
                c, t = 0, 0
                for q in MAP:
                    if q == "K4" or not r["q"][q]:
                        k = 1  # tanpa bagian cocok: 1 panggilan dengan fallback Top-5
                        ev = 640
                    else:
                        k = windows(r["q"][q], b); ev = sum(r["q"][q])
                    extra = 1 if k > 1 else 0  # perangkum bila lebih dari 1 jendela
                    c += k + extra
                    t += ev + k * (OVER + ACUAN.get(q, 0)) + extra * (OVER + 1200)
                calls.append(c); toks.append(t)
            md.append(f"| {b} | {sum(x==1 for x in w)/len(w):.1%} | {sum(x<=2 for x in w)/len(w):.1%} | {max(w)} | {statistics.mean(calls):.1f} | {int(statistics.median(toks))} |")
        md += ["", f"*Panggilan dihitung untuk II.A.1, 6 unsur, II.B.2, dan K1-K4 semuanya (S2 terburuk, tanpa berhenti di MATCH). Overhead tetap per panggilan {OVER} token (system + kriteria + jawaban), acuan II.A.1 1.200, acuan S2 1.000, perangkum menerima kandidat 1.200.", ""]
    open(os.path.join(out, "token_budget.md"), "w").write("\n".join(md))
    print("\n".join(md))


OVER = int(os.environ.get("OVERHEAD", "900"))
if __name__ == "__main__":
    main()
