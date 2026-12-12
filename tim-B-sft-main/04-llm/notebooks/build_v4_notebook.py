"""Membangun AITF_LLM_v4_ablation.ipynb (notebook ablation model x ambang jendela B)."""
import json, os

CELLS = []
md = lambda s: CELLS.append(("markdown", s.strip("\n")))
code = lambda s: CELLS.append(("code", s.strip("\n")))

md("""
# AITF_LLM_v4: study ablation model x ambang jendela (Screening 1 dan 2, bagian tim kita)

Notebook ini menguji pipeline dok. 20-21 pada **15 TOR** (12 sintetis v9 dengan label rancangan + 3 TOR asli smoke dengan label guru Gemini):
II.A.1, II.B.1 (6 unsur 5W+1H), II.B.2, dan S2 K1-K4.

| Faktor | Nilai |
|---|---|
| Model (zero-shot, vLLM) | Qwen2.5-7B, Qwen3-8B (thinking mati), Gemma-3-12B, Ministral-8B, Llama-3.2-3B |
| Ambang jendela B (token TOR per call) | 2.000 (rancangan lama dok. 20) dan 6.000 (usulan dok. 21) |
| Prompt | v8.3: bukti tanpa batas, rubrik kasus samar diperketat (WHO umum tetap PASS), II.A.1 cukup satu acuan; S2 satu call untuk K1-K3 (ciri yang bisa diamati), kategori diputuskan kode, K4 bila tidak ada ciri |
| Input | Format checklist per butir (dok. 18), bagian dipetakan dengan peta luas (dok. 21) |
| Output | Jawaban v8.1 per pertanyaan -> kontrak backend (dok. 19, `output_contract.py`) |

Alur satu pertanyaan (versi sederhana, dok. 21 §9): bagian TOR terpetakan -> dibagi ke jendela <= B -> 1 call penilai per jendela -> verifier -> 1 kali ulang bila gagal verifier atau terpotong -> kode menggabung jendela: OR (satu jendela positif cukup), AND untuk K4, tanda reviewer untuk II.A.1. Tidak ada ekstraktor, perangkum, atau call konfirmasi.

Agar hasil tidak hilang: di Colab UI mount Drive (hasil otomatis ke Drive `03-llm-progress/results/v4b`); lewat colab CLI jalankan dari kernel (kernel tetap sibuk) dan unduh hasil per konfigurasi. VM Colab dilepas bila kernel idle.

Catatan perangkat: target deploy L40 48 GB. Colab tidak punya L40; run ini memakai **A100 40 GB** (memori sedikit di bawah L40, sehingga yang muat di sini juga muat di L40). Waktu per TOR tidak sama dengan L40. Dua run sebelumnya di L4 hilang karena VM Colab dilepas saat kernel idle; run ini menjaga kernel tetap sibuk dan mengunduh hasil per konfigurasi.
""")

code("""
# 1. Setup
import os, sys, json, re, glob, subprocess, collections, textwrap
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
pd.set_option('display.width', 200); pd.set_option('display.max_columns', 30); pd.set_option('display.max_colwidth', 80)
BUNDLE = Path(os.environ.get('ABL_BUNDLE', '/content/abl'))   # hasil build_ablation_v4.py (inputs/, labels.json, meta.json, src/)
DRIVE_OUT = Path('/content/drive/MyDrive/AITF/03-llm-progress/results/v4b')
OUT = Path(os.environ.get('ABL_OUT', DRIVE_OUT if DRIVE_OUT.parent.exists() else '/content/abl_out')); OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(BUNDLE / 'src'))
import ablation_core as C, output_contract as K
MODELS = {  # key: (repo HF, argumen vLLM tambahan, flag)
    'qwen2.5-7b': ('Qwen/Qwen2.5-7B-Instruct', {}, []),
    'qwen3-8b': ('Qwen/Qwen3-8B', {}, ['--thinking_off']),
    'gemma3-12b': ('google/gemma-3-12b-it', {'limit_mm_per_prompt': {'image': 0}}, []),
    'ministral-8b': ('mistralai/Ministral-8B-Instruct-2410', {'tokenizer_mode': 'mistral', 'config_format': 'mistral', 'load_format': 'mistral'}, []),
    'llama3.2-3b': ('meta-llama/Llama-3.2-3B-Instruct', {}, []),
}
B_LIST = [2000, 6000]
RUN_MODELS = ['qwen3-8b']  # model yang dijalankan di cell 6; isi semua kunci MODELS untuk ablation penuh
DOCS = sorted(os.listdir(BUNDLE / 'inputs'))
LAB = json.load(open(BUNDLE / 'labels.json')); META = json.load(open(BUNDLE / 'meta.json'))
print('GPU run:', next((json.load(open(p))['gpu'] for p in OUT.glob('*/summary.json')), 'belum ada hasil'))
print('dokumen:', len(DOCS), '| konfigurasi:', len(MODELS) * len(B_LIST))
""")

