"""结构化内容到可编辑 DOCX/PPTX；本机图片、确定性排版、OOXML 回读。"""
from __future__ import annotations

import io
import json
import math
import unicodedata

from .office_integrity import OfficeDocumentError, validate_office

GENERATOR_VERSION = '1'


def _text(value, limit=12_000, *, empty=False):
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()):
        raise OfficeDocumentError('文档文本为空、类型无效或超过长度限制。')
    if any(ord(c) < 32 and c not in '\n\t\r' for c in value):
        raise OfficeDocumentError('文档包含无效控制字符。')
    return value


def _list(value, limit=200):
    if type(value) is not list or not 1 <= len(value) <= limit:
        raise OfficeDocumentError(f'文档列表须包含 1–{limit} 项。')
    return value


def _only(value, allowed):
    if type(value) is not dict or set(value) - set(allowed):
        raise OfficeDocumentError('文档包含未知字段。')
    return value


def _table(block):
    rows = _list(block.get('rows'), 200)
    width = len(_list(rows[0], 8))
    for row in rows:
        if type(row) is not list or len(row) != width:
            raise OfficeDocumentError('表格每行必须具有相同列数，最多 8 列。')
        for cell in row:
            _text(cell, 2000, empty=True)
    return rows


def _image(block, image_loader):
    path = _text(block.get('path'), 512)
    if image_loader is None:
        raise OfficeDocumentError('尚未提供可读取的工作区图片。')
    data = image_loader(path)
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {'PNG', 'JPEG'} or image.width * image.height > 20_000_000:
                raise OfficeDocumentError('文档图片仅支持不超过 2000 万像素的 PNG/JPEG。')
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            return data, image.size
    except OfficeDocumentError:
        raise
    except Exception:
        raise OfficeDocumentError('工作区图片无法解码。') from None


def generate_office(format: str, spec: object, image_loader=None) -> tuple[bytes, dict]:
    _only(spec, {'title', 'blocks', 'slides'})
    title = _text(spec.get('title'), 240)
    if len(json.dumps(spec, ensure_ascii=False)) > 300_000:
        raise OfficeDocumentError('文档结构内容超过 30 万字符。')
    try:
        if format == 'docx':
            if 'slides' in spec:
                raise OfficeDocumentError('Word 请使用 blocks。')
            data = _word(title, _list(spec.get('blocks'), 500), image_loader)
        elif format == 'pptx':
            if 'blocks' in spec:
                raise OfficeDocumentError('PPT 请使用 slides。')
            data = _presentation(title, _list(spec.get('slides'), 100), image_loader)
        else:
            raise OfficeDocumentError('只支持 DOCX 和 PPTX。')
        result = validate_office(data, format)
        result['generator_version'] = GENERATOR_VERSION
        return data, result
    except OfficeDocumentError:
        raise
    except Exception:
        raise OfficeDocumentError('Office 生成或回读失败，未保存文件。') from None


def _word(title, blocks, image_loader):
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    document = Document()
    document.core_properties.title = title
    document.core_properties.author = 'SJTU Learning Assistant'
    section = document.sections[0]
    section.page_width, section.page_height = Inches(8.27), Inches(11.69)
    section.left_margin = section.right_margin = Inches(.85)
    section.top_margin = section.bottom_margin = Inches(.8)
    for name in ('Normal', 'Title', 'Heading 1', 'Heading 2', 'Heading 3', 'List Bullet', 'List Number'):
        style = document.styles[name]
        style.font.name = 'Arial'
        style.font.color.rgb = RGBColor.from_string('181818')
        style.element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), 'PingFang SC')
    normal = document.styles['Normal']
    normal.font.size = Pt(11)
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.space_after = Pt(8)
    document.add_heading(title, 0)
    for block in blocks:
        _only(block, {'type', 'text', 'level', 'items', 'rows', 'path', 'caption', 'ordered'})
        kind = block.get('type')
        if kind == 'heading':
            level = block.get('level', 1)
            if type(level) is not int or not 1 <= level <= 3:
                raise OfficeDocumentError('标题层级必须为 1–3。')
            document.add_heading(_text(block.get('text'), 240), level)
        elif kind == 'paragraph':
            document.add_paragraph(_text(block.get('text')))
        elif kind == 'bullets':
            for value in _list(block.get('items'), 100):
                document.add_paragraph(_text(value), style='List Number' if block.get('ordered') else 'List Bullet')
        elif kind == 'table':
            rows = _table(block)
            table = document.add_table(rows=0, cols=len(rows[0]))
            table.style = 'Table Grid'
            for index, row in enumerate(rows):
                cells = table.add_row().cells
                for cell, value in zip(cells, row):
                    cell.text = value
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.bold = index == 0
                if index == 0:
                    repeat = OxmlElement('w:tblHeader')
                    repeat.set(qn('w:val'), 'true')
                    table.rows[0]._tr.get_or_add_trPr().append(repeat)
        elif kind == 'image':
            data, (width, height) = _image(block, image_loader)
            scale = min(6.5 / width, 8 / height)
            document.add_picture(io.BytesIO(data), width=Inches(width * scale), height=Inches(height * scale))
            if block.get('caption'):
                document.add_paragraph(_text(block['caption'], 300), 'Caption')
        elif kind == 'page_break':
            document.add_page_break()
        else:
            raise OfficeDocumentError('Word block 类型无效。')
    footer = section.footer.paragraphs[0]
    field = OxmlElement('w:fldSimple')
    field.set(qn('w:instr'), 'PAGE')
    footer._p.append(field)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _wrapped(text, columns=48):
    """按中文全宽/英文半宽估算行；保留每个字符，过长内容自动续页。"""
    lines = []
    for paragraph in text.split('\n'):
        line = ''
        units = 0
        for char in paragraph:
            size = 1 if unicodedata.east_asian_width(char) in {'W', 'F'} else .55
            if units + size > columns:
                lines.append(line)
                line, units = '', 0
            line += char
            units += size
        lines.append(line)
    return lines


