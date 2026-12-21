"""冻结纯 CSS 悬浮修正，复用已验收主程序并重新构建、签名和验包。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

import prepare_school_resume_candidate_macos as flow

CSS_FILES = frozenset((
    'dashboard-web/src/v2/button-interaction.css',
    'dashboard-web/src/v2/control-focus.css',
    'dashboard-web/src/ui/styles/tokens-monochrome.css',
    'dashboard-web/src/components/knowledge-reading.css',
))
TOOLS = frozenset(('scripts/verify_hover_wkwebview_macos.py', 'scripts/prepare_hover_candidate_macos.py',
                   'scripts/resume_layout_candidate_gates.py'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--native-proof', type=Path, required=True)
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    previous_evidence = Path(json.loads((args.previous/'location.json').read_text())['evidence'])
    previous = json.loads((previous_evidence/'manifest.json').read_text())
    if not all(previous.get(k) is True for k in ('gates_passed', 'build_passed', 'native_passed')):
        raise ValueError('原候选未完成门禁')
    native = json.loads(args.native_proof.read_text())
    if native.get('ok') is not True or len(native.get('cases', [])) < 20:
        raise ValueError('缺少真实原生悬浮验收')
    bundle = Path(previous['bundle'])
    if flow.file_identity(bundle/'Contents/MacOS/SJTU Learning Assistant') != previous['executable_sha256']:
        raise ValueError('原主程序已改变')
    candidate = Path(tempfile.mkdtemp(prefix='sjtu-hover-candidate-'))
    source = candidate/'source'
    source.mkdir()
    identities = flow.copy_source(project, source)
    changes = set(identities)^set(previous['source_sha256'])
    changes.update(name for name in identities.keys() & previous['source_sha256'].keys()
                   if identities[name] != previous['source_sha256'][name])
    if not changes.issubset(CSS_FILES | TOOLS) or not CSS_FILES.issubset(changes):
        raise ValueError('非纯CSS修正，禁止复用主程序：'+str(sorted(changes)))
    evidence = project/'evidence/hover-correction'/candidate.name
    evidence.mkdir(parents=True)
    manifest = dict(previous)
    manifest.update(candidate=str(candidate), source=str(source), source_sha256=identities,
                    evidence=str(evidence), installed=False, build_passed=False, native_passed=False,
                    steps={}, frontend_only_reuse=dict(previous=str(previous_evidence),
                        changed_files=sorted(changes), runtime_python_and_js_unchanged=True,
                        inherited_backend_gate='passed', native_hover_proof=str(args.native_proof),
                        native_hover_cases=len(native['cases']), original_executable_sha256=previous['executable_sha256']))
    flow.write_json(candidate/'location.json', dict(evidence=str(evidence)))
    flow.write_json(evidence/'manifest.json', manifest)
    env = flow.environment(source, Path(previous['ffmpeg_stage']))
    python = Path(previous['python'])
    def step(name, command):
        flow.run_step(manifest, evidence, name, command, source, env)
    step('frontend-lint', ['npm', '--prefix', 'dashboard-web', 'run', 'lint'])
    step('frontend-build', ['npm', '--prefix', 'dashboard-web', 'run', 'build'])
    target = candidate/'dist/SJTU Learning Assistant.app'
    target.parent.mkdir()
    shutil.copytree(bundle, target, symlinks=True)
    web = target/'Contents/Resources/dashboard-web/dist'
    shutil.rmtree(web)
    shutil.copytree(source/'dashboard-web/dist', web, symlinks=True)
    for name, command in (
        ('bundle-xattrs', ['/usr/bin/xattr', '-cr', str(target)]),
        ('bundle-sign', ['/usr/bin/codesign', '--force', '--deep', '--sign', '-', str(target)]),
        ('bundle-sign-verify', ['/usr/bin/codesign', '--verify', '--deep', '--strict', str(target)]),
        ('bundle-content', [str(python), 'scripts/verify_macos_bundle.py', str(target)]),
        ('bundle-ffmpeg', [str(python), 'scripts/verify_ffmpeg.py', '--bundle', str(target)]),
    ):
        step(name, command)
    flow.check_source_unchanged(manifest, source)
    if flow.file_identity(target/'Contents/MacOS/SJTU Learning Assistant') != previous['executable_sha256']:
        raise ValueError('复用主程序身份不符')
    manifest.update(bundle=str(target), executable_sha256=previous['executable_sha256'], gates_passed=True, build_passed=True)
    flow.write_json(evidence/'manifest.json', manifest)
    flow.write_json(project/'evidence/hover-correction/latest-candidate.json', dict(candidate=str(candidate),evidence=str(evidence)))
    print(json.dumps(dict(candidate=str(candidate), evidence=str(evidence), build_passed=True), ensure_ascii=False))


if __name__ == '__main__':
    main()
