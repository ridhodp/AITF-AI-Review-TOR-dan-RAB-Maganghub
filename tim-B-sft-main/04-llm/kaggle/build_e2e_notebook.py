#!/usr/bin/env python3
"""Generate the end-to-end screening notebook (thin + Kaggle self-contained).

Outputs:
  04-llm/notebooks/aitf_e2e_screening.ipynb         thin, imports 04-llm/src
  04-llm/notebooks/aitf_e2e_screening_kaggle.ipynb  same cells + inlined src modules
Edit cells here, then rerun. Do not hand-edit the generated notebooks.
"""
from __future__ import annotations

import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
SRC = PROJECT / "src"
TOPK = PROJECT / "data" / "topk"
THIN = PROJECT / "notebooks" / "aitf_e2e_screening.ipynb"
KAGGLE = PROJECT / "notebooks" / "aitf_e2e_screening_kaggle.ipynb"
MODULES = ["topk.py", "config.py", "schemas.py", "adapter.py", "prompts.py", "model.py", "screening.py",
           "envelope.py", "corpus.py", "demo_model.py", "gt_eval.py", "notebook_v2/core.py"]

MD_TITLE = """# AITF — End-to-End Screening 1 & 2

Korpus nyata → retrieval → Qwen → verifier → Screening 1 & 2 → payload backend.

Output selalu kandidat (`candidate_only=True`, `human_review_required=True`). Keputusan final di ROCAN.
Ground truth (`answer`, `klaim`, `is_evidence`) tidak pernah masuk prompt.
"""

CODE_CONFIG = """from pathlib import Path
import json, os, sys, time, platform

REVIEW_ID = 'REV-PILOT-001'
MODEL_MODE = 'auto'          # 'auto' -> Qwen kalau ada GPU, selain itu dummy | 'qwen' | 'dummy'
RETRIEVAL_SOURCE = os.environ.get('AITF_RETRIEVAL', 'topk')  # 'topk' -> file Top-K tim retrieval | 'corpus' -> BM25/e5 demo

def _gpu():
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False

HAS_GPU = _gpu()
RUN_QWEN = MODEL_MODE == 'qwen' or (MODEL_MODE == 'auto' and HAS_GPU)

def _find_data():
    env = os.environ.get('AITF_DATA_DIR')
    candidates = [Path(env)] if env else []
    candidates.append(Path('/kaggle/input/aitf-screening-corpus'))
    if Path('/kaggle/input').exists():
        candidates += [p.parent for p in Path('/kaggle/input').rglob('chunks.jsonl')]
    return next((p for p in candidates if (p / 'chunks.jsonl').exists()), None)

DATA_DIR = _find_data()
if DATA_DIR is None:
    raise FileNotFoundError('chunks.jsonl tidak ditemukan. Lampirkan dataset aitf-screening-corpus atau set AITF_DATA_DIR.')

candidates = [Path.cwd(), Path.cwd() / '04-llm', Path.cwd().parent, Path('/kaggle/working/04-llm')]
PROJECT = next((p for p in candidates if (p / 'src' / 'screening.py').exists()), None)
if PROJECT is None:
    raise FileNotFoundError('Folder 04-llm/src tidak ditemukan.')
sys.path[:0] = [str(PROJECT), str(PROJECT / 'src')]

OUTPUT_DIR = Path('/kaggle/working/aitf-e2e-output') if Path('/kaggle/working').exists() else PROJECT / 'outputs' / 'e2e'
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
TOPK_DIR = PROJECT / 'data' / 'topk'
if RETRIEVAL_SOURCE == 'topk' and not (TOPK_DIR / 'tor_s1_substansi.json').exists():
    raise FileNotFoundError(f'File Top-K tidak ada di {TOPK_DIR}')
print('data   :', DATA_DIR)
print('source :', RETRIEVAL_SOURCE, TOPK_DIR if RETRIEVAL_SOURCE == 'topk' else '')
print('project:', PROJECT)
print('gpu    :', HAS_GPU, '| model:', 'qwen' if RUN_QWEN else 'dummy')
print('output :', OUTPUT_DIR)
"""

