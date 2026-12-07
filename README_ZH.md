<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/logo-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/media/logo-light.svg">
  <img src="docs/media/logo-light.svg" alt="PatchProof — 让每一次 Agent 修改都有据可查" height="58">
</picture>

<p><strong>让每一次 Coding Agent 修改都有据可查。</strong> <em>（原名 DM-Code-Agent）</em><br>
既可作为本地 Python Coding Agent 原生运行，也可通过 <code>dm-agent-trace diagnose</code> 直接外挂到 <strong>Claude Code</strong>、<strong>Codex</strong> 或任意本地 <code>git diff</code> + <code>pytest</code> 失败现场，一键导出可分享的单文件 HTML 证据报告。</p>

<p>
  <a href="https://github.com/hwfengcs/PatchProof/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/hwfengcs/PatchProof/ci.yml?branch=main&amp;style=flat-square&amp;label=build&amp;labelColor=18251f" alt="CI 状态"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.10%2B-81ecb0?style=flat-square&amp;labelColor=18251f" alt="Python 3.10 及以上"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-81ecb0?style=flat-square&amp;labelColor=18251f" alt="MIT 许可证"></a>
</p>

<p><a href="README.md">English</a> · <strong>简体中文</strong></p>

<p>
  <a href="https://hwfengcs.github.io/PatchProof/demo-report.html"><strong>在线 HTML 报告</strong></a> &nbsp; / &nbsp;
  <a href="https://hwfengcs.github.io/PatchProof/"><strong>交互展厅</strong></a> &nbsp; / &nbsp;
  <a href="#30-秒零门槛体验无需-api-key无需换-agent"><strong>30 秒体验</strong></a> &nbsp; / &nbsp;
  <a href="docs/demo-report.html"><strong>仓库静态示例</strong></a> &nbsp; / &nbsp;
  <a href="docs/README.md"><strong>完整文档</strong></a>
</p>

</div>

---

## 不用 Clone 代码，先看这份 HTML 诊断报告

多数 Coding Agent 跑完只留下一屏 400 行的终端滚屏：改了哪几行、第一个报错堆栈在哪、宣布“已完成”前到底跑没跑测试，都要人工往上翻。

PatchProof 把一次运行浓缩成**一个离线单文件 HTML 报告**（无需服务端、零网络请求、内置严格 `Content-Security-Policy: default-src 'none'`）：首屏呈现健康度诊断卡片、主/终失败阶段、高亮的首个失败 Traceback、红绿 Unified Diff，以及 `All / Failures / Edits / Checks` 交互式步骤筛选。

<a href="https://hwfengcs.github.io/PatchProof/demo-report.html">
  <img src="docs/media/report-hero.png" alt="PatchProof 单文件 HTML 诊断报告首屏图：包含诊断总览卡片、高亮 AssertionError 堆栈、验证证据与 Unified Diff" width="100%">
</a>

