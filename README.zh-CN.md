<p align="center">
  <a href="./README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  <img src="./assets/readme/hero-zh.svg" width="100%" alt="oak-pr-review：专为 Oak 视频编辑器与 Quercus 引擎打造的 PR 代码审查、本地 CI 门禁与纯英文 PR 起草 Agent Skill，展示真实只读采集输出。">
</p>

<p align="center">
  <a href="https://github.com/OakVideoEditorCommunity/oak-editor"><img src="https://img.shields.io/badge/适用仓库-Oak%20%26%20Quercus-2ea44f" alt="适用 Oak 与 Quercus"></a>
  <a href="./SKILL.md"><img src="https://img.shields.io/badge/版本-0.1.0-1f6feb" alt="版本 0.1.0"></a>
  <a href="./scripts/collect_oak_context.py"><img src="https://img.shields.io/badge/Python-3.10%2B%20%2F%203.11%2B-3776ab" alt="Python 3.10+ / 3.11+"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/协议-MIT-d29922" alt="MIT 开源协议"></a>
</p>

专为 **[OakVideoEditorCommunity/oak-editor](https://github.com/OakVideoEditorCommunity/oak-editor)**（及旧版 Rust **[OakVideoEditorCommunity/oak](https://github.com/OakVideoEditorCommunity/oak)**）与 **[OakVideoEditorCommunity/quercus-engine](https://github.com/OakVideoEditorCommunity/quercus-engine)** 社团及社区贡献者定制的 Agent Skill。它将**跨平台只读上下文采样脚本、双轴防掩盖代码审查、Push/PR 前本地 CI 门禁、以及上游合规纯英文 PR 正文生成**整合进一条带硬门禁的工作流——让你在推送代码前就把 Bug、架构越界、跨平台 CI 踩红和 `CLA.md` 漏签全部拦截在本地。

C# 版 Oak（`oak-csharp`）使用 .NET 10 锁定依赖还原、Release 单元测试、`Oak.Desktop` 锁定构建和跨平台 SDK 导出守卫测试。详见[审查说明](SKILL.md#managed-oak-oak-csharp)。

---

## 推送前先看真实效果

无需人工记忆“改了哪个目录该跑哪些检查”。每次执行前，只读脚本 `scripts/collect_oak_context.py` 会在几秒内自动识别仓库、最近基线、风险域、跨仓子模块变更与 CLA 签署状态：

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

## 工作流与双门禁机制

<p align="center">
  <img src="./assets/readme/workflow-zh.svg" width="100%" alt="oak-pr-review 全流程双门禁架构图：只读上下文采样、双轴独立审查与 Gate 1、本地 CI 门禁与 Gate 2、纯英文 PR 正文生成。">
</p>

你可以用 `full` 模式一键跑完“审查 → 本地 CI → 写 PR”完整闭环，也可以随时单跑其中任意一个阶段（`review` / `ci-check` / `pr-draft`）。

---

## 四大核心功能详解

### 1. 跨平台只读上下文采集（`scripts/collect_oak_context.py`）
- **双仓与最近基线自动识别**：自动区分 `oak`、`oak-csharp`、`quercus-engine` 与非 Oak 仓库；在 fork 仓库下优先选距 `HEAD` 最近的可信上游基线（如 `upstream/main`），避免选到过时的 `origin/main`；当分支已有提交且工作区还有未提交/未跟踪文件时，**以 merge-base 对比工作树一并纳入**，绝不静默丢弃分支提交。
- **点文件、中文路径与重命名零失真**：统一使用 `git --no-optional-locks -c core.quotepath=false` 与 `-z` NUL 分隔解析，彻底避免 `.github/workflows/` 前导点丢失、中文路径八进制转义乱码或跨目录重命名丢失原风险域。
- **Oak / Quercus 专属信号探测**：精准命中 SDK 消费层、独立 `ai/` workspace、`quercus-engine` 真实 C ABI 源目录（`crates/quercus-engine-rs/src/`，不对 `tests/` 误报）、代码 diff 中新增的 `#[cfg(...)]`、被改动的脚本/构建钩子、已提交的 `quercus-engine` gitlink 变更（mode `160000`）、软链/Windows Junction、非 `vendor/` 超长 Rust 文件（>500 / >1000 行），以及缺少 `Signed-off-by` 的提交。

### 2. 双轴防掩盖代码审查（`review`，默认模式）
将工程质量与项目规范/需求对齐彻底拆成两根独立主轴，互不重排、互不掩盖：
- **Axis 1 — 质量、安全与精简**：强制追踪被改函数的调用方、被调函数与相关测试（不只盯着 diff），按 `Bug`（含浮点 `NaN`/`±Inf`、坐标溢出、破坏调用方）→ `Risk`（FFI 生命周期、静默降级、密钥或本机路径泄露）→ `Scale`（渲染/音频线程锁竞争、全帧克隆、O(n²)）→ `Missing test` → `Speed` → `Lean`（死代码、YAGNI、重复逻辑）逐级排查。每条发现必须给**具体复现场景与最小修复方案**，按 **Must fix / Should fix / Nice to have** 连续编号输出。
- **Axis 2 — Oak / Quercus 规范与 Spec 对齐**：
  - **硬性违规（触发 Gate 1 拦截）**：`oak` 引擎访问 SDK 边界（仅经 `quercus-engine-rs`）、`ai/` 独立 workspace 隔离、禁止静默吞错与混入无关旧文件、`CLA.md` 合规，以及已提供 Issue/Spec 的核心验收条件缺失。
  - **项目约定偏好与代码异味**：维护者 Rust 编码约定（`impl From<i32>`、`..Default::default()`、直接读写 `pub` 字段）、`docs/code-style.md`（模块级 `use`、文件体量、样式提交与功能提交分离），以及去重后的 Fowler 代码异味启发式建议。
- **跨宿主自适应**：宿主支持隔离并行子代理时并行跑两轴；不支持时自动平滑降级为单代理独立分节串行，社团成员使用任意主流 AI 编码工具都能跑通。

### 3. Oak & Quercus 本地 CI 门禁（`ci-check`）
- **`oak-csharp` 必检链路**：.NET 10 锁定还原（`dotnet restore dotnet/Oak.UnitTests --locked-mode`）、Release 单元测试（`dotnet test dotnet/Oak.UnitTests -c Release --no-restore`）、锁定桌面端构建（`dotnet build dotnet/Oak.Desktop -c Release -p:RestoreLockedMode=true`）、跨平台 SDK 导出守卫测试（`dotnet/Oak.SdkTests/test-exports.py`）、`[optional-platform]` 分 RID NativeAOT 发布与原生验证，以及重叠的 `ai/` 检查。
- **`oak`（旧版 Rust）必检链路**：根仓与 3 个独立 `ai/` workspace 的 `cargo fmt --all -- --check`、`tooling/check_sdk_consumers.py`、`cargo check --workspace --locked`、全量 `cargo test --workspace --locked --no-run`、目标 crate 运行测试，以及改动 `ai/` 时的完整 `ai/ci/run.sh` 链路（提醒补齐 `npm ci`、`cargo fetch --locked`、`build-mcp.sh`，且禁止在设置了 `OAK_CI_SKIP_*` 跳过变量时宣称完整 `PASS`）。
- **`quercus-engine` 必检链路**：`cargo fmt --all -- --check`、C ABI 双生成器校验（`gen_c_header.py --check` / `gen_c_api_docs.py --check`）、`DOCS_RS` 文档构建（同时给出 POSIX 与 Windows PowerShell 5.1 语法）、Linux/Unix 可选 C11/C++17 头文件语法检查、全量 `cargo test --workspace --no-run` 与单线程 `-- --test-threads=1` 目标单测。
- **跨平台与跨仓防翻车**：触及打包/原生互操作/编解码器/FFmpeg/OCIO/OFX/GPU/`#[cfg]` 时强制对照 `.github/workflows/managed.yml` 或 `.github/workflows/ci.yml` 核查 Linux / macOS / Windows 差异；检测到 `oak-editor` / `oak` 依赖未合入的 `quercus-engine` 提交或锁定 ref 时**直接阻断开启 Ready PR**；核查工作区洁净度与临时软链（只报告阻断，绝不越权自动删除）；审查外部 PR 时先审阅被改动的构建/脚本钩子再执行。
- **零幻觉判定表**：输出 `PASS / FAIL / NOT CHECKED / BLOCKED` 表格。所有 `[required]` 项必须全部 `PASS`（哪怕是 `NOT CHECKED` 也会阻断 Gate 2），只有明确标注 `[optional-platform]` 的跨平台项（例如 Windows 上缺 Linux `cc`/`c++`）才允许明标 `NOT CHECKED` 放行。

### 4. 上游纯英文 PR 起草（`pr-draft`）与双门禁全流程（`full`）
- **高信息密度纯英文 PR 模板**：严格遵循 `OakVideoEditorCommunity` 纯英文社区规范，输出最小视觉化 `Summary`（diff 骨架 / 调用树 / 文件树 / 伪代码 / Mermaid）、仅写实测输出的 `Evidence`、`Merge Danger`（单/双向门 + 影响面），按需附带 `Cross-Repo Dependency` 依赖顺序，并显式核对 `CLA.md`（`git commit -s` 签署与第 2.1(四) 条 AI 辅助生成来源披露）。
- **默认英文、报告可选中文**：Review 与 CI 报告默认英文，随时可要求输出简体中文；向上游提交的 PR 标题、正文与 Commit 保持纯英文。
- **两道硬门禁（`full` 模式）**：审查发现 `Must fix` / 硬规范违规 / 核心 Spec 缺失即停在 **Gate 1**；本地任一 `[required]` CI 门禁未通过即停在 **Gate 2**，绝不带病生成 PR，也绝不未经授权执行 `git push`、`gh pr create` 或 `gh pr ready`。

---

## 安装方式

### 1. 让你的 AI Agent 直接安装（推荐）

复制下面这句话发给你的 AI 编码 Agent 即可：

```text
请帮我安装这个 Skill：https://github.com/OakVideoEditorCommunity/oak-pr-review
```

### 2. 通过 Skills CLI 安装

如果你使用 Skills CLI（Node.js 仅用于此可选安装命令，非本 Skill 运行依赖）：

```bash
npx skills add OakVideoEditorCommunity/oak-pr-review
```

### 3. 手动本地复制

克隆本仓库后，将包含 `SKILL.md`、`references/`、`scripts/`、`tests/` 的整个目录复制到你的 Agent 宿主 skills 目录即可。

## 配置与密钥

**无需任何额外配置或 API Key。** 全流程直接复用本机既有的 `git`、Python、`.NET 10 SDK`（C# 版 Oak）与 Rust `cargo` 工具链；如需拉取远端 GitHub Issue 作为 Spec，自动复用已登录的 `gh` CLI。

---

## 常用触发口令

| 使用场景 | 直接复制即可触发 |
| --- | --- |
| 默认双轴审查（中文报告） | `"帮我 review 一下当前改动，输出中文报告"` |
| 提 PR 前完整全流程 | `"帮我用 oak-pr-review 走一遍提 PR 全流程，审查与 CI 报告用中文"` |
| 只跑本地 Push/PR 前 CI 门禁 | `"帮我跑一遍 Oak 的 pre-push CI 门禁检查"` |
| 只生成上游纯英文 PR 正文 | `"帮我按 Oak 规范起草当前分支的英文 PR 描述"` |
| 手动指定对比基线 | `"对照 upstream/main review 一下 quercus-engine 的改动"` |

---

## 依赖与兼容矩阵

- **必选运行时**：采样脚本需 Python 3.10+（仅标准库）与 `git`；执行 `oak/tooling/check_sdk_consumers.py` 需 **Python 3.11+**（使用标准库 `tomllib`）。
- **可选运行时**：`.NET 10 SDK`（C# 版 `oak-csharp` 本地 CI）、Rust `cargo` 工具链（Rust 本地 CI）、`bash` + Node 24 + `ffmpeg`（跑 `ai/ci/run.sh`）、`cc`/`c++`（Linux/Unix C11/C++17 头文件检查）、`gh` CLI（拉取远端 Issue）。
- **宿主能力**：完全宿主中立，支持或不支持并行子代理的宿主均可正常使用。

| 维度 | 状态 |
| --- | --- |
| Windows | 已验证（14 项回归单测 + `oak-editor`、`oak` 与 `quercus-engine` 真实只读采样通过；`.NET` 托管命令对照 `managed.yml` 静态校验） |
| macOS / Linux | 仅静态检查（未在实机验证） |
| 无并行子代理宿主 | 支持（自动降级为单代理分轴串行） |
| 无浏览器 / GUI 环境 | 支持 |
| 纯离线环境 | 支持（仅拉取远端 GitHub Issue 需联网与 `gh`） |

## 数据、隐私与安全边界

- `scripts/collect_oak_context.py` 使用 `git --no-optional-locks`（`GIT_OPTIONAL_LOCKS=0`）与 `-c core.quotepath=false`，不修改仓库代码或 Git 历史。
- 运行 `ci-check` 中的本地编译/测试会产生常规 `.NET`（`bin/`、`obj/`，发布时含 `dotnet/artifacts/`）或 Cargo（`target/`）构建产物及 `ai/ci/run.sh` 仓外日志（`${HOME}/.local/share/oak-ai/runs/`）；审查外部/陌生 PR 时，若改动了脚本或构建钩子，会先提示审阅并获确认再执行。
- 脚本不向任何第三方发送遥测或代码；所有 diff 与输出仅留在当前会话上下文中。
- 未经用户明确授权，绝不执行 `git push`、`gh pr create`、`gh pr ready` 或删除/重置文件操作。

## 适用边界与相邻工具

- **适用范围**：仅面向 `OakVideoEditorCommunity/oak-editor`（含旧版 Rust `OakVideoEditorCommunity/oak`）与 `OakVideoEditorCommunity/quercus-engine` 的代码审查、本地 CI 门禁与纯英文 PR 起草。
- **不适用范围**：日常写业务代码、排错调试、整仓架构审计或非 Oak 项目（其他项目请使用通用 Review / Audit Skill）。

## 运行测试与排查

```bash
# 运行 14 项回归单测（macOS / Linux）
python3 -m unittest discover -s tests -v

# 运行 14 项回归单测（Windows）
py -3 -m unittest discover -s tests -v

# 直接对本地 oak / quercus-engine 仓库做只读采样测试
py -3 scripts/collect_oak_context.py --repo <仓库路径> [--base upstream/main]
```

如果当前分支与上游主分支同步（报告 `empty`）而你想审查最近一次提交，显式传入 `--base HEAD~1` 即可。

## 开源协议

基于 [MIT License](LICENSE) 开源。
