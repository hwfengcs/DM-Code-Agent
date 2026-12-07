"""Capture high-resolution (1440px @ 2x) README screenshots of the HTML report and terminal demo.

Uses locally installed Chrome/Chromium/Edge in headless mode (zero extra Python/Node deps).
All captured terminal output is produced by running the real CLI commands and normalizing
paths to clean relative paths before rendering, verified against local path leakage.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from dm_agent.demo import run_demo

ROOT = Path(__file__).resolve().parents[1]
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
            raise ValueError(f"Detected leaked local marker in generated asset: {marker!r}")
    if _DRIVE_PATH_RE.search(text):
        raise ValueError("Detected Windows drive path in generated asset.")
    if _USER_HOME_RE.search(text):
        raise ValueError("Detected user home directory path in generated asset.")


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


def find_browser(explicit: str | None = None) -> Path:
    """Locate a local Chromium-based browser executable."""
    if explicit:
        candidate = Path(explicit)
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"Browser not found at --browser path: {candidate}")

    env_browser = os.environ.get("DM_SCREENSHOT_BROWSER", "").strip()
    if env_browser and Path(env_browser).is_file():
        return Path(env_browser)

    candidates: list[Path] = []
    if sys.platform == "win32":
        for base in (
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("PROGRAMFILES(X86)", ""),
            os.environ.get("LOCALAPPDATA", ""),
        ):
            if not base:
                continue
            candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
            candidates.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    elif sys.platform == "darwin":
        candidates.extend(
            [
                Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
            ]
        )
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))

    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        "No local Chrome, Chromium, or Edge binary found. Install Chrome/Edge or pass "
        "--browser /path/to/chrome."
    )


def read_png_size(path: Path) -> tuple[int, int]:
    """Read (width, height) from a PNG IHDR header without third-party dependencies."""
    header = path.read_bytes()[:24]
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a valid PNG image: {path}")
    width, height = struct.unpack(">II", header[16:24])
    return (int(width), int(height))


def capture_html_png(
    browser: Path,
    html_file: Path,
    output_png: Path,
    *,
    width: int = 1440,
    height: int = 1280,
    scale: int = 2,
) -> tuple[int, int]:
    """Render a local HTML file to a crisp high-DPI PNG via headless Chromium."""
    output_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        f"--force-device-scale-factor={scale}",
        f"--window-size={width},{height}",
        f"--screenshot={output_png.resolve()}",
        html_file.resolve().as_uri(),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    if proc.returncode != 0 or not output_png.is_file() or output_png.stat().st_size == 0:
        raise RuntimeError(
            f"Browser screenshot failed (exit {proc.returncode}): {proc.stderr.strip()}"
        )
    return read_png_size(output_png)


def _sanitize_cli_output(text: str, *, tmp_root: Path) -> str:
    """Replace temporary absolute directories with clean relative demo paths."""
    resolved = str(tmp_root.resolve())
    for raw in (
        resolved,
        resolved.replace("\\", "/"),
        str(tmp_root),
        str(tmp_root).replace("\\", "/"),
    ):
        text = text.replace(raw + "\\", "./")
        text = text.replace(raw + "/", "./")
        text = text.replace(raw, ".")
    text = text.replace("\\", "/")
    # Normalize any remaining quoted relative path cleanly
    text = re.sub(r"\./demo-run/", "demo-run/", text)
    text = re.sub(r"\./demo-run\b", "demo-run", text)
    text = re.sub(r"\./diagnosis\.html", "diagnosis.html", text)
    assert_no_local_paths(text)
    return text.strip()


def _run_real_cli_transcript() -> tuple[str, str]:
    """Run real dm-agent-demo and dm-agent-trace diagnose commands and return sanitized outputs."""
    with tempfile.TemporaryDirectory(prefix="dm-term-capture-") as tmp:
        tmp_path = Path(tmp)
        demo_proc = subprocess.run(
            [sys.executable, "-m", "dm_agent.demo", "--output", str(tmp_path / "demo-run")],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=True,
        )
        diag_proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "dm_agent.tracing.cli",
                "diagnose",
                "--no-git",
                "--pytest-log",
                str(ROOT / "docs" / "case-studies" / "failure-classification" / "before.txt"),
                "--output",
                str(tmp_path / "diagnosis.html"),
                "--include-content",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=True,
        )
        demo_out = _sanitize_cli_output(demo_proc.stdout, tmp_root=tmp_path)
        diag_out = _sanitize_cli_output(diag_proc.stdout, tmp_root=tmp_path)
        return (demo_out, diag_out)


def _colorize_terminal_lines(text: str) -> str:
    rendered: list[str] = []
    for line in text.splitlines():
        escaped = html.escape(line)
        if "risky" in line or "final_failure:" in line or "verification gap" in line:
            cls = "t-warn"
        elif (
            "health=good" in line
            or "HTML report written:" in line
            or "Standalone HTML report" in line
        ):
            cls = "t-ok"
        elif line.startswith(("External run diagnosis", "Issues:")):
            cls = "t-head"
        else:
            cls = "t-line"
        rendered.append(f'<span class="{cls}">{escaped}</span>')
    return "".join(rendered)


def _render_terminal_html(demo_out: str, diag_out: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<style>
*{{box-sizing:border-box}}
body{{margin:0;padding:28px;background:#0d1117;font:14px/1.55 'Cascadia Code','JetBrains Mono','Consolas','SFMono-Regular',monospace;color:#e6edf3}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:22px;max-width:1384px;margin:auto;align-items:stretch}}
.win{{background:#161b22;border:1px solid #30363d;border-radius:14px;overflow:hidden;box-shadow:0 18px 42px rgba(0,0,0,.45)}}
.bar{{display:flex;align-items:center;gap:8px;padding:11px 16px;background:#1c2128;border-bottom:1px solid #30363d}}
.dot{{width:11px;height:11px;border-radius:50%}}
.r{{background:#ff5f56}}.y{{background:#ffbd2e}}.g{{background:#27c93f}}
.title{{margin-left:10px;color:#8b949e;font-size:12px;font-weight:600;letter-spacing:.03em}}
pre{{margin:0;padding:16px 18px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:12.8px;line-height:1.58}}
.prompt{{color:#58a6ff;font-weight:700}}.cmd{{color:#f0f6fc;font-weight:600}}
.cmd-line{{display:block;margin-bottom:10px}}
.t-line{{display:block;min-height:1.4em;color:#c9d1d9}}.t-ok{{display:block;min-height:1.4em;color:#7ee787;font-weight:600}}
.t-warn{{display:block;min-height:1.4em;color:#ffa657;font-weight:600}}.t-head{{display:block;min-height:1.4em;color:#79c0ff;font-weight:700}}
</style></head><body>
<div class="grid">
  <section class="win">
    <div class="bar"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span>
      <span class="title">1 · No-Key Demo (1 command → standalone HTML report)</span></div>
    <pre><span class="cmd-line"><span class="prompt">$</span> <span class="cmd">dm-agent-demo --output demo-run</span></span>{_colorize_terminal_lines(demo_out)}</pre>
  </section>
  <section class="win">
    <div class="bar"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span>
      <span class="title">2 · Plugin Mode (diagnose any git diff / pytest / external agent log)</span></div>
    <pre><span class="cmd-line"><span class="prompt">$</span> <span class="cmd">dm-agent-trace diagnose --pytest-log before.txt --output diagnosis.html --include-content</span></span>{_colorize_terminal_lines(diag_out)}</pre>
  </section>
</div>
</body></html>"""