md("""
## 2. Preprocessing dan prompting yang sudah dilakukan

| Tahap | Isi | Sumber |
|---|---|---|
| Ekstraksi | PDF TOR -> bagian (judul bab, halaman, teks, jenis teks/tabel/jadwal); jadwal berwarna diubah menjadi kalimat bulan | `dataset/scripts/extract_all.py` |
| Masking | Nama, NIP, email, telepon -> `[MASKED ...]`; Presidio; placeholder yang terpecah dirapikan (`[MASK ED PIC]` -> `[MASKED PIC]`) | `pii_mask.py`, `clean()` |
| Pembersihan | Footer tanda tangan elektronik BSrE/UU ITE dihapus | `clean()` |
| Penanda tabel | Tabel ditulis per baris `Kolom: nilai; ...`, diberi baris `Kolom: A \\| B` dan atribut `jenis="tabel"` | `prepare` / `evidence_of` |
| Pemetaan bagian | Tiap pertanyaan memakai judul bab tertentu (peta luas dok. 21); tanpa bab cocok -> Top-5 BM25 | `build_ablation_v4.py` |
| Chunk | Bagian dipotong per baris sampai 350 token (baris tabel utuh) | `build_ablation_v4.py` |
| Jendela | Chunk berurutan dikumpulkan sampai B token; satu call penilai per jendela, digabung OR/AND | `windows()`, `gabung()` |
| Acuan | II.A.1: Top-3 BM25 dari PKPN, PN 2027, direktif, Renstra; S2: definisi kategori Kepmen | pengganti vector DB |
| Prompt | v1-v7 (reason/findings) -> v8 (bukti ringkasan) -> v8.1 (penanda tabel, rubrik WHERE/WHEN, K1-K4 berurutan) -> v8.2 (halaman acuan) -> v8.3 (bukti tanpa batas, rubrik samar, II.A.1 cukup satu) | dok. 12, 18, 22 |
| Verifier | evidence_id ada, bagian cocok, angka/bulan di isi ada di evidence, PASS wajib bukti, NOT_PASS wajib rekomendasi | `verify()` |
| Dataset v9 | 226 TOR sintetis; 2026-11-20 kalimat template 136 -> 0, RO kembar -> 0 | `fix_v9.py` |

Contoh di bawah: satu bagian sebelum dan sesudah pembersihan + penanda tabel, lalu peta bagian semua dokumen.
""")

code("""
# 3. Contoh preprocessing dan pemetaan bagian
d0 = 'V9-C0163'
Q0 = C.load_doc(BUNDLE / 'inputs', d0)
q = Q0['GEN-II.B.2']; tor, ref = C.evidence_of(q)
c0 = next((c for c in q['chunk_tor'] if c['jenis'] == 'tabel'), q['chunk_tor'][0])
e0 = next(e for e in tor if e['source'] == c0['bagian'])
print('SEBELUM (chunk mentah):\\n', c0['text'][:700]); print('\\nSESUDAH (evidence ke LLM):\\n', e0['text'][:800])
rows = []
for d in DOCS:
    for it, q in C.load_doc(BUNDLE / 'inputs', d).items():
        rows.append({'doc': d, 'item': it, 'bagian': ' / '.join(q['sections'])[:70], 'fallback': q['fallback'], 'chunk': len(q['chunk_tor']), 'token': sum(c['ukuran'] for c in q['chunk_tor'])})
MAPDF = pd.DataFrame(rows)
print('\\nPersentase pertanyaan tanpa bab cocok (fallback BM25):'); display(MAPDF.groupby('item').fallback.mean().round(2).to_frame().T)
display(MAPDF[MAPDF.doc == d0][['item', 'bagian', 'fallback', 'chunk', 'token']])
""")

md("## 4. EDA dataset uji")

