#!/usr/bin/env python3
"""Gabungkan hasil panel GT S1 + synthetic_labels.json menjadi ground_truth_s1.json dan build dataset SFT v3."""
import json, glob
from pathlib import Path
from collections import Counter

ROOT = Path('/Users/rpurusa/Downloads/aitf/04-llm')
OUT_GT = ROOT / 'outputs' / 'gt-v1'
SYN_PATH = ROOT / 'data' / 'synthetic_labels.json'

syn = json.load(open(SYN_PATH))['items'] if SYN_PATH.exists() else []
syn_map = {(x['review_id'], x['item']): x for x in syn}

panel = {}
files = glob.glob(str(OUT_GT / 'labels_*.json'))
for f in files:
    d = json.load(open(f))
    lbl = d['labeler']
    for it in d.get('items', []):
        if not it.get('output'): continue
        k = (it['review_id'], it['item'])
        panel.setdefault(k, []).append((lbl, it['status'], it['output'], it.get('confidence', 0.8)))

records = []
all_keys = set(syn_map.keys()) | set(panel.keys())

for k in sorted(all_keys):
    rid, item = k
    s_info = syn_map.get(k)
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
            best_output = p_votes[0][2]
    else:
        source = 'TEACHER_CONSENSUS_SILVER'
        c = Counter(st for _, st, _, _ in p_votes)
        if not c:
            continue
        final_status = c.most_common(1)[0][0]
        matching = [out for lbl, st, out, conf in p_votes if st == final_status]
        best_output = matching[0] if matching else p_votes[0][2]

    records.append({
        'review_id': rid,
        'item': item,
        'final_status': final_status,
        'source': source,
        'defect_info': s_info,
        'teacher_votes': [{'model': lbl, 'status': st} for lbl, st, _, _ in p_votes],
        'canonical_output': best_output
    })

out_file = OUT_GT / 'consolidated_gt_s1.json'
out_file.write_text(json.dumps({'total': len(records), 'items': records}, ensure_ascii=False, indent=2))
print(f"Consolidated GT S1: {len(records)} items written to {out_file}")
