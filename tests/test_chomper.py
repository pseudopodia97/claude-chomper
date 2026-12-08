"""Tests for chomper.py. Run with: python3 -m unittest discover -s tests -v"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chomper.py"
EXAMPLES = ROOT / "examples"
sys.path.insert(0, str(ROOT))

import chomper  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def plain(output: str) -> str:
    return ANSI.sub("", output)


class ChomperTestCase(unittest.TestCase):
    """Runs the real script in a subprocess, with its state in a temporary folder."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chomper-test-"))
        self.state = self.tmp / "state"
        self.env = {**os.environ, "HOME": str(self.tmp), "CHOMPER_STATE_DIR": str(self.state)}
        self.env.pop("NO_COLOR", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_script(self, payload, *args, env=None):
        stdin = payload if isinstance(payload, str) else json.dumps(payload)
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            input=stdin,
            capture_output=True,
            text=True,
            env={**self.env, **(env or {})},
            timeout=20,
        )
        return result

    def output(self, payload, *args, env=None) -> str:
        result = self.run_script(payload, *args, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return plain(result.stdout)

    @staticmethod
    def example(name: str) -> dict:
        return json.loads((EXAMPLES / name).read_text())

    @staticmethod
    def payload(pct=None, **extra) -> dict:
        data = {
            "session_id": "test-session",
            "model": {"display_name": "Opus 5.5"},
            "version": "2.1.336",
            "context_window": {"used_percentage": pct, "context_window_size": 200000},
        }
        data.update(extra)
        return data


class NeverBreaks(ChomperTestCase):
    """A non-zero exit or no output blanks the status line, so these must hold."""

    def test_empty_input(self):
        result = self.run_script("")
        self.assertEqual(result.returncode, 0)
        self.assertIn("CLAUDE", plain(result.stdout))

    def test_input_that_is_not_json(self):
        result = self.run_script("this is not json")
        self.assertEqual(result.returncode, 0)
        self.assertIn("CLAUDE", plain(result.stdout))

    def test_input_that_is_a_list(self):
        self.assertIn("CLAUDE", self.output("[1, 2, 3]"))

    def test_every_field_null(self):
        nulls = {key: None for key in ("session_id", "transcript_path", "cwd", "model", "workspace", "version", "cost", "context_window", "rate_limits")}
        self.assertIn("100% left", self.output(nulls))

    def test_fields_of_the_wrong_type(self):
        weird = {"model": "Opus", "cost": {"total_cost_usd": "lots"}, "context_window": {"used_percentage": "half"}, "rate_limits": []}
        self.assertIn("Claude", self.output(weird))

    def test_unknown_or_bad_options_are_ignored(self):
        self.assertIn("50% left", self.output(self.payload(50), "--width", "wide", "--frobnicate"))

    def test_unwritable_state_folder(self):
        blocker = self.tmp / "not-a-folder"
        blocker.write_text("")
        out = self.output(self.payload(30), env={"CHOMPER_STATE_DIR": str(blocker / "state")})
        self.assertIn("70% left", out)


class ContextTrack(ChomperTestCase):
    def test_fresh_session_example(self):
        out = self.output(self.example("fresh-session.json"))
        self.assertIn("100% left", out)
        self.assertIn("[ᗧ" + "·" * 31 + "]", out)

    def test_half_full_example(self):
        out = self.output(self.example("half-full.json"))
        self.assertIn("52% left", out)

    def test_track_position(self):
        c = chomper.palette(False)
        self.assertEqual(chomper.render_track(0, 10, c), "[ᗧ·········]")
        self.assertEqual(chomper.render_track(50, 10, c), "[────ᗧ·····]")
        self.assertEqual(chomper.render_track(100, 10, c), "[─────────ᗧ]")

    def test_width_option(self):
        out = self.output(self.payload(0), "--width", "12")
        self.assertIn("[ᗧ" + "·" * 11 + "]", out)

    def test_width_is_clamped(self):
        out = self.output(self.payload(0), "--width", "3")
        self.assertIn("[ᗧ" + "·" * 9 + "]", out)

    def test_percentage_worked_out_when_missing(self):
        window = {"used_percentage": None, "context_window_size": 200000, "current_usage": {"input_tokens": 20000, "cache_read_input_tokens": 70000, "cache_creation_input_tokens": 10000, "output_tokens": 5000}}
        self.assertIn("50% left", self.output({"context_window": window}))

    def test_percentage_is_clamped(self):
        self.assertIn("0% left", self.output(self.payload(140)))
        self.assertIn("100% left", self.output(self.payload(-5)))


class Warnings(ChomperTestCase):
    def test_no_warning_below_threshold(self):
        self.assertNotIn("compact", self.output(self.payload(60)))

    def test_compact_soon(self):
        self.assertIn("⚠ compact soon", self.output(self.payload(80)))

    def test_compacting_imminent(self):
        self.assertIn("⚠ compacting imminent", self.output(self.payload(93)))

    def test_warn_at_option(self):
        self.assertNotIn("compact", self.output(self.payload(80), "--warn-at", "85"))


class Readouts(ChomperTestCase):
    def test_session_time(self):
        c = chomper.palette(False)
        cases = {4000: "⏱ 4s", 754000: "⏱ 12m", 3900000: "⏱ 1h5m"}
        for ms, expected in cases.items():
            self.assertEqual(chomper.piece_session_time({"cost": {"total_duration_ms": ms}}, c), expected)
        self.assertEqual(chomper.piece_session_time({}, c), "")

    def test_cost_is_shown_as_an_estimate(self):
        self.assertIn("~$1.27", self.output(self.example("half-full.json")))

    def test_tiny_cost_is_hidden(self):
        self.assertNotIn("$", self.output(self.payload(10, cost={"total_cost_usd": 0.004})))

    def test_rate_limit_hidden_below_half(self):
        self.assertNotIn("5h:", self.output(self.payload(10, rate_limits={"five_hour": {"used_percentage": 42}})))

    def test_rate_limit_levels(self):
        c = chomper.palette(False)
        show = lambda used, **w: chomper.piece_rate_limit({"rate_limits": {"five_hour": {"used_percentage": used, **w}}}, c, now=1000)
        self.assertEqual(show(60), "◔ 5h:60%")
        self.assertEqual(show(78), "◐ 5h:78%")
        self.assertEqual(show(95), "⚠ 5h:95%")
        self.assertEqual(show(78, resets_at=1000 + 4320), "◐ 5h:78% resets in 1h12m")
        self.assertEqual(show(78, resets_at=500), "◐ 5h:78%")

    def test_project_path(self):
        c = chomper.palette(False)
        home = str(Path.home())
        self.assertEqual(chomper.piece_project(home + "/code/my-app", c), "~/code/my-app")
        self.assertEqual(chomper.piece_project(home + "/work/clients/acme/web", c), ".../acme/web")

    def test_branch_icon(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        git = ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.com"]
        subprocess.run(git + ["init", "-q", "-b", "feature/track"], check=True)
        (repo / "a.txt").write_text("a")
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "first"], check=True)
        payload = self.payload(10, workspace={"current_dir": str(repo)})
        self.assertIn("⎇ feature/track", self.output(payload))
        self.assertNotIn("✏", self.output(payload))
        (repo / "b.txt").write_text("b")
        (repo / "a.txt").write_text("changed")
        self.assertIn("⎇ feature/track ✏2", self.output(payload))
        self.assertIn(" feature/track", self.output(payload, "--nerd-font"))

    def test_no_git_outside_a_repo(self):
        folder = self.tmp / "plain"
        folder.mkdir()
        self.assertNotIn("⎇", self.output(self.payload(10, workspace={"current_dir": str(folder)})))