CODE_DEPS = """if RUN_QWEN:
    import subprocess
    pkgs = ['transformers>=4.46,<5', 'accelerate>=1,<2']
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', *pkgs], check=True)
    print('dependencies ok')
else:
    print('dummy mode: tanpa dependensi tambahan')
"""

MD_DATA = """## 1. Data

- `topk`: hasil Top-K tim retrieval (`sft.zip`). Satu TOR pasangan (`059.GK.7657.CAA.001`), acuan draft Kepmen v3
  (Docling + hybrid RRF e5-base). Screening 1 = `II.A.1`, `II.C.1`, `II.C.2`; Screening 2 = 4 kategori `Screening 2 baru`.
- `corpus`: dataset `aitf-screening-corpus` (chunk ±180 kata TOR/RAB/acuan) dengan retrieval demo.
  Acuan mengikuti tanda biro perencanaan update Okt 2026 (SBM 2027, Kepmen v3, PMK 41 summary, Perpres, SBPI PN).
  Screening 2 mencari acuan dengan kolom `Query` sheet GT tim chunking; retrieval acuan dinilai vs GT (Recall@5).
Checklist Screening 1 selalu dari XLSX resmi.
"""

CODE_DATA = """from collections import Counter
from src.corpus import ChecklistDatabaseAdapter, CorpusRetrievalAdapter, load_corpus

corpus = load_corpus(DATA_DIR)
roles = Counter(c.get('role', '?') for c in corpus.chunks)
print('chunks:', len(corpus.chunks), dict(roles))
by_doc = Counter((c.get('role'), c.get('source_file')) for c in corpus.chunks)
for (role, src), n in sorted(by_doc.items()):
    print(f'  {role:10} {n:6}  {src}')
print('\\nScreening 1:')
for c in corpus.screening1:
    print(f'  {c.criterion_id:7} wajib={c.required_roles}  {c.question[:80]}')
print('Screening 2:', [c.criterion_id for c in corpus.screening2])

if RETRIEVAL_SOURCE == 'topk':
    from src.topk import S2_CATEGORY_GROUPS, load_topk, topk_checklist
    topk = load_topk(TOPK_DIR)
    S1_SPECS, S2_SPECS = topk_checklist(topk, corpus.screening1)
    REVIEW_ID = topk.review_id
    print('\\nTop-K:', json.dumps(topk.describe(), ensure_ascii=False, indent=1))
    print('S1 dipakai:', [c.criterion_id for c in S1_SPECS], '| S2 dipakai:', [c.criterion_id for c in S2_SPECS])
else:
    S1_SPECS, S2_SPECS = corpus.screening1, corpus.screening2
print('REVIEW_ID:', REVIEW_ID)
"""

MD_RETRIEVAL = """## 2. Retrieval

`topk`: hit dari file diputar ulang apa adanya (TOR top 5 + acuan top 5), tanpa pencarian ulang.
`corpus`: TOR (top 5), REFERENCE (top 6), RAB (top 4, bila butuh RAB); BM25 (e5-small off-the-shelf lebih buruk vs GT: Recall@5 0.04 vs 0.24).
"""

