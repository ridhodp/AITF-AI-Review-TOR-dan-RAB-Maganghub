#!/usr/bin/env python3
"""Ground truth S1 (silver+): panel LLM menilai paket yang SAMA dengan Qwen (prompt notebook, TOR/RAB utuh).

    AITF_SFT=... python gt_panel.py <model> [--workers 6]

Hasil per model: outputs/gt-v1/labels_<model>.json (bisa dilanjutkan). GT tidak pernah masuk prompt.
"""
import argparse, json, os, re, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs' / os.environ.get('GT_OUT', 'gt-v1')
OUT.mkdir(parents=True, exist_ok=True)
URL = 'http://localhost:20128/v1/chat/completions'
_s = open(os.path.expanduser('~/.config/opencode/opencode.json')).read()
_i = _s.find('127.0.0.1:20128')
KEY = re.search(r'"apiKey"\s*:\s*"([^"]+)"', _s[max(0, _i - 800):_i + 800]).group(1)


def load_notebook():
    os.environ['AITF_MODEL'] = 'dummy'
    cwd = os.getcwd()
    os.chdir(ROOT / 'notebooks')
    nb = json.load(open('aitf_llm_screening.ipynb'))
    G = {}
    for idx in (2, 4, 6, 8, 10, 12):
        exec(''.join(nb['cells'][idx]['source']), G)
    os.chdir(cwd)
    return G


def items(G, screening='S1'):
    out = []
    for rid in G['BUNDLES']:
        G['use'](rid)
        G['REVIEW_ID'] = rid
        specs = G['S1_SPECS'] if screening == 'S1' else [c for c in G['S2_ALL'] if c['category'] < 4]
        for crit in specs:
            pkg = G['build_package'](crit, screening)
            out.append((rid, crit['id'], pkg, G['build_prompt'](pkg)))
    return out


def call(model, system, user, max_tokens=2048):
    body = json.dumps({'model': model, 'stream': False, 'temperature': 0, 'max_tokens': max_tokens,
                       'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}).encode()
    req = urllib.request.Request(URL, body, {'Authorization': f'Bearer {KEY}', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=300) as r:
        raw = r.read().decode()
    if raw.startswith('data:'):  # beberapa route tetap SSE
        txt = ''
        for line in raw.splitlines():
            if line.startswith('data:') and '[DONE]' not in line:
                try:
                    d = json.loads(line[5:])
                    txt += (d['choices'][0].get('delta') or {}).get('content') or ''
                except Exception:
                    pass
        return txt
    return json.loads(raw)['choices'][0]['message']['content']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('model')
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--screening', default='S1')
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    G = load_notebook()
    its = items(G, a.screening)
    if a.limit:
        its = its[:a.limit]
    path = OUT / f"labels_{a.model.replace('/', '__')}.json"
    done = json.loads(path.read_text()) if path.exists() else {'labeler': a.model, 'items': []}
    have = {(x['review_id'], x['item']) for x in done['items'] if x.get('output') or x.get('technical_status') == 'VERIFICATION_FAILED'}
    todo = [t for t in its if (t[0], t[1]) not in have]
    print(a.model, 'todo', len(todo), 'of', len(its), flush=True)
    lock = threading.Lock()

    def work(t):
        rid, item, pkg, (system, user) = t
        t0, res, errs, att = time.time(), None, ['NO_CALL'], 0
        for att in (1, 2, 3):
            try:
                txt = call(a.model, system, user if att == 1 else
                           user + '\n\nJawaban sebelumnya ditolak verifier: ' + ', '.join(errs) +
                           '. Ulangi. Kutipan WAJIB disalin persis dari EVIDENCE.')
                res = G['parse_json'](txt)
                if res is None:
                    errs = ['PARSE_FAILED']
                    continue
                res = G['trim_quotes'](res) if 'trim_quotes' in G else res
                errs = G['verify'](pkg, res)
                if not errs:
                    break
            except Exception as e:
                errs = [f'CALL_ERROR {str(e)[:120]}']
                time.sleep(5 * att)
        ok = not errs
        rec = {'review_id': rid, 'item': item, 'screening': a.screening, 'status': res.get('status') if ok else '',
               'output': res if ok else None, 'raw_status': (res or {}).get('status') if isinstance(res, dict) else None,
               'technical_status': '' if ok else 'VERIFICATION_FAILED', 'verifier_errors': errs,
               'attempts': att, 'latency_s': round(time.time() - t0, 1)}
        with lock:
            done['items'] = [x for x in done['items'] if (x['review_id'], x['item']) != (rid, item)] + [rec]
            path.write_text(json.dumps(done, ensure_ascii=False, indent=1))
            print(f"{a.model:24} {rid[-30:]:30} {item:11} {rec['status'] or 'FAIL ' + str(errs)[:60]} {rec['latency_s']}s", flush=True)

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(work, todo))
    n = sum(1 for x in done['items'] if x.get('output'))
    print('selesai', a.model, n, '/', len(its), flush=True)


if __name__ == '__main__':
    main()
