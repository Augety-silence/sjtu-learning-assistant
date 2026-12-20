"""系统配置提议：模型只能准备，界面确认才能写入。"""
from __future__ import annotations

import hashlib
import json
import threading
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from .local_settings import _validate_mapping as validate_settings_payload
from .sensitive_config import REF, SensitiveConfigError

TARGETS = {
    "ai": ("AI 模型", ("ai_base_url", "ai_model")),
    "asr": ("语音识别", ("asr_provider", "asr_endpoint", "asr_model")),
    "canvas": ("Canvas", ("canvas_skipped_course_ids",)),
    "mail": ("交大邮箱", ("mail_account",)),
    "cloud": ("交大云盘", ()),
    "appearance": ("外观与对话", ("theme_mode", "ai_chat_font_size", "ai_reply_language", "ai_chat_send_shortcut", "ai_attachment_context_budget", "ai_auto_open_activity", "ai_code_line_numbers", "mail_block_external_resources")),
    "sync": ("自动下载与归档", ("auto_download_current_term", "organize_by_category")),
    "browser": ("浏览器访问权限", ("campus_web_access_mode",)),
}
CREDENTIAL_TARGETS = frozenset({"ai", "asr", "canvas", "mail", "cloud"})
FIELD_SCHEMAS = {
    "asr_provider": {"type": "string", "enum": ["sjtu", "siliconflow"]},
    "theme_mode": {"type": "string", "enum": ["light", "dark", "system", "aime"]},
    "ai_chat_font_size": {"type": "string", "enum": ["small", "standard", "large"]},
    "ai_reply_language": {"type": "string", "enum": ["auto", "zh", "en"]},
    "ai_chat_send_shortcut": {"type": "string", "enum": ["enter", "cmd_enter"]},
    "ai_attachment_context_budget": {"type": "string", "enum": ["economy", "balanced", "deep"]},
    "campus_web_access_mode": {"type": "string", "enum": ["full", "confirm"]},
    "canvas_skipped_course_ids": {"type": "array", "items": {"type": "string", "pattern": "^[0-9]{1,20}$"}, "maxItems": 200},
    **{key: {"type": "boolean"} for key in ("ai_auto_open_activity", "ai_code_line_numbers", "mail_block_external_resources", "auto_download_current_term", "organize_by_category")},
}


def tool_schemas():
    return {
        "get_system_config": ("读取当前生效的系统设置及可修改字段；语音输入与课堂录播跟随 active_service；保留的自定义端点不代表当前生效来源。不返回任何密钥。", {"type":"object", "properties":{}, "additionalProperties":False}),
        "propose_system_config": ("准备系统配置修改，用户确认后才保存。支持AI与语音来源、主题/字号/语言/快捷键、附件上下文、自动下载/归档、Canvas跳过课程、网页full/confirm权限。credential_ref只用于账户连接，必须原样引用本轮用户消息中的[masked_config_...]，禁止明文凭据。先读取get_system_config的editable_fields。不自动开启录播付费上传。", {"type":"object", "properties":{"target":{"type":"string", "enum":list(TARGETS)}, "changes":{"type":"object", "properties":{key:FIELD_SCHEMAS.get(key, {"type": "string"}) for _, keys in TARGETS.values() for key in keys}, "additionalProperties":False}, "credential_ref":{"type":"string", "pattern":r"^\[masked_config_[a-f0-9]{32}\]$"}}, "required":["target","changes"], "additionalProperties":False}),
    }


