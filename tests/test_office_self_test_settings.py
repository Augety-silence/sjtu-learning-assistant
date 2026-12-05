import json

import pytest

from sjtu_learning_assistant import __version__
from sjtu_learning_assistant.office_output_self_test import _settings_path
from sjtu_learning_assistant.version_profiles import VersionProfileError, version_line


def test_self_test_uses_current_version_without_active_profile(tmp_path):
    assert _settings_path(tmp_path) == tmp_path / 'version-profiles' / version_line(__version__) / 'settings.json'


def test_self_test_uses_actual_active_profile_before_version_replacement(tmp_path):
    profiles = tmp_path / 'version-profiles'
    profiles.mkdir()
    (profiles / 'active.json').write_text(json.dumps({'line': '2.1', 'version': '2.1.2'}))
    assert _settings_path(tmp_path) == profiles / '2.1/settings.json'


@pytest.mark.parametrize('line', ['../../outside', None, 2.1, '2.1.2'])
def test_self_test_rejects_invalid_active_profile(tmp_path, line):
    profiles = tmp_path / 'version-profiles'
    profiles.mkdir()
    (profiles / 'active.json').write_text(json.dumps({'line': line}))
    with pytest.raises(VersionProfileError):
        _settings_path(tmp_path)
