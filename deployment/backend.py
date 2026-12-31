"""Render WSGI entry point; Vercel is the single browser origin."""
from http import HTTPStatus
from http.cookies import SimpleCookie, CookieError
import json
import logging
import os
import secrets
from threading import Lock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from src.announcements import AccessError
from src.directory import public_directory
from deployment.google_login import GoogleDomainDenied, GoogleLogin


LOG = logging.getLogger(__name__)
ROUTES = frozenset({
    '/healthz', '/api/auth/config', '/api/auth/google/start', '/api/auth/google/complete',
    '/api/session', '/api/logout', '/api/directory', '/api/batches', '/api/batches/detail',
    '/api/test-series', '/api/catalog/status', '/api/catalog/alerts', '/api/issues', '/api/issues/read',
    '/api/users', '/api/users/status',
})
SESSION_FLAGS = 'Path=/; HttpOnly; Secure; SameSite=Lax'


def log_event(env, request_id, status, event, exception=None):
    method, route = env.get('REQUEST_METHOD'), env.get('PATH_INFO')
    LOG.warning('%s', json.dumps({
        'event':event, 'requestId':request_id,
        'method':method if method in ('GET','POST','HEAD','OPTIONS') else 'other',
        'route':route if route in ROUTES else 'unmatched',
        'status':status, 'exception':type(exception).__name__ if exception else None,
    }))


