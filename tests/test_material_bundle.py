from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

from desktop_app import DesktopBridge
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.material_bundle import MaterialBundleError, _portable_part, export_material_bundle


def test_bundle_preserves_folders_bytes_and_deduplicates_sources(tmp_path):
    root = tmp_path / "课程"
    first = root / "数据结构" / "第一章" / "课件.pdf"
    second = root / "算法" / "课件.pdf"
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    files = {"first": first, "second": second}
    resolver = Mock(side_effect=files.__getitem__)
    target = tmp_path / "资料.zip"
    result = export_material_bundle(["first", "second", "first"], str(target),
                                    archive_root=root, resolve_file=resolver)
    assert result["status"] == "saved"
    assert result["file_count"] == 2
    assert resolver.call_count == 2
    assert str(tmp_path) not in str(result)
    with ZipFile(target) as bundle:
        assert bundle.read("数据结构/第一章/课件.pdf") == b"first"
        assert bundle.read("算法/课件.pdf") == b"second"


def test_partial_failure_keeps_old_destination_and_removes_temporary(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    file = root / "first.pdf"
    file.write_bytes(b"first")
    target = tmp_path / "资料.zip"
    target.write_bytes(b"previous-download")
    resolver = Mock(side_effect=[file, OSError("offline")])
    with pytest.raises(OSError):
        export_material_bundle(["first", "second"], str(target), archive_root=root, resolve_file=resolver)
    assert target.read_bytes() == b"previous-download"
    assert not list(tmp_path.glob(".课件打包-*"))


def test_portable_names_do_not_overwrite_case_or_normalization_collisions(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    files = []
    for name in ("file-1.pdf", "file-2.pdf", "file-3.pdf", "file-4.pdf", "file-5.pdf"):
        file = root / name
        file.write_bytes(name.encode())
        files.append(file)
    target = tmp_path / "bundle.zip"
    with patch("sjtu_learning_assistant.material_bundle._portable_part",
               side_effect=["a.pdf", "A.pdf", "a_.pdf", "a_.pdf", "_CON.pdf"]):
        export_material_bundle([str(i) for i in range(5)], str(target), archive_root=root,
                               resolve_file=lambda source: files[int(source)])
    with ZipFile(target) as bundle:
        assert bundle.namelist() == ["a.pdf", "A (2).pdf", "a_.pdf", "a_ (2).pdf", "_CON.pdf"]
        assert len(set(name.casefold() for name in bundle.namelist())) == 5
    assert _portable_part("a?.pdf") == "a_.pdf"
    assert _portable_part("a*.pdf") == "a_.pdf"
    assert _portable_part("CON.pdf") == "_CON.pdf"


def test_archive_escape_and_destination_symlink_are_rejected(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"private")
    target = tmp_path / "bundle.zip"
    with pytest.raises(ValueError):
        export_material_bundle(["outside"], str(target), archive_root=root, resolve_file=lambda _: outside)
    assert not target.exists()
    try:
        target.symlink_to(outside)
    except OSError:
        pytest.skip("当前系统未授予创建符号链接权限")
    with pytest.raises(MaterialBundleError):
        export_material_bundle(["outside"], str(target), archive_root=root, resolve_file=lambda _: outside)
    assert outside.read_bytes() == b"private"


def test_bundle_cannot_overwrite_selected_file(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    file = root / "课件.zip"
    file.write_bytes(b"original")
    with pytest.raises(MaterialBundleError):
        export_material_bundle(["file"], str(file), archive_root=root, resolve_file=lambda _: file)
    assert file.read_bytes() == b"original"


def test_service_reuses_validated_missing_material_download(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    file = root / "课件.pdf"
    file.write_bytes(b"course")
    service = DashboardService(SimpleNamespace(), archive_root=root)
    service._resolve_ai_course_file = Mock(return_value=file)
    result = service.download_material_bundle(["id"], str(tmp_path / "bundle.zip"))
    assert result["file_count"] == 1
    service._resolve_ai_course_file.assert_called_once_with("id")


def test_first_download_can_create_archive_before_packing(tmp_path):
    root = tmp_path / "尚未创建的归档"
    assert not root.exists()

    def download_and_resolve(source_id):
        assert source_id == "new-file"
        path = root / "数据结构" / "课件.pdf"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"first-download")
        return path

    target = tmp_path / "资料.zip"
    result = export_material_bundle(["new-file"], str(target), archive_root=root,
                                    resolve_file=download_and_resolve)
    assert result["file_count"] == 1
    with ZipFile(target) as bundle:
        assert bundle.read("数据结构/课件.pdf") == b"first-download"


def test_bridge_cancel_keeps_selection_and_does_not_download():
    service = SimpleNamespace(download_material_bundle=Mock())
    bridge = DesktopBridge(service, save_file_picker=lambda _: None)
    selection = ["one", "two"]
    result = bridge.invoke("material_download_bundle", {"source_ids": selection})
    assert result == {"ok": True, "data": {"status": "cancelled"}}
    assert selection == ["one", "two"]
    service.download_material_bundle.assert_not_called()


@pytest.mark.parametrize("payload", ({"source_ids": []}, {"source_ids": "all"},
                         {"source_ids": [None]}, {"source_ids": [""]},
                         {"source_ids": ["one"], "destination": "/tmp/x"}))
def test_bridge_validates_before_save_picker(payload):
    picker = Mock()
    service = SimpleNamespace(download_material_bundle=Mock())
    result = DesktopBridge(service, save_file_picker=picker).invoke("material_download_bundle", payload)
    assert result["ok"] is False
    picker.assert_not_called()
    service.download_material_bundle.assert_not_called()


def test_bridge_exports_deduplicated_ids_once_with_zip_suffix(tmp_path):
    service = SimpleNamespace(download_material_bundle=Mock(return_value={"status": "saved", "file_count": 2}))
    picker = Mock(return_value=str(tmp_path / "课件"))
    result = DesktopBridge(service, save_file_picker=picker).invoke(
        "material_download_bundle", {"source_ids": ["one", "two", "one"]})
    assert result["ok"] is True
    service.download_material_bundle.assert_called_once_with(["one", "two"], str(tmp_path / "课件.zip"))
    assert picker.call_count == 1
