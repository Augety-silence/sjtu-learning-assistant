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


@pytest.mark.parametrize('format,spec,folder,body', [
    ('docx', {'title': '合成', 'blocks': [{'type': 'paragraph', 'text': '内容'}]}, 'word', 'document.xml'),
    ('pptx', {'title': '合成', 'slides': [{'title': '内容', 'blocks': [{'type': 'paragraph', 'text': '正文'}]}]}, 'ppt', 'presentation.xml'),
    ('xlsx', {'title': '合成', 'sheets': [{'name': '内容', 'rows': [['标题'], ['数据']]}]}, 'xl', 'workbook.xml'),
])
def test_reject_orphan_relationship_part_even_when_target_exists(format, spec, folder, body):
    data, _ = generate_office(format, spec)
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(output, 'w') as target:
        for item in source.infolist():
            target.writestr(item.filename, source.read(item))
        target.writestr(f'{folder}/_rels/missing.xml.rels', f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="synthetic" Target="{body}"/></Relationships>')
    with pytest.raises(OfficeDocumentError, match='所属部件'):
        validate_office(output.getvalue(), format)


def test_ppt_schema_accepts_only_implemented_blocks_and_fields():
    import jsonschema
    schema = office_tool_schemas()['propose_office_document'][1]
    document = {'title': '合成', 'slides': [{'title': '内容', 'blocks': [{'type': 'paragraph', 'text': '正文'}]}]}
    payload = {'path': 'test.pptx', 'document': document}
    jsonschema.validate(payload, schema)
    generate_office('pptx', document)
    for block in ({'type': 'page_break'}, {'type': 'heading', 'text': '正文', 'level': 1}, {'type': 'bullets', 'items': ['正文'], 'ordered': True}):
        document['slides'][0]['blocks'] = [block]
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(payload, schema)
    jsonschema.validate({'path': 'test.docx', 'document': {'title': '合成', 'blocks': [{'type': 'page_break'}]}}, schema)


@pytest.mark.parametrize('encoding', ('utf-16', 'utf-16-le', 'utf-16-be'))
def test_validate_rejects_encoded_dtd_before_entity_expansion(encoding):
    data, _ = generate_office('docx', word_spec())
    xml = ('<?xml version="1.0" encoding="UTF-16"?>'
           '<!DOCTYPE document [<!ENTITY synthetic "不能展开的合成内容">]>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body><w:p><w:r><w:t>&synthetic;</w:t></w:r></w:p></w:body></w:document>')
    with pytest.raises(OfficeDocumentError, match='DTD|声明|实体'):
        validate_office(mutate(data, 'word/document.xml', xml.encode(encoding)), 'docx')


def test_validate_rejects_xml_depth_already_unsupported_by_preview():
    data, _ = generate_office('docx', word_spec())
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body>' + '<w:customXml>' * 130 + '<w:p/>' + '</w:customXml>' * 130 +
           '</w:body></w:document>')
    with pytest.raises(OfficeDocumentError, match='深|过多'):
        validate_office(mutate(data, 'word/document.xml', xml.encode()), 'docx')


@pytest.mark.parametrize('encoding', ('utf-16', 'utf-16-le', 'utf-16-be'))
def test_inspect_encoded_xml_can_be_edited_without_losing_unknown_content(encoding):
    data, _ = generate_office('docx', word_spec())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        original = archive.read('word/document.xml').decode('utf-8')
    xml = original.replace('encoding=\'UTF-8\'', 'encoding=\'UTF-16\'')
    xml = xml.replace('</w:body>', '<!--保留未知注释--></w:body>')
    encoded = mutate(data, 'word/document.xml', xml.encode(encoding))
    assert '线性规划' in validate_office(encoded, 'docx')['text']
    inspected = inspect_office(encoded, 'docx', 'word/document.xml')
    assert '<!--保留未知注释-->' in inspected['xml']
    edited, result = edit_office_xml(encoded, 'docx', [
        {'part': 'word/document.xml', 'xml': inspected['xml'].replace('线性规划', '整数规划')}
    ])
    assert '整数规划' in result['text']
    with zipfile.ZipFile(io.BytesIO(encoded)) as before, zipfile.ZipFile(io.BytesIO(edited)) as after:
        assert '<!--保留未知注释-->' in after.read('word/document.xml').decode('utf-8')
        assert all(before.read(name) == after.read(name) for name in before.namelist()
                   if name != 'word/document.xml')
