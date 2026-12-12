#!/usr/bin/env python3
"""Konsolidasi Ground Truth S1 & S2 dari teacher panels (Gemini 3.8 & 2.5) + synthetic defect gold."""
from __future__ import annotations

import argparse
import glob
import json
from collections import Counter
from pathlib import Path

ROOT = Path('/Users/rpurusa/Downloads/aitf/04-llm')
SYN_PATH = ROOT / 'data' / 'synthetic_labels.json'


def consolidate_dir(gt_dir: Path, screening: str, syn_map: dict) -> list[dict]:
    panel: dict = {}
    files = glob.glob(str(gt_dir / 'labels_*.json'))
    for f in sorted(files):
        d = json.load(open(f, encoding='utf-8'))
        lbl = d.get('labeler', Path(f).stem)
        for it in d.get('items', []):
            if not it.get('output'):
                continue
            k = (it['review_id'], it['item'])
            panel.setdefault(k, []).append((lbl, it['status'], it['output'], it.get('confidence', 0.8)))

    records = []
    # If S1, union with synthetic defects. For S2, only evaluate S2 items.
    relevant_syn = {k: v for k, v in syn_map.items() if (screening == 'S1' and not k[1].startswith('KAT-')) or (screening == 'S2' and k[1].startswith('KAT-'))}
    all_keys = set(relevant_syn.keys()) | set(panel.keys())

    for k in sorted(all_keys):
        rid, item = k
        s_info = relevant_syn.get(k)
        p_votes = panel.get(k, [])

        if s_info:
            final_status = s_info['label_harapan']
            source = 'SYNTHETIC_DEFECT_GOLD'
            best_output = None
            for lbl, st, out, conf in p_votes:
                if st == final_status:
                    best_output = out
                    break
            if not best_output and p_votes:
                # Prefer 3.8 then 2.5
                best_output = next((out for lbl, st, out, _ in p_votes if '3.8' in lbl), p_votes[0][2])
        else:
            c = Counter(st for _, st, _, _ in p_votes)
            if not c:
                continue
            source = 'TEACHER_CONSENSUS_SILVER' if len(c) == 1 and len(p_votes) >= 2 else 'TEACHER_SINGLE' if len(p_votes) == 1 else 'TEACHER_MAJORITY'
            final_status = c.most_common(1)[0][0]
            # Prefer 3.8 output if matching status
            matching = [out for lbl, st, out, _ in p_votes if st == final_status and '3.8' in lbl]
            if not matching:
                matching = [out for lbl, st, out, _ in p_votes if st == final_status]
            best_output = matching[0] if matching else p_votes[0][2]

        records.append({
            'review_id': rid,
            'item': item,
            'screening': screening,
            'final_status': final_status,
            'source': source,
            'defect_info': s_info,
            'teacher_votes': [{'model': lbl, 'status': st} for lbl, st, _, _ in p_votes],
            'canonical_output': best_output,
        })
    return records


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--s1-dir', default=str(ROOT / 'outputs/gt-v1'))
    ap.add_argument('--s2-dir', default=str(ROOT / 'outputs/gt-s2'))
    ap.add_argument('--out', default=str(ROOT / 'outputs/consolidated_gt.json'))
    args = ap.parse_args()

    syn = json.load(open(SYN_PATH, encoding='utf-8'))['items'] if SYN_PATH.exists() else []
    syn_map = {(x['review_id'], x['item']): x for x in syn}

    s1_records = consolidate_dir(Path(args.s1_dir), 'S1', syn_map)
    s2_records = consolidate_dir(Path(args.s2_dir), 'S2', syn_map)
    all_records = s1_records + s2_records

    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps({
        'total': len(all_records),
        's1_total': len(s1_records),
        's2_total': len(s2_records),
        'items': all_records,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"Consolidated GT total={len(all_records)} (S1={len(s1_records)}, S2={len(s2_records)}) -> {out_p}")


if __name__ == '__main__':
    main()
