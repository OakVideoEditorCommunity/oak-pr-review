# Oak & Quercus PR Description Template

Parent workflow: [oak-pr-review](../SKILL.md).

## Community & CLA Rules

- **Strict English:** All PR titles, PR bodies, commit messages, and public comments submitted to `OakVideoEditorCommunity/oak-editor` (or legacy `OakVideoEditorCommunity/oak`) and `OakVideoEditorCommunity/quercus-engine` must be written in plain English. Only switch to Chinese if the user explicitly asks for an internal Chinese draft.
- **CLA & DCO (`CLA.md`):**
  - Contributors retain copyright and license contributions under GPLv3 (`CLA.md` Article 3).
  - Commits require a `Signed-off-by:` trailer (`git commit -s`) to confirm agreement to `CLA.md` (Articles 2.2 & 6.3). If `collect_oak_context.py` flags `commits_missing_signoff`, warn the contributor before pushing.
  - **AI-assisted disclosure (`CLA.md` Article 2.1(d)):** If the contribution incorporates third-party works or AI-assisted output, truthfully indicate the origin and licensing status in the PR or commit description.
- **Fact-Only Evidence:** Include only verified commands, test counts, and outputs actually observed. Never invent passing checks or pre-fill unverified submodule status.

## Template

Skip preambles and keep prose brief. Use terminology consistent with the repository (`GLOSSARY.md` if present, or existing crate/module names).

```markdown
## Summary

<Smallest high-signal visual (diff sketch, call tree, file tree, pseudocode, or Mermaid) plus 1-2 short sentences>

## Evidence

- **Before:** <failing test, bug reproduction, or previous output>
- **After:** <passing test output, guard results, or screenshot>
- **Not checked locally:** <platform-only or unexecuted checks, if any>

## Merge Danger

**Door:** <one-way or two-way>

<1 sentence explaining rollback cost or compatibility impact>

**Blast Radius:** <one-word or short-phrase scope, e.g. Scopes / Export / C-ABI>

<1-2 sentences on affected callers, platforms, or crates>
```

Include these optional sections when applicable:

```markdown
## Cross-Repo Dependency

- Depends on: `OakVideoEditorCommunity/quercus-engine#<num>` (must merge before this PR is marked Ready).
- Submodule / SDK state: <fill only after verifying gitlink, pinned engine ref in `managed.yml` (if `oak-csharp`), git status, and nested submodule cleanliness>

## Origin & AI Assistance (CLA 2.1(d))

- <State AI tool / third-party origin and licensing status if applicable; omit if not applicable>
```

## Choosing the Best `Summary` Visual

Pick one or two compact visuals that clarify the core change—never dump all formats at once:

- **Algorithm or logic change** -> short pseudocode or `diff` control-flow sketch:

```diff
 on(compute_scope_sample)
-  clamp(sample, 0.0, 1.0)
+  if !sample.is_finite()
+    skip sample
+  clamp(sample, 0.0, 1.0)
```

- **Runtime call path or UI hierarchy change** -> indented call tree or component tree:

```diff
 <TimelineView>
   <TrackHeader>
     <MuteButton />
+    <SoloButton />        # forwards solo toggle via quercus-engine-rs
```

- **Module split or file reorganization** -> shallow `diff` file tree:

```diff
 crates/oak-app/src/scopes/
 ├── mod.rs
 ├── math.rs
+└── math/tests.rs         # moved unit tests out of implementation file
```

- **Multi-component or cross-process interaction** -> compact Mermaid `sequenceDiagram` or `flowchart LR`.

## Guidance for `Evidence` and `Merge Danger`

### Evidence Tiers
- **S-tier (UI / visual bugs):** Before and after screenshots or rendered scope/timeline frames when GUI verification is available.
- **A-tier (engine / logic / FFI):** Exact commands run and concise observed results:
  - **Managed Oak (`oak-csharp`):** `dotnet restore dotnet/Oak.UnitTests --locked-mode`, `dotnet test dotnet/Oak.UnitTests -c Release --no-restore`, `dotnet build dotnet/Oak.Desktop -c Release -p:RestoreLockedMode=true`, `dotnet/Oak.SdkTests/test-exports.py`, tested OS/RIDs, and explicitly list skipped NativeAOT publish or native verification jobs (`verify.py` / `verify-tracks.py` / `publish.sh`).
  - **Rust `oak` / `quercus-engine`:** Formatter check (`cargo fmt --all -- --check`), boundary/generator guards (`check_sdk_consumers.py` or `gen_c_header.py --check` + `gen_c_api_docs.py --check` + `DOCS_RS` doc build), full test compilation (`--no-run`), and targeted passing test counts (explicitly list `Not checked locally` for remote/other-OS CI steps).

### Merge Danger
- **Two-way door:** Easy to revert with no persisted project-file schema break or public C ABI breakage.
- **One-way door:** Persisted project format/storage changes, published C ABI / `quercus-engine-rs` / `Quercus.NET` P/Invoke breaking signatures, NativeAOT packaging regressions, or irreversible migrations.
- **Blast Radius:** Name the concrete surface (`Scopes`, `Audio-Export`, `C-ABI`, `AI-MCP`, `Timeline-UI`) and mention cross-platform caveats (Linux/macOS/Windows) if any.
