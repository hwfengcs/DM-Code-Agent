"""生成单文件、无网络请求的审计报告；默认只导出白名单内的结构信息。"""

from __future__ import annotations

import base64
import hashlib
import html
import math
import os
import re
import tempfile
from collections.abc import Iterable
from difflib import unified_diff
from pathlib import Path
from typing import Any

from .analysis import VERIFICATION_TOOLS, analyze_events
from .session import normalize_entries
from .writer import SENSITIVE_ENV_MARKERS, load_trace_events

_ACTIONS = frozenset(
    {
        "list_directory",
        "read_file",
        "create_file",
        "edit_file",
        "git_diff",
        "search_in_file",
        "run_python",
        "run_shell",
        "run_tests",
        "run_linter",
        "parse_ast",
        "get_function_signature",
        "find_dependencies",
        "get_code_metrics",
        "build_code_index",
        "search_symbol",
        "dependency_graph",
        "task_complete",
        "finish",
        "error",
        "unknown",
    }
)
_EDIT_ACTIONS = frozenset({"edit_file", "create_file", "git_diff"})
_STATUSES = frozenset(
    {
        "success",
        "max_steps_exceeded",
        "error",
        "failed",
        "cancelled",
        "llm_error",
        "agent_exception",
    }
)
_FAILURE_STAGES = frozenset(
    {
        "none",
        "verification",
        "parse",
        "llm",
        "critic",
        "tool",
        "tool_selection",
        "tool_arguments",
        "tool_execution",
        "max_steps",
        "error",
        "failed",
        "cancelled",
        "llm_error",
        "agent_exception",
        "unknown",
    }
)
_HEALTH_GRADES = frozenset({"good", "warning", "risky"})
_ISSUE_DESCRIPTIONS: dict[str, str] = {
    "missing_run_start": "Missing run_start: the log does not record the start boundary of this attempt.",
    "missing_run_end": "Missing run_end: the run was interrupted or never wrote a terminal record.",
    "verification_gap": "Verification gap: completion was claimed without a local check recorded beforehand.",
    "failure_without_replan": "Failure without replan: an error occurred with no subsequent recovery plan recorded.",
    "unrecovered_parse_errors": "Unrecovered parse errors: malformed model output contributed to the final failure.",
    "unrecovered_tool_errors": "Unrecovered tool errors: one or more tool failures remained unresolved at run end.",
}
_EXCERPT_LIMIT = 16000
_SCRIPT = """const picker = document.getElementById('run-picker');
if (picker) {
  const showRun = () => document.querySelectorAll('.run').forEach((run, index) => {
    run.hidden = index !== Number(picker.value);
  });
  picker.addEventListener('change', showRun);
  showRun();
}
document.querySelectorAll('.run').forEach((run) => {
  const buttons = run.querySelectorAll('.filter-btn');
  const steps = run.querySelectorAll('.timeline .step[data-tags]');
  const applyFilter = (kind) => {
    buttons.forEach((btn) => btn.setAttribute('aria-pressed', String(btn.dataset.filter === kind)));
    steps.forEach((step) => {
      const tags = (step.dataset.tags || '').split(' ');
      step.hidden = kind !== 'all' && !tags.includes(kind);
    });
  };
  buttons.forEach((btn) => btn.addEventListener('click', () => applyFilter(btn.dataset.filter || 'all')));
  const toggleBtn = run.querySelector('.toggle-details');
  if (toggleBtn) {
    toggleBtn.addEventListener('click', () => {
      const boxes = Array.from(run.querySelectorAll('.timeline details'));
      const openAll = toggleBtn.dataset.expanded !== 'true';
      boxes.forEach((box) => { box.open = openAll; });
      toggleBtn.dataset.expanded = String(openAll);
      toggleBtn.textContent = openAll ? 'Collapse details' : 'Expand details';
    });
  }
});
"""
_STYLE = """
:root{color-scheme:light;--ink:#16181d;--muted:#5c6470;--line:#e4e7ec;--surface:#ffffff;
--bg:#f7f8fa;--blue:#0958d9;--blue-bg:#eef4ff;--green:#18794e;--green-bg:#eaf7f0;
--orange:#ad5700;--orange-bg:#fff5e8;--red:#c62828;--red-bg:#fff0f0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.6 'Geist','Inter','Segoe UI',system-ui,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--blue);text-underline-offset:3px}a:focus-visible,summary:focus-visible,
select:focus-visible,button:focus-visible{outline:3px solid #0071e3;outline-offset:3px}
header,main,footer{max-width:1120px;margin:auto;padding:32px 40px}
header{padding-top:44px;padding-bottom:24px}.brand{font-weight:680;letter-spacing:-.025em;
display:flex;align-items:center;gap:10px}.brand-mark{display:inline-grid;place-items:center;
width:32px;height:32px;border:1px solid #243830;background:#0b1015;color:#6ee7b7;border-radius:9px;
font:700 12px 'Geist Mono',monospace;letter-spacing:-.03em}
.eyebrow{font-size:11px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;
color:var(--muted);margin:28px 0 10px}h1{font-size:clamp(32px,4.5vw,48px);line-height:1.08;
letter-spacing:-.045em;font-weight:650;margin:0 0 14px}h2{font-size:24px;line-height:1.3;
letter-spacing:-.03em;margin:0}h3{font-size:16px;margin:0 0 12px;font-weight:600}
p{margin:8px 0 0}.lede{max-width:680px;font-size:16px;color:var(--muted)}
.policy{margin-top:20px;padding:14px 18px;border:1px solid var(--line);border-radius:12px;
background:var(--surface);max-width:960px;font-size:13px;color:var(--muted)}.policy strong{color:var(--ink)}
.demo{display:inline-block;color:var(--orange);font-size:12px;font-weight:600;
background:var(--orange-bg);border:1px solid #f4dcb7;padding:4px 10px;border-radius:6px;margin-bottom:14px}
main{padding-top:8px}.selector{display:flex;align-items:center;justify-content:space-between;
gap:20px;padding-bottom:18px;border-bottom:1px solid var(--line);margin-bottom:26px}
label{font-size:13px;font-weight:600}select{font:inherit;font-size:13px;padding:9px 36px 9px 12px;
border:1px solid #d0d5dd;background:var(--surface);border-radius:8px;max-width:75%}
.run[hidden]{display:none}.run-heading{display:flex;align-items:center;justify-content:space-between;
gap:20px;flex-wrap:wrap}.heading-badges{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.subtle{color:var(--muted);font-size:13px}.badge{display:inline-flex;align-items:center;
gap:6px;font-size:12px;font-weight:600;border-radius:6px;padding:4px 10px;white-space:nowrap;
background:#eef0f4;color:var(--muted)}.badge.success{background:var(--green-bg);color:var(--green)}
.badge.failure{background:var(--red-bg);color:var(--red)}.badge.warning{background:var(--orange-bg);color:var(--orange)}
.badge.info{background:var(--blue-bg);color:var(--blue)}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line);
border:1px solid var(--line);border-radius:12px;overflow:hidden;margin:22px 0 24px}
.metric{background:var(--surface);padding:18px 20px}.metric span{display:block;color:var(--muted);
font-size:12px}.metric strong{font-size:26px;font-weight:600;letter-spacing:-.035em}
.diag-card{border:1px solid var(--line);background:var(--surface);border-radius:12px;
padding:20px 22px;margin:0 0 26px}.diag-head{display:flex;align-items:center;
justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.diag-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.diag-item{background:var(--bg);border:1px solid var(--line);border-radius:9px;padding:12px 14px}
.diag-item .k{display:block;font-size:11px;font-weight:700;letter-spacing:.06em;
text-transform:uppercase;color:var(--muted);margin-bottom:4px}
.diag-item .v{font-size:14px;font-weight:600;color:var(--ink)}
.diag-item .d{display:block;font-size:12px;color:var(--muted);margin-top:3px}
.issue-list{margin:14px 0 0;padding:0;list-style:none;display:grid;gap:8px}
.issue-list li{font-size:13px;padding:10px 13px;border-radius:8px;background:var(--orange-bg);
border-left:3px solid #dba864;color:#7a3e00}
.issue-list li.severe{background:var(--red-bg);border-left-color:var(--red);color:#8f1d1d}
.root-cause{margin-top:16px;padding-top:14px;border-top:1px solid var(--line)}
.root-cause-head{display:flex;align-items:center;justify-content:space-between;gap:12px;
flex-wrap:wrap;margin-bottom:8px}
.section{margin-top:26px}.section-head{display:flex;align-items:center;justify-content:space-between;
gap:16px;flex-wrap:wrap;margin:0 0 12px}.content{border:1px solid var(--line);background:var(--surface);
border-radius:12px;padding:18px 22px}.notice{border-left:3px solid #dba864;padding:10px 15px;
background:var(--orange-bg);border-radius:0 8px 8px 0;color:var(--orange);font-size:13px;margin:18px 0}
.controls{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.filter-btn,.toggle-details{font:inherit;font-size:12px;font-weight:600;padding:5px 11px;
border-radius:7px;border:1px solid #d0d5dd;background:var(--surface);color:var(--muted);cursor:pointer}
.filter-btn[aria-pressed="true"]{background:var(--ink);color:#fff;border-color:var(--ink)}
.toggle-details:hover,.filter-btn:hover{border-color:#98a2b3}
.timeline{list-style:none;margin:0;padding:0;border:1px solid var(--line);background:var(--surface);
border-radius:12px;overflow:hidden}
.step{padding:16px 20px}.step[hidden]{display:none}.step+.step{border-top:1px solid var(--line)}
.step.step-failed{background:#fffafa}.step-head{display:flex;gap:12px;align-items:center}
.number{width:27px;height:27px;border:1px solid var(--line);border-radius:50%;display:inline-grid;
place-items:center;font-size:11px;color:var(--muted);flex-shrink:0;background:var(--bg)}
.action{font-family:'Geist Mono','SFMono-Regular',Consolas,monospace;font-size:13px;font-weight:550;
overflow-wrap:anywhere}.step-head .badge{margin-left:auto}details{margin-top:12px;padding-left:39px}
summary{cursor:pointer;color:var(--blue);font-size:12px;font-weight:600;width:fit-content}
pre{font:12px/1.65 'Geist Mono','SFMono-Regular',Consolas,monospace;white-space:pre-wrap;
overflow-wrap:anywhere;margin:10px 0 0;background:#f4f6f8;border:1px solid #e7eaef;
border-radius:8px;padding:14px 16px;max-height:420px;overflow:auto}
.diff{padding:12px 14px}.diff-line{display:block;min-height:1.65em;padding:0 4px;border-radius:3px}
.diff-add{background:#e6f6ec;color:#145a32}.diff-remove{background:#fdecea;color:#8e1b1b}
.diff-hunk{background:var(--blue-bg);color:var(--blue);font-weight:600}.diff-header{color:var(--muted)}
.log-line{display:block;min-height:1.65em;padding:0 4px;border-radius:3px}
.log-err{background:#fdecea;color:#8e1b1b;font-weight:600}.log-warn{background:#fff5e6;color:#8a4500}
.log-ok{background:#e6f6ec;color:#145a32;font-weight:600}
.evidence{display:flex;gap:12px;align-items:center;justify-content:space-between;
padding:10px 0}.evidence+.evidence{border-top:1px solid var(--line)}
footer{border-top:1px solid var(--line);padding-top:22px;margin-top:38px;font-size:12px;
color:var(--muted);display:flex;gap:20px;justify-content:space-between}
@media(max-width:760px){.diag-grid{grid-template-columns:repeat(2,1fr)}}
@media(max-width:640px){header,main,footer{padding-left:18px;padding-right:18px}
header{padding-top:28px}.metrics,.diag-grid{grid-template-columns:repeat(2,1fr)}.metric{padding:14px 16px}
.run-heading{align-items:flex-start}.step{padding:14px}details{padding-left:0}.selector{gap:12px;flex-wrap:wrap}
select{max-width:100%;width:100%}.step-head{flex-wrap:wrap;gap:9px}.step-head .badge{font-size:11px}
.content,.diag-card{padding:15px}footer{flex-direction:column}.section-head{align-items:flex-start}}
@media print{body{background:white}header,main,footer{max-width:none;padding:18px}
.selector,.controls{display:none}.run[hidden]{display:block}.run{break-before:page}pre{max-height:none}
details{display:block}summary{color:var(--ink)}}
"""


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _payload(entry: dict[str, Any]) -> dict[str, Any]:
    value = entry.get("payload", {})
    if not isinstance(value, dict):
        raise ValueError("Every report entry payload must be an object.")
    return value


