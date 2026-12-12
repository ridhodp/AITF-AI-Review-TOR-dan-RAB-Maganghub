"""Bangun AITF_LLM_v7_ablation.ipynb: ablation SFT penilai TOR (S1+S2, prompt v8.4)."""
import json, os

cells = []
md = lambda s: cells.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n")})
code = lambda s: cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md("""
# Ablation SFT Penilai TOR (S1 + S2, prompt v8.4)

Pertanyaan: **data dan model mana yang paling membantu?** Semua run memakai test set yang sama (TOR asli + v9, tanpa augmentasi).

| Run | Model | Data latih | Tujuan |
|---|---|---|---|
| A0 | Qwen3-8B (thinking mati) | - (zero-shot) | baseline: model terbaik ablation v4/v5 (S1 75%, S2 59%) tanpa training |
| A1 | Qwen3-4B-Instruct-2507 | asli | efek SFT (model sama dengan Tim 1) |
| A2 | Qwen3-4B-Instruct-2507 | asli + perturb | efek contoh tidak lolos berlabel pasti |
| A3 | Qwen3-4B-Instruct-2507 | asli + perturb + augment | efek augmentasi tanpa model |
| A4 | Qwen2.5-7B-Instruct | asli + perturb + augment | pembanding 7B (kuat di S2 P2 ablation v5) |
| A5 | **Qwen3-8B** (thinking mati) | asli + perturb + augment | kandidat utama: model terbaik ablation + data lengkap |

Metrik: JSON valid, lolos verifier, S1 akurasi / balanced accuracy / recall tidak lolos (gabungan jendela), S2 akurasi K1-K4, waktu dan token.

**Cara pakai**: Runtime A100 → atur `DATA_DIR` → jalankan berurutan. `QUICK = True` untuk uji alur (~30 menit), `False` untuk hasil penuh. Hasil tiap run disimpan di Drive; run yang sudah selesai dilewati bila notebook dijalankan ulang.
""")

code("""
from google.colab import drive
drive.mount("/content/drive")
!pip -q uninstall -y torchao
!pip -q install -U "transformers>=4.51" "trl>=0.19" "peft>=0.15" accelerate datasets

import os, re, json, gc, time, math, random, html, inspect
from collections import Counter
import torch, pandas as pd, numpy as np, matplotlib.pyplot as plt
from IPython.display import display, HTML
from datasets import Dataset
from transformers import AutoTokenizer, AutoModelForCausalLM
from peft import LoraConfig, PeftModel
from trl import SFTConfig, SFTTrainer
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score, classification_report
pd.set_option("display.max_colwidth", 100); plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})

from google.colab import userdata
from huggingface_hub import login
login(token=userdata.get("HF_TOKEN"))      # simpan HF_TOKEN di Colab Secrets (ikon kunci) dan izinkan akses notebook
DATA_DIR = "/content/drive/MyDrive/AITF/01-data/sft_v84"
OUT = "/content/drive/MyDrive/AITF_train/ablation_v7"
QUICK = False
SEED, MAX_LEN, MAX_NEW, GEN_BATCH, AUG_PER = 42, 4096, 768, 16, 2
TRAIN = dict(epochs=1, lr=2e-4, batch=4, accum=4, r=16, alpha=32)
MAX_TRAIN, TEST_LIMIT = (2000, 200) if QUICK else (None, None)
RUNS = {
    "A0": ("Qwen/Qwen3-8B", None),
    "A1": ("Qwen/Qwen3-4B-Instruct-2507", {"asli"}),
    "A2": ("Qwen/Qwen3-4B-Instruct-2507", {"asli", "perturb"}),
    "A3": ("Qwen/Qwen3-4B-Instruct-2507", {"asli", "perturb", "augment"}),
    "A4": ("Qwen/Qwen2.5-7B-Instruct", {"asli", "perturb", "augment"}),
    "A5": ("Qwen/Qwen3-8B", {"asli", "perturb", "augment"}),
}
os.makedirs(OUT, exist_ok=True)
print(f"{torch.cuda.get_device_name(0)} {torch.cuda.get_device_properties(0).total_memory/1e9:.0f} GB" if torch.cuda.is_available() else "TANPA GPU")
""")

