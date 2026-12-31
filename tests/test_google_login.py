from io import BytesIO
import json
from pathlib import Path
import secrets
import tempfile
import time
import unittest
from urllib.parse import urlencode
from unittest.mock import patch

from deployment.backend import Api
from deployment import backend
from deployment.google_login import GoogleLogin, verify_google_token
from src.announcements import AccessError, AnnouncementStore, digest


CLIENT = '123456789-synthetic.apps.googleusercontent.com'
NONCE = 'synthetic-browser-nonce-for-tests'


def claims(**changes):
    return {'iss': 'https://accounts.google.com', 'aud': CLIENT, 'sub': 'synthetic-google-sub',
            'email': 'agent@pw.live', 'email_verified': True, 'hd': 'pw.live',
            'nonce': NONCE, 'name': 'Synthetic PW Agent', **changes}


class GoogleIdentityTests(unittest.TestCase):
    def auth(self, verified=None):
        return GoogleLogin(CLIENT, 'owner@pw.live', verifier=lambda *_: verified if verified is not None else claims())

    def test_pw_agent_and_explicit_admin(self):
        self.assertEqual(self.auth().identity('synthetic-credential-token')['role'], 'agent')
        result = self.auth(claims(email='OWNER@pw.live')).identity('synthetic-credential-token')
        self.assertEqual(result['role'], 'admin')
        self.assertEqual(result['email'], 'owner@pw.live')
        self.assertEqual(result['subject'], 'synthetic-google-sub')

    def test_pw_email_is_trimmed_and_case_normalized(self):
        result = self.auth(claims(email='  NAME@PW.LIVE  ')).identity('synthetic-credential-token')
        self.assertEqual(result['email'], 'name@pw.live')
        self.assertTrue(GoogleLogin.pw_email(' NAME@PW.LIVE '))

    def test_unmanaged_unverified_wrong_domain_audience_or_issuer_rejected(self):
        for change in ({'hd': 'other.example'}, {'email': 'fake@pw.live.attacker.example'},
                       {'email': 'user@pw.live.evil.com'}, {'email': 'user@fake-pw.live'},
                       {'email': 'outsider@gmail.com'}, {'email_verified': False}, {'email_verified': 'true'},
                       {'aud': 'another-client'}, {'iss': 'https://untrusted.example'},
                       {'sub': ''}, {'nonce': None}):
            with self.subTest(change=change), self.assertRaises(AccessError):
                self.auth(claims(**change)).identity('synthetic-credential-token')

    def test_missing_hosted_domain_fails_closed(self):
        from deployment.google_login import GoogleDomainDenied
        for domain in (None, '', 'other.example'):
            with self.subTest(domain=domain), self.assertRaises(GoogleDomainDenied):
                self.auth(claims(hd=domain)).identity('synthetic-credential-token')

    def test_missing_or_null_email_is_rejected_without_crashing(self):
        missing = claims()
        del missing['email']
        for verified in (missing, claims(email=None), claims(email=12)):
            with self.subTest(email=verified.get('email')), self.assertRaises(AccessError):
                self.auth(verified).identity('synthetic-credential-token')
        with self.assertRaises(AccessError):
            GoogleLogin(CLIENT, 'owner@pw.live', verifier=lambda *_: None).identity('synthetic-credential-token')

    def test_invalid_credentials_and_library_failures_do_not_create_identity(self):
        for credential in (None, {}, 'short', 'x' * 16385):
            with self.subTest(type=type(credential)), self.assertRaises(AccessError):
                self.auth().identity(credential)
        with self.assertRaises(AccessError):
            GoogleLogin(CLIENT, 'owner@pw.live', verifier=lambda *_: (_ for _ in ()).throw(ValueError('private-token'))).identity('synthetic-credential-token')

    def test_official_verifier_receives_fixed_audience_and_bounded_transport(self):
        with patch('google.oauth2.id_token.verify_oauth2_token', return_value=claims()) as verify, patch('google.auth.transport.requests.Request') as request:
            self.assertEqual(verify_google_token('synthetic-credential-token', CLIENT), claims())
            self.assertEqual(verify.call_args.kwargs['audience'], CLIENT)
            transport = verify.call_args.args[1]
            transport(url='https://synthetic.example', timeout=999)
            self.assertEqual(request.return_value.call_args.kwargs['timeout'], 8)

    def test_configuration_requires_explicit_pw_admin_and_google_web_client(self):
        for client, admins in (('untrusted', 'owner@pw.live'), (CLIENT, ''), (CLIENT, 'owner@gmail.com'),
                                (CLIENT, 'owner@pw.live.attacker.example')):
            with self.subTest(client=client, admins=admins), self.assertRaises(ValueError):
                GoogleLogin(client, admins)

    def test_invalid_or_missing_render_google_config_returns_sanitized_503(self):
        env = {'PUBLIC_APP_ORIGIN':'https://synthetic.example', 'SST_PROXY_SECRET':'synthetic-gateway-secret-32-characters',
               'DATABASE_URL':'synthetic-not-a-real-database', 'GOOGLE_CLIENT_ID':CLIENT, 'GOOGLE_ADMIN_EMAILS':'owner@pw.live'}
        for key in ('GOOGLE_CLIENT_ID','GOOGLE_ADMIN_EMAILS'):
            for value in (None,'invalid'):
                configured = env.copy()
                if value is None:
                    configured.pop(key)
                else:
                    configured[key] = value
                response = {}
                with self.subTest(key=key,value=value), patch.dict('os.environ',configured,clear=True),                      patch.object(backend,'_application',None), patch('deployment.postgres_store.PostgresStore') as store:
                    body = b''.join(backend.application({},lambda status,headers: response.update(status=status)))
                    store.assert_not_called()
                self.assertTrue(response['status'].startswith('503'))
                self.assertEqual(json.loads(body),{'error':'Workspace service is temporarily unavailable. Please retry.'})


