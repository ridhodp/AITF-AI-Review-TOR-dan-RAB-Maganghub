"""Bangun AITF_LLM_v8_sft_pipeline.ipynb: EDA lengkap -> ablation -> pilih model -> tuning -> final -> evaluasi."""
import json, os

cells = []
md = lambda s: cells.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n")})
code = lambda s: cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md("""
# SFT Penilai TOR — Screening 1 + Screening 2 (prompt v8.4)
### EDA → Ablation → Pemilihan model → Tuning → Model final → Evaluasi

Notebook ini melatih LLM penilai TOR untuk dua tugas dengan **LoRA** di **Google Colab A100**:

| Tugas | Input | Output JSON |
|---|---|---|
| **S1** checklist | satu checklist + evidence TOR (≤ ±2.000 token per jendela) | `{"bukti":[{id,bagian,isi}], "alasan", "lolos", "saran"}` |
| **S2** kategori RO | definisi K1-K3 (+ sisa K4) + evidence TOR | `{"ciri":{K1..K3:{ada,bukti}}, "alasan", "kategori"}` |

**Alur kerja**

```
Data Drive (asli + perturb, tanpa augmentasi)
   └─ 2. EDA: ukuran, duplikat, kebocoran, label, format, token, evidence, jawaban, verifier
       └─ 3. Ablation (data × model), dinilai di VAL
           └─ 4. Pilih kombinasi terbaik (skor = rata-rata S1 balanced acc + S2 acc)
               └─ 5. Tuning hyperparameter (lr, LoRA r) pada kombinasi terbaik, dinilai di VAL
                   └─ 6. Training final (data penuh, epoch final) → 7. Evaluasi TEST + analisis kesalahan → 8. Demo & simpan
```
Test set **hanya dipakai sekali** di langkah 7, jadi angka akhirnya jujur. Semua hasil disimpan ke Drive; langkah yang sudah selesai dilewati bila notebook dijalankan ulang.

**Sebelum mulai**: Runtime → **A100** · Secrets (ikon kunci) → `HF_TOKEN` + Notebook access · pintasan folder **AITF** ke *My Drive* · pilih `PROFIL`.
""")

md("## 1. Setup\n`PROFIL`: **cepat** (uji alur ±1 jam), **standar** (±5-6 jam), **penuh** (semua baris, ±9-10 jam). Perkiraan rinci muncul di bagian 2.8.")
code("""
from google.colab import drive, userdata
drive.mount("/content/drive")
!pip -q uninstall -y torchao
!pip -q install -U "transformers>=4.51" "trl>=0.19" "peft>=0.15" accelerate datasets

import os, re, json, gc, time, random, html, inspect
from collections import Counter
import torch, pandas as pd, numpy as np, matplotlib.pyplot as plt
from IPython.display import display, HTML, Markdown
from huggingface_hub import login
from datasets import Dataset
from transformers import AutoTokenizer, AutoModelForCausalLM
from peft import LoraConfig, PeftModel
from trl import SFTConfig, SFTTrainer
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score, classification_report
pd.set_option("display.max_colwidth", 100); plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})
login(token=userdata.get("HF_TOKEN"))

DATA_DIR = "/content/drive/MyDrive/AITF/01-data/sft_v84"
OUT = "/content/drive/MyDrive/AITF_train/v8_pipeline"
PROFIL = "standar"
P = {"cepat":   dict(abl_train=1500, tune_train=1000, val_n=150, test_n=200, final_epochs=1),
     "standar": dict(abl_train=6000, tune_train=3000, val_n=400, test_n=None, final_epochs=2),
     "penuh":   dict(abl_train=None, tune_train=6000, val_n=None, test_n=None, final_epochs=2)}[PROFIL]
SEED, MAX_LEN, MAX_NEW, GEN_BATCH, AUG_PER = 42, 4096, 768, 16, 2
HP0 = dict(lr=2e-4, r=16, alpha=32, epochs=1, batch=4, accum=4)
ABLATION = {  # nama: (model, data latih); None = zero-shot. Tanpa augmentasi (tidak diizinkan).
    "A0": ("Qwen/Qwen3-8B", None),
    "A1": ("Qwen/Qwen3-4B-Instruct-2507", {"asli"}),
    "A2": ("Qwen/Qwen3-4B-Instruct-2507", {"asli", "perturb"}),
    "A3": ("Qwen/Qwen2.5-7B-Instruct", {"asli", "perturb"}),
    "A4": ("Qwen/Qwen3-8B", {"asli"}),
    "A5": ("Qwen/Qwen3-8B", {"asli", "perturb"}),
}
GRID = [dict(lr=2e-4, r=16, alpha=32), dict(lr=1e-4, r=16, alpha=32), dict(lr=2e-4, r=32, alpha=64), dict(lr=5e-5, r=32, alpha=64)]
os.makedirs(OUT, exist_ok=True)
COL = {"ok": ("#e8f6ee", "#1D9E75", "✅"), "warn": ("#fff4e5", "#D88A30", "⚠️"), "info": ("#eef3fb", "#3b6fb6", "💡")}
def say(text, kind="info"):
    bg, bd, ic = COL[kind]
    display(HTML(f'<div style="background:{bg};border-left:5px solid {bd};padding:8px 12px;margin:6px 0;border-radius:6px;font-size:13px">{ic} {text}</div>'))
print(f"{torch.cuda.get_device_name(0)} {torch.cuda.get_device_properties(0).total_memory/1e9:.0f} GB" if torch.cuda.is_available() else "TANPA GPU", "| profil", PROFIL, P)
""")

