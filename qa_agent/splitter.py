"""Split a pasted list of test cases into one text per case, whatever format it is in.

A model finds where each case starts and ends, by line number. The code then cuts the ORIGINAL
text at those lines, so the model can never reword a case or drop a line of it. If anything about
its answer looks wrong, we return None and the caller runs the whole text as one case, as before.
A text with more than MAX_CASES cases is the one exception: it is refused (TooManyCases), never run as one.
"""

from __future__ import annotations

import re
from dataclasses import replace

from .llm import LLMClient, LLMError

MIN_CHARS = 200    # shorter than this is one case; skip the model call
MAX_CASES = 12     # each case is a full run (about 800k input tokens), so cap the cost of one message
SPLIT_TIMEOUT_S = 30  # the user is waiting for the page to answer, so give up sooner than the agent loop does

SPLIT_TOOL = {
    "name": "report_cases",
    "description": "Report where each test case starts and ends in the numbered text.",
    "parameters": {"type": "object", "properties": {"cases": {"type": "array", "items": {
        "type": "object", "properties": {
            "title": {"type": "string", "description": "Short name of the case, taken from the text."},
            "first_line": {"type": "integer", "description": "Line number where the case starts (its title line if it has one)."},
            "last_line": {"type": "integer", "description": "Line number where the case ends (its last expected result)."}},
        "required": ["title", "first_line", "last_line"]}}}, "required": ["cases"]},
}

PROMPT = """You split pasted QA text into separate test cases. The text can be in any format: headings, numbered lists, tables, one case per line, plain sentences.

Each line starts with its number, like "12: ...". Call `report_cases` once with every test case in order.

Rules:
- A test case is one thing to check: its steps and its expected results belong together. Never split one case into several, and never merge two cases.
- first_line and last_line are line numbers from the text. Include the case's own title or heading line in its range.
- Lines before the first case that apply to all cases (an introduction, setup notes, "run these in the portal") are NOT part of any case: leave them out of every range.
- If the whole text is a single test case, report exactly one case."""

class TooManyCases(ValueError):
    """The text holds more cases than one message may start. The tester has to send them in smaller batches,
    because running them as one case would silently test only the first (runs 83+), and splitting them all
    could queue millions of tokens at once."""

    def __init__(self, count: int):
        super().__init__(f"Found {count} test cases, but at most {MAX_CASES} can be sent at once. "
                         f"Paste them in batches of {MAX_CASES} or fewer.")
        self.count = count


# The header split_cases writes on every case. A text that starts with it is already one case, so a
# re-run must not split it again.
CASE_HEADER = re.compile(r"Case \d+ of \d+: ")
_IGNORABLE = re.compile(r"^[\s\-=_*#~]*$")  # blank lines and separators such as --- or ===


def split_cases(text: str, client: LLMClient) -> list[str] | None:
    """One ready-to-run text per case, or None when the text is one case or the split can't be trusted."""
    if len(text.strip()) < MIN_CHARS:
        return None
    lines = text.splitlines()
    numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(lines, 1))
    messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": numbered}]
    try:
        reply = _quick(client).chat(messages, [SPLIT_TOOL], max_tokens=4096)
    except LLMError:
        return None
    call = next((c for c in reply.tool_calls if c.name == SPLIT_TOOL["name"] and c.args), None)
    cases = _valid_ranges((call.args or {}).get("cases") if call else None, lines)
    if not cases:
        return None
    if len(cases) > MAX_CASES:
        raise TooManyCases(len(cases))

    # What comes before the first case is shared context for all of them.
    intro = "\n".join(lines[:cases[0][1] - 1]).strip()
    texts = []
    for n, (title, first, last) in enumerate(cases, 1):
        parts = [f"Case {n} of {len(cases)}: {title}",
                 "(Test ONLY this case. The other cases are run separately.)"]
        if intro:
            parts += ["", intro]
        parts += ["", "\n".join(lines[first - 1:last]).strip("\n")]
        texts.append("\n".join(parts))
    return texts


def _valid_ranges(cases, lines: list[str]) -> list[tuple[str, int, int]] | None:
    """The model's answer as (title, first, last), or None unless it is exactly right:
    2 or more cases, in order, inside the text, not overlapping, and no stray text between them.
    Too many is checked by the caller: it is an error the tester must hear about, not a doubt."""
    if not isinstance(cases, list) or len(cases) < 2:
        return None
    out: list[tuple[str, int, int]] = []
    for c in cases:
        if not isinstance(c, dict):
            return None
        title, first, last = c.get("title"), c.get("first_line"), c.get("last_line")
        if not (isinstance(title, str) and isinstance(first, int) and isinstance(last, int)):
            return None
        if not 1 <= first <= last <= len(lines):
            return None
        out.append((title.strip() or f"case {len(out) + 1}", first, last))
    for (_, _, prev_last), (_, first, _) in zip(out, out[1:]):
        if first <= prev_last:
            return None
    # Everything after the intro must belong to a case, apart from blank lines and separators.
    covered = {n for _, first, last in out for n in range(first, last + 1)}
    for n in range(out[0][1], len(lines) + 1):
        if n not in covered and not _IGNORABLE.match(lines[n - 1]):
            return None
    return out


def _quick(client: LLMClient) -> LLMClient:
    """A copy that fails fast: one retry and a short wait, since a person is waiting on the answer."""
    if isinstance(client, LLMClient):
        return replace(client, timeout_s=min(client.timeout_s, SPLIT_TIMEOUT_S), max_retries=1, on_retry=None)
    return client
