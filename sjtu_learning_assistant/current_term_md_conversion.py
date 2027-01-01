"""本地基础 MD 转换。仅留知识稿时不复制大型嵌入资源。"""
from __future__ import annotations

from contextlib import ExitStack, suppress
import os
from pathlib import Path
import re
import hashlib
import tempfile

from .document_text import DOCUMENT_EXTENSIONS, DocumentTextError, extract_document, _open_ooxml
from .media_features import _read_entry

TEXT_SUFFIXES = frozenset({'.txt', '.md', '.markdown', '.csv', '.json', '.yaml', '.yml',
                          '.py', '.m', '.r', '.c', '.cpp', '.h', '.java', '.tex',
                          '.sql', '.css', '.html', '.htm', '.js', '.ts', '.sh',
                          '.xml', '.ipynb'})
MAX_ASSET_BYTES = 256 * 1024**2


def convert_local(source: Path, name: str, destination: Path, cancelled=lambda: False, *, text_only=False) -> dict:
    from .current_term_markdown import safe_path

    if cancelled():
        raise InterruptedError()
    destination = safe_path(destination)
    destination.mkdir(parents=True, exist_ok=False, mode=0o700)
    with ExitStack() as rollback:
        rollback.callback(_remove_empty, destination)
        result = _convert_local(source, name, destination, cancelled, text_only, rollback)
        rollback.pop_all()
        return result


def _remove_empty(directory):
    with suppress(OSError):
        directory.rmdir()


def _remove_owned_output(path, identity):
    # 只撤回这次已知创建的文件；若内容或身份变了，原样保留。
    with suppress(OSError):
        info = path.lstat()
        if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) == identity:
            path.unlink()


def _convert_local(source, name, destination, cancelled, text_only, rollback):
    from .current_term_markdown import safe_path, file_fingerprint
    from .streaming_storage import StoragePaused, free_after_reserve

    suffix = Path(name).suffix.casefold()
    assets, used = {}, 0

    def write(relative: str, payload: bytes):
        nonlocal used
        if cancelled():
            raise InterruptedError()
        used += len(payload)
        if used > MAX_ASSET_BYTES:
            raise DocumentTextError('转换资源超过完整保存上限；临时原件已保留。')
        target = safe_path(destination, relative)
        if len(payload) > free_after_reserve(target.parent):
            raise StoragePaused('本地知识稿空间不足，等待释放。', file_specific=True)
        if target.parent != destination and not target.parent.exists():
            target.parent.mkdir(mode=0o700, parents=True)
            rollback.callback(_remove_empty, target.parent)
        fd, temp = tempfile.mkstemp(dir=target.parent)
        try:
            try:
                output = os.fdopen(fd, 'wb')
            except BaseException:
                os.close(fd)
                raise
            with output:
                output.write(payload)
                output.flush()
                os.fsync(output.fileno())
                info = os.fstat(output.fileno())
            os.link(temp, target)
            rollback.callback(_remove_owned_output, target, (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns))
        finally:
            Path(temp).unlink(missing_ok=True)
        if os.name != "nt":
            directory = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        actual = file_fingerprint(target)
        if actual['sha256'] != hashlib.sha256(payload).hexdigest():
            raise DocumentTextError('知识稿写入校验失败。')
        return actual

    title = re.sub(r'[\r\n\x00-\x1f<>]', ' ', name)[:240]
    body = f'# {title}\n\n本地基础转换；未进行 AI 总结或审校。\n\n'
    if suffix in TEXT_SUFFIXES:
        payload = source.read_bytes()
        if len(payload) > 16 * 1024**2 or b'\0' in payload:
            raise DocumentTextError('文本文件超过上限或包含二进制内容；原件已保留。')
        try:
            text = payload.decode('utf-8-sig')
        except UnicodeError:
            text = payload.decode('gb18030')
        if not text.strip():
            raise DocumentTextError('文本为空；原件已保留。')
        fence = '`' * max(3, 1 + max((len(run) for run in re.findall(r'`+', text)), default=0))
        body += f'{fence}\n{text}\n{fence}\n'
        count = 1
    elif suffix in DOCUMENT_EXTENSIONS:
        if suffix == '.xlsx':
            from .document_text import _xlsx
            document = _xlsx(source, 6_000_000, max_columns=256)
        else:
            document = extract_document(source, name, max_chars=6_000_000)
        if document.truncated or not document.units or len(document.units) != document.unit_count:
            raise DocumentTextError('文档转换不完整；临时原件已保留。')
        count = document.unit_count
        if text_only:
            if any('没有可提取文字' in unit for unit in document.units):
                raise DocumentTextError('部分页面没有可提取的文字，临时原件已保留。')
            body += '仅收录可提取的文字。如需查看图片与内嵌附件，请从课程资料重新下载原件。\n\n'
            body += '\n\n'.join(document.units) + '\n'
        elif suffix == '.pdf':
            from .knowledge_documents import page_images
            rendered = 0
            for number, jpeg in page_images(source):
                if number != rendered + 1 or jpeg is None or number > count:
                    raise DocumentTextError('PDF 页图不完整；原件已保留。')
                relative = f'assets/page-{number:04d}.jpg'
                assets[relative] = write(relative, jpeg)
                body += f'## 第 {number} 页\n\n{document.units[number-1]}\n\n![原始页面]({relative})\n\n'
                rendered += 1
            if rendered != count:
                raise DocumentTextError('PDF 页数与正文不一致；原件已保留。')
        elif suffix == '.pptx' and source.suffix.casefold() == '.pptx' and source.stat().st_size > 100 * 1024**2:
            # 仅本地保留的超大原件走文字通道。临时下载文件仍必须完整保存附件。
            body += '仅收录逐页文字。图片、视频及嵌入对象留在本机原件中，未作视觉核验。\n\n'
            body += '\n\n'.join(f'## 第 {i} 页\n\n{unit}' for i, unit in enumerate(document.units, 1))
        else:
            body += '\n\n'.join(document.units) + '\n'
            # 提取器的模型候选会过滤小图/重复图；清理原件前额外持久化全部内嵌资源。
            archive, members = _open_ooxml(source)
            try:
                attachments = sorted(member for member in members if
                    re.match(r'^(?:ppt|word|xl)/(?:media|embeddings)/', member)
                    and not member.endswith('/'))
                if attachments:
                    body += '\n## 内嵌图片与附件\n\n'
                for number, member in enumerate(attachments, 1):
                    raw_suffix = Path(member).suffix
                    safe_suffix = re.sub(r'[^A-Za-z0-9._-]', '', raw_suffix)[:12]
                    if safe_suffix in {'.', '..'}:
                        safe_suffix = ''
                    relative = f'assets/attachment-{number:04d}{safe_suffix}'
                    assets[relative] = write(relative, _read_entry(archive, member, 24 * 1024**2))
                    label = f'内嵌资源 {number}'
                    prefix = '!' if safe_suffix.casefold() in {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp'} else ''
                    body += f'{prefix}[{label}]({relative})\n\n'
            finally:
                archive.close()
    else:
        raise DocumentTextError('此格式暂不支持完整转 MD；临时原件已保留。')
    md = write('document.md', body.encode('utf-8'))
    return dict(md='document.md', md_fingerprint=md, assets=assets, units=count)
