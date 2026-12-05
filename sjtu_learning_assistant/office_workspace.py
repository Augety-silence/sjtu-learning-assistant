"""Office 产物沿用工作区提议/确认流程；二进制不进入文本写入器。"""
from __future__ import annotations

import base64
import difflib
import hashlib
import os
import stat
import threading
import uuid

from .ai_workspace import AIWorkspace, AIWorkspaceError, _atomic_write, public_change
from .office_documents import generate_office
from .office_integrity import MAX_OFFICE_BYTES, OfficeDocumentError, edit_office_xml, inspect_office, validate_office

_apply_lock = threading.RLock()


class OfficeInputError(AIWorkspaceError):
    """生成规格校验失败，允许模型根据固定错误提示纠正参数。"""


def _current(target):
    try:
        info = target.path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_OFFICE_BYTES:
        raise AIWorkspaceError('Office 目标不是普通文件或超过 12 MiB。')
    return target.path.read_bytes()


def _format(target):
    format = target.path.suffix.casefold().lstrip('.')
    if format not in {'docx', 'pptx', 'xlsx'}:
        raise AIWorkspaceError('Office 产物路径必须以 .docx、.pptx 或 .xlsx 结尾。')
    return format


def _image_loader(workspace):
    def load(relative):
        target = workspace._resolve(relative)
        if target.path.suffix.casefold() not in {'.png', '.jpg', '.jpeg'}:
            raise AIWorkspaceError('图片须为工作区内的 PNG/JPEG 文件。')
        data = _current(target)
        if data is None or len(data) > 8 * 1024**2:
            raise AIWorkspaceError('图片不存在或超过 8 MiB。')
        return data
    return load


def propose_office(workspace, relative, *, mode, document=None, xml_edits=None, summary=None):
    if mode is None and isinstance(document,dict) and xml_edits is None:
        mode='create'
    target = workspace._resolve(relative, allow_missing=True)
    format = _format(target)
    old = _current(target)
    try:
        if mode == 'create':
            if old is not None:
                raise AIWorkspaceError('文件已存在，请使用新文件名；现有 Office 文件使用 edit_xml。')
            if xml_edits is not None:
                raise AIWorkspaceError('create 不接受 XML 修改列表。')
            data, checked = generate_office(format, document, _image_loader(workspace))
            previous_text = ''
        elif mode == 'edit_xml':
            if old is None:
                raise AIWorkspaceError('Office 文件不存在。')
            if document is not None:
                raise AIWorkspaceError('edit_xml 不接受新建 document。')
            previous_text = validate_office(old, format)['text']
            data, checked = edit_office_xml(old, format, xml_edits)
            if data == old:
                raise AIWorkspaceError('Office 修改前后内容相同。')
        else:
            raise OfficeInputError('Office mode 必须是 create 或 edit_xml；新建文件用 mode="create" 并提供 document，修改XML用 mode="edit_xml" 并提供 xml_edits。')
    except OfficeDocumentError as exc:
        raise OfficeInputError(str(exc)) from None
    ident = uuid.uuid4().hex
    lines = list(difflib.unified_diff(previous_text.splitlines(), checked['text'].splitlines(),
                                     fromfile='原正文', tofile='新正文', lineterm=''))
    artifact = {key: value for key, value in checked.items() if key not in {'text', 'xml_parts'}}
    artifact.update(artifact_id=ident, name=target.path.name)
    change = {
        'id': ident, 'kind': 'office', 'path': target.relative, 'workspace_root': str(workspace.root),
        'workspace': workspace.root.name, 'mode': 'create' if old is None else 'modify',
        'base_sha256': hashlib.sha256(old).hexdigest() if old is not None else None,
        'new_content': '', 'binary_content': base64.b64encode(data).decode('ascii'), 'artifact': artifact,
        'diff': '\n'.join(lines[:600]), 'diff_truncated': len(lines) > 600,
        'added': sum(line.startswith('+') and not line.startswith('+++') for line in lines),
        'removed': sum(line.startswith('-') and not line.startswith('---') for line in lines),
        'summary': summary.strip()[:300] if type(summary) is str else '',
        'status': 'pending', 'created_at': workspace.now(), 'resolved_at': None, 'error': None,
    }
    workspace._save_change(change)
    return public_change(change)


