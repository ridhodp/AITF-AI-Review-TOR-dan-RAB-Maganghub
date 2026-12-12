#!/usr/bin/env python3
"""Buat notebook eksperimen dan berkas input untuk Colab L4.

    python3 04-llm/src/build_tor_experiment.py --data-root /path/ke/04-llm
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTEBOOK = HERE.parent / "notebooks" / "experiment_tor_full_vs_topk.ipynb"
CURATED = HERE.parent / "experiments" / "curated_topk_tor.v1.json"
REFERENCE_A1 = HERE.parent / "experiments" / "reference_ii_a1.v1.json"
# Enam dokumen validation dataset v4, supaya data yang sama bisa dipakai saat menguji LoRA nanti.
DEFAULT_BASES = ["059.GK.7657.CAA.001"]  # Punya label S1 dan S2, serta output retrieval asli sebagai pembanding.
RETRIEVAL_DIR = HERE.parent / "experiments" / "retrieval_extracted"
EXTRACTED_DIR = HERE.parent / "experiments" / "extracted"
TOP_K = 5  # Selalu 5 walaupun skornya rendah, kecuali TOR memang punya chunk lebih sedikit.
QUERY_TERMS = {"GEN-II.B.1-WHERE": "lokasi tempat kota gedung di yogyakarta jakarta wilayah provinsi daerah",
               "GEN-II.B.1-WHEN": "jadwal bulan tahun tanggal timeline",
               "GEN-II.A.1": "pkpn renstra sbpi prioritas nasional direktif inpres perpres menteri sdm digital"}
SECTION_MAP = {
    "GEN-II.A.1": ["sampul", "dasar hukum", "gambaran umum|latar belakang$", "\\bkpi\\b"],
    "GEN-II.B.1-WHAT": ["sampul", "gambaran umum", "ruang lingkup|coverage"],
    "GEN-II.B.1-WHY": ["dasar hukum", "gambaran umum"],
    "GEN-II.B.1-WHO": ["penerima manfaat"],
    "GEN-II.B.1-WHEN": ["timeline|workplan|kurun waktu|tahapan dan waktu", "strategi pencapaian"],
    "GEN-II.B.1-WHERE": ["gambaran umum", "strategi pencapaian|metode pelaksanaan", "ruang lingkup|coverage"],
    "GEN-II.B.1-HOW": ["strategi pencapaian|metode pelaksanaan"],
    "GEN-II.B.2": ["manajemen ris"],
    "KAT-K1": ["sampul", "dasar hukum", "ruang lingkup|coverage", "biaya dan sumber"],
    "KAT-K2": ["sampul", "dasar hukum", "gambaran umum", "\\bkpi\\b", "biaya dan sumber"],
    "KAT-K3": ["sampul", "gambaran umum", "ruang lingkup|coverage", "\\bkpi\\b"],
}
FILE_NAMES = {"GEN-II.A.1": "II.A.1-keterkaitan", "GEN-II.B.2": "II.B.2-RISIKO"}

CELLS = [
    ("markdown", """# Eksperimen Screening dari input berstruktur retrieval

Satu TOR, 11 pertanyaan: 8 untuk S1 dan 3 untuk S2. Enam aspek 5W+1H digabung dengan aturan kode, jadi output akhir S1 tetap 3.
Input mengikuti struktur output tim retrieval. Teks berasal dari `tor_extract`, termasuk tabel dan jadwal berwarna yang diubah menjadi teks.
Evidence TOR selalu Top-5 chunk dari BM25 ditambah bonus section Panduan Pengecekan, jadi ini bukan kualitas retriever produksi. Sumbernya PDF TOR yang sudah dimasking.

**Batasan:** label adalah silver dari model guru dan jumlahnya sedikit. Hasilnya menunjukkan pipeline berjalan dan
memberi gambaran awal, belum cukup untuk menilai akurasi model. Presidio dan pasangan TOR-acuan baru belum diuji."""),
    ("markdown", "## 1. Environment dan konfigurasi"),
    ("code", """# Pasang paket. Sel ini cukup dijalankan sekali per runtime.
%pip install -q -U "transformers>=4.56" accelerate"""),
    ("code", """# Konfigurasi Colab. Biasanya cukup ubah MAX_DOCS.
