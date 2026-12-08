#!/usr/bin/env python3
"""
claude-chomper: a status line for Claude Code.

A chomper eats along a row of pellets as the session's context fills up.
Underneath it shows the git branch, the project, how long the session has
run, how many prompts you've sent, the estimated cost, rate-limit use, and
how fast the session is burning through its context.

Claude Code runs this script every time the status line updates and passes
the session's details as JSON on stdin. See README.md for setup and options.

Copyright (c) 2026 Sarthak Chitade. Released under the MIT licence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

__version__ = "1.0.0"

# =========================================================================
# Settings
# =========================================================================

DEFAULT_WIDTH = 32          # cells in the context track
DEFAULT_WARN_AT = 75        # show "compact soon" from this percentage
URGENT_AT = 90              # show "compacting imminent" from this percentage
RATE_LIMIT_SHOW_AT = 50     # hide the 5-hour limit below this percentage

BURN_SAMPLES = 10           # recent readings kept to work out the burn rate
BURN_MIN_SECONDS = 30       # readings must span this long before a rate shows
BURN_FULL_SCALE = 3.0       # percentage points per minute that fill every dot
BURN_DOTS = 10

STATE_MAX_AGE_DAYS = 7      # state files untouched this long are deleted
GIT_TIMEOUT_SECONDS = 1.0

SEPARATOR_WIDTH = 42


def state_dir() -> Path:
    override = os.environ.get("CHOMPER_STATE_DIR")
    return Path(override) if override else Path.home() / ".claude" / ".chomper_state"


# =========================================================================
# Colours
# =========================================================================

ANSI = {
    "yellow": "\033[1;33m",
    "red": "\033[1;31m",
    "green": "\033[1;32m",
    "cyan": "\033[1;36m",
    "magenta": "\033[1;95m",
    "orange": "\033[38;5;208m",
    "gray": "\033[38;5;244m",
    "dim": "\033[2m",
    "bold": "\033[1m",
    "reset": "\033[0m",
}


def palette(enabled: bool) -> SimpleNamespace:
    return SimpleNamespace(**{name: (code if enabled else "") for name, code in ANSI.items()})


def level_colour(pct: int, c: SimpleNamespace) -> str:
    if pct < 50:
        return c.green
    if pct < 80:
        return c.yellow
    return c.red


# =========================================================================
# Reading Claude Code's input safely
# =========================================================================
# Any field can be missing or null, especially early in a session. A crash
# blanks the whole status line, so every read goes through these helpers.

def obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def num(value, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


def text(value) -> str:
    return value if isinstance(value, str) else ""


def context_percent(data: dict) -> int:
    """How full the context window is, 0 to 100."""
    window = obj(data.get("context_window"))
    used = window.get("used_percentage")
    if isinstance(used, (int, float)) and not isinstance(used, bool):
        pct = float(used)
    else:
        # used_percentage is null until the first response; work it out instead.
        usage = obj(window.get("current_usage"))
        size = num(window.get("context_window_size"))
        tokens = sum(num(usage.get(key)) for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        pct = tokens / size * 100 if size else 0.0
    return max(0, min(100, int(round(pct))))


# =========================================================================
# State files
# =========================================================================

def safe_name(session_id: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", session_id):
        return session_id
    return hashlib.sha256(session_id.encode()).hexdigest()[:32]


def write_atomic(path: Path, content: str) -> None:
    """Write a whole file or nothing. Claude Code may cancel a run part-way."""
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        with os.fdopen(fd, "w") as handle:
            handle.write(content)
        os.replace(tmp, path)
    except OSError:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def clean_old_state(directory: Path) -> None:
    """Delete state left by old sessions. Runs at most once a day."""
    marker = directory / ".last-cleanup"
    now = time.time()
    try:
        if marker.exists() and now - marker.stat().st_mtime < 86400:
            return
        cutoff = now - STATE_MAX_AGE_DAYS * 86400
        for entry in directory.iterdir():
            if entry.is_file() and entry.name != marker.name and entry.stat().st_mtime < cutoff:
                entry.unlink()
        write_atomic(marker, str(now))
    except OSError:
        pass


# =========================================================================
# Line 1: the context track
# =========================================================================

def render_track(pct: int, width: int, c: SimpleNamespace) -> str:
    """The chomper moves left to right as context fills, eating the pellets."""
    end = width - 1
    position = min(int(pct / 100 * end), end)
    cells = []
    for i in range(width):
        if i == position:
            cells.append(f"{c.yellow}ᗧ{c.reset}")
        elif i < position:
            cells.append(f"{c.dim}─{c.reset}")
        else:
            cells.append(f"{c.dim}·{c.reset}")
    return f"[{''.join(cells)}]"


# =========================================================================
# Line 2: readouts that hide themselves when they have nothing to say
# =========================================================================

def run_git(cwd: str, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "-C", cwd, *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def piece_git(cwd: str, nerd_font: bool, c: SimpleNamespace) -> str:
    """Branch name, plus how many files have changes. Hidden outside a repo."""
    if not cwd or not os.path.isdir(cwd):
        return ""
    branch = run_git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    if branch is None:
        return ""
    branch = branch.strip()
    if branch == "HEAD":
        branch = (run_git(cwd, "rev-parse", "--short", "HEAD") or "detached").strip()
    icon = "" if nerd_font else "⎇"
    result = f"{c.magenta}{icon} {branch}{c.reset}"
    status = run_git(cwd, "status", "--porcelain")
    changed = len([line for line in (status or "").splitlines() if line.strip()])
    if changed:
        result += f" {c.orange}✏{changed}{c.reset}"
    return result


def piece_project(cwd: str, c: SimpleNamespace) -> str:
    """The last two folders of the working directory."""
    if not cwd:
        return ""
    home = str(Path.home())
    if cwd == home or cwd.startswith(home + os.sep):
        cwd = "~" + cwd[len(home):]
    parts = cwd.split("/")
    short = ".../" + "/".join(parts[-2:]) if len(parts) > 3 else cwd
    return f"{c.cyan}{short}{c.reset}"


def format_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h{(seconds % 3600) // 60}m"


def piece_session_time(data: dict, c: SimpleNamespace) -> str:
    """How long the session has been running, as Claude Code reports it."""
    ms = num(obj(data.get("cost")).get("total_duration_ms"), -1)
    if ms < 0:
        return ""
    return f"{c.gray}⏱ {format_duration(int(ms // 1000))}{c.reset}"


def is_prompt(entry: dict) -> bool:
    """True for a prompt you typed, not a tool result or a system note."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
        return False
    content = obj(entry.get("message")).get("content")
    if isinstance(content, str):
        return bool(content.strip())
    if isinstance(content, list):
        kinds = {obj(part).get("type") for part in content}
        return "tool_result" not in kinds and bool(kinds)
    return False


