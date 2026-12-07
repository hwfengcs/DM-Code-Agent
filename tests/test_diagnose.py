"""Tests for dm-agent-trace diagnose (local git/pytest + Claude Code/Codex plugin mode)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from dm_agent.tracing.cli import main
from dm_agent.tracing.diagnose import (
    build_diagnostic_entries,
    parse_claude_log,
    parse_codex_log,
    parse_generic_log,
)
from dm_agent.tracing.writer import load_trace_events


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    subprocess.run(["git", "add", "calc.py"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "initial"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    # Introduce a working-tree modification
    (repo / "calc.py").write_text("def add(a, b):\n    return a * b\n", encoding="utf-8")


def test_diagnose_local_git_diff_and_pytest_log_respects_privacy_boundary(
    tmp_path: Path, capsys: Any
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    pytest_log = tmp_path / "pytest_fail.txt"
    pytest_log.write_text(
        "Traceback (most recent call last):\n"
        f'  File "{repo / "test_calc.py"}", line 4, in test_add\n'
        "    assert add(2, 3) == 5\n"
        "AssertionError: assert 6 == 5\n"
        "API_KEY=sk-proj-secret1234567890abcdef\n"
        "FAILED test_calc.py::test_add - AssertionError: assert 6 == 5\n",
        encoding="utf-8",
    )

    summary_html = tmp_path / "summary.html"
    assert (
        main(
            [
                "diagnose",
                "--workspace",
                str(repo),
                "--pytest-log",
                str(pytest_log),
                "--output",
                str(summary_html),
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "Exporting structure only" in out
    summary_text = summary_html.read_text(encoding="utf-8")
    assert "Summary only" in summary_text
    assert "Diagnostic summary" in summary_text
    assert "return a * b" not in summary_text
    assert "AssertionError" not in summary_text
    assert "sk-proj-secret1234567890abcdef" not in summary_text

    content_html = tmp_path / "content.html"
    trace_out = tmp_path / "derived.jsonl"
    assert (
        main(
            [
                "diagnose",
                "--workspace",
                str(repo),
                "--pytest-log",
                str(pytest_log),
                "--output",
                str(content_html),
                "--trace-output",
                str(trace_out),
                "--include-content",
            ]
        )
        == 0
    )
    content_text = content_html.read_text(encoding="utf-8")
    assert "Git diff" in content_text
    assert "return a * b" in content_text
    assert "First failure evidence" in content_text
    assert "AssertionError" in content_text
    assert "log-err" in content_text
    assert "sk-proj-secret1234567890abcdef" not in content_text
    assert str(repo) not in content_text

    # Derived JSONL trace must be loadable and analyzable by existing trace tools.
    events = load_trace_events(trace_out)
    assert any(e["event"] == "run_start" for e in events)
    assert main(["analyze", str(trace_out)]) == 0
    analyze_out = capsys.readouterr().out
    assert "Primary failure stage: verification" in analyze_out


def test_claude_log_parser_degrades_unknown_fields_and_redacts_secrets() -> None:
    lines = [
        json.dumps(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": "Fix retry.py using key sk-proj-topsecret1234567890",
                },
            }
        ),
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "Read",
                            "input": {"file_path": "/Users/alice/app/retry.py"},
                        },
                        {
                            "type": "tool_use",
                            "id": "toolu_2",
                            "name": "Edit",
                            "input": {
                                "file_path": "/Users/alice/app/retry.py",
                                "old_string": "attempt <= max_attempts",
                                "new_string": "attempt < max_attempts",
                            },
                        },
                        {
                            "type": "tool_use",
                            "id": "toolu_3",
                            "name": "Bash",
                            "input": {"command": "pytest -q"},
                        },
                        {
                            "type": "tool_use",
                            "id": "toolu_4",
                            "name": "FutureUnknownToolV9",
                            "input": {"opaque": [1, 2, 3]},
                        },
                        {"type": "brand_new_block_type", "payload": 42},
                    ],
                },
            }
        ),
        json.dumps(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_1",
                            "content": "def should_retry(): ...",
                            "is_error": False,
                        },
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_3",
                            "content": "FAILED test_retry.py - AssertionError\nreturncode: 1",
                            "is_error": True,
                        },
                    ],
                },
            }
        ),
        "{broken json line",
        json.dumps({"type": "totally_unknown_event", "extra": True}),
        "null",
    ]
    parsed = parse_claude_log("\n".join(lines), roots=["/Users/alice/app"])
    assert parsed.source_kind == "claude-code"
    assert "sk-proj-topsecret1234567890" not in parsed.task
    assert "[secret redacted]" in parsed.task
    assert [step.action for step in parsed.steps] == [
        "read_file",
        "edit_file",
        "run_tests",
        "unknown",
    ]
    assert parsed.steps[1].action_input["old_string"] == "attempt <= max_attempts"
    assert parsed.steps[1].action_input["new_string"] == "attempt < max_attempts"
    assert "/Users/alice" not in parsed.steps[0].action_input["path"]
    assert parsed.steps[2].failed is True
    assert parsed.steps[3].known is False
    assert parsed.unknown_entries >= 4
    assert parsed.status == "failed"


def test_codex_log_parser_supports_multiple_schema_versions_and_degrades() -> None:
    lines = [
        json.dumps(
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "Fix bug in C:\\Users\\bob\\repo"}],
                },
            }
        ),
        json.dumps(
            {
                "type": "item.completed",
                "item": {
                    "type": "file_change",
                    "diff": "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old\n+new",
                    "status": "completed",
                },
            }
        ),
        json.dumps(
            {
                "type": "item.completed",
                "item": {
                    "type": "command_execution",
                    "command": "pytest tests/test_x.py",
                    "aggregated_output": "1 failed in 0.12s\nAssertionError: boom",
                    "exit_code": 1,
                    "status": "failed",
                },
            }
        ),
        json.dumps(
            {
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "name": "unknown_codex_tool",
                    "call_id": "call_99",
                    "arguments": "not-json",
                },
            }
        ),
        json.dumps(
            {
                "type": "item.completed",
                "item": {"type": "future_item_v42", "data": "ignored"},
            }
        ),
        "malformed-line",
    ]
    parsed = parse_codex_log("\n".join(lines), roots=["C:\\Users\\bob\\repo"])
    assert parsed.source_kind == "codex"
    assert "C:\\Users\\bob" not in parsed.task
    assert [step.action for step in parsed.steps] == [
        "edit_file",
        "run_tests",
        "unknown",
        "unknown",
    ]
    assert parsed.steps[1].failed is True
    assert "returncode: 1" in parsed.steps[1].observation
    assert parsed.unknown_entries >= 3
    assert parsed.status == "failed"


def test_generic_log_auto_detects_plain_text_traceback() -> None:
    text = (
        "Traceback (most recent call last):\n"
        '  File "/home/dev/proj/app.py", line 10, in run\n'
        "    raise ValueError('bad input')\n"
        "ValueError: bad input\n"
    )
    parsed = parse_generic_log(text, roots=["/home/dev/proj"])
    assert parsed.status == "failed"
    assert len(parsed.steps) == 1
    assert parsed.steps[0].failed is True
    assert "/home/dev/proj" not in parsed.steps[0].observation


def test_diagnose_cli_runs_custom_command_and_json_output(tmp_path: Path, capsys: Any) -> None:
    cmd = f'"{sys.executable}" -c "print(\'hello check\')"'
    assert (
        main(
            [
                "diagnose",
                "--workspace",
                str(tmp_path),
                "--no-git",
                "--command",
                cmd,
                "--json",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "external_diagnosis"
    assert payload["step_count"] == 1
    assert payload["analysis"]["trace_health"]["grade"] in {"good", "warning", "risky"}


def test_diagnose_cli_rejects_missing_inputs_and_source_overwrite(
    tmp_path: Path, capsys: Any
) -> None:
    log_file = tmp_path / "claude.jsonl"
    log_file.write_text(
        '{"type":"user","message":{"role":"user","content":"hi"}}\n', encoding="utf-8"
    )

    # Missing workspace
    assert main(["diagnose", "--workspace", str(tmp_path / "missing")]) == 2
    assert "Workspace directory not found" in capsys.readouterr().err

    # Missing log file
    assert (
        main(
            ["diagnose", "--workspace", str(tmp_path), "--claude-log", str(tmp_path / "nope.jsonl")]
        )
        == 2
    )
    assert "not found" in capsys.readouterr().err

    # Refuses to overwrite input log file even with --force
    assert (
        main(
            [
                "diagnose",
                "--workspace",
                str(tmp_path),
                "--no-git",
                "--claude-log",
                str(log_file),
                "--output",
                str(log_file),
                "--force",
            ]
        )
        == 2
    )
    assert "must not overwrite" in capsys.readouterr().err

    # Existing output refused without --force, allowed with --force
    report = tmp_path / "out.html"
    assert (
        main(
            [
                "diagnose",
                "--workspace",
                str(tmp_path),
                "--no-git",
                "--claude-log",
                str(log_file),
                "--output",
                str(report),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "diagnose",
                "--workspace",
                str(tmp_path),
                "--no-git",
                "--claude-log",
                str(log_file),
                "--output",
                str(report),
            ]
        )
        == 2
    )
    assert "already exists" in capsys.readouterr().err
    assert (
        main(
            [
                "diagnose",
                "--workspace",
                str(tmp_path),
                "--no-git",
                "--claude-log",
                str(log_file),
                "--output",
                str(report),
                "--force",
            ]
        )
        == 0
    )


def test_build_diagnostic_entries_handles_non_git_workspace_gracefully(tmp_path: Path) -> None:
    entries, meta = build_diagnostic_entries(workspace=tmp_path, include_git=True)
    assert entries
    assert any("not a Git repository" in w for w in meta["warnings"])
    assert meta["analysis"]["status"] == "unknown"