import os, zipfile
from pathlib import Path
os.environ['PYTORCH_CUDA_ALLOC_CONF'] = 'expandable_segments:True'
MODEL = 'Qwen/Qwen2.5-3B-Instruct'
LOAD_MODE = 'bf16'          # bf16, fp16, atau 4bit
MAX_NEW_TOKENS = 1024
MAX_INPUT_TOKENS = 8000     # Prompt lebih panjang dicatat INPUT_TOO_LONG, tidak dipotong.
MAX_DOCS = 1                # Satu dokumen. Ubah ke None untuk semua dokumen.
SEED = 42

from google.colab import drive
drive.mount('/content/drive')
DRIVE_DIR = Path('/content/drive/MyDrive/aitf_tor_experiment')
INPUT_ZIP = DRIVE_DIR / 'tor_experiment_input.zip'
assert INPUT_ZIP.exists(), f'Unggah tor_experiment_input.zip ke {DRIVE_DIR}'
DATA_DIR = Path('/content/tor_experiment_input')
zipfile.ZipFile(INPUT_ZIP).extractall(DATA_DIR)
assert (DATA_DIR / 'retrieval').is_dir(), 'Zip lama. Unggah tor_experiment_input.zip terbaru ke Drive, lalu restart runtime.'
# Output ada di Drive supaya run bisa dilanjutkan setelah runtime terputus.
OUT_DIR = DRIVE_DIR / 'tor_experiment_v8_output'
OUT_DIR.mkdir(exist_ok=True)

try:
    from google.colab import userdata
    os.environ['HF_TOKEN'] = userdata.get('HF_TOKEN')
except Exception:
    print('Secret HF_TOKEN tidak terpasang, lanjut tanpa token')
print('Data:', DATA_DIR)
print('Output:', OUT_DIR)
print('HF_TOKEN terpasang:', bool(os.environ.get('HF_TOKEN')))"""),
    ("markdown", "## 2. Kode eksperimen\n\nDua sel berikut berisi logika prompt, verifier, evaluasi, dan pembaca input. Biasanya tidak perlu diubah."),
    ("code", "__LIB__"),
    ("code", "__ADAPTER__"),
    ("markdown", "## 3. Data dan model"),
    ("code", """# Siapkan data dan catat environment
