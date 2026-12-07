"""本地 OOXML 包结构、关系与回读检查；拒绝损坏或可执行文档。"""
from __future__ import annotations

import hashlib
import io
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET

MAX_OFFICE_BYTES = 12 * 1024**2
MAX_XML_BYTES = 4 * 1024**2
REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
CONTENT_NS = 'http://schemas.openxmlformats.org/package/2006/content-types'
WORD_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
PPT_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
DRAW_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
OFFICE_REL_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


class OfficeDocumentError(ValueError):
    """固定、无本机路径或凭据的文件错误。"""


def parse_xml(data: bytes):
    if len(data) > MAX_XML_BYTES:
        raise OfficeDocumentError('Office XML 过大或包含不支持的声明。')
    # 复用预览的编码感知 DTD/实体和节点/深度限制，避免校验与预览分叉。
    from .media_features import DEFAULT_LIMITS, MediaFeatureError, _xml_root
    try:
        return _xml_root(data, DEFAULT_LIMITS)
    except MediaFeatureError as exc:
        raise OfficeDocumentError(str(exc)) from None


def _entries(payload: bytes):
    if not payload or len(payload) > MAX_OFFICE_BYTES:
        raise OfficeDocumentError('Office 文件为空或超过 12 MiB。')
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            infos = archive.infolist()
            if len(infos) > 4096 or sum(i.file_size for i in infos) > 64 * 1024**2:
                raise OfficeDocumentError('Office 包超过处理范围。')
            result = {}
            for info in infos:
                name = info.filename
                if (name in result or name.startswith('/') or '\\' in name
                        or posixpath.normpath(name) != name or '..' in name.split('/')
                        or info.flag_bits & 1 or info.file_size > MAX_OFFICE_BYTES):
                    raise OfficeDocumentError('Office 包含无效成员。')
                if info.is_dir():
                    continue
                if re.search(r'(?:vbaProject\.bin|activeX|embeddings/|oleObjects/|customUI/)', name, re.I):
                    raise OfficeDocumentError('暂不处理宏、ActiveX 或嵌入对象。')
                result[name] = archive.read(info)
            return result
    except (zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError):
        raise OfficeDocumentError('Office 压缩包损坏。') from None


def _rels_owner(name):
    if name == '_rels/.rels':
        return ''
    folder, basename = posixpath.split(name)
    return posixpath.join(posixpath.dirname(folder), basename.removesuffix('.rels'))


def validate_office(payload: bytes, format: str) -> dict:
    if format not in {'docx', 'pptx', 'xlsx'}:
        raise OfficeDocumentError('只支持 DOCX、PPTX 和 XLSX。')
    parts = _entries(payload)
    body = {'docx':'word/document.xml','pptx':'ppt/presentation.xml','xlsx':'xl/workbook.xml'}[format]
    required = {'[Content_Types].xml', '_rels/.rels', body}
    if not required.issubset(parts):
        raise OfficeDocumentError('Office 文件缺少主体或包定义。')
    roots = {name: parse_xml(data) for name, data in parts.items() if name.endswith(('.xml', '.rels'))}
    types = roots['[Content_Types].xml']
    if types.tag != f'{{{CONTENT_NS}}}Types':
        raise OfficeDocumentError('Office 内容类型定义无效。')
    overrides = {}
    defaults = {}
    for node in types:
        ct = node.get('ContentType', '')
        if any(term in ct.casefold() for term in ('macroenabled', 'vba', 'activex', 'oleobject')):
            raise OfficeDocumentError('Office 内容类型包含可执行部件。')
        if node.tag == f'{{{CONTENT_NS}}}Override':
            name = node.get('PartName', '').lstrip('/')
            if name not in parts or name in overrides:
                raise OfficeDocumentError('Office 内容类型指向不存在或重复的部件。')
            overrides[name] = ct
        elif node.tag == f'{{{CONTENT_NS}}}Default':
            defaults[node.get('Extension', '')] = ct
    expected = 'application/vnd.openxmlformats-officedocument.' + (
        {'docx':'wordprocessingml.document.main+xml','pptx':'presentationml.presentation.main+xml','xlsx':'spreadsheetml.sheet.main+xml'}[format])
    if overrides.get(body) != expected:
        raise OfficeDocumentError('Office 主体类型与文件扩展名不符。')
    for name in parts:
        if name != '[Content_Types].xml' and name not in overrides and name.rsplit('.', 1)[-1] not in defaults:
            raise OfficeDocumentError('Office 部件缺少内容类型。')
    relationships = {}
    root_document_target = None
    for name, root in roots.items():
        if not name.endswith('.rels'):
            continue
        if root.tag != f'{{{REL_NS}}}Relationships':
            raise OfficeDocumentError('Office 关系定义无效。')
        owner = _rels_owner(name)
        if name != '_rels/.rels' and (posixpath.basename(posixpath.dirname(name)) != '_rels' or owner not in parts):
            raise OfficeDocumentError('Office 关系定义缺少所属部件。')
        ids = {}
        for rel in root:
            ident, target = rel.get('Id'), rel.get('Target', '')
            if (not ident or ident in ids or not target or rel.get('TargetMode') == 'External'
                    or re.match(r'^[a-z][a-z0-9+.-]*:', target, re.I) or '\\' in target):
                raise OfficeDocumentError('Office 包含无效、重复或外部关系。')
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(owner), target)) if not target.startswith('/') else target.lstrip('/')
            if resolved.startswith('../') or resolved not in parts:
                raise OfficeDocumentError('Office 关系指向不存在的部件。')
            ids[ident] = resolved
            if not owner and rel.get('Type', '').endswith('/officeDocument'):
                root_document_target = resolved
        relationships[owner] = ids
    if root_document_target != body:
        raise OfficeDocumentError('Office 根关系没有指向文档主体。')
    for name, root in roots.items():
        if name.endswith('.rels'):
            continue
        for node in root.iter():
            for key, value in node.attrib.items():
                if key in {f'{{{OFFICE_REL_NS}}}{attr}' for attr in ('id', 'embed', 'link')} and value not in relationships.get(name, {}):
                    raise OfficeDocumentError('Office XML 引用缺失的关系。')
    if format == 'xlsx':
        if roots[body].tag != '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}workbook':
            raise OfficeDocumentError('Excel 主体结构无效。')
        from .spreadsheet_documents import read_spreadsheet
        extra = read_spreadsheet(payload)
        text, unit_count = extra.pop('text'), extra.pop('unit_count')
    elif format == 'docx':
        root = roots[body]
        if root.tag != f'{{{WORD_NS}}}document' or root.find(f'{{{WORD_NS}}}body') is None:
            raise OfficeDocumentError('Word 主体结构无效。')
        from docx import Document
        document = Document(io.BytesIO(payload))
        unit_count = len(document.paragraphs) + len(document.tables)
        text = '\n'.join(node.text or '' for node in root.iter(f'{{{WORD_NS}}}t'))
    else:
        root = roots[body]
        if root.tag != f'{{{PPT_NS}}}presentation':
            raise OfficeDocumentError('PPT 主体结构无效。')
        from pptx import Presentation
        presentation = Presentation(io.BytesIO(payload))
        unit_count = len(presentation.slides)
        if not 1 <= unit_count <= 200:
            raise OfficeDocumentError('PPT 必须包含 1–200 页。')
        texts = []
        for slide in presentation.slides:
            for shape in slide.shapes:
                if shape.left < 0 or shape.top < 0 or shape.left + shape.width > presentation.slide_width + 10 or shape.top + shape.height > presentation.slide_height + 10:
                    raise OfficeDocumentError('PPT 元素超出画布。')
            texts.extend(node.text or '' for node in slide.element.iter(f'{{{DRAW_NS}}}t'))
        text = '\n'.join(texts)
    return {'format': format, 'size': len(payload), 'sha256': hashlib.sha256(payload).hexdigest(),
            'unit_count': unit_count, 'part_count': len(parts), 'validation': 'package_and_readback',
            'text': text, 'xml_parts': sorted(roots), **(extra if format == 'xlsx' else {})}


