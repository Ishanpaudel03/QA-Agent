"""Agent loop tests with a scripted fake model, so no API key or credit is needed.

The fake model is a list of functions. Each one gets the conversation so far
and returns the next Reply, exactly like a real model would.
"""

import re
import tempfile
import time
import unittest
from pathlib import Path

from qa_agent.agent import OBS_SEP, REASONING_KEYS, REPEAT_ACTIONS, REPEAT_FIRM, RepeatGuard, _compact, _on_site, run_case
from qa_agent.cases import TestCase, collect_cases
from qa_agent.llm import LLMError, Reply, ToolCall

ROOT = Path(__file__).resolve().parent.parent


def call(name, args=None, raw=None, text=""):
    tc = ToolCall(id=f"id_{name}_{id(args)}", name=name, args=args, raw_args=raw or str(args))
    message = {"role": "assistant", "content": text, "tool_calls": [
        {"id": tc.id, "type": "function", "function": {"name": name, "arguments": tc.raw_args}}]}
    return Reply(text=text, tool_calls=[tc], message=message, input_tokens=100, output_tokens=10)


def multi(*calls_):
    """One model reply that asks for several actions at once: call("type", {...}), call("type", {...}), ..."""
    tool_calls = [c.tool_calls[0] for c in calls_]
    message = {"role": "assistant", "content": "", "tool_calls": [
        {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.raw_args}} for tc in tool_calls]}
    return Reply(text="", tool_calls=tool_calls, message=message, input_tokens=100, output_tokens=10)


def typed(element_id, text, **extra):
    reply = call("type", {"element_id": element_id, "text": text, **extra})
    reply.tool_calls[0].id = f"id_type_{element_id}"  # distinct ids: one reply, several tool calls
    reply.message["tool_calls"][0]["id"] = f"id_type_{element_id}"
    return reply


