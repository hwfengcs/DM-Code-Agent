"""Generate the committed public docs/demo-report.html with zero local path leakage."""

from __future__ import annotations

import argparse
import os
import re
import tempfile
from pathlib import Path

from dm_agent.demo import run_demo

_DRIVE_PATH_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/]")
_USER_HOME_RE = re.compile(r"(?:/Users/|/home/|C:\\Users\\|C:/Users/)", re.IGNORECASE)


def assert_no_local_paths(text: str, *, extra_forbidden: tuple[str, ...] = ()) -> None:
    """Fail loudly if any local path, drive letter, or local username leaks into public output."""
    forbidden: list[str] = [str(Path.home()), str(Path.home()).replace("\\", "/")]
    for env_key in ("USERNAME", "USER", "COMPUTERNAME"):
        val = os.environ.get(env_key, "").strip()
        if len(val) >= 3:
            forbidden.append(val)
    forbidden.extend(extra_forbidden)
    for marker in forbidden:
        if marker and marker in text:
            raise ValueError(f"Detected leaked local marker in generated report: {marker!r}")
    if _DRIVE_PATH_RE.search(text):
        raise ValueError("Detected Windows drive path in generated report.")
    if _USER_HOME_RE.search(text):
        raise ValueError("Detected user home directory path in generated report.")


def generate_demo_report(output: Path) -> Path:
    with tempfile.TemporaryDirectory(prefix="dm-demo-report-") as tmp:
        demo_dir = Path(tmp) / "demo-run"
        manifest = run_demo(demo_dir)
        report_html = (demo_dir / manifest["report"]).read_text(encoding="utf-8")
        assert_no_local_paths(
            report_html,
            extra_forbidden=(str(demo_dir), str(demo_dir).replace("\\", "/")),
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report_html, encoding="utf-8", newline="\n")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/demo-report.html"),
        help="Destination HTML path (default: docs/demo-report.html).",
    )
    args = parser.parse_args()
    written = generate_demo_report(args.output)
    print(f"Public demo report written and verified clean: {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
