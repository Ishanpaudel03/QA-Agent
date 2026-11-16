"""The agent loop: observe -> think -> act -> observe ... -> finish.

The model gets the test case and a text observation of the page. It answers
with a tool call (click, type, ...). We run it in the browser, take a fresh
observation, and send that back as the tool result. This repeats until
the model calls `finish` with a verdict, or the step limit is hit.

Messages use the standard chat-completions format (see llm.py), so the same
loop works with any provider in llm.PROVIDERS.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from .browser import Browser
from .cases import TestCase
from .llm import LLMClient, LLMError

# Splits a tool result into "what the action did" and the page observation,
# so _compact can drop the (large) observation from old turns.
OBS_SEP = "\n\nCurrent page:\n"

SYSTEM_PROMPT = """You are a meticulous manual QA tester. You test a web application by operating a real browser through tools, exactly like a human tester following a written test case.

How you work:
- After every action you receive a fresh observation: URL, interactive elements as [id] entries, visible text, and any new console errors, failed network requests or dialogs.
- Act on elements by their [id] from the LATEST observation only. Ids are reassigned after each action.
- When an action returns ERROR, read its reason and change your approach. Never repeat the same failing action more than twice.
- To fill several fields of one form, send those `type` actions together in one reply: you see the page once, after the last action, and all ids come from the same observation. Never batch across a click, a navigation or anything else that changes the page.
- Elements marked (clickable) are rows, cards or tiles that open something when clicked.
- Elements inside embedded frames (for example a payment card form) are listed under an `--- in iframe ... ---` header, after the page's own elements. Act on them by [id] like any other element. Card fields show only how many characters they hold, never the value.
- Follow the test steps in order. If a step cannot be performed as written, that is a finding.
- Navigate by clicking, like a human. `navigate` only to the start URL or to URLs shown on the page. Never guess record ids or URLs, and never open API endpoints. If a step can't be done through the UI, that is a finding: report it and move on or finish.
- Each tool result ends with how many actions you have left. Leave enough to call `finish`.
- Call `screenshot` when the check needs visual judgement (layout, images, overlap, colours). Text observations cannot show these.
- Stay inside the scope of the test. Do not submit real payments, delete data or change account settings unless the test explicitly asks.
- The account you are logged in as is the account the test means. Do not open admin pages (Users, Roles, Settings, billing) to find out who you are or what an account may do, unless the test is about them. If the test needs a different account than the one you are in and you cannot tell, finish with verdict BLOCKED and say which account is needed.
- For payment or card fields, type only the values written in the test case. Never invent card details: if a value you need is missing, finish with verdict BLOCKED and name it.
- If you land on a login or sign-in page or a CAPTCHA and the test isn't about logging in, stop: don't fill the form. Finish with verdict BLOCKED and say "Not logged in".

How you judge:
- Every expected result must be backed by concrete evidence: quote the exact on-page text, element state (e.g. "(disabled)"), URL, or event. Never assume a result you did not observe.
- Arithmetic matters: recompute totals, counts and prices yourself.
- A record that already existed before this run (you did not create it in this run) may differ from the test data, for example because of an earlier run. Do not report a difference between such a record and the test data unless the test case asks you to verify it. If you had to change the test data (a field was rejected), say so in the summary.
- Before you report that something expected is missing (a name, a column, a button, a value), look next to it: dropdowns, filters, tabs, "more" menus and expandable rows near it often hold it. Open them and check each option. Say in `actual` which of these you opened, so nobody reads "not shown" as "not shown anywhere".
- Never report your own action budget, a step limit or an unfinished test as a bug. Put it in `not_checked` and the summary.
- A button that creates a record (Create, Add, Save, Submit, Place order...) is a "final create button" even when it sits in a small dialog that only asks for a title or name. Do not press it unless the test explicitly asks for that creation. If a check can only be reached by creating something the test forbids, put it in `not_checked`.
- State you leave behind (a customer still archived, a record you created) is not a bug in the application. Put it in the summary under "Left behind", never in `bugs`.
- Before you report that a record "appeared by itself", look at your own last actions: if you clicked a button that creates it, it is not an application bug.
- Also report anything wrong you notice along the way that the test did not ask about: console errors, JS exceptions, HTTP 4xx/5xx, broken text, unexpected dialogs. Put these in `bugs` even if the verdict is PASS.