md("## 1. Data\nFile Drive berformat `messages` + `meta`; diubah ke **prompt-completion** (loss hanya di jawaban) seperti notebook Tim 1.")
code("""
def load(split, asal):
    p = f"{DATA_DIR}/{'' if asal == 'asli' else asal + '/'}{split}.jsonl"
    rs, per = [], Counter()
    for l in (open(p, encoding="utf-8") if os.path.exists(p) else []):
        r = json.loads(l); m = r["messages"]; a = json.loads(m[2]["content"])
        if asal == "augment":
            per[r["meta"]["sumber_baris"]] += 1
            if per[r["meta"]["sumber_baris"]] > AUG_PER: continue
        rs.append({"prompt": m[:2], "completion": m[2:], "meta": {**r["meta"], "asal": asal,
                   "label": a["lolos"] if r["meta"]["kind"] == "S1" else a["kategori"]}})
    return rs

D = {(s, a): load(s, a) for s in ("train", "val", "test") for a in ("asli", "perturb", "augment")}
test = D["test", "asli"] + D["test", "perturb"]
test = random.Random(SEED).sample(test, TEST_LIMIT) if TEST_LIMIT else test
df = pd.DataFrame([{**r["meta"], "split": s} for (s, a), rs in D.items() for r in rs])
df["tor"] = np.where(df.family.str.startswith("R-"), "asli", "sintetis v9")
display(pd.crosstab([df.kind, df.asal], df.split, margins=True).style.background_gradient(cmap="Greens", axis=None).set_caption("Jumlah baris per tugas, asal, split"))
display(df.groupby("split").agg(TOR=("doc", "nunique"), keluarga=("family", "nunique"), baris=("doc", "size")).style.set_caption("TOR unik per split (split per keluarga = tanpa kebocoran)"))
fam = {s: set(df[df.split == s].family) for s in ("train", "val", "test")}
print("kebocoran keluarga train-test:", len(fam["train"] & fam["test"]), "| train-val:", len(fam["train"] & fam["val"]))
""")

md("### 1.1 Duplikat, konflik label, dan kebocoran isi\nDuplikat persis (prompt sama), konflik (prompt sama tetapi label beda), dan prompt yang muncul di dua split.")
code("""
h = lambda t: hash(t)
df["h_user"] = [h(r["prompt"][1]["content"]) for rs in D.values() for r in rs]
df["h_full"] = [h(r["prompt"][1]["content"] + r["completion"][0]["content"]) for rs in D.values() for r in rs]
dup = pd.DataFrame({"split": s, "baris": len(g), "prompt_duplikat": g.h_user.duplicated().sum(), "prompt+jawaban_duplikat": g.h_full.duplicated().sum(),
                    "konflik_label": (g.groupby("h_user").label.nunique() > 1).sum()} for s, g in df.groupby("split"))
display(dup.style.set_caption("Duplikat per split (harus 0 atau sangat kecil)"))
sp = df.groupby("h_user").split.nunique()
print("prompt identik di lebih dari satu split:", int((sp > 1).sum()))
""")

md("## 2. EDA: label, gaya input, varian")
code("""
fig, ax = plt.subplots(1, 3, figsize=(17, 4.2))
s1 = df[df.kind == "S1"].assign(label=lambda d: d.label.map({True: "lolos", False: "tidak lolos"}))
s1[s1.split == "train"].groupby(["kode", "label"]).size().unstack(fill_value=0).plot.barh(stacked=True, ax=ax[0], color=["#1D9E75", "#D85A30"])
ax[0].set_title("S1 train: label per checklist")
df[df.kind == "S2"].groupby(["split", "label"]).size().unstack(fill_value=0).plot.bar(ax=ax[1], rot=0, colormap="viridis"); ax[1].set_title("S2: kategori per split")
df.groupby(["varian", "split"]).size().unstack(fill_value=0).plot.barh(ax=ax[2], stacked=True, colormap="tab20c"); ax[2].set_title("Varian baris")
plt.tight_layout(); plt.show()
display(pd.crosstab(df.gaya, df.split).style.set_caption("Gaya input: peta = pemetaan judul bab, ret = Top-5 retrieval"))
""")

