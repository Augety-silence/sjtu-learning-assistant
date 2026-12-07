"""为内嵌 Office 渲染器提供去除外链及可执行部件的副本，保留原件。"""
from __future__ import annotations
import base64
import io
import posixpath
import re
import zipfile
from dataclasses import replace
from pathlib import Path
from xml.etree import ElementTree as ET
from sjtu_learning_assistant.media_features import DEFAULT_LIMITS, MediaFeatureError, _open_archive, _read_entry, _xml_root

LIMITS = replace(DEFAULT_LIMITS, max_archive_entries=8192)
REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
CONTENT_NS = 'http://schemas.openxmlformats.org/package/2006/content-types'
MACRO = re.compile(r'(?:^|/)(?:vbaproject\.bin|macros?|activex|customui)(?:/|$)', re.I)
EMBED = re.compile(r'(?:^|/)(?:embeddings?|oleobjects?)(?:/|$)', re.I)

def _safe_svg(data: bytes) -> bytes:
    root = _xml_root(data, LIMITS)
    for parent in root.iter():
        for child in list(parent):
            if child.tag.split('}')[-1].casefold() in {'script','foreignobject','iframe','object','embed','style'}:
                parent.remove(child)
        for key, value in list(parent.attrib.items()):
            local = key.split('}')[-1].casefold()
            if local.startswith('on') or local == 'base' or (re.search(r'url\s*\(\s*[\"\']?(?!#)', value, re.I) is not None) or (local in {'href','src'} and not value.startswith('#')) or (local == 'style' and re.search(r'url\s*\(|@import|expression', value, re.I)):
                del parent.attrib[key]
    ET.register_namespace('', 'http://www.w3.org/2000/svg')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)

def office_preview(payload: bytes, filename: str) -> dict:
    format = Path(filename).suffix.casefold().lstrip('.')
    if format == 'xlsx':
        from .office_integrity import validate_office, OfficeDocumentError
        from .spreadsheet_documents import read_spreadsheet
        try:
            validate_office(payload, 'xlsx')
            result = read_spreadsheet(payload, preview=True)
        except OfficeDocumentError as exc:
            raise MediaFeatureError(str(exc)) from None
        result.pop('text', None)
        return {**result, 'name': filename}
    if format not in {'docx','pptx'}:
        raise MediaFeatureError('该 Office 格式不支持页面预览。')
    archive, infos, _ = _open_archive(payload, LIMITS)
    removed = 0
    output = io.BytesIO()
    try:
        names = {info.filename for info in infos}
        removed_parts = {name for name in names if EMBED.search(name)}
        required = 'word/document.xml' if format == 'docx' else 'ppt/presentation.xml'
        if required not in names or '[Content_Types].xml' not in names:
            raise MediaFeatureError('Office 文件缺少文档主体。')
        if any(MACRO.search(name) for name in names):
            raise MediaFeatureError('不预览包含宏或 ActiveX 的 Office 文件。')
        xml_bytes = 0
        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as target:
            for info in infos:
                name = info.filename
                if info.is_dir(): continue
                if EMBED.search(name):
                    removed += 1; continue
                data = _read_entry(archive, name, LIMITS.max_entry_size)
                if name.endswith(('.xml','.rels','.svg')):
                    xml_bytes += len(data)
                    if xml_bytes > 64 * 1024**2: raise MediaFeatureError('Office XML 总大小超过预览限制。')
                    root = _xml_root(data, LIMITS)
                    if name == '[Content_Types].xml':
                        changed = False
                        for node in list(root):
                            if node.tag == f'{{{CONTENT_NS}}}Override' and node.get('PartName', '').lstrip('/') in removed_parts:
                                root.remove(node); changed = True
                        if changed:
                            ET.register_namespace('', CONTENT_NS)
                            data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
                    elif name.endswith('.rels'):
                        owner = posixpath.dirname(posixpath.dirname(name))
                        changed = False
                        for rel in list(root):
                            url = rel.get('Target','')
                            resolved = posixpath.normpath(posixpath.join(owner,url))
                            external = rel.get('TargetMode','').casefold() == 'external'
                            invalid = bool(re.match(r'^[a-z][a-z0-9+.-]*:',url,re.I)) or url.startswith(('/', '\\')) or '\\' in url
                            if external or invalid or resolved.startswith('../') or EMBED.search(resolved) or rel.get('Type','').rsplit('/',1)[-1] in {'oleObject','package','aFChunk'}:
                                root.remove(rel); removed += 1; changed = True
                        if changed:
                            ET.register_namespace('', REL_NS)
                            data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
                    elif name.endswith('.svg'):
                        data = _safe_svg(data)
                target.writestr(name, data)
    finally:
        archive.close()
    mime = 'application/vnd.openxmlformats-officedocument.' + ('wordprocessingml.document' if format == 'docx' else 'presentationml.presentation')
    return {'kind':'office', 'format':format, 'name':filename,
        'data_url':f'data:{mime};base64,' + base64.b64encode(output.getvalue()).decode('ascii'),
        **({'note':'预览已忽略外部链接和嵌入对象'} if removed else {})}
