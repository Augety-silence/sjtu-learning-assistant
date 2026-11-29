"""手动发信：冻结待确认草稿，持久化去重，DATA 后不盲目重试。"""
from __future__ import annotations

import json
import re
import secrets
import smtplib
import sqlite3
import time
import uuid
import os
import base64
import hashlib
import mimetypes
import stat
from contextlib import contextmanager
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Callable

from .mail_sync import create_mail_tls_context, get_password


class MailSendError(ValueError):
    pass


MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
MAX_ATTACHMENTS = 20


def _addresses(value: object, label: str, *, required: bool = False) -> list[str]:
    if not isinstance(value, str) or len(value) > 6000 or any(c in value for c in "\r\n\x00"):
        raise MailSendError(f"{label}格式不正确。")
    items = list(dict.fromkeys(x.strip() for x in re.split(r"[,;，；]", value) if x.strip()))
    if required and not items:
        raise MailSendError("请填写收件人。")
    if len(items) > 50 or any(not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", x) for x in items):
        raise MailSendError(f"{label}请使用完整邮箱地址，多个地址用逗号分隔（最多50个）。")
    return items


class MailSender:
    def __init__(self, path: Path, *, smtp_factory: Callable = smtplib.SMTP_SSL,
                 password_loader: Callable = get_password, clock: Callable = time.time):
        self.path, self.smtp_factory, self.password_loader, self.clock = path, smtp_factory, password_loader, clock

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, token TEXT NOT NULL, account TEXT NOT NULL, draft TEXT NOT NULL, created REAL NOT NULL, state TEXT NOT NULL, message_id TEXT NOT NULL, error TEXT NOT NULL DEFAULT '')")
        db.execute("CREATE TABLE IF NOT EXISTS attachments (id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL, mime TEXT NOT NULL, sha256 TEXT NOT NULL, created REAL NOT NULL)")
        if os.name != "nt":
            self.path.chmod(0o600)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _attachment_dir(self):
        directory = self.path.parent / "mail-attachments"
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        return directory

    def _store_attachment(self, name: str, data: bytes) -> dict:
        if type(name) is not str or not name or len(name) > 255 or any(c in name for c in "/\\\r\n\x00"):
            raise MailSendError("附件文件名无效。")
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise MailSendError("单个附件不能超过20MB。")
        token = uuid.uuid4().hex
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if mime.startswith("message/"): mime = "application/octet-stream"
        mime = {".ofd": "application/ofd", ".ics": "text/calendar"}.get(Path(name).suffix.lower(), mime)
        path = self._attachment_dir() / (token + ".bin")
        try:
            with path.open("xb") as stream:
                stream.write(data)
            if os.name != "nt": path.chmod(0o600)
            digest = hashlib.sha256(data).hexdigest()
            with self._db() as db:
                db.execute("INSERT INTO attachments VALUES(?,?,?,?,?,?)", (token, name, len(data), mime, digest, self.clock()))
            return {"id": token, "name": name, "size": len(data), "mime": mime, "sha256": digest}
        except Exception:
            path.unlink(missing_ok=True)
            raise

    def ingest_attachment(self, raw_path: str) -> dict:
        path = Path(raw_path)
        descriptor = None
        try:
            if path.is_symlink() or not path.is_absolute():
                raise MailSendError("请选择本地普通文件。")
            descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise MailSendError("请选择普通文件，文件夹不能作为附件。")
            if metadata.st_size > MAX_ATTACHMENT_BYTES:
                raise MailSendError("单个附件不能超过20MB。")
            with os.fdopen(descriptor, "rb") as stream:
                descriptor = None
                data = stream.read(MAX_ATTACHMENT_BYTES + 1)
            return self._store_attachment(path.name, data)
        except OSError:
            raise MailSendError("附件读取失败，请重新选择文件。") from None
        finally:
            if descriptor is not None: os.close(descriptor)

    def upload_attachment(self, name: object, encoded: object) -> dict:
        if type(encoded) is not str or len(encoded) > (MAX_ATTACHMENT_BYTES + 2) // 3 * 4:
            raise MailSendError("附件超过20MB或数据不完整。")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            raise MailSendError("附件编码不正确。") from None
        return self._store_attachment(name, data)

    def _attachment_record(self, token: object) -> dict:
        if type(token) is not str or not re.fullmatch(r"[0-9a-f]{32}", token):
            raise MailSendError("附件标识无效。")
        with self._db() as db:
            row = db.execute("SELECT * FROM attachments WHERE id=?", (token,)).fetchone()
        if row is None: raise MailSendError("附件已移除，请重新选择。")
        return dict(row)

    def _attachment_data(self, record: dict) -> bytes:
        path = self._attachment_dir() / (record["id"] + ".bin")
        if path.is_symlink() or not path.is_file():
            raise MailSendError("附件副本缺失，请重新选择文件。")
        with path.open("rb") as stream:
            data = stream.read(MAX_ATTACHMENT_BYTES + 1)
        if len(data) != record["size"] or hashlib.sha256(data).hexdigest() != record["sha256"]:
            raise MailSendError("附件副本发生变化，请返回修改并重新选择。")
        return data

    def remove_attachment(self, token: object) -> dict:
        record = self._attachment_record(token)
        with self._db() as db:
            db.execute("DELETE FROM attachments WHERE id=?", (token,))
        (self._attachment_dir() / (record["id"] + ".bin")).unlink(missing_ok=True)
        return {"removed": True}

    def prepare(self, account: str, payload: dict) -> dict:
        sender = _addresses(account, "发件人", required=True)[0]
        if not sender.lower().endswith("@sjtu.edu.cn"):
            raise MailSendError("请在设置中配置交大邮箱（@sjtu.edu.cn）。")
        try:
            request_id = str(uuid.UUID(payload.get("request_id", "")))
        except (ValueError, TypeError, AttributeError):
            raise MailSendError("草稿标识不正确。") from None
        draft = {key: _addresses(payload.get(key, ""), label, required=key == "to") for key, label in (("to", "收件人"), ("cc", "抄送"), ("bcc", "密送"))}
        subject, body = payload.get("subject"), payload.get("body")
        if type(subject) is not str or not subject.strip() or len(subject) > 200 or any(c in subject for c in "\r\n\x00"):
            raise MailSendError("请填写主题（最多200字，不能换行）。")
        if type(body) is not str or len(body.encode("utf-8")) > 200_000 or "\x00" in body:
            raise MailSendError("请填写正文（最多200KB）。")
        draft.update(subject=subject.strip(), body=body)
        attachment_ids = payload.get("attachment_ids", [])
        if type(attachment_ids) is not list or len(attachment_ids) > MAX_ATTACHMENTS:
            raise MailSendError("最多添加20个附件。")
        if any(type(token) is not str for token in attachment_ids):
            raise MailSendError("附件标识无效。")
        attachments = [self._attachment_record(token) for token in dict.fromkeys(attachment_ids)]
        if not body.strip() and not attachments:
            raise MailSendError("请填写正文或添加附件。")
        if sum(record["size"] for record in attachments) > MAX_ATTACHMENT_BYTES:
            raise MailSendError("附件总大小不能超过20MB，请移除部分文件。")
        for record in attachments: self._attachment_data(record)
        draft["attachments"] = [{k:r[k] for k in ("id", "name", "size", "mime", "sha256")} for r in attachments]
        serialized = json.dumps(draft, ensure_ascii=False, sort_keys=True)
        with self._db() as db:
            db.execute("INSERT OR IGNORE INTO outbox(id,token,account,draft,created,state,message_id) VALUES(?,?,?,?,?,'draft',?)",
                       (request_id, secrets.token_urlsafe(32), sender, serialized, self.clock(), make_msgid(domain="sjtu.edu.cn")))
            row = db.execute("SELECT * FROM outbox WHERE id=?", (request_id,)).fetchone()
            if row["account"] != sender or row["draft"] != serialized:
                raise MailSendError("草稿已修改，请重新确认。")
            if row["state"] != "draft" or self.clock() - row["created"] > 1800:
                raise MailSendError("该确认已使用或过期，请重新确认草稿。")
            return {"draft_id": row["id"], "confirmation_token": row["token"], "from": sender, **draft}

    def status(self, draft_id: str, token: str) -> dict:
        with self._db() as db:
            row = db.execute("SELECT * FROM outbox WHERE id=? AND token=?", (draft_id, token)).fetchone()
            if row is None:
                raise MailSendError("发信确认无效。")
            return {"draft_id": row["id"], "status": row["state"], "message": row["error"], "message_id": row["message_id"]}

    def send(self, account: str, draft_id: str, token: str) -> dict:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM outbox WHERE id=? AND token=?", (draft_id, token)).fetchone()
            if row is None or row["account"] != account:
                raise MailSendError("发信确认无效或邮箱已切换，请重新确认。")
            if row["state"] != "draft":
                return self.status(draft_id, token)
            if self.clock() - row["created"] > 1800:
                raise MailSendError("确认已过期，请返回修改后重新确认。")
            db.execute("UPDATE outbox SET state='sending' WHERE id=?", (draft_id,))
        state, message, entered_data = "failed", "邮件未发送，请检查连接后重新确认。", False
        smtp = None
        try:
            draft = json.loads(row["draft"])
            mail = EmailMessage(policy=SMTP)
            mail["From"], mail["To"], mail["Subject"] = account, ", ".join(draft["to"]), draft["subject"]
            if draft["cc"]:
                mail["Cc"] = ", ".join(draft["cc"])
            mail["Date"], mail["Message-ID"] = formatdate(localtime=False), row["message_id"]
            mail.set_content(draft["body"])
            for attachment in draft.get("attachments", []):
                data = self._attachment_data(attachment)
                maintype, subtype = attachment["mime"].split("/", 1)
                # 显式base64使.eml/.ics/文本和二进制附件保持字节一致。
                mail.add_attachment(data, maintype=maintype, subtype=subtype, filename=attachment["name"], cte="base64")
            password, _ = self.password_loader(account, True, interactive=False)
            smtp = self.smtp_factory("mail.sjtu.edu.cn", 465, timeout=30, context=create_mail_tls_context())
            smtp.login(account, password)
            code, _ = smtp.mail(account)
            if code != 250:
                raise MailSendError("发件服务器拒绝发件人，邮件未发送。")
            for recipient in dict.fromkeys(draft["to"] + draft["cc"] + draft["bcc"]):
                code, _ = smtp.rcpt(recipient)
                if code not in (250, 251):
                    raise MailSendError("部分收件地址被服务器拒绝，整封邮件未发送，请核对地址。")
            entered_data = True
            code, _ = smtp.data(mail.as_bytes())
            entered_data = False
            if code != 250:
                raise MailSendError("发件服务器拒绝邮件正文，邮件未发送。")
            state, message = "submitted", "邮件已提交发件服务器。"
        except smtplib.SMTPDataError:
            state, message = "failed", "发件服务器拒绝邮件正文，邮件未发送。"
        except smtplib.SMTPAuthenticationError:
            message = "邮箱认证失败，请在设置中检查邮箱账号与密码。"
        except Exception as exc:
            if entered_data:
                state, message = "unknown", "发送状态未确认，请先核对邮箱已发送记录；系统不会自动重发。"
            elif isinstance(exc, MailSendError):
                message = str(exc)
            elif "password" in type(exc).__name__.lower() or type(exc).__name__ == "MailCheckError":
                message = "无法读取邮箱凭据，请在设置中保存或重新授权。"
        finally:
            if smtp is not None:
                try:
                    smtp.close()
                except Exception:
                    pass
        with self._db() as db:
            db.execute("UPDATE outbox SET state=?,error=? WHERE id=?", (state, message, draft_id))
        return self.status(draft_id, token)
