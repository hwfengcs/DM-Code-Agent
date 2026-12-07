"""Build PatchProof SVG brand marks, GitHub theme wordmarks, and 2:1 social preview card.

Uses pure Python stdlib for SVG generation and locally installed Chrome/Edge headless
mode + the repository's bundled Geist fonts for the social preview PNG (zero extra deps).
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build_mark_svg() -> str:
    """Return the standalone PatchProof obsidian + emerald geometric SVG mark."""
    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none" role="img" aria-label="PatchProof">
  <defs>
    <linearGradient id="pp-bg" x1="8" y1="4" x2="56" y2="60" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#141e1b"/>
      <stop offset="52%" stop-color="#0b1015"/>
      <stop offset="100%" stop-color="#070a0e"/>
    </linearGradient>
    <radialGradient id="pp-glow" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(49 15) rotate(132) scale(46)">
      <stop offset="0%" stop-color="#34d399" stop-opacity="0.30"/>
      <stop offset="55%" stop-color="#10b981" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="#0b1015" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="pp-rim" x1="8" y1="4" x2="56" y2="60" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#6ee7b7" stop-opacity="0.48"/>
      <stop offset="45%" stop-color="#334155" stop-opacity="0.40"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.12"/>
    </linearGradient>
    <linearGradient id="pp-p" x1="16" y1="13" x2="42" y2="50" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#d5e2dc"/>
    </linearGradient>
    <linearGradient id="pp-check" x1="30" y1="48" x2="52" y2="30" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#34d399"/>
      <stop offset="55%" stop-color="#6ee7b7"/>
      <stop offset="100%" stop-color="#a7f3d0"/>
    </linearGradient>
    <clipPath id="pp-clip">
      <rect x="2" y="2" width="60" height="60" rx="15"/>
    </clipPath>
  </defs>
  <g clip-path="url(#pp-clip)">
    <rect x="2" y="2" width="60" height="60" rx="15" fill="url(#pp-bg)"/>
    <rect x="2" y="2" width="60" height="60" rx="15" fill="url(#pp-glow)"/>
    <path d="M2 18H62M2 46H62" stroke="#ffffff" stroke-opacity="0.03" stroke-width="1"/>
  </g>
  <rect x="2.65" y="2.65" width="58.7" height="58.7" rx="14.35" stroke="url(#pp-rim)" stroke-width="1.3"/>
  <!-- Sculptural geometric P (Patch plate with horizontal diff counter) -->
  <path fill-rule="evenodd" clip-rule="evenodd" d="M16.5 14.5C16.5 13.4 17.4 12.5 18.5 12.5H34.5C42.2 12.5 47.5 17.3 47.5 24C47.5 30.7 42.2 35.5 34.5 35.5H24.5V48.5C24.5 49.6 23.6 50.5 22.5 50.5H18.5C17.4 50.5 16.5 49.6 16.5 48.5V14.5ZM24.5 19.5V28.5H33.8C37.2 28.5 39.4 26.8 39.4 24C39.4 21.2 37.2 19.5 33.8 19.5H24.5Z" fill="url(#pp-p)"/>
  <!-- Emerald diff-accent pill inside top-right counter edge -->
  <rect x="26.5" y="22.5" width="8.5" height="3" rx="1.5" fill="#34d399" fill-opacity="0.9"/>
  <!-- Verification proof checkmark interlocking in lower-right negative space -->
  <path d="M31.5 43.2L37.6 49.2L50.8 34.8" stroke="#0b1015" stroke-width="8.2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M31.5 43.2L37.6 49.2L50.8 34.8" stroke="url(#pp-check)" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""


def build_wordmark_svg(*, dark: bool) -> str:
    """Return a crisp horizontal PatchProof wordmark lockup for GitHub light/dark README."""
    ink = "#f3f7f4" if dark else "#0f1720"
    accent = "#6ee7b7" if dark else "#117a52"
    sub = "#94a89f" if dark else "#5b6770"
    divider = "#24332d" if dark else "#dce3e8"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 308 64" fill="none" role="img" aria-label="PatchProof">
  <defs>
    <linearGradient id="wm-bg" x1="8" y1="4" x2="56" y2="60" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#141e1b"/>
      <stop offset="52%" stop-color="#0b1015"/>
      <stop offset="100%" stop-color="#070a0e"/>
    </linearGradient>
    <radialGradient id="wm-glow" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(49 15) rotate(132) scale(46)">
      <stop offset="0%" stop-color="#34d399" stop-opacity="0.30"/>
      <stop offset="55%" stop-color="#10b981" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="#0b1015" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="wm-rim" x1="8" y1="4" x2="56" y2="60" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#6ee7b7" stop-opacity="0.50"/>
      <stop offset="45%" stop-color="#334155" stop-opacity="0.42"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.14"/>
    </linearGradient>
    <linearGradient id="wm-p" x1="16" y1="13" x2="42" y2="50" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#d5e2dc"/>
    </linearGradient>
    <linearGradient id="wm-check" x1="30" y1="48" x2="52" y2="30" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#34d399"/>
      <stop offset="55%" stop-color="#6ee7b7"/>
      <stop offset="100%" stop-color="#a7f3d0"/>
    </linearGradient>
    <clipPath id="wm-clip">
      <rect x="2" y="2" width="60" height="60" rx="15"/>
    </clipPath>
  </defs>
  <g clip-path="url(#wm-clip)">
    <rect x="2" y="2" width="60" height="60" rx="15" fill="url(#wm-bg)"/>
    <rect x="2" y="2" width="60" height="60" rx="15" fill="url(#wm-glow)"/>
  </g>
  <rect x="2.65" y="2.65" width="58.7" height="58.7" rx="14.35" stroke="url(#wm-rim)" stroke-width="1.3"/>
  <path fill-rule="evenodd" clip-rule="evenodd" d="M16.5 14.5C16.5 13.4 17.4 12.5 18.5 12.5H34.5C42.2 12.5 47.5 17.3 47.5 24C47.5 30.7 42.2 35.5 34.5 35.5H24.5V48.5C24.5 49.6 23.6 50.5 22.5 50.5H18.5C17.4 50.5 16.5 49.6 16.5 48.5V14.5ZM24.5 19.5V28.5H33.8C37.2 28.5 39.4 26.8 39.4 24C39.4 21.2 37.2 19.5 33.8 19.5H24.5Z" fill="url(#wm-p)"/>
  <rect x="26.5" y="22.5" width="8.5" height="3" rx="1.5" fill="#34d399" fill-opacity="0.9"/>
  <path d="M31.5 43.2L37.6 49.2L50.8 34.8" stroke="#0b1015" stroke-width="8.2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M31.5 43.2L37.6 49.2L50.8 34.8" stroke="url(#wm-check)" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
  <line x1="78" y1="15" x2="78" y2="49" stroke="{divider}" stroke-width="1.2"/>
  <text x="94" y="34" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="30" font-weight="700" letter-spacing="-0.9" fill="{ink}">Patch<tspan fill="{accent}">Proof</tspan></text>
  <text x="95" y="51" font-family="ui-monospace, SFMono-Regular, 'Cascadia Mono', Consolas, monospace" font-size="10.5" font-weight="600" letter-spacing="1.8" fill="{sub}">VERIFY EVERY AGENT PATCH</text>
</svg>
"""


