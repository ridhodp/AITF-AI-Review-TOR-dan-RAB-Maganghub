# -*- coding: utf-8 -*-
"""
prep_kominfo_cpt.py — Round-3 (mini): CPT khusus Peraturan Menteri Komunikasi
dan Informatika/Digital, dari dataset HF horelulus/ID_REG_Parsed.

Bongkar dataset HF -> filter baris yang Regulation Name menyebut Menteri
Komunikasi/Informatika/Digital/Kominfo -> validasi ketat Nomor+Tahun (buang yang
rusak/OCR-noise) -> kelompokkan per regulasi -> format Markdown -> tokenisasi ->
packing blok 1024 -> campur replay dari DUA sumber (umum + legal round-2, karena
round ini MELANJUTKAN adapter round-2 dan harus menjaga kemampuan keduanya).

Output: kaggle_upload/cpt_kominfo_cache/
  train_blocks.npy          (N x 1024) kominfo + replay umum + replay legal, teracak
  val_ids.npy                campuran kominfo + umum untuk eval selama training
  test_kominfo_ids.npy       hold-out kominfo (PPL)
  test_legal_ids.npy         disalin dari round-2 (cek forgetting legal nasional)
  test_news/wiki/socmed_ids.npy  disalin dari fondasi (cek forgetting umum)

Dijalankan sekali di laptop; folder output diunggah ke Kaggle sebagai dataset.
"""
import os, random, re, shutil, time
from pathlib import Path

os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parent / "Dataset" / "hf_cache"))

import numpy as np
from datasets import load_dataset
from transformers import AutoTokenizer

# Konfigurasi
ROOT        = Path(__file__).resolve().parent
TOKENIZER   = ROOT / "hasil_cpt_indo" / "adapter_cpt_indo_4b_10M"
GENERAL_DIR = ROOT / "hasil_cpt_indo" / "data_10M_seq1024_seed42"      # replay umum + test umum
LEGAL_DIR   = ROOT / "kaggle_upload" / "cpt_legal_cache_10M"           # replay legal round-2 + test legal
OUT_DIR     = ROOT / "kaggle_upload" / "cpt_kominfo_cache"

MAX_SEQ_LEN     = 1024
SEED            = 42
REPLAY_FRAC_GEN = 0.15     # replay umum ~15% dari blok kominfo
REPLAY_FRAC_LEG = 0.15     # replay legal round-2 ~15% dari blok kominfo (total ~30%)
TEST_FRAC       = 0.12     # porsi regulasi unik utk test (hold-out)
VAL_FRAC        = 0.06     # porsi regulasi unik utk val
CHAR_PER_TOKEN  = 3.5

KOMINFO_PAT = re.compile(r"MENTERI.*(KOMUNIKASI|INFORMATIKA|DIGITAL)|KOMINFO|KOMDIGI")
NUM_OK  = re.compile(r"^\d{1,4}$")
YEAR_OK = re.compile(r"^(19|20)\d{2}$")
norm = lambda s: re.sub(r"\s+", " ", (s or "")).strip().upper()


def canonical_name(matched_text):
    """Hindari membawa typo OCR ke Markdown: pakai label kanonik bersih."""
    if "DIGITAL" in matched_text:
        return "PERATURAN MENTERI KOMUNIKASI DAN DIGITAL"
    return "PERATURAN MENTERI KOMUNIKASI DAN INFORMATIKA"


def row_to_markdown(reg_name, number, year, about, chapter, article, content):
    head = f"# {reg_name} Nomor {number} Tahun {year}"
    lines = [head]
    about = (about or "").strip()
    if about:
        lines.append(f"**Tentang:** {about}")
    chapter, article = (chapter or "").strip(), (article or "").strip()
    sub = " — ".join(p for p in (chapter, article) if p and p.upper() != "N/A")
    if sub:
        lines.append(f"**{sub}**")
    lines.append("")
    lines.append(content or "")
    return "\n".join(lines)


def tokenize_stream(tokenizer, texts, eos_id, desc=""):
    parts = []
    t0 = time.time()
    for i in range(0, len(texts), 512):
        for ids in tokenizer(texts[i:i + 512], add_special_tokens=False)["input_ids"]:
            parts.append(np.asarray(ids + [eos_id], dtype=np.int32))
    out = np.concatenate(parts) if parts else np.zeros(0, np.int32)
    print(f"    tokenisasi {desc}: {len(texts):,} dok -> {len(out):,} token "
          f"({time.time() - t0:.0f} dtk)")
    return out


def to_blocks(ids, n_blocks=None):
    n = len(ids) // MAX_SEQ_LEN
    if n_blocks is not None:
        assert n >= n_blocks, f"token kurang: butuh {n_blocks} blok, ada {n}"
        n = n_blocks
    return ids[:n * MAX_SEQ_LEN].reshape(n, MAX_SEQ_LEN)


