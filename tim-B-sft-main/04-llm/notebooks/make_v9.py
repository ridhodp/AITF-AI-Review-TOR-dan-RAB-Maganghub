"""Bangun AITF_LLM_v9_qwen8b.ipynb: EDA mendalam -> ablation subset -> tuning kecil -> training final Qwen3-8B (muat dalam anggaran waktu) -> evaluasi TEST.
Ramah dark mode Colab: callout memakai warna transparan dan teks mewarisi tema; grafik memakai tema TEMA."""
import json, os

cells = []
md = lambda s: cells.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n")})
code = lambda s: cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md(r"""
# SFT Penilai TOR dengan Qwen3-8B (prompt v8.4)
### EDA mendalam → Ablation subset → Tuning kecil → Training final → Evaluasi TEST

Notebook ini melatih **Qwen3-8B (thinking mati) + LoRA** sebagai penilai TOR untuk dua tugas, di **Google Colab A100**, dengan target **total < 5 jam**.

| Tugas | Input | Output JSON |
|---|---|---|
| **S1** checklist | satu checklist + evidence TOR (≤ ±2.000 token per jendela) | `{"bukti":[{id,bagian,isi}], "alasan", "lolos", "saran"}` |
| **S2** kategori RO | definisi K1-K3 (+ sisa K4) + evidence TOR | `{"ciri":{K1..K3:{ada,bukti}}, "alasan", "kategori"}` |

| Bagian | Isi | Waktu A100 |
|---|---|---|
| 1. Setup | instalasi, tema, anggaran waktu | ±5 menit |
| 2. EDA | 13 analisis: integritas, near-duplicate, label, token, evidence, grounding, shortcut, baseline, per checklist, per ronde | ±10 menit (CPU cukup) |
| 3. Rencana | subset ablation + DEV bertingkat, perkiraan waktu | <1 menit |
| 4-5. Ablation | 5 run Qwen3-8B pada **800 baris** yang sama: efek SFT, ronde data, perturbasi, penyeimbangan | ±85 menit |
| 6. Tuning | 1 konfigurasi pembanding (lr 2e-4) pada data terbaik | ±20 menit |
| 7. Final | jumlah baris **dihitung otomatis** dari sisa anggaran waktu dan throughput terukur | ±2 jam |
| 8. Evaluasi | TEST sekali: metrik + interval kepercayaan, per checklist/ronde, confusion matrix, analisis kesalahan | ±25 menit |
| 9. Demo | `nilai()`, model card, saran lanjutan | <2 menit |

**Sebelum mulai:** Runtime → **A100** · Secrets (ikon kunci) → `HF_TOKEN` + Notebook access · pintasan folder **AITF** ke *My Drive*.
Semua hasil disimpan ke Drive; bila Colab terputus, jalankan ulang dari atas — run yang sudah selesai dilewati dan training final dilanjutkan dari checkpoint.
""")

md("## 1. Setup\n`TEMA = \"gelap\"` untuk Colab dark mode, `\"terang\"` untuk light mode (hanya memengaruhi grafik; kotak penjelasan otomatis menyesuaikan).")
code(r"""
import os
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
from google.colab import drive, userdata
if not os.environ.get("AITF_DATA") and not os.path.exists("/content/drive/MyDrive"): drive.mount("/content/drive")
!pip -q uninstall -y torchao
!pip -q install -U "transformers>=4.51" "trl>=0.19" "peft>=0.15" accelerate datasets

import os, re, json, gc, time, random, html, inspect, warnings
from collections import Counter, defaultdict
import torch, pandas as pd, numpy as np, matplotlib.pyplot as plt
from cycler import cycler
from IPython.display import display, HTML, Markdown
from huggingface_hub import login
from datasets import Dataset
import transformers
from transformers import AutoTokenizer, AutoModelForCausalLM
from transformers.trainer_utils import get_last_checkpoint
from peft import LoraConfig, PeftModel
from trl import SFTConfig, SFTTrainer
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score, classification_report
from sklearn.linear_model import LogisticRegression
from sklearn.feature_extraction.text import TfidfVectorizer
warnings.filterwarnings("ignore"); transformers.logging.set_verbosity_error()
try: HF_TOKEN = userdata.get("HF_TOKEN")
except Exception: HF_TOKEN = os.environ.get("HF_TOKEN")
if HF_TOKEN: login(token=HF_TOKEN)   # Qwen3-8B publik: token hanya mempercepat unduhan, tidak wajib

DATA_DIR = os.environ.get("AITF_DATA", "/content/drive/MyDrive/AITF/01-data/sft_v84_all")   # gabungan v84 + v84b + v84c + perturbasi, tanpa augmentasi
OUT = os.environ.get("AITF_OUT", "/content/drive/MyDrive/AITF_train/v9_qwen8b")
MODEL_ID = "Qwen/Qwen3-8B"
TEMA = "gelap"
BUDGET_JAM = 4.7          # anggaran total notebook (jam); ukuran training final menyesuaikan
FINAL_N = None            # isi angka untuk memaksa jumlah baris training final
SEED, MAX_LEN = 42, 4096
GEN_TOK = 90000 if torch.cuda.is_available() and torch.cuda.get_device_properties(0).total_memory > 60e9 else 36000  # token (prompt + jawaban) per batch generate
ABL_N, DEV_N, ZS_TEST_N = 800, 240, 300
HP0 = dict(lr=1e-4, r=16, alpha=32, dropout=.05, epochs=1, batch=2, accum=8)
os.makedirs(OUT, exist_ok=True)

# ---- jam anggaran: disimpan di Drive agar tetap benar setelah Colab terputus (direset bila > 12 jam)
tf = f"{OUT}/t_start.json"
T_START = json.load(open(tf))["t"] if os.path.exists(tf) and time.time() - json.load(open(tf))["t"] < 12 * 3600 else time.time()
json.dump({"t": T_START}, open(tf, "w"))

# ---- tema: warna terbaca di light dan dark mode
PAL = dict(ok="#2BB673", bad="#E4572E", info="#4C9BE8", warn="#E8A33D", ungu="#9B7BD8", abu="#8A8F98")
SERI = ["#4C9BE8", "#E8A33D", "#2BB673", "#E4572E", "#9B7BD8", "#43BCCD", "#D96BA8", "#8A8F98"]
LBL = {True: PAL["ok"], False: PAL["bad"], "True": PAL["ok"], "False": PAL["bad"]}
plt.style.use("dark_background" if TEMA == "gelap" else "default")
BG = "#202124" if TEMA == "gelap" else "#ffffff"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "axes.prop_cycle": cycler(color=SERI),
                     "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .25, "figure.dpi": 110,
                     "font.size": 10, "axes.titleweight": "bold", "axes.titlesize": 11, "legend.frameon": False})
LINE = "rgba(128,128,128,.35)"; TINT = "rgba(128,128,128,.10)"

def say(text, kind="info"):
    c, ic = {"ok": (PAL["ok"], "✅"), "warn": (PAL["warn"], "⚠️"), "info": (PAL["info"], "💡"), "bad": (PAL["bad"], "⛔")}[kind]
    display(HTML(f'<div style="border-left:4px solid {c};background:{c}22;padding:9px 13px;margin:8px 0;border-radius:6px;font-size:13px;line-height:1.55">{ic} {text}</div>'))

def kpi(items):
    box = "".join(f'<div style="flex:1;min-width:120px;border:1px solid {LINE};border-radius:10px;padding:10px 14px">'
                  f'<div style="font-size:11px;opacity:.7;text-transform:uppercase;letter-spacing:.04em">{k}</div>'
                  f'<div style="font-size:22px;font-weight:700;color:{c}">{v}</div></div>' for k, v, c in items)
    display(HTML(f'<div style="display:flex;gap:10px;flex-wrap:wrap;margin:8px 0">{box}</div>'))

def sty(d, cap):
    return d.style.set_caption(cap).set_table_styles([{"selector": "caption", "props": "caption-side:top;text-align:left;font-weight:600;font-size:13px;padding:4px 0"},
                                                     {"selector": "th", "props": f"border-bottom:1px solid {LINE};padding:4px 8px"},
                                                     {"selector": "td", "props": "padding:4px 8px"}])

def jam(tahap):
    used = (time.time() - T_START) / 3600; f = min(1, used / BUDGET_JAM); c = PAL["ok"] if f < .7 else PAL["warn"] if f < .95 else PAL["bad"]
    display(HTML(f'<div style="font-size:12px;margin:6px 0">⏱️ <b>{tahap}</b> · terpakai {used:.2f} / {BUDGET_JAM} jam'
                 f'<div style="height:8px;border-radius:4px;background:{TINT};margin-top:4px"><div style="width:{f:.0%};height:8px;border-radius:4px;background:{c}"></div></div></div>'))

gpu = f"{torch.cuda.get_device_name(0)} · {torch.cuda.get_device_properties(0).total_memory / 1e9:.0f} GB" if torch.cuda.is_available() else "TANPA GPU (EDA saja)"
kpi([("GPU", gpu, PAL["info"]), ("Model", MODEL_ID.split("/")[1], PAL["ungu"]), ("Anggaran", f"{BUDGET_JAM} jam", PAL["warn"]), ("Tema", TEMA, PAL["abu"])])
jam("setup selesai")
""")

