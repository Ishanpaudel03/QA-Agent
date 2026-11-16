"""The Claude Code engine in RunManager and the API, with a fake runner: no Claude login, no browser, no network."""

import tempfile
import threading
import unittest
from pathlib import Path

from qa_agent.claude_runner import CLAUDE_PREFIX, ClaudeOutcome
from qa_agent.jobs import RunManager
from qa_agent.media import LocalMedia
from qa_agent.store import Store, _now

try:
    from fastapi.testclient import TestClient

    from qa_agent.server import create_app
except ImportError:
    TestClient = None


class FakeClaude:
    """Stands in for ClaudeRunner. `script(run_id, on_tick, should_stop)` plays what the process would do."""
    run_limit_s = 1800

    def __init__(self, store):
        self.store = store
        self.usable = (True, "")
        self.calls = []
        self.script = self.finishes

    def availability(self):
        return self.usable

    def run(self, run_id, site_name, mode, model, on_tick, should_stop):
        self.calls.append((run_id, site_name, mode, model))
        return self.script(run_id, on_tick, should_stop)

    # what the MCP session does when the model finishes the test
    def finishes(self, run_id, on_tick, should_stop):
        run = self.store.get_run(run_id)
        self.store.add_step(run_id, 1, "click", {"element_id": 4}, "Clicked [4]", screenshot=f"local:{run_id}/step_01.jpg")
        on_tick()
        self.store.add_bug(run_id, {"title": "Total is wrong", "severity": "major", "steps_to_reproduce": ["x"],
                                    "expected": "a", "actual": "b", "evidence": "c"})
        self.store.add_step(run_id, 2, "click", {"element_id": 2}, "Clicked [2]")
        self.store.update_run(run_id, status="done", verdict="FAIL", summary="Total is wrong", finished_at=_now())
        self.store.add_message(run["conversation_id"], "agent", "**FAIL** from the session", run_id=run_id)
        return ClaudeOutcome(0, result={"usage": {"input_tokens": 10, "cache_creation_input_tokens": 100,
                                                  "cache_read_input_tokens": 1000, "output_tokens": 50},
                                  "total_cost_usd": 0.0421, "num_turns": 7})


class EngineBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store, self.media = Store(root / "qa.db"), LocalMedia(root / "runs")
        self.claude = FakeClaude(self.store)

        def no_client():
            raise AssertionError("a Claude Code run must not need our own model client")

        self.runs = RunManager(self.store, self.media, make_client=no_client, model_label="openrouter:deepseek",
                               claude_runner=self.claude)
        self.target = self.store.create_target("Staging", "https://staging.example.com")
        self.chat = self.store.create_conversation(self.target["id"], "New chat")

    def tearDown(self):
        self.runs.shutdown()
        self.tmp.cleanup()

    def start(self, mode="run", text="Check the cart", model="sonnet"):
        run = self.runs.submit(self.chat["id"], mode, text, claude_model=model)
        self.runs.wait_idle()
        return run["id"]

    def events(self, run_id):
        return [(e["type"], e["data"]) for e in self.runs._events[run_id]]

    def last_message(self):
        return self.store.list_messages(self.chat["id"])[-1]["content"]


