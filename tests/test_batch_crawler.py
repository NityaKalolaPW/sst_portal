import copy
from decimal import Decimal
import json
import unittest
from urllib.request import Request

from src.batch_crawler import CrawlError, extract_detail, validate_public_url
from scripts.crawl_batches import SafeRedirect, report_html


URL = 'https://www.pw.live/iit-jee/class-11/batches/synthetic-batch-100'
OBSERVED = '2026-12-24T00:00:00+00:00'


def block():
    return {'description': {'_id': 'a'*24, 'batchName': 'Synthetic <b>Batch</b>', 'slug': 'synthetic-batch-100',
            'language': 'Hinglish', 'class': '11', 'exam': ['SYNTHETIC'],
            'startDate': '2026-01-01T00:00:00Z', 'endDate': '2027-01-01T00:00:00Z',
            'classEndDate': '2026-12-01T00:00:00Z', 'fee': {'total': 2199.2}},
            'batchPlans': [{'planId': 'b'*24, 'title': 'Synthetic plan', 'type': 'PLUS_PLAN',
              'price': 4000, 'total': 2199.2, 'discount': 45.02,
              'tableItems': [{'item': '<b>Synthetic benefit</b>', 'enabled': False,
                             'description': 'Review <img src=x onerror=alert(1)>', 'bundleName': 'Synthetic group'}]}]}


def html(data):
    frame = '1:'+json.dumps(['$', 'element', None, data])+'\n'
    split = len(frame)//2
    return ''.join('<script>self.__next_f.push('+json.dumps([1, part])+')</script>' for part in (frame[:split], frame[split:]))


class BatchCrawlerTests(unittest.TestCase):
    def test_split_flight_payload_preserves_identity_prices_and_inclusion(self):
        record = extract_detail(html(block()), URL, OBSERVED)
        self.assertEqual(record['name'], 'Synthetic Batch')
        self.assertEqual(record['plans'][0]['advertisedTotal'], '2199.2')
        self.assertEqual(record['plans'][0]['comparisonItems'][0]['enabled'], False)
        self.assertEqual(record['sourceObservedAt'], OBSERVED)
        self.assertIsNone(record['currency'])
        self.assertIsNone(record['commercialEffectiveFrom'])
        self.assertIsNone(record['eligibilityDecision'])
        self.assertEqual(record['approvalStatus'], 'unreviewed_public_snapshot')

    def test_untrusted_scripts_are_not_executed_and_missing_payload_fails(self):
        with self.assertRaises(CrawlError):
            extract_detail('<script>self.__next_f.push(globalThis.process.exit())</script>', URL, OBSERVED)
        with self.assertRaises(CrawlError):
            extract_detail('<h1>No catalog payload here</h1>', URL, OBSERVED)

    def test_source_url_and_redirect_boundaries(self):
        for url in ('http://www.pw.live/iit-jee/batches/x', 'https://www.pw.live.evil.example/iit-jee/batches/x',
                    'https://user:pass@www.pw.live/iit-jee/batches/x', 'https://www.pw.live/study/batches/x',
                    URL+'?token=private', URL+'#private', 'https://127.0.0.1/iit-jee/batches/x',
                    'https://www.pw.live:443/iit-jee/batches/x', 'https://www.pw.live/iit-jee/batches/%2e%2e'):
            with self.subTest(url=url), self.assertRaises(CrawlError):
                validate_public_url(url)
        with self.assertRaises(CrawlError):
            SafeRedirect().redirect_request(Request(URL), None, 302, '', {}, 'https://evil.example/')

    def test_wrong_identity_duplicate_or_missing_plan_rejected(self):
        for mutate in (lambda obj: obj['description'].update(slug='different-batch'),
                       lambda obj: obj['description'].update(_id='invalid'),
                       lambda obj: obj.update(batchPlans=[]),
                       lambda obj: obj['batchPlans'].append(copy.deepcopy(obj['batchPlans'][0]))):
            data=block(); mutate(data)
            with self.assertRaises(CrawlError):
                extract_detail(html(data), URL, OBSERVED)

    def test_invalid_or_missing_prices_never_become_zero(self):
        for invalid in (-1, float('nan'), True, '2,199'):
            data=block(); data['batchPlans'][0]['total']=invalid
            with self.subTest(invalid=invalid), self.assertRaises(CrawlError):
                extract_detail(html(data), URL, OBSERVED)
        data=block(); data['batchPlans'][0]['total']=None
        record=extract_detail(html(data), URL, OBSERVED)
        self.assertIsNone(record['plans'][0]['advertisedTotal'])
        self.assertTrue(any('total missing' in value for value in record['validationWarnings']))

    def test_invalid_dates_and_timezone_are_not_silently_guessed(self):
        for invalid in ('not-a-date', '2025-01-01T00:00:00Z'):
            data=block(); data['description']['endDate']=invalid
            with self.assertRaises(CrawlError):
                extract_detail(html(data), URL, OBSERVED)
        data=block(); data['description']['startDate']='2026-01-01T00:00:00'
        record=extract_detail(html(data), URL, OBSERVED)
        self.assertTrue(any('timezone absent' in value for value in record['validationWarnings']))

    def test_unknown_flight_references_stay_unapproved(self):
        data=block(); data['batchPlans'][0]['tableItems'][0]['description']='$ab12'
        record=extract_detail(html(data), URL, OBSERVED)
        self.assertTrue(any('Unresolved' in value for value in record['validationWarnings']))

    def test_review_html_escapes_source_text_and_preserves_source_link(self):
        data=block(); data['batchPlans'][0]['title']='Synthetic <img src=x onerror=alert(1)> plan'
        record=extract_detail(html(data), URL, OBSERVED)
        report=report_html([record], [])
        self.assertNotIn('onerror', report)
        self.assertIn(URL, report)
        self.assertIn('Awaiting manual approval', report)