md("""
## 2. Exploratory Data Analysis
### 2.1 Muat data
File Drive berformat `messages` + `meta`. Diubah ke **prompt-completion** (seperti Tim 1) sehingga loss hanya dihitung pada jawaban.
Kolom kiri di bawah = baris mentah di Drive, kanan = setelah diubah. `system` + `user` menjadi **prompt** (tidak dihitung loss), `assistant` menjadi **completion** (yang dipelajari model). `meta` (kode checklist, gaya, varian, jendela, split) tidak masuk ke model; hanya untuk analisis dan split.

Sumber baris: **asli** (jawaban guru lolos gerbang) dan **perturb** (TOR dirusak, label pasti, jawaban tetap ditulis guru). Augmentasi tidak dipakai.
""")
code("""
def load(split, asal):
    p = f"{DATA_DIR}/{'' if asal == 'asli' else asal + '/'}{split}.jsonl"
    rs, per = [], Counter()
    for l in (open(p, encoding="utf-8") if os.path.exists(p) else []):
        r = json.loads(l); m = r["messages"]; a = json.loads(m[2]["content"])
        if asal == "augment":
            per[r["meta"]["sumber_baris"]] += 1
            if per[r["meta"]["sumber_baris"]] > AUG_PER: continue
        rs.append({"prompt": m[:2], "completion": m[2:], "meta": {**r["meta"], "asal": asal, "label": a["lolos"] if r["meta"]["kind"] == "S1" else a["kategori"]}})
    return rs

D = {(s, a): load(s, a) for s in ("train", "val", "test") for a in ("asli", "perturb")}
rows = [r for rs in D.values() for r in rs]
df = pd.DataFrame([{**r["meta"], "split": s} for (s, a), rs in D.items() for r in rs])
df["tor"] = np.where(df.family.str.startswith("R-"), "asli", "sintetis v9")
df["n_jendela"] = df.jendela.str[1]
smp = lambda rs, n: random.Random(SEED).sample(rs, n) if n and n < len(rs) else rs
VAL = smp(D["val", "asli"] + D["val", "perturb"], P["val_n"])
TEST = smp(D["test", "asli"] + D["test", "perturb"], P["test_n"])
display(Markdown(f"**{len(df):,} baris** · {df.doc.nunique()} TOR · {df.family.nunique()} keluarga · eval VAL {len(VAL)} baris · TEST {len(TEST)} baris"))
raw = json.loads(open(f"{DATA_DIR}/train.jsonl", encoding="utf-8").readline())
cut = lambda m: [{**x, "content": x["content"][:160] + " ..."} for x in m]
display(HTML(f'<table style="font-size:12px"><tr><th>Di Drive: messages + meta</th><th>Di notebook: prompt-completion + meta</th></tr><tr>'
             f'<td><pre style="white-space:pre-wrap">{html.escape(json.dumps({"messages": cut(raw["messages"]), "meta": raw["meta"]}, ensure_ascii=False, indent=1))}</pre></td>'
             f'<td><pre style="white-space:pre-wrap">{html.escape(json.dumps({"prompt": cut(raw["messages"][:2]), "completion": cut(raw["messages"][2:])}, ensure_ascii=False, indent=1))}</pre></td></tr></table>'))
display(pd.crosstab([df.kind, df.asal], df.split, margins=True).style.background_gradient(cmap="Greens", axis=None).set_caption("Baris per tugas × asal × split"))
tr_ = df[df.split == "train"]
say(f"Train {len(tr_):,} baris: asli {(tr_.asal == 'asli').mean():.0%}, perturb {(tr_.asal == 'perturb').mean():.0%} (tanpa augmentasi). "
    f"S2 hanya {(df.kind == 'S2').mean():.0%} dari semua baris, jadi metrik S2 lebih berisik daripada S1. Semua jawaban ditulis model guru dan lolos verifier.")
""")

md("### 2.2 Duplikat, konflik label, dan kebocoran\n**Cara membaca:** *prompt duplikat* = input sama persis; *konflik label* = input sama tetapi jawaban berbeda (berbahaya); *kebocoran* = TOR yang sama ada di train dan test (membuat skor terlalu bagus).\n\nSplit dibagi **per keluarga TOR** (TOR asli + semua variannya di split yang sama). Semua angka di bawah idealnya 0.")
code("""
df["h_user"] = [hash(r["prompt"][1]["content"]) for r in rows]
df["h_full"] = [hash(r["prompt"][1]["content"] + r["completion"][0]["content"]) for r in rows]
dup = pd.DataFrame([{"split": s, "baris": len(g), "prompt duplikat": g.h_user.duplicated().sum(), "prompt+jawaban duplikat": g.h_full.duplicated().sum(),
                     "konflik label": int((g.groupby("h_user").label.nunique() > 1).sum())} for s, g in df.groupby("split")])
fam = {s: set(df[df.split == s].family) for s in ("train", "val", "test")}
leak = pd.DataFrame([{"cek": f"keluarga {a}∩{b}", "jumlah": len(fam[a] & fam[b])} for a, b in (("train", "val"), ("train", "test"), ("val", "test"))]
                    + [{"cek": "prompt identik lintas split", "jumlah": int((df.groupby("h_user").split.nunique() > 1).sum())}])
display(dup.style.set_caption("Duplikat per split"), leak.style.set_caption("Kebocoran antar split"))
bad = int(dup[["prompt duplikat", "prompt+jawaban duplikat", "konflik label"]].values.sum() + leak.jumlah.sum())
say("Tidak ada duplikat, konflik label, maupun kebocoran antar split." if bad == 0 else f"Ada {bad} kasus duplikat/konflik/kebocoran. Prompt duplikat kecil wajar (S2 dan checklist berbagi evidence); kebocoran antar split harus 0.", "ok" if bad == 0 else "warn")
""")

md("### 2.3 Distribusi label\nS1: proporsi **tidak lolos** per checklist (kelas minoritas penting untuk recall). S2: kategori K1-K4 (K4 = sisa).")
code("""
s1 = df[df.kind == "S1"]
t = s1.pivot_table(index="kode", columns="split", values="label", aggfunc=lambda x: f"{(~x.astype(bool)).mean():.0%} ({len(x)})")
display(t.style.set_caption("% tidak lolos (n baris) per checklist × split"))
fig, ax = plt.subplots(1, 3, figsize=(18, 4.2))
s1[s1.split == "train"].assign(label=lambda d: d.label.map({True: "lolos", False: "tidak lolos"})).groupby(["kode", "label"]).size().unstack(fill_value=0).plot.barh(stacked=True, ax=ax[0], color=["#1D9E75", "#D85A30"]); ax[0].set_title("S1 train per checklist")
s1.groupby(["asal", "label"]).size().unstack(fill_value=0).plot.bar(ax=ax[1], rot=0, color=["#D85A30", "#1D9E75"]); ax[1].set_title("S1 label per asal baris")
df[df.kind == "S2"].groupby(["split", "label"]).size().unstack(fill_value=0).plot.bar(ax=ax[2], rot=0, colormap="viridis"); ax[2].set_title("S2 kategori per split")
plt.tight_layout(); plt.show()
neg = s1[s1.split == "train"].groupby("kode").label.apply(lambda x: (~x.astype(bool)).mean()).sort_values()
k2 = df[(df.kind == "S2") & (df.split == "train")].label.value_counts()
say(f"Checklist dengan contoh tidak lolos paling sedikit: <b>{neg.index[0]}</b> ({neg.iloc[0]:.0%}); paling banyak: <b>{neg.index[-1]}</b> ({neg.iloc[-1]:.0%}). "
    f"S2 train: {', '.join(f'{k} {v}' for k, v in k2.sort_index().items())}. Karena tidak seimbang, pemilihan model memakai <b>balanced accuracy</b> dan <b>recall tidak lolos</b>, bukan akurasi saja.")
""")

md("### 2.4 Variasi input: gaya, varian, jendela, sumber TOR\n`peta` = bab dipilih lewat pemetaan judul · `ret` = Top-5 hasil retrieval · `tambahan` = checklist baru (uji generalisasi) · jendela = potongan TOR bila evidence > ±2.000 token.")
code("""
fig, ax = plt.subplots(1, 4, figsize=(20, 3.8))
for a, c, title in zip(ax, ["gaya", "varian", "n_jendela", "tor"], ["Gaya input", "Varian baris", "Jumlah jendela", "Sumber TOR"]):
    df.groupby([c, "split"]).size().unstack(fill_value=0).plot.barh(stacked=True, ax=a, colormap="tab20c", legend=a is ax[-1]); a.set_title(title)
plt.tight_layout(); plt.show()
per_tor = df[df.asal == "asli"].groupby("doc").size()
print(f"Baris asli per TOR: median {per_tor.median():.0f}, min {per_tor.min()}, maks {per_tor.max()} · checklist tambahan: {sorted(df[df.varian == 'tambahan'].kode.unique())}")
""")

