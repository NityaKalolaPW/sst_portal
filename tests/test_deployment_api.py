from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment.backend import Api
from src.announcements import AnnouncementStore


class Store(AnnouncementStore):
    def directory(self):
        return {'schemaVersion':1,'state':'not_imported','forms':[],'escalations':[]}


class DeploymentApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.temp.name)/'synthetic.sqlite3')
        self.origin='https://synthetic-workspace.example'
        self.secret='synthetic-proxy-secret-not-for-real-use'
        self.app=Api(self.store,self.origin,self.secret)

    def tearDown(self):
        self.temp.cleanup()

    def request(self,path,body=None,cookie=None,overrides=None):
        payload=json.dumps(body).encode() if body is not None else b''
        env={'PATH_INFO':path.split('?')[0],'QUERY_STRING':path.partition('?')[2],
             'REQUEST_METHOD':'POST' if body is not None else 'GET','HTTP_X_SST_PROXY_SECRET':self.secret,
             'HTTP_ORIGIN':self.origin,'HTTP_X_SST_REQUEST':'1','CONTENT_TYPE':'application/json',
             'CONTENT_LENGTH':str(len(payload)),'wsgi.input':BytesIO(payload),'HTTP_COOKIE':cookie or ''}
        env.update(overrides or {})
        response={}
        def start(status,headers):
            response.update(status=int(status.split()[0]),headers=dict(headers))
        data=b''.join(self.app(env,start))
        return response['status'],response['headers'],json.loads(data)

    def login(self,name,role):
        session = self.store.redeem(self.store.invite(name,role))
        return '__Host-sst_session=' + session

    def test_proxy_boundary_origin_and_protected_directory(self):
        self.assertEqual(self.request('/healthz',overrides={'HTTP_X_SST_PROXY_SECRET':''})[0],200)
        self.assertEqual(self.request('/api/directory',overrides={'HTTP_X_SST_PROXY_SECRET':''})[0],403)
        self.assertEqual(self.request('/api/directory')[0],401)
        self.assertEqual(self.request('/api/logout',{},overrides={'HTTP_ORIGIN':'https://untrusted.example'})[0],403)
        self.assertEqual(self.request('/api/logout',{},overrides={'HTTP_X_SST_REQUEST':''})[0],403)
        agent=self.login('Synthetic agent','agent')
        self.assertEqual(self.request('/api/directory',cookie=agent)[0],200)

    def test_batch_details_require_session_and_return_public_plan_snapshot(self):
        batch_id='a'*24
        self.assertEqual(self.request('/api/batches/detail?id='+batch_id)[0],401)
        agent=self.login('Synthetic agent','agent')
        synthetic={'batchId':batch_id,'name':'Synthetic batch','changedAt':None,
            'planSnapshot':{'status':'ok','plans':[{'title':'Plan','total':'100','notes':['Synthetic']} ]}}
        with patch.object(self.store,'catalog_batch_detail',return_value=synthetic,create=True):
            status, _, body = self.request('/api/batches/detail?id='+batch_id,cookie=agent)
            self.assertEqual(status,200)
            self.assertEqual(body['planSnapshot']['plans'][0]['notes'],['Synthetic'])
        with patch.object(self.store,'catalog_batch_detail',return_value=None,create=True):
            self.assertEqual(self.request('/api/batches/detail?id='+batch_id,cookie=agent)[0],404)

    def test_batch_alerts_are_only_available_to_authenticated_users(self):
        self.assertEqual(self.request('/api/catalog/alerts')[0],401)
        agent=self.login('Synthetic agent','agent')
        with patch.object(self.store,'catalog_alerts',return_value={'items':[{'batchName':'Synthetic','kind':'changed','changes':[]}],'nextOffset':None},create=True) as get_alerts:
            status,_,body=self.request('/api/catalog/alerts?offset=20',cookie=agent)
        self.assertEqual(status,200)
        self.assertEqual(body['items'][0]['batchName'],'Synthetic')
        get_alerts.assert_called_once_with(20)

    def test_broadcast_read_state_and_retry_through_wsgi(self):
        admin=self.login('Synthetic admin','admin')
        one=self.login('Synthetic one','agent')
        two=self.login('Synthetic two','agent')
        body={'title':'Synthetic issue','body':'Synthetic details','requestKey':'synthetic-deploy-request-001'}
        self.assertEqual(self.request('/api/issues',body,one)[0],403)
        result=self.request('/api/issues',body,admin)
        self.assertEqual(result[0],201)
        self.assertEqual(self.request('/api/issues',body,admin)[2]['id'],result[2]['id'])
        for agent in (one,two):
            self.assertEqual(self.request('/api/issues',cookie=agent)[2]['unreadCount'],1)
        self.assertEqual(self.request('/api/issues/read',{'issueId':result[2]['id']},one)[0],200)
        self.assertEqual(self.request('/api/issues',cookie=one)[2]['unreadCount'],0)
        self.assertEqual(self.request('/api/issues',cookie=two)[2]['unreadCount'],1)
        self.assertEqual(self.request('/api/logout',{},one)[0],200)
        self.assertEqual(self.request('/api/issues',cookie=one)[0],401)

    def test_hosted_invite_routes_are_removed_and_admin_reads_require_admin(self):
        admin=self.login('Synthetic admin','admin')
        agent=self.login('Synthetic agent','agent')
        self.assertEqual(self.request('/api/users',cookie=agent)[0],403)
        self.assertEqual(self.request('/api/users/access',{'name':'Denied'},admin)[0],404)
        self.assertEqual(self.request('/api/access',{'token':'synthetic'})[0],404)
        owner=self.request('/api/users',cookie=admin)[2]['users'][0]
        self.assertEqual(self.request('/api/users/status',{'userId':owner['id'],'active':False},agent)[0],403)

    def test_directory_allowlist_removes_nested_unpublished_fields(self):
        agent=self.login('Synthetic agent','agent')
        value={'forms':[{'kind':'form','status':'source_consistent','name':'Published form',
            'purpose':'Synthetic purpose','secret':'hidden','source':{'tab':'Public','secret':'hidden'},
            'tracker':{'title':'Tracker','unpublished':'hidden'}}],
            'escalations':[{'status':'source_consistent','contacts':[{'role':'L1','value':{
                'text':'Synthetic name','emails':['synthetic@example.test',{'secret':'hidden'}],'student':'hidden'}}]}],
            'student':'hidden'}
        with patch.object(self.store,'directory',return_value=value):
            status,_,body=self.request('/api/directory',cookie=agent)
        self.assertEqual(status,200)
        self.assertEqual(body['forms'][0]['tracker'],{'title':'Tracker'})
        self.assertEqual(body['escalations'][0]['contacts'][0]['value']['emails'],['synthetic@example.test'])
        self.assertNotIn('hidden',json.dumps(body))

    def test_body_limits_configuration_and_private_error_messages(self):
        self.assertEqual(self.request('/api/logout',{},overrides={'CONTENT_LENGTH':'70000'})[0],413)
        self.assertEqual(self.request('/api/logout',{},overrides={'CONTENT_TYPE':'text/plain'})[0],415)
        self.assertEqual(self.request('/api/logout',{},overrides={'wsgi.input':BytesIO(b'invalid')})[0],400)
        self.assertEqual(self.request('/api/session',overrides={'REQUEST_METHOD':'DELETE'})[0],405)
        admin=self.login('Synthetic admin','admin')
        with patch.object(self.store,'directory',side_effect=RuntimeError('synthetic-private-db-credential')), \
             self.assertLogs('deployment.backend',level='WARNING') as logs:
            response=self.request('/api/directory?student=hidden-query',cookie=admin)
            self.assertEqual(response[0],503)
            self.assertNotIn('synthetic-private-db-credential',str(response))
        event=json.loads(logs.records[0].getMessage())
        self.assertEqual(event['route'],'/api/directory')
        self.assertEqual(event['exception'],'RuntimeError')
        self.assertEqual(event['requestId'],response[1]['X-Request-Id'])
        self.assertNotIn('hidden-query',str(event))
        self.assertNotIn('synthetic-private-db-credential',str(event))
        self.assertNotIn(admin,str(event))
        with self.assertRaises(ValueError):
            Api(self.store,'http://insecure.example',self.secret)
        with self.assertRaises(ValueError):
            Api(self.store,'https://synthetic:private@workspace.example',self.secret)
        with self.assertRaises(ValueError):
            Api(self.store,self.origin,'short')
