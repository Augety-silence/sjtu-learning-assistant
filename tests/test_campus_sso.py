"""校园连接的隔离协议测试，不访问真实账号或服务器。"""
from concurrent.futures import ThreadPoolExecutor
import json
import tempfile
import unittest
import httpx

from sjtu_learning_assistant.campus_secret_store import CampusSecretStore, PREFIX
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore, LocalCredentialError
from sjtu_learning_assistant.campus_sso import CampusSSOService, CampusSSOError
from sjtu_learning_assistant.campus_mail import CampusMailbox
from sjtu_learning_assistant.mail_sync import MailCheckError

class SealedStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.backend = LocalCredentialStore(self.temp.name)
        self.store = CampusSecretStore(backend=self.backend)
    def tearDown(self):
        self.temp.cleanup()
    def test_roundtrip_randomized_without_literal_credentials(self):
        value = '测试校园凭据-秘密-123456'
        self.store.set_password('campus','account',value)
        first=self.backend.get_password('campus','account')
        self.assertTrue(first.startswith(PREFIX))
        self.assertNotIn(value,first)
        self.assertEqual(value,self.store.get_password('campus','account'))
        self.store.set_password('campus','account',value)
        self.assertNotEqual(first,self.backend.get_password('campus','account'))
        self.assertNotIn(value.encode(),self.backend.path.read_bytes())
    def test_legacy_migration_preserves_other_secrets(self):
        self.backend.set_password('campus','account','old-secret')
        self.backend.set_password('other','account','keep-secret')
        self.assertEqual('old-secret',self.store.get_password('campus','account'))
        self.assertTrue(self.backend.get_password('campus','account').startswith(PREFIX))
        self.assertEqual('keep-secret',self.backend.get_password('other','account'))
    def test_service_cleanup_is_atomic_and_preserves_other_config(self):
        self.backend.set_password('legacy','one','old')
        self.backend.set_password('legacy','two','old')
        self.store.set_password('campus','session','keep')
        self.assertEqual(2,self.backend.delete_service_passwords(('legacy',)))
        self.assertIsNone(self.backend.get_password('legacy','one'))
        self.assertIsNone(self.backend.get_password('legacy','two'))
        self.assertEqual('keep',self.store.get_password('campus','session'))
        self.assertEqual(0,self.backend.delete_service_passwords(('legacy',)))
    def test_identity_binding(self):
        self.store.set_password('campus','account','value')
        self.backend.set_password('campus','other',self.backend.get_password('campus','account'))
        with self.assertRaises(LocalCredentialError):self.store.get_password('campus','other')
    def test_multiple_instances_share_installation_key(self):
        stores=[CampusSecretStore(self.temp.name) for _ in range(4)]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda i:stores[i].set_password('campus',str(i),'value-'+str(i)),range(4)))
        for i in range(4):self.assertEqual('value-'+str(i),self.store.get_password('campus',str(i)))
    def test_corruption_preserves_file(self):
        self.store.set_password('campus','account','value')
        original=self.backend.get_password('campus','account')
        corrupted=original[:-5]+'abcde'
        self.backend.set_password('campus','account',corrupted)
        with self.assertRaises(LocalCredentialError):self.store.get_password('campus','account')
        self.assertEqual(corrupted,self.backend.get_password('campus','account'))