# ============================== EDA
md(r"""
## 2. Exploratory Data Analysis
### 2.1 Ringkasan dan format
Data Drive berformat `messages` + `meta`, diubah ke **prompt-completion** (seperti Tim 1) agar loss hanya dihitung pada jawaban.
`meta` tidak masuk ke model; dipakai untuk analisis dan split.

| Kolom meta | Arti |
|---|---|
| `ronde` | generator: **v84** (peta + retrieval, S1 + S2), **v84b** (retrieval Top-5 saja), **v84c** (peta, parafrase, tanpa S2) |
| `asal` | **asli** = jawaban guru lolos gerbang · **perturb** = bukti dihapus dari TOR sehingga label pasti *tidak lolos* |
| `gaya` | `peta` = bab dipilih lewat judul · `ret` = Top-5 retrieval |
| `varian` | `asli` / `para` (pertanyaan diparafrase) / `tambahan` (checklist baru, uji generalisasi) |
""")
code(r"""
def load(split):
    rs = []
    for l in open(f"{DATA_DIR}/{split}.jsonl", encoding="utf-8"):
        r = json.loads(l); m = r["messages"]; a = json.loads(m[2]["content"]); k = r["meta"]["kind"]
        rs.append({"prompt": m[:2], "completion": m[2:], "meta": {**r["meta"], "split": split, "label": a["lolos"] if k == "S1" else a["kategori"]}})
    return rs

D = {s: load(s) for s in ("train", "val", "test")}
rows = [r for s in D for r in D[s]]
df = pd.DataFrame([r["meta"] for r in rows])
df["n_jendela"] = df.jendela.str[1]
df["tor"] = np.where(df.family.str.startswith("R-"), "asli", "sintetis")
df["lbl"] = df.label.astype(str)
kpi([("Total baris", f"{len(df):,}", PAL["info"]), ("Train / Val / Test", " / ".join(f"{len(D[s]):,}" for s in D), PAL["abu"]),
     ("TOR unik", df.doc.nunique(), PAL["ungu"]), ("Keluarga TOR", df.family.nunique(), PAL["ungu"]),
     ("S1 lolos (train)", f"{df[(df.kind == 'S1') & (df.split == 'train')].label.astype(bool).mean():.0%}", PAL["ok"]), ("Baris S2", f"{(df.kind == 'S2').sum():,}", PAL["warn"])])

raw = json.loads(open(f"{DATA_DIR}/train.jsonl", encoding="utf-8").readline())
cut = lambda m: [{**x, "content": x["content"][:150] + " ..."} for x in m]
pre = f"white-space:pre-wrap;font-size:11.5px;background:{TINT};border-radius:8px;padding:10px;margin:0"
display(HTML(f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><div><b>Di Drive: messages + meta</b><pre style="{pre}">'
             f'{html.escape(json.dumps({"messages": cut(raw["messages"]), "meta": raw["meta"]}, ensure_ascii=False, indent=1))}</pre></div>'
             f'<div><b>Di notebook: prompt-completion</b><pre style="{pre}">{html.escape(json.dumps({"prompt": cut(raw["messages"][:2]), "completion": cut(raw["messages"][2:])}, ensure_ascii=False, indent=1))}</pre></div></div>'))
display(sty(pd.crosstab([df.ronde, df.asal, df.kind], df.split, margins=True, margins_name="total"), "Baris per ronde × asal × tugas × split").background_gradient(cmap="Blues", axis=None))
say(f"Train didominasi S1 ({(df[df.split == 'train'].kind == 'S1').mean():.0%}); S2 hanya ada di ronde v84 ({(df.kind == 'S2').sum()} baris), sehingga metrik S2 lebih berisik. "
    f"Perturbasi = {(df.asal == 'perturb').mean():.0%} dari semua baris.")
""")

md(r"""
### 2.2 Integritas: duplikat, konflik label, kebocoran
- *prompt duplikat* = input sama persis · *konflik label* = input sama, label berbeda (berbahaya)
- *kebocoran* = keluarga TOR yang sama ada di dua split (membuat skor TEST terlalu bagus). Split dibagi **per keluarga TOR**, jadi angka kebocoran harus 0.
""")
code(r"""
df["h_user"] = [hash(r["prompt"][1]["content"]) for r in rows]
df["h_full"] = [hash(r["prompt"][1]["content"] + r["completion"][0]["content"]) for r in rows]
dup = pd.DataFrame([{"split": s, "baris": len(g), "prompt duplikat": int(g.h_user.duplicated().sum()), "prompt+jawaban duplikat": int(g.h_full.duplicated().sum()),
                     "konflik label": int((g.groupby("h_user").label.nunique() > 1).sum())} for s, g in df.groupby("split")]).set_index("split")
fam = {s: set(df[df.split == s].family) for s in D}
leak = pd.DataFrame([{"cek": f"keluarga TOR {a} ∩ {b}", "jumlah": len(fam[a] & fam[b])} for a, b in (("train", "val"), ("train", "test"), ("val", "test"))]
                    + [{"cek": "prompt identik lintas split", "jumlah": int((df.groupby("h_user").split.nunique() > 1).sum())}]).set_index("cek")
display(HTML(f'<div style="display:flex;gap:24px;flex-wrap:wrap"><div>{sty(dup, "Duplikat per split").to_html()}</div><div>{sty(leak, "Kebocoran antar split").to_html()}</div></div>'))
bad = int(dup.values[:, 1:].sum() + leak.jumlah.sum())
say("Bersih: tidak ada duplikat, konflik label, maupun kebocoran antar split." if bad == 0 else f"Ditemukan {bad} kasus. Kebocoran harus 0; duplikat kecil wajar bila checklist berbeda berbagi evidence.", "ok" if bad == 0 else "warn")
""")

md(r"""
### 2.3 Near-duplicate (MinHash)
Duplikat persis sudah 0, tetapi baris bisa **hampir sama** (mis. pertanyaan diparafrase pada evidence yang sama, atau jendela yang tumpang-tindih).
MinHash 64 permutasi atas shingle 5 kata, dibandingkan **dalam checklist yang sama**. Yang dicari:
1. near-duplicate **lintas split** (kebocoran terselubung, harus ±0)
2. near-duplicate **dengan label berbeda** (indikasi label noise)
3. seberapa banyak train yang redundan (mengurangi nilai baris tambahan)
""")
code(r"""
NP, BANDS = 64, 16
rg = np.random.default_rng(0); MA = rg.integers(1, 2**31 - 1, NP, dtype=np.uint64); MB = rg.integers(0, 2**31 - 1, NP, dtype=np.uint64); PR = np.uint64(2**31 - 1)
def sig(t, k=5):
    w = re.findall(r"\w+", t.lower()); sh = {hash(" ".join(w[i:i + k])) & 0xFFFFFFFF for i in range(max(1, len(w) - k + 1))}
    x = np.fromiter(sh, dtype=np.uint64); return ((x[:, None] * MA + MB) % PR).min(0)
t0 = time.time(); S = np.stack([sig(r["prompt"][1]["content"]) for r in rows])
pairs = set()
for kode, idx in df.groupby("kode").indices.items():
    for b in range(BANDS):
        buck = defaultdict(list)
        for i in idx: buck[S[i, b * 4:(b + 1) * 4].tobytes()].append(i)
        for v in buck.values():
            if 1 < len(v) < 200: pairs.update((v[x], v[y]) for x in range(len(v)) for y in range(x + 1, len(v)))
P_ = pd.DataFrame([(i, j, (S[i] == S[j]).mean()) for i, j in pairs], columns=["i", "j", "jac"])
P_ = P_[P_.jac >= .8]
P_["lintas_split"] = df.split.values[P_.i] != df.split.values[P_.j]
P_["beda_label"] = df.lbl.values[P_.i] != df.lbl.values[P_.j]
P_["ronde"] = [" vs ".join(sorted({a, b})) for a, b in zip(df.ronde.values[P_.i], df.ronde.values[P_.j])]
nd = pd.DataFrame({f"≥{t:.2f}": {"pasangan": int((P_.jac >= t).sum()), "lintas split": int(((P_.jac >= t) & P_.lintas_split).sum()),
                                 "label berbeda": int(((P_.jac >= t) & P_.beda_label).sum()),
                                 "baris train terlibat": len(set(P_[(P_.jac >= t) & (df.split.values[P_.i] == "train")][["i", "j"]].values.ravel()))} for t in (.8, .9, .95)}).T
fig, ax = plt.subplots(1, 2, figsize=(15, 3.6))
ax[0].hist(P_.jac, bins=40, color=PAL["info"]); ax[0].set_title("Sebaran kemiripan pasangan kandidat (Jaccard ≥ 0.8)"); ax[0].set_xlabel("Jaccard")
P_[P_.jac >= .9].ronde.value_counts().plot.barh(ax=ax[1], color=PAL["ungu"]); ax[1].set_title("Pasangan ≥0.9 menurut ronde")
plt.tight_layout(); plt.show()
display(sty(nd, f"Near-duplicate dalam checklist yang sama ({time.time() - t0:.0f} detik)").background_gradient(cmap="Oranges", axis=0))
NOISY = set(P_[(P_.jac >= .95) & P_.beda_label & ~P_.lintas_split][["i", "j"]].values.ravel())
say(f"Lintas split ≥0.9: <b>{nd.loc['≥0.90', 'lintas split']}</b> pasangan (idealnya 0). Pasangan ≥0.95 dengan label berbeda: <b>{nd.loc['≥0.95', 'label berbeda']}</b> "
    f"({len(NOISY)} baris) — biasanya jendela berbeda dari TOR yang sama, atau label guru yang tidak konsisten; baris ini <b>dikeluarkan dari training</b> (bukan dari evaluasi).",
    "ok" if nd.loc["≥0.90", "lintas split"] == 0 else "warn")
""")

md("### 2.4 Distribusi label\nS1: proporsi **tidak lolos** per checklist dan per ronde (kelas minoritas penting untuk recall). S2: kategori K1-K4 (K4 = sisa).")
code(r"""
s1 = df[df.kind == "S1"]
t = s1.pivot_table(index="kode", columns="split", values="label", aggfunc=lambda x: f"{(~x.astype(bool)).mean():.0%} ({len(x)})")
display(sty(t, "% tidak lolos (n baris) per checklist × split"))
fig, ax = plt.subplots(1, 3, figsize=(18, 4.4))
tr1 = s1[s1.split == "train"]
tr1.groupby(["kode", "lbl"]).size().unstack(fill_value=0).reindex(columns=["False", "True"], fill_value=0).plot.barh(stacked=True, ax=ax[0], color=[PAL["bad"], PAL["ok"]]); ax[0].set_title("S1 train per checklist"); ax[0].legend(["tidak lolos", "lolos"])
s1.groupby(["ronde", "asal"]).label.apply(lambda x: x.astype(bool).mean()).unstack().plot.bar(ax=ax[1], rot=0, color=[PAL["info"], PAL["warn"]]); ax[1].set_title("S1: proporsi lolos per ronde × asal"); ax[1].set_ylim(0, 1)
df[df.kind == "S2"].groupby(["split", "label"]).size().unstack(fill_value=0).plot.bar(ax=ax[2], rot=0, color=SERI); ax[2].set_title("S2 kategori per split")
plt.tight_layout(); plt.show()
neg = tr1.groupby("kode").label.apply(lambda x: (~x.astype(bool)).mean()).sort_values()
k2 = df[(df.kind == "S2") & (df.split == "train")].label.value_counts().sort_index()
say(f"Checklist paling jarang tidak lolos: <b>{neg.index[0]}</b> ({neg.iloc[0]:.0%}); paling sering: <b>{neg.index[-1]}</b> ({neg.iloc[-1]:.0%}). S2 train: {', '.join(f'{k} {v}' for k, v in k2.items())}. "
    "Karena tidak seimbang, model dipilih dengan <b>balanced accuracy</b> dan <b>recall tidak lolos</b>, bukan akurasi saja. Penyeimbangan PASS ≤60% diuji sebagai satu run ablation.")
""")

md("### 2.5 Variasi input\nGaya, varian, jumlah jendela, dan sumber TOR per ronde. Variasi tinggi membantu model tidak menghafal satu format.")
code(r"""
fig, ax = plt.subplots(1, 4, figsize=(20, 3.8))
for a, c, title in zip(ax, ["gaya", "varian", "n_jendela", "tor"], ["Gaya input", "Varian baris", "Jumlah jendela", "Sumber TOR"]):
    df.groupby([c, "ronde"]).size().unstack(fill_value=0).plot.barh(stacked=True, ax=a, color=SERI, legend=a is ax[-1]); a.set_title(title)
plt.tight_layout(); plt.show()
per_tor = df[df.asal == "asli"].groupby("doc").size()
say(f"Baris asli per TOR: median {per_tor.median():.0f} (min {per_tor.min()}, maks {per_tor.max()}). Checklist tambahan (generalisasi): {', '.join(sorted(df[df.varian == 'tambahan'].kode.unique()))}.")
""")

