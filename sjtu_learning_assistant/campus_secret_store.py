"""校园凭据的本机封装：独立派生密钥、认证加密、填充和分片混淆。"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .local_credential_store import LocalCredentialStore, LocalCredentialError

PREFIX = "cs2."
KEY_ID = ("SJTU Learning Assistant - Campus Seal", "installation-v2")
MAX_VALUE = 1_048_576


class CampusSecretStore:
    """沿用本机配置文件；旧值按原身份原子迁移，密钥不进入应用源码。"""
    uses_local_store = True
    allow_interaction = False
    backend_kind = "sealed_local_file"

    def __init__(self, root=None, *, backend=None):
        self.backend = backend if backend is not None else LocalCredentialStore(root)

    def _master(self):
        value = self.backend.get_password(*KEY_ID)
        if value is None:
            candidate = base64.b64encode(os.urandom(32)).decode()
            self.backend.compare_and_set_passwords({KEY_ID: None}, {KEY_ID: candidate})
            value = self.backend.get_password(*KEY_ID)
        key = base64.b64decode(value, validate=True)
        if len(key) != 32:
            raise LocalCredentialError()
        return key

    @staticmethod
    def _identity(service, account):
        return hashlib.sha256(json.dumps([service, account], ensure_ascii=False).encode()).digest()

    def _key(self, salt, identity):
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt,
                    info=b"sjtu-campus-seal-v2\0" + identity).derive(self._master())

    def _seal(self, service, account, value):
        raw = value.encode("utf-8")
        if len(raw) > MAX_VALUE:
            raise LocalCredentialError()
        identity = self._identity(service, account)
        salt, nonce = os.urandom(32), os.urandom(12)
        padded = struct.pack(">I", len(raw)) + raw
        padded += os.urandom(1024 - len(padded) % 1024)
        encrypted = AESGCM(self._key(salt, identity)).encrypt(nonce, padded, identity)
        frame = struct.pack(">I", len(encrypted)) + encrypted
        frame += os.urandom((-len(frame)) % 256)
        pieces = [frame[i:i+256] for i in range(0, len(frame), 256)]
        slots = list(range(len(pieces) + 4))
        secrets.SystemRandom().shuffle(slots)
        chunks = [os.urandom(256) for _ in slots]
        for slot, piece in zip(slots, pieces):
            chunks[slot] = piece
        document = {"v": 2, "s": base64.b64encode(salt).decode(), "n": base64.b64encode(nonce).decode(),
                    "p": slots[:len(pieces)], "d": [base64.b64encode(c).decode() for c in chunks]}
        return PREFIX + base64.b64encode(json.dumps(document, separators=(",", ":")).encode()).decode()

    def _unseal(self, service, account, value):
        d = json.loads(base64.b64decode(value[len(PREFIX):], validate=True))
        if d.get("v") != 2 or not isinstance(d.get("d"), list) or len(d["d"]) > 8192:
            raise LocalCredentialError()
        order = d["p"]
        if (not isinstance(order, list) or len(set(order)) != len(order)
                or any(type(i) is not int or not 0 <= i < len(d["d"]) for i in order)):
            raise LocalCredentialError()
        frame = b"".join(base64.b64decode(d["d"][i], validate=True) for i in order)
        size = struct.unpack(">I", frame[:4])[0]
        if not 16 <= size <= MAX_VALUE + 2048 or len(frame) < size+4:
            raise LocalCredentialError()
        salt, nonce = base64.b64decode(d["s"], validate=True), base64.b64decode(d["n"], validate=True)
        identity = self._identity(service, account)
        plain = AESGCM(self._key(salt, identity)).decrypt(nonce, frame[4:4+size], identity)
        length = struct.unpack(">I", plain[:4])[0]
        if length > MAX_VALUE or length > len(plain)-4:
            raise LocalCredentialError()
        return plain[4:4+length].decode("utf-8")

    def get_password(self, service, account):
        try:
            raw = self.backend.get_password(service, account)
            if raw is None:
                return None
            if raw.startswith(PREFIX):
                return self._unseal(service, account, raw)
            sealed = self._seal(service, account, raw)
            if self.backend.compare_and_set_passwords({(service, account): raw}, {(service, account): sealed}):
                return raw
            current = self.backend.get_password(service, account)
            return self._unseal(service, account, current) if current and current.startswith(PREFIX) else current
        except Exception:
            raise LocalCredentialError() from None

    def set_password(self, service, account, value):
        try:
            self.backend.set_password(service, account, self._seal(service, account, value))
        except Exception:
            raise LocalCredentialError() from None

    def delete_password(self, service, account):
        self.backend.delete_password(service, account)