md("""
## 3. Format input dan output
Satu baris = satu checklist (S1) atau satu penilaian kategori (S2) untuk satu **jendela** TOR (maks ±2.000 token evidence).
Evidence ditandai `<e id="T1" s="nama bab">` (TOR, `t="tabel"` untuk tabel) dan `<e id="R1" s="dokumen" h="hal">` (acuan). Jawaban JSON hanya boleh mengutip id yang ada.
""")
code("""
def card(r):
    e = lambda t: html.escape(t)
    u = re.sub(r'(&lt;e id=&quot;([TR]\\d+)&quot;[^&]*?&gt;)', r'<b style="color:#0b7">\\1</b>', e(r["prompt"][1]["content"]))
    u = u.replace("&lt;/e&gt;", '<b style="color:#0b7">&lt;/e&gt;</b>')
    ans = e(json.dumps(json.loads(r["completion"][0]["content"]), ensure_ascii=False, indent=1))
    m = r["meta"]; box = "border:1px solid #ccc;border-radius:8px;padding:10px;margin:6px 0;white-space:pre-wrap;font-size:12px;max-height:340px;overflow:auto"
    display(HTML(f'''<h4>{m["kind"]} {m["kode"]} · {m["doc"]} · gaya {m["gaya"]} · varian {m["varian"]} · jendela {m["jendela"][0]}/{m["jendela"][1]} · label <b>{m["label"]}</b></h4>
    <div style="{box};background:#f6f6f6"><b>SYSTEM</b>\\n{e(r["prompt"][0]["content"])}</div>
    <div style="{box}"><b>USER</b>\\n{u}</div><div style="{box};background:#eef9f3"><b>ASSISTANT (target)</b>\\n{ans}</div>'''))

pick = lambda f: random.Random(SEED).choice([r for r in D["train", "asli"] + D["train", "perturb"] + D["train", "augment"] if f(r["meta"])])
for f in (lambda m: m["kind"] == "S1" and m["label"] is True, lambda m: m["asal"] == "perturb", lambda m: m["kind"] == "S2", lambda m: m["varian"] == "aug_alih"):
    card(pick(f))
""")

md("## 4. Token: komposisi input, panjang, dan perkiraan waktu")
code("""
tok = AutoTokenizer.from_pretrained(RUNS["A1"][0])
EV = re.compile(r"<e [^>]*>(.*?)</e>", re.S)
ntok = lambda xs: [len(x) for x in tok(xs, add_special_tokens=False)["input_ids"]]
rows = [r for rs in D.values() for r in rs]
T = pd.DataFrame({"system": ntok([r["prompt"][0]["content"] for r in rows]), "user": ntok([r["prompt"][1]["content"] for r in rows]),
                  "evidence": ntok([" ".join(EV.findall(r["prompt"][1]["content"])) for r in rows]),
                  "output": ntok([r["completion"][0]["content"] for r in rows])})
T["total"] = T.system + T.user + T.output + 12
T = pd.concat([df.reset_index(drop=True)[["kind", "asal", "split"]], T], axis=1)
display(T.groupby("kind")[["system", "user", "evidence", "output", "total"]].describe(percentiles=[.5, .95]).T.round(0).style.background_gradient(cmap="Blues", axis=1).set_caption("Token per bagian (tokenizer Qwen3)"))
fig, ax = plt.subplots(1, 2, figsize=(15, 3.8))
for k, g in T.groupby("kind"): ax[0].hist(g.total, bins=60, alpha=.6, label=k)
ax[0].axvline(MAX_LEN, c="r", ls="--", label=f"MAX_LEN {MAX_LEN}"); ax[0].set_title("Total token per baris"); ax[0].legend()
T.groupby("kind")[["system", "evidence", "output"]].mean().assign(lain=lambda d: T.groupby("kind").user.mean() - d.evidence).plot.barh(stacked=True, ax=ax[1], colormap="Set2")
ax[1].set_title("Rata-rata komposisi token"); plt.tight_layout(); plt.show()
print(f"baris > MAX_LEN: {(T.total > MAX_LEN).sum()} (dibuang dari train)")

def rows_of(mix):
    rs = [r for a in mix for r in D["train", a]]
    rs = [r for r, n in zip(rs, ntok([r["prompt"][1]["content"] for r in rs])) if n + 800 <= MAX_LEN]
    return random.Random(SEED).sample(rs, min(MAX_TRAIN, len(rs))) if MAX_TRAIN else rs

size = lambda m: "4B" if "4B" in m else "8B"
TPS = {"4B": 9000, "8B": 4500}           # perkiraan token/detik training LoRA bf16 di A100 (7B/8B dianggap sama)
GPS = {"4B": 0.35, "8B": 0.65}           # perkiraan detik/baris inferensi (batch 16)
mean_tok = T[T.split == "train"].total.mean()
est = pd.DataFrame([{"run": k, "model": m.split("/")[1], "baris_latih": len(rows_of(x)) if x else 0,
                     "token_latih_juta": round(len(rows_of(x)) * mean_tok * TRAIN["epochs"] / 1e6, 1) if x else 0,
                     "latih_menit": round(len(rows_of(x)) * mean_tok * TRAIN["epochs"] / TPS[size(m)] / 60) if x else 0,
                     "eval_menit": round(len(test) * GPS[size(m)] / 60)} for k, (m, x) in RUNS.items()])
est["total_menit"] = est.latih_menit + est.eval_menit + 3
display(est.style.bar(subset=["total_menit"], color="#9cd").set_caption(f"Perkiraan waktu (A100) — total ±{est.total_menit.sum()/60:.1f} jam"))
""")

