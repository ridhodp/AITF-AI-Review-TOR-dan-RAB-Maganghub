#!/usr/bin/env python3
"""Generate the thin demo notebook. Run after editing cells here, not by hand."""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "notebooks" / "demo_screening.ipynb"

MD_TITLE = """# AITF — Demo Screening 1 & 2

Notebook tipis untuk integrasi Tim Radi. Logic ada di `04-llm/src/`.

Alur: muat korpus → retrieval → model → verifier → hasil kandidat.
Sistem tidak mengambil keputusan akhir dan tidak menulis ke database.
"""

MD_SETUP = """## 1. Setup

Kaggle: lampirkan dataset privat `raissamarva/aitf-screening-corpus`. Modul `src/`
ditulis inline oleh cell bootstrap, jadi tidak perlu upload kode terpisah.

Lokal: jalankan dari root repo; `PROJECT` ditemukan otomatis.
"""

CODE_PATHS = """from pathlib import Path
import json
import sys

RUN_QWEN = False        # True -> Qwen asli (butuh GPU + Kaggle Secret HF_TOKEN)
USE_REAL_DATA = True    # True -> dataset Kaggle; False -> dummy deterministik
DATA_DIR = Path('/kaggle/input/aitf-screening-corpus')

candidates = [Path.cwd(), Path.cwd() / '04-llm', Path.cwd().parent,
              Path('/kaggle/working/04-llm'), Path('/kaggle/working')]
if not any((p / 'src' / 'screening.py').exists() for p in candidates) and Path('/kaggle').exists():
    candidates.extend(p.parent.parent for p in Path('/kaggle').rglob('screening.py'))
PROJECT = next((p for p in candidates if (p / 'src' / 'screening.py').exists()), None)
if PROJECT is None:
    raise FileNotFoundError('Folder 04-llm tidak ditemukan. Jalankan dari root repo atau pakai notebook Kaggle.')
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / 'src'))

from src.config import LLMConfig
from src.screening import run_screening1, run_screening2
from src.envelope import screening1_to_dict, screening2_to_dict

config = LLMConfig()
print('project:', PROJECT)
print('mode:', 'qwen' if RUN_QWEN else 'dummy', '| data:', 'real' if USE_REAL_DATA else 'dummy')
"""

CODE_DEPS = """# Dependensi hanya untuk mode Qwen.
if RUN_QWEN:
    import subprocess, sys
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q',
                    'transformers>=4.46,<5', 'accelerate>=1,<2',
                    'bitsandbytes>=0.44,<1', 'huggingface_hub>=0.24',
                    'sentence-transformers>=3,<4'], check=True)
    print('dependencies installed')
"""

MD_DATA = """## 2. Data

Mode nyata memakai korpus hasil ekstraksi `01-source-data`:

- TOR masked (pilot)
- 10 RAB masked
- PMK 41/2026, delapan kluster PKPN, Lampiran Renstra, draft Kepmen, SBM 2026, Kode Akun Standar

RPJMN dan RKP dikecualikan sesuai arahan. Checklist dibaca dari file, bukan hardcode.

Mode dummy dipakai kalau dataset tidak ada. Ground-truth (`answer`, `klaim`,
`is_evidence`) tidak pernah masuk prompt.
"""