import json, platform, importlib.metadata as md, torch
assert torch.cuda.is_available(), 'GPU tidak terdeteksi. Pilih Runtime > Change runtime type > L4.'
bases = sorted(p.name for p in (DATA_DIR / 'retrieval').iterdir() if p.is_dir())
bases = bases[:MAX_DOCS] if MAX_DOCS else bases
assert bases, f'Tidak ada dokumen di {DATA_DIR}/retrieval'
adapted = [adapt(DATA_DIR / 'retrieval' / base) for base in bases]
CASES = [case for doc in adapted for case in doc['cases']]
print('Status evidence', [doc['summary'] for doc in adapted])
print('Masalah file', [doc['file_issues'] for doc in adapted])
print('Dokumen:', bases)
labels = load_labels(DATA_DIR)
packages = {p: md.version(p) for p in ('torch', 'transformers', 'accelerate') }
env = {'python': platform.python_version(), 'packages': packages,
       'gpu': [{'name': torch.cuda.get_device_name(i), 'vram_mb': torch.cuda.get_device_properties(i).total_memory // 2**20}
               for i in range(torch.cuda.device_count())], 'model': MODEL, 'load_mode': LOAD_MODE,
       'max_new_tokens': MAX_NEW_TOKENS, 'max_input_tokens': MAX_INPUT_TOKENS, 'bases': bases, 'seed': SEED}
(OUT_DIR / 'environment.json').write_text(json.dumps(env, indent=2))
print(json.dumps(env, indent=2))
if 'L4' not in env['gpu'][0]['name']:
    print('PERINGATAN: GPU bukan L4. Angka latency dan VRAM tidak mewakili L4.')"""),
    ("code", """# Muat model. HF_TOKEN dibaca dari environment bila ada, jangan ditulis di notebook.
import gc
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, set_seed
set_seed(SEED)
kwargs = {'device_map': 'auto'}
if LOAD_MODE == '4bit':
    kwargs['quantization_config'] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4', bnb_4bit_compute_dtype=torch.bfloat16)
else:
    kwargs['dtype'] = {'bf16': torch.bfloat16, 'fp16': torch.float16}[LOAD_MODE]
token = os.environ.get('HF_TOKEN') or None
tokenizer = AutoTokenizer.from_pretrained(MODEL, token=token)
model = AutoModelForCausalLM.from_pretrained(MODEL, token=token, **kwargs).eval()

def generate(messages):
    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer([prompt], return_tensors='pt').to(model.device)
    input_tokens = int(inputs.input_ids.shape[1])
    if input_tokens > MAX_INPUT_TOKENS:
        raise InputTooLong(input_tokens, MAX_INPUT_TOKENS)
    torch.cuda.reset_peak_memory_stats()
    try:
        with torch.inference_mode():
            output = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False, pad_token_id=tokenizer.eos_token_id)
    except torch.cuda.OutOfMemoryError as exc:
        exc.input_tokens = input_tokens
        gc.collect(); torch.cuda.empty_cache()
        raise
    new = output[0][input_tokens:]
    return {'text': tokenizer.decode(new, skip_special_tokens=True), 'input_tokens': input_tokens,
            'output_tokens': int(new.shape[0]), 'peak_vram_mb': torch.cuda.max_memory_allocated() // 2**20}"""),
    ("markdown", "## 4. Inferensi"),
    ("code", """# Jalankan. Bila terputus, jalankan ulang semua sel: item yang selesai dilewati.
RESULTS = OUT_DIR / 'results.jsonl'
run_experiment(generate, CASES, RESULTS)"""),
    ("markdown", "## 5. Hasil"),
    ("code", """# Jawaban per pertanyaan
import pandas as pd
rows_view = [json.loads(line) for line in RESULTS.read_text(encoding='utf-8').splitlines()]
table = []
for r in rows_view:
    answer = r.get('final_answer') or {}
    table.append({'pertanyaan': r['item'], 'status_model': r['raw_status'], 'lolos_verifier': r['technical_status'],
                  'status_akhir': r['status'], 'silver': labels.get((r['review_id'], r['item'])), 'alasan': answer.get('reason'),
                  'error': ', '.join(r['attempts'][-1]['errors']), 'detik': r['total_latency_s']})
pd.set_option('display.max_colwidth', 160)
display(pd.DataFrame(table))
display(pd.DataFrame([{k: r.get(k) for k in ('review_id', 'item', 'status', 'raw_status', 'failed_aspects')} for r in final_rows(rows_view) if r['item'] == B1]))"""),
    ("code", """# Evaluasi: accuracy, precision, recall, F1, confusion matrix, latency, token, VRAM, verifier
import csv
summary = evaluate(RESULTS, labels)
(OUT_DIR / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
rows = metric_rows(summary)
with (OUT_DIR / 'metrics.csv').open('w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=rows[0]); w.writeheader(); w.writerows(rows)
print(json.dumps(rows[0], indent=2))
print('Status teknis', summary['operational']['technical_status'])
print('Error akhir', summary['operational']['final_errors'])
print('Sebaran status model', summary['predicted_status'])
print('Bukti panjang', summary['long_bukti'])
print('Status saja, S1', summary['status_only']['screening1']['confusion_matrix'])
print('Status saja, S2', summary['status_only']['screening2']['confusion_matrix'])
print('S1 confusion matrix', summary['screening1']['confusion_matrix'])
print('S2 confusion matrix', summary['screening2']['confusion_matrix'])
print('Kategori', summary['category'])"""),
    ("code", """# Kemas output. Berkas zip tersimpan di folder Drive yang sama.
import shutil
print(shutil.make_archive(str(DRIVE_DIR / 'tor_experiment_v8_output'), 'zip', OUT_DIR))"""),
    ("markdown", """## 6. Verifikasi manusia

Nilai dulu dari TOR dan acuan, baru bandingkan dengan jawaban model. Label silver baru muncul di ringkasan akhir.
Status boleh diisi berbeda dari model. Setiap penilaian langsung tersimpan di Drive, jadi bisa dilanjutkan nanti."""),
    ("code", """# Verifikasi manusia. Jalankan sel ini, nilai setiap query, lalu klik Selesai.
import html, re, ipywidgets as w
from IPython.display import display, HTML
REVIEW_FILE = OUT_DIR / 'human_review.jsonl'
REVIEWER = ''   # Isi nama atau inisial penilai
assert REVIEWER, 'Isi REVIEWER di sel ini dulu'
cases = review_cases(RESULTS, CASES)
reviews = load_reviews(REVIEW_FILE)
quotes_of = lambda a: []  # v8: bukti berupa ringkasan, tidak di-highlight; lihat kunci bukti di jawaban model

def mark(text, quotes):
    out = html.escape(text)
    for q in quotes:
        out = out.replace(html.escape(q), f'<mark>{html.escape(q)}</mark>')
    return out

def case_html(c):
    a = c['answer'] or {}
    quotes = quotes_of(c['answer'])
    evidence = ''.join(f"<details {'open' if e['role'] == 'TOR' else ''}><summary><b>{e['evidence_id']}</b> {html.escape(str(e['source']))} hal {e['pages']}</summary>"
                       f"<div style='white-space:pre-wrap'>{mark(e['text'], quotes)}</div></details>" for e in c['evidence'])
    answer = json.dumps(c['answer'], ensure_ascii=False, indent=1) if c['answer'] else c['raw_output']
    return (f"<h3>{c['review_id']} / {c['item']}</h3><p><b>Pertanyaan:</b> {html.escape(c['question'])}<br><b>Rubrik:</b> {html.escape(c['rubric'])}</p>"
            f"<h4>Evidence</h4>{evidence}<details><summary><b>Jawaban model</b> status={c['model_status']} teknis={c['technical_status']} {c['errors']}</summary>"
            f"<pre style='white-space:pre-wrap'>{html.escape(answer)}</pre></details>")

index = w.IntText(value=next((i for i, c in enumerate(cases) if (c['review_id'], c['item']) not in reviews), 0), layout=w.Layout(display='none'))
view = w.HTML()
status = w.RadioButtons(description='Status')
sufficient = w.RadioButtons(options=['YA', 'TIDAK'], description='Evidence cukup')
citations = w.RadioButtons(options=['YA', 'TIDAK', 'TIDAK_ADA_JAWABAN'], description='Bukti tepat')
note = w.Textarea(description='Catatan', layout=w.Layout(width='90%'))
progress = w.HTML()
save_next, back, finish = w.Button(description='Simpan & lanjut', button_style='success'), w.Button(description='Kembali'), w.Button(description='Selesai', button_style='primary')
result = w.Output()

def show():
    c = cases[index.value]
    view.value = case_html(c)
    status.options = [*CLASSES[c['screening']], 'TIDAK_BISA_DINILAI']
    old = reviews.get((c['review_id'], c['item']), {})
    status.value = old.get('human_status')
    sufficient.value, citations.value, note.value = old.get('evidence_sufficient', 'YA'), old.get('citations_ok', 'YA'), old.get('note', '')
    progress.value = f"Query {index.value + 1}/{len(cases)}, sudah dinilai {len(reviews)}"

def on_save(_):
    if status.value is None:
        progress.value = '<b style="color:#b00">Pilih status dulu</b>'
        return
    c = cases[index.value]
    review = {'review_id': c['review_id'], 'item': c['item'], 'reviewer': REVIEWER, 'human_status': status.value,
              'evidence_sufficient': sufficient.value, 'citations_ok': citations.value, 'note': note.value}
    save_review(REVIEW_FILE, review)
    reviews[(c['review_id'], c['item'])] = review
    index.value = min(index.value + 1, len(cases) - 1)
    show()

def on_back(_):
    index.value = max(index.value - 1, 0)
    show()

def on_finish(_):
    report = review_summary(RESULTS, load_reviews(REVIEW_FILE), labels)
    (OUT_DIR / 'human_review_summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    archive = shutil.make_archive(str(DRIVE_DIR / 'tor_experiment_v8_output'), 'zip', OUT_DIR)
    with result:
        result.clear_output()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print('Tersimpan:', archive)

save_next.on_click(on_save); back.on_click(on_back); finish.on_click(on_finish)
display(w.VBox([progress, view, status, sufficient, citations, note, w.HBox([back, save_next, finish]), result]))
show()"""),
]


