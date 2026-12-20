"""实际Windows ACL/POSIX模式保护；不操作真实用户配置。"""
import os
import stat

import pytest

from scripts import verify_ordinary_language_suite as suite
from sjtu_learning_assistant import evidence_privacy as privacy


def test_evidence_written_and_atomically_replaced_with_actual_private_permissions(tmp_path):
    root=tmp_path/'evidence'
    suite.save(root,'trace.json',dict(value='synthetic-first'))
    suite.save(root,'trace.json',dict(value='synthetic-second'))
    assert 'synthetic-second' in (root/'trace.json').read_text()
    assert privacy.evidence_privacy(root)['private'] is True
    assert privacy.evidence_privacy(root/'trace.json')['private'] is True
    if os.name=='posix':
        assert stat.S_IMODE(root.stat().st_mode)==0o700
        assert stat.S_IMODE((root/'trace.json').stat().st_mode)==0o600
    assert not list(root.glob('.suite-*'))


def test_privacy_failure_keeps_original_evidence_and_writes_no_payload(tmp_path,monkeypatch):
    root=tmp_path/'evidence';suite.save(root,'trace.json',dict(value='synthetic-retained'))
    before=(root/'trace.json').read_bytes()
    def deny(_):raise privacy.EvidencePrivacyError()
    monkeypatch.setattr(privacy,'private_evidence_file',deny)
    with pytest.raises(suite.Incomplete):suite.save(root,'trace.json',dict(value='synthetic-new'))
    assert (root/'trace.json').read_bytes()==before and not list(root.glob('.suite-*'))
    with pytest.raises(suite.Incomplete):suite.save(root,'exclusive.json',dict(value='synthetic-new'),exclusive=True)
    assert not (root/'exclusive.json').exists()


def test_cli_does_not_request_application_data_when_private_folder_cannot_be_created(tmp_path,monkeypatch):
    calls=[]
    def deny(_):raise privacy.EvidencePrivacyError()
    monkeypatch.setattr(privacy,'private_evidence_directory',deny)
    monkeypatch.setattr(suite.subprocess,'run',lambda *args,**kwargs:calls.append(args))
    with pytest.raises(suite.Incomplete):suite.OrdinaryCLI(tmp_path,'synthetic-session')('session',tmp_path/'trace')
    assert calls==[]


@pytest.mark.skipif(os.name!='posix',reason='POSIX目标与祖先链接检查。')
def test_evidence_directory_rejects_linked_ancestor_without_touching_target(tmp_path):
    outside=tmp_path/'outside';outside.mkdir();(tmp_path/'linked').symlink_to(outside,target_is_directory=True)
    with pytest.raises(suite.Incomplete):suite.save(tmp_path/'linked'/'nested','trace.json',dict(value='synthetic'))
    assert list(outside.iterdir())==[]


@pytest.mark.skipif(os.name!='nt',reason='在实际Windows上验证DACL，POSIX mode不是Windows安全断言。')
def test_native_windows_restricts_broad_parent_inheritance_and_reports_real_acl(tmp_path):
    parent=tmp_path/'broad-parent';parent.mkdir()
    # WD=Everyone；只对合成临时目录构造宽泛父ACL，验证私有子证据不会继承。
    privacy._windows_set_descriptor(parent,'D:P(A;OICI;FA;;;WD)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)')
    root=parent/'evidence';root.mkdir()
    assert privacy.evidence_privacy(root)['private'] is False
    suite.save(root,'trace.json',dict(value='synthetic'))
    for path in (root,root/'trace.json'):
        report=privacy.evidence_privacy(path)
        assert report['mechanism']=='windows_acl' and report['private'] is True
        assert report['protected_dacl'] is True and report['current_user_full_access'] is True
        assert 'mode' not in report and 'sid' not in report
        with privacy._windows_descriptor(path) as (adv,kernel,owner,acl,descriptor):
            import ctypes
            from ctypes import wintypes
            current=privacy._current_user_sid(adv,kernel)
            masks=[]
            for index in range(wintypes.WORD.from_address(acl.value+4).value):
                ace=ctypes.c_void_p();assert adv.GetAce(acl,index,ctypes.byref(ace))
                if privacy._sid_text(adv,kernel,ace.value+8)==current:
                    masks.append(wintypes.DWORD.from_address(ace.value+4).value)
            assert masks==[0x1F01FF]
    # 真正扩大文件ACL后，读取实际ACL必须发现失去私有保障；再次save可恢复。
    privacy._windows_set_descriptor(root/'trace.json','D:P(A;;FA;;;WD)(A;;FA;;;SY)(A;;FA;;;BA)')
    assert privacy.evidence_privacy(root/'trace.json')['private'] is False
    suite.save(root,'trace.json',dict(value='synthetic-recovered'))
    assert privacy.evidence_privacy(root/'trace.json')['private'] is True
