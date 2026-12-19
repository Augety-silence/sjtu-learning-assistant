"""校园邮箱只读适配，复用既有 MIME 解析、邮件结构与事务游标。"""
from __future__ import annotations

from dataclasses import replace
from collections import Counter
import json
from datetime import datetime, timezone
from urllib.parse import urlencode

from .campus_sso import CampusSSOService, CampusSSOError
from .mail_client import MailFetchResult, _parse_message
from .mail_sync import MailCheckError

PAGE_SIZE = 100
MAX_SCAN = 10000
CURSOR_KIND = "zimbra-v1"


class CampusMailbox:
    def __init__(self, sso):
        self.sso = sso

    def folders(self):
        value = self.sso.soap("GetFolderRequest", {"folder": {"l": 1}})
        result = []
        def walk(nodes):
            if isinstance(nodes, dict):
                nodes = [nodes]
            for node in nodes:
                if node.get("view") == "message":
                    result.append({"id": str(node["id"]), "name": str(node.get("name", "")),
                                   "unread": int(node.get("u", 0)), "total": int(node.get("n", 0))})
                walk(node.get("folder", []))
        walk(value.get("folder", []))
        return result

    def raw_message(self, message_id):
        if not str(message_id).isdigit():
            raise MailCheckError("校园邮件标识无效。")
        value = self.sso.soap("GetMsgRequest", {"m": {"id": str(message_id), "raw": 1, "read": 0}})
        messages = value.get("m", [])
        if not isinstance(messages, list) or len(messages) != 1:
            raise MailCheckError("校园邮件原文响应不完整。")
        content = messages[0].get("content")
        if isinstance(content, str):
            raw = content.encode()
        elif isinstance(content, dict) and isinstance(content.get("_content"), str):
            raw = content["_content"].encode()
        elif isinstance(content, dict) and isinstance(content.get("url"), str):
            raw = self.sso.mail_binary(content["url"])
        else:
            # 同源原始 MIME 入口；不调用任何 MsgActionRequest。
            raw = self.sso.mail_binary("/service/home/~/?" + urlencode(
                {"auth": "co", "id": message_id, "fmt": "raw"}))
        if not raw or len(raw) > 30*1024*1024:
            raise MailCheckError("校园邮件原文为空或超过读取上限。")
        return raw

    def fetch(self, email_address, cursor, *, initial_limit=100, on_batch=None):
        if type(initial_limit) is not int or not 1 <= initial_limit <= MAX_SCAN:
            raise MailCheckError("首次校园邮箱同步数量无效。")
        # 通过令牌确认账户，禁止把另一个账户的邮件写入当前邮箱。
        actual = self.sso.mail_account()
        if actual.casefold() != email_address.casefold():
            raise MailCheckError("当前校园登录与设置中的邮箱不一致。请在设置 → 账户与连接切换校园账户，或更新邮箱设置后重试同步。",
                                 code="mail_account_mismatch")
        previous = 0
        try:
            old = json.loads(cursor or "{}")
            if old.get("transport") == CURSOR_KIND and old.get("account", "").casefold() == actual.casefold():
                previous = max(0, int(old.get("last_id", 0)))
        except (ValueError, TypeError, AttributeError):
            pass
        selected = {}
        offset, more = 0, True
        while more:
            value = self.sso.soap("SearchRequest", {"types": "message", "query": "in:/Inbox",
                "sortBy": "dateDesc", "offset": offset, "limit": PAGE_SIZE})
            messages = value.get("m", [])
            if not isinstance(messages, list):
                raise MailCheckError("校园邮件列表响应不完整。")
            for m in messages:
                identifier = m.get("id")
                if not str(identifier).isdigit():
                    raise MailCheckError("校园邮件列表缺少有效标识，未推进同步游标。")
                uid = int(identifier)
                if uid > previous:
                    selected[uid] = m
            more = value.get("more") in {True, 1, "1", "true"}
            offset += len(messages)
            if not previous and len(selected) >= initial_limit:
                break
            if more and (not messages or offset >= MAX_SCAN):
                raise MailCheckError("校园邮箱列表尚未读完，已保留同步游标，请缩小同步范围后重试。")
        ids = list(selected)[:initial_limit] if not previous else list(selected)
        ids.sort()
        highest = previous
        batches = []
        def make_batch(records):
            encoded = json.dumps({"transport": CURSOR_KIND, "account": actual, "last_id": highest})
            return MailFetchResult(records, encoded, "ZIMBRA", highest, not previous and more)
        for uid in ids:
            raw = self.raw_message(uid)
            flags = b"" if "u" in str(selected[uid].get("f", "")) else b"\\Seen"
            record = _parse_message(email_address=actual, uid_validity="ZIMBRA", uid=uid,
                                    metadata=b"FLAGS ("+flags+b")", headers=raw)
            data = dict(record.raw_data, transport=CURSOR_KIND, mail_account=actual, zimbra_id=str(uid))
            record = replace(record, raw_data=data)
            batches.append(record)
            highest = uid
            if len(batches) >= 20 and on_batch:
                on_batch(make_batch(batches))
                batches = []
        result = make_batch(batches)
        if on_batch:
            on_batch(result)
        return result


def fetch_campus_mail(email_address, cursor, *, initial_limit=100, on_batch=None, sso=None):
    owned = sso is None
    service = sso or CampusSSOService()
    try:
        return CampusMailbox(service).fetch(email_address, cursor, initial_limit=initial_limit, on_batch=on_batch)
    except CampusSSOError as error:
        raise MailCheckError(str(error)) from None
    finally:
        if owned:
            service.close()


def match_existing_mail(engine, records):
    """切换 IMAP 到 SOAP 时按账户与 Message-ID 复用原记录及附件关联。"""
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from .models import Email
    records = list(records)
    if not records:
        return records
    account = records[0].raw_data.get("mail_account", "").casefold()
    wanted = {r.raw_data.get("message_id") for r in records if r.raw_data.get("message_id")}
    prior = {}
    incoming = Counter((r.raw_data.get("message_id"), r.subject) for r in records)
    with Session(engine) as db:
        for old in db.scalars(select(Email).where(Email.source_id.startswith(account+":INBOX:"))).yield_per(500):
            message_id = (old.raw_data or {}).get("message_id")
            if message_id in wanted:
                key = (message_id, old.subject)
                if key in prior:
                    prior[key] = None  # 重复 Message-ID 不猜测对应关系。
                else:
                    prior[key] = old.source_id
    return [replace(r, source_id=(prior.get((r.raw_data.get("message_id"), r.subject))
        if incoming[(r.raw_data.get("message_id"), r.subject)] == 1 else None) or r.source_id) for r in records]
