"""冻结包离线验证：MIME、附件回读和单次确认，不访问邮箱或钥匙串。"""
import base64
import json
import tempfile
import uuid
from email import policy
from email.parser import BytesParser
from pathlib import Path
from .mail_send import MailSender
from .mail_client import _message_content


def main(args):
    if len(args) != 1 or not Path(args[0]).is_absolute() or Path(args[0]).exists():
        return 2
    report = {"ok": False, "synthetic": True, "production_writes": 0, "real_mail_sent": False}
    try:
        with tempfile.TemporaryDirectory(prefix="sjtu-mail-smoke-") as directory:
            messages = []
            class LocalSMTP:
                def login(self, *args): pass
                def mail(self, *args): return 250, b"ok"
                def rcpt(self, *args): return 250, b"ok"
                def data(self, content): messages.append(content);return 250, b"ok"
                def close(self): pass
            sender = MailSender(Path(directory)/"outbox.sqlite3", smtp_factory=lambda *args, **kwargs: LocalSMTP(), password_loader=lambda *args, **kwargs: ("synthetic", True))
            originals = {"中文.pdf":b"pdf", "报告.docx":b"word", "课件.pptx":b"slides", "图片.png":b"image", "音频.mp3":b"audio", "视频.mp4":b"video"}
            ids=[sender.upload_attachment(name,base64.b64encode(data).decode())["id"] for name,data in originals.items()]
            draft=sender.prepare("fixture@sjtu.edu.cn",dict(request_id=str(uuid.uuid4()),to="recipient@example.com",cc="",bcc="hidden@example.com",subject="多模态附件",body="测试正文",attachment_ids=ids))
            first=sender.send("fixture@sjtu.edu.cn",draft["draft_id"],draft["confirmation_token"])
            sender.send("fixture@sjtu.edu.cn",draft["draft_id"],draft["confirmation_token"])
            message=BytesParser(policy=policy.default).parsebytes(messages[0])
            _,_,attachments=_message_content(message)
            if first["status"] != "submitted" or len(messages) != 1 or message.get("Bcc") is not None or {a.filename:a.payload for a in attachments} != originals:
                raise RuntimeError("邮件格式或确认校验失败")
            report.update(ok=True, attachment_formats=len(attachments), confirmation=True, deduplicated=True, bcc_hidden=True)
    except Exception as exc:
        report["error_type"] = type(exc).__name__
    Path(args[0]).write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report["ok"] else 1
