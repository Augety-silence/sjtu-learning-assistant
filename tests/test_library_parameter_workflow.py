"""参数脚本的真实目标选择、一次提交与持久只读恢复；不访问校园账户。"""
from copy import deepcopy
from datetime import datetime

import pytest

from sjtu_learning_assistant.library_parameter_workflow import (
    LibraryParameterError, LibraryParameterWorkflow, TZ, next_step as plan_next_step, resolve_parameters,
)

NOW = datetime(2026, 12, 21, 21, 49, tzinfo=TZ)
TARGET = dict(date='2026-12-21', start_time='22:00', end_time='23:00',
              seat='SYN-M-005', seat_id='4005', area='B200-中区（M）', area_id='36')
BOOKING = dict(TARGET, booking_id='900001', business_status='active', ended=False,
               cancellable=False, endable=True, owner_fingerprint='a' * 64,
               revision='b' * 24, booking_fingerprint='c' * 64)


def personal(items=()):
    return dict(status='ready', action='bookings', date=TARGET['date'], source='library_platform_api', verified=True,
                auth_verified=True, complete_verified=True, has_more=False,
                coverage=dict(account_verified=True, begin_date=TARGET['date'], end_date=TARGET['date']), items=deepcopy(list(items)))


def resolved(action='reserve', **changes):
    fields = dict(TARGET, action=action, **changes)
    return resolve_parameters(fields, explicit=fields)


def read_run(arguments, result):
    import json
    return dict(tool_name='campus_library_query', status='ok', arguments_summary=arguments,
                call_id='read:' + json.dumps(arguments, sort_keys=True), result_summary={}, _full_result=result)


def next_step(plan, runs=(), conversation=(), now=None):
    import json
    full = list(conversation) + [dict(role='tool', name='campus_library_query', tool_call_id=run['call_id'],
        content=json.dumps(run['_full_result'])) for run in runs if '_full_result' in run]
    return plan_next_step(plan, runs, full, now)


class Library:
    def __init__(self, items=(), unknown=False):
        self.items, self.unknown, self.calls, self.writes = list(items), unknown, [], []

    def query(self, profile, action, **arguments):
        self.calls.append((action, deepcopy(arguments)))
        return personal(self.items)

    def prepare_reserve(self, profile, **arguments):
        self.calls.append(('prepare_reserve', deepcopy(arguments)))
        arguments.pop('cancel_check', None)
        return dict(arguments, revision='b' * 24, owner_fingerprint='a' * 64)

    def prepare_cancel(self, profile, **arguments):
        self.calls.append(('prepare_cancel', deepcopy(arguments)))
        arguments.pop('cancel_check', None)
        return dict(arguments, revision='b' * 24, owner_fingerprint='a' * 64,
                    cancellation_mode='end_early', booking_fingerprint='c' * 64)

    def submit(self, action, profile, prepared, request_id, cancel_check):
        self.writes.append((action, deepcopy(prepared), request_id))
        return dict(action=action, status='unknown', submitted=True)

    def reconcile(self, profile, action, request_id, **prepared):
        prepared.pop('cancel_check', None)
        self.calls.append(('reconcile', dict(prepared, request_id=request_id)))
        if self.unknown:
            return dict(action=action, status='unknown', verified=False)
        return dict(prepared, action=action, status='verified', verified=True,
                    source='library_platform_api', booking_id=prepared.get('booking_id', '900002'),
                    reserved=action == 'reserve', cancelled=action == 'cancel', ended=action == 'cancel')


def workflow(tmp_path, library):
    return LibraryParameterWorkflow(tmp_path, library, submit=library.submit, now=lambda: NOW)


def test_parameter_candidate_cannot_override_explicit_or_invent_fields():
    with pytest.raises(LibraryParameterError):
        resolve_parameters(dict(TARGET, action='reserve', date='2026-12-22'),
                           explicit=dict(TARGET, action='reserve'))
    with pytest.raises(LibraryParameterError):
        resolve_parameters(dict(TARGET, action='reserve', authorized=True),
                           explicit=dict(TARGET, action='reserve'))
    with pytest.raises(LibraryParameterError):
        resolve_parameters(dict(action='reserve', **TARGET), explicit=dict(action='cancel'))


