"""同账户业务并行与保留页面的可见切换契约。"""
import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.campus_web import CampusWebError, CampusWebService, store_identifier


class Process:
    def __init__(self):
        self.stdin = io.StringIO(); self.returncode = None
    def poll(self): return self.returncode
    def wait(self, timeout): self.returncode = 0
    def terminate(self): self.returncode = 0
    def kill(self): self.returncode = 0


def running(root, site, profile='default', **state):
    child = root.for_site(site, profile)
    process = Process(); child.processes[profile] = process
    child.states[profile] = dict(phase='loaded', site=site, host='', **state)
    child.page_open_processes[profile] = process
    return child, process


def messages(process):
    return [json.loads(line) for line in process.stdin.getvalue().splitlines()]


def test_two_sites_same_account_enter_rpc_simultaneously_without_navigation(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    barrier = threading.Barrier(2, timeout=2)
    children = {}
    for site in ('library_space', 'transcribe'):
        child, process = running(root, site); children[site] = (child, process)
        def send(profile, command, site, payload=None, *, child=child):
            assert command == 'automation'
            barrier.wait()  # 全账户串行锁会在此失败。
            owner, ready, response = child.pending[payload['request_id']]
            assert owner is child.processes[profile]
            response['result'] = dict(status='ready', site=site); ready.set()
        child._send = send
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(root.rpc, site, 'default', {'operation':'read'}) for site in children]
        assert {job.result(timeout=3)['site'] for job in jobs} == set(children)
    assert not root.foreground
    assert all(child.pending == {} for child, process in children.values())