md("### 2.6 Token, truncation, dan panjang output\nDihitung dengan tokenizer Qwen3-8B. Baris yang melebihi `MAX_LEN` dibuang dari training; `MAX_NEW` (batas token jawaban saat generate) diambil dari p99.5 panjang output ×1.2.")
code(r"""
tok = AutoTokenizer.from_pretrained(MODEL_ID)
EV = re.compile(r"<e [^>]*>(.*?)</e>", re.S)
ntok = lambda xs: [len(x) for x in tok(xs, add_special_tokens=False)["input_ids"]]
T = pd.DataFrame({"system": ntok([r["prompt"][0]["content"] for r in rows]), "user": ntok([r["prompt"][1]["content"] for r in rows]),
                  "evidence": ntok([" ".join(EV.findall(r["prompt"][1]["content"])) for r in rows]), "output": ntok([r["completion"][0]["content"] for r in rows])})
T["total"] = T.system + T.user + T.output + 16
df["n_tok"], df["n_out"] = T.total.values, T.output.values
UT = {id(r): n for r, n in zip(rows, T.total)}
MAX_NEW = int(min(1024, T.output.quantile(.995) * 1.2 + 16))
display(sty(pd.concat([df[["kind"]], T], axis=1).groupby("kind")[["system", "user", "evidence", "output", "total"]].describe(percentiles=[.5, .95]).T.round(0), "Token per bagian").background_gradient(cmap="Blues", axis=1))
fig, ax = plt.subplots(1, 3, figsize=(19, 3.8))
for (k, g), c in zip(df.groupby("ronde"), SERI): ax[0].hist(g.n_tok, bins=60, alpha=.6, label=k, color=c)
ax[0].axvline(MAX_LEN, c=PAL["bad"], ls="--", label=f"MAX_LEN {MAX_LEN}"); ax[0].legend(); ax[0].set_title("Total token per baris")
pd.concat([df[["kind"]], T], axis=1).groupby("kind")[["system", "evidence", "output"]].mean().assign(lainnya=T.groupby(df.kind).user.mean() - T.groupby(df.kind).evidence.mean()).plot.barh(stacked=True, ax=ax[1], color=SERI); ax[1].set_title("Rata-rata komposisi token")
ax[2].hist(T.output, bins=50, color=PAL["ungu"]); ax[2].axvline(MAX_NEW, c=PAL["bad"], ls="--", label=f"MAX_NEW {MAX_NEW}"); ax[2].legend(); ax[2].set_title("Token output (jawaban)")
plt.tight_layout(); plt.show()
say(f"Rata-rata <b>{T.total.mean():.0f}</b> token per baris (p95 {T.total.quantile(.95):.0f}); evidence ±{(T.evidence / T.total).mean():.0%} dari total. "
    f"<b>{(T.total > MAX_LEN).sum()}</b> baris melebihi MAX_LEN (dibuang dari training). MAX_NEW = <b>{MAX_NEW}</b> token.")
""")

md("### 2.7 Evidence dan grounding jawaban\nBerapa blok evidence per baris, bab TOR yang paling sering dipakai, dan seberapa **membumi** kutipan `bukti.isi` terhadap teks evidence yang dirujuk (porsi kata kutipan yang ada di blok evidence).")
code(r"""
EVID = re.compile(r'<e id="([TR]\d+)" s="([^"]*)"([^>]*)>(.*?)</e>', re.S)
W = lambda t: set(re.findall(r"[a-z]{4,}", str(t).casefold()))
def bukti_of(a, kind): return (a.get("bukti") or []) if kind == "S1" else [b for c in (a.get("ciri") or {}).values() for b in (c.get("bukti") or [])]
E = []
for r in rows:
    u, a = r["prompt"][1]["content"], json.loads(r["completion"][0]["content"]); ev = {i: (s, x, t) for i, s, x, t in EVID.findall(u)}
    gr = [len(W(b.get("isi")) & W(ev[b["id"]][2])) / max(1, len(W(b.get("isi")))) for b in bukti_of(a, r["meta"]["kind"]) if b.get("id") in ev]
    E.append({"n_T": sum(i[0] == "T" for i in ev), "n_R": sum(i[0] == "R" for i in ev), "n_tabel": sum('t="tabel"' in x for _, x, _ in ev.values()),
              "n_bukti": len(bukti_of(a, r["meta"]["kind"])), "grounding": np.mean(gr) if gr else np.nan})
E = pd.DataFrame(E); df = pd.concat([df.drop(columns=[c for c in E if c in df], errors="ignore"), E], axis=1)
display(sty(df.groupby("kode")[["n_T", "n_R", "n_tabel", "n_bukti", "grounding"]].mean().round(2), "Rata-rata per checklist").background_gradient(cmap="Purples", subset=["n_T", "n_bukti"]).background_gradient(cmap="RdYlGn", subset=["grounding"], vmin=.5, vmax=1))
bab = Counter(s for r in D["train"] if r["meta"]["asal"] == "asli" for i, s, _, _ in EVID.findall(r["prompt"][1]["content"]) if i[0] == "T")
fig, ax = plt.subplots(1, 2, figsize=(17, 4.5))
pd.Series(dict(bab.most_common(15))).sort_values().plot.barh(ax=ax[0], color=PAL["info"]); ax[0].set_title("15 bab TOR tersering sebagai evidence (train asli)")
for (k, g), c in zip(df.groupby("ronde"), SERI): ax[1].hist(g.grounding.dropna(), bins=30, alpha=.6, label=k, color=c)
ax[1].legend(); ax[1].set_title("Grounding kutipan bukti (1 = semua kata ada di evidence)")
plt.tight_layout(); plt.show()
say(f"Median grounding {df.grounding.median():.0%}; {(df.grounding < .5).mean():.1%} baris punya kutipan dengan grounding < 50% (verifier di 2.12 menandai yang benar-benar salah).")
""")

md("### 2.8 Jawaban target\nPanjang alasan/saran per label, dan **kata pembeda** pada `alasan` antara lolos dan tidak lolos (log-odds dengan smoothing). Kata pembeda yang masuk akal (mis. *tidak ditemukan*, *belum*) menandakan alasan guru konsisten dengan labelnya.")
code(r"""
A = pd.DataFrame([{"kind": r["meta"]["kind"], "label": str(r["meta"]["label"]), "kata_alasan": len(a["alasan"].split()), "kata_saran": len(str(a.get("saran") or "").split()), "alasan": a["alasan"]}
                  for r in rows for a in [json.loads(r["completion"][0]["content"])]])
display(sty(A.groupby(["kind", "label"])[["kata_alasan", "kata_saran"]].agg(["mean", "median", "max"]).round(1), "Panjang jawaban per label (kata)").background_gradient(cmap="Oranges", axis=0))
cnt = {v: Counter(w for x in A[(A.kind == "S1") & (A.label == v)].alasan for w in set(re.findall(r"[a-z]{4,}", x.lower()))) for v in ("True", "False")}
n = {v: sum(cnt[v].values()) for v in cnt}; voc = [w for w in set(cnt["True"]) | set(cnt["False"]) if cnt["True"][w] + cnt["False"][w] >= 30]
lo = pd.Series({w: np.log((cnt["True"][w] + 1) / (n["True"] - cnt["True"][w] + 1)) - np.log((cnt["False"][w] + 1) / (n["False"] - cnt["False"][w] + 1)) for w in voc}).sort_values()
top = pd.concat([lo.head(12), lo.tail(12)])
fig, ax = plt.subplots(figsize=(9, 5.5)); top.plot.barh(ax=ax, color=[PAL["bad"] if v < 0 else PAL["ok"] for v in top]); ax.set_title("Kata pembeda alasan S1 (kiri = tidak lolos, kanan = lolos)"); plt.tight_layout(); plt.show()
""")

md(r"""
### 2.9 Shortcut dan baseline klasik
Apakah label bisa ditebak **tanpa membaca isi** (panjang, jumlah blok, checklist, gaya)? Bila ya, model berisiko belajar jalan pintas.
Lalu baseline TF-IDF + regresi logistik dari teks evidence menjadi **angka minimum yang harus dikalahkan LLM** (dinilai di VAL, S1).
""")
code(r"""
S1M = (df.kind == "S1").values
feat = pd.get_dummies(df[["n_tok", "n_T", "n_R", "n_tabel", "n_jendela", "kode", "gaya", "ronde"]], columns=["kode", "gaya", "ronde"], dtype=float)
y = df.label.astype(bool).values
mtr, mva = S1M & (df.split == "train").values, S1M & (df.split == "val").values
base = {"mayoritas (selalu lolos)": balanced_accuracy_score(y[mva], np.ones(mva.sum(), bool))}
lr_f = LogisticRegression(max_iter=3000, class_weight="balanced").fit((feat[mtr] - feat[mtr].mean()) / (feat[mtr].std() + 1e-9), y[mtr])
base["fitur dangkal (panjang, blok, checklist, gaya)"] = balanced_accuracy_score(y[mva], lr_f.predict((feat[mva] - feat[mtr].mean()) / (feat[mtr].std() + 1e-9)))
txt = np.array([r["prompt"][1]["content"] for r in rows], dtype=object)
tf = TfidfVectorizer(max_features=60000, ngram_range=(1, 2), min_df=3, sublinear_tf=True)
Xtr = tf.fit_transform(txt[mtr]); lr_t = LogisticRegression(max_iter=3000, C=4, class_weight="balanced").fit(Xtr, y[mtr])
base["TF-IDF + regresi logistik"] = balanced_accuracy_score(y[mva], lr_t.predict(tf.transform(txt[mva])))
BASELINE = pd.Series(base, name="balanced acc VAL")
fig, ax = plt.subplots(1, 2, figsize=(16, 3.8))
BASELINE.plot.barh(ax=ax[0], color=[PAL["abu"], PAL["warn"], PAL["info"]]); ax[0].set_xlim(0, 1); ax[0].set_title("Baseline S1 (balanced accuracy, VAL)")
for i, v in enumerate(BASELINE): ax[0].text(v + .01, i, f"{v:.1%}", va="center")
q = pd.qcut(df[S1M].n_tok, 10, duplicates="drop"); df[S1M].groupby(q).label.apply(lambda x: x.astype(bool).mean()).plot(ax=ax[1], marker="o", color=PAL["ok"])
ax[1].set_ylim(0, 1); ax[1].set_title("Proporsi lolos per desil panjang input"); ax[1].tick_params(axis="x", rotation=30)
plt.tight_layout(); plt.show()
sc = base["fitur dangkal (panjang, blok, checklist, gaya)"]
say(f"Fitur dangkal mencapai {sc:.1%} balanced accuracy" + (" — <b>ada sinyal jalan pintas</b>; perhatikan hasil per checklist dan baris perturbasi." if sc > .7 else " — sinyal jalan pintas lemah, label memang butuh membaca isi.")
    + f" Target minimum LLM: kalahkan TF-IDF <b>{base['TF-IDF + regresi logistik']:.1%}</b>.", "warn" if sc > .7 else "ok")
""")