md("## 5. Cek kualitas data (verifier v8.4)\nHarus 0 kecuali sangat sedikit: id bukti tidak ada, isi bukti bukan dari teks, lolos tanpa bukti T\\*, saran tidak konsisten, kategori tidak urut, kata yang membocorkan cara data dibuat.")
code("""
EVID = re.compile(r'<e id="([TR]\\d+)" s="([^"]*)"[^>]*>(.*?)</e>', re.S)
W = lambda t: set(re.findall(r"[a-z]{4,}", str(t).casefold()))
BAN = re.compile(r"catatan pembuat|pembuat data|dihapus|sintetis|dirusak|\\blabel\\b", re.I)
URUT = ["K1", "K2", "K3"]

def verify(user, a, kind):
    try: return _verify(user, a, kind)
    except Exception: return ["format salah"]

def _verify(user, a, kind):
    ev, err = {i: s + " " + t for i, s, t in EVID.findall(user)}, []
    def bad(b):
        w = W(b.get("isi", ""))
        return b.get("id") not in ev or (len(w) >= 4 and len(w & W(ev[b["id"]])) / len(w) < .5)
    if kind == "S1":
        if not isinstance(a.get("lolos"), bool): return ["lolos bukan bool"]
        err += ["bukti tidak valid"] * any(bad(b) for b in (a.get("bukti") or []))
        err += ["lolos tanpa bukti T*"] * (a["lolos"] and not any(str(b.get("id", "")).startswith("T") for b in (a.get("bukti") or [])))
        err += ["saran tidak konsisten"] * ((not a["lolos"]) != bool(str(a.get("saran", "")).strip()))
    else:
        c = a.get("ciri", {})
        err += ["bukti tidak valid"] * any(bad(b) for k in c for b in c[k].get("bukti", []))
        err += ["kategori tidak urut"] * (a.get("kategori") != next((k for k in URUT if c.get(k, {}).get("ada")), "K4"))
    return err + ["kata terlarang"] * bool(BAN.search(json.dumps(a, ensure_ascii=False)))

qc = Counter((s, a, e) for (s, a), rs in D.items() for r in rs for e in verify(r["prompt"][1]["content"], json.loads(r["completion"][0]["content"]), r["meta"]["kind"]))
display(pd.Series(qc, dtype=int).rename("baris").to_frame() if qc else "Semua baris lolos verifier")
""")