md("### 2.5 Format input dan output\nEvidence TOR ditandai `<e id=\\\"T1\\\" s=\\\"nama bab\\\">` (`t=\\\"tabel\\\"` untuk tabel), acuan `<e id=\\\"R1\\\" s=\\\"dokumen\\\" h=\\\"hal\\\">`. Jawaban hanya boleh mengutip id yang ada; halaman ditambahkan backend dari id.")
code("""
BOX = "border:1px solid #ccc;border-radius:8px;padding:10px;margin:6px 0;white-space:pre-wrap;font-size:12px;max-height:330px;overflow:auto"
def card(r, pred=None):
    e, m = html.escape, r["meta"]
    u = re.sub(r"(&lt;e id=&quot;[TR]\\d+&quot;.*?&gt;|&lt;/e&gt;)", r'<b style="color:#0a7">\\1</b>', e(r["prompt"][1]["content"]))
    gold = e(json.dumps(json.loads(r["completion"][0]["content"]), ensure_ascii=False, indent=1))
    extra = f'<div style="{BOX};background:#fff4e5"><b>PREDIKSI MODEL</b>\\n{e(pred)}</div>' if pred is not None else ""
    display(HTML(f'<h4>{m["kind"]} {m["kode"]} · {m["doc"]} · {m["gaya"]} · {m["varian"]} · jendela {m["jendela"][0]}/{m["jendela"][1]} · label <b>{m["label"]}</b></h4>'
                 f'<div style="{BOX};background:#f6f6f6"><b>SYSTEM</b>\\n{e(r["prompt"][0]["content"])}</div><div style="{BOX}"><b>USER</b>\\n{u}</div>'
                 f'<div style="{BOX};background:#eef9f3"><b>ASSISTANT (target)</b>\\n{gold}</div>{extra}'))

pick = lambda f: random.Random(SEED).choice([r for (s, a), rs in D.items() if s == "train" for r in rs if f(r["meta"])])
for f in (lambda m: m["kind"] == "S1" and m["label"] is True and m["asal"] == "asli", lambda m: m["asal"] == "perturb",
          lambda m: m["kind"] == "S2" and m["asal"] == "asli"):
    card(pick(f))
""")

md("### 2.6 Analisis evidence\nJumlah blok evidence, porsi tabel, acuan (R\\*) yang hanya dipakai II.A.1, dan bab TOR yang paling sering menjadi evidence.")
code("""
TAG = re.compile(r'<e id="([TR])\\d+" s="([^"]*)"([^>]*)>', re.S)
ev = pd.DataFrame([{"kind": r["meta"]["kind"], "kode": r["meta"]["kode"], "T": sum(t == "T" for t, _, _ in tg), "R": sum(t == "R" for t, _, _ in tg),
                    "tabel": sum('t="tabel"' in x for _, _, x in tg)} for r in rows for tg in [TAG.findall(r["prompt"][1]["content"])]])
display(ev.groupby("kode")[["T", "R", "tabel"]].mean().round(2).style.background_gradient(cmap="Purples").set_caption("Rata-rata blok evidence per baris"))
bab = Counter(s for r in D["train", "asli"] for t, s, _ in TAG.findall(r["prompt"][1]["content"]) if t == "T")
pd.Series(dict(bab.most_common(15))).sort_values().plot.barh(figsize=(9, 4.5), color="#6a8", title="15 bab TOR tersering sebagai evidence (train asli)"); plt.show()
""")

md("### 2.7 Analisis jawaban target\nJumlah bukti, panjang alasan dan saran (kata) per label. Saran wajib kosong bila lolos dan terisi bila tidak lolos.")
code("""
def ans_stat(r):
    a, k = json.loads(r["completion"][0]["content"]), r["meta"]["kind"]
    nb = len(a.get("bukti") or []) if k == "S1" else sum(len(c.get("bukti") or []) for c in a["ciri"].values())
    return {"kind": k, "label": str(r["meta"]["label"]), "asal": r["meta"]["asal"], "n_bukti": nb, "kata_alasan": len(a["alasan"].split()), "kata_saran": len(str(a.get("saran", "")).split())}
A = pd.DataFrame([ans_stat(r) for r in rows])
display(A.groupby(["kind", "label"])[["n_bukti", "kata_alasan", "kata_saran"]].agg(["mean", "max"]).round(1).style.background_gradient(cmap="Oranges", axis=0).set_caption("Statistik jawaban per label"))
fig, ax = plt.subplots(1, 2, figsize=(14, 3.5))
A.boxplot("kata_alasan", by="asal", ax=ax[0]); A[A.kind == "S1"].n_bukti.value_counts().sort_index().plot.bar(ax=ax[1], rot=0, color="#c84")
ax[0].set_title("Panjang alasan per asal"); ax[1].set_title("Jumlah bukti per jawaban S1"); plt.suptitle(""); plt.tight_layout(); plt.show()
""")

