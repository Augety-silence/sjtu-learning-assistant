"""独立 Medium 源码校园宿主诊断；不替代高权限自检或 Release 门禁。"""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import verify_windows_medium_startup as medium
from sjtu_learning_assistant import windows_campus_self_test as source

CHECK = 'windows_source_medium_diagnostic'
MAX_REPORT = 64 * 1024
TOKEN_FILE = 'source-worker-token.json'
SOURCE_FILE = 'source-result.json'
WORKER_FILE = 'source-worker-result.json'
REASONS = frozenset({'ok', 'check_failed', 'unsupported_platform', 'native_startup_failed',
    'navigation_failed', 'cookie_failed', 'mount_failed', 'shutdown_failed', 'timeout'})
STAGES = source.DIAGNOSTIC_STAGES | {'environment', 'token', 'spawn', 'worker', 'policy', 'source', 'bootstrap'}
CODES = REASONS | {'unsupported_environment', 'invalid_output', 'invalid_report', 'report_unavailable',
    'existing_debug_policy', 'policy_changed', 'worker_token_readback_mismatch', 'worker_failed',
    'children_still_active', 'parent_security_changed', 'cleanup_failed', 'unexpected_failure',
    'not_started', 'not_medium_non_admin', 'bootstrap_failed', 'early_exit_without_report'}
BOOTSTRAP_ERRORS = {'ImportError', 'ModuleNotFoundError', 'SyntaxError', 'FileNotFoundError', 'OSError',
    'RuntimeError', 'ValueError', 'TypeError', 'AttributeError', 'KeyError', 'SystemExit', 'MediumError', 'Exception'}
TOKEN_FIELDS = {'elevated', 'integrity_rid', 'admin_enabled', 'elevation_type', 'session_id',
                'logon_sid_enabled', 'authentication_sha256'}


def require(value, stage='worker', code='invalid_report'):
    if not value:
        raise medium.MediumError(stage, code)


def base_report():
    return dict(schema_version=1, check=CHECK, ok=False, real_user_account=False, release_proof=False,
                synthetic_only=True, stage='environment', code='not_started')


def validate_token(value):
    medium.require_medium(value)
    require(not set(value) - TOKEN_FIELDS, 'token')
    for key in ('elevation_type', 'session_id'):
        if key in value:
            require(type(value[key]) is int and value[key] >= 0, 'token')
    if 'logon_sid_enabled' in value:
        require(type(value['logon_sid_enabled']) is bool, 'token')
    if 'authentication_sha256' in value:
        require(type(value['authentication_sha256']) is str
                and re.fullmatch('[0-9a-f]{64}', value['authentication_sha256']) is not None, 'token')
    return value


def validate_source(value):
    require(type(value) is dict and set(value) == {'schema_version', 'result', 'reason', 'renderer',
            'synthetic_only', 'checks', 'diagnostics'})
    require(type(value['schema_version']) is int and value['schema_version'] == 2
            and value['synthetic_only'] is True and value['renderer'] == 'edgechromium')
    checks, diagnostics = value['checks'], value['diagnostics']
    require(type(checks) is dict and set(checks) == set(source.CHECK_NAMES)
            and all(type(flag) is bool for flag in checks.values()))
    require(type(diagnostics) is dict and set(diagnostics) == {'stage', 'failure_stage', 'error_type',
            'worker_entered', 'host_resolved', 'ui_requested', 'ui_completed'})
    require(type(diagnostics['stage']) is str and diagnostics['stage'] in source.DIAGNOSTIC_STAGES
            and type(diagnostics['failure_stage']) is str
            and diagnostics['failure_stage'] in source.DIAGNOSTIC_STAGES | {'none'}
            and type(diagnostics['error_type']) is str and diagnostics['error_type'] in source.ERROR_TYPES)
    require(all(type(diagnostics[key]) is bool for key in ('worker_entered', 'host_resolved')))
    require(all(type(diagnostics[key]) is int and 0 <= diagnostics[key] <= 10000
                for key in ('ui_requested', 'ui_completed'))
            and diagnostics['ui_completed'] <= diagnostics['ui_requested'])
    require(type(value['reason']) is str and value['reason'] in REASONS
            and value['result'] in ('passed', 'failed'))
    passed = value['reason'] == 'ok' and all(checks.values())
    require((value['result'] == 'passed') == passed)
    if passed:
        require(diagnostics['stage'] == 'complete' and diagnostics['failure_stage'] == 'none'
                and diagnostics['error_type'] == 'none' and diagnostics['worker_entered'] is True
                and diagnostics['host_resolved'] is True
                and diagnostics['ui_requested'] == diagnostics['ui_completed'])
    return value