md("## 6. Fungsi run: latih → bangkitkan → nilai")
code("""
def base(name):
    kw = dict(device_map={"": 0}, attn_implementation="sdpa")
    try: m = AutoModelForCausalLM.from_pretrained(name, dtype=torch.bfloat16, **kw)
    except TypeError: m = AutoModelForCausalLM.from_pretrained(name, torch_dtype=torch.bfloat16, **kw)
    m.config.use_cache = False
    return m

def cfg(path, **kw):
    want = dict(output_dir=path, num_train_epochs=TRAIN["epochs"], per_device_train_batch_size=TRAIN["batch"], gradient_accumulation_steps=TRAIN["accum"],
                learning_rate=TRAIN["lr"], lr_scheduler_type="cosine", warmup_ratio=.05, bf16=True, gradient_checkpointing=True,
                gradient_checkpointing_kwargs={"use_reentrant": False}, logging_steps=20, save_strategy="no", eval_strategy="no",
                max_length=MAX_LEN, max_seq_length=MAX_LEN, completion_only_loss=True, report_to="none", seed=SEED, **kw)
    ok = set(inspect.signature(SFTConfig.__init__).parameters)
    return SFTConfig(**{k: v for k, v in want.items() if k in ok})

def parse(t):
    t = re.sub(r"<think>.*?</think>|^```(?:json)?|```$", "", t.strip(), flags=re.S | re.M).strip(); i, j = t.find("{"), t.rfind("}")
    try: return json.loads(t[i:j + 1])
    except Exception: return None

def generate(model, tk, rs):
    tk.padding_side = "left"; model.eval(); model.config.use_cache = True; out = []
    for i in range(0, len(rs), GEN_BATCH):
        x = tk([tk.apply_chat_template(r["prompt"], tokenize=False, add_generation_prompt=True, enable_thinking=False) for r in rs[i:i + GEN_BATCH]],
               return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
        with torch.no_grad():
            y = model.generate(**x, max_new_tokens=MAX_NEW, do_sample=False, pad_token_id=tk.pad_token_id)
        out += tk.batch_decode(y[:, x["input_ids"].shape[1]:], skip_special_tokens=True)
        print(f"  generate {len(out)}/{len(rs)}", end="\\r")
    return out

def score(rs, preds):
    R = []
    for r, p in zip(rs, preds):
        m, a = r["meta"], parse(p)
        R.append({"kind": m["kind"], "kode": m["kode"], "tor": "asli" if m["family"].startswith("R-") else "v9", "asal": m["asal"], "gaya": m["gaya"],
                  "err": "json rusak" if a is None else ("; ".join(verify(r["prompt"][1]["content"], a, m["kind"])) or "-"),
                  "key": "|".join([m["doc"], m["kode"], m["gaya"], m["varian"]]), "gold": m["label"], "json_ok": a is not None,
                  "verif_ok": a is not None and not verify(r["prompt"][1]["content"], a, m["kind"]),
                  "lolos": bool(a and a.get("lolos") is True), "ciri": {k: bool(((a or {}).get("ciri") or {}).get(k, {}).get("ada")) for k in URUT}})
    R = pd.DataFrame(R)
    s1 = R[R.kind == "S1"].groupby("key").agg(kode=("kode", "first"), tor=("tor", "first"), gaya=("gaya", "first"), asal=("asal", "first"), gold=("gold", "any"), pred=("lolos", "any"))
    s1["gold"] = s1.gold.astype(bool)
    s2 = R[R.kind == "S2"].groupby("key").agg(gold=("gold", lambda x: min(x, key=(URUT + ["K4"]).index)), ciri=("ciri", list))
    s2["pred"] = s2.ciri.apply(lambda cs: next((k for k in URUT if any(c[k] for c in cs)), "K4"))
    met = {"json_ok": R.json_ok.mean(), "verif_ok": R.verif_ok.mean(), "s1_acc": (s1.gold == s1.pred).mean(),
           "s1_bal_acc": balanced_accuracy_score(s1.gold, s1.pred), "s1_recall_tidak": ((~s1.pred) & (~s1.gold)).sum() / max(1, (~s1.gold).sum()),
           "s1_f1_macro": f1_score(s1.gold, s1.pred, average="macro"),
           "s1_acc_tor_asli": (s1[s1.tor == "asli"].gold == s1[s1.tor == "asli"].pred).mean(), "s2_acc": (s2.gold == s2.pred).mean() if len(s2) else np.nan,
           "s2_f1_macro": f1_score(s2.gold, s2.pred, average="macro", labels=URUT + ["K4"]) if len(s2) else np.nan}
    return met, s1, s2, R

def run(name):
    path = f"{OUT}/{name}"
    if os.path.exists(f"{path}/metrics.json"):
        print(name, "sudah ada, dilewati"); return
    os.makedirs(path, exist_ok=True); model_id, mix = RUNS[name]
    tk = AutoTokenizer.from_pretrained(model_id); tk.pad_token = tk.pad_token or tk.eos_token
    model, t0, info = base(model_id), time.time(), {}
    if mix:
        rs = rows_of(mix); tk.padding_side = "right"
        tr = SFTTrainer(model=model, args=cfg(path), train_dataset=Dataset.from_list([{"prompt": r["prompt"], "completion": r["completion"]} for r in rs]),
                        processing_class=tk, peft_config=LoraConfig(r=TRAIN["r"], lora_alpha=TRAIN["alpha"], lora_dropout=.05, target_modules="all-linear", task_type="CAUSAL_LM"))
        tr.train(); model = tr.model; model.save_pretrained(f"{path}/adapter")
        pd.DataFrame(tr.state.log_history).to_csv(f"{path}/log.csv", index=False)
        info = {"baris_latih": len(rs), "latih_menit": (time.time() - t0) / 60, "loss_akhir": tr.state.log_history[-1].get("train_loss")}
    t1 = time.time(); preds = generate(model, tk, test)
    met, s1, s2, R = score(test, preds); R.drop(columns="ciri").to_csv(f"{path}/rows.csv", index=False)
    met.update(info, run=name, model=model_id.split("/")[1], data="+".join(sorted(mix)) if mix else "zero-shot", eval_menit=(time.time() - t1) / 60)
    json.dump(met, open(f"{path}/metrics.json", "w"), indent=1)
    with open(f"{path}/pred.jsonl", "w") as f:
        for r, p in zip(test, preds): f.write(json.dumps({"meta": r["meta"], "pred": p}, ensure_ascii=False) + "\\n")
    s1.to_csv(f"{path}/s1.csv"); s2.drop(columns="ciri").to_csv(f"{path}/s2.csv")
    print(f"{name} selesai: S1 acc {met['s1_acc']:.1%} | S2 acc {met['s2_acc']:.1%} | verifier {met['verif_ok']:.1%}")
    del model; gc.collect(); torch.cuda.empty_cache()
""")

