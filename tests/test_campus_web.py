from __future__ import annotations
import io
import json
import unittest
import tempfile
from unittest.mock import Mock, patch
from pathlib import Path
from sjtu_learning_assistant.campus_web import CampusWebError, CampusWebService, navigation_kind, store_identifier

class Process:
    def __init__(self, events=''):
        self.stdin=io.StringIO(); self.stdout=io.StringIO(events); self.returncode=None
    def poll(self): return self.returncode
    def wait(self, timeout): self.returncode=0

class CampusWebTests(unittest.TestCase):
    def test_login_mount_geometry_is_forwarded_and_validated(self):
        service,process=self.service()
        rect=dict(x=12,y=64,width=900,height=700)
        viewport=dict(width=960,height=820)
        service.mount('mail','default',rect,viewport=viewport,fit_content=True)
        message=json.loads(process.stdin.getvalue())
        self.assertEqual(viewport,message['viewport'])
        self.assertIs(True,message['fit_content'])
        for bad in (dict(width=0,height=820),dict(width=float('nan'),height=820),dict(width=960,height=820,extra=1)):
            with self.subTest(viewport=bad),self.assertRaises(CampusWebError):
                service.mount('mail','default',rect,viewport=bad)
        with self.assertRaises(CampusWebError):service.mount('mail','default',rect,fit_content='true')

    def test_explicit_window_reopens_same_process_and_ignores_late_mount(self):
        service, process = self.service()
        service.processes['default'] = process
        service.states['default'] = dict(phase='closed', site='questionnaire', host='wj.sjtu.edu.cn',
            surface_mode='window', placement='hidden')
        result = service.present('questionnaire', mode='window')
        self.assertEqual('detached', result['placement'])
        self.assertIs(process, service.processes['default'])
        command=json.loads(process.stdin.getvalue())
        self.assertEqual({'command':'present', 'site':'questionnaire', 'mode':'window'},
            {key:command[key] for key in ('command','site','mode')})
        self.assertEqual(result['presentation_id'],command['presentation_id'])
        rect = dict(x=0,y=0,width=500,height=600)
        before = process.stdin.getvalue()
        self.assertEqual('ignored', service.mount('questionnaire', 'default', rect, visible=False)['status'])
        self.assertEqual('ignored', service.mount('questionnaire', 'default', rect, visible=True)['status'])
        self.assertEqual(before, process.stdin.getvalue())
        service.present('questionnaire', mode='embedded')
        service.states['default']['phase'] = 'loaded'
        self.assertEqual('mounted', service.mount('questionnaire', 'default', rect)['status'])

    def test_present_validates_before_launch_and_rejects_wrong_live_site(self):
        service, process = self.service()
        for mode in ('detached', 'invalid', None, {}):
            with self.subTest(mode=mode), self.assertRaises(CampusWebError):
                service.present('questionnaire', mode=mode)
        self.assertEqual('', process.stdin.getvalue())
        service.processes['default'] = process
        service.states['default'] = dict(phase='loaded', site='canvas', host='oc.sjtu.edu.cn')
        with self.assertRaises(CampusWebError): service.present('questionnaire')
        self.assertEqual('', process.stdin.getvalue())

    def test_desktop_presentation_tracks_each_account_and_rejects_extra_payload(self):
        from desktop_app import DesktopBridge
        from sjtu_learning_assistant.dashboard_service import DashboardError
        dashboard=Mock();dashboard._effective_settings.return_value=Mock(campus_web_access_mode='confirm')
        bridge=DesktopBridge(dashboard);bridge._campus_browser,process=self.service()
        bridge._campus_browser.states['default'] = dict(phase='loaded', site='questionnaire', host='', surface_mode='window', placement='hidden')
        bridge._campus_browser.processes['default'] = process
        self.assertEqual('detached', bridge._campus_web('status', {})['presentation'])
        self.assertEqual('embedded', bridge._campus_web('present', dict(site='canvas', profile='secondary', mode='embedded'))['presentation'])
        with self.assertRaises(DashboardError):
            bridge._campus_web('present', dict(site='canvas', mode='window', url='file:///tmp'))
    def service(self):
        process=Process()
        temporary = tempfile.TemporaryDirectory(prefix='sjtu-campus-web-test-')
        self.addCleanup(temporary.cleanup)
        service=CampusWebService(Path(temporary.name),launcher=lambda *a,**k:process,supported=True)
        service._read_events=lambda *a:None
        return service,process
    def test_navigation_rejects_local_protocols_and_ambiguous_authorities(self):
        for url in ('file:///tmp/test','javascript:alert(1)','data:text/html,test','https://u:p@sjtu.edu.cn/','https://sjtu.edu.cn:invalid/','https:///oc.sjtu.edu.cn','https://example.com:0/',None):
            with self.subTest(url=url): self.assertEqual('blocked',navigation_kind(url))
        self.assertEqual('blank',navigation_kind('about:blank'))
        self.assertEqual('campus',navigation_kind('https://jaccount.sjtu.edu.cn/jaccount/login?code=example'))
        self.assertEqual('campus',navigation_kind('http://oc.sjtu.edu.cn/'))
        self.assertEqual('external',navigation_kind('http://localhost:8080/'))
        for url in ('https://sjtu.edu.cn.example.org/','https://fake-sjtu.edu.cn/','https://example.org/'):
            self.assertEqual('external',navigation_kind(url))
    def test_store_identity_is_stable_and_accounts_and_roots_are_separate(self):
        root=Path('/tmp/synthetic-campus-test')
        self.assertEqual(store_identifier(root,'default'),store_identifier(root/'.','default'))
        self.assertNotEqual(store_identifier(root,'default'),store_identifier(root,'secondary'))
        self.assertNotEqual(store_identifier(root,'default'),store_identifier(Path('/tmp/another'),'default'))
    def test_open_only_accepts_fixed_site_and_profile_ids(self):
        service,process=self.service()
        for site,profile in (('https://oc.sjtu.edu.cn/','default'),('canvas','../default'),({},'default'),('mail',None)):
            with self.subTest(site=site,profile=profile),self.assertRaises(CampusWebError):service.open(site,profile)
        self.assertEqual('',process.stdin.getvalue())
        self.assertEqual('opening',service.open('mail','secondary')['status'])
        self.assertEqual({'command':'open','site':'mail'},json.loads(process.stdin.getvalue()))
    def test_clear_requires_boolean_confirmation_and_is_idempotent(self):
        service,process=self.service()
        # 此协议测试隔离认证服务，不打开凭据存储或断开真实账号。
        with patch('sjtu_learning_assistant.campus_sso.CampusSSOService', autospec=True) as sso, \
             patch('sjtu_learning_assistant.jaccount.JAccountService', autospec=True) as oauth:
            oauth.return_value.client=Mock()
            for confirmed in (False,1,'true',None):
                with self.subTest(confirmed=confirmed),self.assertRaises(CampusWebError):
                    service.clear(confirmed=confirmed)
            self.assertEqual('',process.stdin.getvalue())
            sso.assert_not_called()
            oauth.assert_not_called()
            service.clear(confirmed=True)
            first=process.stdin.getvalue()
            self.assertEqual({'command':'clear','site':'canvas'},json.loads(first))
            service.clear(confirmed=True)
            self.assertEqual(first,process.stdin.getvalue())
            sso.assert_called_once_with(service.root)
            sso.return_value.disconnect.assert_called_once_with()
            sso.return_value.close.assert_called_once_with()
            oauth.assert_called_once_with(service.root)
            oauth.return_value.disconnect.assert_called_once_with()
            oauth.return_value.client.close.assert_called_once_with()
            with self.assertRaises(CampusWebError):service.open('canvas')

    def test_clear_store_failure_preserves_state_and_does_not_send_native_clear(self):
        from sjtu_learning_assistant.campus_sso import CampusSSOError
        service,process=self.service()
        previous=dict(phase='loaded',site='mail',host='mail.sjtu.edu.cn')
        service.states['default']=dict(previous)
        with patch('sjtu_learning_assistant.campus_sso.CampusSSOService', autospec=True) as sso, \
             patch('sjtu_learning_assistant.jaccount.JAccountService', autospec=True) as oauth:
            sso.return_value.disconnect.side_effect=CampusSSOError('synthetic store refusal','local_store')
            with self.assertRaises(CampusWebError) as failure:
                service.clear(confirmed=True)
            self.assertEqual('local_store',failure.exception.category)
            self.assertEqual('校园会话清除未完成，原配置已保留。',str(failure.exception))
            self.assertEqual(previous,service.states['default'])
            self.assertEqual('',process.stdin.getvalue())
            self.assertEqual({},service.processes)
            sso.return_value.close.assert_called_once_with()
            oauth.assert_not_called()
    def test_unsupported_platform_cannot_launch(self):
        service=CampusWebService(Path('/tmp/synthetic'),supported=False,launcher=lambda *a,**k:self.fail('must not launch'))
        self.assertFalse(service.status()['supported'])
        with self.assertRaises(CampusWebError):service.open('canvas')
        with self.assertRaises(CampusWebError):service.clear(confirmed=True)
    def test_launch_failure_returns_actionable_message_without_environment_details(self):
        def launch(*a,**k):raise OSError('/private/example')
        service=CampusWebService(Path('/tmp/synthetic'),supported=True,launcher=launch)
        with self.assertRaises(CampusWebError) as failure:service.open('canvas')
        self.assertNotIn('/private',str(failure.exception));self.assertEqual('failed',service.status()['states'][0]['phase'])
    def test_only_sanitized_metadata_reaches_main_window(self):
        values=[[],{'phase':'loaded','site':'canvas','host':'jaccount.sjtu.edu.cn/login?code=private'},{'phase':'loaded','site':'web','host':'evil.example'},{'phase':'loaded','site':'canvas','host':'jaccount.sjtu.edu.cn','cookie':'private','url':'?code=private'}]
        process=Process('\n'.join(json.dumps(v) for v in values));service=CampusWebService(Path('/tmp/synthetic'),supported=True)
        service.processes['default']=process;service._read_events('default',process)
        self.assertEqual({'phase':'failed','site':'canvas','host':'','profile':'default'},service.status()['states'][0])
        self.assertNotIn('private',json.dumps(service.status()))
    def test_old_process_cannot_overwrite_restarted_account(self):
        old=Process(json.dumps({'phase':'failed','site':'canvas','host':''})+'\n');service=CampusWebService(Path('/tmp/synthetic'),supported=True)
        service.processes['default']=Process();service.states['default']=dict(phase='opening',site='mail',host='')
        service._read_events('default',old);self.assertEqual('opening',service.status()['states'][0]['phase'])
    def test_navigation_events_cannot_interrupt_clear_and_terminal_status_survives_exit(self):
        process=Process(json.dumps(dict(phase='loaded',site='canvas',host='oc.sjtu.edu.cn'))+'\n')
        service=CampusWebService(Path('/tmp/synthetic'),supported=True);service.processes['default']=process
        service.states['default']=dict(phase='clearing',site='canvas',host='');service._read_events('default',process)
        self.assertEqual('clearing',service.status()['states'][0]['phase'])
        service.states['default']['phase']='cleared';process.returncode=0;self.assertEqual('cleared',service.status()['states'][0]['phase'])
    def test_desktop_payload_does_not_allow_arbitrary_urls(self):
        from desktop_app import DesktopBridge
        from sjtu_learning_assistant.dashboard_service import DashboardError
        dashboard=Mock();dashboard._effective_settings.return_value=Mock(campus_web_access_mode='confirm')
        bridge=DesktopBridge(dashboard);bridge._campus_browser,_=self.service()
        for operation,payload in (('open',{'site':'canvas','url':'file:///tmp'}),('clear',{'confirmed':True,'all_accounts':True}),('status',{'cookie':'private'})):
            with self.subTest(operation=operation),self.assertRaises(DashboardError):bridge._campus_web(operation,payload)
        self.assertTrue(bridge._campus_web('status',{})['supported'])