class WorkerTest(EngineBase):
    def test_a_run_gets_the_claude_label_and_the_runner_gets_site_mode_and_model(self):
        run_id = self.start(mode="explore", model="opus")
        self.assertEqual(self.store.get_run(run_id)["model"], CLAUDE_PREFIX + "opus")
        self.assertEqual(self.claude.calls, [(run_id, "Staging", "explore", "opus")])

    def test_what_the_session_saved_reaches_the_live_feed_and_the_run_is_left_as_the_session_closed_it(self):
        run_id = self.start()
        kinds = [k for k, _ in self.events(run_id)]
        self.assertEqual(kinds.count("step"), 2)
        self.assertEqual(kinds.count("bug"), 1)
        self.assertEqual(kinds[-1], "done")
        steps = [d for k, d in self.events(run_id) if k == "step"]
        self.assertEqual(steps[0]["screenshot_url"], f"/api/media/{run_id}/step_01.jpg")
        run = self.store.get_run(run_id)
        self.assertEqual((run["status"], run["verdict"]), ("done", "FAIL"))     # the session's verdict, untouched
        self.assertEqual(self.last_message(), "**FAIL** from the session")      # and no second message from us
        self.assertEqual((run["input_tokens"], run["output_tokens"]), (1110, 50))
        # The parts are kept apart: input_tokens above adds cache reads in, which overstates the cost.
        self.assertEqual((run["cache_read"], run["cache_created"], run["num_turns"]), (1000, 100, 7))
        self.assertAlmostEqual(run["cost_usd"], 0.0421)

    def test_steps_are_published_once_each(self):
        run_id = self.start()
        numbers = [d["n"] for k, d in self.events(run_id) if k == "step"]
        self.assertEqual(numbers, [1, 2])

    def test_claude_runs_are_never_split_and_never_use_our_model(self):
        text = "# A\n1. x\n\n# B\n1. y"
        placed = self.runs.submit_cases(self.chat["id"], "run", text, claude_model="sonnet")
        self.runs.wait_idle()
        self.assertEqual(len(placed), 1)   # the splitter is a call to our model; a bad make_client would have raised

    def test_a_bad_model_name_is_refused_before_anything_is_queued(self):
        for bad in ("--dangerously-skip-permissions", "a b", ""):
            with self.subTest(model=bad), self.assertRaises(ValueError):
                self.runs.submit_cases(self.chat["id"], "run", "x", claude_model=bad)
        self.assertEqual(self.store.list_runs(self.chat["id"]), [])

    def test_a_process_that_dies_without_finishing_ends_the_run_as_an_error_with_its_message(self):
        self.claude.script = lambda *a: ClaudeOutcome(1, stderr="Not logged in - Please run /login")
        run_id = self.start()
        run = self.store.get_run(run_id)
        self.assertEqual(run["status"], "error")
        self.assertIn("not logged in", self.last_message())
        self.assertIn("run `claude` once in a terminal", self.last_message())
        self.assertEqual(self.events(run_id)[-1][0], "done")

    def test_a_model_that_never_called_finish_is_reported_with_what_it_said(self):
        self.claude.script = lambda *a: ClaudeOutcome(0, result={"result": "I could not find the Cart link.", "usage": {}})
        run_id = self.start()
        self.assertEqual(self.store.get_run(run_id)["status"], "error")
        self.assertIn("stopped before finishing", self.last_message())
        self.assertIn("could not find the Cart link", self.last_message())

    def test_a_program_that_could_not_start_says_so(self):
        self.claude.script = lambda *a: ClaudeOutcome(None, stderr="could not start Claude Code: [Errno 2]")
        self.start()
        self.assertIn("could not be started", self.last_message())

    def test_cancel_stops_the_process_and_closes_the_run_as_cancelled(self):
        started = threading.Event()

        def hangs(run_id, on_tick, should_stop):
            started.set()
            while not should_stop():
                on_tick()
                threading.Event().wait(0.02)
            return ClaudeOutcome(-15, stopped=True)

        self.claude.script = hangs
        run = self.runs.submit(self.chat["id"], "run", "x", claude_model="sonnet")
        self.assertTrue(started.wait(5))
        self.assertTrue(self.runs.cancel(run["id"]))
        self.runs.wait_idle()
        self.assertEqual(self.store.get_run(run["id"])["status"], "cancelled")
        self.assertIn("Cancelled", self.last_message())

    def test_a_run_that_takes_too_long_is_reported(self):
        self.claude.script = lambda *a: ClaudeOutcome(-15, timed_out=True)
        run_id = self.start()
        self.assertEqual(self.store.get_run(run_id)["status"], "error")
        self.assertIn("30 minutes", self.last_message())

    def test_an_unavailable_engine_fails_the_run_with_the_reason(self):
        self.claude.usable = (False, "Claude Code is not installed (the `claude` command was not found).")
        run_id = self.start()
        self.assertEqual(self.store.get_run(run_id)["status"], "error")
        self.assertIn("not installed", self.last_message())
        self.assertEqual(self.claude.calls, [])

    def test_a_server_without_a_runner_says_so(self):
        self.runs.claude = None
        self.assertEqual(self.runs.claude_status()[0], False)
        run_id = self.start()
        self.assertIn("not set up", self.last_message())
        self.assertEqual(self.store.get_run(run_id)["status"], "error")

    def test_pause_is_refused_for_a_claude_run_because_there_is_no_step_to_hold_at(self):
        release = threading.Event()
        started = threading.Event()

        def waits(run_id, on_tick, should_stop):
            started.set()
            release.wait(5)
            return ClaudeOutcome(0, result={"usage": {}})

        self.claude.script = waits
        run = self.runs.submit(self.chat["id"], "run", "x", claude_model="sonnet")
        self.assertTrue(started.wait(5))
        self.assertFalse(self.runs.pause(run["id"]))
        release.set()
        self.runs.wait_idle()

    def test_our_own_engine_still_labels_runs_with_the_server_model_and_never_starts_claude(self):
        run = self.runs.submit(self.chat["id"], "explore", "look around")   # no claude_model: our engine
        self.runs.wait_idle()   # (its worker fails here on purpose: this test server has no model client)
        self.assertEqual(self.store.get_run(run["id"])["model"], "openrouter:deepseek")
        self.assertEqual(self.claude.calls, [])


