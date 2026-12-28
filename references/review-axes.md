# Oak & Quercus Two-Axis Review Specification

Parent workflow: [oak-pr-review](../SKILL.md).

Run both axes against the exact diff scope identified by `scripts/collect_oak_context.py`. Keep their outputs separate so passing one axis never masks failures in the other.

## 1. Understand Before Judging

1. Read the diff and untracked files, then read connected code: callers of modified functions, callees, related tests, and referenced docs.
2. Trace real data flow: inputs, state/storage mutations, error propagation, and outputs.
3. Whenever a signature, enum, C ABI field, or behavior changes, search all callers across the workspace (and check `oak` consumers if changing `quercus-engine` SDK surfaces).
4. Identify expected runtime context (interactive UI frame, background render worker, audio real-time callback, or offline CLI) and state the assumed load when judging scale or latency.

## 2. Axis 1 — Quality, Safety & Lean

Review in strict priority order:

1. **Bug:** wrong calculation, crash/panic, missed edge case (empty input, zero dimensions, last frame, time-base rounding, floating-point `NaN`/`±Inf` bypassing clamp, integer overflow in coordinate mapping), broken caller, off-UI-thread Avalonia/UI access or missing cancellation/disposal in `oak-csharp`, or a fix applied in one caller while the shared helper stays broken.
2. **Risk:** unsafe FFI/pointer/P/Invoke lifetime bugs (FFmpeg/OCIO/OFX/C ABI; `Quercus.NET` native signatures, ownership, and callback lifetime against the pinned engine), data loss (errors swallowed, silent fallbacks returning false success, non-atomic writes), secrets or local absolute paths leaked into committed files.
3. **Scale & Concurrency:** lock contention on render/audio threads, check-then-write races, unbounded caches/buffers, full-frame clones on every draw, O(n²) scans over frames or timeline items.
4. **Missing test:** risky new logic (parser, math edge cases, FFI boundary, undo/storage write, bug fix) lacking a focused test that fails when the behavior breaks.
5. **Speed:** real hot-path slowdowns in rendering, scopes, resampling, or UI redraws (major slowdowns -> Should fix; micro-optimizations -> Nice to have).
6. **Lean:** dead code, speculative abstractions with one implementation (YAGNI), duplicate logic that should share a helper, reinvented logic when the workspace or stdlib already provides it, or one function mixing unrelated jobs (split by responsibility, never mechanically by line count).

Verification rule for Axis 1:
- Every finding needs a concrete trigger case ("this input/state produces this wrong outcome"). No concrete case, no finding.
- Re-read the actual lines to confirm callers exist and code is truly unused.
- Propose the smallest fix that solves the root cause; prefer deleting code over adding layers.

## 3. Axis 2 — Oak/Quercus Standards & Spec

Read the standards files found by `collect_oak_context.py` (`CONTRIBUTING.md`, `docs/build.md`, `docs/zh/build-csharp.md`, `docs/code-style.md`, `AGENTS.md`, `rustfmt.toml`, `.github/workflows/managed.yml`). Strictly separate **Hard Violations** (Gate 1 blockers) from **Project Preferences** (report clearly, non-blocking unless widespread or requested).

### A. Hard Violations (Gate 1 Blockers)

