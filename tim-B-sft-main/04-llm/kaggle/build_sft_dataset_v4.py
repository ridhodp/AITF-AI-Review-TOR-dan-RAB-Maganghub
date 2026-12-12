#!/usr/bin/env python3
"""Unified SFT dataset builder for S1 + S2 from multi-teacher labels (Gemini 3.8 + Gemini 2.5).

Outputs:
  - train.jsonl
  - val.jsonl
In ChatML format (system, user, assistant) with strict base document leakage prevention.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import random
from collections import Counter
from pathlib import Path

ROOT = Path('/Users/rpurusa/Downloads/aitf/04-llm')
TEACHER_ORDER = ['ag/gemini-3.8-flash', 'ag/gemini-2.5-flash']


def base_of(rid: str) -> str:
    return rid.split('.', 2)[2] if rid.startswith('SYN') else rid


def load_teacher_outputs(labels_dirs: list[Path]) -> dict:
    teach: dict = {}
    for ldir in labels_dirs:
        for p in sorted(ldir.glob('labels_*.json')):
            d = json.loads(p.read_text(encoding='utf-8'))
            lbl = d.get('labeler') or p.stem
            for x in d.get('items', []):
                if x.get('output'):
                    teach.setdefault((x['review_id'], x['item']), {})[lbl] = x['output']
    return teach


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--s1-labels', default=str(ROOT / 'outputs/gt-v1'))
    ap.add_argument('--s2-labels', default=str(ROOT / 'outputs/gt-s2'))
    ap.add_argument('--out', default=str(ROOT / 'data/sft-train-v4'))
    ap.add_argument('--val', type=float, default=0.2)
    ap.add_argument('--allow-single', action='store_true', default=True)
    args = ap.parse_args()

    # Discover all bundles
    bundles = sorted(glob.glob(str(ROOT / 'data/bundles/sft-*.zip')))
    os.environ['AITF_SFT'] = ','.join(bundles)
    os.environ['AITF_MODEL'] = 'dummy'

    # Load notebook functions
    os.chdir(ROOT / 'notebooks')
    nb = json.loads(Path('aitf_llm_screening.ipynb').read_text(encoding='utf-8'))
    G: dict = {}
    for idx in (2, 4, 6, 8, 10, 12):
        exec(''.join(nb['cells'][idx]['source']), G)

    teach = load_teacher_outputs([Path(args.s1_labels), Path(args.s2_labels)])
    syn_file = ROOT / 'data/synthetic_labels.json'
    syn = {(x['review_id'], x['item']): x['label_harapan']
           for x in json.loads(syn_file.read_text(encoding='utf-8'))['items']} if syn_file.exists() else {}

    rows, why = [], Counter()
    for rid in G['BUNDLES']:
        G['use'](rid)
        G['REVIEW_ID'] = rid
        crits = [(c, 'S1') for c in G['S1_SPECS']] + [(c, 'S2') for c in G['S2_ALL'] if c['category'] < 4]
        for crit, scr in crits:
            k = (rid, crit['id'])
            outs = teach.get(k, {})
            if not outs:
                why['belum dijawab guru'] += 1
                continue

            models_by_status = {}
            for m, o in outs.items():
                models_by_status.setdefault(o['status'], []).append(m)

            statuses = set(models_by_status.keys())
            want = syn.get(k)
            if want:
                if want not in statuses:
                    why['guru salah vs label sintetis'] += 1
                    continue
                status, source = want, 'sintetis'
            elif len(statuses) == 1 and len(outs) >= 2:
                status, source = list(statuses)[0], 'konsensus'
            elif len(statuses) == 1 and args.allow_single:
                status, source = list(statuses)[0], 'satu_guru'
            else:
                # Disagreement: pick majority or highest priority teacher if available
                # If 3.8 is available and passes verifier, allow priority fallback
                pref = next((m for m in TEACHER_ORDER if m in outs), None)
                if pref and args.allow_single:
                    status, source = outs[pref]['status'], 'mayoritas_atau_preferensi'
                else:
                    why['guru tidak sepakat / cuma 1'] += 1
                    continue

            teacher = next((m for m in TEACHER_ORDER if m in outs and outs[m]['status'] == status), None)
            if not teacher:
                teacher = next((m for m in outs if outs[m]['status'] == status), list(outs.keys())[0])
            target = outs[teacher]

            pkg = G['build_package'](crit, scr)
            errs = G['verify'](pkg, target)
            if errs:
                # Try fallback teacher
                alt_teacher = next((m for m in outs if m != teacher and not G['verify'](pkg, outs[m])), None)
                if alt_teacher:
                    target = outs[alt_teacher]
                    teacher = alt_teacher
                    status = target['status']
                else:
                    why['jawaban guru gagal verifier'] += 1
                    continue

            system, user = G['build_prompt'](pkg)
            rows.append({
                'id': f'{rid}|{crit["id"]}',
                'base': base_of(rid),
                'screening': scr,
                'item': crit['id'],
                'status': status,
                'label_source': source,
                'teacher': teacher,
                'messages': [
                    {'role': 'system', 'content': system},
                    {'role': 'user', 'content': user},
                    {'role': 'assistant', 'content': json.dumps(target, ensure_ascii=False)},
                ],
            })

    # Group split by base document
    bases = sorted({r['base'] for r in rows}, key=lambda b: hashlib.md5(b.encode()).hexdigest())
    random.Random(42)
    val_bases = set(bases[:max(1, round(len(bases) * args.val))])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, part in (('train', [r for r in rows if r['base'] not in val_bases]),
                       ('val', [r for r in rows if r['base'] in val_bases])):
        with (out / f'{name}.jsonl').open('w', encoding='utf-8') as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        print(f"{name}: {len(part)} rows | screening: {dict(Counter(r['screening'] for r in part))} | status: {dict(Counter(r['status'] for r in part))} | source: {dict(Counter(r['label_source'] for r in part))}")
    print('Dibuang:', dict(why))


if __name__ == '__main__':
    main()