code("""
# 4a. Karakteristik dokumen dan label
DOCDF = []
for d in DOCS:
    Qd = C.load_doc(BUNDLE / 'inputs', d)
    uniq = {c['id']: c for q in Qd.values() if not q['fallback'] for c in q['chunk_tor']}
    allc = {c['id']: c for q in Qd.values() for c in q['chunk_tor']}
    DOCDF.append({'doc': d, 'jenis': META[d]['jenis'], 'panjang': META[d].get('panjang', '-'), 'struktur': META[d].get('struktur', '-'),
                  'token_terpakai': sum(c['ukuran'] for c in allc.values()), 'bagian_terpakai': len({c['bagian'] for c in allc.values()}),
                  'kategori_label': LAB[d].get('kategori_akhir')})
DOCDF = pd.DataFrame(DOCDF); display(DOCDF)
print('Token TOR yang dipakai pipeline per dokumen:'); display(DOCDF.token_terpakai.describe().round(0).to_frame().T)
labdf = pd.DataFrame([{'doc': d, 'item': i, 'label': s} for d in DOCS for i, s in LAB[d].items() if i in C.ITEMS])
display(pd.crosstab(labdf.item, labdf.label))
""")

code("""
# 4b. Per pertanyaan: token evidence TOR, fallback, jumlah jendela dan call untuk tiap B
rows = []
for d in DOCS:
    for it, q in C.load_doc(BUNDLE / 'inputs', d).items():
        for B in [1000, 1500, 2000, 3000, 4000, 6000, 8000]:
            p = C.plan(d, q, B)
            k = len(p['win'])
            rows.append({'doc': d, 'item': it, 'B': B, 'token_tor': p['token_tor'], 'token_ref': sum(len(e['text']) // 4 for e in p['ref']),
                         'jendela': k, 'call': k})
EDA = pd.DataFrame(rows)
T = EDA[EDA.B == 6000].groupby('item').token_tor.agg(['min', 'median', 'mean', 'max']).round(0)
for B in B_LIST:
    g = EDA[EDA.B == B].groupby('item')
    T[f'jendela_rata_B{B}'] = g.jendela.mean().round(2); T[f'call_rata_B{B}'] = g.call.mean().round(2); T[f'call_maks_B{B}'] = g.call.max()
T['fallback_%'] = (MAPDF.groupby('item').fallback.mean() * 100).round(0)
display(T)
fig, ax = plt.subplots(1, 2, figsize=(15, 4.5))
EDA[EDA.B == 6000].boxplot(column='token_tor', by='item', ax=ax[0], rot=60); ax[0].set_title('Token evidence TOR per pertanyaan'); ax[0].set_ylabel('token')
EDA[EDA.B.isin(B_LIST)].groupby(['item', 'B']).call.mean().unstack().plot.bar(ax=ax[1], rot=60); ax[1].set_title('Rata-rata call per pertanyaan'); plt.suptitle(''); plt.tight_layout(); plt.show()
""")

code("""
# 4c. Simulasi ambang: call per TOR, % pertanyaan 1 jendela, token diproses per TOR (overhead tetap 1.000 token per call)
S = []
for B, g in EDA.groupby('B'):
    per_doc = g.groupby('doc').call.sum()
    tok = (g.token_tor + g.call * 1000 + g.token_ref * g.jendela).groupby(g.doc).sum()
    S.append({'B': B, '1 jendela %': round((g.jendela == 1).mean() * 100, 1), '<=2 jendela %': round((g.jendela <= 2).mean() * 100, 1),
              'maks jendela': g.jendela.max(), 'call/TOR rata': round(per_doc.mean(), 1), 'call/TOR maks': per_doc.max(), 'token/TOR median': int(tok.median())})
display(pd.DataFrame(S))
print('Pembanding 171 TOR asli (dok. 21): B 2.000 -> 21,3 call/TOR, 71% 1 jendela; B 6.000 -> 13,2 call/TOR, 95,5% 1 jendela.')
""")

md("## 5. Prompt yang dipakai")

