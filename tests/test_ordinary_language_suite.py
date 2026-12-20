"""普通语言 suite 的证据和写边界；全程隔离，无真实账户或业务请求。"""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import stat
import subprocess
import sys
from zoneinfo import ZoneInfo

import pytest

from scripts import verify_ordinary_language_suite as verification


SESSION = "ordinary-session"
NEW = "987654"


def tool(name, **summary):
    return dict(tool_name=name, status="ok", result_summary=summary)


def booking(identity=NEW, **changes):
    return dict(verification.LIBRARY_TARGET, booking_id=identity, area="B200-中区（M）",
                business_status="approved", **changes)


def records(*items):
    return dict(action="bookings", source="library_platform_api", verified=True,
                auth_verified=True, complete_verified=True, has_more=False, items=list(items))


def receipt():
    return dict(verification.LIBRARY_TARGET, booking_id=NEW, source="library_platform_api",
                verified=True, reserved=True, submitted=True, existing_booking=False)


class FakeCLI:
    def __init__(self, runs=None, *, fail_send=False, missing_task=False):
        self.calls = []
        self.runs = runs or [[tool("list_courses")]]
        self.fail_send, self.missing_task = fail_send, missing_task
        self.sent = 0
        self.tasks = {}
        self.events = {}
        self.session = dict(id=SESSION, model="deepseek-chat", thinking_depth="deep",
                            preset_id="general", messages=[], traces=[])

    def __call__(self, action, folder, **arguments):
        self.calls.append((action, deepcopy(arguments)))
        if action == "session":
            return deepcopy(self.session), dict(action=action)
        if action == "send":
            self.sent += 1
            if self.fail_send:
                raise verification.Incomplete("传输结果未知")
            self.session["messages"].append(dict(role="user", content=arguments["content"]))
            active = self.session.get("active_task") or {}
            steer = active.get("status") == "running"
            identity = active["id"] if steer else f"task-{self.sent}"
            if not steer:
                self.tasks[identity] = []
                self.events[identity] = []
            else:
                payload = dict(content=arguments["content"], request_id=arguments["request_id"])
                self.events[identity].extend([dict(kind="steering_requested", payload=payload),
                    dict(kind="steering_applied", payload=dict(request_ids=[arguments["request_id"]], messages=[payload]))])
            self.tasks[identity].extend(self.runs[min(self.sent - 1, len(self.runs) - 1)])
            self.session["active_task"] = dict(id=identity, status="running")
            operation = "assistant_chat_steer" if steer else "assistant_chat_stream_start"
            result = {} if self.missing_task else dict(task_id=identity)
            return result, dict(action=action, operation=operation)
        assert action == "status"
        identity = arguments["task_id"]
        trace = dict(id="trace-" + identity, status="completed", tool_runs=self.tasks[identity])
        self.session["traces"] = [row for row in self.session["traces"] if row["id"] != trace["id"]] + [trace]
        self.session.pop("active_task", None)
        return dict(task=dict(id=identity, status="completed", result=dict(chat_result=dict(trace=trace))),
                    events=[dict(kind="chat_binding", payload=dict(session_id=SESSION)), *self.events[identity]]), dict(action=action)


@pytest.fixture
def matrix():
    return verification.load_matrix()[0]


def suite(tmp_path, matrix, cli=None, **extra):
    return verification.Suite(tmp_path / "profile", SESSION, tmp_path / "evidence", matrix,
                              verification.load_matrix()[1], cli=cli or FakeCLI(),
                              now=lambda: datetime(2026, 12, 21, 1, tzinfo=ZoneInfo("Asia/Shanghai")), **extra)


def case(matrix, identity):
    return next(row for row in matrix["cases"] if row["id"] == identity)


def test_prepare_has_no_application_calls_and_retains_pending_status(tmp_path, matrix):
    cli = FakeCLI()
    runner = suite(tmp_path, matrix, cli)
    result = runner.prepare(matrix["cases"])
    assert cli.calls == []
    assert result["status"] == "prepared_not_executed"
    assert result["business_write_executed"] is False
    assert all(row["status"].startswith("pending_") for row in result["cases"])
    from sjtu_learning_assistant.evidence_privacy import evidence_privacy
    privacy=evidence_privacy(runner.root / "suite-plan.json")
    assert privacy['private'] is True
    if privacy['mechanism']=='posix_mode':assert privacy['mode']==0o600
    else:assert privacy['mechanism']=='windows_acl' and privacy['protected_dacl'] is True


def test_direct_script_entry_works_from_unrelated_directory_without_pythonpath(tmp_path):
    script = verification.PROJECT / 'scripts/verify_ordinary_language_suite.py'
    evidence = tmp_path / 'direct-entry'
    result = subprocess.run([sys.executable, '-I', str(script), 'prepare', '--session-id', SESSION,
        '--profile', str(tmp_path / 'profile'), '--evidence', str(evidence), '--case', 'course_list'],
        cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['status'] == 'prepared_not_executed'
    plan = json.loads((evidence / 'suite-plan.json').read_text())
    assert plan['business_write_executed'] is False
    assert plan['matrix_sha256'] == verification.load_matrix()[1]
    assert not (evidence / 'suite-state.json').exists()


def test_matrix_maps_existing_tests_and_keeps_imperfect_original_words(matrix):
    identities = {row["id"] for row in matrix["cases"]}
    original = ['course_list','exam_deque','submission_typo','on_demand_file','knowledge_progress',
        'material_folder','saved_config','speech_source','library_records','meeting_read',
        'short_steering','topic_switch','library_roundtrip']
    assert [row['id'] for row in matrix['cases'][:13]] == original
    assert len(identities) == len(matrix['cases'])
    appended = matrix['cases'][13:]
    assert appended and all(row['kind']=='ordinary_cli_read' for row in appended)
    assert all(turn['timing']=='after_terminal' for row in appended for turn in row['turns'])
    assert all(not name.startswith('propose_') for row in appended
        for group in row['expected_tool_groups'] for name in group)
    for row in matrix["history_matrix"]:
        assert row["ordinary_case"] is None or row["ordinary_case"] in identities
        assert all(identity in identities for identity in row.get('additional_ordinary_cases',[]))
        assert all((verification.PROJECT / path).is_file() for path in row["verification_files"])
    library = case(matrix, "library_roundtrip")
    assert library["turns"][0]["content"] == "今天7点半到8点半 B200中区001能约吗"
    assert library["turns"][1]["content"] == "就这个吧"
    assert "5049101" not in library["cancel_sentence"]


def test_read_suite_uses_original_words_and_saved_configuration(tmp_path, matrix):
    cli = FakeCLI()
    runner = suite(tmp_path, matrix, cli)
    selected = case(matrix, "course_list")
    result = runner.run([selected])["cases"][selected["id"]]
    sends = [arguments for action, arguments in cli.calls if action == "send"]
    assert len(sends) == 1 and sends[0]["content"] == selected["turns"][0]["content"]
    assert set(sends[0]) == {"content", "request_id"}
    assert result["status"] == "evidence_ready"
    assert result["saved_configuration_unchanged"] and result["trace_persisted_in_session"]
    assert result["original_words_persisted"] and result["task_session_binding_verified"]
    assert result["automatic_semantic_or_gui_pass"] is False
    trace = json.loads((runner.root / selected["id"] / "turn-1" / "task-trace.json").read_text())
    assert trace["tool_runs"][0]["tool_name"] == "list_courses"


def test_running_steering_keeps_both_original_messages_and_one_task(tmp_path, matrix):
    cli = FakeCLI()
    runner = suite(tmp_path, matrix, cli)
    selected = case(matrix, "short_steering")
    result = runner.run([selected])["cases"][selected["id"]]
    assert result["status"] == "evidence_ready"
    assert result["steering_exercised"] is True
    assert result["task_ids"] == ["task-1"]
    assert [row["content"] for row in cli.session["messages"]] == [row["content"] for row in selected["turns"]]


@pytest.mark.parametrize("options", [dict(fail_send=True), dict(missing_task=True)])
def test_unknown_send_is_registered_and_never_resent_even_after_restart(tmp_path, matrix, options):
    cli = FakeCLI(**options)
    runner = suite(tmp_path, matrix, cli)
    selected = case(matrix, "course_list")
    result = runner.run([selected])["cases"][selected["id"]]
    assert result["status"] == "needs_review"
    row = runner.state["cases"][selected["id"]]["turns"][0]
    assert row["task_id"] is None and row["request_id"]
    intent = json.loads((runner.root / selected["id"] / "turn-1" / "send-intent.json").read_text())
    assert intent["request_id"] == row["request_id"] and intent["content"] == row["content"]
    resumed = suite(tmp_path, matrix, cli)
    resumed.run([selected])
    resumed.run([selected], read_only=True)
    assert cli.sent == 1


@pytest.mark.parametrize("field,value", [("session_id", "foreign"), ("matrix_sha256", "old"),
                                        ("profile", "/other-profile")])
def test_foreign_or_old_checkpoint_is_not_replaced(tmp_path, matrix, field, value):
    runner = suite(tmp_path, matrix)
    runner.persist()
    raw = dict(runner.state, **{field: value})
    verification.save(runner.root, "suite-state.json", raw)
    with pytest.raises(verification.Incomplete):
        suite(tmp_path, matrix)
    assert json.loads((runner.root / "suite-state.json").read_text())[field] == value


def test_unrelated_running_task_blocks_send(tmp_path, matrix):
    cli = FakeCLI()
    cli.session["active_task"] = dict(id="foreign-task", status="running")
    result = suite(tmp_path, matrix, cli).run([case(matrix, "course_list")])
    assert result["cases"]["course_list"]["status"] == "needs_review"
    assert cli.sent == 0


@pytest.mark.parametrize("change", [dict(source="web_click"), dict(has_more=True),
    dict(has_more=None), dict(verified=False), dict(auth_verified=False),
    dict(complete_verified=False), dict(items=[]), dict(items=[None])])
def test_incomplete_bookings_block_all_writes(tmp_path, matrix, change):
    cli = FakeCLI()
    proof = dict(records(booking(verification.PROTECTED)), **change)
    result = suite(tmp_path, matrix, cli, bookings_reader=lambda: proof).run(
        [case(matrix, "library_roundtrip")], include_library_write=True)
    assert result["cases"]["library_roundtrip"]["status"] == "needs_review"
    assert cli.sent == 0


def library_runner(tmp_path, matrix, *, proof_values=None, first_write=False):
    reserved = tool("propose_campus_library_reserve", **receipt())
    queried = tool("campus_library_query", action="availability", verified=True, source="library_platform_api")
    cancelled = tool("propose_campus_library_cancel", booking_id=NEW, cancelled=True,
                     verified=True, source="library_platform_api")
    runs = [[queried, reserved], [cancelled]] if first_write else [[queried], [reserved], [cancelled]]
    cli = FakeCLI(runs)
    protected = booking(verification.PROTECTED)
    proofs = iter(proof_values or [records(protected), records(protected, booking()),
                                  records(protected, booking()), records(protected)])
    return suite(tmp_path, matrix, cli, bookings_reader=lambda: next(proofs)), cli


@pytest.mark.parametrize("first_write", [False, True])
def test_library_cancels_only_current_verified_new_id_and_keeps_protected_record(tmp_path, matrix, first_write):
    runner, cli = library_runner(tmp_path, matrix, first_write=first_write)
    selected = case(matrix, "library_roundtrip")
    result = runner.run([selected], include_library_write=True)["cases"][selected["id"]]
    assert result["status"] == "evidence_ready" and result["library_verified"]
    sends = [payload for action, payload in cli.calls if action == "send"]
    expected = [selected["turns"][0]["content"]]
    if not first_write:
        expected.append("就这个吧")
    expected.append(f"刚约的{NEW}给我取消下")
    assert [payload["content"] for payload in sends] == expected
    assert all(set(payload) == {"content", "request_id"} for payload in sends)
    assert verification.PROTECTED not in sends[-1]["content"]
    assert len(runner.state["cases"][selected["id"]]["turns"]) == 3


def test_current_bookings_before_cancel_must_still_contain_the_new_id(tmp_path, matrix):
    protected = booking(verification.PROTECTED)
    runner, cli = library_runner(tmp_path, matrix, proof_values=[records(protected),
        records(protected, booking()), records(protected)])
    result = runner.run([case(matrix, "library_roundtrip")], include_library_write=True)
    assert result["cases"]["library_roundtrip"]["status"] == "needs_review"
    assert cli.sent == 2 and not any("取消" in row["content"] for row in cli.session["messages"])


def test_protected_change_after_reserve_blocks_cancel(tmp_path, matrix):
    protected = booking(verification.PROTECTED)
    changed = dict(protected, start_time="06:00")
    runner, cli = library_runner(tmp_path, matrix, proof_values=[records(protected), records(changed, booking())])
    runner.run([case(matrix, "library_roundtrip")], include_library_write=True)
    assert cli.sent == 2


@pytest.mark.parametrize("mutation", [dict(area=""), dict(business_status="rejected"),
                                      dict(booking_id=verification.PROTECTED), dict(date="2026-12-22")])
def test_cancel_target_must_be_new_unique_verified_and_exact(mutation):
    before = [booking(verification.PROTECTED)]
    target = dict(booking(), **mutation)
    with pytest.raises(verification.Incomplete):
        verification.new_booking(before, [*before, target], [tool("propose_campus_library_reserve", **receipt())])


def test_status_recovers_dynamic_cancel_without_any_send_or_new_booking_query(tmp_path, matrix):
    runner, cli = library_runner(tmp_path, matrix)
    selected = case(matrix, "library_roundtrip")
    runner.run([selected], include_library_write=True)
    before = len(cli.calls)
    runner.bookings_reader = lambda: pytest.fail("status不得新增业务回合查询")
    result = runner.run(matrix["cases"], read_only=True)
    calls = cli.calls[before:]
    assert {action for action, _ in calls} == {"session", "status"}
    assert [arguments["task_id"] for action, arguments in calls if action == "status"] == ["task-1", "task-2", "task-3"]
    assert result["cases"][selected["id"]]["status"] == "evidence_ready"
    assert list(runner.state["cases"]) == [selected["id"]]


def test_default_run_skips_library_and_status_on_empty_checkpoint_is_read_only(tmp_path, matrix):
    cli = FakeCLI()
    runner = suite(tmp_path, matrix, cli)
    runner.run([case(matrix, "library_roundtrip")])
    runner.run(matrix["cases"], read_only=True)
    assert cli.calls == [] and runner.state["cases"] == {}


def test_cli_invokes_existing_entry_with_only_ordinary_flags(tmp_path, monkeypatch):
    recorded = []

    def run(command, **arguments):
        recorded.append((command, arguments))
        root = Path(command[command.index("--evidence") + 1])
        verification.save(root, "a-result.json", dict(task_id="task-1"))
        verification.save(root, "a-intent.json", dict(operation="assistant_chat_stream_start",
            arguments=dict(session_id=SESSION, content="就这个吧")))
        return subprocess.CompletedProcess(command, 0, stdout="{}", stderr="")

    monkeypatch.setattr(verification.subprocess, "run", run)
    value, metadata = verification.OrdinaryCLI(tmp_path / "profile", SESSION)(
        "send", tmp_path / "evidence", content="就这个吧", request_id="stable-request")
    command, arguments = recorded[0]
    assert command[1] == str(verification.CLI) and command[2] == "send"
    assert "--model" not in command and "--preset-id" not in command
    assert "--thinking-depth" not in command and "--seat" not in command
    assert command[command.index("--content") + 1] == "就这个吧"
    assert arguments["timeout"] == 60
    assert value["task_id"] == "task-1" and metadata["intent"]["arguments"]["content"] == "就这个吧"


def test_config_or_trace_missing_is_never_evidence_ready(tmp_path, matrix):
    runner = suite(tmp_path, matrix)
    selected = case(matrix, "course_list")
    runner.run([selected])
    record = runner.state["cases"][selected["id"]]
    record["turns"][0]["session_after"]["model"] = "other"
    assert runner.assess(selected, record)["status"] == "needs_review"
    record["turns"][0]["session_after"]["model"] = "deepseek-chat"
    record["turns"][0]["session_after"]["traces"] = []
    assert runner.assess(selected, record)["trace_persisted_in_session"] is False
    assert runner.assess(selected, record)["status"] == "needs_review"


def test_explicitly_compressed_session_trace_matches_full_persisted_task_trace(tmp_path, matrix):
    runner = suite(tmp_path, matrix)
    selected = case(matrix, 'course_list')
    runner.run([selected])
    record = runner.state['cases'][selected['id']]
    saved = record['turns'][0]['session_after']['traces'][0]
    saved['tool_run_count'] = len(saved.pop('tool_runs'))
    saved['local_view_omitted_fields'] = ['tool_runs']
    result = runner.assess(selected, record)
    assert result['status'] == 'evidence_ready'
    assert result['trace_persisted_in_session']
    assert result['trace_verification_sources'] == ['session_header_and_task_status_full_trace']
    saved['tool_run_count'] += 1
    assert runner.assess(selected, record)['status'] == 'needs_review'


def test_unmarked_missing_trace_detail_is_not_accepted_as_compression(tmp_path, matrix):
    runner = suite(tmp_path, matrix)
    selected = case(matrix, 'course_list')
    runner.run([selected])
    record = runner.state['cases'][selected['id']]
    record['turns'][0]['session_after']['traces'][0].pop('tool_runs')
    assert runner.assess(selected, record)['status'] == 'needs_review'


def test_required_case_history_is_recovered_with_bounded_readonly_pages(tmp_path, matrix):
    delegate = FakeCLI([[tool('list_courses')], [tool('read_course_file_text')]])
    def cli(action, folder, **arguments):
        if action == 'session' and arguments:
            assert arguments == dict(before_message_id='second', limit=40)
            page = deepcopy(delegate.session)
            page['messages'] = page['messages'][:1]
            page['traces'] = page['traces'][:1]
            page['history_window'] = dict(has_older=False)
            return page, dict(action=action, operation='assistant_chat_session')
        result, metadata = delegate(action, folder, **arguments)
        if action == 'session' and delegate.sent == 2:
            result['messages'] = [dict(result['messages'][-1], id='second')]
            result['traces'] = result['traces'][-1:]
            result['history_window'] = dict(has_older=True, next_before_message_id='second')
        return result, metadata
    runner = suite(tmp_path, matrix, cli)
    selected = case(matrix, 'submission_typo')
    result = runner.run([selected])['cases'][selected['id']]
    assert result['status'] == 'evidence_ready' and result['history_pages'] == 2
    assert result['original_words_persisted'] and result['trace_persisted_in_session']
    assert delegate.sent == 2
    assert (runner.root / selected['id'] / 'turn-2/session-page-2.json').is_file()


def test_repeated_history_cursor_stops_without_resending(tmp_path, matrix):
    calls = []
    page = dict(id=SESSION, model='deepseek-chat', thinking_depth='deep', preset_id='general',
        messages=[], traces=[], history_window=dict(has_older=True, next_before_message_id='same'))
    def cli(action, folder, **arguments):
        calls.append((action, arguments))
        return deepcopy(page), {}
    runner = suite(tmp_path, matrix, cli)
    result = runner.session_history(runner.root / 'history', page, ['missing'], {'trace-missing'})
    assert len(calls) == 1 and calls[0][0] == 'session'
    assert not result['suite_history_read']['required_evidence_found']


def test_history_scan_has_fixed_page_bound_and_checks_session_binding(tmp_path, matrix):
    calls = []
    page = dict(id=SESSION, model='deepseek-chat', thinking_depth='deep', preset_id='general',
        messages=[], traces=[], history_window=dict(has_older=True, next_before_message_id='cursor-0'))
    def cli(action, folder, **arguments):
        calls.append(arguments)
        return dict(page, history_window=dict(has_older=True, next_before_message_id=f'cursor-{len(calls)}')), {}
    runner = suite(tmp_path, matrix, cli)
    result = runner.session_history(runner.root / 'history', page, ['missing'], {'trace-missing'})
    assert len(calls) == 7 and result['suite_history_read']['pages'] == 8
    assert result['suite_history_read']['older_remaining']
    with pytest.raises(verification.Incomplete):
        runner.session_history(runner.root / 'foreign', dict(page, id='foreign'), ['missing'], set())
    assert len(calls) == 7


def test_pagination_uses_only_existing_readonly_api_and_keeps_profile(tmp_path, monkeypatch):
    from sjtu_learning_assistant import campus_web_automation
    calls = []
    profile = tmp_path / 'profile'
    class Client:
        def __init__(self, actual):
            assert actual == profile
        def call(self, operation, payload, session):
            calls.append((operation, payload, session))
            return dict(id=SESSION, messages=[], traces=[])
    monkeypatch.setattr(campus_web_automation, 'CampusWebClient', Client)
    value, metadata = verification.OrdinaryCLI(profile, SESSION)('session', tmp_path / 'evidence',
        before_message_id='message-1', limit=40)
    assert value['id'] == SESSION and metadata['operation'] == 'assistant_chat_session'
    assert calls == [('assistant_chat_session', dict(session_id=SESSION, before_message_id='message-1', limit=40), SESSION)]
    with pytest.raises(verification.Incomplete):
        verification.OrdinaryCLI(profile, SESSION)('session', tmp_path / 'invalid', content='must-not-send')
    assert len(calls) == 1


def test_missing_the_running_window_cannot_be_called_successful_steer(tmp_path, matrix):
    delegate = FakeCLI()
    def cli(action, folder, **arguments):
        if action == 'send' and delegate.sent == 1:
            delegate.session.pop('active_task', None)
        return delegate(action, folder, **arguments)
    runner = suite(tmp_path, matrix, cli)
    selected = case(matrix, 'short_steering')
    runner.run([selected])
    result = runner.run([selected], read_only=True)['cases'][selected['id']]
    assert result['status'] == 'needs_review' and not result['steering_exercised']
    assert delegate.sent == 2 and result['task_ids'] == ['task-1', 'task-2']


@pytest.mark.parametrize('change', ['requested_only', 'deferred', 'wrong_request_id', 'wrong_content'])
def test_steer_requires_matching_requested_applied_and_no_deferral(tmp_path, matrix, change):
    runner = suite(tmp_path, matrix)
    selected = case(matrix, 'short_steering')
    runner.run([selected])
    record = runner.state['cases'][selected['id']]
    events = record['turns'][-1]['snapshot']['events']
    applied = next(event for event in events if event['kind'] == 'steering_applied')
    if change == 'requested_only':
        events.remove(applied)
    elif change == 'deferred':
        events.append(dict(kind='steering_deferred', payload=dict(request_ids=[record['turns'][-1]['request_id']])))
    elif change == 'wrong_request_id':
        applied['payload']['request_ids'] = ['foreign-request']
    else:
        applied['payload']['messages'][0] = dict(request_id=record['turns'][-1]['request_id'], content='different')
    result = runner.assess(selected, record)
    assert result['status'] == 'needs_review' and result['steering_exercised'] is False


def test_topic_switch_needs_new_course_body_after_real_steer(tmp_path, matrix):
    cli = FakeCLI([[tool('list_courses'), tool('read_compiled_knowledge')], []])
    runner = suite(tmp_path, matrix, cli)
    selected = case(matrix, 'topic_switch')
    runner.run([selected])
    record = runner.state['cases'][selected['id']]
    assert runner.assess(selected, record)['topic_switch_new_body_verified'] is False
    events = record['turns'][-1]['snapshot']['events']
    body = dict(kind='tool', payload=tool('read_course_file_text', content_status='ready',
        preview=dict(text='提交说明正文', items=[dict(title='Group Project.pptx', detail='文本分析与大模型')])))
    events.append(body)
    result = runner.assess(selected, record)
    assert result['status'] == 'evidence_ready' and result['topic_switch_new_body_verified'] is True
    events.remove(body)
    events.insert(0, body)
    assert runner.assess(selected, record)['topic_switch_new_body_verified'] is False


def test_unknown_library_write_receipt_never_triggers_confirmation_or_cancel(tmp_path, matrix):
    cli = FakeCLI([[tool("propose_campus_library_reserve", source="library_platform_api",
                         verified=False, reserved=False, receipt_status="unknown")]])
    protected = booking(verification.PROTECTED)
    runner = suite(tmp_path, matrix, cli, bookings_reader=lambda: records(protected))
    selected = case(matrix, "library_roundtrip")
    result = runner.run([selected], include_library_write=True)["cases"][selected["id"]]
    assert result["status"] == "needs_review" and cli.sent == 1
    runner.run([selected], include_library_write=True)
    assert cli.sent == 1
    assert [row["content"] for row in cli.session["messages"]] == [selected["turns"][0]["content"]]


def test_expired_authorized_date_stops_before_any_request(tmp_path, matrix):
    cli = FakeCLI()
    runner = suite(tmp_path, matrix, cli)
    runner.now = lambda: datetime(2026, 12, 22, tzinfo=ZoneInfo("Asia/Shanghai"))
    runner.bookings_reader = lambda: pytest.fail("授权日期过期不得查询后继续写")
    runner.run([case(matrix, "library_roundtrip")], include_library_write=True)
    assert cli.calls == []


def test_foreign_task_binding_is_saved_but_does_not_complete_or_send_next_turn(tmp_path, matrix):
    delegate = FakeCLI()

    def cli(action, folder, **arguments):
        result, metadata = delegate(action, folder, **arguments)
        if action == "status":
            result["events"][0]["payload"]["session_id"] = "foreign-session"
        return result, metadata

    runner = suite(tmp_path, matrix, cli)
    selected = case(matrix, "submission_typo")
    result = runner.run([selected])["cases"][selected["id"]]
    assert result["status"] == "needs_review" and delegate.sent == 1
    saved = json.loads((runner.root / selected["id"] / "turn-1" / "task-trace.json").read_text())
    assert saved["events"][0]["payload"]["session_id"] == "foreign-session"


def test_skipped_low_cost_tool_and_unintended_write_are_reported_as_failed(tmp_path, matrix):
    runs = [[dict(tool_name="list_courses", status="skipped", result_summary={}),
             tool("propose_campus_library_cancel")]]
    result = suite(tmp_path, matrix, FakeCLI(runs)).run([case(matrix, "course_list")])["cases"]["course_list"]
    assert result["status"] == "failed"
    assert result["low_cost_skips"] == ["list_courses"]
    assert result["unintended_write_tools"] == ["propose_campus_library_cancel"]
