"""在 Windows CI 验证真实 Setup 的旧目录回用、程序覆盖及卸载后资料保留。"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import sqlite3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.verify_windows_campus_bundle import verify_bundle
from scripts import verify_windows_normal_startup as normal_startup
from sjtu_learning_assistant import __version__


def verify_installed_normal_startup(application: Path, output: Path) -> dict:
    """复用正常启动 worker：自有 Job、独立空白资料根及正常关窗均由原门禁验收。"""
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("安装后正常启动验收仅在隔离 Windows CI runner 中运行。")
    if (not application.is_absolute() or application.name != "SJTU Learning Assistant.exe"
            or application.is_symlink() or not application.is_file()
            or not output.is_absolute() or output.exists() or output.is_symlink()
            or output.is_relative_to(application.parent)):
        raise ValueError("正常启动验收必须使用安装后的真实程序及独立的新报告路径。")
    try:
        indices = [path for path in (
            application.parent / "_internal/dashboard-web/dist/index.html",
            application.parent / "dashboard-web/dist/index.html")
            if path.is_file() and not path.is_symlink()]
        if not indices:
            raise normal_startup.GateError("resources", "invalid_input")
        index = indices[0]
        executable_sha = normal_startup.file_hash(application)
        frontend_sha = normal_startup.file_hash(index)
        command = [sys.executable, str(Path(normal_startup.__file__).resolve()),
                   "--bundle", str(application.parent), "--output", str(output), "--worker"]
        # 不套 subprocess.run 的进程存活检查；此 supervisor 保留 worker 硬期限、
        # 超时后自有树回收及完整 clean/corrupt-cache 正常关闭证据的严格校验。
        proof = normal_startup.supervise_worker(command, output)
        if proof.get("ok") is True and (
                proof.get("executable_sha256") != executable_sha
                or proof.get("frontend_sha256") != frontend_sha
                or application.is_symlink() or index.is_symlink()
                or normal_startup.file_hash(application) != executable_sha
                or normal_startup.file_hash(index) != frontend_sha):
            raise normal_startup.GateError("resources", "resources_changed")
        return proof
    except normal_startup.GateError as error:
        return normal_startup.failure_report(error.stage, error.reason)
    except Exception:
        # 安装失败报告只保存固定阶段，不附带用户路径、原异常文本或服务回执。
        return normal_startup.failure_report("environment", "unexpected_failure")


def verify_installed_bootstrap(application: Path, cold_root: Path, output: Path) -> dict:
    """用现有 CLI 初始化独立空白配置，验收 bootstrap/SQLite，不打开常规 GUI。"""
    from sjtu_learning_assistant.desktop_database import SCHEMA_VERSION

    if not cold_root.is_absolute() or cold_root.exists() or not output.is_absolute() or output.exists():
        raise ValueError("bootstrap 验收必须使用全新的绝对资料根和报告路径。")
    line = ".".join(__version__.split(".")[:2])
    profile = cold_root / "version-profiles" / line
    database = profile / "data" / "app.db"
    env = dict(os.environ)
    for name in tuple(env):
        if name.startswith(("SJTU_", "OPENAI_", "ANTHROPIC_", "AZURE_")) or name.lower() in {
                "http_proxy", "https_proxy", "all_proxy", "no_proxy"}:
            env.pop(name, None)
    env.update(SJTU_VERSION_ROOT=str(cold_root), SJTU_APP_SUPPORT_DIR=str(cold_root),
               SJTU_DATABASE_URL="sqlite:///" + str(database),
               PYTHON_KEYRING_BACKEND="keyring.backends.fail.Keyring",
               PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    for name, child in (("USERPROFILE", "home"), ("APPDATA", "roaming"), ("LOCALAPPDATA", "local")):
        isolated = cold_root.parent / "bootstrap 临时环境" / child
        isolated.mkdir(parents=True, exist_ok=True)
        env[name] = str(isolated)
    subprocess.run([str(application), "--version-compat-check", str(output),
                    "--root", str(cold_root), "--step", "read"],
                   env=env, check=True, timeout=120, capture_output=True)
    value = json.loads(output.read_text(encoding="utf-8"))
    expected = {"version": __version__, "line": line, "created": True, "database_seed": "empty",
                "storage": "encrypted_local_file", "system_keychain_accessed": False,
                "probe_present": False, "probe_is_updated": False, "original_profile_preserved": True}
    if type(value) is not dict or any(type(value.get(key)) is not type(expected_value) or
                                     value.get(key) != expected_value for key, expected_value in expected.items()):
        raise ValueError("安装后 bootstrap 没有返回独立空白配置的有效报告。")
    metadata = json.loads((profile / "profile.json").read_text(encoding="utf-8"))
    expected_metadata = {"format": 1, "line": line, "version": __version__, "database_seed": "empty",
                         "original_profile_preserved": True}
    if type(metadata) is not dict or any(type(metadata.get(key)) is not type(expected_value) or
                                       metadata.get(key) != expected_value for key, expected_value in expected_metadata.items()):
        raise ValueError("安装后 bootstrap 没有生成当前版本资料。")
    if database.is_symlink() or not database.is_file():
        raise ValueError("安装后 bootstrap 没有生成 SQLite。")
    # mode=ro 防止验收代码创建数据库或改变初始化结果。
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchall()
    if integrity != ("ok",) or revision != [(SCHEMA_VERSION,)]:
        raise ValueError("安装后 SQLite 未达到当前迁移版本。")
    return {"runtime": value, "profile_created": True, "sqlite_integrity": "ok",
            "sqlite_revision": SCHEMA_VERSION, "normal_gui_invoked": False}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_setup(setup: Path, destination: Path, log: Path, *, env: dict | None = None,
              use_previous_directory: bool = False) -> None:
    """仅供隔离 CI 调用；重复安装不传 /DIR，验收安装器自身的旧目录识别。"""
    command = [
        str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
    ]
    if not use_previous_directory:
        command.append(f"/DIR={destination}")
    command.append(f"/LOG={log}")
    subprocess.run(command, check=True, timeout=420, capture_output=True, env=env)


def files_preserved(sentinels: dict[Path, str]) -> bool:
    """文件消失、换成链接或无法读取都不能当作配置保留。"""
    try:
        return all(path.is_file() and not path.is_symlink() and digest(path) == expected
                   for path, expected in sentinels.items())
    except OSError:
        return False


def verify_setup(setup: Path, bundle: Path, output: Path) -> dict:
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("真实 Setup 验证仅在隔离 Windows CI runner 中运行。")
    import winreg
    app_key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{A167694E-E57C-4B43-9272-D97F94658C1D}_is1"
    # 不覆盖机器上已有的用户安装记录。
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                key = winreg.OpenKey(hive, app_key, 0, winreg.KEY_READ | view)
            except FileNotFoundError:
                continue
            else:
                key.Close()
                raise RuntimeError("runner 已有应用安装记录，拒绝覆盖。")
    if not setup.is_file() or not bundle.is_dir():
        raise ValueError("缺少待验证的真实 Setup 或 frozen bundle。")
    report = {"ok": False, "same_version_installs": 0, "unicode_space_path": False,
              "configuration_preserved": False, "resources_match": False,
              "obsolete_internal_removed": False, "installed_app_check": False,
              "non_program_files_preserved": False, "data_preserved_after_first_install": False,
              "data_preserved_after_second_install": False, "data_preserved_after_office": False,
              "installed_campus_check": False, "installed_campus_proof": None,
              "installed_bootstrap_check": False, "installed_bootstrap_proof": None,
              "installed_normal_startup_check": False, "installed_normal_startup_proof": None,
              "installed_main_invoked": False, "installed_backend_check": False,
              "data_preserved_after_normal_startup": False}
    with tempfile.TemporaryDirectory(prefix="sjtu-setup-") as temporary:
        root = Path(temporary)
        installed = root / "中文安装 目录" / "学习助手"
        data_root = root / "资料 根目录"
        profile = data_root / "version-profiles" / "2.1"
        profile.mkdir(parents=True)
        settings = profile / "settings.json"
        settings.write_text('{"theme":"dark"}\n', encoding="utf-8")
        metadata = profile / "profile.json"
        metadata.write_text('{"format":1,"line":"2.1","database_seed":"empty"}\n', encoding="utf-8")
        learning = profile / "data" / "setup-test-learning-note.md"
        learning.parent.mkdir(parents=True)
        learning.write_text("# 合成学习资料\n安装前保存的中文内容。\n", encoding="utf-8")
        credentials = data_root / "credentials" / "setup-test-encrypted.bin"
        credentials.parent.mkdir(parents=True)
        credentials.write_bytes(b"synthetic encrypted credential fixture; no real login")
        browser = data_root / "campus-browser" / "Default" / "Preferences"
        browser.parent.mkdir(parents=True)
        browser.write_text('{"setup_fixture":"preserve browser profile"}\n', encoding="utf-8")
        sentinels = {item: digest(item) for item in (settings, metadata, learning, credentials, browser)}
        env = dict(os.environ, SJTU_VERSION_ROOT=str(data_root), SJTU_APP_SUPPORT_DIR=str(data_root))
        uninstaller = installed / "unins000.exe"
        installed_sentinels: dict[Path, str] = {}
        try:
            run_setup(setup.resolve(), installed, root / "first.log", env=env)
            report["same_version_installs"] = 1
            report["data_preserved_after_first_install"] = files_preserved(sentinels)
            config = installed / "version-profiles" / "2.1" / "config.json"
            config.parent.mkdir(parents=True)
            config.write_text('{"test_only":true,"keep":"中文配置"}\n', encoding="utf-8")
            config_digest = digest(config)
            installed_sentinels[config] = config_digest
            obsolete = installed / "_internal" / "obsolete-setup-test.txt"
            obsolete.write_text("synthetic obsolete module", encoding="utf-8")
            # 不是另一个真实旧发行包：这个合成字节标记只验证旧目录程序确实被替换。
            (installed / "SJTU Learning Assistant.exe").write_bytes(b"synthetic previous program bytes")
            run_setup(setup.resolve(), installed, root / "second.log", env=env,
                      use_previous_directory=True)
            report["same_version_installs"] = 2
            report["data_preserved_after_second_install"] = files_preserved(sentinels)
            report["non_program_files_preserved"] = files_preserved(installed_sentinels)
            report["obsolete_internal_removed"] = not obsolete.exists()
            resources = [item for item in bundle.rglob("*") if item.is_file()]
            report["resources_match"] = bool(resources) and all(
                (installed / item.relative_to(bundle)).is_file() and
                digest(installed / item.relative_to(bundle)) == digest(item) for item in resources)
            report["unicode_space_path"] = "中文安装 目录" in str(installed)
            # 运行安装后的真实程序隔离生成文档；不打开校园或读取用户凭据。
            application = installed / "SJTU Learning Assistant.exe"
            self_test_output = root / "office-result.json"
            subprocess.run([str(application), "--office-self-test", "--output", str(self_test_output)],
                           env=env, check=True, timeout=120, capture_output=True)
            office = json.loads(self_test_output.read_text(encoding="utf-8"))
            report["installed_app_check"] = (office.get("ok") is True and
                                             office.get("production_writes") == 0)
            report["data_preserved_after_office"] = files_preserved(sentinels)
            # 复用冻结包门禁：检查安装后的 CLR/JS 资源、真实 GUI、15 项导航/Cookie/退出。
            report["installed_campus_proof"] = verify_bundle(application)
            report["installed_campus_check"] = True
            report["installed_bootstrap_proof"] = verify_installed_bootstrap(
                application, root / "首次启动 空白资料根", root / "bootstrap-result.json")
            report["installed_bootstrap_check"] = True
            report["installed_normal_startup_proof"] = verify_installed_normal_startup(
                application, root / "normal-startup-result.json")
            normal_proof = report["installed_normal_startup_proof"]
            cases = normal_proof.get("cases", {})
            report["installed_main_invoked"] = any(
                case.get("normal_gui_invoked") is True for case in cases.values())
            report["installed_normal_startup_check"] = normal_proof.get("ok") is True
            report["installed_backend_check"] = (report["installed_normal_startup_check"]
                and set(cases) == {"clean", "corrupt-cache"}
                and all(all(case.get(key) is True for key in (
                    "app_shell", "bridge_ready", "real_bridge_readback", "window_and_page_owned",
                    "argv_no_parameters", "normal_closed", "owned_children_reaped"))
                    for case in cases.values()))
            report["data_preserved_after_normal_startup"] = files_preserved(sentinels)
            report["configuration_preserved"] = files_preserved(sentinels)
            report["ok"] = all(report[name] is True for name in (
                "unicode_space_path", "configuration_preserved", "resources_match",
                "obsolete_internal_removed", "installed_app_check", "non_program_files_preserved",
                "data_preserved_after_first_install", "data_preserved_after_second_install",
                "data_preserved_after_office", "installed_campus_check", "installed_bootstrap_check",
                "installed_normal_startup_check", "installed_main_invoked", "installed_backend_check",
                "data_preserved_after_normal_startup"))
            if not report["ok"]:
                raise RuntimeError("真实 Setup 安装/覆盖/配置保留验证失败。")
        finally:
            try:
                if uninstaller.is_file():
                    subprocess.run([str(uninstaller), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                                   check=True, timeout=120, capture_output=True)
                    # 卸载仅移除安装器管理的程序；现有资料、配置、合成凭据和网页登录缓存继续保留。
                    report["configuration_preserved"] = (report["configuration_preserved"]
                        and files_preserved(sentinels))
                    report["non_program_files_preserved"] = (report["non_program_files_preserved"]
                        and files_preserved(installed_sentinels))
                    if not report["configuration_preserved"] or not report["non_program_files_preserved"]:
                        report["ok"] = False
                elif report["same_version_installs"]:
                    raise RuntimeError("真实 Setup 缺少卸载程序，无法验证卸载后资料保留。")
            except Exception:
                report["ok"] = False
                raise
            finally:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not report["ok"]:
        raise RuntimeError("真实 Setup 卸载后资料或配置保留验证失败。")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("setup", type=Path)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify_setup(args.setup, args.bundle, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