def find_browser(explicit: str | None = None) -> Path:
    if explicit:
        path = Path(explicit)
        if path.is_file():
            return path
        raise FileNotFoundError(f"Browser not found: {path}")
    candidates: list[Path] = []
    if sys.platform == "win32":
        for base in (
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("PROGRAMFILES(X86)", ""),
            os.environ.get("LOCALAPPDATA", ""),
        ):
            if base:
                candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
                candidates.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError("No local Chrome/Chromium/Edge binary found.")


def read_png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Invalid PNG: {path}")
    w, h = struct.unpack(">II", header[16:24])
    return (int(w), int(h))


def capture_png(
    browser: Path, html_path: Path, output_png: Path, *, width: int, height: int, scale: int = 2
) -> tuple[int, int]:
    output_png.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            f"--force-device-scale-factor={scale}",
            f"--window-size={width},{height}",
            f"--screenshot={output_png.resolve()}",
            html_path.resolve().as_uri(),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    if proc.returncode != 0 or not output_png.is_file() or output_png.stat().st_size == 0:
        raise RuntimeError(f"Capture failed (exit {proc.returncode}): {proc.stderr.strip()}")
    return read_png_size(output_png)


def _social_card_html(mark_svg: str) -> str:
    geist_sans = (ROOT / "web" / "src" / "fonts" / "Geist-Variable.woff2").resolve().as_uri()
    geist_mono = (ROOT / "web" / "src" / "fonts" / "GeistMono-Variable.woff2").resolve().as_uri()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<style>
