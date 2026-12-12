"""Bangun AITF_LLM_v6_sft.ipynb (SFT penilai S1 + S2, prompt v8.4, gaya notebook Tim 1)."""
import json, os

cells = []
md = lambda s: cells.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n")})
code = lambda s: cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md("""
# SFT Penilai TOR (Screening 1 + Screening 2, prompt v8.4): Qwen3 + LoRA, Google Colab A100

Notebook ini membaca dataset SFT v8.4 dari Google Drive AITF (`01-data/sft_v84`), menjalankan EDA, melatih Qwen3 + LoRA dengan format **prompt-completion** (loss hanya di jawaban), lalu mengevaluasi di set test.

- **S1**: satu checklist per baris → `{"bukti":[{id,bagian,isi}],"alasan","lolos","saran"}`
- **S2**: kategori RO → `{"ciri":{K1..K3:{ada,bukti}},"alasan","kategori"}`
- Sumber baris: `asli` (jawaban guru), `perturb/` (TOR dirusak, label pasti), `augment/` (para/acak/alih, hanya train/val). Test tidak diaugmentasi.

**Sebelum mulai**
1. Runtime → Change runtime type → **A100 GPU**.
2. Di Drive, tambahkan pintasan folder AITF ke *My Drive* (klik kanan folder → *Organize* → *Add shortcut*), lalu sesuaikan `DATA_DIR` di bagian 2.
3. (opsional) Simpan `HF_TOKEN` di Secrets.
4. Jalankan dari atas. Bagian 1-4 (EDA) tidak butuh GPU besar.

Hasil (checkpoint, adapter LoRA, prediksi, metrik) disimpan di `OUT_DIR` di Drive. Bila sesi putus: jalankan ulang bagian 1-3, 5, 6, lalu sel training (lanjut dari checkpoint).
""")

md("## 1. Mount Google Drive, cek GPU & instal library")
code("""
from google.colab import drive
drive.mount("/content/drive")
!nvidia-smi --query-gpu=name,memory.total --format=csv
""")
code("""
!pip uninstall -y torchao
!pip install -q -U "transformers>=4.51" "trl>=0.19" "peft>=0.15" accelerate datasets liger-kernel
""")
code("""
import os
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
import json, gc, math, re, time, random, hashlib
from collections import Counter, defaultdict
import torch, transformers, trl, peft
import pandas as pd
import matplotlib.pyplot as plt
pd.set_option("display.max_colwidth", 120)
print("torch", torch.__version__, "| transformers", transformers.__version__, "| trl", trl.__version__, "| peft", peft.__version__)
if torch.cuda.is_available():
    print("GPU:", torch.cuda.get_device_name(0), f"{torch.cuda.get_device_properties(0).total_memory/1e9:.0f} GB", "| bf16:", torch.cuda.is_bf16_supported())
else:
    print("PERINGATAN: GPU tidak terdeteksi. EDA tetap bisa jalan, training butuh A100.")
try:
    import liger_kernel  # noqa: F401
    HAS_LIGER = True
except Exception:
    HAS_LIGER = False
print("liger-kernel:", HAS_LIGER)
""")

md("## 2. Konfigurasi\n\nUbah path & hyperparameter di sini saja.")
code("""
DATA_DIR = "/content/drive/MyDrive/AITF/01-data/sft_v84"     # folder sft_v84 di Drive AITF (lewat pintasan My Drive)
OUT_DIR  = "/content/drive/MyDrive/AITF_train/qwen3-v84-lora" # hasil training (aman bila sesi putus)
os.makedirs(OUT_DIR, exist_ok=True)

try:
    from google.colab import userdata
    os.environ["HF_TOKEN"] = userdata.get("HF_TOKEN"); print("HF token terpasang")
except Exception as e:
    print("HF token tidak diset (opsional):", str(e)[:80])

MODEL_ID = "Qwen/Qwen3-4B-Instruct-2507"   # sama dengan Tim 1; alternatif hasil ablation: "Qwen/Qwen3-8B" (thinking mati)
USE_PERTURB = True          # contoh NOT_PASS dari TOR yang dirusak (label pasti)
USE_AUGMENT = True          # para/acak/alih (train/val saja)
AUG_MAX_PER_SRC = 2         # varian augmentasi maksimal per baris sumber (kurangi bila takut menghafal)
MAX_LEN = 4096              # input v8.4 maks ~2.000 token evidence + prompt; yang melebihi dibuang dari train/val
EPOCHS = 2
LR = 2e-4
BATCH = 4
GRAD_ACCUM = 4              # batch efektif 16
LORA_R, LORA_ALPHA, LORA_DROPOUT = 16, 32, 0.05
VAL_SUBSET = 400
EVAL_EVERY = 100
SEED = 42
MAX_NEW_TOKENS = 768
GEN_BATCH = 16
USE_LIGER = HAS_LIGER
TEST_LIMIT = None           # mis. 200 untuk evaluasi cepat

for s in ("train", "val", "test"):
    for d in ("", "perturb/", "augment/"):
        p = f"{DATA_DIR}/{d}{s}.jsonl"
        print(f"{d}{s}.jsonl".ljust(22), "OK" if os.path.exists(p) else "-")
""")

