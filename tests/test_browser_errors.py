"""Why an action failed: the agent must be told the real reason.

Run #36 clicked a disabled "Add Card Details" button four times. Playwright's call log said
"element is not enabled", but we kept only its first line and added "the element may no
longer exist", so the agent chased stale ids instead of filling the form. The fixtures below
are Playwright's real messages (captured with Playwright 1.60), trimmed to one retry cycle.
"""

import tempfile
import time
import unittest

try:
    from qa_agent.browser import Browser, _failure_hint
    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False

HEAD = 'Locator.click: Timeout 5000ms exceeded.\nCall log:\n  - waiting for locator("[data-qa-id=\\"1\\"]")\n'
RESOLVED = '    - locator resolved to <button id="x" data-qa-id="1">Add Card Details</button>\n  - attempting click action\n'

DISABLED = HEAD + RESOLVED + "    2 × waiting for element to be visible, enabled and stable\n      - element is not enabled\n    - retrying click action\n"
COVERED = HEAD + RESOLVED + (
    "    2 × waiting for element to be visible, enabled and stable\n"
    "      - element is visible, enabled and stable\n      - scrolling into view if needed\n      - done scrolling\n"
    '      - <div id="overlay">Backdrop</div> intercepts pointer events\n    - retrying click action\n')
HIDDEN = HEAD + RESOLVED + "      - element is not visible\n    - retrying click action\n"
READONLY = (HEAD.replace("click", "fill") + '    - locator resolved to <input readonly data-qa-id="2"/>\n'
            "  - attempting fill action\n      - element is not editable\n    - retrying fill action\n")
NEVER_FOUND = HEAD + "  - waiting for locator(\"[data-qa-id=\\\"1\\\"]\")\n"  # the id matched nothing


def hint(text: str) -> str:
    return _failure_hint(Exception(text))


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class FailureHintTest(unittest.TestCase):
    def test_disabled_element_says_so_and_never_blames_stale_ids(self):
        h = hint(DISABLED)
        self.assertIn("disabled", h)
        self.assertIn("required field", h)  # the lesson from run #36
        self.assertNotIn("no longer exist", h)

    def test_covered_element_names_what_is_covering_it(self):
        h = hint(COVERED)
        self.assertIn('<div id="overlay">Backdrop</div>', h)
        self.assertIn("covering", h)
        self.assertNotIn("no longer exist", h)

    def test_hidden_and_read_only_elements(self):
        self.assertIn("hidden", hint(HIDDEN))
        self.assertIn("read-only", hint(READONLY))

    def test_the_newest_log_line_wins(self):
        # Disabled at first, then an overlay appeared: the overlay is what blocks it now.
        self.assertIn("covering", hint(DISABLED + COVERED.split("attempting click action\n")[1]))

    def test_unrecognised_reason_on_an_existing_element_gets_a_generic_message(self):
        h = hint(HEAD + RESOLVED + "      - something Playwright added later\n")
        self.assertIn("exists but was not ready", h)

    def test_stale_id_hint_is_kept_only_when_the_element_was_never_found(self):
        self.assertIn("may no longer exist", hint(NEVER_FOUND))

    def test_non_timeout_errors_get_no_hint(self):
        self.assertEqual(hint("Locator.click: Target page, context or browser has been closed"), "")

    def test_a_very_long_blocker_is_cut_short(self):
        long_line = "      - <div " + "class=\"x\" " * 100 + "> intercepts pointer events\n"
        self.assertLess(len(hint(HEAD + RESOLVED + long_line)), 400)


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class DisabledButtonInRealBrowserTest(unittest.TestCase):
    def test_clicking_a_disabled_button_reports_that_it_is_disabled(self):
        with Browser(tempfile.mkdtemp()) as b:
            b.page.set_content('<body><button disabled>Add Card Details</button></body>')
            self.assertIn('button "Add Card Details"', b.observe())
            started = time.time()
            result = b.execute("click", {"element_id": 1})  # waits ACTION_TIMEOUT_MS, like the real run
            waited = time.time() - started
        self.assertLess(waited, 3.5)  # it used to wait 5 s for a button that was never going to enable
        self.assertTrue(result.startswith("ERROR: Locator.click: Timeout"), result)
        self.assertIn("it is disabled", result)
        self.assertNotIn("no longer exist", result)


if __name__ == "__main__":
    unittest.main()
