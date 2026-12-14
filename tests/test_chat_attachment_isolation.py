"""跨会话同名附件不互相可见；空范围拒绝猜测 ID，原会话可继续读取。"""
from unittest.mock import patch
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sjtu_learning_assistant.agent_runtime.loop import AgentResult
from sjtu_learning_assistant.agent_runtime.tools import AgentToolError, ReadOnlyToolRegistry
from sjtu_learning_assistant.chat_attachment_scope import session_attachment_scope
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.models import AIChatMessage, AIChatMessageAttachment


def test_cross_session_attachment_scope_includes_only_own_submission_and_explicit_reuse(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "app.db"}')
    bootstrap_sqlite(engine)
    settings = SettingsStore(tmp_path / "settings.json")
    settings.update({"ai_key_saved": True})
    service = DashboardService(engine, archive_root=tmp_path / "archive", settings_store=settings,
        ai_key_loader=lambda: "fixture", ai_client_factory=lambda **kwargs: object())
    try:
        a, b = service.ai_chat_new(), service.ai_chat_new()
        source = tmp_path / "私有问卷.txt"
        source.write_text("只属于会话A的合成附件标记")
        attachment = service.ai_attachment_ingest(source)
        with Session(engine) as db, db.begin():
            message = AIChatMessage(session_id=a['id'], sequence=1, role='user', content='本会话附件')
            db.add(message); db.flush()
            db.add(AIChatMessageAttachment(message_id=message.id, managed_file_id=attachment['id'], position=0))
        assert session_attachment_scope(engine, a['id']) == [attachment['id']]
        assert session_attachment_scope(engine, b['id']) == []
        assert session_attachment_scope(engine, b['id'], reference_ids=[attachment['id']]) == []
        assert session_attachment_scope(engine, b['id'], selected_ids=[attachment['id']]) == [attachment['id']]
        seen = []
        def inspect(loop, messages, **kwargs):
            registry = loop.tools
            found = registry.execute('search_ai_attachments', {}, ('search_ai_attachments',)).result['items']
            seen.append([item['id'] for item in found])
            if registry.attachment_ids:
                assert '私有问卷.txt' in str(messages), 'same-session attachment summary must survive a follow-up'
                read = registry.execute('read_ai_attachment_text', {'attachment_id': attachment['id']}, ('read_ai_attachment_text',))
                assert '只属于会话A' in read.result['text']
            else:
                with pytest.raises(AgentToolError):
                    registry.execute('read_ai_attachment_text', {'attachment_id': attachment['id']}, ('read_ai_attachment_text',))
                assert '私有问卷.txt' not in str(messages) and '只属于会话A' not in str(messages)
            return AgentResult(content='合成回复', reasoning_content=None, status='completed', steps=1, tool_runs=[])
        with patch('sjtu_learning_assistant.dashboard_service.AgentLoop.run', autospec=True, side_effect=inspect):
            service.ai_chat_send(b['id'], '请读取附件')
            service.ai_chat_send(a['id'], '继续读取上次附件')
        assert seen == [[], [attachment['id']]]
        default_registry = ReadOnlyToolRegistry(engine, ai_file_service=service.ai_files)
        assert default_registry.execute('search_ai_attachments', {}, ('search_ai_attachments',)).result['items'] == []
        with pytest.raises(AgentToolError):
            default_registry.execute('read_ai_attachment_text', {'attachment_id': attachment['id']}, ('read_ai_attachment_text',))
        second = tmp_path / 'second' / '私有问卷.txt'
        second.parent.mkdir()
        second.write_text('同名但只属于会话B的内容')
        other = service.ai_attachment_ingest(second)
        with Session(engine) as db, db.begin():
            message = AIChatMessage(session_id=b['id'], sequence=3, role='user', content='会话B附件')
            db.add(message); db.flush()
            db.add(AIChatMessageAttachment(message_id=message.id, managed_file_id=other['id'], position=0))
        registry = ReadOnlyToolRegistry(engine, ai_file_service=service.ai_files,
                                       attachment_ids=session_attachment_scope(engine, b['id']))
        found = registry.execute('search_ai_attachments', {}, ('search_ai_attachments',)).result['items']
        assert [item['id'] for item in found] == [other['id']]
        with pytest.raises(AgentToolError):
            registry.execute('read_ai_attachment_text', {'attachment_id': attachment['id']}, ('read_ai_attachment_text',))
        # 会话检索可以跨多轮，不把20个的单轮上传上限错误地套在历史范围上。
        expanded = service.ai_files.search('', attachment_ids=[other['id'], *range(10000, 10024)])
        assert [item['id'] for item in expanded['items']] == [other['id']]
    finally:
        service.close(); engine.dispose()
