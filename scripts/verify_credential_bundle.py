"""在真实冻结程序中验证本机凭据恢复，全部使用私有合成配置。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


def verify(executable):
    with tempfile.TemporaryDirectory(prefix='sjtu-bundle-credentials-') as temporary:
        private = Path(temporary).resolve()
        root = private / '中文 空格 凭据'
        initial = private / 'initial.json'
        subprocess.run([str(executable), '--version-compat-check', str(initial), '--root', str(root),
                        '--step', 'write'], check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if json.loads(initial.read_text(encoding='utf-8'))['probe_present'] is not True:
            raise RuntimeError('synthetic_seed_failed')
        directory = root / 'local-config'
        original = {p.name: p.read_bytes() for p in directory.iterdir()}
        def diagnose(name):
            output = private / (name + '.json')
            subprocess.run([str(executable), '--credential-storage-check', str(output), '--root', str(root)],
                           check=True, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            result = json.loads(output.read_text(encoding='utf-8'))
            if (result.get('frozen') is not True or result.get('production_read_only') is not True
                    or result.get('system_keychain_accessed') is not False
                    or result.get('isolated_self_test') != dict(explicit_retry=True, existing_entry_preserved=True,
                                                              missing_key_blocks_overwrite=True)):
                raise RuntimeError('frozen_credential_contract_failed')
            return result
        ready = diagnose('ready')
        if ready['production']['state'] != 'ready' or original != {p.name: p.read_bytes() for p in directory.iterdir()}:
            raise RuntimeError('existing_credentials_not_preserved')
        key = directory / 'credentials-v1.key'
        encrypted = directory / 'credentials-v1.bin'
        key.unlink()
        missing = diagnose('missing-key')
        if (missing['production'].get('error_code') != 'missing_key' or key.exists()
                or encrypted.read_bytes() != original[encrypted.name]):
            raise RuntimeError('missing_key_not_preserved')
        key.write_bytes(original[key.name])
        # POSIX 合成文件沿用原权限，Windows 不断言 0600。
        if os.name == 'posix':
            key.chmod(0o600)
        encrypted.write_bytes(b'synthetic-corrupt-ciphertext')
        corrupt = diagnose('corrupt')
        if (corrupt['production'].get('error_code') != 'invalid_data'
                or encrypted.read_bytes() != b'synthetic-corrupt-ciphertext'):
            raise RuntimeError('corrupt_credentials_not_preserved')
        return dict(ok=True, platform=ready['platform'], frozen=True, synthetic_only=True,
                    chinese_space_path=True, explicit_retry=True, existing_credentials_preserved=True,
                    missing_key_preserved=True, corrupt_credentials_preserved=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.executable.resolve(strict=True))
    except Exception:
        result = dict(ok=False, reason='frozen_credential_verification_failed')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
