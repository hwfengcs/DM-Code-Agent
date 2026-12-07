"""轻量外挂诊断模式：采集本地 Git diff、测试输出或外部 Agent 日志并生成独立诊断报告。

本模块位于 ``tracing`` 层，不依赖 ``core`` 或 ``cli``，让使用 Claude Code / Codex /
Cursor 等任意工具的开发者无需替换原有 Agent，即可复用 DM-Code-Agent 的确定性分析与
单文件 HTML 证据报告。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .analysis import analyze_events
from .export_html import _redact, export_session_report, write_html_report
from .session import new_entry_id, normalize_entries
from .writer import TRACE_SCHEMA_VERSION

_TEST_CMD_RE = re.compile(
    r"\b(?:pytest|unittest|nose2|vitest|jest|mocha|cargo\s+test|go\s+test|npm\s+test|"
    r"pnpm\s+test|yarn\s+test|tox|nox)\b",
    re.IGNORECASE,
)
_LINT_CMD_RE = re.compile(
    r"\b(?:ruff|flake8|mypy|pyright|pylint|black\s+--check|eslint|tsc\b|clippy)\b",
    re.IGNORECASE,
)
_FAILURE_TEXT_RE = re.compile(
    r"(?:^|\b)(?:FAILED\b|ERRORS?\b|AssertionError|Traceback \(most recent call last\):|"
    r"ModuleNotFoundError|ImportError|SyntaxError|TypeError|ValueError|RuntimeError|"
    r"FAIL:|ERROR collecting)",
    re.MULTILINE,
)
_PASS_TEXT_RE = re.compile(
    r"(?:\b\d+\s+passed\b|^OK(?:\s*\(.*\))?$|\b0\s+failed\b)",
    re.MULTILINE,
)
_EXIT_CODE_RE = re.compile(
    r"(?:^|\b)(?:returncode|exit\s*code|exited\s+with\s+code)\s*[:=]?\s*(-?\d+)",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass
class DiagnosedStep:
    """从外部来源归一化出的单步证据。"""

    action: str
    action_input: dict[str, Any] = field(default_factory=dict)
    observation: str = ""
    failed: bool = False
    known: bool = True


@dataclass
class ExternalParseResult:
    """外部日志解析结果，显式记录无法识别的条数以保证透明降级。"""

    source_kind: str
    task: str = ""
    final_answer: str = ""
    status: str = "unknown"
    steps: list[DiagnosedStep] = field(default_factory=list)
    unknown_entries: int = 0
    warnings: list[str] = field(default_factory=list)


def _classify_shell_action(command: str) -> str:
    if _TEST_CMD_RE.search(command):
        return "run_tests"
    if _LINT_CMD_RE.search(command):
        return "run_linter"
    return "run_shell"


def _infer_test_failure(text: str, returncode: int | None = None) -> bool:
    if returncode is not None:
        return returncode != 0
    match = _EXIT_CODE_RE.search(text)
    if match:
        try:
            return int(match.group(1)) != 0
        except ValueError:
            pass
    return bool(_FAILURE_TEXT_RE.search(text))


def _ensure_returncode_line(text: str, returncode: int | None) -> str:
    if returncode is None:
        return text
    if re.search(r"(?m)^returncode:\s*-?\d+\s*$", text):
        return text
    prefix = f"returncode: {returncode}"
    return f"{prefix}\n{text}" if text else prefix


def _safe_str(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    if isinstance(value, (int, float, bool)):
        return str(value)
    try:
        return json.dumps(value, ensure_ascii=False)
    except TypeError:
        return str(value)


def _flatten_content_blocks(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content") or item.get("output")
                if isinstance(text, str):
                    parts.append(text)
                elif text is not None:
                    parts.append(_safe_str(text))
        return "\n".join(part for part in parts if part)
    return _safe_str(content)


def _map_claude_tool(name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
    lowered = name.strip().lower()
    if lowered in {"read", "view", "read_file"}:
        return ("read_file", True)
    if lowered in {"edit", "multiedit", "str_replace", "replace", "edit_file"}:
        return ("edit_file", True)
    if lowered in {"write", "write_file", "create_file"}:
        return ("create_file", True)
    if lowered in {"grep", "search", "ripgrep", "search_in_file"}:
        return ("search_in_file", True)
    if lowered in {"glob", "ls", "list_directory"}:
        return ("list_directory", True)
    if lowered in {"bash", "terminal", "shell", "run_shell"}:
        cmd = _safe_str(tool_input.get("command") or tool_input.get("cmd"))
        return (_classify_shell_action(cmd), True)
    return ("unknown", False)


def _map_codex_tool(name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
    lowered = name.strip().lower()
    if lowered in {
        "shell",
        "local_shell_call",
        "exec_command",
        "bash",
        "run_shell",
        "command_execution",
    }:
        cmd = _safe_str(arguments.get("command") or arguments.get("cmd"))
        return (_classify_shell_action(cmd), True)
    if lowered in {"apply_patch", "patch", "file_change", "edit_file", "write_file"}:
        return ("edit_file", True)
    if lowered in {"read_file", "view_file", "open_file"}:
        return ("read_file", True)
    if lowered in {"list_dir", "list_directory", "glob"}:
        return ("list_directory", True)
    if lowered in {"grep", "grep_files", "search"}:
        return ("search_in_file", True)
    return ("unknown", False)


def _parse_json_object(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                return loaded
        except json.JSONDecodeError:
            return {"raw": raw}
    return {}


def parse_claude_log(text: str, *, roots: list[str]) -> ExternalParseResult:
    """防御性解析 Claude Code JSONL 日志；未知类型与缺失字段平滑降级为 unknown。"""
    result = ExternalParseResult(source_kind="claude-code")
    pending_tools: dict[str, int] = {}
    lines = [line for line in text.split("\n") if line.strip()]

    for line_no, raw_line in enumerate(lines, 1):
        try:
            record = json.loads(raw_line)
        except json.JSONDecodeError:
            result.unknown_entries += 1
            result.warnings.append(f"Line {line_no}: non-JSON entry skipped.")
            continue
        if not isinstance(record, dict):
            result.unknown_entries += 1
            continue

        rec_type = _safe_str(record.get("type")).strip().lower()
        message = record.get("message")
        msg_dict = message if isinstance(message, dict) else {}
        role = _safe_str(msg_dict.get("role") or rec_type).strip().lower()
        content = msg_dict.get("content", record.get("content"))

        if role == "user":
            if isinstance(content, str) and not result.task:
                result.task = _redact(content.strip(), roots=roots)[:500]
            elif isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    btype = _safe_str(block.get("type")).strip().lower()
                    if btype == "tool_result":
                        tool_id = _safe_str(block.get("tool_use_id"))
                        obs = _redact(_flatten_content_blocks(block.get("content")), roots=roots)
                        is_err = bool(block.get("is_error"))
                        if tool_id and tool_id in pending_tools:
                            step = result.steps[pending_tools[tool_id]]
                            step.observation = obs or "No tool output recorded."
                            step.failed = is_err or (
                                step.action in {"run_tests", "run_linter"}
                                and _infer_test_failure(obs)
                            )
                        else:
                            result.steps.append(
                                DiagnosedStep(
                                    action="unknown",
                                    observation=obs
                                    or "Unmatched tool_result (missing tool_use_id).",
                                    failed=is_err,
                                    known=False,
                                )
                            )
                            result.unknown_entries += 1
                    elif btype == "text" and not result.task:
                        text_val = _safe_str(block.get("text")).strip()
                        if text_val:
                            result.task = _redact(text_val, roots=roots)[:500]
                    else:
                        result.unknown_entries += 1
            continue

        if role == "assistant":
            if isinstance(content, str) and content.strip():
                result.final_answer = _redact(content.strip(), roots=roots)
            elif isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    btype = _safe_str(block.get("type")).strip().lower()
                    if btype == "tool_use":
                        tool_name = _safe_str(block.get("name"))
                        tool_input = _parse_json_object(block.get("input"))
                        action, known = _map_claude_tool(tool_name, tool_input)
                        sanitized_input: dict[str, Any] = {}
                        if action == "edit_file":
                            old_s = tool_input.get("old_string") or tool_input.get("old_str")
                            new_s = tool_input.get("new_string") or tool_input.get("new_str")
                            if isinstance(old_s, str) and isinstance(new_s, str):
                                sanitized_input["old_string"] = _redact(old_s, roots=roots)
                                sanitized_input["new_string"] = _redact(new_s, roots=roots)
                        path_val = tool_input.get("file_path") or tool_input.get("path")
                        if isinstance(path_val, str):
                            sanitized_input["path"] = _redact(path_val, roots=roots)
                        cmd_val = tool_input.get("command")
                        if isinstance(cmd_val, str):
                            sanitized_input["command"] = _redact(cmd_val, roots=roots)
                        step = DiagnosedStep(
                            action=action,
                            action_input=sanitized_input,
                            observation=(
                                "Tool result not recorded in log."
                                if known
                                else "Unrecognized external tool (degraded to unknown)."
                            ),
                            failed=False,
                            known=known,
                        )
                        if not known:
                            result.unknown_entries += 1
                        tool_id = _safe_str(block.get("id"))
                        if tool_id:
                            pending_tools[tool_id] = len(result.steps)
                        result.steps.append(step)
                    elif btype == "text":
                        text_val = _safe_str(block.get("text")).strip()
                        if text_val:
                            result.final_answer = _redact(text_val, roots=roots)
                    elif btype in {"thinking", "redacted_thinking"}:
                        continue
                    else:
                        result.unknown_entries += 1
            continue

        if rec_type in {"summary", "system", "progress", "file-history-snapshot"}:
            continue
        result.unknown_entries += 1

    if any(step.failed for step in result.steps):
        result.status = "failed"
    elif result.final_answer:
        result.status = "success"
    else:
        result.status = "unknown"
    return result


def parse_codex_log(text: str, *, roots: list[str]) -> ExternalParseResult:
    """防御性解析 Codex CLI JSONL 日志；兼容多版本结构，未知条目降级为 unknown。"""
    result = ExternalParseResult(source_kind="codex")
    pending_calls: dict[str, int] = {}
    lines = [line for line in text.split("\n") if line.strip()]

    for line_no, raw_line in enumerate(lines, 1):
        try:
            record = json.loads(raw_line)
        except json.JSONDecodeError:
            result.unknown_entries += 1
            result.warnings.append(f"Line {line_no}: non-JSON entry skipped.")
            continue
        if not isinstance(record, dict):
            result.unknown_entries += 1
            continue

        rec_type = _safe_str(record.get("type")).strip().lower()
        raw_payload = record.get("payload")
        payload: dict[str, Any] = raw_payload if isinstance(raw_payload, dict) else record
        raw_item = record.get("item")
        item: dict[str, Any] | None = raw_item if isinstance(raw_item, dict) else None

        # Codex --json 事件流：item.completed / item.started
        if item is not None:
            item_type = _safe_str(item.get("type")).strip().lower()
            if item_type == "command_execution":
                cmd = _safe_str(item.get("command"))
                action = _classify_shell_action(cmd)
                exit_code = item.get("exit_code")
                rc = (
                    exit_code
                    if isinstance(exit_code, int) and not isinstance(exit_code, bool)
                    else None
                )
                raw_obs = _safe_str(item.get("aggregated_output") or item.get("output"))
                obs = _ensure_returncode_line(_redact(raw_obs, roots=roots), rc)
                failed = (
                    (rc is not None and rc != 0)
                    or _safe_str(item.get("status")).lower() == "failed"
                    or (action in {"run_tests", "run_linter"} and _infer_test_failure(obs, rc))
                )
                result.steps.append(
                    DiagnosedStep(
                        action=action,
                        action_input={"command": _redact(cmd, roots=roots)} if cmd else {},
                        observation=obs or "No command output recorded.",
                        failed=failed,
                    )
                )
                continue
            if item_type == "file_change":
                changes = item.get("changes")
                patch_text = _safe_str(item.get("diff") or item.get("patch"))
                action_input: dict[str, Any] = {}
                if patch_text:
                    action_input["diff"] = _redact(patch_text, roots=roots)
                obs = _redact(
                    _safe_str(changes) if changes else "File change recorded.", roots=roots
                )
                result.steps.append(
                    DiagnosedStep(
                        action="edit_file",
                        action_input=action_input,
                        observation=obs,
                        failed=_safe_str(item.get("status")).lower() == "failed",
                    )
                )
                continue
            if item_type in {"agent_message", "message"}:
                msg_text = _redact(
                    _safe_str(item.get("text") or item.get("content")), roots=roots
                ).strip()
                if msg_text:
                    result.final_answer = msg_text
                continue
            if item_type in {"reasoning", "todo_list"}:
                continue
            result.unknown_entries += 1
            result.steps.append(
                DiagnosedStep(
                    action="unknown",
                    observation="Unrecognized Codex item type (degraded to unknown).",
                    failed=False,
                    known=False,
                )
            )
            continue

        # Codex rollout / Responses API 格式：function_call / function_call_output / message
        inner_type = _safe_str(payload.get("type")).strip().lower()
        if inner_type in {"function_call", "local_shell_call", "custom_tool_call"}:
            tool_name = _safe_str(payload.get("name") or inner_type)
            arguments = _parse_json_object(
                payload.get("arguments") or payload.get("action") or payload.get("input")
            )
            action, known = _map_codex_tool(tool_name, arguments)
            sanitized_input: dict[str, Any] = {}
            cmd_val = arguments.get("command") or arguments.get("cmd")
            if isinstance(cmd_val, list):
                cmd_val = " ".join(_safe_str(part) for part in cmd_val)
            if isinstance(cmd_val, str) and cmd_val:
                sanitized_input["command"] = _redact(cmd_val, roots=roots)
                if action == "run_shell":
                    action = _classify_shell_action(cmd_val)
            patch_val = arguments.get("patch") or arguments.get("diff") or arguments.get("raw")
            if action == "edit_file" and isinstance(patch_val, str) and patch_val.strip():
                sanitized_input["diff"] = _redact(patch_val, roots=roots)
            step = DiagnosedStep(
                action=action,
                action_input=sanitized_input,
                observation=(
                    "Tool output not recorded in log."
                    if known
                    else "Unrecognized Codex tool (degraded to unknown)."
                ),
                failed=False,
                known=known,
            )
            if not known:
                result.unknown_entries += 1
            call_id = _safe_str(payload.get("call_id") or payload.get("id"))
            if call_id:
                pending_calls[call_id] = len(result.steps)
            result.steps.append(step)
            continue

        if inner_type in {"function_call_output", "custom_tool_call_output"}:
            call_id = _safe_str(payload.get("call_id"))
            raw_output = _safe_str(payload.get("output"))
            obs = _redact(raw_output, roots=roots)
            failed = _infer_test_failure(obs)
            if call_id and call_id in pending_calls:
                step = result.steps[pending_calls[call_id]]
                step.observation = obs or "No tool output recorded."
                step.failed = failed
            else:
                result.unknown_entries += 1
                result.steps.append(
                    DiagnosedStep(
                        action="unknown",
                        observation=obs or "Unmatched function_call_output.",
                        failed=failed,
                        known=False,
                    )
                )
            continue

        if inner_type == "message":
            role = _safe_str(payload.get("role")).lower()
            msg_text = _redact(_flatten_content_blocks(payload.get("content")), roots=roots).strip()
            if role == "user" and msg_text and not result.task:
                result.task = msg_text[:500]
            elif role == "assistant" and msg_text:
                result.final_answer = msg_text
            continue

        if rec_type in {
            "thread.started",
            "turn.started",
            "turn.completed",
            "session_meta",
            "event_msg",
        }:
            if rec_type == "event_msg" and _safe_str(payload.get("type")).lower() == "user_message":
                user_msg = _redact(_safe_str(payload.get("message")), roots=roots).strip()
                if user_msg and not result.task:
                    result.task = user_msg[:500]
            continue

        result.unknown_entries += 1

    if any(step.failed for step in result.steps):
        result.status = "failed"
    elif result.final_answer:
        result.status = "success"
    else:
        result.status = "unknown"
    return result


def parse_generic_log(text: str, *, roots: list[str]) -> ExternalParseResult:
    """自动识别并解析通用 JSONL 或纯文本日志，永不因未知格式崩溃。"""
    lines = [line for line in text.split("\n") if line.strip()]
    parsed_dicts: list[dict[str, Any]] = []
    for line in lines[:20]:
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                parsed_dicts.append(obj)
        except json.JSONDecodeError:
            continue

    # 自动嗅探 Claude Code / Codex 格式
    if any(
        isinstance(obj.get("message"), dict) and obj.get("type") in {"user", "assistant", "summary"}
        for obj in parsed_dicts
    ):
        return parse_claude_log(text, roots=roots)
    if any(
        isinstance(obj.get("item"), dict)
        or obj.get("type") in {"response_item", "function_call", "item.completed", "session_meta"}
        for obj in parsed_dicts
    ):
        return parse_codex_log(text, roots=roots)

    # 通用 JSONL
    if parsed_dicts:
        result = ExternalParseResult(source_kind="generic-jsonl")
        for line in lines:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                result.unknown_entries += 1
                continue
            if not isinstance(obj, dict):
                result.unknown_entries += 1
                continue
            action_raw = _safe_str(obj.get("action") or obj.get("tool") or obj.get("name"))
            obs_raw = _safe_str(
                obj.get("observation") or obj.get("output") or obj.get("stderr") or obj.get("error")
            )
            cmd_raw = _safe_str(obj.get("command") or obj.get("cmd"))
            if action_raw:
                action, known = _map_claude_tool(action_raw, obj)
                if not known:
                    action, known = _map_codex_tool(action_raw, obj)
            elif cmd_raw:
                action, known = _classify_shell_action(cmd_raw), True
            else:
                action, known = "unknown", False
            if not known:
                result.unknown_entries += 1
            exit_code = obj.get("exit_code", obj.get("returncode"))
            rc = (
                exit_code
                if isinstance(exit_code, int) and not isinstance(exit_code, bool)
                else None
            )
            obs = _ensure_returncode_line(_redact(obs_raw, roots=roots), rc)
            failed = bool(obj.get("failed") or obj.get("is_error")) or _infer_test_failure(obs, rc)
            result.steps.append(
                DiagnosedStep(
                    action=action,
                    action_input={"command": _redact(cmd_raw, roots=roots)} if cmd_raw else {},
                    observation=obs or "No output recorded.",
                    failed=failed,
                    known=known,
                )
            )
        result.status = "failed" if any(s.failed for s in result.steps) else "unknown"
        return result

    # 纯文本日志兜底（例如 pytest / traceback / 终端输出）
    redacted = _redact(text, roots=roots)
    failed = _infer_test_failure(redacted)
    action = (
        "run_tests"
        if (
            _TEST_CMD_RE.search(redacted)
            or _PASS_TEXT_RE.search(redacted)
            or "AssertionError" in redacted
        )
        else "run_shell"
    )
    return ExternalParseResult(
        source_kind="generic-jsonl",
        status="failed" if failed else "success" if _PASS_TEXT_RE.search(redacted) else "unknown",
        steps=[
            DiagnosedStep(
                action=action,
                observation=redacted or "Empty log file.",
                failed=failed,
            )
        ],
    )


def capture_git_diff(workspace: Path) -> tuple[str, str, list[str]]:
    """采集工作区 git diff 与变更文件摘要；非 Git 目录时返回空而不崩溃。"""
    warnings: list[str] = []
    try:
        inside = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=workspace,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return ("", "", [f"Git unavailable: {exc}"])

    if inside.returncode != 0 or inside.stdout.strip().lower() != "true":
        return ("", "", ["Workspace is not a Git repository; skipped git diff."])

    has_head = (
        subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        ).returncode
        == 0
    )
    diff_args = ["git", "diff", "HEAD"] if has_head else ["git", "diff"]
    stat_args = ["git", "status", "--short"]
    diff_proc = subprocess.run(
        diff_args,
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    stat_proc = subprocess.run(
        stat_args,
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
    )
    if diff_proc.returncode != 0:
        warnings.append(f"git diff returned exit code {diff_proc.returncode}.")
    return (diff_proc.stdout.strip(), stat_proc.stdout.strip(), warnings)


def run_local_check(
    workspace: Path, *, command: str | None = None, run_pytest: bool = False
) -> DiagnosedStep:
    """在本地工作区显式运行 pytest 或指定验证命令，采集退出码与输出。"""
    if run_pytest:
        cmd_list = [sys.executable, "-m", "pytest"]
        action = "run_tests"
        display_cmd = "python -m pytest"
        proc = subprocess.run(
            cmd_list,
            cwd=workspace,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
    else:
        assert command is not None
        action = _classify_shell_action(command)
        display_cmd = command
        proc = subprocess.run(
            command,
            cwd=workspace,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
    combined = "\n".join(part for part in (proc.stdout.strip(), proc.stderr.strip()) if part)
    roots = [str(Path.home()), str(workspace.resolve())]
    redacted_output = _ensure_returncode_line(_redact(combined, roots=roots), proc.returncode)
    return DiagnosedStep(
        action=action,
        action_input={"command": _redact(display_cmd, roots=roots)},
        observation=redacted_output,
        failed=proc.returncode != 0,
    )


def build_diagnostic_entries(
    *,
    workspace: Path,
    include_git: bool = True,
    pytest_log: Path | None = None,
    run_pytest: bool = False,
    command: str | None = None,
    claude_log: Path | None = None,
    codex_log: Path | None = None,
    generic_log: Path | None = None,
    task: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """将本地工作区证据与外部日志组装成标准 append-only DM-Code-Agent 会话条目。"""
    workspace_resolved = workspace.resolve()
    roots = [str(Path.home()), str(workspace_resolved)]
    steps: list[DiagnosedStep] = []
    warnings: list[str] = []
    sources: list[str] = []
    unknown_entries = 0
    inferred_task = ""
    inferred_answer = ""
    external_status = "unknown"

    if claude_log is not None:
        parsed = parse_claude_log(
            claude_log.read_text(encoding="utf-8", errors="replace"), roots=roots
        )
        steps.extend(parsed.steps)
        warnings.extend(parsed.warnings)
        unknown_entries += parsed.unknown_entries
        sources.append("claude-code")
        inferred_task = inferred_task or parsed.task
        inferred_answer = parsed.final_answer or inferred_answer
        external_status = parsed.status

    if codex_log is not None:
        parsed = parse_codex_log(
            codex_log.read_text(encoding="utf-8", errors="replace"), roots=roots
        )
        steps.extend(parsed.steps)
        warnings.extend(parsed.warnings)
        unknown_entries += parsed.unknown_entries
        sources.append("codex")
        inferred_task = inferred_task or parsed.task
        inferred_answer = parsed.final_answer or inferred_answer
        external_status = parsed.status

    if generic_log is not None:
        parsed = parse_generic_log(
            generic_log.read_text(encoding="utf-8", errors="replace"), roots=roots
        )
        steps.extend(parsed.steps)
        warnings.extend(parsed.warnings)
        unknown_entries += parsed.unknown_entries
        sources.append(parsed.source_kind)
        inferred_task = inferred_task or parsed.task
        inferred_answer = parsed.final_answer or inferred_answer
        external_status = parsed.status

    if include_git:
        diff_text, status_short, git_warnings = capture_git_diff(workspace_resolved)
        warnings.extend(git_warnings)
        if diff_text or status_short:
            sources.append("local-git")
            summary_obs = _redact(
                status_short or "Working tree diff captured.",
                roots=roots,
            )
            steps.append(
                DiagnosedStep(
                    action="git_diff",
                    action_input={"diff": _redact(diff_text or status_short, roots=roots)},
                    observation=summary_obs,
                    failed=False,
                )
            )

    if pytest_log is not None:
        raw_pytest = pytest_log.read_text(encoding="utf-8", errors="replace")
        redacted_pytest = _redact(raw_pytest, roots=roots)
        failed = _infer_test_failure(redacted_pytest)
        if failed:
            redacted_pytest = _ensure_returncode_line(redacted_pytest, 1)
        elif _PASS_TEXT_RE.search(redacted_pytest):
            redacted_pytest = _ensure_returncode_line(redacted_pytest, 0)
        sources.append("local-git")
        steps.append(
            DiagnosedStep(
                action="run_tests",
                action_input={"source": pytest_log.name},
                observation=redacted_pytest or "Empty pytest log.",
                failed=failed,
            )
        )

    if run_pytest:
        sources.append("local-git")
        steps.append(run_local_check(workspace_resolved, run_pytest=True))

    if command:
        sources.append("local-git")
        steps.append(run_local_check(workspace_resolved, command=command))

    unique_sources = list(dict.fromkeys(sources))
    if not unique_sources:
        external_source = "local-git"
    elif len(unique_sources) == 1:
        external_source = unique_sources[0]
    else:
        external_source = "mixed"

    # 根据步骤证据确定最终状态：绝不伪造成功
    has_failed_step = any(step.failed for step in steps)
    has_passed_check = any(
        step.action in {"run_tests", "run_linter", "run_python"} and not step.failed
        for step in steps
    )
    if has_failed_step:
        final_status = "failed"
    elif external_status in {"success", "failed"}:
        final_status = external_status
    elif has_passed_check:
        final_status = "success"
    elif steps:
        # 有修改或执行记录但无验证，按"claimed/unverified"还是"unknown"？保留 unknown 或 success 取决于是否有外部结论
        final_status = "unknown"
    else:
        final_status = "unknown"

    run_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    entries: list[dict[str, Any]] = []
    seq = 0
    parent_id = ""

    def append(event: str, payload: dict[str, Any]) -> None:
        nonlocal seq, parent_id
        seq += 1
        entry_id = new_entry_id(run_id, seq)
        entries.append(
            {
                "id": entry_id,
                "parent_id": parent_id,
                "timestamp": now,
                "run_id": run_id,
                "event": event,
                "payload": payload,
            }
        )
        parent_id = entry_id

    append(
        "runtime",
        {
            "provider": "external",
            "model": external_source,
            "external_source": external_source,
        },
    )
    task_label = _redact(
        task or inferred_task or f"External workspace diagnosis ({external_source})",
        roots=roots,
    )
    append(
        "run_start",
        {
            "schema_version": TRACE_SCHEMA_VERSION,
            "task": task_label,
            "cwd": "[local path]",
            "metadata": {
                "external_source": external_source,
                "unknown_entries": unknown_entries,
            },
        },
    )
    for index, step in enumerate(steps, 1):
        append(
            "tool_call",
            {
                "step_number": index,
                "action": step.action,
                "action_input": step.action_input,
                "observation": step.observation,
                "failed": step.failed,
            },
        )
        append(
            "step",
            {
                "step_number": index,
                "action": step.action,
                "action_input": step.action_input,
                "observation": step.observation,
            },
        )
    if inferred_answer:
        append(
            "step",
            {
                "step_number": len(steps) + 1,
                "action": "finish",
                "action_input": {},
                "observation": "<finished>",
            },
        )
    append(
        "run_end",
        {
            "status": final_status,
            "final_answer": inferred_answer,
            "duration_seconds": None,
            "metadata": {
                "external_source": external_source,
                "unknown_entries": unknown_entries,
            },
        },
    )
    normalized = normalize_entries(entries)
    analysis = analyze_events(normalized)
    meta = {
        "external_source": external_source,
        "sources": unique_sources,
        "step_count": len(steps),
        "unknown_entries": unknown_entries,
        "warnings": warnings,
        "analysis": analysis,
    }
    return (normalized, meta)


def save_diagnostic_trace(
    entries: list[dict[str, Any]],
    output: Path,
    *,
    force: bool = False,
    protected_paths: tuple[Path, ...] = (),
) -> Path:
    """将归一化后的诊断条目保存为 append-only JSONL 文件。"""
    resolved_output = output.resolve()
    for protected in protected_paths:
        if protected.resolve() == resolved_output or (
            output.exists() and protected.exists() and protected.samefile(output)
        ):
            raise ValueError("The trace output must not overwrite an input log file.")
    if output.exists() and not force:
        raise ValueError("Trace output already exists. Choose a new path or use --force.")
    output.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries)
    mode = "w" if force else "x"
    with output.open(mode, encoding="utf-8", newline="\n") as handle:
        handle.write(body)
    return output


def save_diagnostic_html(
    entries: list[dict[str, Any]],
    output: Path,
    *,
    source_name: str = "external-diagnosis",
    include_content: bool = False,
    force: bool = False,
    protected_paths: tuple[Path, ...] = (),
) -> Path:
    """从诊断条目生成独立 HTML 报告；默认 summary-only，绝不覆盖输入文件。"""
    page = export_session_report(
        entries,
        source_name=source_name,
        include_content=include_content,
        demo=False,
    )
    return write_html_report(output, page, force=force, protected_paths=protected_paths)