class FakeClient:
    provider, model = "fake", "scripted"

    def __init__(self, script):
        self.script = list(script)
        self.seen = []  # a copy of the messages sent on each call

    def chat(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        return self.script.pop(0)(messages)


class FakeBrowser:
    url = "https://shop.example.com/products"

    def __init__(self, artifacts_dir, headless=True, session=None):
        self.events = []
        self.dir = Path(artifacts_dir)
        self.executed = []
        self.quick_flags = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def execute(self, name, args, quick=False):
        self.executed.append(name)
        self.quick_flags.append(quick)
        return f"did {name}"

    def observe(self):
        return "[1] button \"Go\""

    def is_sensitive(self, element_id):
        return False

    def label_of(self, element_id):
        return f'button "Go {element_id}"'

    def screenshot(self, filename):
        return self.dir / filename, "QUJD"


def latest_page(messages) -> str:
    """The most recent observation text the model has seen."""
    for m in reversed(messages):
        c = m.get("content")
        if m["role"] == "tool":
            return c
        if m["role"] == "user" and isinstance(c, list):
            return c[-1]["text"]
    return ""


def element_id(messages, pattern) -> int:
    return int(re.search(r"\[(\d+)\] " + pattern, latest_page(messages)).group(1))


FINISH_PASS = {"verdict": "PASS", "summary": "ok", "checks": [], "bugs": []}


class AgentLoopTest(unittest.TestCase):
    def setUp(self):
        self.case = collect_cases(ROOT / "cases" / "01-add-to-cart.md")[0]
        self.out = Path(tempfile.mkdtemp())

    def run_fake(self, script, **kw):
        client = FakeClient(script)
        r = run_case(self.case, self.out, client, browser_factory=FakeBrowser, **kw)
        return r, client

    def test_recovers_from_invalid_json_arguments(self):
        r, client = self.run_fake([
            lambda m: call("click", None, raw='{"element_id": 1'),
            lambda m: call("click", {"element_id": 1}),
            lambda m: call("finish", FINISH_PASS),
        ])
        self.assertEqual(r.verdict, "PASS")
        self.assertEqual(len(r.steps), 1)  # the broken call is not a browser step
        error_msg = client.seen[1][-1]
        self.assertEqual(error_msg["role"], "tool")
        self.assertIn("not valid JSON", error_msg["content"])

    def finish_with(self, **fields):
        r, _ = self.run_fake([lambda m: call("click", {"element_id": 1}),
                              lambda m: call("finish", {**FINISH_PASS, **fields})])
        return r

    def test_pass_with_unchecked_cases_becomes_blocked(self):
        # Run 42: ten cases pasted, one tested, verdict PASS.
        r = self.finish_with(summary="Tested the shipping-exempt case.",
                             not_checked=["Manual shipping amount split", "Payment over due amount"])
        self.assertEqual(r.verdict, "BLOCKED")
        self.assertTrue(r.summary.startswith("Not run: Manual shipping amount split; Payment over due amount."))
        self.assertIn("Tested the shipping-exempt case.", r.summary)  # what it did do stays visible

    def test_a_failure_with_unchecked_cases_stays_a_failure_and_names_them(self):
        r = self.finish_with(verdict="FAIL", summary="Total is wrong.", not_checked=["Email"])
        self.assertEqual(r.verdict, "FAIL")
        self.assertEqual(r.summary, "Total is wrong. Not checked: Email.")

    def test_pass_with_a_failed_check_becomes_fail(self):
        r = self.finish_with(checks=[
            {"expected": "total is $20.00", "actual": "$21.00", "passed": False, "evidence": "Total: $21.00"},
            {"expected": "cart shows 1", "actual": "1", "passed": True, "evidence": "Cart (1)"}])
        self.assertEqual(r.verdict, "FAIL")
        self.assertIn("total is $20.00", r.summary)
        self.assertNotIn("cart shows 1", r.summary)

    def test_an_honest_pass_is_left_alone(self):
        r = self.finish_with(summary="All good.", not_checked=[" ", ""],
                             checks=[{"expected": "a", "actual": "a", "passed": True, "evidence": "a"}])
        self.assertEqual((r.verdict, r.summary), ("PASS", "All good."))

    def test_gives_up_when_model_keeps_sending_garbage(self):
        r, _ = self.run_fake([lambda m: call("click", None, raw="{")] * 20, max_steps=5)
        self.assertEqual(r.verdict, "BLOCKED")
        self.assertIn("call limit", r.summary)

    def test_nudges_once_then_stops_without_tool_calls(self):
        talk = Reply(text="I think it works.", tool_calls=[], message={"role": "assistant", "content": "I think it works."})
        r, _ = self.run_fake([lambda m: talk, lambda m: talk])
        self.assertEqual(r.verdict, "BLOCKED")
        self.assertEqual(r.summary, "I think it works.")

    def test_screenshot_is_sent_as_image_after_tool_messages(self):
        _, client = self.run_fake([lambda m: call("screenshot", {}), lambda m: call("finish", FINISH_PASS)])
        last = client.seen[1][-1]
        self.assertEqual(last["role"], "user")
        # Step screenshots are JPEG, so the data URL must say so.
        self.assertEqual(last["content"][1]["image_url"]["url"], "data:image/jpeg;base64,QUJD")

    def test_should_stop_cancels_between_steps(self):
        asked = []
        clicks = [lambda m: asked.append(1) or call("click", {"element_id": 1})] * 5
        r, _ = self.run_fake(clicks, should_stop=lambda: len(asked) >= 2)
        self.assertEqual(r.verdict, "BLOCKED")
        self.assertIn("Cancelled by the user after 2 step(s)", r.summary)

    def test_hitting_the_step_limit_gives_the_agent_one_turn_to_report_what_it_found(self):
        # Run 70: 40 steps used, no finish call, so its findings were thrown away.
        wrap_up = {**FINISH_PASS, "verdict": "BLOCKED", "summary": "Created the customer without a phone: the form rejected it.",
                   "bugs": [{"title": "Edit still shown on an archived customer", "severity": "major",
                             "steps_to_reproduce": ["Archive"], "expected": "No Edit", "actual": "Edit shown"}],
                   "not_checked": ["Restore flow"]}
        r, client = self.run_fake([lambda m: call("click", {"element_id": 1})] * 2 + [lambda m: call("finish", wrap_up)],
                                  max_steps=2)
        self.assertEqual(len(r.steps), 2)
        self.assertEqual(r.verdict, "BLOCKED")
        self.assertIn("Step limit (2) reached", r.summary)
        self.assertIn("rejected it", r.summary)
        self.assertEqual([b["title"] for b in r.bugs], ["Edit still shown on an archived customer"])
        self.assertIn("budget is used up", client.seen[-1][-1]["content"])

    def test_a_wrap_up_never_turns_a_test_case_into_a_pass(self):
        r, _ = self.run_fake([lambda m: call("click", {"element_id": 1})] * 2 + [lambda m: call("finish", FINISH_PASS)],
                             max_steps=2)
        self.assertEqual(r.verdict, "BLOCKED")

    def test_if_the_wrap_up_fails_the_canned_summary_is_kept(self):
        def broken(m):
            raise LLMError("provider down")
        r, _ = self.run_fake([lambda m: call("click", {"element_id": 1})] * 2 + [broken], max_steps=2)
        self.assertEqual(r.verdict, "BLOCKED")
        self.assertEqual(r.summary, "Step limit (2) reached before the agent finished.")
        self.assertIsNone(r.error)

    def test_cancel_does_not_trigger_a_wrap_up(self):
        asked = []
        r, client = self.run_fake([lambda m: asked.append(1) or call("click", {"element_id": 1})] * 4,
                                  max_steps=2, should_stop=lambda: len(asked) >= 2)
        self.assertIn("Cancelled by the user", r.summary)
        self.assertEqual(len(client.seen), 2)

    def test_the_last_actions_are_announced_with_a_call_to_finish(self):
        _, client = self.run_fake([lambda m: call("click", {"element_id": 1})] * 5 + [lambda m: call("finish", FINISH_PASS)],
                                  max_steps=5)
        self.assertNotIn("call `finish` now", client.seen[1][-1]["content"])  # 4 actions left
        self.assertIn("[actions left: 3] Stop testing and call `finish` now", client.seen[2][-1]["content"])

    def test_both_prompts_tell_the_agent_not_to_compare_old_records_or_report_its_budget(self):
        from qa_agent.agent import EXPLORE_PROMPT, SYSTEM_PROMPT
        for prompt in (SYSTEM_PROMPT, EXPLORE_PROMPT):
            self.assertIn("already existed before this run", prompt)
            self.assertIn("action budget", prompt)

    def test_both_prompts_say_to_open_nearby_dropdowns_before_calling_something_missing(self):
        # Run 72: "no staff name on Activities" was reported without opening the "Reseller (8)" dropdown on that card.
        from qa_agent.agent import EXPLORE_PROMPT, SYSTEM_PROMPT
        for prompt in (SYSTEM_PROMPT, EXPLORE_PROMPT):
            self.assertIn("dropdowns, filters, tabs", prompt)
            self.assertIn("you opened", prompt)

    def test_the_resume_note_says_a_person_may_have_changed_the_account_and_not_to_investigate_it(self):
        # Run 91: after a pause the user logged in as another account; the agent then toured Users/Roles/Settings.
        seconds = iter([0.0, 0.01, 0.0])

        def hold():
            s = next(seconds)
            time.sleep(s)
            return s

        _, client = self.run_fake([lambda m: call("click", {"element_id": 1}), lambda m: call("click", {"element_id": 1}),
                                   lambda m: call("finish", FINISH_PASS)], hold=hold)
        note = client.seen[1][-1]["content"][0]["text"]
        self.assertIn("paused and then continued", note)
        self.assertIn("logged in as a different user", note)
        self.assertIn("Do not look into who is logged in", note)

    def test_a_note_typed_when_pressing_play_reaches_the_agent_with_the_page(self):
        # Run 106: the tester opened the quote's share page while paused; the agent had no idea why and walked away.
        seconds = iter([0.0, 0.01, 0.0])

        def hold():
            s = next(seconds)
            time.sleep(s)
            return s

        _, client = self.run_fake([lambda m: call("click", {"element_id": 1}), lambda m: call("click", {"element_id": 1}),
                                   lambda m: call("finish", FINISH_PASS)], hold=hold,
                                  take_note=lambda: "I opened the quote's share page. Pay with the Finix test card.")
        note = client.seen[1][-1]["content"][0]["text"]
        self.assertIn("The tester says: I opened the quote's share page. Pay with the Finix test card.", note)
        self.assertIn("Follow this first.", note)

    def test_a_resume_without_a_note_adds_nothing(self):
        seconds = iter([0.0, 0.01, 0.0])

        def hold():
            s = next(seconds)
            time.sleep(s)
            return s

        _, client = self.run_fake([lambda m: call("click", {"element_id": 1}), lambda m: call("click", {"element_id": 1}),
                                   lambda m: call("finish", FINISH_PASS)], hold=hold, take_note=lambda: "")
        self.assertNotIn("The tester says", client.seen[1][-1]["content"][0]["text"])

    def test_arriving_at_the_same_page_again_and_again_is_pointed_out(self):
        class Wandering(FakeBrowser):
            pages = ["/users", "/roles", "/users", "/roles", "/users", "/roles", "/users"]  # [0] is the first page

            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self.step = -1

            @property
            def url(self):
                return "https://shop.example.com" + self.pages[max(self.step, 0)] + "?page=1"

            def execute(self, name, args, quick=False):
                self.step += 1
                return super().execute(name, args, quick)

        client = FakeClient([lambda m: call("click", {"element_id": 1})] * 6 + [lambda m: call("finish", FINISH_PASS)])
        run_case(self.case, self.out, client, browser_factory=Wandering, max_steps=10)
        # seen[n] is what the model saw right after step n (older results are trimmed in later calls)
        warned = [n for n in range(1, 7) if "arrived at" in client.seen[n][-1]["content"]]
        self.assertEqual(warned, [5, 6])  # /roles has its 3rd arrival at step 5, /users at step 6
        self.assertIn("https://shop.example.com/roles 3 times", client.seen[5][-1]["content"])
        self.assertIn("https://shop.example.com/users 3 times", client.seen[6][-1]["content"])

    def test_staying_on_one_page_is_not_repeated_arrival(self):
        _, client = self.run_fake([lambda m: call("click", {"element_id": 1})] * 8 + [lambda m: call("finish", FINISH_PASS)],
                                  max_steps=10)
        self.assertNotIn("arrived at", "".join(m["content"] for m in client.seen[-1] if m["role"] == "tool"))

    def test_both_prompts_keep_the_agent_out_of_admin_pages_and_say_to_stop_when_the_account_is_wrong(self):
        from qa_agent.agent import EXPLORE_PROMPT, SYSTEM_PROMPT
        for prompt in (SYSTEM_PROMPT, EXPLORE_PROMPT):
            self.assertIn("admin pages (Users, Roles, Settings, billing)", prompt)
        self.assertIn("finish with verdict BLOCKED and say which account is needed", SYSTEM_PROMPT)

    def test_both_prompts_treat_a_create_dialog_as_creating_and_keep_leftover_state_out_of_the_bugs(self):
        # Run 81: the agent confirmed "Create New Quote" in a title dialog (draft #3942), blamed the app for it,
        # and reported its own leftover state (a customer still archived) as a major bug.
        from qa_agent.agent import EXPLORE_PROMPT, SYSTEM_PROMPT
        for prompt in (SYSTEM_PROMPT, EXPLORE_PROMPT):
            self.assertIn("final create button", prompt)
            self.assertIn("small dialog", prompt)
            self.assertIn("Left behind", prompt)
            self.assertIn("appeared by itself", prompt)

    def test_a_cleanup_reminder_is_sent_once_at_twelve_actions_left(self):
        _, client = self.run_fake([lambda m: call("click", {"element_id": 1})] * 16 + [lambda m: call("finish", FINISH_PASS)],
                                  max_steps=16)
        # seen[n] is what the model saw right after step n (older results are trimmed later, so look at each call)
        reminded = [n for n in range(1, 16) if "restore it now" in client.seen[n][-1]["content"]]
        self.assertEqual(reminded, [4])
        self.assertIn("[actions left: 12]", client.seen[4][-1]["content"])

    def test_after_a_pause_the_model_sees_the_page_as_it_is_now(self):
        seconds = iter([0.0, 0.3, 0.0])  # held before the 2nd step only

        def hold():
            s = next(seconds)
            time.sleep(s)
            return s

        r, client = self.run_fake([lambda m: call("click", {"element_id": 1}),
                                   lambda m: call("click", {"element_id": 1}),
                                   lambda m: call("finish", FINISH_PASS)], hold=hold)
        self.assertEqual(r.verdict, "PASS")
        note, page = client.seen[1][-1]["content"]  # what the model saw right after the pause
        self.assertIn("paused and then continued", note["text"])
        self.assertIn('[1] button "Go"', page["text"])  # a fresh observation, not the stale one
        self.assertNotIn("paused", str(client.seen[0]))  # nothing was added without a pause
        self.assertLess(r.duration_s, 0.3, "the 0.3s spent paused is not counted as working time")

    def test_cancel_still_works_while_the_run_is_held(self):
        asked = []
        r, _ = self.run_fake([lambda m: call("click", {"element_id": 1})] * 3,
                             hold=lambda: asked.append(1) or 0.0, should_stop=lambda: len(asked) >= 2)
        self.assertIn("Cancelled by the user after 1 step(s)", r.summary)

    def test_each_step_records_model_time_browser_time_and_prompt_size(self):
        def slow_click(m):
            time.sleep(0.05)  # a model that takes 50 ms to answer
            return call("click", {"element_id": 1})

        r, _ = self.run_fake([slow_click, lambda m: call("finish", FINISH_PASS)])
        step = r.steps[0]
        self.assertGreaterEqual(step.model_ms, 50)
        self.assertLess(step.model_ms, 1000)
        self.assertGreaterEqual(step.act_ms, 0)
        self.assertEqual(step.prompt_tokens, 100)  # the fake model reports 100 input tokens per call
        self.assertEqual((step.retries, step.retry_s), (0, 0.0))

    def test_time_outside_the_steps_is_measured_so_the_parts_add_up(self):
        class SlowEdges(FakeBrowser):
            def __enter__(self):
                time.sleep(0.05)  # launching Chrome
                return self

            def __exit__(self, *exc):
                time.sleep(0.05)  # closing Chrome

        def slow_finish(m):
            time.sleep(0.05)  # writing the verdict
            return call("finish", FINISH_PASS)

        client = FakeClient([lambda m: call("click", {"element_id": 1}), slow_finish])
        r = run_case(self.case, self.out, client, browser_factory=SlowEdges)
        self.assertGreaterEqual(r.startup_ms, 50)
        self.assertGreaterEqual(r.finish_ms, 50)
        self.assertGreaterEqual(r.closing_ms, 50)
        self.assertGreaterEqual(r.launch_ms, 50)               # Chrome's start is its own part of the setup...
        self.assertLessEqual(r.launch_ms + r.first_page_ms, r.startup_ms)  # ...with the first page after it
        parts = r.startup_ms + sum(s.model_ms + s.act_ms for s in r.steps) + r.finish_ms + r.closing_ms
        self.assertAlmostEqual(parts / 1000, r.duration_s, delta=0.15)  # nothing is left unaccounted

    def test_in_a_batch_only_the_last_action_waits_for_the_page_and_reads_it(self):
        reply = multi(typed(1, "a"), typed(2, "b"), typed(3, "c"))
        browsers = []

        def make_browser(*a, **k):
            browsers.append(FakeBrowser(*a, **k))
            return browsers[0]

        client = FakeClient([lambda m: reply, lambda m: call("finish", FINISH_PASS)])
        run_case(self.case, self.out, client, browser_factory=make_browser)
        self.assertEqual(browsers[0].quick_flags[1:], [True, True, False])  # [0] is run_case's own opening navigate
        tool_msgs = [m for m in client.seen[1] if m["role"] == "tool"]
        self.assertEqual(len(tool_msgs), 3, "every tool call is still answered")
        for early in tool_msgs[:2]:
            self.assertIn("shown after the last action", early["content"])
            self.assertNotIn(OBS_SEP, early["content"])  # no page observation: it would cost tokens and renumber ids
        self.assertIn(OBS_SEP, tool_msgs[2]["content"])  # the last one reports the page

    def test_only_plain_typing_is_ever_quick(self):
        replies = [
            multi(call("click", {"element_id": 1}), typed(2, "b")),                      # a click is never quick
            multi(typed(3, "c", press_enter=True), typed(4, "d")),                       # typing + Enter submits
            multi(call("select_option", {"element_id": 5, "option": "x"}), typed(6, "f")),  # a selection can load more
        ]
        for reply in replies:
            seen = []

            class Spy(FakeBrowser):
                def execute(self, name, args, quick=False):
                    seen.append(quick)
                    return super().execute(name, args, quick)

            client = FakeClient([lambda m, r=reply: r, lambda m: call("finish", FINISH_PASS)])
            run_case(self.case, self.out, client, browser_factory=Spy)
            self.assertEqual(seen[1:], [False, False], [tc.name for tc in reply.tool_calls])  # [0] is the opening navigate

    def test_a_single_action_reply_always_gets_the_full_wait(self):
        seen = []

        class Spy(FakeBrowser):
            def execute(self, name, args, quick=False):
                seen.append(quick)
                return super().execute(name, args, quick)

        client = FakeClient([lambda m: typed(1, "a"), lambda m: call("finish", FINISH_PASS)])
        run_case(self.case, self.out, client, browser_factory=Spy)
        self.assertEqual(seen[1:], [False])  # [0] is the opening navigate

    def test_retries_are_charged_to_the_step_whose_model_call_needed_them(self):
        def retried(m):
            reply = call("click", {"element_id": 1})
            reply.attempts, reply.retry_s = 3, 7.0  # two retries, 7 seconds of waiting
            return reply

        r, _ = self.run_fake([retried, lambda m: call("click", {"element_id": 1}),
                              lambda m: call("finish", FINISH_PASS)])
        self.assertEqual([(s.retries, s.retry_s) for s in r.steps], [(2, 7.0), (0, 0.0)])

    def test_time_of_a_turn_without_a_step_is_carried_to_the_next_step(self):
        bug = {"title": "t", "severity": "minor", "steps_to_reproduce": ["x"], "expected": "a",
               "actual": "b", "evidence": "e"}

        def slow(reply_maker):
            def go(m):
                time.sleep(0.05)
                return reply_maker()
            return go

        # Turn 1 only reports a bug (no browser step); turn 2 clicks. Both turns' model time lands on the click.
        r, _ = self.run_fake([slow(lambda: call("report_bug", bug)), slow(lambda: call("click", {"element_id": 1})),
                              lambda m: call("finish", {"summary": "s", "areas_covered": []})], explore=True)
        self.assertEqual(len(r.steps), 1)
        self.assertGreaterEqual(r.steps[0].model_ms, 100)
        self.assertEqual(r.steps[0].prompt_tokens, 100, "the prompt size is that of the call that chose the click")

    def test_records_model_and_tokens(self):
        r, _ = self.run_fake([lambda m: call("click", {"element_id": 1}), lambda m: call("finish", FINISH_PASS)])
        self.assertEqual(r.model, "fake:scripted")
        self.assertEqual((r.input_tokens, r.output_tokens), (200, 20))


BUG = {"title": "Total ignores quantity", "severity": "major", "steps_to_reproduce": ["add 2 mugs"],
       "expected": "$24.00", "actual": "$12.00", "evidence": "Total: $12.00"}


class ExploreModeTest(unittest.TestCase):
    def setUp(self):
        self.case = TestCase(path=Path("explore-shop"), title="Explore shop",
                             url="https://shop.example.com/", body="the cart")
        self.out = Path(tempfile.mkdtemp())

    def run_fake(self, script, **kw):
        client = FakeClient(script)
        self.browser = None

        def factory(*a, **k):
            self.browser = FakeBrowser(*a, **k)
            return self.browser
        r = run_case(self.case, self.out, client, browser_factory=factory, explore=True, **kw)
        return r, client

    def test_report_bug_is_saved_immediately_with_url_and_screenshot(self):
        r, client = self.run_fake([
            lambda m: call("click", {"element_id": 1}),
            lambda m: call("report_bug", BUG),
            lambda m: call("finish", {"summary": "Explored the cart.", "areas_covered": ["cart"]}),
        ])
        self.assertEqual(r.verdict, "FAIL")  # bugs found
        self.assertEqual(len(r.steps), 1)    # report_bug is not a browser step
        self.assertEqual(r.bugs[0]["url"], "https://shop.example.com/products")
        self.assertEqual(r.bugs[0]["screenshot"], "bug_01.png")
        self.assertIn("Areas covered: cart.", r.summary)
        self.assertIn("[actions left: 29]", client.seen[1][-1]["content"])
        self.assertIn("exploratory", client.seen[0][0]["content"])  # the explore prompt is used

    def test_bugs_survive_running_out_of_budget(self):
        r, _ = self.run_fake([lambda m: call("report_bug", BUG)] + [lambda m: call("click", {"element_id": 1})] * 3
                             + [lambda m: call("finish", {"summary": "Out of actions.", "areas_covered": ["cart"]})],
                             max_steps=3)
        self.assertEqual(r.verdict, "FAIL")
        self.assertEqual(len(r.bugs), 1)
        self.assertIn("Out of actions.", r.summary)  # the wrap-up turn gave a real summary

    def test_no_bugs_is_pass_and_blocked_is_blocked(self):
        r, _ = self.run_fake([lambda m: call("finish", {"summary": "s", "areas_covered": []})])
        self.assertEqual(r.verdict, "PASS")
        r, _ = self.run_fake([lambda m: call("finish", {"summary": "login page", "areas_covered": [], "blocked": True})])
        self.assertEqual(r.verdict, "BLOCKED")

    def test_navigation_off_site_is_refused(self):
        r, client = self.run_fake([
            lambda m: call("navigate", {"url": "https://evil.example.org/"}),
            lambda m: call("finish", {"summary": "s", "areas_covered": []}),
        ])
        self.assertEqual(self.browser.executed, ["navigate"])  # only the initial navigate ran
        self.assertIn("refused", client.seen[1][-1]["content"])

    def test_on_site_rules(self):
        self.assertTrue(_on_site("https://shop.example.com/a", "shop.example.com"))
        self.assertTrue(_on_site("https://api.shop.example.com/", "shop.example.com"))
        self.assertTrue(_on_site("about:blank", "shop.example.com"))
        self.assertFalse(_on_site("https://example.com/", "shop.example.com"))
        self.assertFalse(_on_site("https://shop.example.com.evil.org/", "shop.example.com"))


class CompactTest(unittest.TestCase):
    def test_old_replies_lose_their_hidden_reasoning_but_keep_what_they_said_and_did(self):
        def reply(n):
            return {"role": "assistant", "content": f"thought {n}", "tool_calls": [{"id": f"c{n}"}],
                    "reasoning": f"long hidden reasoning {n}", "reasoning_details": [{"text": f"enc {n}"}],
                    "reasoning_content": f"more {n}"}

        msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "go"},
                reply(1), {"role": "tool", "tool_call_id": "c1", "content": "a"},
                reply(2), {"role": "tool", "tool_call_id": "c2", "content": "b"},
                reply(3), {"role": "tool", "tool_call_id": "c3", "content": "c"},
                reply(4), {"role": "tool", "tool_call_id": "c4", "content": "d"}]
        _compact(msgs)
        for old in (msgs[2], msgs[4]):  # replies 1 and 2 are older than the last two
            self.assertFalse(set(REASONING_KEYS) & set(old), old)
            self.assertEqual(old["tool_calls"], [{"id": old["tool_calls"][0]["id"]}])  # actions are kept
            self.assertTrue(old["content"].startswith("thought"))                      # and the visible thought
        for recent in (msgs[6], msgs[8]):  # replies 3 and 4 keep everything
            self.assertTrue(set(REASONING_KEYS) <= set(recent))

    def test_compacting_twice_changes_nothing_more(self):
        msgs = [{"role": "user", "content": "go"}] + [
            m for n in range(4) for m in ({"role": "assistant", "content": "x", "reasoning": "r"},
                                          {"role": "tool", "tool_call_id": str(n), "content": "ok"})]
        _compact(msgs)
        once = [dict(m) for m in msgs]
        _compact(msgs)
        self.assertEqual(msgs, once)

    def test_trims_old_observations_and_images_but_keeps_recent_turns(self):
        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": [{"type": "text", "text": "CASE"}, {"type": "text", "text": "obs0"}]},
            {"role": "assistant", "content": ""},
            {"role": "tool", "tool_call_id": "a", "content": f"clicked{OBS_SEP}obs1"},
            {"role": "user", "content": [{"type": "text", "text": "shot"}, {"type": "image_url", "image_url": {"url": "x"}}]},
            {"role": "assistant", "content": ""},
            {"role": "tool", "tool_call_id": "b", "content": f"typed{OBS_SEP}obs2"},
            {"role": "assistant", "content": ""},
            {"role": "tool", "tool_call_id": "c", "content": f"scrolled{OBS_SEP}obs3"},
        ]
        _compact(msgs)
        self.assertEqual(msgs[1]["content"], [{"type": "text", "text": "CASE"}])   # test case kept
        self.assertEqual(msgs[3]["content"], "clicked\n\n[old observation trimmed]")
        self.assertEqual(msgs[4]["content"], "[old screenshot trimmed]")
        self.assertIn("obs2", msgs[6]["content"])                                   # last 2 turns kept
        self.assertIn("obs3", msgs[8]["content"])