def read_private_json(path, private):
    """按原始 UTF-8 字节校验；不接受链接、超长报告或读取期间变化。"""
    require(path.parent == private and not private.is_symlink())
    try:
        before = path.lstat()
        require(stat.S_ISREG(before.st_mode) and not path.is_symlink()
                and not getattr(before, 'st_file_attributes', 0) & 0x400
                and 0 < before.st_size <= MAX_REPORT)
        with path.open('rb') as stream:
            opened = os.fstat(stream.fileno())
            raw = stream.read(MAX_REPORT + 1)
        signature = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
        require(signature(before) == signature(opened) == signature(path.lstat())
                and len(raw) == before.st_size and len(raw) <= MAX_REPORT)
        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                require(key not in result)
                result[key] = value
            return result
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs), hashlib.sha256(raw).hexdigest()
    except (OSError, UnicodeError, ValueError):
        raise medium.MediumError('worker', 'report_unavailable') from None


def write_json(path, value):
    # 明确 UTF-8 + LF，不依赖 Windows 文本模式的换行转换。
    with path.open('xb') as stream:
        stream.write(json.dumps(value, ensure_ascii=True, sort_keys=True).encode('utf-8') + b'\n')


def set_failure(report, error, *, cleanup=False):
    info = medium.safe_error_info(error)
    stage = getattr(error, 'stage', 'cleanup' if cleanup else 'environment')
    code = getattr(error, 'code', 'cleanup_failed' if cleanup else 'unexpected_failure')
    stage = stage if type(stage) is str and stage in STAGES else 'cleanup' if cleanup else 'environment'
    code = code if type(code) is str and code in CODES else 'cleanup_failed' if cleanup else 'unexpected_failure'
    if cleanup:
        report.update({('cleanup_' + key): value for key, value in info.items()})
        report['cleanup_failed'] = True
    if report.get('ok') is True or report.get('code') == 'not_started':
        report.update(stage=stage, code=code, **info)
    report['ok'] = False


def validate_attestation(value, *, final=False):
    keys = set(base_report()) | {'worker_token', 'policy_absent'}
    if final:
        keys |= {'worker_token_after', 'policy_unchanged', 'source_returncode', 'error_type', 'winerror'}
    require(type(value) is dict and not set(value) - keys and set(base_report()) <= set(value)
            and value['check'] == CHECK and type(value['schema_version']) is int and value['schema_version'] == 1
            and value['real_user_account'] is False and value['release_proof'] is False
            and value['synthetic_only'] is True and type(value['ok']) is bool
            and type(value['stage']) is str and value['stage'] in STAGES
            and type(value['code']) is str and value['code'] in CODES
            and type(value.get('policy_absent')) is bool)
    validate_token(value.get('worker_token'))
    if final:
        validate_token(value.get('worker_token_after'))
        require(type(value.get('policy_unchanged')) is bool)
        if 'source_returncode' in value:
            require(type(value['source_returncode']) is int and value['source_returncode'] in (0, 1, 2))
        if 'error_type' in value:
            require(type(value['error_type']) is str and value['error_type'] in {'PermissionError', 'OSError', 'TimeoutError', 'RuntimeError',
                    'ValueError', 'TypeError', 'KeyError', 'FileNotFoundError', 'GateError', 'MediumError', 'Exception'})
        if 'winerror' in value:
            require(type(value['winerror']) is int)
        if value['ok']:
            require(value['stage'] == 'complete' and value['code'] == 'ok' and value['policy_absent'] is True
                    and value['policy_unchanged'] is True and value.get('source_returncode') == 0
                    and value['worker_token'] == value['worker_token_after'])
    return value


