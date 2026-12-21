"""在独立目录验证、构建当前工作树的内部 Mac 候选；不安装、不接触用户数据。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


SOURCE_DIRS = (
    "sjtu_learning_assistant", "packaging", "scripts", "tests", "licenses",
    "agent_presets", "migrations", "resources/seed_glossary", "resources/samples",
    "dashboard-web/src",
    ".github/workflows", "website/public", "website/scripts",
)
SOURCE_FILES = (
    "AGENT.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "requirements.txt",
    "requirements-dev.txt", "requirements-postgres.txt", "requirements-windows.txt",
    "alembic.ini", "pyproject.toml", "pytest.ini", ".gitignore",
    "docs/releases/ordinary-language-validation.json",
)
TEST_PREFIXES = (
    "test_material_bundle",
    "test_automatic_update", "test_update_", "test_windows_update_delivery", "test_windows_setup",
    "test_search_quality_scope", "test_person_search_routing", "test_web_search_mcp",
    "test_library_",
    "test_user_memory", "test_knowledge_read_cache", "test_repair_course_archive_script",
    "test_campus_web", "test_onboarding", "test_canvas_web_connection",
    "test_windows_campus_startup_feedback", "test_ordinary_browser_windows_macos",
    "test_recording_asr", "test_school_recording_backend", "test_automatic_content",
    "test_lesson_notes", "test_wiki", "test_knowledge_wiki", "test_current_term",
    "test_transcript", "test_speech_config_reporting", "test_dashboard_service",
    "test_desktop_instance", "test_prefetch_budget", "test_tool_definition_budget",
    "test_agent_runtime", "test_ai_chat", "test_additional_foundation_text", "test_markdown_bootstrap",
    "test_desktop_app", "test_sjtu_transcription", "test_speech_input",
    "test_recording_audio_restart",
    "test_canvas_archive_coordination", "test_archive_compilation_coordination",
    "test_local_archive_settings", "test_client_lifecycle",
    "test_knowledge_documents", "test_course_markdown_sync",
    "test_campus_library", "test_campus_operation_receipts", "test_chat_task_state",
    "test_ai_task_lifecycle_recovery",
    "test_library_booking_read_route", "test_library_existing_booking",
    "test_campus_web_macos", "test_campus_web_windows", "test_campus_web_session",
    "test_campus_web_sso", "test_campus_web_automation",
    "test_campus_web_multicontext", "test_campus_web_native_contexts", "test_campus_web_storage_epoch",
    "test_ordinary_language_suite",
    "test_ordinary_evidence_privacy",
    "test_ordinary_browser_contexts", "test_knowledge_progress_provider",
    "test_steering_knowledge_binding", "test_knowledge_answer_evidence",
    "test_campus_library_retry_intent",
    "test_facilities_agent_integration",
    "test_facilities_booking", "test_facility_monitor", "test_campus_facilities",
    "test_assistant_local_api",
    "test_library_cancel_receipt_followup", "test_library_fuzzy_confirmation_execution",
    "test_library_short_reserve_orchestration", "test_calendar_natural_execution",
    "test_native_calendar", "test_ai_tool_failure_boundaries", "test_calendar_sanitized_access",
    "test_steering_knowledge_binding",
)
GENERATED_PARTS = {"__pycache__", ".pytest_cache", "node_modules", "dist", "build"}
ASSET_REUSE_CHANGES = frozenset({
    "sjtu_learning_assistant/campus_library_transport.js",
    "tests/campus_library_transport_test.mjs",
    "scripts/prepare_school_resume_candidate_macos.py",
    "scripts/verify_library_reserve_cancel_macos.py",
})
LIBRARY_ASSET = "sjtu_learning_assistant/campus_library_transport.js"
ASSET_BACKEND_TESTS = (
    "tests/test_campus_library.py",
    "tests/test_campus_library_session_recovery.py",
    "tests/test_campus_library_agent_integration.py",
)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def file_identity(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copy_source(project: Path, target: Path) -> dict[str, str]:
    """仅复制代码/构建资源；不遍历账户、下载、数据库或工作区目录。"""
    identities = {}

    def copy_one(source: Path) -> None:
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"源代码必须是普通文件：{source.relative_to(project)}")
        relative = source.relative_to(project)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        identity = file_identity(source)
        if file_identity(destination) != identity:
            raise ValueError(f"代码快照摘要不一致：{relative}")
        identities[relative.as_posix()] = identity

    for name in SOURCE_DIRS:
        root = project / name
        if not root.is_dir() or root.is_symlink():
            raise ValueError(f"代码资源目录不可用：{name}")
        for current, directories, filenames in os.walk(root, followlinks=False):
            directories[:] = sorted(
                entry for entry in directories
                if entry not in GENERATED_PARTS and not (Path(current) / entry).is_symlink()
            )
            for filename in sorted(filenames):
                if not filename.endswith((".pyc", ".pyo")):
                    copy_one(Path(current) / filename)
    for name in SOURCE_FILES:
        source = project / name
        if source.exists():
            copy_one(source)
    for source in sorted(project.iterdir()):
        if source.suffix == ".py" and source.is_file():
            copy_one(source)
    for source in sorted((project / "dashboard-web").iterdir()):
        if source.is_file() and source.suffix in {".json", ".ts", ".js", ".html"}:
            copy_one(source)
    dependencies = project / "dashboard-web/node_modules"
    if not dependencies.is_dir():
        raise ValueError("项目 node_modules 不存在；本脚本不安装新依赖。")
    (target / "dashboard-web/node_modules").symlink_to(dependencies.resolve(), target_is_directory=True)
    return identities


def environment(source: Path, stage: Path) -> dict[str, str]:
    env = dict(os.environ)
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy", "NO_PROXY", "no_proxy"):
        env.pop(key, None)
    env.update(PYTHONPATH=str(source), SJTU_FFMPEG_STAGE=str(stage),
               PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR="1", CI="1")
    return env


def run_step(manifest: dict, evidence: Path, name: str, command: list[str], cwd: Path, env: dict) -> None:
    log = evidence / f"{name}.log"
    started = time.time()
    print(json.dumps(dict(step=name, state="running", log=str(log)), ensure_ascii=False), flush=True)
    # 不设置会强制结束子进程的timeout；外部中止不删除候选或用户数据。
    with log.open("w", encoding="utf-8") as output:
        result = subprocess.run(command, cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT)
    manifest.setdefault("steps", {})[name] = dict(exit_code=result.returncode, seconds=round(time.time()-started, 2), log=str(log))
    write_json(evidence / "manifest.json", manifest)
    print(json.dumps(dict(step=name, exit_code=result.returncode), ensure_ascii=False), flush=True)
    if result.returncode:
        raise RuntimeError(f"门禁失败：{name}，详见项目证据日志。")


def check_source_unchanged(manifest: dict, source: Path, *, frontend_only: bool = False) -> None:
    actual = set()
    for name in SOURCE_DIRS:
        if frontend_only and name != "scripts" and not name.startswith("dashboard-web/"):
            continue
        root = source / name
        if not root.is_dir() or root.is_symlink():
            raise ValueError(f"快照资源目录改变：{name}")
        for current, directories, filenames in os.walk(root, followlinks=False):
            directories[:] = sorted(entry for entry in directories if entry not in GENERATED_PARTS)
            if any((Path(current) / entry).is_symlink() for entry in directories):
                raise ValueError("快照源码目录不能新增软链接。")
            actual.update((Path(current) / name).relative_to(source).as_posix()
                          for name in filenames if not name.endswith((".pyc", ".pyo")))
    actual.update(name for name in SOURCE_FILES if (source / name).exists())
    actual.update(path.relative_to(source).as_posix() for path in source.iterdir()
                  if path.suffix == ".py" and (path.is_file() or path.is_symlink()))
    actual.update(path.relative_to(source).as_posix() for path in (source / "dashboard-web").iterdir()
                  if (path.is_file() or path.is_symlink()) and path.suffix in {".json", ".ts", ".js", ".html"})
    expected = manifest["source_sha256"]
    if frontend_only:
        # 老候选可复用完全相同的前端；新增后端测试资源不属于其复用范围。
        def is_frontend(relative: str) -> bool:
            return relative.startswith("dashboard-web/") or (
                relative.startswith("scripts/") and relative.endswith((".js", ".mjs", ".ts")))
        actual = {relative for relative in actual if is_frontend(relative)}
        expected = {relative: identity for relative, identity in expected.items() if is_frontend(relative)}
    if actual != set(expected):
        raise ValueError("快照源码文件新增或删除；需重新准备并检查。")
    for relative, identity in expected.items():
        path = source / relative
        if path.is_symlink() or not path.is_file() or file_identity(path) != identity:
            raise ValueError(f"快照在门禁后改变：{relative}；需重新准备并检查。")


def asset_reuse_donor(manifest: dict, source: Path, donor: Path) -> tuple[dict, Path]:
    """仅四个指定文件可以变化；生产 Python、前端及其它资源必须完全相同。"""
    donor_evidence = Path(json.loads((donor / "location.json").read_text())["evidence"])
    previous = json.loads((donor_evidence / "manifest.json").read_text())
    if previous["candidate"] != str(donor) or previous["project"] != manifest["project"] or previous["python"] != manifest["python"]:
        raise ValueError("资源复用必须来自同一项目、Python的已验收候选。")
    check_source_unchanged(manifest, source)
    check_source_unchanged(previous, Path(previous["source"]))
    before, after = previous["source_sha256"], manifest["source_sha256"]
    if before.keys() != after.keys():
        raise ValueError("资源复用不允许新增或删除任何源码文件。")
    changed = sorted(key for key in before if before[key] != after[key])
    if set(changed) - ASSET_REUSE_CHANGES:
        raise ValueError("资源复用包含非允许源码变化：" + ", ".join(sorted(set(changed) - ASSET_REUSE_CHANGES)))
    required = ("frontend-test", "frontend-lint", "frontend-build", "backend-related",
                "python-licenses", "frontend-licenses", "source-secret-scan", "bundle-sign-verify",
                "bundle-plist", "bundle-content", "bundle-ffmpeg", "bundle-startup", "bundle-office", "native-window-recovery")
    if (any(previous.get(flag) is not True for flag in ("gates_passed", "build_passed", "native_passed"))
            or any(previous.get("steps", {}).get(name, {}).get("exit_code") != 0 for name in required)
            or not previous.get("backend_tests")):
        raise ValueError("复用来源未通过完整前后端、打包及原生门禁。")
    if (Path(previous["source"]) / "dashboard-web/node_modules").resolve() != (source / "dashboard-web/node_modules").resolve():
        raise ValueError("已验收前端依赖目录改变，不能复用。")
    if file_identity(Path(previous["ffmpeg_stage"]) / "build-manifest.json") != file_identity(Path(manifest["ffmpeg_stage"]) / "build-manifest.json"):
        raise ValueError("媒体stage manifest变化，不能复用已验收App。")
    return dict(previous, asset_changed_files=changed), donor_evidence


def reuse_backend(manifest: dict, evidence: Path, source: Path, donor: Path, python: Path, env: dict) -> None:
    previous, donor_evidence = asset_reuse_donor(manifest, source, donor)
    if any(not (source / name).is_file() for name in ASSET_BACKEND_TESTS):
        raise ValueError("资源增量后端门禁用例缺失。")
    manifest["backend_tests"] = previous["backend_tests"]
    manifest["backend_reuse"] = dict(candidate=str(donor), evidence=str(donor_evidence),
        changed_files=previous["asset_changed_files"], original_backend_tests=previous["backend_tests"],
        rerun_backend_tests=list(ASSET_BACKEND_TESTS),
        rerun_node_protocol="tests/campus_library_transport_test.mjs",
        scope="生产Python精确SHA复用已验收完整后端；重跑座位相关三文件及完整Node协议。")
    log = evidence / "backend-related.log"
    log.write_text(f"复用已验收完整后端门禁，本候选未完整重跑；原始日志：{donor_evidence / 'backend-related.log'}\n", encoding="utf-8")
    manifest.setdefault("steps", {})["backend-related"] = dict(exit_code=0, reused_from=str(donor), log=str(log))
    write_json(evidence / "manifest.json", manifest)
    run_step(manifest, evidence, "backend-library-incremental",
             [str(python), "-m", "pytest", "-q", "-o", "faulthandler_timeout=120", *ASSET_BACKEND_TESTS], source, env)
    run_step(manifest, evidence, "library-node-protocol", ["node", "tests/campus_library_transport_test.mjs"], source, env)


def library_asset_files(bundle: Path) -> list[Path]:
    """解析资源链接、约束实际普通文件仍位于bundle内，并去重同一实际文件。"""
    root = bundle.resolve(strict=True)
    expected = ("Contents/Resources/sjtu_learning_assistant/campus_library_transport.js",
                "Contents/Frameworks/sjtu_learning_assistant/campus_library_transport.js")
    found = {}
    for relative in expected:
        candidate = bundle / relative
        if not candidate.exists() and not candidate.is_symlink():
            continue
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file() or resolved.is_symlink():
            raise ValueError("图书馆资源必须解析为App内部的普通文件。")
        info = resolved.stat()
        found.setdefault((info.st_dev, info.st_ino), resolved)
    if not found:
        raise ValueError("已验收App中缺少精确图书馆transport资源路径。")
    return list(found.values())


def reuse_bundle(manifest: dict, evidence: Path, source: Path, donor: Path, candidate: Path, env: dict) -> Path:
    previous, donor_evidence = asset_reuse_donor(manifest, source, donor)
    reuse = manifest.get("backend_reuse", {})
    if (reuse.get("candidate") != str(donor)
            or any(manifest.get("steps", {}).get(name, {}).get("exit_code") != 0
                   for name in ("backend-library-incremental", "library-node-protocol"))):
        raise ValueError("App资源复用必须先通过同一donor的严格增量后端门禁。")
    donor_bundle = Path(previous["bundle"])
    expected = donor / "dist/SJTU Learning Assistant.app"
    if donor_bundle != expected or donor_bundle.is_symlink() or not donor_bundle.is_dir():
        raise ValueError("已验收App路径不匹配或不是普通目录。")
    executable = donor_bundle / "Contents/MacOS/SJTU Learning Assistant"
    if file_identity(executable) != previous["executable_sha256"]:
        raise ValueError("已验收App主程序SHA已改变。")
    old_identity = previous["source_sha256"][LIBRARY_ASSET]
    if any(file_identity(path) != old_identity for path in library_asset_files(donor_bundle)):
        raise ValueError("已验收App图书馆资源SHA与donor源代码不一致。")
    run_step(manifest, evidence, "donor-bundle-sign-verify", ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(donor_bundle)], source, env)
    bundle = candidate / "dist/SJTU Learning Assistant.app"
    if bundle.exists() or bundle.is_symlink():
        raise ValueError("资源复用只允许新的候选App目录。")
    # 保留框架及资源软链接；仅对上述解析、校验过的普通资源写入。
    shutil.copytree(donor_bundle, bundle, symlinks=True)
    assets = library_asset_files(bundle)
    fresh_identity = manifest["source_sha256"][LIBRARY_ASSET]
    for path in assets:
        if file_identity(path) != old_identity:
            raise ValueError("复制后的App图书馆资源SHA不一致。")
        shutil.copyfile(source / LIBRARY_ASSET, path)
        if file_identity(path) != fresh_identity:
            raise ValueError("候选App图书馆资源替换SHA不一致。")
    if file_identity(bundle / "Contents/MacOS/SJTU Learning Assistant") != previous["executable_sha256"]:
        raise ValueError("资源复用不得修改主程序。")
    manifest["bundle_reuse"] = dict(candidate=str(donor), evidence=str(donor_evidence),
        scope="复制已验收App，仅替换内部图书馆transport普通资源文件；重新签名及完整bundle/native验收。",
        replaced_files=[path.relative_to(bundle).as_posix() for path in assets],
        previous_asset_sha256=old_identity, asset_sha256=fresh_identity,
        unchanged_executable_sha256=previous["executable_sha256"], pyinstaller_rerun=False)
    write_json(evidence / "manifest.json", manifest)
    return bundle


def reuse_frontend(manifest: dict, evidence: Path, source: Path, donor: Path) -> None:
    donor_evidence = Path(json.loads((donor / "location.json").read_text())["evidence"])
    previous = json.loads((donor_evidence / "manifest.json").read_text())
    donor_source = Path(previous["source"])
    check_source_unchanged(previous, donor_source, frontend_only=True)
    if previous["project"] != manifest["project"]:
        raise ValueError("前端复用必须来自同一项目候选。")
    # 前端用例会导入根目录的fixture脚本，故同时绑定其源码及构建资源。
    def identities(value: dict) -> dict:
        return {key: identity for key, identity in value["source_sha256"].items()
                if key.startswith("dashboard-web/") or
                (key.startswith("scripts/") and key.endswith((".js", ".mjs", ".ts")))}
    if identities(previous) != identities(manifest):
        raise ValueError("前端及fixture代码/配置/锁文件SHA变化，不能复用。")
    if (donor_source / "dashboard-web/node_modules").resolve() != (source / "dashboard-web/node_modules").resolve():
        raise ValueError("前端依赖目录变化，不能复用。")
    steps = ("frontend-test", "frontend-lint", "frontend-build")
    if any(previous.get("steps", {}).get(name, {}).get("exit_code") != 0 for name in steps):
        raise ValueError("前一候选未通过完整前端三项门禁。")
    dist = donor_source / "dashboard-web/dist"
    if not (dist / "index.html").is_file() or dist.is_symlink():
        raise ValueError("前端已验证产物缺失。")
    artifact_sha256 = {}
    for path in sorted(dist.rglob("*")):
        if path.is_symlink():
            raise ValueError("前端复用产物不能包含软链接。")
        if path.is_file():
            artifact_sha256[path.relative_to(dist).as_posix()] = file_identity(path)
    destination = source / "dashboard-web/dist"
    if destination.exists():
        raise ValueError("前端复用仅允许新的候选目录。")
    shutil.copytree(dist, destination)
    for name, identity in artifact_sha256.items():
        if file_identity(destination / name) != identity:
            raise ValueError("前端复用产物SHA不一致。")
    manifest["frontend_reuse"] = dict(candidate=str(donor), evidence=str(donor_evidence),
                                      source_sha256=identities(manifest), artifact_sha256=artifact_sha256)
    for name in steps:
        log = evidence / f"{name}.log"
        log.write_text(f"同一项目精确SHA复用已验证门禁；原始日志：{donor_evidence / (name+'.log')}\n", encoding="utf-8")
        manifest.setdefault("steps", {})[name] = dict(exit_code=0, reused_from=str(donor), log=str(log))
    write_json(evidence / "manifest.json", manifest)
    print(json.dumps(dict(step="frontend-reuse", source_sha_verified=True, artifact_files=len(artifact_sha256)), ensure_ascii=False), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--ffmpeg-stage", type=Path)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--frontend-from", type=Path)
    parser.add_argument("--backend-from", type=Path, help="仅指定四文件变化时复用已验收完整后端，重跑座位门禁")
    parser.add_argument("--bundle-from", type=Path, help="复用同一已验收App，仅替换图书馆JS资源并完整签名/原生检查")
    parser.add_argument("--full-backend", action="store_true", help="运行完整本地 Python 回归，含历史问题与本轮新能力测试")
    parser.add_argument("--frontend-workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--phase", choices=("prepare", "gates", "build", "native"), default="prepare")
    args = parser.parse_args()
    if args.full_backend and args.backend_from is not None:
        parser.error("完整后端回归不能复用既有后端结果。")
    if args.backend_from is not None and args.phase != "gates":
        parser.error("backend-from仅用于已准备候选的gates阶段。")
    if args.bundle_from is not None and args.phase != "build":
        parser.error("bundle-from仅用于已通过门禁候选的build阶段。")
    if sys.platform != "darwin":
        parser.error("只能在原生 Mac 执行；不使用跨平台模拟构建。")
    project = args.project.resolve()
    # venv解释器通常是软链接，resolve会丢失虚拟环境身份及已安装依赖。
    python = args.python.expanduser().absolute()
    if not python.is_file():
        parser.error("原生项目 Python 不可用。")
    if args.phase == "prepare":
        if args.candidate is not None or args.ffmpeg_stage is None:
            parser.error("准备阶段需指定已存在媒体stage，不指定candidate。")
        original_stage = args.ffmpeg_stage.resolve()
        if not (original_stage / "build-manifest.json").is_file():
            parser.error("复用媒体stage缺少manifest。")
        candidate = Path(tempfile.mkdtemp(prefix="sjtu-school-resume-candidate-")).resolve()
        source = candidate / "source"
        source.mkdir()
        stage = candidate / "ffmpeg"
        shutil.copytree(original_stage, stage, symlinks=False)
        evidence = project / "evidence/asr-native-candidate-20261220" / candidate.name
        evidence.mkdir(parents=True, exist_ok=False)
        identities = copy_source(project, source)
        manifest = dict(candidate=str(candidate), source=str(source), project=str(project),
                        python=str(python), ffmpeg_stage=str(stage), original_ffmpeg_stage=str(original_stage),
                        source_sha256=identities, source_files=len(identities),
                        includes_uncommitted_worktree=True, installed=False,
                        gates_passed=False, build_passed=False, native_passed=False)
        write_json(evidence / "manifest.json", manifest)
        write_json(candidate / "location.json", dict(evidence=str(evidence)))
        run_step(manifest, evidence, "ffmpeg-stage", [str(python), "scripts/verify_ffmpeg.py", "--stage", str(stage)], source, environment(source, stage))
        print(json.dumps(dict(prepared=True, candidate=str(candidate), evidence=str(evidence)), ensure_ascii=False), flush=True)
        return 0
    if args.candidate is None:
        parser.error("需指定准备阶段返回的candidate。")
    candidate = args.candidate.resolve()
    evidence = Path(json.loads((candidate / "location.json").read_text())["evidence"])
    manifest = json.loads((evidence / "manifest.json").read_text())
    if manifest["project"] != str(project) or manifest["python"] != str(python):
        parser.error("候选必须使用原项目和Python。")
    source = Path(manifest["source"])
    stage = Path(manifest["ffmpeg_stage"])
    env = environment(source, stage)
    check_source_unchanged(manifest, source)
    if args.phase == "gates":
        manifest["gates_passed"] = False
        manifest["build_passed"] = False
        manifest["native_passed"] = False
        manifest["frontend_workers"] = args.frontend_workers
        write_json(evidence / "manifest.json", manifest)
        commands = (
            # 本机同时创建数十个jsdom环境会超过用例原有5秒deadline；
            # 限制工作进程保留完整用例和原deadline，不调整断言。
            ("frontend-test", ["npm", "--prefix", "dashboard-web", "run", "test", "--", f"--maxWorkers={args.frontend_workers}"]),
            ("frontend-lint", ["npm", "--prefix", "dashboard-web", "run", "lint"]),
            ("frontend-build", ["npm", "--prefix", "dashboard-web", "run", "build"]),
        )
        if args.backend_from is not None:
            donor = args.backend_from.resolve()
            asset_reuse_donor(manifest, source, donor)
            if args.frontend_from is not None and args.frontend_from.resolve() != donor:
                raise ValueError("资源增量候选的前端和后端必须来自同一已验收donor。")
            reuse_frontend(manifest, evidence, source, donor)
        elif args.frontend_from is not None:
            reuse_frontend(manifest, evidence, source, args.frontend_from.resolve())
        else:
            for name, command in commands:
                run_step(manifest, evidence, name, command, source, env)
        tests = sorted(path.relative_to(source).as_posix() for path in (source / "tests").iterdir()
                       if path.suffix == ".py" and (args.full_backend or path.name.startswith(TEST_PREFIXES)))
        manifest["backend_scope"] = "full" if args.full_backend else "related"
        if not tests:
            raise ValueError("后端必要门禁用例缺失。")
        if args.backend_from is not None:
            reuse_backend(manifest, evidence, source, args.backend_from.resolve(), python, env)
        else:
            manifest.pop("backend_reuse", None)
            manifest["backend_tests"] = tests
            run_step(manifest, evidence, "backend-related", [str(python), "-m", "pytest", "-q", "-o", "faulthandler_timeout=120", *tests], source, env)
        for name, command in (
            ("python-licenses", [str(python), "scripts/check_licenses.py"]),
            ("frontend-licenses", ["node", "scripts/check_licenses.mjs"]),
            ("source-secret-scan", [str(python), "-c",
                "import json; from pathlib import Path; from scripts import scan_secrets; "
                "manifest=json.loads(Path(__import__('sys').argv[1]).read_text()); "
                "scan_secrets.candidates=lambda: [scan_secrets.ROOT/name for name in manifest['source_sha256']]; "
                "raise SystemExit(scan_secrets.main())", str(evidence / "manifest.json")]),
        ):
            run_step(manifest, evidence, name, command, source, env)
        check_source_unchanged(manifest, source)
        manifest["gates_passed"] = True
    elif args.phase == "build":
        if not manifest["gates_passed"]:
            raise ValueError("候选未通过完整必要门禁，禁止打包。")
        manifest["build_passed"] = False
        manifest["native_passed"] = False
        write_json(evidence / "manifest.json", manifest)
        if args.bundle_from is not None:
            bundle = reuse_bundle(manifest, evidence, source, args.bundle_from.resolve(), candidate, env)
        else:
            manifest.pop("bundle_reuse", None)
            run_step(manifest, evidence, "pyinstaller", [str(python), "-m", "PyInstaller", "--noconfirm", "--workpath", str(candidate / "build"), "--distpath", str(candidate / "dist"), "packaging/desktop.spec"], source, env)
            bundle = candidate / "dist/SJTU Learning Assistant.app"
        for name, command in (
            ("bundle-xattrs", ["/usr/bin/xattr", "-cr", str(bundle)]),
            ("bundle-sign", ["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(bundle)]),
            ("bundle-sign-verify", ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(bundle)]),
            ("bundle-plist", ["/usr/bin/plutil", "-lint", str(bundle / "Contents/Info.plist")]),
            ("bundle-content", [str(python), "scripts/verify_macos_bundle.py", str(bundle)]),
            ("bundle-ffmpeg", [str(python), "scripts/verify_ffmpeg.py", "--bundle", str(bundle)]),
        ):
            run_step(manifest, evidence, name, command, source, env)
        check_source_unchanged(manifest, source)
        manifest.update(bundle=str(bundle), executable_sha256=file_identity(bundle / "Contents/MacOS/SJTU Learning Assistant"), build_passed=True)
    else:
        if not manifest["build_passed"]:
            raise ValueError("没有通过打包门禁的冻结App。")
        manifest["native_passed"] = False
        write_json(evidence / "manifest.json", manifest)
        bundle = Path(manifest["bundle"])
        run_step(manifest, evidence, "bundle-startup", [str(bundle / "Contents/MacOS/SJTU Learning Assistant"), "--startup-self-test", str(evidence / "bundle-startup.json")], source, env)
        run_step(manifest, evidence, "bundle-office", [str(python), "scripts/verify_office_bundle.py", str(bundle)], source, env)
        run_step(manifest, evidence, "native-window-recovery", [str(python), "scripts/verify_desktop_instance_native.py", "--output", str(evidence / "native-window-recovery.json")], source, env)
        run_step(manifest, evidence, "native-material-selection", [str(python), "scripts/verify_material_selection_wkwebview_macos.py", "--build", "--web-dist", str(evidence / "material-selection/web"), "--evidence", str(evidence / "material-selection/native")], source, env)
        check_source_unchanged(manifest, source)
        manifest["native_passed"] = True
    write_json(evidence / "manifest.json", manifest)
    print(json.dumps(dict(phase=args.phase, completed=True, candidate=str(candidate), evidence=str(evidence)), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
