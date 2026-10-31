"""Tests for media.py, jobs.py and server.py with a fake agent: no browser, no API key."""

import tempfile
import threading
import unittest
from pathlib import Path

from qa_agent.agent import CaseResult, Step
from qa_agent.jobs import RunManager, build_brief
from qa_agent.media import LocalMedia
from qa_agent.store import Store

try:
    from fastapi.testclient import TestClient

    from qa_agent.server import _csv_safe, create_app
except ImportError:  # FastAPI/httpx not installed: skip the API tests, keep the rest
    TestClient = None


def fake_run_case(case, art, client, on_step=None, on_bug=None, should_stop=None, explore=False, **kw):
    """Acts like run_case: writes a screenshot, reports a step and a bug, logs one console error."""
    art = Path(art)
    art.mkdir(parents=True, exist_ok=True)
    fake_run_case.briefs.append(case.body)
    fake_run_case.headless.append(kw.get("headless"))
    fake_run_case.max_steps.append(kw.get("max_steps"))
    (art / "step_01.jpg").write_bytes(b"\xff\xd8jpeg")
    on_step(Step(1, "click", {"element_id": 4}, "Clicked [4]", "step_01.jpg", "open the invoice"))
    gate = fake_run_case.gate
    if gate:
        gate.wait(5)  # lets a test cancel while the run is "in progress"
    if should_stop():
        return CaseResult(case=case, model="fake", summary="Cancelled by the user after 1 step(s).",
                          steps=[Step(1, "click", {}, "", None)])
    (art / "bug_01.png").write_bytes(b"\x89PNG")
    bug = {"title": "Total is 1 cent off", "severity": "major", "steps_to_reproduce": ["Open invoice"],
           "expected": "$50.18", "actual": "$50.17", "evidence": "Total $50.17", "url": case.url,
           "screenshot": "bug_01.png"}
    if explore:
        on_bug(bug)
    return CaseResult(case=case, model="fake", verdict=fake_run_case.verdict, summary="Found a rounding bug.",
                      bugs=[bug], steps=[Step(1, "click", {}, "", None)], input_tokens=900, output_tokens=40,
                      events=[{"kind": "network", "text": "GET /api/x -> HTTP 500"}])


fake_run_case.briefs = []
fake_run_case.headless = []
fake_run_case.max_steps = []
fake_run_case.gate = None
fake_run_case.verdict = "FAIL"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = Store(root / "qa.db")
        self.media = LocalMedia(root / "runs")
        self.runs = RunManager(self.store, self.media, make_client=lambda: object(), model_label="fake:model",
                               run_case_fn=fake_run_case)
        fake_run_case.briefs, fake_run_case.headless, fake_run_case.gate = [], [], None
        fake_run_case.max_steps = []
        fake_run_case.verdict = "FAIL"
        self.target = self.store.create_target("Staging", "https://staging.example.com", rules="Test cards only")
        self.chat = self.store.create_conversation(self.target["id"], "New chat")

    def tearDown(self):
        self.runs.shutdown()
        self.tmp.cleanup()


class MediaTest(Base):
    def test_refs_urls_and_safe_lookup(self):
        d = self.media.run_dir(7)
        d.mkdir(parents=True)
        (d / "step_01.jpg").write_bytes(b"x")
        ref = self.media.put(7, d / "step_01.jpg")
        self.assertEqual(ref, "local:7/step_01.jpg")
        self.assertEqual(self.media.url(ref), "/api/media/7/step_01.jpg")
        self.assertEqual(self.media.resolve(7, "step_01.jpg"), (d / "step_01.jpg").resolve())
        for bad in ["../../qa.db", "..", ".env", "a/b.jpg", "missing.jpg"]:
            self.assertIsNone(self.media.resolve(7, bad), bad)

    def test_put_refuses_files_outside_the_run_folder(self):
        with self.assertRaises(ValueError):
            self.media.put(7, Path(self.tmp.name) / "qa.db")


