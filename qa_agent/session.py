"""One QA session driven from outside: the model that decides what to click lives in another program.

    Claude Code / Cursor (the brain, with ITS OWN loop)
          │  tool calls through MCP (see mcp_server.py)
          ▼
    QASession   ← this file: the guards and the record-keeping that run_case() does when WE own the loop
          │
          ├─► Browser (on its own thread: Playwright's sync API belongs to the thread that started it)
          └─► Store + LocalMedia: the run, its steps, bugs and screenshots, so the web UI shows it afterwards

When we own the loop (agent.run_case) the harness around the model keeps it on the site, counts its
actions, warns it about going in circles and refuses a PASS that its own report contradicts. A borrowed
loop knows none of that, so each of those rules is repeated here, in code, using the same helpers and
constants as run_case. Nothing here imports the `mcp` package, so it runs on any supported Python.
"""

from __future__ import annotations

import queue
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .agent import (CLEANUP_HINT, CLEANUP_HINT_AT, EXPLORE_PROMPT, EXPLORE_TOOLS, FINISH_HINT_AT, OBS_SEP,
                    REPEAT_VISITS, SYSTEM_PROMPT, TOOLS, CaseResult, RepeatGuard, Step, _apply_finish, _host, _on_site,
                    _page_key)
from .browser import Browser
from .cases import TestCase
from .jobs import agent_message, build_brief, start_url
from .media import LocalMedia
from .report import collect_bugs, write_case_report
from .store import Store, _now

MAX_STEPS_LIMIT = 200   # same ceiling as the web UI's "Max steps"
HIDDEN = "(hidden: card field)"

# The tools the other program sees, built from the loop's own schemas so there is one source of truth:
# a new browser action needs a schema in agent.TOOLS and a branch in Browser._execute, and shows up here.
ACTION_TOOLS = [t for t in TOOLS if t["name"] != "finish"]
ACTION_NAMES = {t["name"] for t in ACTION_TOOLS}
_BUG_SCHEMA = next(t for t in EXPLORE_TOOLS if t["name"] == "report_bug")
_RUN_FINISH = next(t for t in TOOLS if t["name"] == "finish")["parameters"]
_EXPLORE_FINISH = next(t for t in EXPLORE_TOOLS if t["name"] == "finish")["parameters"]

REPORT_BUG_TOOL = {"name": "qa_report_bug", "description": _BUG_SCHEMA["description"], "parameters": _BUG_SCHEMA["parameters"]}
FINISH_TOOL = {
    "name": "qa_finish",
    "description": ("End the session. Call exactly once. In a test-case session give verdict, summary and checks "
                    "(and not_checked, bugs); in an exploration give summary and areas_covered."),
    # One schema for both modes: only `summary` is always required.
    "parameters": {"type": "object", "properties": {**_EXPLORE_FINISH["properties"], **_RUN_FINISH["properties"]},
                   "required": ["summary"]},
}

PREFACE = ("QA session started. The tools `report_bug` and `finish` in the rules below are called `qa_report_bug` and "
           "`qa_finish` here. The server keeps you on the site under test, counts your actions (each result ends "
           "with [actions left: N]; once they are used up only qa_report_bug and qa_finish work) and will not let a "
           "PASS stand if your own checks failed or were skipped.\n\n")


@dataclass
class ActResult:
    text: str
    image_b64: Optional[str] = None   # only for the `screenshot` tool
    mime: str = "image/jpeg"


class SessionError(Exception):
    """A request the session cannot serve (nothing started, already finished, unknown site)."""


class _BrowserThread:
    """Runs a Browser on one thread of its own and executes functions on it, one at a time.

    Playwright's sync API must always be called from the thread that started it, and the MCP server calls us
    from whatever thread its event loop picks. Same idea as RunManager's single worker in jobs.py.
    """

    def __init__(self, factory: Callable[..., Browser], art_dir: Path, headless: bool, login: Optional[Path]):
        self._jobs: "queue.Queue[Optional[tuple[Callable, Future]]]" = queue.Queue()
        self._ready = threading.Event()
        self._error: Optional[BaseException] = None
        self._args = (factory, art_dir, headless, login)
        self._thread = threading.Thread(target=self._main, name="qa-mcp-browser", daemon=True)
        self._thread.start()
        self._ready.wait()
        if self._error:
            raise self._error

    def _main(self) -> None:
        factory, art_dir, headless, login = self._args
        try:
            with factory(art_dir, headless=headless, session=login) as browser:
                self._ready.set()
                while True:
                    job = self._jobs.get()
                    if job is None:
                        return
                    fn, fut = job
                    try:
                        fut.set_result(fn(browser))
                    except BaseException as e:  # handed back to the caller, who decides what it means
                        fut.set_exception(e)
        except BaseException as e:  # the browser could not start
            self._error = e
            self._ready.set()

    def call(self, fn: Callable[[Browser], object]):
        fut: Future = Future()
        self._jobs.put((fn, fut))
        return fut.result()

    def close(self) -> None:
        self._jobs.put(None)
        self._thread.join(15)