try:
    import playwright  # noqa: F401
    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class DemoShopIntegrationTest(unittest.TestCase):
    """Real Chromium + real demo shop + scripted model reading real observations."""

    def test_add_to_cart_flow(self):
        case = collect_cases(ROOT / "cases" / "01-add-to-cart.md")[0]

        def finish(m):
            ok = "Total: $20.00" in latest_page(m)
            return call("finish", {**FINISH_PASS, "verdict": "PASS" if ok else "FAIL"})

        client = FakeClient([
            lambda m: call("click", {"element_id": element_id(m, r'button "Add to cart" in "T-Shirt')}),
            lambda m: call("click", {"element_id": element_id(m, r'a "Cart \(1\)"')}),
            finish,
        ])
        r = run_case(case, Path(tempfile.mkdtemp()), client)
        self.assertIsNone(r.error)
        self.assertEqual([s.action for s in r.steps], ["click", "click"])
        self.assertEqual(r.verdict, "PASS")


class SnapshotLimitTest(unittest.TestCase):
    def test_both_engines_share_the_smaller_snapshot_limits(self):
        # Our loop and the Claude Code session both call Browser.observe() with no limits, so these are the limits.
        from qa_agent.browser import MAX_ELEMENTS, MAX_TEXT_CHARS
        self.assertEqual((MAX_ELEMENTS, MAX_TEXT_CHARS), (80, 1500))

    def test_the_agent_loop_does_not_override_them(self):
        import inspect
        import re

        import qa_agent.agent as agent
        self.assertEqual(re.findall(r"observe\([^)]", inspect.getsource(agent)), [])   # no observe(<limits>) anywhere


