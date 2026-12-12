import copy
import ast
from pathlib import Path
import unittest

from notebook_v2.core import (
    chunk_text, evidence_window, quote_grounded, verify, finalize,
    parse_json, run_attempts, retrieval_metrics, source_eligible,
    strict_json_instruction, complete_prefilled_json,
)


class V2Contracts(unittest.TestCase):
    def setUp(self):
        self.pkg = {
            'case_id': 'PILOT-II.C.2',
            'criterion': {'id': 'II.C.2', 'required_roles': ['TOR']},
            'coverage_warnings': [],
            'evidence': [
                {'evidence_id': 'TOR1', 'role': 'TOR', 'text': 'Risiko keterlambatan ditangani melalui pemeriksaan berkala. Anggaran Rp 1.000.', 'authority': 'object', 'applicability': 'confirmed'},
                {'evidence_id': 'REF1', 'role': 'REFERENCE', 'text': 'Manajemen risiko harus memuat strategi mitigasi.', 'authority': 'final', 'applicability': 'confirmed'},
            ],
        }
        self.res = {
            'case_id': 'PILOT-II.C.2', 'criterion_id': 'II.C.2', 'status': 'PASS',
            'analysis': 'Risiko keterlambatan mempunyai mitigasi pemeriksaan berkala.',
            'reason': 'Risiko dan mitigasi disebutkan.', 'recommendation': '',
            'evidence_ids': ['TOR1', 'REF1'],
            'quotes': [{'evidence_id': 'TOR1', 'quote': 'Risiko keterlambatan ditangani melalui pemeriksaan berkala.'}],
            'confidence': 0.8,
        }

    def test_valid_candidate_still_needs_human_review(self):
        v = verify(self.pkg, self.res)
        self.assertTrue(v['valid'], v)
        self.assertEqual(finalize(self.res, v)['final_status'], 'PASS')
        self.assertTrue(finalize(self.res, v)['needs_review'])

    def test_quote_order_and_numeric_punctuation_preserved(self):
        self.assertTrue(quote_grounded('Risiko\n keterlambatan', self.pkg['evidence'][0]['text']))
        self.assertFalse(quote_grounded('berkala pemeriksaan melalui ditangani keterlambatan Risiko', self.pkg['evidence'][0]['text']))
        self.assertFalse(quote_grounded('Rp 1,000', self.pkg['evidence'][0]['text']))
        self.assertFalse(quote_grounded('Risiko keterlambatan tidak ditangani', self.pkg['evidence'][0]['text']))

    def test_partial_fabrication_rejects_whole_candidate(self):
        self.res['quotes'].append({'evidence_id': 'REF1', 'quote': 'Aturan mengizinkan semua kegiatan.'})
        v = verify(self.pkg, self.res)
        self.assertIn('QUOTE_NOT_IN_EVIDENCE', v['errors'])
        self.assertEqual(finalize(self.res, v)['final_status'], 'VERIFICATION_FAILED')

    def test_reference_quote_cannot_replace_object_quote(self):
        self.res['quotes'] = [{'evidence_id': 'REF1', 'quote': 'Manajemen risiko harus memuat strategi mitigasi.'}]
        self.assertIn('MISSING_GROUNDED_TOR', verify(self.pkg, self.res)['errors'])

    def test_both_object_channels_required_for_budget(self):
        self.pkg['criterion']['required_roles'] = ['TOR', 'RAB']
        self.assertIn('MISSING_GROUNDED_RAB', verify(self.pkg, self.res)['errors'])

    def test_schema_does_not_silently_fix_model(self):
        for field, value in [('case_id', 'wrong'), ('criterion_id', 'wrong'), ('confidence', 2), ('confidence', float('nan')), ('confidence', True), ('evidence_ids', 'TOR1'), ('quotes', {'quote': 'bad'}), ('analysis', []), ('status', 'pass')]:
            with self.subTest(field=field, value=value):
                r = copy.deepcopy(self.res); r[field] = value
                self.assertFalse(verify(self.pkg, r)['valid'])
        self.assertFalse(verify(self.pkg, [])['valid'])

    def test_unknown_ids_in_quotes_and_citations(self):
        self.res['quotes'][0]['evidence_id'] = 'TOR999'
        self.assertFalse(verify(self.pkg, self.res)['valid'])

    def test_missing_recommendation_is_error(self):
        self.res['status'] = 'NOT_PASS'
        self.assertIn('MISSING_RECOMMENDATION', verify(self.pkg, self.res)['errors'])

    def test_insufficient_is_not_technical_failure(self):
        self.res.update(status='INSUFFICIENT_EVIDENCE', quotes=[], evidence_ids=[], recommendation='Periksa TOR lengkap.')
        v = verify(self.pkg, self.res)
        self.assertTrue(v['valid'], v)
        self.assertEqual(finalize(self.res, v)['final_status'], 'INSUFFICIENT_EVIDENCE')
        self.assertEqual(finalize({'status': 'MODEL_ERROR'}, {'valid': False})['final_status'], 'MODEL_ERROR')

    def test_draft_and_incomplete_coverage_are_visible(self):
        self.pkg['evidence'][1].update(authority='draft', applicability='unknown')
        self.pkg['coverage_warnings'] = ['REFERENCE_PAGES_CAPPED']
        v = verify(self.pkg, self.res)
        self.assertIn('DRAFT_REFERENCE', v['warnings'])
        self.assertIn('APPLICABILITY_UNCONFIRMED', v['warnings'])
        self.assertIn('REFERENCE_PAGES_CAPPED', v['warnings'])

    def test_parser_strict_object(self):
        for text in ['[]', '{"status": NaN}', '{"status":"PASS","status":"NOT_PASS"}', 'hello {"status":"PASS"}', '{"status":"PASS",}']:
            with self.subTest(text=text), self.assertRaises(ValueError): parse_json(text)
        self.assertEqual(parse_json('```json\n{"status":"PASS"}\n```')['status'], 'PASS')

    def test_retry_records_all_outputs_and_runtime_failure(self):
        import json
        outputs = iter(['not json', json.dumps(self.res)])
        run = run_attempts(self.pkg, lambda p, hint: (next(outputs), 42), retries=1)
        self.assertEqual(len(run['attempts']), 2)
        self.assertEqual(run['attempts'][0]['raw_output'], 'not json')
        self.assertTrue(run['verification']['valid'])
        def fail(p, hint): raise RuntimeError('model unavailable')
        run = run_attempts(self.pkg, fail, retries=1)
        self.assertEqual(run['result']['status'], 'MODEL_ERROR')

    def test_chunk_coverage_including_short_tail(self):
        text = ' '.join('word'+str(i) for i in range(51))
        chunks = chunk_text(text, 20, 4)
        self.assertTrue(all(len(c.split()) <= 20 for c in chunks))
        self.assertEqual(set(text.split()), set(' '.join(chunks).split()))
        with self.assertRaises(ValueError): chunk_text(text, 20, 20)
        self.assertEqual(chunk_text('', 20, 4), [])

    def test_window_keeps_relevant_tail_exact(self):
        text = 'pembuka ' * 100 + 'risiko keterlambatan mitigasi pengawasan berkala.'
        selected = evidence_window(text, 'risiko mitigasi', 120)
        self.assertIn('mitigasi', selected['text'])
        self.assertEqual(text[selected['start']:selected['end']], selected['text'])
        self.assertTrue(selected['truncated'])

    def test_metrics_no_labels_no_quality_claim(self):
        self.assertIsNone(retrieval_metrics(['a'], set()))
        self.assertEqual(retrieval_metrics(['x', 'a', 'a'], {'a', 'b'}), {'recall': 0.5, 'mrr': 0.5})

    def test_scope_and_known_inapplicable_sources_excluded(self):
        e = {'document_type': 'TOR', 'document_id': 'other', 'applicability': 'confirmed'}
        self.assertFalse(source_eligible(e, ['TOR'], {'chosen'}))
        e.update(document_id='chosen')
        self.assertTrue(source_eligible(e, ['TOR'], {'chosen'}))
        e.update(applicability='inapplicable')
        self.assertFalse(source_eligible(e, ['TOR'], {'chosen'}))

    def test_runtime_uses_pandas3_excel_keyword_arguments(self):
        source = (Path(__file__).parents[1] / 'src/notebook_v2/runtime.py').read_text()
        tree = ast.parse('\n'.join(x for x in source.splitlines() if not x.startswith('!')))
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'to_excel']
        self.assertTrue(calls)
        self.assertTrue(all(len(call.args) == 1 for call in calls), 'sheet_name must be a keyword with pandas 3')

    def test_generation_contract_is_explicit_and_prefilled(self):
        instruction = strict_json_instruction('PILOT-II.C.2', 'II.C.2', ['TOR1', 'TOR2', 'REF1'])
        self.assertIn('"case_id": "PILOT-II.C.2"', instruction)
        self.assertIn('"evidence_id": "TOR1"', instruction)
        self.assertIn('0.0', instruction)
        self.assertIn('BUKAN array', instruction)
        self.assertIn('TOR1, TOR2, REF1', instruction)
        self.assertIn('maksimal 4', instruction)
        self.assertEqual(complete_prefilled_json('"status":"PASS"}'), '{"status":"PASS"}')
        self.assertEqual(complete_prefilled_json('{"status":"PASS"}'), '{"status":"PASS"}')


if __name__ == '__main__': unittest.main()