class QASession:
    def __init__(self, store: Store, media: LocalMedia, target: dict, goal: str, mode: str = "run",
                 max_steps: int = 40, headed: bool = False, model_label: str = "mcp-client",
                 browser_factory: Callable[..., Browser] = Browser, adopt_run: Optional[dict] = None):
        if mode not in ("run", "explore"):
            raise SessionError("mode must be 'run' (a test case) or 'explore'")
        if not goal.strip():
            raise SessionError("goal is empty: paste the test case, or say what to explore")
        self.store, self.media, self.target = store, media, target
        self.goal, self.mode, self.headed, self.model_label = goal, mode, headed, model_label
        self.max_steps = max(1, min(int(max_steps), MAX_STEPS_LIMIT))
        self._factory = browser_factory
        self._adopt = adopt_run   # a run the web server created for us (Claude Code launched from the UI)
        self._lock = threading.RLock()   # one request at a time: the browser is one tab
        self._thread: Optional[_BrowserThread] = None
        self.run: Optional[dict] = None
        self.conversation: Optional[dict] = None
        self.steps: list[Step] = []
        self.bugs: list[dict] = []
        self._visits: dict[str, int] = {}
        self._repeats = RepeatGuard()   # an identical action on an identical page, again (see agent.RepeatGuard)
        self._last_page = ""            # the page as the other program's model last saw it
        self._started = time.time()
        self.last_used = time.time()
        self.ended = False
        self.site_host = _host(target["base_url"])

    @property
    def explore(self) -> bool:
        return self.mode == "explore"

    # ---------- lifecycle ----------

    def start(self) -> str:
        """Open the browser on the site and return the rules, the brief and the first page."""
        with self._lock:
            url = start_url(self.goal, self.mode, self.target["base_url"])
            self.case = TestCase(path=Path("mcp-session"), title=self.goal.strip().splitlines()[0][:80],
                                 url=url, body=self.goal)
            if self._adopt:   # the run, its chat and the tester's message already exist: record into them
                self.run = self._adopt
                self.conversation = self.store.get_conversation(self.run["conversation_id"])
            else:
                self.conversation = self.store.create_conversation(self.target["id"], f"MCP: {self.case.title}"[:200])
                self.run = self.store.create_run(self.conversation["id"], self.mode, self.goal, self.model_label,
                                                 headed=self.headed, max_steps=self.max_steps)
                self.store.update_run(self.run["id"], status="running")
                self.store.add_message(self.conversation["id"], "user", self.goal, run_id=self.run["id"])
            self.art = self.media.run_dir(self.run["id"])
            login = self.store.login_file(self.target)   # the file is used, never shown
            try:
                self._thread = _BrowserThread(self._factory, self.art, not self.headed, login)
                first = self._thread.call(lambda b: b.execute("navigate", {"url": url}))
                page = self._thread.call(lambda b: b.observe())
                self._last_page = page
            except BaseException as e:
                self._close_run("error", f"Could not start the browser: {e}")
                raise SessionError(f"could not start the browser: {e}") from None
            rules = EXPLORE_PROMPT if self.explore else SYSTEM_PROMPT
            # Earlier runs are not passed (the other program keeps its own history), but what the tester marked
            # intended belongs to the SITE, so these runs get it too.
            brief = build_brief(self.goal, self.target, [], [], intended=self.store.list_intended(self.target["id"]))
            tag = "focus" if self.explore else "test_case"
            return (f"{PREFACE}{rules}\n\n<{tag}>\n{brief}\n</{tag}>\n\n"
                    f"Run #{self.run['id']}. You have {self.max_steps} actions.\n\n{first}{OBS_SEP}{page}")

    def _require_open(self) -> None:
        if self.ended or self._thread is None:
            raise SessionError("this session has ended: call qa_start to begin a new one")
        self.last_used = time.time()

    # ---------- one browser action ----------

    def act(self, name: str, args: dict) -> ActResult:
        with self._lock:
            self._require_open()
            if name not in ACTION_NAMES:
                raise SessionError(f"unknown action '{name}'")
            n = len(self.steps) + 1
            if n > self.max_steps:
                return ActResult(f"ERROR: the action budget ({self.max_steps}) is used up. Call qa_report_bug for anything "
                                 "not yet reported, then qa_finish with what you verified and list the rest in not_checked.")
            if name == "navigate" and not _on_site(str(args.get("url", "")), self.site_host):
                return ActResult(f"ERROR: refused, {args.get('url')} is outside the site under test ({self.site_host}).")

            started = time.time()
            # Decided before acting: ids are rebuilt by the next observation. Card numbers must not reach the record.
            hide = name == "type" and self._thread.call(lambda b: b.is_sensitive(args.get("element_id")))
            before = self._thread.call(lambda b: _page_key(b.url))
            # Read before acting: the next observation renumbers the ids and replaces the page.
            label = self._thread.call(lambda b: b.label_of(args.get("element_id"))) if "element_id" in args else ""
            page_before = self._last_page
            result = self._thread.call(lambda b: b.execute(name, args))
            now_url = self._thread.call(lambda b: b.url)
            if not _on_site(now_url, self.site_host):
                result += f"\nWARNING: this left the site under test ({_host(now_url)}). Use go_back now."
            shot_name = f"step_{n:02d}.jpg"
            try:
                shot_path, shot_b64 = self._thread.call(lambda b: b.screenshot(shot_name))
                shot_ref = self.media.put(self.run["id"], shot_path)
            except Exception:                  # a missing picture is not worth ending the session
                shot_b64, shot_ref, shot_name = None, None, None
            try:
                page = self._thread.call(lambda b: b.observe())
            except Exception as e:
                page = f"(could not read the page: {type(e).__name__}: {e})"
            self._last_page = page
            left = self.max_steps - n
            text = f"{result}{OBS_SEP}{page}\n\n[actions left: {left}]"
            repeat = self._repeats.check(page_before, name, args, label, obs_after=page)
            text += repeat.text
            arrived = _page_key(now_url)
            if arrived != before:
                self._visits[arrived] = self._visits.get(arrived, 0) + 1
                if self._visits[arrived] >= REPEAT_VISITS:
                    text += (f"\n\nYou have now arrived at {arrived} {self._visits[arrived]} times. If you are going round in "
                             "circles, stop: try a different way to do the test step, or finish and say what blocked you.")
            if left <= FINISH_HINT_AT:
                text += " Stop testing and call `qa_finish` now with what you have verified."
            elif left == CLEANUP_HINT_AT:
                text += CLEANUP_HINT

            logged = {**args, "text": HIDDEN} if hide else dict(args)
            step = Step(n, name, logged, result, shot_name, act_ms=round((time.time() - started) * 1000), label=label,
                        repeat_warning=repeat.level)
            self.steps.append(step)
            self.store.add_step(self.run["id"], n, name, logged, result, screenshot=shot_ref, act_ms=step.act_ms,
                                label=label, repeat_warning=repeat.level)
            return ActResult(text, shot_b64 if name == "screenshot" else None)

    # ---------- reporting ----------

    def report_bug(self, args: dict) -> str:
        """Saved right away, so a bug is not lost if the client never gets to finish."""
        with self._lock:
            self._require_open()
            n = len(self.bugs) + 1
            shot_name = f"bug_{n:02d}.png"
            try:
                shot_path, _ = self._thread.call(lambda b: b.screenshot(shot_name))
                shot_ref = self.media.put(self.run["id"], shot_path)
            except Exception:
                shot_name, shot_ref = None, None
            url = self._thread.call(lambda b: b.url)
            bug = {**args, "url": url, "screenshot": shot_name}
            self.bugs.append(bug)
            self.store.add_bug(self.run["id"], {**bug, "screenshot": shot_ref})
            return f"Bug #{n} recorded. Keep going."

    def finish(self, args: dict) -> str:
        with self._lock:
            self._require_open()
            events = self._thread.call(lambda b: list(b.events))
            result = CaseResult(case=self.case, model=self.model_label, steps=self.steps, events=events,
                                bugs=list(self.bugs), duration_s=round(time.time() - self._started, 1))
            _apply_finish(result, args, self.explore)   # also checks a PASS against the client's own checks
            if not self.explore:
                known = {b.get("title") for b in self.bugs}
                extra = [b for b in result.bugs if b.get("title") not in known]
                for b in extra:   # bugs that came with the verdict, not through qa_report_bug
                    self.store.add_bug(self.run["id"], {**b, "screenshot": None})
                result.bugs = self.bugs + extra
            auto = [b for b in collect_bugs([result]) if b["source"] != "agent"]
            for b in auto:
                self.store.add_bug(self.run["id"], {**b, "severity": "unrated"}, source="auto")
            try:
                write_case_report(result, self.art)
            except Exception:
                pass   # the report files are a convenience; the store already has everything
            reply = agent_message(result, self.mode, len(result.bugs), len(auto), cancelled=False)
            self._close_run("done", reply, verdict=result.verdict, summary=result.summary)
            return (f"Session finished: {result.verdict}. Run #{self.run['id']} is saved and shows in the web UI.\n"
                    f"{result.summary}")

    def abort(self, reason: str) -> None:
        """The client went away or was idle too long: close the browser and say so on the run."""
        with self._lock:
            if self.ended or self._thread is None:
                return
            self._close_run("cancelled", f"**Stopped:** {reason}")

    def _close_run(self, status: str, message: str, verdict: Optional[str] = None, summary: str = "") -> None:
        self.ended = True
        if self._thread:
            self._thread.close()
        if self.run:
            self.store.update_run(self.run["id"], status=status, verdict=verdict, summary=summary,
                                  error=message if status == "error" else None, run_dir=str(self.art),
                                  finished_at=_now())
            self.store.add_message(self.conversation["id"], "agent", message, run_id=self.run["id"])
