"""清除、首次登录与异步旧会话回写的回归测试，不使用真实凭据。"""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from sjtu_learning_assistant.campus_sso import CampusSSOService
from sjtu_learning_assistant.campus_web import CampusWebService

COOKIE=[dict(domain='jaccount.sjtu.edu.cn',path='/',name='JAAuthCookie',value='synthetic-login')]

class CampusLoginResetTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.sso=CampusSSOService(self.temp.name)
        self.web=CampusWebService(Path(self.temp.name),supported=True)
        self.web._send=Mock()
    def tearDown(self):
        self.sso.close();self.web.close();self.temp.cleanup()
    def test_clear_invalidates_separately_saved_campus_session(self):
        self.sso.capture(COOKIE)
        self.assertTrue(self.sso.has_login())
        self.web.clear(confirmed=True)
        self.assertFalse(self.sso.status()['connected'])
        self.assertFalse(self.sso.capture(COOKIE))
    def test_old_pending_capture_cannot_repopulate_after_relogin_enabled(self):
        generation=self.sso.generation()
        self.sso.capture(COOKIE,generation=generation)
        self.sso.disconnect();self.sso.enable_login()
        self.assertFalse(self.sso.capture(COOKIE,generation=generation))
        self.assertFalse(self.sso.has_login())
        self.assertTrue(self.sso.capture(COOKIE,generation=self.sso.generation()))
    def test_secondary_clear_preserves_default_campus_session(self):
        self.sso.capture(COOKIE)
        self.web.clear('secondary',confirmed=True)
        self.assertTrue(self.sso.has_login())
    def test_new_login_waits_for_clear_and_retires_old_process(self):
        process=Mock()
        process.poll.side_effect=[None,0]
        self.web.processes['default']=process
        self.web.states['default']=dict(phase='clearing',site='mail')
        self.web.prepare_login()
        process.wait.assert_called_once_with(timeout=15)
        self.assertNotIn('default',self.web.processes)
        self.assertEqual('cleared',self.web.states['default']['phase'])
    def test_first_login_has_no_prior_browser_or_credential_requirement(self):
        self.assertFalse(self.web.processes)
        self.assertFalse(self.sso.has_login())
        self.web.prepare_login()
        self.sso.enable_login()
        process=Mock()
        process.poll.return_value=None
        process.stdin=io.StringIO()
        self.web.launcher=Mock(return_value=process)
        # 保留真实_send首次启动并登记进程的契约，只替换原生启动器和事件线程。
        self.web._send=Mock(wraps=CampusWebService._send.__get__(self.web))
        with patch('sjtu_learning_assistant.campus_web.threading.Thread'):
            result=self.web.navigate('mail','default','url','https://mail.sjtu.edu.cn/')
        self.web.launcher.assert_called_once()
        self.assertEqual('dispatched',result['status'])
        self.assertIs(process,self.web.processes['default'])
        self.assertIs(process,self.web.page_open_processes['default'])
        self.assertEqual(dict(command='navigate',site='mail',action='url',url='https://mail.sjtu.edu.cn/'),
                         json.loads(process.stdin.getvalue()))
        self.assertFalse(self.sso.status()['connected'])
        self.assertEqual('navigate',self.web._send.call_args.args[1])
