import copy
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.campus_facilities_booking import BookingService
from sjtu_learning_assistant.campus_web import CampusWebError


def plan():
    return dict(id='f'*32, target='library_seat', profile='default', mode='auto_book', grant=True,
                date='2026-12-25', start_time='09:00', end_time='12:00', duration_minutes=60,
                preferences={'campus': '主馆', 'area': '东区'}, booking_details={})


def candidate():
    return dict(id='S1', target='library_seat', name='座位S1', date='2026-12-25',
                start_time='10:00', end_time='11:00', verified=True, campus='主馆', area='东区')


def service(output=None, error=None):
    calls = []
    def rpc(site, profile, args, **kwargs):
        calls.append((site, profile, args, kwargs))
        if error: raise error
        return copy.deepcopy(output)
    web = SimpleNamespace(status=lambda: {'states': [{'site': 'library_seat', 'profile': 'default', 'phase': 'loaded'}]}, rpc=rpc)
    return BookingService(lambda: web), calls


@pytest.mark.parametrize('change', [
    {'grant': False}, {'mode': 'notify'}, {'grant_scope': 'incorrect'},
])
def test_grant_is_enforced_before_any_write(change):
    current = plan(); current.update(change); adapter, calls = service()
    with pytest.raises(CampusWebError): adapter.book(current, candidate(), 'a'*32)
    assert not calls


@pytest.mark.parametrize('change', [
    {'verified': False}, {'target': 'meeting'}, {'date': '2026-12-24'},
    {'start_time': '08:00'}, {'end_time': '13:00'}, {'area': '西区'}, {'id': ''},
    {'start_time': '10:00', 'end_time': '10:30'},
])
def test_candidate_boundaries_enforced(change):
    current = candidate(); current.update(change); adapter, calls = service()
    with pytest.raises(CampusWebError): adapter.book(plan(), current, 'a'*32)
    assert not calls


def test_success_and_same_request_never_sent_twice():
    adapter, calls = service({'status': 'booked', 'receipt': {'id': 'R1', 'verified': True}})
    first = adapter.book(plan(), candidate(), 'a'*32)
    second = adapter.book(plan(), candidate(), 'a'*32)
    assert first == second and first['status'] == 'booked' and len(calls) == 1
    assert calls[0][2]['operation'] == 'facilities_booking_request'
    assert calls[0][2]['request_id'] == 'a'*32


def test_unknown_request_never_replayed_and_reconcile_only_reads():
    adapter, calls = service(error=CampusWebError('timeout', category='timeout'))
    first = adapter.book(plan(), candidate(), 'a'*32)
    second = adapter.book(plan(), candidate(), 'a'*32)
    assert first['status'] == second['status'] == 'unknown' and len(calls) == 1
    adapter.provider().rpc = lambda site, profile, args, **kwargs: calls.append(args) or {'status': 'unknown'}
    current = plan(); current['candidate'] = candidate()
    adapter.reconcile(current, 'a'*32)
    assert calls[1]['action'] == 'reconcile'


def test_unverified_success_becomes_unknown():
    adapter, calls = service({'status': 'booked', 'receipt': {'id': 'R1'}})
    assert adapter.book(plan(), candidate(), 'a'*32)['status'] == 'unknown'


def test_preflight_without_submission_can_be_completed_and_retried():
    adapter, calls = service({'status': 'needs_input', 'submitted': False})
    first = adapter.book(plan(), candidate(), 'a'*32)
    assert first['submitted'] is False
    adapter.provider().rpc = lambda site, profile, args, **kwargs: calls.append(args) or {
        'status': 'booked', 'submitted': True, 'receipt': {'id': 'R1', 'verified': True}}
    second = adapter.book(plan(), candidate(), 'a'*32)
    assert second['status'] == 'booked' and len(calls) == 2


@pytest.mark.parametrize('error_output', [True, False])
def test_reconcile_login_loss_never_clears_prior_possible_submission(error_output):
    adapter, calls = service(error=CampusWebError('login', category='authentication'))
    if error_output:
        adapter.provider().rpc = lambda *args, **kwargs: {'error': 'login', 'category': 'authentication'}
    current = plan(); current['candidate'] = candidate()
    output = adapter.reconcile(current, 'a'*32)
    assert output['status'] == 'needs_login' and 'submitted' not in output


def test_find_does_not_expose_credentials():
    adapter, calls = service({'status': 'available', 'available': True, 'candidate': candidate(),
                              'token': 'synthetic-private-token', 'cookie': 'synthetic-cookie'})
    result = adapter.find_available(plan())
    assert result['candidate']['verified'] is True
    assert 'token' not in result and 'cookie' not in result
    assert calls[0][2]['action'] == 'find'


def test_rate_metadata_and_successful_scan_cursor_are_preserved():
    adapter,calls=service({'status':'failed','category':'rate_limited','retryable':True,
        'retry_after_seconds':120,'submitted':False,'message':'请求频繁'})
    output=adapter.find_available(plan())
    assert output['category']=='rate_limited' and output['retry_after_seconds']==120
    adapter.provider().rpc=lambda *args,**kwargs:{'status':'monitoring','available':False,'scan_cursor':2,'scanned_areas':1,'total_areas':3,'has_more':True}
    current=plan();current['scan_cursor']=1
    output=adapter.find_available(current)
    assert output['scan_cursor']==2 and output['has_more']


def test_rate_before_write_releases_claim_but_unknown_write_does_not():
    adapter,calls=service({'status':'failed','category':'rate_limited','retryable':True,'retry_after_seconds':60,'submitted':False})
    first=adapter.book(plan(),candidate(),'a'*32)
    assert first['submitted'] is False and not adapter.writes
    adapter.provider().rpc=lambda *args,**kwargs:{'status':'unknown','category':'rate_limited','retry_after_seconds':60}
    second=adapter.book(plan(),candidate(),'a'*32)
    assert second['status']=='unknown' and 'a'*32 in adapter.writes


def test_rate_limit_and_rotation_javascript_contract():
    node=__import__('shutil').which('node')
    if not node:pytest.skip('Node unavailable')
    run=subprocess.run([node,str(Path(__file__).with_name('facilities_rate_limit_test.mjs'))],capture_output=True,text=True,timeout=10)
    assert run.returncode==0,run.stdout+run.stderr


def test_native_booking_operation_is_fixed_and_not_agent_tool():
    root = Path(__file__).resolve().parents[1]
    for name in ('campus_web_macos.py', 'campus_web_windows.py'):
        source = (root/'sjtu_learning_assistant'/name).read_text()
        assert 'facilities_booking_request' in source and 'campus_facilities_booking_transport.js' in source
    from sjtu_learning_assistant.campus_web_automation import schemas
    assert not any('booking_request' in value['function']['name'] for value in schemas())


def test_real_javascript_booking_contract():
    node = __import__('shutil').which('node')
    if not node: pytest.skip('Node unavailable')
    run = subprocess.run([node, str(Path(__file__).with_name('facilities_booking_transport_test.mjs'))],
                         check=False, capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, run.stdout + run.stderr