@font-face{{font-family:'Geist';src:url('{geist_sans}') format('woff2');font-weight:100 900;font-style:normal}}
@font-face{{font-family:'Geist Mono';src:url('{geist_mono}') format('woff2');font-weight:100 900;font-style:normal}}
*{{box-sizing:border-box}}
body{{margin:0;width:1280px;height:640px;overflow:hidden;background:#080c10;color:#f3f7f4;
font-family:'Geist',system-ui,sans-serif;-webkit-font-smoothing:antialiased;position:relative}}
.bg-grid{{position:absolute;inset:0;
background-image:linear-gradient(to right,rgba(255,255,255,.035) 1px,transparent 1px),
linear-gradient(to bottom,rgba(255,255,255,.035) 1px,transparent 1px);
background-size:48px 48px;mask-image:radial-gradient(ellipse 80% 80% at 50% 45%,#000 35%,transparent 100%)}}
.glow-a{{position:absolute;top:-160px;right:-100px;width:680px;height:680px;border-radius:50%;
background:radial-gradient(circle,rgba(52,211,153,.20) 0%,rgba(16,185,129,.05) 45%,transparent 70%)}}
.glow-b{{position:absolute;bottom:-220px;left:-140px;width:540px;height:540px;border-radius:50%;
background:radial-gradient(circle,rgba(56,189,248,.10) 0%,transparent 65%)}}
.wrap{{position:relative;z-index:2;display:grid;grid-template-columns:1.08fr 0.92fr;gap:42px;
height:100%;padding:56px 64px;align-items:center}}
.brand-row{{display:flex;align-items:center;gap:16px;margin-bottom:26px}}
.mark{{width:56px;height:56px;flex-shrink:0}}
.brand-name{{font-size:32px;font-weight:700;letter-spacing:-.035em}}
.brand-name span{{color:#6ee7b7}}
.pill-tag{{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;
background:rgba(52,211,153,.10);border:1px solid rgba(110,231,183,.28);color:#86efac;
font:600 12px/1 'Geist Mono',monospace;letter-spacing:.08em;text-transform:uppercase;margin-bottom:20px}}
.dot{{width:7px;height:7px;border-radius:50%;background:#34d399;box-shadow:0 0 10px #34d399}}
h1{{margin:0 0 18px;font-size:52px;line-height:1.05;letter-spacing:-.045em;font-weight:680}}
h1 em{{font-style:normal;color:#6ee7b7}}
.sub{{margin:0 0 28px;font-size:18px;line-height:1.5;color:#9eb0a8;max-width:520px}}
.chips{{display:flex;flex-wrap:wrap;gap:9px}}
.chip{{padding:7px 12px;border-radius:8px;background:rgba(255,255,255,.04);
border:1px solid rgba(255,255,255,.10);color:#d1ddd7;font:500 12.5px/1 'Geist Mono',monospace}}
.panel{{background:rgba(15,21,27,.92);border:1px solid rgba(110,231,183,.22);border-radius:16px;
padding:22px 24px;box-shadow:0 28px 64px rgba(0,0,0,.60),inset 0 1px 0 rgba(255,255,255,.06)}}
.panel-top{{display:flex;align-items:center;justify-content:space-between;padding-bottom:14px;
margin-bottom:16px;border-bottom:1px solid rgba(255,255,255,.08)}}
.panel-title{{font:600 13px 'Geist Mono',monospace;color:#c9d6d0;letter-spacing:.02em}}
.badge-ok{{padding:4px 10px;border-radius:6px;background:rgba(52,211,153,.14);
border:1px solid rgba(52,211,153,.32);color:#6ee7b7;font:600 12px 'Geist Mono',monospace}}
.kpis{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:16px}}
.kpi{{background:rgba(255,255,255,.03);border:1px solid rgba(255,255,255,.07);border-radius:10px;padding:11px 12px}}
.kpi span{{display:block;font:600 10px 'Geist Mono',monospace;letter-spacing:.08em;text-transform:uppercase;color:#859890;margin-bottom:4px}}
.kpi strong{{font-size:13.5px;font-weight:650;color:#f3f7f4;white-space:nowrap}}
.kpi strong.green{{color:#6ee7b7}}
.diff-box{{background:#0a0f14;border:1px solid rgba(255,255,255,.08);border-radius:10px;padding:13px 15px;
font:500 12.5px/1.65 'Geist Mono',monospace;margin-bottom:14px}}
.d-h{{color:#7c8f87}}.d-r{{background:rgba(248,113,113,.14);color:#fca5a5;padding:1px 6px;border-radius:4px;display:block;margin:2px 0}}
.d-a{{background:rgba(52,211,153,.15);color:#86efac;padding:1px 6px;border-radius:4px;display:block;margin:2px 0}}
.checks{{display:flex;flex-direction:column;gap:8px}}
.chk{{display:flex;align-items:center;justify-content:space-between;padding:9px 12px;border-radius:9px;
background:rgba(255,255,255,.025);border:1px solid rgba(255,255,255,.06);font:500 12.5px 'Geist Mono',monospace;color:#d6e2dc}}
.exit-fail{{color:#fca5a5;background:rgba(248,113,113,.15);padding:3px 8px;border-radius:5px;font-size:11.5px;font-weight:600}}
.exit-pass{{color:#86efac;background:rgba(52,211,153,.15);padding:3px 8px;border-radius:5px;font-size:11.5px;font-weight:600}}
</style></head><body>
<div class="bg-grid"></div><div class="glow-a"></div><div class="glow-b"></div>
<div class="wrap">
  <div>
    <div class="brand-row">
      <div class="mark">{mark_svg}</div>
      <div class="brand-name">Patch<span>Proof</span></div>
    </div>
    <div class="pill-tag"><span class="dot"></span>OPEN SOURCE · PYTHON · MIT</div>
    <h1>Show the <em>proof</em><br>behind every patch.</h1>
    <p class="sub">Inspectable coding agent &amp; standalone HTML failure-diagnosis reports for Claude Code, Codex, and local git + pytest.</p>
    <div class="chips">
      <span class="chip">dm-agent-trace diagnose</span>
      <span class="chip">Zero-server HTML</span>
      <span class="chip">CSP locked</span>
      <span class="chip">No-key demo</span>
    </div>
  </div>
  <div class="panel">
    <div class="panel-top">
      <span class="panel-title">STANDALONE DIAGNOSTIC REPORT</span>
      <span class="badge-ok">Health: good (0.85)</span>
    </div>
    <div class="kpis">
      <div class="kpi"><span>Failure Stage</span><strong>verification → none</strong></div>
      <div class="kpi"><span>Verification</span><strong class="green">2 checks · 0 gap</strong></div>
      <div class="kpi"><span>Privacy</span><strong>CSP locked · 0 net</strong></div>
    </div>
    <div class="diff-box">
      <span class="d-h">@@ retry.py · content-anchored edit @@</span>
      <span class="d-r">- return attempt &lt;= max_attempts</span>
      <span class="d-a">+ return attempt &lt; max_attempts</span>
    </div>
    <div class="checks">
      <div class="chk"><span>01 · run_tests (initial repro)</span><span class="exit-fail">Exit 1 · AssertionError</span></div>
      <div class="chk"><span>04 · run_tests (post-fix check)</span><span class="exit-pass">Exit 0 · 4 passed</span></div>
    </div>
  </div>
</div>
</body></html>"""


def _brand_sheet_html(mark_svg: str, light_svg: str, dark_svg: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<style>
*{{box-sizing:border-box}}body{{margin:0;padding:32px;background:#0f1419;color:#e6edf3;font:14px/1.5 system-ui,sans-serif}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:20px;max-width:1100px;margin:auto}}
.card{{border-radius:14px;padding:24px;border:1px solid #2b3540}}
.dark{{background:#0d1117;color:#e6edf3}}.light{{background:#ffffff;color:#111827;border-color:#d0d7de}}
.row{{display:flex;align-items:center;gap:22px;margin-top:14px}}
.lbl{{font-size:11px;text-transform:uppercase;letter-spacing:.1em;opacity:.65;font-weight:700}}
.span2{{grid-column:1 / -1}}
</style></head><body>
<div class="grid">
  <div class="card dark">
    <div class="lbl">GitHub Dark README Lockup</div>
    <div class="row"><div style="width:340px">{dark_svg}</div></div>
  </div>
  <div class="card light">
    <div class="lbl">GitHub Light README Lockup</div>
    <div class="row"><div style="width:340px">{light_svg}</div></div>
  </div>
  <div class="card dark span2">
    <div class="lbl">Icon Optical Scale Test (16px · 24px · 40px · 64px · 128px)</div>
    <div class="row">
      <div style="width:16px;height:16px">{mark_svg}</div>
      <div style="width:24px;height:24px">{mark_svg}</div>
      <div style="width:40px;height:40px">{mark_svg}</div>
      <div style="width:64px;height:64px">{mark_svg}</div>
      <div style="width:128px;height:128px">{mark_svg}</div>
    </div>
  </div>
</div>
</body></html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", type=str, default=None)
    parser.add_argument("--preview-sheet", type=Path, default=None)
    args = parser.parse_args()

    mark_svg = build_mark_svg()
    light_svg = build_wordmark_svg(dark=False)
    dark_svg = build_wordmark_svg(dark=True)

    (ROOT / "site" / "mark.svg").write_text(mark_svg, encoding="utf-8", newline="\n")
    (ROOT / "docs" / "media" / "logo-mark.svg").write_text(mark_svg, encoding="utf-8", newline="\n")
    (ROOT / "docs" / "media" / "logo-light.svg").write_text(
        light_svg, encoding="utf-8", newline="\n"
    )
    (ROOT / "docs" / "media" / "logo-dark.svg").write_text(dark_svg, encoding="utf-8", newline="\n")

    browser = find_browser(args.browser)
    with tempfile.TemporaryDirectory(prefix="pp-brand-") as tmp:
        tmp_dir = Path(tmp)
        social_html = tmp_dir / "social.html"
        social_html.write_text(_social_card_html(mark_svg), encoding="utf-8")
        social_png = ROOT / "docs" / "media" / "social-preview.png"
        sw, sh = capture_png(browser, social_html, social_png, width=1280, height=640, scale=2)
        print(f"Built {social_png}: {sw}x{sh}px ({social_png.stat().st_size:,} bytes)")

        if args.preview_sheet is not None:
            sheet_html = tmp_dir / "sheet.html"
            sheet_html.write_text(
                _brand_sheet_html(mark_svg, light_svg, dark_svg), encoding="utf-8"
            )
            pw, ph = capture_png(
                browser, sheet_html, args.preview_sheet, width=1160, height=440, scale=2
            )
            print(f"Built brand sheet {args.preview_sheet}: {pw}x{ph}px")

    print("SVG brand assets updated cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