@unittest.skipIf(TestClient is None, "FastAPI test client (httpx) not installed")
class ApiTest(EngineBase):
    def setUp(self):
        super().setUp()
        app = create_app(self.store, self.media, self.runs, Path(self.tmp.name) / "sessions", key_env="QA_TEST_KEY_NOT_SET")
        self.api = TestClient(app, base_url="http://localhost")

    def send(self, **body):
        return self.api.post(f"/api/conversations/{self.chat['id']}/messages", json={"text": "Check the cart", "mode": "run", **body})

    def test_status_lists_both_engines_and_why_one_is_unavailable(self):
        engines = self.api.get("/api/status").json()["engines"]
        self.assertEqual(engines["openrouter"], {"available": False, "reason": "No model key is set in .env."})
        self.assertEqual(engines["claude_code"], {"available": True, "reason": "", "models": ["sonnet", "opus", "haiku"]})
        self.claude.usable = (False, "Claude Code is not installed (the `claude` command was not found).")
        self.assertIn("not installed", self.api.get("/api/status").json()["engines"]["claude_code"]["reason"])

    def test_sending_with_claude_code_starts_a_claude_run_without_any_model_key(self):
        r = self.send(engine="claude_code", claude_model="haiku")
        self.assertEqual(r.status_code, 201)
        self.runs.wait_idle()
        self.assertEqual(self.store.get_run(r.json()["run"]["id"])["model"], "claude-code:haiku")

    def test_the_default_claude_model_is_sonnet(self):
        r = self.send(engine="claude_code")
        self.runs.wait_idle()
        self.assertEqual(self.store.get_run(r.json()["run"]["id"])["model"], "claude-code:sonnet")

    def test_an_unavailable_claude_code_is_refused_with_the_reason_and_nothing_is_saved(self):
        self.claude.usable = (False, "The MCP environment is missing.")
        r = self.send(engine="claude_code")
        self.assertEqual((r.status_code, r.json()["detail"]), (409, "The MCP environment is missing."))
        self.assertEqual(self.store.list_runs(self.chat["id"]), [])

    def test_a_model_that_looks_like_an_option_is_refused(self):
        r = self.send(engine="claude_code", claude_model="--dangerously-skip-permissions")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.store.list_runs(self.chat["id"]), [])
        self.assertEqual(self.store.list_conversations()[0]["title"], "New chat")

    def test_an_unknown_engine_is_refused(self):
        self.assertEqual(self.send(engine="gpt").status_code, 422)

    def test_run_again_keeps_the_claude_engine_and_model_unless_told_otherwise(self):
        first = self.send(engine="claude_code", claude_model="opus").json()["run"]
        self.runs.wait_idle()
        again = self.api.post(f"/api/runs/{first['id']}/rerun", json={"mode": "run"}).json()["run"]
        self.runs.wait_idle()
        self.assertEqual(self.store.get_run(again["id"])["model"], "claude-code:opus")
        other = self.api.post(f"/api/runs/{first['id']}/rerun", json={"mode": "run", "claude_model": "haiku"}).json()["run"]
        self.runs.wait_idle()
        self.assertEqual(self.store.get_run(other["id"])["model"], "claude-code:haiku")

    def test_run_again_can_switch_a_claude_run_to_our_model_and_back(self):
        """The Run again form lets the tester change the engine without retyping the case."""
        first = self.send(engine="claude_code", claude_model="sonnet").json()["run"]
        self.runs.wait_idle()
        ours = self.api.post(f"/api/runs/{first['id']}/rerun", json={"mode": "explore", "engine": "openrouter"}).json()["run"]
        self.runs.wait_idle()   # (its worker fails here on purpose: this test server has no model client)
        self.assertEqual(self.store.get_run(ours["id"])["model"], "openrouter:deepseek")
        self.assertEqual(self.store.get_run(ours["id"])["rerun_of"], first["id"])
        back = self.api.post(f"/api/runs/{ours['id']}/rerun",
                             json={"mode": "run", "engine": "claude_code", "claude_model": "opus"}).json()["run"]
        self.runs.wait_idle()
        self.assertEqual(self.store.get_run(back["id"])["model"], "claude-code:opus")

    def test_run_again_on_claude_code_is_refused_when_it_cannot_start(self):
        first = self.send(engine="claude_code").json()["run"]
        self.runs.wait_idle()
        self.claude.usable = (False, "Claude Code is not installed (the `claude` command was not found).")
        r = self.api.post(f"/api/runs/{first['id']}/rerun", json={"mode": "run", "engine": "claude_code"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(len(self.store.list_runs(self.chat["id"])), 1)   # nothing was queued

    def test_pause_on_a_claude_run_is_a_409(self):
        release, started = threading.Event(), threading.Event()

        def waits(run_id, on_tick, should_stop):
            started.set()
            release.wait(5)
            return ClaudeOutcome(0, result={"usage": {}})

        self.claude.script = waits
        run = self.send(engine="claude_code").json()["run"]
        self.assertTrue(started.wait(5))
        self.assertEqual(self.api.post(f"/api/runs/{run['id']}/pause").status_code, 409)
        release.set()
        self.runs.wait_idle()


if __name__ == "__main__":
    unittest.main()