class Api:
    def __init__(self, store, public_origin, proxy_secret, google_login=None):
        parsed = urlsplit(public_origin)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ('','/') or parsed.query or parsed.fragment:
            raise ValueError('PUBLIC_APP_ORIGIN must be the exact HTTPS Vercel origin')
        if not isinstance(proxy_secret, str) or len(proxy_secret) < 32:
            raise ValueError('SST_PROXY_SECRET must be at least 32 characters')
        self.store, self.origin, self.proxy_secret = store, public_origin.rstrip('/'), proxy_secret
        self.google_login = google_login

    def __call__(self, env, start_response):
        headers = [('Content-Type','application/json; charset=utf-8'),('Cache-Control','no-store'),
                   ('X-Content-Type-Options','nosniff'),('Referrer-Policy','no-referrer')]
        request_id = uuid4().hex
        headers.append(('X-Request-Id', request_id))
        path, method = env.get('PATH_INFO',''), env.get('REQUEST_METHOD','GET')
        def finish(code, body, exception=None, event='request_failed'):
            if code >= 400 or exception:
                log_event(env, request_id, code, event, exception)
            data = json.dumps(body,ensure_ascii=False).encode('utf-8')
            start_response(f'{code} {HTTPStatus(code).phrase}',headers+[('Content-Length',str(len(data)))])
            return [data]
        if path=='/healthz' and method=='GET':
            return finish(200,{'ok':True})
        if not secrets.compare_digest(env.get('HTTP_X_SST_PROXY_SECRET','').encode(),self.proxy_secret.encode()):
            return finish(403,{'error':'Access through the workspace URL is required'})
        if method not in ('GET','POST'):
            return finish(405,{'error':'Method not supported'})
        if path not in ROUTES:
            return finish(404,{'error':'Not found'})
        try:
            jar=SimpleCookie(env.get('HTTP_COOKIE',''))
            token=jar['__Host-sst_session'].value if '__Host-sst_session' in jar else None
            google_binding=jar['__Host-sst_google'].value if '__Host-sst_google' in jar else None
        except CookieError:
            token=google_binding=None
        try:
            payload={}
            if method=='POST':
                if env.get('HTTP_ORIGIN')!=self.origin or env.get('HTTP_X_SST_REQUEST')!='1':
                    return finish(403,{'error':'Same-origin application request required'})
                content_type=env.get('CONTENT_TYPE','').split(';')[0].strip().lower()
                length=int(env.get('CONTENT_LENGTH') or 0)
                if not 0<length<=65536:
                    return finish(413,{'error':'Request body is missing or too large'})
                raw_body=env['wsgi.input'].read(length)
                if path=='/api/auth/google/complete' and content_type=='application/x-www-form-urlencoded':
                    form=parse_qs(raw_body.decode('utf-8'),keep_blank_values=True,strict_parsing=True,max_num_fields=5)
                    if set(form)!={'credential'} or len(form['credential'])!=1:
                        raise ValueError('Invalid sign-in form')
                    payload={'credential':form['credential'][0]}
                elif path != '/api/auth/google/complete' and content_type=='application/json':
                    payload=json.loads(raw_body)
                else:
                    return finish(415,{'error':'JSON request required'})
                if not isinstance(payload,dict):
                    raise ValueError('JSON object required')
            if path=='/api/auth/config' and method=='GET':
                return finish(200,{'googleEnabled':self.google_login is not None,
                    'googleClientId':self.google_login.client_id if self.google_login else None,'domain':'pw.live'})
            if path in ('/api/auth/google/start','/api/auth/google/complete') and method=='POST':
                if not self.google_login:
                    return finish(503,{'error':'PW Google sign-in is not configured. Contact your workspace administrator.'})
                if path.endswith('/start'):
                    binding,nonce=self.store.start_google_login(google_binding)
                    headers.append(('Set-Cookie',f'__Host-sst_google={binding}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=600'))
                    return finish(200,{'nonce':nonce})
                if not google_binding:
                    self.record_google_denial(env, request_id)
                    headers.append(('Location','/?error=SignInFailed'))
                    return finish(303,{'ok':False}, AccessError(), 'google_login_denied')
                try:
                    identity=self.google_login.identity(payload.get('credential'))
                    session=self.store.google_login(google_binding,identity)
                except AccessError as error:
                    self.store.discard_google_login(google_binding)
                    self.record_google_denial(env, request_id)
                    headers.append(('Set-Cookie','__Host-sst_google=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0'))
                    location='/?error=DomainNotAllowed' if isinstance(error, GoogleDomainDenied) else '/?error=SignInFailed'
                    headers.append(('Location',location))
                    return finish(303,{'ok':False},error,'google_login_denied')
                # The login challenge is one-time and its database row has just
                # been consumed. Let this short-lived browser cookie expire
                # naturally so the proxy only has to forward the session cookie.
                # Some serverless fetch runtimes combine multiple Set-Cookie
                # headers, which can make browsers reject the session cookie.
                headers.append(('Set-Cookie',f'__Host-sst_session={session}; {SESSION_FLAGS}; Max-Age=43200'))
                headers.append(('Location','/?login=complete#updates'))
                return finish(303,{'ok':True})
            if path=='/api/session' and method=='GET':
                # This boolean helps distinguish a browser cookie-delivery
                # problem from a token/session lookup problem without exposing
                # the bearer value or any account data.
                return finish(200,{'user':self.store.user(token),'sessionCookiePresent':bool(token)})
            if path=='/api/logout' and method=='POST':
                self.store.logout(token)
                headers.append(('Set-Cookie',f'__Host-sst_session=; {SESSION_FLAGS}; Max-Age=0'))
                return finish(200,{'ok':True})
            user=self.store.user(token)
            if not user:
                return finish(401,{'error':'Sign in to continue'})
            if path=='/api/directory' and method=='GET':
                return finish(200,public_directory(self.store.directory()))
            if path=='/api/batches' and method=='GET':
                query=parse_qs(env.get('QUERY_STRING',''),max_num_fields=12)
                filters={key:values[0] for key,values in query.items() if key not in ('q','offset','path')}
                return finish(200,self.store.catalog_batches(query.get('q',[''])[0],int(query.get('offset',['0'])[0]),filters=filters))
            if path=='/api/test-series' and method=='GET':
                query=parse_qs(env.get('QUERY_STRING',''))
                return finish(200,self.store.catalog_test_series(query.get('q',[''])[0]))
            if path=='/api/batches/detail' and method=='GET':
                query=parse_qs(env.get('QUERY_STRING',''))
                batch=self.store.catalog_batch_detail(query.get('id',[''])[0])
                if not batch:
                    return finish(404,{'error':'Batch not found in the latest catalog snapshot'})
                batch['changedAt']=batch['changedAt'].isoformat() if batch.get('changedAt') else None
                return finish(200,batch)
            if path=='/api/catalog/status' and method=='GET':
                return finish(200,self.store.catalog_status())
            if path=='/api/catalog/alerts' and method=='GET':
                query=parse_qs(env.get('QUERY_STRING',''))
                return finish(200,self.store.catalog_alerts(int(query.get('offset',['0'])[0])))
            if path=='/api/issues' and method=='GET':
                query=parse_qs(env.get('QUERY_STRING',''))
                before=query.get('before',[None])[0]
                return finish(200,self.store.feed(token,int(before) if before else None,query.get('q',[''])[0],query.get('unread',['0'])[0]=='1'))
            if path=='/api/issues' and method=='POST':
                if user['role']!='admin':
                    return finish(403,{'error':'Only an administrator can publish issues'})
                issue=self.store.publish(token,payload.get('title'),payload.get('body'),payload.get('sourceUrl'),payload.get('requestKey'))
                return finish(201,{'id':issue})
            if path=='/api/issues/read' and method=='POST':
                self.store.mark_read(token,payload.get('issueId'))
                return finish(200,{'ok':True})
            if path=='/api/users' and method=='GET':
                if user['role']!='admin':
                    return finish(403,{'error':'Administrator access required'})
                return finish(200,{'users':self.store.users(),'googleLoginEnabled':self.google_login is not None})
            if path=='/api/users/status' and method=='POST':
                if user['role']!='admin':
                    return finish(403,{'error':'Administrator access required'})
                self.store.set_active(user,payload.get('userId'),payload.get('active'))
                return finish(200,{'ok':True})
            return finish(404,{'error':'Not found'})
        except AccessError as error:
            return finish(401,{'error':'Workspace access could not be verified'},error)
        except (ValueError,TypeError,OverflowError) as error:
            return finish(400,{'error':'Invalid request data'},error)
        except Exception as error:
            # Database credentials, SQL and issue contents never enter public errors.
            return finish(503,{'error':'Workspace service is temporarily unavailable. Please retry.'},error)

    def record_google_denial(self, env, request_id):
        try:
            self.store.audit_google_denied()
        except Exception as error:
            log_event(env, request_id, 503, 'audit_write_failed', error)


_application=None
_application_lock=Lock()


def application(env,start_response):
    global _application
    if _application is None:
        with _application_lock:
            if _application is None:
                try:
                    from deployment.postgres_store import PostgresStore
                    origin = os.environ.get('PUBLIC_APP_ORIGIN','')
                    secret = os.environ.get('SST_PROXY_SECRET','')
                    dsn = os.environ.get('DATABASE_URL','')
                    if not dsn:
                        raise ValueError('Missing database configuration')
                    google = GoogleLogin(os.environ.get('GOOGLE_CLIENT_ID','').strip(),
                                         os.environ.get('GOOGLE_ADMIN_EMAILS',''))
                    app = Api(None, origin, secret, google_login=google)
                    app.store = PostgresStore(dsn, google_admin_emails=google.admin_emails)
                    _application = app
                except Exception as error:
                    request_id = uuid4().hex
                    log_event(env, request_id, 503, 'startup_failed', error)
                    start_response('503 Service Unavailable', [('Content-Type','application/json'),
                                   ('Cache-Control','no-store'), ('X-Request-Id',request_id)])
                    return [b'{"error":"Workspace service is temporarily unavailable. Please retry."}']
    return _application(env,start_response)