md(r"""
### 2.10 Format input dan output (contoh)
Evidence TOR ditandai `<e id="T1" s="nama bab">` (`t="tabel"` untuk tabel), acuan `<e id="R1" s="dokumen" h="hal">`. Jawaban hanya boleh mengutip id yang ada.
""")
code(r"""
BOX = f"border:1px solid {LINE};border-radius:8px;padding:10px;margin:6px 0;white-space:pre-wrap;font-size:12px;max-height:330px;overflow:auto"
def card(r, pred=None):
    e, m = html.escape, r["meta"]
    u = re.sub(r"(&lt;e id=&quot;[TR]\d+&quot;.*?&gt;|&lt;/e&gt;)", rf'<b style="color:{PAL["info"]}">\1</b>', e(r["prompt"][1]["content"]))
    gold = e(json.dumps(json.loads(r["completion"][0]["content"]), ensure_ascii=False, indent=1))
    extra = f'<div style="{BOX};border-left:4px solid {PAL["warn"]}"><b>PREDIKSI MODEL</b>\n{e(pred)}</div>' if pred is not None else ""
    display(HTML(f'<div style="font-size:14px;font-weight:600;margin-top:12px">{m["kind"]} {m["kode"]} · {m["doc"]} · {m["ronde"]}/{m["asal"]} · {m["gaya"]} · jendela {m["jendela"][0]}/{m["jendela"][1]} · '
                 f'label <span style="color:{LBL.get(m["lbl"] if "lbl" in m else str(m["label"]), PAL["info"])}">{m["label"]}</span></div>'
                 f'<div style="{BOX};background:{TINT}"><b>SYSTEM</b>\n{e(r["prompt"][0]["content"])}</div><div style="{BOX}"><b>USER</b>\n{u}</div>'
                 f'<div style="{BOX};border-left:4px solid {PAL["ok"]}"><b>ASSISTANT (target)</b>\n{gold}</div>{extra}'))
pick = lambda f: random.Random(SEED).choice([r for r in D["train"] if f(r["meta"])])
for f in (lambda m: m["kind"] == "S1" and m["label"] is True and m["ronde"] == "v84b", lambda m: m["asal"] == "perturb" and m["kind"] == "S1", lambda m: m["kind"] == "S2"):
    card(pick(f))
""")

md(r"""
### 2.11 Bedah per checklist
Tiap checklist punya pertanyaan, syarat lolos, pola bab, dan query retrieval sendiri. Klik judul untuk membuka/menutup; contoh lolos dan tidak lolos bisa dibuka di bawahnya.
`X-*` = checklist tambahan (uji generalisasi ke checklist baru dari admin).
""")
code(r"""
PETA = {"II.A.1": ["sampul", "dasar hukum|landasan|yuridis|regulasi|pijakan", "gambaran umum|latar belakang$|pendahuluan|dasar pemikiran", r"\bkpi\b|indikator kinerja"],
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
QS = re.compile(r"CHECKLIST [^:]+: (.*)\nSYARAT LOLOS: (.*)")

def bedah(kode):
    idx = df.index[df.kode == kode]; d = df.loc[idx]; rs = [rows[i] for i in idx]; asli = [r for r in rs if r["meta"]["asal"] == "asli"]
    tanya = Counter((m.group(1), m.group(2)) for r in asli if r["meta"]["kind"] == "S1" for m in [QS.search(r["prompt"][1]["content"])] if m)
    bab = Counter(s for r in asli for i, s, _, _ in EVID.findall(r["prompt"][1]["content"]) if i[0] == "T").most_common(5)
    st = {"baris train/val/test": "/".join(str((d.split == s).sum()) for s in D),
          "% tidak lolos" if kode != "S2" else "kategori": f"{(~d.label.astype(bool)).mean():.0%}" if kode != "S2" else ", ".join(f"{k} {v}" for k, v in sorted(d.label.value_counts().items())),
          "ronde v84 / b / c": " / ".join(f"{(d.ronde == x).mean():.0%}" for x in ("v84", "v84b", "v84c")), "gaya peta / ret": f"{(d.gaya == 'peta').mean():.0%} / {(d.gaya == 'ret').mean():.0%}",
          "multi-jendela": f"{(d.n_jendela > 1).mean():.0%}", "token median": int(d.n_tok.median()), "rata-rata bukti": f"{d.n_bukti.mean():.1f}", "grounding median": f"{d.grounding.median():.0%}", "TOR unik": d.doc.nunique()}
    li = lambda xs: "".join(f"<li>{html.escape(x)}</li>" for x in xs)
    tq = "".join(f"<li><b>{html.escape(q)}</b><br><span style='opacity:.75'>Syarat: {html.escape(sy)}</span> <i>({n} baris)</i></li>" for (q, sy), n in tanya.most_common(2))
    ex = ""
    for want, judul in (((True, "contoh lolos"), (False, "contoh tidak lolos")) if kode != "S2" else ((None, "contoh S2"),)):
        r = next((x for x in asli + rs if want is None or x["meta"]["label"] is want), None)
        if r:
            u = r["prompt"][1]["content"]; ans = json.dumps(json.loads(r["completion"][0]["content"]), ensure_ascii=False, indent=1)
            ex += (f'<details style="margin:6px 0 0 4px"><summary style="cursor:pointer">▸ {judul}: {r["meta"]["doc"]} · {r["meta"]["gaya"]} · {r["meta"]["ronde"]}/{r["meta"]["asal"]}</summary>'
                   f'<pre style="{BOX}">{html.escape(u[:1800])}{" ..." if len(u) > 1800 else ""}</pre><pre style="{BOX};border-left:4px solid {PAL["ok"]}">{html.escape(ans)}</pre></details>')
    display(HTML(f'<details style="border:1px solid {LINE};border-radius:10px;padding:10px 14px;margin:10px 0"><summary style="font-size:15px;font-weight:600;cursor:pointer">{kode} '
                 f'<span style="font-weight:400;font-size:12px;opacity:.7">· {len(d)} baris</span></summary>'
                 f'<div style="display:grid;grid-template-columns:1.3fr 1fr;gap:16px;font-size:12.5px;margin-top:8px"><div>'
                 f'<b>Pertanyaan & syarat lolos</b><ul>{tq or "<li>(definisi kategori K1-K3 di prompt S2)</li>"}</ul>'
                 f'<b>Pola bab (gaya peta)</b><ul>{li(PETA.get(kode, ["(checklist tambahan: pola judul bab khusus)"]))}</ul>'
                 f'<b>Query retrieval (gaya ret)</b><ul><li><code>{html.escape(QUERY.get(kode, "-"))}</code></li></ul></div><div>'
                 f'<b>Statistik</b><table>{"".join(f"<tr><td>{k}</td><td><b>{v}</b></td></tr>" for k, v in st.items())}</table>'
                 f'<b>Bab evidence tersering</b><ul>{li([f"{b} ({n})" for b, n in bab])}</ul></div></div>{ex}</details>'))

for k in [c for c in PETA if c != "S2"] + sorted(k for k in df.kode.unique() if k.startswith("X-")) + ["S2"]:
    bedah(k)
ring = df[S1M].groupby("kode").agg(baris=("doc", "size"), tidak_lolos=("label", lambda x: (~x.astype(bool)).mean()), ret=("gaya", lambda x: (x == "ret").mean()),
                                    multi_jendela=("n_jendela", lambda x: (x > 1).mean()), token_median=("n_tok", "median"), grounding=("grounding", "median"))
display(sty(ring, "Ringkasan semua checklist S1").format({"tidak_lolos": "{:.0%}", "ret": "{:.0%}", "multi_jendela": "{:.0%}", "token_median": "{:.0f}", "grounding": "{:.0%}"})
        .background_gradient(subset=["tidak_lolos", "token_median"], cmap="OrRd"))
""")

md("### 2.12 Kualitas data (verifier v8.4)\nSetiap jawaban target dicek: id bukti ada, isi bukti diambil dari evidence (≥50% kata), lolos wajib punya bukti T\\*, saran konsisten, kategori S2 sesuai urutan, dan tidak ada kata yang membocorkan cara data dibuat. **Fungsi yang sama menilai jawaban model.**")
code(r"""
BAN = re.compile(r"catatan pembuat|pembuat data|dihapus|sintetis|dirusak|\blabel\b", re.I)
URUT, KAT = ["K1", "K2", "K3"], ["K1", "K2", "K3", "K4"]
def verify(user, a, kind):
    try:
        ev, err = {i: s + " " + t for i, s, _, t in EVID.findall(user)}, []
        bad = lambda b: b.get("id") not in ev or (len(W(b.get("isi", ""))) >= 4 and len(W(b.get("isi", "")) & W(ev[b["id"]])) / len(W(b.get("isi", ""))) < .5)
        if kind == "S1":
            if not isinstance(a.get("lolos"), bool): return ["lolos bukan bool"]
            bk = a.get("bukti") or []
            err += ["bukti tidak valid"] * any(bad(b) for b in bk)
            err += ["lolos tanpa bukti T*"] * (a["lolos"] and not any(str(b.get("id", "")).startswith("T") for b in bk))
            err += ["saran tidak konsisten"] * ((not a["lolos"]) != bool(str(a.get("saran") or "").strip()))
        else:
            c = a.get("ciri") or {}
            err += ["bukti tidak valid"] * any(bad(b) for k in c for b in (c[k].get("bukti") or []))
            err += ["kategori tidak urut"] * (a.get("kategori") != next((k for k in URUT if c.get(k, {}).get("ada")), "K4"))
        return err + ["kata terlarang"] * bool(BAN.search(json.dumps(a, ensure_ascii=False)))
    except Exception:
        return ["format salah"]
df["qc"] = ["; ".join(verify(r["prompt"][1]["content"], json.loads(r["completion"][0]["content"]), r["meta"]["kind"])) for r in rows]
qc = df[df.qc != ""].groupby(["ronde", "qc"]).size().rename("baris")
if len(qc): display(sty(qc.to_frame(), "Baris yang ditandai verifier"))
nq = (df.qc != "").sum()
say(f"{nq} dari {len(df):,} baris ({nq / len(df):.2%}) ditandai verifier; baris ini <b>dikeluarkan dari training</b>." , "ok" if nq / len(df) < .01 else "warn")
""")