md("""
## 3. Muat data dan ubah ke format prompt-completion

File di Drive berformat `{"messages":[system,user,assistant],"meta":{...}}`. Di sini diubah menjadi `{"prompt":[system,user],"completion":[assistant]}` (sama dengan Tim 1) dan `meta` disimpan terpisah.
""")
code("""
SPLITS = ("train", "val", "test")

def load_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]

def to_pc(r, sumber):
    m = r["messages"]; meta = dict(r["meta"]); meta["asal"] = sumber
    a = json.loads(m[2]["content"])
    meta["label"] = a["lolos"] if meta["kind"] == "S1" else a["kategori"]
    return {"prompt": m[:2], "completion": m[2:], "_meta": meta}

rows = {}
for s in SPLITS:
    rs = [to_pc(r, "asli") for r in load_jsonl(f"{DATA_DIR}/{s}.jsonl")]
    if USE_PERTURB:
        rs += [to_pc(r, "perturb") for r in load_jsonl(f"{DATA_DIR}/perturb/{s}.jsonl")]
    if USE_AUGMENT and s != "test":
        aug, per = [], Counter()
        for r in load_jsonl(f"{DATA_DIR}/augment/{s}.jsonl"):
            src = r["meta"].get("sumber_baris")
            if per[src] < AUG_MAX_PER_SRC:
                per[src] += 1; aug.append(to_pc(r, "augment"))
        rs += aug
    rows[s] = rs
    print(f"{s:5s} {len(rs):6d} baris", dict(Counter(r["_meta"]["asal"] for r in rs)))
""")

