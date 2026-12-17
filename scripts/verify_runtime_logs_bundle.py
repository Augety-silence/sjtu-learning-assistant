"""真实冻结 EXE 的本地日志导出门禁，仅使用临时合成资料。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


def verify(executable):
    with tempfile.TemporaryDirectory(prefix='sjtu-logs-') as temporary:
        root = Path(temporary).resolve()
        profile = root / '中文 空格 日志'
        logs = profile / 'version-profiles' / '2.1' / 'logs'
        logs.mkdir(parents=True)
        desktop = b'2026-12-17 12:00:00,000 ERROR desktop_app: private-learning-content api_key=private-secret\n'
        (logs / "desktop.log").write_bytes(desktop)
        original = b'123 startup_failure stage=version_runtime error_type=PermissionError\nprivate-learning-content api_key=private-secret\n'
        (logs / 'startup.log').write_bytes(original)
        local = root / '本机 数据'
        shared_logs = local / 'SJTU Learning Assistant' / 'logs'
        shared_logs.mkdir(parents=True)
        (shared_logs / 'startup.log').write_bytes(original)
        env = dict(os.environ, SJTU_APP_SUPPORT_DIR=str(profile), SJTU_VERSION_ROOT=str(profile), LOCALAPPDATA=str(local))
        output = root / '运行日志.zip'
        subprocess.run([str(executable.resolve()), '--export-runtime-logs', str(output)], env=env,
                       check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with zipfile.ZipFile(output) as archive:
            assert archive.testzip() is None
            payload = b'\n'.join(archive.read(name) for name in archive.namelist())
            assert b'PermissionError' in archive.read('logs/startup.log')
            assert b'desktop_app' in archive.read('logs/desktop.log')
            assert b'private-secret' not in payload and b'private-learning-content' not in payload
            assert json.loads(archive.read('app_info.json'))['frozen'] is True
        assert (logs / 'startup.log').read_bytes() == original
        assert (logs / 'desktop.log').read_bytes() == desktop
        assert (shared_logs / 'startup.log').read_bytes() == original
        return dict(status='passed', frozen_export=True, chinese_space_path=True,
                    source_logs_preserved=True, private_content_excluded=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = verify(args.executable)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(result, ensure_ascii=False) + '\n').encode('utf-8'))