def test_background_visibility_metadata_is_allowlisted():
    process=Process(json.dumps({'phase':'loaded','site':'questionnaire','host':'wj.sjtu.edu.cn','visibility':'hidden','cookie':'private'})+'\n')
    service=CampusWebService(Path('/tmp/synthetic'), supported=True)
    service.processes['default']=process;service._read_events('default',process)
    assert service.status()['states'][0]['visibility']=='hidden'
    assert 'private' not in json.dumps(service.status())


def test_native_rpc_preserves_conflict_category():
    service=CampusWebService(Path('/tmp/synthetic'), supported=True)
    process=Process();service.processes['default']=process
    service.states['default']={'phase':'loaded','site':'questionnaire','host':'wj.sjtu.edu.cn','visibility':'hidden'}
    def send(profile,command,site,payload):
        _, ready, response=service.pending[payload['request_id']]
        response['result']={'error':'页面已经变化','category':'conflict'};ready.set()
    service._send=send
    import pytest
    with pytest.raises(CampusWebError) as error:service.rpc('questionnaire','default',{'operation':'inspect'})
    assert error.value.category=='conflict' and error.value.retryable is True


def test_close_releases_all_processes_even_if_bindings_fail():
    from unittest.mock import Mock
    service = CampusWebService(Path('/tmp/synthetic-cleanup'), supported=True)
    service.cloud_binding = Mock()
    service.cloud_binding.close.side_effect = RuntimeError('synthetic failure')
    service._school_model_binding = Mock()
    service._transcription_service = Mock()
    processes = [Process(), Process()]
    service.processes = dict(zip(('default', 'secondary'), processes))
    service.close()
    assert service.closed
    assert all(process.stdin.closed and process.poll() == 0 for process in processes)
    service._school_model_binding.close.assert_called_once()
    service._transcription_service.close.assert_called_once()