md("## 4. EDA\n### 4.1 Ukuran per split, tugas, dan asal baris")
code("""
df = pd.DataFrame([{**{k: r["_meta"].get(k) for k in ("kind", "kode", "gaya", "varian", "asal", "family", "doc")}, "split": s,
                    "label": str(r["_meta"]["label"])} for s in SPLITS for r in rows[s]])
df["sumber_tor"] = df["family"].str.startswith("R-").map({True: "asli", False: "sintetis v9"})
display(pd.crosstab([df["kind"], df["asal"]], df["split"], margins=True))
display(pd.crosstab(df["sumber_tor"], df["split"], margins=True))
display(df.groupby("split")[["doc", "family"]].nunique().rename(columns={"doc": "TOR", "family": "keluarga"}))
""")
md("### 4.2 Distribusi label\nS1: lolos (True) / tidak (False) per checklist. S2: kategori K1-K4.")
code("""
s1 = df[df.kind == "S1"]
tab = s1.pivot_table(index="kode", columns=["split", "label"], aggfunc="size", fill_value=0)
display(tab)
fig, ax = plt.subplots(1, 2, figsize=(16, 4))
s1[s1.split == "train"].groupby(["kode", "label"]).size().unstack(fill_value=0).plot.barh(stacked=True, ax=ax[0], color=["#D85A30", "#1D9E75"])
ax[0].set_title("S1 train: label per checklist")
df[df.kind == "S2"].groupby(["split", "label"]).size().unstack(fill_value=0).plot.bar(ax=ax[1]); ax[1].set_title("S2: kategori per split")
plt.tight_layout(); plt.show()
""")
md("### 4.3 Gaya input dan varian\n`peta` = bab dipilih lewat pemetaan judul; `ret` = Top-5 retrieval. Varian: asli / para / tambahan (checklist baru) / rusak / aug_*.")
code("""
display(pd.crosstab([df["gaya"]], df["split"], margins=True))
display(pd.crosstab([df["varian"]], df["split"], margins=True))
""")
md("### 4.4 Panjang token (tokenizer model)\nBaris > MAX_LEN dibuang dari train/val (tidak dipotong).")
code("""
from transformers import AutoTokenizer
tok = AutoTokenizer.from_pretrained(MODEL_ID)
if tok.pad_token is None:
    tok.pad_token = tok.eos_token

for s in SPLITS:
    for r in rows[s]:
        r["_len"] = len(tok(tok.apply_chat_template(r["prompt"] + r["completion"], tokenize=False), add_special_tokens=False)["input_ids"])
        r["_len_out"] = len(tok(r["completion"][0]["content"], add_special_tokens=False)["input_ids"])
stat = []
for s in SPLITS:
    L = pd.Series([r["_len"] for r in rows[s]]); O = pd.Series([r["_len_out"] for r in rows[s]])
    stat.append({"split": s, "median": int(L.median()), "p95": int(L.quantile(.95)), "maks": int(L.max()),
                 f"> MAX_LEN ({MAX_LEN})": int((L > MAX_LEN).sum()), "jawaban median": int(O.median()), "jawaban maks": int(O.max())})
display(pd.DataFrame(stat))
if max(r["_len_out"] for s in SPLITS for r in rows[s]) > MAX_NEW_TOKENS:
    print(f"PERINGATAN: ada jawaban gold > MAX_NEW_TOKENS ({MAX_NEW_TOKENS})")
plt.figure(figsize=(8, 3))
for s in SPLITS:
    plt.hist([r["_len"] for r in rows[s]], bins=60, alpha=.55, label=s)
plt.title("Panjang total per baris (token)"); plt.legend(); plt.show()
""")
md("""
### 4.5 Kualitas jawaban (verifier v8.4)
Semua harus 0: JSON rusak, id bukti tidak ada di evidence, isi bukti tidak ada di teks (<50% kata), lolos=true tanpa bukti T*, saran tidak konsisten, kategori S2 tidak sesuai urutan, kata yang membocorkan cara data dibuat.
""")
code("""
EVID = re.compile(r'<e id="([TR]\\d+)" s="([^"]*)"[^>]*>(.*?)</e>', re.S)
words = lambda t: set(re.findall(r"[a-z]{4,}", str(t).casefold()))
BAN = re.compile(r"catatan pembuat|pembuat data|dihapus|sintetis|dirusak|\\blabel\\b", re.I)
URUT = ["K1", "K2", "K3"]

def cek_bukti(b, ev):
    e = ev.get(b.get("id"))
    if e is None: return "id bukti tidak ada"
    w = words(b.get("isi", ""))
    if len(w) >= 4 and len(w & words(e[1] + " " + e[0])) / len(w) < 0.5: return "isi bukti tidak ada di teks"
    return None

def verify(r):
    err = []
    try:
        a = json.loads(r["completion"][0]["content"])
    except Exception:
        return ["json rusak"], None
    ev = {i: (s, t) for i, s, t in EVID.findall(r["prompt"][1]["content"])}
    if r["_meta"]["kind"] == "S1":
        err += [x for x in (cek_bukti(b, ev) for b in a.get("bukti", [])) if x]
        if a.get("lolos") is True and not any(str(b.get("id", "")).startswith("T") for b in a.get("bukti", [])): err.append("lolos tanpa bukti T*")
        if (a.get("lolos") is False) != bool(str(a.get("saran", "")).strip()): err.append("saran tidak konsisten")
    else:
        for k, c in a.get("ciri", {}).items():
            err += [x for x in (cek_bukti(b, ev) for b in c.get("bukti", [])) if x]
        exp = next((k for k in URUT if a["ciri"].get(k, {}).get("ada")), "K4")
        if a.get("kategori") != exp: err.append("kategori tidak sesuai urutan")
    if BAN.search(json.dumps(a, ensure_ascii=False)): err.append("kata terlarang")
    return err, a

qc = []
for s in SPLITS:
    c = Counter()
    for r in rows[s]:
        e, _ = verify(r); c.update(e)
    qc.append({"split": s, **c})
display(pd.DataFrame(qc).fillna(0))
""")
md("### 4.6 Cek kebocoran antar split\nSplit dibagi per keluarga TOR: keluarga yang sama tidak boleh muncul di dua split.")
code("""
fam = {s: {r["_meta"]["family"] for r in rows[s]} for s in SPLITS}
for a, b in (("train", "val"), ("train", "test"), ("val", "test")):
    print(f"keluarga sama {a}-{b}: {len(fam[a] & fam[b])}")
""")
md("### 4.7 Contoh data")
code("""
def show(r, n_user=1500):
    m = r["_meta"]
    print(f"[{m['kind']} {m['kode']}] {m['doc']} | gaya {m['gaya']} | varian {m['varian']} | asal {m['asal']} | label {m['label']}")
    print("-" * 100); print(r["prompt"][1]["content"][:n_user])
    print("-" * 100); print(json.dumps(json.loads(r["completion"][0]["content"]), ensure_ascii=False, indent=1)); print("=" * 100)

rng = random.Random(SEED)
show(rng.choice([r for r in rows["train"] if r["_meta"]["kind"] == "S1" and r["_meta"]["label"] is True]))
show(rng.choice([r for r in rows["train"] if r["_meta"]["kind"] == "S1" and r["_meta"]["label"] is False]))
show(rng.choice([r for r in rows["train"] if r["_meta"]["kind"] == "S2"]))
print("System prompt S1:\\n", next(r for r in rows["train"] if r["_meta"]["kind"] == "S1")["prompt"][0]["content"])
""")

