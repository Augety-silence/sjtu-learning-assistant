import json
import os
import shutil
from pathlib import Path
import pytest
from sjtu_learning_assistant.desktop_web_storage import desktop_store_identity, PROFILE_NAME


def test_fresh_profiles_are_isolated_and_restarts_preserve_identity(tmp_path):
    one, two = tmp_path/'one', tmp_path/'two'
    first = desktop_store_identity(one)
    second = desktop_store_identity(two)
    assert first and second and first != second
    assert desktop_store_identity(one) == first
    assert desktop_store_identity(two) == second
    if os.name != "nt":
        assert (one/PROFILE_NAME).stat().st_mode & 0o777 == 0o600


def test_removing_test_profile_creates_new_blank_store(tmp_path):
    root=tmp_path/'profile'
    first=desktop_store_identity(root)
    shutil.rmtree(root)
    assert desktop_store_identity(root) != first


def test_existing_history_keeps_original_store_and_files(tmp_path):
    root=tmp_path/'profile';database=root/'data'/'app.db'
    database.parent.mkdir(parents=True);database.write_bytes(b'old history')
    assert desktop_store_identity(root) is None
    assert desktop_store_identity(root) is None
    assert database.read_bytes()==b'old history'
    assert json.loads((root/PROFILE_NAME).read_text())['store']=='legacy'


@pytest.mark.parametrize('value',[{},[],{'version':2,'store':'legacy'},{'version':1,'store':None},{'version':1,'store':'invalid'}, {'version':1,'store':'legacy','other':True}])
def test_malformed_marker_is_preserved_and_rejected(tmp_path,value):
    marker=tmp_path/PROFILE_NAME;marker.write_text(json.dumps(value))
    before=marker.read_bytes()
    with pytest.raises(ValueError):desktop_store_identity(tmp_path)
    assert marker.read_bytes()==before


def test_symlink_marker_does_not_read_or_write_foreign_file(tmp_path):
    foreign=tmp_path/'foreign';foreign.write_text('untouched')
    (tmp_path/PROFILE_NAME).symlink_to(foreign)
    with pytest.raises(ValueError):desktop_store_identity(tmp_path)
    assert foreign.read_text()=='untouched'