code("""
# 5. Isi prompt
print('=== SYSTEM penilai S1 (v8.1) ===\\n' + C.SYSTEM_S1 + C.TABLE_RULE)
print('\\n=== SYSTEM S2 satu call (semua kategori) ===\\n' + C.SYSTEM_S2_SATU)
print('\\n=== Rubrik per pertanyaan (v8.3) ===\\n' + '\\n'.join(f'{k}: {v[1]}' for k, v in C.Q.items()))
p = C.plan('V9-C0151', C.load_doc(BUNDLE / 'inputs', 'V9-C0151')['GEN-II.B.1-WHEN'], 6000)
m = C.msgs_penilai(p['doc'], p['item'], p['win'][0], p['ref'])
print('\\n=== Contoh pesan user lengkap (V9-C0151, WHEN, B 6.000) ===\\n' + m[1]['content'])
print('\\n=== Tambahan bila lebih dari 1 jendela ===\\n' + C.msgs_penilai('x', 'GEN-II.B.1-WHEN', [], [], (2, 3))[1]['content'].split('EVIDENCE')[0].strip().split('\\n')[-1])
""")

md("""
## 6. Jalankan ablation

Tiap model dijalankan di proses terpisah (`run_ablation.py`) supaya memori GPU bersih. Konfigurasi yang sudah punya `summary.json` dilewati.
Decoding greedy (temperature 0), maks 2.048 token jawaban (bukti tidak dibatasi; jawaban terpotong diulang sekali dengan permintaan ringkas), `max_model_len` 12.288.
""")

code("""
# 6. Run semua model x B
for key in RUN_MODELS:
    hf, extra, flags = MODELS[key]
    if all((OUT / f'{key}_B{B}' / 'summary.json').exists() for B in B_LIST):
        print('sudah ada:', key); continue
    cmd = [sys.executable, str(BUNDLE / 'src' / 'run_ablation.py'), '--key', key, '--hf', hf, '--B', ','.join(map(str, B_LIST)),
           '--bundle', str(BUNDLE), '--out', str(OUT), '--max_model_len', '12288', '--extra', json.dumps(extra), *flags]
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(key, 'exit', r.returncode); print('\\n'.join(l for l in r.stdout.splitlines() if l.startswith('{') or 'lewati' in l))
    if r.returncode:
        print(r.stderr[-2500:])
""")

md("## 7. Hasil")

