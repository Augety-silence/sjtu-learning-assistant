"""显式替换公开 Release：完整候选与持久备份就绪后才修改 tag 和资产。"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath

import prepare_release_evidence as proof
import verify_release_assets as assets


def require(value, message):
    assets.require(value, message)


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def release_identity(metadata):
    return (metadata.get("id"), metadata.get("tag_name"), metadata.get("draft"),
            metadata.get("name"), metadata.get("body"), metadata.get("prerelease"),
            assets.stable_asset_identity(metadata))


def release_lease(metadata):
    return assets.sha_bytes(json.dumps(release_identity(metadata), sort_keys=True).encode("utf-8"))


def tag_identity(repo, tag):
    value = json.loads(assets.gh(repo, "api", f"repos/{repo}/git/ref/tags/{tag}"))
    require(value.get("ref") == "refs/tags/" + tag and value.get("object", {}).get("type") in {"tag", "commit"}, "公开 tag 身份无效")
    identity = {"object": value["object"]["sha"], "commit": assets.remote_commit(repo, tag)}
    require(all(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha) for sha in identity.values()), "公开 tag 缺少完整对象 SHA")
    return identity


def replacement_names(version):
    prefix = "SJTU-Learning-Assistant-" + version
    primary = assets.public_names(version) | {prefix + "-macOS-arm64.zip", prefix + "-source.zip"}
    return primary | {name + ".sha256" for name in primary}


def authenticate_extra(repo, commit, run_id, attempt, name):
    run = json.loads(assets.gh(repo, "api", f"repos/{repo}/actions/runs/{run_id}"))
    listing = json.loads(assets.gh(repo, "api", f"repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100"))
    require(type(listing.get("total_count")) is int and listing["total_count"] <= 100 and len(listing.get("artifacts", [])) == listing["total_count"], "候选 artifact 清单不完整")
    matches = [item for item in listing["artifacts"] if item.get("name") == name]
    if matches:
        require(len(matches) == 1, "候选 Mac ZIP artifact 缺失或重复")
        item = matches[0]
    else:
        item = assets.replay_artifact(listing, name.rsplit("-", 1)[0], attempt)
        require(item is not None, "候选 Mac ZIP artifact 缺失")
    origin = item.get("workflow_run", {})
    repository_id = run.get("repository", {}).get("id")
    require(type(repository_id) is int and origin.get("id") == int(run_id) and origin.get("head_sha") == commit and origin.get("repository_id") == repository_id and origin.get("head_repository_id") == repository_id, "候选 Mac ZIP 来源不是同 run/SHA")
    require(item.get("expired") is False and type(item.get("id")) is int and item["id"] > 0 and type(item.get("size_in_bytes")) is int and 0 < item["size_in_bytes"] <= 4 * 1024**3 and re.fullmatch(r"sha256:[0-9a-f]{64}", item.get("digest", "")), "候选 Mac ZIP artifact 无效")
    return item


def verify_macos_zip(path, expected_tree):
    """安全重建 .app 的文件与符号链接，比较原生验收后的 bundle tree。"""
    with tempfile.TemporaryDirectory(prefix="sjtu-candidate-mac-") as temporary:
        root = Path(temporary)
        app = root / (proof.APP + ".app")
        links = []
        with zipfile.ZipFile(path) as archive:
            seen = set()
            total = 0
            for item in archive.infolist():
                pure = PurePosixPath(item.filename)
                require(item.filename not in seen and not pure.is_absolute() and ".." not in pure.parts and "\\" not in item.filename and ":" not in item.filename and not item.flag_bits & 1, "Mac ZIP 包含危险或重复成员")
                seen.add(item.filename)
                total += item.file_size
                require(item.file_size <= 2 * 1024**3 and total <= 4 * 1024**3, "Mac ZIP 超过大小限制")
                if pure.parts and pure.parts[0] == "__MACOSX":
                    continue
                require(pure.parts and pure.parts[0] == app.name, "Mac ZIP 没有对应应用根目录")
                destination = root.joinpath(*pure.parts)
                if item.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                elif (item.external_attr >> 16) & 0o170000 == 0o120000:
                    require(item.file_size <= 4096, "Mac ZIP 符号链接过长")
                    target = archive.read(item).decode("utf-8")
                    require(not Path(target).is_absolute() and (destination.parent / target).resolve().is_relative_to(app), "Mac ZIP 符号链接越界")
                    links.append((destination, target))
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(item) as source, destination.open("xb") as output:
                        shutil.copyfileobj(source, output)
            for destination, target in links:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.symlink_to(target)
        require(app.is_dir() and proof.tree_digest(app) == expected_tree, "Mac ZIP 与原生已验证 bundle 不一致")


def _safe_remote(metadata):
    remote = metadata.get("assets", [])
    names = [item.get("name") for item in remote]
    require(metadata.get("draft") is False and type(metadata.get("id")) is int and metadata["id"] > 0, "替换只允许现有公开 Release")
    require(remote and len(remote) <= 30 and len(set(names)) == len(names), "旧 Release 资产清单无效")
    require(all(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9._-]+", name) for name in names), "旧 Release 资产名称不安全")
    require(all(type(item.get("id")) is int and item["id"] > 0 and item.get("state") == "uploaded" and type(item.get("size")) is int and 0 < item["size"] <= 2 * 1024**3 for item in remote), "旧 Release 存在未完成资产")
    return remote


def _manifest(directory):
    return {path.name: {"sha256": proof.digest(path), "bytes": path.stat().st_size} for path in sorted(directory.iterdir())}


def prepare_replacement(repo, tag, commit, run_id, attempt, actor, directory, *, expected_tag=None, expected_release=None):
    version, _ = proof.validate_identity(tag, commit, candidate=True)
    provenance, native = assets.authenticate_native_run(repo, commit, run_id, attempt, actor)
    previous = assets.release_metadata(repo, tag)
    remote = _safe_remote(previous)
    old_tag = tag_identity(repo, tag)
    require(expected_tag is None or old_tag == expected_tag, "构建期间旧 tag lease 变化")
    require(expected_release is None or release_lease(previous) == expected_release, "构建期间旧 Release lease 变化")
    require(not directory.exists(), "替换工作目录必须不存在")
    directory.mkdir(parents=True)
    staging = directory / "native"
    staging.mkdir()
    assets.merge_native_evidence(repo, version, staging, native)
    synthetic = {"draft": True, "tag_name": tag, "assets": [
        {"name": name, "state": "uploaded", "size": (staging / name).stat().st_size,
         "digest": "sha256:" + proof.digest(staging / name), "uploader": {"login": assets.BOT}}
        for name in sorted(assets.public_names(version))]}
    # 此 manifest 只表示本地候选；可信来源仍由同 run Actions 与原生证据验证。
    assets.verify_directory(staging, tag, commit, synthetic, provenance, candidate=True)
    candidates = directory / "candidates"
    candidates.mkdir()
    for name in assets.public_names(version):
        for current in (name, name + ".sha256"):
            shutil.copyfile(staging / current, candidates / current)
    zip_name = "SJTU-Learning-Assistant-" + version + "-macOS-arm64.zip"
    extra = authenticate_extra(repo, commit, run_id, attempt, f"SJTU-macos-zip-{run_id}-{attempt}")
    additions = directory / "maczip"
    assets.download_native_artifact(repo, extra, additions, {zip_name, zip_name + ".sha256"})
    assets.checksum(additions / zip_name)
    verify_macos_zip(additions / zip_name, assets.read_json(staging / "mac-evidence.json")["application"]["bundle_tree_sha256"])
    for path in additions.iterdir():
        shutil.copyfile(path, candidates / path.name)
    source = candidates / ("SJTU-Learning-Assistant-" + version + "-source.zip")
    subprocess.run(["git", "-C", str(proof.ROOT), "archive", "--format=zip", "--prefix=sjtu-learning-assistant-" + version + "/", "--output=" + str(source), commit], check=True, timeout=600)
    proof.write_checksum(source)
    require({path.name for path in candidates.iterdir()} == replacement_names(version), "候选资产集不完整")
    for path in candidates.iterdir():
        if not path.name.endswith(".sha256"):
            assets.checksum(path)
    # 所有候选完成后才下载备份；任何失败均尚未触碰公开资产或 tag。
    backup = directory / "backup"
    backup.mkdir()
    assets.gh(repo, "release", "download", tag, "--dir", str(backup))
    require({path.name for path in backup.iterdir()} == {item["name"] for item in remote}, "旧资产备份清单不一致")
    for item in remote:
        path = backup / item["name"]
        require(path.is_file() and not path.is_symlink() and path.stat().st_size == item["size"], "旧资产备份大小不一致")
        if item.get("digest"):
            require(item["digest"] == "sha256:" + proof.digest(path), "旧资产备份 digest 不一致")
    require(release_identity(assets.release_metadata(repo, tag)) == release_identity(previous) and tag_identity(repo, tag) == old_tag, "备份期间 tag 或公开资产发生并发修改")
    plan = dict(schema_version=1, state="prepared", repository=repo, tag=tag, commit=commit,
                run_id=run_id, attempt=attempt, actor=actor, provenance=provenance,
                native=native, maczip_artifact=extra, old_tag=old_tag, previous=previous,
                candidates=_manifest(candidates), backups=_manifest(backup), affected=[],
                tag_changed=False, restored=False)
    write_json(directory / "transaction.json", plan)
    write_json(directory / "release-before.json", previous)
    return plan


def _check_files(directory, manifest):
    require({path.name for path in directory.iterdir()} == set(manifest), "事务文件清单变化")
    require(all(path.is_file() and not path.is_symlink() and path.stat().st_size == manifest[path.name]["bytes"] and proof.digest(path) == manifest[path.name]["sha256"] for path in directory.iterdir()), "事务文件字节变化")


def _push_tag(tag, expected, target):
    # GitHub REST update-ref 没有 CAS；Git receive-pack 的 lease 原子比较旧对象。
    subprocess.run(["git", "-C", str(proof.ROOT), "push", "origin",
                    "--force-with-lease=refs/tags/" + tag + ":" + expected,
                    target + ":refs/tags/" + tag], check=True, timeout=120)


def _settled_tag_identity(repo, tag, expected, *, attempts=8, delay=1.5):
    """强推后立即回读 refs 会读到旧值（读后写延迟），短暂重试后再判定，避免误触发回滚。"""
    identity = None
    for attempt in range(attempts):
        identity = tag_identity(repo, tag)
        if identity == expected:
            return identity
        if attempt + 1 < attempts:
            time.sleep(delay)
    return identity


def _asset(repo, tag, name):
    current = assets.release_metadata(repo, tag)
    require(current.get("draft") is False, "公开 Release 状态变化")
    matches = [item for item in current.get("assets", []) if item.get("name") == name]
    require(len(matches) <= 1, "资产名称重复")
    return matches[0] if matches else None


def _same_asset(current, expected):
    if current is None or expected is None:
        return current is expected
    return assets.stable_asset_identity({"assets": [current]}) == assets.stable_asset_identity({"assets": [expected]})


def _replace_one(repo, tag, path, expected):
    current = _asset(repo, tag, path.name)
    require(_same_asset(current, expected), "目标资产已被并发修改")
    if current is not None:
        assets.gh(repo, "api", "--method", "DELETE", f"repos/{repo}/releases/assets/{current['id']}")
    assets.gh(repo, "release", "upload", tag, str(path))
    uploaded = _asset(repo, tag, path.name)
    require(uploaded and uploaded.get("state") == "uploaded" and uploaded.get("size") == path.stat().st_size and uploaded.get("digest") == "sha256:" + proof.digest(path), "替换资产上传或 digest 失败")


def restore(directory, plan):
    require(plan.get("schema_version") == 1 and plan.get("state") in {"applying", "completed", "restored", "restore_failed"}, "恢复事务状态无效")
    _check_files(directory / "backup", plan["backups"])
    failures = []
    repo, tag = plan["repository"], plan["tag"]
    old = {item["name"]: item for item in plan["previous"]["assets"]}
    for name in reversed(plan["affected"]):
        try:
            current = _asset(repo, tag, name)
            if name in old and (_same_asset(current, old[name]) or current and current.get("digest") == "sha256:" + plan["backups"][name]["sha256"] and current.get("size") == plan["backups"][name]["bytes"]):
                continue
            # 恢复只认本事务的新字节，不能删除其他并发上传。
            require(current is None or current.get("digest") == "sha256:" + plan["candidates"][name]["sha256"], "恢复目标被其他任务修改")
            if current is not None:
                assets.gh(repo, "api", "--method", "DELETE", f"repos/{repo}/releases/assets/{current['id']}")
            if name in old:
                assets.gh(repo, "release", "upload", tag, str(directory / "backup" / name))
                restored = _asset(repo, tag, name)
                require(restored and restored.get("size") == plan["backups"][name]["bytes"] and restored.get("digest") == "sha256:" + plan["backups"][name]["sha256"], "旧资产恢复校验失败")
        except Exception:
            failures.append(name)
    if plan["tag_changed"]:
        try:
            if tag_identity(repo, tag) != plan["old_tag"]:
                _push_tag(tag, plan["commit"], plan["old_tag"]["object"])
            require(_settled_tag_identity(repo, tag, plan["old_tag"]) == plan["old_tag"], "旧 tag 恢复校验失败")
        except Exception:
            failures.append("tag")
    plan["restored"] = not failures
    plan["state"] = "restored" if not failures else "restore_failed"
    plan["restore_failures"] = failures
    write_json(directory / "transaction.json", plan)
    require(not failures, "部分恢复失败；保留完整备份与事务报告")


def recover_interrupted(directory, plan):
    """显式从 mutation 前持久备份推断已受影响资产，不覆盖未知上传。"""
    require(plan.get("schema_version") == 1 and plan.get("state") == "prepared", "中断恢复只接受持久备份中的 prepared 计划")
    _check_files(directory / "backup", plan["backups"])
    repo, tag = plan["repository"], plan["tag"]
    require(isinstance(repo, str) and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo), "恢复 repository 无效")
    require(isinstance(tag, str) and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?", tag), "恢复 tag 无效")
    require(type(plan["old_tag"]) is dict and set(plan["old_tag"]) == {"object", "commit"} and all(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (*plan["old_tag"].values(), plan["commit"])), "恢复 tag 对象 SHA 无效")
    require(plan["previous"].get("tag_name") == tag, "恢复 tag 与旧 Release 不一致")
    old = {item["name"]: item for item in _safe_remote(plan["previous"])}
    require(set(old) == set(plan["backups"]), "旧资产与备份 manifest 不一致")
    candidates = plan["candidates"]
    require(type(candidates) is dict and candidates and all(
        isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9._-]+", name)
        and type(entry) is dict and set(entry) == {"sha256", "bytes"}
        and isinstance(entry["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
        and type(entry["bytes"]) is int and 0 < entry["bytes"] <= 2 * 1024**3
        for name, entry in candidates.items()), "候选恢复 manifest 无效")
    metadata = assets.release_metadata(repo, tag)
    require(all(metadata.get(field) == plan["previous"].get(field) for field in ("id", "tag_name", "draft", "name", "body", "prerelease")) and metadata.get("draft") is False, "公开 Release 身份或说明已变化，需人工核查")
    remote = metadata.get("assets", [])
    current = {item.get("name"): item for item in remote}
    require(len(current) == len(remote) and set(current) <= set(old) | set(candidates), "存在未知并发上传，需人工核查")
    candidate_tag = {"object": plan["commit"], "commit": plan["commit"]}
    actual_tag = tag_identity(repo, tag)
    require(actual_tag in (plan["old_tag"], candidate_tag), "tag 已被其他任务修改，需人工核查")

    def unchanged(name, item):
        return _same_asset(item, old[name]) or item is not None and item.get("state") == "uploaded" and item.get("digest") == "sha256:" + plan["backups"][name]["sha256"] and item.get("size") == plan["backups"][name]["bytes"]

    # 所有未知或无 digest 的上传必须先拒绝，再开始任何删除/上传/tag 更新。
    for name in set(old) - set(candidates):
        require(unchanged(name, current.get(name)), "未受影响资产已变化，需人工核查：" + name)
    affected = []
    for name, entry in sorted(candidates.items()):
        item = current.get(name)
        if name in old and unchanged(name, item):
            continue
        if item is None:
            if name in old:
                affected.append(name)
            continue
        require(item.get("state") == "uploaded" and item.get("digest") == "sha256:" + entry["sha256"] and item.get("size") == entry["bytes"], "未知或无 digest 的上传禁止覆盖，需人工核查：" + name)
        affected.append(name)
    plan["affected"] = affected
    plan["tag_changed"] = actual_tag != plan["old_tag"]
    plan["state"] = "applying"
    write_json(directory / "transaction.json", plan)
    restore(directory, plan)
    return plan


def apply_replacement(directory, *, retarget_tag=False):
    plan = assets.read_json(directory / "transaction.json")
    require(plan.get("schema_version") == 1 and plan.get("state") == "prepared", "事务不是已准备状态")
    repo, tag, commit = plan["repository"], plan["tag"], plan["commit"]
    proof.validate_identity(tag, commit, candidate=True)
    _check_files(directory / "candidates", plan["candidates"])
    _check_files(directory / "backup", plan["backups"])
    require(assets.authenticate_native_run(repo, commit, plan["run_id"], plan["attempt"], plan["actor"]) == (plan["provenance"], plan["native"]), "同 run 原生证据发生变化")
    require(authenticate_extra(repo, commit, plan["run_id"], plan["attempt"], plan["maczip_artifact"]["name"]) == plan["maczip_artifact"], "Mac ZIP artifact 发生变化")
    require(release_identity(assets.release_metadata(repo, tag)) == release_identity(plan["previous"]), "公开 Release 或资产 lease 变化")
    require(tag_identity(repo, tag) == plan["old_tag"], "旧 tag lease 变化")
    require(retarget_tag or plan["old_tag"]["commit"] == commit, "候选 tag 需要显式授权 lease 更新")
    old = {item["name"]: item for item in plan["previous"]["assets"]}
    plan["state"] = "applying"
    write_json(directory / "transaction.json", plan)
    try:
        if plan["old_tag"]["commit"] != commit:
            plan["tag_changed"] = True
            write_json(directory / "transaction.json", plan)
            _push_tag(tag, plan["old_tag"]["object"], commit)
            require(_settled_tag_identity(repo, tag, {"object": commit, "commit": commit})
                    == {"object": commit, "commit": commit}, "候选 tag 更新后身份不一致")
        final_tag = {"object": commit, "commit": commit} if plan["tag_changed"] else plan["old_tag"]
        for name in sorted(plan["candidates"]):
            require(tag_identity(repo, tag) == final_tag, "资产替换期间 tag lease 变化")
            plan["affected"].append(name)
            write_json(directory / "transaction.json", plan)
            _replace_one(repo, tag, directory / "candidates" / name, old.get(name))
        current = assets.release_metadata(repo, tag)
        require(all(current.get(field) == plan["previous"].get(field) for field in ("id", "tag_name", "draft", "name", "body", "prerelease")) and current.get("draft") is False, "公开 Release 身份或说明改变")
        current_assets = {item["name"]: item for item in current.get("assets", [])}
        require(len(current_assets) == len(current.get("assets", [])) and set(current_assets) == set(old) | set(plan["candidates"]), "最终资产清单出现并发变更")
        require(all(_same_asset(current_assets.get(name), item) for name, item in old.items() if name not in plan["candidates"]), "未受影响资产发生并发变更")
        for name, entry in plan["candidates"].items():
            item = _asset(repo, tag, name)
            require(item and item.get("digest") == "sha256:" + entry["sha256"] and item.get("size") == entry["bytes"], "最终资产校验失败")
        plan["state"] = "completed"
        write_json(directory / "transaction.json", plan)
    except BaseException:
        restore(directory, plan)
        raise
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("lease", "prepare", "apply", "restore"))
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--replace-published", action="store_true", required=True)
    parser.add_argument("--repo")
    parser.add_argument("--tag")
    parser.add_argument("--release-commit")
    parser.add_argument("--release-run")
    parser.add_argument("--run-attempt")
    parser.add_argument("--actor")
    parser.add_argument("--retarget-tag", action="store_true")
    parser.add_argument("--recover-interrupted", action="store_true", help="显式从 prepared 持久备份重建中断事务；未知上传必须人工核查")
    parser.add_argument("--expected-tag-object")
    parser.add_argument("--expected-tag-commit")
    parser.add_argument("--expected-release-lease")
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args(argv)
    try:
        require(not args.recover_interrupted or args.action == "restore", "中断恢复开关仅允许 restore 操作")
        if args.action == "lease":
            metadata = assets.release_metadata(args.repo, args.tag)
            _safe_remote(metadata)
            tag = tag_identity(args.repo, args.tag)
            require(args.github_output is not None, "lease 输出路径必填")
            with args.github_output.open("a", encoding="utf-8") as stream:
                stream.write(f"old_tag_object={tag['object']}\nold_tag_commit={tag['commit']}\nrelease_lease={release_lease(metadata)}\n")
        elif args.action == "prepare":
            require(args.repo and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo), "显式 repository 必填")
            require(args.directory is not None, "替换工作目录必填")
            expected = {"object": args.expected_tag_object, "commit": args.expected_tag_commit} if args.expected_tag_object and args.expected_tag_commit else None
            prepare_replacement(args.repo, args.tag, args.release_commit, args.release_run, args.run_attempt, args.actor, args.directory, expected_tag=expected, expected_release=args.expected_release_lease)
        elif args.action == "apply":
            require(args.directory is not None, "替换工作目录必填")
            apply_replacement(args.directory, retarget_tag=args.retarget_tag)
        else:
            require(args.directory is not None, "替换工作目录必填")
            plan = assets.read_json(args.directory / "transaction.json")
            if args.recover_interrupted:
                recover_interrupted(args.directory, plan)
            else:
                restore(args.directory, plan)
    except Exception as error:
        print("公开 Release 替换失败：" + str(error), file=__import__("sys").stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
