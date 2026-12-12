"""Dependency-free contracts embedded verbatim in the standalone Kaggle notebook."""
import json
import math
import re
import time
import unicodedata


def chunk_text(text, size=180, overlap=30):
    if not 0 <= overlap < size:
        raise ValueError('Require 0 <= overlap < size')
    words = text.split()
    result, start = [], 0
    while start < len(words):
        end = min(start + size, len(words))
        if end < len(words):
            for j in range(end, start + max(overlap + 1, int(size * .7)), -1):
                if re.search(r'[.!?;:]$', words[j - 1]):
                    end = j
                    break
        result.append(' '.join(words[start:end]))
        if end == len(words):
            break
        start = max(start + 1, end - overlap)
    return result


def evidence_window(text, query, width=1100):
    if width <= 0:
        raise ValueError('width must be positive')
    words = list(re.finditer(r'\S+', text))
    terms = set(re.findall(r'\w+', query.lower()))
    best, start, end = -1, 0, min(width, len(text))
    for i, word in enumerate(words):
        stop = word.start() + width
        j = i
        while j < len(words) and words[j].end() <= stop:
            j += 1
        if j == i:
            continue
        score = sum(bool(set(re.findall(r'\w+', w.group().lower())) & terms) for w in words[i:j])
        if score > best:
            best, start, end = score, word.start(), words[j - 1].end()
    return {'text': text[start:end], 'start': start, 'end': end,
            'truncated': start != 0 or end != len(text)}


def quote_grounded(quote, text):
    def norm(s):
        return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', s)).strip()
    q, t = norm(quote), norm(text)
    return bool(q) and q in t


def parse_json(text):
    t = text.strip()
    if t.startswith('```') and t.endswith('```'):
        t = re.sub(r'^```(?:json)?\s*', '', t, flags=re.I)[:-3].strip()
    def pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                raise ValueError('Duplicate JSON key: ' + k)
            out[k] = v
        return out
    def constant(s):
        raise ValueError('Non-finite JSON constant: ' + s)
    out = json.loads(t, object_pairs_hook=pairs, parse_constant=constant)
    if not isinstance(out, dict):
        raise ValueError('Expected one JSON object')
    return out


def strict_json_instruction(case_id, criterion_id, allowed_ids):
    allowed = ', '.join(allowed_ids)
    return f'''OUTPUT WAJIB tepat satu objek JSON. BUKAN array. Tanpa markdown. Ikuti tipe dan bentuk ini:
{{
  "case_id": "{case_id}",
  "criterion_id": "{criterion_id}",
  "analysis": "analisis berdasarkan evidence",
  "status": "PASS|NOT_PASS|INSUFFICIENT_EVIDENCE",
  "reason": "alasan ringkas",
  "recommendation": "kosong jika PASS; konkret jika NOT_PASS",
  "evidence_ids": ["TOR1", "REF1"],
  "quotes": [{{"evidence_id": "TOR1", "quote": "salinan persis 8-25 kata"}}],
  "confidence": 0.0
}}
confidence harus angka 0.0 sampai 1.0, bukan persen. quotes harus array objek, bukan array string.
ID evidence yang diizinkan hanya: {allowed}. evidence_ids maksimal 4 ID. Jangan membuat ID lain.'''


def complete_prefilled_json(text):
    stripped = text.strip()
    return stripped if stripped.startswith('{') else '{' + stripped