class Prompts(ChomperTestCase):
    def write_log(self, entries, mode="w"):
        path = self.tmp / "session.jsonl"
        with open(path, mode) as handle:
            for entry in entries:
                handle.write(json.dumps(entry) + "\n")
        return path

    @staticmethod
    def prompt(text):
        return {"type": "user", "message": {"role": "user", "content": text}}

    def test_counts_only_prompts(self):
        log = self.write_log([
            self.prompt("fix the build"),
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "On it."}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
            {"type": "user", "isMeta": True, "message": {"content": "caveat"}},
            {"type": "user", "message": {"content": [{"type": "text", "text": "now the tests"}]}},
            {"type": "summary", "summary": "x"},
        ])
        out = self.output(self.payload(10, transcript_path=str(log)))
        self.assertIn("💬 2", out)

    def test_reads_only_new_lines(self):
        log = self.write_log([self.prompt("one"), self.prompt("two")])
        payload = self.payload(10, transcript_path=str(log))
        self.assertIn("💬 2", self.output(payload))
        saved = json.loads((self.state / "test-session.prompts").read_text())
        self.assertEqual(saved["offset"], log.stat().st_size)
        self.write_log([self.prompt("three")], mode="a")
        self.assertIn("💬 3", self.output(payload))

    def test_half_written_line_waits(self):
        log = self.write_log([self.prompt("one")])
        with open(log, "a") as handle:
            handle.write('{"type": "user", "message": {"content": "tw')
        payload = self.payload(10, transcript_path=str(log))
        self.assertIn("💬 1", self.output(payload))
        with open(log, "a") as handle:
            handle.write('o"}}\n')
        self.assertIn("💬 2", self.output(payload))

    def test_replaced_log_is_recounted(self):
        log = self.write_log([self.prompt(f"p{i}") for i in range(5)])
        payload = self.payload(10, transcript_path=str(log))
        self.assertIn("💬 5", self.output(payload))
        self.write_log([self.prompt("fresh")])
        self.assertIn("💬 1", self.output(payload))

    def test_missing_log_hides_count(self):
        self.assertNotIn("💬", self.output(self.payload(10, transcript_path=str(self.tmp / "nope.jsonl"))))


