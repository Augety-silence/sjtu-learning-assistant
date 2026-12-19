"""临时版本必须同时具有双端原生证据及正确包摘要。"""
import hashlib
import json

import pytest

from scripts.collect_campus_window_preview import ASSETS, collect


def candidates(root):
    root.mkdir()
    for name in ('campus-popup-source.json', 'campus-popup-frozen.json',
                 'windows-normal-startup.json', 'windows-setup-native.json'):
        (root / name).write_text(json.dumps({'ok': True, 'checks': {'native': True}}))
    for name in ('windows-campus-source-result.json', 'windows-campus-native-report.json'):
        (root / name).write_text(json.dumps({'result': 'passed', 'checks': {'native': True}}))
    for name in ASSETS:
        data = b'x' * 1_000_000
        (root / name).write_bytes(data)
        (root / (name + '.sha256')).write_text(hashlib.sha256(data).hexdigest() + '  ' + name + '\n')


def test_collect_requires_both_platforms_and_keeps_verified_assets(tmp_path):
    root = tmp_path / 'candidates'; output = tmp_path / 'release'
    candidates(root)
    collect(root, output)
    assert set(path.name for path in output.iterdir()) == set(ASSETS) | {name + '.sha256' for name in ASSETS} | {'native-verification.json'}


@pytest.mark.parametrize('fault', ['mac_failure', 'windows_failure', 'missing_setup', 'checksum', 'duplicate'])
def test_failed_missing_or_corrupt_candidate_never_produces_release(tmp_path, fault):
    root = tmp_path / 'candidates'; output = tmp_path / 'release'
    candidates(root)
    if fault == 'mac_failure': (root / 'campus-popup-frozen.json').write_text('{"ok":false}')
    elif fault == 'windows_failure': (root / 'windows-campus-source-result.json').write_text('{"result":"failed"}')
    elif fault == 'missing_setup': (root / ASSETS[0]).unlink()
    elif fault == 'checksum': (root / (ASSETS[0] + '.sha256')).write_text('0' * 64 + '  ' + ASSETS[0])
    else:
        (root / 'duplicate').mkdir()
        (root / 'duplicate' / ASSETS[0]).write_bytes(b'x')
    with pytest.raises(ValueError): collect(root, output)
    assert not output.exists()