md("### 2.13 Perbandingan ronde dan kesimpulan EDA\nRingkasan per ronde generator, lalu keputusan yang diambil untuk training.")
code(r"""
rd = df.groupby(["ronde", "asal"]).agg(baris=("doc", "size"), S1_lolos=("label", lambda x: np.mean([v for v in x if isinstance(v, bool)]) if any(isinstance(v, bool) for v in x) else np.nan),
                                       token_median=("n_tok", "median"), bukti=("n_bukti", "mean"), grounding=("grounding", "median"), multi_jendela=("n_jendela", lambda x: (x > 1).mean()),
                                       ret=("gaya", lambda x: (x == "ret").mean()), qc=("qc", lambda x: (x != "").mean()))
display(sty(rd, "Profil per ronde").format({"S1_lolos": "{:.0%}", "token_median": "{:.0f}", "bukti": "{:.1f}", "grounding": "{:.0%}", "multi_jendela": "{:.0%}", "ret": "{:.0%}", "qc": "{:.2%}"})
        .background_gradient(cmap="Blues", subset=["baris"]))
EXCL = set(df.index[df.qc != ""]) | NOISY | set(df.index[df.n_tok > MAX_LEN])
ok_tr = df[(df.split == "train") & ~df.index.isin(EXCL)]
display(Markdown(f'''
| Temuan | Keputusan |
|---|---|
| Kebocoran keluarga TOR = {int(leak.jumlah.sum())}, near-dup lintas split = {nd.loc["≥0.90", "lintas split"]} | evaluasi VAL/TEST dapat dipercaya |
| {len(NOISY)} baris near-dup berlabel berbeda, {nq} baris gagal verifier, {(df.n_tok > MAX_LEN).sum()} baris > MAX_LEN | dikeluarkan dari training → **{len(ok_tr):,}** baris train layak |
| S1 lolos train {df[(df.kind == "S1") & (df.split == "train")].label.astype(bool).mean():.0%} | diuji: dengan vs tanpa penyeimbangan PASS ≤ 60% (B4 vs B3) |
| 3 ronde dengan gaya berbeda | diuji: v84 saja vs semua ronde pada jumlah baris yang sama (B1 vs B2) |
| perturbasi {(df.asal == "perturb").mean():.0%} | diuji: dengan vs tanpa perturbasi (B3 vs B2) |
| baseline TF-IDF {base["TF-IDF + regresi logistik"]:.1%} | LLM harus jauh di atas ini |
| MAX_NEW = {MAX_NEW} token | cukup untuk p99.5 jawaban |
'''))
""")

# ============================== RENCANA
md(r"""
## 3. Rencana eksperimen dan anggaran waktu
- **DEV** (untuk ablation dan tuning) = semua S2 VAL + S1 VAL bertingkat per checklist × label, total `DEV_N` baris. TEST tidak disentuh sampai bagian 8.
- **Subset ablation**: setiap run dilatih pada **`ABL_N` baris** yang diambil bertingkat (checklist × label) dari campuran datanya, jadi perbedaan skor berasal dari *jenis* data, bukan jumlahnya.
- Perkiraan di bawah memakai throughput A100 tipikal; setelah ablation, throughput **terukur** dipakai untuk menentukan ukuran training final.
""")
code(r"""
def strat(rs, n, seed=SEED):
    if n is None or n >= len(rs): return list(rs)
    g = defaultdict(list)
    for r in rs: g[(r["meta"]["kode"], str(r["meta"]["label"]))].append(r)
    rng, out = random.Random(seed), []
    for k, v in g.items(): rng.shuffle(v); out += v[:max(1, round(n * len(v) / len(rs)))]
    rng.shuffle(out); return out[:n]

def seimbang(rs, maks=.6, seed=SEED):
    s1 = [r for r in rs if r["meta"]["kind"] == "S1"]; pos = [r for r in s1 if r["meta"]["label"] is True]
    lebih = len(pos) - int((len(s1) - len(pos)) * maks / (1 - maks))
    buang = set(map(id, random.Random(seed).sample(pos, lebih))) if lebih > 0 else set()
    return [r for r in rs if id(r) not in buang]

POOL = {k: [rows[i] for i in ok_tr.index[(ok_tr.ronde == k[0]) & (ok_tr.asal == k[1])]] for k in [("v84", "asli"), ("v84b", "asli"), ("v84c", "asli"), ("v84", "perturb")]}
def train_rows(mix, n=None, bal=None):
    rs = [r for k in mix for r in POOL[k]]
    return strat(seimbang(rs, bal) if bal else rs, n)

val = D["val"]
DEV = [r for r in val if r["meta"]["kind"] == "S2"]; DEV += strat([r for r in val if r["meta"]["kind"] == "S1"], DEV_N - len(DEV))
TEST = D["test"]; ZS_TEST = strat(TEST, ZS_TEST_N)
ASLI3 = {("v84", "asli"), ("v84b", "asli"), ("v84c", "asli")}
ABLATION = {  # nama: (campuran data, penyeimbangan PASS, pertanyaan)
    "B0": (None, None, "seberapa baik Qwen3-8B tanpa training?"),
    "B1": ({("v84", "asli")}, None, "efek SFT dengan data ronde pertama saja"),
    "B2": (ASLI3, None, "efek keragaman ronde (jumlah baris sama dengan B1)"),
    "B3": (ASLI3 | {("v84", "perturb")}, None, "efek contoh tidak lolos berlabel pasti (perturbasi)"),
    "B4": (ASLI3 | {("v84", "perturb")}, .6, "efek menyeimbangkan PASS ≤ 60%"),
}
GRID = {"T1": dict(lr=2e-4)}   # tambah mis. "T2": dict(r=32, alpha=64) bila anggaran waktu lebih
TPS0, GPS0 = 2200, .7     # token latih/detik dan detik/baris generate (perkiraan awal A100, Qwen3-8B)
mt = ok_tr.n_tok.mean()
mnt = lambda n_train, n_eval: (n_train * mt / TPS0 + n_eval * GPS0) / 60 + 1.5
plan = [{"tahap": "ablation " + k, "isi": q, "baris latih": ABL_N if x else 0, "baris eval": len(DEV), "menit": mnt(ABL_N if x else 0, len(DEV))} for k, (x, b, q) in ABLATION.items()]
plan += [{"tahap": "tuning " + k, "isi": str(g), "baris latih": ABL_N, "baris eval": len(DEV), "menit": mnt(ABL_N, len(DEV))} for k, g in GRID.items()]
plan += [{"tahap": "evaluasi TEST", "isi": "final + zero-shot subset", "baris latih": 0, "baris eval": len(TEST) + len(ZS_TEST), "menit": mnt(0, len(TEST) + len(ZS_TEST))}]
plan = pd.DataFrame(plan); used = (time.time() - T_START) / 60
sisa = BUDGET_JAM * 60 - used - plan.menit.sum() - 15
n_fit = int(max(0, sisa) * 60 * TPS0 / mt)
plan = pd.concat([plan, pd.DataFrame([{"tahap": "training final", "isi": "data & HP terbaik", "baris latih": min(n_fit, len(ok_tr)), "baris eval": 0, "menit": min(n_fit, len(ok_tr)) * mt / TPS0 / 60 + 2}])], ignore_index=True)
display(sty(plan.round(0), f"Rencana: total ±{(plan.menit.sum() + used) / 60:.1f} jam termasuk {used:.0f} menit yang sudah berjalan (anggaran {BUDGET_JAM} jam)").bar(subset=["menit"], color=PAL["info"] + "88"))
display(sty(pd.DataFrame({"DEV": Counter(r["meta"]["kode"] for r in DEV), "TEST": Counter(r["meta"]["kode"] for r in TEST), "ZS_TEST": Counter(r["meta"]["kode"] for r in ZS_TEST)}).fillna(0).astype(int), "Baris evaluasi per checklist"))
say(f"Training final diperkirakan memuat <b>{min(n_fit, len(ok_tr)):,}</b> dari {len(ok_tr):,} baris train layak (dihitung ulang dengan throughput terukur di bagian 7).")
jam("rencana siap")
""")