def build_notebook():
    lib = (HERE / "tor_experiment.py").read_text(encoding="utf-8")
    adapter = (HERE / "retrieval_adapter.py").read_text(encoding="utf-8")
    # Di notebook kedua modul berada dalam satu namespace, jadi impor dan CLI tidak ikut.
    adapter = re.sub(r"try:\n    from tor_experiment.*?\n\nSCHEMA", "SCHEMA", adapter, flags=re.DOTALL)
    adapter = adapter[:adapter.index('if __name__ == "__main__":')]
    cells = []
    for kind, source in CELLS:
        source = {"__LIB__": lib, "__ADAPTER__": adapter}.get(source, source)
        cell = {"cell_type": kind, "metadata": {}, "source": source.splitlines(keepends=True)}
        if kind == "code":
            cell.update(execution_count=None, outputs=[])
        cells.append(cell)
    notebook = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
                "nbformat": 4, "nbformat_minor": 5}
    NOTEBOOK.write_text(json.dumps(notebook, ensure_ascii=False, indent=1), encoding="utf-8")
    return NOTEBOOK


def build_retrieval_files(data_root, bases):
    """Tulis input berstruktur retrieval dari hasil tor_extract, memakai peta section dari Panduan Pengecekan."""
    sys.path.insert(0, str(HERE))
    import tor_experiment as te
    from tor_rank import chunk_section, rank_chunks
    data_root = Path(data_root)
    references = {r["query_id"]: r for name in ("acuan_s1_substansi_docling_kepmen.json", "acuan_s2_kategori_docling_kepmen.json")
                  for r in json.loads((data_root / "sft" / name).read_text(encoding="utf-8"))}
    for base in bases:
        sections = json.loads((EXTRACTED_DIR / f"{base}.json").read_text(encoding="utf-8"))
        with zipfile.ZipFile(data_root / "data" / "bundles" / f"sft-{base}.zip") as z:
            s2 = {r["query_id"]: r["query"] for r in json.loads(z.read("tor_s2_kategori.json"))}
        folder = RETRIEVAL_DIR / base
        folder.mkdir(parents=True, exist_ok=True)
        for item in (*te.S1_QUESTIONS, *te.S2_ITEMS):
            question = te.OVERRIDE_QUERY.get(item) or s2.get(item) or references[item]["query"]
            hits = []
            if item == "GEN-II.A.1":
                hits = [{"peringkat": rank, "skor": round(1 - rank / 10, 2), "id": f"{item}-ref{rank}", **h}
                        for rank, h in enumerate(json.loads(REFERENCE_A1.read_text(encoding="utf-8")), 1)]
            elif item in te.S2_ITEMS:
                hits = [{"peringkat": rank, "skor": round(1 - rank / 10, 2), "id": f"{item}-ref{rank}", "dokumen": "Kepmen",
                         "bagian": h.get("bagian", ""), "text": h["teks"]}
                        for rank, h in enumerate(references[item]["top_k"], 1)]
            chunks = [c for s in sections for c in chunk_section(s)]
            query = f"{question} {te.RUBRIC[item]} {QUERY_TERMS.get(item, '')}"
            chosen = rank_chunks(chunks, query, SECTION_MAP[item], k=TOP_K)
            results = []
            for position, chunk in enumerate(chosen, 1):
                results.append({"query_id": item if item in te.S2_ITEMS else FILE_NAMES.get(item, item.replace("GEN-", "")),
                                "query": question,
                                "section": {"judul": chunk["bagian"], "skor": chunk["skor"], "peringkat_chunk": position},
                                "chunk_tor": [{"id": f"chunk#{position}", "ukuran": len(chunk["teks"].split()),
                                               "text": chunk["teks"], "pages": chunk["halaman"],
                                               "top_k": hits if position == 1 else [], "top_k_sebelum_rerank": []}]})
            document = {"tor": f"{base} TOR.json", "checklist": {"id": item, "teks": question},
                        "pengaturan": {"pencarian": {"mode": "section_map", "top_k": TOP_K, "peringkat": "bm25+bonus_section"},
                                       "ekstraksi": "tor_extract"},
                        "hasil_per_chunk_tor": results}
            name = results[0]["query_id"] if results else item
            (folder / f"{name}.json").write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")