def _presentation(title, slides, image_loader):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    from pptx.enum.text import MSO_ANCHOR
    from pptx.oxml.xmlchemy import OxmlElement
    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = Inches(13.333), Inches(7.5)
    presentation.core_properties.title = title
    presentation.core_properties.author = 'SJTU Learning Assistant'

    def box(slide, value, left, top, width, height, size, bold=False):
        shape = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
        frame = shape.text_frame
        frame.word_wrap = True
        frame.margin_top = frame.margin_bottom = Inches(.04)
        frame.vertical_anchor = MSO_ANCHOR.TOP
        frame.text = value
        for paragraph in frame.paragraphs:
            paragraph.font.name = 'Arial'
            paragraph.font.size = Pt(size)
            paragraph.font.bold = bold
            paragraph.font.color.rgb = RGBColor.from_string('181818')
            paragraph.space_after = Pt(3)
            paragraph.line_spacing = 1.15
            for run in paragraph.runs:
                font = OxmlElement('a:ea')
                font.set('typeface', 'PingFang SC')
                run._r.get_or_add_rPr().append(font)
        return shape

    def new_page(heading, note, continued=False):
        if len(presentation.slides) >= 200:
            raise OfficeDocumentError('自动分页后超过 200 页，请分成多份 PPT。')
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        box(slide, heading + ('（续）' if continued else ''), .65, .45, 12, .95, 26, True)
        box(slide, f'{len(presentation.slides)}', 12, 7, .7, .3, 10)
        if note:
            slide.notes_slide.notes_text_frame.text = note
        return slide

    for spec in slides:
        _only(spec, {'title', 'blocks', 'notes'})
        heading = _text(spec.get('title'), 100)
        # 标题最多两行，防止标题压住正文。
        if len(_wrapped(heading, 30)) > 2:
            raise OfficeDocumentError('幻灯片标题过长，请缩短到两行。')
        note = _text(spec.get('notes', ''), 6000, empty=True)
        page = new_page(heading, note)
        cursor = 1.65
        for block in _list(spec.get('blocks'), 100):
            _only(block, {'type', 'text', 'items', 'rows', 'path', 'caption'})
            kind = block.get('type')
            if kind in {'paragraph', 'bullets', 'heading'}:
                items = _list(block.get('items'), 100) if kind == 'bullets' else [_text(block.get('text'))]
                for value in items:
                    value = _text(value)
                    lines = _wrapped(('• ' if kind == 'bullets' else '') + value, 42)
                    while lines:
                        capacity = math.floor((6.7 - cursor) / .4)
                        if capacity < 1:
                            page = new_page(heading, note, True)
                            cursor, capacity = 1.65, 12
                        batch, lines = lines[:capacity], lines[capacity:]
                        height = len(batch) * .4 + .08
                        box(page, '\n'.join(batch), .7, cursor, 11.9, height, 20, kind == 'heading')
                        cursor += height + .12
            elif kind == 'table':
                rows = _table(block)
                # 控制每格文字密度，不静默剪裁；宽表/长表分为连续多页。
                columns = len(rows[0])
                row_height = max(.48, max(len(_wrapped(cell, 72 / columns)) for row in rows for cell in row) * .24 + .12)
                if row_height > 2:
                    raise OfficeDocumentError('PPT 表格单元格过长，请改为正文段落。')
                pending = list(rows[1:])
                while True:
                    capacity = math.floor((6.7 - cursor) / row_height)
                    if capacity < 2:
                        page = new_page(heading, note, True)
                        cursor, capacity = 1.65, math.floor(5.05 / row_height)
                    batch = [rows[0], *pending[:capacity - 1]]
                    pending = pending[capacity - 1:]
                    height = len(batch) * row_height
                    table = page.shapes.add_table(len(batch), columns, Inches(.7), Inches(cursor), Inches(11.9), Inches(height)).table
                    for i, row in enumerate(batch):
                        for j, value in enumerate(row):
                            cell = table.cell(i, j)
                            cell.text = value
                            cell.margin_top = cell.margin_bottom = Inches(.03)
                            cell.fill.solid()
                            cell.fill.fore_color.rgb = RGBColor.from_string('EFEFEF' if i == 0 else 'FFFFFF')
                            for paragraph in cell.text_frame.paragraphs:
                                paragraph.font.size = Pt(14)
                                paragraph.font.name = 'Arial'
                                paragraph.font.color.rgb = RGBColor.from_string('181818')
                                paragraph.font.bold = i == 0
                    cursor += height + .2
                    if not pending:
                        break
            elif kind == 'image':
                data, (width, height) = _image(block, image_loader)
                caption = _text(block.get('caption', ''), 150, empty=True)
                if cursor > 2.8:
                    page, cursor = new_page(heading, note, True), 1.65
                scale = min(11.9 / width, (6.35 - cursor) / height)
                page.shapes.add_picture(io.BytesIO(data), Inches(.7 + (11.9 - width * scale) / 2), Inches(cursor),
                                        width=Inches(width * scale), height=Inches(height * scale))
                cursor += height * scale + .1
                if caption:
                    box(page, caption, .7, cursor, 11.9, .45, 12)
                    cursor += .5
            else:
                raise OfficeDocumentError('PPT block 类型无效。')
    output = io.BytesIO()
    presentation.save(output)
    return output.getvalue()