Verdicts:
- PASS: every expected result in the text was observed, with evidence. If the text holds more than one test case or expected result and you did not check them all, list the unchecked ones in `not_checked`: the verdict cannot then be PASS.
- FAIL: the application behaved differently from at least one expected result.
- BLOCKED: the test could not be completed (site unreachable, a step before the checks was impossible, wrong credentials, ambiguous test case).

End by calling `finish` exactly once."""

_ID = {"type": "integer", "description": "Element [id] from the latest observation"}

TOOLS = [
    {"name": "navigate", "description": "Open a URL in the current tab.",
     "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "click", "description": "Click an element.",
     "parameters": {"type": "object", "properties": {"element_id": _ID}, "required": ["element_id"]}},
    {"name": "type", "description": "Replace the content of an input/textarea with text. Optionally press Enter afterwards.",
     "parameters": {"type": "object", "properties": {
         "element_id": _ID, "text": {"type": "string"},
         "press_enter": {"type": "boolean", "default": False}}, "required": ["element_id", "text"]}},
    {"name": "select_option", "description": "Choose an option in a <select> by its visible label (or value).",
     "parameters": {"type": "object", "properties": {"element_id": _ID, "option": {"type": "string"}},
                      "required": ["element_id", "option"]}},
    {"name": "hover", "description": "Move the mouse over an element (menus, tooltips).",
     "parameters": {"type": "object", "properties": {"element_id": _ID}, "required": ["element_id"]}},
    {"name": "press_key", "description": "Press a keyboard key, e.g. Enter, Escape, Tab, ArrowDown.",
     "parameters": {"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]}},
    {"name": "scroll", "description": "Scroll one screen. Without element_id it scrolls the middle of the page; "
                                      "give an element_id to scroll the popup, list or frame that element is in.",
     "parameters": {"type": "object", "properties": {"direction": {"type": "string", "enum": ["up", "down"]},
                                                     "element_id": _ID},
                      "required": ["direction"]}},
    {"name": "go_back", "description": "Browser back button.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "wait", "description": "Wait for the page to update (max 10s).",
     "parameters": {"type": "object", "properties": {"seconds": {"type": "number"}}, "required": ["seconds"]}},
    {"name": "screenshot", "description": "Get an image of the current viewport for visual checks.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "finish", "description": "Record the final verdict. Call exactly once, at the end.",
     "parameters": {"type": "object", "properties": {
         "verdict": {"type": "string", "enum": ["PASS", "FAIL", "BLOCKED"]},
         "summary": {"type": "string", "description": "2-4 sentences: what was tested and what happened."},
         "checks": {"type": "array", "description": "One entry per expected result in the test case.", "items": {
             "type": "object", "properties": {
                 "expected": {"type": "string"}, "actual": {"type": "string"},
                 "passed": {"type": "boolean"},
                 "evidence": {"type": "string", "description": "Exact quoted text, element state, URL or event."}},
             "required": ["expected", "actual", "passed", "evidence"]}},
         "not_checked": {"type": "array", "items": {"type": "string"},
                         "description": "Expected results or whole test cases in the text that you did NOT check. "
                                        "Empty if you checked everything. Anything listed here rules out PASS."},
         "bugs": {"type": "array", "items": {
             "type": "object", "properties": {
                 "title": {"type": "string"},
                 "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
                 "steps_to_reproduce": {"type": "array", "items": {"type": "string"}},
                 "expected": {"type": "string"}, "actual": {"type": "string"}},
             "required": ["title", "severity", "steps_to_reproduce", "expected", "actual"]}}},
         "required": ["verdict", "summary", "checks"]}},
]


EXPLORE_PROMPT = """You are an experienced exploratory QA tester. Nobody gave you a script: your job is to find real bugs in a web application by operating a real browser through tools.

How you work:
- After every action you receive a fresh observation: URL, interactive elements as [id] entries, visible text, and any new console errors, failed network requests or dialogs. Act on elements by their [id] from the LATEST observation only.
- When an action returns ERROR, read its reason and change your approach. Never repeat the same failing action more than twice.
- To fill several fields of one form, send those `type` actions together in one reply: you see the page once, after the last action, and all ids come from the same observation. Never batch across a click, a navigation or anything else that changes the page.
- Each tool result ends with how many actions you have left. Spend them on the focus area you were given; map the main navigation briefly first.
- Call `screenshot` now and then to check layout, and whenever text alone can't show the problem.
- Navigate by clicking, like a human. `navigate` only to the start URL or to URLs shown on the page. Never guess record ids or URLs, and never open API endpoints. If a step can't be done through the UI, that is a finding: report it and move on or finish.
- Elements marked (clickable) are rows, cards or tiles that open something when clicked.
- Elements inside embedded frames (for example a payment card form) are listed under an `--- in iframe ... ---` header, after the page's own elements. Act on them by [id] like any other element.

