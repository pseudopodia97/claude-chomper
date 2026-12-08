# claude-chomper

A status line for [Claude Code](https://code.claude.com/docs/en/statusline) where a chomper eats its way through your context window.

[![Tests](https://github.com/pseudopodia97/claude-chomper/actions/workflows/test.yml/badge.svg)](https://github.com/pseudopodia97/claude-chomper/actions/workflows/test.yml)
[![MIT licence](https://img.shields.io/badge/licence-MIT-FFC531)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3FC1C9)](#requirements)
![No dependencies](https://img.shields.io/badge/dependencies-none-4CC38A)

<p align="center">
  <img src="docs/preview.png" width="820" alt="Three terminal windows showing claude-chomper. Just started: 100% left, the chomper at the start of a row of pellets, burn meter warming up. Halfway through: 52% left, the chomper in the middle with an eaten line behind it, git branch feature/checkout with 3 changed files, 25 minutes, 14 prompts, about $1.27, burn rate 2.0% per minute. Nearly full: 14% left in red, the chomper near the end, 1 hour 30 minutes, 41 prompts, about $4.93, 5-hour limit at 78% resetting in 1 hour 11 minutes, and a compact soon warning.">
</p>

Glance at the chomper and you know how full the conversation is, how fast you're filling it, and when Claude Code is about to compact it. Everything else (git branch, session time, prompts, cost, usage limit) appears only when it has something to tell you.

One Python file, standard library only, no network calls.

## Contents

- [What it shows](#what-it-shows)
- [Requirements](#requirements)
- [Install](#install)
- [Options](#options)
- [Try it without Claude Code](#try-it-without-claude-code)
- [How it works](#how-it-works)
- [Privacy and the files it keeps](#privacy-and-the-files-it-keeps)
- [Troubleshooting](#troubleshooting)
- [Uninstall](#uninstall)
- [Development](#development)
- [Licence](#licence)

## What it shows

Three rows, separated by dotted rules. Pieces on the middle row hide themselves when they have nothing to say.

| Piece | What it tells you | Shown |
|---|---|---|
| `CLAUDE 2.1.336` | The Claude Code version | Always |
| `Opus 5.5` | The model you're talking to | Always |
| `52% left` | How much of the context window is still free. Green while more than half is left, yellow below half, red at 20% or less | Always |
| `[──────ᗧ·······]` | The chomper's position is how full the context is. The line behind it is what's been used, the pellets ahead are what's left | Always |
| `⎇ feature/checkout ✏3` | The git branch, and how many files have uncommitted changes | Inside a git repository |
| `~/code/my-app` | The folder you're working in (the last two folders when it's deep) | Always |
| `⏱ 25m` | How long the session has been running, including earlier runs if you resumed it | When Claude Code reports it |
| `💬 14` | Prompts you've sent this session. Tool calls and system messages don't count | After your first prompt |
| `~$1.27` | Claude Code's estimate of the session cost, at list price. It is not your bill | From one cent |
| `◐ 5h:78% resets in 1h12m` | Your 5-hour usage limit on Pro and Max plans. `◔` from 50%, `◐` in yellow from 75% with the time until it resets, `⚠` in red from 90% | From 50% |
| `⚠ compact soon` | The context is getting full; Claude Code will soon summarise older messages | From 75% (change it with `--warn-at`) |
| `⚠ compacting imminent` | Compaction is about to happen | From 90% |
| `chomp: ◉ ◉ ◉ ○ …  2.0%/min` | The burn rate: how many percentage points of context the session uses per minute. All ten dots means 3%/min or more | After 30 seconds of readings |

## Requirements

- [Claude Code](https://code.claude.com/docs/en/overview).
- Python 3.9 or newer, available as `python3`. Nothing to `pip install`.
- macOS or Linux. Windows is untested.
- A terminal that can show `ᗧ`, `⎇` and `◉`. Most terminals borrow missing characters from another installed font, so this usually just works. See [Troubleshooting](#troubleshooting) if you see boxes.

## Install

### One command

```bash
curl -fsSL https://raw.githubusercontent.com/pseudopodia97/claude-chomper/main/install.sh | bash
```

The installer:

1. checks for Python 3.9 or newer;
2. copies `chomper.py` to `~/.claude/chomper.py` and makes it executable;
3. points the `statusLine` setting in `~/.claude/settings.json` at it, keeping every other setting and saving a backup to `settings.json.bak-chomper` first.

If you already have a status line, it changes nothing in your settings and tells you so. To replace your current one:

```bash
curl -fsSL https://raw.githubusercontent.com/pseudopodia97/claude-chomper/main/install.sh | bash -s -- --force
```

If you keep Claude Code's settings somewhere else with `CLAUDE_CONFIG_DIR`, the installer uses that folder instead.

### From a clone (read it first)

```bash
git clone https://github.com/pseudopodia97/claude-chomper.git
cd claude-chomper
./install.sh
```

### By hand

1. Copy `chomper.py` to `~/.claude/chomper.py`.
2. Make it executable: `chmod +x ~/.claude/chomper.py`.
3. Add this to `~/.claude/settings.json`:

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "~/.claude/chomper.py"
     }
   }
   ```

Claude Code picks up the new status line on its next update.

## Options

Add options to the end of the command in `settings.json`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "~/.claude/chomper.py --width 24 --warn-at 70",
    "refreshInterval": 5
  }
}
```

| Option | Default | What it does |
|---|---|---|
| `--width N` | `32` | How many cells the chomper's track has, from 10 to 80 |
| `--warn-at PCT` | `75` | The context percentage that shows "compact soon". "Compacting imminent" always shows from 90% |
| `--nerd-font` | off | Use the Nerd Font branch icon instead of `⎇` |
| `--no-color` | off | Plain text with no colours. Setting the `NO_COLOR` environment variable does the same |

A mistyped option is ignored rather than breaking the status line.

`refreshInterval` is Claude Code's own setting, not this script's. Claude Code normally updates the status line when something happens in the session, so the session timer and the reset countdown only move after a message. Setting `refreshInterval` to a number of seconds keeps them ticking. Claude Code also supports `padding`; see the [status line docs](https://code.claude.com/docs/en/statusline).

## Try it without Claude Code

The `examples` folder has sample inputs in the shape Claude Code sends:

```bash
python3 chomper.py < examples/fresh-session.json   # the first seconds of a session
python3 chomper.py < examples/half-full.json       # halfway through
python3 chomper.py < examples/nearly-full.json     # time to wrap up
```

## How it works

Claude Code runs the status line command whenever the status line needs updating: when a session starts or resumes, after each new assistant message, after `/compact`, and every `refreshInterval` seconds if you set one. It passes the session's details as JSON on stdin, and whatever the command prints becomes the status line. Updates are debounced, and a run that's still going is cancelled when the next one starts.

The fields this script reads:

| Field | Used for |
|---|---|
| `model.display_name`, `version` | The first row |
| `context_window.used_percentage` | The chomper's position, the colour of "left" and the warnings. It is empty for the first moments of a session, so the script works it out from `context_window.current_usage` and `context_window_size` until it arrives |
| `workspace.current_dir` | The folder and the git branch |
| `cost.total_duration_ms` | Session time |
| `cost.total_cost_usd` | The cost estimate |
| `rate_limits.five_hour` | The 5-hour limit. Claude Code only sends it on Pro and Max plans |
| `transcript_path`, `session_id` | Counting prompts, and keeping each session's readings separate |

**It never blanks your status line.** Claude Code only shows the output when the command exits cleanly, so every field is read defensively. Missing fields, `null`s, odd types and broken JSON all still produce a status line. If something unexpected does go wrong, it prints `CLAUDE` rather than nothing.

**It stays quick in long sessions.** It reads only the part of the session log that's new since the last update, instead of the whole file. Git runs with a one-second timeout and with `--no-optional-locks`, so the status line never competes with your own git commands for the repository's lock.

## Privacy and the files it keeps

- No network calls and no telemetry. Everything happens on your machine.
- It reads Claude Code's session log only to count your prompts. It never copies what's in it.
- It keeps two small files per session in `~/.claude/.chomper_state/` (set `CHOMPER_STATE_DIR` to use another folder):
  - `<session>.prompts`: how far it has read in the session log, and the count so far;
  - `<session>.samples`: the last ten readings of time and context percentage, for the burn rate.
- Files nobody has touched for seven days are deleted automatically. That check runs at most once a day.

## Troubleshooting

**The status line is blank.** Run `echo '{}' | ~/.claude/chomper.py`. It should print `CLAUDE` and a few more lines.

- `permission denied`: run `chmod +x ~/.claude/chomper.py`.
- `python3: No such file or directory` or `bad interpreter`: install Python 3.9 or newer.
- It works there but not in Claude Code: check that the `command` path in `settings.json` matches where the file is.

**Boxes instead of the chomper or the branch icon.** Your terminal's font doesn't have that character and the terminal isn't borrowing it from another font. Switch to a font with wider Unicode coverage. If you use a Nerd Font, add `--nerd-font` for its branch icon.

**The timer only moves after a message.** That's how Claude Code schedules updates. Set `refreshInterval` (see [Options](#options)).

**The cost doesn't match my bill.** It's Claude Code's own estimate at list price, which is why it starts with `~`.

**The 5-hour limit never appears.** Claude Code only sends it on Pro and Max plans, and this script only shows it from 50%.

**The prompt count disappeared after a Claude Code update.** The count comes from Claude Code's session log, whose format isn't a documented interface. If an update changes it, the count hides itself and the rest of the status line keeps working. Please [open an issue](https://github.com/pseudopodia97/claude-chomper/issues).

## Uninstall

1. Remove the `statusLine` entry from `~/.claude/settings.json`, or restore `settings.json.bak-chomper` if the installer made one.
2. Delete the script and its state:

   ```bash
   rm ~/.claude/chomper.py
   rm -rf ~/.claude/.chomper_state
   ```

## Development

```bash
python3 -m unittest discover -s tests -v
```

The tests use only the standard library. They run the real script against sample sessions in a temporary folder, so your own `~/.claude` is never touched. They cover broken and empty input, every readout, the prompt counter, the burn rate, state clean-up and the installer. GitHub Actions runs them on Linux with Python 3.9 to 3.14, and on macOS. Python 3.9 matters because it's the `python3` that comes with macOS.

`docs/preview.png` is the script's real output. `python3 scripts/preview.py` rebuilds `docs/preview.html` from three sample sessions, and the image is a screenshot of that page.

## Licence

[MIT](LICENSE) © 2026 Sarthak Chitade. Use it, change it and share it; just keep the copyright notice.

---

Made by [Sarthak Chitade](https://www.sarthakchitade.in), a frontend engineer. The chomper is his own character, the same one that walks the career track on his portfolio. claude-chomper is not affiliated with or endorsed by Anthropic.
