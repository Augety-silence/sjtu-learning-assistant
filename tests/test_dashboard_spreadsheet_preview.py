"""课程 XLSX 使用现有富预览，同时保留有界读取和 Markdown 恢复。"""
import io
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from openpyxl import Workbook

from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService, NotFoundError


def workbook():
    book = Workbook()
    sheet = book.active
    sheet.title = '成绩'
    sheet.append(['科目', '分数'])
    sheet.append(['数学', 90])
    sheet.append(['合计', '=SUM(B2:B2)'])
    sheet.freeze_panes = 'B2'
    book.create_sheet('备注').append(['保留第二工作表'])
    stream = io.BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def service(tmp_path, payload=None, markdown=True):
    result = DashboardService.__new__(DashboardService)
    result.media_features = SimpleNamespace(limits=SimpleNamespace(max_file_size=1024 * 1024))
    record = SimpleNamespace(display_name='成绩.XLSX', filename='成绩.xlsx', content_type=None,
                             cloud_path=None, cloud_size=None)
    result._material_record = lambda _: record
    md = tmp_path / 'fallback.md'
    md.write_text('# 历史 Markdown', encoding='utf-8')
    result._temporary_markdown_path = lambda _: md if markdown else None
    local = tmp_path / 'original.xlsx'
    if payload is None:
        result._resolve_local_file = Mock(side_effect=NotFoundError('不可用'))
    else:
        local.write_bytes(payload)
        result._resolve_local_file = Mock(return_value=local)
    return result, record, local


def assert_workbook(result):
    assert result['kind'] == 'spreadsheet'
    assert result['format'] == 'xlsx'
    assert result['name'] == '成绩.XLSX'
    assert [sheet['name'] for sheet in result['sheets']] == ['成绩', '备注']
    assert result['sheets'][0]['rows'][1] == ['数学', '90']
    assert result['sheets'][0]['rows'][2][1] == '=SUM(B2:B2)'
    assert result['sheets'][0]['frozen_rows'] == 1
    assert result['formula_count'] == 1
    assert 'text' not in result and 'cloud_path' not in result


def test_local_workbook_preferred_to_markdown_without_changing_original(tmp_path):
    payload = workbook()
    dashboard, _, local = service(tmp_path, payload)
    assert_workbook(dashboard.material_preview('fixture'))
    assert local.read_bytes() == payload


def test_cloud_workbook_uses_verified_stream_and_closes_provider(tmp_path):
    payload = workbook()
    dashboard, record, _ = service(tmp_path)
    record.cloud_path = 'fixture/original.xlsx'
    record.cloud_size = len(payload)
    provider = SimpleNamespace(
        get_info=Mock(return_value=SimpleNamespace(is_directory=False, size=len(payload))),
        download_stream=Mock(return_value=iter((payload[:50], payload[50:]))), close=Mock())
    dashboard._cloud_segments = lambda path: tuple(path.split('/'))
    dashboard._cloud_provider = lambda: closing(provider)
    assert_workbook(dashboard.material_preview('fixture'))
    provider.close.assert_called_once()


def test_missing_original_keeps_markdown_fallback(tmp_path):
    dashboard, _, _ = service(tmp_path)
    result = dashboard.material_preview('fixture')
    assert result == {'kind': 'text', 'name': '成绩.XLSX · MD', 'text': '# 历史 Markdown'}


def test_size_failure_does_not_hide_behind_markdown(tmp_path):
    dashboard, _, local = service(tmp_path, workbook())
    dashboard.media_features.limits.max_file_size = local.stat().st_size - 1
    with pytest.raises(DashboardError, match='不适合媒体处理'):
        dashboard.material_preview('fixture')


def test_invalid_workbook_returns_controlled_error(tmp_path):
    dashboard, _, _ = service(tmp_path, b'not-an-office-package')
    with pytest.raises(DashboardError):
        dashboard.material_preview('fixture')
