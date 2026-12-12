#!/usr/bin/env python3
"""Dataset SFT (distilasi) untuk Qwen: train_x = prompt notebook, train_y = JSON jawaban guru yang lolos verifier.

Sumber label, urutan prioritas:
  1. synthetic_labels.json  (cacat disuntikkan; status guru harus sama dengan label harapan)
  2. konsensus guru         (semua keluarga yang menjawab sepakat)
  3. satu guru saja         (hanya bila --allow-single)
Item yang guru-gurunya tidak sepakat dibuang.

Split per dokumen basis (asli + turunan sintetisnya selalu satu split) supaya tidak bocor.

    AITF_SFT=... python build_sft_dataset.py --labels ../outputs/silver-gt-v2 --out ../data/sft-train
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = {'ugm/cx/gpt-6-sol': 'openai', 'ugm/cx/gpt-6-luna': 'openai', 'ugm/cx/gpt-5.6-luna': 'openai',
          'ag/gemini-3.8-flash': 'google'}
TEACHER_ORDER = ['ugm/cx/gpt-6-sol', 'ag/gemini-3.8-flash', 'ugm/cx/gpt-6-luna', 'ugm/cx/gpt-5.6-luna']


def base_of(rid: str) -> str:
    return rid.split('.', 2)[2] if rid.startswith('SYN') else rid


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--labels', default=str(ROOT / 'outputs/silver-gt-v2'))
    ap.add_argument('--out', default=str(ROOT / 'data/sft-train'))
    ap.add_argument('--val', type=float, default=0.2)
    ap.add_argument('--allow-single', action='store_true')
    args = ap.parse_args()

    os.environ['AITF_MODEL'] = 'dummy'
    os.chdir(ROOT / 'notebooks')
    nb = json.load(open('aitf_llm_screening.ipynb'))
    G: dict = {}
    for idx in (2, 4, 6, 8, 10, 12):
        exec(''.join(nb['cells'][idx]['source']), G)

    teach: dict = {}
    for p in Path(args.labels).glob('labels_*.json'):
        d = json.loads(p.read_text())
        for x in d['items']:
            if x.get('output'):
                teach.setdefault((x['review_id'], x['item']), {})[d['labeler']] = x['output']
    syn = {(x['review_id'], x['item']): x['label_harapan']
           for x in json.loads((ROOT / 'data/synthetic_labels.json').read_text())['items']}

    rows, why = [], Counter()
    for rid in G['BUNDLES']:
        G['use'](rid)
        G['REVIEW_ID'] = rid
        crits = [(c, 'S1') for c in G['S1_SPECS']] + [(c, 'S2') for c in G['S2_ALL'] if c['category'] < 4]
        for crit, scr in crits:
            outs = teach.get((rid, crit['id']), {})
            if not outs:
                why['belum dijawab guru'] += 1
                continue
            fam = {}
            for m, o in outs.items():
                fam.setdefault(FAMILY.get(m, m), set()).add(o['status'])
            statuses = {s for v in fam.values() for s in v}
            want = syn.get((rid, crit['id']))
            if want:
                if want not in statuses:
                    why['guru salah vs label sintetis'] += 1
                    continue
                status, source = want, 'sintetis'
            elif len(statuses) == 1 and len(fam) >= 2:
                status, source = statuses.pop(), 'konsensus'
            elif len(statuses) == 1 and args.allow_single:
                status, source = statuses.pop(), 'satu_guru'
            else:
                why['guru tidak sepakat / cuma 1'] += 1
                continue
            teacher = next(m for m in TEACHER_ORDER + list(outs) if m in outs and outs[m]['status'] == status)
            target = outs[teacher]
            pkg = G['build_package'](crit, scr)
            if G['verify'](pkg, target):
                why['jawaban guru gagal verifier'] += 1
                continue
            system, user = G['build_prompt'](pkg)
            rows.append({'id': f'{rid}|{crit["id"]}', 'base': base_of(rid), 'screening': scr, 'item': crit['id'],
                         'status': status, 'label_source': source, 'teacher': teacher,
                         'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user},
                                      {'role': 'assistant', 'content': json.dumps(target, ensure_ascii=False)}]})

    bases = sorted({r['base'] for r in rows}, key=lambda b: hashlib.md5(b.encode()).hexdigest())
    random.Random(0)
    val_bases = set(bases[:max(1, round(len(bases) * args.val))])
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, part in (('train', [r for r in rows if r['base'] not in val_bases]),
                       ('val', [r for r in rows if r['base'] in val_bases])):
        with (out / f'{name}.jsonl').open('w', encoding='utf-8') as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        print(name, len(part), dict(Counter(r['screening'] for r in part)), dict(Counter(r['status'] for r in part)),
              dict(Counter(r['label_source'] for r in part)))
    print('dibuang:', dict(why))


if __name__ == '__main__':
    main()