def _xml_text(data: bytes) -> str:
    """保留原 XML 文本、注释与命名空间，统一编辑工具返回的 UTF-8 声明。"""
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        encoding = 'utf-16'
    elif data.startswith(b'<\x00'):
        encoding = 'utf-16-le'
    elif data.startswith(b'\x00<'):
        encoding = 'utf-16-be'
    else:
        encoding = 'utf-8-sig'
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        raise OfficeDocumentError('Office XML 文本编码无法读取。') from None
    return re.sub(r'(\A<\?xml\b[^?]*\bencoding\s*=\s*)(["\'])(.*?)\2',
                  lambda match: match.group(1) + match.group(2) + 'UTF-8' + match.group(2),
                  text, count=1)


def inspect_office(payload: bytes, format: str, part=None) -> dict:
    result = validate_office(payload, format)
    text = result.pop('text')
    result.update(text=text[:12_000], truncated=len(text) > 12_000)
    if part is not None:
        parts = _entries(payload)
        if type(part) is not str or part not in result['xml_parts']:
            raise OfficeDocumentError('请使用返回列表中的 XML 部件名称。')
        data = parts[part]
        if len(data) > 60_000:
            raise OfficeDocumentError('该 XML 部件超过 60 KB，请缩小文档后再编辑。')
        result.update(part=part, xml=_xml_text(data))
    return result


def edit_office_xml(payload: bytes, format: str, edits: object) -> tuple[bytes, dict]:
    validate_office(payload, format)
    parts = _entries(payload)
    if type(edits) is not list or not 1 <= len(edits) <= 12:
        raise OfficeDocumentError('XML 编辑需要 1–12 个部件修改。')
    seen = set()
    for edit in edits:
        if type(edit) is not dict or set(edit) != {'part', 'xml'}:
            raise OfficeDocumentError('每个 XML 修改必须只包含 part 和 xml。')
        name, xml = edit['part'], edit['xml']
        if (type(name) is not str or name not in parts or name in seen
                or not name.endswith('.xml') or name == '[Content_Types].xml'
                or type(xml) is not str or len(xml.encode()) > 60_000):
            raise OfficeDocumentError('XML 修改部件或内容无效；暂不编辑关系与包定义。')
        before, after = parse_xml(parts[name]), parse_xml(xml.encode())
        if before.tag != after.tag:
            raise OfficeDocumentError('XML 编辑不能改变部件根节点。')
        parts[name] = xml.encode('utf-8')
        seen.add(name)
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    data = output.getvalue()
    return data, validate_office(data, format)
