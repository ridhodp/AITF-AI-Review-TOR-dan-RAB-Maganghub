#!/usr/bin/env python3
"""Label guru untuk dataset SFT Screening 1, dua kelas (PASS / NOT_PASS).

Prompt dan verifier diambil apa adanya dari notebook `aitf_llm_screening.ipynb`
(cell 2,4,6,8,10,12) supaya dataset identik dengan pipeline produksi. Bedanya
hanya dua:
  1. status S1 dipersempit ke PASS|NOT_PASS (INSUFFICIENT_EVIDENCE dibuang);
  2. model guru adalah model jarak jauh lewat 9Router (BTD / CC / Antigravity),
     bukan Qwen lokal.

Sumber label, urutan prioritas:
  1. bundle sintetis -> label_harapan dari data/synthetic_labels.json (wajib cocok);
  2. konsensus -> semua guru yang menjawab valid sepakat satu status.

Jalankan:
    python3 kaggle/label_s1_binary.py --dry 5            # uji 5 item
    python3 kaggle/label_s1_binary.py --workers 6        # semua item
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import contextlib
import hashlib
import io
import json
import os
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATEWAY = os.environ.get('AITF_GATEWAY', 'http://127.0.0.1:20128/v1')
TEACHERS = ['ugm/btd/claude-opus-5-5', 'cc/claude-sonnet-5-5', 'ag/gemini-3.8-flash']

BINARY_SYSTEM = (
    'Anda asisten reviu TOR/RAB pemerintah. Nilai satu kriteria berdasarkan evidence yang disediakan.\n'
    '- PASS: evidence objek memenuhi rubrik.\n'
    '- NOT_PASS: evidence objek tidak memenuhi rubrik. Berikan rekomendasi konkret.\n'
    'Referensi draft atau applicability unknown bukan aturan final.\n'
    'Kutip persis dari evidence: salin satu potongan kalimat 8-25 kata apa adanya, tanpa mengubah, '
    'menyingkat, atau menggabungkan kalimat. Seluruh isi JSON wajib Bahasa Indonesia.\n'
    'analysis dan reason masing-masing maksimal 2 kalimat.\n'
    'confidence adalah keyakinan model 0.0-1.0, bukan probabilitas terkalibrasi.'
)


# ── 9Router ────────────────────────────────────────────────────────────────
def gateway_key() -> str:
    if os.environ.get('NINEROUTER_KEY'):
        return os.environ['NINEROUTER_KEY']
    for line in (Path.home() / '.hermes/.env').read_text().splitlines():
        m = re.match(r'\s*NINEROUTER_KEY\s*=\s*"?([^"\s]+)"?', line)
        if m:
            return m.group(1)
    raise SystemExit('NINEROUTER_KEY tidak ditemukan')


class RemoteModel:
    def __init__(self, name: str, key: str, timeout: int = 300):
        self.name, self.key, self.timeout = name, key, timeout

    def generate(self, system: str, user: str, pkg=None):
        body = json.dumps({'model': self.name, 'temperature': 0,
                           'messages': [{'role': 'system', 'content': system},
                                        {'role': 'user', 'content': user}]}).encode()
        req = urllib.request.Request(GATEWAY + '/chat/completions', data=body, headers={
            'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.key})
        last = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    data = json.load(r)
                text = (data['choices'][0]['message'].get('content') or '').strip()
                if not text:
                    raise ValueError('konten kosong')
                usage = data.get('usage') or {}
                return text, int(usage.get('prompt_tokens') or len(user) // 4)
            except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
                last = exc
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f'{type(last).__name__}: {last}')


# ── notebook ───────────────────────────────────────────────────────────────
def load_notebook():
    os.environ['AITF_MODEL'] = 'dummy'
    os.environ['AITF_SFT'] = ','.join(str(p) for p in sorted((ROOT / 'data/bundles').glob('sft-*.zip')))
    os.chdir(ROOT / 'notebooks')
    nb = json.loads((ROOT / 'notebooks/aitf_llm_screening.ipynb').read_text())
    G: dict = {}
    with contextlib.redirect_stdout(io.StringIO()):
        for idx in (2, 4, 6, 8, 10, 12):
            exec(''.join(nb['cells'][idx]['source']), G)
    G['STATUSES']['S1'] = ['PASS', 'NOT_PASS']
    G['SYSTEM']['S1'] = BINARY_SYSTEM
    return G


def candidates(G) -> list[dict]:
    syn = {(x['review_id'], x['item']): x for x in
           json.loads((ROOT / 'data/synthetic_labels.json').read_text())['items']}
    out = []
    for rid in G['BUNDLES']:
        G['use'](rid)
        for crit in G['S1_SPECS']:
            out.append({'review_id': rid, 'criterion': crit, 'synthetic': syn.get((rid, crit['id']))})
    return out


def label_one(G, model, cand, lock):
    """Bangun prompt di bawah lock (notebook memakai state global), panggil model di luar lock."""
    with lock:  # use()/build_package() menulis global B, REVIEW_ID, S1_SPECS
        G['use'](cand['review_id'])
        pkg = G['build_package'](cand['criterion'], 'S1')
        system, user = G['build_prompt'](pkg)
        parse_json, trim_quotes, verify = G['parse_json'], G['trim_quotes'], G['verify']
        max_retries, max_cites = G['MAX_RETRIES'], G['MAX_CITATIONS']

    hint, errors, res = None, ['MODEL_ERROR'], None
    for attempt in range(max_retries + 1):
        prompt = user + (f'\n\nVALIDATOR FEEDBACK: {hint}' if hint else '')
        try:
            raw, _ = model.generate(system, prompt, pkg)
        except Exception as exc:
            return {'review_id': cand['review_id'], 'item': cand['criterion']['id'], 'teacher': model.name,
                    'status': None, 'technical_status': 'MODEL_ERROR', 'errors': [f'{type(exc).__name__}: {exc}'[:300]],
                    'confidence': None, 'output': None, 'attempts': attempt + 1}
        try:
            res = trim_quotes(parse_json(raw))
            errors = verify(pkg, res)
        except (ValueError, TypeError) as exc:
            res, errors = None, [f'PARSE_FAILED: {exc}'[:200]]
        if not errors:
            break
        hint = ('Perbaiki kesalahan: ' + ', '.join(errors)
                + '. Salin kutipan persis dari evidence. Kembalikan satu JSON lengkap.')
    technical = '' if not errors else ('PARSE_FAILED' if errors[0].startswith('PARSE_FAILED') else 'VERIFICATION_FAILED')
    return {'review_id': cand['review_id'], 'item': cand['criterion']['id'], 'teacher': model.name,
            'status': (res or {}).get('status') if not errors else None, 'technical_status': technical,
            'errors': [] if not errors else errors, 'confidence': (res or {}).get('confidence'),
            'output': res if not errors else None, 'attempts': attempt + 1}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(ROOT / 'data/sft-s1-binary'))
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--dry', type=int, default=0, help='batasi jumlah item untuk uji cepat')
    ap.add_argument('--teachers', default=','.join(TEACHERS))
    ap.add_argument('--target', type=int, default=100)
    ap.add_argument('--val', type=float, default=0.2)
    args = ap.parse_args()

    key = gateway_key()
    teachers = [t for t in args.teachers.split(',') if t]
    G = load_notebook()
    cands = candidates(G)
    if args.dry:
        cands = cands[:args.dry]
    print(f'{len(cands)} item x {len(teachers)} guru = {len(cands) * len(teachers)} panggilan', flush=True)

    rows, t0 = [], time.perf_counter()
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(label_one, G, key, c, t): (c, t) for c in cands for t in teachers}
        for i, f in enumerate(cf.as_completed(futs), 1):
            c, t = futs[f]
            try:
                r = f.result()
            except Exception as exc:  # satu guru gagal tidak boleh mematikan run
                r = {'review_id': c['review_id'], 'item': c['criterion']['id'], 'teacher': t,
                     'status': None, 'technical_status': 'CALL_FAILED', 'errors': [str(exc)[:300]], 'output': None}
            rows.append(r)
            if i % 10 == 0 or i == len(futs):
                print(f'  {i}/{len(futs)} {time.perf_counter() - t0:.0f}s', flush=True)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'teacher_labels.json').write_text(json.dumps({'teachers': teachers, 'items': rows}, ensure_ascii=False, indent=1))
    ok = sum(1 for r in rows if r['status'])
    print(f'selesai {time.perf_counter() - t0:.0f}s | jawaban valid {ok}/{len(rows)} '
          f'| gagal {len(rows) - ok} | status {dict(Counter(r["status"] for r in rows))}')
    print('hasil mentah:', out / 'teacher_labels.json')


if __name__ == '__main__':
    main()