CODE_RETRIEVAL = """from src.config import LLMConfig
from src.screening import _build_input

config = LLMConfig()
if RETRIEVAL_SOURCE == 'topk':
    from src.topk import TopKDatabaseAdapter, TopKFileRetrievalAdapter
    retrieval = TopKFileRetrievalAdapter(topk, S1_SPECS, S2_SPECS)
    database = TopKDatabaseAdapter(S1_SPECS, S2_SPECS)
    config.screening1_criteria = [c.criterion_id for c in S1_SPECS]
    config.category_groups = dict(S2_CATEGORY_GROUPS)
    RETRIEVER = 'topk-file'
else:
    retrieval = CorpusRetrievalAdapter(corpus.chunks, use_embeddings=False)  # e5-small kalah dari BM25 vs GT (v6)
    database = ChecklistDatabaseAdapter(corpus.screening1, corpus.screening2)
    RETRIEVER = 'bm25'

t0 = time.perf_counter()
retrieval_log = {}
for crit in S1_SPECS + S2_SPECS:
    inp = _build_input(REVIEW_ID, crit, retrieval, database)
    retrieval_log[crit.criterion_id] = [
        {'evidence_id': e.evidence_id, 'role': e.role, 'source_file': e.source_file, 'score': e.score}
        for e in inp.all_evidence()
    ]
print(f'retrieval {RETRIEVER}: {time.perf_counter() - t0:.1f}s (termasuk indexing)')
for cid in config.screening1_criteria:
    hits = retrieval_log.get(cid, [])
    print(f'{cid:7}', dict(Counter(h['role'] for h in hits)), '| top:', hits[0]['source_file'][:50] if hits else '-')

# Evaluasi retrieval acuan vs GT tim chunking (hanya skor; GT tidak masuk prompt).
GT_EVAL = None
GT_FILE = PROJECT / 'data' / 'gt' / 'GT-DokumenAcuan-fix.json'
if RETRIEVAL_SOURCE == 'corpus' and GT_FILE.exists():
    from src.gt_eval import evaluate, load_gt
    GT_EVAL = evaluate(load_gt(GT_FILE), lambda q: [e.text for e in retrieval.search_reference(q, top_k=5)], 5)
    print(f"\\nGT acuan Recall@5={GT_EVAL['recall']} Precision@5={GT_EVAL['precision']} MRR={GT_EVAL['mrr']}")
    print(' ', ' '.join(f"{r['query_id']}={r['recall']:.2f}" for r in GT_EVAL['queries']))
"""

MD_MODEL = """## 3. Model

`Qwen/Qwen2.5-3B-Instruct` (publik, tidak gated) dimuat fp16 di GPU. `HF_TOKEN` dari Kaggle Secret
dipakai bila ada, tidak wajib, dan tidak pernah dicetak. Tanpa GPU → `DummyModel` (bukan keputusan).
"""

CODE_MODEL = """from src.demo_model import DummyModel, RecordingModel

if RUN_QWEN:
    token = os.environ.get('HF_TOKEN')
    try:
        from kaggle_secrets import UserSecretsClient
        token = UserSecretsClient().get_secret('HF_TOKEN') or token
    except Exception:
        pass
    if token:
        os.environ['HF_TOKEN'] = token
    print('HF_TOKEN:', 'ada' if token else 'tidak ada (model publik, tetap jalan)')
    from src.model import QwenModel
    config.load_in_4bit = False
    t0 = time.perf_counter()
    base = QwenModel(config)
    status = base.load()
    print('load:', status, f'{time.perf_counter() - t0:.0f}s')
    if status != 'loaded':
        raise RuntimeError(status)
    model = RecordingModel(base, config.model_name, verbose=True)
else:
    model = RecordingModel(DummyModel(), DummyModel.name)
print('model:', model.name)
"""

MD_S1 = """## 4. Screening 1

Enam kriteria. Jawaban yang gagal verifier (kutipan tidak persis, ID asing, role wajib tidak dikutip)
diberi satu kesempatan retry, lalu ditandai `VERIFICATION_FAILED`.
"""

CODE_S1 = """from src.screening import run_screening1

t0 = time.perf_counter()
s1_results = run_screening1(REVIEW_ID, retrieval, database, model, config)
S1_SECONDS = time.perf_counter() - t0
print(f'Screening 1: {S1_SECONDS:.1f}s')
for r in s1_results:
    print(f"{r.criterion_id:7} status={r.status or '-':22} technical={r.technical_status or '-':20} cites={len(r.citations)} conf={r.confidence}")
    if r.reason:
        print('        reason:', r.reason[:160])
"""