def run_worker(output, *, api=None, source_runner=None):
    private = output.parent
    api = api or medium.WindowsAPI()
    report = base_report()
    report.update(policy_absent=False, policy_unchanged=False)
    before_policy = medium.policy_snapshot()
    try:
        require(not before_policy, 'policy', 'existing_debug_policy')
        token = validate_token(api.process_state(api.kernel.GetCurrentProcess()))
        report.update(worker_token=token, policy_absent=True)
        early = base_report()
        early.update(stage='worker', code='worker_failed', worker_token=token, policy_absent=True)
        write_json(private / TOKEN_FILE, early)
        runner = source_runner or source.run_self_test
        # 原生库可能把异常正文写到控制台；只保留独立验证过的 schema 2 报告。
        with open(os.devnull, 'w', encoding='utf-8') as sink, redirect_stdout(sink), redirect_stderr(sink):
            report['source_returncode'] = runner(private / SOURCE_FILE)
        require(type(report['source_returncode']) is int and report['source_returncode'] in (0, 1, 2))
        value, _ = read_private_json(private / SOURCE_FILE, private)
        validate_source(value)
        stage = value['diagnostics']['failure_stage']
        require(value['result'] == 'passed', stage if stage != 'none' else 'source', value['reason'])
        require(report['source_returncode'] == 0, 'worker', 'worker_failed')
        report.update(ok=True, stage='complete', code='ok')
    except Exception as error:
        set_failure(report, error)
    finally:
        try:
            after = validate_token(api.process_state(api.kernel.GetCurrentProcess()))
            report['worker_token_after'] = after
            require(after == report.get('worker_token'), 'token', 'worker_token_readback_mismatch')
        except Exception as error:
            set_failure(report, error, cleanup=True)
        try:
            after_policy = medium.policy_snapshot()
            report.update(policy_unchanged=before_policy == after_policy,
                          policy_absent=not before_policy and not after_policy)
            require(report['policy_unchanged'], 'policy', 'policy_changed')
        except Exception as error:
            set_failure(report, error, cleanup=True)
    # 只输出已列举的字段；源报告由父进程单独校验。
    report.pop('cleanup_failed', None)
    for key in tuple(report):
        if key.startswith('cleanup_'):
            report.pop(key)
    write_json(output, report)
    return 0 if report['ok'] else 2


def same_directory(left, right):
    try:
        return left.is_dir() and right.is_dir() and os.path.samefile(left, right)
    except OSError:
        return False


def failed_final(value):
    allowed = set(base_report()) | {'error_type', 'winerror', 'policy_absent', 'policy_unchanged',
                                   'worker_token', 'worker_token_after', 'source_returncode'}
    require(type(value) is dict and not set(value) - allowed and set(base_report()) <= set(value)
        and value['ok'] is False and value['check'] == CHECK and type(value['schema_version']) is int and value['schema_version'] == 1
        and value['release_proof'] is False and value['real_user_account'] is False
        and value['synthetic_only'] is True and type(value['stage']) is str and value['stage'] in STAGES
        and type(value['code']) is str and value['code'] in CODES)
    result = dict(stage=value['stage'], code=value['code'])
    if 'error_type' in value:
        require(type(value['error_type']) is str and value['error_type'] in BOOTSTRAP_ERRORS)
        result['error_type'] = value['error_type']
    if 'winerror' in value:
        require(type(value['winerror']) is int)
        result['winerror'] = value['winerror']
    return result