class RunManagerTest(Base):
    def test_explore_run_saves_steps_bugs_auto_errors_and_reply(self):
        run = self.runs.submit(self.chat["id"], "explore", "test invoices")
        self.runs.wait_idle()
        events = [ev["type"] for _, ev in self.runs.follow(run["id"])]
        self.assertEqual(events, ["status", "step", "bug", "bug", "message", "done"])

        done = self.store.get_run(run["id"])
        self.assertEqual((done["status"], done["verdict"], done["input_tokens"]), ("done", "FAIL", 900))
        steps = self.store.list_steps(run["id"])
        self.assertEqual(steps[0]["screenshot"], f"local:{run['id']}/step_01.jpg")
        bugs = self.store.list_bugs(run_id=run["id"])
        self.assertEqual([(b["source"], b["severity"]) for b in bugs], [("agent", "major"), ("auto", "unrated")])
        self.assertTrue((self.media.run_dir(run["id"]) / "report.md").is_file())
        reply = self.store.list_messages(self.chat["id"])[-1]
        self.assertEqual(reply["role"], "agent")
        self.assertIn("1 bug(s) · 1 auto-detected error(s)", reply["content"])

    def test_follow_up_brief_includes_rules_and_earlier_bugs(self):
        self.runs.submit(self.chat["id"], "explore", "test invoices")
        self.runs.wait_idle()
        self.runs.submit(self.chat["id"], "explore", "now test credit memos")
        self.runs.wait_idle()
        first, second = fake_run_case.briefs
        self.assertIn("Test cards only", first)
        self.assertNotIn("earlier_in_this_chat", first)
        self.assertIn("[major] Total is 1 cent off", second)

    def test_scripted_run_saves_bugs_from_finish(self):
        run = self.runs.submit(self.chat["id"], "run", "# Check total\n## Expected\n- total $50.18")
        self.runs.wait_idle()
        titles = [b["title"] for b in self.store.list_bugs(run_id=run["id"]) if b["source"] == "agent"]
        self.assertEqual(titles, ["Total is 1 cent off"])

    def test_cancel_stops_a_running_run(self):
        fake_run_case.gate = threading.Event()
        run = self.runs.submit(self.chat["id"], "explore", "test invoices")
        for _, ev in self.runs.follow(run["id"]):
            if ev and ev["type"] == "step":
                break  # the run is now in progress
        self.assertTrue(self.runs.cancel(run["id"]))
        fake_run_case.gate.set()
        self.runs.wait_idle()
        done = self.store.get_run(run["id"])
        self.assertEqual((done["status"], done["verdict"]), ("cancelled", None))
        self.assertFalse(self.runs.cancel(run["id"]))  # already finished

    def test_a_crashing_run_is_reported_not_fatal(self):
        self.runs.make_client = lambda: (_ for _ in ()).throw(RuntimeError("OPENROUTER_API_KEY is not set"))
        run = self.runs.submit(self.chat["id"], "explore", "x")
        self.runs.wait_idle()
        self.assertEqual(self.store.get_run(run["id"])["status"], "error")
        self.assertIn("OPENROUTER_API_KEY", self.store.list_messages(self.chat["id"])[-1]["content"])

    def test_each_run_chooses_a_visible_or_hidden_browser(self):
        self.runs.submit(self.chat["id"], "explore", "watch me", headed=True)
        self.runs.submit(self.chat["id"], "explore", "hidden")
        self.runs.wait_idle()
        self.assertEqual(fake_run_case.headless, [False, True])  # default: the server's --headed, off here

    def test_each_run_uses_its_own_step_budget_or_the_default(self):
        self.runs.submit(self.chat["id"], "explore", "quick look", max_steps=15)
        self.runs.submit(self.chat["id"], "explore", "default depth")  # no budget: the server default (40)
        self.runs.wait_idle()
        self.assertEqual(fake_run_case.max_steps, [15, 40])

    def test_blocked_without_a_saved_login_says_how_to_log_in(self):
        fake_run_case.verdict = "BLOCKED"
        self.runs.submit(self.chat["id"], "explore", "test warehouses")
        self.runs.wait_idle()
        self.assertIn("no saved login", self.store.list_messages(self.chat["id"])[-1]["content"])

    def test_build_brief_caps_earlier_bug_titles(self):
        bugs = [{"severity": "minor", "title": f"bug {i}"} for i in range(100)]
        runs = [{"id": 1, "mode": "explore", "verdict": "FAIL", "status": "done", "summary": "s", "goal": "g"}]
        brief = build_brief("go", {"rules": ""}, runs, bugs)
        self.assertIn("bug 29", brief)
        self.assertNotIn("bug 30", brief)