def _prepare_focused_report_html(report_html: str) -> str:
    """Create a tight-framing capture variant of the real report HTML (only adjusts spacing)."""
    # First failure traceback is already shown above the fold in Diagnostic Summary, so
    # collapsing the duplicate Step 01 Tool receipt lets Step 03's unified diff appear in frame.
    focused = report_html.replace(
        "<details open><summary>Tool receipt</summary>",
        "<details><summary>Tool receipt</summary>",
        1,
    )
    compact_css = (
        "<style>"
        "header{padding-top:16px!important;padding-bottom:8px!important}"
        ".eyebrow{margin:8px 0 4px!important}h1{font-size:28px!important;margin-bottom:4px!important}"
        ".lede{font-size:14px!important}.policy{display:none!important}"
        ".selector{margin-bottom:12px!important;padding-bottom:10px!important}"
        ".metrics{margin:12px 0 14px!important}.metric{padding:11px 15px!important}"
        ".metric strong{font-size:22px!important}"
        ".diag-card{padding:14px 18px!important;margin-bottom:14px!important}"
        ".section{margin-top:14px!important}.content{padding:12px 16px!important}"
        ".step{padding:11px 16px!important}pre{max-height:360px!important;padding:10px 14px!important;font-size:11.8px!important;line-height:1.5!important}"
        ".log-line,.diff-line{min-height:1.35em!important}"
        "footer{margin-top:14px!important;padding-top:12px!important}"
        "</style>"
    )
    return focused.replace("</head>", compact_css + "</head>", 1)


