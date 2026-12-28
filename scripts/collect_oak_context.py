#!/usr/bin/env python3
"""Collect read-only repository context and CI check hints for Oak and Quercus.

Works across Windows, macOS, and Linux using only the Python 3.10+ standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

if sys.version_info < (3, 10):
    sys.stderr.write("Error: Python 3.10+ is required.\n")
    raise SystemExit(2)

# Enforce UTF-8 output consistently across Windows redirected pipes and Unix terminals.
for _stream in (sys.stdout, sys.stderr):
    reconfigure = getattr(_stream, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

ISSUE_REF_RE = re.compile(
    r"(?:(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+)?(?:#\d+|!\d+)",
    re.IGNORECASE,
)
SIGNED_OFF_RE = re.compile(r"^Signed-off-by:\s+\S+", re.MULTILINE | re.IGNORECASE)
CFG_DIFF_RE = re.compile(r"^\+.*#\[cfg(?:_attr)?\(", re.MULTILINE)

SDK_CONSUMER_PREFIXES = (
    "crates/oak-app/",
    "crates/oak-cli/",
    "examples/sdk_editor/",
)

AI_MANIFEST_WORKSPACES = (
    ("ai/oak-ai-tools/", "ai/oak-ai-tools/Cargo.toml"),
    ("ai/oak-ai-mcp/", "ai/oak-ai-mcp/Cargo.toml"),
    ("ai/ci/", "ai/ci/Cargo.toml"),
)

# Exact directories and files that affect Quercus C ABI header/docs generation.
C_ABI_DIR_PREFIXES = (
    "crates/quercus-engine/src/",
    "crates/quercus-engine/include/",
    "crates/quercus-engine-rs/src/",
    "docs/c-api/",
    "examples/c/",
)
C_ABI_EXACT_FILES = (
    "tooling/gen_c_header.py",
    "tooling/gen_c_api_docs.py",
    "crates/quercus-engine/Cargo.toml",
    "crates/quercus-engine-rs/Cargo.toml",
)

PLATFORM_SENSITIVE_TOKENS = (
    "codec",
    "ffmpeg",
    "render",
    "gpu",
    "vulkan",
    "metal",
    "d3d",
    "dx12",
    "ocio",
    "ofx",
    "audio",
    "window",
    "platform",
    ".github/workflows/",
    "tooling/ffmpeg/",
)

STANDARDS_CANDIDATES = (
    "AGENTS.md",
    "CONTRIBUTING.md",
    "CLA.md",
    "docs/code-style.md",
    "docs/build.md",
    "rustfmt.toml",
    "GLOSSARY.md",
    ".github/workflows/ci.yml",
    ".github/workflows/managed.yml",
    ".github/workflows/ai-headless.yml",
)

SPEC_STOPWORDS = {
    "feat",
    "feature",
    "fix",
    "bugfix",
    "chore",
    "docs",
    "doc",
    "test",
    "tests",
    "testing",
    "refactor",
    "perf",
    "ci",
    "build",
    "main",
    "master",
    "head",
    "branch",
    "issue",
    "plan",
    "spec",
    "regression",
    "update",
    "add",
    "e2e",
}


def run_git(repo: Path, args: list[str], *, binary: bool = False) -> subprocess.CompletedProcess[Any]:
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    cmd = ["git", "--no-optional-locks", "-c", "core.quotepath=false", *args]
    if binary:
        return subprocess.run(cmd, cwd=str(repo), capture_output=True, env=env, check=False)
    return subprocess.run(
        cmd,
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )


def normalize_rel(path_str: str) -> str:
    """Normalize separators and strip only leading './' segments without touching dotfile names."""
    normalized = path_str.replace("\\", "/")
    return re.sub(r"^(?:\./)+", "", normalized)


def detect_python_cmd() -> str:
    if os.name == "nt":
        return "py -3" if shutil.which("py") else "python"
    return "python3"


def detect_repo_kind(repo_root: Path) -> str:
    if (repo_root / "Oak.sln").is_file() and (
        repo_root / "dotnet/Oak.Desktop/Oak.Desktop.csproj"
    ).is_file():
        return "oak-csharp"
    if (repo_root / "tooling" / "check_sdk_consumers.py").is_file() or (
        repo_root / "crates" / "oak-app" / "Cargo.toml"
    ).is_file():
        return "oak"
    if (repo_root / "tooling" / "gen_c_header.py").is_file() or (
        repo_root / "crates" / "quercus-engine" / "Cargo.toml"
    ).is_file():
        return "quercus-engine"
    return "other"


def _unique_valid_refs(repo_root: Path, candidates: list[str]) -> list[str]:
    valid: list[str] = []
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        verify = run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{cand}^{{commit}}"])
        if verify.returncode == 0:
            seen.add(cand)
            valid.append(cand)
    return valid


def detect_default_base(repo_root: Path) -> str | None:
    """Pick the most trustworthy base ref without falling back to stale origin when synced to upstream."""
    upstream_candidates: list[str] = []
    sym_up = run_git(repo_root, ["symbolic-ref", "--quiet", "--short", "refs/remotes/upstream/HEAD"])
    if sym_up.returncode == 0 and sym_up.stdout.strip():
        upstream_candidates.append(sym_up.stdout.strip())
    upstream_candidates.extend(("upstream/main", "upstream/master"))

    other_candidates: list[str] = []
    sym_or = run_git(repo_root, ["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"])
    if sym_or.returncode == 0 and sym_or.stdout.strip():
        other_candidates.append(sym_or.stdout.strip())
    other_candidates.extend(("origin/main", "main", "origin/master", "master"))

    upstream_valid = _unique_valid_refs(repo_root, upstream_candidates)
    all_valid = _unique_valid_refs(repo_root, [*upstream_candidates, *other_candidates])
    if not all_valid:
        return None

    # If HEAD is already at or behind a trusted upstream default branch, do not fall back to a stale origin/main.
    for cand in upstream_valid:
        cnt = run_git(repo_root, ["rev-list", "--count", f"{cand}..HEAD"])
        if cnt.returncode == 0 and cnt.stdout.strip() == "0":
            return cand

    best_ref: str | None = None
    best_count: int | None = None
    for cand in all_valid:
        cnt = run_git(repo_root, ["rev-list", "--count", f"{cand}..HEAD"])
        if cnt.returncode != 0:
            continue
        try:
            n = int(cnt.stdout.strip())
        except ValueError:
            continue
        if n == 0:
            continue
        if best_count is None or n < best_count:
            best_count = n
            best_ref = cand

    return best_ref if best_ref is not None else all_valid[0]


def parse_porcelain_status(repo_root: Path) -> tuple[bool, dict[str, list[str]], str | None]:
    res = run_git(repo_root, ["status", "--porcelain=v1", "-z", "-uall"], binary=True)
    empty_status: dict[str, list[str]] = {
        "staged": [],
        "unstaged": [],
        "untracked": [],
        "rename_sources": [],
    }
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        return False, empty_status, err or "git status failed"

    tokens = res.stdout.split(b"\x00")
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if not entry or len(entry) < 4:
            continue
        x_code = chr(entry[0])
        y_code = chr(entry[1])
        path_str = normalize_rel(entry[3:].decode("utf-8", errors="replace"))
        orig_path: str | None = None
        if x_code in ("R", "C") or y_code in ("R", "C"):
            if i < len(tokens) and tokens[i]:
                orig_path = normalize_rel(tokens[i].decode("utf-8", errors="replace"))
            i += 1

        if x_code == "?" and y_code == "?":
            empty_status["untracked"].append(path_str)
        else:
            if x_code not in (" ", "?"):
                empty_status["staged"].append(path_str)
            if y_code not in (" ", "?"):
                empty_status["unstaged"].append(path_str)
            if orig_path:
                empty_status["rename_sources"].append(orig_path)
    return True, empty_status, None


def parse_diff_name_status(
    repo_root: Path, diff_args: list[str]
) -> tuple[bool, list[str], list[str], str | None]:
    """Return (ok, active_paths, rename_old_paths, error) from git diff --name-status -z."""
    res = run_git(repo_root, ["diff", "--name-status", "-z", *diff_args], binary=True)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        return False, [], [], err or f"git diff {' '.join(diff_args)} failed"

    tokens = [t for t in res.stdout.split(b"\x00") if t]
    paths: list[str] = []
    old_paths: list[str] = []
    i = 0
    while i < len(tokens):
        status_tok = tokens[i].decode("utf-8", errors="replace")
        i += 1
        if not status_tok:
            continue
        code = status_tok[0]
        if code in ("R", "C"):
            if i + 1 < len(tokens):
                old_p = normalize_rel(tokens[i].decode("utf-8", errors="replace"))
                new_p = normalize_rel(tokens[i + 1].decode("utf-8", errors="replace"))
                old_paths.append(old_p)
                paths.append(new_p)
            i += 2
        else:
            if i < len(tokens):
                p = normalize_rel(tokens[i].decode("utf-8", errors="replace"))
                paths.append(p)
            i += 1
    return True, paths, old_paths, None


def detect_gitlink_changes(repo_root: Path, diff_args: list[str]) -> list[str]:
    """Detect committed or uncommitted submodule gitlink (mode 160000) changes."""
    res = run_git(repo_root, ["diff", "--raw", "-z", *diff_args], binary=True)
    if res.returncode != 0:
        return []
    tokens = [t for t in res.stdout.split(b"\x00") if t]
    gitlinks: list[str] = []
    i = 0
    while i < len(tokens):
        meta = tokens[i].decode("utf-8", errors="replace")
        i += 1
        if not meta.startswith(":"):
            continue
        fields = meta[1:].split()
        old_mode = fields[0] if len(fields) > 0 else ""
        new_mode = fields[1] if len(fields) > 1 else ""
        status = fields[4] if len(fields) > 4 else ""
        if status and status[0] in ("R", "C"):
            if i + 1 < len(tokens):
                path = normalize_rel(tokens[i + 1].decode("utf-8", errors="replace"))
                if old_mode == "160000" or new_mode == "160000":
                    gitlinks.append(path)
            i += 2
        else:
            if i < len(tokens):
                path = normalize_rel(tokens[i].decode("utf-8", errors="replace"))
                if old_mode == "160000" or new_mode == "160000":
                    gitlinks.append(path)
            i += 1
    return sorted(set(gitlinks))


def collect_commits(repo_root: Path, rev_range: str) -> tuple[list[dict[str, Any]], list[str]]:
    res = run_git(repo_root, ["log", "--format=%h%x1f%s%x1f%B%x1e", rev_range])
    commits: list[dict[str, Any]] = []
    missing_signoff: list[str] = []
    if res.returncode != 0:
        return commits, missing_signoff
    for rec in res.stdout.split("\x1e"):
        rec = rec.strip("\r\n")
        if not rec or "\x1f" not in rec:
            continue
        parts = rec.split("\x1f", 2)
        sha = parts[0].strip()
        subject = parts[1].strip() if len(parts) > 1 else ""
        body = parts[2] if len(parts) > 2 else ""
        signed = bool(SIGNED_OFF_RE.search(body))
        commits.append({"sha": sha, "subject": subject, "signed_off": signed})
        if not signed and not subject.startswith("Merge "):
            missing_signoff.append(f"{sha} {subject}")
    return commits, missing_signoff


def extract_issue_refs(commits: list[dict[str, Any]], branch: str) -> list[str]:
    refs: list[str] = []
    seen: set[str] = set()
    sources = [c["subject"] for c in commits] + [branch]
    for text in sources:
        for match in ISSUE_REF_RE.finditer(text):
            val = re.sub(r"\s+", " ", match.group(0).strip())
            key = val.lower()
            if key not in seen:
                seen.add(key)
                refs.append(val)
    return refs


def find_spec_candidates(repo_root: Path, branch: str) -> list[str]:
    tokens = [
        tok.lower()
        for tok in re.split(r"[^a-zA-Z0-9]+", branch)
        if len(tok) >= 3 and tok.lower() not in SPEC_STOPWORDS
    ]
    if not tokens:
        return []
    search_roots = [
        repo_root / "docs" / "plans",
        repo_root / "docs" / "zh" / "plans",
        repo_root / "docs" / "zh" / "plan",
        repo_root / "specs",
    ]
    candidates: list[tuple[int, str]] = []
    for root in search_roots:
        if not root.is_dir():
            continue
        for md in sorted(root.rglob("*.md")):
            if "completed" in md.parts or "complete" in md.parts:
                continue
            rel = normalize_rel(str(md.relative_to(repo_root)))
            lower = rel.lower()
            score = sum(1 for tok in tokens if tok in lower)
            if score > 0:
                candidates.append((score, rel))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return [rel for _, rel in candidates[:8]]


def is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if callable(isjunction):
        try:
            return bool(isjunction(str(path)))
        except OSError:
            return False
    return False


def parse_gitmodules_paths(repo_root: Path) -> list[str]:
    gm = repo_root / ".gitmodules"
    if not gm.is_file():
        return []
    paths: list[str] = []
    try:
        for line in gm.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^\s*path\s*=\s*(.+?)\s*$", line)
            if m:
                paths.append(normalize_rel(m.group(1)))
    except OSError:
        return []
    return paths


def inspect_submodules(repo_root: Path, gitlink_changes: list[str]) -> list[str]:
    warnings: list[str] = []
    for gl in gitlink_changes:
        warnings.append(
            f"Submodule gitlink '{gl}' changed in diff (verify upstream dependency PR is merged before opening a Ready downstream PR)."
        )

    if (repo_root / ".gitmodules").is_file():
        res = run_git(repo_root, ["submodule", "status"])
        if res.returncode != 0:
            err = res.stderr.strip() or "exit non-zero"
            warnings.append(f"Could not inspect submodule status ({err}); verify submodules manually.")
        else:
            for line in res.stdout.splitlines():
                if not line.strip():
                    continue
                prefix = line[0]
                parts = line[1:].strip().split()
                sub_path = parts[1] if len(parts) >= 2 else line.strip()
                if prefix == "+":
                    warnings.append(
                        f"Submodule '{sub_path}' working tree HEAD differs from recorded commit (check cross-repo PR ordering)."
                    )
                elif prefix == "-":
                    warnings.append(f"Submodule '{sub_path}' is not initialized.")
                elif prefix == "U":
                    warnings.append(f"Submodule '{sub_path}' has merge conflicts.")

    sub_paths = set(parse_gitmodules_paths(repo_root))
    if (repo_root / "quercus-engine").exists() or is_link_or_junction(repo_root / "quercus-engine"):
        sub_paths.add("quercus-engine")

    for rel in sorted(sub_paths):
        sub_dir = repo_root / rel
        if is_link_or_junction(sub_dir):
            warnings.append(
                f"Submodule path '{rel}' is a local symlink/junction; report and block until removed before committing."
            )
            continue
        if sub_dir.is_dir():
            if (sub_dir / ".git").exists():
                sub_status = run_git(sub_dir, ["status", "--porcelain"])
                if sub_status.returncode != 0:
                    warnings.append(f"Failed to check nested submodule '{rel}' status.")
                elif sub_status.stdout.strip():
                    warnings.append(
                        f"Nested submodule '{rel}' has uncommitted local changes; clean up before committing in parent repo."
                    )
            elif any(sub_dir.iterdir()):
                warnings.append(
                    f"Directory '{rel}' contains files without a '.git' entry (possible temporary copy instead of gitlink)."
                )
    return warnings


def inspect_oversized_rust_files(repo_root: Path, files: list[str]) -> list[dict[str, Any]]:
    oversized: list[dict[str, Any]] = []
    for rel in files:
        if not rel.endswith(".rs") or rel.startswith("vendor/"):
            continue
        full = repo_root / rel
        if not full.is_file():
            continue
        try:
            line_count = len(full.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            continue
        if line_count > 500:
            tier = "gt_1000" if line_count > 1000 else "gt_500"
            oversized.append({"path": rel, "lines": line_count, "tier": tier})
    return oversized


def detect_cfg_diff_files(repo_root: Path, diff_args: list[str], rs_files: list[str]) -> list[str]:
    """Detect Rust files whose diff adds/modifies #[cfg(...)] conditional compilation."""
    if not rs_files or not diff_args:
        return []
    found: list[str] = []
    for rel in rs_files:
        if rel.startswith("vendor/"):
            continue
        res = run_git(repo_root, ["diff", "-U0", *diff_args, "--", rel])
        if res.returncode == 0 and CFG_DIFF_RE.search(res.stdout):
            found.append(rel)
    return found


