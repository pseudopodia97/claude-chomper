#!/usr/bin/env python3
"""
Builds docs/preview.html: the real output of chomper.py for three sample
sessions, drawn as terminal windows. docs/preview.png is a screenshot of it.

    python3 scripts/preview.py

Then screenshot docs/preview.html (any headless browser at its natural size).
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chomper.py"
OUT = ROOT / "docs" / "preview.html"

COLOURS = {"31": "#FF6B6B", "32": "#4CC38A", "33": "#FFC531", "36": "#3FC1C9", "95": "#FF6FA8", "38;5;208": "#FF9F43", "38;5;244": "#8B93A1"}
WIDE = {"⏱", "💬", "✏"}


def run(payload: dict, home: Path, state: Path) -> str:
    env = {**os.environ, "HOME": str(home), "CHOMPER_STATE_DIR": str(state)}
    env.pop("NO_COLOR", None)
    return subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload), capture_output=True, text=True, env=env, check=True).stdout


def ansi_to_html(output: str) -> str:
    """Turn the script's ANSI colours into spans, one fixed-width cell per character."""
    rows = []
    for line in output.split("\n"):
        colour, bold, dim, cells = None, False, False, []
        for token in re.split(r"(\x1b\[[0-9;]*m)", line):
            match = re.fullmatch(r"\x1b\[([0-9;]*)m", token)
            if match:
                code = match.group(1)
                if code in ("0", ""):
                    colour, bold, dim = None, False, False
                elif code == "1":
                    bold = True
                elif code == "2":
                    dim = True
                elif code.startswith("1;"):
                    bold, colour = True, COLOURS.get(code[2:], colour)
                else:
                    colour = COLOURS.get(code, colour)
                continue
            for char in token:
                wide = char in WIDE or unicodedata.east_asian_width(char) in ("W", "F")
                style = [f"color:{colour}" if colour else "", "font-weight:700" if bold else "", "opacity:.5" if dim else ""]
                css = ";".join(s for s in style if s)
                cls = "c w" if wide else "c"
                cells.append(f'<span class="{cls}" style="{css}">{html.escape(char) if char != " " else "&nbsp;"}</span>')
        rows.append(f'<div class="row">{"".join(cells) or "&nbsp;"}</div>')
    return "".join(rows)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="chomper-preview-") as tmp:
        home = Path(tmp)
        state = home / "state"
        state.mkdir()
        repo = home / "code" / "my-app"
        repo.mkdir(parents=True)
        git = ["git", "-C", str(repo), "-c", "user.name=Preview", "-c", "user.email=preview@example.com"]
        subprocess.run(git + ["init", "-q", "-b", "feature/checkout"], check=True)
        (repo / "app.ts").write_text("export {}\n")
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "start"], check=True)
        for name in ("app.ts", "cart.ts", "pay.ts"):
            (repo / name).write_text("// work in progress\n")

        def transcript(name: str, prompts: int) -> str:
            path = home / f"{name}.jsonl"
            path.write_text("".join(json.dumps({"type": "user", "message": {"content": f"prompt {i}"}}) + "\n" for i in range(prompts)))
            return str(path)

        now = time.time()
        (state / "preview-half.samples").write_text(f"{now - 120},44")
        (state / "preview-full.samples").write_text(f"{now - 90},82.5")

        base = {"model": {"display_name": "Opus 5.5"}, "version": "2.1.336", "workspace": {"current_dir": str(repo)}}
        scenes = [
            ("Just started", {**base, "session_id": "preview-fresh", "cost": {"total_duration_ms": 6000}, "context_window": {"used_percentage": None}}),
            ("Halfway through", {**base, "session_id": "preview-half", "transcript_path": transcript("half", 14), "cost": {"total_cost_usd": 1.27, "total_duration_ms": 1520000}, "context_window": {"used_percentage": 48}}),
            ("Nearly full", {**base, "session_id": "preview-full", "transcript_path": transcript("full", 41), "cost": {"total_cost_usd": 4.93, "total_duration_ms": 5400000}, "context_window": {"used_percentage": 86}, "rate_limits": {"five_hour": {"used_percentage": 78, "resets_at": now + 4320}}}),
        ]
        windows = []
        for title, payload in scenes:
            body = ansi_to_html(run(payload, home, state))
            windows.append(f'<figure><figcaption>{html.escape(title)}</figcaption><div class="term"><div class="bar"><i></i><i></i><i></i></div><div class="screen">{body}</div></div></figure>')

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>claude-chomper preview</title>
<style>
  html, body {{ margin: 0; background: #0B0D12; }}
  body {{ display: inline-block; padding: 56px 64px 64px; font-family: Menlo, "SF Mono", Monaco, Consolas, monospace; font-size: 30px; color: #E6E8EE; }}
  figure {{ margin: 0 0 44px; }}
  figure:last-child {{ margin-bottom: 0; }}
  figcaption {{ font: 600 26px -apple-system, "Segoe UI", sans-serif; color: #A9AFBC; margin: 0 0 14px 4px; }}
  .term {{ background: #161A24; border-radius: 18px; overflow: hidden; }}
  .bar {{ display: flex; gap: 12px; padding: 20px 24px 0; }}
  .bar i {{ width: 18px; height: 18px; border-radius: 50%; background: #3A4150; }}
  .screen {{ padding: 18px 32px 28px; line-height: 1.5; }}
  .row {{ white-space: nowrap; height: 1.5em; }}
  .c {{ display: inline-block; width: 1ch; text-align: center; overflow: visible; }}
  .c.w {{ width: 2ch; }}
</style></head>
<body>{"".join(windows)}</body></html>
"""
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(page)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