def test_preferences_supply_only_location_and_not_time_or_authorization():
    fields = dict(action='reserve', date=TARGET['date'], start_time='22:00', end_time='23:00')
    plan = resolve_parameters(dict(action='reserve'), explicit=fields, preferences=TARGET)
    assert plan.parameters['seat'] == TARGET['seat'] and plan.provenance['seat'] == 'verified_preference'
    assert 'seat_id' not in plan.parameters and plan.provenance['date'] == 'user_explicit'
    with pytest.raises(LibraryParameterError):
        resolve_parameters({}, explicit=dict(action='reserve'), preferences=TARGET)


@pytest.mark.parametrize('command', ['取消在图书馆的预约', '帮我取消掉这个预约', '取消掉',
                                   '取消他在预约生效中的那条', '取消我在图书馆的预约',
                                   '取消现在的图书馆预约'])
def test_cancel_command_compiles_to_unique_official_target_without_id(command):
    explicit = dict(action='cancel', source_text=command)
    if '生效中' in command:
        explicit['booking_state'] = 'active'
    plan = resolve_parameters({}, explicit=explicit)
    first = next_step(plan)
    assert first['tool_name'] == 'campus_library_query' and first['arguments'] == {'action': 'bookings'}
    result = next_step(plan, [read_run(first['arguments'], personal([BOOKING]))], now=NOW)
    assert result['tool_name'] == 'propose_campus_library_cancel'
    assert result['arguments']['booking_id'] == '900001' and result['arguments']['seat'] == TARGET['seat']
    assert 'cancellation_mode' not in result['arguments'], '取消方式由官方prepare_cancel决定'


def test_no_id_multiple_records_cannot_select_or_cancel_all():
    plan = resolve_parameters({}, explicit=dict(action='cancel'))
    other = dict(BOOKING, booking_id='900003', seat='SYN-M-030', seat_id='4030')
    result = next_step(plan, [read_run({'action': 'bookings'}, personal([BOOKING, other]))])
    assert result['phase'] == 'needs_input' and '预约号' in result['content']
    assert 'tool_name' not in result


def test_active_selection_does_not_choose_scheduled_or_ended_record():
    plan = resolve_parameters({}, explicit=dict(action='cancel', booking_state='active'))
    other = dict(BOOKING, booking_id='900003', business_status='scheduled')
    ended = dict(BOOKING, booking_id='900004', ended=True)
    step = next_step(plan, [read_run({'action': 'bookings'}, personal([BOOKING, other, ended]))])
    assert step['arguments']['booking_id'] == '900001'


@pytest.mark.parametrize('field,value', [('auth_verified', False), ('complete_verified', False),
                                      ('has_more', True), ('source', 'model_text'),
                                      ('coverage', {'account_verified': False})])
def test_incomplete_personal_records_never_produce_write(field, value):
    plan = resolve_parameters({}, explicit=dict(action='cancel'))
    result = personal([BOOKING]); result[field] = value
    step = next_step(plan, [read_run({'action': 'bookings'}, result)])
    assert step['phase'] == 'failed' and 'tool_name' not in step


def test_expired_reserve_does_not_shift_time_or_cancel_other_booking(tmp_path):
    library = Library([BOOKING]); executor = workflow(tmp_path, library)
    plan = resolved(start_time='21:00', end_time='22:00')
    with pytest.raises(LibraryParameterError) as failure:
        executor.execute(plan, session_id='session-a', request_id='1' * 32, authorized=True)
    assert failure.value.category == 'expired' and not library.calls and not library.writes


def test_current_complete_booking_is_reused_and_no_new_write(tmp_path):
    library = Library([BOOKING]); executor = workflow(tmp_path, library)
    result = executor.execute(resolved(), session_id='session-a', request_id='1' * 32, authorized=True)
    assert result['phase'] == 'completed' and result['result']['existing_booking'] is True
    assert '已核实已有预约' in result['content'] and not library.writes


def test_overlapping_other_seat_never_guess_cancel_or_replace(tmp_path):
    library = Library([dict(BOOKING, seat='SYN-M-030', seat_id='4030')])
    with pytest.raises(LibraryParameterError) as failure:
        workflow(tmp_path, library).execute(resolved(), session_id='a', request_id='1' * 32, authorized=True)
    assert failure.value.category == 'conflict' and not library.writes


def test_reserve_once_and_restart_only_reconciles_original_parameters(tmp_path):
    library = Library(); executor = workflow(tmp_path, library)
    result = executor.execute(resolved(), session_id='a', request_id='1' * 32, authorized=True)
    assert result['phase'] == 'completed' and '900002' in result['content']
    again = workflow(tmp_path, library).execute(resolved(), session_id='a', request_id='1' * 32)
    assert again['phase'] == 'completed' and len(library.writes) == 1
    assert [name for name, _ in library.calls].count('reconcile') == 2