def is_c_abi_path(rel: str) -> bool:
    return rel in C_ABI_EXACT_FILES or any(rel.startswith(prefix) for prefix in C_ABI_DIR_PREFIXES)


def build_signals(
    repo_root: Path,
    repo_kind: str,
    all_files: list[str],
    risk_files: list[str],
    gitlink_changes: list[str],
    diff_args: list[str],
) -> dict[str, Any]:
    sdk_consumers = [f for f in risk_files if f.startswith(SDK_CONSUMER_PREFIXES)] if repo_kind == "oak" else []
    sdk_guard_script_touched = repo_kind == "oak" and "tooling/check_sdk_consumers.py" in risk_files
    ai_manifests: list[str] = []
    ai_any = any(
        f.startswith("ai/") or f == ".github/workflows/ai-headless.yml"
        for f in risk_files
    )
    for prefix, manifest in AI_MANIFEST_WORKSPACES:
        if any(f.startswith(prefix) for f in risk_files) and (repo_root / manifest).is_file():
            ai_manifests.append(manifest)

    c_abi_files = [f for f in risk_files if is_c_abi_path(f)] if repo_kind == "quercus-engine" else []

    platform_files = {
        f for f in risk_files if any(tok in f.lower() for tok in PLATFORM_SENSITIVE_TOKENS)
    }
    rs_files = [f for f in all_files if f.endswith(".rs")]
    cfg_files = detect_cfg_diff_files(repo_root, diff_args, rs_files)
    platform_files.update(cfg_files)

    # Root Rust workspace check triggers:
    # In oak, crates/oak-app depends on ai/oak-ai-tools and quercus-engine-rs; pure ai/oak-ai-mcp or ai/ci edits stay isolated.
    if repo_kind == "oak":
        root_rust_touched = bool(gitlink_changes) or any(
            f in ("Cargo.toml", "Cargo.lock")
            or f.startswith(("crates/", "examples/", "ai/oak-ai-tools/"))
            and (f.endswith(".rs") or f.endswith("Cargo.toml") or f.endswith("Cargo.lock"))
            for f in risk_files
        )
    else:
        root_rust_touched = repo_kind != "oak-csharp" and any(
            f.endswith((".rs", "Cargo.toml", "Cargo.lock")) for f in risk_files
        )

    executable_hooks_touched = [
        f
        for f in risk_files
        if f.startswith(("tooling/", "ai/ci/", "ai/agent/scripts/", ".github/workflows/"))
        or (
            repo_kind == "oak-csharp"
            and (
                f.lower().endswith(
                    (".csproj", ".csproj.user", ".proj", ".targets", ".props", ".py", ".sh", ".ps1", ".cmd", ".bat")
                )
                or f.lower().rsplit("/", 1)[-1] in ("nuget.config", "global.json", "packages.lock.json")
            )
        )
        or f.endswith(("build.rs", "package.json", "package-lock.json"))
    ]

    submodule_warnings = inspect_submodules(repo_root, gitlink_changes)
    oversized_files = inspect_oversized_rust_files(repo_root, all_files)

    cache_hints: list[str] = []
    if os.name == "nt":
        if (repo_root / ".cache" / "libclang").is_dir():
            cache_hints.append("Set LIBCLANG_PATH to '<repo>/.cache/libclang'.")
        if (repo_root / ".cache" / "ffmpeg").is_dir():
            cache_hints.append(
                "Set FFMPEG_DIR to '<repo>/.cache/ffmpeg', PKG_CONFIG_PATH to '<repo>/.cache/ffmpeg/lib/pkgconfig', and prepend '<repo>/.cache/ffmpeg/bin' to PATH."
            )
        if repo_kind == "oak":
            cache_hints.append("Set OAK_DISABLE_AUDIO_DEVICE_ENUMERATION=1 when running workspace tests on Windows.")

    return {
        "managed_touched": repo_kind == "oak-csharp" and any(
            f.startswith(("dotnet/", "assets/i18n/", "ai/schema/tools/"))
            or f.lower() in (
                "oak.sln",
                "directory.build.props",
                "directory.build.targets",
                "directory.packages.props",
                "global.json",
                "nuget.config",
                ".github/workflows/managed.yml",
            )
            for f in risk_files
        ),
        "root_rust_touched": root_rust_touched,
        "sdk_consumers_touched": sdk_consumers,
        "sdk_guard_script_touched": sdk_guard_script_touched,
        "ai_touched": ai_any,
        "ai_manifests_touched": ai_manifests,
        "c_abi_touched": c_abi_files,
        "platform_sensitive_touched": sorted(platform_files),
        "cfg_diff_files": cfg_files,
        "executable_hooks_touched": sorted(set(executable_hooks_touched)),
        "gitlink_changes": gitlink_changes,
        "oversized_rust_files": oversized_files,
        "submodule_warnings": submodule_warnings,
        "windows_cache_hints": cache_hints,
    }


