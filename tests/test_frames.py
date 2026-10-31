"""Embedded frames (payment forms) in a real Chromium, with no model and no API key.

The checkout page is served from one local port and its card form from another. A
different port is a different *origin*, which is exactly how Stripe-style card fields
are embedded: the page's own scripts cannot reach into them, so the agent's browser
layer has to scan each frame itself.
"""

import dataclasses
import json
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from qa_agent.agent import run_case
from qa_agent.cases import TestCase
from qa_agent.llm import Reply, ToolCall

try:
    from qa_agent.browser import Browser
    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False

CARD = "4242424242424242"  # a public test number: never a real card

# The card form renders from JavaScript after %DELAY% ms, like a payment provider's
# form that finishes loading after the page around it has settled.
CARD_FRAME = """<!doctype html><body style="margin:0"><div id="root"></div><script>
setTimeout(() => { root.innerHTML =
  '<input aria-label="Card number" name="cardnumber">' +
  '<input aria-label="Expiration date MM / YY" name="exp-date">' +
  '<input aria-label="Security code" name="cvc">' +
  '<p>Your card number is incomplete.</p>' +
  '<iframe title="3-D Secure" src="/inner.html" style="width:300px;height:60px"></iframe>' +
  '<div style="height:2000px"></div>'; }, %DELAY%);
</script></body>"""

INNER_FRAME = """<!doctype html><body><button onclick="this.textContent='Authenticated'">
Complete authentication</button></body>"""

HOST_PAGE = """<!doctype html><title>Checkout</title><body style="margin:0;min-height:3000px">
<label>Email <input name="email"></label> <button>Pay</button><br>
<iframe title="Secure card payment input frame" src="%FRAMES%/card.html?delay=%DELAY%"
        style="width:400px;height:300px;border:0"></iframe>
<iframe title="tracker" src="%FRAMES%/blank.html" style="width:1px;height:1px;border:0"></iframe>
</body>"""


