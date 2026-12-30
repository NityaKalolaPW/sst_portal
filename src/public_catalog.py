"""Read-only public PW catalog collection, resumable through a local HTTP cache."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from html import unescape, escape
from html.parser import HTMLParser
import csv
import json
from math import ceil
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import urlsplit, urljoin, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

REPO=Path(__file__).resolve().parents[1]
ROOT=REPO/'local'/'catalog-sync'
from src.batch_crawler import flight_nodes, objects, plain, amount
from src.test_series_details import public_test_page_details

OUT=ROOT/'full-export'
CACHE=OUT/'cache'
AGENT='SSTConnectCatalog/1.0'
ORG='5eb393ee95fab7468a79d189'
API='https://api.penpencil.co'
SITE='https://www.pw.live'
TEST_SERIES_PATH='/test-series/exams'
TEST_SERIES_TAG=re.compile(r'tags=([a-z0-9-]+-test-series)')
TEST_SERIES_HUB=re.compile(r'/([a-z0-9]+(?:-[a-z0-9]+)*)/test-series')
TEST_SERIES_AUDIENCE=re.compile(r'/[a-z0-9-]+/(?:class-[1-9][0-9]?|dropper)/test-series')
TEST_SERIES_RESOURCE=re.compile(r'/test-series/exams/[a-z0-9-]+')
PRIVATE_SITE_PATH=re.compile(r'^/(?:study(?:-v2)?|practice(?:-v2)?|question-answer)(?:/|$)')
PRIMARY_TEST_SERIES_HUBS=('/neet/test-series','/iit-jee/test-series')
lock=threading.Lock()
next_request=0.0
stats=Counter()
errors=[]


def write(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8')


def read(name,default):
    path=OUT/name
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def safe_url(url):
    p=urlsplit(url)
    if p.scheme!='https' or p.username or p.password or p.port not in (None,443):
        raise ValueError('Unexpected URL protocol/credentials')
    if PRIVATE_SITE_PATH.match(p.path):
        raise ValueError('Private study area excluded')
    if p.hostname=='www.pw.live':
        if ((p.path == TEST_SERIES_PATH and (not p.query or TEST_SERIES_TAG.fullmatch(p.query)))
                or (not p.query and (p.path == '/test-series' or TEST_SERIES_HUB.fullmatch(p.path)
                                     or TEST_SERIES_AUDIENCE.fullmatch(p.path) or TEST_SERIES_RESOURCE.fullmatch(p.path)))):
            return url
        if not (p.path=='/robots.txt' or p.path=='/sitemap.xml' or p.path.startswith('/sitemaps/pwlive/')
                or re.fullmatch(r'/[a-z0-9/-]+/batches(?:/[a-z0-9-]+)?/?',p.path)):
            raise ValueError('Unexpected public website path')
        if p.query:raise ValueError('Unexpected website query')
    elif p.hostname=='api.penpencil.co':
        if not (p.path=='/gcms-svc/public/batch/list' or re.fullmatch(r'/v3/batches/[0-9a-f]{24}/details',p.path)
                or re.fullmatch(r'/v3/public/batch-service/batch-plans/[0-9a-f]{24}/compare-plans',p.path)
                or re.fullmatch(r'/v3/public/batch-service/batch-subject-schedules/batch/[0-9a-f]{24}/demo-videos',p.path)):
            raise ValueError('Unexpected public API path')
    else:raise ValueError('Unexpected host')
    return url


class Redirects(HTTPRedirectHandler):
    max_redirections=2
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        safe_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


opener=build_opener(Redirects())


def get(url, cache_response=True):
    global next_request
    safe_url(url)
    key=sha256(url.encode()).hexdigest()
    body=CACHE/(key+'.bin'); meta=CACHE/(key+'.json')
    if cache_response and body.exists() and meta.exists():
        with lock:stats['cached']+=1
        return body.read_bytes(),json.loads(meta.read_text())
    for attempt in range(5):
        with lock:
            delay=max(0,next_request-time.monotonic())
            next_request=max(next_request,time.monotonic())+0.25
        if delay:time.sleep(delay)
        headers={'User-Agent':AGENT,'Accept':'application/json,text/html,application/xml,text/plain'}
        if urlsplit(url).hostname=='api.penpencil.co':headers.update({'client-type':'web','organizationid':ORG})
        try:
            with opener.open(Request(url,headers=headers),timeout=30) as response:
                raw=response.read(16_000_001)
                if len(raw)>16_000_000:raise ValueError('Response size exceeds bound')
                observation={'url':url,'finalUrl':response.url,'status':response.status,
                             'observedAt':datetime.now(timezone.utc).isoformat(),'sha256':sha256(raw).hexdigest(),'bytes':len(raw)}
            if cache_response:
                body.write_bytes(raw);meta.write_text(json.dumps(observation),encoding='utf-8')
            with lock:stats['network']+=1;stats['bytes']+=len(raw)
            return raw,observation
        except HTTPError as error:
            if error.code in (429,500,502,503,504) and attempt<4:
                retry=error.headers.get('Retry-After','')
                delay=min(60,int(retry)) if retry.isdigit() else min(30,2**(attempt+1))
                time.sleep(delay);continue
            raise
        except (TimeoutError,ConnectionError, OSError):
            if attempt<4:time.sleep(min(30,2**(attempt+1)));continue
            raise


def api(url, cache_response=True):
    raw,meta=get(url, cache_response=cache_response)
    data=json.loads(raw,parse_float=Decimal)
    if data.get('success') is not True:raise ValueError('Public API did not return success')
    return data.get('data'),meta


def normalize_site_url(value):
    if not isinstance(value,str):return None
    p=urlsplit(urljoin(SITE,unescape(value)))
    if p.hostname not in ('www.pw.live','pw.live'):return None
    path=p.path.rstrip('/')
    if not re.fullmatch(r'/[a-z0-9/-]+/batches(?:/[a-z0-9-]+)?',path):return None
    return SITE+path


def listing_links(value):
    result=set()
    if isinstance(value,str):
        url=normalize_site_url(value)
        if url:
            # A published detail page establishes a public listing-path candidate.
            result.add(url.split('/batches',1)[0]+'/batches')
    elif isinstance(value,dict):
        for v in value.values():result.update(listing_links(v))
    elif isinstance(value,list):
        for v in value:result.update(listing_links(v))
    return result


def parallel(items,fn):
    result=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending={pool.submit(fn,item):item for item in items}
        for future in as_completed(pending):
            item=pending[future]
            try:result.append(future.result())
            except Exception as error:
                entry={'item':item,'error':type(error).__name__,'status':getattr(error,'code',None)}
                errors.append(entry)
    return result


def discover(include_sitemaps=True,filename='discovery.json'):
    raw,_=get(SITE+'/robots.txt')
    (OUT/'robots.txt').write_bytes(raw)
    robots=RobotFileParser();robots.parse(raw.decode().splitlines())
    sitemap_queue={SITE+'/sitemap.xml'} if include_sitemaps else set();seen=set();listing_urls=set();map_failures=[]
    # Resume discovery independently of download cache, retaining exact source observations.
    def sitemap(url):
        if not robots.can_fetch(AGENT,url):raise ValueError('Robots denied sitemap')
        raw,_=get(url);root=ET.fromstring(raw)
        return url,[node.text for node in root.iter() if node.tag.endswith('loc') and node.text]
    while sitemap_queue:
        layer=sorted(sitemap_queue-seen)
        if not layer:break
        if len(seen)+len(layer)>1500:raise ValueError('Unexpected sitemap expansion; inspect before continuing')
        seen.update(layer);sitemap_queue=set()
        before=len(errors)
        for url,locations in parallel(layer,sitemap):
            for location in locations:
                p=urlsplit(location)
                if p.hostname!='www.pw.live':continue
                if p.path.endswith('.xml'):
                    if ('/batches/' in p.path or re.fullmatch(r'/sitemaps/pwlive/(?:[^/]+/)?sitemap(?:_\d+)?\.xml',p.path)):
                        sitemap_queue.add(location)
                else:listing_urls.update(listing_links(location))
        map_failures.extend(errors[before:])
        print(f'DISCOVER sitemaps={len(seen)} listing_paths={len(listing_urls)} pending_maps={len(sitemap_queue)}',flush=True)
    listing_urls.update(SITE+'/'+category+'/batches' for category in ('neet','iit-jee','school-prep','upsc'))
    visited=set();categories={};listing_audit=[]
    def listing(url):
        if not robots.can_fetch(AGENT,url):return {'url':url,'robotsDenied':True},set()
        raw,meta=get(url);html=raw.decode('utf-8');links=set();ids=[]
        for node in flight_nodes(html):
            links.update(listing_links(node))
            for obj in objects(node):
                params=obj.get('batchesParams')
                if isinstance(params,dict) and re.fullmatch(r'[0-9a-f]{24}',str(params.get('categoryId',''))):
                    ids.append(params['categoryId'])
        for match in re.finditer(r'href=["\']([^"\']+)["\']',html):links.update(listing_links(match.group(1)))
        return {'url':url,'categoryIds':sorted(set(ids)),'observedAt':meta['observedAt']},links
    for depth in range(5):
        layer=sorted(listing_urls-visited)
        if not layer:break
        if len(visited)+len(layer)>700:raise ValueError('Unexpected listing expansion; inspect before continuing')
        visited.update(layer)
        for audit,links in parallel(layer,listing):
            listing_audit.append(audit);listing_urls.update(links)
            for cid in audit.get('categoryIds',[]):categories.setdefault(cid,[]).append(audit['url'])
        print(f'DISCOVER listing_pages={len(visited)} category_ids={len(categories)} new_paths={len(listing_urls-visited)}',flush=True)
        write(filename,{'categories':categories,'listingPages':listing_audit,'sitemapUrls':sorted(seen),
              'unvisitedListingPaths':sorted(listing_urls-visited),'errors':errors,'sitemapErrors':map_failures})
    return categories


def list_api(cid,page):
    return API+'/gcms-svc/public/batch/list?'+urlencode({'categoryId':cid,'page':page})


def test_series_passes(html, source_url):
    """Project public plan cards and match exam tabs by their advertised cohort."""
    path = urlsplit(source_url).path
    hub = TEST_SERIES_HUB.fullmatch(path)
    exam = hub[1].replace('-', ' ').upper() if hub else None
    passes = {}
    for chunk in flight_nodes(html):
        for entry in objects(chunk):
            if hub:
                response = entry.get('testPassCards')
                if not isinstance(response,dict) or response.get('success') is not True:
                    continue
                cards = response.get('data')
            else:
                cards = entry.get('testPassCardsV2')
            if not isinstance(cards,list):
                continue
            cohorts = {}
            for tab in entry.get('tabsData') or []:
                if not isinstance(tab,dict):
                    continue
                label, slug = tab.get('displayName'), tab.get('pageSlug')
                if not hub or not isinstance(label,str) or not isinstance(slug,str):
                    continue
                if not slug.startswith('/' + hub[1] + '/') or not TEST_SERIES_AUDIENCE.fullmatch(slug + '/test-series'):
                    continue
                for cohort in tab.get('cohortIds') or []:
                    if isinstance(cohort,dict) and isinstance(cohort.get('cohortId'),str):
                        cohorts.setdefault(cohort['cohortId'], (plain(label), SITE + slug + '/test-series'))
            for card in cards:
                if not isinstance(card,dict):
                    continue
                key, name = card.get('planId'), card.get('name')
                if not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{24}',key) or not isinstance(name,str) or not plain(name):
                    continue
                audience, url = cohorts.get(card.get('cohortId'), (None, source_url))
                item = {'key':key, 'kind':'pass', 'name':plain(name)[:300], 'sourceUrl':url, 'categories':{'Real Test Pass'}}
                if exam:
                    item['exam'] = exam
                    item['overviewUrl'] = source_url
                if audience:
                    item['audience'] = audience
                for field in ('price','postDiscountPrice','duration'):
                    value = card.get(field)
                    if type(value) in (int,float,Decimal) and 0 <= value <= 10000000:
                        item[field] = float(value)
                discount = card.get('discount')
                if type(discount) in (int,float,Decimal) and 0 < discount <= 100:
                    item['discountPercent'] = float(discount)
                unit = card.get('durationType')
                if isinstance(unit,str) and unit.lower() in ('day','week','month','year'):
                    item['durationType'] = unit.lower()
                offerings = []
                for benefit in card.get('offerings') or []:
                    if not isinstance(benefit,dict) or not isinstance(benefit.get('text'),str):
                        continue
                    title = plain(benefit['text'])[:250]
                    detail = benefit.get('subText')
                    if title:
                        offerings.append({'title':title, 'detail':plain(detail)[:500] if isinstance(detail,str) else ''})
                if offerings:
                    item['offerings'] = offerings[:20]
                passes[key] = item
    return passes


def collect_test_series():
    """Read the public exam index and linked exam test-pass pages."""
    raw, _ = get(SITE + '/robots.txt', cache_response=False)
    robots = RobotFileParser()
    robots.parse(raw.decode().splitlines())
    base_url = SITE + TEST_SERIES_PATH

    def read_index(url):
        if not robots.can_fetch(AGENT, url):
            raise ValueError('Robots denied test series index')
        raw, observation = get(url, cache_response=False)
        if observation['finalUrl'] != url:
            raise ValueError('Unexpected test series redirect')
        return raw.decode(), observation['observedAt']

    main, observed_at = read_index(base_url)
    tags = set()
    for href in re.findall(r'''href=["']([^"']+)["']''', main):
        candidate = urlsplit(urljoin(base_url, unescape(href)))
        if (candidate.scheme == 'https' and candidate.netloc == 'www.pw.live'
                and candidate.path == TEST_SERIES_PATH and TEST_SERIES_TAG.fullmatch(candidate.query)):
            tags.add(candidate.query)
    if not 1 <= len(tags) <= 50:
        raise ValueError('Unexpected test series categories')

    items = {}
    for tag in ['', *sorted(tags)]:
        html = read_index(f'{base_url}?{tag}')[0] if tag else main
        found = set()
        for chunk in flight_nodes(html):
            for entry in objects(chunk):
                path, name = entry.get('slug'), entry.get('name')
                if (not entry.get('categoryId') or not isinstance(path, str)
                        or not TEST_SERIES_RESOURCE.fullmatch(path)
                        or not isinstance(name, str) or not plain(name)):
                    continue
                item = items.setdefault(path, {'kind':'resource', 'name':plain(name)[:300],
                                              'sourceUrl':SITE + path, 'categories':set()})
                config = entry.get('config')
                meta = config.get('meta') if isinstance(config,dict) else None
                summary = meta.get('description') if isinstance(meta,dict) else None
                if isinstance(summary,str) and plain(summary):
                    item['summary'] = plain(summary)[:500]
                published_at = entry.get('publishedAt')
                if isinstance(published_at,str):
                    try:
                        published = datetime.fromisoformat(published_at.replace('Z','+00:00'))
                        if published.tzinfo is not None:
                            item['publishedAt'] = published.isoformat()
                    except ValueError:
                        pass
                category = entry.get('category')
                label = category.get('displayName') if isinstance(category, dict) else None
                if not label and tag:
                    label = TEST_SERIES_TAG.fullmatch(tag)[1].replace('-', ' ').upper()
                if isinstance(label, str) and plain(label):
                    item['categories'].add(plain(label)[:100])
                found.add(path)
        if not found and not tag:
            raise ValueError('Test series listing did not contain any entries')
    pass_url = SITE + '/test-series'
    pass_page, _ = read_index(pass_url)
    passes = test_series_passes(pass_page, pass_url)
    fetched_pages = {pass_url:pass_page}
    # Keep the official NEET and IIT JEE hubs in scope even when PW
    # changes the featured links on the general Test Series page.
    hubs = {SITE + path for path in PRIMARY_TEST_SERIES_HUBS}
    for href in re.findall(r'''href=["']([^"']+)["']''', pass_page):
        candidate = urlsplit(urljoin(pass_url,unescape(href)))
        if (candidate.scheme == 'https' and candidate.netloc == 'www.pw.live'
                and not candidate.query and not candidate.fragment and TEST_SERIES_HUB.fullmatch(candidate.path)
                and not PRIVATE_SITE_PATH.match(candidate.path)):
            hubs.add(SITE + candidate.path)
    if len(hubs) > 20:
        raise ValueError('Unexpected test series hub count')
    for url in sorted(hubs):
        html, _ = read_index(url)
        exam_passes = test_series_passes(html, url)
        if not exam_passes:
            raise ValueError('Public exam test pass cards unavailable')
        passes.update(exam_passes)
        fetched_pages[url] = html
    if not passes:
        raise ValueError('Public test pass cards unavailable')
    items.update(passes)
    if len(items) > 1000:
        raise ValueError('Unexpected test series catalog size')
    for item in items.values():
        item['categories'] = sorted(item['categories'], key=str.casefold)
    ordered = sorted(items.values(), key=lambda item: (
        item.get('exam',''), item.get('audience',''), item['name'].casefold(), item['sourceUrl']
    ))
    detail_urls = sorted({item['sourceUrl'] for item in ordered} |
                         {item['overviewUrl'] for item in ordered if item.get('overviewUrl')})

    def collect_details(url):
        try:
            html = fetched_pages.get(url) or read_index(url)[0]
            details = public_test_page_details(html)
            return url, details if any(details.values()) else None
        except (OSError, ValueError):
            return url, None

    # A single request per unique detail page, within a fixed nightly budget.
    failures = detail_urls[80:]
    page_details = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for url, details in pool.map(collect_details, detail_urls[:80]):
            if details:
                page_details[url] = details
            else:
                failures.append(url)
    return {'status':'ok','observedAt':observed_at,'includesPasses':True,'formatVersion':4,'items':ordered,
            'pageDetails':page_details,'detailFailures':sorted(failures)}


def collect(discovery_name='discovery.json'):
    from src.catalog_sync import distinct_duplicate_listings, pagination_issue

    discovery=read(discovery_name,{})
    categories=discovery.get('categories',{})
    if not categories:raise ValueError('Run discovery first')
    groups={};batches={};conflicts=[]
    records_by_group = {}

    def ingest(group,meta,source,page, group_index=groups, observations=records_by_group):
        gid=group.get('id') or source
        pagination=group.get('paginate') or {}
        info=group_index.setdefault(gid,{'id':gid,'name':group.get('displayName') or group.get('name'),
            'pageSlug':group.get('pageSlug'),'expected':0,'limit':0,'pages':{},'sources':[]})
        if source not in info['sources']:info['sources'].append(source)
        expected = int(pagination.get('totalCount') or 0)
        limit = int(pagination.get('limit') or 0)
        if expected < 0 or limit < 0:
            raise ValueError('Invalid pagination metadata')
        if page == 1:
            previous = info.get('firstSource')
            # Parent category responses can repeat the same group. Prefer its
            # own page 1 and keep its rows and pagination metadata together.
            if previous is not None and (previous != gid, previous) <= (source != gid, source):
                return
            info.update(expected=expected, limit=limit, firstSource=source)
        rows=group.get('batches') or []
        page_records, priorities = [], []
        for item in rows:
            batch=item.get('batchId')
            if not isinstance(batch,dict) or not re.fullmatch(r'[0-9a-f]{24}',str(batch.get('_id',''))):continue
            page_records.append({'batch':batch,'sourceUrl':meta['url'],'observedAt':meta['observedAt'],'groups':[gid]})
            priorities.append(item.get('priority') if type(item.get('priority')) is int else None)
        ids = [record['batch']['_id'] for record in page_records]
        observations.setdefault(gid, {})[page] = page_records
        info['pages'][str(page)]={'rows':len(rows),'validIds':len(ids),'ids':ids,'observedAt':meta['observedAt'],
                                 'expected':expected,'limit':limit,'priorities':priorities}

    def page_count(info):
        return max(1, ceil(info['expected']/info['limit'])) if info['limit'] else 1

    def matching_group(data, gid):
        if not isinstance(data, list):
            raise ValueError('ListingDataNotArray')
        matches = [group for group in data if group.get('id') == gid]
        if len(matches) != 1:
            raise ValueError('ExpectedGroupAbsentOrRepeated')
        return matches[0]

    def listing_signature(info):
        return (info['expected'],info['limit'],sorted(
            (page, value['ids'], value['priorities']) for page, value in info['pages'].items()
        ))

    def fetch_first(cid):
        data,meta=api(list_api(cid,1));return cid,data,meta
    for cid,data,meta in parallel(sorted(categories),fetch_first):
        if not isinstance(data,list):errors.append({'item':cid,'error':'ListingDataNotArray'});continue
        for group in data:ingest(group,meta,cid,1)
    tasks=[]
    for gid,group in groups.items():
        pages=page_count(group)
        if pages>1000:raise ValueError('Unexpected page count')
        tasks.extend((gid,page) for page in range(2,pages+1))
    seen_ids = {bid for group in groups.values() for bid in group['pages']['1']['ids']}
    print(f'CATALOG category_queries={len(categories)} groups={len(groups)} page_tasks={len(tasks)} first_page_batches={len(seen_ids)}',flush=True)
    def fetch_page(task):
        gid,page=task;data,meta=api(list_api(gid,page));return gid,page,data,meta
    completed=0
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending={pool.submit(fetch_page,task):task for task in tasks}
        for future in as_completed(pending):
            gid,page=pending[future]
            try:
                gid,page,data,meta=future.result()
                ingest(matching_group(data,gid),meta,gid,page)
                seen_ids.update(groups[gid]['pages'][str(page)]['ids'])
            except Exception as error:errors.append({'item':[gid,page],'error':type(error).__name__,'status':getattr(error,'code',None)})
            completed+=1
            if completed%50==0 or completed==len(tasks):
                kinds=Counter(f"{e['error']}:{e.get('status','')}" for e in errors)
                print(f'CATALOG pages={completed}/{len(tasks)} unique_batches={len(seen_ids)} errors={len(errors)} error_types={dict(kinds)}',flush=True)

    # Listings are mutable while a crawl is running. Replace only inconsistent
    # groups with a fresh contiguous read. Never mix the retry with old pages.
    recovered = set()
    retry_budget = 180
    for gid in sorted(groups):
        original = groups[gid]
        if not pagination_issue(original):
            continue
        previous = original
        for _ in range(2):
            if retry_budget < page_count(original):
                break
            fresh_groups, fresh_records = {}, {}
            try:
                retry_budget -= 1
                data, meta = api(list_api(gid, 1), cache_response=False)
                ingest(matching_group(data,gid),meta,gid,1,fresh_groups,fresh_records)
                fresh = fresh_groups[gid]
                count = page_count(fresh)
                if count - 1 > retry_budget:
                    break
                for page in range(2, count + 1):
                    retry_budget -= 1
                    data, meta = api(list_api(gid,page), cache_response=False)
                    ingest(matching_group(data,gid),meta,gid,page,fresh_groups,fresh_records)
            except (OSError, ValueError) as error:
                print(f'CATALOG recovery group={gid} status=unavailable error={type(error).__name__}',flush=True)
                continue
            duplicates = distinct_duplicate_listings(fresh)
            if duplicates and listing_signature(fresh) == listing_signature(previous):
                fresh['duplicateListingsVerified'] = duplicates
            previous = fresh
            if not pagination_issue(fresh):
                fresh['sources'] = sorted(set(original['sources']) | {gid})
                groups[gid] = fresh
                records_by_group[gid] = fresh_records[gid]
                recovered.add(gid)
                print(f'CATALOG recovery group={gid} status=recovered pages={count} duplicate_listings={duplicates if fresh.get("duplicateListingsVerified") else 0}',flush=True)
                break

    errors[:] = [entry for entry in errors if not (isinstance(entry['item'],list) and entry['item'][0] in recovered)]
    for gid, pages in sorted(records_by_group.items()):
        for page in sorted(pages):
            for observation in pages[page]:
                batch = observation['batch']
                bid = batch['_id']
                if bid not in batches:
                    batches[bid] = observation
                    continue
                previous = batches[bid]
                if gid not in previous['groups']:
                    previous['groups'].append(gid)
                for field in ('name','status','slug','organizationId'):
                    if previous['batch'].get(field) != batch.get(field):
                        conflicts.append({'batchId':bid,'field':field})

    pagination_issues = []
    for group in groups.values():
        expected_pages=page_count(group)
        group['missingPages']=[p for p in range(1,expected_pages+1) if str(p) not in group['pages']]
        group['rowsObserved']=sum(v['rows'] for v in group['pages'].values())
        group['uniqueIds']=len({bid for page in group['pages'].values() for bid in page['ids']})
        issue = pagination_issue(group)
        group['completeByReportedCount'] = not issue
        if issue:
            pagination_issues.append({'groupId':group['id'], 'reason':issue, 'expected':group['expected'],
                'rows':group['rowsObserved'], 'unique':group['uniqueIds'], 'missingPages':group['missingPages'][:10],
                'reportedCounts':sorted({page['expected'] for page in group['pages'].values()})[:10]})
    write('listing-batches.json',batches);write('groups.json',groups)
    write('collection-audit.json',{'errors':errors,'conflicts':conflicts,'groups':len(groups),'batches':len(batches),
        'statusCounts':dict(Counter(v['batch'].get('status') for v in batches.values())),
        'completeGroups':sum(g['completeByReportedCount'] for g in groups.values()),'httpStats':stats,
        'recoveredGroups':len(recovered),'paginationIssues':pagination_issues})


def normalized_batch(record):
    b=record['batch'];fee=b.get('fee') if isinstance(b.get('fee'),dict) else b.get('feeId') if isinstance(b.get('feeId'),dict) else {}
    fields=['_id','name','batchName','slug','type','status','organizationId','countryGroup','language','class','exam','board',
       'startDate','endDate','classEndDate','registrationStartDate','registrationEndDate','courseYear','examYear',
        'createdAt','updatedAt','byName','batchCode','subExam','stateExam','stream','targetSubject','isSelfLearning','isCombo','comboItems','planCount','isTestingBatch','batchCategoryId','batchCategoryIds',
       'batchPdfUrl','validTill','packValidity','mode','primaryExam','courseType','contentType','isKhazanaEnable','enableMentorship',
       'isAskSaarthiEnabled','isRecorded','isCrashCourse','isFullYearCourse','isPlanEnabled',
       'batchDescription','courseDuration']
    out={k:b.get(k) for k in fields}
    raw_description=b.get('description') if isinstance(b.get('description'),str) else b.get('batchDescription')
    out.update({'description':plain(raw_description) if isinstance(raw_description,str) else None,
        'descriptionLinks':description_links(raw_description) if isinstance(raw_description,str) else [],
        'shortDescription':plain(b.get('shortDescription')) if isinstance(b.get('shortDescription'),str) else None,
        'fee':{k:fee.get(k) for k in ('amount','total','price','discount','currency','tax')},
        'sourceUrl':record['sourceUrl'],'sourceObservedAt':record['observedAt'],'groups':record['groups'],
        'subjects':[{'name':s.get('name'),'type':s.get('type')} for s in b.get('subjects',[]) if isinstance(s,dict)],
        'approvalStatus':'unreviewed_public_snapshot','commercialEffectiveFrom':None})
    return out


class DescriptionBlocks(HTMLParser):
    """Preserve source rows, paragraphs and bullets as plain text."""
    boundaries = {'br', 'p', 'li', 'tr', 'div', 'section', 'h2', 'h3', 'h4'}

    def __init__(self):
        super().__init__()
        self.blocks = []
        self.parts = []
        self.hidden_tag = None

    def flush(self):
        text = re.sub(r'\s+', ' ', ''.join(self.parts)).strip()
        if text:
            self.blocks.append(text)
        self.parts.clear()

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.hidden_tag = tag
        elif not self.hidden_tag and tag in self.boundaries:
            self.flush()

    def handle_endtag(self, tag):
        if tag == self.hidden_tag:
            self.hidden_tag = None
        elif not self.hidden_tag and tag in self.boundaries:
            self.flush()

    def handle_data(self, data):
        if not self.hidden_tag:
            self.parts.append(data)


def description_blocks(value):
    if not isinstance(value, str):
        return []
    parser = DescriptionBlocks()
    parser.feed(value)
    parser.close()
    parser.flush()
    return parser.blocks[:250]


class DescriptionLinks(HTMLParser):
    """Keep only public link labels and HTTPS destinations from description HTML."""
    def __init__(self):
        super().__init__(); self.links=[]; self.href=None; self.label=[]
    def handle_starttag(self, tag, attrs):
        if tag.lower() == 'a': self.href=dict(attrs).get('href'); self.label=[]
    def handle_data(self, data):
        if self.href is not None: self.label.append(data)
    def handle_endtag(self, tag):
        if tag.lower() == 'a' and self.href is not None:
            href=self.href.strip(); label=plain(' '.join(self.label)) or href
            parsed=urlsplit(href)
            if parsed.scheme=='https' and parsed.hostname and not parsed.username and not parsed.password:
                item={'label':label[:200], 'url':href[:2048]}
                if item not in self.links: self.links.append(item)
            self.href=None; self.label=[]


def description_links(value):
    parser=DescriptionLinks(); parser.feed(value); return parser.links[:50]


def collect_plan_snapshots(batch_ids):
    """Fetch public comparison data once per batch; never turn failures into empty plans."""
    def fetch(bid):
        try:
            data, meta = api(API + '/v3/public/batch-service/batch-plans/' + bid + '/compare-plans')
            if not isinstance(data, dict) or not isinstance(data.get('plans'), list):
                raise ValueError('Unexpected plan response')
            plans = data['plans']
            if len(plans) > 100 or any(not isinstance(p, dict) or
                (p.get('batchId') is not None and p['batchId'] != bid) for p in plans):
                raise ValueError('Invalid plan identity')
            fields = ('_id','planId','batchId','title','status','businessOffering','type','planType',
                'total','price','priceAfterDiscount','discount','currency','tax','itemsTotal',
                'marketingCutPrice','duration','durationType','tillDate','itemsIncluded','offerings',
                'offeringData','tableItems','priceComponents','descriptionPointers',
                'description','note','notes','features','benefits','termsAndConditions')
            result = {'status':'ok', 'observedAt':meta['observedAt'],
                'plans':[{key:p.get(key) for key in fields} for p in plans],
                'comparisonTable':data.get('comparisonTable'), 'tableType':data.get('tableType')}
            return bid, json.loads(json.dumps(result, ensure_ascii=False, default=str))
        except Exception as error:
            return bid, {'status':'unavailable', 'error':type(error).__name__}
    results = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = [pool.submit(fetch, bid) for bid in batch_ids]
        for future in as_completed(pending):
            bid, result = future.result()
            results[bid] = result
            if len(results) % 100 == 0 or len(results) == len(batch_ids):
                print(f'PLANS completed={len(results)}/{len(batch_ids)} unavailable={sum(v["status"] != "ok" for v in results.values())}', flush=True)
    return results


def public_subject_sections(data):
    subjects = []
    source_subjects=next((data.get(key) for key in ('subjects','batchSubjects','subjectDetails')
                          if isinstance(data.get(key),list) and data.get(key)), [])
    for subject in source_subjects:
        if not isinstance(subject, dict):
            continue
        name = subject.get('subject') or subject.get('subjectName') or subject.get('name')
        name = plain(name) if isinstance(name, str) else ''
        teachers = []
        teacher_values=next((subject.get(key) for key in ('teacherIds','teachers','faculties','faculty')
                             if isinstance(subject.get(key),(list,dict))), [])
        if isinstance(teacher_values,dict): teacher_values=[teacher_values]
        for teacher in teacher_values:
            if not isinstance(teacher, dict):
                continue
            teacher_name=next((plain(teacher[k]) for k in ('name','fullName','displayName','teacherName')
                               if isinstance(teacher.get(k),str) and teacher[k].strip()), '')
            if not teacher_name:
                teacher_name = ' '.join(plain(teacher[k]) for k in ('firstName','lastName') if isinstance(teacher.get(k), str)).strip()
            if teacher_name:
                teachers.append({'name':teacher_name, 'subject':name or None})
        schedules = []
        for key in ('schedules','batchDescriptionSchedules'):
            for entry in subject.get(key, []) if isinstance(subject.get(key), list) else []:
                if isinstance(entry, str) and entry.strip(): schedules.append({'description':plain(entry)})
                elif isinstance(entry, dict):
                    row = {k:entry[k] for k in ('day','days','startTime','endTime','startDate','endDate','description','timezone')
                           if isinstance(entry.get(k), (str, int, float)) and not isinstance(entry.get(k), bool)}
                    if isinstance(entry.get('days'),list):
                        row['days']=[x for x in entry['days'] if isinstance(x,str) and x.strip()]
                    if row: schedules.append(row)
        row={'name':name, 'teachers':teachers, 'schedules':schedules}
        for key in ('lectureCount','lecturesCount','totalLectures','totalLectureCount','classCount','totalClasses'):
            value=subject.get(key)
            if isinstance(value,(int,float)) and not isinstance(value,bool) and value>=0:
                row['lectureCount']=int(value); break
        if name or teachers or schedules or 'lectureCount' in row: subjects.append(row)
    root_schedules=[]
    for key in ('schedules','batchDescriptionSchedules'):
        for entry in data.get(key,[]) if isinstance(data.get(key),list) else []:
            if isinstance(entry,str) and entry.strip(): root_schedules.append({'description':plain(entry)})
            elif isinstance(entry,dict):
                row={k:entry[k] for k in ('day','days','startTime','endTime','startDate','endDate','description','timezone')
                     if isinstance(entry.get(k),(str,int,float)) and not isinstance(entry.get(k),bool)}
                if isinstance(entry.get('days'),list): row['days']=[x for x in entry['days'] if isinstance(x,str) and x.strip()]
                if row: root_schedules.append(row)
    return {'subjects':subjects, 'schedules':root_schedules}


def collect_detail_snapshots(batch_ids):
    def fetch(bid):
        try:
            # This public response also includes teacher account fields. Keep
            # only the projected schedule, names and public batch details.
            data, meta = api(API + '/v3/batches/' + bid + '/details', cache_response=False)
            if not isinstance(data, dict) or data.get('_id') != bid:
                raise ValueError('Unexpected batch detail identity')
            value = normalized_batch({'batch':data, 'sourceUrl':meta['url'],
                                      'observedAt':meta['observedAt'], 'groups':[]})
            sections = public_subject_sections(data)
            sections['descriptionBlocks'] = [
                blocks for value in (data.get('shortDescription'), data.get('description') or data.get('batchDescription'))
                if (blocks := description_blocks(value))
            ]
            return bid, {'status':'ok', 'observedAt':meta['observedAt'], 'sections':sections,
                         'data':json.loads(json.dumps(value, ensure_ascii=False, default=str))}
        except Exception as error:
            return bid, {'status':'unavailable', 'error':type(error).__name__}
    results = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = [pool.submit(fetch, bid) for bid in batch_ids]
        for future in as_completed(pending):
            bid, result = future.result()
            results[bid] = result
            if len(results) % 100 == 0 or len(results) == len(batch_ids):
                print(f'DETAILS completed={len(results)}/{len(batch_ids)} unavailable={sum(v["status"] != "ok" for v in results.values())}', flush=True)
    return results


def collect_free_content_snapshots(batch_ids):
    def fetch(bid):
        try:
            # The upstream payload can contain meeting metadata; keep it in
            # memory only and persist solely the projected public fields.
            data, meta = api(API + '/v3/public/batch-service/batch-subject-schedules/batch/' + bid + '/demo-videos', cache_response=False)
            if not isinstance(data, list) or len(data) > 1000 or any(not isinstance(item, dict) for item in data):
                raise ValueError('Unexpected public demo response')
            items=[]
            for item in data:
                video=item.get('videoDetails') if isinstance(item.get('videoDetails'),dict) else {}
                title=item.get('topic') or video.get('name')
                if isinstance(title,str) and title.strip():
                    entry={'title':plain(title), 'duration':video.get('duration') if isinstance(video.get('duration'),str) else None,
                           'startTime':item.get('startTime') if isinstance(item.get('startTime'),str) else None}
                    subject=item.get('subject') or item.get('subjectName')
                    if isinstance(subject,dict): subject=subject.get('name') or subject.get('subject')
                    if isinstance(subject,str) and subject.strip(): entry['subject']=plain(subject)
                    teacher=item.get('teacherName')
                    if isinstance(teacher,dict): teacher=teacher.get('name') or teacher.get('fullName')
                    if isinstance(teacher,str) and teacher.strip(): entry['teacherName']=plain(teacher)
                    items.append(entry)
            items.sort(key=lambda item:(item['title'], item['startTime'] or '', item['duration'] or ''))
            return bid, {'status':'ok','observedAt':meta['observedAt'],'items':items}
        except Exception as error:
            return bid, {'status':'unavailable','error':type(error).__name__}
    results={}
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending=[pool.submit(fetch,bid) for bid in batch_ids]
        for future in as_completed(pending):
            bid,result=future.result(); results[bid]=result
            if len(results)%100==0 or len(results)==len(batch_ids):
                print(f'FREE_CONTENT completed={len(results)}/{len(batch_ids)} unavailable={sum(v["status"] != "ok" for v in results.values())}',flush=True)
    return results


def enrich():
    records=read('listing-batches.json',{})
    active={bid:r for bid,r in records.items() if r['batch'].get('status')=='Active'}
    print(f'ENRICH active_batches={len(active)}',flush=True)
    details={};plans={};audit={}
    def fetch(bid):
        outcome={'batchId':bid}
        for key,path in (('detail','/v3/batches/'+bid+'/details'),('plans','/v3/public/batch-service/batch-plans/'+bid+'/compare-plans')):
            try:
                data,meta=api(API+path);outcome[key]={'data':data,'meta':meta}
            except Exception as error:outcome[key]={'error':type(error).__name__,'status':getattr(error,'code',None)}
        return outcome
    done=0
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending={pool.submit(fetch,bid):bid for bid in active}
        for future in as_completed(pending):
            bid=pending[future]
            try:
                outcome=future.result();audit[bid]={}
                d=outcome['detail']
                if isinstance(d.get('data'),dict) and d['data'].get('_id')==bid:
                    details[bid]=normalized_batch({'batch':d['data'],'sourceUrl':d['meta']['url'],'observedAt':d['meta']['observedAt'],'groups':active[bid]['groups']})
                    audit[bid]['detail']='ok'
                else:
                    details[bid]=normalized_batch(active[bid]);audit[bid]['detail']=d.get('error','IdentityMismatch');audit[bid]['detailHttpStatus']=d.get('status')
                p=outcome['plans'];data=p.get('data')
                if isinstance(data,dict) and isinstance(data.get('plans'),list):
                    rows=[]
                    for row in data['plans']:
                        fields=['_id','batchId','title','status','businessOffering','type','planType','total','price','priceAfterDiscount',
                            'discount','currency','tax','itemsTotal','marketingCutPrice','duration','durationType','tillDate','createdAt','updatedAt',
                            'itemsIncluded','offerings','offeringData','tableItems','priceComponents','descriptionPointers','showAddon','showFBT']
                        projected={key:row.get(key) for key in fields}
                        projected.update({'sourceUrl':p['meta']['url'],'sourceObservedAt':p['meta']['observedAt']})
                        rows.append(projected)
                    plans[bid]={'plans':rows,'comparisonTable':data.get('comparisonTable'),'tableType':data.get('tableType')}
                    audit[bid]['plans']='ok'
                else:plans[bid]={'plans':[]};audit[bid]['plans']=p.get('error','UnexpectedPlanShape');audit[bid]['plansHttpStatus']=p.get('status')
            except Exception as error:
                details[bid]=normalized_batch(active[bid]);plans[bid]={'plans':[]};audit[bid]={'error':type(error).__name__}
            done+=1
            if done%50==0 or done==len(active):
                write('active-batches.json',details);write('batch-plans.json',plans);write('enrichment-audit.json',audit)
                print(f'ENRICH completed={done}/{len(active)} plans={sum(len(v["plans"]) for v in plans.values())}',flush=True)


def cell(value):
    if isinstance(value,(list,dict)):value=json.dumps(value,ensure_ascii=False,default=str)
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')):value="'"+value
    return value


def csv_file(name,rows,fields):
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader()
        for row in rows:writer.writerow({k:cell(row.get(k)) for k in fields})


def report():
    batches={bid:normalized_batch(r) for bid,r in read('listing-batches.json',{}).items() if r['batch'].get('status')=='Active'}
    batches.update(read('active-batches.json',{}))
    plans=read('batch-plans.json',{});audit=read('enrichment-audit.json',{});groups=read('groups.json',{})
    active={bid:r for bid,r in batches.items() if r.get('status')=='Active'}
    batch_rows=[];plan_rows=[];benefits=[]
    for bid,batch in sorted(active.items(),key=lambda x:(str(x[1].get('name')),x[0])):
        available=plans.get(bid,{}).get('plans',[])
        batch_rows.append({**batch,'observedPlanCount':len(available),'detailFetch':audit.get(bid,{}).get('detail'),
                           'plansFetch':audit.get(bid,{}).get('plans')})
        for plan in available:
            plan_rows.append({**plan,'batchId':bid,'batchName':batch.get('name')})
            for label,included in (plan.get('tableItems') or {}).items() if isinstance(plan.get('tableItems'),dict) else []:
                benefits.append({'batchId':bid,'batchName':batch.get('name'),'planId':plan.get('_id'),'planTitle':plan.get('title'),
                                 'benefit':label,'included':included,'sourceObservedAt':plan.get('sourceObservedAt')})
    batch_fields=['_id','name','batchName','slug','status','type','organizationId','countryGroup','language','class','exam','board',
        'startDate','endDate','classEndDate','registrationStartDate','registrationEndDate','courseYear','examYear','mode',
        'isTestingBatch','isCombo','comboItems','fee','planCount','observedPlanCount','description','shortDescription','groups',
        'sourceUrl','sourceObservedAt','detailFetch','plansFetch','approvalStatus']
    csv_file('active-batches.csv',batch_rows,batch_fields)
    csv_file('active-batch-plans.csv',plan_rows,['batchId','batchName','_id','title','status','businessOffering','type','total','price',
        'priceAfterDiscount','discount','currency','tax','itemsTotal','marketingCutPrice','duration','durationType','tillDate','itemsIncluded',
        'offerings','sourceUrl','sourceObservedAt'])
    csv_file('plan-benefits.csv',benefits,['batchId','batchName','planId','planTitle','benefit','included','sourceObservedAt'])
    csv_file('category-coverage.csv',list(groups.values()),['id','name','pageSlug','expected','rowsObserved','uniqueIds','limit','missingPages','completeByReportedCount'])
    discover=read('discovery.json',{});collection=read('collection-audit.json',{})
    summary={'scope':'PW public website catalog reachable through published sitemaps/navigation and frontend-declared public APIs',
        'allDatabaseBatchesGuaranteed':False,'activeDefinition':'explicit status == Active; no inferred date/eligibility rule',
        'activeBatches':len(active),'plans':len(plan_rows),'benefitRows':len(benefits),
        'testingBatchesFlagged':sum(r.get('isTestingBatch') is True for r in active.values()),
        'listingPages':len(discover.get('listingPages',[])),'categoryQueries':len(discover.get('categories',{})),
        'groups':len(groups),'groupsCompleteByReportedCount':sum(g['completeByReportedCount'] for g in groups.values()),
        'discoveryErrors':len(discover.get('errors',[])),'collectionErrors':len(collection.get('errors',[])),
        'detailBatchesFetched':sum(a.get('detail')=='ok' for a in audit.values()),'planBatchesFetched':sum(a.get('plans')=='ok' for a in audit.values()),
        'detailBatchesNotFetched':sum(bid not in audit for bid in active),'planBatchesNotFetched':sum(bid not in audit for bid in active),
        'detailFailures':sum(a.get('detail')!='ok' for a in audit.values()),'planFailures':sum(a.get('plans')!='ok' for a in audit.values()),
        'scopeLimitations':['Public catalog is not an inventory of private/unpublished/other-host PW batches.',
            'A current observed snapshot is not historical purchased eligibility.'],
        'sourceObservationStart':min((r['sourceObservedAt'] for r in active.values()),default=None),
        'sourceObservationEnd':max((r['sourceObservedAt'] for r in active.values()),default=None)}
    write('summary.json',summary)
    categories=defaultdict(set)
    for bid,batch in active.items():
        for gid in batch.get('groups',[]):
            category=str(groups.get(gid,{}).get('pageSlug') or '').strip('/').split('/')[0] or 'unknown'
            categories[category].add(bid)
    write('category-counts.json',{key:len(ids) for key,ids in sorted(categories.items())})
    (OUT/'README.md').write_text('# PW public active-batch export\n\n'+json.dumps(summary,indent=2)+'\n\nFiles: active-batches.csv, active-batch-plans.csv, plan-benefits.csv, category-coverage.csv. Detailed JSON and immutable response cache retained locally. No login tokens, no cookies, no paid Apify run, no production import.\n',encoding='utf-8')
    print(json.dumps(summary),flush=True)



def configure(output):
    """Each run must use its own cache; never reuse yesterday's HTTP observations."""
    global OUT, CACHE, next_request
    OUT=Path(output).resolve();CACHE=OUT/'cache'
    CACHE.mkdir(parents=True,exist_ok=True)
    stats.clear();errors.clear();next_request=0.0
