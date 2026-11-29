"""Office 文件真实库回读、图片、分页、XML关系和损坏包验证。"""
import io
import zipfile
from xml.etree import ElementTree as ET

import pytest
from docx import Document
from pptx import Presentation
from PIL import Image

from sjtu_learning_assistant.office_documents import generate_office, office_tool_schemas
from sjtu_learning_assistant.office_integrity import OfficeDocumentError, validate_office, edit_office_xml, inspect_office


def word_spec():
    return {'title': '建模与优化复习', 'blocks': [
        {'type': 'heading', 'text': '线性规划', 'level': 1},
        {'type': 'paragraph', 'text': '目标函数与约束：α + β ≤ 10，A&B < C。'},
        {'type': 'bullets', 'items': ['建立模型', '检查最优解']},
        {'type': 'table', 'rows': [['方法', '用途'], ['单纯形', '线性规划']]},
    ]}


def image_bytes():
    out = io.BytesIO(); Image.new('RGB', (640, 320), 'green').save(out, 'PNG')
    return out.getvalue()


def test_word_chinese_table_and_picture_are_real_editable_ooxml():
    spec = word_spec()
    spec['blocks'].append({'type': 'image', 'path': 'diagram.png', 'caption': '模型示意图'})
    data, result = generate_office('docx', spec, lambda path: image_bytes())
    document = Document(io.BytesIO(data))
    assert document.tables[0].cell(1, 0).text == '单纯形'
    assert len(document.inline_shapes) == 1
    assert document.inline_shapes[0].width == document.inline_shapes[0].height * 2
    assert 'A&B < C' in result['text']
    assert result['validation'] == 'package_and_readback'


def test_ppt_long_text_auto_pages_without_losing_characters_and_preserves_notes():
    text = ''.join(f'第{i}项：优化方法和约束条件。\n' for i in range(100))
    data, result = generate_office('pptx', {'title': '课程复习', 'slides': [
        {'title': '建模方法', 'notes': '复习说明', 'blocks': [{'type': 'paragraph', 'text': text},
        {'type': 'table', 'rows': [['课程', '主题'], ['建模', '对偶']]}, {'type': 'image', 'path': 'diagram.png'}]}]}, lambda path: image_bytes())
    presentation = Presentation(io.BytesIO(data))
    assert result['unit_count'] > 1
    assert all('复习说明' in slide.notes_slide.notes_text_frame.text for slide in presentation.slides)
    assert all(f'第{i}项' in result['text'] for i in range(100))
    assert any(s.has_table for page in presentation.slides for s in page.shapes)
    assert any(s.shape_type == 13 for page in presentation.slides for s in page.shapes)


def test_xml_edit_preserves_all_unmodified_parts_and_is_readable():
    data, _ = generate_office('docx', word_spec())
    inspected = inspect_office(data, 'docx', 'word/document.xml')
    edited, result = edit_office_xml(data, 'docx', [{'part': 'word/document.xml', 'xml': inspected['xml'].replace('线性规划', '整数规划')}])
    assert '整数规划' in result['text']
    with zipfile.ZipFile(io.BytesIO(data)) as before, zipfile.ZipFile(io.BytesIO(edited)) as after:
        assert before.namelist() == after.namelist()
        assert all(before.read(name) == after.read(name) for name in before.namelist() if name != 'word/document.xml')
    assert Document(io.BytesIO(edited)).tables[0].cell(1, 1).text == '整数规划'


def mutate(data, name, content):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as original, zipfile.ZipFile(out, 'w') as target:
        for item in original.infolist():
            target.writestr(item.filename, content if item.filename == name else original.read(item))
    return out.getvalue()


@pytest.mark.parametrize('bad', [b'plain xml text', b'<?xml version="1.0"?><document/>'])
def test_reject_text_disguised_as_office(bad):
    with pytest.raises(OfficeDocumentError): validate_office(bad, 'docx')


def test_reject_dangling_and_external_relationships():
    data, _ = generate_office('docx', word_spec())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root = ET.fromstring(archive.read('word/_rels/document.xml.rels'))
    first = next(iter(root))
    first.set('Target', 'missing.xml')
    with pytest.raises(OfficeDocumentError, match='不存在'):
        validate_office(mutate(data, 'word/_rels/document.xml.rels', ET.tostring(root)), 'docx')
    first.set('Target', 'https://example.com'); first.set('TargetMode', 'External')
    with pytest.raises(OfficeDocumentError, match='外部'):
        validate_office(mutate(data, 'word/_rels/document.xml.rels', ET.tostring(root)), 'docx')


def test_xml_edit_rejects_entities_root_change_and_broken_relation():
    data, _ = generate_office('docx', word_spec())
    for xml in ('<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>', '<x/>',
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>'):
        with pytest.raises(OfficeDocumentError): edit_office_xml(data, 'docx', [{'part': 'word/document.xml', 'xml': xml}])


def test_schema_is_closed_and_refuses_unknown_document_fields():
    assert office_tool_schemas()['propose_office_document'][1]['additionalProperties'] is False
    with pytest.raises(OfficeDocumentError): generate_office('docx', {**word_spec(), 'command': 'rm'})
    with pytest.raises(OfficeDocumentError): generate_office('docx', {'title': '测试', 'blocks': [{'type': 'table', 'rows': [['a','b'], ['c']]}]})