code("""
# 7a. Ringkasan per konfigurasi
def load(cfg):
    F = pd.DataFrame([json.loads(l) for l in open(OUT / cfg / 'final.jsonl')])
    CL = pd.DataFrame([json.loads(l) for l in open(OUT / cfg / 'calls.jsonl')])
    return F, CL, json.load(open(OUT / cfg / 'summary.json'))
CFGS = sorted(p.name for p in OUT.iterdir() if (p / 'summary.json').exists())
lab_of = lambda d, it: LAB[d].get(it)
rows, PER = [], []
for cfg in CFGS:
    F, CL, sm = load(cfg)
    F['label'] = [lab_of(d, i) for d, i in zip(F.doc, F.item)]
    ok = F[F.label.isin(['PASS', 'NOT_PASS', 'MATCH', 'NOT_MATCH'])]
    s1 = ok[ok.item.str.startswith('GEN')]; s2 = ok[ok.item.str.startswith('KAT')]
    neg = s1[s1.label == 'NOT_PASS']; predneg = s1[s1.status == 'NOT_PASS']
    b1 = []
    for d in DOCS:
        st = F[(F.doc == d) & F.item.str.startswith('GEN-II.B.1')].set_index('item').status
        lb = [LAB[d].get(i) for i in C.S1[1:7]]
        if None in lb: continue
        b1.append(('PASS' if all(st.get(i) == 'PASS' for i in C.S1[1:7]) else 'NOT_PASS') == ('PASS' if all(x == 'PASS' for x in lb) else 'NOT_PASS'))
    kat = []
    for d in DOCS:
        st = F[F.doc == d].set_index('item').status.to_dict(); lk = LAB[d].get('kategori_akhir')
        if lk in ('K1', 'K2', 'K3', 'K4'): kat.append(C.first_match(st) == lk)
    calls_seq = 0
    for d in DOCS:
        fm = C.first_match(F[F.doc == d].set_index('item').status.to_dict())
        n = C.S2.index('KAT-' + fm) + 1 if fm else 4
        calls_seq += len(CL[(CL.doc == d) & (CL.item.isin(C.S2[:n]) | (CL.item == 'KAT-S2'))])
    wil = lambda k, n: f'{100*k/n:.0f} ({100*max(0,(k/n+1.92/n-1.96*((k/n*(1-k/n)+0.96/n)/n)**.5)/(1+3.84/n)):.0f}-{100*min(1,(k/n+1.92/n+1.96*((k/n*(1-k/n)+0.96/n)/n)**.5)/(1+3.84/n)):.0f}) n={n}' if n else '-'
    rows.append({'config': cfg, 'prompt': sm.get('prompt', 'v8.1'), 'S1 (95% CI)': wil(int((s1.status == s1.label).sum()), len(s1)),
                 'recall NOT_PASS (95% CI)': wil(int((neg.status == 'NOT_PASS').sum()), len(neg)), 'terpotong': sm.get('terpotong', '-'),
                 'tanda reviewer': int(F.tanda.str.len().sum()) if 'tanda' in F else 0,
                 'parse_ok %': round((F.answer.notna()).mean() * 100, 1), 'lolos_verifier %': round((F.errors.str.len() == 0).mean() * 100, 1),
                 'akurasi S1 %': round((s1.status == s1.label).mean() * 100, 1), 'recall NOT_PASS %': round((neg.status == 'NOT_PASS').mean() * 100, 1),
                 'presisi NOT_PASS %': round((predneg.label == 'NOT_PASS').mean() * 100, 1) if len(predneg) else None,
                 'akurasi II.B.1 (6/6) %': round(sum(b1) / len(b1) * 100, 1), 'akurasi K per langkah %': round((s2.status == s2.label).mean() * 100, 1),
                 'akurasi kategori %': round(sum(kat) / len(kat) * 100, 1), 'call/TOR': round(len(CL) / len(DOCS), 1),
                 'call/TOR (S2 berhenti di MATCH)': round((len(CL) - len(CL[CL.item.str.startswith('KAT')]) + calls_seq) / len(DOCS), 1),
                 'token in/TOR': int(sm['tok_in'] / len(DOCS)), 'maks token in': sm['max_tok_in'], 'detik/TOR': round(sum(sm['waktu_s'].values()) / len(DOCS), 1),
                 'muat model (s)': sm['load_s'], 'GPU': sm['gpu'].split(',')[1].strip() if ',' in sm['gpu'] else ''})
    for it, g in ok.groupby('item'):
        PER.append({'config': cfg, 'item': it, 'akurasi': round((g.status == g.label).mean() * 100)})
RES = pd.DataFrame(rows).set_index('config'); display(RES)
""")

code("""
# 7b. Akurasi per pertanyaan (baris = konfigurasi)
PIV = pd.DataFrame(PER).pivot(index='config', columns='item', values='akurasi')[C.ITEMS]
display(PIV.style.background_gradient(cmap='RdYlGn', vmin=0, vmax=100).format('{:.0f}'))
""")

code("""
# 7c. Pengaruh ambang B per model: selisih (B 6.000 - B 2.000)
D = []
for key in MODELS:
    a, b = f'{key}_B2000', f'{key}_B6000'
    if a in RES.index and b in RES.index:
        D.append({'model': key, **{c: RES.loc[b, c] - RES.loc[a, c] for c in ['lolos_verifier %', 'akurasi S1 %', 'recall NOT_PASS %', 'akurasi II.B.1 (6/6) %', 'akurasi kategori %', 'call/TOR', 'token in/TOR', 'detik/TOR']}})
display(pd.DataFrame(D).set_index('model').round(1))
""")

code("""
# 7d. Kesalahan verifier dan status per konfigurasi
E = []
for cfg in CFGS:
    F, CL, _ = load(cfg)
    c = collections.Counter(e for es in F.errors for e in es)
    E.append({'config': cfg, **c})
display(pd.DataFrame(E).set_index('config').fillna(0).astype(int))
BEST = RES.sort_values(['akurasi S1 %', 'akurasi kategori %', 'lolos_verifier %'], ascending=False).index[0]
print('Konfigurasi terbaik menurut skor otomatis:', BEST)
""")

md("""
## 8. Input dan output LLM per dokumen

Untuk konfigurasi terbaik di atas. Tiap call: **INPUT** (pesan user; tiap evidence dipotong 450 karakter agar notebook tetap ringan, teks lengkap di `calls.jsonl`) lalu **OUTPUT** (jawaban mentah model), status akhir, label, dan kesalahan verifier.
System prompt sama untuk semua call satu peran (lihat bagian 5).
""")

