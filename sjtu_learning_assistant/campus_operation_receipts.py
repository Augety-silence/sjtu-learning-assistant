"""把服务器核验结果保存为应用回执，不改写模型对话或任务终态。"""
from datetime import date, datetime, timezone
import re
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from .ai_tasks import AITaskLedger, _retry_write
from .models import AIChatSession, AITask, AITaskEvent
from .campus_survey_text import plain_text

KIND = 'campus_action_receipt'
ACTIONS = {'survey_read', 'survey_save', 'survey_publish', 'library_query', 'library_reserve', 'library_cancel'}


def library_receipt(action, result, identity):
    """只保存结构化接口的已核验事实，不将提议 applied 当业务成功。"""
    if result.get('source') != 'library_platform_api' or type(identity) is not str or not 1 <= len(identity) <= 120:
        return None
    if action == 'library_query' and result.get('complete_verified') is not True:
        return None
    awaiting = (result.get('business_status') == 'awaiting_review'
                and result.get('submitted') is True)
    if action == 'library_reserve' and result.get('reserved') is not True and not awaiting:
        return None
    if action == 'library_cancel' and result.get('cancelled') is not True:
        return None
    status = result.get('status')
    existing = result.get('existing_booking') is True
    if existing and (action != 'library_reserve' or status != 'verified'
                     or result.get('verified') is not True or result.get('reserved') is not True
                     or result.get('auth_verified') is not True or result.get('complete_verified') is not True
                     or result.get('submitted') is not False
                     or result.get('business_status') not in {'approved', 'active', 'scheduled'}):
        return None
    if status not in {'ready', 'ok', 'absent', 'reserved', 'booked', 'awaiting_review', 'cancelled', 'verified'}:
        return None
    value = dict(id=identity, action=action, title='图书馆座位预约', status=status,
                 verified=True, source='campus_native', result_source='library_platform_api')
    if existing:
        value.update(existing_booking=True, auth_verified=True, complete_verified=True,
                     reserved=True, submitted=False)
    if action == 'library_cancel' and result.get('ended') is True:
        if result.get('cancellation_mode') != 'end_early':
            return None
        value.update(ended=True, cancellation_mode='end_early')
    elif action == 'library_cancel' and result.get('cancellation_mode') == 'end_early':
        return None
    business_status = result.get('business_status')
    if business_status in {'approved', 'active', 'scheduled', 'awaiting_review', 'ended'}:
        value['business_status'] = business_status
    for key in ('booking_id', 'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id'):
        item = result.get(key)
        if item is None or item == '':
            continue
        if type(item) is not str or len(item) > 100:
            return None
        if key == 'booking_id' and not re.fullmatch(r'[1-9][0-9]{0,15}', item):
            return None
        if key in {'seat_id', 'area_id'} and not re.fullmatch(r'[1-9][0-9]{0,19}', item):
            return None
        if key == 'date':
            try:
                if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', item):
                    return None
                date.fromisoformat(item)
            except ValueError:
                return None
        if key in {'start_time', 'end_time'} and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', item):
            return None
        if key == 'seat' and (plain_text(item) != item or any(ord(char) < 32 for char in item)):
            return None
        value[key] = item
    if action != 'library_query' and not all(value.get(key) for key in ('booking_id', 'date', 'start_time', 'end_time', 'seat')):
        return None
    if existing and not all(value.get(key) for key in ('seat_id', 'area_id')):
        return None
    if value.get('start_time') and value.get('end_time') and value['start_time'] >= value['end_time']:
        return None
    if action == 'library_query':
        value.update(complete_verified=True, absence_verified=result.get('absence_verified') is True,
                     count=len(result.get('items', [])) if type(result.get('items')) is list else 0)
    return value


def public_receipt(action, result, identity):
    if action not in ACTIONS or type(result) is not dict or result.get('verified') is not True:
        return None
    if action.startswith('library_'):
        return library_receipt(action, result, identity)
    qid = result.get('questionnaire_id'); revision = result.get('revision')
    questions = result.get('questions'); url = result.get('fill_url')
    if (type(qid) is not int or qid <= 0 or type(identity) is not str or not 1 <= len(identity) <= 120
            or type(revision) is not str or not re.fullmatch('[a-f0-9]{24}', revision)
            or type(questions) is not list or not 1 <= len(questions) <= 80
            or type(url) is not str or not re.fullmatch(r'https://wj[.]sjtu[.]edu[.]cn/q/[A-Za-z0-9_-]+', url)
            or action != 'survey_read' and result.get('saved') is not True):
        return None
    if action == 'survey_publish' and result.get('published') is not True:
        return None
    title = result.get('title')
    if type(title) is not str or not plain_text(title) or len(title) > 200:
        return None
    if type(result.get('published')) is not bool or type(result.get('answer_count')) is not int:
        return None
    count = sum(len(q.get('fields', q.get('rows', [None]))) for q in questions if type(q) is dict)
    return dict(id=identity, action=action, title=plain_text(title), questionnaire_id=qid,
                revision=revision, question_count=len(questions), answer_field_count=count,
                published=result['published'], answer_count=result['answer_count'], fill_url=url,
                source='campus_native')


def record_receipt(engine, scope, action, result, identity):
    receipt = public_receipt(action, result, identity)
    if receipt is None:
        return False
    def write():
        with Session(engine) as session, session.begin():
            matched = session.execute(update(AIChatSession).where(AIChatSession.id == scope)
                                      .values(updated_at=AIChatSession.updated_at)).rowcount
            if not matched:
                return False
            binding = session.scalar(select(AITaskEvent.task_id)
                .join(AITask, AITask.id == AITaskEvent.task_id)
                .where(AITaskEvent.kind == 'chat_binding',
                       AITaskEvent.payload['session_id'].as_string() == scope)
                .order_by(AITask.created_at.desc(), AITaskEvent.id.desc()).limit(1))
            if binding is None:
                return False
            previous = session.scalar(select(AITaskEvent.id).where(
                AITaskEvent.kind == KIND, AITaskEvent.payload['session_id'].as_string() == scope,
                AITaskEvent.payload['receipt']['id'].as_string() == identity))
            if previous is None:
                AITaskLedger._event(session, binding, KIND, dict(session_id=scope, receipt=receipt))
                session.get(AIChatSession, scope).updated_at = datetime.now(timezone.utc)
            return True
    return bool(_retry_write(write))


def read_receipts(session, scope):
    rows = session.scalars(select(AITaskEvent).where(AITaskEvent.kind == KIND,
        AITaskEvent.payload['session_id'].as_string() == scope)
        .order_by(AITaskEvent.id.desc()).limit(20)).all()
    receipts = []
    for row in reversed(rows):
        receipt = row.payload.get('receipt')
        if type(receipt) is dict and receipt.get('source') == 'campus_native':
            receipts.append(dict(receipt, created_at=row.created_at.isoformat() + 'Z'
                if row.created_at and row.created_at.tzinfo is None else row.created_at.isoformat()
                if row.created_at else None))
    return receipts
