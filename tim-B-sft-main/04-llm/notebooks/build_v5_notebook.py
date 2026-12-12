"""Membangun AITF_LLM_v5.ipynb = semua cell v4 + cell ablation S2 (prompt x model, batas token dari distribusi)."""
import json, os

CELLS = []
md = lambda s: CELLS.append(("markdown", s.strip("\n")))
code = lambda s: CELLS.append(("code", s.strip("\n")))

md("""
---
# v5 (2026-11-21): ablation Screening 2 (kategorisasi RO)

Input S2 meniru pipeline II.A.1: bagian TOR terpetakan (peta luas) + acuan "vector DB" (Top-3 BM25 dari acuan ringkas dengan filter kategori seperti tim retrieval: K1 PKPN/PN/direktif Presiden, K2 direktif Presiden/Perpres, K3 Renstra) + definisi Kepmen K1-K4.
**Batas token input TOR per call = median distribusi input** (keputusan Radis), sehingga jumlah call per TOR mengikuti data, bukan ditebak.

| Faktor | Nilai |
|---|---|
| Varian prompt | P1 per-K (4 call, prompt v8.1) / P2 satu call ciri K1-K3 (v8.3) / P3 P2 + contoh / P4 langsung kategori / P5 P2 tanpa acuan |
| Model | Qwen3-8B (semua varian), Qwen2.5-7B, Gemma-3-12B, Ministral-8B (P1 dan P2) |
| Batas B | median (utama) dan p95 (pembanding, Qwen3 P1/P2) |
| Data | 100 TOR: 25 per kategori (98 sintetis v9 dengan label rancangan + 2 TOR asli label guru) |
| GPU | Colab A100 40 GB, vLLM, greedy, maks 2.048 token jawaban, 1 kali ulang |
""")

code("""
# 11. Setup S2
S2_BUNDLE = Path(os.environ.get('S2_BUNDLE', '/content/s2')); S2_OUT = Path(os.environ.get('S2_OUT', '/content/s2_out'))
sys.path.insert(0, str(S2_BUNDLE / 'src'))
import s2_ablation as S
ST = json.load(open(S2_BUNDLE / 'stats.json')); L2 = json.load(open(S2_BUNDLE / 'labels.json')); SAMPEL = json.load(open(S2_BUNDLE / 'sampel100.json'))
KAT = ['K1', 'K2', 'K3', 'K4']
print('set uji:', len(SAMPEL), collections.Counter(L2[d]['kategori'] for d in SAMPEL))
""")

code("""
# 12. Distribusi token (tokenizer Qwen2.5): TOR utuh, input TOR per kategori, acuan, dan call pada B = median
R = ST['ringkasan']
display(pd.DataFrame(R['tor_total']).T.rename_axis('TOR utuh'))
display(pd.DataFrame(R['tor_s2']).T.rename_axis('input TOR S2'))
display(pd.DataFrame(R['acuan']).T.rename_axis('acuan Top-3'))
display(pd.DataFrame(R['call_pada_B_median']).T.rename_axis('call per TOR, B = median'))
fig, ax = plt.subplots(1, 2, figsize=(14, 4))
for k in ['K1', 'K2', 'K3', 'gabungan']:
    ax[0].hist(ST['mentah']['tor_s2'][k], bins=40, alpha=.5, label=k, range=(0, 8000))
ax[0].set_title('Token input TOR S2 per kategori (dipotong di 8.000)'); ax[0].legend()
for k in ['K1', 'K2', 'K3', 'gabungan']:
    ax[0].axvline(ST['B_median'][k], ls='--', lw=.8)
ax[1].hist([ST['mentah']['tor_total']['TOR asli'], ST['mentah']['tor_total']['sintetis v9']], bins=40, label=['TOR asli', 'sintetis v9']); ax[1].set_title('Token TOR utuh'); ax[1].legend()
plt.tight_layout(); plt.show()
""")

