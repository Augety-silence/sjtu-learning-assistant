"""可携带的加密配置，不导出学习资料；导入不覆盖目标设备已有不同值。"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .local_credential_store import LocalCredentialStore, validated_local_root
from .credential_migration import DOCUMENT_KEY, MIGRATION_KEY, _validated, _merge, _commit
from .version_profiles import read_json, write_json, profile_write_lock

MAX_BYTES = 8 * 1024 * 1024


class PortableProfileError(RuntimeError):
    def __init__(self):
        super().__init__('配置传输未完成：请检查传输密码、文件完整性或目标设备配置冲突。原配置已保留。')


def derive(password, salt):
    if type(password) is not str or not 8 <= len(password) <= 1024:
        raise PortableProfileError()
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode())


def export_profile(root, output, password):
    root, output = validated_local_root(root, PortableProfileError), Path(output).absolute()
    store = LocalCredentialStore(root)
    created_output = False
    try:
        # 导出与导入、版本准备共用同一锁，避免配置已发布但凭据未提交的混合快照。
        with profile_write_lock(root) as directory:
            with store.lock:
                credentials = store._document() if store._directory() else dict(version=1, entries=dict())
            profiles = dict()
            for profile in directory.iterdir():
                if profile.is_dir() and not profile.name.startswith('.') and (profile / 'profile.json').exists():
                    if profile.is_symlink():
                        raise PortableProfileError()
                    metadata = read_json(profile / 'profile.json')
                    settings = read_json(profile / 'settings.json') if (profile / 'settings.json').exists() else dict()
                    profiles.update(((profile.name, dict(metadata=metadata, settings=settings)),))
        payload = json.dumps(dict(format=1, credentials=credentials, profiles=profiles), ensure_ascii=False).encode()
        if len(payload) > MAX_BYTES // 2:
            raise PortableProfileError()
        salt, nonce = os.urandom(16), os.urandom(12)
        encrypted = AESGCM(derive(password, salt)).encrypt(nonce, payload, b'sjtu-version-profile-v1')
        envelope = dict(format=1, salt=base64.b64encode(salt).decode(), nonce=base64.b64encode(nonce).decode(),
                        encrypted=base64.b64encode(encrypted).decode())
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        created_output = True
        with os.fdopen(fd, 'w') as stream:
            json.dump(envelope, stream)
            stream.flush()
            os.fsync(stream.fileno())
        return dict(ok=True, exported_profile_count=len(profiles), encrypted=True, learning_files_included=False)
    except Exception:
        if created_output:
            try:
                output.unlink(missing_ok=True)
            except OSError:
                pass
        raise PortableProfileError() from None


def import_profile(root, source, password):
    root, source = validated_local_root(root, PortableProfileError), Path(source).absolute()
    try:
        if source.is_symlink() or source.stat().st_size > MAX_BYTES:
            raise PortableProfileError()
        envelope = json.loads(source.read_text())
        if type(envelope) is not dict or envelope.get('format') != 1:
            raise PortableProfileError()
        salt = base64.b64decode(envelope['salt'], validate=True)
        nonce = base64.b64decode(envelope['nonce'], validate=True)
        if len(salt) != 16 or len(nonce) != 12:
            raise PortableProfileError()
        raw = AESGCM(derive(password, salt)).decrypt(nonce, base64.b64decode(envelope['encrypted'], validate=True), b'sjtu-version-profile-v1')
        incoming = json.loads(raw)
        document = incoming['credentials']
        if incoming.get('format') != 1 or set(document) != {'version', 'entries'} or document['version'] != 1:
            raise PortableProfileError()
        if type(document['entries']) is not dict or len(document['entries']) > 1024:
            raise PortableProfileError()
        rows = []
        for identity, row in document['entries'].items():
            if (type(row) is not dict or set(row) != {'service', 'account', 'value'}
                    or any(type(v) is not str for v in row.values())
                    or LocalCredentialStore._id(row['service'], row['account']) != identity):
                raise PortableProfileError()
            rows.append(row)
        profiles = incoming['profiles']
        if type(profiles) is not dict or len(profiles) > 100:
            raise PortableProfileError()
        import re
        for line, profile in profiles.items():
            if (not re.fullmatch(r'\d+\.\d+', line) or type(profile) is not dict
                    or profile['metadata'].get('line') != line or profile['metadata'].get('format') != 1
                    or type(profile['settings']) is not dict):
                raise PortableProfileError()
        store = LocalCredentialStore(root)
        expected, updates = {}, {}
        for row in rows:
            identity = (row['service'], row['account'])
            current = store.get_password(*identity)
            value = row['value']
            if identity == DOCUMENT_KEY:
                value = json.dumps(_merge(_validated(value), _validated(current))[0], ensure_ascii=False)
            elif current is not None and current != value:
                # 同一设备迁移记录可能有额外计数；保持本机记录即可。
                if identity == MIGRATION_KEY:
                    continue
                raise PortableProfileError()
            expected[identity], updates[identity] = current, value
        import shutil
        import uuid
        with profile_write_lock(root) as directory:
            scratch = directory / ('.import-' + uuid.uuid4().hex)
            scratch.mkdir(mode=0o700)
            created = []
            committed = False
            try:
                for line, profile in profiles.items():
                    path = directory / line
                    if path.is_symlink():
                        raise PortableProfileError()
                    if path.exists():
                        continue
                    staged = scratch / line
                    staged.mkdir(mode=0o700)
                    settings = dict(profile['settings'])
                    settings.pop('archive_root', None)
                    metadata = dict(profile['metadata'], database_seed='configuration_only', needs_projection=True)
                    write_json(staged / 'profile.json', metadata)
                    # 首次启动仍按目标版本补全机器路径和默认设置。
                    write_json(staged / 'settings.json', settings)
                # 所有配置文件成功写入后再发布目录；持锁期间启动无法观察半成品。
                for staged in scratch.iterdir():
                    path = directory / staged.name
                    staged.rename(path)
                    created.append(path)
                if updates and not _commit(store, expected, updates):
                    raise PortableProfileError()
                committed = True
                return dict(ok=True, imported_profile_count=len(created), existing_profiles_preserved=True,
                            encrypted=True, learning_files_included=False)
            finally:
                if not committed:
                    for path in created:
                        shutil.rmtree(path, ignore_errors=True)
                shutil.rmtree(scratch, ignore_errors=True)
    except Exception:
        raise PortableProfileError() from None
