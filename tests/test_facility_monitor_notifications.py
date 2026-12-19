"""校园设施监测双通道提醒；不发送真实系统通知。"""
import threading
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.facility_monitor_notifications import (
    FacilityMonitorNotifier, MAX_SEEN_EVENTS, normalize_event,
)
from sjtu_learning_assistant.notifications import MacOSNotificationSender


def event(identity='event-1', **changes):
    return dict(id=identity, job_id='job-1', kind='available', title='图书馆空位提醒',
                message='主馆有符合条件的空位，可在应用内查看。', site='library_seat',
                profile='default', created_at='2026-12-19T10:00:00+08:00', **changes)


class Sender:
    def __init__(self, failure=False): self.calls = []; self.failure = failure
    def send(self, title, subtitle, body):
        self.calls.append((title, subtitle, body))
        if self.failure: raise RuntimeError('token=must-not-leak')


def test_system_and_app_each_dispatch_once_without_claiming_seen():
    sender = Sender(); observed = []
    notifier = FacilityMonitorNotifier(observed.append, sender, platform='darwin')
    result = notifier.notify(event())
    assert result['system'] == {'status': 'requested'}
    assert result['app'] == {'status': 'dispatched', 'target': 'facilities'}
    assert observed[0]['target'] == 'facilities'
    assert observed[0]['site'] == 'library_seat'
    assert notifier.notify(event())['duplicate']
    assert len(sender.calls) == len(observed) == 1
    assert 'seen' not in str(result) and 'delivered' not in str(result)


def test_system_failure_keeps_app_route_and_does_not_expose_error_credentials():
    observed = []; sender = Sender(failure=True)
    result = FacilityMonitorNotifier(observed.append, sender, platform='darwin').notify(event())
    assert result['system']['status'] == 'failed'
    assert result['app']['status'] == 'dispatched'
    assert len(observed) == 1
    assert 'must-not-leak' not in str(result)


def test_app_sink_failure_keeps_ledger_pending_and_still_requests_system():
    def rejected(value): raise ValueError('do-not-copy-error')
    result = FacilityMonitorNotifier(rejected, Sender(), platform='win32').notify(event())
    assert result['system']['status'] == 'requested'
    assert result['app']['status'] == 'pending'
    assert 'do-not-copy-error' not in str(result)


def test_background_without_renderer_uses_system_and_persistent_ledger_pending():
    sender = Sender()
    result = FacilityMonitorNotifier(sender=sender, platform='darwin').notify(event())
    assert result['system']['status'] == 'requested'
    assert result['app']['status'] == 'pending'
    assert len(sender.calls) == 1


def test_unsupported_system_explicitly_preserves_application_notification():
    sender = Sender()
    result = FacilityMonitorNotifier(sender=sender, platform='linux').notify(event())
    assert result['system']['status'] == 'unsupported'
    assert result['app']['status'] == 'pending'
    assert sender.calls == []


@pytest.mark.parametrize('changes', [
    {'id': '../escape'}, {'job_id': ''}, {'site': 'https://example.com'},
    {'profile': 'other'}, {'kind': 'send_to_friend'}, {'message': ''},
    {'message': {'token': 'secret'}},
])
def test_invalid_events_never_notify(changes):
    value = event(); value.update(changes)
    sender = Sender(); notifier = FacilityMonitorNotifier(sender=sender, platform='darwin')
    with pytest.raises(ValueError): notifier.notify(value)
    assert not sender.calls


def test_text_sanitization_fixed_target_and_no_credentials_or_extra_data():
    value = event(); value.update(
        title='测试\x00提醒', message='找到空位 token=secret123 https://example.com/login?ticket=private\x00',
        target='external', cookie='should-not-be-echoed', phone='should-not-be-echoed',
    )
    clean = normalize_event(value)
    assert clean['target'] == 'facilities'
    assert 'secret123' not in str(clean) and 'ticket=private' not in str(clean)
    assert '\x00' not in str(clean) and 'should-not-be-echoed' not in str(clean)
    assert set(clean) == {'id','job_id','kind','title','message','site','profile','target','created_at'}


def test_native_sender_uses_fixed_script_argv_without_shell_interpolation():
    calls = []
    def runner(argv, **kwargs):
        calls.append((argv, kwargs)); return SimpleNamespace(returncode=0, stderr='')
    sender = MacOSNotificationSender(runner=runner, platform='darwin')
    value = event(); value['message'] = '原样文字 $(touch nope); `echo nope` "quoted"'
    result = FacilityMonitorNotifier(sender=sender, platform='darwin').notify(value)
    argv, options = calls[0]
    assert result['system']['status'] == 'requested'
    assert argv[0] == '/usr/bin/osascript' and argv[1] == '-e' and argv[3] == '--'
    assert '$(touch nope)' in argv[-1] and 'touch nope' not in argv[2]
    assert options.get('shell', False) is False and options['timeout'] == 10


def test_concurrent_same_event_and_bounded_dedupe():
    sender = Sender(); notifier = FacilityMonitorNotifier(sender=sender, platform='darwin')
    threads = [threading.Thread(target=notifier.notify, args=(event(),)) for _ in range(8)]
    for thread in threads: thread.start()
    for thread in threads: thread.join()
    assert len(sender.calls) == 1
    for index in range(MAX_SEEN_EVENTS + 1): notifier.notify(event(f'new-{index}'))
    assert len(notifier._seen) == MAX_SEEN_EVENTS


def test_caller_cannot_mutate_cached_delivery_or_sink_input():
    def mutate(value): value['site'] = 'outside'
    notifier = FacilityMonitorNotifier(mutate, Sender(), platform='darwin')
    result = notifier.notify(event()); result['system']['status'] = 'modified'
    duplicate = notifier.notify(event())
    assert duplicate['system']['status'] == 'requested'
    assert duplicate['app']['target'] == 'facilities'