def worker_command(output):
    require(output.parent.is_dir(), 'environment', 'invalid_output')
    wrapper = '''import json, os, runpy, sys
script = sys.argv.pop(1)
output = sys.argv[sys.argv.index('--output') + 1]
def failure(error, code):
    allowed = {'ImportError','ModuleNotFoundError','SyntaxError','FileNotFoundError','OSError','RuntimeError',
               'ValueError','TypeError','AttributeError','KeyError','SystemExit','Exception'}
    name = type(error).__name__
    value = dict(schema_version=1, check='windows_source_medium_diagnostic', ok=False,
        real_user_account=False, release_proof=False, synthetic_only=True, stage='bootstrap', code=code,
        error_type=name if name in allowed else 'Exception')
    try:
        with open(output, 'x', encoding='utf-8', newline='\\n') as stream:
            json.dump(value, stream, ensure_ascii=True, sort_keys=True)
            stream.write('\\n')
    except OSError:
        pass
try:
    runpy.run_path(script, run_name='__main__')
except SystemExit as error:
    if not os.path.isfile(output):
        failure(error, 'early_exit_without_report')
        raise SystemExit(2)
    raise
except BaseException as error:
    failure(error, 'bootstrap_failed')
    raise SystemExit(2)
'''
    return [sys.executable, '-c', wrapper, str(Path(__file__).resolve()), '--worker', '--output', str(output)]