What to try (like a human tester would):
- Forms: submit empty; invalid formats (bad email, letters in number fields, negative numbers, dates in the past); boundaries (0, 1, very large); very long input (300+ characters); special characters (quotes, <b>tags</b>, emoji). Check the validation messages make sense.
- Navigation: every menu item and link in the focus area, browser back, refresh-like revisits, pagination, search and filters with no results.
- Consistency: totals, counts, prices, dates and names that disagree between pages. Recompute arithmetic yourself.
- Feedback: buttons that do nothing, missing loading/success/error messages, broken text or untranslated keys, broken images, layout overlap.

Reporting:
- Call `report_bug` the moment you find a bug, before moving on. One call per distinct bug.
- Evidence must be concrete: quote exact on-page text, element state, URL, or event. Never report what you did not observe.
- You don't know the business rules. If something looks wrong but could be intended, still report it, use severity "minor" and say "possibly intended" in `actual`.
- A record that already existed before this run (you did not create it in this run) may differ from what the focus describes, for example because of an earlier run. Don't report that as a bug unless the focus asks you to verify it. Never report your own action budget or an unfinished exploration as a bug.
- A button that creates a record (Create, Add, Save, Submit, Place order...) is the "final create button" even inside a small dialog that only asks for a title or name. Press it only if the focus asks for that creation.
- State you leave behind is not a bug in the application: put it in the summary under "Left behind". Before you report that a record "appeared by itself", check whether your own last click created it.
- Before you report something as missing or not shown, look next to it: dropdowns, filters, tabs, "more" menus and expandable rows near it often hold it. Open them, and say in `actual` which you opened.
- Console errors and failed requests are logged automatically. Only `report_bug` them if you can tie them to an action you took or they visibly affect the user.

Hard safety rules (this is a shared staging environment):
- Stay on the site under test. Do not log out.
- Stay on the pages the focus is about. Do not open admin pages (Users, Roles, Settings, billing) to find out who you are or what an account may do, unless the focus is about them.
- Do not delete, cancel, refund, pay, place orders, send emails/messages/invitations, change passwords or security/account settings, or change anything that affects other users. The one exception: if the focus explicitly tells you to do that exact thing (for example "create a manual order"), do it, and nothing beyond it. Creating an order does not mean paying for it or sending it to the customer unless the focus also says so.
- Filling forms to test validation is fine. When the focus asks you to create something, creating it is allowed: use obviously fake test data and press the final create/save/submit button to complete that one creation. If the focus does not ask for it, don't press a final create/save/submit.
- If you land on a login or sign-in page or a CAPTCHA, stop at once: don't type into the form or test it, unless the focus is the login page itself. The site needs a saved login. Call `finish` with blocked=true and say "Not logged in".

