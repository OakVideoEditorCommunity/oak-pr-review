# Oak & Quercus Pre-Push CI Gate Checklist

Parent workflow: [oak-pr-review](../SKILL.md).

Run these checks locally before `git push` or opening/promoting a PR so formatting, boundary, platform-matrix, and cross-repo issues are caught before hitting CI.

## 0. Pre-Execution Safety Check

Before running repository scripts, Cargo build scripts, or npm hooks:
1. Check `executable_hooks_touched` from `collect_oak_context.py` (`tooling/`, `ai/ci/`, `ai/agent/scripts/`, `.github/workflows/`, `build.rs`, `package.json`).
2. When reviewing an external or untrusted PR that modifies executable scripts or build hooks, inspect those diffs and obtain explicit user approval before executing them.
3. Note local side effects: Cargo commands write to `target/`; `bash ai/ci/run.sh` writes logs outside the repo to `${OAK_CI_LOG_DIR:-${HOME}/.local/share/oak-ai/runs/}` by default.

## 1. Platform Matrix Inspection

Whenever the change touches codecs, FFmpeg, OCIO, OFX, GPU/wgpu/Vulkan/Metal/D3D12, audio devices, windowing, `.github/workflows/`, or `#[cfg(...)]`:

1. Read the repository's `.github/workflows/ci.yml` before concluding tests are portable.
2. Verify platform differences across the three CI targets:
   - **Linux (`ubuntu-24.04`):** `oak` sets `CC=clang`/`CXX=clang++`, static FFmpeg, `xvfb-run` + Mesa lavapipe; `quercus-engine` uses BtbN Linux FFmpeg, `xvfb-run`, single-threaded workspace tests, plus C11/C++17 header syntax and `DOCS_RS=1 cargo doc` checks.
   - **macOS (`macos-26`, `arm64`):** Metal GPU, source-built FFmpeg, `aarch64` / macOS framework / `c_char` signedness considerations.
   - **Windows (`MSVC`):** BtbN shared FFmpeg DLLs, bundled static OCIO, `--test-threads=1`; `oak` sets `OAK_DISABLE_AUDIO_DEVICE_ENUMERATION=1`; `quercus-engine` additionally runs `cargo build --workspace`.
3. Confirm that tests exercising optional codecs or hardware encoders/decoders (e.g., AV1, CUDA, QSV, VideoToolbox) probe capability at runtime and guard gracefully instead of assuming every CI runner has local hardware or libraries.

## 2. Formatting, Boundary Guards & Generator Drift

Run every `[required]` check reported by `scripts/collect_oak_context.py` (never pass `ci-check` on an empty check list unless the user explicitly requested a baseline check):

### In `oak`
- Root workspace formatting (when root Rust, `Cargo.lock`, `ai/oak-ai-tools/`, or `quercus-engine` gitlink changed): `cargo fmt --all -- --check`
- Standalone AI workspaces (whenever files under that directory changed):
  - `cargo fmt --all --manifest-path ai/oak-ai-tools/Cargo.toml -- --check`
  - `cargo fmt --all --manifest-path ai/oak-ai-mcp/Cargo.toml -- --check`
  - `cargo fmt --all --manifest-path ai/ci/Cargo.toml -- --check`
- SDK consumer guard (zero tolerance; requires **Python 3.11+** for `tomllib`):
  - macOS / Linux: `python3 tooling/check_sdk_consumers.py`
  - Windows: `py -3 tooling/check_sdk_consumers.py` (or `python`)
- AI headless suite (whenever `ai/` or `.github/workflows/ai-headless.yml` changed):
  - Full CI parity requires Node 24, `ffmpeg`, `npm ci` in `ai/agent`, `cargo fetch --locked` across all 3 `ai/` manifests, `bash ai/agent/scripts/build-mcp.sh`, then `bash ai/ci/run.sh`.
  - **No false green:** If `OAK_CI_SKIP_PY=1` or `OAK_CI_SKIP_AGENT=1` is set, `run.sh` still prints `RESULT: OK` while skipping suites—record skipped stages explicitly and never report full `PASS`.

### In `quercus-engine`
- Workspace formatting: `cargo fmt --all -- --check` (honoring `rustfmt.toml`).
- C ABI header & docs drift (mandatory whenever `crates/quercus-engine/src/`, `crates/quercus-engine/include/`, `crates/quercus-engine-rs/src/`, `docs/c-api/`, `examples/c/`, or `tooling/gen_c_*.py` change):
  - macOS / Linux: `python3 tooling/gen_c_header.py --check` and `python3 tooling/gen_c_api_docs.py --check`
  - Windows: `py -3 tooling/gen_c_header.py --check` and `py -3 tooling/gen_c_api_docs.py --check`
  - `docs.rs` builds (`[required]`):
    - POSIX: `DOCS_RS=1 cargo doc -p quercus-engine-rs --no-default-features --no-deps` and `DOCS_RS=1 cargo doc -p quercus-engine --no-default-features --features docs-only --no-deps`
    - Windows PowerShell 5.1: `$env:DOCS_RS='1'; cargo doc -p quercus-engine-rs --no-default-features --no-deps; cargo doc -p quercus-engine --no-default-features --features docs-only --no-deps; Remove-Item Env:DOCS_RS`