# ============================== FUNGSI
md(r"""
## 4. Fungsi eksperimen
> ⚠️ Mulai bagian ini **wajib runtime A100**.

`experiment()` = muat Qwen3-8B → (latih LoRA, *completion-only loss*) → generate dengan **vLLM** di proses terpisah (adapter LoRA dimuat langsung; cadangan HF generate) → nilai. Hasil, prediksi, log loss, dan throughput disimpan ke Drive.

Metrik (S1 dihitung per TOR × checklist setelah jendela digabung: lolos bila salah satu jendela lolos; S2: kode pertama yang cirinya ada):
- `json_ok`, `verif_ok`: jawaban terbaca dan buktinya benar-benar dari evidence
- `s1_bal_acc`, `s1_f1_macro`, `s1_recall_tidak`, `s1_prec_tidak`: kelas tidak lolos lebih jarang dan paling penting bagi reviewer
- `bukti_f1`: kecocokan id bukti model vs target (baris lolos)
- `s2_acc`, `s2_f1_macro`; **skor pemilihan** = rata-rata `s1_bal_acc` dan `s2_acc`
""")
code(r"""
def load_base():
    kw = dict(device_map={"": 0}, attn_implementation="sdpa")
    try: m = AutoModelForCausalLM.from_pretrained(MODEL_ID, dtype=torch.bfloat16, **kw)
    except TypeError: m = AutoModelForCausalLM.from_pretrained(MODEL_ID, torch_dtype=torch.bfloat16, **kw)
    m.config.use_cache = False; return m

def cfg(path, hp, ckpt):
    want = dict(output_dir=path, num_train_epochs=hp["epochs"], per_device_train_batch_size=hp["batch"], gradient_accumulation_steps=hp["accum"], learning_rate=hp["lr"],
                lr_scheduler_type="cosine", warmup_ratio=.03, weight_decay=.01, max_grad_norm=1.0, bf16=True, gradient_checkpointing=True,
                gradient_checkpointing_kwargs={"use_reentrant": False}, logging_steps=10, save_strategy="steps" if ckpt else "no", save_steps=100, save_total_limit=1,
                eval_strategy="no", max_length=MAX_LEN, max_seq_length=MAX_LEN, completion_only_loss=True, report_to="none", seed=SEED, dataloader_num_workers=2)
    ok = set(inspect.signature(SFTConfig.__init__).parameters)
    return SFTConfig(**{k: v for k, v in want.items() if k in ok})

def parse(t):
    t = re.sub(r"<think>.*?</think>|^```(?:json)?|```$", "", t.strip(), flags=re.S | re.M).strip(); i, j = t.find("{"), t.rfind("}")
    try: return json.loads(t[i:j + 1])
    except Exception: return None

# ---- generate cepat dengan vLLM di proses terpisah (memori GPU pasti bebas setelahnya); cadangan: HF generate
import subprocess
VPY = "/content/vllm_env/bin/python"
if torch.cuda.is_available() and not os.path.exists(VPY):
    t0 = time.time(); print("memasang vLLM di venv terpisah (±3-5 menit)...")
    subprocess.run("pip -q install uv && uv venv -q /content/vllm_env --python 3.12 && uv pip install -q --python /content/vllm_env/bin/python vllm", shell=True, capture_output=True, text=True)
USE_VLLM = os.path.exists(VPY) and subprocess.run([VPY, "-c", "import vllm"], capture_output=True).returncode == 0
open("/content/vllm_gen.py", "w").write('''
import json, sys
from vllm import LLM, SamplingParams
from vllm.lora.request import LoRARequest
c = json.load(open(sys.argv[1]))
llm = LLM(model=c["model"], enable_lora=bool(c["adapter"]), max_lora_rank=64, max_model_len=c["max_len"], gpu_memory_utilization=0.80,
          enable_prefix_caching=True, dtype="bfloat16", seed=0)
msgs = [json.loads(l) for l in open(c["inp"])]
outs = llm.chat(msgs, SamplingParams(temperature=0, max_tokens=c["max_new"]), lora_request=LoRARequest("a", 1, c["adapter"]) if c["adapter"] else None,
                chat_template_kwargs={"enable_thinking": False}, use_tqdm=False)
json.dump([o.outputs[0].text for o in outs], open(c["out"], "w"))
''') if torch.cuda.is_available() else None
say("Generate memakai <b>vLLM</b> (cepat)." if USE_VLLM else "vLLM tidak tersedia; generate memakai HF transformers (lebih lambat).", "ok" if USE_VLLM else "warn")

def gen_hf(adapter, rs, label):
    tk = AutoTokenizer.from_pretrained(MODEL_ID); tk.pad_token = tk.pad_token or tk.eos_token; tk.padding_side = "left"
    model = load_base(); model = PeftModel.from_pretrained(model, adapter).merge_and_unload() if adapter else model
    model.eval(); model.config.use_cache = True
    order = sorted(range(len(rs)), key=lambda i: -UT.get(id(rs[i]), 0)); out = [None] * len(rs); t0 = time.time()
    def run(ii):  # bila memori GPU tidak cukup, batch dibelah dua (di luar blok except agar memori benar-benar bebas)
        oom = False
        try:
            x = tk([tk.apply_chat_template(rs[i]["prompt"], tokenize=False, add_generation_prompt=True, enable_thinking=False) for i in ii], return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
            with torch.no_grad(): y = model.generate(**x, max_new_tokens=MAX_NEW, do_sample=False, pad_token_id=tk.pad_token_id)
            for i, t in zip(ii, tk.batch_decode(y[:, x["input_ids"].shape[1]:], skip_special_tokens=True)): out[i] = t
        except torch.cuda.OutOfMemoryError:
            if len(ii) == 1: raise
            oom = True
        if oom:
            x = y = None; gc.collect(); torch.cuda.empty_cache(); run(ii[:len(ii) // 2]); run(ii[len(ii) // 2:])
    b = 0
    while b < len(order):   # batch dinamis: makin pendek prompt, makin banyak baris per batch
        n = 1
        while b + n < len(order) and n < 48 and (n + 1) * (UT.get(id(rs[order[b]]), MAX_LEN) + MAX_NEW) <= GEN_TOK: n += 1
        run(order[b:b + n]); b += n
        print(f"\r  {label} generate {b}/{len(rs)} · batch {n} · {(time.time() - t0) / b:.2f} dtk/baris", end="")
    print(); del model; gc.collect(); torch.cuda.empty_cache(); return out

def generate(adapter, rs, label=""):
    gc.collect(); torch.cuda.empty_cache()
    if not USE_VLLM: return gen_hf(adapter, rs, label)
    t0 = time.time(); inp, outp = "/content/gen_in.jsonl", "/content/gen_out.json"
    with open(inp, "w") as f:
        for r in rs: f.write(json.dumps(r["prompt"], ensure_ascii=False) + "\n")
    json.dump({"model": MODEL_ID, "adapter": adapter, "inp": inp, "out": outp, "max_new": MAX_NEW, "max_len": MAX_LEN + MAX_NEW}, open("/content/gen_cfg.json", "w"))
    if os.path.exists(outp): os.remove(outp)
    p = subprocess.run([VPY, "/content/vllm_gen.py", "/content/gen_cfg.json"], capture_output=True, text=True)
    if p.returncode != 0 or not os.path.exists(outp):
        print(p.stderr[-3000:]); say("vLLM gagal; beralih ke HF generate.", "warn"); return gen_hf(adapter, rs, label)
    out = json.load(open(outp)); print(f"  {label} generate {len(rs)} baris · vLLM {(time.time() - t0) / 60:.1f} menit (termasuk memuat model)")
    return out

def ids(bs): return {str(b.get("id")) for b in bs or [] if str(b.get("id", "")).startswith("T")}
def score(rs, preds):
    R = []
    for r, p in zip(rs, preds):
        m, a = r["meta"], parse(p); err = verify(r["prompt"][1]["content"], a, m["kind"]) if a else ["json rusak"]
        g = json.loads(r["completion"][0]["content"]); gi, pi = ids(bukti_of(g, m["kind"])), ids(bukti_of(a or {}, m["kind"])) if a else set()
        R.append({"kind": m["kind"], "kode": m["kode"], "ronde": m["ronde"], "asal": m["asal"], "gaya": m["gaya"], "tor": "asli" if m["family"].startswith("R-") else "sintetis",
                  "key": "|".join([m["doc"], m["kode"], m["gaya"], m["varian"], m["ronde"], m["asal"]]), "gold": m["label"], "json_ok": a is not None, "verif_ok": not err, "err": "; ".join(err) or "-",
                  "lolos": bool(a and a.get("lolos") is True), "ciri": {k: bool(((a or {}).get("ciri") or {}).get(k, {}).get("ada")) for k in URUT},
                  "bukti_f1": 2 * len(gi & pi) / (len(gi) + len(pi)) if gi and m["label"] is True else np.nan})
    R = pd.DataFrame(R)
    s1 = R[R.kind == "S1"].groupby("key").agg(kode=("kode", "first"), tor=("tor", "first"), gaya=("gaya", "first"), asal=("asal", "first"), ronde=("ronde", "first"), gold=("gold", "any"), pred=("lolos", "any"))
    s1["gold"] = s1.gold.astype(bool); s1["pred"] = s1.pred.astype(bool)
    s2 = R[R.kind == "S2"].groupby("key").agg(gold=("gold", lambda x: min(x, key=KAT.index)), ciri=("ciri", list))
    s2["pred"] = s2.ciri.apply(lambda cs: next((k for k in URUT if any(c[k] for c in cs)), "K4")) if len(s2) else []
    tn = ((~s1.pred) & (~s1.gold)).sum()
    met = {"json_ok": R.json_ok.mean(), "verif_ok": R.verif_ok.mean(), "s1_acc": (s1.gold == s1.pred).mean(), "s1_bal_acc": balanced_accuracy_score(s1.gold, s1.pred),
           "s1_f1_macro": f1_score(s1.gold, s1.pred, average="macro"), "s1_recall_tidak": tn / max(1, (~s1.gold).sum()), "s1_prec_tidak": tn / max(1, (~s1.pred).sum()),
           "bukti_f1": R.bukti_f1.mean(), "s2_acc": (s2.gold == s2.pred).mean() if len(s2) else np.nan,
           "s2_f1_macro": f1_score(s2.gold, s2.pred, average="macro", labels=KAT) if len(s2) else np.nan}
    met["skor"] = np.nanmean([met["s1_bal_acc"], met["s2_acc"]])
    return met, s1, s2.drop(columns="ciri"), R.drop(columns="ciri")

def experiment(name, mix, hp, eval_rows, n=None, bal=None, ckpt=False):
    assert torch.cuda.is_available(), "GPU tidak aktif. Runtime → Change runtime type → A100 GPU, lalu jalankan ulang dari atas."
    path = f"{OUT}/{name}"; adapter = f"{path}/adapter" if mix else None
    if os.path.exists(f"{path}/metrics.json"):
        say(f"<b>{name}</b> sudah selesai sebelumnya; hasil dibaca dari folder hasil."); return json.load(open(f"{path}/metrics.json"))
    os.makedirs(path, exist_ok=True); info = {"baris_latih": 0, "latih_menit": 0, "tok_per_s": np.nan}
    if mix and os.path.exists(f"{adapter}/adapter_config.json"):
        say(f"Adapter {name} sudah ada; training dilewati, langsung dievaluasi.")
        info = json.load(open(f"{path}/info.json")) if os.path.exists(f"{path}/info.json") else {**info, "baris_latih": len(train_rows(mix, n, bal)), "latih_menit": np.nan}
    elif mix:
        tk = AutoTokenizer.from_pretrained(MODEL_ID); tk.pad_token = tk.pad_token or tk.eos_token; tk.padding_side = "right"
        rs = train_rows(mix, n, bal); model = load_base(); t0 = time.time()
        tr = SFTTrainer(model=model, args=cfg(path, hp, ckpt), train_dataset=Dataset.from_list([{"prompt": r["prompt"], "completion": r["completion"]} for r in rs]), processing_class=tk,
                        peft_config=LoraConfig(r=hp["r"], lora_alpha=hp["alpha"], lora_dropout=hp["dropout"], target_modules="all-linear", task_type="CAUSAL_LM"))
        last = get_last_checkpoint(path) if ckpt else None
        if last: say(f"Melanjutkan {name} dari checkpoint {os.path.basename(last)}.")
        tr.train(resume_from_checkpoint=last); tr.model.save_pretrained(adapter); tk.save_pretrained(adapter)
        pd.DataFrame(tr.state.log_history).to_csv(f"{path}/log.csv", index=False)
        sec = time.time() - t0
        info = {"baris_latih": len(rs), "latih_menit": sec / 60, "tok_per_s": sum(UT[id(r)] for r in rs) * hp["epochs"] / sec,
                "lolos_latih": float(np.mean([r["meta"]["label"] for r in rs if r["meta"]["kind"] == "S1"]))}
        json.dump(info, open(f"{path}/info.json", "w"), default=float)
        del tr, model; gc.collect(); torch.cuda.empty_cache()
    t1 = time.time(); preds = generate(adapter, eval_rows, name)
    met, s1, s2, R = score(eval_rows, preds)
    met.update(info, run=name, data="zero-shot" if not mix else "+".join(sorted(f"{a}/{b}" for a, b in mix)) + (f" · PASS≤{bal:.0%}" if bal else ""),
               lr=hp["lr"], r=hp["r"], epochs=hp["epochs"], eval_menit=(time.time() - t1) / 60, dtk_per_baris=(time.time() - t1) / len(eval_rows), n_eval=len(eval_rows))
    json.dump(met, open(f"{path}/metrics.json", "w"), indent=1, default=float)
    s1.to_csv(f"{path}/s1.csv"); s2.to_csv(f"{path}/s2.csv"); R.to_csv(f"{path}/rows.csv", index=False)
    with open(f"{path}/pred.jsonl", "w") as f:
        for r, p in zip(eval_rows, preds): f.write(json.dumps({"row_id": r["meta"]["row_id"], "pred": p}, ensure_ascii=False) + "\n")
    say(f"<b>{name}</b>: skor <b>{met['skor']:.3f}</b> · S1 bal acc {met['s1_bal_acc']:.1%} · recall tidak lolos {met['s1_recall_tidak']:.1%} · S2 {met['s2_acc']:.1%} · verifier {met['verif_ok']:.1%} · "
        f"{met['latih_menit']:.0f}+{met['eval_menit']:.0f} menit", "ok")
    return met

PCT = ["json_ok", "verif_ok", "s1_bal_acc", "s1_f1_macro", "s1_recall_tidak", "s1_prec_tidak", "bukti_f1", "s2_acc", "s2_f1_macro", "skor"]
def table(ms, cols, cap):
    t = pd.DataFrame(ms).set_index("run")[cols + PCT + ["latih_menit", "eval_menit"]]
    return sty(t, cap).format({**{c: "{:.1%}" for c in PCT}, "skor": "{:.3f}", "latih_menit": "{:.0f}", "eval_menit": "{:.0f}", "baris_latih": "{:,.0f}"}, na_rep="-") \
             .background_gradient(subset=PCT, cmap="RdYlGn", vmin=.3, vmax=1).highlight_max(subset=["skor"], props=f"font-weight:bold;outline:2px solid {PAL['warn']}")
""")

