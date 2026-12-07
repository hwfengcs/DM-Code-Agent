# v2.2.0 — External Run Diagnosis & Standalone HTML Reports

This release turns DM-Code-Agent's deterministic trace diagnostics and single-file offline HTML
report engine into a lightweight tool you can use either with DM-Code-Agent itself or alongside
**Claude Code**, **Codex**, and any local `git diff` + `pytest` workflow.

## Highlights

- **Plugin mode (`dm-agent-trace diagnose`)**: Diagnose local repository changes (`git diff`),
  `pytest` / command failure logs (`--pytest-log`, `--run-pytest`, `--command`), or external
  Claude Code / Codex / generic JSONL logs (`--claude-log`, `--codex-log`, `--log`) without
  switching coding agents.
  - Defensive parsing degrades unknown event types, tool names, and malformed lines to `unknown`
    without crashing or fabricating pass states.
  - Preserves the repository's conservative `summary-only` default privacy boundary; pass
    `--include-content` to embed pattern-redacted diffs, tracebacks, and tool receipts.
- **Upgraded standalone HTML diagnostic reports**:
  - Adds a **Diagnostic Summary** card surfacing health score/grade, primary-to-final failure
    stage, recovery state, verification status, and hygiene signals (`blind-edits`, `guards`,
    `truncations`).
  - Highlights the **First Failure Evidence** traceback above the fold, renders full unified
    diffs, and adds interactive `All / Failures / Edits / Checks` step filters.
  - Remains a single offline HTML file with zero network requests and strict
    `Content-Security-Policy: default-src 'none'` + SHA-256 hash on the single inline script.
- **One-command no-key demo (`dm-agent-demo`)**: Automatically writes a ready-to-open
  `demo-run/report.html` comparing a verified repair against a skipped-verification run, with
  an optional `--open` flag.
- **Online preview & documentation**: Publishes a direct static `demo-report.html` on GitHub
  Pages (`https://hwfengcs.github.io/DM-Code-Agent/demo-report.html`), refreshes the bilingual
  READMEs, and expands regression tests and CI smoke checks.

## Install from GitHub Release

```bash
# Core CLI (includes dm-agent-demo and dm-agent-trace diagnose)
pip install "https://github.com/hwfengcs/DM-Code-Agent/releases/download/v2.2.0/dm_code_agent-2.2.0-py3-none-any.whl"

# Or with the optional local Web console
pip install "dm-code-agent[web] @ https://github.com/hwfengcs/DM-Code-Agent/releases/download/v2.2.0/dm_code_agent-2.2.0-py3-none-any.whl"
```

Packages (`*.whl`, `*.tar.gz`) and `SHA256SUMS` are built and verified by the Release workflow
with clean-environment Ubuntu and Windows wheel smoke tests.