def serve(pages: dict):
    """A tiny web server on a free port. `pages` maps a path to a function(query) -> html."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            make = pages.get(url.path)
            body = (make(parse_qs(url.query)) if make else "not found").encode()
            self.send_response(200 if make else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def call(name, args):
    raw = json.dumps(args)
    tc = ToolCall(id=f"id_{name}", name=name, args=args, raw_args=raw)
    message = {"role": "assistant", "content": "", "tool_calls": [
        {"id": tc.id, "type": "function", "function": {"name": name, "arguments": raw}}]}
    return Reply(text="", tool_calls=[tc], message=message)


class ScriptedClient:
    provider, model = "fake", "scripted"

    def __init__(self, *steps):
        self.steps = list(steps)

    def chat(self, messages, tools):
        return self.steps.pop(0)(messages)


def last_observation(messages) -> str:
    for m in reversed(messages):
        if m["role"] == "tool":
            return m["content"]
        if m["role"] == "user" and isinstance(m["content"], list):
            return m["content"][-1]["text"]
    return ""


def find_id(observation: str, pattern: str) -> int:
    return int(re.search(r"\[(\d+)\] " + pattern, observation).group(1))


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class FrameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames_server, frames_url = serve({
            "/card.html": lambda q: CARD_FRAME.replace("%DELAY%", q.get("delay", ["0"])[0]),
            "/inner.html": lambda q: INNER_FRAME,
            "/blank.html": lambda q: "<!doctype html><body></body>",
        })
        cls.host_server, host_url = serve({
            "/checkout": lambda q: HOST_PAGE.replace("%FRAMES%", frames_url).replace("%DELAY%", "0"),
            "/slow": lambda q: HOST_PAGE.replace("%FRAMES%", frames_url).replace("%DELAY%", "1200"),
        })
        cls.checkout = host_url + "/checkout"
        cls.slow_checkout = host_url + "/slow"
        cls.browser = Browser(tempfile.mkdtemp()).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.browser.__exit__(None, None, None)
        for server in (cls.frames_server, cls.host_server):
            server.shutdown()
            server.server_close()  # release the port and its sockets

    def setUp(self):
        self.b = self.browser
        self.b.execute("navigate", {"url": self.checkout})
        self.obs = self.b.observe()

    def card_frame(self):
        return next(f for f in self.b.page.frames if f.url.split("?")[0].endswith("/card.html"))

    def test_iframe_fields_are_listed_under_a_frame_header(self):
        self.assertIn('--- in iframe 127.0.0.1 "Secure card payment input frame" ---', self.obs)
        for label in ("Card number", "Expiration date MM / YY", "Security code"):
            self.assertRegex(self.obs, rf'\[\d+\] input "{re.escape(label)}"')
        self.assertIn("Frame text: Your card number is incomplete.", self.obs)

    def test_page_elements_come_first_and_ids_are_unique(self):
        ids = [int(i) for i in re.findall(r"^\[(\d+)\] ", self.obs, re.M)]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLess(find_id(self.obs, 'input "Email"'), find_id(self.obs, 'input "Card number"'))

    def test_hidden_or_tiny_frames_are_skipped(self):
        self.assertNotIn("tracker", self.obs)
        self.assertEqual(self.obs.count("--- in iframe"), 2)  # the card form and the 3-D Secure frame inside it

    def test_can_type_into_a_cross_origin_field(self):
        card = find_id(self.obs, 'input "Card number"')
        self.assertEqual(self.b.execute("type", {"element_id": card, "text": CARD}), f"Typed into [{card}]")
        self.assertEqual(self.card_frame().locator("[name=cardnumber]").input_value(), CARD)

    def test_nested_frames_work(self):
        button = find_id(self.obs, 'button "Complete authentication"')
        self.b.execute("click", {"element_id": button})
        self.assertIn('button "Authenticated"', self.b.observe())

    def test_card_fields_show_only_their_length(self):
        card = find_id(self.obs, 'input "Card number"')
        email = find_id(self.obs, 'input "Email"')
        self.b.execute("type", {"element_id": card, "text": CARD})
        self.b.execute("type", {"element_id": email, "text": "a@b.co"})  # the ids are rebuilt after each action
        after = self.b.observe()
        self.assertIn('value="(16 characters)"', after)
        self.assertNotIn("4242", after)
        self.assertIn('value="a@b.co"', after)

    def test_is_sensitive_flags_card_fields_only(self):
        self.assertTrue(self.b.is_sensitive(find_id(self.obs, 'input "Card number"')))
        self.assertTrue(self.b.is_sensitive(find_id(self.obs, 'input "Security code"')))
        self.assertFalse(self.b.is_sensitive(find_id(self.obs, 'input "Email"')))
        self.assertFalse(self.b.is_sensitive(9999))

    def test_scroll_with_an_element_scrolls_its_frame_not_the_page(self):
        self.b.execute("scroll", {"direction": "down", "element_id": find_id(self.obs, 'input "Card number"')})
        self.assertGreater(self.card_frame().evaluate("window.scrollY"), 0)
        self.assertEqual(self.b.page.evaluate("window.scrollY"), 0)

    def test_scroll_without_an_element_scrolls_the_page(self):
        self.b.execute("scroll", {"direction": "down"})
        self.assertGreater(self.b.page.evaluate("window.scrollY"), 0)

    def test_frame_that_renders_late_is_picked_up(self):
        # domcontentloaded only: no settling, so the frame is still blank when we first look.
        self.b.page.goto(self.slow_checkout, wait_until="domcontentloaded")
        self.assertIn('input "Card number"', self.b.observe())

    def test_a_stale_id_gives_a_readable_error_not_a_crash(self):
        card = find_id(self.obs, 'input "Card number"')
        self.b.execute("navigate", {"url": self.checkout + "?again"})  # frames are rebuilt
        result = self.b.execute("type", {"element_id": card, "text": CARD})
        self.assertTrue(result.startswith("ERROR"), result)


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class CardPrivacyInRunTest(unittest.TestCase):
    """The typed card number must not survive in anything a run saves."""

    def test_card_number_is_not_in_the_step_log_or_report(self):
        frames_server, frames_url = serve({
            "/card.html": lambda q: CARD_FRAME.replace("%DELAY%", "0"),
            "/inner.html": lambda q: INNER_FRAME,
            "/blank.html": lambda q: "<!doctype html><body></body>",
        })
        host_server, host_url = serve({
            "/checkout": lambda q: HOST_PAGE.replace("%FRAMES%", frames_url).replace("%DELAY%", "0")})
        for server in (frames_server, host_server):
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)  # cleanups run last-in-first-out: shut down, then close

        client = ScriptedClient(
            lambda m: call("type", {"element_id": find_id(last_observation(m), 'input "Card number"'), "text": CARD}),
            lambda m: call("finish", {"verdict": "PASS", "summary": "typed", "checks": [], "bugs": []}),
        )
        case = TestCase(Path("pay.md"), "Pay by card", host_url + "/checkout", f"Pay with card {CARD}")
        r = run_case(case, Path(tempfile.mkdtemp()), client)

        self.assertIsNone(r.error)
        self.assertEqual(r.steps[0].args["text"], "(hidden: card field)")
        self.assertIn("element_id", r.steps[0].args)  # only the text is hidden; the action is still auditable
        # The test case itself (what the tester wrote) legitimately contains the number; nothing else may.
        saved = json.dumps(dataclasses.asdict(r), default=str).replace(f"Pay with card {CARD}", "")
        self.assertNotIn(CARD, saved)


if __name__ == "__main__":
    unittest.main()