code("""
# 13. Hasil per konfigurasi: akurasi kategori (95% CI), macro-F1, presisi/recall per kategori, call, token, waktu
def wil(k, n):
    p = k / n; z = 1.96; c = (p + z*z/(2*n)) / (1 + z*z/n); h = z * ((p*(1-p) + z*z/(4*n)) / n) ** .5 / (1 + z*z/n)
    return f'{100*p:.0f} ({100*max(0,c-h):.0f}-{100*min(1,c+h):.0f})'
rows, CONF = [], {}
for od in sorted(p for p in S2_OUT.iterdir() if (p / 'summary.json').exists()):
    sm = json.load(open(od / 'summary.json'))
    F2 = pd.DataFrame([json.loads(l) for l in open(od / 'final.jsonl')]); F2['label'] = F2.doc.map(lambda d: L2[d]['kategori'])
    CL2 = pd.DataFrame([json.loads(l) for l in open(od / 'calls.jsonl')])
    f1 = []
    r = {'model': sm['key'], 'varian': sm['varian'], 'B': sm['B'], 'akurasi % (95% CI)': wil(int((F2.kategori == F2.label).sum()), len(F2))}
    for k in KAT:
        tp = int(((F2.kategori == k) & (F2.label == k)).sum()); pp = int((F2.kategori == k).sum()); ap = int((F2.label == k).sum())
        pr, rc = (tp / pp if pp else 0), (tp / ap if ap else 0); f1.append(2 * pr * rc / (pr + rc) if pr + rc else 0)
        r[f'{k} P/R'] = f'{100*pr:.0f}/{100*rc:.0f}'
    r.update({'macro-F1': round(100 * sum(f1) / 4, 1), 'cek gagal %': round(100 * (CL2.groupby(['doc', 'unit', 'jendela']).errors.last().str.len() > 0).mean(), 1),
              'terpotong': sm['terpotong'], 'tanda': int(F2.tanda.str.len().sum()), 'call/TOR': round(sm['calls'] / sm['docs'], 2),
              'token in/TOR': int(sm['tok_in'] / sm['docs']), 'maks token in': sm['max_tok_in'], 'detik/TOR (A100)': round(sm['waktu_s'] / sm['docs'], 2)})
    rows.append(r); CONF[od.name] = pd.crosstab(F2.label, F2.kategori)
RES2 = pd.DataFrame(rows).set_index(['model', 'varian', 'B']); display(RES2)
""")

code("""
# 14. Ablation prompt (Qwen3-8B, B median), batas B (median vs p95), dan model (P1 vs P2)
cols = ['akurasi % (95% CI)', 'macro-F1', 'K1 P/R', 'K2 P/R', 'K3 P/R', 'K4 P/R', 'cek gagal %', 'call/TOR', 'token in/TOR', 'detik/TOR (A100)']
print('Prompt (Qwen3-8B, B median):'); display(RES2.xs(('qwen3-8b', 'median'), level=('model', 'B'))[cols])
print('Batas B (Qwen3-8B):'); display(RES2.xs('qwen3-8b', level='model').query("varian in ['P1_per_k', 'P2_satu_ciri']")[cols])
print('Model (B median):'); display(RES2.xs('median', level='B').query("varian in ['P1_per_k', 'P2_satu_ciri']")[cols])
""")

code("""
# 15. Matriks kebingungan (baris = label, kolom = prediksi) untuk dua konfigurasi terbaik menurut macro-F1
top = RES2['macro-F1'].sort_values(ascending=False).index[:2]
for m, v, b in top:
    print(f'{m} {v} B{b}'); display(CONF[f'{m}_{v}_B{b}'])
""")

code("""
# 16. Contoh input dan output konfigurasi terbaik: satu TOR per kategori (evidence dipotong 400 karakter)
m, v, b = top[0]; od = S2_OUT / f'{m}_{v}_B{b}'
CL2 = [json.loads(l) for l in open(od / 'calls.jsonl')]; F2 = {json.loads(l)['doc']: json.loads(l) for l in open(od / 'final.jsonl')}
for k in KAT:
    d = next(d for d in SAMPEL if L2[d]['kategori'] == k)
    print('#' * 100); print(f'{d} | label {k} | prediksi {F2[d]["kategori"]} | tanda {F2[d]["tanda"]}')
    for c in [c for c in CL2 if c['doc'] == d][:5]:
        print(f'--- {c["unit"]} jendela {c["jendela"]}/{c["n_jendela"]} {c["role"]} | token in {c["tok_in"]} | cek {c["errors"] or "OK"}')
        print('INPUT:', short(c['messages'][-1]['content'], 400)[:3000]); print('OUTPUT:', c['raw'].strip()[:1500])
""")

md("""
## 17. Penilaian Claude sebagai grader (S2)

Diisi setelah run: ringkasan hasil, pembacaan contoh salah klasifikasi, dan rekomendasi varian prompt, model, dan batas B. Ringkasan juga di `06-docs/llm-pipeline/23-ablation-s2.md`.
""")

here = os.path.dirname(os.path.abspath(__file__))
v4 = json.load(open(os.path.join(here, "AITF_LLM_v4.ipynb")))
cells = []
for t, s in CELLS:
    c = {"cell_type": t, "metadata": {}, "source": s.splitlines(True)}
    if t == "code":
        c.update(execution_count=None, outputs=[])
    cells.append(c)
v4["cells"] += cells
json.dump(v4, open(os.path.join(here, "AITF_LLM_v5.ipynb"), "w"), ensure_ascii=False, indent=1)
print(os.path.join(here, "AITF_LLM_v5.ipynb"), len(v4["cells"]))