CODE_DATA = """from src.adapter import StubDatabaseAdapter, StubRetrievalAdapter
from src.schemas import CriterionSpec, EvidenceItem

real_available = USE_REAL_DATA and (DATA_DIR / 'chunks.jsonl').exists()

if real_available:
    from src.corpus import ChecklistDatabaseAdapter, CorpusRetrievalAdapter, load_corpus

    corpus = load_corpus(DATA_DIR)
    retrieval = CorpusRetrievalAdapter(corpus.chunks, use_embeddings=RUN_QWEN)
    database_s1 = ChecklistDatabaseAdapter(corpus.screening1, corpus.screening2)
    database_s2 = database_s1
    roles = {}
    for chunk in corpus.chunks:
        roles[chunk.get('role', '?')] = roles.get(chunk.get('role', '?'), 0) + 1
    print('chunks:', len(corpus.chunks), '| roles:', roles)
    print('kriteria S1:', [c.criterion_id for c in corpus.screening1])
    print('pertanyaan S2:', len(corpus.screening2))
else:
    print('dataset tidak ditemukan -> dummy')
    tor = EvidenceItem(
        evidence_id='TOR1', chunk_id='tor-c-001', document_id='TOR-001',
        document_version_id='TOR-001-v1', rank=1, score=0.91,
        text='Program mendukung Prioritas Nasional Infrastruktur Digital. Risiko keterlambatan dimitigasi melalui pemantauan mingguan.',
        source_file='TOR.pdf', page_numbers=[3], headings=['Latar Belakang'],
        role='TOR', authority='object', applicability='confirmed',
    )
    reference = EvidenceItem(
        evidence_id='REF1', chunk_id='ref-c-001', document_id='REF-001',
        document_version_id='REF-001-v1', rank=1, score=0.89,
        text='Prioritas Nasional mencakup penguatan Infrastruktur Digital.',
        source_file='acuan.pdf', page_numbers=[12], headings=['Prioritas Nasional'],
        role='REFERENCE', authority='final', applicability='confirmed',
    )
    screening1 = [
        CriterionSpec('II.A.1', 'Apakah RO selaras dengan prioritas atau direktif?', 'TOR menunjukkan keterkaitan eksplisit.', ['TOR', 'REFERENCE']),
        CriterionSpec('II.C.1', 'Apakah indikator dan target terukur?', 'Indikator dan target dinyatakan jelas.', ['TOR']),
        CriterionSpec('II.C.2', 'Apakah TOR menjelaskan risiko dan mitigasi?', 'Risiko dan strategi mitigasi tersedia.', ['TOR']),
        CriterionSpec('IV.A.1', 'Apakah kebutuhan anggaran konsisten dengan TOR?', 'Komponen RAB diturunkan dari tahapan TOR.', ['TOR', 'RAB']),
        CriterionSpec('IV.B.1', 'Apakah biaya sesuai standar?', 'Biaya mematuhi hasil rule SBM.', ['TOR']),
        CriterionSpec('IV.C.1', 'Apakah akun belanja tepat?', 'Akun mematuhi hasil rule BAS.', ['TOR']),
    ]
    screening2 = [
        CriterionSpec('C01-Q2', 'Apakah RO merupakan Prioritas Nasional atau penjabarannya?', 'Ada dukungan eksplisit pada prioritas nasional.', ['TOR']),
        CriterionSpec('C02-Q2', 'Apakah RO merupakan belanja operasional rutin?', 'RO menjaga operasional wajib kantor.', ['TOR']),
        CriterionSpec('C03-Q2', 'Apakah RO menyediakan layanan publik wajib?', 'RO menyediakan layanan publik berkelanjutan.', ['TOR']),
    ]
    retrieval = StubRetrievalAdapter([tor], [reference])
    database_s1 = StubDatabaseAdapter(checklist=screening1)
    database_s2 = StubDatabaseAdapter(checklist=screening2)
"""

MD_MODEL = """## 3. Model

`RUN_QWEN=False` memakai `DummyModel` deterministik: alur bisa diuji tanpa GPU.

`RUN_QWEN=True` memuat `Qwen/Qwen2.5-3B-Instruct` 4-bit. Token dibaca dari
Kaggle Secret `HF_TOKEN`, lalu environment, tanpa pernah ditulis ke output.
"""

CODE_MODEL = r"""import re

HF_TOKEN = None
if RUN_QWEN:
    import os
    from kaggle_secrets import UserSecretsClient
    try:
        HF_TOKEN = UserSecretsClient().get_secret('HF_TOKEN')
    except Exception:
        HF_TOKEN = None
    HF_TOKEN = HF_TOKEN or os.environ.get('HF_TOKEN')
    if not HF_TOKEN:
        raise RuntimeError('HF_TOKEN tidak ditemukan. Tambahkan Kaggle Secret bernama HF_TOKEN.')
    from huggingface_hub import login
    login(token=HF_TOKEN, add_to_git_credential=False)
    print('HF auth: ok')

class DummyModel:
    # Deterministic stand-in: quotes the first 25 words of retrieved evidence.
    loaded = True
    BLOCK = re.compile(r'\[([^\]]+)\] role=(\w+).*?\n(.{40,})', re.S)

    def _blocks(self, user):
        out = []
        for eid, role, text in self.BLOCK.findall(user):
            out.append((eid, role, ' '.join(text.split()[:25])))
        return out

    def generate(self, system, user, prefill='{'):
        blocks = self._blocks(user)
        query = re.search(r'QUERY (C\d+-Q\d+)', user)
        if query:
            qid = query.group(1)
            status = 'MATCH' if qid == 'C01-Q2' and blocks else 'NO_MATCH'
            cites = [{'evidence_id': blocks[0][0], 'quote': blocks[0][2]}] if status == 'MATCH' else []
            return json.dumps({'query_id': qid, 'criterion_id': qid, 'status': status,
                               'reason': 'Dummy deterministik, bukan keputusan.', 'citations': cites,
                               'confidence': 0.91}), 100
        criterion = re.search(r'CRITERION ([A-Z0-9.]+)', user).group(1)
        channels = re.search(r'REQUIRED OBJECT CHANNELS: (\[.*?\])', user).group(1)
        needed = re.findall(r"'(\w+)'", channels)
        picked = []
        for role in needed:
            hit = next((b for b in blocks if b[1] == role), None)
            if hit:
                picked.append({'evidence_id': hit[0], 'quote': hit[2]})
        status = 'PASS' if needed and len(picked) == len(needed) else 'INSUFFICIENT_EVIDENCE'
        return json.dumps({'case_id': f'REV-DEMO-001-{criterion}', 'criterion_id': criterion,
                           'status': status, 'analysis': 'Dummy deterministik atas evidence nyata.',
                           'reason': 'Dummy, bukan keputusan substantif.', 'recommendation': '',
                           'evidence_ids': [p['evidence_id'] for p in picked], 'quotes': picked,
                           'confidence': 0.91}), 100

if RUN_QWEN:
    from src.model import QwenModel
    model = QwenModel(config)
    print(model.load())
else:
    model = DummyModel()
    print('SKIPPED — dummy mode')
"""

