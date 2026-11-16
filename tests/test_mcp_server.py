"""The MCP layer: tool list, tool calls through a real MCP client session (in memory), and one real stdio start.

Skipped when the optional `mcp` package is not installed (it needs Python 3.10+; see requirements-mcp.txt).
"""

import sys
import tempfile
import unittest
from pathlib import Path

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.shared.memory import create_connected_server_and_client_session

    from qa_agent.mcp_server import ALL_TOOLS, QAService, build_server
    HAVE_MCP = True
except ImportError:
    HAVE_MCP = False

from qa_agent.agent import TOOLS
from qa_agent.media import LocalMedia
from qa_agent.store import Store
from tests.test_session import FakeBrowser

ROOT = Path(__file__).resolve().parent.parent


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if c.type == "text")


@unittest.skipUnless(HAVE_MCP, "the mcp package is not installed (Python 3.10+, requirements-mcp.txt)")
class McpToolsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakeBrowser.instances, FakeBrowser.sensitive, FakeBrowser.after = [], set(), {}
        FakeBrowser.screenshot_fails = FakeBrowser.start_fails = False
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store, self.media = Store(root / "qa.db"), LocalMedia(root / "runs")
        self.store.create_target("Staging", "https://staging.example.com")
        self.service = QAService(self.store, self.media, browser_factory=FakeBrowser)

    def tearDown(self):
        self.service.shutdown()
        self.tmp.cleanup()

    def connect(self):
        return create_connected_server_and_client_session(build_server(self.service))

    async def test_the_tool_list_is_the_loops_browser_tools_plus_the_qa_tools(self):
        async with self.connect() as client:
            names = [t.name for t in (await client.list_tools()).tools]
        browser = [t["name"] for t in TOOLS if t["name"] != "finish"]
        self.assertEqual(names[:len(browser)], browser)
        self.assertEqual(set(names[len(browser):]), {"qa_list_sites", "qa_start", "qa_report_bug", "qa_finish",
                                                     "qa_list_chats", "qa_list_runs", "qa_get_run", "qa_list_bugs"})
        self.assertEqual(len(names), len(ALL_TOOLS))

    async def test_a_whole_session_through_the_protocol_is_saved_as_a_run(self):
        async with self.connect() as client:
            sites = await client.call_tool("qa_list_sites", {})
            self.assertIn('"name": "Staging"', text_of(sites))
            self.assertIn('"logged_in": false', text_of(sites))
            started = await client.call_tool("qa_start", {"site": "staging", "goal": "Add an item", "max_steps": 5})
            self.assertFalse(started.isError)
            self.assertIn("Run #1. You have 5 actions.", text_of(started))
            clicked = await client.call_tool("click", {"element_id": 1})
            self.assertIn("[actions left: 4]", text_of(clicked))
            shot = await client.call_tool("screenshot", {})
            self.assertEqual([c.type for c in shot.content], ["text", "image"])
            await client.call_tool("qa_report_bug", {"title": "Bad total", "severity": "major", "steps_to_reproduce": ["x"],
                                                     "expected": "a", "actual": "b", "evidence": "c"})
            done = await client.call_tool("qa_finish", {"verdict": "FAIL", "summary": "Total is wrong", "checks": []})
            self.assertIn("Session finished: FAIL", text_of(done))
            run = await client.call_tool("qa_get_run", {"run_id": 1})
            self.assertIn('"verdict": "FAIL"', text_of(run))
            self.assertNotIn("local:", text_of(run))          # no storage references leave the server
            bugs = await client.call_tool("qa_list_bugs", {"run_id": 1})
            self.assertIn("Bad total", text_of(bugs))
            runs = await client.call_tool("qa_list_runs", {})
            self.assertIn('"status": "done"', text_of(runs))
        self.assertEqual(self.store.get_run(1)["status"], "done")

    def _chat_with_bug(self, title, bug_title, source="agent"):
        chat = self.store.create_conversation(1, title)
        run = self.store.create_run(chat["id"], "run", "goal", "test-model")
        self.store.add_bug(run["id"], {"title": bug_title, "severity": "major", "steps_to_reproduce": ["x"], "expected": "a",
                                       "actual": "b", "evidence": "c", "url": "https://staging.example.com/", "screenshot": None},
                           source=source)
        return chat, run

    async def test_the_bugs_of_a_whole_chat_can_be_asked_for(self):
        archive, archive_run = self._chat_with_bug("Customer archive", "Archive button does nothing")
        orders, _ = self._chat_with_bug("Manual orders", "Total ignores discount")
        self.store.add_bug(archive_run["id"], {"title": "GET /api/x failed", "severity": "unrated", "steps_to_reproduce": [],
                                               "expected": "", "actual": "", "evidence": "", "url": "", "screenshot": None},
                           source="auto")
        async with self.connect() as client:
            chats = text_of(await client.call_tool("qa_list_chats", {}))
            self.assertIn("Customer archive", chats)
            self.assertIn("Manual orders", chats)
            self.assertIn('"site": "Staging"', chats)
            bugs = text_of(await client.call_tool("qa_list_bugs", {"chat_id": archive["id"]}))
            self.assertIn("Archive button does nothing", bugs)
            self.assertIn("GET /api/x failed", bugs)           # automatic findings come with their source
            self.assertIn('"source": "auto"', bugs)
            self.assertNotIn("Total ignores discount", bugs)   # another chat's bug stays out
            runs = text_of(await client.call_tool("qa_list_runs", {"chat_id": orders["id"]}))
            self.assertIn(f'"chat_id": {orders["id"]}', runs)
            self.assertNotIn(f'"chat_id": {archive["id"]}', runs)
            everything = text_of(await client.call_tool("qa_list_runs", {}))
            self.assertIn(f'"chat_id": {archive["id"]}', everything)

    async def test_bug_listing_needs_exactly_one_of_run_or_chat_and_a_real_id(self):
        chat, run = self._chat_with_bug("Customer archive", "Archive button does nothing")
        async with self.connect() as client:
            neither = await client.call_tool("qa_list_bugs", {})
            both = await client.call_tool("qa_list_bugs", {"run_id": run["id"], "chat_id": chat["id"]})
            missing_chat = await client.call_tool("qa_list_bugs", {"chat_id": 999})
            missing_run = await client.call_tool("qa_list_bugs", {"run_id": 999})
            for result in (neither, both):
                self.assertTrue(result.isError)
                self.assertIn("exactly one of run_id or chat_id", text_of(result))
            self.assertIn("qa_list_chats", text_of(missing_chat))
            self.assertTrue(missing_chat.isError and missing_run.isError)
            self.assertIn("no run #999", text_of(missing_run))
            one_run = text_of(await client.call_tool("qa_list_bugs", {"run_id": run["id"]}))
            self.assertIn("Archive button does nothing", one_run)

    async def test_errors_come_back_as_tool_errors_not_crashes(self):
        async with self.connect() as client:
            no_session = await client.call_tool("click", {"element_id": 1})
            self.assertTrue(no_session.isError)
            self.assertIn("call qa_list_sites, then qa_start", text_of(no_session))
            unknown = await client.call_tool("qa_start", {"site": "nope", "goal": "x"})
            self.assertTrue(unknown.isError)
            self.assertIn("Known sites: Staging (id 1)", text_of(unknown))
            bad_args = await client.call_tool("click", {"element_id": "not a number"})
            self.assertTrue(bad_args.isError)
            await client.call_tool("qa_start", {"site": 1, "goal": "x"})
            second = await client.call_tool("qa_start", {"site": 1, "goal": "y"})
            self.assertTrue(second.isError)
            self.assertIn("still open", text_of(second))

    async def test_navigating_off_site_is_refused_through_the_protocol(self):
        async with self.connect() as client:
            await client.call_tool("qa_start", {"site": 1, "goal": "x"})
            out = await client.call_tool("navigate", {"url": "https://evil.example.org"})
            self.assertIn("refused", text_of(out))

    async def test_closing_the_connection_closes_the_browser_and_marks_the_run(self):
        async with self.connect() as client:
            await client.call_tool("qa_start", {"site": 1, "goal": "x"})
        self.assertEqual(self.store.get_run(1)["status"], "cancelled")
        self.assertTrue(FakeBrowser.instances[0].closed)

    async def test_an_idle_session_is_closed(self):
        async with self.connect() as client:
            await client.call_tool("qa_start", {"site": 1, "goal": "x"})
            self.assertFalse(self.service.abort_if_idle(limit_s=3600))
            self.assertTrue(self.service.abort_if_idle(limit_s=-1))
            self.assertEqual(self.store.get_run(1)["status"], "cancelled")
            again = await client.call_tool("click", {"element_id": 1})
            self.assertTrue(again.isError)


