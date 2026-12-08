#!/usr/bin/env bash
# Installs claude-chomper as your Claude Code status line.
#
#   curl -fsSL https://raw.githubusercontent.com/pseudopodia97/claude-chomper/main/install.sh | bash
#
# It copies chomper.py into your Claude Code folder and points the statusLine
# setting at it. If you already have a status line it stops and tells you;
# add --force to replace it (your settings are backed up first).

set -euo pipefail

RAW_URL="https://raw.githubusercontent.com/pseudopodia97/claude-chomper/main"
FORCE=0
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    -h|--help)
      echo "Usage: install.sh [--force]"
      echo "  --force   replace an existing status line (settings.json is backed up first)"
      exit 0
      ;;
    *) echo "Unknown option: $arg (try --help)" >&2; exit 2 ;;
  esac
done

CONFIG_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
TARGET="$CONFIG_DIR/chomper.py"
SETTINGS="$CONFIG_DIR/settings.json"

if ! command -v python3 >/dev/null 2>&1; then
  echo "claude-chomper needs python3 (3.9 or newer), which wasn't found." >&2
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  echo "claude-chomper needs Python 3.9 or newer; you have $(python3 --version 2>&1)." >&2
  exit 1
fi

mkdir -p "$CONFIG_DIR"

# From a clone, copy the local file. Piped from curl, download it.
SOURCE="${BASH_SOURCE[0]:-}"
if [ -n "$SOURCE" ] && [ -f "$SOURCE" ] && [ -f "$(dirname "$SOURCE")/chomper.py" ]; then
  cp "$(dirname "$SOURCE")/chomper.py" "$TARGET.tmp"
else
  curl -fsSL "$RAW_URL/chomper.py" -o "$TARGET.tmp"
fi
mv "$TARGET.tmp" "$TARGET"
chmod +x "$TARGET"
echo "Installed $TARGET"

# Use ~ in the setting when the file is in the default place, so it reads naturally.
if [ "$CONFIG_DIR" = "$HOME/.claude" ]; then
  COMMAND="~/.claude/chomper.py"
else
  COMMAND="$TARGET"
fi

python3 - "$SETTINGS" "$COMMAND" "$FORCE" <<'PY'
import json, os, shutil, sys

path, command, force = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
wanted = {"type": "command", "command": command}
snippet = json.dumps({"statusLine": wanted}, indent=2)

settings = {}
if os.path.exists(path):
    try:
        with open(path) as handle:
            raw = handle.read()
        settings = json.loads(raw) if raw.strip() else {}
        if not isinstance(settings, dict):
            raise ValueError("not an object")
    except ValueError:
        print(f"\nCouldn't read {path}, so it was left alone. Add this to it yourself:\n\n{snippet}")
        sys.exit(0)

current = settings.get("statusLine")
if current == wanted:
    print("Your status line already points at claude-chomper.")
    sys.exit(0)
if current and not force:
    print(f"\nYou already have a status line:\n\n{json.dumps({'statusLine': current}, indent=2)}\n")
    print("Nothing was changed in settings.json. To replace it, run the installer again with --force,")
    print("or change it yourself to:\n")
    print(snippet)
    sys.exit(0)

if os.path.exists(path):
    backup = path + ".bak-chomper"
    shutil.copy2(path, backup)
    print(f"Backed up your settings to {backup}")

settings["statusLine"] = wanted
tmp = path + ".tmp-chomper"
with open(tmp, "w") as handle:
    json.dump(settings, handle, indent=2)
    handle.write("\n")
os.replace(tmp, path)
print(f"Set the status line in {path}")
print("Done. It shows up the next time Claude Code updates its status line.")
PY
