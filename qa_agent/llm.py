"""The model layer: the agent's brain, reached over plain HTTP.

Gemini and OpenRouter both accept the same "chat completions" request
format (originally OpenAI's, now an industry standard). So one small client
covers both: only the base URL, the API key and the model name differ.

We call the endpoint with Python's built-in urllib instead of a vendor SDK.
That keeps dependencies at zero and makes the request visible: it is a JSON
POST, and the reply is JSON with the model's text and/or tool calls.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Optional


@dataclass(frozen=True)
class Provider:
    base_url: str
    key_env: str        # environment variable that holds the API key
    default_model: str
    key_url: str        # where to get a key (shown in error messages)


PROVIDERS = {
    # Gemini's OpenAI-compatible endpoint. Free tier available from AI Studio.
    "gemini": Provider(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        key_env="GEMINI_API_KEY",
        default_model="gemini-3.8-flash",
        key_url="https://aistudio.google.com/apikey",
    ),
    # One key, many models (Gemini, DeepSeek, Claude, ...). Pay per token from credit.
    "openrouter": Provider(
        base_url="https://openrouter.ai/api/v1",
        key_env="OPENROUTER_API_KEY",
        default_model="deepseek/deepseek-v4.1-flash",
        key_url="https://openrouter.ai/keys",
    ),
}

# 429 = rate limited, 5xx = provider having trouble. Both are worth a retry;
# anything else (400 bad request, 401 bad key) will fail the same way again.
RETRY_STATUS = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """The provider could not give us a usable reply."""


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict | None           # None when the model sent arguments that are not valid JSON
    raw_args: str = ""


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall]
    message: dict               # the assistant message exactly as received, to append to the history
    input_tokens: int = 0
    output_tokens: int = 0
    attempts: int = 1           # HTTP attempts it took; more than 1 means the provider was slow or rate-limiting
    retry_s: float = 0.0        # seconds spent waiting between those attempts


DEFAULT_TIMEOUT_S = 120


def _timeout_from_env() -> float:
    """QA_AGENT_TIMEOUT_S: how long one attempt may wait for the provider. Bad values fall back to the default."""
    try:
        seconds = float(os.environ.get("QA_AGENT_TIMEOUT_S", ""))
    except ValueError:
        return DEFAULT_TIMEOUT_S
    return seconds if seconds > 0 else DEFAULT_TIMEOUT_S


@dataclass
class LLMClient:
    provider: str
    model: str
    api_key: str = field(repr=False)   # repr=False keeps the key out of logs and tracebacks
    timeout_s: float = DEFAULT_TIMEOUT_S
    max_retries: int = 3
    # Called before each wait between attempts, so the UI can say "model is slow, retrying in 8s"
    # instead of looking stuck. Set by whoever runs the agent; never part of the request.
    on_retry: Optional[Callable[[dict], None]] = field(default=None, repr=False)

    @classmethod
    def from_env(cls, provider: str, model: str | None = None) -> "LLMClient":
        if provider not in PROVIDERS:
            raise LLMError(f"unknown provider '{provider}', choose from: {', '.join(PROVIDERS)}")
        p = PROVIDERS[provider]
        key = os.environ.get(p.key_env, "").strip()
        if not key:
            raise LLMError(f"{p.key_env} is not set. Get a key at {p.key_url} and put it in .env "
                           f"(see .env.example).")
        return cls(provider=provider, model=model or p.default_model, api_key=key,
                   timeout_s=_timeout_from_env())

    def chat(self, messages: list[dict], tools: list[dict], max_tokens: int = 8192) -> Reply:
        body = {
            "model": self.model,
            "messages": messages,
            "tools": [{"type": "function", "function": t} for t in tools],
            "tool_choice": "auto",
            "max_tokens": max_tokens,
        }
        data, attempts, waited = self._post("/chat/completions", body)

        # Some providers (OpenRouter included) can return HTTP 200 with an error inside.
        if "error" in data:
            raise LLMError(f"{self.provider} error: {data['error']}")
        if not data.get("choices"):
            raise LLMError(f"{self.provider} returned no choices: {str(data)[:300]}")

        message = data["choices"][0]["message"]
        calls = []
        for tc in message.get("tool_calls") or []:
            raw = tc["function"].get("arguments") or "{}"
            try:
                args = json.loads(raw)
                if not isinstance(args, dict):
                    args = None
            except json.JSONDecodeError:
                args = None  # the agent loop tells the model, so it can retry
            calls.append(ToolCall(id=tc["id"], name=tc["function"]["name"], args=args, raw_args=raw))

        usage = data.get("usage") or {}
        return Reply(
            text=(message.get("content") or "").strip(),
            tool_calls=calls,
            message=message,
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            attempts=attempts,
            retry_s=waited,
        )

    def _will_retry(self, attempt: int, delay: float, reason: str) -> None:
        if self.on_retry:
            try:
                self.on_retry({"attempt": attempt + 2, "of": self.max_retries + 1,
                               "in_s": round(delay, 1), "reason": reason})
            except Exception:
                pass  # a broken status display must never break the model call itself

    def _post(self, path: str, body: dict) -> tuple[dict, int, float]:
        """POST and parse. Returns (reply, attempts used, seconds spent waiting between attempts)."""
        waited = 0.0
        req = urllib.request.Request(
            PROVIDERS[self.provider].base_url + path,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                # urllib's default "Python-urllib/3.x" agent is blocked by some CDNs.
                "User-Agent": "qa-agent/0.1",
            },
            method="POST",
        )
        for attempt in range(self.max_retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    return json.loads(resp.read().decode("utf-8")), attempt + 1, waited
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:500]
                if e.code in RETRY_STATUS and attempt < self.max_retries:
                    delay = _retry_delay(e.headers.get("Retry-After"), attempt)
                    self._will_retry(attempt, delay, f"HTTP {e.code}")
                    time.sleep(delay)
                    waited += delay
                    continue
                raise LLMError(f"{self.provider} HTTP {e.code}: {detail}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < self.max_retries:
                    delay = _retry_delay(None, attempt)
                    self._will_retry(attempt, delay, "no answer in time" if "timed out" in str(e) else "connection problem")
                    time.sleep(delay)
                    waited += delay
                    continue
                raise LLMError(f"could not reach {self.provider}: {e}") from None
        raise LLMError("unreachable")  # the loop always returns or raises


def _retry_delay(retry_after: str | None, attempt: int) -> float:
    """Honour the server's Retry-After header if present, else back off 2s, 4s, 8s."""
    if retry_after:
        try:
            return min(float(retry_after), 60)
        except ValueError:
            pass
    return 2 ** (attempt + 1)
