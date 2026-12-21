import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import httpx
import pytest

from sjtu_learning_assistant.campus_facilities import CampusFacilitiesService, validate, tool_schemas, count
from sjtu_learning_assistant.campus_web import CampusWebError, SITES


def service(handler, web=None):
    return CampusFacilitiesService(lambda: web, session=httpx.Client(transport=httpx.MockTransport(handler)))


@pytest.mark.parametrize('action,arguments', [
    ('search', {}), ('holdings', {'record_id': '../../x'}), ('rooms', {'date': '2026-02-30'}),
    ('rooms', {'date': '2026-1-1'}), ('rooms', {'limit': True}), ('rooms', {'profile': 'other'}),
    ('check', {'room': 'A', 'date': '2026-12-19', 'start_time': '24:00', 'end_time': '25:00'}),
    ('check', {'room': 'A', 'date': '2026-12-19', 'start_time': '12:00', 'end_time': '11:00'}),
    ('seats', {'url': 'https://example.com'}), ('meeting_bookings', {'booking_status': 'other'}),
    ('library_bookings', {'begin_date': '2026-12-20', 'end_date': '2026-12-19'}),
])
def test_rejects_before_network(action, arguments):
    with pytest.raises(CampusWebError): validate(action, arguments)


def test_seats_numbers_and_campus_filter():
    data = {'code': 0, 'data': [
        {'id': 3, 'name': '闵行-主馆', 'totalCount': '100', 'remainCount': '4', 'children': [
            {'id': 9, 'name': '三楼', 'totalCount': 100, 'remainCount': 4, 'children': [
                {'id': 99, 'name': '西区', 'totalCount': '100', 'remainCount': '4', 'onlyUsedByDept': 1}]}]},
        {'id': 6, 'name': '徐汇馆', 'totalCount': 20, 'remainCount': 5, 'children': []}]}
    def handler(request):
        assert request.url.host == 'libseat.sjtu.edu.cn' and request.headers['lan'] == '1'
        return httpx.Response(200, json=data)
    result = service(handler).dispatch('seats', {})
    assert result['total'] == 100 and result['remain'] == 4 and len(result['libraries']) == 1
    area = result['libraries'][0]['floors'][0]['areas'][0]
    assert area['dept_only'] and area['url'].endswith('/99')
    assert result['read_only'] and result['queried_at']


def test_occupancy_zero_is_not_closed():
    body = 'CountPerson({"timestamp":123,"numbers":[{"areaName":"主馆","inCounter":0,"max":100}]});'
    result = service(lambda r: httpx.Response(200, text=body)).dispatch('occupancy', {})
    assert result['items'][0]['count'] == 0 and 'closed' not in result['items'][0]
    assert result['source_updated_at'] == 123


@pytest.mark.parametrize('body', ['alert(1)', '{"numbers":null}', 'CountPerson({bad});'])
def test_occupancy_invalid(body):
    with pytest.raises(CampusWebError):
        service(lambda r: httpx.Response(200, text=body)).dispatch('occupancy', {})


def test_primo_refresh_once_and_dynamic_library_names():
    calls = []; searches = []
    def handler(request):
        calls.append(request.url.path)
        if 'guestJwt' in request.url.path: return httpx.Response(200, text='"test.guest.' + str(len(calls)) + '"')
        if 'configuration' in request.url.path: return httpx.Response(200, json={'institution-libraries': {'TEST': {'library-name': '测试馆'}}})
        searches.append(request)
        if len(searches) == 1: return httpx.Response(401)
        return httpx.Response(200, json={'info': {'total': '1'}, 'docs': [
            {'pnx': {'control': {'recordid': ['RID']}, 'display': {'title': ['测试书']}},
             'delivery': {'holding': [{'mainLocation': 'TEST', 'subLocation': '二楼', 'callNumber': 'A1', 'availabilityStatus': 'available'}]}}]})
    s = service(handler)
    result = s.dispatch('search', {'query': '测试书'})
    assert len(searches) == 2 and len([x for x in calls if 'guestJwt' in x]) == 2
    assert searches[-1].url.params['q'] == 'any,contains,测试书'
    item = result['items'][0]
    assert item['record_id'] == 'RID' and item['holdings'][0]['library'] == '测试馆'
    assert item['holdings'][0]['status_label'] == '可借'
    assert 'Bearer' not in json.dumps(result) and 'test.guest' not in json.dumps(result)
    s.dispatch('search', {'query': '测试书'})
    assert len([x for x in calls if 'guestJwt' in x]) == 2