# ============================== ABLATION
md(r"""
## 5. Ablation study (Qwen3-8B, subset, dinilai di DEV)
Satu faktor berubah per run; semua run memakai `HP0` dan **jumlah baris latih yang sama** (`ABL_N`).

| Run | Data latih | Pertanyaan |
|---|---|---|
| B0 | – (zero-shot) | seberapa baik Qwen3-8B tanpa training? |
| B1 | v84 asli | efek SFT dengan data ronde pertama |
| B2 | v84 + v84b + v84c asli | efek keragaman ronde (gaya peta + retrieval + parafrase) |
| B3 | B2 + perturbasi | efek contoh tidak lolos berlabel pasti |
| B4 | B3 + PASS ≤ 60% | efek menyeimbangkan label |

**Cara membaca:** hijau = lebih baik; kolom **skor** (bingkai oranye = terbaik) dipakai untuk memilih.
""")
code(r"""
jam("mulai ablation")
ABL = [experiment(k, x, HP0, DEV, ABL_N, b) for k, (x, b, q) in ABLATION.items()]
display(table(ABL, ["data", "baris_latih"], "Ablation (DEV)"))
""")
code(r"""
a = pd.DataFrame(ABL).set_index("run")
fig, ax = plt.subplots(1, 3, figsize=(20, 4.2))
a[["s1_bal_acc", "s1_recall_tidak", "s2_acc", "verif_ok", "bukti_f1"]].plot.bar(ax=ax[0], rot=0, width=.82, color=SERI); ax[0].set_ylim(0, 1); ax[0].set_title("Metrik utama per run"); ax[0].legend(fontsize=8, ncol=3)
ax[0].axhline(BASELINE["TF-IDF + regresi logistik"], c=PAL["abu"], ls=":", lw=1); ax[0].text(-.4, BASELINE["TF-IDF + regresi logistik"] + .01, "baseline TF-IDF (S1)", fontsize=8)
for k in a.index[a.data != "zero-shot"]:
    lg = pd.read_csv(f"{OUT}/{k}/log.csv").dropna(subset=["loss"]); ax[1].plot(lg.step, lg.loss.rolling(3, min_periods=1).mean(), label=k)
ax[1].legend(); ax[1].set_title("Training loss (rata-rata bergulir)"); ax[1].set_xlabel("step")
delta = pd.Series({"SFT (B1−B0)": ("B1", "B0"), "ronde (B2−B1)": ("B2", "B1"), "perturbasi (B3−B2)": ("B3", "B2"), "seimbang (B4−B3)": ("B4", "B3")}).map(lambda p: a.loc[p[0], "skor"] - a.loc[p[1], "skor"])
delta.plot.barh(ax=ax[2], color=[PAL["ok"] if v > 0 else PAL["bad"] for v in delta]); ax[2].axvline(0, c=PAL["abu"], lw=1); ax[2].set_title("Efek tiap faktor pada skor")
for i, v in enumerate(delta): ax[2].text(v, i, f" {v:+.3f}", va="center")
plt.tight_layout(); plt.show()
per = pd.concat({k: pd.read_csv(f"{OUT}/{k}/s1.csv").assign(ok=lambda d: d.gold == d.pred).groupby("kode").ok.mean() for k in a.index}, axis=1)
display(sty(per, "S1 akurasi per checklist × run (DEV)").format("{:.0%}").background_gradient(cmap="RdYlGn", vmin=.3, vmax=1))
TPS = float(np.nanmedian(a.tok_per_s)); GPS = float(np.median(a.dtk_per_baris))
say(f"Throughput terukur: <b>{TPS:,.0f}</b> token latih/detik · <b>{GPS:.2f}</b> detik per baris generate. Checklist tersulit (rata-rata run terlatih): "
    f"<b>{per.drop(columns='B0').mean(axis=1).idxmin()}</b> ({per.drop(columns='B0').mean(axis=1).min():.0%}). Catatan: DEV kecil, selisih < 0.01 belum tentu nyata.")
jam("ablation selesai")
""")

# ============================== TUNING
md("## 6. Pilih data terbaik dan tuning kecil\nData dipilih dari run terlatih dengan skor tertinggi. Lalu `HP0` (lr 1e-4, r 16) dibandingkan dengan **lr 2e-4** pada data itu (tambah konfigurasi di `GRID` bila anggaran lebih).")
code(r"""
TOL = .01   # DEV kecil: run dalam selisih TOL dianggap setara, lalu dipilih yang datanya paling banyak untuk training final
cand = a[(a.data != "zero-shot") & (a.skor >= a[a.data != "zero-shot"].skor.max() - TOL)]
best = max(cand.index, key=lambda k: (len(train_rows(ABLATION[k][0], None, ABLATION[k][1])), cand.loc[k, "skor"]))
BEST_MIX, BEST_BAL = ABLATION[best][0], ABLATION[best][1]
if best != a[a.data != "zero-shot"].skor.idxmax():
    say(f"Skor tertinggi dicapai {a[a.data != 'zero-shot'].skor.idxmax()}, tetapi {best} setara (selisih ≤ {TOL}) dengan data latih lebih banyak, jadi {best} dipilih.")
kpi([("Data terbaik", best, PAL["ok"]), ("Skor DEV", f"{a.loc[best, 'skor']:.3f}", PAL["ok"]), ("vs zero-shot", f"{a.loc[best, 'skor'] - a.loc['B0', 'skor']:+.3f}", PAL["info"]),
     ("S1 bal acc", f"{a.loc[best, 's1_bal_acc']:.1%}", PAL["info"]), ("S2 acc", f"{a.loc[best, 's2_acc']:.1%}", PAL["info"])])
display(Markdown(f"**Campuran:** `{a.loc[best, 'data']}`"))
TUNE = [{**a.loc[best].to_dict(), "run": f"{best} (HP0)"}] + [experiment(f"{k}_{best}", BEST_MIX, {**HP0, **g}, DEV, ABL_N, BEST_BAL) for k, g in GRID.items()]
display(table(TUNE, ["lr", "r"], "Tuning (DEV)"))
t = pd.DataFrame(TUNE).set_index("run")
HP = {**HP0, **([{}] + list(GRID.values()))[int(np.argmax(t.skor.values))]}
say(f"Hyperparameter final: <b>lr {HP['lr']}</b>, <b>LoRA r {HP['r']}</b> (alpha {HP['alpha']}). Selisih terbaik vs terburuk: {t.skor.max() - t.skor.min():.3f}"
    + (" — kecil, jadi hasil tidak sensitif terhadap hyperparameter." if t.skor.max() - t.skor.min() < .02 else "."), "ok")
TPS = float(np.nanmedian([m.get("tok_per_s", np.nan) for m in ABL + TUNE[1:]]))
jam("tuning selesai")
""")

# ============================== FINAL
md("## 7. Training final\nJumlah baris dihitung dari **sisa anggaran** dan **throughput terukur** (disisakan waktu untuk evaluasi TEST + 15 menit cadangan). Checkpoint disimpan tiap 100 step ke Drive; bila Colab terputus, jalankan ulang dari atas dan training dilanjutkan.")
code(r"""
pool = train_rows(BEST_MIX, None, BEST_BAL)
mt = np.mean([UT[id(r)] for r in pool])
sisa_dtk = BUDGET_JAM * 3600 - (time.time() - T_START) - (len(TEST) + len(ZS_TEST)) * GPS - 15 * 60 - 120
N_FINAL = FINAL_N or int(min(len(pool), max(ABL_N, sisa_dtk * TPS / mt)))
kpi([("Baris tersedia", f"{len(pool):,}", PAL["abu"]), ("Baris final", f"{N_FINAL:,}", PAL["ok"]), ("Perkiraan latih", f"{N_FINAL * mt / TPS / 60:.0f} menit", PAL["warn"]),
     ("Sisa anggaran", f"{(BUDGET_JAM * 3600 - (time.time() - T_START)) / 60:.0f} menit", PAL["info"])])
if N_FINAL < len(pool): say(f"Anggaran waktu hanya cukup untuk {N_FINAL / len(pool):.0%} data; baris diambil bertingkat per checklist × label. Naikkan BUDGET_JAM untuk memakai semua data.", "warn")
jam("mulai training final")
FINAL = experiment("FINAL", BEST_MIX, HP, TEST, N_FINAL, BEST_BAL, ckpt=True)
lg = pd.read_csv(f"{OUT}/FINAL/log.csv")
if "loss" in lg:
    lg = lg.dropna(subset=["loss"]); fig, ax = plt.subplots(1, 2, figsize=(15, 3.6))
    ax[0].plot(lg.step, lg.loss, alpha=.35, color=PAL["info"]); ax[0].plot(lg.step, lg.loss.rolling(10, min_periods=1).mean(), color=PAL["info"]); ax[0].set_title("Training loss final")
    if "learning_rate" in lg: ax[1].plot(lg.step, lg.learning_rate, color=PAL["warn"]); ax[1].set_title("Learning rate")
    plt.tight_layout(); plt.show()
jam("training final + TEST selesai")
""")

