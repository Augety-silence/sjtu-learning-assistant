"""历史答卷丢失警告的本轮执行边界，不依赖模型再次解释警告。"""
from __future__ import annotations


CANCEL_LABELS = frozenset({'否', '取消', '关闭', '返回', '不保存'})


def has_loss_warning(page):
    return bool(isinstance(page, dict) and (
        page.get('blocking_warning') or (page.get('dialog') or {}).get('historical_answer_loss')
    ))


class CampusLossGuard:
    def __init__(self):
        self.blocked = False
        self.cancel_targets = set()

    def observe(self, name, arguments, result):
        if name not in {'campus_web_read', 'propose_campus_web_action'}:
            return
        page = result if name == 'campus_web_read' else (result.get('execution') or {}).get('page')
        if not isinstance(page, dict):
            return
        if has_loss_warning(page):
            self.blocked = True
            site, profile = arguments.get('site'), arguments.get('profile', 'default')
            self.cancel_targets = {
                (site, profile, page.get('snapshot_id'), item.get('ref'))
                for item in page.get('items', [])
                if item.get('label') in CANCEL_LABELS and 'click' in item.get('operations', ['click'])
            }
        elif self.blocked:
            self.cancel_targets.clear()

    def permits(self, name, arguments):
        if not self.blocked:
            return True
        if name in {'campus_web_read', 'campus_web_status'}:
            return True
        return name == 'propose_campus_web_action' and arguments.get('operation') == 'click' and (
            arguments.get('site'), arguments.get('profile', 'default'),
            arguments.get('snapshot_id'), arguments.get('ref')
        ) in self.cancel_targets

    def outcome(self, result=None):
        execution = (result or {}).get('execution') or {}
        page = execution.get('page') or {}
        cancelled = (result or {}).get('status') == 'applied' and (
            execution.get('cancelled_loss_warning') is True
            and page.get('status') == 'ready' and not page.get('dialog')
            and not has_loss_warning(page)
        )
        detail = '已核验警告关闭并取消保存。' if cancelled else '尚未核验警告关闭，不能声称已取消。'
        return '平台提示本次保存会丢失历史答卷数据，已停止本轮网页执行。' + detail + '保存未完成；页面中的填写不能视为已持久保存。'