@unittest.skipUnless(HAVE_MCP, "the mcp package is not installed (Python 3.10+, requirements-mcp.txt)")
class AdoptedRunTest(unittest.IsolatedAsyncioTestCase):
    """The web UI launched Claude Code for run N: qa_start must record into it and ignore what the model sends."""

    def setUp(self):
        FakeBrowser.instances, FakeBrowser.sensitive, FakeBrowser.after = [], set(), {}
        FakeBrowser.screenshot_fails = FakeBrowser.start_fails = False
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store, self.media = Store(root / "qa.db"), LocalMedia(root / "runs")
        self.target = self.store.create_target("Staging", "https://staging.example.com")
        self.other = self.store.create_target("Other", "https://other.example.com")
        conv = self.store.create_conversation(self.target["id"], "chat")
        self.run = self.store.create_run(conv["id"], "run", "THE REAL TEST CASE", "claude-code:opus", max_steps=3)
        self.store.update_run(self.run["id"], status="running")
        self.service = QAService(self.store, self.media, browser_factory=FakeBrowser, adopt_run_id=self.run["id"])

    def tearDown(self):
        self.service.shutdown()
        self.tmp.cleanup()

    def connect(self):
        return create_connected_server_and_client_session(build_server(self.service))

    async def test_qa_start_ignores_the_models_arguments_and_uses_the_runs_own(self):
        async with self.connect() as client:
            out = await client.call_tool("qa_start", {"site": "Other", "goal": "SOMETHING ELSE", "mode": "explore",
                                                      "max_steps": 200, "show_browser": True})
            text = text_of(out)
            self.assertIn("THE REAL TEST CASE", text)
            self.assertNotIn("SOMETHING ELSE", text)
            self.assertIn("You have 3 actions", text)
            self.assertIn("<test_case>", text)                                      # mode run, not the requested explore
            self.assertEqual(FakeBrowser.instances[0].executed[0][1]["url"], "https://staging.example.com")
            self.assertEqual(len(self.store.list_runs(self.store.get_run(self.run["id"])["conversation_id"])), 1)
            self.assertEqual(len(self.store.list_conversations()), 1)

    async def test_it_serves_one_run_only(self):
        async with self.connect() as client:
            await client.call_tool("qa_start", {"site": 1, "goal": "x"})
            await client.call_tool("qa_finish", {"verdict": "PASS", "summary": "ok", "checks": []})
            again = await client.call_tool("qa_start", {"site": 1, "goal": "x"})
            self.assertTrue(again.isError)
            self.assertIn("already been started", text_of(again))

    async def test_a_run_that_is_not_waiting_for_a_session_is_refused(self):
        self.store.update_run(self.run["id"], status="done")
        async with self.connect() as client:
            out = await client.call_tool("qa_start", {"site": 1, "goal": "x"})
            self.assertTrue(out.isError)
            self.assertIn("not waiting for a session", text_of(out))


@unittest.skipUnless(HAVE_MCP, "the mcp package is not installed (Python 3.10+, requirements-mcp.txt)")
class McpStdioTest(unittest.IsolatedAsyncioTestCase):
    async def test_the_real_command_starts_over_stdio_and_keeps_stdout_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            params = StdioServerParameters(command=sys.executable, args=["-m", "qa_agent", "mcp", "--data", tmp], cwd=str(ROOT))
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as client:
                    info = await client.initialize()
                    self.assertEqual(info.serverInfo.name, "qa-agent")
                    self.assertIn("qa_start", info.instructions)
                    tools = await client.list_tools()
                    self.assertIn("qa_start", [t.name for t in tools.tools])
                    sites = await client.call_tool("qa_list_sites", {})
                    self.assertEqual(text_of(sites).strip(), "[]")


if __name__ == "__main__":
    unittest.main()