# ============================== EVALUASI
md(r"""
## 8. Evaluasi TEST (dipakai sekali)
### 8.1 Final vs zero-shot
Zero-shot dinilai pada subset TEST bertingkat (`ZS_TEST_N` baris); model final dinilai pada **TEST penuh** dan pada **subset yang sama** agar perbandingannya adil. Interval kepercayaan 95% dari bootstrap 1.000× per TOR × checklist.
""")
code(r"""
ZS = experiment("TEST_zeroshot", None, HP0, ZS_TEST)
PRED = {json.loads(l)["row_id"]: json.loads(l)["pred"] for l in open(f"{OUT}/FINAL/pred.jsonl")}
FS = score(ZS_TEST, [PRED[r["meta"]["row_id"]] for r in ZS_TEST])[0]
comp = pd.DataFrame({"zero-shot (subset)": ZS, "final (subset)": FS, "final (TEST penuh)": FINAL}).T[PCT]
display(sty(comp, "TEST: zero-shot vs model final").format({c: "{:.1%}" for c in PCT} | {"skor": "{:.3f}"}, na_rep="-").background_gradient(cmap="RdYlGn", vmin=.3, vmax=1, axis=None))
s1, s2, R = (pd.read_csv(f"{OUT}/FINAL/{f}.csv") for f in ("s1", "s2", "rows"))
rng = np.random.default_rng(SEED); bs = []
for _ in range(1000):
    x = s1.sample(len(s1), replace=True, random_state=int(rng.integers(1e9))); bs.append([balanced_accuracy_score(x.gold, x.pred), ((~x.pred) & (~x.gold)).sum() / max(1, (~x.gold).sum())])
lo, hi = np.percentile(bs, [2.5, 97.5], axis=0)
kpi([("S1 balanced acc", f"{FINAL['s1_bal_acc']:.1%}", PAL["ok"]), ("95% CI", f"{lo[0]:.1%}–{hi[0]:.1%}", PAL["abu"]), ("Recall tidak lolos", f"{FINAL['s1_recall_tidak']:.1%}", PAL["ok"]),
     ("95% CI", f"{lo[1]:.1%}–{hi[1]:.1%}", PAL["abu"]), ("S2 acc", f"{FINAL['s2_acc']:.1%}", PAL["info"]), ("Lolos verifier", f"{FINAL['verif_ok']:.1%}", PAL["ungu"])])
say(f"Pada subset yang sama: S1 balanced acc {ZS['s1_bal_acc']:.1%} → <b>{FS['s1_bal_acc']:.1%}</b>, recall tidak lolos {ZS['s1_recall_tidak']:.1%} → <b>{FS['s1_recall_tidak']:.1%}</b>, "
    f"verifier {ZS['verif_ok']:.1%} → <b>{FS['verif_ok']:.1%}</b>. Baseline TF-IDF (VAL): {BASELINE['TF-IDF + regresi logistik']:.1%}.", "ok" if FS["skor"] > ZS["skor"] else "warn")
""")

md("### 8.2 Matriks evaluasi\n*Precision tidak lolos* = dari yang ditandai kurang, berapa yang memang kurang · *recall tidak lolos* = dari TOR yang memang kurang, berapa yang tertangkap (paling penting bagi reviewer). Confusion matrix: diagonal = benar.")
code(r"""
rep = lambda d, labels, names: pd.DataFrame(classification_report(d.gold.astype(str), d.pred.astype(str), labels=labels, target_names=names, output_dict=True, zero_division=0)).T
r1 = rep(s1, ["False", "True"], ["tidak lolos", "lolos"]); r2 = rep(s2, KAT, KAT) if len(s2) else pd.DataFrame()
display(HTML(f'<div style="display:flex;gap:24px;flex-wrap:wrap"><div>{sty(r1, "S1 per TOR × checklist").format("{:.3f}").background_gradient(cmap="RdYlGn", vmin=.4, vmax=1, subset=["precision", "recall", "f1-score"]).to_html()}</div>'
             f'<div>{sty(r2, "S2 kategori RO").format("{:.3f}").background_gradient(cmap="RdYlGn", vmin=.4, vmax=1, subset=["precision", "recall", "f1-score"]).to_html() if len(r2) else ""}</div></div>'))
fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
for x, (d, lab, ttl) in zip(ax, [(s1, ["False", "True"], "S1 (False = tidak lolos)"), (s2, KAT, "S2")]):
    if not len(d): continue
    cm = confusion_matrix(d.gold.astype(str), d.pred.astype(str), labels=lab); x.imshow(cm, cmap="Blues"); x.grid(False)
    x.set_xticks(range(len(lab)), lab); x.set_yticks(range(len(lab)), lab); x.set_xlabel("prediksi"); x.set_ylabel("gold"); x.set_title(ttl)
    for i in range(len(lab)):
        for j in range(len(lab)): x.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black", fontweight="bold")
plt.tight_layout(); plt.show()
""")

md("### 8.3 Di mana model kuat dan lemah\nAkurasi dan recall tidak lolos per checklist, ronde, asal, gaya, dan sumber TOR; lalu jenis kesalahan format/verifier.")
code(r"""
s1["ok"] = s1.gold == s1.pred
grp = lambda k: s1.groupby(k).apply(lambda g: pd.Series({"n": len(g), "akurasi": g.ok.mean(), "recall_tidak": g[~g.gold].ok.mean() if (~g.gold).any() else np.nan, "bal_acc": balanced_accuracy_score(g.gold, g.pred) if g.gold.nunique() > 1 else np.nan}))
G = pd.concat({"checklist": grp("kode"), "ronde": grp("ronde"), "asal": grp("asal"), "gaya": grp("gaya"), "sumber TOR": grp("tor")})
display(sty(G, "S1 TEST per kelompok").format({"n": "{:.0f}", "akurasi": "{:.1%}", "recall_tidak": "{:.1%}", "bal_acc": "{:.1%}"}, na_rep="-").background_gradient(subset=["akurasi", "recall_tidak", "bal_acc"], cmap="RdYlGn", vmin=.4, vmax=1))
fig, ax = plt.subplots(1, 2, figsize=(17, 4.2))
g1 = G.loc["checklist"].sort_values("akurasi"); ax[0].barh(g1.index, g1.akurasi, color=[PAL["bad"] if v < .7 else PAL["warn"] if v < .85 else PAL["ok"] for v in g1.akurasi]); ax[0].set_xlim(0, 1); ax[0].set_title("Akurasi S1 per checklist (TEST)")
for i, v in enumerate(g1.akurasi): ax[0].text(v, i, f" {v:.0%}", va="center", fontsize=8)
R.err.value_counts().head(8).plot.barh(ax=ax[1], color=PAL["ungu"]); ax[1].set_title("Hasil verifier jawaban model ('-' = lolos)")
plt.tight_layout(); plt.show()
fp, fn = int((s1.pred & ~s1.gold).sum()), int((~s1.pred & s1.gold).sum())
say(f"S1: <b>{fp}</b> false positive (TOR kurang dinilai lolos — paling berisiko bagi reviewer) dan <b>{fn}</b> false negative. Checklist terlemah: <b>{g1.index[0]}</b> ({g1.akurasi.iloc[0]:.0%}); terkuat: <b>{g1.index[-1]}</b> ({g1.akurasi.iloc[-1]:.0%}).")
""")

md("### 8.4 Analisis kesalahan\nContoh jawaban salah: *false positive* = TOR kurang tetapi dinilai lolos; *false negative* = sebaliknya. Bandingkan kutipan bukti model dengan target.")
code(r"""
wrong = lambda want: [r for r in TEST if r["meta"]["kind"] == "S1" and r["meta"]["label"] is want and (parse(PRED[r["meta"]["row_id"]]) or {}).get("lolos") is (not want)]
for nama, rs in (("FALSE POSITIVE (gold tidak lolos, model bilang lolos)", wrong(False)), ("FALSE NEGATIVE (gold lolos, model bilang tidak lolos)", wrong(True))):
    display(Markdown(f"#### {nama}: {len(rs)} baris jendela"))
    for r in random.Random(SEED).sample(rs, min(2, len(rs))): card(r, PRED[r["meta"]["row_id"]])
""")

# ============================== DEMO
md("## 9. Demo, model card, dan saran lanjutan\n`nilai()` dipakai backend: satu request (system + user v8.4) → JSON jawaban. Adapter final ada di `OUT/FINAL/adapter`.")
code(r"""
def nilai(prompt):
    return parse(out := generate(f"{OUT}/FINAL/adapter", [{"prompt": prompt}], "demo")[0]) or out
r = random.Random(1).choice([x for x in TEST if x["meta"]["kind"] == "S1" and x["meta"]["label"] is False])
card(r, json.dumps(nilai(r["prompt"]), ensure_ascii=False, indent=1))
card_ = {"model": MODEL_ID, "data": sorted(map("/".join, BEST_MIX)), "seimbang": BEST_BAL, "hp": HP, "baris_latih": FINAL["baris_latih"], "test": FINAL, "test_ci95_s1_bal_acc": [lo[0], hi[0]],
         "zero_shot_subset": ZS, "ablation": {m["run"]: m["skor"] for m in ABL}, "durasi_jam": (time.time() - T_START) / 3600}
json.dump(card_, open(f"{OUT}/FINAL/model_card.json", "w"), indent=1, default=float)
saran = []
if FINAL["s1_recall_tidak"] < .8: saran.append(f"Recall tidak lolos {FINAL['s1_recall_tidak']:.0%}: tambah contoh tidak lolos untuk checklist {g1.index[0]} (perturbasi terarah) atau naikkan bobot kelas tidak lolos.")
if FINAL["verif_ok"] < .95: saran.append(f"Lolos verifier {FINAL['verif_ok']:.0%}: pakai constrained decoding JSON atau tambah 1 epoch pada baris dengan bukti panjang.")
if not np.isnan(FINAL["s2_acc"]) and FINAL["s2_acc"] < .75: saran.append(f"S2 {FINAL['s2_acc']:.0%} dengan data sedikit: buat ronde S2 khusus (K2/K3) sebelum menambah S1.")
if FINAL["baris_latih"] < len(pool): saran.append(f"Training final memakai {FINAL['baris_latih']:,}/{len(pool):,} baris; naikkan BUDGET_JAM untuk memakai semua data.")
saran.append("Uji pada TOR asli baru di luar 439 dokumen ini sebelum dipakai reviewer; pantau false positive per checklist.")
display(Markdown(f"### ✅ Selesai dalam {(time.time() - T_START) / 3600:.1f} jam\nAdapter: `{OUT}/FINAL/adapter` · ringkasan: `{OUT}/FINAL/model_card.json`\n\n"
                 f"| | S1 bal acc | S1 recall tidak | S2 acc | verifier |\n|---|---|---|---|---|\n"
                 f"| zero-shot (subset) | {ZS['s1_bal_acc']:.1%} | {ZS['s1_recall_tidak']:.1%} | {ZS['s2_acc']:.1%} | {ZS['verif_ok']:.1%} |\n"
                 f"| **final (TEST penuh)** | **{FINAL['s1_bal_acc']:.1%}** | **{FINAL['s1_recall_tidak']:.1%}** | **{FINAL['s2_acc']:.1%}** | **{FINAL['verif_ok']:.1%}** |\n\n"
                 "**Saran lanjutan**\n" + "\n".join(f"- {s}" for s in saran)))
jam("selesai")
""")

nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"gpuType": "A100", "provenance": []},
      "kernelspec": {"display_name": "Python 3", "name": "python3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 0}
for c in nb["cells"]:
    c["source"] = [l + "\n" for l in c["source"].split("\n")]; c["source"][-1] = c["source"][-1].rstrip("\n")
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "AITF_LLM_v9_qwen8b.ipynb")
json.dump(nb, open(out, "w"), ensure_ascii=False, indent=1)
print(out, len(cells), "cell")