def _prepare_hero_report_html(report_html: str) -> str:
    """Create a 1440x900 widescreen hero framing of the real report DOM."""
    hero = report_html.replace(
        "<details open><summary>Tool receipt</summary>",
        "<details><summary>Tool receipt</summary>",
        1,
    )
    hero_css = (
        "<style>"
        "header,main{max-width:1380px!important;padding-left:28px!important;padding-right:28px!important}"
        "header{padding-top:16px!important;padding-bottom:8px!important;display:flex!important;"
        "align-items:center!important;justify-content:space-between!important;flex-wrap:wrap!important;gap:12px!important}"
        "header .eyebrow,header h1,header .lede,header .policy,header > .subtle,footer{display:none!important}"
        ".demo{margin:0!important}"
        "main{padding-top:6px!important;padding-bottom:16px!important}"
        ".selector{margin-bottom:12px!important;padding-bottom:10px!important}"
        "#run-1{display:grid!important;grid-template-columns:1.06fr 0.94fr!important;gap:16px!important;align-items:start!important}"
        "#run-1 > .run-heading,#run-1 > .metrics{grid-column:1 / -1!important;margin:0!important}"
        "#run-1 > .content,#run-1 > .section.content{display:none!important}"
        "#run-1 > .diag-card{grid-column:1!important;grid-row:3 / span 2!important;margin:0!important;padding:16px 18px!important}"
        "#run-1 > section.section:nth-of-type(2){grid-column:2!important;grid-row:3!important;margin:0!important}"
        "#run-1 > section.section:nth-of-type(3){grid-column:2!important;grid-row:4!important;margin:0!important}"
        ".metric{padding:10px 16px!important}.metric strong{font-size:21px!important}"
        ".diag-grid{grid-template-columns:repeat(2,1fr)!important;gap:10px!important}"
        ".diag-item{padding:10px 12px!important}.issue-list{margin-top:10px!important}"
        ".root-cause{margin-top:12px!important;padding-top:12px!important}"
        ".section-head{margin-bottom:8px!important}.content{padding:11px 16px!important}"
        ".evidence{padding:6px 0!important}.step{padding:9px 14px!important}"
        "details{margin-top:6px!important;padding-left:34px!important}"
        "pre{margin-top:6px!important;padding:9px 12px!important;font-size:11.6px!important;line-height:1.46!important;max-height:285px!important}"
        ".log-line,.diff-line{min-height:1.35em!important}"
        ".controls{gap:5px!important}.filter-btn,.toggle-details{padding:4px 8px!important;font-size:11px!important}"
        "</style>"
    )
    return hero.replace("</head>", hero_css + "</head>", 1)


def capture_all(
    *,
    report_path: Path,
    media_dir: Path,
    browser_path: str | None = None,
    regenerate_report: bool = True,
) -> dict[str, tuple[int, int, int]]:
    browser = find_browser(browser_path)
    if regenerate_report or not report_path.is_file():
        generate_demo_report(report_path)

    report_html = report_path.read_text(encoding="utf-8")
    assert_no_local_paths(report_html)

    results: dict[str, tuple[int, int, int]] = {}
    with tempfile.TemporaryDirectory(prefix="dm-capture-html-") as tmp:
        tmp_dir = Path(tmp)
        hero_html = tmp_dir / "report-hero.html"
        hero_html.write_text(_prepare_hero_report_html(report_html), encoding="utf-8")

        hero_png = media_dir / "report-hero.png"
        hw, hh = capture_html_png(browser, hero_html, hero_png, width=1440, height=900, scale=2)
        results["report-hero.png"] = (hw, hh, hero_png.stat().st_size)

        focused_html = tmp_dir / "report-focused.html"
        focused_html.write_text(_prepare_focused_report_html(report_html), encoding="utf-8")

        report_png = media_dir / "report-overview.png"
        rw, rh = capture_html_png(
            browser, focused_html, report_png, width=1440, height=2140, scale=2
        )
        results["report-overview.png"] = (rw, rh, report_png.stat().st_size)

        demo_out, diag_out = _run_real_cli_transcript()
        term_html = tmp_dir / "terminal.html"
        term_html.write_text(_render_terminal_html(demo_out, diag_out), encoding="utf-8")

        term_png = media_dir / "terminal-demo.png"
        tw, th = capture_html_png(browser, term_html, term_png, width=1440, height=480, scale=2)
        results["terminal-demo.png"] = (tw, th, term_png.stat().st_size)

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "docs" / "demo-report.html",
        help="Path to the public standalone demo report HTML.",
    )
    parser.add_argument(
        "--media-dir",
        type=Path,
        default=ROOT / "docs" / "media",
        help="Output directory for captured PNG screenshots.",
    )
    parser.add_argument(
        "--browser",
        type=str,
        default=None,
        help="Explicit path to Chrome/Chromium/Edge binary.",
    )
    parser.add_argument(
        "--skip-report-gen",
        action="store_true",
        help="Use existing --report without regenerating it first.",
    )
    args = parser.parse_args()
    captured = capture_all(
        report_path=args.report,
        media_dir=args.media_dir,
        browser_path=args.browser,
        regenerate_report=not args.skip_report_gen,
    )
    for name, (width, height, size) in captured.items():
        print(f"Captured {args.media_dir / name}: {width}x{height}px ({size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