def test_unknown_write_remains_checkpoint_and_never_replays_after_restart(tmp_path):
    library = Library(unknown=True); executor = workflow(tmp_path, library)
    first = executor.execute(resolved(), session_id='a', request_id='1' * 32, authorized=True)
    assert first['phase'] == 'unknown'
    second = workflow(tmp_path, library).execute(resolved(), session_id='a', request_id='1' * 32, authorized=True)
    assert second['phase'] == 'unknown' and len(library.writes) == 1
    assert executor.status('a', '1' * 32)['phase'] == 'unknown'
    with pytest.raises(LibraryParameterError):
        executor.execute(resolved(seat='SYN-M-099'), session_id='a', request_id='1' * 32, authorized=True)
    with pytest.raises(LibraryParameterError):
        executor.execute(resolved(), session_id='another', request_id='1' * 32, authorized=True)


def test_no_host_authorization_does_not_issue_read_or_write(tmp_path):
    library = Library(); executor = workflow(tmp_path, library)
    result = executor.execute(resolved(), session_id='a', request_id='1' * 32)
    assert result['phase'] == 'awaiting_authorization' and not library.writes and not library.calls


def test_unique_active_cancel_uses_official_early_end_and_preserves_other_records(tmp_path):
    library = Library([BOOKING]); executor = workflow(tmp_path, library)
    plan = resolve_parameters({}, explicit=dict(action='cancel', booking_state='active'))
    result = executor.execute(plan, session_id='a', request_id='1' * 32, authorized=True)
    assert result['phase'] == 'completed' and result['result']['ended'] is True
    assert library.writes[0][0] == 'cancel' and library.writes[0][1]['booking_id'] == '900001'
    assert library.writes[0][1]['cancellation_mode'] == 'end_early'
    assert library.items == [BOOKING]


def test_cancel_explicit_id_cannot_match_model_invented_or_wrong_target(tmp_path):
    library = Library([BOOKING]); executor = workflow(tmp_path, library)
    plan = resolve_parameters({}, explicit=dict(action='cancel', booking_id='900099'))
    with pytest.raises(LibraryParameterError):
        executor.execute(plan, session_id='a', request_id='1' * 32, authorized=True)
    assert not library.writes


def test_proposal_pending_is_preserved_and_resume_only_reads(tmp_path):
    library = Library(); executor = workflow(tmp_path, library)
    def pending(*args):
        library.writes.append(args)
        return dict(status='pending', proposal_id='proposal-1')
    executor.submit = pending
    first = executor.execute(resolved(), session_id='a', request_id='1' * 32, authorized=True)
    assert first['phase'] == 'awaiting_authorization' and first['result']['proposal_id'] == 'proposal-1'
    again = executor.execute(resolved(), session_id='a', request_id='1' * 32, authorized=True)
    assert again['phase'] == 'completed' and len(library.writes) == 1


def test_pure_step_never_repeats_unknown_write_or_pending_proposal():
    plan = resolve_parameters({}, explicit=dict(action='cancel'))
    for status, phase in [('unknown', 'unknown'), ('pending', 'awaiting_authorization')]:
        result = next_step(plan, [dict(tool_name='propose_campus_library_cancel', status='ok',
                                      result_summary=dict(status=status))])
        assert result['phase'] == phase and 'tool_name' not in result


def test_pure_reserve_steps_keep_current_parameters_and_official_ids():
    plan = resolved()
    first = next_step(plan, now=NOW)
    assert first['arguments'] == dict(action='bookings', date=TARGET['date'])
    own = read_run(first['arguments'], personal())
    second = next_step(plan, [own], now=NOW)
    assert second['phase'] == 'read_availability'
    available = dict(status='ready', action='availability', source='library_platform_api', verified=True,
                     auth_verified=True, complete_verified=True, has_more=False,
                     items=[dict(TARGET, available=True)])
    third = next_step(plan, [own, read_run(second['arguments'], available)], now=NOW)
    assert third['tool_name'] == 'propose_campus_library_reserve' and third['arguments'] == TARGET