> **[直接打开在线交互式 HTML 报告](https://hwfengcs.github.io/PatchProof/demo-report.html)** · **[对比“已验证”与“跳过测试”两次运行](https://hwfengcs.github.io/PatchProof/)** · **[仓库内静态示例 (`docs/demo-report.html`)](docs/demo-report.html)**
>
> *由 `dm-agent-demo` 生成：脚本化决策 + 真实文件修改 + 真实本地 `unittest` 执行，无需模型 Key。它展示的是过程可检查性，不代表模型评测分数。*

<details>
<summary><strong>展开查看完整报告长图</strong></summary>

<img src="docs/media/report-overview.png" alt="PatchProof 单文件 HTML 诊断报告完整长图" width="100%">

</details>

---

## 30 秒零门槛体验（无需 API Key，无需换 Agent）

仅需安装核心包（Python 3.10+，不需要 Node.js 或启动 Web 服务端）：

```bash
pip install "https://github.com/hwfengcs/PatchProof/releases/download/v2.2.0/dm_code_agent-2.2.0-py3-none-any.whl"
```

### 方式一 · 一条命令跑通 No-Key Demo

在本地跑通两次真实修复（一次先挂后过、一次跳过测试触发验证缺口），直接生成双击即可打开的 `demo-run/report.html`：

```bash
dm-agent-demo --output demo-run
# 可加 --open 参数，生成后直接用默认浏览器打开 demo-run/report.html
```

### 方式二 · 外挂模式：直接诊断 Claude Code / Codex / 本地 `git diff` + `pytest`

无需放弃你正在用的主力 Agent，在任意项目目录原地取证并生成同款单文件 HTML 报告：

```bash
# 1. 采集当前仓库 git diff + 运行 pytest -> 生成独立 HTML 诊断报告
dm-agent-trace diagnose --run-pytest --output diagnosis.html --include-content

# 2. 直接读取已有 pytest 失败日志（不重新跑测试）
dm-agent-trace diagnose --pytest-log pytest-fail.txt --output diagnosis.html --include-content

# 3. 导入 Claude Code / Codex / 通用外部 Agent JSONL 日志
dm-agent-trace diagnose --claude-log session.jsonl --output diagnosis.html --include-content
dm-agent-trace diagnose --codex-log rollout.jsonl --output diagnosis.html --include-content
```

> **默认隐私边界：** `dm-agent-trace diagnose --output report.html` 默认只导出**结构摘要（`summary-only`）**（健康评分、失败阶段、步骤类型、退出码，不含代码、路径或日志正文）；只有显式传入 `--include-content` 才会嵌入经正则脱敏的 Diff 与堆栈，分享前请本地审阅。外部 Claude Code / Codex 日志中的未知事件或缺失字段会自动平滑降级为 `unknown`，绝不崩溃或伪造通过。

<img src="docs/media/terminal-demo.png" alt="dm-agent-demo 与 dm-agent-trace diagnose 终端运行实测对比" width="100%">

---

## 与传统黑盒 Coding Agent 的核心差异

| 排障与协作痛点 | 传统黑盒 Coding Agent | PatchProof |
| --- | --- | --- |
| **改完代码到底跑没跑测试？** | 埋在几百行终端输出里，极易漏掉“假完成” | 显式标出 **Verification Gap（验证缺口）** 与每次校验退出码 |
| **第一步在哪挂的、最后为什么停？** | 混杂的原始 stdout/stderr | 确定性 **Primary → Final 失败阶段** + 首屏高亮首个失败 Traceback |
| **正在用 Claude Code / Codex 怎么办？** | 强迫整体切换 Agent | **`dm-agent-trace diagnose`** 轻量外挂，直接解析本地 `git diff`、`pytest` 或外部 JSONL 日志 |
| **怎么把失败现场发给同事或附到 PR？** | 截一串终端图或直接发日志（易泄露密钥与本机路径） | 单文件离线 HTML：**默认 `summary-only`**、按需脱敏、严格 CSP `default-src 'none'` |
| **上下文折叠后原始记录去哪了？** | 直接覆盖或丢弃 | **Append-Only 只追加 JSONL 树**（`id` / `parent_id`），折叠只追加派生记录、原文永不删除 |

---

## 架构与数据流

诊断与报告引擎全部沉淀在解耦的 `dm_agent.tracing` 层（零 `core` / `cli` 反向依赖，由 CI 中 Ruff `TID251` 强制守卫）：

```mermaid
flowchart LR
    subgraph Sources["1. 运行证据来源"]
        Native["原生 dm-agent<br/>ReAct 循环 + 本地工具"]
        Local["外挂模式：本地仓库<br/>git diff + pytest / 命令"]
        External["外挂模式：外部日志<br/>Claude Code / Codex / JSONL"]
    end

    subgraph Trace["2. 只追加会话日志"]
        JSONL["归一化 JSONL 树<br/>id / parent_id · 脱敏记录"]
    end

    subgraph Engine["3. 确定性诊断引擎（无 LLM 调用）"]
        Analyze["analyze_events()<br/>健康评分 · 失败阶段<br/>验证缺口 · 卫生/幻觉信号"]
    end

    subgraph Output["4. 检查与分享"]
        HTML["单文件离线 HTML 报告<br/>零网络 · CSP sha256<br/>默认 summary-only"]
        CLI["终端诊断 CLI<br/>view / analyze / diff / fork"]
    end

    Native --> JSONL
    Local -->|"dm-agent-trace diagnose"| JSONL
    External -->|"防御性解析 -> unknown"| JSONL
    JSONL --> Analyze
    Analyze --> HTML
    Analyze --> CLI
```

- **可读小内核**：`ReactAgent` 协调同层协作者（`context_window`、`response_parser`、`tool_invoker`、`completion`、`replan`、`persistence`）；可选能力通过生命周期钩子扩展（`dm_agent/extensions/`）。
- **单向分层**：`clients → tools → tracing → core → extensions → cli`（同级 `server`）。详见 [架构文档](docs/architecture.md)。

---

## 作为原生 Coding Agent 使用

需要由 PatchProof 直接在仓库中执行任务时，配置 `DEEPSEEK_API_KEY`、`OPENAI_API_KEY`、`CLAUDE_API_KEY` 或 `GEMINI_API_KEY`：

```bash
dm-agent "分析当前项目结构，列出最适合优先补测试的模块" \
  --provider deepseek \
  --trace sessions/review.jsonl \
  --show-steps

dm-agent-trace analyze sessions/review.jsonl
dm-agent-trace export sessions/review.jsonl --output review.html --include-content
```

- **[快速开始](docs/getting-started.md)** · **[Xinference / 本地模型配方](docs/local-models.md)** · **[会话隐私、外挂诊断与 HTML 导出](docs/tracing.md)** · **[可选 Web 控制台 (`[web]`)](docs/web.md)**

---

## 真实失败案例与工程复盘

所有文章均附带原始证据与离线复现：

- **真实维护案例**：**[12 项针对性检查通过了，更大范围的测试仍然失败](docs/case-studies/failure-classification/README_ZH.md)**（[在线 HTML 报告](https://hwfengcs.github.io/PatchProof/cases/failure-classification.html)）——保留真实模型修复失败的完整补丁、失败套件输出、token 用量与零 Key 离线复现。
- **[为什么源码里的 error 会触发重规划](docs/articles/02-error-is-not-failure.zh.md)**——`from errors import NotFound` 曾被误判为工具失败；按来源区分状态与源码正文后，30 份历史 trace 消除 38 次误报。
- **[更多步数为什么未必更成功](docs/articles/01-more-steps.zh.md)**——通过数从 22 增至 24 的同时出现 4 题回归，估算 token 增加 30.6%。
- **[先找到内容，再修改代码](docs/articles/03-content-anchored-edits.zh.md)**——内容锚定编辑消除过期行号误伤，并顺带定位另一处边界缺陷。

---

## 在线预览与 GitHub Pages 部署

- 仓库静态示例：[`docs/demo-report.html`](docs/demo-report.html)（由公开 fixture 生成，零本机路径残留；可用 `python scripts/generate_demo_report.py` 重新生成）。
- GitHub Pages 自动化：[`.github/workflows/pages.yml`](.github/workflows/pages.yml) 在每次推送到 `main` 时通过 `scripts/build_demo_site.py` 自动构建并发布交互展厅（`index.html`）与单文件诊断报告（`demo-report.html`）。在 Fork 仓库中开启 **Settings → Pages → Source: GitHub Actions** 即可获得同等在线预览。
- 复现高清 README 截图（1440px @ 2x，自动调用本机 Chrome/Edge，无额外依赖）：
  ```bash
  python scripts/capture_readme_assets.py
  ```

---

## 从源码开发与验证

全部测试与确定性评估均可离线、无 API Key 运行：

```bash
git clone https://github.com/hwfengcs/PatchProof.git
cd PatchProof
uv sync --frozen --extra dev
uv run --frozen dm-agent-demo --output demo-run
uv run --frozen python -m pytest
uv run --frozen python -m dm_agent.evals.cli --variant full --task direct_finish
```

| 快速入口 | 深入阅读 |
| --- | --- |
| [上手指南](docs/getting-started.md) · [English homepage](README.md) | [架构设计](docs/architecture.md) |
| [会话、外挂诊断与 HTML 导出](docs/tracing.md) | [扩展 API](docs/extensions.md) |
| [CLI 参考](docs/cli.md) · [Web 控制台](docs/web.md) | [Benchmark（30 道隐藏测试任务）](docs/benchmarks.md) |
| [本地模型 / Xinference](docs/local-models.md) | [完整文档目录](docs/README.md) |

<div align="center">

[参与贡献](CONTRIBUTING.md) · [安全问题](SECURITY.md) · [MIT 许可证](LICENSE)

</div>