def build_recommended_checks(repo_kind: str, signals: dict[str, Any]) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []
    py_cmd = detect_python_cmd()

    if repo_kind in ("oak", "oak-csharp"):
        if signals["managed_touched"]:
            for name, command, tier in (
                ("Restore managed tests", "dotnet restore dotnet/Oak.UnitTests --locked-mode", "required"),
                ("Run managed tests", "dotnet test dotnet/Oak.UnitTests -c Release --no-restore", "required"),
                (
                    "Build desktop (locked)",
                    "dotnet build dotnet/Oak.Desktop -c Release -p:RestoreLockedMode=true",
                    "required",
                ),
                ("SDK export guard tests", f"{py_cmd} -B dotnet/Oak.SdkTests/test-exports.py", "required"),
            ):
                checks.append({
                    "name": name, "tier": tier, "command": command,
                    "reason": "Managed unit job in .github/workflows/managed.yml.",
                })
        if signals["root_rust_touched"]:
            checks.append(
                {
                    "name": "Format root workspace",
                    "tier": "required",
                    "command": "cargo fmt --all -- --check",
                    "reason": "Oak requires rustfmt compliance across the root workspace.",
                }
            )
        for manifest in signals["ai_manifests_touched"]:
            checks.append(
                {
                    "name": f"Format {manifest}",
                    "tier": "required",
                    "command": f"cargo fmt --all --manifest-path {manifest} -- --check",
                    "reason": "Standalone AI workspaces are formatted separately from the root workspace.",
                }
            )
        if repo_kind == "oak" and (
            signals["sdk_consumers_touched"] or signals["sdk_guard_script_touched"]
            or signals["root_rust_touched"]
        ):
            checks.append(
                {
                    "name": "SDK consumer boundary guard (Python 3.11+)",
                    "tier": "required",
                    "command": f"{py_cmd} tooling/check_sdk_consumers.py",
                    "reason": "CI enforces that oak-app, oak-cli, and examples/sdk_editor depend only on quercus-engine-rs for engine access.",
                }
            )
        if signals["root_rust_touched"]:
            checks.append(
                {
                    "name": "Workspace check (locked)",
                    "tier": "required",
                    "command": "cargo check --workspace --locked",
                    "reason": "Matches oak CI build step.",
                }
            )
            checks.append(
                {
                    "name": "Compile full test targets",
                    "tier": "required",
                    "command": "cargo test --workspace --locked --no-run",
                    "reason": "Prevents broken symbols in untouched test modules from slipping into CI.",
                }
            )
            checks.append(
                {
                    "name": "Run affected crate tests (fill crate name)",
                    "tier": "required",
                    "command": "cargo test --locked -p <affected-crate> -- --test-threads=1",
                    "reason": "Verify runtime behavior after full test-target compilation.",
                }
            )
        if signals["ai_touched"]:
            checks.append(
                {
                    "name": "AI headless suite (prepare deps + build MCP + offline run)",
                    "tier": "required",
                    "command": "bash ai/agent/scripts/build-mcp.sh; bash ai/ci/run.sh",
                    "reason": "Required when ai/ or ai-headless.yml changes; ensure cargo fetch --locked / npm ci ran and do not set OAK_CI_SKIP_* for full PASS.",
                }
            )
    elif repo_kind == "quercus-engine":
        if signals["root_rust_touched"]:
            checks.append(
                {
                    "name": "Format workspace",
                    "tier": "required",
                    "command": "cargo fmt --all -- --check",
                    "reason": "Quercus requires rustfmt compliance.",
                }
            )
        if signals["c_abi_touched"]:
            checks.append(
                {
                    "name": "C ABI header drift check",
                    "tier": "required",
                    "command": f"{py_cmd} tooling/gen_c_header.py --check",
                    "reason": "Mandatory when C ABI sources, headers, or generator change.",
                }
            )
            checks.append(
                {
                    "name": "C ABI docs drift check",
                    "tier": "required",
                    "command": f"{py_cmd} tooling/gen_c_api_docs.py --check",
                    "reason": "Mandatory when C ABI docs or exported declarations change.",
                }
            )
            if os.name == "nt":
                doc_cmd_rs = "$env:DOCS_RS='1'; cargo doc -p quercus-engine-rs --no-default-features --no-deps; Remove-Item Env:DOCS_RS"
                doc_cmd_eng = "$env:DOCS_RS='1'; cargo doc -p quercus-engine --no-default-features --features docs-only --no-deps; Remove-Item Env:DOCS_RS"
            else:
                doc_cmd_rs = "DOCS_RS=1 cargo doc -p quercus-engine-rs --no-default-features --no-deps"
                doc_cmd_eng = "DOCS_RS=1 cargo doc -p quercus-engine --no-default-features --features docs-only --no-deps"
            checks.append(
                {
                    "name": "docs.rs check (quercus-engine-rs)",
                    "tier": "required",
                    "command": doc_cmd_rs,
                    "reason": "Matches quercus-engine Linux CI docs.rs build.",
                }
            )
            checks.append(
                {
                    "name": "docs.rs check (quercus-engine)",
                    "tier": "required",
                    "command": doc_cmd_eng,
                    "reason": "Matches quercus-engine Linux CI docs.rs build.",
                }
            )
            checks.append(
                {
                    "name": "C11 header syntax check (Linux/Unix cc)",
                    "tier": "optional-platform",
                    "command": "cc -std=c11 -Wall -Wextra -Werror -I crates/quercus-engine/include -fsyntax-only examples/c/hello.c",
                    "reason": "Matches quercus-engine Linux CI C11 header check.",
                }
            )
            checks.append(
                {
                    "name": "C++17 header syntax check (Linux/Unix c++)",
                    "tier": "optional-platform",
                    "command": "c++ -std=c++17 -Wall -Wextra -Werror -I crates/quercus-engine/include -fsyntax-only -x c++ examples/c/hello.c",
                    "reason": "Matches quercus-engine Linux CI C++17 header check.",
                }
            )
        if signals["root_rust_touched"]:
            checks.append(
                {
                    "name": "Compile full test targets",
                    "tier": "required",
                    "command": "cargo test --workspace --no-run",
                    "reason": "Ensures all workspace test binaries compile cleanly before filtered runs.",
                }
            )
            checks.append(
                {
                    "name": "Run affected crate tests single-threaded (fill crate name)",
                    "tier": "required",
                    "command": "cargo test -p <affected-crate> -- --test-threads=1",
                    "reason": "Matches quercus-engine CI single-threaded test execution.",
                }
            )
    return checks