@unittest.skipIf(TestClient is None, "fastapi/httpx not installed")
class ApiTest(Base):
    def setUp(self):
        super().setUp()
        self.logins = []

        def fake_login(url, path, timeout_s):
            self.logins.append(url)
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text("{}")
            return True

        app = create_app(self.store, self.media, self.runs, Path(self.tmp.name) / "sessions",
                         login_fn=fake_login, key_env="QA_TEST_KEY_NOT_SET")
        self.api = TestClient(app, base_url="http://localhost")

    def test_targets_validate_and_hide_session_path(self):
        bad = self.api.post("/api/targets", json={"name": "x", "base_url": "javascript:alert(1)"})
        self.assertEqual(bad.status_code, 422)
        t = self.api.post("/api/targets", json={"name": "Demo", "base_url": "https://demo.example.com"}).json()
        self.assertEqual(t["logged_in"], False)
        r = self.api.post(f"/api/targets/{t['id']}/login", json={})
        self.assertEqual(r.json()["logged_in"], True)
        self.assertNotIn("session_path", r.json())
        self.assertEqual(self.logins, ["https://demo.example.com"])

    def test_chat_flow_end_to_end(self):
        r = self.api.post(f"/api/conversations/{self.chat['id']}/messages",
                          json={"text": "Test the invoices page\nmore detail", "mode": "explore"})
        self.assertEqual(r.status_code, 201)
        run_id = r.json()["run"]["id"]

        with self.api.stream("GET", f"/api/runs/{run_id}/events") as s:
            body = "".join(s.iter_text())
        self.assertIn("event: step", body)
        self.assertTrue(body.rstrip().endswith("}") and "event: done" in body)

        chat = self.api.get(f"/api/conversations/{self.chat['id']}").json()
        self.assertEqual(chat["conversation"]["title"], "Test the invoices page")
        self.assertEqual([m["role"] for m in chat["messages"]], ["user", "agent"])

        run = self.api.get(f"/api/runs/{run_id}").json()
        shot = run["steps"][0]["screenshot_url"]
        self.assertEqual(self.api.get(shot).content, b"\xff\xd8jpeg")
        self.assertEqual(self.api.get(f"/api/media/{run_id}/..%2F..%2Fqa.db").status_code, 404)

        bugs = self.api.get(f"/api/conversations/{self.chat['id']}/bugs?severity=major").json()
        self.assertEqual([b["title"] for b in bugs], ["Total is 1 cent off"])
        csv_text = self.api.get(f"/api/conversations/{self.chat['id']}/bugs.csv").text
        self.assertTrue(csv_text.startswith("id,severity,source,title"))
        self.assertIn("Total is 1 cent off", csv_text)

        self.assertEqual(self.api.delete(f"/api/conversations/{self.chat['id']}/bugs").status_code, 204)
        self.assertEqual(self.api.get(f"/api/conversations/{self.chat['id']}/bugs").json(), [])

        self.assertEqual(self.api.delete(f"/api/conversations/{self.chat['id']}").status_code, 204)
        self.assertFalse(self.media.run_dir(run_id).exists())

    def test_show_browser_is_saved_on_the_run(self):
        r = self.api.post(f"/api/conversations/{self.chat['id']}/messages",
                          json={"text": "x", "show_browser": True}).json()
        self.assertEqual(r["run"]["headed"], 1)

    def test_max_steps_is_saved_on_the_run_and_capped(self):
        r = self.api.post(f"/api/conversations/{self.chat['id']}/messages",
                          json={"text": "x", "max_steps": 80})
        self.assertEqual(r.json()["run"]["max_steps"], 80)
        # Blank uses the server default; an absurd budget is rejected before it can spend.
        d = self.api.post(f"/api/conversations/{self.chat['id']}/messages", json={"text": "x"})
        self.assertEqual(d.json()["run"]["max_steps"], 40)
        self.assertEqual(self.api.post(f"/api/conversations/{self.chat['id']}/messages",
                                       json={"text": "x", "max_steps": 100000}).status_code, 422)

    def test_test_case_heading_becomes_a_clean_title(self):
        self.api.post(f"/api/conversations/{self.chat['id']}/messages",
                      json={"text": "# Cart total accounts for quantity\n## Steps", "mode": "run"})
        self.assertEqual(self.store.get_conversation(self.chat["id"])["title"], "Cart total accounts for quantity")

    def test_can_switch_chat_target_before_sending(self):
        other = self.store.create_target("Prod", "https://prod.example.com")
        r = self.api.patch(f"/api/conversations/{self.chat['id']}", json={"target_id": other["id"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["target_id"], other["id"])
        detail = self.api.get(f"/api/conversations/{self.chat['id']}").json()
        self.assertEqual(detail["target"]["name"], "Prod")
        self.assertEqual(self.api.patch(f"/api/conversations/{self.chat['id']}",
                                        json={"target_id": 999}).status_code, 404)

    def test_rejects_foreign_host_and_cross_site_posts(self):
        self.assertEqual(self.api.get("/api/status", headers={"host": "evil.example.com"}).status_code, 403)
        r = self.api.post(f"/api/conversations/{self.chat['id']}/messages", json={"text": "x"},
                          headers={"origin": "https://evil.example.com"})
        self.assertEqual(r.status_code, 403)
        ok = self.api.post(f"/api/conversations/{self.chat['id']}/messages", json={"text": "x"},
                           headers={"origin": "http://localhost:5173"})
        self.assertEqual(ok.status_code, 201)

    def test_status_never_returns_the_key(self):
        s = self.api.get("/api/status").json()
        self.assertEqual(s["model"], "fake:model")
        self.assertIs(s["api_key_set"], False)

    def test_unknown_ids_and_bad_input(self):
        self.assertEqual(self.api.get("/api/conversations/999").status_code, 404)
        self.assertEqual(self.api.post(f"/api/conversations/{self.chat['id']}/messages",
                                       json={"text": ""}).status_code, 422)
        self.assertEqual(self.api.post(f"/api/conversations/{self.chat['id']}/messages",
                                       json={"text": "x", "mode": "delete"}).status_code, 422)

    def test_csv_cells_cannot_become_formulas(self):
        self.assertEqual(_csv_safe("=HYPERLINK(\"http://x\")"), "'=HYPERLINK(\"http://x\")")
        self.assertEqual(_csv_safe("-25 became +$25"), "'-25 became +$25")
        self.assertEqual(_csv_safe("Total $50.17"), "Total $50.17")


if __name__ == "__main__":
    unittest.main()