def verify(pkg, res, min_confidence=.6):
    errors, warnings, quote_checks = [], list(pkg.get('coverage_warnings', [])), []
    def finish():
        return {'valid': not errors, 'errors': list(dict.fromkeys(errors)),
                'warnings': list(dict.fromkeys(warnings)), 'quote_checks': quote_checks,
                'quotes_grounded': f"{sum(q['grounded'] for q in quote_checks)}/{len(quote_checks)}",
                'scope': 'schema_and_quote_grounding_only'}
    if not isinstance(res, dict):
        errors.append('INVALID_RESULT_TYPE')
        return finish()
    if res.get('case_id') != pkg['case_id']: errors.append('CASE_ID_MISMATCH')
    if res.get('criterion_id') != pkg['criterion']['id']: errors.append('CRITERION_ID_MISMATCH')
    status = res.get('status')
    if status not in ('PASS', 'NOT_PASS', 'INSUFFICIENT_EVIDENCE'): errors.append('INVALID_STATUS')
    for key in ('analysis', 'reason', 'recommendation'):
        if not isinstance(res.get(key), str): errors.append('INVALID_' + key.upper())
    for key in ('analysis', 'reason'):
        if isinstance(res.get(key), str) and not res[key].strip(): errors.append('MISSING_' + key.upper())
    if status == 'NOT_PASS' and not (isinstance(res.get('recommendation'), str) and res['recommendation'].strip()):
        errors.append('MISSING_RECOMMENDATION')
    confidence = res.get('confidence')
    if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        errors.append('INVALID_CONFIDENCE')
    elif confidence < min_confidence: warnings.append('LOW_CONFIDENCE_UNCALIBRATED')
    ev = {e['evidence_id']: e for e in pkg['evidence']}
    ids = res.get('evidence_ids')
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        errors.append('INVALID_EVIDENCE_IDS'); ids = []
    if not set(ids) <= set(ev): errors.append('UNKNOWN_EVIDENCE_ID')
    if len(ids) != len(set(ids)): errors.append('DUPLICATE_EVIDENCE_ID')
    quotes = res.get('quotes')
    if not isinstance(quotes, list): errors.append('INVALID_QUOTES'); quotes = []
    grounded_roles = set()
    for q in quotes:
        if not isinstance(q, dict) or not isinstance(q.get('evidence_id'), str) or not isinstance(q.get('quote'), str):
            errors.append('INVALID_QUOTE'); continue
        eid, text = q['evidence_id'], q['quote']
        source = ev.get(eid)
        grounded = bool(source and quote_grounded(text, source['text']))
        quote_checks.append({'evidence_id': eid, 'quote': text, 'grounded': grounded})
        if not grounded: errors.append('QUOTE_NOT_IN_EVIDENCE')
        if not text.strip() or len(text.split()) > 40: errors.append('INVALID_QUOTE_LENGTH')
        if eid not in ids: errors.append('QUOTE_NOT_CITED')
        if grounded and eid in ids: grounded_roles.add(source['role'])
    if status in ('PASS', 'NOT_PASS'):
        for role in pkg['criterion'].get('required_roles', ['TOR']):
            if role not in grounded_roles: errors.append('MISSING_GROUNDED_' + role)
        if any(e['role'] == 'REFERENCE' for e in ev.values()) and not any(ev[i]['role'] == 'REFERENCE' for i in ids if i in ev):
            warnings.append('NO_REFERENCE_CITED')
    for i in ids:
        if i not in ev: continue
        if ev[i].get('authority') == 'draft': warnings.append('DRAFT_REFERENCE')
        if ev[i].get('applicability') == 'inapplicable': errors.append('INAPPLICABLE_SOURCE')
        elif ev[i].get('applicability') != 'confirmed': warnings.append('APPLICABILITY_UNCONFIRMED')
    return finish()


def finalize(res, ver):
    status = res.get('status') if isinstance(res, dict) else None
    technical = {'MODEL_ERROR', 'MODEL_LOAD_FAILED', 'SKIPPED_LLM', 'PARSE_FAILED'}
    final = status if status in technical or ver['valid'] else 'VERIFICATION_FAILED'
    return {'model_status': status, 'final_status': final, 'needs_review': True,
            'candidate_only': True, 'decision_accepted': bool(ver['valid'])}


def run_attempts(pkg, generate, retries=1):
    attempts, hint, last = [], None, None
    for attempt in range(retries + 1):
        start = time.perf_counter()
        raw, n_tokens = '', 0
        try:
            raw, n_tokens = generate(pkg, hint)
        except Exception as exc:
            result = {'status': 'MODEL_ERROR', 'reason': f'{type(exc).__name__}: {exc}'}
            ver = {'valid': False, 'errors': ['MODEL_ERROR'], 'warnings': [], 'quote_checks': [], 'quotes_grounded': '0/0'}
        else:
            try:
                result = parse_json(raw)
                ver = verify(pkg, result)
            except ValueError as exc:
                result = {'status': 'PARSE_FAILED', 'reason': str(exc)}
                ver = {'valid': False, 'errors': ['PARSE_FAILED'], 'warnings': [], 'quote_checks': [], 'quotes_grounded': '0/0'}
        attempts.append({'attempt': attempt + 1, 'raw_output': raw, 'result': result,
                         'errors': ver['errors'], 'input_tokens': n_tokens,
                         'latency_ms': round((time.perf_counter() - start) * 1000)})
        last = {'result': result, 'verification': ver, 'raw_output': raw,
                'n_input_tokens': n_tokens, 'attempts': attempts}
        if ver['valid'] or result.get('status') == 'MODEL_ERROR': break
        hint = 'Perbaiki kesalahan: ' + ', '.join(ver['errors']) + '. Salin kutipan dari evidence. Kembalikan satu JSON lengkap.'
    return last


def retrieval_metrics(ranked, truth):
    if not truth: return None
    rank = next((i for i, item in enumerate(ranked, 1) if item in truth), None)
    return {'recall': len(set(ranked) & set(truth)) / len(truth), 'mrr': 1 / rank if rank else 0.0}


def source_eligible(source, types, object_ids):
    return (source['document_type'] in types
            and source.get('applicability') != 'inapplicable'
            and (source['document_type'] not in ('TOR', 'RAB') or source['document_id'] in object_ids))