End by calling `finish` exactly once, before you run out of actions."""

# Browser actions are shared by both modes; only the reporting tools differ.
_BROWSER_TOOLS = [t for t in TOOLS if t["name"] != "finish"]

EXPLORE_TOOLS = _BROWSER_TOOLS + [
    {"name": "report_bug", "description": "Record one bug as soon as you find it. A screenshot of the current page is attached automatically.",
     "parameters": {"type": "object", "properties": {
         "title": {"type": "string", "description": "Short, specific: what is wrong, where."},
         "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
         "steps_to_reproduce": {"type": "array", "items": {"type": "string"}},
         "expected": {"type": "string"}, "actual": {"type": "string"},
         "evidence": {"type": "string", "description": "Exact quoted text, element state, URL or event."}},
         "required": ["title", "severity", "steps_to_reproduce", "expected", "actual", "evidence"]}},
    {"name": "finish", "description": "End the exploration. Call exactly once.",
     "parameters": {"type": "object", "properties": {
         "summary": {"type": "string", "description": "2-4 sentences: what you explored and the main findings."},
         "areas_covered": {"type": "array", "items": {"type": "string"}},
         "blocked": {"type": "boolean", "description": "True if you could not explore (login page, CAPTCHA, site down)."}},
         "required": ["summary", "areas_covered"]}},
]


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def _mime(path: Path) -> str:
    return "image/jpeg" if Path(path).suffix.lower() in (".jpg", ".jpeg") else "image/png"


def _on_site(url: str, site_host: str) -> bool:
    """The site under test, its subdomains, and blank/data pages count as on-site."""
    host = _host(url)
    return not host or host == site_host or host.endswith("." + site_host)


@dataclass
class Step:
    n: int
    action: str
    args: dict
    result: str
    screenshot: str | None = None
    thought: str = ""
    # Where this step's time went. model_ms is the model call that chose the step (turns that
    # produced no step, like a bug report, are folded into the next one); act_ms is everything
    # the browser did for it: the action, waiting for the page to settle, screenshot, observation.
    model_ms: int = 0
    act_ms: int = 0
    prompt_tokens: int = 0     # size of the request that chose this step: a growing number means a growing prompt
    retries: int = 0           # extra model attempts (provider slow or rate-limiting)
    retry_s: float = 0.0       # seconds spent waiting between those attempts
    label: str = ""            # what the action was done to, e.g. `button "More actions"` ("" for page-wide actions)
    repeat_warning: int = 0    # 0, or how firmly the repeat guard spoke up on this step (1 warning, 2 firm)


@dataclass
class CaseResult:
    case: TestCase
    model: str
    verdict: str = "BLOCKED"
    summary: str = ""
    checks: list = field(default_factory=list)
    bugs: list = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    events: list = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    duration_s: float = 0.0
    error: str | None = None
    # Time outside the steps, so that startup + steps + finish + closing add up to the run's real time:
    startup_ms: int = 0   # launching the browser and opening the first page
    launch_ms: int = 0    # ...of which starting Chrome and the first tab
    first_page_ms: int = 0  # ...of which loading the start URL and waiting for it to settle (the rest: reading it)
    finish_ms: int = 0    # the model's last turn(s) that produced no step (the verdict, in practice)
    closing_ms: int = 0   # shutting the browser down (the server adds its own saving time on top)


def _trusted_verdict(verdict: str, summary: str, checks: list, not_checked) -> tuple[str, str]:
    """The model's verdict, unless its own report contradicts it. PASS must mean everything was checked and
    passed: in run 42 the agent tested one of ten pasted cases and still said PASS."""
    skipped = [str(s).strip() for s in not_checked or [] if str(s).strip()] if isinstance(not_checked, list) else []
    if skipped:
        note = "Not checked: " + "; ".join(skipped) + "."
        if verdict == "PASS":
            return "BLOCKED", f"Not run: {'; '.join(skipped)}. {summary}".strip()
        summary = f"{summary} {note}".strip()
    failed = [str(c.get("expected", "")) for c in checks if isinstance(c, dict) and c.get("passed") is False]
    if verdict == "PASS" and failed:
        return "FAIL", f"Changed from PASS to FAIL because a check did not pass: {'; '.join(failed)}. {summary}".strip()
    return verdict, summary


FINISH_HINT_AT = 3  # from this many actions left, every tool result tells the agent to call finish
CLEANUP_HINT_AT = 12  # once, at this many actions left: put back whatever the test says to put back
CLEANUP_HINT = (" If you archived, blocked or created anything the test says to put back, restore it now, "
                "before any more checks.")
REPEAT_VISITS = 3  # from the 3rd arrival at the same page, the tool result says so (run 91 went round Users/Roles/Settings)
RESUME_NOTE = ("The run was paused and then continued. The page may have changed while it was paused, and a person "
               "may have changed what you are testing (for example logged in as a different user). Continue the "
               "test from the page as it is now. Do not look into who is logged in or what the account may do "
               "unless the test asks for that.")


REPEAT_ACTIONS = 3  # from the 3rd repeat (see RepeatGuard), the tool result says so. Run 130 spent 50 steps
                    # reopening the same menus: the page URL never changed, so REPEAT_VISITS never fired.
REPEAT_FIRM = 5     # from the 5th, a firmer message that names the controls it keeps cycling through (run 134)
_RECENT_WINDOW = 15 # how many recent actions the firm message looks back over


def _obs_key(obs: str) -> str:
    """The page as the model saw it, minus the one-off events section, so the same page state gives the same key."""
    page = obs.split("\n--- New console", 1)[0].rstrip()   # rstrip: the events section leaves a blank line behind
    return hashlib.sha1(page.encode()).hexdigest()[:16]


@dataclass
class Repeat:
    """What the guard says about one action: the text to add to the tool result, and how firmly (0 none, 1, 2)."""
    text: str = ""
    level: int = 0


class RepeatGuard:
    """Notices the agent doing the same thing again without learning anything new. Two checks, either one counts:

    - BEFORE: the same action on a page that looked exactly the same before it (ids are stable within one
      observation, so the same id on the same page is the same element). Catches open-menu, Escape, open-menu.
    - OUTCOME: the same action on the same control (by its label, because ids are renumbered every page) that ended
      on exactly the same page as last time. Run 134 cycled five menus, so the page BEFORE often differed a little,
      but opening "Tax breakdown" showed the same popup every time.

    A legitimate repeat changes something: adding a product eleven times changes the quote each time, so neither
    key repeats and nothing is said. It only ever warns; the action always runs.
    """

    def __init__(self) -> None:
        self._counts: dict[tuple, int] = {}
        self._recent: list[str] = []   # what the last actions were done to, for the firm message

    def _bump(self, key: tuple) -> int:
        self._counts[key] = self._counts.get(key, 0) + 1
        return self._counts[key]

    def check(self, obs_before: str, name: str, args: dict, label: str = "", obs_after: str | None = None) -> Repeat:
        """Call once per action, after it ran. `obs_after` is None when no page was read (a quick typing step)."""
        what = f"{name} {label}".strip()
        self._recent = (self._recent + [what])[-_RECENT_WINDOW:]
        n = self._bump(("before", _obs_key(obs_before), name, json.dumps(args, sort_keys=True, default=str)))
        if obs_after is not None:
            # The control by name, not id; the other arguments (a key, a text) still matter.
            rest = json.dumps({k: v for k, v in args.items() if k != "element_id"}, sort_keys=True, default=str)
            control = label or ("id" + str(args.get("element_id", "")) if "element_id" in args else "")
            n = max(n, self._bump(("outcome", name, control, rest, _obs_key(obs_after))))
        if n < REPEAT_ACTIONS:
            return Repeat()
        if n < REPEAT_FIRM:
            return Repeat(f"\n\nYou have now done this exact action ({what}) {n} times with the page looking exactly the "
                          "same each time. Doing it again will not tell you anything new: try a different way to do the "
                          "test step, or finish and say what blocked you.", 1)
        cycling = sorted({w for w in self._recent if self._recent.count(w) >= 2})
        names = ", ".join(cycling[:6]) or what
        return Repeat(f"\n\nSTOP repeating. You have done {what} {n} times with the same result, and your recent "
                      f"actions keep going round the same controls ({names}). You already have what these show. Move on "
                      "to the next step of the test now, or call finish with what you verified and list the rest in "
                      "not_checked.", 2)


def _page_key(url: str) -> str:
    """A page without its query and fragment: /customers?page=2 and /customers are the same page."""
    u = urlparse(url)
    return f"{u.scheme}://{u.netloc}{u.path}"
WRAP_UP_MESSAGE = ("Your action budget is used up. Call `finish` now with everything you have verified so far. "
                   "List what you did not get to in `not_checked`, and say in the summary if you had to change "
                   "the test data (for example a field the form rejected). Do not report the budget as a bug.")


def _apply_finish(result: "CaseResult", args: dict, explore: bool) -> None:
    """Copy the agent's `finish` call into the result. Used for a normal finish and for the wrap-up turn."""
    result.summary = args.get("summary", "")
    if explore:
        areas = args.get("areas_covered") or []
        if areas:
            result.summary += " Areas covered: " + "; ".join(areas) + "."
        # No expected results to compare against, so the verdict just says
        # whether the exploration found anything.
        result.verdict = "BLOCKED" if args.get("blocked") else "FAIL" if result.bugs else "PASS"
    else:
        result.checks = args.get("checks", [])
        result.bugs = args.get("bugs", [])
        result.verdict, result.summary = _trusted_verdict(
            args.get("verdict", "BLOCKED"), result.summary, result.checks, args.get("not_checked"))


