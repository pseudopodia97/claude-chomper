"""Tests for install.sh, run against a temporary home folder."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "install.sh"


@unittest.skipUnless(shutil.which("bash"), "bash is needed to run install.sh")
class Installer(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="chomper-install-"))
        self.claude = self.home / ".claude"
        self.settings = self.claude / "settings.json"
        self.env = {**os.environ, "HOME": str(self.home)}
        self.env.pop("CLAUDE_CONFIG_DIR", None)

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def install(self, *args, env=None):
        result = subprocess.run(
            ["bash", str(INSTALLER), *args],
            capture_output=True,
            text=True,
            env={**self.env, **(env or {})},
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def read_settings(self) -> dict:
        return json.loads(self.settings.read_text())

    def test_fresh_install(self):
        self.install()
        script = self.claude / "chomper.py"
        self.assertTrue(script.exists())
        self.assertTrue(os.access(script, os.X_OK))
        self.assertEqual(self.read_settings(), {"statusLine": {"type": "command", "command": "~/.claude/chomper.py"}})

    def test_keeps_other_settings(self):
        self.claude.mkdir()
        self.settings.write_text(json.dumps({"model": "opus", "permissions": {"allow": ["Bash(ls)"]}}))
        self.install()
        settings = self.read_settings()
        self.assertEqual(settings["model"], "opus")
        self.assertEqual(settings["permissions"], {"allow": ["Bash(ls)"]})
        self.assertEqual(settings["statusLine"]["command"], "~/.claude/chomper.py")
        self.assertTrue((self.claude / "settings.json.bak-chomper").exists())

    def test_does_not_replace_an_existing_status_line(self):
        self.claude.mkdir()
        mine = {"statusLine": {"type": "command", "command": "~/.claude/mine.sh"}}
        self.settings.write_text(json.dumps(mine))
        out = self.install()
        self.assertIn("You already have a status line", out)
        self.assertEqual(self.read_settings(), mine)

    def test_force_replaces_with_a_backup(self):
        self.claude.mkdir()
        mine = {"statusLine": {"type": "command", "command": "~/.claude/mine.sh"}}
        self.settings.write_text(json.dumps(mine))
        self.install("--force")
        self.assertEqual(self.read_settings()["statusLine"]["command"], "~/.claude/chomper.py")
        backup = json.loads((self.claude / "settings.json.bak-chomper").read_text())
        self.assertEqual(backup, mine)

    def test_running_twice_changes_nothing(self):
        self.install()
        before = self.settings.read_text()
        out = self.install()
        self.assertIn("already points at claude-chomper", out)
        self.assertEqual(self.settings.read_text(), before)

    def test_unreadable_settings_are_left_alone(self):
        self.claude.mkdir()
        self.settings.write_text("{ this is not json")
        out = self.install()
        self.assertIn("Add this to it yourself", out)
        self.assertEqual(self.settings.read_text(), "{ this is not json")

    def test_custom_config_folder(self):
        custom = self.home / "elsewhere"
        self.install(env={"CLAUDE_CONFIG_DIR": str(custom)})
        settings = json.loads((custom / "settings.json").read_text())
        self.assertEqual(settings["statusLine"]["command"], str(custom / "chomper.py"))

    def test_installed_script_runs(self):
        self.install()
        result = subprocess.run(
            [str(self.claude / "chomper.py"), "--no-color"],
            input=(ROOT / "examples" / "half-full.json").read_text(),
            capture_output=True,
            text=True,
            env={**self.env, "CHOMPER_STATE_DIR": str(self.home / "state")},
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("52% left", result.stdout)


if __name__ == "__main__":
    unittest.main()
