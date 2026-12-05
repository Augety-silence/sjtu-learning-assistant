"""基础查询、缓存、身份隔离及API优先路由的隔离验证。"""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlencode

import httpx
from sqlalchemy import create_engine

from sjtu_learning_assistant.campus_sso import CampusSSOService
from sjtu_learning_assistant.jaccount import JAccountService, JAccountError
from sjtu_learning_assistant.official_campus_queries import OfficialCampusQueries
from sjtu_learning_assistant.agent_runtime.official_intent import official_query_plan
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.presets import AgentPreset
from sjtu_learning_assistant.agent_runtime.loop import AgentLoop


class OfficialQueriesTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.now = 1796256000
        self.requests = []
        self.mode = 'ok'
        self.client = httpx.Client(transport=httpx.MockTransport(self.reply), follow_redirects=False)
        self.oauth = JAccountService(self.root, client=self.client, clock=lambda: self.now)
        self.campus = CampusSSOService(self.root, client=self.client, clock=lambda: self.now)
        self.query = OfficialCampusQueries(oauth=self.oauth, campus=self.campus, client=self.client)

    def tearDown(self):
        self.client.close()
        self.directory.cleanup()

    def login(self):
        self.oauth.configure(client_id='test-client', client_secret='test-secret',
            redirect_uri='https://example.org/callback', scopes='classes exams scores')
        self.oauth.record_result(user_token={'access_token': 'test-production-token',
            'refresh_token': 'test-production-refresh', 'scopes': ['classes', 'exams', 'scores'],
            'expires_at': self.now + 10000})
        self.campus.capture([{'name': 'JAAuthCookie', 'domain': 'jaccount.sjtu.edu.cn',
                             'path': '/', 'value': 'test-campus-cookie'}])

    def reply(self, request):
        self.requests.append(request)
        path = request.url.path
        if path == '/oauth2/authorize':
            self.assertEqual('basic', request.url.params['scope'])
            self.assertIn(self.campus._read()['cookies']['JAAuthCookie'], request.headers.get('cookie', ''))
            state = request.url.params['state']
            if self.mode == 'state_mismatch':
                state = 'invalid-state'
            if self.mode == 'interactive':
                return httpx.Response(200, text='登录')
            return httpx.Response(302, headers={'Location': 'https://example.org/callback?' +
                urlencode({'code': 'test-code', 'state': state})})
        if path == '/oauth2/token':
            return httpx.Response(200, json={'access_token': 'test-basic-token',
                'refresh_token': 'test-basic-refresh', 'expires_in': 3600, 'token_type': 'Bearer'})
        if self.mode == 'network':
            raise httpx.ConnectError('synthetic failure', request=request)
        if self.mode == 'denied':
            return httpx.Response(200, json={'errno': 10010, 'entities': []})
        self.assertEqual('api.sjtu.edu.cn', request.url.host)
        self.assertNotIn('test-campus-cookie', request.headers.get('cookie', ''))
        data = {
            '/v1/me/profile': [{'account': 'test-user', 'name': '测试用户', 'password': 'must-not-export'}],
            '/v1/enterprise/user/positions': [{'account': 'test-user', 'name': '测试用户',
                'positions': [{'post': {'postCode': 'BuiltInStudent', 'postName': '学生', 'formal': True},
                               'dept': {'organizeId': '42', 'organizeName': '测试学院'},
                               'access_token': 'must-not-export'}]}],
            '/v1/enterprise/user/rights': [],
            '/v1/enterprise/organizes': [{'organizeId': '42', 'organizeName': '测试学院'},
                                        {'organizeId': '43', 'organizeName': '其他单位'}],
            '/v1/enterprise/calendar': [{'day': request.url.params.get('from', '2026-12-03'), 'type': 'WORKDAY'}]
        }
        return httpx.Response(200, json={'errno': 0, 'entities': data[path]})

    def test_public_query_without_credentials_does_not_poison_store(self):
        result = self.query.query({'capability': 'organizations', 'query': '测试', 'limit': 1})
        self.assertEqual(1, result['count'])
        self.assertEqual('not_configured', self.oauth.status()['state'])
        self.assertFalse(result['browser_opened'])
        self.assertNotIn('authorization', self.requests[0].headers)

    def test_silent_basic_preserves_production_token_and_hides_credentials(self):
        self.login()
        before = self.oauth._read()['user_token']
        result = self.query.query({'capability': 'profile'})
        self.assertEqual('test-user', result['items'][0]['account'])
        self.assertEqual(before, self.oauth._read()['user_token'])
        self.assertEqual(['classes', 'exams', 'scores'], self.oauth._read()['requested_scopes'])
        self.assertEqual(['/oauth2/authorize', '/oauth2/token', '/v1/me/profile'], [r.url.path for r in self.requests])
        self.assertNotIn('must-not-export', json.dumps(result))
        self.assertNotIn('test-basic-token', json.dumps(result))

    def test_cache_survives_service_restart_and_refresh_bypasses_it(self):
        self.login()
        self.query.query({'capability': 'positions'})
        count = len(self.requests)
        restarted = OfficialCampusQueries(oauth=self.oauth, campus=self.campus, client=self.client)
        result = restarted.query({'capability': 'positions'})
        self.assertTrue(result['cached'])
        self.assertEqual(count, len(self.requests))
        self.assertNotIn('must-not-export', json.dumps(result))
        self.assertEqual('测试学院', result['items'][0]['positions'][0]['dept']['organizeName'])
        restarted.query({'capability': 'positions', 'refresh': True})
        self.assertEqual(count + 1, len(self.requests))

    def test_auxiliary_token_refresh_without_interactive_login(self):
        self.login()
        self.query.query({'capability': 'profile'})
        self.now += 3700
        self.query.query({'capability': 'profile'})
        self.assertEqual(1, sum(r.url.path == '/oauth2/authorize' for r in self.requests))
        self.assertEqual(2, sum(r.url.path == '/oauth2/token' for r in self.requests))

    def test_logout_blocks_personal_cache_and_discards_auxiliary_token(self):
        self.login()
        self.query.query({'capability': 'profile'})
        self.campus.disconnect()
        with self.assertRaises(JAccountError):
            self.query.query({'capability': 'profile'})
        self.oauth.disconnect()
        self.assertNotIn('basic_queries', self.oauth._read())

    def test_changed_campus_identity_cannot_reuse_previous_cache(self):
        self.login()
        self.query.query({'capability': 'profile'})
        data = self.campus._read()
        data['cookies'] = {'JAAuthCookie': 'new-campus-cookie'}
        self.campus._write(data)
        self.mode = 'interactive'
        with self.assertRaises(JAccountError):
            self.query.query({'capability': 'profile'})

    def test_missing_login_and_state_mismatch_do_not_fetch_private_data(self):
        with self.assertRaises(JAccountError):
            self.query.query({'capability': 'profile'})
        self.assertEqual([], self.requests)
        self.login()
        self.mode = 'state_mismatch'
        with self.assertRaises(JAccountError):
            self.query.query({'capability': 'profile'})
        self.assertEqual(['/oauth2/authorize'], [r.url.path for r in self.requests])

    def test_http_200_scope_error_is_not_success_or_stale_fallback(self):
        self.query.query({'capability': 'organizations'})
        self.mode = 'denied'
        with self.assertRaises(JAccountError) as error:
            self.query.query({'capability': 'organizations', 'refresh': True})
        self.assertEqual('scope_denied', error.exception.code)

    def test_network_failure_can_return_explicit_stale_public_cache(self):
        self.query.query({'capability': 'organizations'})
        self.now += 86401
        self.mode = 'network'
        result = self.query.query({'capability': 'organizations'})
        self.assertTrue(result['stale'])
        self.assertTrue(result['cached'])
        self.assertEqual('cached_stale', result['state'])

    def test_parameter_validation_rejects_arbitrary_url_and_dates(self):
        for args in ({'capability': 'organizations', 'url': 'https://example.org'},
                     {'capability': 'profile', 'from_date': '2026-12-03'},
                     {'capability': 'calendar', 'from_date': '2026-12-04', 'to_date': '2026-12-03'},
                     {'capability': 'calendar', 'from_date': '2026-01-01', 'to_date': '2027-01-02'},
                     {'capability': 'calendar', 'from_date': '20261203'},
                     {'capability': 'organizations', 'refresh': 1}):
            with self.subTest(args=args), self.assertRaises(JAccountError):
                self.query.query(args)
        self.assertEqual([], self.requests)

    def test_year_calendar_splits_requests_and_summarizes_after_item_limit(self):
        calls = []
        def reply(capability, params, token):
            self.assertEqual('calendar', capability)
            self.assertIsNone(token)
            calls.append(params)
            first, last = date.fromisoformat(params['from']), date.fromisoformat(params['to'])
            self.assertLessEqual((last-first).days, 91)
            return [{'day': (first+timedelta(days=i)).isoformat(),
                     'type': 5 if (first+timedelta(days=i)).month == 7 else 1}
                    for i in range((last-first).days+1)]
        self.query._read_api = reply
        result = self.query.query({'capability':'calendar', 'from_date':'2026-01-01', 'to_date':'2026-12-31', 'limit':1})
        self.assertEqual(4, len(calls))
        self.assertEqual(365, result['total'])
        self.assertEqual(1, len(result['items']))
        self.assertTrue(result['truncated'])
        self.assertTrue(result['coverage']['complete'])
        self.assertEqual('2026-07-01', result['holiday_periods'][0]['from'])
        self.assertEqual('2026-07-31', result['holiday_periods'][0]['to'])
        cached = self.query.query({'capability':'calendar', 'from_date':'2026-01-01', 'to_date':'2026-12-31'})
        self.assertTrue(cached['cached'])
        self.assertEqual(4, len(calls))

    def test_invalid_calendar_day_type_or_conflict_is_rejected(self):
        for rows in ([{'day':'2026-01-01', 'type':99}],
                     [{'day':'2026-02-01', 'type':1}],
                     [{'day':'2026-01-01', 'type':1}, {'day':'2026-01-01', 'type':4}]):
            self.query._read_api = lambda *_: rows
            with self.subTest(rows=rows), self.assertRaises(JAccountError):
                self.query.query({'capability':'calendar', 'from_date':'2026-01-01', 'to_date':'2026-01-02', 'refresh':True})

    def test_empty_rights_are_not_oauth_permissions(self):
        self.login()
        result = self.query.query({'capability': 'rights'})
        self.assertEqual('verified_empty', result['state'])
        self.assertIn('不是OAuth', result['note'])