MD_S2 = """## 5. Screening 2

Urut per kategori (`topk`: `KAT-K1` → `KAT-K4`; `corpus`: `C01–C03` → `C04–C10` → `C11` → `C12`).
Berhenti di kelompok pertama yang punya `MATCH`.
Ada `INSUFFICIENT_EVIDENCE` tanpa `MATCH` → kategori 0 (reviu manual), bukan fallback K4.
"""

CODE_S2 = """from src.screening import run_screening2

t0 = time.perf_counter()
s2_result = run_screening2(REVIEW_ID, retrieval, database, model, config)
S2_SECONDS = time.perf_counter() - t0
print(f'Screening 2: {S2_SECONDS:.1f}s')
print('kategori:', s2_result.recommended_category, '| dasar:', s2_result.category_basis or '-',
      '| insufficient:', s2_result.has_insufficient)
for q in s2_result.question_results:
    print(f"{q.query_id:7} status={q.status or '-':22} technical={q.technical_status or '-':20} cites={len(q.citations)}")
"""

MD_EXPORT = """## 6. Payload backend

`review_envelope.json` = satu payload per review (Screening 1 + 2 + metadata run).
File lain untuk audit: hasil per screening, retrieval, dan log tiap panggilan model.
"""

CODE_EXPORT = """from datetime import datetime, timezone
from src.envelope import review_envelope, screening1_to_dict, screening2_to_dict

run_meta = {
    'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
    'model': model.name,
    'retriever': RETRIEVER,
    'top_k': {'tor': retrieval.top_k_tor, 'reference': retrieval.top_k_reference, 'rab': retrieval.top_k_rab},
    'retrieval_source': RETRIEVAL_SOURCE,
    'corpus': topk.describe() if RETRIEVAL_SOURCE == 'topk' else {'chunks': len(corpus.chunks), 'roles': dict(roles)},
    'gt_eval': {k: GT_EVAL[k] for k in ('top_k', 'recall', 'precision', 'mrr')} if GT_EVAL else None,
    'gpu': HAS_GPU,
    'python': platform.python_version(),
    'seconds': {'screening1': round(S1_SECONDS, 2), 'screening2': round(S2_SECONDS, 2)},
    **{k: v for k, v in model.summary().items() if k != 'model'},
}
envelope = review_envelope(REVIEW_ID, s1_results, s2_result, run_meta)

def dump(name, obj):
    (OUTPUT_DIR / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')

dump('review_envelope.json', envelope)
dump('screening1.json', [screening1_to_dict(r) for r in s1_results])
dump('screening2.json', screening2_to_dict(s2_result))
dump('retrieval.json', retrieval_log)
if GT_EVAL:
    dump('gt_eval.json', GT_EVAL)
with (OUTPUT_DIR / 'model_calls.jsonl').open('w', encoding='utf-8') as fh:
    for call in model.calls:
        fh.write(json.dumps(call, ensure_ascii=False) + '\\n')
print(json.dumps(run_meta, indent=2))
print('files:', sorted(p.name for p in OUTPUT_DIR.iterdir()))
"""

MD_CHECKS = """## 7. Pemeriksaan kontrak

Gagal di sini berarti payload tidak boleh dikirim ke backend.
"""