def test_pure_steps_read_full_tool_result_instead_of_truncated_summary():
    import json
    plan = resolve_parameters({}, explicit=dict(action='cancel'))
    run = dict(tool_name='campus_library_query', status='ok', call_id='read-1',
               arguments_summary={'action': 'bookings'}, result_summary={'items': []})
    conversation = [dict(role='tool', name='campus_library_query', tool_call_id='read-1', content=json.dumps(personal([BOOKING])))]
    result = next_step(plan, [run], conversation)
    assert result['tool_name'] == 'propose_campus_library_cancel'
    assert result['arguments']['booking_id'] == '900001'


def test_stale_or_forged_success_does_not_become_completed():
    plan = resolve_parameters({}, explicit=dict(action='cancel'))
    step = next_step(plan, [dict(tool_name='propose_campus_library_cancel', status='ok',
                                result_summary=dict(status='verified', verified=True, cancelled=True,
                                                    source='model_claim', booking_id='900001'))])
    assert step['phase'] == 'unknown' and 'tool_name' not in step


def test_pure_availability_cannot_replace_requested_area_with_unverified_location():
    plan = resolved()
    own = read_run(dict(action='bookings', date=TARGET['date']), personal())
    request = next_step(plan, [own], now=NOW)['arguments']
    wrong = dict(status='ready', action='availability', source='library_platform_api', verified=True,
                 auth_verified=True, complete_verified=True, has_more=False,
                 items=[dict(TARGET, area='其他馆舍', available=True)])
    result = next_step(plan, [own, read_run(request, wrong)], now=NOW)
    assert result['phase'] == 'needs_input' and 'tool_name' not in result


def test_real_library_ledger_and_parameter_checkpoint_never_repeat_unknown_write(tmp_path):
    from types import SimpleNamespace
    from sjtu_learning_assistant.campus_library import LibraryService
    calls = []
    prepared = dict(TARGET, available=True, revision='b' * 24, owner_fingerprint='a' * 64)

    def rpc(site, profile, arguments, **kwargs):
        calls.append(deepcopy(arguments))
        action = arguments['action']
        if action == 'bookings':
            return personal()
        if action == 'availability':
            return dict(status='ready', verified=True, auth_verified=True, items=[prepared])
        return dict(action=action, status='unknown', verified=False, submitted=action == 'reserve')

    web = SimpleNamespace(status=lambda: dict(states=[dict(profile='default', site='library_seat',
                          phase='loaded', auth='signed_in')]), rpc=rpc)
    library = LibraryService(tmp_path, lambda: web)
    def submit(action, profile, target, request_id, cancel_check):
        return library.reserve(profile, request_id, cancel_check, **target)
    executor = LibraryParameterWorkflow(tmp_path, library, submit=submit, now=lambda: NOW)
    result = executor.execute(resolved(), session_id='a', request_id='1' * 32, authorized=True)
    assert result['phase'] == 'unknown'
    restarted = LibraryParameterWorkflow(tmp_path, LibraryService(tmp_path, lambda: web),
                                        submit=submit, now=lambda: NOW)
    again = restarted.execute(resolved(), session_id='a', request_id='1' * 32, authorized=True)
    assert again['phase'] == 'unknown'
    assert [value['action'] for value in calls].count('reserve') == 1
    assert calls[-1]['action'] == 'reconcile' and calls[-1]['seat'] == TARGET['seat']


@pytest.mark.parametrize('change', ['role', 'name', 'call_id', 'action', 'date', 'coverage'])
def test_planner_rejects_wrong_message_binding_or_personal_query_scope(change):
    import json
    plan = resolve_parameters({}, explicit=dict(action='cancel', date=TARGET['date']))
    run = dict(tool_name='campus_library_query', status='ok', call_id='read-1',
               arguments_summary=dict(action='bookings', date=TARGET['date']), result_summary=personal([BOOKING]))
    result = personal([BOOKING])
    message = dict(role='tool', name='campus_library_query', tool_call_id='read-1')
    if change == 'role': message['role'] = 'assistant'
    if change == 'name': message['name'] = 'unrelated_tool'
    if change == 'call_id': run.pop('call_id')
    if change == 'action': result['action'] = 'availability'
    if change == 'date': result['date'] = '2026-12-22'
    if change == 'coverage': result['coverage']['begin_date'] = '2026-12-22'
    message['content'] = json.dumps(result)
    step = plan_next_step(plan, [run], [message], NOW)
    assert step.get('tool_name') != 'propose_campus_library_cancel'
    assert step.get('phase') in {'read_personal', 'failed'}


