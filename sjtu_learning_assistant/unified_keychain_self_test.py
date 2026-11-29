"""已打包 App 的原生凭据烟测；仅触碰随机合成条目，禁止系统弹窗。"""
from __future__ import annotations

import json
import uuid
from pathlib import Path


def run(report: Path):
    if not report.is_absolute() or report.exists() or not report.parent.is_dir():
        return 2
    result = {"ok": False, "native": "Security.framework", "production_credentials_accessed": False}
    backend = None
    try:
        import Security
        Security.SecKeychainSetUserInteractionAllowed(False)
        from . import unified_keychain as module
        from .native_asr_keychain import NativeASRKeychain
        module.SERVICE = "SJTU Learning Assistant - Unified Synthetic Probe"
        module.ACCOUNT = "probe-" + uuid.uuid4().hex

        class ProbeBackend(NativeASRKeychain):
            reads = 0
            def get_password(self, service, account):
                self.reads += 1
                self.allow_interaction = False
                return super().get_password(service, account)
            def set_password(self, service, account, value):
                self.allow_interaction = False
                return super().set_password(service, account, value)

        backend = ProbeBackend(allow_interaction=False)
        document = module.empty_document()
        for index, service in enumerate(module.LEGACY_SERVICES):
            account = "synthetic-" + str(index)
            document["entries"][module.credential_id(service, account)] = dict(service=service, account=account, value="synthetic-test")
        backend.set_password(module.SERVICE, module.ACCOUNT, json.dumps(document))
        store = module.UnifiedKeychain(backend)
        for unused in range(10):
            for index, service in enumerate(module.LEGACY_SERVICES):
                if store.get_password(service, "synthetic-" + str(index)) != "synthetic-test":
                    raise RuntimeError("synthetic read mismatch")
        result["native_reads_for_60_accesses"] = backend.reads
        result["one_native_read_for_60_accesses"] = backend.reads == 1
        store.set_password(module.MCP_SERVICE, "synthetic-mcp", "synthetic-updated")
        if module.UnifiedKeychain(backend).get_password(module.MCP_SERVICE, "synthetic-mcp") != "synthetic-updated":
            raise RuntimeError("synthetic update mismatch")
        store.delete_password(module.MCP_SERVICE, "synthetic-mcp")
        if module.UnifiedKeychain(backend).get_password(module.MCP_SERVICE, "synthetic-mcp") is not None:
            raise RuntimeError("synthetic delete mismatch")
        result["native_update_roundtrip"] = True
        result["ok"] = result["one_native_read_for_60_accesses"]
    except Exception as exc:
        result["error"] = "原生合成凭据验收未通过"
        status = getattr(exc, "status", None)
        if type(status) is int:
            result["status"] = status
    finally:
        if backend is not None:
            try:
                backend.allow_interaction = False
                backend.delete_password(module.SERVICE, module.ACCOUNT)
            except Exception:
                result["cleanup_failed"] = True
                result["ok"] = False
        try:
            Security.SecKeychainSetUserInteractionAllowed(True)
        except Exception:
            pass
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["ok"] else 1
