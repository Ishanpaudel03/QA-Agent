"""QASession: the guards and the record-keeping for a session driven by another program (no MCP package,
no real browser, no API key)."""

import tempfile
import threading
import unittest
from pathlib import Path

from qa_agent.agent import FINISH_HINT_AT, OBS_SEP, REPEAT_VISITS, TOOLS
from qa_agent.media import LocalMedia
from qa_agent.session import (ACTION_NAMES, ACTION_TOOLS, FINISH_TOOL, HIDDEN,
                              REPORT_BUG_TOOL, QASession,
                              SessionError)
from qa_agent.store import Store


class FakeBrowser:
    """Records which thread every call came from, and can be told where each action ends up."""
    instances = []
    sensitive = set()
    after = {}              # number of the call -> the url the page is on after it
    screenshot_fails = False
    start_fails = False

    def __init__(self, artifacts_dir, headless=True, session=None):
        if FakeBrowser.start_fails:
            raise RuntimeError("chrome would not start")
        self.dir = Path(artifacts_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.url = "https://staging.example.com/home"
        self.events = []
        self.executed = []
        self.observe_limits = []
        self.threads = set()
        self.session_file = session
        FakeBrowser.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True

    def execute(self, name, args, quick=False):
        self.threads.add(threading.get_ident())
        self.executed.append((name, args))
        if name == "navigate":
            self.url = args["url"]
        self.url = FakeBrowser.after.get(len(self.executed), self.url)
        return f"did {name}"

    def observe(self, *limits):
        self.threads.add(threading.get_ident())
        self.observe_limits.append(limits)
        return '[1] button "Go"'

    def is_sensitive(self, element_id):
        self.threads.add(threading.get_ident())
        return element_id in FakeBrowser.sensitive

    def label_of(self, element_id):
        self.threads.add(threading.get_ident())
        return f'button "Go {element_id}"'

    def screenshot(self, filename):
        self.threads.add(threading.get_ident())
        if FakeBrowser.screenshot_fails:
            raise RuntimeError("Page.screenshot: Timeout 30000ms exceeded")
        path = self.dir / filename
        path.write_bytes(b"img")
        return path, "QUJD"


class SessionBase(unittest.TestCase):
    def setUp(self):
        FakeBrowser.instances, FakeBrowser.sensitive, FakeBrowser.after = [], set(), {}
        FakeBrowser.screenshot_fails = FakeBrowser.start_fails = False
        self.tmp = tempfile.TemporaryDirectory()
        self.sessions = []
        root = Path(self.tmp.name)
        self.store, self.media = Store(root / "qa.db"), LocalMedia(root / "runs")
        self.target = self.store.create_target("Staging", "https://staging.example.com", rules="Test cards only")

    def tearDown(self):
        for s in self.sessions:   # close any browser a test left open, before the database folder goes
            s.abort("test over")
        self.tmp.cleanup()

    def session(self, goal="Add one item to the cart", mode="run", max_steps=10, **kw):
        s = QASession(self.store, self.media, self.target, goal, mode=mode, max_steps=max_steps,
                      browser_factory=FakeBrowser, **kw)
        self.sessions.append(s)
        return s

    def steps(self, s):
        return self.store.list_steps(s.run["id"])


class StartTest(SessionBase):
    def test_start_opens_the_site_records_a_running_run_and_returns_rules_and_first_page(self):
        s = self.session()
        text = s.start()
        run = self.store.get_run(s.run["id"])
        self.assertEqual((run["status"], run["mode"], run["model"], run["max_steps"]), ("running", "run", "mcp-client", 10))
        self.assertEqual(FakeBrowser.instances[0].executed[0], ("navigate", {"url": "https://staging.example.com"}))
        self.assertIn("`qa_finish`", text)                      # the renamed tools are explained
        self.assertIn("<test_case>", text)
        self.assertIn("Test cards only", text)                  # the site's own rules reach the other program too
        self.assertIn("You have 10 actions", text)
        self.assertTrue(text.rstrip().endswith('[1] button "Go"'))
        chat = self.store.list_messages(s.conversation["id"])
        self.assertEqual([(m["role"], m["content"]) for m in chat], [("user", "Add one item to the cart")])

    def test_what_the_tester_marked_intended_on_the_site_reaches_the_other_program_too(self):
        chat = self.store.create_conversation(self.target["id"], "Earlier")
        run = self.store.create_run(chat["id"], "explore", "go", "fake")
        bug = self.store.add_bug(run["id"], {"title": "Minus sign dropped", "actual": "shows $50.00",
                                             "url": "https://staging.example.com/invoices/42"})
        self.store.mark_bug_intended(bug["id"], "planned for v2")
        text = self.session().start()
        self.assertIn("<known_intended_behaviour>", text)
        self.assertIn("Minus sign dropped (page /invoices/{id})", text)

    def test_a_site_with_nothing_marked_adds_no_intended_block(self):
        self.assertNotIn("known_intended_behaviour", self.session().start())

    def test_explore_mode_uses_the_explore_rules_and_a_focus_tag(self):
        text = self.session(goal="the cart page", mode="explore").start()
        self.assertIn("<focus>", text)
        self.assertIn("exploratory QA tester", text)

    def test_a_test_case_url_line_is_used_only_on_the_chosen_site(self):
        s = self.session(goal="# Cart\nurl: https://staging.example.com/cart\n\n1. look")
        s.start()
        self.assertEqual(FakeBrowser.instances[0].executed[0][1]["url"], "https://staging.example.com/cart")
        other = self.session(goal="# Cart\nurl: https://evil.example.org/cart\n\n1. look")
        other.start()
        self.assertEqual(FakeBrowser.instances[1].executed[0][1]["url"], "https://staging.example.com")

    def test_the_saved_login_file_is_given_to_the_browser_but_never_shown(self):
        login = Path(self.tmp.name) / "login.json"
        login.write_text("{}")
        self.target = self.store.update_target(self.target["id"], session_path=str(login))
        text = self.session().start()
        self.assertEqual(FakeBrowser.instances[0].session_file, login)
        self.assertNotIn(str(login), text)

    def test_a_relative_login_path_still_reaches_the_browser_when_started_from_another_folder(self):
        """Run 116: Claude Code starts the MCP server in data/claude-cwd, where the stored relative path is wrong."""
        import os
        data = Path(self.tmp.name)
        (data / "sessions").mkdir()
        (data / "sessions" / "target-1.json").write_text("{}")
        elsewhere = data / "claude-cwd"
        elsewhere.mkdir()
        here = os.getcwd()
        os.chdir(elsewhere)
        self.addCleanup(os.chdir, here)
        self.target = self.store.update_target(self.target["id"], session_path="data/sessions/target-1.json")
        self.session().start()
        self.assertEqual(FakeBrowser.instances[0].session_file, data / "sessions" / "target-1.json")

    def test_bad_requests_are_refused_before_anything_is_created(self):
        for kw in ({"goal": "  "}, {"mode": "dance"}):
            with self.subTest(**kw), self.assertRaises(SessionError):
                self.session(**kw)
        self.assertEqual(self.store.list_conversations(), [])

    def test_a_browser_that_will_not_start_ends_the_run_with_an_error(self):
        FakeBrowser.start_fails = True
        s = self.session()
        with self.assertRaises(SessionError):
            s.start()
        run = self.store.get_run(s.run["id"])
        self.assertEqual(run["status"], "error")
        self.assertIn("chrome would not start", run["error"])
        with self.assertRaises(SessionError):
            s.act("click", {"element_id": 1})

    def test_max_steps_is_capped_like_the_web_ui(self):
        self.assertEqual(self.session(max_steps=5000).max_steps, 200)
        self.assertEqual(self.session(max_steps=0).max_steps, 1)


class AdoptTest(SessionBase):
    """A run the web server created (Claude Code launched from the UI): the session records into it."""

    def prepared_run(self, goal="Add one item", mode="run", max_steps=7):
        conv = self.store.create_conversation(self.target["id"], "A chat")
        run = self.store.create_run(conv["id"], mode, goal, "claude-code:sonnet", max_steps=max_steps)
        self.store.update_run(run["id"], status="running")
        self.store.add_message(conv["id"], "user", goal, run_id=run["id"])
        return conv, run

    def test_nothing_new_is_created_and_everything_goes_into_the_existing_run(self):
        conv, run = self.prepared_run()
        s = QASession(self.store, self.media, self.target, run["goal"], mode=run["mode"], max_steps=run["max_steps"],
                      model_label=run["model"], browser_factory=FakeBrowser, adopt_run=run)
        self.sessions.append(s)
        s.start()
        s.act("click", {"element_id": 1})
        s.finish({"verdict": "PASS", "summary": "ok", "checks": []})
        self.assertEqual(len(self.store.list_conversations()), 1)
        self.assertEqual([r["id"] for r in self.store.list_runs(conv["id"])], [run["id"]])
        self.assertEqual(len(self.store.list_steps(run["id"])), 1)
        done = self.store.get_run(run["id"])
        self.assertEqual((done["status"], done["verdict"], done["model"]), ("done", "PASS", "claude-code:sonnet"))
        roles = [m["role"] for m in self.store.list_messages(conv["id"])]
        self.assertEqual(roles, ["user", "agent"])   # the tester's message was already there; only the result is added

    def test_the_budget_is_the_runs_own(self):
        _, run = self.prepared_run(max_steps=1)
        s = QASession(self.store, self.media, self.target, run["goal"], max_steps=run["max_steps"],
                      browser_factory=FakeBrowser, adopt_run=run)
        self.sessions.append(s)
        s.start()
        s.act("click", {"element_id": 1})
        self.assertIn("budget (1) is used up", s.act("click", {"element_id": 1}).text)


class ActTest(SessionBase):
    def test_an_action_returns_the_result_the_page_and_the_budget_and_is_recorded(self):
        s = self.session()
        s.start()
        out = s.act("click", {"element_id": 1})
        self.assertEqual(out.text, f'did click{OBS_SEP}[1] button "Go"\n\n[actions left: 9]')
        self.assertIsNone(out.image_b64)
        (step,) = self.steps(s)
        self.assertEqual((step["n"], step["action"], step["args"], step["result"]), (1, "click", {"element_id": 1}, "did click"))
        self.assertEqual(step["screenshot"], f"local:{s.run['id']}/step_01.jpg")

    def test_snapshots_use_the_shared_default_limits_not_a_private_copy(self):
        # One setting (browser.MAX_ELEMENTS / MAX_TEXT_CHARS) serves both engines, so the session must not override it.
        s = self.session()
        s.start()
        s.act("click", {"element_id": 1})
        (browser,) = FakeBrowser.instances
        self.assertEqual(browser.observe_limits, [(), ()])   # the first page, then the action: no limits passed

    def test_an_action_repeated_on_an_unchanged_page_is_flagged_and_logged(self):
        s = self.session(max_steps=10)
        s.start()
        texts = [s.act("click", {"element_id": 1}).text for _ in range(5)]
        self.assertNotIn("exact action", texts[0] + texts[1])
        self.assertIn('exact action (click button "Go 1") 3 times', texts[2])
        self.assertIn("STOP repeating", texts[4])
        steps = self.steps(s)
        self.assertEqual([st["repeat_warning"] for st in steps], [0, 0, 1, 1, 2])
        self.assertEqual({st["label"] for st in steps}, {'button "Go 1"'})

    def test_only_the_screenshot_tool_returns_an_image(self):
        s = self.session()
        s.start()
        out = s.act("screenshot", {})
        self.assertEqual((out.image_b64, out.mime), ("QUJD", "image/jpeg"))

    def test_an_unknown_action_is_an_error_not_a_step(self):
        s = self.session()
        s.start()
        with self.assertRaises(SessionError):
            s.act("format_disk", {})
        self.assertEqual(self.steps(s), [])

    def test_navigating_off_the_site_is_refused_and_the_browser_is_not_touched(self):
        s = self.session()
        s.start()
        out = s.act("navigate", {"url": "https://other.example.org/x"})
        self.assertIn("refused", out.text)
        self.assertIn("staging.example.com", out.text)
        self.assertEqual(len(FakeBrowser.instances[0].executed), 1)  # only the opening navigate
        self.assertEqual(self.steps(s), [])
        self.assertIn("did navigate", s.act("navigate", {"url": "https://sub.staging.example.com/x"}).text)  # a subdomain is on-site

    def test_landing_off_the_site_by_a_click_adds_a_warning(self):
        FakeBrowser.after = {2: "https://payments.example.net/pay"}   # the first click after the opening navigate
        s = self.session()
        s.start()
        out = s.act("click", {"element_id": 1})
        self.assertIn("WARNING: this left the site under test (payments.example.net). Use go_back now.", out.text)

    def test_the_budget_is_enforced_and_finishing_still_works(self):
        s = self.session(max_steps=2)
        s.start()
        s.act("click", {"element_id": 1})
        s.act("click", {"element_id": 1})
        out = s.act("click", {"element_id": 1})
        self.assertIn("budget (2) is used up", out.text)
        self.assertEqual(len(self.steps(s)), 2)
        self.assertIn("PASS", s.finish({"verdict": "PASS", "summary": "ok", "checks": []}))

    def test_the_last_actions_tell_the_client_to_finish(self):
        s = self.session(max_steps=FINISH_HINT_AT + 3)
        s.start()
        self.assertNotIn("qa_finish", s.act("click", {"element_id": 1}).text)
        self.assertNotIn("qa_finish", s.act("click", {"element_id": 1}).text)
        self.assertIn("call `qa_finish` now", s.act("click", {"element_id": 1}).text)

    def test_arriving_at_the_same_page_again_and_again_is_pointed_out(self):
        s = self.session(max_steps=30)
        s.start()
        texts = []
        for i in range(REPEAT_VISITS):
            FakeBrowser.after = {len(FakeBrowser.instances[0].executed) + 1: "https://staging.example.com/roles?p=%d" % i}
            texts.append(s.act("click", {"element_id": 1}).text)
            FakeBrowser.after = {len(FakeBrowser.instances[0].executed) + 1: "https://staging.example.com/users"}
            s.act("click", {"element_id": 2})
        self.assertNotIn("going round in circles", texts[0] + texts[1])
        self.assertIn(f"https://staging.example.com/roles {REPEAT_VISITS} times", texts[-1])

    def test_text_typed_into_card_fields_never_reaches_the_record(self):
        FakeBrowser.sensitive = {7}
        s = self.session()
        s.start()
        s.act("type", {"element_id": 7, "text": "4111 1111 1111 1111"})
        s.act("type", {"element_id": 3, "text": "Maria"})
        card, name = self.steps(s)
        self.assertEqual(card["args"]["text"], HIDDEN)
        self.assertEqual(name["args"]["text"], "Maria")
        self.assertNotIn("4111", str(self.store.list_steps(s.run["id"])))

    def test_a_failed_screenshot_does_not_end_the_session(self):
        s = self.session()
        s.start()
        FakeBrowser.screenshot_fails = True
        out = s.act("click", {"element_id": 1})
        self.assertIn("did click", out.text)
        self.assertIsNone(self.steps(s)[0]["screenshot"])

    def test_the_browser_is_only_ever_used_from_its_own_thread(self):
        s = self.session()
        s.start()
        callers = []

        def from_another_thread():
            s.act("click", {"element_id": 1})
            callers.append(threading.get_ident())

        t = threading.Thread(target=from_another_thread)
        t.start()
        t.join()
        s.act("click", {"element_id": 1})
        (used,) = FakeBrowser.instances[0].threads
        self.assertNotIn(used, callers + [threading.get_ident()])


class ReportTest(SessionBase):
    BUG = {"title": "Total is wrong", "severity": "major", "steps_to_reproduce": ["add item"],
           "expected": "$20.00", "actual": "$0.00", "evidence": "text on page"}

    def test_a_bug_is_saved_at_once_with_its_page_and_screenshot(self):
        s = self.session()
        s.start()
        self.assertIn("Bug #1 recorded", s.report_bug(self.BUG))
        (bug,) = self.store.list_bugs(run_id=s.run["id"])
        self.assertEqual((bug["title"], bug["source"], bug["url"]), ("Total is wrong", "agent", "https://staging.example.com"))
        self.assertEqual(bug["screenshot"], f"local:{s.run['id']}/bug_01.png")

    def test_finish_closes_the_run_and_writes_the_chat_reply(self):
        s = self.session()
        s.start()
        s.act("click", {"element_id": 1})
        out = s.finish({"verdict": "PASS", "summary": "Cart shows 1.", "checks": [{"expected": "1", "actual": "1", "passed": True}]})
        self.assertIn("PASS", out)
        run = self.store.get_run(s.run["id"])
        self.assertEqual((run["status"], run["verdict"], run["summary"]), ("done", "PASS", "Cart shows 1."))
        self.assertTrue(run["finished_at"])
        reply = self.store.list_messages(s.conversation["id"])[-1]
        self.assertEqual(reply["role"], "agent")
        self.assertIn("1 step(s)", reply["content"])
        self.assertTrue(FakeBrowser.instances[0].closed)
        with self.assertRaises(SessionError):
            s.act("click", {"element_id": 1})

    def test_a_pass_cannot_stand_when_a_check_failed_or_was_skipped(self):
        s = self.session()
        s.start()
        s.finish({"verdict": "PASS", "summary": "ok", "checks": [{"expected": "total $20", "actual": "$0", "passed": False}]})
        self.assertEqual(self.store.get_run(s.run["id"])["verdict"], "FAIL")
        t = self.session()
        t.start()
        t.finish({"verdict": "PASS", "summary": "ok", "checks": [], "not_checked": ["case 2 of 3"]})
        self.assertEqual(self.store.get_run(t.run["id"])["verdict"], "BLOCKED")

    def test_bugs_sent_with_the_verdict_are_saved_but_not_twice(self):
        s = self.session()
        s.start()
        s.report_bug(self.BUG)
        extra = {**self.BUG, "title": "Cart icon missing"}
        s.finish({"verdict": "FAIL", "summary": "bad", "checks": [], "bugs": [self.BUG, extra]})
        titles = sorted(b["title"] for b in self.store.list_bugs(run_id=s.run["id"]))
        self.assertEqual(titles, ["Cart icon missing", "Total is wrong"])

    def test_console_errors_become_auto_detected_bugs(self):
        s = self.session()
        s.start()
        FakeBrowser.instances[0].events.append({"kind": "console", "text": "TypeError: x is undefined"})
        s.finish({"verdict": "PASS", "summary": "ok", "checks": []})
        auto = [b for b in self.store.list_bugs(run_id=s.run["id"]) if b["source"] == "auto"]
        self.assertEqual(len(auto), 1)
        self.assertIn("TypeError", auto[0]["title"])

    def test_an_exploration_with_bugs_ends_as_fail_and_without_as_pass(self):
        s = self.session(goal="the cart", mode="explore")
        s.start()
        s.report_bug(self.BUG)
        s.finish({"summary": "found one", "areas_covered": ["cart"]})
        self.assertEqual(self.store.get_run(s.run["id"])["verdict"], "FAIL")
        t = self.session(goal="the cart", mode="explore")
        t.start()
        t.finish({"summary": "nothing", "areas_covered": ["cart"]})
        self.assertEqual(self.store.get_run(t.run["id"])["verdict"], "PASS")

    def test_abort_marks_the_run_cancelled_and_closes_the_browser(self):
        s = self.session()
        s.start()
        s.abort("the client disconnected")
        run = self.store.get_run(s.run["id"])
        self.assertEqual(run["status"], "cancelled")
        self.assertIn("the client disconnected", self.store.list_messages(s.conversation["id"])[-1]["content"])
        self.assertTrue(FakeBrowser.instances[0].closed)
        s.abort("again")   # harmless the second time


class SchemaTest(unittest.TestCase):
    def test_browser_tools_come_from_the_loops_own_schemas(self):
        self.assertEqual({t["name"] for t in ACTION_TOOLS}, {t["name"] for t in TOOLS} - {"finish"})
        self.assertEqual(ACTION_NAMES, {t["name"] for t in ACTION_TOOLS})
        self.assertNotIn("finish", ACTION_NAMES)

    def test_finish_and_report_bug_tools(self):
        self.assertEqual(FINISH_TOOL["parameters"]["required"], ["summary"])
        for key in ("verdict", "checks", "not_checked", "bugs", "areas_covered", "blocked"):
            self.assertIn(key, FINISH_TOOL["parameters"]["properties"])
        self.assertEqual(REPORT_BUG_TOOL["name"], "qa_report_bug")
        self.assertIn("title", REPORT_BUG_TOOL["parameters"]["required"])


if __name__ == "__main__":
    unittest.main()