def test_rpc_profile_and_cancel_propagation():
    calls = []; check = lambda: False
    # 旧适配器在 open 后提供 loaded 状态但没有 auth，仍由实际 RPC 回执核验。
    web = SimpleNamespace(supported=True, status=lambda: {'states': [dict(profile='secondary',
        site='meeting',phase='loaded',host='scseat.sjtu.edu.cn')] if calls else []},
        open=lambda site, profile: calls.append(('open', site, profile)),
        rpc=lambda site, profile, args, **kwargs: calls.append(('rpc', site, profile, args, kwargs)) or
        {'status': 'ok', 'items': [{'id': 'A', 'name': '会议室'}], 'total': 1, 'selected_campus': {'id': '3', 'name': '主馆'}})
    result = service(lambda r: pytest.fail('public network used'), web).dispatch('rooms', {'profile': 'secondary'}, cancel_check=check)
    assert result['profile'] == 'secondary' and calls[0] == ('open', 'meeting', 'secondary')
    assert calls[1][3]['operation'] == 'facilities_request' and calls[1][4]['cancel_check'] is check
    assert result['selected_campus'] == {'id': '3', 'name': '主馆'}


def test_rpc_login_required_is_not_empty_success():
    def rpc(*args, **kwargs): raise CampusWebError('login', category='authentication')
    web = SimpleNamespace(status=lambda: {'states': [{'profile': 'default', 'site': 'meeting', 'phase': 'loaded'}]}, rpc=rpc)
    result = service(lambda r: pytest.fail('network'), web).dispatch('rooms', {})
    assert result['status'] == 'needs_login' and result['site'] == 'meeting'


def test_cancel_before_request():
    with pytest.raises(CampusWebError) as caught:
        service(lambda r: pytest.fail('network')).dispatch('seats', {}, cancel_check=lambda: True)
    assert caught.value.category == 'cancelled'


@pytest.mark.parametrize('http_status,body',[(429,{}),(200,{'code':-1,'message':'请求频繁,请稍后再试'})])
def test_public_seat_limit_is_shared_with_monitor_booking_adapter(tmp_path,http_status,body):
    from sjtu_learning_assistant.campus_facilities_booking import BookingService
    calls=[]
    web=SimpleNamespace(root=tmp_path,status=lambda:{'states':[]},rpc=lambda *args,**kwargs:pytest.fail('shared cooldown bypassed'))
    def handler(request):calls.append(request.url);return httpx.Response(http_status,json=body,headers={'Retry-After':'90'})
    public=service(handler,web)
    with pytest.raises(CampusWebError) as error:public.dispatch('seats',{})
    assert error.value.category=='rate_limited' and error.value.retryable
    plan=dict(target='library_seat',mode='notify',profile='default',date='2026-12-25',start_time='09:00',end_time='18:00',duration_minutes=60,preferences={})
    output=BookingService(lambda:web).find_available(plan)
    assert output['category']=='rate_limited' and output['status']=='failed'
    with pytest.raises(CampusWebError):public.dispatch('seats',{})
    assert len(calls)==1


def test_public_seat_menu_reuses_only_successful_recent_response():
    calls=[]
    def handler(request):calls.append(request.url);return httpx.Response(200,json={'code':0,'data':[]})
    public=service(handler);public.dispatch('seats',{});public.dispatch('seats',{})
    assert len(calls)==1


def test_schema_and_sites():
    definition = tool_schemas()[0]['function']
    assert definition['name'] == 'campus_facilities_query'
    assert set(definition['parameters']['properties']['action']['enum']) == {'seats', 'occupancy', 'search', 'holdings', 'spaces', 'library_bookings', 'rooms', 'check', 'meeting_bookings'}
    assert all(site in SITES for site in ('library', 'library_seat', 'library_space', 'meeting'))
    assert count('NaN') == count(-1) == count(True) == 0


def test_transport_real_javascript_contract():
    node = __import__('shutil').which('node')
    if not node: pytest.skip('Node runtime unavailable')
    result = subprocess.run([node, str(Path(__file__).with_name('campus_facilities_transport_test.mjs'))],
        check=False, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr
