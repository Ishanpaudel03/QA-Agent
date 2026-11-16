"""ClaudeRunner with a fake `claude` program: no Claude login, no network, no real browser."""

import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from qa_agent.claude_runner import (CLAUDE_PREFIX, DEFAULT_BUDGET_USD, MODELS, PROMPT, ClaudeRunner, check_model,
                                    find_mcp_python)

FAKE = textwrap.dedent('''\
    #!{python}
    import json, os, subprocess, sys, time
    mode = os.environ.get("FAKE_CLAUDE_MODE", "ok")
    print(json.dumps({{"type": "system", "subtype": "init"}}), flush=True)
    if mode == "fail":
        sys.stderr.write("Not logged in - Please run /login\\n")
        sys.exit(1)
    if mode == "hang":
        child = subprocess.Popen(["sleep", "60"])          # like the MCP server Claude Code starts
        open(os.environ["FAKE_CHILD_PID_FILE"], "w").write(str(child.pid))
        time.sleep(60)
    print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.01,
                      "usage": {{"input_tokens": 3, "output_tokens": 5}},
                      "debug": {{"argv": sys.argv[1:], "cwd": os.getcwd(),
                                "has_openrouter_key": "OPENROUTER_API_KEY" in os.environ,
                                "has_other": os.environ.get("KEEP_ME"),
                                "mcp_config": json.load(open(sys.argv[sys.argv.index("--mcp-config") + 1])),
                                "stdin_is_tty": sys.stdin.isatty()}}}}), flush=True)
''')


class RunnerBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.fake = self.root / "fake-claude"
        self.fake.write_text(FAKE.format(python=sys.executable))
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IEXEC)
        self.fake_python = self.root / "mcp-python"
        self.fake_python.write_text("")
        self.runner = ClaudeRunner(self.root / "data", repo_root=self.root / "repo", claude_bin=str(self.fake),
                                   mcp_python=self.fake_python)
        os.environ.pop("FAKE_CLAUDE_MODE", None)
        os.environ["OPENROUTER_API_KEY"] = "sk-secret"
        os.environ["KEEP_ME"] = "yes"
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ("OPENROUTER_API_KEY", "KEEP_ME", "FAKE_CLAUDE_MODE")])

    def tearDown(self):
        self.tmp.cleanup()


class CommandTest(RunnerBase):
    def test_the_command_carries_every_safety_option_and_the_model_as_one_argument(self):
        cmd = self.runner.command("sonnet", "do it", Path("/tmp/c.json"))
        self.assertEqual(cmd[:2], [str(self.fake), "-p"])
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")                       # no built-in tools at all
        self.assertIn("--strict-mcp-config", cmd)                                 # only our MCP server
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1], "mcp__qa-agent__*")
        self.assertEqual(cmd[cmd.index("--max-budget-usd") + 1], f"{DEFAULT_BUDGET_USD:g}")
        self.assertIn("--no-session-persistence", cmd)
        self.assertEqual(cmd[cmd.index("--model") + 1], "sonnet")
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "stream-json")

    def test_a_model_name_that_could_be_an_option_or_a_command_is_refused(self):
        for good in MODELS + ("claude-sonnet-5-5", "sonnet[1m]"):
            self.assertEqual(check_model(good), good)
        for bad in ("--dangerously-skip-permissions", "-p", "sonnet; rm -rf ~", "a b", "", "x" * 65, None, "$(id)"):
            with self.subTest(model=bad), self.assertRaises(ValueError):
                check_model(bad)

    def test_the_prompt_names_the_site_and_the_mode_and_warns_about_page_text(self):
        text = PROMPT.format(site="B5 staging", mode="run")
        self.assertIn('site "B5 staging"', text)
        self.assertIn('mode "run"', text)
        self.assertIn("untrusted", text)

    def test_the_budget_comes_from_the_environment_when_given(self):
        os.environ["QA_AGENT_CLAUDE_BUDGET_USD"] = "2.5"
        self.addCleanup(os.environ.pop, "QA_AGENT_CLAUDE_BUDGET_USD", None)
        self.assertEqual(ClaudeRunner(self.root).budget_usd, 2.5)
        os.environ["QA_AGENT_CLAUDE_BUDGET_USD"] = "banana"
        self.assertEqual(ClaudeRunner(self.root).budget_usd, DEFAULT_BUDGET_USD)


class AvailabilityTest(RunnerBase):
    def test_usable_when_claude_and_the_mcp_python_exist(self):
        self.assertEqual(self.runner.availability(), (True, ""))

    def test_says_what_is_missing(self):
        os.environ.pop("QA_AGENT_CLAUDE_BIN", None)
        with mock.patch("qa_agent.claude_runner.shutil.which", return_value=None):
            ok, why = ClaudeRunner(self.root, mcp_python=self.fake_python).availability()
        self.assertFalse(ok)
        self.assertIn("not installed", why)
        no_python = ClaudeRunner(self.root, repo_root=self.root / "nowhere", claude_bin=str(self.fake))
        ok, why = no_python.availability()
        self.assertFalse(ok)
        self.assertIn(".venv-mcp", why)

    def test_the_mcp_python_is_found_next_to_the_repo(self):
        python = self.root / "repo" / ".venv-mcp" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text("")
        self.assertEqual(find_mcp_python(self.root / "repo"), python)
        self.assertIsNone(find_mcp_python(self.root / "elsewhere"))


class RunTest(RunnerBase):
    def run_it(self, **kw):
        ticks = []
        outcome = self.runner.run(7, 'B5 "staging"', "run", "sonnet", on_tick=lambda: ticks.append(1),
                                  should_stop=kw.get("should_stop", lambda: False))
        return outcome, ticks

    def test_a_normal_run_returns_the_final_result_and_leaves_nothing_behind(self):
        outcome, ticks = self.run_it()
        self.assertEqual((outcome.exit_code, outcome.stopped, outcome.timed_out), (0, False, False))
        self.assertEqual(outcome.result["total_cost_usd"], 0.01)
        self.assertGreaterEqual(len(ticks), 1)
        debug = outcome.result["debug"]
        self.assertEqual(debug["cwd"], str((self.root / "data" / "claude-cwd").resolve()))   # a scratch folder, not the repo
        self.assertFalse(debug["has_openrouter_key"], "our model keys must not reach Claude Code")
        self.assertEqual(debug["has_other"], "yes")                                         # the rest of the environment does
        self.assertFalse(debug["stdin_is_tty"])
        self.assertFalse(list((self.root / "data" / "claude-cwd").glob("*.json")), "the temp MCP config is removed")

    def test_the_mcp_config_attaches_the_run_and_the_data_folder(self):
        cfg = self.run_it()[0].result["debug"]["mcp_config"]["mcpServers"]["qa-agent"]
        self.assertEqual(cfg["command"], str(self.fake_python))
        self.assertEqual(cfg["args"], ["-m", "qa_agent", "mcp", "--data", str((self.root / "data").resolve())])
        self.assertEqual(cfg["env"]["QA_AGENT_RUN_ID"], "7")
        self.assertEqual(cfg["env"]["PYTHONPATH"], str(self.root / "repo"))
        self.assertEqual(list(cfg["env"]), ["PYTHONPATH", "QA_AGENT_RUN_ID"])               # nothing else is handed over

    def test_a_relative_data_folder_still_gives_claude_a_config_path_that_exists(self):
        """The server's default is `--data data`. The child runs in data/claude-cwd, so a relative config path
        would be resolved twice (data/claude-cwd/data/claude-cwd/...): run 115 failed exactly like that."""
        here = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, here)
        runner = ClaudeRunner(Path("data"), repo_root=self.root / "repo", claude_bin=str(self.fake), mcp_python=self.fake_python)
        self.assertTrue(runner.data_dir.is_absolute())
        outcome = runner.run(9, "Staging", "run", "sonnet", on_tick=lambda: None, should_stop=lambda: False)
        self.assertEqual(outcome.exit_code, 0, outcome.stderr)   # the fake claude opens the config path it was given
        argv = outcome.result["debug"]["argv"]
        self.assertTrue(Path(argv[argv.index("--mcp-config") + 1]).is_absolute())
        self.assertEqual(outcome.result["debug"]["mcp_config"]["mcpServers"]["qa-agent"]["args"][-1],
                         str((self.root / "data").resolve()))

    def test_a_double_quote_in_the_site_name_cannot_break_the_prompt(self):
        argv = self.run_it()[0].result["debug"]["argv"]
        self.assertIn("B5 'staging'", argv[argv.index("-p") + 1])

    def test_a_failing_claude_reports_its_error_text(self):
        os.environ["FAKE_CLAUDE_MODE"] = "fail"
        outcome, _ = self.run_it()
        self.assertEqual(outcome.exit_code, 1)
        self.assertIsNone(outcome.result)
        self.assertIn("Not logged in", outcome.stderr)

    def test_cancel_ends_claude_and_the_program_it_started(self):
        os.environ["FAKE_CLAUDE_MODE"] = "hang"
        pid_file = self.root / "child.pid"
        os.environ["FAKE_CHILD_PID_FILE"] = str(pid_file)
        self.addCleanup(os.environ.pop, "FAKE_CHILD_PID_FILE", None)
        started = time.time()
        outcome, _ = self.run_it(should_stop=lambda: pid_file.exists())
        self.assertTrue(outcome.stopped)
        self.assertLess(time.time() - started, 20)
        child = int(pid_file.read_text())
        time.sleep(0.3)
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)   # the child is gone too

    def test_a_run_that_takes_too_long_is_stopped(self):
        os.environ["FAKE_CLAUDE_MODE"] = "hang"
        pid_file = self.root / "child2.pid"
        os.environ["FAKE_CHILD_PID_FILE"] = str(pid_file)
        self.addCleanup(os.environ.pop, "FAKE_CHILD_PID_FILE", None)
        self.runner.run_limit_s = 1.5
        outcome, _ = self.run_it()
        self.assertTrue(outcome.timed_out)
        self.assertFalse(outcome.stopped)

    def test_a_missing_program_is_an_outcome_not_a_crash(self):
        self.runner._claude_bin = str(self.root / "does-not-exist")
        outcome, _ = self.run_it()
        self.assertIsNone(outcome.exit_code)
        self.assertIn("could not start Claude Code", outcome.stderr)

    def test_the_engine_label_prefix(self):
        self.assertEqual(CLAUDE_PREFIX + "sonnet", "claude-code:sonnet")


if __name__ == "__main__":
    unittest.main()
