"""Comprehensive regression tests for scripts/collect_oak_context.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "collect_oak_context.py"


def run_git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr}")
    return res.stdout


def init_repo(root: Path) -> None:
    run_git(root, "init", "-b", "main")
    run_git(root, "config", "user.email", "dev@example.com")
    run_git(root, "config", "user.name", "Oak Dev")


def run_collector(repo: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo", str(repo), *extra],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


class CollectOakContextTests(unittest.TestCase):
    def test_managed_oak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_repo(root)
            project = root / "dotnet/Oak.Desktop/Oak.Desktop.csproj"
            project.parent.mkdir(parents=True)
            project.touch()
            (root / "Oak.sln").write_text("baseline\n", encoding="utf-8")
            (root / ".github/workflows").mkdir(parents=True, exist_ok=True)
            (root / ".github/workflows/managed.yml").write_text("name: managed\n", encoding="utf-8")
            (root / "docs").mkdir(parents=True, exist_ok=True)
            (root / "docs/build.md").write_text("# build\n", encoding="utf-8")
            run_git(root, "add", ".")
            run_git(root, "commit", "-m", "baseline")
            for path in (
                "README.md",
                "server/src/main.rs",
                "assets/i18n/en.json",
                "ai/schema/tools/edit.json",
                "dotnet/Directory.Build.targets",
                "Directory.Build.props",
                "global.json",
                "NuGet.Config",
            ):
                with self.subTest(path=path):
                    file = root / path
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.touch()
                    try:
                        result = run_collector(root, "--json", "--base", "HEAD")
                        self.assertEqual(result.returncode, 0, result.stderr)
                        data = json.loads(result.stdout)
                        self.assertEqual(data["repo_kind"], "oak-csharp")
                        self.assertIn(".github/workflows/managed.yml", data["standards_files"])
                        self.assertIn("docs/build.md", data["standards_files"])
                        checks = data["recommended_checks"]
                        commands = [c["command"] for c in checks]
                        if path in ("README.md", "server/src/main.rs"):
                            self.assertFalse(data["signals"]["managed_touched"])
                            self.assertEqual(commands, [])
                        else:
                            self.assertTrue(data["signals"]["managed_touched"])
                            self.assertEqual(commands[:3], [
                                "dotnet restore dotnet/Oak.UnitTests --locked-mode",
                                "dotnet test dotnet/Oak.UnitTests -c Release --no-restore",
                                "dotnet build dotnet/Oak.Desktop -c Release -p:RestoreLockedMode=true",
                            ])
                            self.assertIn("test-exports.py", commands[3])
                            self.assertEqual([c["tier"] for c in checks[:4]], ["required"] * 4)
                            self.assertFalse(any("cargo check --workspace" in c for c in commands))
                        if path.startswith("ai/"):
                            self.assertTrue(any("ai/ci/run.sh" in c for c in commands))
                        if path.lower().endswith((".targets", ".props")) or path.lower() in ("global.json", "nuget.config"):
                            self.assertIn(path, data["signals"]["executable_hooks_touched"])
                    finally:
                        file.unlink(missing_ok=True)

            # Verify tracked workflow + Oak.sln modifications and human-readable output
            for tracked in (".github/workflows/managed.yml", "Oak.sln"):
                with self.subTest(path=tracked):
                    target = root / tracked
                    orig = target.read_text(encoding="utf-8")
                    target.write_text(orig + "# changed\n", encoding="utf-8")
                    try:
                        res_json = run_collector(root, "--json", "--base", "HEAD")
                        self.assertEqual(res_json.returncode, 0, res_json.stderr)
                        data = json.loads(res_json.stdout)
                        self.assertTrue(data["signals"]["managed_touched"])
                        self.assertEqual(len(data["recommended_checks"]), 4)
                        if tracked == "Oak.sln":
                            res_human = run_collector(root, "--base", "HEAD")
                            self.assertEqual(res_human.returncode, 0, res_human.stderr)
                            self.assertIn("Managed SDK and application", res_human.stdout)
                            self.assertIn("dotnet build dotnet/Oak.Desktop -c Release -p:RestoreLockedMode=true", res_human.stdout)
                    finally:
                        target.write_text(orig, encoding="utf-8")

    def test_managed_oak_precedence_hooks_and_signal_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # 1) Negative marker case: Oak.sln without dotnet/Oak.Desktop/Oak.Desktop.csproj -> other
            sln_only = base / "sln-only"
            sln_only.mkdir()
            init_repo(sln_only)
            (sln_only / "Oak.sln").write_text("v1\n", encoding="utf-8")
            run_git(sln_only, "add", ".")
            run_git(sln_only, "commit", "-s", "-m", "init")
            (sln_only / "Oak.sln").write_text("v2\n", encoding="utf-8")
            proc_other_json = run_collector(sln_only, "--json", "--base", "HEAD")
            self.assertEqual(proc_other_json.returncode, 0, proc_other_json.stderr)
            self.assertEqual(json.loads(proc_other_json.stdout)["repo_kind"], "other")
            proc_other_human = run_collector(sln_only, "--base", "HEAD")
            self.assertEqual(proc_other_human.returncode, 0, proc_other_human.stderr)
            self.assertIn("neither 'oak', 'oak-csharp', nor 'quercus-engine'", proc_other_human.stdout)

            # 2) Precedence (oak-csharp beats Rust oak markers), signal isolation, and exact hook matching
            hybrid = base / "hybrid"
            hybrid.mkdir()
            init_repo(hybrid)
            (hybrid / "Oak.sln").touch()
            (hybrid / "dotnet/Oak.Desktop").mkdir(parents=True)
            (hybrid / "dotnet/Oak.Desktop/Oak.Desktop.csproj").touch()
            (hybrid / "tooling").mkdir(parents=True)
            (hybrid / "tooling/check_sdk_consumers.py").write_text("# v1\n", encoding="utf-8")
            (hybrid / "crates/oak-app/src").mkdir(parents=True)
            (hybrid / "crates/oak-app/Cargo.toml").write_text("[package]\nname='oak-app'\n", encoding="utf-8")
            (hybrid / "crates/oak-app/src/lib.rs").write_text("pub fn a() {}\n", encoding="utf-8")
            run_git(hybrid, "add", ".")
            run_git(hybrid, "commit", "-s", "-m", "init")

            (hybrid / "crates/oak-app/src/lib.rs").write_text("pub fn a() { let _ = 1; }\n", encoding="utf-8")
            (hybrid / "tooling/check_sdk_consumers.py").write_text("# v2\n", encoding="utf-8")
            (hybrid / "dotnet/Oak.UnitTests").mkdir(parents=True)
            (hybrid / "dotnet/Oak.UnitTests/Oak.UnitTests.csproj.user").write_text("<Project/>\n", encoding="utf-8")
            (hybrid / "dotnet/Oak.UnitTests/packages.lock.json").write_text("{}\n", encoding="utf-8")
            (hybrid / "dotnet/build.cmd").write_text("@echo off\n", encoding="utf-8")
            (hybrid / "docs").mkdir(parents=True)
            (hybrid / "docs/sample-global.json").write_text("{}\n", encoding="utf-8")

            proc_hybrid = run_collector(hybrid, "--json", "--base", "HEAD")
            self.assertEqual(proc_hybrid.returncode, 0, proc_hybrid.stderr)
            data = json.loads(proc_hybrid.stdout)
            self.assertEqual(data["repo_kind"], "oak-csharp")
            self.assertEqual(data["signals"]["sdk_consumers_touched"], [])
            self.assertFalse(data["signals"]["sdk_guard_script_touched"])
            hooks = data["signals"]["executable_hooks_touched"]
            self.assertIn("dotnet/Oak.UnitTests/Oak.UnitTests.csproj.user", hooks)
            self.assertIn("dotnet/Oak.UnitTests/packages.lock.json", hooks)
            self.assertIn("dotnet/build.cmd", hooks)
            self.assertNotIn("docs/sample-global.json", hooks)
            cmds = [c["command"] for c in data["recommended_checks"]]
            self.assertFalse(any("check_sdk_consumers.py" in c for c in cmds))
            self.assertFalse(any("cargo check --workspace" in c for c in cmds))

    def test_oak_sdk_ai_oversized_and_signoff_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "tooling").mkdir(parents=True)
            (repo / "tooling" / "check_sdk_consumers.py").write_text("# guard\n", encoding="utf-8")
            (repo / "docs").mkdir(parents=True)
            (repo / "docs" / "code-style.md").write_text("# style\n", encoding="utf-8")
            (repo / "crates" / "oak-app" / "src").mkdir(parents=True)
            (repo / "crates" / "oak-app" / "Cargo.toml").write_text("[package]\nname='oak-app'\n", encoding="utf-8")
            (repo / "crates" / "oak-app" / "src" / "lib.rs").write_text("pub fn a() {}\n", encoding="utf-8")
            (repo / "ai" / "oak-ai-tools" / "src").mkdir(parents=True)
            (repo / "ai" / "oak-ai-tools" / "Cargo.toml").write_text("[package]\nname='oak-ai-tools'\n", encoding="utf-8")
            (repo / "ai" / "oak-ai-tools" / "src" / "lib.rs").write_text("pub fn b() {}\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "initial commit")

            run_git(repo, "checkout", "-b", "feat/scopes-fix")
            big_lines = "\n".join(f"pub fn f{i}() {{}}" for i in range(520)) + "\n"
            (repo / "crates" / "oak-app" / "src" / "lib.rs").write_text(big_lines, encoding="utf-8")
            (repo / "ai" / "oak-ai-tools" / "src" / "lib.rs").write_text("pub fn b() { let _ = 1; }\n", encoding="utf-8")
            run_git(repo, "add", ".")
            # Deliberately omit -s to verify CLA missing sign-off detection
            run_git(repo, "commit", "-m", "fix: handle NaN in scopes (Closes #83)")

            proc = run_collector(repo, "--base", "main", "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["repo_kind"], "oak")
            self.assertEqual(data["diff_mode"], "branch-vs-base")
            self.assertIn("Closes #83", data["issue_refs"])
            self.assertEqual(len(data["commits_missing_signoff"]), 1)
            self.assertIn("docs/code-style.md", data["standards_files"])
            self.assertTrue(data["signals"]["sdk_consumers_touched"])
            self.assertEqual(data["signals"]["ai_manifests_touched"], ["ai/oak-ai-tools/Cargo.toml"])
            self.assertEqual(len(data["signals"]["oversized_rust_files"]), 1)
            check_cmds = [c["command"] for c in data["recommended_checks"]]
            self.assertTrue(any("check_sdk_consumers.py" in cmd for cmd in check_cmds))
            self.assertTrue(any("ai/oak-ai-tools/Cargo.toml" in cmd for cmd in check_cmds))
            self.assertTrue(any("ai/ci/run.sh" in cmd for cmd in check_cmds))
            self.assertTrue(any("cargo test --locked -p" in cmd for cmd in check_cmds))

    def test_branch_commits_not_dropped_when_untracked_file_exists(self) -> None:
        """P0-1 regression: untracked files must not hide committed branch changes."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "tooling").mkdir(parents=True)
            (repo / "tooling" / "gen_c_header.py").write_text("# header\n", encoding="utf-8")
            (repo / "crates" / "quercus-engine-rs" / "src").mkdir(parents=True)
            (repo / "crates" / "quercus-engine-rs" / "src" / "lib.rs").write_text("pub fn a() {}\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "init")

            run_git(repo, "checkout", "-b", "feat/c-abi")
            (repo / "crates" / "quercus-engine-rs" / "src" / "lib.rs").write_text(
                "pub extern \"C\" fn a() {}\n", encoding="utf-8"
            )
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "feat: add C ABI fn")

            # Add an unrelated untracked file
            (repo / "notes.md").write_text("scratch\n", encoding="utf-8")

            proc = run_collector(repo, "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["diff_mode"], "branch-vs-base")
            self.assertTrue(data["has_working_changes"])
            self.assertIn("crates/quercus-engine-rs/src/lib.rs", data["all_files"])
            self.assertIn("notes.md", data["all_files"])
            self.assertTrue(data["signals"]["c_abi_touched"])
            self.assertEqual(data["commits_missing_signoff"], [])

    def test_dotfile_paths_preserved_and_workflow_detected(self) -> None:
        """P0-2 regression: normalize_rel must preserve leading dots in .github/workflows/ and .env."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "tooling").mkdir(parents=True)
            (repo / "tooling" / "check_sdk_consumers.py").write_text("# guard\n", encoding="utf-8")
            (repo / ".github" / "workflows").mkdir(parents=True)
            (repo / ".github" / "workflows" / "ai-headless.yml").write_text("name: ai\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "init")

            (repo / ".github" / "workflows" / "ai-headless.yml").write_text("name: ai-v2\n", encoding="utf-8")
            (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")

            proc = run_collector(repo, "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertIn(".github/workflows/ai-headless.yml", data["all_files"])
            self.assertIn(".env", data["all_files"])
            self.assertIn(".github/workflows/ai-headless.yml", data["signals"]["platform_sensitive_touched"])
            self.assertTrue(data["signals"]["ai_touched"])
            self.assertIn(".github/workflows/ai-headless.yml", data["signals"]["executable_hooks_touched"])
            check_cmds = [c["command"] for c in data["recommended_checks"]]
            self.assertTrue(any("ai/ci/run.sh" in cmd for cmd in check_cmds))

    def test_unicode_paths_spaces_and_cross_dir_rename_preserved(self) -> None:
        """P1-1 regression: -z and core.quotepath=false handle Chinese paths, spaces, and renames."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "tooling").mkdir(parents=True)
            (repo / "tooling" / "check_sdk_consumers.py").write_text("# guard\n", encoding="utf-8")
            (repo / "ai" / "oak-ai-tools").mkdir(parents=True)
            (repo / "ai" / "oak-ai-tools" / "Cargo.toml").write_text("[package]\nname='t'\n", encoding="utf-8")
            (repo / "ai" / "oak-ai-tools" / "old.rs").write_text("pub fn moved() {}\n", encoding="utf-8")
            (repo / "docs" / "zh").mkdir(parents=True)
            (repo / "docs" / "zh" / "中文 笔记.md").write_text("v1\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "init")

            run_git(repo, "checkout", "-b", "feat/中文分支")
            run_git(repo, "mv", "ai/oak-ai-tools/old.rs", "docs/moved.rs")
            (repo / "docs" / "zh" / "中文 笔记.md").write_text("v2\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "docs: 更新中文笔记并移动文件")

            proc_json = run_collector(repo, "--base", "main", "--json")
            self.assertEqual(proc_json.returncode, 0, proc_json.stderr)
            data = json.loads(proc_json.stdout)
            self.assertIn("docs/zh/中文 笔记.md", data["all_files"])
            self.assertIn("docs/moved.rs", data["all_files"])
            self.assertIn("ai/oak-ai-tools/old.rs", data["rename_old_files"])
            # Old path under ai/oak-ai-tools/ must still trigger ai_touched
            self.assertTrue(data["signals"]["ai_touched"])

            # Verify human-readable UTF-8 output does not fail on Chinese commit subject
            proc_human = run_collector(repo, "--base", "main")
            self.assertEqual(proc_human.returncode, 0, proc_human.stderr)
            self.assertIn("更新中文笔记并移动文件", proc_human.stdout)

    def test_committed_gitlink_change_triggers_submodule_warning(self) -> None:
        """P1-3 regression: committed gitlink (mode 160000) change triggers cross-repo warning."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sub_origin = base / "quercus-origin"
            sub_origin.mkdir()
            init_repo(sub_origin)
            (sub_origin / "lib.rs").write_text("v1\n", encoding="utf-8")
            run_git(sub_origin, "add", ".")
            run_git(sub_origin, "commit", "-s", "-m", "sub v1")

            parent = base / "oak-repo"
            parent.mkdir()
            init_repo(parent)
            (parent / "tooling").mkdir(parents=True)
            (parent / "tooling" / "check_sdk_consumers.py").write_text("# guard\n", encoding="utf-8")
            run_git(
                parent,
                "-c",
                "protocol.file.allow=always",
                "submodule",
                "add",
                str(sub_origin),
                "quercus-engine",
            )
            run_git(parent, "add", ".")
            run_git(parent, "commit", "-s", "-m", "init parent with submodule")

            # Advance submodule commit and commit the gitlink bump on feature branch
            run_git(parent, "checkout", "-b", "feat/bump-sub")
            sub_checkout = parent / "quercus-engine"
            (sub_checkout / "lib.rs").write_text("v2\n", encoding="utf-8")
            run_git(sub_checkout, "add", ".")
            run_git(sub_checkout, "commit", "-s", "-m", "sub v2")
            run_git(parent, "add", "quercus-engine")
            run_git(parent, "commit", "-s", "-m", "chore: bump quercus-engine")

            proc = run_collector(parent, "--base", "main", "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertIn("quercus-engine", data["signals"]["gitlink_changes"])
            self.assertTrue(
                any("gitlink 'quercus-engine' changed" in w for w in data["signals"]["submodule_warnings"])
            )
            self.assertTrue(data["signals"]["root_rust_touched"])

    def test_quercus_c_abi_precision_and_docs_rs_checks(self) -> None:
        """P1-5 regression: tests/ and .bak must not trigger C ABI; src/ must trigger C ABI + docs.rs."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "tooling").mkdir(parents=True)
            (repo / "tooling" / "gen_c_header.py").write_text("# header\n", encoding="utf-8")
            (repo / "crates" / "quercus-engine-rs" / "tests").mkdir(parents=True)
            (repo / "crates" / "quercus-engine-rs" / "tests" / "audio_e2e.rs").write_text("fn t(){}\n", encoding="utf-8")
            (repo / "crates" / "quercus-engine-rs" / "src").mkdir(parents=True)
            (repo / "crates" / "quercus-engine-rs" / "src" / "lib.rs").write_text("pub fn f(){}\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "init")

            # 1) Only touch tests/ and .bak -> must NOT trigger C ABI
            (repo / "crates" / "quercus-engine-rs" / "tests" / "audio_e2e.rs").write_text(
                "#[cfg(target_os = \"windows\")]\nfn t(){}\n", encoding="utf-8"
            )
            (repo / "tooling" / "gen_c_header.py.bak").write_text("backup\n", encoding="utf-8")
            proc1 = run_collector(repo, "--json")
            self.assertEqual(proc1.returncode, 0, proc1.stderr)
            d1 = json.loads(proc1.stdout)
            self.assertEqual(d1["signals"]["c_abi_touched"], [])
            # But #[cfg(...)] in diff must trigger platform_sensitive_touched
            self.assertIn("crates/quercus-engine-rs/tests/audio_e2e.rs", d1["signals"]["cfg_diff_files"])
            self.assertIn("crates/quercus-engine-rs/tests/audio_e2e.rs", d1["signals"]["platform_sensitive_touched"])

            # 2) Touch crates/quercus-engine-rs/src/lib.rs -> must trigger C ABI + docs.rs
            (repo / "crates" / "quercus-engine-rs" / "src" / "lib.rs").write_text("pub fn f()->i32{1}\n", encoding="utf-8")
            proc2 = run_collector(repo, "--json")
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            d2 = json.loads(proc2.stdout)
            self.assertIn("crates/quercus-engine-rs/src/lib.rs", d2["signals"]["c_abi_touched"])
            cmds = [c["command"] for c in d2["recommended_checks"]]
            self.assertTrue(any("gen_c_header.py --check" in c for c in cmds))
            self.assertTrue(any("gen_c_api_docs.py --check" in c for c in cmds))
            self.assertTrue(any("cargo doc -p quercus-engine-rs" in c for c in cmds))
            self.assertTrue(any("cargo doc -p quercus-engine " in c for c in cmds))

    def test_oak_guard_script_cargo_lock_and_isolated_ai_checks(self) -> None:
        """P1-5 regression: guard script & Cargo.lock trigger checks; isolated ai/oak-ai-mcp does not force root build."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "tooling").mkdir(parents=True)
            (repo / "tooling" / "check_sdk_consumers.py").write_text("# v1\n", encoding="utf-8")
            (repo / "Cargo.lock").write_text("version = 3\n", encoding="utf-8")
            (repo / "ai" / "oak-ai-mcp" / "src").mkdir(parents=True)
            (repo / "ai" / "oak-ai-mcp" / "Cargo.toml").write_text("[package]\nname='mcp'\n", encoding="utf-8")
            (repo / "ai" / "oak-ai-mcp" / "src" / "lib.rs").write_text("pub fn m(){}\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "init")

            # Only change isolated ai/oak-ai-mcp/src/lib.rs
            (repo / "ai" / "oak-ai-mcp" / "src" / "lib.rs").write_text("pub fn m()->i32{1}\n", encoding="utf-8")
            p_ai = run_collector(repo, "--json")
            d_ai = json.loads(p_ai.stdout)
            self.assertFalse(d_ai["signals"]["root_rust_touched"])
            self.assertTrue(d_ai["signals"]["ai_touched"])
            self.assertEqual(d_ai["signals"]["ai_manifests_touched"], ["ai/oak-ai-mcp/Cargo.toml"])

            # Also touch guard script & Cargo.lock
            (repo / "tooling" / "check_sdk_consumers.py").write_text("# v2\n", encoding="utf-8")
            (repo / "Cargo.lock").write_text("version = 4\n", encoding="utf-8")
            p_both = run_collector(repo, "--json")
            d_both = json.loads(p_both.stdout)
            self.assertTrue(d_both["signals"]["sdk_guard_script_touched"])
            self.assertTrue(d_both["signals"]["root_rust_touched"])
            cmds = [c["command"] for c in d_both["recommended_checks"]]
            self.assertTrue(any("check_sdk_consumers.py" in c for c in cmds))
            self.assertTrue(any("cargo check --workspace --locked" in c for c in cmds))

    def test_synced_upstream_returns_empty_instead_of_stale_origin(self) -> None:
        """P2-1 regression: HEAD == upstream/main must not fall back to a stale origin/main."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "a.txt").write_text("1\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "old commit")
            run_git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")

            (repo / "a.txt").write_text("2\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "newer upstream")
            run_git(repo, "update-ref", "refs/remotes/upstream/main", "HEAD")

            run_git(repo, "checkout", "-b", "feat/fresh")
            proc = run_collector(repo, "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["base_ref"], "upstream/main")
            self.assertEqual(data["diff_mode"], "empty")
            self.assertEqual(data["commits"], [])

    def test_unborn_head_collects_staged_files(self) -> None:
        """P1-2 regression: unborn HEAD with staged files must not return empty."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
            run_git(repo, "add", "Cargo.toml")

            proc = run_collector(repo, "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["diff_mode"], "unborn-head")
            self.assertIn("Cargo.toml", data["all_files"])

    def test_skips_vendor_files_in_oversized_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            (repo / "tooling").mkdir(parents=True)
            (repo / "tooling" / "check_sdk_consumers.py").write_text("# guard\n", encoding="utf-8")
            (repo / "vendor" / "third").mkdir(parents=True)
            (repo / "vendor" / "third" / "big.rs").write_text("pub fn x() {}\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "init")

            big_lines = "\n".join(f"pub fn v{i}() {{}}" for i in range(600)) + "\n"
            (repo / "vendor" / "third" / "big.rs").write_text(big_lines, encoding="utf-8")

            proc = run_collector(repo, "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["signals"]["oversized_rust_files"], [])

    def test_error_handling_for_non_dir_non_commit_and_invalid_base(self) -> None:
        """P1-2 regression: non-dir --repo, tree ref --base, and invalid ref fail cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Non-existent directory
            p_missing = run_collector(root / "does-not-exist", "--json")
            self.assertEqual(p_missing.returncode, 1)
            self.assertIn("not an existing directory", json.loads(p_missing.stdout)["error"])

            # File instead of directory
            f = root / "file.txt"
            f.write_text("x\n", encoding="utf-8")
            p_file = run_collector(f, "--json")
            self.assertEqual(p_file.returncode, 1)
            self.assertIn("not an existing directory", json.loads(p_file.stdout)["error"])

            # Tree object passed as --base
            repo = root / "r"
            repo.mkdir()
            init_repo(repo)
            (repo / "README.md").write_text("hi\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-s", "-m", "init")

            p_tree = run_collector(repo, "--base", "HEAD^{tree}", "--json")
            self.assertEqual(p_tree.returncode, 1)
            self.assertIn("Invalid base commit ref", json.loads(p_tree.stdout)["error"])

            p_bad = run_collector(repo, "--base", "refs/does-not-exist")
            self.assertEqual(p_bad.returncode, 1)
            self.assertIn("Invalid base commit ref", p_bad.stderr)

    def test_non_git_directory_fails_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_collector(Path(tmp))
            self.assertEqual(proc.returncode, 1)
            self.assertIn("Not a git repository", proc.stderr)


if __name__ == "__main__":
    unittest.main()