code("""
# 8. Tampilkan input dan output
def short(t, n=450):
    return re.sub(r'(<evidence[^>]*>\\n)(.*?)(\\n</evidence>)', lambda m: m.group(1) + (m.group(2) if len(m.group(2)) <= n else m.group(2)[:n] + f' ...[+{len(m.group(2)) - n} karakter]') + m.group(3), t, flags=re.S)
F, CL, _ = load(BEST)
for d in DOCS:
    print('#' * 110); print(f'DOKUMEN {d} ({META[d]["jenis"]}, {META[d].get("panjang", "-")})'); print('#' * 110)
    for it in C.ITEMS + ['KAT-S2']:
        for _, r in CL[(CL.doc == d) & (CL.item == it)].iterrows():
            print(f'\\n----- {it} | {r.role} jendela {r.jendela}/{r.get("n_jendela", 1)} | token in {r.tok_in}, out {r.tok_out}')
            print('INPUT:'); print(short(r.messages[-1]['content']))
            print('OUTPUT:'); print(r.raw.strip())
        if it == 'KAT-S2' or not len(F[(F.doc == d) & (F.item == it)]):
            continue
        f = F[(F.doc == d) & (F.item == it)].iloc[0]
        print(f'==> STATUS {f.status} | LABEL {LAB[d].get(it)} | verifier {f.errors or "OK"}' + (f' | operator {f.operator}' if 'operator' in f else '') + (f' | TANDA {f.tanda}' if isinstance(f.get('tanda'), list) and f.tanda else ''))
""")

md("## 9. Output kontrak backend (dok. 19) dari konfigurasi terbaik")

code("""
# 9. Rangkai jawaban per pertanyaan menjadi JSON per TOR
F, _, _ = load(BEST)
KONTRAK = {}
for d in DOCS:
    ans = {r.item: r.answer for r in F[F.doc == d].itertuples() if isinstance(r.answer, dict)}
    butir = [K.dari_v8(i[4:], ans[i]) for i in ('GEN-II.A.1', 'GEN-II.B.2') if i in ans]
    unsur = {i.rsplit('-', 1)[1]: ans[i] for i in C.S1[1:7] if i in ans}
    butir.append(K.dari_v8_5w1h(unsur))
    kat = K.dari_v8_kategori({k[4:]: ans[k] for k in C.S2 if k in ans})
    KONTRAK[d] = K.dokumen(d, butir, kat)
json.dump(KONTRAK, open(OUT / f'kontrak_{BEST}.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps(KONTRAK[DOCS[0]], ensure_ascii=False, indent=1)[:6000])
""")

md("""
## 10. Penilaian Claude sebagai grader

Diisi setelah run: Claude membaca input dan output di bagian 8 (dan `calls.jsonl` lengkap), lalu menilai apakah tiap jawaban masuk akal terhadap isi TOR, terpisah dari cocok/tidaknya dengan label. Hasil run 2026-11-21 ada di `06-docs/llm-pipeline/22-hasil-ablation-v4.md` dan di notebook hasil eksekusi.
""")

nb = {"cells": [], "metadata": {"accelerator": "GPU", "colab": {"provenance": []}, "kernelspec": {"display_name": "Python 3", "name": "python3"},
                                "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 0}
for t, s in CELLS:
    c = {"cell_type": t, "metadata": {}, "source": s.splitlines(True)}
    if t == "code":
        c.update(execution_count=None, outputs=[])
    nb["cells"].append(c)
# Versi notebook: v4 = semua cell v3 (tidak diubah) + cell baru v4 di bawahnya.
here = os.path.dirname(os.path.abspath(__file__))
v3 = json.load(open(os.path.join(here, "AITF_LLM_v3.ipynb")))
pemisah = {"cell_type": "markdown", "metadata": {}, "source": ["---\n", "# v4 (2026-11-21): ablation model x ambang jendela\n", "\n", "Cell di atas = AITF_LLM_v3 (tidak diubah). Cell di bawah berdiri sendiri: memakai bundel `abl/` dan `ablation_core.py`, bukan data smoke v3."]}
nb["cells"] = v3["cells"] + [pemisah] + nb["cells"]
nb["metadata"] = v3.get("metadata", nb["metadata"])
out = os.path.join(here, "AITF_LLM_v4.ipynb")
json.dump(nb, open(out, "w"), ensure_ascii=False, indent=1)
print(out, len(nb["cells"]))
