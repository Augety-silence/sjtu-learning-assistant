"""公开资产事务、原生证据前置与 tag lease 的失败路径。"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import replace_release_assets as replace
import verify_release_assets as assets
import prepare_release_evidence as proof


class CandidateIdentityTests(unittest.TestCase):
    def test_candidate_skips_only_tag_equality_and_keeps_head_clean_code(self):
        sha = "b" * 40
        calls = []
        def git(*arguments):
            calls.append(arguments)
            return sha if arguments == ("rev-parse", "HEAD") else ""
        with patch.object(proof, "project_version", return_value="2.1.5"), patch.object(proof, "git", side_effect=git), patch.object(proof, "digest", return_value="c" * 64):
            version, code = proof.validate_identity("v2.1.5", sha, candidate=True)
        self.assertEqual("2.1.5", version)
        self.assertEqual(set(proof.CODE_PATHS), set(code))
        self.assertIn(("status", "--porcelain", "--untracked-files=all"), calls)
        self.assertFalse(any("refs/tags" in str(call) for call in calls))

    def test_default_still_rejects_different_tag_and_published_initialize(self):
        with patch.object(proof, "project_version", return_value="2.1.5"), patch.object(proof, "git", side_effect=["b" * 40, "a" * 40]), self.assertRaisesRegex(ValueError, "tag/release commit mismatch"):
            proof.validate_identity("v2.1.5", "b" * 40)
        with patch.object(proof, "validate_identity"), patch.object(assets, "remote_commit", return_value="b" * 40), patch.object(assets, "release_metadata", return_value={"draft": False}), patch.object(assets, "gh") as gh:
            self.assertFalse(assets.initialize("owner/repo", "v2.1.5", "b" * 40))
        gh.assert_not_called()

    def test_explicit_initialize_never_mutates_published_or_tag(self):
        with patch.object(proof, "validate_identity") as identity, patch.object(assets, "remote_commit") as remote, patch.object(assets, "release_metadata", return_value={"draft": False}), patch.object(assets, "gh") as gh:
            self.assertTrue(assets.initialize("owner/repo", "v2.1.5", "b" * 40, replace_published=True))
        identity.assert_called_once_with("v2.1.5", "b" * 40, candidate=True)
        remote.assert_not_called()
        gh.assert_not_called()


class ReplacementTransactionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.directory = self.root / "transaction"
        self.directory.mkdir()
        (self.directory / "candidates").mkdir()
        (self.directory / "backup").mkdir()
        self.tag = {"object": "a" * 40, "commit": "a" * 40}
        self.next_id = 20
        self.remote = {"id": 7, "tag_name": "v2.1.5", "draft": False, "name": "original title", "body": "original notes", "prerelease": False, "assets": []}
        for name, data in (("a.zip", b"old-a"), ("b.exe", b"old-b")):
            path = self.directory / "backup" / name
            path.write_bytes(data)
            self.remote["assets"].append(self.item(path))
        for name, data in (("a.zip", b"candidate-a"), ("b.exe", b"candidate-b"), ("c.dmg", b"candidate-c")):
            (self.directory / "candidates" / name).write_bytes(data)
        self.previous = copy.deepcopy(self.remote)
        self.old_tag = self.tag.copy()
        self.plan = dict(schema_version=1, state="prepared", repository="owner/repo", tag="v2.1.5", commit="b" * 40,
                         run_id="123", attempt="1", actor="owner", provenance={"source_commit": "b" * 40},
                         native={"macos": {"id": 1}, "windows": {"id": 2}}, maczip_artifact={"name": "SJTU-macos-zip-123-1", "id": 3},
                         old_tag=self.old_tag.copy(), previous=self.previous,
                         candidates=replace._manifest(self.directory / "candidates"), backups=replace._manifest(self.directory / "backup"), affected=[], tag_changed=False, restored=False)
        replace.write_json(self.directory / "transaction.json", self.plan)
        self.calls = []
        self.fail_upload = None

    def item(self, path):
        self.next_id += 1
        return dict(id=self.next_id, name=path.name, state="uploaded", size=path.stat().st_size,
                    digest="sha256:" + proof.digest(path), download_count=0)

    def metadata(self, repo, tag):
        return copy.deepcopy(self.remote)

    def gh(self, repo, *args):
        self.calls.append(args)
        if args[:3] == ("api", "--method", "DELETE"):
            identity = int(args[3].rsplit("/", 1)[1])
            self.remote["assets"] = [item for item in self.remote["assets"] if item["id"] != identity]
        elif args[:2] == ("release", "upload"):
            path = Path(args[3])
            if path.name == self.fail_upload and "candidates" in path.parts:
                self.fail_upload = None
                raise ValueError("synthetic upload failure")
            self.remote["assets"].append(self.item(path))
        else:
            self.fail("unexpected GitHub mutation " + str(args))
        return ""

    def push(self, tag, expected, target):
        self.assertEqual(expected, self.tag["object"])
        self.calls.append(("tag-lease", expected, target))
        self.tag = {"object": target, "commit": target}

    def stack(self):
        stack = ExitStack()
        stack.enter_context(patch.object(proof, "validate_identity", return_value=("2.1.5", {})))
        stack.enter_context(patch.object(assets, "authenticate_native_run", return_value=(self.plan["provenance"], self.plan["native"])))
        stack.enter_context(patch.object(replace, "authenticate_extra", return_value=self.plan["maczip_artifact"]))
        stack.enter_context(patch.object(assets, "release_metadata", side_effect=self.metadata))
        stack.enter_context(patch.object(replace, "tag_identity", side_effect=lambda repo, tag: self.tag.copy()))
        stack.enter_context(patch.object(replace, "_push_tag", side_effect=self.push))
        stack.enter_context(patch.object(assets, "gh", side_effect=self.gh))
        return stack

    def test_success_keeps_release_published_and_uses_tag_lease_before_assets(self):
        with self.stack():
            plan = replace.apply_replacement(self.directory, retarget_tag=True)
        self.assertEqual("completed", plan["state"])
        self.assertEqual("b" * 40, self.tag["commit"])
        self.assertEqual("tag-lease", self.calls[0][0])
        self.assertEqual(7, self.remote["id"])
        self.assertFalse(self.remote["draft"])
        self.assertEqual("original notes", self.remote["body"])
        self.assertEqual(set(self.plan["candidates"]), {item["name"] for item in self.remote["assets"]})

    def test_failure_after_delete_restores_all_affected_bytes_and_old_tag(self):
        self.fail_upload = "b.exe"
        with self.stack(), self.assertRaisesRegex(ValueError, "upload failure"):
            replace.apply_replacement(self.directory, retarget_tag=True)
        final = json.loads((self.directory / "transaction.json").read_text())
        self.assertTrue(final["restored"])
        self.assertEqual("restored", final["state"])
        self.assertEqual(self.old_tag, self.tag)
        self.assertEqual({item["name"]: item["digest"] for item in self.previous["assets"]}, {item["name"]: item["digest"] for item in self.remote["assets"]})

    def test_concurrent_tag_or_asset_change_fails_before_any_mutation(self):
        for change in ("tag", "asset"):
            self.tag = self.old_tag.copy()
            self.remote = copy.deepcopy(self.previous)
            if change == "tag":
                self.tag["object"] = "d" * 40
            else:
                self.remote["assets"][0]["digest"] = "sha256:" + "d" * 64
            with self.subTest(change=change), self.stack(), self.assertRaisesRegex(ValueError, "lease"):
                replace.apply_replacement(self.directory, retarget_tag=True)
            self.assertEqual([], self.calls)

    def test_candidate_or_backup_corruption_fails_before_tag_or_github(self):
        for folder in ("candidates", "backup"):
            path = self.directory / folder / "a.zip"
            previous = path.read_bytes()
            path.write_bytes(b"modified")
            with self.subTest(folder=folder), self.stack(), self.assertRaisesRegex(ValueError, "字节变化"):
                replace.apply_replacement(self.directory, retarget_tag=True)
            path.write_bytes(previous)
            self.assertEqual([], self.calls)

    def test_download_counter_change_does_not_reject_same_bytes(self):
        self.remote["assets"][0]["download_count"] = 500
        with self.stack():
            self.assertEqual("completed", replace.apply_replacement(self.directory, retarget_tag=True)["state"])

    def test_unchanged_legacy_asset_without_digest_is_not_a_restore_failure(self):
        for item in self.remote["assets"]:
            item.pop("digest")
        self.plan["previous"] = copy.deepcopy(self.remote)
        replace.write_json(self.directory / "transaction.json", self.plan)
        with self.stack(), patch.object(replace, "_replace_one", side_effect=ValueError("before deletion")), self.assertRaisesRegex(ValueError, "before deletion"):
            replace.apply_replacement(self.directory, retarget_tag=True)
        final = json.loads((self.directory / "transaction.json").read_text())
        self.assertTrue(final["restored"])
        self.assertEqual(self.old_tag, self.tag)
        self.assertFalse(any(call[:3] == ("api", "--method", "DELETE") for call in self.calls))

    def test_unaffected_old_assets_and_release_metadata_are_preserved(self):
        path = self.directory / "backup" / "unchanged.txt"
        path.write_bytes(b"untouched old asset")
        item = self.item(path)
        self.remote["assets"].append(item)
        self.plan["previous"] = copy.deepcopy(self.remote)
        self.plan["backups"] = replace._manifest(self.directory / "backup")
        replace.write_json(self.directory / "transaction.json", self.plan)
        with self.stack():
            replace.apply_replacement(self.directory, retarget_tag=True)
        self.assertIn(item, self.remote["assets"])
        self.assertEqual("original title", self.remote["name"])
        self.assertEqual("original notes", self.remote["body"])
        self.assertFalse(self.remote["prerelease"])

    def test_native_failure_prevents_backup_tag_and_asset_mutation(self):
        with patch.object(proof, "validate_identity", return_value=("2.1.5", {})), patch.object(assets, "authenticate_native_run", side_effect=ValueError("native gate failed")), patch.object(assets, "gh") as gh, patch.object(replace, "_push_tag") as push, self.assertRaisesRegex(ValueError, "native gate failed"):
            replace.prepare_replacement("owner/repo", "v2.1.5", "b" * 40, "123", "1", "owner", self.root / "not-created")
        gh.assert_not_called()
        push.assert_not_called()
        self.assertFalse((self.root / "not-created").exists())

    def test_tag_push_is_compare_and_swap_on_only_the_tag_ref(self):
        with patch.object(replace.subprocess, "run") as run:
            replace._push_tag("v2.1.5", "a" * 40, "b" * 40)
        command = run.call_args.args[0]
        self.assertIn("--force-with-lease=refs/tags/v2.1.5:" + "a" * 40, command)
        self.assertIn("b" * 40 + ":refs/tags/v2.1.5", command)
        self.assertNotIn("--force", command)

    def test_prepared_durable_backup_recovers_hard_interruption_without_candidate_files(self):
        self.tag = {"object": self.plan["commit"], "commit": self.plan["commit"]}
        self.remote["assets"] = [self.item(self.directory / "candidates" / name) for name in ("a.zip", "c.dmg")]
        shutil.rmtree(self.directory / "candidates")
        with self.stack():
            restored = replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
        self.assertEqual("restored", restored["state"])
        self.assertEqual(["a.zip", "b.exe", "c.dmg"], restored["affected"])
        self.assertEqual(self.old_tag, self.tag)
        self.assertEqual({item["name"]: item["digest"] for item in self.previous["assets"]}, {item["name"]: item["digest"] for item in self.remote["assets"]})

    def test_ordinary_restore_does_not_accept_a_prepared_backup(self):
        with self.stack(), self.assertRaisesRegex(ValueError, "状态无效"):
            replace.restore(self.directory, copy.deepcopy(self.plan))
        self.assertEqual([], self.calls)

    def test_interrupted_recovery_leaves_unchanged_assets_and_old_tag_untouched(self):
        original = copy.deepcopy(self.remote)
        with self.stack():
            restored = replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
        self.assertEqual([], restored["affected"])
        self.assertFalse(restored["tag_changed"])
        self.assertEqual([], self.calls)
        self.assertEqual(original, self.remote)

    def test_interrupted_recovery_accepts_old_backup_digest_with_a_new_asset_id(self):
        self.remote["assets"][0]["id"] = 500
        before = copy.deepcopy(self.remote)
        with self.stack():
            restored = replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
        self.assertEqual([], restored["affected"])
        self.assertEqual(before, self.remote)
        self.assertEqual([], self.calls)

    def test_interrupted_recovery_reverts_only_tag_when_assets_never_changed(self):
        self.tag = {"object": self.plan["commit"], "commit": self.plan["commit"]}
        with self.stack():
            restored = replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
        self.assertEqual([], restored["affected"])
        self.assertEqual(self.old_tag, self.tag)
        self.assertEqual([("tag-lease", self.plan["commit"], self.old_tag["object"])], self.calls)

    def test_interrupted_recovery_rejects_unknown_or_digestless_upload_before_mutation(self):
        for digest in ("sha256:" + "d" * 64, None):
            self.remote = copy.deepcopy(self.previous)
            self.remote["assets"][0]["digest"] = digest
            with self.subTest(digest=digest), self.stack(), self.assertRaisesRegex(ValueError, "人工核查"):
                replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
            self.assertEqual([], self.calls)
        self.remote = copy.deepcopy(self.previous)
        self.remote["assets"].append(dict(id=99, name="unknown-upload.txt", state="uploaded", size=1, digest="sha256:" + "d" * 64))
        with self.stack(), self.assertRaisesRegex(ValueError, "人工核查"):
            replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
        self.assertEqual([], self.calls)
        self.remote = copy.deepcopy(self.previous)
        self.remote["assets"].append(dict(id=100, name="c.dmg", state="uploaded", size=self.plan["candidates"]["c.dmg"]["bytes"], digest=None))
        with self.stack(), self.assertRaisesRegex(ValueError, "无 digest"):
            replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
        self.assertEqual([], self.calls)

    def test_interrupted_recovery_rejects_changed_release_or_unrelated_tag(self):
        for kind in ("notes", "tag"):
            self.remote = copy.deepcopy(self.previous)
            self.tag = self.old_tag.copy()
            if kind == "notes":
                self.remote["body"] = "another publisher notes"
            else:
                self.tag = {"object": "d" * 40, "commit": "d" * 40}
            with self.subTest(kind=kind), self.stack(), self.assertRaisesRegex(ValueError, "人工核查"):
                replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
            self.assertEqual([], self.calls)

    def test_interrupted_recovery_rejects_damaged_backup_before_remote_checks(self):
        (self.directory / "backup" / "a.zip").write_bytes(b"damaged backup")
        with self.stack(), self.assertRaisesRegex(ValueError, "字节变化"):
            replace.recover_interrupted(self.directory, copy.deepcopy(self.plan))
        self.assertEqual([], self.calls)


    def test_stale_tag_read_after_lease_push_does_not_trigger_rollback(self):
        stale = {"left": 2}
        def tag_id(repo, tag):
            if self.tag["commit"] != self.old_tag["commit"] and stale["left"]:
                stale["left"] -= 1
                return self.old_tag.copy()
            return self.tag.copy()
        with self.stack() as stack:
            stack.enter_context(patch.object(replace, "tag_identity", side_effect=tag_id))
            stack.enter_context(patch.object(replace.time, "sleep"))
            plan = replace.apply_replacement(self.directory, retarget_tag=True)
        self.assertEqual("completed", plan["state"])
        self.assertEqual("b" * 40, self.tag["commit"])
        self.assertEqual(1, sum(1 for call in self.calls if call[0] == "tag-lease"))


class MacZipAndWorkflowTests(unittest.TestCase):
    def test_mac_zip_compares_native_tree_and_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / (proof.APP + ".app")
            app.mkdir()
            (app / "file").write_bytes(b"native verified bytes")
            archive = root / "app.zip"
            with zipfile.ZipFile(archive, "w") as stream:
                stream.write(app / "file", app.name + "/file")
            replace.verify_macos_zip(archive, proof.tree_digest(app))
            with self.assertRaisesRegex(ValueError, "原生已验证"):
                replace.verify_macos_zip(archive, "a" * 64)
            with zipfile.ZipFile(archive, "w") as stream:
                stream.writestr("../escape", b"bad")
            with self.assertRaisesRegex(ValueError, "危险"):
                replace.verify_macos_zip(archive, "a" * 64)

    def test_publisher_never_moves_the_tag_and_preflight_has_headroom(self):
        source = (ROOT / ".github/workflows/release.yml").read_text()
        publisher = source.split("  publish-release:\n", 1)[1]
        permissions = publisher.split("    permissions:\n", 1)[1].split("    steps:\n", 1)[0]
        self.assertIn("contents: write", permissions)
        # GITHUB_TOKEN 无法推送含 workflow 变更的 tag；该键也不是合法的 permissions 字段。
        self.assertNotIn("workflows:", permissions)
        self.assertNotIn("--retarget-tag", publisher)
        initialize = source.split("  initialize:\n", 1)[1].split("  release-checks:\n", 1)[0]
        self.assertIn('test "$(git rev-parse "refs/tags/$RELEASE_TAG^{commit}")" = "$COMMIT"', initialize)
        preflight = source.split("  windows-preflight:\n", 1)[1].split("    steps:\n", 1)[0]
        self.assertIn("timeout-minutes: 60", preflight)

    def test_workflow_default_false_native_jobs_and_persistent_backup_order(self):
        source = (ROOT / ".github/workflows/release.yml").read_text()
        option = source.split("      replace_published:\n", 1)[1].split("      use_local_macos:", 1)[0]
        self.assertIn("default: false", option)
        publisher = source.split("  publish-release:\n", 1)[1].split("  publish-macos-zip:\n", 1)[0]
        self.assertIn("needs.windows-release.result == 'success'", publisher)
        self.assertIn("needs.macos-release.result == 'success'", publisher)
        self.assertLess(publisher.index("replace_release_assets.py prepare"), publisher.index("SJTU-published-backup-"))
        self.assertLess(publisher.index("SJTU-published-backup-"), publisher.index("replace_release_assets.py apply"))
        self.assertIn("retention-days: 90", publisher)
        for job in ("windows-release", "macos-release"):
            following = "macos-release" if job == "windows-release" else "publish-release"
            part = source.split("  " + job + ":\n", 1)[1].split("\n  " + following + ":\n", 1)[0]
            self.assertIn("if: needs.initialize.outputs.replace_published != 'true'", part)

    def test_candidate_identity_and_native_preparation_are_explicit_on_both_hosts(self):
        source = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.replace_published || false", source)
        initialize = source.split("  initialize:\n", 1)[1].split("  release-checks:\n", 1)[0]
        self.assertIn('COMMIT="$(git rev-parse "$GITHUB_SHA^{commit}")"', initialize)
        self.assertIn('COMMIT="$(git rev-parse "refs/tags/$RELEASE_TAG^{commit}")"', initialize)
        self.assertIn('identity --tag "$RELEASE_TAG" --release-commit "$COMMIT" "${CANDIDATE_ARGS[@]}"', initialize)
        windows = source.split("  windows-release:\n", 1)[1].split("  macos-release:\n", 1)[0]
        self.assertIn('if ($env:REPLACE_PUBLISHED -eq "true") { $CandidateArgs += "--candidate-commit" }', windows)
        self.assertIn('identity --tag $env:RELEASE_TAG --release-commit $env:RELEASE_COMMIT @CandidateArgs', windows)
        preparation = windows.split('scripts/prepare_release_evidence.py --platform windows', 1)[1].split('      - name:', 1)[0]
        self.assertIn('dist/release-evidence @CandidateArgs', preparation)
        mac = source.split("  macos-release:\n", 1)[1].split("  publish-release:\n", 1)[0]
        self.assertIn('identity --tag "$RELEASE_TAG" --release-commit "$RELEASE_COMMIT" "${CANDIDATE_ARGS[@]}"', mac)
        preparation = mac.split('scripts/prepare_release_evidence.py --platform macos', 1)[1].split('      - name:', 1)[0]
        self.assertIn('dist/release-evidence "${CANDIDATE_ARGS[@]}"', preparation)

    def test_replacement_excludes_later_public_uploads_and_default_routes_remain(self):
        source = (ROOT / ".github/workflows/release.yml").read_text()
        publisher = source.split("  publish-release:\n", 1)[1].split("  publish-macos-zip:\n", 1)[0]
        default = publisher.split('then promote\n', 1)[1].split('      - name:', 1)[0]
        self.assertIn("if: needs.initialize.outputs.replace_published != 'true'", default)
        self.assertIn('scripts/verify_release_assets.py publish', default)
        self.assertIn('needs.release-checks.result == \'success\'', publisher)
        self.assertIn('needs.windows-release.result == \'success\'', publisher)
        self.assertIn('needs.macos-release.result == \'success\'', publisher)
        zip_job = source.split("  publish-macos-zip:\n", 1)[1].split("  publish-source:\n", 1)[0]
        source_job = source.split("  publish-source:\n", 1)[1]
        for job in (zip_job, source_job):
            self.assertIn("if: needs.initialize.outputs.replace_published != 'true'", job)
            self.assertIn('gh release upload "$RELEASE_TAG"', job)
            self.assertNotIn('--clobber', job)
        self.assertIn('actions/download-artifact@v4', zip_job)
        self.assertIn('git archive --format=zip', source_job)

    @unittest.skipIf(sys.platform == 'win32', '公开资产上传步骤在 Ubuntu 执行。')
    def test_source_upload_preserves_release_channel_with_actual_shell(self):
        source = (ROOT / '.github/workflows/release.yml').read_text()
        source_job = source.split('  publish-source:\n', 1)[1]
        branch = source_job.split('          case "$RELEASE_TAG" in\n', 1)[1].split('          esac\n', 1)[0]
        script = 'gh() { printf "%s\\n" "$@"; }\ncase "$RELEASE_TAG" in\n' + branch + 'esac\n'
        for tag, preview in (('v2.1.7', False), ('v2.1.7-rc.1', True),
                             ('v2.1.7-library-20261220', True)):
            result = subprocess.run(('/bin/bash', '-c', script), capture_output=True, text=True,
                env={'PATH': '/usr/bin:/bin', 'RELEASE_TAG': tag, 'RELEASE_VERSION': '2.1.7',
                     'GITHUB_REPOSITORY': 'owner/repo'}, check=True)
            arguments = result.stdout.splitlines()
            with self.subTest(tag=tag):
                self.assertEqual(['release', 'edit', tag], arguments[:3])
                self.assertIn('SJTU Learning Assistant 2.1.7', arguments)
                self.assertIn('owner/repo', arguments)
                self.assertIn('--prerelease' if preview else '--prerelease=false', arguments)
                self.assertIn('--latest=false' if preview else '--latest', arguments)
                self.assertNotIn('--prerelease=false' if preview else '--prerelease', arguments)
                self.assertNotIn('--latest' if preview else '--latest=false', arguments)


class ReplayedAttemptTests(unittest.TestCase):
    """只重跑失败作业时，产物仍属早先尝试；认证必须按该尝试回读产物。"""

    run_payload = {"id": 77, "run_attempt": 2, "status": "completed", "conclusion": "success",
           "head_sha": "b" * 40, "path": ".github/workflows/release.yml", "event": "workflow_dispatch",
           "repository": {"full_name": "owner/repo", "id": 5}, "head_repository": {"full_name": "owner/repo"},
           "actor": {"login": "owner"}}

    def gh(self, repo, *arguments):
        if arguments[1].endswith("/jobs?per_page=100"):
            return json.dumps({"total_count": 0, "jobs": []})
        return json.dumps(self.run_payload)

    def test_authentication_accepts_the_attempt_that_produced_the_artifacts(self):
        with patch.object(assets, "gh", side_effect=self.gh):
            with self.assertRaisesRegex(ValueError, "Required native/check job did not succeed"):
                assets.authenticate_native_run("owner/repo", "b" * 40, "77", "1", "owner")
            with self.assertRaisesRegex(ValueError, "Release run/attempt mismatch"):
                assets.authenticate_native_run("owner/repo", "b" * 40, "77", "3", "owner")

    def test_replay_picks_newest_earlier_attempt_of_same_run_only(self):
        listing = {"artifacts": [{"name": "SJTU-release-evidence-macos-77-1", "id": 1},
                                 {"name": "SJTU-release-evidence-macos-77-2", "id": 2},
                                 {"name": "SJTU-release-evidence-windows-77-1", "id": 3}]}
        prefix = "SJTU-release-evidence-macos-77"
        self.assertEqual(1, assets.replay_artifact(listing, prefix, "1")["id"])
        self.assertEqual(2, assets.replay_artifact(listing, prefix, "2")["id"])
        self.assertEqual(2, assets.replay_artifact(listing, prefix, "3")["id"])
        self.assertIsNone(assets.replay_artifact(listing, "SJTU-macos-zip-77", "3"))
        self.assertIsNone(assets.replay_artifact(listing, "SJTU-release-evidence-macos-78", "3"))


if __name__ == "__main__":
    unittest.main()
