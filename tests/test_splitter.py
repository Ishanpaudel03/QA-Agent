"""split_cases with a scripted model: no API key. The model only answers with line numbers,
so these tests check that the code turns them into verbatim cases and rejects anything doubtful."""

import unittest

from qa_agent.llm import LLMClient, LLMError, Reply, ToolCall
from qa_agent.splitter import MAX_CASES, MIN_CHARS, TooManyCases, split_cases, _quick

TEXT = "\n".join([
    "Test cases for the reseller portal",                                                    # 1
    "Run them on staging. Where the screens did not change, treat these as regression.",      # 2
    "",                                                                                      # 3
    "Login works - Steps: sign in with the QA account. Expected: the dashboard is shown.",    # 4
    "Logout works - Steps: click Logout. Expected: the login page is shown.",                  # 5
    "---",                                                                                   # 6
    "Search works - Steps: search for \"mug\". Expected: exactly one result is listed.",       # 7
])
THREE = [{"title": "Login works", "first_line": 4, "last_line": 4},
         {"title": "Logout works", "first_line": 5, "last_line": 5},
         {"title": "Search works", "first_line": 7, "last_line": 7}]


def answer(cases):
    args = {"cases": cases}
    tc = ToolCall(id="1", name="report_cases", args=args, raw_args="{}")
    return Reply(text="", tool_calls=[tc], message={"role": "assistant", "content": ""})


class ScriptedModel:
    provider, model = "fake", "scripted"

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.seen = reply, error, []

    def chat(self, messages, tools, max_tokens=8192):
        self.seen.append(messages)
        if self.error:
            raise self.error
        return self.reply


class SplitCasesTest(unittest.TestCase):
    def split(self, cases, text=TEXT):
        return split_cases(text, ScriptedModel(answer(cases)))

    def test_fixture_is_long_enough_to_reach_the_model(self):
        self.assertGreater(len(TEXT), MIN_CHARS)

    def test_each_case_is_cut_from_the_original_text_with_the_intro(self):
        texts = self.split(THREE)
        self.assertEqual(len(texts), 3)
        self.assertTrue(texts[1].startswith("Case 2 of 3: Logout works"))
        # Verbatim: the exact original line, the shared intro, and nothing from the other cases.
        self.assertIn("Logout works - Steps: click Logout. Expected: the login page is shown.", texts[1])
        self.assertIn("Run them on staging.", texts[1])
        self.assertNotIn("Login works - Steps", texts[1])
        self.assertNotIn("Search works - Steps", texts[1])
        self.assertNotIn("---", texts[1])

    def test_the_model_sees_numbered_lines(self):
        model = ScriptedModel(answer(THREE))
        split_cases(TEXT, model)
        sent = model.seen[0][1]["content"]
        self.assertTrue(sent.startswith("1: Test cases for the reseller portal\n2: Run them"))
        self.assertIn("\n7: Search works", sent)

    def test_a_multiline_case_keeps_all_its_lines(self):
        text = ("Intro line that is long enough to matter for the minimum length of this text, "
                "so the model is really asked.\n## A\nstep a1\nexpected a\n## B\nstep b1\nexpected b\n" + "x" * MIN_CHARS)
        cases = [{"title": "A", "first_line": 2, "last_line": 4}, {"title": "B", "first_line": 5, "last_line": 8}]
        texts = split_cases(text, ScriptedModel(answer(cases)))
        self.assertIn("## A\nstep a1\nexpected a", texts[0])
        self.assertNotIn("step b1", texts[0])
        self.assertIn("## B\nstep b1\nexpected b", texts[1])

    def test_short_text_is_one_case_and_the_model_is_not_called(self):
        model = ScriptedModel(answer(THREE))
        self.assertIsNone(split_cases("Check login. Expected: dashboard.", model))
        self.assertEqual(model.seen, [])

    def test_one_case_means_no_split(self):
        self.assertIsNone(self.split([{"title": "All", "first_line": 4, "last_line": 7}]))

    def test_a_doubtful_answer_means_no_split(self):
        doubtful = {
            "overlap": [{"title": "a", "first_line": 4, "last_line": 5}, {"title": "b", "first_line": 5, "last_line": 7}],
            "past the end": [{"title": "a", "first_line": 4, "last_line": 5}, {"title": "b", "first_line": 7, "last_line": 99}],
            "line zero": [{"title": "a", "first_line": 0, "last_line": 4}, {"title": "b", "first_line": 5, "last_line": 7}],
            "backwards": [{"title": "a", "first_line": 5, "last_line": 4}, {"title": "b", "first_line": 7, "last_line": 7}],
            "out of order": [{"title": "b", "first_line": 7, "last_line": 7}, {"title": "a", "first_line": 4, "last_line": 5}],
            "text left over": [{"title": "a", "first_line": 4, "last_line": 4}, {"title": "b", "first_line": 7, "last_line": 7}],
            "not numbers": [{"title": "a", "first_line": "4", "last_line": 4}, {"title": "b", "first_line": 5, "last_line": 7}],
            "no title": [{"first_line": 4, "last_line": 4}, {"title": "b", "first_line": 5, "last_line": 7}],
            "not a list": "four cases",
        }
        for name, cases in doubtful.items():
            with self.subTest(name):
                self.assertIsNone(self.split(cases))

    def test_the_last_lines_after_the_final_case_must_belong_to_it(self):
        text = TEXT + "\nNotes: nobody reads these, but they are not part of any case."
        self.assertIsNone(self.split(THREE, text))

    def many(self, n):
        lines = [f"Case {i} - Steps: do {i}. Expected: ok {i}." for i in range(1, n + 1)]
        cases = [{"title": f"c{i}", "first_line": i, "last_line": i} for i in range(1, n + 1)]
        return cases, "\n".join(lines)

    def test_more_than_the_cap_is_refused_with_a_message_not_run_as_one_case(self):
        # Run 83: 20 cases were pasted, the splitter said "too many", and everything ran as ONE case.
        cases, text = self.many(MAX_CASES + 1)
        with self.assertRaises(TooManyCases) as ctx:
            self.split(cases, text)
        self.assertEqual(ctx.exception.count, MAX_CASES + 1)
        self.assertIn(f"Found {MAX_CASES + 1} test cases, but at most {MAX_CASES} can be sent at once", str(ctx.exception))

    def test_exactly_the_cap_is_still_split(self):
        cases, text = self.many(MAX_CASES)
        self.assertEqual(len(self.split(cases, text)), MAX_CASES)

    def test_a_doubtful_answer_with_too_many_cases_is_still_just_no_split(self):
        cases, text = self.many(MAX_CASES + 1)
        cases[3]["first_line"] = 1  # overlaps: the model's answer cannot be trusted, so no message about counts
        self.assertIsNone(self.split(cases, text))

    def test_no_tool_call_or_a_provider_error_means_no_split(self):
        text_only = Reply(text="Here are the cases...", tool_calls=[], message={})
        self.assertIsNone(split_cases(TEXT, ScriptedModel(text_only)))
        self.assertIsNone(split_cases(TEXT, ScriptedModel(error=LLMError("provider down"))))

    def test_the_splitting_call_fails_fast_and_leaves_the_original_client_alone(self):
        client = LLMClient(provider="openrouter", model="m", api_key="k", timeout_s=120, max_retries=3)
        quick = _quick(client)
        self.assertEqual((quick.timeout_s, quick.max_retries), (30, 1))
        self.assertEqual((client.timeout_s, client.max_retries), (120, 3))


if __name__ == "__main__":
    unittest.main()