md("## 5. Siapkan dataset training")
code("""
from datasets import Dataset
for s in ("train", "val"):
    n0 = len(rows[s]); rows[s] = [r for r in rows[s] if r["_len"] <= MAX_LEN]
    if len(rows[s]) < n0: print(f"PERINGATAN: {n0 - len(rows[s])} baris {s} > MAX_LEN dibuang")

to_ds = lambda rs: Dataset.from_list([{"prompt": r["prompt"], "completion": r["completion"]} for r in rs])
by = defaultdict(list)
for r in rows["val"]:
    by[(r["_meta"]["kind"], r["_meta"]["asal"])].append(r)
per = max(1, VAL_SUBSET // max(1, len(by)))
rng = random.Random(SEED)
val_small = [x for k in sorted(by) for x in rng.sample(by[k], min(per, len(by[k])))]
train_ds, val_ds = to_ds(rows["train"]).shuffle(seed=SEED), to_ds(val_small)
print(f"train {len(train_ds)} baris | val (eval_loss) {len(val_ds)} baris")
""")

md("## 6. Model, LoRA & trainer (bf16, A100)")
code("""
from transformers import AutoModelForCausalLM
from peft import LoraConfig
from trl import SFTConfig, SFTTrainer

def load_base():
    kw = dict(attn_implementation="sdpa", device_map={"": 0})
    try:
        m = AutoModelForCausalLM.from_pretrained(MODEL_ID, dtype=torch.bfloat16, **kw)
    except TypeError:
        m = AutoModelForCausalLM.from_pretrained(MODEL_ID, torch_dtype=torch.bfloat16, **kw)
    m.config.use_cache = False
    return m

lora_cfg = LoraConfig(r=LORA_R, lora_alpha=LORA_ALPHA, lora_dropout=LORA_DROPOUT, target_modules="all-linear", task_type="CAUSAL_LM", bias="none")
STEPS_PER_EPOCH = math.ceil(len(train_ds) / (BATCH * GRAD_ACCUM)); TOTAL_STEPS = STEPS_PER_EPOCH * EPOCHS
print("langkah per epoch:", STEPS_PER_EPOCH, "| total:", TOTAL_STEPS)

def make_config(**over):
    want = dict(output_dir=OUT_DIR, num_train_epochs=EPOCHS, per_device_train_batch_size=BATCH, per_device_eval_batch_size=BATCH,
                gradient_accumulation_steps=GRAD_ACCUM, learning_rate=LR, lr_scheduler_type="cosine", warmup_ratio=0.05, weight_decay=0.0,
                bf16=True, fp16=False, gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
                logging_steps=10, eval_strategy="steps", eval_steps=EVAL_EVERY, save_strategy="steps", save_steps=EVAL_EVERY, save_total_limit=2,
                load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
                max_length=MAX_LEN, completion_only_loss=True, use_liger_kernel=USE_LIGER, report_to="none", seed=SEED)
    want.update(over)
    import inspect
    ok = set(inspect.signature(SFTConfig.__init__).parameters)
    return SFTConfig(**{k: v for k, v in want.items() if k in ok})

def make_trainer(model, cfg, tr, ev=None):
    return SFTTrainer(model=model, args=cfg, train_dataset=tr, eval_dataset=ev, processing_class=tok, peft_config=lora_cfg)
""")
md("### 6.1 Smoke test (wajib sekali)\nMelatih 3 langkah dengan baris terpanjang. Kalau OOM: `BATCH = 2`, `GRAD_ACCUM = 8`.")
code("""
torch.cuda.reset_peak_memory_stats()
model = load_base()
longest = sorted(rows["train"], key=lambda r: -r["_len"])[: BATCH * 3]
smoke = make_trainer(model, make_config(output_dir="/content/smoke", max_steps=3, gradient_accumulation_steps=1, eval_strategy="no",
                                         save_strategy="no", load_best_model_at_end=False, logging_steps=1), to_ds(longest))
t0 = time.time(); smoke.train(); dt = (time.time() - t0) / 3
mean_len = sum(r["_len"] for r in rows["train"]) / len(rows["train"])
print(f"SMOKE TEST OK - puncak memori {torch.cuda.max_memory_allocated()/1e9:.1f} GB, {dt:.1f} detik/langkah")
print(f"Perkiraan kasar training penuh: ~{dt * (mean_len / longest[0]['_len']) * GRAD_ACCUM * TOTAL_STEPS / 60:.0f} menit")
b = smoke.train_dataset[0]
if "completion_mask" in b:
    print("token yang dihitung loss:", sum(b["completion_mask"]), "dari", len(b["input_ids"]))
del smoke, model; gc.collect(); torch.cuda.empty_cache()
""")
md("### 6.2 Training penuh")
code("""
torch.cuda.reset_peak_memory_stats()
model = load_base()
trainer = make_trainer(model, make_config(), train_ds, val_ds)
has_ckpt = any(d.startswith("checkpoint-") for d in os.listdir(OUT_DIR))
t0 = time.time(); trainer.train(resume_from_checkpoint=True if has_ckpt else None)
print(f"selesai dalam {(time.time()-t0)/60:.0f} menit; puncak memori {torch.cuda.max_memory_allocated()/1e9:.1f} GB")
ADAPTER_DIR = f"{OUT_DIR}/final_adapter"
trainer.model.save_pretrained(ADAPTER_DIR); tok.save_pretrained(ADAPTER_DIR)
print("adapter disimpan ke", ADAPTER_DIR)
""")
code("""
hist = pd.DataFrame(trainer.state.log_history); hist.to_csv(f"{OUT_DIR}/log_history.csv", index=False)
ax = hist.dropna(subset=["loss"]).plot(x="step", y="loss", figsize=(10, 3))
hist.dropna(subset=["eval_loss"]).plot(x="step", y="eval_loss", ax=ax); plt.show()
""")