md("### 2.8 Token dan perkiraan waktu\nKomposisi token per bagian (tokenizer Qwen3), batas `MAX_LEN`, dan perkiraan waktu tiap langkah di A100 (perkiraan kasar, belum termasuk unduh model).")
code("""
tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-4B-Instruct-2507")
EV = re.compile(r"<e [^>]*>(.*?)</e>", re.S)
ntok = lambda xs: [len(x) for x in tok(xs, add_special_tokens=False)["input_ids"]]
T = pd.DataFrame({"system": ntok([r["prompt"][0]["content"] for r in rows]), "user": ntok([r["prompt"][1]["content"] for r in rows]),
                  "evidence": ntok([" ".join(EV.findall(r["prompt"][1]["content"])) for r in rows]), "output": ntok([r["completion"][0]["content"] for r in rows])})
T["total"] = T.system + T.user + T.output + 12
T = pd.concat([df[["kind", "asal", "split"]].reset_index(drop=True), T], axis=1); df["n_tok"] = T.total.values
UT = {id(r): n for r, n in zip(rows, T.user)}
display(T.groupby("kind")[["system", "user", "evidence", "output", "total"]].describe(percentiles=[.5, .95]).T.round(0).style.background_gradient(cmap="Blues", axis=1).set_caption("Token per bagian"))
fig, ax = plt.subplots(1, 2, figsize=(15, 3.8))
for k, g in T.groupby("kind"): ax[0].hist(g.total, bins=60, alpha=.6, label=k)
ax[0].axvline(MAX_LEN, c="r", ls="--", label=f"MAX_LEN {MAX_LEN}"); ax[0].legend(); ax[0].set_title("Total token per baris")
T.groupby("kind")[["system", "evidence", "output"]].mean().assign(lain=T.groupby("kind").user.mean() - T.groupby("kind").evidence.mean()).plot.barh(stacked=True, ax=ax[1], colormap="Set2"); ax[1].set_title("Rata-rata komposisi token")
plt.tight_layout(); plt.show()
say(f"Rata-rata {T.total.mean():.0f} token per baris (p95 {T.total.quantile(.95):.0f}); evidence ±{(T.evidence / T.total).mean():.0%} dari total. "
    f"{(T.total > MAX_LEN).sum()} baris melebihi MAX_LEN dan dibuang dari training. Output rata-rata {T.output.mean():.0f} token (maks {T.output.max()}), MAX_NEW = {MAX_NEW}.")

def train_rows(mix, n=None):
    rs = [r for a in mix for r in D["train", a]]
    keep = [r for r in rs if UT[id(r)] + 800 <= MAX_LEN]
    return smp(keep, n)

size = lambda m: "4B" if "4B" in m else "8B"
TPS, GPS, mt = {"4B": 9000, "8B": 4500}, {"4B": .35, "8B": .65}, T[T.split == "train"].total.mean()
menit = lambda m, n, ep, ev: n * mt * ep / TPS[size(m)] / 60 + ev * GPS[size(m)] / 60 + 3
est = [{"langkah": f"ablation {k}", "model": m.split("/")[1], "baris": len(train_rows(x, P["abl_train"])) if x else 0} for k, (m, x) in ABLATION.items()]
for e, (k, (m, x)) in zip(est, ABLATION.items()): e["menit"] = menit(m, e["baris"], 1, len(VAL))
est += [{"langkah": f"tuning ×{len(GRID)}", "model": "terbaik (8B)", "baris": P["tune_train"], "menit": len(GRID) * menit("8B", P["tune_train"], 1, len(VAL))},
        {"langkah": "final", "model": "terbaik (8B)", "baris": len(train_rows({"asli", "perturb"})), "menit": menit("8B", len(train_rows({"asli", "perturb"})), P["final_epochs"], len(TEST))}]
est = pd.DataFrame(est); est["menit"] = est.menit.round()
display(est.style.bar(subset=["menit"], color="#9cd").set_caption(f"Perkiraan waktu profil {PROFIL}: total ±{est.menit.sum()/60:.1f} jam (A100 ±12 CU/jam → ±{est.menit.sum()/60*12:.0f} CU)"))
""")

md("""
### 2.9 Bedah per checklist (query)
Setiap checklist punya **pertanyaan, syarat lolos, pola bab, dan query retrieval sendiri**, jadi evidence dan jawabannya berbeda. Bagian ini membedah satu per satu:
- **Pertanyaan & syarat lolos** (versi asli dan parafrase) persis seperti di prompt.
- **Pola bab (gaya `peta`)**: regex judul bab TOR yang diambil sebagai evidence; bila tidak ada yang cocok, pakai BM25 Top-5.
- **Query retrieval (gaya `ret`)**: teks query BM25 Top-5 yang meniru tim retrieval.
- **Statistik**: jumlah baris per split, % tidak lolos, porsi gaya, porsi multi-jendela, token evidence, jumlah bukti, bab evidence tersering.
- **Contoh**: satu baris lolos dan satu tidak lolos (klik untuk membuka).

`X-*` = checklist tambahan (generalisasi ke checklist baru dari admin); `X-KELUARAN-VOLUME`, `X-PENANGGUNG-JAWAB`, `X-SUMBER-DANA` hanya ada di test.
""")
code("""
PETA = {"II.A.1": ["sampul", "dasar hukum|landasan|yuridis|regulasi|pijakan", "gambaran umum|latar belakang$|pendahuluan|dasar pemikiran", r"\\bkpi\\b|indikator kinerja"],
        "II.B.1-WHAT": ["sampul", "gambaran umum|dasar pemikiran|pendahuluan", "ruang lingkup|coverage"],
        "II.B.1-WHY": ["dasar hukum|landasan|yuridis|regulasi|pijakan|latar belakang|dasar pemikiran|pendahuluan", "gambaran umum"],
        "II.B.1-WHO": ["penerima manfaat|sasaran penerima|kelompok sasaran|penerima|pengguna layanan"],
        "II.B.1-WHEN": ["timeline|workplan|kurun waktu|tahapan|jadwal|waktu pelaksanaan", "strategi pencapaian"],
        "II.B.1-WHERE": ["sampul", "gambaran umum|dasar pemikiran", "strategi pencapaian|metode", "ruang lingkup|coverage"],
        "II.B.1-HOW": ["strategi pencapaian|metode|mekanisme|pelaksanaan kegiatan|cara pelaksanaan|rencana pelaksanaan"],
        "II.B.2": ["risiko"],
        "S2": ["K1: sampul, dasar hukum, ruang lingkup, biaya", "K2: sampul, dasar hukum, gambaran umum, indikator kinerja, biaya", "K3: sampul, gambaran umum, ruang lingkup, indikator kinerja"]}
QUERY = {"II.A.1": "keterkaitan PKPN prioritas nasional Renstra direktif Presiden Menteri", "II.B.1-WHAT": "rincian output keluaran volume satuan",
         "II.B.1-WHY": "latar belakang alasan kebutuhan dasar hukum", "II.B.1-WHO": "penerima manfaat sasaran pengguna",
         "II.B.1-WHEN": "jadwal waktu pelaksanaan bulan tahapan", "II.B.1-WHERE": "lokasi tempat wilayah pelaksanaan",
         "II.B.1-HOW": "metode pelaksanaan swakelola kontraktual tahapan", "II.B.2": "risiko mitigasi antisipasi",
         "S2": "K1 wajib operasional pemeliharaan PNBP · K2 prioritas Menteri tahun jamak Perpres Inpres · K3 Renstra dukungan manajemen"}
QS = re.compile(r"CHECKLIST [^:]+: (.*)\\nSYARAT LOLOS: (.*)")
pick1 = lambda rs: rs[0] if rs else None

def bedah(kode):
    rs = [r for r in rows if r["meta"]["kode"] == kode]
    d = df[df.kode == kode]; asli = [r for r in rs if r["meta"]["asal"] == "asli"]
    tanya = Counter((m.group(1), m.group(2)) for r in asli if r["meta"]["kind"] == "S1" for m in [QS.search(r["prompt"][1]["content"])] if m)
    nb = [len(json.loads(r["completion"][0]["content"]).get("bukti") or []) for r in rs if r["meta"]["kind"] == "S1"]
    bab = Counter(sb for r in asli for t, sb, _ in TAG.findall(r["prompt"][1]["content"]) if t == "T").most_common(5)
    st = {"baris (train/val/test)": "/".join(str((d.split == s).sum()) for s in ("train", "val", "test")),
          "% tidak lolos" if kode != "S2" else "kategori": f"{(~d.label.astype(bool)).mean():.0%}" if kode != "S2" else ", ".join(f"{k} {v}" for k, v in sorted(d.label.value_counts().items())),
          "gaya peta / ret": f"{(d.gaya == 'peta').mean():.0%} / {(d.gaya == 'ret').mean():.0%}", "multi-jendela": f"{(d.n_jendela > 1).mean():.0%}",
          "token median": int(d.n_tok.median()), "rata-rata bukti": f"{np.mean(nb):.1f}" if nb else "-", "TOR unik": d.doc.nunique()}
    li = lambda xs: "".join(f"<li>{html.escape(x)}</li>" for x in xs)
    tq = "".join(f"<li><b>{html.escape(q)}</b><br><span style='color:var(--colab-secondary-text-color,#666)'>Syarat: {html.escape(sy)}</span> <i>({n} baris)</i></li>" for (q, sy), n in tanya.most_common(2))
    display(HTML(f'<details open style="border:1px solid #ccc;border-radius:10px;padding:10px 14px;margin:10px 0"><summary style="font-size:15px;font-weight:600;cursor:pointer">{kode}</summary>'
        f'<div style="display:grid;grid-template-columns:1.3fr 1fr;gap:16px;font-size:12.5px;margin-top:8px"><div>'
        f'<b>Pertanyaan & syarat lolos</b><ul>{tq or "<li>(definisi kategori K1-K3 di prompt S2)</li>"}</ul>'
        f'<b>Pola bab (gaya peta)</b><ul>{li(PETA.get(kode, ["(checklist tambahan: pola judul bab khusus)"]))}</ul>'
        f'<b>Query retrieval (gaya ret)</b><ul><li><code>{html.escape(QUERY.get(kode, "-"))}</code></li></ul></div><div>'
        f'<b>Statistik</b><table>{"".join(f"<tr><td>{k}</td><td><b>{v}</b></td></tr>" for k, v in st.items())}</table>'
        f'<b>Bab evidence tersering</b><ul>{li([f"{b} ({n})" for b, n in bab])}</ul></div></div></details>'))
    for want, judul in ((True, "contoh lolos"), (False, "contoh tidak lolos")) if kode != "S2" else ((None, "contoh S2"),):
        r = pick1([x for x in asli + rs if want is None or x["meta"]["label"] is want])
        if r:
            u = r["prompt"][1]["content"]; ans = json.dumps(json.loads(r["completion"][0]["content"]), ensure_ascii=False, indent=1)
            display(HTML(f'<details style="margin:0 0 6px 18px"><summary style="cursor:pointer">▸ {judul}: {r["meta"]["doc"]} · {r["meta"]["gaya"]} · {r["meta"]["asal"]}</summary>'
                         f'<pre style="{BOX}">{html.escape(u[:1800])}{" ..." if len(u) > 1800 else ""}</pre><pre style="{BOX};background:#eef9f3">{html.escape(ans)}</pre></details>'))

for k in [c for c in PETA if c != "S2"] + sorted(k for k in df.kode.unique() if k.startswith("X-")) + ["S2"]:
    bedah(k)

ring = df[df.kind == "S1"].groupby("kode").agg(baris=("doc", "size"), tidak_lolos=("label", lambda x: (~x.astype(bool)).mean()),
        ret=("gaya", lambda x: (x == "ret").mean()), multi_jendela=("n_jendela", lambda x: (x > 1).mean()), token_median=("n_tok", "median"))
display(ring.style.format({"tidak_lolos": "{:.0%}", "ret": "{:.0%}", "multi_jendela": "{:.0%}", "token_median": "{:.0f}"})
        .background_gradient(subset=["tidak_lolos", "token_median"], cmap="OrRd").set_caption("Ringkasan semua checklist S1"))
say(f"Checklist dengan input terpanjang: <b>{ring.token_median.idxmax()}</b> (median {ring.token_median.max():.0f} token); paling sering dipecah jendela: <b>{ring.multi_jendela.idxmax()}</b> ({ring.multi_jendela.max():.0%}).")
""")

