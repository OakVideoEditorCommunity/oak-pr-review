<p align="center">
  <strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <img src="./assets/readme/hero-en.svg" width="100%" alt="oak-pr-review: Tailored PR review, local pre-push CI gate, and English PR drafting agent skill for Oak Video Editor and Quercus Engine, showing live read-only collector output.">
</p>

<p align="center">
  <a href="https://github.com/OakVideoEditorCommunity/oak-editor"><img src="https://img.shields.io/badge/Target-Oak%20%26%20Quercus-2ea44f" alt="Target Oak and Quercus"></a>
  <a href="./SKILL.md"><img src="https://img.shields.io/badge/Version-0.1.0-1f6feb" alt="Version 0.1.0"></a>
  <a href="./scripts/collect_oak_context.py"><img src="https://img.shields.io/badge/Python-3.10%2B%20%2F%203.11%2B-3776ab" alt="Python 3.10+ and 3.11+"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-d29922" alt="MIT License"></a>
</p>

An agent skill tailored specifically for **[OakVideoEditorCommunity/oak-editor](https://github.com/OakVideoEditorCommunity/oak-editor)** (and legacy Rust **[OakVideoEditorCommunity/oak](https://github.com/OakVideoEditorCommunity/oak)**) and **[OakVideoEditorCommunity/quercus-engine](https://github.com/OakVideoEditorCommunity/quercus-engine)**. It combines a read-only cross-platform context collector, two-axis code review, local pre-push CI verification, and structured English PR drafting into one gated workflow—so contributors catch architecture violations, missing tests, broken builds, and CLA omissions locally before pushing.

C# Oak (`oak-csharp`) uses .NET 10 locked restore, Release unit tests, locked `Oak.Desktop` build, and cross-platform SDK export guard tests. See [managed review guidance](SKILL.md#managed-oak-oak-csharp).

---

## Real Output Before You Push

Instead of guessing which checks apply, every run starts with `scripts/collect_oak_context.py`—a read-only Python script that inspects your git branch, working tree, risk domains, and CLA trailers in seconds:

```text
Repository: oak (feat/audio-track-solo-100 @ 1c74551ef)
Diff mode: branch-vs-base | Base: upstream/main
Changed files: 8 | Untracked: 0
CLA warning: 2 non-merge commit(s) missing 'Signed-off-by' (see CLA.md).
Risk domains: SDK consumers (7 files); Platform/media/GPU/cfg sensitive (2 files)
Submodule warnings:
  - Submodule gitlink 'quercus-engine' changed in diff (verify upstream dependency PR is merged before opening a Ready downstream PR).
Recommended local CI checks:
  1. [required] Format root workspace: `cargo fmt --all -- --check`
  2. [required] SDK consumer boundary guard (Python 3.11+): `py -3 tooling/check_sdk_consumers.py`
  3. [required] Workspace check (locked): `cargo check --workspace --locked`
  4. [required] Compile full test targets: `cargo test --workspace --locked --no-run`
  5. [required] Run affected crate tests (fill crate name): `cargo test --locked -p <affected-crate> -- --test-threads=1`
```

---

## How It Works

<p align="center">
  <img src="./assets/readme/workflow-en.svg" width="100%" alt="oak-pr-review four-stage gated pipeline: Context Script, Two-Axis Audit with Gate 1, Pre-Push CI Gate with Gate 2, and English PR Body.">
</p>

Run the complete `full` pipeline from end to end, or call any single stage directly (`review`, `ci-check`, or `pr-draft`).

---

## Core Features in Detail

### 1. Cross-Platform Read-Only Context Collector (`scripts/collect_oak_context.py`)
- **Automatic repo & base detection:** Distinguishes `oak`, `oak-csharp`, `quercus-engine`, and non-Oak repositories; automatically selects the closest trusted base ref (`upstream/main` before stale forks) and keeps both committed branch changes and uncommitted working-tree edits in scope.
- **Unicode, dotfile & rename safe:** Runs `git --no-optional-locks -c core.quotepath=false` with NUL-delimited (`-z`) parsing so dotfiles (`.github/workflows/`), Chinese paths, spaces, and cross-directory renames never break risk detection.
- **Oak/Quercus risk signals:** Detects SDK consumers, standalone `ai/` workspaces, exact Quercus C ABI sources (`crates/quercus-engine-rs/src/` without false positives on `tests/`), `#[cfg(...)]` diffs, modified build/script hooks, committed `quercus-engine` gitlink bumps (mode `160000`), symlinks/Windows junctions, oversized Rust files (`>500` / `>1000` lines, excluding `vendor/`), and commits missing `Signed-off-by`.

### 2. Two-Axis Code Review (`review`, default mode)
Review findings are split into two independent axes so clean formatting never hides a broken requirement—and working code never hides an architecture violation:
- **Axis 1 — Quality, Safety & Lean:** Reviews callers and tests (not just the diff) in strict priority order: `Bug` (including `NaN`/`±Inf`, integer overflow, broken callers) -> `Risk` (FFI lifetimes, silent fallbacks, leaked secrets/paths) -> `Scale` (render/audio contention, full-frame clones, O(n²)) -> `Missing test` -> `Speed` -> `Lean` (dead code, YAGNI, duplication). Every finding requires a concrete trigger case and minimal fix, grouped into **Must fix / Should fix / Nice to have** with sequential numbering.
- **Axis 2 — Oak/Quercus Standards & Spec Alignment:**
  - *Hard violations (Gate 1 blockers):* `oak` SDK engine boundary (`quercus-engine-rs` only for engine access), `ai/` workspace isolation, error integrity, clean commits, `CLA.md` compliance, and missing core Spec/Issue acceptance criteria.
  - *Project preferences:* Maintainer Rust conventions (`impl From<i32>`, `..Default::default()`, direct `pub` field access) and `docs/code-style.md` rules (module-scope `use`, file size, separating style commits from features), plus deduplicated Fowler code smells as judgement calls.
- **Host-adaptive execution:** Spawns parallel read-only sub-agents when supported, or runs both axes sequentially without cross-axis reranking.

### 3. Local Pre-Push CI Gate (`ci-check`)
- **In `oak-csharp`:** .NET 10 locked restore (`dotnet restore dotnet/Oak.UnitTests --locked-mode`), Release unit tests (`dotnet test dotnet/Oak.UnitTests -c Release --no-restore`), locked desktop build (`dotnet build dotnet/Oak.Desktop -c Release -p:RestoreLockedMode=true`), cross-platform SDK export guard tests (`dotnet/Oak.SdkTests/test-exports.py`), `[optional-platform]` RID-specific NativeAOT publish/native verification, plus overlapping `ai/` checks.
- **In `oak` (legacy Rust):** Root + 3 standalone `ai/` workspace `cargo fmt --all -- --check`, `tooling/check_sdk_consumers.py`, `cargo check --workspace --locked`, full `cargo test --workspace --locked --no-run`, targeted tests, and `ai/ci/run.sh` (with full pre-steps and no false-green `OAK_CI_SKIP_*` bypass).
- **In `quercus-engine`:** `cargo fmt --all -- --check`, C ABI drift checks (`tooling/gen_c_header.py --check`, `tooling/gen_c_api_docs.py --check`), `DOCS_RS` doc builds (both POSIX and Windows PowerShell 5.1 syntax), optional Linux `cc`/`c++` C11/C++17 header syntax checks, `cargo test --workspace --no-run`, and single-threaded targeted tests.
- **Platform matrix & cross-repo guard:** Prompts reading `.github/workflows/managed.yml` / `.github/workflows/ci.yml` for Linux/macOS/Windows packaging, interop, codec, FFmpeg, OCIO, and GPU differences, blocks Ready `oak-editor` / `oak` PRs when an unmerged `quercus-engine` gitlink or pinned ref is detected, flags dirty submodules/temporary links without destructive auto-cleanup, and inspects modified executable scripts/build hooks before running untrusted PRs.
- **Zero-illusion verdict:** Every `[required]` item must be `PASS` (even `NOT CHECKED` blocks Gate 2); only `[optional-platform]` items (such as Linux `cc`/`c++` on Windows) may pass as `NOT CHECKED` with explicit disclosure.

### 4. Structured English PR Drafting (`pr-draft`) & Gated Pipeline (`full`)
- **Upstream English community standard:** Produces ready-to-paste English PR descriptions with a minimal high-signal `Summary` visual (diff sketch, call tree, file tree, pseudocode, or Mermaid), fact-only `Evidence`, `Merge Danger` (`one-way` vs `two-way` door + blast radius), optional `Cross-Repo Dependency`, and `CLA.md` reminders (`git commit -s` and Article 2.1(d) AI-assisted origin disclosure).
- **Flexible report language:** Review and CI gate reports default to English and switch to Chinese whenever requested; upstream PR bodies remain English unless explicitly drafted as internal notes.
- **Hard Gates (`full`):** Automatically stops at **Gate 1** (`Must fix`, hard rule violation, or missing core Spec) or **Gate 2** (any `[required]` CI failure/blocker) instead of drafting a PR on broken code.

---

## Installation

### 1. Ask Your Agent to Install (Recommended)

Copy and send this prompt to your AI coding agent:

```text
Please install this skill from https://github.com/OakVideoEditorCommunity/oak-pr-review
```

### 2. Install via Skills CLI

If you use the Skills CLI (Node.js is only needed for this optional installer, not for running the skill):

```bash
npx skills add OakVideoEditorCommunity/oak-pr-review
```

### 3. Manual Local Copy

Clone this repository and copy the folder (`SKILL.md`, `references/`, `scripts/`, `tests/`) into your agent host's skills directory.

## Configuration & Credentials

**No extra configuration or API keys required.** The skill runs locally using your existing `git`, Python, `.NET 10 SDK` (for C# Oak), and Rust `cargo` toolchains. Optional remote GitHub issue lookup reuses your existing `gh` CLI authentication if available.

---

## Quick Start Prompts

| Goal | Example Prompt |
| --- | --- |
| Default code review | `"Review my Oak changes"` / `"帮我 review 一下当前改动，输出中文报告"` |
| Full pre-PR pipeline | `"Run oak-pr-review full on my branch"` / `"用 oak-pr-review 走一遍提 PR 全流程，审查报告用中文"` |
| Local CI gate only | `"Run the Oak pre-push CI check on this repo"` |
| English PR body only | `"Draft an English PR description for my current branch"` |
| Explicit base range | `"Review my quercus-engine changes against upstream/main"` |

---

## Requirements & Compatibility

- **Required runtime:** Python 3.10+ (standard library only) and `git` for `collect_oak_context.py`; **Python 3.11+** is required when running `oak/tooling/check_sdk_consumers.py` (uses `tomllib`).
- **Optional runtime:** `.NET 10 SDK` (for managed `oak-csharp` local CI checks), Rust `cargo` toolchain (for Rust local CI checks), `bash` + Node 24 + `ffmpeg` (for `ai/ci/run.sh`), `cc`/`c++` (for Linux/Unix C11/C++17 header checks), and `gh` CLI (for remote issue lookup).
- **Host capabilities:** Host-neutral; works with any standard agent host, with or without parallel sub-agent support.

| Dimension | Status |
| --- | --- |
| Windows | Verified (14 regression tests + live read-only checks on `oak-editor`, `oak`, and `quercus-engine`; managed `.NET` commands static-checked against `managed.yml`) |
| macOS / Linux | Static-checked only (unverified on host OS) |
| Without sub-agent support | Supported (sequential two-axis fallback) |
| Without browser / GUI | Supported |
| Offline environment | Supported (remote issue lookup via `gh` is optional) |

## Data, Privacy & Security Boundaries

- `scripts/collect_oak_context.py` invokes `git` with `--no-optional-locks` (`GIT_OPTIONAL_LOCKS=0`) and `-c core.quotepath=false`; it never modifies repository files or git history.
- Running `ci-check` commands produces standard local `.NET` (`bin/`/`obj/`, plus `dotnet/artifacts/` on publish) or Cargo (`target/`) build artifacts and AI CI logs (`${HOME}/.local/share/oak-ai/runs/`); on external or untrusted PRs, modified scripts and build hooks must be inspected and approved before execution.
- No telemetry or third-party endpoints are contacted by the skill scripts. Source diffs and outputs remain inside your active agent session.
- The skill never runs `git push`, `gh pr create`, `gh pr ready`, or destructive file/submodule cleanup without explicit user approval.

## Scope & Neighboring Skills

- **In scope:** Code review, local pre-push CI verification, and English PR drafting specifically for `OakVideoEditorCommunity/oak-editor` (and legacy Rust `OakVideoEditorCommunity/oak`) and `OakVideoEditorCommunity/quercus-engine`.
- **Out of scope:** Routine feature coding, debugging, whole-repository audits, or non-Oak repositories (use generic review or audit skills for other projects).

## Running Tests & Troubleshooting

```bash
# Run the 14-case regression suite (macOS / Linux)
python3 -m unittest discover -s tests -v

# Run the 14-case regression suite (Windows)
py -3 -m unittest discover -s tests -v

# Test read-only context collection directly against an Oak or Quercus checkout
py -3 scripts/collect_oak_context.py --repo <path-to-oak-or-quercus> [--base upstream/main]
```

If a synced branch reports `empty` and you want to inspect the latest commit, pass `--base HEAD~1` explicitly.

## License

Released under the [MIT License](LICENSE).