- C11 / C++17 syntax checks (`[optional-platform]`—run on Linux/Unix with `cc`/`c++`; mark `NOT CHECKED` on Windows without them):
  - `cc -std=c11 -Wall -Wextra -Werror -I crates/quercus-engine/include -fsyntax-only examples/c/hello.c`
  - `c++ -std=c++17 -Wall -Wextra -Werror -I crates/quercus-engine/include -fsyntax-only -x c++ examples/c/hello.c`

## 3. Full Test-Target Compilation & Targeted Runs

Never rely solely on filtered test runs (`cargo test some_filter`): broken symbols in untouched test modules will still break CI. Also distinguish **local minimum gate** (`--no-run` + targeted tests) from **full CI coverage** (all-platform workspace runtime tests and `quercus-engine` Windows `cargo build --workspace`).

### Windows Local Environment Hints (Relative Paths Only)
- If `<repo>/.cache/libclang` exists, set `LIBCLANG_PATH` to that directory.
- If `<repo>/.cache/ffmpeg` exists, set `FFMPEG_DIR` to `<repo>/.cache/ffmpeg`, `PKG_CONFIG_PATH` to `<repo>/.cache/ffmpeg/lib/pkgconfig`, and prepend `<repo>/.cache/ffmpeg/bin` to `PATH`.
- In `oak` on Windows, set `OAK_DISABLE_AUDIO_DEVICE_ENUMERATION=1` when running workspace tests.

### Required Build & Test Sequence
1. **In `oak` (when root Rust/deps changed):**
   - `cargo check --workspace --locked`
   - `cargo test --workspace --locked --no-run`
   - Run targeted tests for all affected crates (on Windows, use `-- --test-threads=1`).
2. **In `quercus-engine` (when Rust/deps changed):**
   - `cargo test --workspace --no-run`
   - Run targeted tests for affected crates with `-- --test-threads=1` (matching CI).

## 4. Workspace Cleanliness, Cross-Repo Order & PR State

1. Inspect `git status` and `git diff --stat`: report any untracked scratch files, personal debug configs, build artifacts, or unintended edits. Do not auto-delete or reset files without user approval.
2. **Submodule & Cross-Repo Ordering (`quercus-engine` -> `oak`):**
   - Report and **BLOCK** if a temporary local `quercus-engine` symlink/junction, dirty nested submodule, or non-git directory copy exists; ask the user before removing or resetting anything.
   - If `gitlink_changes` or `submodule_warnings` show an `oak` PR depends on an unmerged `quercus-engine` PR, **BLOCK** opening a Ready PR against upstream `OakVideoEditorCommunity/oak` (or `oak-editor`); only allow a Draft PR if the user explicitly requests joint review and acknowledges expected CI failure.
3. **Draft PR Readiness:**
   - If an existing PR is still in Draft while local self-checks and multi-platform CI are green, remind the user to convert it to Ready (`gh pr ready`, only after user approval).

## 5. Gate Verdict & Report Format

**Strict Gate Rule:**
- Every `[required]` check must be **`PASS`**. Any `[required]` check in `FAIL`, `BLOCKED`, or `NOT CHECKED` forces **`Gate Verdict: BLOCKED`**.
- `[optional-platform]` checks may be `NOT CHECKED` without blocking local push, provided they are explicitly disclosed.

```markdown
| Tier | Check | Command / Scope | Status | Notes |
| --- | --- | --- | --- | --- |
| required | Format | `cargo fmt --all -- --check` | PASS / FAIL / NOT CHECKED | ... |
| required | Boundary / Generators | `...` | PASS / FAIL / NOT CHECKED | ... |
| required | Test compile (`--no-run`) | `...` | PASS / FAIL / NOT CHECKED | ... |
| required | Runtime tests | `...` | PASS / FAIL / NOT CHECKED | ... |
| optional-platform | C11/C++17 header syntax | `cc` / `c++` | PASS / NOT CHECKED | ... |
| required | Cross-repo & workspace | `git status` / gitlink | PASS / BLOCKED | ... |
```

End with `Gate Verdict: READY TO PUSH / PR` or `Gate Verdict: BLOCKED (<blocking items>)`, plus exact commands run and whether full remote multi-platform CI still remains `NOT CHECKED`.
