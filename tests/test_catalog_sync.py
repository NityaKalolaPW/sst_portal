import copy
from decimal import Decimal
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from src.catalog_sync import load_snapshot, check_baseline, payload_hash, validate_connection_target, expected_obsolete_listing, preserve_failed_plan, preserve_failed_snapshot, batch_changes, test_series_changes
from src import public_catalog
from src.test_series_details import public_test_page_details


class CatalogSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.now = datetime.now(timezone.utc)
        self.bid = 'a' * 24
        self.org = 'c' * 24
        self.project = 'p' * 20
        env = patch.dict('os.environ',{'SST_PW_ORG_ID':self.org,'SST_SUPABASE_PROJECT_REF':self.project})
        env.start()
        self.addCleanup(env.stop)
        self.data = {
            'discovery.json': {'categories': {'b'*24: ['/synthetic/batches']}, 'errors': [], 'sitemapErrors': [], 'unvisitedListingPaths': []},
            'collection-audit.json': {'errors': [], 'conflicts': []},
            'groups.json': {'b'*24: {'expected': 1, 'limit': 6, 'pages': {'1': {'rows': 1, 'validIds': 1, 'ids': [self.bid]}}}},
            'listing-batches.json': {self.bid: {'batch': {'_id': self.bid, 'name': 'Synthetic batch', 'status': 'Active', 'organizationId': self.org},
                'observedAt': self.now.isoformat(), 'sourceUrl': 'https://api.penpencil.co/gcms-svc/public/batch/list', 'groups': ['b'*24]}}
        }

    def load(self):
        for name, value in self.data.items():
            (self.path/name).write_text(json.dumps(value), encoding='utf-8')
        return load_snapshot(self.path, now=self.now, minimum_groups=1)

    def test_valid_snapshot_preserves_source_and_unknowns(self):
        batches, summary = self.load()
        self.assertEqual(summary['activeBatches'], 1)
        self.assertIsNone(batches[self.bid]['fee']['total'])
        self.assertEqual(batches[self.bid]['status'], 'Active')

    def test_listing_replaces_only_the_inconsistent_group_with_fresh_pages(self):
        gid, parent = 'b'*24, 'c'*24
        ids = [self.bid, 'd'*24, 'e'*24]
        discovery = self.data['discovery.json']
        discovery['categories'][parent] = ['/synthetic-parent/batches']
        (self.path/'discovery.json').write_text(json.dumps(discovery), encoding='utf-8')
        requests = []
        def response(url, cache_response=True):
            query = parse_qs(urlsplit(url).query)
            category, page = query['categoryId'][0], int(query['page'][0])
            requests.append((category,page,cache_response))
            if category == parent:
                count, bid = 4, 'f'*24
            elif cache_response:
                count, bid = 2, ids[0]  # An upstream reorder delivered the same row twice.
            else:
                count, bid = 3, ids[page-1]
            batch = {'_id':bid, 'name':bid, 'status':'Active', 'organizationId':self.org}
            return [{'id':gid, 'paginate':{'limit':1,'totalCount':count}, 'batches':[{'batchId':batch}]}], {
                'url':url,'observedAt':self.now.isoformat()}
        with patch.object(public_catalog,'OUT',self.path), patch.object(public_catalog,'errors',[]), \
             patch.object(public_catalog,'api',side_effect=response):
            public_catalog.collect()
        batches, summary = load_snapshot(self.path, minimum_groups=1)
        self.assertEqual(set(batches),set(ids))
        self.assertEqual(summary['recoveredGroups'],1)
        self.assertEqual([request[:2] for request in requests if not request[2]],[(gid,1),(gid,2),(gid,3)])

    def test_listing_allows_stable_distinct_priorities_but_rejects_a_repeated_page(self):
        gid = 'b'*24
        (self.path/'discovery.json').write_text(json.dumps(self.data['discovery.json']), encoding='utf-8')
        for second_priority in (20, 10):
            with self.subTest(second_priority=second_priority):
                def response(url, cache_response=True):
                    page = int(parse_qs(urlsplit(url).query)['page'][0])
                    batch = {'_id':self.bid,'name':'Synthetic batch','status':'Active','organizationId':self.org}
                    return [{'id':gid,'paginate':{'limit':1,'totalCount':2},'batches':[
                        {'batchId':batch,'priority':10 if page == 1 else second_priority}
                    ]}], {'url':url,'observedAt':self.now.isoformat()}
                with patch.object(public_catalog,'OUT',self.path), patch.object(public_catalog,'errors',[]), \
                     patch.object(public_catalog,'api',side_effect=response):
                    public_catalog.collect()
                if second_priority != 10:
                    batches, summary = load_snapshot(self.path, minimum_groups=1)
                    self.assertEqual(set(batches),{self.bid})
                    self.assertEqual(summary['duplicateListingRows'],1)
                else:
                    with self.assertRaisesRegex(ValueError,'Source count mismatch or repeated page'):
                        load_snapshot(self.path, minimum_groups=1)

    def test_plan_fetch_retains_prices_and_notes_and_marks_invalid_identity(self):
        other = 'b'*24
        def response(url):
            if self.bid in url:
                return {'plans':[{'_id':'synthetic-plan','batchId':self.bid,'title':'Plan',
                    'total':Decimal('2199.20'),'price':6000,'tableItems':[{'item':'Notes','enabled':True}],
                    'descriptionPointers':['Synthetic note']}], 'comparisonTable':{'label':'Synthetic'}}, {'observedAt':self.now.isoformat()}
            return {'plans':[{'batchId':self.bid}]}, {'observedAt':self.now.isoformat()}
        with patch.object(public_catalog, 'api', side_effect=response):
            data = public_catalog.collect_plan_snapshots([self.bid, other])
        self.assertEqual(data[self.bid]['status'], 'ok')
        self.assertEqual(data[self.bid]['plans'][0]['total'], '2199.20')
        self.assertEqual(data[self.bid]['plans'][0]['descriptionPointers'], ['Synthetic note'])
        self.assertEqual(data[self.bid]['plans'][0]['tableItems'][0]['item'], 'Notes')
        self.assertEqual(data[other]['status'], 'unavailable')
        self.assertNotIn('plans', data[other])

    def test_failed_plan_fetch_keeps_old_snapshot_and_changes_are_detected(self):
        old = {'planSnapshot':{'status':'ok','observedAt':'old','plans':[{'title':'Plan','total':'100'}]}}
        failed = {'planSnapshot':{'status':'unavailable'}}
        retained, stale = preserve_failed_plan(failed, old)
        self.assertTrue(stale)
        self.assertEqual(retained['planSnapshot']['status'], 'stale')
        self.assertEqual(retained['planSnapshot']['plans'][0]['total'], '100')
        self.assertEqual(retained['planSnapshot']['observedAt'], 'old')
        self.assertEqual(preserve_failed_plan(failed, {})[0], failed)
        fresh = copy.deepcopy(old)
        fresh['planSnapshot']['observedAt'] = 'new'
        self.assertEqual(payload_hash(old), payload_hash(fresh))
        fresh['planSnapshot']['plans'][0]['total'] = '125'
        self.assertNotEqual(payload_hash(old), payload_hash(fresh))
        fresh['planSnapshot']['plans'][0]['total'] = '100'
        fresh['planSnapshot']['plans'][0]['descriptionPointers'] = ['Changed note']
        self.assertNotEqual(payload_hash(old), payload_hash(fresh))

    def test_detail_identity_and_failed_refresh_preserves_old_data(self):
        other='b'*24
        def response(url, *, cache_response):
            self.assertFalse(cache_response)
            bid=self.bid if self.bid in url else other
            identity=bid if bid==self.bid else self.bid
            return {'_id':identity,'name':'Synthetic','description':'<p>Source note</p>'}, {'observedAt':self.now.isoformat(),'url':url}
        with patch.object(public_catalog,'api',side_effect=response):
            results=public_catalog.collect_detail_snapshots([self.bid,other])
        self.assertEqual(results[self.bid]['data']['description'],'Source note')
        self.assertEqual(results[other]['status'],'unavailable')
        prior={'detailSnapshot':results[self.bid]}
        current={'detailSnapshot':{'status':'unavailable'}}
        retained, stale=preserve_failed_snapshot(current,prior,'detailSnapshot','data',dict)
        self.assertTrue(stale)
        self.assertEqual(retained['detailSnapshot']['data']['description'],'Source note')
        fresh=copy.deepcopy(prior)
        fresh['detailSnapshot']['observedAt']='new'
        fresh['detailSnapshot']['data']['sourceObservedAt']='new'
        self.assertEqual(payload_hash(prior),payload_hash(fresh))
        fresh['detailSnapshot']['data']['description']='Changed note'
        self.assertNotEqual(payload_hash(prior),payload_hash(fresh))

    def test_subject_sections_only_include_public_teacher_and_schedule_fields(self):
        data={'subjects':[{'subject':'Physics','teacherIds':[{'firstName':'Asha','lastName':'Shah',
            'subject':'Physics','email':'private@example.test'}],
            'schedules':[{'day':'Monday','startTime':'10:00','meetingPassword':'private'}]}]}
        sections=public_catalog.public_subject_sections(data)
        self.assertEqual(sections['subjects'][0]['teachers'],[{'name':'Asha Shah','subject':'Physics'}])
        self.assertEqual(sections['subjects'][0]['schedules'],[{'day':'Monday','startTime':'10:00'}])
        self.assertNotIn('private',json.dumps(sections))

    def test_subject_sections_project_public_faculty_names_and_lecture_counts(self):
        data={'batchSubjects':[{'subjectName':'Physics','lectureCount':17,
            'teachers':[{'name':'Pawan Kumar Pandey Sir','email':'private@example.test'}]}],
            'batchDescriptionSchedules':[{'description':'Two classes per day','password':'private'}]}
        sections=public_catalog.public_subject_sections(data)
        self.assertEqual(sections['subjects'][0]['name'],'Physics')
        self.assertEqual(sections['subjects'][0]['lectureCount'],17)
        self.assertEqual(sections['subjects'][0]['teachers'],[{'name':'Pawan Kumar Pandey Sir','subject':'Physics'}])
        self.assertEqual(sections['schedules'],[{'description':'Two classes per day'}])
        self.assertNotIn('private',json.dumps(sections))

    def test_description_keeps_safe_https_links_for_the_portal(self):
        html='<p>Open <a href="https://tracker360.pw.live/">Tracker 360</a></p><a href="javascript:alert(1)">bad</a>'
        self.assertEqual(public_catalog.description_links(html),[
            {'label':'Tracker 360','url':'https://tracker360.pw.live/'}])

    def test_description_preserves_public_rows_without_scripts_or_styles(self):
        markup = '<style>.row{color:red}</style><div><strong>Validity:</strong> June</div><ul><li>Exam guidance</li><li>Subjects: Physics</li></ul><script>private()</script>'
        self.assertEqual(public_catalog.description_blocks(markup),
                         ['Validity: June', 'Exam guidance', 'Subjects: Physics'])

    def test_test_series_projects_public_items_without_private_links_or_source_metadata(self):
        base = public_catalog.SITE + '/test-series/exams'
        hub = public_catalog.SITE + '/neet/test-series'
        class_url = public_catalog.SITE + '/neet/class-11/test-series'
        root = public_catalog.SITE + '/test-series'
        html = '<a href="/test-series/exams?tags=neet-test-series"></a><a href="/study-v2/test-series-v2"></a>'
        root_html = '<a href="/study-v2/test-series"></a>'
        listing = [{'slug':'/test-series/exams/sample-neet', 'name':'Sample NEET Series',
                    'categoryId':'synthetic', 'createdBy':'private',
                    'config':{'meta':{'description':'Sample resource summary'}}},
                   {'slug':'/study-v2/test-series-v2', 'name':'Private', 'categoryId':'synthetic'}]
        card = {'planId':'a'*24,'name':'Sample Pass','price':1999,'postDiscountPrice':999,
                'duration':12,'durationType':'Month','cohortId':'synthetic-cohort',
                'offerings':[{'text':'Mock tests','subText':'Sample detail','internal':'private'}]}
        hub_page = [{'testPassCards':{'success':True,'data':[card]},'tabsData':[
            {'displayName':'Class 11','pageSlug':'/neet/class-11','cohortIds':[{'cohortId':'synthetic-cohort'}]}
        ]}]
        detail_html = '<div class="break-words html-content"><h2>Test Format</h2><p>Online mock tests.</p></div>'
        def get(url, *, cache_response):
            self.assertFalse(cache_response)
            pages = {public_catalog.SITE+'/robots.txt':'User-agent: *\nDisallow: /study-v2/',
                     base:html, base+'?tags=neet-test-series':html, root:root_html, hub:'exam-hub',
                     base+'/sample-neet':detail_html, class_url:detail_html}
            return pages[url].encode(), {'finalUrl':url, 'observedAt':self.now.isoformat()}
        flight = {root_html:[{'testPassCardsV2':[card]}], html:[listing], 'exam-hub':hub_page, detail_html:[]}
        with patch.object(public_catalog,'get',side_effect=get), \
             patch.object(public_catalog,'PRIMARY_TEST_SERIES_HUBS',('/neet/test-series',)), \
             patch.object(public_catalog,'flight_nodes',side_effect=flight.__getitem__), \
             patch('src.test_series_details.flight_nodes',side_effect=flight.__getitem__):
            snapshot = public_catalog.collect_test_series()
        self.assertEqual(snapshot['items'], [{'name':'Sample NEET Series','kind':'resource',
            'sourceUrl':base+'/sample-neet','categories':['NEET TEST SERIES'],'summary':'Sample resource summary'},
            {'name':'Sample Pass','kind':'pass','key':'a'*24,'sourceUrl':class_url,'overviewUrl':hub,
             'exam':'NEET','audience':'Class 11','categories':['Real Test Pass'],'price':1999,
             'postDiscountPrice':999,'duration':12,'durationType':'month',
             'offerings':[{'title':'Mock tests','detail':'Sample detail'}]}])
        self.assertEqual(set(snapshot['pageDetails']), {base+'/sample-neet',class_url})
        self.assertEqual(snapshot['detailFailures'],[hub])

    def test_test_series_page_extracts_comparison_faqs_and_filters_practice_content(self):
        html = '''<div class="break-words html-content">
          <h2>Pass comparison</h2>
          <table><tr><th>Feature</th><th>Standard</th><th>Pro</th></tr>
            <tr><td>Offline tests</td><td>Included</td><td>Included</td></tr>
            <tr><td>Price</td><td>₹___</td><td>₹___</td></tr></table>
          <h2>Questions with answers</h2><p>Example answer key text</p>
          <h2>Pro Rankers Kit</h2><ul><li>Formula sheet</li><li>Practice booklet</li></ul>
          <h2>Test format</h2><p>Offline CBT</p>
        </div><footer><p>Unrelated text</p></footer>'''
        faq = {'@type':'FAQPage','mainEntity':[{'name':'Where are tests held?',
                'acceptedAnswer':{'text':'At the listed centres.'}}]}
        with patch('src.test_series_details.flight_nodes',return_value=[faq]):
            data = public_test_page_details(html)
        self.assertEqual(data['tables'][0]['rows'],[['Offline tests','Included','Included']])
        self.assertEqual(data['faqs'][0]['answer'],'At the listed centres.')
        self.assertEqual([section['title'] for section in data['sections']], ['Pro Rankers Kit','Test format'])
        self.assertNotIn('Example answer key',json.dumps(data))

    def test_test_series_source_expansion_does_not_create_new_pass_alerts(self):
        url = 'https://www.pw.live/test-series'
        old = {'status':'ok','includesPasses':True,'items':[
            {'key':'one','name':'Synthetic pass','sourceUrl':url,'postDiscountPrice':200}]}
        new = {'status':'ok','includesPasses':True,'formatVersion':2,'items':[
            {'key':'one','name':'Synthetic pass','sourceUrl':url,'postDiscountPrice':250,'exam':'NEET'},
            {'key':'two','name':'Another pass','sourceUrl':url,'exam':'NEET'}]}
        alerts = test_series_changes(old,new)
        self.assertEqual([alert['key'] for alert in alerts],['one'])
        self.assertEqual([change['field'] for change in alerts[0]['changes']],['postDiscountPrice'])

    def test_daily_alerts_show_field_values_for_lecture_count_and_series_price(self):
        detail = {'detailSnapshot':{'status':'ok','data':{},'sections':{
            'subjects':[{'name':'Physics','lectureCount':4}]}}}
        changed = copy.deepcopy(detail)
        changed['detailSnapshot']['sections']['subjects'][0]['lectureCount'] = 5
        lecture = batch_changes(detail, changed)[0]
        self.assertEqual((lecture['field'],lecture['before']['value'],lecture['after']['value']),
                         ('details.sections.subjects.Physics.lectureCount',4,5))
        series = {'status':'ok','items':[{'name':'Synthetic series','sourceUrl':'https://example.test/series','price':200}]}
        updated = copy.deepcopy(series)
        updated['items'][0]['price'] = 250
        self.assertEqual(test_series_changes(None, series), [])
        self.assertEqual(test_series_changes(series, {'status':'unavailable'}), [])
        alert = test_series_changes(series,updated)[0]['changes'][0]
        self.assertEqual((alert['field'],alert['before']['value'],alert['after']['value']),('price',200,250))

    def test_free_content_projects_titles_without_sensitive_or_video_urls(self):
        demo=[{'topic':'Sample demo','startTime':'2026-01-01T10:00:00Z','meetingPassword':'secret',
               'videoDetails':{'name':'Demo','duration':'01:30','videoUrl':'https://example.test/private'}}]
        with patch.object(public_catalog,'api',return_value=(demo,{'observedAt':self.now.isoformat()})):
            result=public_catalog.collect_free_content_snapshots([self.bid])[self.bid]
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['items'][0]['title'],'Sample demo')
        self.assertEqual(result['items'][0]['duration'],'01:30')
        self.assertNotIn('secret',json.dumps(result))
        self.assertNotIn('example.test',json.dumps(result))

    def test_free_content_raw_response_is_not_cached(self):
        class Response:
            status=200
            url='https://api.penpencil.co/v3/public/batch-service/batch-subject-schedules/batch/' + 'a'*24 + '/demo-videos'
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self,limit): return b'{"success":true,"data":[],"meetingPassword":"synthetic"}'
        with patch.object(public_catalog,'CACHE',self.path), patch.object(public_catalog,'next_request',0), \
             patch.object(public_catalog.opener,'open',return_value=Response()):
            data,_=public_catalog.api(Response.url,cache_response=False)
        self.assertEqual(data,[])
        self.assertEqual(list(self.path.iterdir()),[])

    def test_section_alerts_start_after_baseline_and_ignore_failed_free_fetch(self):
        prior={'name':'Batch','detailSnapshot':{'status':'ok','data':{}},
               'freeContentSnapshot':{'status':'ok','items':[{'title':'Demo'}]}}
        new=copy.deepcopy(prior)
        new['detailSnapshot']['sections']={'subjects':[{'name':'Physics'}]}
        new['freeContentSnapshot']={'status':'unavailable'}
        retained,stale=preserve_failed_snapshot(new,prior,'freeContentSnapshot','items',list)
        self.assertTrue(stale)
        self.assertEqual(batch_changes(prior,retained),[])
        after=copy.deepcopy(new)
        after['freeContentSnapshot']={'status':'ok','items':[{'title':'New demo'}]}
        self.assertEqual(batch_changes(retained,after)[0]['field'],'freeContent')

    def test_about_layout_does_not_create_a_catalog_change(self):
        before = {'detailSnapshot': {'status':'ok', 'data':{}, 'sections':{'subjects':[]}}}
        after = copy.deepcopy(before)
        after['detailSnapshot']['sections']['descriptionBlocks'] = [['Validity: June']]
        self.assertEqual(payload_hash(before), payload_hash(after))
        self.assertEqual(batch_changes(before, after), [])

    def test_alerts_capture_plan_price_notes_and_listing_changes(self):
        before={'name':'Batch','sourceObservedAt':'yesterday','fee':{'total':100},
            'planSnapshot':{'status':'ok','observedAt':'old','plans':[{'_id':'plan1','total':100,'descriptionPointers':['old note']}]}}
        after=copy.deepcopy(before)
        after['sourceObservedAt']='today'
        after['fee']['total']=120
        after['planSnapshot']['observedAt']='new'
        after['planSnapshot']['plans'][0]['total']=120
        after['planSnapshot']['plans'][0]['descriptionPointers']=['new note']
        changes=batch_changes(before,after)
        self.assertEqual({x['field'] for x in changes},{'fee.total','plans.plan1.total','plans.plan1.descriptionPointers'})
        price=next(x for x in changes if x['field']=='plans.plan1.total')
        self.assertEqual(price['before']['value'],100)
        self.assertEqual(price['after']['value'],120)

    def test_failed_or_first_observation_does_not_imply_a_plan_change(self):
        before={'name':'Batch','planSnapshot':{'status':'ok','plans':[{'_id':'p','total':100}]}}
        failed={'name':'Batch','planSnapshot':{'status':'unavailable'}}
        retained,_=preserve_failed_plan(failed,before)
        self.assertEqual(batch_changes(before,retained),[])
        self.assertEqual(batch_changes({'name':'Batch'},before),[])
        future={'name':'Batch','planSnapshot':{'status':'ok','plans':[{'_id':'p','total':125}]}}
        self.assertEqual(batch_changes(retained,future)[0]['field'],'plans.p.total')

    def test_alerts_ignore_observation_time_and_plan_order(self):
        before={'name':'Batch','groups':['a','b'], 'planSnapshot':{'status':'ok','observedAt':'old',
            'plans':[{'_id':'a','total':100},{'_id':'b','total':200}]}}
        after=copy.deepcopy(before)
        after['groups'].reverse()
        after['planSnapshot']['plans'].reverse()
        after['planSnapshot']['observedAt']='new'
        self.assertEqual(batch_changes(before,after),[])

    def test_long_alert_values_are_labelled_truncated(self):
        changes=batch_changes({'name':'Batch','description':'old'}, {'name':'Batch','description':'x'*3000})
        self.assertTrue(changes[0]['after']['truncated'])
        self.assertLessEqual(len(changes[0]['after']['value']),2000)

    def test_incomplete_pages_or_duplicate_pages_rejected(self):
        group = self.data['groups.json']['b'*24]
        group['expected'] = 7
        with self.assertRaises(ValueError): self.load()
        group.update(expected=2, pages={'1': {'rows': 2, 'validIds': 2, 'ids': [self.bid, self.bid]}})
        with self.assertRaises(ValueError): self.load()

    def test_source_failure_and_identity_conflict_rejected(self):
        for key in ('errors', 'conflicts'):
            self.data['collection-audit.json'][key] = [{}]
            with self.assertRaises(ValueError): self.load()
            self.data['collection-audit.json'][key] = []
        self.data['discovery.json']['errors'] = [{'item': 'https://www.pw.live/new/batches', 'error': 'HTTPError', 'status': 503}]
        with self.assertRaises(ValueError): self.load()

    def test_dead_sitemap_paths_and_known_school_redirects_are_warnings(self):
        warnings = [
            {'item':'https://www.pw.live/kerala-board/class-12/batches','error':'HTTPError','status':404},
            {'item':'https://www.pw.live/school-prep/class-11/batches','error':'ValueError','status':None},
        ]
        self.data['discovery.json']['errors'] = warnings
        _, summary = self.load()
        self.assertEqual(summary['discoveryWarnings'], warnings)
        for error in (
            {'item':'https://www.pw.live/neet/batches','error':'HTTPError','status':503},
            {'item':'https://www.pw.live/private','error':'ValueError','status':None},
        ):
            self.assertFalse(expected_obsolete_listing(error))

    def test_stale_wrong_org_and_empty_catalog_rejected(self):
        record = self.data['listing-batches.json'][self.bid]
        record['observedAt'] = (self.now-timedelta(days=2)).isoformat()
        with self.assertRaises(ValueError): self.load()
        record['observedAt'] = self.now.isoformat()
        record['batch']['organizationId'] = 'other'
        with self.assertRaises(ValueError): self.load()
        record['batch'].update(organizationId=self.org, status='Inactive')
        with self.assertRaises(ValueError): self.load()

    def test_baseline_blocks_mass_coverage_drop(self):
        before = {'activeBatches': 100, 'groups': 20, 'categoryQueries': 30}
        check_baseline(before, None)
        for key in before:
            after = dict(before);after[key] = 1
            with self.assertRaises(ValueError): check_baseline(after, before)

    def test_content_hash_ignores_observation_time_but_detects_price(self):
        a = {'name': 'Synthetic', 'fee': {'total': '100.25'}, 'sourceObservedAt': 'a', 'sourceUrl': 'a', 'groups': ['a','b']}
        b = copy.deepcopy(a);b.update(sourceObservedAt='b', sourceUrl='b', groups=['b','a'])
        self.assertEqual(payload_hash(a), payload_hash(b))
        b['fee']['total'] = '101.25'
        self.assertNotEqual(payload_hash(a), payload_hash(b))

    def test_rejects_admin_or_unrelated_connection_before_connecting(self):
        for user,host in [('postgres',f'db.{self.project}.supabase.co'),('sst_connect_runtime','unrelated.invalid'),('sst_connect_runtime.otherproject','aws-0.example.pooler.supabase.com')]:
            with self.assertRaises(ValueError): validate_connection_target(user,host)
        validate_connection_target(f'sst_connect_runtime.{self.project}','aws-0.example.pooler.supabase.com')

    def test_crawler_rejects_missing_environment_and_accepts_public_apex(self):
        with patch.dict('os.environ',{},clear=True):
            with self.assertRaisesRegex(ValueError,'SST_PW_ORG_ID'):
                self.load()
            with self.assertRaisesRegex(ValueError,'SST_SUPABASE_PROJECT_REF'):
                validate_connection_target('sst_connect_runtime','db.example.supabase.co')
        url = 'https://pw.live/neet/batches'
        self.assertEqual(public_catalog.safe_url(url),url)
        self.assertEqual(public_catalog.normalize_site_url(url),'https://www.pw.live/neet/batches')

    def test_reordered_schedule_and_demo_records_do_not_flag_changes(self):
        old = {'detailSnapshot':{'status':'ok','data':{},'sections':{'subjects':[
            {'name':'Physics','teachers':[],'schedules':[{'day':'Monday'},{'day':'Tuesday'}]}]}},
            'freeContentSnapshot':{'status':'ok','items':[{'title':'A'},{'title':'B'}]}}
        new = copy.deepcopy(old)
        new['detailSnapshot']['sections']['subjects'][0]['schedules'].reverse()
        new['freeContentSnapshot']['items'].reverse()
        self.assertEqual(batch_changes(old,new),[])
        self.assertEqual(payload_hash(old),payload_hash(new))

    def test_private_and_external_urls_are_rejected(self):
        for url in ('https://example.com/x', 'https://www.pw.live/study/batches/private', 'http://www.pw.live/neet/batches'):
            with self.assertRaises(ValueError): public_catalog.safe_url(url)


if __name__ == '__main__':
    unittest.main()