md("### 2.10 Kualitas data (verifier v8.4)\nMengecek setiap jawaban target: id bukti ada, isi bukti diambil dari teks evidence (≥50% kata), lolos wajib punya bukti T\\*, saran konsisten, kategori S2 sesuai urutan, dan tidak ada kata yang membocorkan cara data dibuat. Fungsi yang sama dipakai untuk menilai jawaban model.")
code("""
EVID = re.compile(r'<e id="([TR]\\d+)" s="([^"]*)"[^>]*>(.*?)</e>', re.S)
W = lambda t: set(re.findall(r"[a-z]{4,}", str(t).casefold()))
BAN = re.compile(r"catatan pembuat|pembuat data|dihapus|sintetis|dirusak|\\blabel\\b", re.I)
URUT, KAT = ["K1", "K2", "K3"], ["K1", "K2", "K3", "K4"]

def verify(user, a, kind):
    try:
        ev, err = {i: s + " " + t for i, s, t in EVID.findall(user)}, []
        bad = lambda b: b.get("id") not in ev or (len(W(b.get("isi", ""))) >= 4 and len(W(b.get("isi", "")) & W(ev[b["id"]])) / len(W(b.get("isi", ""))) < .5)
        if kind == "S1":
            if not isinstance(a.get("lolos"), bool): return ["lolos bukan bool"]
            bk = a.get("bukti") or []
            err += ["bukti tidak valid"] * any(bad(b) for b in bk)
            err += ["lolos tanpa bukti T*"] * (a["lolos"] and not any(str(b.get("id", "")).startswith("T") for b in bk))
            err += ["saran tidak konsisten"] * ((not a["lolos"]) != bool(str(a.get("saran", "")).strip()))
        else:
            c = a.get("ciri") or {}
            err += ["bukti tidak valid"] * any(bad(b) for k in c for b in (c[k].get("bukti") or []))
            err += ["kategori tidak urut"] * (a.get("kategori") != next((k for k in URUT if c.get(k, {}).get("ada")), "K4"))
        return err + ["kata terlarang"] * bool(BAN.search(json.dumps(a, ensure_ascii=False)))
    except Exception:
        return ["format salah"]

qc = Counter((s, a, e) for (s, a), rs in D.items() for r in rs for e in verify(r["prompt"][1]["content"], json.loads(r["completion"][0]["content"]), r["meta"]["kind"]))
if qc: display(pd.Series(qc, dtype=int).rename("baris").to_frame().style.set_caption("Baris bermasalah"))
nq = sum(qc.values())
say(f"{nq} dari {len(rows):,} baris ({nq / len(rows):.2%}) ditandai verifier." + (" Aman untuk dilatih." if nq / len(rows) < .01 else " Periksa sebelum training."), "ok" if nq / len(rows) < .01 else "warn")
""")

