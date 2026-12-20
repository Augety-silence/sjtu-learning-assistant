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
    'test_ordinary_language_suite.py','test_ordinary_evidence_privacy.py',
    'test_ordinary_browser_contexts.py','test_knowledge_progress_provider.py',
)
CONTENT_TESTS=(
    'test_automatic_content_drain.py','test_additional_foundation_text.py','test_markdown_bootstrap.py',
    'test_current_term_bootstrap_validation.py','test_current_term_conversion_compatibility.py',
    'test_current_term_local_foundation.py','test_archive_compilation_coordination.py',
    'test_canvas_archive_coordination.py','test_wiki_cache_compatibility.py','test_wiki_single_cancellation.py',
    'test_wiki_retrieval_route.py','test_knowledge_answer_evidence.py','test_prefetch_budget.py',
    'test_tool_definition_budget.py','test_recording_asr_app_resume.py','test_recording_asr_course_scope.py',
    'test_recording_asr_scan_stop.py','test_recording_asr_school_resume.py','test_recording_asr_wiki.py',
    'test_recording_audio_restart.py','test_school_recording_backend.py','test_lesson_notes_bridge.py',
    'test_lesson_notes_recovery.py','test_speech_config_reporting.py',
)
LIBRARY_TESTS=(
    'test_assistant_local_api.py','test_campus_web_automation.py','test_campus_library_retry_intent.py',
    'test_campus_library_retry_lifecycle.py','test_campus_library_navigation_lease.py',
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
        required=NEW_TESTS+CONTENT_TESTS+LIBRARY_TESTS+('test_campus_multicontext_build_manifest.py',)
        assert all('tests/'+filename in runs for filename in required)
        for filename in required:assert (ROOT/'tests'/filename).is_file()
        if name=='windows-canvas-preview.yml':
            verification=next(i for i,step in enumerate(steps) if 'tests/test_campus_web_multicontext.py' in step.get('run',''))
            packaging=next(i for i,step in enumerate(steps) if './scripts/build_windows_app.ps1' in step.get('run',''))
            assert verification<packaging
        assert not any(step.get('continue-on-error') for step in steps if any('tests/'+filename in step.get('run','') for filename in required))
        if name=='release.yml':
            verification=next(i for i,step in enumerate(steps) if 'tests/test_automatic_content_drain.py' in step.get('run',''))
            full=next(i for i,step in enumerate(steps) if step.get('name')=='Full Windows tests without packaging')
            assert verification<full
            assert steps[verification]['timeout-minutes']==5
            assert '$PSNativeCommandUseErrorActionPreference = $true' in steps[verification]['run']
