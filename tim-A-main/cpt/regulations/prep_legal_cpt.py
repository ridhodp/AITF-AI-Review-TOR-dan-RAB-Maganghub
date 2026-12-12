# -*- coding: utf-8 -*-
"""
prep_legal_cpt.py — Tahap A (lokal, CPU) dari rencana CPT domain hukum.

Bongkar Dataset/id_regulations.db -> filter subset Nasional+telco -> format tiap
pasal jadi Markdown -> tokenisasi (tokenizer Qwen3) -> packing blok 1024 ->
campur ~30% replay dari fondasi umum -> simpan cache ter-packing yang SIAP dipakai
notebook CPT_Qwen3_4B_Legal.ipynb (jalur cache, tanpa train.jsonl).

Output: kaggle_upload/cpt_legal_cache_10M/
  train_blocks.npy          (N x 1024) legal + replay, sudah teracak
  val_ids.npy               ~150k token (legal + umum) untuk eval selama training
  test_legal_ids.npy        ~250k token hold-out legal (untuk PPL)
  test_news_ids.npy         disalin dari fondasi 10M (cek forgetting)
  test_wiki_ids.npy         disalin dari fondasi 10M
  test_socmed_ids.npy       disalin dari fondasi 10M

Dijalankan sekali di laptop; folder output diunggah ke Kaggle sebagai dataset.
"""
import json, random, shutil, sqlite3, time
from pathlib import Path

import numpy as np
from transformers import AutoTokenizer

# Konfigurasi (samakan dengan notebook)
ROOT        = Path(__file__).resolve().parent
DB_PATH     = ROOT / "Dataset" / "id_regulations.db"
FONDASI_DIR = ROOT / "hasil_cpt_indo" / "data_10M_seq1024_seed42"   # replay + test umum
TOKENIZER   = ROOT / "hasil_cpt_indo" / "adapter_cpt_indo_4b_10M"   # tokenizer Qwen3 lokal
OUT_DIR     = ROOT / "kaggle_upload" / "cpt_legal_cache_10M"

MAX_SEQ_LEN        = 1024
SEED               = 42
TRAIN_TOKENS       = 10_000_000    # token legal untuk training (scale-up round-2)
REPLAY_FRAC        = 0.30          # porsi blok replay umum relatif ke blok legal
TEST_LEGAL_TOKENS  = 250_000       # hold-out legal untuk perplexity
VAL_TOKENS         = 150_000       # val campuran (legal + umum) dipantau saat training
CHAR_PER_TOKEN     = 3.5           # perkiraan kasar utk menentukan berapa baris dibaca

# Filter subset: nasional (UU/PP/Perpres/Keppres) ATAU domain telekomunikasi
TYPE_FILTER = ("UNDANG-UNDANG", "PERATURAN PEMERINTAH",
               "PERATURAN PRESIDEN", "KEPUTUSAN PRESIDEN")
WHERE = (
    "content IS NOT NULL AND LENGTH(content) > 50 AND ("
    f"regulation_type IN ({','.join(['?'] * len(TYPE_FILTER))}) "
    "OR kg_primary_domain = 'telecommunications')"
)


# Markdown + tokenisasi (pola sama dgn cell [11] notebook)
def na(x):
    """Kosongkan nilai N/A / None / string kosong."""
    if x is None:
        return ""
    s = str(x).strip()
    return "" if s.upper() in ("N/A", "NONE", "") else s


def row_to_markdown(row):
    """Satu baris DB -> satu dokumen Markdown yang dipahami LLM."""
    rtype, body, number, year, about, chapter, article, content = row
    rtype, body, about = na(rtype), na(body), na(about)
    number, year = na(number), na(year)
    chapter, article, content = na(chapter), na(article), na(content)

    head = rtype or "PERATURAN"
    if number:
        head += f" Nomor {number}"
    if year:
        head += f" Tahun {year}"
    lines = [f"# {head}"]
    if about:
        lines.append(f"**Tentang:** {about}")
    if body:
        lines.append(f"**Ditetapkan oleh:** {body}")
    sub = " — ".join(p for p in (chapter, article) if p)
    if sub:
        lines.append(f"**{sub}**")
    lines.append("")           # baris kosong -> pemisah heading/isi
    lines.append(content)
    return "\n".join(lines)


def tokenize_stream(tokenizer, texts, eos_id, desc=""):
    """Tokenisasi per batch -> satu array int32 (dokumen dipisah EOS)."""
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

# Baca baris DB sesuai daftar id (batch), urutkan agar 1 regulasi berdekatan
COLS = ("regulation_type, enacting_body, regulation_number, year, about, "
        "chapter, article, content")


def read_markdown_until(con, ids, token_budget, tokenizer, eos_id, desc):
    """Baca id bertahap, ubah ke Markdown, berhenti saat perkiraan token >= budget.
    Mengembalikan (array_token_ids, jumlah_id_terpakai)."""
    cur = con.cursor()
    collected_ids, acc_chars = [], 0.0
    target_chars = token_budget * CHAR_PER_TOKEN * 1.15   # over-sample sedikit
    BATCH = 2000
    used = 0
    texts = []
    for start in range(0, len(ids), BATCH):
        chunk = ids[start:start + BATCH]
        q = (f"SELECT id, {COLS} FROM regulations "
             f"WHERE id IN ({','.join(['?'] * len(chunk))})")
        rows = cur.execute(q, chunk).fetchall()
        # urutkan agar pasal dari regulasi sama berdekatan (koherensi)
        rows.sort(key=lambda r: (str(r[1]), str(r[2]), str(r[3]), str(r[4]),
                                 str(r[6]), r[0]))
        for r in rows:
            md = row_to_markdown(r[1:])
            texts.append(md)
            acc_chars += len(md)
            used += 1
        if acc_chars >= target_chars:
            break
    ids_arr = tokenize_stream(tokenizer, texts, eos_id, desc)
    return ids_arr, used