md("""
## 3. Fungsi eksperimen
> ⚠️ Mulai bagian ini **wajib runtime A100**. EDA (bagian 1-2) boleh di CPU; bila begitu, ganti runtime ke A100 lalu jalankan ulang dari atas.

Satu fungsi `experiment()` dipakai untuk ablation, tuning, dan model final: **muat model → (latih LoRA) → bangkitkan jawaban → nilai**.

Metrik (S1 dihitung per TOR × checklist setelah jendela digabung: lolos bila salah satu jendela lolos; S2: kode pertama yang cirinya ada):
- `json_ok`, `verif_ok`: jawaban bisa dibaca dan buktinya benar-benar dari evidence
- `s1_bal_acc`, `s1_f1_macro`, `s1_recall_tidak`: penting karena kelas tidak lolos lebih sedikit
- `s2_acc`, `s2_f1_macro`; **skor pemilihan** = rata-rata `s1_bal_acc` dan `s2_acc`
""")
code("""
def base(name):
    kw = dict(device_map={"": 0}, attn_implementation="sdpa")
    try: m = AutoModelForCausalLM.from_pretrained(name, dtype=torch.bfloat16, **kw)
    except TypeError: m = AutoModelForCausalLM.from_pretrained(name, torch_dtype=torch.bfloat16, **kw)
    m.config.use_cache = False
    return m

def cfg(path, hp):
    want = dict(output_dir=path, num_train_epochs=hp["epochs"], per_device_train_batch_size=hp["batch"], gradient_accumulation_steps=hp["accum"], learning_rate=hp["lr"],
                lr_scheduler_type="cosine", warmup_ratio=.05, bf16=True, gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
                logging_steps=20, save_strategy="no", eval_strategy="no", max_length=MAX_LEN, max_seq_length=MAX_LEN, completion_only_loss=True, report_to="none", seed=SEED)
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
        m, a = r["meta"], parse(p); err = verify(r["prompt"][1]["content"], a, m["kind"]) if a else ["json rusak"]
        R.append({"kind": m["kind"], "kode": m["kode"], "tor": "asli" if m["family"].startswith("R-") else "v9", "asal": m["asal"], "gaya": m["gaya"],
                  "key": "|".join([m["doc"], m["kode"], m["gaya"], m["varian"]]), "gold": m["label"], "json_ok": a is not None, "verif_ok": not err, "err": "; ".join(err) or "-",
                  "lolos": bool(a and a.get("lolos") is True), "ciri": {k: bool(((a or {}).get("ciri") or {}).get(k, {}).get("ada")) for k in URUT}})
    R = pd.DataFrame(R)
    s1 = R[R.kind == "S1"].groupby("key").agg(kode=("kode", "first"), tor=("tor", "first"), gaya=("gaya", "first"), asal=("asal", "first"), gold=("gold", "any"), pred=("lolos", "any"))
    s1["gold"] = s1.gold.astype(bool)
    s2 = R[R.kind == "S2"].groupby("key").agg(gold=("gold", lambda x: min(x, key=KAT.index)), ciri=("ciri", list))
    s2["pred"] = s2.ciri.apply(lambda cs: next((k for k in URUT if any(c[k] for c in cs)), "K4"))
    met = {"json_ok": R.json_ok.mean(), "verif_ok": R.verif_ok.mean(), "s1_acc": (s1.gold == s1.pred).mean(), "s1_bal_acc": balanced_accuracy_score(s1.gold, s1.pred),
           "s1_f1_macro": f1_score(s1.gold, s1.pred, average="macro"), "s1_recall_tidak": ((~s1.pred) & (~s1.gold)).sum() / max(1, (~s1.gold).sum()),
           "s1_acc_tor_asli": (s1[s1.tor == "asli"].gold == s1[s1.tor == "asli"].pred).mean(),
           "s2_acc": (s2.gold == s2.pred).mean() if len(s2) else np.nan, "s2_f1_macro": f1_score(s2.gold, s2.pred, average="macro", labels=KAT) if len(s2) else np.nan}
    met["skor"] = np.nanmean([met["s1_bal_acc"], met["s2_acc"]])
    return met, s1, s2.drop(columns="ciri"), R.drop(columns="ciri")

def experiment(name, model_id, mix, hp, eval_rows, n_train=None, keep=False):
    assert torch.cuda.is_available(), "GPU tidak aktif. Runtime → Change runtime type → A100 GPU, lalu jalankan ulang dari atas."
    path = f"{OUT}/{name}"
    if os.path.exists(f"{path}/metrics.json"):
        print(name, "sudah ada, dilewati"); met = json.load(open(f"{path}/metrics.json"))
        if not keep: return met
        tk = AutoTokenizer.from_pretrained(model_id); tk.pad_token = tk.pad_token or tk.eos_token
        return met, PeftModel.from_pretrained(base(model_id), f"{path}/adapter"), tk
    os.makedirs(path, exist_ok=True)
    tk = AutoTokenizer.from_pretrained(model_id); tk.pad_token = tk.pad_token or tk.eos_token
    model, t0, info = base(model_id), time.time(), {"baris_latih": 0, "latih_menit": 0}
    if mix:
        rs = train_rows(mix, n_train); tk.padding_side = "right"
        tr = SFTTrainer(model=model, args=cfg(path, hp), train_dataset=Dataset.from_list([{"prompt": r["prompt"], "completion": r["completion"]} for r in rs]), processing_class=tk,
                        peft_config=LoraConfig(r=hp["r"], lora_alpha=hp["alpha"], lora_dropout=.05, target_modules="all-linear", task_type="CAUSAL_LM"))
        tr.train(); model = tr.model; model.save_pretrained(f"{path}/adapter"); tk.save_pretrained(f"{path}/adapter")
        pd.DataFrame(tr.state.log_history).to_csv(f"{path}/log.csv", index=False)
        info = {"baris_latih": len(rs), "latih_menit": (time.time() - t0) / 60}
    t1 = time.time(); preds = generate(model, tk, eval_rows)
    met, s1, s2, R = score(eval_rows, preds)
    met.update(info, run=name, model=model_id.split("/")[1], model_id=model_id, data="+".join(sorted(mix)) if mix else "zero-shot",
               lr=hp["lr"], r=hp["r"], epochs=hp["epochs"], eval_menit=(time.time() - t1) / 60, n_eval=len(eval_rows))
    json.dump(met, open(f"{path}/metrics.json", "w"), indent=1); s1.to_csv(f"{path}/s1.csv"); s2.to_csv(f"{path}/s2.csv"); R.to_csv(f"{path}/rows.csv", index=False)
    with open(f"{path}/pred.jsonl", "w") as f:
        for r, p in zip(eval_rows, preds): f.write(json.dumps({"meta": r["meta"], "pred": p}, ensure_ascii=False) + "\\n")
    print(f"{name}: skor {met['skor']:.3f} | S1 bal {met['s1_bal_acc']:.1%} | S2 {met['s2_acc']:.1%} | verifier {met['verif_ok']:.1%} | {met['latih_menit']:.0f}+{met['eval_menit']:.0f} menit")
    if keep: return met, model, tk
    del model; gc.collect(); torch.cuda.empty_cache(); return met

PCT = ["json_ok", "verif_ok", "s1_acc", "s1_bal_acc", "s1_f1_macro", "s1_recall_tidak", "s1_acc_tor_asli", "s2_acc", "s2_f1_macro", "skor"]
def table(ms, cols, cap):
    t = pd.DataFrame(ms).set_index("run")[cols + PCT + ["latih_menit", "eval_menit"]]
    return t.style.format({**{c: "{:.1%}" for c in PCT}, "latih_menit": "{:.0f}", "eval_menit": "{:.0f}", "baris_latih": "{:,.0f}"}, na_rep="-") \\
            .background_gradient(subset=PCT, cmap="RdYlGn", vmin=.3, vmax=1).highlight_max(subset=["skor"], props="font-weight:bold;border:2px solid #333").set_caption(cap)
""")