def count_prompts(transcript: str, session_id: str, directory: Path) -> int:
    """Prompts sent this session. Reads only what's new since the last update."""
    if not transcript or not os.path.isfile(transcript):
        return 0
    state = directory / f"{safe_name(session_id)}.prompts" if session_id else None
    offset = count = 0
    if state and state.exists():
        try:
            saved = json.loads(state.read_text())
            if saved.get("path") == transcript:
                offset, count = int(saved["offset"]), int(saved["count"])
        except (OSError, ValueError, KeyError, TypeError):
            offset = count = 0
    try:
        if os.path.getsize(transcript) < offset:  # the log was replaced: start over
            offset = count = 0
        with open(transcript, "rb") as handle:
            handle.seek(offset)
            chunk = handle.read()
    except OSError:
        return count
    end = chunk.rfind(b"\n")  # leave a half-written last line for next time
    if end >= 0:
        for line in chunk[:end].splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and is_prompt(entry):
                count += 1
        offset += end + 1
    if state:
        write_atomic(state, json.dumps({"path": transcript, "offset": offset, "count": count}))
    return count


def piece_prompts(count: int, c: SimpleNamespace) -> str:
    return f"{c.gray}💬 {count}{c.reset}" if count else ""


def piece_cost(data: dict, c: SimpleNamespace) -> str:
    """Claude Code's estimate of the session cost, at list price."""
    cost = num(obj(data.get("cost")).get("total_cost_usd"))
    return f"{c.gray}~${cost:.2f}{c.reset}" if cost >= 0.01 else ""


def piece_rate_limit(data: dict, c: SimpleNamespace, now: float | None = None) -> str:
    """5-hour usage limit, for Pro and Max plans. Hidden below 50%."""
    window = obj(obj(data.get("rate_limits")).get("five_hour"))
    used = num(window.get("used_percentage"), -1)
    if used < RATE_LIMIT_SHOW_AT:
        return ""
    if used >= 90:
        colour, icon = c.red, "⚠"
    elif used >= 75:
        colour, icon = c.yellow, "◐"
    else:
        colour, icon = c.gray, "◔"
    result = f"{colour}{icon} 5h:{int(used)}%"
    resets = num(window.get("resets_at"), -1)
    remaining = resets - (time.time() if now is None else now)
    if used >= 75 and remaining > 0:
        result += f" resets in {format_duration(int(remaining))}"
    return result + c.reset


def piece_compact_warning(pct: int, warn_at: int, c: SimpleNamespace) -> str:
    if pct >= URGENT_AT:
        return f"{c.red}{c.bold}⚠ compacting imminent{c.reset}"
    if pct >= warn_at:
        return f"{c.yellow}⚠ compact soon{c.reset}"
    return ""


# =========================================================================
# Line 3: the burn rate
# =========================================================================

