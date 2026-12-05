"""文档约定、用户授权、考试成绩及应用内回调的隔离回归覆盖。"""
import json
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
import httpx
from sqlalchemy import create_engine

from tests.test_jaccount import JAccountFixture, lessons
from sjtu_learning_assistant.jaccount import JAccountError
from sjtu_learning_assistant.jaccount_academics import normalize_examinations, read_official_api
from sjtu_learning_assistant.jaccount_content import JAccountContent
from sjtu_learning_assistant.models import Base
from sjtu_learning_assistant.timetable import TimetableService
from sjtu_learning_assistant.campus_web import CampusWebService
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.presets import PresetLoader


def examinations():
    return dict(errno=0, entities=[dict(name='测试课程考试', lesson=dict(term='2026-2027-1',
        course=dict(code='CS101', name='测试课程')), score='A', classroom=dict(name='测试教室'),
        schedule=dict(start=1796169600, finish=1796175600))])


class EducationTests(JAccountFixture):
    def setUp(self):
        super().setUp()
        self.service.configure(client_id='test-client', redirect_uri='https://example.org/callback',
                               scopes='basic classes exams scores')
        self.handler = self.education_reply

    def education_reply(self, request):
        if request.method == 'POST':
            return httpx.Response(200, json=dict(access_token='test-access', refresh_token='test-refresh',
                expires_in=3600, token_type='Bearer', scope='basic classes exams scores'))
        if request.url.path.startswith('/v1/me/lessons'):
            return httpx.Response(200, json=lessons())
        if request.url.path.startswith('/v1/me/examinations'):
            return httpx.Response(200, json=examinations())
        if request.url.path == '/v1/gpa':
            return httpx.Response(200, json=dict(errno=0, entities=[dict(gpa=3.8, credits=20,
                year='2026-2027', semester='1', timestamp=1796169600)]))
        return self.reply(request)

    def test_approved_scopes_share_one_user_authorization(self):
        pending = self.service.begin_authorization(embedded=True)
        self.assertEqual({'basic', 'classes', 'exams', 'scores'},
                         set(parse_qs(urlsplit(pending['url']).query)['scope'][0].split()))
        self.service.cancel_authorization()
        self.authorize()
        self.service.read_all('classes')
        self.service.read_all('examinations')
        self.service.read_all('gpa')
        self.assertEqual(1, sum(r.method == 'POST' for r in self.requests))
        self.assertTrue(self.service.status()['client_validated'])
        self.assertTrue(all('access_token' not in r.url.params for r in self.requests))
        self.assertTrue(all(r.headers['Authorization'].startswith('Bearer ') for r in self.requests if r.method == 'GET'))

    def test_term_uses_documented_path_and_pagination(self):
        self.authorize()
        self.service.read_all('examinations', term='2026-2027-1')
        self.assertEqual('/v1/me/examinations/2026-2027-1', self.requests[-1].url.path)
        before = len(self.requests)
        for term in ('2026-2026-1', '../profile', '2026-2027-9'):
            with self.assertRaises(JAccountError):
                self.service.read_all('classes', term=term)
        with self.assertRaises(JAccountError):
            self.service.read_all('gpa', term='2026-2027-1')
        self.assertEqual(before, len(self.requests))

    def test_documentation_pending_endpoint_is_reported_as_unavailable(self):
        self.authorize()
        self.handler = lambda request: httpx.Response(501, json={})
        with self.assertRaises(JAccountError) as caught:
            self.service.read_all('examinations')
        self.assertEqual('api_unavailable', caught.exception.code)
        self.assertTrue(self.service.status()['authorized'])

    def test_score_only_never_exposes_exam_schedule_or_room(self):
        row = normalize_examinations(examinations(), ['scores'])[0]
        self.assertEqual('A', row['score'])
        self.assertNotIn('classroom', row)
        self.assertNotIn('startAt', row)
        row = normalize_examinations(examinations(), ['exams'])[0]
        self.assertNotIn('score', row)
        self.assertTrue(row['timeAvailable'])

    def test_api_normalization_allows_absent_schedule_but_rejects_invalid_time(self):
        payload = examinations()
        del payload['entities'][0]['schedule']
        self.assertFalse(normalize_examinations(payload, ['exams'])[0]['timeAvailable'])
        payload['entities'][0]['schedule'] = dict(start=True)
        with self.assertRaises(JAccountError):
            normalize_examinations(payload, ['exams'])

    def test_refreshed_scope_is_rechecked_before_personal_api_request(self):
        self.authorize()
        self.now += 3601
        self.handler = lambda request: httpx.Response(200, json=dict(access_token='new-access',
            expires_in=3600, scope='basic'))
        before = len(self.requests)
        with self.assertRaises(JAccountError):
            self.service.read_all('examinations')
        self.assertEqual(before + 1, len(self.requests))
        self.assertEqual('POST', self.requests[-1].method)

    def test_embedded_callback_is_exact_registered_target_and_not_external_listener(self):
        with patch.object(self.service, '_start_callback') as listener:
            self.service.configure(client_id='test-client', redirect_uri='http://127.0.0.1:18971/oauth/callback',
                                   scopes='basic classes exams scores')
            self.service.begin_authorization(embedded=True)
        listener.assert_not_called()
        self.assertTrue(self.service.browser_callback_matches('http://127.0.0.1:18971/oauth/callback?code=test-code&state=x'))
        self.assertFalse(self.service.browser_callback_matches('https://other.example/oauth/callback?code=test-code'))
        self.assertFalse(self.service.browser_callback_matches('http://127.0.0.1:18971/other?code=test-code'))

    def test_pending_reauthorization_does_not_look_like_completed_login(self):
        self.authorize()
        self.service.begin_authorization(embedded=True)
        self.assertEqual('authorizing', self.service.status()['state'])
        self.assertTrue(self.service.status()['authorized'])
        self.service.cancel_authorization()
        self.assertEqual('connected', self.service.status()['state'])

    def test_new_login_removes_previous_identity_academic_cache(self):
        self.authorize()
        self.service.record_result(academic_metadata=dict(gpa=dict(items=[dict(gpa=4)])))
        self.authorize()
        self.assertNotIn('academic_metadata', self.service._read())

    def test_clear_invalidates_oauth_but_preserves_client_configuration(self):
        self.authorize()
        web = CampusWebService(self.root, supported=True)
        web._send = lambda *args: None
        try:
            web.clear(confirmed=True)
            self.assertFalse(self.service.status()['authorized'])
            self.assertTrue(self.service.status()['configured'])
        finally:
            web.close()

    def test_api_reads_are_available_to_general_assistant_without_webpage_provider(self):
        self.authorize()
        broker = CampusWebBroker(self.root, lambda: (_ for _ in ()).throw(AssertionError('web provider called')))
        try:
            with patch('sjtu_learning_assistant.jaccount.JAccountService', return_value=self.service):
                result = broker.dispatch(dict(operation='jaccount_api_read', arguments=dict(capability='examinations'), scope='session'))
                self.assertEqual('A', result['items'][0]['score'])
                status = broker.dispatch(dict(operation='jaccount_api_status', arguments={}, scope='session'))
            self.assertNotIn('client_id', status)
            self.assertNotIn('test-access', json.dumps(result))
            class Client:
                def call(self, *args):
                    return result
            registry = ReadOnlyToolRegistry(None, campus_web=Client(), config_scope='session')
            preset = PresetLoader().get('general')
            self.assertIn('jaccount_api_read', preset.allowed_tools)
            execution = registry.execute('jaccount_api_read', dict(capability='examinations'), preset.allowed_tools)
            self.assertEqual(1, execution.result['count'])
        finally:
            broker.close()

    def test_content_sync_and_failed_probe_preserve_last_successful_academics(self):
        self.authorize()
        engine = create_engine('sqlite+pysqlite:///:memory:')
        Base.metadata.create_all(engine)
        content = JAccountContent(self.service, TimetableService(engine, jaccount=self.service), engine)
        try:
            result = content.sync()
            self.assertEqual('verified', result['capabilities']['examinations']['state'])
            self.assertEqual('A', content.academic_records()['examinations'][0]['score'])
            self.assertEqual(3.8, content.academic_records()['gpa'][0]['gpa'])
            def unavailable(request):
                if request.url.path in {'/v1/me/examinations', '/v1/gpa'}:
                    return httpx.Response(501, json={})
                return self.education_reply(request)
            self.handler = unavailable
            result = content.sync()
            self.assertEqual('unavailable', result['capabilities']['examinations']['state'])
            self.assertEqual('A', content.academic_records()['examinations'][0]['score'])
        finally:
            engine.dispose()