class RoutingTest(unittest.TestCase):
    def test_api_failure_does_not_expose_browser_tools_to_model(self):
        class Browser:
            def call(self, *_):
                raise AssertionError('基础查询不能打开浏览器')
        class Client:
            def chat_completion(self, messages, **kwargs):
                self.tools = kwargs.get('tools') or []
                return {'content': '本人资料需要重新登录。'}
        def failed(_):
            raise JAccountError('authorization_required', '需要统一登录。')
        engine = create_engine('sqlite://')
        registry = ReadOnlyToolRegistry(engine, official_queries=failed, campus_web=Browser())
        preset = AgentPreset('general', '综合助手', '', tuple(registry.names), '')
        client = Client()
        result = AgentLoop(client, registry, preset).run(
            [{'role': 'user', 'content': '我的姓名是什么'}], user_text='我的姓名是什么',
            max_tokens=300, temperature=0)
        self.assertEqual('completed', result.status)
        self.assertEqual(['campus_api_query'], [item['function']['name'] for item in client.tools])
        self.assertEqual(['campus_api_query'], [run['tool_name'] for run in result.tool_runs])
        engine.dispose()

    def test_query_intents_and_explicit_web_or_schedule_are_preserved(self):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        for text, capability in [('我是谁', 'profile'), ('我的姓名是什么', 'profile'),
                                 ('我的学院是哪一个', 'positions'), ('交大有哪些学院', 'organizations'),
                                 ('明天交大是工作日吗', 'calendar')]:
            self.assertEqual(capability, official_query_plan(text, now)['capability'])
        for text in ('打开交大校历网页', '联网搜索交大校历', '我的明日日程', '创建日程', '同步我的资料'):
            self.assertIsNone(official_query_plan(text, now))
        self.assertEqual('2026-12-04', official_query_plan('明天交大是工作日吗', now)['from_date'])

    def test_general_ai_prefetch_only_calls_official_query(self):
        calls = []
        def query(raw):
            calls.append(raw)
            return {'items': [{'name': '测试用户'}], 'source': 'https://api.sjtu.edu.cn/v1/me/profile'}
        engine = create_engine('sqlite://')
        registry = ReadOnlyToolRegistry(engine, official_queries=query)
        preset = AgentPreset('general', '综合助手', '', tuple(registry.names), '')
        loop = AgentLoop(None, registry, preset)
        messages, runs = loop._prefetch('我的姓名是什么')
        self.assertEqual([{'capability': 'profile', 'limit': 1}], calls)
        self.assertEqual(['campus_api_query'], [run['tool_name'] for run in runs])
        self.assertTrue(messages)
        engine.dispose()


if __name__ == '__main__':
    unittest.main()