def collect_context(repo_path: Path, base_ref: str | None) -> tuple[int, dict[str, Any]]:
    if shutil.which("git") is None:
        return 1, {"error": "git executable not found in PATH."}
    if not repo_path.is_dir():
        return 1, {"error": f"Repository path is not an existing directory: {repo_path}"}

    top = run_git(repo_path, ["rev-parse", "--show-toplevel"])
    if top.returncode != 0:
        return 1, {"error": f"Not a git repository: {repo_path}"}

    repo_root = Path(top.stdout.strip()).resolve()
    repo_kind = detect_repo_kind(repo_root)

    head_valid = run_git(repo_root, ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"]).returncode == 0
    if head_valid:
        branch_res = run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
        branch = branch_res.stdout.strip() if branch_res.returncode == 0 else "HEAD"
        head_res = run_git(repo_root, ["rev-parse", "--short", "HEAD"])
        head_sha = head_res.stdout.strip() if head_res.returncode == 0 else ""
    else:
        sym = run_git(repo_root, ["symbolic-ref", "--quiet", "--short", "HEAD"])
        branch = sym.stdout.strip() if sym.returncode == 0 else "HEAD (unborn)"
        head_sha = "(unborn)"

    st_ok, status, st_err = parse_porcelain_status(repo_root)
    if not st_ok:
        return 1, {"error": f"Failed to inspect git status: {st_err}"}

    has_working_changes = bool(status["staged"] or status["unstaged"] or status["untracked"])

    resolved_base: str | None = None
    merge_base: str | None = None
    diff_mode = "empty"
    diff_command = ""
    diff_args: list[str] = []
    changed_files: list[str] = []
    rename_old_files: list[str] = list(status["rename_sources"])
    diff_stat = ""
    commits: list[dict[str, Any]] = []
    commits_missing_signoff: list[str] = []
    gitlink_changes: list[str] = []

    if base_ref:
        if not head_valid:
            return 1, {"error": "Cannot compare against --base when repository has no commits yet (unborn HEAD)."}
        verify = run_git(
            repo_root, ["rev-parse", "--verify", "--quiet", "--end-of-options", f"{base_ref}^{{commit}}"]
        )
        if verify.returncode != 0:
            return 1, {"error": f"Invalid base commit ref: '{base_ref}'"}
        resolved_base = base_ref
        mb = run_git(repo_root, ["merge-base", base_ref, "HEAD"])
        if mb.returncode != 0 or not mb.stdout.strip():
            return 1, {"error": f"No common merge-base between '{base_ref}' and HEAD (shallow clone or unrelated history)."}
        merge_base = mb.stdout.strip()
        diff_mode = "branch-vs-base"
        diff_command = f"git diff --merge-base {base_ref}"
        diff_args = [merge_base]
        ok, changed_files, old_paths, err = parse_diff_name_status(repo_root, diff_args)
        if not ok:
            return 1, {"error": f"Failed to collect diff against '{base_ref}': {err}"}
        rename_old_files.extend(old_paths)
        diff_stat = run_git(repo_root, ["diff", "--stat", merge_base]).stdout.strip()
        commits, commits_missing_signoff = collect_commits(repo_root, f"{base_ref}..HEAD")
        gitlink_changes = detect_gitlink_changes(repo_root, diff_args)
    elif not head_valid:
        diff_mode = "unborn-head"
        diff_command = "git diff --cached"
        diff_args = ["--cached"]
        ok, changed_files, old_paths, err = parse_diff_name_status(repo_root, diff_args)
        if not ok:
            return 1, {"error": f"Failed to inspect staged files on unborn HEAD: {err}"}
        rename_old_files.extend(old_paths)
        changed_files = sorted(set(changed_files) | set(status["staged"]))
        diff_stat = run_git(repo_root, ["diff", "--cached", "--stat"]).stdout.strip()
    else:
        default_base = detect_default_base(repo_root)
        branch_commits: list[dict[str, Any]] = []
        branch_missing_signoff: list[str] = []
        mb_sha: str | None = None
        if default_base:
            mb = run_git(repo_root, ["merge-base", default_base, "HEAD"])
            if mb.returncode == 0 and mb.stdout.strip():
                mb_sha = mb.stdout.strip()
                branch_commits, branch_missing_signoff = collect_commits(repo_root, f"{default_base}..HEAD")

        if default_base and mb_sha and branch_commits:
            # Branch has committed work: always diff from merge-base against working tree so committed + uncommitted changes are both included.
            resolved_base = default_base
            merge_base = mb_sha
            diff_mode = "branch-vs-base"
            diff_command = f"git diff --merge-base {default_base}"
            diff_args = [merge_base]
            ok, changed_files, old_paths, err = parse_diff_name_status(repo_root, diff_args)
            if not ok:
                return 1, {"error": f"Failed to collect diff against '{default_base}': {err}"}
            rename_old_files.extend(old_paths)
            diff_stat = run_git(repo_root, ["diff", "--stat", merge_base]).stdout.strip()
            commits = branch_commits
            commits_missing_signoff = branch_missing_signoff
            gitlink_changes = detect_gitlink_changes(repo_root, diff_args)
        elif has_working_changes:
            diff_mode = "working-tree"
            diff_command = "git diff HEAD"
            diff_args = ["HEAD"]
            ok, changed_files, old_paths, err = parse_diff_name_status(repo_root, diff_args)
            if not ok:
                return 1, {"error": f"Failed to inspect working-tree diff: {err}"}
            rename_old_files.extend(old_paths)
            diff_stat = run_git(repo_root, ["diff", "--stat", "HEAD"]).stdout.strip()
            gitlink_changes = detect_gitlink_changes(repo_root, diff_args)
        elif default_base is None:
            # Standalone repo with no main/master/upstream ref: fall back to last commit if present.
            prev = run_git(repo_root, ["rev-parse", "--verify", "--quiet", "HEAD~1^{commit}"])
            if prev.returncode == 0:
                diff_mode = "last-commit"
                resolved_base = "HEAD~1"
                diff_command = "git diff HEAD~1..HEAD"
                diff_args = ["HEAD~1", "HEAD"]
                ok, changed_files, old_paths, err = parse_diff_name_status(repo_root, diff_args)
                if not ok:
                    return 1, {"error": f"Failed to inspect last commit diff: {err}"}
                rename_old_files.extend(old_paths)
                diff_stat = run_git(repo_root, ["diff", "--stat", "HEAD~1", "HEAD"]).stdout.strip()
                commits, commits_missing_signoff = collect_commits(repo_root, "HEAD~1..HEAD")
                gitlink_changes = detect_gitlink_changes(repo_root, diff_args)
        else:
            # Clean working tree and HEAD has 0 commits ahead of default_base -> empty diff (do not review upstream commits).
            resolved_base = default_base
            diff_mode = "empty"

    all_files = sorted(set(changed_files) | set(status["untracked"]))
    risk_files = sorted(set(all_files) | set(rename_old_files))
    if not all_files:
        diff_mode = "empty"

    standards_files = [rel for rel in STANDARDS_CANDIDATES if (repo_root / rel).is_file()]
    issue_refs = extract_issue_refs(commits, branch)
    spec_candidates = find_spec_candidates(repo_root, branch)
    signals = build_signals(repo_root, repo_kind, all_files, risk_files, gitlink_changes, diff_args)
    recommended_checks = build_recommended_checks(repo_kind, signals)

    payload: dict[str, Any] = {
        "repo_root": str(repo_root),
        "repo_kind": repo_kind,
        "branch": branch,
        "head_sha": head_sha,
        "diff_mode": diff_mode,
        "base_ref": resolved_base,
        "merge_base": merge_base,
        "diff_command": diff_command,
        "has_working_changes": has_working_changes,
        "status": status,
        "changed_files": changed_files,
        "rename_old_files": sorted(set(rename_old_files)),
        "untracked_files": status["untracked"],
        "all_files": all_files,
        "diff_stat": diff_stat,
        "commits": commits,
        "commits_missing_signoff": commits_missing_signoff,
        "issue_refs": issue_refs,
        "standards_files": standards_files,
        "spec_candidates": spec_candidates,
        "signals": signals,
        "recommended_checks": recommended_checks,
    }
    return 0, payload


def format_human(data: dict[str, Any]) -> str:
    if "error" in data:
        return f"Error: {data['error']}"
    lines: list[str] = [
        f"Repository: {data['repo_kind']} ({data['branch']} @ {data['head_sha']})",
        f"Diff mode: {data['diff_mode']}"
        + (f" | Base: {data['base_ref']}" if data["base_ref"] else ""),
        f"Diff command: {data['diff_command'] or 'none (empty diff)'}",
        f"Changed files: {len(data['changed_files'])} | Untracked: {len(data['untracked_files'])}",
    ]
    if data["diff_mode"] == "branch-vs-base" and data["has_working_changes"]:
        lines.append("Note: Working tree has uncommitted/untracked changes (included alongside branch commits).")
    if data["diff_mode"] == "empty" and data["base_ref"]:
        lines.append(
            f"Note: No changes ahead of '{data['base_ref']}'. Pass --base HEAD~1 (or another ref) to review past commits."
        )
    if data["repo_kind"] == "other":
        lines.append(
            "Warning: Repository is neither 'oak', 'oak-csharp', nor 'quercus-engine'. oak-pr-review is tailored for Oak/Quercus."
        )
    if len(data["commits"]) > 50:
        lines.append(
            f"Note: {len(data['commits'])} commits since '{data['base_ref']}'. Pass --base <ref> to narrow the review range."
        )
    if data["commits"]:
        lines.append("Commits:")
        for c in data["commits"][:12]:
            lines.append(f"  - {c['sha']} {c['subject']}")
        if len(data["commits"]) > 12:
            lines.append(f"  ... ({len(data['commits']) - 12} more)")
    if data["commits_missing_signoff"]:
        lines.append(
            f"CLA warning: {len(data['commits_missing_signoff'])} non-merge commit(s) missing 'Signed-off-by' (see CLA.md)."
        )
    if data["issue_refs"]:
        shown_refs = data["issue_refs"][:12]
        suffix = f" (+{len(data['issue_refs']) - 12} more)" if len(data["issue_refs"]) > 12 else ""
        lines.append("Issue refs: " + ", ".join(shown_refs) + suffix)
    if data["standards_files"]:
        lines.append("Standards files: " + ", ".join(data["standards_files"]))
    if data["spec_candidates"]:
        lines.append("Spec candidates: " + ", ".join(data["spec_candidates"]))

    sig = data["signals"]
    active_signals: list[str] = []
    if sig["managed_touched"]:
        active_signals.append("Managed SDK and application")
    if sig["sdk_consumers_touched"]:
        active_signals.append(f"SDK consumers ({len(sig['sdk_consumers_touched'])} files)")
    if sig["sdk_guard_script_touched"]:
        active_signals.append("SDK guard script")
    if sig["ai_touched"]:
        active_signals.append("ai/ stack")
    if sig["c_abi_touched"]:
        active_signals.append(f"Quercus C ABI ({len(sig['c_abi_touched'])} files)")
    if sig["platform_sensitive_touched"]:
        active_signals.append(
            f"Platform/media/GPU/cfg sensitive ({len(sig['platform_sensitive_touched'])} files)"
        )
    if active_signals:
        lines.append("Risk domains: " + "; ".join(active_signals))

    if sig["executable_hooks_touched"]:
        lines.append(
            "Security note: Executable scripts/build hooks modified ("
            + ", ".join(sig["executable_hooks_touched"][:6])
            + "); inspect before running CI on untrusted PRs."
        )

    if sig["oversized_rust_files"]:
        lines.append("Oversized changed Rust files (excluding vendor/):")
        for item in sig["oversized_rust_files"][:10]:
            lines.append(f"  - {item['path']} ({item['lines']} lines)")
        if len(sig["oversized_rust_files"]) > 10:
            lines.append(f"  ... ({len(sig['oversized_rust_files']) - 10} more)")

    if sig["submodule_warnings"]:
        lines.append("Submodule warnings:")
        for w in sig["submodule_warnings"]:
            lines.append(f"  - {w}")

    if sig["windows_cache_hints"]:
        lines.append("Windows local cache hints:")
        for h in sig["windows_cache_hints"]:
            lines.append(f"  - {h}")

    if data["recommended_checks"]:
        lines.append("Recommended local CI checks:")
        for idx, chk in enumerate(data["recommended_checks"], start=1):
            tag = "[optional-platform]" if chk.get("tier") == "optional-platform" else "[required]"
            lines.append(f"  {idx}. {tag} {chk['name']}: `{chk['command']}`")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Collect read-only Oak/Quercus review and CI gate context."
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="Path inside the target git repository (default: current directory).",
    )
    parser.add_argument(
        "--base",
        default=None,
        help="Explicit base commit ref (branch, tag, or commit SHA) for diff comparison.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit full structured JSON instead of compact text summary.",
    )
    args = parser.parse_args(argv)

    repo_path = Path(args.repo).resolve()
    code, payload = collect_context(repo_path, args.base)
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        stream = sys.stderr if code != 0 else sys.stdout
        print(format_human(payload), file=stream)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