MD_S1 = """## 4. Screening 1

Enam kriteria dalam scope Tim LLM: `II.A.1`, `II.C.1`, `II.C.2`, `IV.A.1`,
`IV.B.1`, `IV.C.1`. Status teknis dipisahkan dari status substantif.
"""

CODE_S1 = """s1_results = run_screening1('REV-DEMO-001', retrieval, database_s1, model, config)
for result in s1_results:
    print(f"{result.criterion_id:8} status={result.status or '-':20} technical={result.technical_status or '-':20} cites={len(result.citations)}")
"""

MD_S2 = """## 5. Screening 2

Kategori dievaluasi berurutan: K1 (`C01–C03`), K2 (`C04–C10`), K3 (`C11`), K4 (`C12`).
Begitu satu kelompok punya `MATCH`, kelompok berikutnya tidak dievaluasi.
`INSUFFICIENT_EVIDENCE` tidak memicu fallback K4.
"""

CODE_S2 = """s2_result = run_screening2('REV-DEMO-001', retrieval, database_s2, model, config)
print(json.dumps(screening2_to_dict(s2_result), ensure_ascii=False, indent=2))
"""

MD_HANDOFF = """## 6. Handoff produksi

Ganti `CorpusRetrievalAdapter` dengan Top-K TOR/reference service dan
`ChecklistDatabaseAdapter` dengan PostgreSQL. Interface ada di `04-llm/src/adapter.py`.

Hasil selalu kandidat: `candidate_only=True`, `human_review_required=True`.
"""

CODE_EXPORT = """OUTPUT_DIR = Path('/kaggle/working/aitf-demo-output') if Path('/kaggle/working').exists() else PROJECT / 'outputs' / 'demo'
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
(OUTPUT_DIR / 'screening1.json').write_text(json.dumps([screening1_to_dict(x) for x in s1_results], ensure_ascii=False, indent=2), encoding='utf-8')
(OUTPUT_DIR / 'screening2.json').write_text(json.dumps(screening2_to_dict(s2_result), ensure_ascii=False, indent=2), encoding='utf-8')
print('Output:', OUTPUT_DIR)
"""

CELLS = [
    ("markdown", MD_TITLE),
    ("markdown", MD_SETUP),
    ("code", CODE_PATHS),
    ("code", CODE_DEPS),
    ("markdown", MD_DATA),
    ("code", CODE_DATA),
    ("markdown", MD_MODEL),
    ("code", CODE_MODEL),
    ("markdown", MD_S1),
    ("code", CODE_S1),
    ("markdown", MD_S2),
    ("code", CODE_S2),
    ("markdown", MD_HANDOFF),
    ("code", CODE_EXPORT),
]


def main() -> None:
    notebook = {
        "cells": [
            {
                "cell_type": kind,
                "id": f"cell-{index:02d}",
                "metadata": {},
                "source": source.splitlines(True),
                **({"execution_count": None, "outputs": []} if kind == "code" else {}),
            }
            for index, (kind, source) in enumerate(CELLS)
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.11"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    OUT.write_text(json.dumps(notebook, ensure_ascii=False, indent=1), encoding="utf-8")
    print(OUT, len(notebook["cells"]), "cells")


if __name__ == "__main__":
    main()
