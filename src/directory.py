"""Pure, deterministic conversion of bounded Sheets CellData snapshots.

No network, submissions, policy decisions, or source modifications.
"""
from collections import Counter
from datetime import datetime
import re
from urllib.parse import urlparse, urlencode


def text(cell):
    return str(cell.get('formattedValue', cell.get('userEnteredValue', {}).get('stringValue', '')))


def safe_url(value):
    try:
        parsed = urlparse(value.strip())
        if parsed.scheme == 'https' and parsed.hostname and not parsed.username and not parsed.password:
            return value.strip()
    except (ValueError, AttributeError):
        pass
    return None


def link(cell):
    candidates = [cell.get('hyperlink', '')]
    candidates += [r.get('format', {}).get('link', {}).get('uri', '') for r in cell.get('textFormatRuns', [])]
    candidates += [text(cell)]
    urls = list(dict.fromkeys(u for v in candidates if (u := safe_url(v))))
    return urls[0] if len(urls) == 1 else None


def sheet_rows(snapshot, title=None):
    for sheet in snapshot.get('sheets', []):
        props = sheet['properties']
        if props.get('hidden') or (title is not None and props['title'] != title):
            continue
        for block in sheet.get('data', []):
            for offset, row in enumerate(block.get('rowData', [])):
                yield props, block.get('startRow', 0) + offset + 1, row.get('values', [])


def source(snapshot, props, row, observed):
    base = 'https://docs.google.com/spreadsheets/d/' + snapshot['spreadsheetId'] + '/edit'
    return {'url': base + '?' + urlencode({'gid': props['sheetId'], 'range': f'A{row}:Y{row}'}),
            'spreadsheetId': snapshot['spreadsheetId'], 'tab': props['title'], 'row': row,
            'observedAt': observed, 'modifiedAt': snapshot.get('modified_time'), 'effectiveAt': None}


def parse_forms(snapshot, observed):
    ready, review = [], []
    for props, row, cells in sheet_rows(snapshot):
        if props['title'] not in ('Batch Forms ', 'ECOM G forms') or row == 1:
            continue
        raw = [text(c) for c in cells]
        values = (raw + [''] * 5)[:5]
        if not any(v.strip() for v in values):
            continue
        name, _, third, by, fifth = values
        group = 'Batch' if props['title'] == 'Batch Forms ' else 'ECOM'
        purpose = third if group == 'Batch' else fifth
        tracker = None if group == 'Batch' else {'title': third.strip(), 'url': link(cells[2]) if len(cells) > 2 else None}
        record = {'id': f"form-{props['sheetId']}-{row}", 'kind': 'form', 'name': name.strip(),
                  'group': group, 'filledBy': {'Student': 'Student', 'Agent': 'Agent', 'SST Agent': 'Agent'}.get(by.strip()),
                  'purpose': purpose, 'url': link(cells[1]) if len(cells) > 1 else None,
                  'tracker': tracker, 'raw': raw, 'source': source(snapshot, props, row, observed),
                  'destinationAccess': 'not_checked', 'status': 'source_consistent'}
        problems = [label for label, ok in [('name missing', bool(record['name'])),
                    ('purpose missing', bool(purpose.strip())), ('fill-by missing or unknown', bool(record['filledBy'])),
                    ('form URL missing, unsafe or ambiguous', bool(record['url']))] if not ok]
        if problems:
            review.append({'record': record, 'reasons': problems})
        else:
            ready.append(record)
    return ready, review


PLACEHOLDER = re.compile(r'^(?:l[123]|n/?a|tbd|pending|[-–—]+)$', re.I)
EMAIL = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')


def contact_cell(value):
    """Keep mixed names/responsibilities together, extract only literal emails."""
    clean = value.strip()
    if not clean or PLACEHOLDER.fullmatch(clean):
        return None
    return {'text': clean, 'raw': value, 'emails': list(dict.fromkeys(EMAIL.findall(clean)))}


def parse_escalations(snapshot, observed):
    candidates, review, notes = [], [], []
    rows = list(sheet_rows(snapshot, 'Categorywise Lead mapping'))
    if not rows:
        return [], [], []
    headers = [text(c).strip() for c in rows[0][2]][1:10]
    ecom = False
    for props, row, cells in rows[1:]:
        raw = [text(c) for c in cells]
        v = raw + [''] * max(0, 11-len(raw))
        name = v[0].strip()
        if not any(s.strip() for s in v):
            continue
        origin = source(snapshot, props, row, observed)
        if not name:
            notes.append({'source': origin, 'values': raw, 'reason': 'Unassigned section label or responsibility note'})
            continue
        if [s.strip().upper() for s in v[1:4]] == ['L1', 'L2', 'L3']:
            ecom = name.casefold() == 'vertical'
            continue
        is_tech = name.casefold() == 'tech product  issue'
        group = 'ECOM' if ecom else 'Tech' if is_tech else 'Category'
        role_names = ['L1', 'L2', 'L3'] if group != 'Category' else headers
        count = 3 if group != 'Category' else len(headers)
        contacts = [{'role': role_names[i], 'value': contact_cell(v[i+1])} for i in range(count)]
        record = {'id': f"escalation-{props['sheetId']}-{row}", 'kind': 'escalation', 'name': name,
                  'group': group, 'contacts': contacts, 'notes': [s for s in v[count+1:] if s.strip()],
                  'raw': raw, 'source': origin, 'status': 'source_consistent'}
        if not any(c['value'] for c in contacts):
            review.append({'record': record, 'reasons': ['No usable contact values']})
        else:
            candidates.append(record)
    counts = Counter(re.sub(r'\s+', ' ', r['name']).strip().casefold() for r in candidates)
    ready = []
    for record in candidates:
        key = re.sub(r'\s+', ' ', record['name']).strip().casefold()
        reasons = []
        if counts[key] > 1:
            reasons.append('Duplicate category: review every source row; no contact selected')
        # Observed near-duplicate spelling; require human confirmation, never auto-merge.
        if key in ('bihar bord', 'bihar board'):
            reasons.append('Possible category alias with differing contacts: Bihar bord / Bihar Board')
        if reasons:
            review.append({'record': record, 'reasons': reasons})
        else:
            ready.append(record)
    return ready, review, notes