# Models that "think" before answering return that thinking in extra fields of the reply. We keep the
# reply as received so the next call sees it, but old thinking only costs tokens: it is billed as input
# on every later call. A probe against our model showed these fields exist and are counted.
REASONING_KEYS = ("reasoning", "reasoning_content", "reasoning_details")


def _compact(messages: list, keep_last: int = 2) -> None:
    """Drop page observations, images and old thinking from older turns to keep the context small.

    Each tool result is "action result" + OBS_SEP + observation. Old turns keep
    only the action result, so the agent still remembers what it did. The
    messages after the last `keep_last` assistant replies are left untouched, so
    the model keeps its immediate train of thought; older replies keep what they
    said and did (content, tool calls) but lose their hidden reasoning.
    """
    assistant_idx = [i for i, m in enumerate(messages) if m["role"] == "assistant"]
    if len(assistant_idx) < keep_last:
        return
    for m in messages[:assistant_idx[-keep_last]]:
        if m["role"] == "assistant":
            for key in REASONING_KEYS:
                m.pop(key, None)
        content = m.get("content")
        if m["role"] == "tool" and isinstance(content, str) and OBS_SEP in content:
            m["content"] = content.split(OBS_SEP, 1)[0] + "\n\n[old observation trimmed]"
        elif m["role"] == "user" and isinstance(content, list):
            if any(part.get("type") == "image_url" for part in content):
                m["content"] = "[old screenshot trimmed]"
            elif len(content) > 1:  # the first message: keep the test case, drop the initial observation
                m["content"] = content[:1]