def main():
    assert GENERAL_DIR.exists(), f"Folder fondasi umum tidak ada: {GENERAL_DIR}"
    assert LEGAL_DIR.exists(), f"Folder cache legal round-2 tidak ada: {LEGAL_DIR}"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Tokenizer dari {TOKENIZER}")
    tokenizer = AutoTokenizer.from_pretrained(str(TOKENIZER))
    eos_id = tokenizer.eos_token_id

    print("1) Muat dataset horelulus/ID_REG_Parsed ...")
    ds = load_dataset("horelulus/ID_REG_Parsed")["train"]
    names = ds["Regulation Name"]

    print("2) Filter Kominfo + validasi Nomor/Tahun ...")
    rows = []   # (reg_name_kanonik, number, year, about, chapter, article, content)
    for i, n in enumerate(names):
        nn = norm(n)
        m = KOMINFO_PAT.search(nn)
        if not m:
            continue
        r = ds[i]
        number, year = (r["Regulation Number"] or "").strip(), (r["Year"] or "").strip()
        if not (NUM_OK.match(number) and YEAR_OK.match(year) and 2000 <= int(year) <= 2026):
            continue
        rows.append((canonical_name(nn), number, year, r["About"], r["Chapter"], r["Article"],
                     r["Content"], i))   # i = urutan asli, utk sorting dalam 1 regulasi
    print(f"   {len(rows):,} baris lolos (dari {len(names):,} total baris dataset)\n")

    # 3) kelompokkan per regulasi unik, urutkan isi sesuai urutan asli dataset
    regs = {}
    for name, number, year, about, chapter, article, content, orig_idx in rows:
        key = (number, year)
        regs.setdefault(key, []).append((orig_idx, name, about, chapter, article, content))
    for key in regs:
        regs[key].sort(key=lambda t: t[0])
    print(f"   {len(regs)} regulasi unik\n")

    # 4) split disjoint per regulasi (bukan per baris, supaya tidak bocor)
    keys = sorted(regs.keys())
    rng = random.Random(SEED)
    rng.shuffle(keys)
    n_test = max(1, round(len(keys) * TEST_FRAC))
    n_val  = max(1, round(len(keys) * VAL_FRAC))
    test_keys = set(keys[:n_test])
    val_keys  = set(keys[n_test:n_test + n_val])
    train_keys = set(keys[n_test + n_val:])
    print(f"   split regulasi -> train {len(train_keys)} | val {len(val_keys)} | test {len(test_keys)}\n")

    def build_docs(key_set):
        docs = []
        for key in keys:
            if key not in key_set:
                continue
            number, year = key
            parts = [row_to_markdown(name, number, year, about, chapter, article, content)
                     for _, name, about, chapter, article, content in regs[key]]
            docs.append("\n\n".join(parts))
        return docs

    print("3) Tokenisasi TRAIN kominfo ...")
    train_docs = build_docs(train_keys)
    train_ids = tokenize_stream(tokenizer, train_docs, eos_id, "train kominfo")
    kominfo_blocks = to_blocks(train_ids)
    print(f"   kominfo_blocks = {kominfo_blocks.shape}\n")

    print("4) Campur replay umum + replay legal round-2 ...")
    gen_blocks = np.load(GENERAL_DIR / "train_blocks.npy")
    leg_blocks = np.load(LEGAL_DIR / "train_blocks.npy")
    n_kom = len(kominfo_blocks)
    n_replay_gen = min(int(n_kom * REPLAY_FRAC_GEN), len(gen_blocks))
    n_replay_leg = min(int(n_kom * REPLAY_FRAC_LEG), len(leg_blocks))
    rgen = np.random.default_rng(SEED).choice(len(gen_blocks), n_replay_gen, replace=False)
    rleg = np.random.default_rng(SEED + 1).choice(len(leg_blocks), n_replay_leg, replace=False)
    train_blocks = np.concatenate([kominfo_blocks, gen_blocks[rgen], leg_blocks[rleg]])
    np.random.default_rng(SEED).shuffle(train_blocks)
    np.save(OUT_DIR / "train_blocks.npy", train_blocks)
    print(f"   replay umum {n_replay_gen:,} blok | replay legal {n_replay_leg:,} blok")
    print(f"   train_blocks TOTAL = {train_blocks.shape} = {train_blocks.size:,} token\n")

    print("5) Test + val kominfo ...")
    test_docs = build_docs(test_keys)
    test_ids = tokenize_stream(tokenizer, test_docs, eos_id, "test kominfo")
    np.save(OUT_DIR / "test_kominfo_ids.npy", test_ids)
    val_docs = build_docs(val_keys)
    val_kom_ids = tokenize_stream(tokenizer, val_docs, eos_id, "val kominfo")
    gen_val = np.load(GENERAL_DIR / "val_ids.npy")[:len(val_kom_ids)]
    val_ids = np.concatenate([val_kom_ids, gen_val.astype(np.int32)])
    np.save(OUT_DIR / "val_ids.npy", val_ids)
    print(f"   test_kominfo_ids = {test_ids.shape} | val_ids = {val_ids.shape}\n")

    print("6) Salin test legal (round-2) + test umum (fondasi) utk cek forgetting ...")
    shutil.copy(LEGAL_DIR / "test_legal_ids.npy", OUT_DIR / "test_legal_ids.npy")
    for s in ("news", "wiki", "socmed"):
        shutil.copy(GENERAL_DIR / f"test_{s}_ids.npy", OUT_DIR / f"test_{s}_ids.npy")

    print("\nVERIFIKASI")
    tb = np.load(OUT_DIR / "train_blocks.npy")
    assert tb.shape[1] == MAX_SEQ_LEN
    print(f"train_blocks: {tb.shape} ({tb.size:,} token)")
    # cari & tampilkan 1 blok kominfo utk verifikasi format Markdown
    for i in range(len(tb)):
        txt = tokenizer.decode(tb[i][:250])
        if "MENTERI KOMUNIKASI" in txt:
            print("\n--- contoh blok kominfo ---")
            print(txt)
            break
    print("\n--- file di output ---")
    for p in sorted(OUT_DIR.iterdir()):
        print(f"   {p.name:24s} {p.stat().st_size/1024:,.0f} KB")
    print(f"\nSelesai. Upload folder ini ke Kaggle: {OUT_DIR}")


if __name__ == "__main__":
    main()
