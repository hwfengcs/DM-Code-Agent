"""Command-line parsing and dispatch for DM-Code-Agent trace tools."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .analysis import analyze_events, analyze_trace_directory
from .diagnose import (
    build_diagnostic_entries,
    save_diagnostic_html,
    save_diagnostic_trace,
)
from .export_html import save_session_report
from .fork import _fork, fork_session
from .render import _analyze, _analyze_dir, _diff, _view, render_trace_directory_markdown
from .replay import _replay, replay_tools
from .summary import diff_events, select_run, summarize_events
from .writer import load_trace_events

__all__ = [
    "analyze_events",
    "analyze_trace_directory",
    "diff_events",
    "fork_session",
    "main",
    "parse_args",
    "render_trace_directory_markdown",
    "replay_tools",
    "summarize_events",
]


def parse_args(argv: Any = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inspect or replay DM-Code-Agent JSONL traces.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    view_parser = subparsers.add_parser("view", help="Print a human-readable trace summary.")
    view_parser.add_argument("trace", type=Path, help="Path to a JSONL trace file.")
    view_parser.add_argument("--json", action="store_true", help="Print a JSON summary.")
    view_parser.add_argument("--raw", action="store_true", help="Print raw trace events.")
    view_parser.add_argument(
        "--run-index", type=int, default=-1, help="Run segment index (zero-based; default: latest)."
    )

    export_parser = subparsers.add_parser(
        "export", help="Write a standalone HTML run report; content is omitted by default."
    )
    export_parser.add_argument("session", type=Path, help="Path to a JSONL session/trace file.")
    export_parser.add_argument("--output", required=True, type=Path, help="Destination HTML file.")
    export_parser.add_argument(
        "--include-content",
        action="store_true",
        help="Include redacted task, answer and tool excerpts. Review locally before sharing.",
    )
    export_parser.add_argument(
        "--force", action="store_true", help="Replace an existing output; never the source session."
    )

    replay_parser = subparsers.add_parser("replay", help="Replay a trace timeline.")
    replay_parser.add_argument("trace", type=Path, help="Path to a JSONL trace file.")
    replay_parser.add_argument(
        "--execute-tools",
        action="store_true",
        help=("Re-execute recorded tool calls in the selected workspace. This can modify files."),
    )
    replay_parser.add_argument(
        "--allow-shell",
        action="store_true",
        help="Allow run_python/run_shell/run_tests/run_linter during --execute-tools replay.",
    )
    replay_parser.add_argument(
        "--workspace",
        type=Path,
        help="Workspace for tool replay. Defaults to the current directory.",
    )
    replay_parser.add_argument("--json", action="store_true", help="Print replay result as JSON.")

    analyze_parser = subparsers.add_parser(
        "analyze",
        help="Analyze failure stage, recovery, and verification gaps in one trace.",
    )
    analyze_parser.add_argument("trace", type=Path, help="Path to a JSONL trace file.")
    analyze_parser.add_argument("--json", action="store_true", help="Print analysis as JSON.")
    analyze_parser.add_argument(
        "--run-index", type=int, default=-1, help="Run segment index (zero-based; default: latest)."
    )

    analyze_dir_parser = subparsers.add_parser(
        "analyze-dir",
        help="Analyze all trace files in a directory and print aggregate counts.",
    )
    analyze_dir_parser.add_argument("directory", type=Path, help="Directory containing traces.")
    analyze_dir_parser.add_argument(
        "--pattern",
        default="*.jsonl",
        help="Glob pattern relative to the directory. Default: *.jsonl.",
    )
    analyze_dir_parser.add_argument("--json", action="store_true", help="Print analysis as JSON.")
    analyze_dir_parser.add_argument(
        "--markdown",
        type=Path,
        help="Write a shareable Markdown summary without raw trace contents.",
    )

    diff_parser = subparsers.add_parser("diff", help="Compare two trace timelines.")
    diff_parser.add_argument("base_trace", type=Path, help="Baseline JSONL trace file.")
    diff_parser.add_argument("candidate_trace", type=Path, help="Candidate JSONL trace file.")
    diff_parser.add_argument("--json", action="store_true", help="Print diff result as JSON.")

    fork_parser = subparsers.add_parser(
        "fork",
        help="Branch a new session file from one entry of an existing session.",
    )
    fork_parser.add_argument("session", type=Path, help="Path to a JSONL session/trace file.")
    fork_parser.add_argument(
        "--at",
        required=True,
        metavar="ENTRY_ID",
        help="Entry to fork at (exact id or a unique prefix). Entries after it are dropped.",
    )
    fork_parser.add_argument(
        "--output",
        type=Path,
        help="Destination file. Defaults to <session>.fork-<entry-id>.jsonl next to the source.",
    )
    fork_parser.add_argument("--json", action="store_true", help="Print fork result as JSON.")

    diagnose_parser = subparsers.add_parser(
        "diagnose",
        help=(
            "Diagnose local git diff, pytest output, or external Claude Code / Codex logs "
            "and optionally export a standalone HTML report."
        ),
    )
    diagnose_parser.add_argument(
        "--workspace",
        type=Path,
        default=Path("."),
        help="Workspace directory for git diff and local checks (default: current directory).",
    )
    diagnose_parser.add_argument(
        "--no-git",
        action="store_true",
        help="Skip capturing local git diff from the workspace.",
    )
    diagnose_parser.add_argument(
        "--pytest-log",
        type=Path,
        help="Path to an existing pytest or unittest output log file.",
    )
    diagnose_parser.add_argument(
        "--run-pytest",
        action="store_true",
        help="Run 'python -m pytest' in --workspace and attach its exit code and output.",
    )
    diagnose_parser.add_argument(
        "--command",
        dest="check_command",
        type=str,
        help="Run a local verification shell command in --workspace and attach its output.",
    )
    diagnose_parser.add_argument(
        "--claude-log",
        type=Path,
        help="Import a Claude Code JSONL session log (unknown fields degrade safely).",
    )
    diagnose_parser.add_argument(
        "--codex-log",
        type=Path,
        help="Import a Codex CLI JSONL log (unknown fields degrade safely).",
    )
    diagnose_parser.add_argument(
        "--log",
        type=Path,
        help="Import a generic external agent JSONL or plain-text log (auto-detected).",
    )
    diagnose_parser.add_argument(
        "--task",
        type=str,
        help="Optional short task label for the diagnosed run.",
    )
    diagnose_parser.add_argument(
        "--output",
        type=Path,
        help="Destination standalone HTML diagnostic report (structure-only by default).",
    )
    diagnose_parser.add_argument(
        "--trace-output",
        type=Path,
        help="Optional destination for the normalized append-only JSONL trace.",
    )
    diagnose_parser.add_argument(
        "--include-content",
        action="store_true",
        help="Include redacted diff, task and log excerpts in the HTML report. Review before sharing.",
    )
    diagnose_parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing --output or --trace-output; never overwrites input logs.",
    )
    diagnose_parser.add_argument(
        "--json",
        action="store_true",
        help="Print diagnostic summary as JSON.",
    )
    return parser.parse_args(argv)


def main(argv: Any = None) -> int:
    args = parse_args(argv)

    if args.command == "export":
        if args.include_content:
            print(
                "Including task, answer and tool excerpts with pattern-based redaction. "
                "Review the HTML locally before sharing; private details may remain."
            )
        else:
            print(
                "Exporting structure only; task, answer, code, paths and tool output are omitted."
            )
        try:
            output = save_session_report(
                args.session, args.output, include_content=args.include_content, force=args.force
            )
        except (OSError, ValueError) as exc:
            print(f"Cannot export session: {exc}", file=sys.stderr)
            return 2
        print(f"HTML report written: {output}")
        return 0
    if args.command == "view":
        events = _load_trace_for_cli(args.trace)
        if events is None:
            return 2
        if args.run_index != -1:
            try:
                events = select_run(events, args.run_index)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2
        return _view(events, as_json=args.json, raw=args.raw)
    if args.command == "replay":
        events = _load_trace_for_cli(args.trace)
        if events is None:
            return 2
        return _replay(
            events,
            execute_tools=args.execute_tools,
            allow_shell=args.allow_shell,
            workspace=args.workspace,
            as_json=args.json,
        )
    if args.command == "analyze":
        events = _load_trace_for_cli(args.trace)
        if events is None:
            return 2
        if args.run_index != -1:
            try:
                events = select_run(events, args.run_index)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2
        return _analyze(events, as_json=args.json)
    if args.command == "analyze-dir":
        if not args.directory.is_dir():
            # 路径写错时不能报出一份"0 条 trace、一切健康"的空汇总并返回 0。
            print(f"Trace directory not found: {args.directory}", file=sys.stderr)
            return 2
        return _analyze_dir(
            args.directory,
            pattern=args.pattern,
            as_json=args.json,
            markdown_path=args.markdown,
        )
    if args.command == "diff":
        base_events = _load_trace_for_cli(args.base_trace)
        candidate_events = _load_trace_for_cli(args.candidate_trace)
        if base_events is None or candidate_events is None:
            return 2
        return _diff(base_events, candidate_events, as_json=args.json)
    if args.command == "fork":
        events = _load_trace_for_cli(args.session)
        if events is None:
            return 2
        return _fork(
            events,
            source=args.session,
            at=args.at,
            output=args.output,
            as_json=args.json,
        )
    if args.command == "diagnose":
        return _run_diagnose(args)
    return 2


def _run_diagnose(args: argparse.Namespace) -> int:
    if not args.workspace.is_dir():
        print(f"Workspace directory not found: {args.workspace}", file=sys.stderr)
        return 2
    input_logs: list[Path] = []
    for flag, path in (
        ("--pytest-log", args.pytest_log),
        ("--claude-log", args.claude_log),
        ("--codex-log", args.codex_log),
        ("--log", args.log),
    ):
        if path is not None:
            if not path.is_file():
                print(f"Input file for {flag} not found: {path}", file=sys.stderr)
                return 2
            input_logs.append(path)

    protected = tuple(input_logs)
    try:
        entries, meta = build_diagnostic_entries(
            workspace=args.workspace,
            include_git=not args.no_git,
            pytest_log=args.pytest_log,
            run_pytest=args.run_pytest,
            command=args.check_command,
            claude_log=args.claude_log,
            codex_log=args.codex_log,
            generic_log=args.log,
            task=args.task,
        )
        trace_written: Path | None = None
        if args.trace_output is not None:
            trace_written = save_diagnostic_trace(
                entries, args.trace_output, force=args.force, protected_paths=protected
            )
        html_written: Path | None = None
        if args.output is not None:
            source_label = input_logs[0].name if input_logs else args.workspace.resolve().name
            html_written = save_diagnostic_html(
                entries,
                args.output,
                source_name=source_label,
                include_content=args.include_content,
                force=args.force,
                protected_paths=protected,
            )
    except (OSError, ValueError) as exc:
        print(f"Cannot diagnose workspace: {exc}", file=sys.stderr)
        return 2

    analysis = meta["analysis"]
    if args.json:
        payload = {
            "mode": "external_diagnosis",
            "external_source": meta["external_source"],
            "sources": meta["sources"],
            "step_count": meta["step_count"],
            "unknown_entries": meta["unknown_entries"],
            "warnings": meta["warnings"],
            "html_report": str(html_written) if html_written is not None else None,
            "trace_output": str(trace_written) if trace_written is not None else None,
            "include_content": bool(args.include_content),
            "analysis": analysis,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    health = analysis["trace_health"]
    verification = analysis["verification"]
    recovery = analysis["recovery"]
    print("External run diagnosis")
    print(f"Source: {meta['external_source']}")
    print(f"Status: {analysis.get('status', 'unknown')}")
    print(f"Steps recorded: {meta['step_count']}")
    print(f"Primary failure stage: {analysis['primary_failure_stage']}")
    print(f"Final failure stage: {analysis['final_failure_stage']}")
    print(
        "Verification: "
        f"actions={verification['count']}, "
        f"before_finish={str(verification['before_finish']).lower()}, "
        f"gap={str(verification['gap']).lower()}"
    )
    print(
        "Recovery: "
        f"failures={recovery['failure_event_count']}, "
        f"recovered={str(recovery['recovered']).lower()}"
    )
    print(f"Health: {health['grade']} ({health['score']:.2f})")
    if meta["unknown_entries"]:
        print(f"Unknown / degraded entries: {meta['unknown_entries']}")
    if health["issues"]:
        print("Issues:")
        for issue in health["issues"]:
            print(f"- {issue}")
    if meta["warnings"]:
        print("Notes:")
        for warning in meta["warnings"]:
            print(f"- {warning}")
    if trace_written is not None:
        print(f"Normalized trace written: {trace_written}")
    if html_written is not None:
        if args.include_content:
            print(
                "Including redacted diff, task and tool excerpts. "
                "Review the HTML locally before sharing; private details may remain."
            )
        else:
            print(
                "Exporting structure only; task, answer, code, paths and tool output are omitted. "
                "Re-run with --include-content to embed redacted diff and log excerpts."
            )
        print(f"HTML report written: {html_written}")
    return 0


def _load_trace_for_cli(path: Path) -> list[dict[str, Any]] | None:
    try:
        return load_trace_events(path)
    except FileNotFoundError:
        print(f"Trace not found: {path}", file=sys.stderr)
        return None
    except ValueError as exc:
        print(f"Invalid trace JSONL: {exc}", file=sys.stderr)
        return None
    except OSError as exc:
        print(f"Cannot read trace: {exc}", file=sys.stderr)
        return None


if __name__ == "__main__":
    raise SystemExit(main())
