"""LLMClient tests. The network is faked, so no API key or credit is needed."""

import io
import json
import unittest
import urllib.error
from unittest import mock

from qa_agent.llm import LLMClient, LLMError


def _response(payload: dict):
    """Something that behaves like the object urlopen() returns."""
    resp = mock.MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__.return_value = resp
    return resp


def _http_error(code: int, body: str = "{}", retry_after=None):
    headers = {"Retry-After": retry_after} if retry_after else {}
    return urllib.error.HTTPError("https://x", code, "err", headers, io.BytesIO(body.encode()))


OK_REPLY = {
    "choices": [{"message": {
        "role": "assistant", "content": "Clicking the T-Shirt button.",
        "tool_calls": [{"id": "call_1", "type": "function",
                        "function": {"name": "click", "arguments": '{"element_id": 4}'}}],
    }}],
    "usage": {"prompt_tokens": 1200, "completion_tokens": 30},
}


class LLMClientTest(unittest.TestCase):
    def setUp(self):
        self.client = LLMClient(provider="openrouter", model="some/model", api_key="sk-test")

    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_builds_request_and_parses_tool_call(self, urlopen):
        urlopen.return_value = _response(OK_REPLY)
        tools = [{"name": "click", "description": "Click.", "parameters": {"type": "object"}}]

        reply = self.client.chat([{"role": "user", "content": "hi"}], tools)

        req = urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(req.headers["Authorization"], "Bearer sk-test")
        body = json.loads(req.data)
        self.assertEqual(body["model"], "some/model")
        self.assertEqual(body["tools"][0], {"type": "function", "function": tools[0]})

        self.assertEqual(reply.text, "Clicking the T-Shirt button.")
        self.assertEqual(reply.tool_calls[0].name, "click")
        self.assertEqual(reply.tool_calls[0].args, {"element_id": 4})
        self.assertEqual((reply.input_tokens, reply.output_tokens), (1200, 30))
        # The raw message goes back into the history unchanged, so provider extras survive.
        self.assertEqual(reply.message, OK_REPLY["choices"][0]["message"])

    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_invalid_json_arguments_become_none(self, urlopen):
        bad = json.loads(json.dumps(OK_REPLY))
        bad["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = '{"element_id": 4'
        urlopen.return_value = _response(bad)
        call = self.client.chat([], []).tool_calls[0]
        self.assertIsNone(call.args)
        self.assertEqual(call.raw_args, '{"element_id": 4')

    @mock.patch("qa_agent.llm.time.sleep")
    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_retries_on_rate_limit_then_succeeds(self, urlopen, sleep):
        urlopen.side_effect = [_http_error(429, retry_after="3"), _http_error(503), _response(OK_REPLY)]
        reply = self.client.chat([], [])
        self.assertEqual(reply.tool_calls[0].name, "click")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [3.0, 4])  # Retry-After, then backoff

    @mock.patch("qa_agent.llm.time.sleep")
    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_reply_says_how_many_attempts_and_how_long_it_waited(self, urlopen, sleep):
        urlopen.side_effect = [_http_error(429, retry_after="3"), _http_error(503), _response(OK_REPLY)]
        reply = self.client.chat([], [])
        self.assertEqual((reply.attempts, reply.retry_s), (3, 7.0))  # waited 3s (Retry-After) + 4s (backoff)

    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_a_first_try_success_reports_one_attempt_and_no_waiting(self, urlopen):
        urlopen.return_value = _response(OK_REPLY)
        reply = self.client.chat([], [])
        self.assertEqual((reply.attempts, reply.retry_s), (1, 0.0))

    @mock.patch("qa_agent.llm.time.sleep")
    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_on_retry_announces_each_wait_before_it_starts(self, urlopen, sleep):
        urlopen.side_effect = [_http_error(429, retry_after="3"), urllib.error.URLError("timed out"),
                               _response(OK_REPLY)]
        seen = []
        sleep.side_effect = lambda s: seen.append(("sleep", s))
        self.client.on_retry = lambda info: seen.append(("told", info))
        self.client.chat([], [])
        self.assertEqual(seen, [
            ("told", {"attempt": 2, "of": 4, "in_s": 3.0, "reason": "HTTP 429"}), ("sleep", 3.0),
            ("told", {"attempt": 3, "of": 4, "in_s": 4, "reason": "no answer in time"}), ("sleep", 4)])

    @mock.patch("qa_agent.llm.time.sleep")
    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_a_broken_retry_callback_does_not_break_the_call(self, urlopen, sleep):
        urlopen.side_effect = [_http_error(503), _response(OK_REPLY)]

        def broken(info):
            raise RuntimeError("the UI is gone")

        self.client.on_retry = broken
        self.assertEqual(self.client.chat([], []).tool_calls[0].name, "click")

    def test_timeout_can_be_set_from_the_environment_and_bad_values_are_ignored(self):
        for value, expected in (("45", 45.0), ("0", 120), ("-5", 120), ("soon", 120), ("", 120)):
            with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "k", "QA_AGENT_TIMEOUT_S": value}, clear=True):
                self.assertEqual(LLMClient.from_env("gemini").timeout_s, expected, value)

    @mock.patch("qa_agent.llm.time.sleep")
    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_bad_key_fails_without_retry(self, urlopen, sleep):
        urlopen.side_effect = _http_error(401, '{"error": "invalid key"}')
        with self.assertRaisesRegex(LLMError, "HTTP 401.*invalid key"):
            self.client.chat([], [])
        sleep.assert_not_called()

    @mock.patch("qa_agent.llm.urllib.request.urlopen")
    def test_error_inside_200_response(self, urlopen):
        urlopen.return_value = _response({"error": {"message": "model not found"}})
        with self.assertRaisesRegex(LLMError, "model not found"):
            self.client.chat([], [])

    def test_from_env_requires_key_and_uses_default_model(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(LLMError, "GEMINI_API_KEY is not set"):
                LLMClient.from_env("gemini")
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "k"}, clear=True):
            self.assertEqual(LLMClient.from_env("gemini").model, "gemini-3.8-flash")
            self.assertEqual(LLMClient.from_env("gemini", "other").model, "other")

    def test_key_not_in_repr(self):
        self.assertNotIn("sk-test", repr(self.client))


if __name__ == "__main__":
    unittest.main()
