"""真实新目标只退役旧内存重试授权，确认与发送中的原提议继续保护。"""
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.campus_library_retry_intent import CampusLibraryRetryIntent
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.models import AIChatMessage, AIChatSession


@pytest.fixture
def context(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'chat.db'}")
    bootstrap_sqlite(engine)
    sid = '11111111-1111-4111-8111-111111111111'
    with Session(engine) as db, db.begin():
        db.add(AIChatSession(id=sid, title='原会话', model='auto', thinking_depth='standard', preset_id='general'))
    broker = CampusWebBroker(tmp_path, lambda: pytest.fail('不访问网页'))
    calls = []
    matcher = SimpleNamespace(now=lambda: datetime(2030, 1, 1, tzinfo=ZoneInfo('Asia/Shanghai')))
    broker.library_retry_intent = SimpleNamespace(
        engine=engine, _is_intent=CampusLibraryRetryIntent._is_intent,
        _matches=lambda text, command: CampusLibraryRetryIntent._matches(matcher, text, command),
        authorize=lambda *args: calls.append(args),
    )
    old = ('2030-01-01', '14:00', '15:00', 'LB2-M-001', 'B200-中区（M）', '3494', '36')
    broker._library_retry_authorizations[(sid, 'default')] = (old, 'a' * 32)
    def message(text):
        with Session(engine) as db, db.begin():
            sequence = int(db.scalar(select(func.max(AIChatMessage.sequence)).where(AIChatMessage.session_id == sid)) or 0) + 1
            row = AIChatMessage(session_id=sid, sequence=sequence, role='user', content=text)
            db.add(row); db.flush()
            return row.id
    yield broker, sid, message, calls
    broker.close(); engine.dispose()


def test_different_explicit_target_releases_stale_nonce(context):
    broker, sid, message, calls = context
    text = '请预约2030-01-01 07:30–08:30主图B200中区的LB2-M-001座位'
    identity = message(text)
    broker._authorize_library_retry(sid, identity, text)
    assert (sid, 'default') not in broker._library_retry_authorizations
    assert broker._library_retry_nonce(sid, 'default', dict()) is None
    assert calls == [(sid, identity, text)]
    assert not broker.rows  # 不创建提议、不改预约账、不取消已有预约。


@pytest.mark.parametrize('text', ['确认', '就这个吧', '再预约一下', '我不是登录了吗',
    '查看明天的空位', '请预约2030-01-01 14:00–15:00主图B200中区的LB2-M-001座位'])
def test_same_target_confirmation_and_read_keep_pending_nonce(context, text):
    broker, sid, message, _ = context
    broker._authorize_library_retry(sid, message(text), text)
    assert broker._library_retry_authorizations[(sid, 'default')][1] == 'a' * 32


@pytest.mark.parametrize('state', ['pending', 'applying'])
def test_pending_or_applying_proposal_is_not_released(context, state):
    broker, sid, message, _ = context
    broker.rows['original'] = dict(scope=sid, profile='default', status=state)
    text = '请预约2030-01-01 07:30–08:30主图B200中区的LB2-M-001座位'
    broker._authorize_library_retry(sid, message(text), text)
    assert (sid, 'default') in broker._library_retry_authorizations
    assert broker.rows['original']['status'] == state


def test_forged_input_cannot_retire_authorization(context):
    broker, sid, message, _ = context
    identity = message('真实原话')
    with pytest.raises(CampusWebError, match='已保存'):
        broker._authorize_library_retry(sid, identity, '请预约2030-01-01 07:30–08:30的LB2-M-001座位')
    assert (sid, 'default') in broker._library_retry_authorizations


def test_new_exact_query_then_short_selection_releases_old_target(context):
    broker, sid, message, _ = context
    query = '看下主图B200中区2030-01-01 07:30–08:30的LB2-M-001座位是否可约'
    broker._authorize_library_retry(sid, message(query), query)
    assert (sid, 'default') in broker._library_retry_authorizations
    broker._authorize_library_retry(sid, message('就这个吧'), '就这个吧')
    assert (sid, 'default') not in broker._library_retry_authorizations
