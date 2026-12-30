"""Extract bounded, structured information from public PW test pages."""
from html.parser import HTMLParser
import re

from src.batch_crawler import flight_nodes, objects, plain


HEADINGS = {'h2', 'h3', 'h4'}
VOID_TAGS = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
DETAIL_TOPICS = re.compile(
    r'overview|about|what (?:is|are)|includ|compar|\bvs\b|pass plans|package|benefit|feature|module|rankers? kit|'
    r'test (?:format|pattern|schedule|dates|mode)|online|offline|eligib|duration|validity|'
    r'price|fees?|preparation|prepar|class 1[12]|dropper|how to|key details|instructions', re.I
)
PRACTICE_CONTENT = re.compile(r'answer key|questions? (?:and|with) answers|solutions? to|solved questions?', re.I)
PLACEHOLDER_PRICE = re.compile(r'₹\s*[_-]{2,}')
ACTION_CELL = re.compile(r'(?:get (?:pass|pro)|buy now|register now|click here|view details)', re.I)


def clean(text):
    return re.sub(r'\s+', ' ', text).strip()


class PageContent(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.content_depth = None
        self.blocks = []
        self.active = None
        self.table = None
        self.row = None

    def handle_starttag(self, tag, attrs):
        if tag in VOID_TAGS:
            if tag == 'br' and self.active:
                self.active[2].append(' ')
            return
        self.stack.append(tag)
        if self.content_depth is None:
            classes = (dict(attrs).get('class') or '').split()
            if 'html-content' in classes and 'break-words' in classes:
                self.content_depth = len(self.stack)
            return
        if tag == 'table' and self.table is None:
            self.table = []
        elif tag == 'tr' and self.table is not None:
            self.row = []
        if self.active is None and (
                (self.row is not None and tag in {'td','th'})
                or (self.table is None and tag in HEADINGS | {'p','li'})):
            self.active = (len(self.stack), tag, [])

    def handle_data(self, data):
        if self.active and not any(tag in self.stack for tag in ('script','style')):
            self.active[2].append(data)

    def handle_endtag(self, tag):
        if tag in VOID_TAGS or tag not in self.stack:
            return
        depth = len(self.stack) - self.stack[::-1].index(tag)
        if self.active and self.active[0] >= depth:
            _, kind, parts = self.active
            value = clean(''.join(parts))
            if kind in {'td','th'} and self.row is not None:
                self.row.append(value[:300])
            elif value:
                self.blocks.append((kind, value[:320]))
            self.active = None
        if self.table is not None:
            if tag == 'tr' and self.row:
                self.table.append(self.row)
                self.row = None
            elif tag == 'table':
                if self.table:
                    self.blocks.append(('table',self.table))
                self.table = self.row = None
        if self.content_depth is not None and depth <= self.content_depth:
            self.content_depth = None
        del self.stack[depth-1:]


def public_test_page_details(html):
    parser = PageContent()
    parser.feed(html)
    parser.close()
    sections, tables = [], []
    current = {'title':'Overview','points':[]}
    sections.append(current)
    parent = ''
    for kind, value in parser.blocks:
        if kind in HEADINGS:
            if kind == 'h2':
                parent = value
            relevant = not PRACTICE_CONTENT.search(value + ' ' + parent) and bool(DETAIL_TOPICS.search(value + ' ' + parent))
            current = {'title':value[:200], 'points':[]} if relevant else None
            if current:
                sections.append(current)
        elif kind == 'table':
            if current and 2 <= len(value[0]) <= 8:
                rows = [row for row in value[1:] if len(row) == len(value[0])
                        and not any(PLACEHOLDER_PRICE.search(cell) for cell in row)]
                if rows:
                    columns = [idx for idx in range(len(value[0])) if any(
                        row[idx] and not ACTION_CELL.fullmatch(row[idx]) for row in rows)]
                    if len(columns) >= 2:
                        tables.append({'title':current['title'],'headers':[value[0][idx] for idx in columns],
                                       'rows':[[row[idx] for idx in columns] for row in rows[:25]]})
        elif current and len(current['points']) < (2 if current['title'] == 'Overview' else 3):
            if value not in current['points']:
                current['points'].append(value)

    faqs = {}
    for chunk in flight_nodes(html):
        for record in objects(chunk):
            if record.get('@type') != 'FAQPage' or not isinstance(record.get('mainEntity'),list):
                continue
            for item in record['mainEntity']:
                if not isinstance(item,dict):
                    continue
                answer = item.get('acceptedAnswer')
                answer = answer.get('text') if isinstance(answer,dict) else None
                question = item.get('name')
                if isinstance(question,str) and isinstance(answer,str) and plain(question) and plain(answer):
                    faqs.setdefault(plain(question)[:250], plain(answer)[:450])
    sections = [section for section in sections if section['points']]
    # Keep the main information and surface details near the bottom of long pages.
    primary = [section for section in sections if re.search(r'rankers? kit|test schedule|test format|eligib',section['title'],re.I)]
    retained = [section for section in sections if section not in primary][:14] + primary[:6]
    return {'sections':retained, 'tables':tables[:6],
            'faqs':[{'question':question,'answer':answer} for question,answer in list(faqs.items())[:10]]}
