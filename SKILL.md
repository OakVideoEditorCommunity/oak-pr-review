---
name: oak-pr-review
description: Review Oak (C# or Rust) and Quercus changes, run local pre-push CI gates, and draft English PR descriptions (English default, Chinese optional for reports). Use when reviewing Oak/Quercus diffs, verifying CI before push, or preparing a PR. Do not use for routine coding or non-Oak repos.
license: MIT
compatibility: Collector requires Python 3.10+ (stdlib only) and git; Oak SDK guard requires Python 3.11+ (`tomllib`); managed CI requires .NET 10 SDK (commands static-checked against managed.yml), Rust checks require cargo. Verified on Windows (collector and Rust); macOS, Linux, and live .NET execution static-checked only. Works with or without sub-agents.
metadata:
  version: "0.1.0"
---

# oak-pr-review

Tailored review, pre-push CI verification, and PR drafting workflow for `OakVideoEditorCommunity/oak-editor` (and legacy Rust `OakVideoEditorCommunity/oak`) and `OakVideoEditorCommunity/quercus-engine`.

## Language Policy

- Default output language is **English**.
- Switch review and CI gate reports to **Chinese** when the user asks for Chinese (or writes in Chinese and requests Chinese feedback).
- Upstream `OakVideoEditorCommunity` deliverables (PR title, PR body, commit messages, public comments) must stay **strictly English** unless the user explicitly marks the draft as internal notes.

## Choose Mode

Default mode when unspecified is **`review`**. Only load reference file(s) required by the active mode.

| Mode | Purpose | Reference | Default stop |
| --- | --- | --- | --- |
| `review` (default) | Two-axis code review | [Review Axes](references/review-axes.md) | Review report |
| `ci-check` | Local pre-push CI gate | [CI Gate](references/ci-gate.md) | CI gate table |
| `pr-draft` | Structured English PR body | [PR Template](references/pr-template.md) | PR draft |
| `full` | `review` -> `ci-check` -> `pr-draft` | Load per stage | First failed gate or all outputs |

## Step 1: Collect Repository Context (Required First)

Run the read-only collector before reading diffs or running CI commands:

- macOS / Linux: `python3 <skill-dir>/scripts/collect_oak_context.py --repo <repo-path> [--base <ref>]`
- Windows: `py -3 <skill-dir>/scripts/collect_oak_context.py --repo <repo-path> [--base <ref>]`

Pass `--json` when structured fields are needed. Handle stopping conditions immediately across all modes (including `full`):

- If the script exits non-zero (missing `git`, non-dir `--repo`, invalid commit `--base`, no merge-base), report the exact error and stop.
- If `repo_kind` is `other`, warn that this skill is tailored to Oak and Quercus and ask whether to stop.
- If `diff_mode` is `empty`: stop and ask for `--base <ref>` (for `ci-check`, never emit an empty passing table; only run baseline workspace checks if the user explicitly requests it).
- If more than 50 commits appear against the auto-detected base, confirm or narrow `--base <ref>` before proceeding.

## Managed Oak (oak-csharp)

For `Oak.sln` with `dotnet/Oak.Desktop/Oak.Desktop.csproj`, use these rules in place of Rust workspace instructions in all modes and references.

- Review C# against the checkout's `docs/build.md` / `docs/zh/build-csharp.md`, `CONTRIBUTING.md` (CLA), and nearby tests. Trace UI thread access, cancellation, and disposal. For `Quercus.NET` changes, check native signatures, ownership, callback lifetime, and `dotnet/Quercus.NET/generate.py` against the pinned engine.
- Inspect `.github/workflows/managed.yml`. Run the collector's managed commands from the repository root in order with .NET 10 (`dotnet restore dotnet/Oak.UnitTests --locked-mode`, `dotnet test dotnet/Oak.UnitTests -c Release --no-restore`, `dotnet build dotnet/Oak.Desktop -c Release -p:RestoreLockedMode=true`, and cross-platform SDK export guard tests `dotnet/Oak.SdkTests/test-exports.py`). Stop on restore failure. Keep AI headless checks for overlapping changes.
- For desktop, packaging, or interop changes, inspect `managed.yml` `desktop` (`.NET 10.0.114`, `win-x64`/`osx-arm64` NativeAOT publish + `verify.py`/`verify-tracks.py`), Linux `Oak.Editor` (`cd.yml` / `dotnet/Oak.Editor/publish.sh` + `third_party/Avalonia`), and both `quercus-engine` pins (`managed.yml` pinned ref vs `.gitmodules` gitlink used by `cd.yml`). Treat unexecuted RID-specific NativeAOT publish and native verification as `[optional-platform]` and report untested platforms explicitly; unit tests alone do not verify publishing or native loading.
- Skip root Cargo and Rust SDK consumer checks. Inspect any changed `server/` or standalone workspace separately. Preserve submodule and cross-repo checks. In PR evidence, list actual managed commands, tested platforms/RIDs, and skipped jobs.

## Step 2: Execute Mode Workflow

### `review`

1. Read [Review Axes](references/review-axes.md).
2. Run **Axis 1 (Quality, Safety & Lean)** and **Axis 2 (Oak/Quercus Standards & Spec)** against the collected diff, untracked files, and connected callers/tests.
3. If the host supports isolated sub-agents and the diff is non-trivial, spawn two parallel read-only sub-agents (one per axis) with fresh context; otherwise run both axes sequentially without merging or reranking them.
4. Output separate sections with concrete cases, verdicts, and a `Not checked:` line for anything unverified.

### `ci-check`

1. Read [CI Gate](references/ci-gate.md).
2. If `executable_hooks_touched` is non-empty on an untrusted or external PR, inspect those script/build-hook diffs and obtain user confirmation before running them.
3. Inspect `.github/workflows/managed.yml` (for `oak-csharp`) or `.github/workflows/ci.yml` (for Rust `oak` / `quercus-engine`), plus `.github/workflows/ai-headless.yml` when `ai/` changed, whenever platform, packaging, interop, codec, FFmpeg, GPU, OCIO, OFX, or `#[cfg(...)]` code changed.
4. Execute all `[required]` local checks recommended by the collector (managed `.NET 10` restore/test/desktop-build/SDK-export checks for `oak-csharp`; formatting, boundary/generator guards, full `--no-run` test compile, and targeted tests for Rust repos) plus workspace/submodule and cross-repo PR ordering checks.
5. Output a status table distinguishing `PASS`, `FAIL`, `NOT CHECKED`, and `BLOCKED`, separating `[required]` checks from `[optional-platform]` checks.

### `pr-draft`

1. Read [PR Template](references/pr-template.md).
2. Draft the English PR body (`Summary`, `Evidence`, `Merge Danger`, optional `Cross-Repo Dependency`) grounded only in verified diff facts and actual command outputs.
3. Remind contributors about `CLA.md` (`Signed-off-by` commits and truthful AI-assisted origin disclosure when applicable).

### `full`

1. Run `review`. **Gate 1:** Stop if any `Must fix` issue, hard Oak/Quercus violation, or missing core acceptance requirement from an available Spec exists (style preferences alone do not block). After fixes, re-run `review` before proceeding.
2. Run `ci-check`. **Gate 2:** Stop if any `[required]` check is `FAIL`, `BLOCKED`, or `NOT CHECKED`, or if a cross-repo blocker exists. Only `[optional-platform]` checks may pass as `NOT CHECKED` with explicit disclosure. After fixes, re-run failed checks before proceeding.
3. Run `pr-draft` using verified evidence from Steps 1 and 2.

## Safety Boundaries

- Never modify project source files, remove symlinks, or reset dirty submodules during `review`, `ci-check`, or `pr-draft`; report blockers and ask for approval.
- Never run `git push`, `gh pr create`, `gh pr ready`, or rewrite git history without explicit user approval.
- Never commit personal debug configs, local absolute paths, secrets, or temporary submodule links.
- Never claim an unexecuted check passed; never treat skipped `ai/ci/run.sh` stages (`OAK_CI_SKIP_*`) as full `PASS`.

## Next Steps After a Stage

After a single-stage mode finishes (not blocked on a gate or confirmation), offer up to 3 relevant next actions and mark the first as Recommended:

- After `review` (clean): 1. Run `ci-check` (Recommended; runs required local CI checks). 2. Run `pr-draft` (fast, read-only). 3. Re-output report in Chinese/English.

- After `review` (issues found): 1. Fix numbered findings first (Recommended; e.g. `fix 1 and 3`). 2. Run `ci-check` to surface build/test failures in parallel.

- After `ci-check` (green): 1. Run `pr-draft` with verified CI evidence (Recommended; read-only). 2. Run `review` if skipped. 3. Promote green Draft PR (`gh pr ready`, requires approval).

- After `pr-draft`: 1. Run any missing checks to strengthen `Evidence`. 2. Adjust visuals or language for internal notes.