def review_responses(snapshot, observed):
    records, group, issue = [], '', ''
    for props, row, cells in sheet_rows(snapshot):
        if props['title'] != '📝 Reponses' or row == 1:
            continue
        raw = [text(c) for c in cells]
        v = (raw + [''] * 6)[:6]
        if not any(x.strip() for x in v):
            group, issue = '', ''
            continue
        if v[0].strip():
            group, issue = v[0], ''
        if v[1].strip():
            issue = v[1]
        reasons = ['Publication version and content validation not established']
        variants = dict(zip(('contactUs', 'english', 'hinglish'), v[3:6]))
        if any(not x.strip() or x.strip().upper() == 'NA' for x in variants.values()):
            reasons.append('Missing response variant')
        joined = '\n'.join(variants.values())
        if re.search(r'more empathetic|modify as per|need to be raised|should route', joined, re.I):
            reasons.append('Editorial instruction or placeholder')
        if re.search(r'5\s*[–-]\s*7', joined) and re.search(r'10\s*[–-]\s*15', joined):
            reasons.append('Conflicting timeline variants; no timeline selected')
        records.append({'group': group, 'issueL2': issue, 'issueL3': v[2], 'variants': variants,
                        'raw': raw, 'source': source(snapshot, props, row, observed), 'reasons': reasons})
    return records


def build_directory(snapshots):
    observed = snapshots['observedAt']
    if datetime.fromisoformat(observed.replace('Z', '+00:00')).tzinfo is None:
        raise ValueError('Observation time must include its timezone')
    for key in ('formsCells', 'escalationsCells', 'ecommerceCells'):
        snapshot = snapshots[key]
        if snapshot.get('error') or not snapshot.get('spreadsheetId') or not snapshot.get('sheets'):
            raise ValueError(f'{key}: successful source snapshot required; existing directory was not replaced')
    forms, form_review = parse_forms(snapshots['formsCells'], observed)
    escalations, escalation_review, notes = parse_escalations(snapshots['escalationsCells'], observed)
    directory = {'schemaVersion': 1, 'observedAt': observed, 'forms': forms, 'escalations': escalations}
    review = {'forms': form_review, 'escalations': escalation_review, 'notes': notes,
              'responses': review_responses(snapshots['ecommerceCells'], observed)}
    return directory, review
def public_directory(data):
    """Project the same published fields for hosted and loopback readers."""
    def fields(obj, keys):
        if not isinstance(obj, dict):
            return {}
        return {key:obj[key] for key in keys if key in obj and type(obj[key]) in (str,int,bool,type(None))}

    result = {'schemaVersion':1, 'state':'not_imported', 'observedAt':None, 'forms':[], 'escalations':[]}
    if data is None or isinstance(data,dict) and data.get('state') == 'not_imported':
        return result
    if isinstance(data,dict) and data.get('state') == 'unavailable':
        return {**result,'state':'unavailable'}
    if not isinstance(data,dict) or any(not isinstance(data.get(group),list) for group in ('forms','escalations')):
        raise RuntimeError('Invalid directory snapshot')
    result.update(state='available', **fields(data, ('observedAt',)))
    for group in ('forms','escalations'):
        for record in data[group]:
            if not isinstance(record,dict) or record.get('status') != 'source_consistent':
                continue
            entry = fields(record, ('id','kind','name','group','status'))
            entry['source'] = fields(record.get('source'), ('url','spreadsheetId','tab','row','observedAt','modifiedAt','effectiveAt'))
            if group == 'forms':
                entry.update(fields(record, ('filledBy','purpose','url','destinationAccess')))
                entry['tracker'] = fields(record.get('tracker'), ('title','url')) or None
            else:
                entry['contacts'] = []
                contacts = record.get('contacts')
                for contact in contacts if isinstance(contacts,list) else []:
                    if not isinstance(contact,dict) or not isinstance(contact.get('role'),str):
                        continue
                    value = contact.get('value')
                    clean = fields(value, ('text',))
                    if isinstance(value,dict) and isinstance(value.get('emails'),list):
                        clean['emails'] = [email for email in value['emails'] if isinstance(email,str)]
                    entry['contacts'].append({'role':contact['role'], 'value':clean or None})
                notes = record.get('notes')
                entry['notes'] = [note for note in notes if isinstance(note,str)] if isinstance(notes,list) else []
            result[group].append(entry)
    return result