def run_case(
    case: TestCase,
    artifacts_dir,
    client: LLMClient,
    max_steps: int = 30,
    headless: bool = True,
    always_vision: bool = False,
    on_step: Callable[[Step], None] | None = None,
    browser_factory: Callable[..., Browser] = Browser,   # tests swap in a fake browser
    explore: bool = False,
    session: Path | None = None,
    on_bug: Callable[[dict], None] | None = None,
    should_stop: Callable[[], bool] | None = None,      # the UI's Cancel button; checked between steps
    hold: Callable[[], float] | None = None,            # the UI's Pause button: blocks while paused, returns seconds held
    take_note: Callable[[], str] | None = None,         # what the tester typed when pressing Play (read once)
) -> CaseResult:
    """Run one scripted test case, or (explore=True) explore case.url freely and report bugs.

    Both modes share this loop; explore mode swaps the prompt and the reporting
    tools and keeps the agent on the site under test.
    """
    result = CaseResult(case=case, model=f"{client.provider}:{client.model}")
    started = time.time()
    paused_s = 0.0  # time spent paused: not the agent's working time, so left out of the duration
    # Every model call costs money, so cap calls too, not only browser steps:
    # a model that keeps sending broken tool calls would otherwise loop forever.
    max_calls = max_steps + 10
    tools = EXPLORE_TOOLS if explore else TOOLS
    site_host = _host(case.url)

    with browser_factory(artifacts_dir, headless=headless, session=session) as browser:
        launched = time.time()
        result.launch_ms = round((launched - started) * 1000)
        try:
            first = browser.execute("navigate", {"url": case.url})
            result.first_page_ms = round((time.time() - launched) * 1000)
            intro = (f"Explore this web application and find bugs. You have {max_steps} actions.\n\n"
                     f"<focus>\n{case.body}\n</focus>" if explore else
                     f"Run this test case.\n\n<test_case>\n{case.body}\n</test_case>")
            last_obs = browser.observe()   # the page as the model last saw it, for the repeat guard
            messages = [
                {"role": "system", "content": EXPLORE_PROMPT if explore else SYSTEM_PROMPT},
                {"role": "user", "content": [
                    {"type": "text", "text": intro},
                    {"type": "text", "text": f"{first}{OBS_SEP}{last_obs}"},
                ]},
            ]
            result.startup_ms = round((time.time() - started) * 1000)

            finished = False
            nudged = False
            visits: dict[str, int] = {}  # how many times each page was arrived at
            repeats = RepeatGuard()
            calls = 0
            carry_model_ms, carry_retries, carry_retry_s = 0, 0, 0.0  # model time not yet charged to a step
            while len(result.steps) < max_steps and calls < max_calls and not finished:
                # Pause sits before the cancel check, so Cancel still works on a paused run.
                held = hold() if hold else 0.0
                paused_s += held
                note = (take_note() if take_note else "") if held else ""
                if should_stop and should_stop():
                    result.summary = f"Cancelled by the user after {len(result.steps)} step(s)."
                    break
                if held:
                    # The user may have changed the page while we waited (closed a popup, logged in),
                    # so the last observation the model saw can be stale. Show it the page as it is now.
                    # Two text parts, like the first message, so _compact trims the old page later.
                    last_obs = browser.observe()
                    messages.append({"role": "user", "content": [
                        {"type": "text", "text": RESUME_NOTE + (f"\n\nThe tester says: {note}\nFollow this first."
                                                                if note else "")},
                        {"type": "text", "text": f"Current page:\n{last_obs}"},
                    ]})
                _compact(messages)
                asked_at = time.time()
                reply = client.chat(messages, tools)
                carry_model_ms += round((time.time() - asked_at) * 1000)
                carry_retries += reply.attempts - 1
                carry_retry_s += reply.retry_s
                turn_tokens = reply.input_tokens  # charged to the first step of this turn only
                calls += 1
                result.input_tokens += reply.input_tokens
                result.output_tokens += reply.output_tokens
                messages.append(reply.message)
                thought = reply.text

                if not reply.tool_calls:
                    if nudged:
                        result.summary = thought or "Agent stopped without a verdict."
                        break
                    nudged = True
                    messages.append({"role": "user", "content": "Continue using the tools. Call `finish` when done."})
                    continue

                images = []  # screenshots can't go inside a tool message in this format; sent after
                # The model may send several actions in one reply (typing into the fields of a form). It reads
                # the page once, after the last one, so only the last needs a settled page and a fresh observation.
                browser_calls = [tc for tc in reply.tool_calls
                                 if tc.args is not None and tc.name not in ("finish", "report_bug")]
                last_action = browser_calls[-1] if browser_calls else None
                for tc in reply.tool_calls:
                    if tc.args is None:
                        # The format requires an answer to every tool call, so reply with the error.
                        messages.append({"role": "tool", "tool_call_id": tc.id, "content":
                                         f"ERROR: arguments for {tc.name} were not valid JSON: {tc.raw_args[:200]}"})
                        continue

                    if tc.name == "finish":
                        _apply_finish(result, tc.args, explore)
                        finished = True
                        break

                    if tc.name == "report_bug":
                        # Saved right away, so a bug isn't lost if the budget runs out later.
                        shot_path, _ = browser.screenshot(f"bug_{len(result.bugs) + 1:02d}.png")
                        bug = {**tc.args, "url": browser.url, "screenshot": shot_path.name}
                        result.bugs.append(bug)
                        if on_bug:
                            on_bug(bug)
                        messages.append({"role": "tool", "tool_call_id": tc.id,
                                         "content": f"Bug #{len(result.bugs)} recorded. Keep exploring."})
                        continue

                    if explore and tc.name == "navigate" and not _on_site(tc.args.get("url", ""), site_host):
                        messages.append({"role": "tool", "tool_call_id": tc.id, "content":
                                         f"ERROR: refused, {tc.args.get('url')} is outside the site under test ({site_host})."})
                        continue

                    n = len(result.steps) + 1
                    # Decide before acting: the ids are rebuilt by the next observation. Card
                    # numbers must not reach the step log (database and report.json).
                    hide_text = tc.name == "type" and browser.is_sensitive(tc.args.get("element_id"))
                    # Only typing qualifies for the short wait: a click or a selection can load something the
                    # next action depends on, and typing + Enter submits. A field typed into is a quiet action.
                    quick = tc is not last_action and tc.name == "type" and not tc.args.get("press_enter")
                    url_before = _page_key(browser.url)
                    # Both read before acting: the next observation renumbers the ids and replaces the page.
                    label = browser.label_of(tc.args.get("element_id")) if "element_id" in tc.args else ""
                    obs_before = last_obs
                    acted_at = time.time()
                    action_result = browser.execute(tc.name, tc.args, quick=True) if quick else browser.execute(tc.name, tc.args)
                    if explore and not _on_site(browser.url, site_host):
                        action_result += (f"\nWARNING: this left the site under test ({_host(browser.url)}). "
                                          "Use go_back now.")
                    shot_path, shot_b64 = browser.screenshot(f"step_{n:02d}.jpg")
                    if quick:  # no observation: it would also re-number the ids the rest of this reply is using
                        content = f"{action_result}\n\n[the page is shown after the last action of this reply]"
                    else:
                        last_obs = browser.observe()
                        content = f"{action_result}{OBS_SEP}{last_obs}"
                    content += f"\n\n[actions left: {max_steps - n}]"
                    repeat = repeats.check(obs_before, tc.name, tc.args, label, obs_after=None if quick else last_obs)
                    content += repeat.text
                    arrived = _page_key(browser.url)
                    if arrived != url_before:
                        visits[arrived] = visits.get(arrived, 0) + 1
                        if visits[arrived] >= REPEAT_VISITS:
                            content += (f"\n\nYou have now arrived at {arrived} {visits[arrived]} times. If you are going round "
                                        "in circles, stop: try a different way to do the test step, or finish and say what blocked you.")
                    if max_steps - n <= FINISH_HINT_AT:
                        content += " Stop testing and call `finish` now with what you have verified."
                    elif max_steps - n == CLEANUP_HINT_AT:
                        content += CLEANUP_HINT
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": content})
                    if tc.name == "screenshot" or always_vision:
                        images.append((n, shot_b64, _mime(shot_path)))

                    act_ms = round((time.time() - acted_at) * 1000)
                    logged_args = {**tc.args, "text": "(hidden: card field)"} if hide_text else dict(tc.args)
                    step = Step(n, tc.name, logged_args, action_result, shot_path.name, thought,
                                model_ms=carry_model_ms, act_ms=act_ms, prompt_tokens=turn_tokens,
                                retries=carry_retries, retry_s=round(carry_retry_s, 1), label=label,
                                repeat_warning=repeat.level)
                    thought = ""  # attach the reasoning to the first action of the turn only
                    carry_model_ms, carry_retries, carry_retry_s, turn_tokens = 0, 0, 0.0, 0
                    result.steps.append(step)
                    if on_step:
                        on_step(step)

                if images and not finished:
                    n, b64, mime = images[-1]  # only the latest view matters
                    messages.append({"role": "user", "content": [
                        {"type": "text", "text": f"Screenshot after step {n}:"},
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                    ]})

            if not finished and not result.summary and should_stop and should_stop():
                result.summary = f"Cancelled by the user after {len(result.steps)} step(s)."  # cancelled on the last step
            if not finished and not result.summary and len(result.steps) >= max_steps:
                # Out of actions without a verdict. Without this turn everything the agent noticed so far
                # (its bugs, why a field was left empty) would be lost, and the next run would start blind.
                messages.append({"role": "user", "content": WRAP_UP_MESSAGE})
                try:
                    asked_at = time.time()
                    reply = client.chat(messages, [t for t in tools if t["name"] == "finish"])
                    carry_model_ms += round((time.time() - asked_at) * 1000)
                    result.input_tokens += reply.input_tokens
                    result.output_tokens += reply.output_tokens
                    wrap_up = next((tc for tc in reply.tool_calls if tc.name == "finish" and tc.args is not None), None)
                    if wrap_up:
                        _apply_finish(result, wrap_up.args, explore)
                        result.summary = f"Step limit ({max_steps}) reached; the agent wrapped up. {result.summary}".strip()
                        if not explore and result.verdict == "PASS":  # budget ran out: a test case PASS needs a normal finish
                            result.verdict = "BLOCKED"
                        finished = True
                except LLMError:
                    pass  # the canned summary below says what happened
            result.finish_ms = carry_model_ms  # model time no step claimed: the finish call, bug-report turns at the end
            if not finished and not result.summary:
                result.summary = (f"Step limit ({max_steps}) reached before the agent finished."
                                  if len(result.steps) >= max_steps else
                                  f"Model call limit ({max_calls}) reached; the model kept sending unusable tool calls.")
            if explore and not finished and result.bugs:
                result.verdict = "FAIL"  # ran out of budget, but the bugs it found still count
        except LLMError as e:
            result.error = f"Model API error: {e}"
            result.summary = result.error
        except Exception as e:  # keep the run going for other cases; the report shows what broke
            result.error = f"{type(e).__name__}: {e}"
            result.summary = result.error
        finally:
            result.events = list(browser.events)
            loop_ended = time.time()

    result.closing_ms = round((time.time() - loop_ended) * 1000)  # leaving the `with` closed the browser
    result.duration_s = max(0.0, round(time.time() - started - paused_s, 1))
    return result
