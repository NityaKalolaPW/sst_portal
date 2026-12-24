"""Public batch-page evidence extraction. No script execution or eligibility rules."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from html import unescape
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlsplit


class CrawlError(ValueError):
    pass


def validate_public_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.hostname != 'www.pw.live'
            or parsed.netloc != 'www.pw.live' or parsed.query or parsed.fragment
            or not re.fullmatch(r'/(neet|iit-jee|school-prep|upsc)/(?:[a-z0-9-]+/)?batches/[a-z0-9-]+/?', parsed.path)):
        raise CrawlError('Only explicit public PW batch-detail HTTPS URLs are allowed')
    return url


class Scripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.items, self.current = [], None

    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.current is not None:
            self.items.append(''.join(self.current))
            self.current = None


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(value):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise CrawlError('Unexpected source text type')
    parser = PlainText()
    parser.feed(value)
    return re.sub(r'\s+', ' ', unescape(' '.join(parser.parts))).strip()


def flight_nodes(html):
    parser = Scripts()
    parser.feed(html)
    chunks = []
    for script in parser.items:
        match = re.fullmatch(r'\s*self\.__next_f\.push\((.*)\);?\s*', script, re.S)
        if not match:
            continue
        try:
            payload = json.loads(match[1])
        except ValueError:
            continue
        if isinstance(payload, list) and len(payload) > 1 and payload[0] == 1 and isinstance(payload[1], str):
            chunks.append(payload[1])
    for line in ''.join(chunks).splitlines():
        value = line.partition(':')[2]
        if value.startswith(('{', '[')):
            try:
                yield json.loads(value, parse_float=Decimal)
            except ValueError:
                continue  # React resource/text frames are not JSON objects.


def objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def amount(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise CrawlError('Source price must be a JSON number')
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise CrawlError('Invalid source amount') from None
    if not number.is_finite() or number < 0:
        raise CrawlError('Source price is negative or non-finite')
    return str(number)


def iso_date(value, field, warnings):
    if not value:
        warnings.append(field + ': missing')
        return None
    if not isinstance(value, str):
        raise CrawlError('Source date must be an ISO string')
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise CrawlError('Source date is not valid ISO 8601') from None
    if date.tzinfo is None:
        warnings.append(field + ': timezone absent; raw value retained')
    return value


def extract_detail(html, source_url, observed_at):
    validate_public_url(source_url)
    blocks = [obj for node in flight_nodes(html) for obj in objects(node)
              if isinstance(obj.get('description'), dict)
              and isinstance(obj.get('batchPlans'), list)
              and obj['description'].get('_id')]
    if len(blocks) != 1:
        raise CrawlError('Expected one batch detail payload; source adapter needs review')
    block, warnings = blocks[0], []
    batch = block['description']
    batch_id, slug = batch.get('_id'), batch.get('slug')
    if not isinstance(batch_id, str) or not re.fullmatch(r'[0-9a-f]{24}', batch_id):
        raise CrawlError('Missing or invalid canonical batch ID')
    if not slug or slug != urlsplit(source_url).path.rstrip('/').rsplit('/', 1)[-1]:
        raise CrawlError('Batch slug does not match the requested public page')
    name = plain(batch.get('batchName') or batch.get('name'))
    if not name:
        raise CrawlError('Batch name is missing')
    plans, seen = [], set()
    for plan in block['batchPlans']:
        plan_id, title = plan.get('planId'), plain(plan.get('title'))
        if not isinstance(plan_id, str) or not plan_id or not title or plan_id in seen:
            raise CrawlError('Missing or duplicate plan identity')
        seen.add(plan_id)
        benefits = []
        for item in plan.get('tableItems') or []:
            if not isinstance(item.get('enabled'), bool):
                warnings.append('Plan comparison inclusion flag absent for ' + title)
            benefits.append({'label': plain(item.get('item')), 'enabled': item.get('enabled') if isinstance(item.get('enabled'), bool) else None,
                             'description': plain(item.get('description')), 'group': plain(item.get('bundleName'))})
        current, listed = amount(plan.get('total')), amount(plan.get('price'))
        if current is None:
            warnings.append('Plan total missing for ' + title)
        if listed is not None and current is not None and Decimal(current) > Decimal(listed):
            warnings.append('Plan total exceeds list amount for ' + title)
        plans.append({'planId': plan_id, 'title': title, 'sourceType': plan.get('type'),
                      'listAmount': listed, 'advertisedTotal': current, 'discountRaw': amount(plan.get('discount')),
                      'comparisonItems': benefits})
    if not plans:
        raise CrawlError('No public plans observed; manual source review required')
    fee = batch.get('fee') if isinstance(batch.get('fee'), dict) else {}
    currency = fee.get('currency') if isinstance(fee.get('currency'), str) else None
    if currency is None:
        warnings.append('Currency is not explicit in this payload; not inferred')
    result = {'schemaVersion': 1, 'batchId': batch_id, 'name': name, 'slug': slug,
              'category': urlsplit(source_url).path.split('/')[1],
              'language': plain(batch.get('language')), 'class': plain(batch.get('class')),
              'exam': batch.get('exam') if isinstance(batch.get('exam'), list) else [],
              'startDate': iso_date(batch.get('startDate'), 'startDate', warnings),
              'endDate': iso_date(batch.get('endDate'), 'endDate', warnings),
              'classEndDate': iso_date(batch.get('classEndDate'), 'classEndDate', warnings),
              'currency': currency, 'feeSummaryTotal': amount(fee.get('total')), 'plans': plans,
              'sourceUrl': source_url, 'sourceObservedAt': observed_at,
              'sourceUpdatedAt': batch.get('updatedAt'), 'commercialEffectiveFrom': None,
              'approvalStatus': 'unreviewed_public_snapshot', 'eligibilityDecision': None,
              'validationWarnings': warnings}
    if result['startDate'] and result['endDate']:
        start = datetime.fromisoformat(result['startDate'].replace('Z', '+00:00'))
        end = datetime.fromisoformat(result['endDate'].replace('Z', '+00:00'))
        if start.tzinfo is not None and end.tzinfo is not None and end <= start:
            raise CrawlError('Batch end date is not after start date')
    # Unresolved Flight references are kept visible for review, never treated as approved prose.
    for plan in plans:
        for item in plan['comparisonItems']:
            if any(re.fullmatch(r'\$(?:L|@)?[0-9a-f]+', item[key] or '') for key in ('label', 'description', 'group')):
                warnings.append('Unresolved source text reference in ' + plan['title'])
    return result