class SyntheticGoogleStore(AnnouncementStore):
    """Transport fixture only; PostgreSQL semantics are verified separately."""
    def __init__(self, path):
        super().__init__(path)
        self.flows, self.identities, self.disabled = {}, {}, set()

    def start_google_login(self, previous=None):
        if previous:
            self.flows.pop(digest(previous), None)
        binding, nonce = secrets.token_urlsafe(32), NONCE
        self.flows[digest(binding)] = (nonce, time.time() + 600)
        return binding, nonce

    def google_login(self, binding, identity):
        flow = self.flows.get(digest(binding))
        if not flow or flow[0] != identity['nonce'] or flow[1] <= time.time():
            raise AccessError('Sign-in expired or already used. Please try again.')
        if identity['subject'] in self.disabled:
            raise AccessError('Your workspace access is disabled.')
        self.flows.pop(digest(binding))
        user_id = self.identities.get(identity['subject'])
        if user_id is None:
            invitation = self.invite(identity['name'], identity['role'])
            session = self.redeem(invitation)
            self.identities[identity['subject']] = self.user(session)['id']
            return session
        return self.redeem(self.invite(user_id=user_id))

    def discard_google_login(self, binding):
        self.flows.pop(digest(binding), None)

    def audit_google_denied(self):
        self.denied = getattr(self,'denied',0) + 1

    def directory(self):
        return {'forms': [], 'escalations': []}


class GoogleTransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = SyntheticGoogleStore(Path(self.temp.name) / 'synthetic.sqlite3')
        self.verified = claims()
        self.auth = GoogleLogin(CLIENT, 'owner@pw.live', verifier=lambda *_: self.verified)
        self.app = Api(self.store, 'https://synthetic.example', 'synthetic-gateway-secret-32-characters', google_login=self.auth)

    def tearDown(self):
        self.temp.cleanup()

    def request(self, path, payload=None, cookie='', **overrides):
        body = json.dumps(payload).encode() if payload is not None else b''
        env = {'PATH_INFO': path, 'REQUEST_METHOD': 'POST' if payload is not None else 'GET',
               'HTTP_X_SST_PROXY_SECRET': self.app.proxy_secret, 'HTTP_ORIGIN': self.app.origin,
               'HTTP_X_SST_REQUEST': '1', 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(body)), 'wsgi.input': BytesIO(body), 'HTTP_COOKIE': cookie}
        env.update(overrides)
        response = {}
        def start(status, headers):
            response.update(status=int(status.split()[0]), headers=headers)
        data = json.loads(b''.join(self.app(env, start)))
        return response['status'], response['headers'], data

    def begin(self):
        status, headers, body = self.request('/api/auth/google/start', {})
        self.assertEqual(status, 200)
        cookie = next(value for name, value in headers if name == 'Set-Cookie')
        for flag in ('__Host-sst_google=', 'HttpOnly', 'Secure', 'SameSite=Strict', 'Max-Age=600'):
            self.assertIn(flag, cookie)
        self.assertEqual(body['nonce'], NONCE)
        return cookie.split(';')[0]

    def form_request(self, path, fields, cookie=''):
        body=urlencode(fields).encode()
        return self.request(path, fields, cookie, CONTENT_TYPE='application/x-www-form-urlencoded',
                            CONTENT_LENGTH=str(len(body)), **{'wsgi.input': BytesIO(body)})

    def complete(self, cookie='', fields=None):
        return self.form_request('/api/auth/google/complete', fields or {'credential':'synthetic-credential-token'},cookie)

    @staticmethod
    def session_cookie(headers):
        return next(value.split(';')[0] for key,value in headers if key == 'Set-Cookie' and value.startswith('__Host-sst_session='))

    def test_success_sets_session_and_one_time_browser_challenge(self):
        cookie = self.begin()
        status, headers, result = self.complete(cookie)
        self.assertEqual(status,303)
        self.assertTrue(result['ok'])
        session = self.session_cookie(headers)
        for flag in ('HttpOnly','Secure','SameSite=Lax','Path=/'):
            self.assertIn(flag, next(value for key,value in headers if key == 'Set-Cookie'))
        self.assertEqual(self.request('/api/session',cookie=session)[2]['user']['role'],'agent')
        self.assertEqual(self.request('/api/directory',cookie=session)[0],200)
        self.assertIn(('Location','/?error=SignInFailed'),self.complete(cookie)[1])
        self.assertEqual(self.request('/api/auth/google',{'credential':'synthetic-credential-token'},cookie)[0],404)
        self.assertEqual(self.request('/api/auth/google/complete',{'credential':'synthetic-credential-token'},cookie)[0],415)

    def test_top_level_completion_sets_cookie_and_redirects_same_origin(self):
        status, headers, result = self.form_request('/api/auth/google/complete',
            {'credential':'synthetic-credential-token'}, self.begin())
        self.assertEqual(status, 303)
        self.assertEqual(result, {'ok':True})
        self.assertIn(('Location','/?login=complete#updates'), headers)
        self.assertTrue(any(name=='Set-Cookie' and value.startswith('__Host-sst_session=') for name,value in headers))

    def test_top_level_denial_clears_challenge_without_creating_session(self):
        self.verified=claims(email='outsider@gmail.com',hd=None)
        status, headers, result = self.form_request('/api/auth/google/complete',
            {'credential':'synthetic-credential-token'}, self.begin())
        self.assertEqual(status, 303)
        self.assertEqual(result, {'ok':False})
        self.assertIn(('Location','/?error=DomainNotAllowed'), headers)
        self.assertFalse(any(name=='Set-Cookie' and value.startswith('__Host-sst_session=') for name,value in headers))
        self.assertEqual(self.store.users(), [])
        self.assertEqual(self.store.identities, {})
        self.assertEqual(self.store.flows, {})

    def test_nonce_expiry_wrong_browser_and_domain_fail_closed(self):
        self.assertIn(('Location','/?error=SignInFailed'),self.complete()[1])
        self.verified = claims(nonce='different-synthetic-browser-nonce')
        self.assertIn(('Location','/?error=SignInFailed'),self.complete(self.begin())[1])
        self.verified = claims(email='outsider@gmail.com',hd=None)
        self.assertIn(('Location','/?error=DomainNotAllowed'),self.complete(self.begin())[1])
        self.verified = claims()
        cookie = self.begin()
        self.store.flows[digest(cookie.split('=',1)[1])] = (NONCE,0)
        self.assertIn(('Location','/?error=SignInFailed'),self.complete(cookie)[1])
        self.assertEqual(self.store.users(),[])

    def test_non_pw_email_is_rejected_before_user_identity_or_session_is_created(self):
        for email, verified in (('outsider@gmail.com',True),('user@pw.live.evil.com',True),
                                ('user@fake-pw.live',True),('agent@pw.live',False)):
            with self.subTest(email=email):
                self.verified = claims(email=email,email_verified=verified)
                status,headers,result=self.complete(self.begin())
                self.assertEqual(status,303)
                self.assertFalse(result['ok'])
                self.assertIn(('Location','/?error=DomainNotAllowed'),headers)
                self.assertEqual(self.store.identities,{})
                self.assertFalse(any(key=='Set-Cookie' and value.startswith('__Host-sst_session=') for key,value in headers))
        self.assertEqual(self.store.users(),[])
        self.assertEqual(self.store.denied,4)

    def test_google_only_mode_removes_invite_routes(self):
        status,headers,_ = self.request('/api/access',{'token':'synthetic-invite-token'})
        self.assertEqual(status,404)
        self.assertFalse(any(key=='Set-Cookie' for key,_ in headers))
        self.verified=claims(email='owner@pw.live')
        session=self.session_cookie(self.complete(self.begin())[1])
        self.assertEqual(self.request('/api/users/access',{'name':'Unlinked agent'},session)[0],404)
        self.assertEqual(len(self.store.users()),1)

    def test_session_endpoint_reports_cookie_presence_without_returning_cookie(self):
        _, _, result = self.request('/api/session', cookie='__Host-sst_session=synthetic-session-token')
        self.assertTrue(result['sessionCookiePresent'])
        self.assertNotIn('synthetic-session-token', json.dumps(result))
        _, _, result = self.request('/api/session')
        self.assertFalse(result['sessionCookiePresent'])

    def test_explicit_admin_repeat_login_and_disabled_account(self):
        self.verified = claims(email='owner@pw.live')
        first = self.request('/api/session',cookie=self.session_cookie(self.complete(self.begin())[1]))[2]['user']
        second = self.request('/api/session',cookie=self.session_cookie(self.complete(self.begin())[1]))[2]['user']
        self.assertEqual(first['role'],'admin')
        self.assertEqual(first['id'],second['id'])
        self.store.disabled.add('synthetic-google-sub')
        self.assertIn(('Location','/?error=SignInFailed'),self.complete(self.begin())[1])

    def test_same_origin_proxy_boundary_and_disabled_configuration(self):
        self.assertEqual(self.request('/api/auth/google/start', {}, HTTP_ORIGIN='https://attacker.example')[0], 403)
        self.assertEqual(self.request('/api/auth/google/start', {}, HTTP_X_SST_REQUEST='')[0], 403)
        self.assertEqual(self.request('/api/auth/config', HTTP_X_SST_PROXY_SECRET='')[0], 403)
        config = self.request('/api/auth/config')[2]
        self.assertTrue(config['googleEnabled'])
        self.assertNotIn('owner@pw.live', str(config))
        self.app.google_login = None
        self.assertFalse(self.request('/api/auth/config')[2]['googleEnabled'])
        self.assertEqual(self.request('/api/auth/google/start', {})[0], 503)
