"""候选快照和CI门禁实际包含新增上下文及普通语言验收资源。"""
from pathlib import Path
import shutil
import os

import yaml
import pytest

from scripts import prepare_school_resume_candidate_macos as candidate
from scripts.verify_ordinary_language_suite import load_matrix


ROOT=Path(__file__).resolve().parents[1]
NEW_TESTS=(
    'test_campus_web_multicontext.py','test_campus_web_native_contexts.py',
    'test_campus_web_session_concurrency.py','test_campus_web_storage_epoch.py',
    'test_ordinary_language_suite.py',
)


@pytest.mark.skipif(os.name=='nt',reason='macOS候选的node_modules软链接仅在POSIX检查。')
def test_isolated_candidate_copies_new_native_module_and_real_suite_matrix(tmp_path):
    project=tmp_path/'project';source=tmp_path/'snapshot'
    project.mkdir();source.mkdir()
    for name in candidate.SOURCE_DIRS:
        (project/name).mkdir(parents=True,exist_ok=True)
        (project/name/'.keep').write_text('synthetic fixture\n')
    (project/'dashboard-web/node_modules').mkdir()
    (project/'dashboard-web/src/main.ts').write_text('// synthetic fixture\n')
    matrix='docs/releases/ordinary-language-validation.json'
    (project/matrix).parent.mkdir(parents=True)
    shutil.copyfile(ROOT/matrix,project/matrix)
    modules=('campus_web.py','campus_web_native_host.py','campus_web_storage_epoch.py','campus_web_session.py')
    for name in modules:
        shutil.copyfile(ROOT/'sjtu_learning_assistant'/name,project/'sjtu_learning_assistant'/name)
    for name in NEW_TESTS:shutil.copyfile(ROOT/'tests'/name,project/'tests'/name)
    # 不在SOURCE_DIRS中的用户目录不进入构建快照。
    (project/'account').mkdir();(project/'account/private.bin').write_bytes(b'synthetic-private')
    identities=candidate.copy_source(project,source)
    loaded,_=load_matrix(source/matrix)
    assert {'course_list','library_roundtrip','canvas_401_boundary','cloud_independent_courses'} <= {row['id'] for row in loaded['cases']}
    assert matrix in identities
    assert all('sjtu_learning_assistant/'+name in identities for name in modules)
    assert not (source/'account').exists()
    assert all(name.startswith(candidate.TEST_PREFIXES) for name in NEW_TESTS)
    candidate.check_source_unchanged(dict(source_sha256=identities),source)


def test_ci_executes_new_context_and_ordinary_regressions_before_build():
    for name in ('release.yml','windows-canvas-preview.yml'):
        workflow=yaml.safe_load((ROOT/'.github/workflows'/name).read_text())
        job=workflow['jobs']['windows-preflight' if name=='release.yml' else 'windows-preview']
        steps=job['steps']
        runs='\n'.join(step.get('run','') for step in steps)
        assert all('tests/'+filename in runs for filename in NEW_TESTS)
        for filename in NEW_TESTS:assert (ROOT/'tests'/filename).is_file()
        if name=='windows-canvas-preview.yml':
            verification=next(i for i,step in enumerate(steps) if 'tests/test_campus_web_multicontext.py' in step.get('run',''))
            packaging=next(i for i,step in enumerate(steps) if './scripts/build_windows_app.ps1' in step.get('run',''))
            assert verification<packaging
        assert not any(step.get('continue-on-error') for step in steps if any('tests/'+filename in step.get('run','') for filename in NEW_TESTS))