class BurnRate(ChomperTestCase):
    def test_warming_up_at_first(self):
        self.assertIn("warming up...", self.output(self.payload(10)))

    def test_rate_from_readings(self):
        self.state.mkdir(parents=True)
        (self.state / "test-session.samples").write_text(f"{time.time() - 60},10")
        out = self.output(self.payload(13))
        self.assertIn("3.0%/min", out)
        self.assertIn("◉ ◉ ◉ ◉ ◉ ◉ ◉ ◉ ◉ ◉", out)

    def test_compaction_restarts_readings(self):
        self.state.mkdir(parents=True)
        (self.state / "test-session.samples").write_text(f"{time.time() - 120},80")
        self.assertIn("warming up...", self.output(self.payload(20)))

    def test_meter_scale(self):
        c = chomper.palette(False)
        self.assertEqual(chomper.render_burn_meter(0.6, c).count("◉"), 2)
        self.assertEqual(chomper.render_burn_meter(0.05, c).split()[-1], "<0.1%/min")
        self.assertEqual(chomper.render_burn_meter(12, c).split()[-1], "12%/min")


class State(ChomperTestCase):
    def test_old_files_are_cleaned_up(self):
        self.state.mkdir(parents=True)
        old, recent = self.state / "old-session.samples", self.state / "recent-session.samples"
        old.write_text("1,1")
        recent.write_text("1,1")
        ten_days_ago = time.time() - 10 * 86400
        os.utime(old, (ten_days_ago, ten_days_ago))
        self.output(self.payload(10))
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())

    def test_cleanup_runs_at_most_daily(self):
        self.state.mkdir(parents=True)
        (self.state / ".last-cleanup").write_text("recent")
        old = self.state / "old-session.samples"
        old.write_text("1,1")
        ten_days_ago = time.time() - 10 * 86400
        os.utime(old, (ten_days_ago, ten_days_ago))
        self.output(self.payload(10))
        self.assertTrue(old.exists())

    def test_odd_session_ids_make_safe_file_names(self):
        self.output(self.payload(10, session_id="../../etc/passwd"))
        self.assertTrue(all(path.parent == self.state for path in self.state.iterdir()))
        self.assertFalse((self.tmp / "etc").exists())


class Colour(ChomperTestCase):
    def test_colour_by_default(self):
        self.assertIn("\x1b[", self.run_script(self.payload(10)).stdout)

    def test_no_color_variable(self):
        self.assertNotIn("\x1b[", self.run_script(self.payload(10), env={"NO_COLOR": "1"}).stdout)

    def test_no_color_option(self):
        self.assertNotIn("\x1b[", self.run_script(self.payload(10), "--no-color").stdout)


class Layout(ChomperTestCase):
    def test_three_parts(self):
        lines = self.output(self.example("nearly-full.json")).split("\n")
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[0].startswith("CLAUDE  2.1.336  Opus 5.5  14% left  ["))
        self.assertEqual(lines[1], "┈" * 42)
        self.assertIn("~$4.93", lines[2])
        self.assertIn("◐ 5h:78%", lines[2])
        self.assertIn("⚠ compact soon", lines[2])
        self.assertTrue(lines[4].startswith("chomp:  "))

    def test_no_trailing_newline(self):
        self.assertFalse(self.run_script(self.payload(10)).stdout.endswith("\n"))

    def test_version_flag(self):
        result = self.run_script("", "--version")
        self.assertEqual(result.returncode, 0)
        self.assertIn(chomper.__version__, result.stdout)


if __name__ == "__main__":
    unittest.main()
