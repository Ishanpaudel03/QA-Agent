"""Pause and Play end to end: real RunManager, real agent loop, real Chromium on the demo shop.

Only the model is scripted. Its second answer waits on a gate, which stands in for a slow model
call, so the test decides exactly when Pause is pressed.
"""

import json
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path

from qa_agent.jobs import RunManager
from qa_agent.llm import Reply, ToolCall
from qa_agent.media import LocalMedia
from qa_agent.store import Store

try:
    from qa_agent.browser import Browser  # noqa: F401  (only to know Playwright is installed)
    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False

ROOT = Path(__file__).resolve().parent.parent


def call(name, args):
    raw = json.dumps(args)
    tc = ToolCall(id=f"id_{name}", name=name, args=args, raw_args=raw)
    return Reply(text="", tool_calls=[tc], input_tokens=10, output_tokens=5, message={
        "role": "assistant", "content": "",
        "tool_calls": [{"id": tc.id, "type": "function", "function": {"name": name, "arguments": raw}}]})


def latest_page(messages) -> str:
    for m in reversed(messages):
        c = m.get("content")
        if m["role"] == "tool":
            return c
        if m["role"] == "user" and isinstance(c, list):
            return c[-1]["text"]
    return ""


def element_id(messages, pattern) -> int:
    return int(re.search(r"\[(\d+)\] " + pattern, latest_page(messages)).group(1))


class ScriptedModel:
    provider, model = "fake", "scripted"

    def __init__(self):
        self.seen = []                     # the messages sent on each call
        self.release_second = threading.Event()

    def chat(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        n = len(self.seen)
        if n == 1:
            return call("click", {"element_id": element_id(messages, r'button "Add to cart" in "T-Shirt')})
        if n == 2:
            self.release_second.wait(10)   # a slow model call: Pause is pressed while we wait here
            return call("click", {"element_id": element_id(messages, r'a "Cart \(1\)"')})
        return call("finish", {"verdict": "PASS", "summary": "ok", "checks": [], "bugs": []})


def wait_for(condition, seconds=15.0):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class PauseFlowTest(unittest.TestCase):
    def test_pause_holds_after_the_current_step_and_play_continues_in_a_real_browser(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "qa.db")
        model = ScriptedModel()
        runs = RunManager(store, LocalMedia(Path(tmp.name) / "runs"), make_client=lambda: model,
                          model_label="fake:scripted")
        self.addCleanup(runs.shutdown)
        shop = (ROOT / "demo" / "shop.html").as_uri()
        target = store.create_target("Demo", shop)  # the chosen site is the demo page: a `url:` line only counts on the chosen site
        chat = store.create_conversation(target["id"], "New chat")

        goal = f"# Add to cart\nurl: {shop}\n\n## Steps\n1. Add the T-Shirt\n2. Open the cart"
        run = runs.submit(chat["id"], "run", goal)
        steps = lambda: len(store.list_steps(run["id"]))
        statuses = lambda: [e["data"]["status"] for e in runs._events[run["id"]] if e["type"] == "status"]

        self.assertTrue(wait_for(lambda: steps() == 1), "step 1 should finish")
        self.assertTrue(runs.pause(run["id"]))              # pressed while the model is "thinking"
        model.release_second.set()
        self.assertTrue(wait_for(lambda: "paused" in statuses()), "the run should hold at its next checkpoint")
        self.assertEqual(steps(), 2, "the step in flight finished, then it held")
        time.sleep(0.5)
        self.assertEqual(steps(), 2)
        self.assertEqual(len(model.seen), 2, "no model call is made while paused")

        self.assertTrue(runs.play(run["id"]))
        runs.wait_idle()
        done = store.get_run(run["id"])
        self.assertEqual((done["status"], done["verdict"]), ("done", "PASS"))
        self.assertEqual(statuses(), ["running", "paused", "running"])

        # After Play the model was shown the page as it is now, before it chose its next action.
        note, page = model.seen[2][-1]["content"]
        self.assertIn("paused and then continued", note["text"])
        self.assertIn("Cart (1)", page["text"])


if __name__ == "__main__":
    unittest.main()
