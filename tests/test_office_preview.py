import base64
import io
import zipfile
import pytest
from sjtu_learning_assistant.office_preview import office_preview
from sjtu_learning_assistant.media_features import MediaFeatureError

def package(extra=None):
    files = {'[Content_Types].xml': b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        'word/document.xml': b'<document><p>hello</p></document>',
        'word/media/image.png': b'preserve-image',
        'word/_rels/document.xml.rels': b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="image" Target="media/image.png"/><Relationship Id="r2" Type="image" Target="https://example.com/pixel" TargetMode="External"/><Relationship Id="r3" Type="oleObject" Target="embeddings/thing.bin"/></Relationships>',
        'word/embeddings/thing.bin': b'not-executed'}
    files.update(extra or {})
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,data in files.items():archive.writestr(name,data)
    return stream.getvalue()

def test_render_copy_preserves_document_and_image_removes_external_and_ole():
    original=package(); result=office_preview(original,'学习.docx')
    assert result['kind']=='office' and result['format']=='docx'
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(result['data_url'].split(',')[1]))) as archive:
        assert archive.read('word/document.xml') == b'<document><p>hello</p></document>'
        assert archive.read('word/media/image.png') == b'preserve-image'
        assert 'word/embeddings/thing.bin' not in archive.namelist()
        rels=archive.read('word/_rels/document.xml.rels')
        assert b'https:' not in rels and b'oleObject' not in rels and b'r1' in rels
    with zipfile.ZipFile(io.BytesIO(original)) as archive:assert 'word/embeddings/thing.bin' in archive.namelist()

@pytest.mark.parametrize('extra',[
    {'word/vbaProject.bin':b'macro'},
    {'word/document.xml':b'<!DOCTYPE x [<!ENTITY evil SYSTEM "file:///secret">]><document>&evil;</document>'},
    {'../outside':b'bad'},
])
def test_unsafe_document_is_rejected(extra):
    with pytest.raises(MediaFeatureError):office_preview(package(extra),'test.docx')

def test_svg_no_scripts_external_resources_or_css_fetch():
    data=b'<svg xmlns="http://www.w3.org/2000/svg"><script>evil()</script><image href="https://example.com/x"/><rect onload="evil()" style="fill:url(https://example.com/x)"/><style>@import url(x)</style><path d="M0 0"/></svg>'
    result=office_preview(package({'word/media/image.svg':data}),'test.docx')
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(result['data_url'].split(',')[1]))) as archive:
        svg=archive.read('word/media/image.svg')
        assert b'evil' not in svg and b'https:' not in svg and b'<path' in svg


@pytest.mark.parametrize('format,folder,body', [('docx', 'word', 'document.xml'), ('pptx', 'ppt', 'presentation.xml')])
def test_preview_removes_content_type_overrides_only_for_removed_parts(format, folder, body):
    from xml.etree import ElementTree as ET
    namespace = 'http://schemas.openxmlformats.org/package/2006/content-types'
    content = f'<Types xmlns="{namespace}"><Default Extension="bin" ContentType="application/octet-stream"/><Override PartName="/{folder}/{body}" ContentType="application/xml"/><Override PartName="/{folder}/embeddings/thing.bin" ContentType="application/octet-stream"/><Override PartName="/{folder}/media/image.png" ContentType="image/png"/></Types>'.encode()
    files = {'[Content_Types].xml': content, f'{folder}/{body}': b'<document/>', f'{folder}/embeddings/thing.bin': b'synthetic', f'{folder}/media/image.png': b'preserve-image'}
    source = io.BytesIO()
    with zipfile.ZipFile(source, 'w') as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    result = office_preview(source.getvalue(), 'test.' + format)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(result['data_url'].split(',')[1]))) as archive:
        root = ET.fromstring(archive.read('[Content_Types].xml'))
        overrides = [node.get('PartName').lstrip('/') for node in root if node.tag.endswith('Override')]
        assert overrides == [f'{folder}/{body}', f'{folder}/media/image.png']
        assert all(name in archive.namelist() for name in overrides)
        assert next(iter(root)).get('Extension') == 'bin'
    with zipfile.ZipFile(io.BytesIO(source.getvalue())) as archive:
        assert archive.read('[Content_Types].xml') == content