def record_sample(session_id: str, pct: int, directory: Path, now: float) -> list:
    """Keep the last few (time, context %) readings for this session."""
    if not session_id:
        return []
    path = directory / f"{safe_name(session_id)}.samples"
    samples = []
    try:
        for line in path.read_text().splitlines():
            stamp, value = line.split(",")[:2]
            samples.append((float(stamp), float(value)))
    except (OSError, ValueError):
        samples = []
    if samples and pct < samples[-1][1]:
        samples = []  # context dropped: the session was compacted, so start fresh
    samples.append((now, float(pct)))
    samples = samples[-BURN_SAMPLES:]
    write_atomic(path, "\n".join(f"{stamp},{value}" for stamp, value in samples))
    return samples


def burn_rate(samples: list) -> float | None:
    """Percentage points of context used per minute, or None while warming up."""
    if len(samples) < 2:
        return None
    (start, first), (end, last) = samples[0], samples[-1]
    if end - start < BURN_MIN_SECONDS:
        return None
    return max(0.0, last - first) / (end - start) * 60


def format_rate(rate: float) -> str:
    if rate < 0.1:
        return "<0.1%/min"
    if rate < 10:
        return f"{rate:.1f}%/min"
    return f"{int(rate)}%/min"


def render_burn_meter(rate: float | None, c: SimpleNamespace) -> str:
    filled = 0 if rate is None else min(BURN_DOTS, int(round(rate / BURN_FULL_SCALE * BURN_DOTS)))
    dots = " ".join(f"{c.yellow}◉{c.reset}" if i < filled else f"{c.dim}○{c.reset}" for i in range(BURN_DOTS))
    right = f"{c.dim}warming up...{c.reset}" if rate is None else f"{c.gray}{format_rate(rate)}{c.reset}"
    return f"chomp:  {dots}   {right}"


# =========================================================================
# Putting it together
# =========================================================================

def parse_args(argv: list) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="chomper.py", description="A status line for Claude Code. Reads the session as JSON on stdin.")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH, help=f"cells in the context track, 10 to 80 (default {DEFAULT_WIDTH})")
    parser.add_argument("--warn-at", type=int, default=DEFAULT_WARN_AT, help=f"context %% that shows 'compact soon' (default {DEFAULT_WARN_AT})")
    parser.add_argument("--nerd-font", action="store_true", help="use the Nerd Font branch icon")
    parser.add_argument("--no-color", action="store_true", help="plain text, no colours (also set by the NO_COLOR variable)")
    parser.add_argument("--version", action="version", version=f"claude-chomper {__version__}")
    args, _unknown = parser.parse_known_args(argv)
    args.width = max(10, min(80, args.width))
    args.warn_at = max(1, min(URGENT_AT, args.warn_at))
    return args


def render(data: dict, args: argparse.Namespace, now: float | None = None) -> str:
    now = time.time() if now is None else now
    c = palette(not args.no_color and not os.environ.get("NO_COLOR"))
    directory = state_dir()
    clean_old_state(directory)

    model = text(obj(data.get("model")).get("display_name")) or "Claude"
    version = text(data.get("version"))
    cwd = text(obj(data.get("workspace")).get("current_dir")) or text(data.get("cwd"))
    session_id = text(data.get("session_id"))
    transcript = text(data.get("transcript_path"))
    pct = context_percent(data)

    line1 = [f"{c.bold}{c.yellow}CLAUDE{c.reset}"]
    if version:
        line1.append(f"{c.dim}{version}{c.reset}")
    line1.append(f"{c.bold}{c.magenta}{model}{c.reset}")
    line1.append(f"{level_colour(pct, c)}{c.bold}{100 - pct}%{c.reset}{c.dim} left{c.reset}")
    line1.append(render_track(pct, args.width, c))

    pieces = [
        piece_git(cwd, args.nerd_font, c),
        piece_project(cwd, c),
        piece_session_time(data, c),
        piece_prompts(count_prompts(transcript, session_id, directory), c),
        piece_cost(data, c),
        piece_rate_limit(data, c, now),
        piece_compact_warning(pct, args.warn_at, c),
    ]
    line2 = f"  {c.dim}·{c.reset}  ".join(piece for piece in pieces if piece)

    line3 = render_burn_meter(burn_rate(record_sample(session_id, pct, directory, now)), c)

    separator = f"{c.dim}{'┈' * SEPARATOR_WIDTH}{c.reset}"
    lines = ["  ".join(line1)]
    if line2:
        lines += [separator, line2]
    lines += [separator, line3]
    return "\n".join(lines)


def main(argv: list | None = None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as exit_:
        if exit_.code in (0, None):  # --help or --version
            raise
        args = parse_args([])  # a typo in the settings shouldn't blank the status line
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except (ValueError, OSError):
        data = {}
    try:
        output = render(obj(data), args)
    except Exception:  # never blank the status line over a bug
        output = "CLAUDE"
    try:
        sys.stdout.write(output)
        sys.stdout.flush()
    except BrokenPipeError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