md("""
## 4. Ablation study (dinilai di VAL)
**Cara membaca:** satu baris tabel = satu eksperimen; hijau = lebih baik; kolom **skor** (bingkai tebal = terbaik) dipakai untuk memilih. Bandingkan A1→A2→A3 untuk efek data, A3 vs A4/A5 untuk efek model, dan A0 untuk manfaat training.

| Run | Model | Data latih | Pertanyaan |
|---|---|---|---|
| A0 | Qwen3-8B (thinking mati) | zero-shot | seberapa baik model terbaik ablation v4/v5 tanpa training? |
| A1 | Qwen3-4B-Instruct-2507 | asli | efek SFT (model Tim 1) |
| A2 | Qwen3-4B-Instruct-2507 | + perturb | efek contoh tidak lolos berlabel pasti |
| A3 | Qwen2.5-7B-Instruct | asli + perturb | model 7B pembanding |
| A4 | Qwen3-8B (thinking mati) | asli | efek ukuran model (dibanding A1) |
| A5 | Qwen3-8B (thinking mati) | asli + perturb | model terbaik ablation sebelumnya + data lengkap |

Semua run memakai hyperparameter dasar `HP0` dan batas baris latih `abl_train` agar adil.
""")
code("""
ABL = [experiment(k, m, x, HP0, VAL, P["abl_train"]) for k, (m, x) in ABLATION.items()]
display(table(ABL, ["model", "data", "baris_latih"], "Ablation (VAL)"))
""")
code("""
a = pd.DataFrame(ABL).set_index("run")
fig, ax = plt.subplots(1, 2, figsize=(17, 4))
a[["s1_bal_acc", "s1_recall_tidak", "s2_acc", "verif_ok"]].plot.bar(ax=ax[0], rot=0, width=.8, colormap="tab10"); ax[0].set_ylim(0, 1); ax[0].set_title("Metrik utama per run")
ax[1].scatter(a.latih_menit + a.eval_menit, a.skor, s=120, c=range(len(a)), cmap="viridis")
for k, r in a.iterrows(): ax[1].annotate(f"{k} {r.model}", (r.latih_menit + r.eval_menit, r.skor), fontsize=8, xytext=(4, 4), textcoords="offset points")
ax[1].set_xlabel("menit (latih + eval)"); ax[1].set_ylabel("skor"); ax[1].set_title("Kualitas vs biaya waktu"); plt.tight_layout(); plt.show()
per = pd.concat({k: pd.read_csv(f"{OUT}/{k}/s1.csv").assign(ok=lambda d: d.gold == d.pred).groupby("kode").ok.mean() for k in a.index}, axis=1)
display(per.style.format("{:.0%}").background_gradient(cmap="RdYlGn", vmin=.3, vmax=1).set_caption("S1 akurasi per checklist × run (VAL)"))
d = lambda x, y: f"{a.loc[x, 'skor'] - a.loc[y, 'skor']:+.3f}" if {x, y} <= set(a.index) else "-"
say(f"Efek SFT (A1 vs A0): {d('A1', 'A0')} · efek perturb 4B (A2 vs A1): {d('A2', 'A1')} · efek perturb 8B (A5 vs A4): {d('A5', 'A4')} · "
    f"efek ukuran 8B vs 4B (A4 vs A1): {d('A4', 'A1')} · Qwen3-8B vs Qwen2.5-7B (A5 vs A3): {d('A5', 'A3')}. Checklist tersulit (rata-rata semua run): <b>{per.mean(axis=1).idxmin()}</b> ({per.mean(axis=1).min():.0%}).")
""")

md("## 5. Pilih kombinasi terbaik\nDipilih dari run yang dilatih (bukan zero-shot) dengan **skor** tertinggi di VAL.")
code("""
best = a[a.data != "zero-shot"].skor.idxmax()
BEST_MODEL, BEST_MIX = a.loc[best, "model_id"], ABLATION[best][1]
gain = a.loc[best, "skor"] - a.loc["A0", "skor"]
display(Markdown(f"### 🏆 {best}: `{BEST_MODEL}` + data `{a.loc[best, 'data']}`\\nskor {a.loc[best, 'skor']:.3f} (zero-shot A0 {a.loc['A0', 'skor']:.3f}, naik {gain:+.3f}) · S1 balanced acc {a.loc[best, 's1_bal_acc']:.1%} · S2 {a.loc[best, 's2_acc']:.1%}"))
""")

md("## 6. Tuning hyperparameter\nGrid kecil pada kombinasi terbaik (1 epoch, `tune_train` baris, dinilai di VAL): **learning rate** dan **LoRA rank** (alpha = 2×r).")
code("""
TUNE = [experiment(f"T{i}_lr{g['lr']:.0e}_r{g['r']}", BEST_MODEL, BEST_MIX, {**HP0, **g}, VAL, P["tune_train"]) for i, g in enumerate(GRID)]
display(table(TUNE, ["lr", "r", "baris_latih"], "Tuning (VAL)"))
t = pd.DataFrame(TUNE)
fig, ax = plt.subplots(1, 2, figsize=(13, 3.8))
t.pivot_table(index="lr", columns="r", values="skor").plot.bar(ax=ax[0], rot=0, title="Skor per lr × LoRA r"); ax[0].set_ylim(t.skor.min() - .05, min(1, t.skor.max() + .05))
for _, r in t.iterrows():
    lg = pd.read_csv(f"{OUT}/{r.run}/log.csv").dropna(subset=["loss"]); ax[1].plot(lg.step, lg.loss, label=r.run)
ax[1].set_title("Training loss"); ax[1].legend(fontsize=7); plt.tight_layout(); plt.show()
HP = {**HP0, **GRID[int(t.skor.idxmax())], "epochs": P["final_epochs"]}
say(f"Hyperparameter terpilih: <b>lr {HP['lr']}</b>, <b>LoRA r {HP['r']}</b> (alpha {HP['alpha']}), epoch final {HP['epochs']}. "
    f"Selisih skor terbaik vs terburuk grid: {t.skor.max() - t.skor.min():.3f}" + (" (kecil: hasil tidak sensitif terhadap hyperparameter)." if t.skor.max() - t.skor.min() < .02 else "."), "ok")
""")

