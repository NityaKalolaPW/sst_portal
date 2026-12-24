"""Bounded public HTTP crawler pilot; outputs only to ignored local storage."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
from html import escape
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.batch_crawler import CrawlError, extract_detail, validate_public_url

AGENT = 'SSTConnectPilot/1.0'
MAX_BYTES = 4_000_000


class SafeRedirect(HTTPRedirectHandler):
    max_redirections = 2
    max_repeats = 1
    robots = None

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_url(newurl)
        if self.robots is not None and not self.robots.can_fetch(AGENT, newurl):
            raise CrawlError('Redirect target is not permitted by robots rules')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(opener, url):
    with opener.open(Request(url, headers={'User-Agent': AGENT, 'Accept': 'text/html,text/plain'}), timeout=25) as response:
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise CrawlError('Response exceeds the bounded pilot size')
        return raw, response.url


def report_html(records, failures):
    cards = []
    for record in records:
        rows = ''.join('<tr><td>'+escape(plan['title'])+'</td><td>'+escape(plan['advertisedTotal'] or 'Unknown')+
                       '</td><td>'+escape(plan['listAmount'] or 'Unknown')+'</td><td>'+str(len(plan['comparisonItems']))+'</td></tr>' for plan in record['plans'])
        warnings = ''.join('<li>'+escape(warning)+'</li>' for warning in record['validationWarnings'])
        cards.append('<article><h2>'+escape(record['name'])+'</h2><p>'+escape(record['batchId'])+' · '+escape(record['category'])+
                     '</p><a target="_blank" rel="noopener noreferrer" href="'+escape(record['sourceUrl'], quote=True)+'">Open original PW page</a>'+
                     '<p>Start: '+escape(record['startDate'] or 'Unknown')+'<br>End: '+escape(record['endDate'] or 'Unknown')+'</p>'+
                     '<table><tr><th>Plan</th><th>Advertised total</th><th>List amount</th><th>Comparison items</th></tr>'+rows+'</table>'+
                     '<ul>'+warnings+'</ul><small>Observed '+escape(record['sourceObservedAt'])+' · Awaiting manual approval</small></article>')
    failed = ''.join('<li>'+escape(row['sourceUrl'])+': '+escape(row['error'])+'</li>' for row in failures)
    return '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>SST crawler pilot review</title>'+\
        '<style>body{font:16px system-ui;background:#f4f6fa;color:#172133;max-width:1000px;margin:40px auto;padding:0 20px}article{background:white;padding:24px;margin:20px 0;border-radius:12px}table{border-collapse:collapse;width:100%}td,th{text-align:left;border-bottom:1px solid #ddd;padding:10px}small{color:#586477}li{margin:8px 0}</style>'+\
        '<h1>SST crawler pilot review</h1><p>Public snapshots for testing. Prices retain source precision. Currency remains unknown unless explicitly supplied. Compare each original page before publishing. Historical eligibility is not established.</p>'+''.join(cards)+('<h2>Failed pages</h2><ul>'+failed+'</ul>' if failures else '')


def run(manifest, output):
    seeds = json.loads(manifest.read_text(encoding='utf-8'))
    if not isinstance(seeds, list) or not 1 <= len(seeds) <= 5:
        raise CrawlError('Pilot accepts one to five explicit detail pages')
    urls = [validate_public_url(seed['url']) for seed in seeds]
    if len(set(urls)) != len(urls):
        raise CrawlError('Duplicate pilot URLs')
    output = output.resolve()
    output.relative_to((ROOT / 'local').resolve())
    output.mkdir(parents=True, exist_ok=False)
    redirects = SafeRedirect()
    opener = build_opener(redirects)
    robots_data, _ = download(opener, 'https://www.pw.live/robots.txt')
    (output / 'robots.txt').write_bytes(robots_data)
    robots = RobotFileParser()
    robots.parse(robots_data.decode('utf-8').splitlines())
    redirects.robots = robots
    records, failures, fetches = [], [], []
    for index, seed in enumerate(seeds, 1):
        url = seed['url']
        try:
            if not robots.can_fetch(AGENT, url):
                raise CrawlError('Robots rules do not permit this public pilot URL')
            started = time.monotonic()
            raw, final_url = download(opener, url)
            observed = datetime.now(timezone.utc).isoformat()
            (output / f'{index:02d}.html').write_bytes(raw)
            record = extract_detail(raw.decode('utf-8'), final_url, observed)
            if seed.get('expectedBatchId') and seed['expectedBatchId'] != record['batchId']:
                raise CrawlError('Canonical batch ID differs from the seed evidence')
            if any(row['batchId'] == record['batchId'] for row in records):
                raise CrawlError('Two URLs resolve to the same batch; review duplicate identity')
            records.append(record)
            fetches.append({'sourceUrl': url, 'finalUrl': final_url, 'status': 200, 'bytes': len(raw),
                            'seconds': round(time.monotonic()-started, 3), 'sha256': hashlib.sha256(raw).hexdigest()})
            print(f'PASS {index}/{len(seeds)}: {record["name"]}; plans={len(record["plans"])}', flush=True)
        except Exception as error:
            message = str(error) if isinstance(error, CrawlError) else type(error).__name__
            failures.append({'sourceUrl': url, 'error': message})
            print(f'REVIEW {index}/{len(seeds)}: {message}', flush=True)
        if index < len(seeds):
            time.sleep(1)
    result = {'runObservedAt': datetime.now(timezone.utc).isoformat(), 'requestedPages': len(seeds),
              'successfulPages': len(records), 'failedPages': len(failures), 'totalPlans': sum(len(row['plans']) for row in records),
              'cloudRun': False, 'productionImported': False, 'manualWebsiteComparison': 'pending',
              'completeCatalog': False, 'fetches': fetches, 'failures': failures, 'batches': records}
    (output / 'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    (output / 'review.html').write_text(report_html(records, failures), encoding='utf-8')
    with (output / 'plans.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['batchId','batchName','planId','planTitle','advertisedTotal','listAmount','currency','sourceUrl','observedAt'])
        for row in records:
            for plan in row['plans']:
                values=[row['batchId'],row['name'],plan['planId'],plan['title'],plan['advertisedTotal'],plan['listAmount'],row['currency'],row['sourceUrl'],row['sourceObservedAt']]
                writer.writerow(["'"+value if isinstance(value,str) and value.startswith(('=','+','-','@','\t','\r')) else value for value in values])
    print(json.dumps({key:result[key] for key in ('successfulPages','failedPages','totalPlans','cloudRun','productionImported')}), flush=True)
    return 1 if failures else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=ROOT/'local'/'crawler-pilot'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    args = parser.parse_args()
    raise SystemExit(run(args.manifest, args.output))