class RepeatGuardTest(unittest.TestCase):
    """Run 130 spent 50 steps reopening the same menus on one URL; run 134 cycled five menus for 40 steps. The same
    action that gives the same page again is the signal; the same click on a page that keeps changing is not."""

    PAGE = '[1] button "More actions"\n--- Visible text ---\nInvoice'
    POPUP = '[1] button "More actions"\n[2] menuitem "Download"\n--- Visible text ---\nInvoice'

    def test_the_third_identical_action_on_an_identical_page_warns_and_the_fifth_is_firm(self):
        guard = RepeatGuard()
        said = [guard.check(self.PAGE, "click", {"element_id": 1}, 'button "More actions"') for _ in range(5)]
        self.assertEqual((REPEAT_ACTIONS, REPEAT_FIRM), (3, 5))
        self.assertEqual([r.level for r in said], [0, 0, 1, 1, 2])
        self.assertIn('click button "More actions") 3 times', said[2].text)
        self.assertIn("STOP repeating", said[4].text)

    def test_the_same_result_counts_even_when_the_page_before_differed(self):
        # Run 134: other menus were opened in between, so the page BEFORE was never byte-identical,
        # but opening "Tax breakdown" ended on the same popup every time.
        guard = RepeatGuard()
        levels = [guard.check(f"base page, variant {i}", "click", {"element_id": 10 + i}, 'button "Tax breakdown"',
                              obs_after=self.POPUP).level for i in range(3)]
        self.assertEqual(levels, [0, 0, 1])

    def test_a_page_that_changed_between_repeats_is_not_a_loop(self):
        guard = RepeatGuard()   # adding the 11th product is not wandering: the quote is different each time
        said = [guard.check(f"Subtotal ${i}", "click", {"element_id": 1}, 'button "Add"', obs_after=f"Subtotal ${i + 1}")
                for i in range(10)]
        self.assertEqual({r.level for r in said}, {0})

    def test_other_actions_or_other_elements_count_separately(self):
        guard = RepeatGuard()
        for args in ({"element_id": 1}, {"element_id": 2}, {"element_id": 3}):
            self.assertEqual(guard.check(self.PAGE, "click", args).level, 0)
        self.assertEqual([guard.check(self.PAGE, "press_key", {"key": "Escape"}).level for _ in range(3)], [0, 0, 1])

    def test_typed_text_is_part_of_the_action(self):
        guard = RepeatGuard()
        levels = [guard.check(self.PAGE, "type", {"element_id": 1, "text": str(i)}, obs_after=self.PAGE).level
                  for i in range(5)]
        self.assertEqual(set(levels), {0})   # trying five different values is testing, not looping

    def test_console_events_that_only_appear_once_do_not_hide_a_loop(self):
        guard = RepeatGuard()
        with_events = self.PAGE + "\n\n--- New console / network / dialog events ---\n[network] GET /x -> HTTP 500"
        guard.check(with_events, "click", {"element_id": 1})
        guard.check(self.PAGE, "click", {"element_id": 1})
        self.assertEqual(guard.check(self.PAGE, "click", {"element_id": 1}).level, 1)

    def test_the_firm_message_names_the_controls_it_keeps_cycling(self):
        guard = RepeatGuard()
        for _ in range(3):
            guard.check("a", "click", {"element_id": 1}, 'button "Tax breakdown"', obs_after=self.POPUP)
            guard.check("b", "press_key", {"key": "Escape"}, obs_after=self.PAGE)
        last = None
        for _ in range(2):
            last = guard.check("c", "click", {"element_id": 2}, 'button "Tax breakdown"', obs_after=self.POPUP)
        self.assertEqual(last.level, 2)
        self.assertIn('click button "Tax breakdown"', last.text)
        self.assertIn("press_key", last.text)

    def test_the_loop_warns_the_model_and_logs_the_level_on_the_step(self):
        case = collect_cases(ROOT / "cases" / "01-add-to-cart.md")[0]
        client = FakeClient([lambda m: call("click", {"element_id": 1}) for _ in range(5)] +
                            [lambda m: call("finish", FINISH_PASS)])
        r = run_case(case, Path(tempfile.mkdtemp()), client, browser_factory=FakeBrowser)
        # Each result as the model first saw it (the call right after it); older ones are trimmed later by _compact.
        results = [[m for m in client.seen[k] if m["role"] == "tool"][-1]["content"] for k in range(1, 6)]
        self.assertNotIn("exact action", results[0] + results[1])
        self.assertIn("exact action", results[2])
        self.assertIn("STOP repeating", results[4])
        self.assertEqual([s.repeat_warning for s in r.steps], [0, 0, 1, 1, 2])   # what the database will show
        self.assertEqual({s.label for s in r.steps}, {'button "Go 1"'})


if __name__ == "__main__":
    unittest.main()
