"""会话徽标只描述真实执行状态；没有记录时不推断完成。"""
from sqlalchemy import func, select
from sjtu_learning_assistant.models import AIChatMessage, AIAgentTrace, AITask, AITaskEvent


def active_session_task(session, session_id):
    """恢复以数据库绑定为准，页面缓存丢失也不重新创建正在执行的任务。"""
    binding = session.execute(
        select(AITask, AITaskEvent.payload)
        .join(AITaskEvent, AITask.id == AITaskEvent.task_id)
        .where(AITaskEvent.kind == 'chat_binding',
               AITaskEvent.payload['session_id'].as_string() == session_id,
               AITask.status.in_(('queued', 'running')))
        .order_by(AITask.created_at.desc()).limit(1)
    ).first()
    if binding is None:
        return None
    task, payload = binding
    return {'id': task.id, 'status': task.status,
            'user_message_id': str(payload.get('user_message_id', '')),
            'cancel_requested': bool(task.cancel_requested)}

def trace_state(status: str | None, runs: list | None) -> str:
    if not status: return 'unknown'
    if status == 'failed': return 'failed'
    if status not in {'completed','complete','ok'}: return 'incomplete'
    # 徽标描述整轮执行是否终止；检索拒绝/内容缺失在轨迹中保留，
    # 不能把已完成且已处理这些反馈的会话永久标成未完成。
    for run in runs or []:
        if not isinstance(run, dict):
            continue
        summary = run.get('result_summary') or {}
        if isinstance(summary, dict) and (
            summary.get('approval') == 'pending_user'
            or summary.get('status') in {
                'pending', 'pending_confirmation', 'pending_user_approval', 'proposed'
            }
        ):
            return 'incomplete'
    return 'completed'

def session_task_states(session, ids: list[str]) -> dict[str,str]:
    if not ids: return {}
    latest = select(AIChatMessage.session_id, AIChatMessage.trace_id,
        func.row_number().over(partition_by=AIChatMessage.session_id, order_by=AIChatMessage.sequence.desc()).label('rank')
    ).where(AIChatMessage.session_id.in_(ids)).subquery()
    rows = session.execute(select(latest.c.session_id, AIAgentTrace.status, AIAgentTrace.tool_runs)
        .outerjoin(AIAgentTrace, latest.c.trace_id == AIAgentTrace.id).where(latest.c.rank == 1)).all()
    states = {sid: trace_state(status,runs) for sid,status,runs in rows}
    # 活动任务的真实绑定覆盖已完成的上一轮；不读取对话正文。
    bindings = session.execute(select(AITask.status,AITaskEvent.payload)
        .join(AITaskEvent,AITask.id == AITaskEvent.task_id)
        .where(AITaskEvent.kind == 'chat_binding', AITaskEvent.payload['session_id'].as_string().in_(ids))
        .order_by(AITask.created_at.desc())).all()
    visited = set()
    for status,payload in bindings:
        sid = payload.get('session_id')
        if sid in visited: continue
        visited.add(sid)
        if status in {'queued','running'}: states[sid] = 'running'
        elif states.get(sid, 'unknown') == 'unknown' and status in {'cancelled','failed'}:
            states[sid] = 'failed' if status == 'failed' else 'incomplete'
    return states
