"""首次连接只验证一批真实课程响应，不把样本数量当作全库总数。"""
import json

import httpx
import pytest

from sjtu_learning_assistant.canvas_client import CanvasClient
from sjtu_learning_assistant.onboarding import OnboardingError, OnboardingRuntime, OnboardingService


def client_for(transport):
    client = CanvasClient(token='test-token', client=httpx.Client(
        base_url='https://oc.sjtu.edu.cn', transport=httpx.MockTransport(transport)))
    client._owns_client = True
    return client


def test_first_course_batch_does_not_fetch_slow_next_page_or_profile():
    calls = []

    def transport(request):
        calls.append(request)
        if len(calls) > 1:
            raise AssertionError('connection probe must not read more pages or unrelated profile')
        assert request.url.path == '/api/v1/courses'
        assert request.headers['Authorization'] == client._client.headers['Authorization']
        return httpx.Response(200, json=[{'id': 7, 'name': 'private-course-title'}],
            headers={'Link': '<https://oc.sjtu.edu.cn/api/v1/courses?page=2>; rel="next"'})

    client = client_for(transport)
    result = OnboardingRuntime._read_canvas(client)
    assert result == {'verified': True, 'details': {'course_count': 1, 'course_count_complete': False}}
    assert calls[0].url.params['per_page'] == '1'
    assert len(calls) == 1 and client._client.is_closed
    assert 'private-course-title' not in json.dumps(result)


def test_empty_course_batch_is_a_real_success_without_fake_account_profile():
    calls = []

    def transport(request):
        calls.append(request.url.path)
        assert request.url.path == '/api/v1/courses'
        return httpx.Response(200, json=[])

    result = OnboardingRuntime._read_canvas(client_for(transport))
    assert result == {'verified': True, 'details': {'course_count': 0, 'course_count_complete': True}}
    assert calls == ['/api/v1/courses']


@pytest.mark.parametrize('code,status', [(401, 'invalid_token'), (403, 'forbidden')])
def test_course_scope_authentication_failure_cannot_pass(code, status):
    with pytest.raises(OnboardingError) as error:
        OnboardingRuntime._read_canvas(client_for(lambda _: httpx.Response(code)))
    assert error.value.status == status


@pytest.mark.parametrize('response', [httpx.Response(200, text='<html>login</html>'),
    httpx.Response(200, json={'id': 7}), httpx.Response(200, json=['course'])])
def test_invalid_course_response_cannot_look_like_zero_courses(response):
    with pytest.raises(OnboardingError) as error:
        OnboardingRuntime._read_canvas(client_for(lambda _: response))
    assert error.value.status == 'invalid_response'


@pytest.mark.parametrize('link', ['<https://other.example/api/v1/courses?page=2>; rel="next"',
    'not-a-pagination-link', '<https://oc.sjtu.edu.cn/api/v1/courses?page=2>; rel="unexpected"'])
def test_unsafe_or_unrecognized_pagination_does_not_claim_complete_count(link):
    with pytest.raises(OnboardingError) as error:
        OnboardingRuntime._read_canvas(client_for(lambda _: httpx.Response(200,
            json=[{'id': 7}], headers={'Link': link})))
    assert error.value.status == 'invalid_response'


def test_complete_last_page_metadata_and_old_verified_record_survive_restart(tmp_path):
    legacy = OnboardingService(tmp_path, identity=lambda _: 'same-token',
        probe=lambda _: {'verified': True, 'details': {'course_count': 23}})
    assert legacy.verify({'target': 'canvas'})['checks']['canvas']['details'] == {'course_count': 23}
    restarted = OnboardingService(tmp_path, identity=lambda _: 'same-token', probe=lambda _: None)
    assert restarted.status()['checks']['canvas']['verified']
    assert restarted.status()['checks']['canvas']['details'] == {'course_count': 23}

    current = OnboardingService(tmp_path, identity=lambda _: 'same-token',
        probe=lambda _: OnboardingRuntime._read_canvas(client_for(lambda _: httpx.Response(200,
            json=[{'id': 7}], headers={'Link': '<https://oc.sjtu.edu.cn/api/v1/courses>; rel="current"'}))))
    result = current.verify({'target': 'canvas'})
    assert result['checks']['canvas']['details'] == {'course_count': 1, 'course_count_complete': True}
    assert '首批' in result['checks']['canvas']['message']
    reread = OnboardingService(tmp_path, identity=lambda _: 'same-token', probe=lambda _: None)
    assert reread.status()['checks']['canvas']['details'] == result['checks']['canvas']['details']


def test_empty_partial_batch_does_not_claim_zero_total_courses(tmp_path):
    service = OnboardingService(tmp_path, identity=lambda _: 'same-token', probe=lambda _:
        OnboardingRuntime._read_canvas(client_for(lambda _: httpx.Response(200, json=[],
            headers={'Link': '<https://oc.sjtu.edu.cn/api/v1/courses?page=2>; rel="next"'}))))
    result = service.verify({'target': 'canvas'})['checks']['canvas']
    assert result['verified']
    assert result['details'] == {'course_count': 0, 'course_count_complete': False}
    assert '本次读取 0' in result['message'] and '完整课程列表将在同步时读取' in result['message']
    restarted = OnboardingService(tmp_path, identity=lambda _: 'same-token', probe=lambda _: None)
    assert restarted.status()['checks']['canvas'] == result


@pytest.mark.parametrize('complete', [None, 'true', 1])
def test_invalid_completeness_metadata_does_not_pass_verification(tmp_path, complete):
    service = OnboardingService(tmp_path, identity=lambda _: 'same-token', probe=lambda _:
        {'verified': True, 'details': {'course_count': 1, 'course_count_complete': complete}})
    check = service.verify({'target': 'canvas'})['checks']['canvas']
    assert not check['verified'] and check['status'] == 'invalid_response'


def test_sync_client_still_reads_all_course_pages():
    pages = []

    def transport(request):
        pages.append(request.url.params.get('page', '1'))
        if len(pages) == 1:
            return httpx.Response(200, json=[{'id': 7}],
                headers={'Link': '<https://oc.sjtu.edu.cn/api/v1/courses?page=2>; rel="next"'})
        return httpx.Response(200, json=[{'id': 8}])

    with client_for(transport) as client:
        assert client.courses() == [{'id': 7}, {'id': 8}]
    assert pages == ['1', '2']
