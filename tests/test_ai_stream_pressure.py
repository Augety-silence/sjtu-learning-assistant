from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL

from sjtu_learning_assistant.ai_stream_buffer import AIStreamEventBuffer
from sjtu_learning_assistant.ai_tasks import AITaskCancelled, AITaskLedger
from sjtu_learning_assistant.models import AITask, AITaskEvent


class Clock:
    now = 0.0

    def __init__(self):
        self.timers = []

    def timer(self, seconds, callback):
        class Timer:
            daemon = False
            cancelled = False

            def start(self):
                pass

            def cancel(self):
                self.cancelled = True

            def fire(self):
                callback()  # Simulate a callback already in flight even if cancelled.

        timer = Timer()
        self.timers.append((seconds, timer))
        return timer


@contextmanager
def ledger_fixture(path):
    engine = create_engine(URL.create('sqlite+pysqlite', database=str(path)))
    try:
        AITask.__table__.create(engine)
        AITaskEvent.__table__.create(engine)
        ledger = AITaskLedger(engine)
        task = ledger.create(None)['task']['id']
        ledger.start(task)
        yield ledger, task
    finally:
        engine.dispose()


def test_stream_resume_cursor_keeps_exact_text_and_marker_order_with_fewer_checks(tmp_path):
    with ledger_fixture(tmp_path / 'resume.sqlite') as (ledger, task):
        calls = []
        stats = {'cancel_selects': 0, 'event_inserts': 0}

        @event.listens_for(ledger.engine, 'before_cursor_execute')
        def count(conn, cursor, sql, *args):
            if sql.startswith('SELECT ai_tasks.cancel_requested '):
                stats['cancel_selects'] += 1
            if sql.startswith('INSERT INTO ai_task_events '):
                stats['event_inserts'] += 1

        def check():
            calls.append('check')
            assert not ledger.is_cancel_requested(task)

        def emit(kind, payload):
            calls.append('emit')
            ledger.append_event(task, kind, payload)

        clock = Clock()
        cursor = ledger.get(task)['next_sequence']
        with AIStreamEventBuffer(emit, check, clock=lambda: clock.now, timer_factory=clock.timer) as buffer:
            for _ in range(25):
                buffer.add('content_delta', {'delta': '字'})
            buffer.add('response_reset', {})
            before = ledger.get(task, after_sequence=cursor)
            assert [e['kind'] for e in before['events']] == ['content_delta'] * 3 + ['response_reset']
            assert ''.join(e['payload']['delta'] for e in before['events'][:-1]) == '字' * 25
            # Model the stored upper bound used by output_resume_cursor, then create
            # the next generation on the same task exactly as the ledger contract does.
            boundary = before['next_sequence']
            ledger.append_event(task, 'output_resumed', {'after_sequence': boundary})
            buffer.add('content_delta', {'delta': '新片段'})
        after = ledger.get(task, after_sequence=boundary)
        assert [row['sequence'] for row in after['events']] == [boundary + 1, boundary + 2]
        assert [(row['kind'], row['payload']) for row in after['events']] == [
            ('output_resumed', {'after_sequence': boundary}), ('content_delta', {'delta': '新片段'}),
        ]
        assert ledger.get(task, after_sequence=after['next_sequence'])['events'] == []
        assert stats == {'cancel_selects': 6, 'event_inserts': 6}
        assert all(i and calls[i - 1] == 'check' for i, call in enumerate(calls) if call == 'emit')


@pytest.mark.parametrize('trigger', ['threshold', 'timer', 'barrier', 'close', 'next-window'])
def test_cancel_is_rechecked_before_any_publish_even_inside_window(tmp_path, trigger):
    with ledger_fixture(tmp_path / 'cancel.sqlite') as (ledger, task):
        def check():
            if ledger.is_cancel_requested(task):
                raise AITaskCancelled('synthetic cancellation')

        clock = Clock()
        buffer = AIStreamEventBuffer(lambda k, p: ledger.append_event(task, k, p), check,
                                     clock=lambda: clock.now, timer_factory=clock.timer)
        kind = 'progress_delta' if trigger == 'timer' else 'content_delta'
        buffer.add(kind, {'delta': 'x'})
        ledger.cancel(task)
        after_cancel = ledger.get(task)['next_sequence']
        clock.now = 0.049
        if trigger == 'timer':
            seconds, timer = clock.timers[0]
            assert seconds == 0.1
            timer.fire()
        with pytest.raises(AITaskCancelled, match='synthetic cancellation'):
            if trigger == 'threshold':
                buffer.add(kind, {'delta': '01234567890'})
            elif trigger == 'barrier':
                buffer.add('response_reset', {})
            elif trigger == 'next-window':
                buffer.add(kind, {'delta': 'y'})  # Allowed in RAM, never published.
                clock.now = 0.050
                buffer.add(kind, {'delta': 'z'})
            else:
                buffer.close()
        buffer.close(flush=False)
        assert ledger.get(task, after_sequence=after_cancel)['events'] == []


def test_event_without_buffered_text_also_checks_cancel():
    calls = []

    def check():
        raise AITaskCancelled('synthetic cancellation')

    buffer = AIStreamEventBuffer(lambda *args: calls.append(args), check)
    with pytest.raises(AITaskCancelled):
        buffer.add('response_reset', {})
    buffer.close(flush=False)
    assert calls == []
