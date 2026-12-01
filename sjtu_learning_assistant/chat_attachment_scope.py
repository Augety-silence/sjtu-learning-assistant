"""附件以会话绑定授权，库中的其他会话附件不进入模型上下文。"""
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import AIChatMessage, AIChatMessageAttachment


def session_attachment_scope(engine, session_id, selected_ids=(), reference_ids=()):
    with Session(engine) as db:
        query = select(AIChatMessageAttachment.managed_file_id).join(
            AIChatMessage, AIChatMessage.id == AIChatMessageAttachment.message_id)
        own = set(db.scalars(query.where(AIChatMessage.session_id == session_id)))
        other = set(db.scalars(query.where(
            AIChatMessage.session_id != session_id,
            AIChatMessageAttachment.managed_file_id.in_(reference_ids),
        ))) if reference_ids else set()
    submitted = own | set(selected_ids)
    references = set(reference_ids) - (other - submitted)
    return sorted(submitted | references)