def inspect_workspace_office(workspace, relative, part=None):
    target = workspace._resolve(relative)
    data = _current(target)
    if data is None:
        raise AIWorkspaceError('Office 文件不存在。')
    try:
        return {'path': target.relative, **inspect_office(data, _format(target), part)}
    except OfficeDocumentError as exc:
        raise AIWorkspaceError(str(exc)) from None


def _prepared(change):
    try:
        data = base64.b64decode(change['binary_content'], validate=True)
        checked = validate_office(data, change['artifact']['format'])
        if checked['sha256'] != change['artifact']['sha256']:
            raise AIWorkspaceError('Office 产物内容与提议哈希不符。')
        return data
    except (ValueError, KeyError, TypeError):
        raise AIWorkspaceError('Office 产物损坏，未写入。') from None


def apply_office(store, change_id, *, current_root):
    with _apply_lock:
        path, change = store._load(change_id)
        if change['status'] != 'pending':
            return public_change(change)
        if not current_root or os.path.abspath(current_root) != change['workspace_root']:
            return store._finish(path, change, 'conflict', 'AI 工作区已更换，此产物不再适用。')
        try:
            workspace = AIWorkspace(current_root, changes_dir=store.changes_dir, protected=store.protected)
            target = workspace._resolve(change['path'], allow_missing=True)
            _format(target)
            data = _prepared(change)
            old = _current(target)
            base = change.get('base_sha256')
            if (old is None) != (base is None) or (old is not None and hashlib.sha256(old).hexdigest() != base):
                return store._finish(path, change, 'conflict', '文件在提议后被修改，已停止写入。')
            if old is not None:
                backup = store.changes_dir / 'backups' / change['id'] / target.path.name
                backup.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write(backup, old)
                change['backup'] = str(backup)
            current = workspace.root
            for part in target.path.parent.relative_to(workspace.root).parts:
                current = current / part
                if current.is_symlink():
                    raise AIWorkspaceError('路径包含符号链接，未写入。')
                current.mkdir(exist_ok=True)
            # 写入前再次校验路径，回读必须与已校验的二进制一致。
            workspace._resolve(change['path'], allow_missing=True)
            _atomic_write(target.path, data)
            written = target.path.read_bytes()
            if written != data:
                raise AIWorkspaceError('Office 写入回读不一致，未标记成功。')
            checked = validate_office(written, change['artifact']['format'])
            change['artifact'].update(sha256=checked['sha256'], validation='package_and_readback')
        except (OSError, AIWorkspaceError, OfficeDocumentError) as exc:
            message = str(exc) if isinstance(exc, (AIWorkspaceError, OfficeDocumentError)) else 'Office 写入失败，请检查文件夹权限。'
            return store._finish(path, change, 'failed', message)
        return store._finish(path, change, 'applied')


def office_change_payload(store, change_id, *, current_root):
    _, change = store._load(change_id)
    if change.get('kind') != 'office' or change['status'] not in {'pending', 'applied'}:
        raise AIWorkspaceError('该记录没有可预览的 Office 产物。')
    if not current_root or os.path.abspath(current_root) != change['workspace_root']:
        raise AIWorkspaceError('工作区已更换，请在原工作区查看产物。')
    workspace = AIWorkspace(current_root, changes_dir=store.changes_dir, protected=store.protected)
    target = workspace._resolve(change['path'], allow_missing=change['status'] == 'pending')
    data = _prepared(change) if change['status'] == 'pending' else _current(target)
    if data is None or hashlib.sha256(data).hexdigest() != change['artifact']['sha256']:
        raise AIWorkspaceError('文件已改变，请重新读取后查看。')
    return target, data, change['artifact']