def office_tool_schemas():
    block = {'type': 'object', 'properties': {
        'type': {'type': 'string', 'enum': ['heading', 'paragraph', 'bullets', 'table', 'image', 'page_break']},
        'text': {'type': 'string', 'maxLength': 12000}, 'level': {'type': 'integer', 'minimum': 1, 'maximum': 3},
        'items': {'type': 'array', 'maxItems': 100, 'items': {'type': 'string'}},
        'rows': {'type': 'array', 'maxItems': 200, 'items': {'type': 'array', 'maxItems': 8, 'items': {'type': 'string'}}},
        'path': {'type': 'string', 'description': '工作区内 PNG/JPEG 相对路径，不接受网址'},
        'caption': {'type': 'string'}, 'ordered': {'type': 'boolean'}}, 'required': ['type'], 'additionalProperties': False}
    spec = {'type': 'object', 'properties': {
        'title': {'type': 'string', 'maxLength': 240},
        'blocks': {'type': 'array', 'maxItems': 500, 'items': block},
        'slides': {'type': 'array', 'maxItems': 100, 'items': {'type': 'object', 'properties': {
            'title': {'type': 'string', 'maxLength': 100}, 'notes': {'type': 'string', 'maxLength': 6000},
            'blocks': {'type': 'array', 'items': block, 'maxItems': 100}}, 'required': ['title', 'blocks'], 'additionalProperties': False}}},
        'required': ['title'], 'additionalProperties': False}
    path = {'type': 'string', 'maxLength': 512}
    return {
        'inspect_office_document': ('检查工作区DOCX/PPTX包、获取正文和XML部件列表。指定part分页读取XML（部件最多60KB），返回next_offset时继续读取并拼接原XML，完整读取后再编辑；只读，不访问外网。',
            {'type': 'object', 'properties': {'path': path, 'part': {'type': 'string', 'maxLength': 240}, 'offset': {'type': 'integer', 'minimum': 0, 'maximum': 60000}}, 'required': ['path'], 'additionalProperties': False}),
        'propose_office_document': ('生成可编辑Word(.docx)或PowerPoint(.pptx)文件提议。create使用document：Word以blocks表达标题/段落/bullets/表格/图片/page_break；PPT以slides表达title/blocks/notes，长正文自动分页。PPT最小参数示例：{"path":"演示.pptx","mode":"create","document":{"title":"演示","slides":[{"title":"概述","blocks":[{"type":"bullets","items":["要点一","要点二"]}]}]}}。所有内容放document内，不传format。图片只用工作区相对路径。edit_xml先inspect读取XML，再在xml_edits提供部件完整XML；保留其余部件并校验关系。文件扩展名决定格式。生成成功后结束，不重复提议；用户可预览，确认后写入。绝不能把XML或Markdown直接写为docx/pptx。',
            {'type': 'object', 'properties': {'path': path, 'mode': {'type': 'string', 'enum': ['create', 'edit_xml']},
             'document': spec, 'xml_edits': {'type': 'array', 'maxItems': 12, 'items': {'type': 'object', 'properties': {
                'part': {'type': 'string', 'maxLength': 240}, 'xml': {'type': 'string', 'maxLength': 60000}}, 'required': ['part', 'xml'], 'additionalProperties': False}},
             'summary': {'type': 'string', 'maxLength': 300}}, 'required': ['path', 'mode'], 'additionalProperties': False})}
