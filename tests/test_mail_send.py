import hashlib
import base64
import json
import tempfile
import threading
import unittest
import uuid
from email import policy
from email.parser import BytesParser
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from desktop_app import DesktopBridge
from sjtu_learning_assistant.mail_send import MailSender, MailSendError
from sjtu_learning_assistant.transcript_service import TranscriptService


class FakeSMTP:
    def __init__(self, *args, **kwargs):
        self.endpoint = args
        self.recipients = []
        self.messages = []
        self.reject = False
        self.disconnect = False
        self.entered = None
        self.release = None
    def login(self, account, password):
        self.account = account
    def mail(self, account): return 250, b"ok"
    def rcpt(self, address):
        self.recipients.append(address)
        return (550 if self.reject else 250), b"status"
    def data(self, message):
        self.messages.append(message)
        if self.entered:
            self.entered.set()
            self.release.wait(5)
        if self.disconnect: raise ConnectionError("private server error must not escape")
        return 250, b"ok"
    def close(self): pass


class MailSendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.smtp = FakeSMTP()
        self.sender = MailSender(Path(self.tmp.name)/"outbox.sqlite3", smtp_factory=lambda *a, **kw: self.smtp,
                                 password_loader=lambda *a, **kw: ("fake-secret", True))
        self.account = "fixture@sjtu.edu.cn"
        self.draft = dict(request_id=str(uuid.uuid4()), to="recipient@example.com", cc="copy@example.com",
                          bcc="hidden@example.com", subject="中文主题", body="第一段\n第二段")
    def tearDown(self): self.tmp.cleanup()
    def prepare(self): return self.sender.prepare(self.account, self.draft)
    def send(self, draft): return self.sender.send(self.account, draft["draft_id"], draft["confirmation_token"])

    def test_prepare_never_sends_and_final_mime_hides_bcc(self):
        draft = self.prepare()
        self.assertEqual(self.smtp.messages, [])
        self.assertEqual(self.send(draft)["status"], "submitted")
        message = BytesParser(policy=policy.default).parsebytes(self.smtp.messages[0])
        self.assertEqual(message["Subject"], self.draft["subject"])
        self.assertIsNone(message["Bcc"])
        self.assertIn("hidden@example.com", self.smtp.recipients)
        self.assertIn("第一段", message.get_content())
        self.send(draft)
        self.assertEqual(len(self.smtp.messages), 1)

    def test_prepare_id_is_immutable_token_and_account_are_checked(self):
        draft = self.prepare()
        self.assertEqual(draft, self.prepare())
        with self.assertRaises(MailSendError): self.sender.prepare(self.account, {**self.draft, "body":"changed"})
        with self.assertRaises(MailSendError): self.sender.send(self.account, draft["draft_id"], "wrong")
        with self.assertRaises(MailSendError): self.sender.send("other@sjtu.edu.cn", draft["draft_id"], draft["confirmation_token"])

    def test_concurrent_clicks_submit_once(self):
        self.smtp.entered, self.smtp.release = threading.Event(), threading.Event()
        draft = self.prepare()
        thread = threading.Thread(target=lambda: self.send(draft))
        thread.start()
        self.assertTrue(self.smtp.entered.wait(5))
        self.assertEqual(self.send(draft)["status"], "sending")
        self.smtp.release.set();thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(self.smtp.messages),1)

    def test_data_connection_loss_is_unknown_and_not_retried_after_restart(self):
        self.smtp.disconnect = True
        draft = self.prepare()
        result = self.send(draft)
        self.assertEqual(result["status"], "unknown")
        self.assertNotIn("private", result["message"])
        restarted = MailSender(self.sender.path, smtp_factory=lambda *a, **kw: self.smtp)
        self.assertEqual(restarted.send(self.account, draft["draft_id"], draft["confirmation_token"])["status"], "unknown")
        self.assertEqual(len(self.smtp.messages),1)

    def test_recipient_rejection_sends_nothing_and_preserves_draft(self):
        self.smtp.reject = True
        draft = self.prepare()
        self.assertEqual(self.send(draft)["status"], "failed")
        self.assertEqual(self.smtp.messages, [])
        self.assertEqual(draft["body"], self.draft["body"])

    def test_header_injection_and_invalid_addresses_are_rejected(self):
        for key,value in (("subject","ok\r\nBcc: evil@example.com"),("to","x@example.com\n"),("bcc","not-an-email"),("body","")):
            with self.subTest(key=key), self.assertRaises(MailSendError):
                self.sender.prepare(self.account,{**self.draft,key:value})

    def test_expired_confirmation_does_not_send(self):
        draft = self.prepare()
        self.sender.clock = lambda: 10**12
        with self.assertRaises(MailSendError): self.send(draft)
        self.assertEqual(self.smtp.messages, [])

    def test_bridge_exposes_only_manual_confirmation_contract(self):
        service = SimpleNamespace(mail_sender=self.sender, _effective_settings=lambda: SimpleNamespace(mail_account=self.account))
        bridge = DesktopBridge(service)
        draft = bridge.invoke("mail_prepare", self.draft)
        self.assertTrue(draft["ok"], draft)
        self.assertFalse(bridge.invoke("mail_send", {"draft_id":draft["data"]["draft_id"], "body":"replacement"})["ok"])
        envelope = {k:draft["data"][k] for k in ("draft_id","confirmation_token")}
        self.assertTrue(bridge.invoke("mail_send",envelope)["ok"])
        self.assertEqual(bridge.invoke("mail_send_status",envelope)["data"]["status"],"submitted")

    def test_multimodal_attachments_roundtrip_through_existing_mail_parser(self):
        from sjtu_learning_assistant.mail_client import _message_content
        originals = {"中文讲义.pdf": b"%PDF-fixture", "报告.docx": b"PK-docx-fixture", "课件.pptx": b"PK-pptx-fixture", "图片.png": b"PNG-fixture", "音频.mp3": b"ID3-fixture", "视频.mp4": b"mp4-fixture", "票据.ofd": b"ofd-fixture", "原邮件.eml": b"Subject: test\r\n\r\nbody"}
        tokens=[]
        for name,data in originals.items():
            tokens.append(self.sender.upload_attachment(name,base64.b64encode(data).decode())["id"])
        draft=self.sender.prepare(self.account,{**self.draft,"attachment_ids":tokens})
        self.assertEqual(len(draft["attachments"]),len(originals))
        self.send(draft)
        parsed=BytesParser(policy=policy.default).parsebytes(self.smtp.messages[0])
        self.assertEqual(parsed.get_content_type(),"multipart/mixed")
        _,_,attachments=_message_content(parsed)
        self.assertEqual({item.filename:item.payload for item in attachments},originals)

    def test_original_change_does_not_change_confirmation_snapshot(self):
        source=Path(self.tmp.name)/"课件.pptx";source.write_bytes(b"original")
        item=self.sender.ingest_attachment(str(source))
        draft=self.sender.prepare(self.account,{**self.draft,"attachment_ids":[item["id"]],"body":""})
        source.write_bytes(b"changed after picking")
        self.assertEqual(self.send(draft)["status"],"submitted")
        mail=BytesParser(policy=policy.default).parsebytes(self.smtp.messages[0])
        self.assertEqual(next(mail.iter_attachments()).get_payload(decode=True),b"original")

    def test_attachment_tampering_and_removal_block_send(self):
        item=self.sender.upload_attachment("notes.pdf",base64.b64encode(b"original").decode())
        draft=self.sender.prepare(self.account,{**self.draft,"attachment_ids":[item["id"]]})
        (self.sender._attachment_dir()/(item["id"]+".bin")).write_bytes(b"changed")
        self.assertEqual(self.send(draft)["status"],"failed")
        self.assertEqual(self.smtp.messages,[])
        self.sender.remove_attachment(item["id"])
        with self.assertRaises(MailSendError): self.sender.prepare(self.account,{**self.draft,"request_id":str(uuid.uuid4()),"attachment_ids":[item["id"]]})

    def test_attachment_paths_limits_and_encoding(self):
        for name,data in (("../evil.pdf","YQ=="),("ok.pdf","bad@base64")):
            with self.assertRaises(MailSendError): self.sender.upload_attachment(name,data)
        with self.assertRaises(MailSendError): self.sender.prepare(self.account,{**self.draft,"attachment_ids":["fake"]*21})
        source=Path(self.tmp.name)/"original";source.write_bytes(b"data")
        linked=Path(self.tmp.name)/"link";linked.symlink_to(source)
        with self.assertRaises(MailSendError): self.sender.ingest_attachment(str(linked))


class LearningDocumentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.service = TranscriptService(root=Path(self.tmp.name)/"transcripts", memory_root=Path(self.tmp.name)/"memory", autostart_worker=False)
        self.source = "sjtu-video:12:99"
        self.directory = self.service._video_dir(self.source)
        self.directory.mkdir(parents=True,exist_ok=True)
        self.text = "# 已有课堂讲义\n\n这是优化内容。"
        self.manifest = {"source":{"source_id":self.source},"artifacts":{"lesson":{"path":"lesson.md","sha256":hashlib.sha256(self.text.encode()).hexdigest()}}}
        self.write()
    def write(self):
        (self.directory/"lesson.md").write_text(self.text, encoding="utf-8", newline="\n")
        (self.directory/"manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8", newline="\n")
    def tearDown(self): self.tmp.cleanup()
    def test_reads_existing_markdown_even_without_segments(self):
        result = self.service.learning_document(self.source)
        self.assertEqual(result["status"],"ready")
        self.assertEqual(result["content"],self.text)
    def test_other_source_corruption_and_symlink_rejected(self):
        self.manifest["source"]["source_id"] = "other";self.write()
        self.assertEqual(self.service.learning_document(self.source)["status"],"error")
        self.manifest["source"]["source_id"] = self.source
        self.text += "broken";self.write()
        self.assertEqual(self.service.learning_document(self.source)["status"],"error")
        (self.directory/"lesson.md").unlink()
        (self.directory/"lesson.md").symlink_to(self.directory/"manifest.json")
        self.assertEqual(self.service.learning_document(self.source)["status"],"error")
    def test_explicit_manual_edit_can_be_read_without_rewriting(self):
        self.manifest["lesson_notes"]={"status":"user_modified"};self.text+="人工补充";self.write()
        self.assertTrue(self.service.learning_document(self.source)["user_modified"])