- **SDK Engine Boundary (`oak-csharp` & `oak`):** On `oak-csharp`, keep native engine interop inside `dotnet/Quercus.NET/` matching the pinned `quercus-engine` exports (`dotnet/Quercus.NET/generate.py` and `check-exports.py`); on legacy Rust `oak`, `crates/oak-app`, `crates/oak-cli`, and `examples/sdk_editor` must use only `quercus-engine-rs` and must not depend on or reference internal `oak_*::` engine crates (existing non-engine crates such as `oak-extensions`, `quercus-undo`, `gpui-kit`, and the approved one-way path dependency on `ai/oak-ai-tools` are allowed).
- **AI Stack Isolation (`ai/`):** Keep standalone `ai/` workspaces out of root Rust `crates/` workspaces (aside from `oak-app`'s approved `default-features = false` path dependency on `ai/oak-ai-tools` on legacy `oak`); keep headless AI tests offline, key-free, and replayable.
- **Error Integrity & Clean Commits (all repos):** Never hide missing capabilities behind silent fallbacks or false success; never include secrets, local absolute paths, temporary submodule links, or unrequested pre-existing user files in commits.
- **CLA Compliance (`CLA.md`, all repos):** Flag missing `Signed-off-by` lines on commits intended for upstream or undisclosed AI-assisted origin when noted.

### B. Project Preferences & Style Guide

- **Managed Oak (`oak-csharp`):** Follow `docs/build.md`, `docs/zh/build-csharp.md`, `CONTRIBUTING.md`, and nearby C# tests/conventions; skip the Rust-only conventions below when reviewing C# code.
- **Maintainer Rust Conventions (`oak` & `quercus-engine`):**
  - Prefer `impl From<i32> for T` and `impl From<T> for i32` for new enum-integer conversions instead of new handwritten `from_i32` / `as_i32` helpers (keep legacy APIs compatible).
  - Prefer struct literal + `..Default::default()` over `let mut x = Default::default()` followed by field-by-field mutation.
  - Access `pub` fields directly instead of adding or calling redundant C++-style `get_*` / `set_*` wrappers.
- **Code Style (`docs/code-style.md`):**
  - Prefer module-scope `use` imports over fully qualified paths (except `thiserror::Error`, name conflicts, macro paths, doc links, `cfg` resolution). Never use glob imports to hide conflicts.
  - Flag changed non-vendored Rust files above 500 lines (advisory) and above 1000 lines (request clear single-responsibility rationale or split).
  - Reuse existing workspace dependencies and helpers before adding new crates; keep style-only refactors separate from feature/behavior changes.

### C. Code Smell Baseline (Judgement Calls)

Apply Fowler code smells only when not already covered by Axis 1 Lean findings or enforced by tooling. Documented repo standards always override the baseline:

- **Mysterious Name** -> rename to reveal responsibility.
- **Feature Envy** -> move logic onto the type whose data it inspects most.
- **Data Clumps** -> bundle recurring parameter groups into a small domain struct.
- **Primitive Obsession** -> wrap raw primitives/strings representing domain concepts (e.g., timebase, IDs) in small types.
- **Repeated Switches** -> replace duplicated match cascades with one mapping or trait dispatch.
- **Shotgun Surgery / Divergent Change** -> gather co-changing logic or split modules edited for unrelated reasons.
- **Message Chains / Middle Man / Refused Bequest** -> hide deep navigation behind one method, remove pure pass-through wrappers, or favor composition.

### D. Spec / Issue Alignment

Locate the originating spec in order:
1. Issue references from `collect_oak_context.py` (fetch via `gh issue view` if available and authorized, or ask the user for details).
2. Explicit spec/issue path or text provided by the user.
3. Matching plan files in `spec_candidates` (`docs/plans/`, `docs/zh/plans/`, `docs/zh/plan/`).
4. If none found, ask where the spec is; if none exists, report `No spec available` and mark Spec as `Not checked`.

Report under Spec (missing core acceptance criteria count as Gate 1 blockers):
- Missing or partial requirements (quote the spec line).
- Unrequested behavior (scope creep).
- Requirements implemented differently from the spec.

## 4. Parallel Execution & Output Format

- **Parallel sub-agents (when supported by host):** Spawn two fresh read-only sub-agents—one for Axis 1 (Quality, Safety & Lean) and one for Axis 2 (Standards + Spec, passing `repo_kind`, standards paths, Hard/Preference rules, smell baseline, and spec text). When `repo_kind` is `oak-csharp`, explicitly pass `repo_kind` and the `SKILL.md#managed-oak-oak-csharp` rules to **both** sub-agents so neither falls back to Rust-only rules. Aggregate without cross-axis reranking.
- **Single-agent fallback:** Complete Axis 1 first, then Axis 2 in independent sections.

### Report Structure

1. `What this change does:` (2–3 concise sentences).
2. `## Axis 1: Quality, Safety & Lean`
   - Group into **Must fix** (bug, safety/FFI/data loss, scale break), **Should fix** (missing test, real slowdown, duplication, mixed-job function, dead code), and **Nice to have** (small speedups, cleaner forms). Skip empty groups.
   - Number findings sequentially across all groups (`1.`, `2.`, ...). Each finding has:
     - Title + `path:Lstart-Lend`
     - **What this is / Problem / Fix / If we skip it** (1–2 short sentences each).
   - End Axis 1 with `Verdict: Ship.` or `Verdict: fix <numbers> first.` and optional `Lean: -<N> lines possible.`
3. `## Axis 2: Oak/Quercus Standards & Spec`
   - `### Standards`: separate **Hard violation** (blocks Gate 1), **Project preference**, and **Judgement call** (baseline smell).
   - `### Spec`: list findings quoting spec lines (flagging missing core acceptance criteria as blockers), or `No spec available`.
   - End Axis 2 with one-line totals and worst issue per sub-axis (do not pick a single winner across Axis 1 and Axis 2).
4. `Not checked:` one line listing anything important that could not be verified.
