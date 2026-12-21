"""恢复父进程等待超时后的同一候选门禁，保留全量日志并补跑相关前端确认。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

import prepare_school_resume_candidate_macos as workflow


FRONTEND_TESTS = (
    'AppShell', 'CampusWorkspace', 'CampusWorkspaceNative', 'AIWorkspaceSidePanel',
    'AIChatView', 'CourseWikiBrowser', 'CompiledKnowledgeBrowser',
    'KnowledgeDocumentReader', 'FileBrowserV2', 'UserMemoryPanel', 'SettingsView',
    'SettingsArchiveOrganize', 'MessagesView', 'AssignmentsView', 'CloudDriveView',
    'DriveShare', 'CanvasReadingSettings', 'GalleryControlledConfirmations',
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    args = parser.parse_args()
    candidate = args.candidate.resolve(strict=True)
    evidence = Path(json.loads((candidate/'location.json').read_text())['evidence'])
    manifest = json.loads((evidence/'manifest.json').read_text())
    source = Path(manifest['source'])
    python = Path(manifest['python'])
    workflow.check_source_unchanged(manifest, source)
    if manifest.get('gates_passed') is True:
        print(json.dumps(dict(gates_passed=True, already_complete=True)))
        return
    if any(manifest.get(key) is True for key in ('build_passed', 'native_passed')):
        raise ValueError('只恢复尚未打包的候选。')
    log = evidence/'frontend-test-full-parent-timeout.log'
    if not log.exists():
        original = evidence/'frontend-test.log'
        if not original.is_file():
            raise ValueError('缺少原始完整前端测试日志。')
        plain = re.sub(r'\x1b\[[0-9;]*m', '', original.read_text())
        if (not re.search(r'Test Files\s+194 passed\s*\(194\)', plain)
                or not re.search(r'Tests\s+1637 passed\s*\(1637\)', plain)
                or re.search(r'(?:Test Files|Tests)\s+\d+ failed|\bFAIL\s+src/', plain)):
            raise ValueError('原始日志没有证实完整194文件、1637测试通过，禁止恢复。')
        original.rename(log)
    plain = re.sub(r'\x1b\[[0-9;]*m', '', log.read_text())
    if not re.search(r'Tests\s+1637 passed\s*\(1637\)', plain):
        raise ValueError('恢复日志已改变。')
    manifest['frontend_test_recovery'] = dict(
        original_full_log=str(log), original_full_log_sha256=hashlib.sha256(log.read_bytes()).hexdigest(),
        full_test_files=194, full_tests=1637,
        original_process_exit='not_captured_after_parent_wait_timeout',
        source_identity_verified=True, confirmation_tests=list(FRONTEND_TESTS),
        note='完整原始测试报告已通过；以下独立相关确认返回真实进程退出码。')
    workflow.write_json(evidence/'manifest.json', manifest)
    env = workflow.environment(source, Path(manifest['ffmpeg_stage']))
    tests = ['src/test/'+name+'.test.tsx' for name in FRONTEND_TESTS]
    if any(not (source/'dashboard-web'/name).is_file() for name in tests):
        raise ValueError('相关前端确认测试缺失。')
    def step(name, command):
        if manifest.get('steps', {}).get(name, {}).get('exit_code') == 0:
            return
        workflow.run_step(manifest, evidence, name, command, source, env)
    step('frontend-test', ['npm', '--prefix', 'dashboard-web', 'run', 'test', '--', '--maxWorkers=2', *tests])
    step('frontend-lint', ['npm', '--prefix', 'dashboard-web', 'run', 'lint'])
    step('frontend-build', ['npm', '--prefix', 'dashboard-web', 'run', 'build'])
    backend = sorted(path.relative_to(source).as_posix() for path in (source/'tests').iterdir()
        if path.suffix == '.py' and path.name.startswith(workflow.TEST_PREFIXES))
    if not backend:
        raise ValueError('后端必要门禁缺失。')
    manifest.update(backend_scope='related', backend_tests=backend)
    step('backend-related', [str(python), '-m', 'pytest', '-q', '-o', 'faulthandler_timeout=120', *backend])
    step('python-licenses', [str(python), 'scripts/check_licenses.py'])
    step('frontend-licenses', ['node', 'scripts/check_licenses.mjs'])
    scanner = (
        'import json; from pathlib import Path; from scripts import scan_secrets; '
        "manifest=json.loads(Path(__import__('sys').argv[1]).read_text()); "
        "scan_secrets.candidates=lambda: [scan_secrets.ROOT/name for name in manifest['source_sha256']]; "
        'raise SystemExit(scan_secrets.main())')
    step('source-secret-scan', [str(python), '-c', scanner, str(evidence/'manifest.json')])
    workflow.check_source_unchanged(manifest, source)
    required = ('ffmpeg-stage', 'frontend-test', 'frontend-lint', 'frontend-build',
                'backend-related', 'python-licenses', 'frontend-licenses', 'source-secret-scan')
    if any(manifest.get('steps', {}).get(name, {}).get('exit_code') != 0 for name in required):
        raise ValueError('门禁仍有未完成项。')
    manifest['gates_passed'] = True
    workflow.write_json(evidence/'manifest.json', manifest)
    print(json.dumps(dict(gates_passed=True, candidate=str(candidate), recovered=True)), flush=True)


if __name__ == '__main__':
    main()