# Main
def main():
    assert DB_PATH.exists(), f"DB tidak ditemukan: {DB_PATH}"
    assert FONDASI_DIR.exists(), f"Folder fondasi tidak ada: {FONDASI_DIR}"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Tokenizer dari {TOKENIZER}")
    tokenizer = AutoTokenizer.from_pretrained(str(TOKENIZER))
    eos_id = tokenizer.eos_token_id
    print(f"EOS = {eos_id!r} ({tokenizer.eos_token})\n")

    con = sqlite3.connect(str(DB_PATH))
    cur = con.cursor()

    # 1) ambil semua id subset, lalu acak
    print("1) Ambil id subset (nasional + telco) ...")
    t0 = time.time()
    all_ids = [r[0] for r in cur.execute(
        f"SELECT id FROM regulations WHERE {WHERE}", TYPE_FILTER)]
    print(f"   {len(all_ids):,} baris cocok ({time.time() - t0:.0f} dtk)")
    rng = random.Random(SEED)
    rng.shuffle(all_ids)

    # 2) partisi disjoint: test -> val -> train (perkiraan jumlah id dari token)
    def n_rows_for(tokens):   # perkiraan jumlah baris utk sekian token
        return int(tokens * CHAR_PER_TOKEN / 1234 * 1.3) + 50
    n_test = n_rows_for(TEST_LEGAL_TOKENS)
    n_val  = n_rows_for(VAL_TOKENS // 2)          # separuh val dari legal
    test_pool = all_ids[:n_test]
    val_pool  = all_ids[n_test:n_test + n_val]
    train_pool = all_ids[n_test + n_val:]
    print(f"   partisi -> test {len(test_pool):,} | val {len(val_pool):,} "
          f"| train pool {len(train_pool):,}\n")

    # 3) TRAIN legal -> blok
    print("2) Baca + tokenisasi TRAIN legal ...")
    train_ids, used = read_markdown_until(
        con, train_pool, TRAIN_TOKENS, tokenizer, eos_id, "train legal")
    n_legal_blocks = round(TRAIN_TOKENS / MAX_SEQ_LEN)
    legal_blocks = to_blocks(train_ids, n_blocks=n_legal_blocks)
    print(f"   legal_blocks = {legal_blocks.shape} (dari {used:,} baris)\n")

    # 4) REPLAY dari fondasi umum
    print("3) Campur replay data umum ...")
    gen_blocks = np.load(FONDASI_DIR / "train_blocks.npy")
    n_replay = min(int(n_legal_blocks * REPLAY_FRAC), len(gen_blocks))
    ridx = np.random.default_rng(SEED).choice(len(gen_blocks), n_replay, replace=False)
    replay_blocks = gen_blocks[ridx]
    train_blocks = np.concatenate([legal_blocks, replay_blocks])
    np.random.default_rng(SEED).shuffle(train_blocks)
    np.save(OUT_DIR / "train_blocks.npy", train_blocks)
    print(f"   replay {replay_blocks.shape[0]:,} blok (dari umum {len(gen_blocks):,})")
    print(f"   train_blocks TOTAL = {train_blocks.shape} "
          f"= {train_blocks.size:,} token\n")

    # 5) TEST legal
    print("4) Test legal hold-out ...")
    test_ids, _ = read_markdown_until(
        con, test_pool, TEST_LEGAL_TOKENS, tokenizer, eos_id, "test legal")
    test_ids = test_ids[:TEST_LEGAL_TOKENS]
    np.save(OUT_DIR / "test_legal_ids.npy", test_ids)
    print(f"   test_legal_ids = {test_ids.shape}\n")

    # 6) VAL campuran (legal + umum)
    print("5) Val campuran (legal + umum) ...")
    val_legal, _ = read_markdown_until(
        con, val_pool, VAL_TOKENS // 2, tokenizer, eos_id, "val legal")
    val_legal = val_legal[:VAL_TOKENS // 2]
    gen_val = np.load(FONDASI_DIR / "val_ids.npy")[:VAL_TOKENS // 2]
    val_ids = np.concatenate([val_legal, gen_val.astype(np.int32)])
    np.save(OUT_DIR / "val_ids.npy", val_ids)
    print(f"   val_ids = {val_ids.shape} (legal {len(val_legal):,} + umum {len(gen_val):,})\n")

    # 7) salin test umum (cek forgetting)
    print("6) Salin test umum (news/wiki/socmed) ...")
    for s in ("news", "wiki", "socmed"):
        src = FONDASI_DIR / f"test_{s}_ids.npy"
        shutil.copy(src, OUT_DIR / f"test_{s}_ids.npy")
        print(f"   {s}: {np.load(src).shape}")
    con.close()

    # 8) verifikasi
    print("\nVERIFIKASI")
    tb = np.load(OUT_DIR / "train_blocks.npy")
    assert tb.shape[1] == MAX_SEQ_LEN, tb.shape
    print(f"train_blocks: {tb.shape}  ({tb.size:,} token)")
    print("\n--- decode blok #0 (200 token pertama) ---")
    print(tokenizer.decode(tb[0][:200]))
    print("\n--- file di output ---")
    for p in sorted(OUT_DIR.iterdir()):
        print(f"   {p.name:24s} {p.stat().st_size/1024:,.0f} KB")
    print(f"\nSelesai. Upload folder ini ke Kaggle: {OUT_DIR}")


if __name__ == "__main__":
    main()