def test_summary_without_full_tool_body_never_substitutes_for_official_records():
    plan = resolve_parameters({}, explicit=dict(action='cancel'))
    run = dict(tool_name='campus_library_query', status='ok', call_id='read-1',
               arguments_summary={'action': 'bookings'}, result_summary=personal([BOOKING]))
    step = plan_next_step(plan, [run], [], NOW)
    assert step['phase'] == 'failed' and 'tool_name' not in step


def test_registry_business_summary_uses_original_assistant_arguments_and_does_not_requery():
    import json
    plan = resolve_parameters({}, explicit=dict(action='cancel', date=TARGET['date']))
    request = dict(action='bookings', date=TARGET['date'])
    run = dict(tool_name='campus_library_query', status='ok', call_id='registry-read', arguments_summary=dict(
        operation='library_query', site=None, action='bookings', status='ready', date=TARGET['date']),
        result_summary=dict(verified=True, items=[]))
    conversation = [dict(role='assistant', content='', tool_calls=[dict(id='registry-read', type='function',
        function=dict(name='campus_library_query', arguments=json.dumps(request)))]),
        dict(role='tool', name='campus_library_query', tool_call_id='registry-read',
             content=json.dumps(personal([BOOKING])))]
    result = plan_next_step(plan, [run], conversation, NOW)
    assert result['tool_name'] == 'propose_campus_library_cancel'
    assert result['arguments']['booking_id'] == '900001'


@pytest.mark.parametrize('bad', ['name', 'id', 'arguments', 'wrong_date', 'summary_only'])
def test_registry_summary_cannot_override_original_tool_call_identity_or_arguments(bad):
    import json
    plan = resolve_parameters({}, explicit=dict(action='cancel', date=TARGET['date']))
    run = dict(tool_name='campus_library_query', status='ok', call_id='registry-read', arguments_summary=dict(
        operation='library_query', action='bookings', status='ready', date=TARGET['date']))
    call = dict(id='registry-read', type='function', function=dict(name='campus_library_query', arguments=json.dumps(
        dict(action='bookings', date=TARGET['date']))))
    if bad == 'name': call['function']['name'] = 'unrelated_tool'
    if bad == 'id': call['id'] = 'another-read'
    if bad == 'arguments': call['function']['arguments'] = 'invalid-json'
    if bad == 'wrong_date': call['function']['arguments'] = json.dumps(dict(action='bookings', date='2026-12-22'))
    conversation = [dict(role='assistant', content='', tool_calls=[call]), dict(role='tool',
        name='campus_library_query', tool_call_id='registry-read', content=json.dumps(personal([BOOKING])))]
    if bad == 'summary_only': conversation.pop(0)
    result = plan_next_step(plan, [run], conversation, NOW)
    assert result.get('tool_name') != 'propose_campus_library_cancel'


@pytest.mark.parametrize('failure', ['rejected', 'error', 'malformed', 'omitted', 'wrong_action'])
@pytest.mark.parametrize('action', ['bookings', 'availability'])
def test_failed_or_missing_original_query_result_terminates_without_repeating(action, failure):
    import json
    plan = resolved()
    personal_args = dict(action='bookings', date=TARGET['date'])
    own = read_run(personal_args, personal())
    request = personal_args if action == 'bookings' else dict(action='availability', **TARGET)
    run = dict(tool_name='campus_library_query', status='ok', call_id='failed-original', arguments_summary=dict(
        operation='library_query', site=None, action=action, status='ready', date=TARGET['date']))
    conversation = [dict(role='assistant', content='', tool_calls=[dict(id='failed-original', type='function',
        function=dict(name='campus_library_query', arguments=json.dumps(request)))])]
    if action == 'availability':
        conversation.append(dict(role='tool', name='campus_library_query', tool_call_id=own['call_id'],
                                 content=json.dumps(personal())))
    result = personal() if action == 'bookings' else dict(action='availability', status='ready')
    content = json.dumps(result)
    if failure in {'rejected', 'error'}:
        run['status'] = failure
    if failure == 'malformed': content = '{broken-json'
    if failure == 'wrong_action': content = json.dumps(dict(result, action='unrelated'))
    if failure != 'omitted':
        conversation.append(dict(role='tool', name='campus_library_query', tool_call_id='failed-original', content=content))
    step = plan_next_step(plan, [own, run] if action == 'availability' else [run], conversation, NOW)
    assert step['phase'] == 'failed' and 'tool_name' not in step
    assert '未再次查询或提交' in step['content']