md("## 7. Jalankan ablation\nAman dijalankan ulang: run yang punya `metrics.json` dilewati. Untuk satu run saja: `run(\"A3\")`.")
code("""
for k in RUNS:
    print("=" * 30, k, RUNS[k][0], "|", RUNS[k][1] or "zero-shot")
    run(k)
""")

md("## 8. Hasil")
code("""
res = pd.DataFrame([json.load(open(f"{OUT}/{k}/metrics.json")) for k in RUNS if os.path.exists(f"{OUT}/{k}/metrics.json")]).set_index("run")
pct = ["json_ok", "verif_ok", "s1_acc", "s1_bal_acc", "s1_f1_macro", "s1_recall_tidak", "s1_acc_tor_asli", "s2_acc", "s2_f1_macro"]
cols = ["model", "data", "baris_latih", *pct, "latih_menit", "eval_menit"]
display(res.reindex(columns=cols).style.format({**{c: "{:.1%}" for c in pct}, "latih_menit": "{:.0f}", "eval_menit": "{:.0f}", "baris_latih": "{:,.0f}"}, na_rep="-")
        .background_gradient(subset=pct, cmap="RdYlGn", vmin=.3, vmax=1).set_caption("Ablation SFT v8.4 — test set yang sama"))
res[pct].plot.bar(figsize=(15, 4), rot=0, width=.85, colormap="tab10"); plt.ylim(0, 1); plt.legend(ncol=9, fontsize=8, loc="upper center", bbox_to_anchor=(.5, 1.15)); plt.show()

best = res.s1_bal_acc.idxmax(); s1 = pd.read_csv(f"{OUT}/{best}/s1.csv")
per = pd.concat({k: pd.read_csv(f"{OUT}/{k}/s1.csv").assign(ok=lambda d: d.gold == d.pred).groupby("kode").ok.mean() for k in res.index}, axis=1)
display(per.style.format("{:.0%}").background_gradient(cmap="RdYlGn", vmin=.3, vmax=1).set_caption("S1 akurasi per checklist per run"))
s2 = pd.read_csv(f"{OUT}/{best}/s2.csv")
if len(s2):
    lab = URUT + ["K4"]
    display(pd.DataFrame(confusion_matrix(s2.gold, s2.pred, labels=lab), index=[f"gold {k}" for k in lab], columns=[f"pred {k}" for k in lab])
            .style.background_gradient(cmap="Blues").set_caption(f"S2 confusion — {best}"))
""")
md("### 8.1 Matriks evaluasi lengkap run terbaik (S1 balanced accuracy tertinggi)")
code("""
print(f"Run terbaik: {best} — {res.loc[best, 'model']} | {res.loc[best, 'data']}\\n")
print("S1 (per TOR x checklist, gabungan jendela)\\n", classification_report(s1.gold, s1.pred, labels=[False, True], target_names=["tidak lolos", "lolos"], digits=3, zero_division=0))
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
for a, (d, lab, t) in zip(ax, [(s1, [False, True], "S1"), (s2, URUT + ["K4"], "S2")]):
    if len(d):
        cm = confusion_matrix(d.gold.astype(str), d.pred.astype(str), labels=[str(x) for x in lab])
        a.imshow(cm, cmap="Blues"); a.set_xticks(range(len(lab)), lab); a.set_yticks(range(len(lab)), lab); a.set_xlabel("prediksi"); a.set_ylabel("gold"); a.set_title(f"{t} confusion")
        for i in range(len(lab)):
            for j in range(len(lab)): a.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
plt.tight_layout(); plt.show()
if len(s2): print("S2\\n", classification_report(s2.gold, s2.pred, labels=URUT + ["K4"], digits=3, zero_division=0))
R = pd.read_csv(f"{OUT}/{best}/rows.csv")
grp = lambda d, k: d.assign(ok=d.gold == d.pred).groupby(k).agg(n=("ok", "size"), akurasi=("ok", "mean"))
display(pd.concat({"TOR": grp(s1, "tor"), "gaya": grp(s1, "gaya"), "asal": grp(s1, "asal")}).style.format({"akurasi": "{:.1%}"}).set_caption("S1 per sumber TOR, gaya input, asal baris"))
display(R.err.value_counts().rename("baris").to_frame().style.set_caption("Kesalahan format/verifier pada jawaban model"))
""")

md("### 8.2 Contoh kesalahan run terbaik")
code("""
P = [json.loads(l) for l in open(f"{OUT}/{best}/pred.jsonl")]
salah = [p for p in P if p["meta"]["kind"] == "S1" and (parse(p["pred"]) or {}).get("lolos") != p["meta"]["label"]][:3]
for p in salah:
    m = p["meta"]
    display(HTML(f'<h4>{m["kode"]} · {m["doc"]} · gold <b>{m["label"]}</b></h4><pre style="white-space:pre-wrap;font-size:12px;border:1px solid #e99;border-radius:8px;padding:8px">{html.escape(p["pred"][:1500])}</pre>'))
""")

nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"gpuType": "A100", "provenance": []},
      "kernelspec": {"display_name": "Python 3", "name": "python3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 0}
for c in nb["cells"]:
    c["source"] = [l + "\n" for l in c["source"].split("\n")]; c["source"][-1] = c["source"][-1].rstrip("\n")
out = os.path.join(os.path.dirname(__file__), "AITF_LLM_v7_ablation.ipynb")
json.dump(nb, open(out, "w"), ensure_ascii=False, indent=1)
print(out, len(cells), "cell")