class SystemConfigChanges:
    def __init__(self, root, vault, read_settings, apply, read_revision=None):
        self.root = Path(root)
        self.vault, self.read_settings, self.apply_callback = vault, read_settings, apply
        self.lock = threading.RLock()
        self.read_revision = read_revision or (lambda target:0)

    def guide(self):
        values = self._values()
        items = []
        for target, (title, keys) in TARGETS.items():
            item = dict(target=target, title=title, values={key: values[key] for key in keys},
                        editable_fields=list(keys), credential_supported=target in CREDENTIAL_TARGETS)
            if target == "asr":
                custom = dict(endpoint=values["asr_endpoint"], model=values["asr_model"],
                              provider_name="硅基流动" if urlsplit(values["asr_endpoint"]).hostname == "api.siliconflow.cn" else "自定义 API")
                school = values["asr_provider"] == "sjtu"
                item["active_service"] = dict(
                    provider=values["asr_provider"], provider_name="交大转录" if school else custom["provider_name"],
                    endpoint="https://translate.sjtu.edu.cn/ai/file/audioVideo/upload" if school else custom["endpoint"],
                    model="由交大转录服务管理" if school else custom["model"],
                    uses_api_key=not school, usage="AI 对话语音输入与手动音频转写")
                item["classroom_recording_service"] = dict(item["active_service"], usage="课堂录播批量转写，跟随已保存语音来源；持久断点自动接续")
                if school:
                    # 自定义字段仍保存供切回使用，不冒充当前生效端点。
                    item["values"] = {"asr_provider": "sjtu"}
                item["instruction"] = "语音输入和课堂录播均使用 active_service；交大来源复用保存的校内登录态，无需独立 Key。自定义端点仅保留供切回。课堂录播须在软件内启用一次，重启自动接续，手动暂停保留。"
            items.append(item)
        return {"items": items, "requires_confirmation": True}

    def _values(self):
        # 设置包含元组形式的课程列表；与JSON提议统一，防止保存时误报冲突。
        return json.loads(json.dumps(self.read_settings().to_dict()))

    def _path(self, identity):
        if type(identity) is not str or len(identity)!=32 or any(c not in "0123456789abcdef" for c in identity):
            raise SensitiveConfigError("配置提议标识无效。")
        return self.root / (identity + ".json")

    def _write(self, row):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self._path(row["proposal_id"])
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(path)

    def _read(self, identity, scope):
        try:
            row = json.loads(self._path(identity).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise SensitiveConfigError("配置提议不存在或已被清理。") from None
        if row.get("scope") != scope:
            raise SensitiveConfigError("配置提议不属于当前会话。")
        target=row.get('target')
        if target not in TARGETS or not isinstance(row.get('changes'),dict) or set(row['changes'])-set(TARGETS[target][1]):
            raise SensitiveConfigError('配置提议无法校验，请重新生成。')
        if row.get('proposal_id')!=identity or row.get('status') not in ('pending','applied','rejected','conflict','expired','applying','failed'):
            raise SensitiveConfigError('配置提议无法校验，请重新生成。')
        ref=row.get('credential_ref')
        if ref is not None and (not isinstance(ref,str) or not REF.fullmatch(ref) or target not in CREDENTIAL_TARGETS):
            raise SensitiveConfigError('配置提议无法校验，请重新生成。')
        validate_settings_payload(row['changes'],partial=True) if row['changes'] else None
        return row

    @staticmethod
    def dto(row):
        return {key: row[key] for key in ("proposal_id", "target", "title", "changes", "before", "status", "has_credential", "error")}

    def get(self, identity, scope):
        with self.lock:
            row=self._read(identity, scope)
            if row['status']=='pending' and row['credential_ref'] and not self.vault.available(scope,row['credential_ref'],row['target']):
                row.update(status='expired',error='密钥暂存已失效，请重新输入配置。')
                self._write(row)
            return self.dto(row)

    def propose(self, scope, raw):
        if type(raw) is not dict or set(raw)-{"target","changes","credential_ref"}:
            raise SensitiveConfigError("配置提议字段不受支持；请只提供允许的设置和密钥引用。")
        target, changes, ref = raw.get("target"), raw.get("changes"), raw.get("credential_ref")
        if type(target) is not str or target not in TARGETS or type(changes) is not dict or set(changes)-set(TARGETS[target][1]):
            raise SensitiveConfigError("配置目标或设置字段不受支持。")
        if ref is not None and (target not in CREDENTIAL_TARGETS or type(ref) is not str or not REF.fullmatch(ref)):
            raise SensitiveConfigError("只接受本地生成的密钥引用，请重新提供文本配置。")
        clean = validate_settings_payload(changes, partial=True) if changes else {}
        if not clean and not ref:
            raise SensitiveConfigError("配置提议没有需要修改的内容。")
        with self.lock:
            current = self._values()
            if target == "mail" and ref and not clean.get("mail_account", current["mail_account"]):
                raise SensitiveConfigError("保存邮箱密码前请指定邮箱账号。")
            if ref:
                self.vault.bind(scope, ref, target)
            before = {key: current[key] for key in TARGETS[target][1]}
            revision=self.read_revision(target)
            identity = hashlib.sha256(json.dumps([scope,target,clean,ref,before,revision],sort_keys=True).encode()).hexdigest()[:32]
            path = self._path(identity)
            if path.exists():
                existing = self._read(identity, scope)
                if existing["status"] == "pending":
                    return self.dto(existing)
                identity = uuid.uuid4().hex
            row = dict(proposal_id=identity,scope=scope,target=target,title=TARGETS[target][0],changes=clean,before=before,revision=revision,credential_ref=ref,has_credential=bool(ref),status="pending",error="")
            self._write(row)
            return self.dto(row)

    def _release_rejected_reference(self, row):
        ref = row["credential_ref"]
        if not ref:
            return
        # 同一引用可支持多个提议；只在最后一个可执行提议放弃后撤销。
        for path in self.root.iterdir():
            if path.suffix != ".json" or path.stem == row["proposal_id"]:
                continue
            try:
                other = self._read(path.stem, row["scope"])
            except SensitiveConfigError:
                continue
            if (other.get("credential_ref") == ref and other["target"] == row["target"]
                    and other["status"] in ("pending", "applying")):
                return
        self.vault.forget(ref)

    def act(self, identity, scope, action):
        with self.lock:
            row = self._read(identity, scope)
            if row["status"] in ("applied", "rejected"):
                return self.dto(row)
            if action == "reject":
                row["status"] = "rejected"
            elif action == "apply":
                if row["status"] != "pending":
                    return self.dto(row)
                current = self._values()
                if self.read_revision(row['target']) != row.get('revision',0) or any(current[key] != value for key,value in row["before"].items()):
                    row.update(status="conflict",error="设置已在其他地方修改，请让 AI 重新生成提议。")
                else:
                    try:
                        key = self.vault.resolve(scope,row["credential_ref"],row["target"]) if row["credential_ref"] else None
                    except SensitiveConfigError:
                        row.update(status="expired",error="密钥暂存已失效，请重新输入配置。")
                    else:
                        # 落盘前标记 applying：崩溃后不自动重复凭据写入。
                        row.update(status="applying",error="")
                        self._write(row)
                        try:
                            self.apply_callback(row["target"],row["changes"],key)
                        except Exception:
                            row.update(status="failed",error="保存未能完整确认，请到系统设置核对连接和凭据后重新生成提议。")
                        else:
                            row.update(status="applied",error="")
            else:
                raise SensitiveConfigError("配置操作不受支持。")
            self._write(row)
            if action == "reject":
                self._release_rejected_reference(row)
            return self.dto(row)
