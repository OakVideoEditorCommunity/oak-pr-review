# oak-pr-review

[![Target](https://img.shields.io/badge/Target-Oak%20%26%20Quercus-2ea44f)](https://github.com/OakVideoEditorCommunity/oak)
[![Version](https://img.shields.io/badge/Version-0.1.0-blue)](SKILL.md)
[![Python](https://img.shields.io/badge/Python-3.10%2B%20%2F%203.11%2B-3776ab)](scripts/collect_oak_context.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A tailored PR review, pre-push CI verification, and English PR drafting agent skill for contributors working on **[OakVideoEditorCommunity/oak](https://github.com/OakVideoEditorCommunity/oak)** and **[OakVideoEditorCommunity/quercus-engine](https://github.com/OakVideoEditorCommunity/quercus-engine)**.

## Why Install This Skill

Contributing to Oak and Quercus involves multi-workspace Rust formatting (root + standalone `ai/` crates), zero-tolerance SDK engine boundaries (`quercus-engine-rs`), C ABI header/docs drift generators, cross-platform FFmpeg/OCIO/GPU CI matrices, `CLA.md` (`Signed-off-by` + AI-assisted origin disclosure), and strict `quercus-engine` -> `oak` cross-repo PR ordering.

`oak-pr-review` bundles those real project rules and a cross-platform read-only context collector into one gated workflow so club and community contributors catch bugs, style violations, and CI breaks locally before pushing.

## What You Get

| Mode | Output | Key Coverage |
| --- | --- | --- |
| `review` *(default)* | Two-axis review report | **Axis 1:** Bugs (`NaN`/`±Inf`, edge cases, callers), FFI/data safety, concurrency/scale, missing tests, hot-path speed, lean code. **Axis 2:** Oak/Quercus hard rules, maintainer Rust conventions, code smells, and Spec/Issue alignment. |
| `ci-check` | `PASS` / `FAIL` / `NOT CHECKED` / `BLOCKED` gate table | Root + `ai/` formatting, `check_sdk_consumers.py`, `quercus-engine` C ABI & `docs.rs` checks, full `--no-run` test compilation, targeted runs, platform CI matrix inspection, and gitlink/submodule cleanliness. |
| `pr-draft` | Ready-to-paste English PR body | High-signal `Summary` visual, verified `Evidence`, `Merge Danger` (`one-way` / `two-way` door + blast radius), optional `Cross-Repo Dependency`, and `CLA.md` reminders. |
| `full` | Gated end-to-end PR pipeline | Runs `review` -> Gate 1 -> `ci-check` -> Gate 2 -> `pr-draft`. Stops on critical bugs, missing Spec acceptance criteria, or required CI failures. |

## Installation

### 1. Ask Your Agent to Install (Recommended)

Copy and send this prompt to your AI coding agent:

```text
Please install this skill from https://github.com/liangshengsheng12333/oak-pr-review
```

### 2. Install via Skills CLI

If you use the Skills CLI (Node.js is only needed for this optional installer, not for running the skill):

```bash
npx skills add liangshengsheng12333/oak-pr-review
```

### 3. Manual Local Copy

Clone or download this repository and copy the folder (containing `SKILL.md`, `references/`, `scripts/`, and `tests/`) into your agent host's skills directory.

## Configuration & Credentials

**No extra configuration or API keys required.** The skill runs locally using your existing `git`, Python, and Rust `cargo` toolchains. Optional remote GitHub issue lookup reuses your existing `gh` CLI authentication if available.

## Usage Examples

Default report language is **English**. Ask for Chinese explicitly when you want Chinese review or CI reports (upstream `OakVideoEditorCommunity` PR descriptions stay strictly English by default).

- **Default code review:** `"Review my Oak changes"` / `"帮我 review 一下 quercus-engine 的当前改动，输出中文报告"`
- **Full pre-PR workflow:** `"Run oak-pr-review full on my branch before I open a PR"` / `"帮我用 oak-pr-review 走一遍提 PR 全流程，审查报告用中文"`
- **Local CI gate only:** `"Run the Oak pre-push CI check on this repo"`
- **English PR body only:** `"Draft an English PR description for my current branch"`

## Repository Structure

```text
oak-pr-review/
├── SKILL.md                        # Mode router, gates, and safety boundaries
├── README.md                       # Contributor guide and compatibility matrix
├── LICENSE                         # MIT License
├── references/
│   ├── review-axes.md              # Two-axis review & Oak/Quercus standards
│   ├── ci-gate.md                  # Pre-push CI matrix, guards, and cross-repo rules
│   └── pr-template.md              # English PR template & CLA checklist
├── scripts/
│   └── collect_oak_context.py      # Cross-platform read-only git/domain collector
└── tests/
    └── test_collect_oak_context.py # Regression test suite (12 cases)
```

## Requirements & Compatibility

- **Required runtime:** Python 3.10+ (standard library only) and `git` for the context collector; **Python 3.11+** is required when running `oak/tooling/check_sdk_consumers.py` (uses `tomllib`).
- **Optional runtime:** Rust `cargo` toolchain (for local CI checks), `bash` + Node 24 + `ffmpeg` (for `ai/ci/run.sh`), `cc`/`c++` (for Linux/Unix C11/C++17 header checks), and `gh` CLI (for fetching remote GitHub issues).
- **Host capabilities:** Host-neutral; works with any standard agent host. Uses parallel read-only sub-agents when supported and falls back cleanly to sequential execution otherwise.

| Dimension | Status |
| --- | --- |
| Windows | Verified (12 unit tests + live read-only smoke checks on `oak` and `quercus-engine`) |
| macOS / Linux | Static-checked only (unverified on host OS) |
| Without sub-agent support | Supported (sequential two-axis fallback) |
| Without browser / GUI | Supported |
| Offline environment | Supported (remote issue lookup via `gh` is optional) |

## Data, Privacy & Security Boundaries

- `scripts/collect_oak_context.py` invokes `git` with `--no-optional-locks` (`GIT_OPTIONAL_LOCKS=0`) and `-c core.quotepath=false`; it does not modify repository files or git history.
- Executing local `ci-check` commands (such as `cargo` or `bash ai/ci/run.sh`) produces standard local build artifacts (`target/`) and AI CI run logs (`${HOME}/.local/share/oak-ai/runs/`); on external or untrusted PRs, the skill instructs inspecting modified scripts and build hooks before running them.
- No telemetry or third-party endpoints are contacted by the skill scripts. Source diffs and command outputs remain inside your active agent host session.
- The skill never runs `git push`, `gh pr create`, `gh pr ready`, or destructive cleanup without explicit user approval.

## Scope & Neighboring Skills

- **In scope:** Code review, local pre-push CI verification, and PR drafting specifically for `OakVideoEditorCommunity/oak` and `OakVideoEditorCommunity/quercus-engine`.
- **Out of scope:** Routine feature coding, debugging, whole-repository audits, or non-Oak repositories (use generic review or audit skills for other projects).

## Running Tests & Troubleshooting

Run the bundled regression suite from the `oak-pr-review/` directory:

- macOS / Linux: `python3 -m unittest discover -s tests -v`
- Windows: `py -3 -m unittest discover -s tests -v`

Run the context collector directly against a local Oak or Quercus checkout:

- macOS / Linux: `python3 scripts/collect_oak_context.py --repo /path/to/oak`
- Windows: `py -3 scripts/collect_oak_context.py --repo D:\path\to\oak`

If auto-detected branch diffs look too large or you want to review an older commit on a clean synced branch, pass `--base <ref>` explicitly (such as `--base upstream/main` or `--base HEAD~1`).