def _runs(entries: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """run_start 划分运行尝试；仅继承 runtime，不混用前轮的任务、步骤或结果。"""
    result: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    runtime: dict[str, Any] | None = None
    for entry in entries:
        if entry.get("event") == "runtime":
            runtime = entry
        if entry.get("event") == "run_start" and current:
            if any(item.get("event") != "runtime" for item in current):
                result.append(current)
            current = [runtime] if runtime is not None else []
        current.append(entry)
    if current:
        result.append(current)
    return result


def _redact(text: str, *, roots: Iterable[str]) -> str:
    """按模式脱敏显式选择的正文；无法识别所有商业/个人信息，仍需用户审阅。"""
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", text)
    for name, value in os.environ.items():
        if len(value) >= 6 and any(marker in name.upper() for marker in SENSITIVE_ENV_MARKERS):
            text = text.replace(value, "[secret redacted]")
    for root in sorted(set(roots), key=len, reverse=True):
        if root and root not in {"/", "\\"}:
            text = text.replace(root, "[local path]")
            text = text.replace(root.replace("\\", "/"), "[local path]")
    text = re.sub(r"(?i)\b(?:https?|ftp)://[^\s<>\"']+", "[URL redacted]", text)
    text = re.sub(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+", r"\1 [secret redacted]", text)
    text = re.sub(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        "[private key redacted]",
        text,
        flags=re.DOTALL,
    )
    text = re.sub(
        r"""(?ix)(\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|secret|password|authorization)\b
        ["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;}]+)""",
        r"\1[secret redacted]",
        text,
    )
    text = re.sub(
        r"\b(?:sk[-_][A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|"
        r"github_pat_[A-Za-z0-9_]{12,}|AKIA[A-Z0-9]{16}|"
        r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b",
        "[secret redacted]",
        text,
    )
    text = re.sub(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "[email redacted]", text)
    text = re.sub(r"""(?<!\w)(?:[A-Za-z]:[\\/]|\\\\)[^\r\n"'<>]*""", "[local path]", text)
    text = re.sub(r"""(?<![\w/<])/(?:[^\s/"'<>]+/)*[^\s/"'<>]+""", "[local path]", text)
    if len(text) > _EXCERPT_LIMIT:
        text = text[:_EXCERPT_LIMIT] + "\n[Report excerpt truncated; source log unchanged.]"
    return text


def _action(value: Any, *, include_content: bool, roots: list[str]) -> str:
    name = _text(value)
    if name in _ACTIONS:
        return name
    if include_content:
        return _redact(name, roots=roots) or "Unknown action"
    return "MCP tool" if name.startswith("mcp_") else "Custom action"


def _badge(label: str, kind: str = "") -> str:
    return f'<span class="badge {kind}">{html.escape(label)}</span>'


def _code(text: str) -> str:
    return f"<pre>{html.escape(text)}</pre>"


_ERR_LINE_RE = re.compile(
    r"(?:^|\b)(?:Traceback \(most recent call last\):|AssertionError|TypeError|ValueError|"
    r"KeyError|AttributeError|RuntimeError|ImportError|SyntaxError|NameError|IndexError|"
    r"ZeroDivisionError|FAIL:|FAILED\b|ERROR\b)|^E\s+|^returncode:\s*(?!0\s*$)-?\d+"
)
_WARN_LINE_RE = re.compile(r'^\s*File ".+", line \d+|(?:^|\b)(?:WARNING|SKIPPED|xfail)\b')
_OK_LINE_RE = re.compile(r"^returncode:\s*0\s*$|^OK(?:\s*\(.*\))?$|\b\d+\s+passed\b")


def _highlighted_code(text: str) -> str:
    """渲染带失败堆栈/断言高亮的纯文本日志，所有字符均经 HTML 转义。"""
    lines = text.split("\n")
    rendered: list[str] = []
    for line in lines:
        if _ERR_LINE_RE.search(line):
            cls = "log-line log-err"
        elif _WARN_LINE_RE.search(line):
            cls = "log-line log-warn"
        elif _OK_LINE_RE.search(line):
            cls = "log-line log-ok"
        else:
            cls = "log-line"
        rendered.append(f'<span class="{cls}">{html.escape(line)}</span>')
    return "<pre>" + "".join(rendered) + "</pre>"


def _render_diff_lines(lines: Iterable[str]) -> list[str]:
    rendered: list[str] = []
    for line in lines:
        if line.startswith("@@"):
            kind = "hunk"
        elif line.startswith(("diff --git", "index ", "---", "+++")):
            kind = "header"
        elif line.startswith("+"):
            kind = "add"
        elif line.startswith("-"):
            kind = "remove"
        else:
            kind = "context"
        rendered.append(f'<span class="diff-line diff-{kind}">{html.escape(line)}</span>')
    return rendered


def _unified_diff_block(
    diff_text: str, *, summary: str, note: str, roots: list[str], open_default: bool = True
) -> str:
    redacted = _redact(diff_text, roots=roots)
    rendered = _render_diff_lines(redacted.splitlines())
    if not rendered:
        return ""
    open_attr = " open" if open_default else ""
    return (
        f"<details{open_attr}><summary>{html.escape(summary)}</summary>"
        f'<p class="subtle">{html.escape(note)}</p>'
        '<pre class="diff">' + "".join(rendered) + "</pre></details>"
    )


def _replacement_diff(arguments: Any, roots: list[str]) -> str:
    if not isinstance(arguments, dict):
        return ""
    old, new = arguments.get("old_string"), arguments.get("new_string")
    if not isinstance(old, str) or not isinstance(new, str):
        return ""
    lines = unified_diff(
        _redact(old, roots=roots).splitlines(),
        _redact(new, roots=roots).splitlines(),
        fromfile="before excerpt",
        tofile="after excerpt",
        lineterm="",
    )
    rendered = _render_diff_lines(lines)
    if not rendered:
        return ""
    return (
        "<details open><summary>Replacement excerpt</summary>"
        '<p class="subtle">Recorded replacement arguments, not a full repository diff. '
        "Check the tool receipt to see whether the edit was applied.</p>"
        '<pre class="diff">' + "".join(rendered) + "</pre></details>"
    )


def _safe_stage(value: Any) -> str:
    text = _text(value)
    return text if text in _FAILURE_STAGES else "unknown"


def _safe_grade(value: Any) -> str:
    text = _text(value)
    return text if text in _HEALTH_GRADES else "unknown"


def _safe_issue_item(issue: Any) -> tuple[str, bool]:
    key = _text(issue)
    if key in _ISSUE_DESCRIPTIONS:
        severe = key in {"missing_run_end", "unrecovered_parse_errors", "unrecovered_tool_errors"}
        return (_ISSUE_DESCRIPTIONS[key], severe)
    if key.startswith("final_failure:"):
        stage = _safe_stage(key.split(":", 1)[1])
        return (f"Final failure stage: {stage}.", True)
    return ("Unclassified diagnostic issue.", False)


def _extract_failure_excerpt(observation: str) -> str:
    lines = observation.splitlines()
    if len(lines) <= 28:
        return observation
    interesting = [
        idx
        for idx, line in enumerate(lines)
        if _ERR_LINE_RE.search(line) or _WARN_LINE_RE.search(line)
    ]
    if not interesting:
        return "\n".join(lines[-28:])
    start = max(0, interesting[0] - 2)
    end = min(len(lines), max(interesting[-1] + 4, start + 28))
    return "\n".join(lines[start:end])


def _render_diagnosis_card(
    analysis: dict[str, Any],
    *,
    steps: list[dict[str, Any]],
    calls_by_step: dict[tuple[Any, Any], dict[str, Any]],
    include_content: bool,
    roots: list[str],
) -> tuple[str, str, float]:
    health = analysis.get("trace_health") or {}
    grade = _safe_grade(health.get("grade"))
    raw_score = health.get("score")
    score = (
        float(raw_score)
        if isinstance(raw_score, (int, float))
        and not isinstance(raw_score, bool)
        and math.isfinite(raw_score)
        else 0.0
    )
    grade_kind = "success" if grade == "good" else "warning" if grade == "warning" else "failure"
    primary_stage = _safe_stage(analysis.get("primary_failure_stage"))
    final_stage = _safe_stage(analysis.get("final_failure_stage"))
    recovery = analysis.get("recovery") or {}
    verification = analysis.get("verification") or {}
    hallucination = analysis.get("hallucination_signals") or {}
    failure_count = int(recovery.get("failure_event_count") or 0)
    replan_count = int(recovery.get("replan_count") or 0)
    recovered = bool(recovery.get("recovered"))

    if failure_count == 0:
        recovery_val = "No failures"
        recovery_detail = "Zero failure events recorded"
    elif recovered:
        recovery_val = "Recovered"
        recovery_detail = f"{failure_count} failure(s), {replan_count} replan(s)"
    else:
        recovery_val = "Unrecovered"
        recovery_detail = f"{failure_count} failure(s), {replan_count} replan(s)"

    if verification.get("gap"):
        verify_val = "Gap detected"
        verify_detail = "Claimed success without prior checks"
    elif verification.get("count", 0) > 0:
        verify_val = f"{int(verification['count'])} check(s)"
        verify_detail = (
            "Verified before completion"
            if verification.get("before_finish")
            else "Recorded check(s)"
        )
    else:
        verify_val = "None recorded"
        verify_detail = "No local verification tool invoked"

    hygiene_total = (
        int(hallucination.get("edit_without_read_count") or 0)
        + int(hallucination.get("edit_guard_blocks") or 0)
        + int(hallucination.get("missing_path_reference_count") or 0)
    )
    truncations = int(hallucination.get("truncation_hits") or 0)
    hygiene_val = (
        "Clean" if hygiene_total == 0 and truncations == 0 else f"{hygiene_total} signal(s)"
    )
    hygiene_detail = (
        f"blind-edits={int(hallucination.get('edit_without_read_count') or 0)}, "
        f"guards={int(hallucination.get('edit_guard_blocks') or 0)}, "
        f"truncations={truncations}"
    )

    parts = [
        '<section class="diag-card" aria-label="Diagnostic summary">',
        '<div class="diag-head"><div><h3>Diagnostic summary</h3>',
        '<p class="subtle">Deterministic trace analysis — failure stage, verification, and hygiene signals</p></div>',
        _badge(f"Health: {grade} ({score:.2f})", grade_kind),
        "</div>",
        '<div class="diag-grid">',
        '<div class="diag-item"><span class="k">Failure stage</span>'
        f'<span class="v">{html.escape(primary_stage)} → {html.escape(final_stage)}</span>'
        '<span class="d">Primary → final stage</span></div>',
        '<div class="diag-item"><span class="k">Recovery</span>'
        f'<span class="v">{html.escape(recovery_val)}</span>'
        f'<span class="d">{html.escape(recovery_detail)}</span></div>',
        '<div class="diag-item"><span class="k">Verification</span>'
        f'<span class="v">{html.escape(verify_val)}</span>'
        f'<span class="d">{html.escape(verify_detail)}</span></div>',
        '<div class="diag-item"><span class="k">Hygiene signals</span>'
        f'<span class="v">{html.escape(hygiene_val)}</span>'
        f'<span class="d">{html.escape(hygiene_detail)}</span></div>',
        "</div>",
    ]
    issues = health.get("issues") or []
    if issues:
        parts.append('<ul class="issue-list">')
        for issue in issues:
            desc, severe = _safe_issue_item(issue)
            cls = ' class="severe"' if severe else ""
            parts.append(f"<li{cls}>{html.escape(desc)}</li>")
        parts.append("</ul>")

    if include_content:
        failed_candidates: list[tuple[int, dict[str, Any]]] = []
        for idx, step in enumerate(steps, 1):
            call = calls_by_step.get((step.get("step_number"), step.get("action")), {})
            if call.get("failed") is True or step.get("action") == "error":
                failed_candidates.append((idx, step))
        if failed_candidates:
            step_idx, step = next(
                (item for item in failed_candidates if item[1].get("action") in VERIFICATION_TOOLS),
                failed_candidates[0],
            )
            obs = _text(step.get("observation"))
            if obs:
                excerpt = _redact(_extract_failure_excerpt(obs), roots=roots)
                action_label = _action(step.get("action"), include_content=True, roots=roots)
                parts.append(
                    '<div class="root-cause"><div class="root-cause-head">'
                    "<h3>First failure evidence</h3>"
                    + _badge(f"Step {step_idx:02d} · {action_label}", "failure")
                    + "</div>"
                    + _highlighted_code(excerpt)
                    + "</div>"
                )

    parts.append("</section>")
    return ("".join(parts), grade, score)


def _render_run(
    run: list[dict[str, Any]],
    number: int,
    total_runs: int,
    *,
    include_content: bool,
    roots: list[str],
) -> tuple[str, str]:
    start = next((_payload(e) for e in run if e.get("event") == "run_start"), {})
    end_entry = next((e for e in reversed(run) if e.get("event") == "run_end"), None)
    end = _payload(end_entry) if end_entry is not None else {}
    if not isinstance(end.get("metadata", {}), dict):
        raise ValueError("Run metadata must be an object.")
    for entry in run:
        if entry.get("event") in ("step", "tool_call"):
            payload = _payload(entry)
            if not isinstance(payload.get("action", ""), str) or not isinstance(
                payload.get("step_number", 0), int
            ):
                raise ValueError("Recorded actions must be text and step numbers must be integers.")
    completed = {
        (_payload(entry).get("step_number"), _payload(entry).get("action"))
        for entry in run
        if entry.get("event") == "step"
    }
    # An interrupted run can contain a tool receipt without the following step event.
    analysis_run = []
    steps = []
    for entry in run:
        payload = _payload(entry)
        analysis_run.append(entry)
        if entry.get("event") == "step":
            steps.append(payload)
        elif (
            entry.get("event") == "tool_call"
            and (payload.get("step_number"), payload.get("action")) not in completed
        ):
            steps.append(payload)
            analysis_run.append({"event": "step", "payload": payload})
    try:
        analysis = analyze_events(analysis_run)
    except (TypeError, ValueError, AttributeError, KeyError, OverflowError) as exc:
        raise ValueError(
            "Session contains unsupported event fields; inspect the source log."
        ) from exc
    status = _text(end.get("status"))
    status = status if status in _STATUSES else "unknown" if end_entry is not None else "incomplete"
    status_label = (
        "Success reported" if status == "success" else status.replace("_", " ").capitalize()
    )
    status_kind = (
        "success"
        if status == "success"
        else (
            "failure"
            if status in {"error", "failed", "llm_error", "agent_exception"}
            else "warning"
        )
    )
    calls = [_payload(e) for e in run if e.get("event") == "tool_call"]
    calls_by_step = {(c.get("step_number"), c.get("action")): c for c in calls}
    verification = analysis["verification"]
    duration = end.get("duration_seconds")
    seconds = (
        f"{duration:.2f}s"
        if (
            isinstance(duration, (int, float))
            and not isinstance(duration, bool)
            and 0 <= duration <= 1e12
            and math.isfinite(duration)
        )
        else "—"
    )
    metrics = (
        ("Recorded steps", len(steps)),
        ("Verification actions", verification["count"]),
        ("Replans", analysis["recovery"]["replan_count"]),
        ("Recorded duration", seconds),
    )
    provenance = start.get("metadata", {})
    scripted = (
        isinstance(provenance, dict)
        and provenance.get("demo") is True
        and provenance.get("source") == "scripted"
    )
    external_source = (
        provenance.get("external_source")
        if isinstance(provenance, dict) and isinstance(provenance.get("external_source"), str)
        else ""
    )
    if scripted:
        subheading = _badge("Scripted demo · no model call", "warning")
    elif external_source in {"local-git", "claude-code", "codex", "generic-jsonl", "mixed"}:
        subheading = _badge(f"Diagnosed external run · {external_source}", "info")
    else:
        subheading = "Recorded task attempt"

    diag_html, health_grade, health_score = _render_diagnosis_card(
        analysis,
        steps=steps,
        calls_by_step=calls_by_step,
        include_content=include_content,
        roots=roots,
    )
    health_badge_kind = (
        "success"
        if health_grade == "good"
        else "warning" if health_grade == "warning" else "failure"
    )
    result = [
        f'<section class="run" id="run-{number}" aria-label="Run {number}">',
        '<div class="run-heading"><div>',
        f"<h2>Run {number:02d}</h2>",
        f'<p class="subtle">{subheading}</p></div>',
        '<div class="heading-badges">'
        + _badge(f"Health: {health_grade} ({health_score:.2f})", health_badge_kind)
        + _badge(status_label, status_kind)
        + "</div>",
        '</div><div class="metrics">',
    ]
    result.extend(
        f'<div class="metric"><span>{label}</span><strong>{value}</strong></div>'
        for label, value in metrics
    )
    result.append("</div>")
    result.append(diag_html)
    if include_content:
        result.append(
            '<div class="content"><h3>Task</h3>'
            + _code(_redact(_text(start.get("task")), roots=roots))
            + "</div>"
        )
        if _text(end.get("final_answer")):
            result.append(
                '<div class="section content"><h3>Final answer</h3>'
                + _code(_redact(end["final_answer"], roots=roots))
                + "</div>"
            )
    if verification["gap"]:
        result.append(
            '<p class="notice">Verification gap: success was reported without a recorded local verification action before completion.</p>'
        )
    elif end_entry is None:
        result.append(
            '<p class="notice">No run_end event is present. This report does not claim that the process is still running.</p>'
        )
    result.append(
        '<section class="section"><div class="section-head"><h3>Verification evidence</h3><span class="subtle">Recorded commands, not a coverage guarantee</span></div><div class="content">'
    )
    checks = [step for step in steps if step.get("action") in VERIFICATION_TOOLS]
    if not checks:
        result.append('<p class="subtle">No local verification action recorded.</p>')
    for step in checks:
        codes = re.findall(
            r"^returncode:\s*(-?\d{1,12})\s*$", _text(step.get("observation")), re.MULTILINE
        )
        label = f"Exit {int(codes[-1])}" if codes else "Exit not recorded"
        kind = "success" if codes and int(codes[-1]) == 0 else "failure" if codes else "warning"
        result.append(
            '<div class="evidence"><span class="action">'
            + html.escape(_text(step["action"]))
            + "</span>"
            + _badge(label, kind)
            + "</div>"
        )
    failure_steps = sum(
        1
        for step in steps
        if calls_by_step.get((step.get("step_number"), step.get("action")), {}).get("failed")
        is True
        or step.get("action") == "error"
    )
    edit_steps = sum(1 for step in steps if step.get("action") in _EDIT_ACTIONS)
    check_steps = len(checks)
    controls = (
        '<div class="controls" role="group" aria-label="Filter steps">'
        f'<button type="button" class="filter-btn" data-filter="all" aria-pressed="true">All ({len(steps)})</button>'
        f'<button type="button" class="filter-btn" data-filter="failure" aria-pressed="false">Failures ({failure_steps})</button>'
        f'<button type="button" class="filter-btn" data-filter="edit" aria-pressed="false">Edits ({edit_steps})</button>'
        f'<button type="button" class="filter-btn" data-filter="check" aria-pressed="false">Checks ({check_steps})</button>'
        '<button type="button" class="toggle-details" data-expanded="false">Expand details</button>'
        "</div>"
    )
    result.append(
        '</div></section><section class="section"><div class="section-head">'
        '<div><h3>Execution trail</h3><span class="subtle">Original log remains unchanged</span></div>'
        + controls
        + '</div><ol class="timeline">'
    )
    for index, step in enumerate(steps, 1):
        call = calls_by_step.get((step.get("step_number"), step.get("action")), {})
        failed = call.get("failed") is True or step.get("action") == "error"
        outcome = "Failed" if failed else "Completed" if call.get("failed") is False else "Recorded"
        tags: list[str] = []
        if failed:
            tags.append("failure")
        if step.get("action") in _EDIT_ACTIONS:
            tags.append("edit")
        if step.get("action") in VERIFICATION_TOOLS:
            tags.append("check")
        step_cls = "step step-failed" if failed else "step"
        result.append(
            f'<li class="{step_cls}" data-tags="{" ".join(tags)}">'
            f'<div class="step-head"><span class="number">{index:02d}</span><span class="action">'
            + html.escape(_action(step.get("action"), include_content=include_content, roots=roots))
            + "</span>"
            + _badge(outcome, "failure" if failed else "success" if outcome == "Completed" else "")
            + "</div>"
        )
        if include_content:
            action_input = step.get("action_input")
            if step.get("action") == "edit_file":
                result.append(_replacement_diff(action_input, roots))
            elif step.get("action") == "git_diff":
                raw_diff = action_input.get("diff") if isinstance(action_input, dict) else None
                diff_body = (
                    raw_diff if isinstance(raw_diff, str) else _text(step.get("observation"))
                )
                result.append(
                    _unified_diff_block(
                        diff_body,
                        summary="Git diff",
                        note="Captured workspace diff at diagnosis time.",
                        roots=roots,
                        open_default=True,
                    )
                )
            elif isinstance(action_input, dict) and isinstance(action_input.get("diff"), str):
                result.append(
                    _unified_diff_block(
                        action_input["diff"],
                        summary="Recorded diff",
                        note="Patch excerpt attached to this tool step.",
                        roots=roots,
                        open_default=True,
                    )
                )
            observation = _text(step.get("observation"))
            if observation and step.get("action") != "git_diff":
                open_attr = " open" if failed else ""
                result.append(
                    f"<details{open_attr}><summary>Tool receipt</summary>"
                    + _highlighted_code(_redact(observation, roots=roots))
                    + "</details>"
                )
        result.append("</li>")
    if not steps:
        result.append('<li class="step subtle">No steps recorded.</li>')
    result.append("</ol></section></section>")
    gap_suffix = " · Verification gap" if verification["gap"] else ""
    option_label = (
        f"Run {number:02d} of {total_runs:02d} · {status_label}{gap_suffix} · "
        f"Health: {health_grade} ({health_score:.2f})"
    )
    return (option_label, "".join(result))


def export_session_report(
    entries: Iterable[dict[str, Any]],
    *,
    source_name: str = "Session",
    include_content: bool = False,
    demo: bool = False,
) -> str:
    """返回独立 HTML；正文只在显式 include_content 时进入，源条目永不修改。"""
    collected = normalize_entries(entries)
    runs = _runs(collected)
    roots = [str(Path.home())]
    roots.extend(_text(_payload(e).get("cwd")) for e in collected if e.get("event") == "run_start")
    title = "Run evidence, ready to inspect."
    policy = (
        "Content included · pattern-based redaction applied. Task text, final answers, tool receipts and replacement excerpts are included. Review this file locally before sharing; redaction cannot detect every private detail."
        if include_content
        else "Summary only · task text, source names, answers, code, paths, tool output and arbitrary metadata are omitted. No hidden raw payloads are embedded."
    )
    digest = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    page = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-"
        + digest
        + "'; base-uri 'none'; form-action 'none'\">",
        "<title>PatchProof · Run report</title><style>" + _STYLE + "</style></head><body>",
        '<header><div class="brand"><span class="brand-mark">PP</span> PatchProof</div>',
        '<p class="eyebrow">Standalone diagnostic report</p>',
    ]
    if demo:
        page.append('<span class="demo">Scripted demo · real local tools · no model call</span>')
    page.extend(
        [
            "<h1>" + title + "</h1>",
            '<p class="lede">Follow the changes. Diagnose the failure. Inspect the test evidence.</p>',
            '<div class="policy"><strong>Sharing policy</strong><br>'
            + html.escape(policy)
            + "<br>Checkpoint state, raw LLM messages and system prompts are never exported. This file makes no network requests.</div>",
        ]
    )
    if include_content:
        name = source_name.replace("\\", "/").rsplit("/", 1)[-1]
        page.append('<p class="subtle">Source: ' + html.escape(_redact(name, roots=roots)) + "</p>")
    page.append("</header><main>")
    if runs:
        rendered_runs = [
            _render_run(run, i, len(runs), include_content=include_content, roots=roots)
            for i, run in enumerate(runs, 1)
        ]
        page.append(
            '<div class="selector"><label for="run-picker">Inspect a run</label><select id="run-picker">'
        )
        page.extend(
            f'<option value="{i}">{html.escape(label)}</option>'
            for i, (label, _) in enumerate(rendered_runs)
        )
        page.append("</select></div>")
        page.extend(section_html for _, section_html in rendered_runs)
    else:
        page.append(
            '<div class="content"><h2>No entries recorded.</h2><p class="subtle">The source contains no session events.</p></div>'
        )
    page.extend(
        [
            "</main><footer><span>Derived from recorded events. No model calls, replay or file edits.</span>",
            '<a href="https://github.com/hwfengcs/PatchProof" rel="noreferrer">Built with PatchProof ↗</a></footer>',
            "<script>" + _SCRIPT + "</script></body></html>",
        ]
    )
    return "".join(page)


def write_html_report(
    output: str | Path,
    page: str,
    *,
    force: bool = False,
    protected_paths: Iterable[Path] = (),
) -> Path:
    """原子写入独立 HTML 文件；默认拒绝覆盖，即使显式 force 也禁止覆盖受保护的源路径。"""
    output = Path(output)
    resolved_output = output.resolve()
    for protected in protected_paths:
        if protected.resolve() == resolved_output or (
            output.exists() and protected.exists() and protected.samefile(output)
        ):
            raise ValueError("The HTML output must not overwrite the source session.")
    if output.exists() and not force:
        raise ValueError("Report already exists. Choose a new output or use --force.")
    output.parent.mkdir(parents=True, exist_ok=True)
    if not force:
        with output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(page)
        return output
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="\n", dir=output.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(page)
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return output


def save_session_report(
    source: str | Path, output: str | Path, *, include_content: bool = False, force: bool = False
) -> Path:
    """读取会话，安全创建派生报告；显式 force 也不能覆盖源文件或其别名。"""
    source_path = Path(source)
    page = export_session_report(
        load_trace_events(source_path),
        source_name=source_path.name,
        include_content=include_content,
    )
    return write_html_report(output, page, force=force, protected_paths=(source_path,))