class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.calls=[];self.now=1000;self.handler=self.reply
        self.client=httpx.Client(transport=httpx.MockTransport(self.transport))
        self.sso=CampusSSOService(self.temp.name,client=self.client,clock=lambda:self.now)
        self.sso.capture([dict(domain='jaccount.sjtu.edu.cn',path='/',name='JAAuthCookie',value='test-cookie')])
    def tearDown(self):
        self.client.close();self.temp.cleanup()

    def test_private_browser_session_rejects_stale_generation_and_server_login_failure(self):
        rows=self.sso._browser_session_rows(generation=0)
        self.assertEqual([row['name'] for row in rows],['JAAuthCookie'])
        self.assertEqual(rows[0]['domain'],'jaccount.sjtu.edu.cn')
        self.assertEqual(self.sso._browser_session_rows(generation=1),[])
        data=self.sso._read();data['needs_login']=True;self.sso._write(data)
        self.assertEqual(self.sso._browser_session_rows(generation=0),[])

    def test_private_browser_session_does_not_turn_oauth_token_into_cookie_or_extend_age(self):
        self.now+=86401
        self.assertEqual(self.sso._browser_session_rows(generation=0),[])
        self.sso._write({'version':2,'captured_at':self.now,'user_token':{'access_token':'synthetic-oauth'}})
        self.assertEqual(self.sso._browser_session_rows(),[])
    def transport(self, request):
        self.calls.append(request)
        return self.handler(request)
    def reply(self, request):
        p=request.url.path
        if 'sso-login-redirect' in p:
            return httpx.Response(303,headers={'Location':'https://jaccount.sjtu.edu.cn/oauth2/authorize?state=server-issued-state'})
        if request.url.host=='jaccount.sjtu.edu.cn':
            return httpx.Response(302,headers={'Location':'https://pan.sjtu.edu.cn/login?code=test-code&state=server-issued-state'})
        if p=='/login':return httpx.Response(200,text='callback')
        if 'verify-account-login' in p:
            return httpx.Response(200,json={'userToken':'test-pan-'+('a'*120),'expiresIn':3600})
        if p=='/service/soap':
            name=next(iter(json.loads(request.content)['Body']))
            values={'GetInfoRequest':{'name':'demo@sjtu.edu.cn'},'GetFolderRequest':{'folder':[{'id':1,'name':'Inbox','view':'message'}]},'SearchRequest':{'m':[],'more':False}}
            return httpx.Response(200,json={'Body':{name.replace('Request','Response'):values.get(name,{})}})
        if request.url.host=='mail.sjtu.edu.cn':
            return httpx.Response(200,text='home',headers={'Set-Cookie':'ZM_AUTH_TOKEN=test-mail-token; Path=/; Secure'})
        return httpx.Response(200,text='portal')
    def test_cloud_fixed_expiry_and_reuse(self):
        token=self.sso.cloud_user_token();count=len(self.calls);self.now+=10
        self.assertEqual(token,self.sso.cloud_user_token());self.assertEqual(count,len(self.calls))
        self.now+=3600;self.sso.cloud_user_token();self.assertGreater(len(self.calls),count)
    def test_legacy_cleanup_requires_verified_services(self):
        legacy='SJTU Learning Assistant - mail.sjtu.edu.cn'
        self.sso.store.backend.set_password(legacy,'demo@sjtu.edu.cn','old')
        with self.assertRaises(CampusSSOError):self.sso.retire_legacy_configuration()
        self.assertEqual('old',self.sso.store.backend.get_password(legacy,'demo@sjtu.edu.cn'))
        self.sso.cloud_user_token();self.sso.mail_account()
        self.assertEqual(1,self.sso.retire_legacy_configuration())
        self.assertTrue(self.sso.has_login())
        self.assertTrue(self.sso.status()['mail_connected'])
    def test_wrong_state_no_exchange(self):
        def handler(r):
            if r.url.host=='jaccount.sjtu.edu.cn':
                return httpx.Response(302,headers={'Location':'https://pan.sjtu.edu.cn/login?code=test-code&state=wrong'})
            return self.reply(r)
        self.handler=handler
        with self.assertRaises(CampusSSOError) as caught:self.sso.cloud_user_token()
        self.assertEqual('invalid_callback',caught.exception.code)
        self.assertFalse(any('verify-account-login' in r.url.path for r in self.calls))
    def test_foreign_redirect_not_requested(self):
        self.handler=lambda r:httpx.Response(302,headers={'Location':'https://attacker.example/callback'})
        with self.assertRaises(CampusSSOError):self.sso.cloud_user_token()
        self.assertEqual(1,len(self.calls))
    def test_mail_auth_body_without_cookie(self):
        self.sso.soap('GetFolderRequest',{'folder':{'l':1}})
        self.assertNotIn('Cookie',self.calls[-1].headers)
        self.assertEqual('test-mail-token',json.loads(self.calls[-1].content)['Header']['context']['authToken'])
    def test_known_http_redirect_upgraded(self):
        def handler(r):
            if r.url.host=='mail.sjtu.edu.cn' and r.url.path=='/':
                return httpx.Response(302,headers={'Location':'http://mail.sjtu.edu.cn/zimbra/jaccount/login.jsp?jatkt=opaque-test'})
            return self.reply(r)
        self.handler=handler;self.sso.soap('GetFolderRequest',{})
        self.assertTrue(all(r.url.scheme=='https' for r in self.calls))
    def test_auth_fault_http500_retries_once(self):
        failures=[0]
        def handler(r):
            if r.url.path=='/service/soap' and failures[0]<1:
                failures[0]+=1
                return httpx.Response(500,json={'Body':{'Fault':{'Detail':{'Error':{'Code':'service.AUTH_REQUIRED'}}}}})
            return self.reply(r)
        self.handler=handler;self.sso.soap('GetFolderRequest',{})
        self.assertEqual(2,sum(r.url.path=='/service/soap' for r in self.calls))
    def test_auth_fault_bounded(self):
        self.handler=lambda r:httpx.Response(500,json={'Body':{'Fault':{'Detail':{'Error':{'Code':'service.AUTH_REQUIRED'}}}}}) if r.url.path=='/service/soap' else self.reply(r)
        with self.assertRaises(CampusSSOError):self.sso.soap('GetFolderRequest',{})
        self.assertEqual(2,sum(r.url.path=='/service/soap' for r in self.calls))
    def test_disconnect_blocks_restore(self):
        self.sso.disconnect();self.assertFalse(self.sso.has_login())
        self.assertFalse(self.sso.capture([dict(domain='jaccount.sjtu.edu.cn',path='/',name='JAAuthCookie',value='new-cookie')]))
    def test_account_mismatch_before_search(self):
        with self.assertRaises(MailCheckError):CampusMailbox(self.sso).fetch('other@sjtu.edu.cn',None)
        self.assertFalse(any('SearchRequest' in r.content.decode() for r in self.calls if r.content))
    def test_cursor_transport_and_no_mark_read(self):
        batch=CampusMailbox(self.sso).fetch('demo@sjtu.edu.cn',None)
        self.assertEqual('zimbra-v1',json.loads(batch.cursor)['transport']);self.assertEqual([],batch.messages)
        with self.assertRaises(CampusSSOError):self.sso.soap('MsgActionRequest',{})
    def test_external_raw_url_rejected(self):
        with self.assertRaises(CampusSSOError):self.sso.mail_binary('https://attacker.example/file')
    def test_response_limit(self):
        self.handler=lambda r:httpx.Response(200,content=b'x'*20)
        with self.assertRaises(CampusSSOError) as caught:self.sso._request('GET','https://mail.sjtu.edu.cn/',max_bytes=10)
        self.assertEqual('response_limit',caught.exception.code)