md("## 7. Training final dan evaluasi TEST\nModel terbaik dilatih ulang dengan **semua baris latih** dan hyperparameter terpilih, lalu dinilai **sekali** di TEST.")
code("""
FINAL, model, tk = experiment("FINAL", BEST_MODEL, BEST_MIX, HP, TEST, None, keep=True)
ZS = experiment("TEST_zeroshot", BEST_MODEL, None, HP0, TEST)
display(table([ZS, FINAL], ["model", "data", "baris_latih"], "TEST: zero-shot vs model final"))
say(f"Di TEST: S1 balanced accuracy {ZS['s1_bal_acc']:.1%} → <b>{FINAL['s1_bal_acc']:.1%}</b>, recall tidak lolos {ZS['s1_recall_tidak']:.1%} → <b>{FINAL['s1_recall_tidak']:.1%}</b>, "
    f"S2 {ZS['s2_acc']:.1%} → <b>{FINAL['s2_acc']:.1%}</b>, lolos verifier {ZS['verif_ok']:.1%} → <b>{FINAL['verif_ok']:.1%}</b> (zero-shot → final).", "ok" if FINAL["skor"] > ZS["skor"] else "warn")
""")

md("### 7.1 Matriks evaluasi\n**Cara membaca:** *precision tidak lolos* = dari yang ditandai kurang, berapa yang memang kurang; *recall tidak lolos* = dari TOR yang memang kurang, berapa yang tertangkap (paling penting bagi reviewer). Confusion matrix: diagonal = benar, di luar diagonal = jenis kesalahan.")
code("""
s1, s2, R = (pd.read_csv(f"{OUT}/FINAL/{f}.csv") for f in ("s1", "s2", "rows"))
print("S1 — per TOR × checklist (gabungan jendela)\\n", classification_report(s1.gold, s1.pred, labels=[False, True], target_names=["tidak lolos", "lolos"], digits=3, zero_division=0))
if len(s2): print("S2 — kategori RO\\n", classification_report(s2.gold, s2.pred, labels=KAT, digits=3, zero_division=0))
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
for x, (d, lab, ttl) in zip(ax, [(s1, ["False", "True"], "S1 (False = tidak lolos)"), (s2, KAT, "S2")]):
    cm = confusion_matrix(d.gold.astype(str), d.pred.astype(str), labels=lab); x.imshow(cm, cmap="Blues")
    x.set_xticks(range(len(lab)), lab); x.set_yticks(range(len(lab)), lab); x.set_xlabel("prediksi"); x.set_ylabel("gold"); x.set_title(ttl)
    for i in range(len(lab)):
        for j in range(len(lab)): x.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
plt.tight_layout(); plt.show()
grp = lambda k: s1.assign(ok=s1.gold == s1.pred).groupby(k).agg(n=("ok", "size"), akurasi=("ok", "mean"), recall_tidak=("ok", lambda o: o[~s1.loc[o.index, "gold"]].mean()))
display(pd.concat({"checklist": grp("kode"), "sumber TOR": grp("tor"), "gaya": grp("gaya"), "asal": grp("asal")}).style.format({"akurasi": "{:.1%}", "recall_tidak": "{:.1%}"}, na_rep="-")
        .background_gradient(subset=["akurasi"], cmap="RdYlGn", vmin=.4, vmax=1).set_caption("S1 per checklist, sumber TOR, gaya input, asal baris"))
display(R.err.value_counts().rename("baris").to_frame().style.set_caption("Kesalahan format / verifier pada jawaban model final"))
fp, fn = int((s1.pred & ~s1.gold).sum()), int((~s1.pred & s1.gold).sum())
g1 = s1.assign(ok=s1.gold == s1.pred).groupby("kode").ok.mean()
say(f"S1: {fp} false positive (TOR kurang dinilai lolos, paling berisiko bagi reviewer) dan {fn} false negative. Checklist terlemah: <b>{g1.idxmin()}</b> ({g1.min():.0%}); terkuat: <b>{g1.idxmax()}</b> ({g1.max():.0%}).")
""")

md("### 7.2 Analisis kesalahan\nContoh jawaban salah (false positive = TOR kurang tetapi dinilai lolos; false negative = sebaliknya).")
code("""
PRED = {json.dumps(p["meta"], sort_keys=True): p["pred"] for p in map(json.loads, open(f"{OUT}/FINAL/pred.jsonl"))}
wrong = lambda want: [r for r in TEST if r["meta"]["kind"] == "S1" and r["meta"]["label"] is want and (parse(PRED[json.dumps(r["meta"], sort_keys=True)]) or {}).get("lolos") is (not want)]
for nama, rs in (("FALSE POSITIVE (gold tidak lolos)", wrong(False)), ("FALSE NEGATIVE (gold lolos)", wrong(True))):
    display(Markdown(f"#### {nama}: {len(rs)} baris"))
    for r in rs[:2]: card(r, PRED[json.dumps(r["meta"], sort_keys=True)])
""")

md("## 8. Demo inferensi dan penyimpanan\nFungsi `nilai()` dipakai backend: satu request (system + user v8.4) → JSON jawaban. Adapter final ada di `OUT/FINAL/adapter`.")
code("""
def nilai(prompt):
    out = generate(model, tk, [{"prompt": prompt}])[0]
    return parse(out) or out

r = random.Random(1).choice([x for x in TEST if x["meta"]["kind"] == "S1"])
card(r, json.dumps(nilai(r["prompt"]), ensure_ascii=False, indent=1))
json.dump({"model": BEST_MODEL, "data": sorted(BEST_MIX), "hp": HP, "test": FINAL, "profil": PROFIL}, open(f"{OUT}/FINAL/model_card.json", "w"), indent=1, default=float)
display(Markdown(f"✅ **Selesai.** Adapter: `{OUT}/FINAL/adapter` · ringkasan: `{OUT}/FINAL/model_card.json`\\n\\n"
                 f"| | S1 bal acc | S1 recall tidak | S2 acc | verifier |\\n|---|---|---|---|---|\\n"
                 f"| zero-shot | {ZS['s1_bal_acc']:.1%} | {ZS['s1_recall_tidak']:.1%} | {ZS['s2_acc']:.1%} | {ZS['verif_ok']:.1%} |\\n"
                 f"| **final** | **{FINAL['s1_bal_acc']:.1%}** | **{FINAL['s1_recall_tidak']:.1%}** | **{FINAL['s2_acc']:.1%}** | **{FINAL['verif_ok']:.1%}** |"))
""")

nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"gpuType": "A100", "provenance": []},
      "kernelspec": {"display_name": "Python 3", "name": "python3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 0}
for c in nb["cells"]:
    c["source"] = [l + "\n" for l in c["source"].split("\n")]; c["source"][-1] = c["source"][-1].rstrip("\n")
out = os.path.join(os.path.dirname(__file__), "AITF_LLM_v8_sft_pipeline.ipynb")
json.dump(nb, open(out, "w"), ensure_ascii=False, indent=1)
print(out, len(cells), "cell")