def build_input(data_root, output, bases):
    data_root = Path(data_root)
    build_retrieval_files(data_root, bases)
    labels = json.loads((data_root / "outputs" / "consolidated_gt.json").read_text(encoding="utf-8"))["items"]
    keep = []
    for r in labels:
        if r["review_id"] not in bases or r["item"].startswith("GEN-IV"):
            continue
        # final_status bisa memilih MATCH pada suara seri, jadi hanya mayoritas mutlak yang dipakai.
        votes = Counter(v["status"] for v in r["teacher_votes"])
        status, count = votes.most_common(1)[0] if votes else (None, 0)
        if count * 2 > sum(votes.values()):
            keep.append({"review_id": r["review_id"], "item": r["item"], "screening": r["screening"],
                         "final_status": status, "source": r["source"], "votes": dict(votes)})
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for base in bases:
            for path in sorted((RETRIEVAL_DIR / base).glob("*.json")):
                z.write(path, f"retrieval/{base}/{path.name}")
        z.writestr("labels.json", json.dumps(keep, ensure_ascii=False))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--output", default=str(HERE.parent / "outputs" / "tor_experiment_input.zip"))
    args = parser.parse_args()
    print(build_notebook())
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    print(build_input(args.data_root, args.output, DEFAULT_BASES))