CODE_CHECKS = """S1_OK = {'PASS', 'NOT_PASS', 'INSUFFICIENT_EVIDENCE'}
S2_OK = {'MATCH', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE'}
TECH = {'', 'MODEL_ERROR', 'PARSE_FAILED', 'VERIFICATION_FAILED'}
text = json.dumps(envelope, ensure_ascii=False)
problems = []
for leak in ('"answer"', '"klaim"', '"is_evidence"'):
    if leak in text:
        problems.append(f'ground-truth field bocor: {leak}')
if not (envelope['candidate_only'] and envelope['human_review_required']):
    problems.append('flag kandidat hilang')
if [r['criterion_id'] for r in envelope['screening1']] != config.screening1_criteria:
    problems.append('kriteria S1 tidak lengkap')
for r in envelope['screening1']:
    if r['technical_status'] not in TECH or (not r['technical_status'] and r['status'] not in S1_OK):
        problems.append(f"S1 {r['criterion_id']}: status tidak valid")
    if r['status'] == 'NOT_PASS' and not r['recommendation']:
        problems.append(f"S1 {r['criterion_id']}: NOT_PASS tanpa rekomendasi")
s2 = envelope['screening2']
for q in s2['question_results']:
    if q['status'] not in S2_OK or q['technical_status'] not in TECH:
        problems.append(f"S2 {q['query_id']}: status tidak valid")
    if q['status'] == 'MATCH' and not q['citations']:
        problems.append(f"S2 {q['query_id']}: MATCH tanpa kutipan")
if s2['recommended_category'] not in (0, 1, 2, 3, 4):
    problems.append('kategori tidak valid')
if s2['recommended_category'] == 4 and s2['has_insufficient']:
    problems.append('fallback K4 padahal ada INSUFFICIENT')

tech = Counter(r['technical_status'] or 'OK' for r in envelope['screening1'])
tech2 = Counter(q['technical_status'] or 'OK' for q in s2['question_results'])
print('S1 technical:', dict(tech), '| S2 technical:', dict(tech2))
print('PASS' if not problems else 'FAIL', problems)
assert not problems, problems
"""

CELLS = [
    ("markdown", MD_TITLE), ("code", CODE_CONFIG), ("code", CODE_DEPS),
    ("markdown", MD_DATA), ("code", CODE_DATA),
    ("markdown", MD_RETRIEVAL), ("code", CODE_RETRIEVAL),
    ("markdown", MD_MODEL), ("code", CODE_MODEL),
    ("markdown", MD_S1), ("code", CODE_S1),
    ("markdown", MD_S2), ("code", CODE_S2),
    ("markdown", MD_EXPORT), ("code", CODE_EXPORT),
    ("markdown", MD_CHECKS), ("code", CODE_CHECKS),
]


def cell(kind: str, source: str, cid: str) -> dict:
    out = {"cell_type": kind, "id": cid, "metadata": {}, "source": source.splitlines(True)}
    if kind == "code":
        out.update(execution_count=None, outputs=[])
    return out


def notebook(cells: list[dict]) -> dict:
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.11"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def bootstrap() -> str:
    lines = ["from pathlib import Path as _P\n",
             "_TARGET = _P('/kaggle/working/04-llm/src')\n",
             "_FILES = {}\n"]
    for name in MODULES:
        lines.append(f"_FILES[{name!r}] = {(SRC / name).read_text(encoding='utf-8')!r}\n")
    for path in sorted(TOPK.glob("*.json")):
        lines.append(f"_FILES[{('../data/topk/' + path.name)!r}] = {path.read_text(encoding='utf-8')!r}\n")
    gt = PROJECT / "data" / "gt" / "GT-DokumenAcuan-fix.json"
    lines.append(f"_FILES['../data/gt/{gt.name}'] = {gt.read_text(encoding='utf-8')!r}\n")
    lines += ["for _name, _content in _FILES.items():\n",
              "    _path = (_TARGET / _name).resolve()\n",
              "    _path.parent.mkdir(parents=True, exist_ok=True)\n",
              "    _path.write_text(_content, encoding='utf-8')\n",
              "for _pkg in (_TARGET, _TARGET / 'notebook_v2'):\n",
              "    (_pkg / '__init__.py').write_text('', encoding='utf-8')\n",
              "print('files:', len(_FILES))"]
    return "".join(lines)


def main() -> None:
    cells = [cell(kind, src, f"cell-{i:02d}") for i, (kind, src) in enumerate(CELLS)]
    THIN.write_text(json.dumps(notebook(cells), ensure_ascii=False, indent=1), encoding="utf-8")
    kaggle_cells = cells[:1] + [cell("code", bootstrap(), "bootstrap-modules")] + cells[1:]
    KAGGLE.write_text(json.dumps(notebook(kaggle_cells), ensure_ascii=False, indent=1), encoding="utf-8")
    print(THIN, len(cells), "cells")
    print(KAGGLE, len(kaggle_cells), "cells")


if __name__ == "__main__":
    main()