md("""
## 7. Evaluasi di test set

Jawaban dibangkitkan untuk setiap baris test (greedy), lalu dinilai:
- **Format**: JSON valid dan lolos verifier (bukti benar-benar dari evidence).
- **S1**: akurasi, balanced accuracy, recall tidak lolos (per checklist dan total). Baris dengan beberapa jendela digabung per TOR+checklist: lolos bila salah satu jendela lolos.
- **S2**: akurasi kategori dan matriks kebingungan K1-K4 (gabungan jendela: kode pertama yang ada).
""")
code("""
from peft import PeftModel
try:
    model
except NameError:
    model = PeftModel.from_pretrained(load_base(), f"{OUT_DIR}/final_adapter")
model.eval(); model.config.use_cache = True; tok.padding_side = "left"

test = rows["test"][:TEST_LIMIT] if TEST_LIMIT else rows["test"]
preds = []
for i in range(0, len(test), GEN_BATCH):
    batch = test[i:i + GEN_BATCH]
    texts = [tok.apply_chat_template(r["prompt"], tokenize=False, add_generation_prompt=True) for r in batch]
    enc = tok(texts, return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
    with torch.no_grad():
        out = model.generate(**enc, max_new_tokens=MAX_NEW_TOKENS, do_sample=False, pad_token_id=tok.pad_token_id)
    preds += tok.batch_decode(out[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)
    print(f"{len(preds)}/{len(test)}", end="\\r")
with open(f"{OUT_DIR}/pred_test.jsonl", "w") as f:
    for r, p in zip(test, preds):
        f.write(json.dumps({"meta": r["_meta"], "pred": p}, ensure_ascii=False) + "\\n")
""")
code("""
from sklearn.metrics import balanced_accuracy_score, confusion_matrix

def parse(t):
    t = re.sub(r"^```(?:json)?|```$", "", t.strip(), flags=re.M).strip(); i, j = t.find("{"), t.rfind("}")
    try: return json.loads(t[i:j + 1])
    except Exception: return None

res = []
for r, p in zip(test, preds):
    a = parse(p); fake = {"prompt": r["prompt"], "completion": [{"content": json.dumps(a) if a else "x"}], "_meta": r["_meta"]}
    err, _ = verify(fake) if a else (["json rusak"], None)
    m = r["_meta"]
    pv = (a.get("lolos") if m["kind"] == "S1" else a.get("kategori")) if a else None
    res.append({**{k: m[k] for k in ("kind", "kode", "doc", "gaya", "varian", "asal")}, "jendela": tuple(m["jendela"]),
                "gold": m["label"], "pred": pv, "json_ok": a is not None, "verifier_ok": not err,
                "ciri": {k: (a or {}).get("ciri", {}).get(k, {}).get("ada", False) for k in URUT} if m["kind"] == "S2" else None})
R = pd.DataFrame(res)
print("JSON valid:", f"{R.json_ok.mean():.1%}", "| lolos verifier:", f"{R.verifier_ok.mean():.1%}")

g = R.assign(key=R.doc + "|" + R.kode + "|" + R.gaya + "|" + R.varian)
S1 = g[g.kind == "S1"].groupby(["key", "kode"]).agg(gold=("gold", "any"), pred=("pred", lambda x: any(v is True for v in x))).reset_index()
S1["gold"] = S1.gold.astype(bool)
rec_np = ((~S1.pred) & (~S1.gold)).sum() / max(1, (~S1.gold).sum())
print(f"S1 ({len(S1)} butir) akurasi {(S1.gold == S1.pred).mean():.1%} | balanced acc {balanced_accuracy_score(S1.gold, S1.pred):.1%} | recall tidak lolos {rec_np:.1%}")
display(S1.groupby("kode").apply(lambda d: pd.Series({"n": len(d), "akurasi": (d.gold == d.pred).mean(),
        "recall_tidak_lolos": ((~d.pred) & (~d.gold)).sum() / max(1, (~d.gold).sum())})).round(3))

s2 = g[g.kind == "S2"]
if len(s2):
    S2 = s2.groupby("key").agg(gold=("gold", lambda x: min(x, key=(URUT + ["K4"]).index)), ciri=("ciri", list)).reset_index()
    S2["pred"] = S2.ciri.apply(lambda cs: next((k for k in URUT if any(c and c[k] for c in cs)), "K4"))
    print(f"S2 ({len(S2)} TOR) akurasi {(S2.gold == S2.pred).mean():.1%}")
    lab = URUT + ["K4"]
    display(pd.DataFrame(confusion_matrix(S2.gold, S2.pred, labels=lab), index=[f"gold {k}" for k in lab], columns=[f"pred {k}" for k in lab]))
R.to_csv(f"{OUT_DIR}/eval_test.csv", index=False)
""")
md("### 7.1 Hasil per asal TOR (asli vs sintetis) dan per gaya input")
code("""
S1["asli"] = S1.key.str.contains("__")
display(S1.groupby("asli").apply(lambda d: pd.Series({"n": len(d), "akurasi": (d.gold == d.pred).mean()})).round(3))
display(R[R.kind == "S1"].groupby("gaya").apply(lambda d: pd.Series({"n": len(d), "verifier_ok": d.verifier_ok.mean()})).round(3))
""")

nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"gpuType": "A100", "provenance": []},
      "kernelspec": {"display_name": "Python 3", "name": "python3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 0}
for c in nb["cells"]:
    c["source"] = [l + "\n" for l in c["source"].split("\n")]
    c["source"][-1] = c["source"][-1].rstrip("\n")
out = os.path.join(os.path.dirname(__file__), "AITF_LLM_v6_sft.ipynb")
json.dump(nb, open(out, "w"), ensure_ascii=False, indent=1)
print(out, len(cells), "cell")