def test_same_context_serializes_while_other_account_owns_another_host(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    child, process = running(root, 'library_space')
    secondary, other = running(root, 'library_space', 'secondary')
    entered = threading.Event(); release = threading.Event(); second = threading.Event()
    def first():
        with child.profile_lease(): entered.set(); assert release.wait(2)
    def next_call():
        with child.profile_lease(): second.set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(first); assert entered.wait(1)
        b = pool.submit(next_call); assert not second.wait(.1)
        with secondary.profile_lease('secondary'): assert other is not process
        release.set(); a.result(timeout=2); b.result(timeout=2)
    assert second.is_set()


def test_switch_hides_only_previous_embedded_and_keeps_page_and_windows(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    library, lib_process = running(root, 'library_space', surface_mode='embedded')
    transcribe, trans_process = running(root, 'transcribe', surface_mode='window', placement='detached')
    survey, survey_process = running(root, 'questionnaire', surface_mode='embedded')
    root.activate('library_space'); root.activate('transcribe'); root.activate('questionnaire')
    assert messages(lib_process)[0]['command'] == 'mount'
    assert messages(lib_process)[0]['visible'] is False
    assert messages(trans_process) == []
    assert library.processes['default'] is lib_process
    status = root.status()
    assert status['foreground'] == {'default':'questionnaire'}
    assert len(status['contexts']) == 3 and status['states'][0]['site'] == 'questionnaire'
    assert transcribe.states['default']['surface_mode'] == 'window'


def test_reopen_existing_context_preserves_form_and_background_open_keeps_selection(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    library, process = running(root, 'library_space', navigation={'can_go_back':True})
    running(root, 'questionnaire'); root.activate('questionnaire')
    assert root.open('library_space')['status'] == 'loaded'
    assert root.foreground['default'] == 'questionnaire'
    assert messages(process) == []
    root.open('library_space', activate=True)
    assert root.foreground['default'] == 'library_space'
    assert library.states['default']['navigation']['can_go_back'] is True


def test_navigation_routes_known_business_and_generic_context(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    lib, lib_process = running(root, 'library_space')
    trans, trans_process = running(root, 'transcribe')
    generic, generic_process = running(root, 'web')
    root.activate('library_space')
    result = root.navigate('library_space','default','url','https://translate.sjtu.edu.cn/ai/ui/transcribe')
    assert result['context'] == 'transcribe' and messages(trans_process)[0]['site'] == 'transcribe'
    assert all(row['command'] != 'navigate' for row in messages(lib_process))
    result = root.navigate('transcribe','default','url','https://example.org/form')
    assert result['context'] == 'web' and messages(generic_process)[0]['site'] == 'web'


def test_multiple_detached_windows_and_context_close_do_not_clear_account(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    lib, lib_process = running(root, 'library_space'); survey, survey_process = running(root, 'questionnaire')
    root.present('library_space', mode='window'); root.present('questionnaire', mode='window')
    assert lib.states['default']['surface_mode'] == survey.states['default']['surface_mode'] == 'window'
    root._clear_account = Mock(side_effect=AssertionError('clear is not close'))
    root.close_context('library_space')
    assert lib_process.poll() == 0 and survey_process.poll() is None
    assert root.for_site('questionnaire') is survey
    root._clear_account.assert_not_called()


def test_account_clear_fans_out_once_and_blocks_new_context_until_completed(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    library, lib_process = running(root, 'library_space'); trans, trans_process = running(root, 'transcribe')
    secondary, secondary_process = running(root, 'library_space', 'secondary')
    root._clear_account = Mock()
    root.clear(confirmed=True); root.clear(confirmed=True)
    root._clear_account.assert_called_once_with('default')
    for process in (lib_process, trans_process):
        assert messages(process) == [dict(command='clear',site='library_space' if process is lib_process else 'transcribe',clear_account_session=False)]
    assert messages(secondary_process) == []
    with pytest.raises(CampusWebError): root.for_site('mail')
    library.states['default']['phase'] = trans.states['default']['phase'] = 'cleared'
    root.status(); assert root.for_site('mail').context_id == 'mail'


def test_root_close_completes_other_context_after_one_child_fails(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    lib, process = running(root, 'library_space'); trans, other = running(root, 'transcribe')
    lib.close = Mock(side_effect=RuntimeError('synthetic-close'))
    root.close()
    assert other.poll() == 0 and root.closed and root.all_processes() == ()


def test_context_scope_and_uuid_are_fixed_and_legacy_identity_is_stable(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    child, process = running(root, 'library_space')
    with pytest.raises(CampusWebError): child._send('default','navigate','transcribe')
    with pytest.raises(CampusWebError): child._send('secondary','open','library_space')
    with pytest.raises(CampusWebError): store_identifier(tmp_path,'default',context='../mail')
    assert store_identifier(tmp_path,'default') != store_identifier(tmp_path,'default',context='library_space')
    assert store_identifier(tmp_path,'default',context='library_space') != store_identifier(tmp_path,'default',context='transcribe')
    assert messages(process) == []


def test_launcher_receives_context_and_one_account_shares_cache(tmp_path,monkeypatch):
    from sjtu_learning_assistant import campus_web_native_host as native
    owners = []
    def fake(root,profile,site,provider,**kwargs):
        row = dict(root=root,profile=profile,site=site,**kwargs); owners.append(row); return row
    monkeypatch.setattr(native,'NativeCampusProcess',fake)
    launcher = native.native_launcher(lambda:None)
    for profile, site in [('default','library_space'),('default','transcribe'),('secondary','library_space')]:
        launcher(['--profile',profile,'--site',site,'--context',site],env={'SJTU_APP_SUPPORT_DIR':str(tmp_path)})
    assert owners[0]['session_cache'] is owners[1]['session_cache']
    assert owners[0]['session_cache'] is not owners[2]['session_cache']
    assert [r['context'] for r in owners] == ['library_space','transcribe','library_space']


def test_account_clear_without_live_context_can_login_again(tmp_path):
    root = CampusWebService(tmp_path,supported=True,multi_context=True)
    root._clear_account=Mock()
    assert root.clear(confirmed=True)['status']=='cleared'
    assert root.for_site('mail').context_id=='mail'


def fixed_provider(site, result):
    child=SimpleNamespace(supported=True,
        status=lambda:dict(states=[dict(site=site,profile='default',phase='loaded',auth='signed_in')]),
        rpc=Mock(return_value=result),open=Mock(side_effect=AssertionError('loaded page must be retained')))
    root=SimpleNamespace(for_site=Mock(return_value=child),
        status=Mock(side_effect=AssertionError('foreground status is unrelated')),
        rpc=Mock(side_effect=AssertionError('use fixed business child')))
    return root,child


def test_library_uses_its_loaded_context_when_another_page_is_foreground(tmp_path):
    from sjtu_learning_assistant.campus_library import LibraryService,TARGET
    root,child=fixed_provider(TARGET,dict(status='ready',verified=True,items=[],auth_verified=True,
        complete_verified=True,absence_verified=True))
    result=LibraryService(tmp_path,lambda:root).query(date='2026-12-25')
    root.for_site.assert_called_once_with(TARGET,'default')
    assert result['absence_verified'] and child.rpc.call_args[0][0]==TARGET


def test_facilities_uses_loaded_meeting_context_without_reading_foreground():
    from sjtu_learning_assistant.campus_facilities import CampusFacilitiesService
    root,child=fixed_provider('meeting',dict(status='ok',items=[],total=0))
    service=CampusFacilitiesService(lambda:root,session=Mock())
    service.dispatch('rooms',{})
    root.for_site.assert_called_once_with('meeting','default')
    assert child.rpc.call_args[0][0]=='meeting'


def test_booking_adapter_uses_fixed_context_without_switching_foreground():
    from sjtu_learning_assistant.campus_facilities_booking import BookingService
    root,child=fixed_provider('library_space',dict(status='available',available=False))
    BookingService(lambda:root)._perform('find',dict(target='library_space',profile='default'))
    root.for_site.assert_called_once_with('library_space','default')
    assert child.rpc.call_args[0][0]=='library_space'


def test_shuiyuan_status_uses_community_context_when_other_business_is_foreground():
    from sjtu_learning_assistant.shuiyuan import ShuiyuanService
    root,child=fixed_provider('community',dict(status='ok',authorized=True,topics=[]))
    assert ShuiyuanService(lambda:root).dispatch('status',{})['authorized']
    root.for_site.assert_called_once_with('community','default')
    assert child.rpc.call_args[0][0]=='community'


def test_context_launcher_arguments_are_scoped_per_business(tmp_path,monkeypatch):
    launches=[]
    def launch(args,**kwargs): launches.append(args);return Process()
    monkeypatch.setattr(CampusWebService,'_read_events',lambda *args:None)
    root=CampusWebService(tmp_path,supported=True,multi_context=True,launcher=launch)
    root.open('library_space');root.open('transcribe')
    assert [args[args.index('--context')+1] for args in launches]==['library_space','transcribe']
    assert root.all_processes()[0] is not root.all_processes()[1]


def test_closing_context_rejects_reopen_until_previous_host_finishes(tmp_path):
    root=CampusWebService(tmp_path,supported=True,multi_context=True)
    child,process=running(root,'library_space')
    entered=threading.Event();release=threading.Event()
    def close():entered.set();assert release.wait(2);process.returncode=0
    child.close=close
    with ThreadPoolExecutor(max_workers=1) as pool:
        job=pool.submit(root.close_context,'library_space');assert entered.wait(1)
        with pytest.raises(CampusWebError):root.open('library_space')
        assert root.close_context('library_space')['status']=='closing'
        release.set();assert job.result(timeout=2)['status']=='closed'
    assert root.for_site('library_space') is not child
