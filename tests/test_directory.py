"""All fixtures are synthetic. No source contacts or student data."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from src.directory import build_directory, contact_cell, link, parse_escalations, parse_forms, review_responses
from server import read_directory

OBSERVED = '2026-01-01T00:00:00Z'


def cell(value='', url=None):
    result = {'formattedValue': value}
    if url:
        result['hyperlink'] = url
    return result


def snapshot(title, rows, sheet_id=1):
    return {'spreadsheetId': 'SYNTHETIC', 'modified_time': '2025-12-30T00:00:00Z', 'sheets': [
        {'properties': {'title': title, 'sheetId': sheet_id}, 'data': [{'rowData': [{'values': row} for row in rows]}]}]}


class DirectoryTests(unittest.TestCase):
    def test_form_mapping_and_exact_source_text(self):
        rows = [[cell('header')],
                [cell(' Same-price test '), cell('Click here', 'https://example.com/form'), cell(' Original instructions. '), cell('SST Agent')],
                [], [cell('Test refund'), cell('https://example.com/refund'), cell('Original purpose'), cell('Student')]]
        result, review = parse_forms(snapshot('Batch Forms ', rows), OBSERVED)
        self.assertEqual(len(result), 2)
        self.assertFalse(review)
        self.assertEqual(result[0]['filledBy'], 'Agent')
        self.assertEqual(result[1]['filledBy'], 'Student')
        self.assertEqual(result[0]['purpose'], ' Original instructions. ')
        self.assertEqual(result[1]['source']['row'], 4)
        self.assertEqual(result[0]['source']['tab'], 'Batch Forms ')
        self.assertNotEqual(result[0]['source']['modifiedAt'], result[0]['source']['observedAt'])

    def test_tracker_title_does_not_create_link_or_merge_forms(self):
        result, review = parse_forms(snapshot('ECOM G forms', [[cell('header')],
            [cell('Alpha form'), cell('Click', 'https://example.com/a'), cell('Same tracker title'), cell('Agent'), cell('Original A')],
            [cell('Beta form'), cell('Click', 'https://example.com/b'), cell('Same tracker title'), cell('Student'), cell('Original B')]]), OBSERVED)
        self.assertEqual(len(result), 2)
        self.assertIsNone(result[0]['tracker']['url'])
        self.assertNotEqual(result[0]['id'], result[1]['id'])

    def test_missing_link_or_fillby_quarantines_form(self):
        result, review = parse_forms(snapshot('ECOM G forms', [[cell('header')],
            [cell('Unlinked'), cell('Click here'), cell(''), cell('Agent'), cell('Usage')],
            [cell('Unknown role'), cell('https://example.com/a'), cell(''), cell('Lead'), cell('Usage')]]), OBSERVED)
        self.assertFalse(result)
        self.assertEqual(len(review), 2)

    def test_link_metadata_and_unsafe_links(self):
        self.assertIsNone(link(cell('javascript:alert(1)')))
        self.assertIsNone(link(cell('https://user:secret@example.com')))
        self.assertIsNone(link(cell('https://example.com/a', 'https://example.com/b')))
        self.assertEqual(link({'formattedValue': 'Click', 'textFormatRuns': [{'format': {'link': {'uri': 'https://example.com/a'}}}]}), 'https://example.com/a')

    def test_duplicates_are_all_quarantined_and_names_retained(self):
        data = snapshot('Categorywise Lead mapping', [[cell(x) for x in ['Category', 'Ops L1', 'Ops L2']],
            [cell(' Test exam '), cell('alpha@example.com')], [cell('test   exam'), cell('beta@example.com')],
            [cell('Other exam'), cell('Synthetic Person')]])
        result, review, _ = parse_escalations(data, OBSERVED)
        self.assertEqual(len(result), 1)
        self.assertEqual(len(review), 2)
        self.assertEqual(result[0]['contacts'][0]['value']['emails'], [])
        self.assertEqual(result[0]['contacts'][0]['value']['text'], 'Synthetic Person')

    def test_headers_notes_responsibilities_and_placeholders(self):
        data = snapshot('Categorywise Lead mapping', [[cell(x) for x in ['Category', 'Ops L1', 'Ops L2', 'Ops L3']],
            [cell('Tech Product  Issue'), cell('L1'), cell('L2'), cell('L3')],
            [cell('Tech Product  Issue'), cell('alpha@example.com\nbeta@example.com'), cell('Synthetic Name')],
            [cell('Another category'), cell('alpha@example.com')],
            [cell(''), cell('ECOM Issue')], [cell('Vertical'), cell('L1'), cell('L2'), cell('L3')],
            [cell('Warehouse'), cell('alpha@example.com - responsibility'), cell('beta@example.com'), cell('L3')],
            [cell(''), cell('Unassigned responsibility note')]])
        result, review, notes = parse_escalations(data, OBSERVED)
        self.assertEqual(len(result), 3)
        self.assertFalse(review)
        self.assertEqual([r['group'] for r in result], ['Tech', 'Category', 'ECOM'])
        self.assertEqual(result[0]['contacts'][0]['value']['emails'], ['alpha@example.com', 'beta@example.com'])
        self.assertIsNone(result[2]['contacts'][2]['value'])
        self.assertIn('responsibility', result[2]['contacts'][0]['value']['text'])
        self.assertEqual(len(notes), 2)
        self.assertIsNone(contact_cell('NA'))

    def test_escalation_import_ignores_history_helpers_and_hidden_tabs(self):
        current = snapshot('Categorywise Lead mapping', [[cell('Category'), cell('Ops L1')],
            [cell('Current exam'), cell('current@example.com')]])
        history = snapshot('Historical Data', [[cell('Category'), cell('Ops L1')],
            [cell('Old exam'), cell('old@example.com')]])['sheets'][0]
        hidden = snapshot('Categorywise Lead mapping', [[cell('Category'), cell('Ops L1')],
            [cell('Hidden exam'), cell('hidden@example.com')]])['sheets'][0]
        hidden['properties']['hidden'] = True
        current['sheets'] = [history, hidden, *current['sheets']]
        result, review, notes = parse_escalations(current, OBSERVED)
        self.assertEqual([record['name'] for record in result], ['Current exam'])
        self.assertFalse(review)
        self.assertFalse(notes)

    def test_api_projection_excludes_unexpected_fields_at_every_level(self):
        source = {'tab': 'Synthetic tab', 'row': 2, 'unexpected': 'PRIVATE TEST VALUE'}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'directory.json'
            path.write_text(json.dumps({'observedAt': OBSERVED,
                'forms': [{'status': 'source_consistent', 'name': 'Synthetic form', 'source': source,
                           'unexpected': 'PRIVATE TEST VALUE', 'tracker': {'title': 'Synthetic tracker',
                           'url': None, 'unexpected': 'PRIVATE TEST VALUE'}}],
                'escalations': [{'status': 'source_consistent', 'name': 'Synthetic exam', 'source': source,
                    'contacts': [{'role': 'L1', 'value': {'text': 'Synthetic Person', 'emails': [],
                    'raw': 'PRIVATE TEST VALUE', 'unexpected': 'PRIVATE TEST VALUE'}}]}]}), encoding='utf-8')
            data = read_directory(path)
            self.assertNotIn('PRIVATE TEST VALUE', json.dumps(data))
            self.assertEqual(data['forms'][0]['tracker']['title'], 'Synthetic tracker')
            self.assertEqual(data['escalations'][0]['contacts'][0]['value']['text'], 'Synthetic Person')

    def test_response_conflict_and_missing_variants_never_publish(self):
        raw = snapshot('📝 Reponses', [[cell('header')],
            [cell('Test group'), cell('Refund'), cell('Case'), cell('COD 5–7 days'), cell('COD 10–15 days [Modify as per ETA]'), cell('')],
            [cell(''), cell('New issue'), cell(''), cell('A'), cell('B'), cell('C')]])
        responses = review_responses(raw, OBSERVED)
        self.assertEqual(responses[0]['variants']['english'], 'COD 10–15 days [Modify as per ETA]')
        self.assertEqual(len(responses[0]['reasons']), 4)
        self.assertEqual(responses[1]['issueL2'], 'New issue')
        self.assertEqual(responses[1]['issueL3'], '')

    def test_repeat_import_is_deterministic_and_side_effect_free(self):
        fixture = {'observedAt': OBSERVED, 'formsCells': snapshot('Batch Forms ', []),
                   'escalationsCells': snapshot('Mapping', []), 'ecommerceCells': snapshot('📝 Reponses', [])}
        original = copy.deepcopy(fixture)
        self.assertEqual(build_directory(fixture), build_directory(fixture))
        self.assertEqual(fixture, original)

    def test_failed_source_snapshot_cannot_replace_directory(self):
        fixture = {'observedAt': OBSERVED, 'formsCells': {'error': 'quota exceeded'},
                   'escalationsCells': snapshot('Mapping', []), 'ecommerceCells': snapshot('📝 Reponses', [])}
        with self.assertRaisesRegex(ValueError, 'successful source snapshot required'):
            build_directory(fixture)

    def test_missing_data_is_honest_and_projection_excludes_review(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'directory.json'
            self.assertEqual(read_directory(path)['state'], 'not_imported')
            path.write_text(json.dumps({'observedAt': OBSERVED, 'forms': [
                {'status': 'blocked', 'raw': ['private']}, {'status': 'source_consistent', 'name': 'Test', 'raw': ['source']}],
                'escalations': []}), encoding='utf-8')
            data = read_directory(path)
            self.assertEqual(len(data['forms']), 1)
            self.assertNotIn('raw', data['forms'][0])


if __name__ == '__main__':
    unittest.main()
