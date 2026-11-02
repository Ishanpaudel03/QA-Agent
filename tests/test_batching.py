"""Several actions in one model reply, in a real Chromium: only the last one waits for the page.

A model that fills a form sends all its `type` actions in one reply and reads the page once, after
the last. Waiting for the page to settle after every field wasted ~1.4 s each and put a full page
snapshot into the conversation for each; the ids also all come from ONE observation, so they must stay valid.
"""

import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import quote

from qa_agent.agent import run_case
from qa_agent.cases import TestCase
from qa_agent.llm import Reply, ToolCall

try:
    from qa_agent.browser import Browser
    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False

FORM = """<!doctype html><title>Form</title><body>
<label>First name <input id=first></label><br><label>Last name <input id=last></label><br>
<label>City <input id=city></label><br><button>Save</button>
<p id=mirror></p>
<script>for (const i of document.querySelectorAll('input')) i.addEventListener('input', () =>
  mirror.textContent = [...document.querySelectorAll('input')].map(x => x.value).join('|'));</script></body>"""
URL = "data:text/html;charset=utf-8," + quote(FORM)


def reply_with(*actions):
    tool_calls = [ToolCall(id=f"id_{n}", name=name, args=args, raw_args="{}") for n, (name, args) in enumerate(actions)]
    message = {"role": "assistant", "content": "", "tool_calls": [
        {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": "{}"}} for tc in tool_calls]}
    return Reply(text="", tool_calls=tool_calls, message=message, input_tokens=100, output_tokens=10)


class ScriptedModel:
    provider, model = "fake", "scripted"

    def __init__(self, *answers):
        self.answers, self.seen = list(answers), []

    def chat(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        return self.answers.pop(0)(messages) if callable(self.answers[0]) else self.answers.pop(0)


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class QuickActionTest(unittest.TestCase):
    def test_quick_typing_is_short_the_normal_wait_is_not_and_ids_stay_valid(self):
        with Browser(tempfile.mkdtemp()) as b:
            b.execute("navigate", {"url": URL})
            obs = b.observe()
            first, last = (int(obs.split(f'input "{label}"')[0].rsplit("[", 1)[1].split("]")[0]) for label in ("First name", "Last name"))

            began = time.time()
            quiet = b.execute("type", {"element_id": first, "text": "Ada"}, quick=True)
            quick_s = time.time() - began
            began = time.time()
            normal = b.execute("type", {"element_id": last, "text": "Lovelace"})  # ids were NOT renumbered in between
            normal_s = time.time() - began

            self.assertEqual((quiet, normal), (f"Typed into [{first}]", f"Typed into [{last}]"))
            self.assertLess(quick_s, 0.9)
            self.assertGreater(normal_s, 1.2)  # the floor of the full settle: 0.5 s start + 0.8 s without DOM changes
            self.assertEqual(b.page.locator("#mirror").inner_text(), "Ada|Lovelace|")
            self.assertFalse(b._quick, "quick applies to one action only")

    def test_a_failing_quick_action_does_not_leave_the_browser_in_quick_mode(self):
        with Browser(tempfile.mkdtemp()) as b:
            b.execute("navigate", {"url": URL})
            b.observe()
            self.assertTrue(b.execute("type", {"element_id": 999, "text": "x"}, quick=True).startswith("ERROR"))
            self.assertFalse(b._quick)


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class BatchInARunTest(unittest.TestCase):
    def test_a_form_filled_in_one_reply_costs_one_full_wait_and_one_observation(self):
        model = ScriptedModel(
            lambda m: reply_with(("type", {"element_id": 1, "text": "Ada"}), ("type", {"element_id": 2, "text": "Lovelace"}),
                                 ("type", {"element_id": 3, "text": "London"})),
            reply_with(("finish", {"verdict": "PASS", "summary": "filled", "checks": [], "bugs": []})))
        case = TestCase(Path("form.md"), "Fill the form", URL, "Fill first name, last name and city.")
        r = run_case(case, tempfile.mkdtemp(), model)

        self.assertIsNone(r.error)
        self.assertEqual([s.action for s in r.steps], ["type", "type", "type"])
        self.assertLess(r.steps[0].act_ms, 700)   # quick: 0.25 s wait + screenshot
        self.assertLess(r.steps[1].act_ms, 700)
        self.assertGreater(r.steps[2].act_ms, 1200)  # the last one waits for the page and reads it
        tool_msgs = [m for m in model.seen[1] if m["role"] == "tool"]
        self.assertEqual(len(tool_msgs), 3)
        self.assertEqual(sum("Current page:" in m["content"] for m in tool_msgs), 1)  # one observation, not three
        self.assertIn("Ada|Lovelace|London", tool_msgs[2]["content"])               # all three fields really got filled


if __name__ == "__main__":
    unittest.main()