def controller(private):
    report = base_report()
    report.update(owned_worker_tree_reaped=False, children_exited_before_cleanup=False,
        token_handle_closed=False, parent_security_unchanged=False, controller_policy_unchanged=False,
        policy_absent=False, private_directory_user_modify_granted=False, private_integrity_medium_set=False)
    api, worker, token, before_security = None, None, None, None
    before_policy = None
    try:
        api = medium.WindowsAPI()
        before_security = api.process_security(api.kernel.GetCurrentProcess())
        before_policy = medium.policy_snapshot()
        require(not before_policy, 'policy', 'existing_debug_policy')
        token, method, evidence = api.medium_token()
        require(method in ('linked', 'restricted'), 'token')
        security = evidence.get('new_after', {})
        report.update(token_method=method, source_security_unchanged=evidence.get('source_unchanged') is True,
            new_token_owner_is_user=security.get('owner_is_user') is True,
            new_token_default_dacl_null=security.get('default_dacl_null') is True,
            new_token_default_dacl_user_generic_all=security.get('default_dacl_user_generic_all') is True,
            default_dacl_normalized=evidence.get('normalization_applied') is True)
        ready = method == 'linked' or (report['default_dacl_normalized'] and report['new_token_owner_is_user']
            and (report['new_token_default_dacl_null'] or report['new_token_default_dacl_user_generic_all']))
        require(report['source_security_unchanged'] and ready, 'token')
        api.grant_private_directory(token, private)
        report['private_directory_user_modify_granted'] = True
        subprocess.run(['icacls.exe', str(private), '/setintegritylevel', '(OI)(CI)M', '/Q'],
                       check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        report['private_integrity_medium_set'] = True
        env = medium.normal.isolated_environment(private, private / 'unused-profile', medium.normal.reserve_port())
        env.pop('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', None)
        env['GITHUB_ACTIONS'] = 'true'
        worker = medium.OwnedMediumWorker(api, token, worker_command(private / WORKER_FILE), env, private)
        report['controller_worker_token'] = validate_token(api.process_state(worker.info.process))
        report['worker_exit_code'] = worker.wait()  # 原生硬等待上限125秒。
        require(type(report['worker_exit_code']) is int and 0 <= report['worker_exit_code'] <= 0xFFFFFFFF)
        count = medium.normal.JOBACCOUNTING()
        require(api.kernel.QueryInformationJobObject(worker.job, 1, ctypes.byref(count), ctypes.sizeof(count), None),
                'cleanup', 'cleanup_failed')
        report['active_processes_before_cleanup'] = int(count.active)
        report['children_exited_before_cleanup'] = count.active == 0
        final, _ = read_private_json(private / WORKER_FILE, private)
        if type(final) is dict and final.get('ok') is False:
            report['worker_failure'] = failed_final(final)
            set_failure(report, medium.MediumError(report['worker_failure']['stage'], report['worker_failure']['code']))
        early, _ = read_private_json(private / TOKEN_FILE, private)
        validate_attestation(early)
        report['worker_token'] = early['worker_token']
        require(report['worker_token'] == report['controller_worker_token'], 'token', 'worker_token_readback_mismatch')
        validate_attestation(final, final=True)
        report['worker_token_after'] = final['worker_token_after']
        require(final['worker_token'] == report['worker_token'] == final['worker_token_after'],
                'token', 'worker_token_readback_mismatch')
        report.update(worker_policy_unchanged=final['policy_unchanged'], worker_policy_absent=final['policy_absent'])
        require(final['policy_absent'] and final['policy_unchanged'], 'policy', 'policy_changed')
        require(final['ok'], final['stage'], final['code'])
        require(report['worker_exit_code'] == 0, 'worker', 'worker_failed')
        require(report['children_exited_before_cleanup'], 'cleanup', 'children_still_active')
        report.update(ok=True, stage='complete', code='ok')
    except Exception as error:
        set_failure(report, error)
    finally:
        if 'worker_token' not in report:
            try:
                early, _ = read_private_json(private / TOKEN_FILE, private)
                validate_attestation(early)
                report['worker_token'] = early['worker_token']
                require(report['worker_token'] == report.get('controller_worker_token'),
                        'token', 'worker_token_readback_mismatch')
            except Exception:
                pass  # 首次退出或启动失败已记录；缺少早期回执不能伪造令牌匹配。
        # 即使看门狗直接退出，仍保留独立落盘的原 schema 2 安全源结果。
        try:
            value, digest = read_private_json(private / SOURCE_FILE, private)
            report.update(source_result=validate_source(value), source_report_sha256=digest)
            if value['result'] != 'passed':
                stage = value['diagnostics']['failure_stage']
                set_failure(report, medium.MediumError(stage if stage != 'none' else 'source', value['reason']))
            elif report.get('ok') is True:
                require(report.get('worker_exit_code') == 0, 'worker', 'worker_failed')
        except Exception as error:
            set_failure(report, error)
        for action, flag in ((lambda: worker.close() if worker is not None else None, 'owned_worker_tree_reaped'),
                             (lambda: api.close(token) if api is not None and token is not None else None, 'token_handle_closed')):
            try:
                action()
                report[flag] = worker is not None if flag == 'owned_worker_tree_reaped' else token is not None
            except Exception as error:
                set_failure(report, error, cleanup=True)
        if api is not None and before_security is not None:
            try:
                report['parent_security_unchanged'] = before_security == api.process_security(api.kernel.GetCurrentProcess())
                require(report['parent_security_unchanged'], 'token', 'parent_security_changed')
            except Exception as error:
                set_failure(report, error, cleanup=True)
        if before_policy is not None:
            try:
                after_policy = medium.policy_snapshot()
                report.update(controller_policy_unchanged=before_policy == after_policy,
                              policy_absent=not before_policy and not after_policy)
                require(report['controller_policy_unchanged'], 'policy', 'policy_changed')
            except Exception as error:
                set_failure(report, error, cleanup=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    output = args.output.absolute()
    if output.exists() or output.is_symlink() or not output.parent.is_dir():
        return 2
    report = base_report()
    try:
        require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true',
                'environment', 'unsupported_environment')
        if args.worker:
            private = Path.cwd().resolve()
            require(same_directory(output.parent, private) and output.name == WORKER_FILE,
                    'environment', 'invalid_output')
            output = private / output.name
            return run_worker(output)
        with tempfile.TemporaryDirectory(prefix='sjtu-source-medium-') as temporary:
            report = controller(Path(temporary))
        report['temporary_directory_cleaned'] = True
    except Exception as error:
        set_failure(report, error, cleanup=report.get('check') == CHECK and 'owned_worker_tree_reaped' in report)
        if 'owned_worker_tree_reaped' in report:
            report['temporary_directory_cleaned'] = False
    try:
        write_json(output, report)
    except OSError:
        return 2
    print(json.dumps(dict(check=CHECK, ok=report['ok'], release_proof=False)))
    return 0 if report['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
