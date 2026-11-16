"""Browser layer: the agent's hands and eyes.

Wraps Playwright so the agent never deals with CSS selectors. Each observation
tags every visible interactive element with a numeric id (data-qa-id) and the
agent acts by id: click(4), type(7, "hello"). Ids are re-assigned on every
observation, so they always match what the agent last saw.

It also records everything a human tester would notice in DevTools:
console errors, uncaught exceptions, failed / 4xx / 5xx requests, and
alert()/confirm() dialogs.
"""

from __future__ import annotations

import base64
import os
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page, sync_playwright

# How much of a page one observation shows. ONE setting for both engines (our own loop and the Claude Code
# session): every observation is re-read on each later turn, so a smaller snapshot is the biggest per-step saving.
# Was 150 and 4000 until 2026-11-16. If a page is cut, the observation says so and the agent can scroll.
MAX_ELEMENTS = 80
MAX_TEXT_CHARS = 1500

# Embedded frames (payment forms, widgets). Each visible frame is scanned like the page itself.
MIN_FRAME_PX = 20        # smaller frames are trackers/ads: skip them
FRAME_RESERVE = 30       # element slots every frame is guaranteed, so a long page can't crowd it out
FRAME_TEXT_CHARS = 500   # enough for a validation message inside the frame, cheap in tokens
QUICK_SETTLE_MS = 250    # the short wait after an action whose result nobody reads yet (see Browser.execute)
# How long a click, fill or hover waits for its element to be visible, enabled and uncovered. The page has
# already settled after the previous action, so an element that is still blocked after this is almost always
# really blocked (a disabled button, an overlay), and waiting longer only delays the agent finding out.
# Across runs 41-66, 16 clicks waited the old 5 s and failed: 81 s of waiting for nothing.
ACTION_TIMEOUT_MS = 2000
SWITCHED_OFF_MARKER = "the element has pointer-events: none"

# Runs inside ONE frame (the page or an iframe). Finds visible interactive elements, tags them
# with data-qa-id, and returns a compact description of each. Takes [startId, budget]: ids keep
# counting across frames so every id on screen is unique, and the budget is this frame's share.
INDEX_JS = r"""
([startId, budget]) => {
  const SEL = [
    'a[href]', 'button', 'input:not([type=hidden])', 'select', 'textarea', 'summary',
    '[role=button]', '[role=link]', '[role=checkbox]', '[role=radio]', '[role=switch]',
    '[role=tab]', '[role=menuitem]', '[role=option]', '[role=combobox]',
    '[contenteditable=true]', '[onclick]'
  ].join(',');
  document.querySelectorAll('[data-qa-id]').forEach(e => e.removeAttribute('data-qa-id'));
  const clean = s => (s || '').trim().replace(/\s+/g, ' ').slice(0, 80);

  // Many apps make table rows and cards clickable with JavaScript only, so they match
  // none of the selectors above. The pointer cursor is the visual hint a human sees, so
  // use it too: take the outermost pointer element (the cursor style is inherited by
  // children), skip anything inside a real control, and skip wrappers that just repeat
  //the one control inside them.
  
  const nodes = new Set(document.querySelectorAll(SEL));
  const pointer = el => el && getComputedStyle(el).cursor === 'pointer';
  for (const el of document.querySelectorAll('tr, [role=row], li, td, div, article, section, span, img')) {
    if (nodes.has(el) || !pointer(el) || pointer(el.parentElement) || el.closest(SEL)) continue;
    const inner = el.querySelector(SEL);
    if (inner && clean(inner.innerText) === clean(el.innerText)) continue;
    nodes.add(el);
  }
  const ordered = [...nodes].sort((a, b) =>
    a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);

  // Card details must never reach the report or database, so fields that look like card
  // fields get their value hidden (only its length is shown, so the agent can still check
  // that its input landed). Erring on the side of hiding: a false positive costs nothing.
  const CARD = /\bcard|card\b|cvc|cvv|csc|security.?code|\bexp(iry|iration)?\b|\bcc-/i;
  const looksLikeCard = el => CARD.test([
    el.getAttribute('autocomplete'), el.getAttribute('name'), el.id,
    el.getAttribute('aria-label'), el.getAttribute('placeholder')].join(' '));

  // Which elements get listed. The list is capped (`budget`), and page order is a bad way to cut it:
  // menus and dropdowns that open on top of the page often sit at the END of the markup, so on a big
  // page the very menu the agent just opened was the part that got dropped. Elements on screen come
  // first, then those below or beside the visible area; page order is kept within the chosen set.
  const inView = r => r.top < innerHeight && r.bottom > 0 && r.left < innerWidth && r.right > 0;
  const shown = [];
  for (const el of ordered) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden' || st.display === 'none') continue;
    shown.push({ el, r, on: inView(r) });
  }
  let chosen = shown;
  let picked = null;
  if (shown.length > budget) {
    picked = new Set([...shown.filter(c => c.on), ...shown.filter(c => !c.on)].slice(0, budget));
    chosen = shown.filter(c => picked.has(c));
  }
  const omitted = shown.length - chosen.length;
  const omittedOnScreen = picked ? shown.filter(c => c.on && !picked.has(c)).length : 0;

  const out = [];
  let n = startId;
  for (const { el, r } of chosen) {
    const tag = el.tagName.toLowerCase();
    const isField = tag === 'input' || tag === 'textarea' || tag === 'select';
    let text = '';
    if (isField) {
      text = el.getAttribute('aria-label') || '';
      if (!text && el.id) {
        const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (l) text = l.innerText;
      }
      if (!text && el.closest('label')) text = el.closest('label').innerText;
      if (!text) text = el.getAttribute('placeholder') || el.getAttribute('name') || '';
    } else {
      const img = el.querySelector('img');
      text = el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || (img && img.alt) || '';
    }
    // Nearest ancestor with more text than the element itself, so identical
    // buttons ("Add to cart" x3) can be told apart by their row/card.
    let ctx = '';
    const own = clean(el.innerText || '');
    for (let p = el.parentElement, d = 0; p && d < 4; p = p.parentElement, d++) {
      const t = clean((p.innerText || '').replace(el.innerText || '', ' '));
      if (t && t !== own) { ctx = t.slice(0, 60); break; }
    }
    const id = ++n;
    el.setAttribute('data-qa-id', String(id));
    const type = el.getAttribute('type');
    const sensitive = (tag === 'input' || tag === 'textarea') && !['checkbox', 'radio', 'submit', 'button'].includes(type)
      && looksLikeCard(el);
    let value;
    if (isField) {
      if (sensitive) value = el.value ? `(${el.value.length} characters)` : '';
      else value = type === 'password' && el.value ? '••••' : el.value;
    }
    out.push({
      id, tag, text: clean(text), ctx,
      type,
      value: value === undefined ? undefined : String(value).slice(0, 80),
      sensitive,
      checked: el.checked === true,
      disabled: el.disabled === true || el.getAttribute('aria-disabled') === 'true',
      href: el.getAttribute('href'),
      clickable: !el.matches(SEL),
      inViewport: inView(r),
    });
  }
  return { elements: out, omitted, omittedOnScreen };
}
"""


# Resolves once the page has had no DOM changes for quietMs, or after capMs at the latest.
DOM_QUIET_JS = """
([quietMs, capMs]) => new Promise(resolve => {
  let timer = setTimeout(done, quietMs);
  const cap = setTimeout(done, capMs);
  const obs = new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(done, quietMs); });
  obs.observe(document, {subtree: true, childList: true, characterData: true});
  function done() { obs.disconnect(); clearTimeout(timer); clearTimeout(cap); resolve(); }
})
"""

# Counts visible loading indicators: skeleton placeholders, spinners, busy regions.
LOADING_JS = """
() => [...document.querySelectorAll(
  '[aria-busy=true], [role=progressbar], [class*=skeleton i], [class*=spinner i], ' +
  '[class*=animate-spin], [class*=animate-pulse], [class*=loader i]')]
  .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; }).length
"""

def _fmt_element(e: dict, ambiguous: bool = False) -> str:
    s = f"[{e['id']}] {e['tag']}"
    if e.get("type"):
        s += f" type={e['type']}"
    if e.get("text"):
        s += f' "{e["text"]}"'
    if ambiguous and e.get("ctx"):
        s += f' in "{e["ctx"]}"'
    if e.get("value") not in (None, ""):
        s += f' value="{e["value"]}"'
    if e.get("checked"):
        s += " (checked)"
    if e.get("disabled"):
        s += " (disabled)"
    if e.get("clickable"):
        s += " (clickable)"
    if e.get("href") and not e["href"].startswith("javascript"):
        s += f" href={e['href'][:60]}"
    if not e.get("inViewport"):
        s += " (offscreen)"
    return s


def _element_label(e: dict) -> str:
    """A short name for an element, as it appears in the observation: `button "More actions"`."""
    text = " ".join(str(e.get("text") or "").split())
    return f'{e["tag"]} "{text[:60]}"' if text else str(e["tag"])


def _cut_note(omitted: int, on_screen: int) -> str:
    """One line telling the agent that the element list is not the whole page.

    Without it the agent sees a menu item in the page text, finds no id for it and guesses the next
    number (runs 26-68: element 151, over and over, which on a real page would have been a page-number
    link). Empty when nothing was left out.
    """
    if not omitted:
        return ""
    if on_screen:
        return (f"(+{omitted} more elements are not listed, {on_screen} of them on screen: this page has more "
                "controls than the list holds. Do not guess ids for them.)")
    return (f"(+{omitted} more elements below or beside the visible area are not listed. "
            "Scroll to reach them. Do not guess ids for them.)")


def _fmt_elements(elements: list[dict]) -> str:
    # Identical labels in the same frame get their surrounding text added, to tell them apart.
    counts = Counter((e["tag"], e["text"]) for e in elements)
    return "\n".join(_fmt_element(e, counts[(e["tag"], e["text"])] > 1) for e in elements)


def _short_error(exc: Exception) -> str:
    return str(exc).strip().splitlines()[0][:300]


# Playwright's first error line is just "Timeout 5000ms exceeded". The reason is in its call
# log below it, e.g. "- element is not enabled". The newest log line is the state the element
# was still in when we gave up, so the hint is read from the end of the log.
_BLOCKED_REASONS = [
    ("intercepts pointer events", None),  # filled in below: it names the element in the way
    ("element is not enabled", "it is disabled, so it can't be used yet. A disabled button usually means a "
                               "required field before it is still empty or invalid: fix those first, "
                               "and don't repeat this action."),
    ("element is not visible", "it is hidden. Open the menu, tab or section that contains it first."),
    ("element is not editable", "it is read-only, so text can't be typed into it."),
    ("element is not stable", "it keeps moving (an animation). Wait a moment, then try again."),
    ("element is outside of the viewport", "it is outside the visible area. Scroll to it first."),
]


def _blocker_of(exc: Exception) -> str | None:
    """The element Playwright says intercepts the pointer ("<div class=...> intercepts pointer events"), or None."""
    for line in reversed(str(exc).splitlines()):
        if "intercepts pointer events" in line:
            return line.replace("intercepts pointer events", "").strip(" -")
    return None


def _failure_hint(exc: Exception) -> str:
    """Tell the agent WHY an action on an element failed, so it fixes the cause instead of guessing.

    Before this, every timeout said "the element may no longer exist; ids change", which sent the
    agent re-reading ids while the real reason (a disabled button) was in the part we dropped.
    """
    text = str(exc)
    if "strict mode" in text:
        return " (more than one element matched that id; use the ids from the latest observation)"
    if "Timeout" not in text:
        return ""
    if SWITCHED_OFF_MARKER in text:
        return (" Reason: the element is switched off (it ignores clicks), as pages do for a section that needs "
                "something else first. Look on the page for a message such as 'complete ... before ...' or for "
                "a required field, and do that first.")
    for line in reversed(text.splitlines()):
        for marker, reason in _BLOCKED_REASONS:
            if marker in line:
                if reason is None:  # "<div class="modal-backdrop"> intercepts pointer events"
                    blocker = line.replace("intercepts pointer events", "").strip(" -")[:160]
                    if blocker.startswith(("<html", "<body")):
                        return (" Reason: a menu or dialog is open, so the page ignores clicks outside it. "
                                "Choose an item in it, or press Escape, then try again.")
                    return (f" Reason: something is covering it: {blocker}. Close or finish that first "
                            "(a popup, banner or overlay), then try again.")
                return f" Reason: {reason}"
    if "locator resolved to" in text:
        return " The element exists but was not ready for the action in time (disabled, covered or still moving)."
    return (" (the element may no longer exist; ids change after each observation, so use the ids "
            "from the latest observation)")


class Browser:
    def __init__(self, artifacts_dir: Path, headless: bool = True, viewport=(1280, 800),
                 session: Path | None = None):
        self.artifacts_dir = Path(artifacts_dir)
        self.session = session  # saved cookies/storage from `qa_agent login`, so we start logged in
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.headless = headless
        self.viewport = {"width": viewport[0], "height": viewport[1]}
        self.page: Page | None = None
        self.events: list[dict] = []  # every console/network/dialog event, for the report
        self._cursor = 0  # events already shown to the agent
        self._known_pages: list[Page] = []
        # Rebuilt by every observe(): which frame an id lives in (absent = the page itself),
        # and which ids are card-like fields whose typed text must not be stored.
        self._id_frame: dict[int, Frame] = {}
        self._sensitive: set[int] = set()
        self._labels: dict[int, str] = {}   # id -> short name, rebuilt by every observe(): what a step acted on
        self._waited_frames: set[Frame] = set()  # frames we already gave extra time to render
        self._quick = False  # set by execute(quick=True) for the length of one action

    # ---------- lifecycle ----------

    def __enter__(self) -> "Browser":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.headless)
        self.context = self._browser.new_context(
            viewport=self.viewport, storage_state=str(self.session) if self.session else None)
        # New tabs/popups opened by the site become the active page.
        self.context.on("page", self._attach)
        self._attach(self.context.new_page())
        return self

    def __exit__(self, *exc):
        try:
            self._browser.close()
        finally:
            self._pw.stop()

    @property
    def url(self) -> str:
        return self.page.url if self.page else ""

    def _attach(self, page: Page) -> None:
        if page in self._known_pages:
            return
        self._known_pages.append(page)
        page.on("console", lambda m: m.type == "error" and self._event("console", m.text))
        page.on("pageerror", lambda e: self._event("js-exception", str(e)))
        page.on("requestfailed", lambda r: self._event("network", f"{r.method} {r.url} failed: {r.failure}"))
        page.on(
            "response",
            lambda r: r.status >= 400 and self._event("network", f"{r.request.method} {r.url} -> HTTP {r.status}"),
        )
        page.on("dialog", self._on_dialog)
        self.page = page

    def _event(self, kind: str, text: str) -> None:
        self.events.append({"kind": kind, "text": text[:500]})

    def _on_dialog(self, dialog) -> None:
        self._event("dialog", f"{dialog.type}: {dialog.message}")
        try:
            dialog.accept()
        except PlaywrightError:
            pass

    def _settle(self, cap_s: float = 15) -> None:
        """Wait until the page has finished reacting to the last action.

        JavaScript apps load in phases (switch page, load code, fetch data, render), with
        short pauses in between that look like "done" to any single check. So repeat two
        checks, network quiet and then no DOM changes for 0.8s, until a round finds
        nothing new (it then takes about 0.8s) and no loading indicators are visible,
        or the cap is reached. The indicator check matters on apps that pause with
        nothing happening while placeholder "skeletons" are shown.
        """
        # Give the action a moment to start its requests: they often begin slightly
        # after the click, and until then the network still looks idle.
        if self._quick:
            self.page.wait_for_timeout(QUICK_SETTLE_MS)
            return
        self.page.wait_for_timeout(500)
        deadline = time.time() + cap_s
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=5000)
        except PlaywrightError:
            pass
        while (left := deadline - time.time()) > 0:
            round_start = time.time()
            try:
                self.page.wait_for_load_state("networkidle", timeout=left * 1000)
                self.page.evaluate(DOM_QUIET_JS, [800, max(left, 1) * 1000])
            except PlaywrightError:
                pass  # navigated mid-wait or never idle; the loop and cap handle both
            if self._loading_indicators():
                self.page.wait_for_timeout(500)
                continue  # skeletons/spinners on screen: data is still on its way
            if time.time() - round_start < 1.2:
                break  # nothing happened this round: the page has settled

    def _loading_indicators(self) -> int:
        try:
            return self.page.evaluate(LOADING_JS)
        except PlaywrightError:
            return 0

    def _loc(self, element_id):
        gone = ValueError(f"element [{element_id}] is not on the page; use ids from the latest observation")
        # The element may live inside an iframe, where the page's own locator can't reach.
        frame = self._id_frame.get(int(element_id), self.page.main_frame)
        try:
            loc = frame.locator(f'[data-qa-id="{int(element_id)}"]')
            if loc.count() == 0:
                raise gone
        except PlaywrightError:
            raise gone from None  # the frame navigated away or was removed since the last observation
        return loc

    def _act(self, element_id, do) -> None:
        """Run `do(locator)` (a click or a hover). When it fails because something "covers" the element, find out
        whether the element itself is switched off (`pointer-events: none`, which is how many pages grey out a
        section until something else is done): then clicks fall through to the element behind it, and Playwright
        names that unrelated parent as the blocker. Run 106 lost 10 steps on a payment tile like that, on a page
        that said "Please complete the shipping information before paying"."""
        loc = self._loc(element_id)
        try:
            do(loc)
        except PlaywrightError as e:
            blocker = _blocker_of(e)
            if blocker and not blocker.startswith(("<html", "<body")) and self._is_switched_off(loc):
                raise PlaywrightError(f"{e}\n  - {SWITCHED_OFF_MARKER}") from None
            raise

    @staticmethod
    def _is_switched_off(loc) -> bool:
        try:
            return bool(loc.evaluate("el => getComputedStyle(el).pointerEvents === 'none'"))
        except PlaywrightError:
            return False

    def label_of(self, element_id) -> str:
        """What the element is called (as of the latest observation), or "" if unknown. Read it BEFORE acting:
        the next observation renumbers every id."""
        try:
            return self._labels.get(int(element_id), "")
        except (TypeError, ValueError):
            return ""

    def is_sensitive(self, element_id) -> bool:
        """True for card-like fields (as of the latest observation): never store what is typed in them."""
        try:
            return int(element_id) in self._sensitive
        except (TypeError, ValueError):
            return False

    # ---------- frames ----------

    def _visible_child_frames(self, frame: Frame | None = None) -> list[Frame]:
        """Iframes worth scanning, nested ones included, in document order.

        Hidden or tiny frames (trackers, ads, payment-provider helper frames) are skipped:
        they have nothing a person could interact with and would only cost tokens.
        """
        found = []
        for child in (frame or self.page.main_frame).child_frames:
            try:
                box = None if child.is_detached() else child.frame_element().bounding_box()
            except PlaywrightError:
                continue  # removed while we looked
            if box and box["width"] >= MIN_FRAME_PX and box["height"] >= MIN_FRAME_PX:
                found.append(child)
                found += self._visible_child_frames(child)
        return found

    def _frame_label(self, frame: Frame) -> str:
        host = urlparse(frame.url).hostname or frame.url or "about:blank"
        try:
            title = frame.frame_element().get_attribute("title")
        except PlaywrightError:
            title = None
        return f'{host} "{title}"' if title else host

    # ---------- actions ----------

    def execute(self, name: str, args: dict, quick: bool = False) -> str:
        """Run one action. Never raises: failures come back as text so the agent can adapt.

        quick=True waits only a moment afterwards instead of until the page has settled. It is for
        an action followed by more actions in the same model reply: nobody reads the page until the
        last one, and that one still gets the full wait.
        """
        self._quick = quick
        try:
            return self._execute_catching(name, args)
        finally:
            self._quick = False

    def _execute_catching(self, name: str, args: dict) -> str:
        try:
            return self._execute(name, args)
        except PlaywrightError as e:
            msg = _short_error(e)
            if "element_id" in args:
                msg += _failure_hint(e)
            return f"ERROR: {msg}"
        except ValueError as e:
            return f"ERROR: {e}"
        except (KeyError, TypeError) as e:
            return f"ERROR: bad arguments for {name}: {e}"

    def _execute(self, name: str, a: dict) -> str:
        p = self.page
        if name == "navigate":
            resp = p.goto(a["url"], wait_until="domcontentloaded", timeout=30000)
            self._settle()
            status = f" (HTTP {resp.status})" if resp else ""
            return f"Navigated to {p.url}{status}"
        if name == "click":
            self._act(a["element_id"], lambda loc: loc.click(timeout=ACTION_TIMEOUT_MS))
            self._settle()
            return f"Clicked [{a['element_id']}]"
        if name == "type":
            loc = self._loc(a["element_id"])
            loc.fill(a["text"], timeout=ACTION_TIMEOUT_MS)
            if a.get("press_enter"):
                loc.press("Enter")
            self._settle()
            return f"Typed into [{a['element_id']}]" + (" and pressed Enter" if a.get("press_enter") else "")
        if name == "select_option":
            loc = self._loc(a["element_id"])
            try:
                loc.select_option(label=a["option"], timeout=3000)
            except PlaywrightError:
                loc.select_option(value=a["option"], timeout=3000)
            self._settle()
            return f"Selected '{a['option']}' in [{a['element_id']}]"
        if name == "hover":
            self._act(a["element_id"], lambda loc: loc.hover(timeout=ACTION_TIMEOUT_MS))
            p.wait_for_timeout(300)
            return f"Hovered [{a['element_id']}]"
        if name == "press_key":
            p.keyboard.press(a["key"])
            self._settle()
            return f"Pressed {a['key']}"
        if name == "scroll":
            dy = 600 if a.get("direction", "down") == "down" else -600
            # The wheel scrolls whatever is under the pointer, and Playwright's pointer starts in
            # the top-left corner: with a popup open that is the backdrop, so the page behind
            # scrolled instead of the popup. Aim first: at the chosen element, else mid-screen.
            if a.get("element_id") is not None:
                self._loc(a["element_id"]).hover(timeout=ACTION_TIMEOUT_MS)
            else:
                p.mouse.move(self.viewport["width"] / 2, self.viewport["height"] / 2)
            p.mouse.wheel(0, dy)
            p.wait_for_timeout(400)
            return f"Scrolled {a.get('direction', 'down')}"
        if name == "go_back":
            p.go_back(wait_until="domcontentloaded", timeout=15000)
            self._settle()
            return f"Went back to {p.url}"
        if name == "wait":
            seconds = min(float(a.get("seconds", 1)), 10)
            p.wait_for_timeout(seconds * 1000)
            return f"Waited {seconds:g}s"
        if name == "screenshot":
            return "Screenshot attached."
        return f"ERROR: unknown action '{name}'"

    # ---------- observation ----------

    def observe(self, max_elements: int = MAX_ELEMENTS, max_text: int = MAX_TEXT_CHARS) -> str:
        """Text snapshot of the current page plus any new console/network/dialog events.

        The limits default to the usual ones; the MCP session passes smaller ones because Claude Code keeps
        every result in its context for the whole run (see session.py).
        """
        for attempt in range(4):
            try:
                self._id_frame, self._sensitive, self._labels = {}, set(), {}
                children = self._visible_child_frames()
                # The page keeps what the frames don't need, but never less than one frame's share.
                main_budget = max(FRAME_RESERVE, max_elements - FRAME_RESERVE * len(children))
                scan = self.page.evaluate(INDEX_JS, [0, main_budget])
                elements = scan["elements"]
                self._sensitive |= {e["id"] for e in elements if e["sensitive"]}
                self._labels.update({e["id"]: _element_label(e) for e in elements})
                text = self.page.evaluate("() => document.body ? document.body.innerText : ''")
                title = self.page.title()
            except PlaywrightError:
                if attempt == 3:
                    return f"URL: {self.page.url}\n(page is still loading; use `wait` and try again)"
                self._settle()
                continue
            if elements or text.strip() or attempt == 3:
                break
            # A blank page is usually a JavaScript app that hasn't rendered yet, not the real state.
            self.page.wait_for_timeout(1000)

        text = text.strip()
        if len(text) > max_text:
            text = text[:max_text] + "\n…(truncated, scroll or act to see more)"

        frame_blocks = self._observe_frames(children, start_id=len(elements), max_elements=max_elements)
        new_events = self.events[self._cursor:]
        self._cursor = len(self.events)

        parts = [
            f"URL: {self.page.url}",
            f"Title: {title}",
            "",
            "--- Interactive elements ---",
            _fmt_elements(elements) or "(none)",
            *([note] if (note := _cut_note(scan["omitted"], scan["omittedOnScreen"])) else []),
            *frame_blocks,
            "",
            "--- Visible text ---",
            text or "(empty)",
        ]
        if new_events:
            parts += ["", "--- New console / network / dialog events ---"]
            parts += [f"[{e['kind']}] {e['text']}" for e in new_events]
        return "\n".join(parts)

    def _observe_frames(self, frames: list[Frame], start_id: int, max_elements: int = MAX_ELEMENTS) -> list[str]:
        """One text block per visible iframe, its elements numbered on from the page's.

        The ids go in `_id_frame` so `_loc` knows where to act. A frame that fails to scan
        (it navigated or closed mid-scan) is skipped: one bad frame must not lose the page.
        """
        blocks, next_id = [], start_id
        for i, frame in enumerate(frames):
            left = len(frames) - i
            budget = max(FRAME_RESERVE, (max_elements - next_id) // left)
            try:
                elements, cut, text = self._scan_frame(frame, next_id, budget)
            except PlaywrightError:
                continue
            for e in elements:
                self._id_frame[e["id"]] = frame
                if e["sensitive"]:
                    self._sensitive.add(e["id"])
                self._labels[e["id"]] = _element_label(e)
            next_id += len(elements)
            lines = ["", f"--- in iframe {self._frame_label(frame)} ---"]
            lines.append(_fmt_elements(elements) or "(no interactive elements)")
            if note := _cut_note(*cut):
                lines.append(note)
            if text:
                lines.append(f"Frame text: {text}")
            blocks += lines
        return blocks

    def _scan_frame(self, frame: Frame, start_id: int, budget: int) -> tuple[list[dict], tuple[int, int], str]:
        scan = frame.evaluate(INDEX_JS, [start_id, budget])
        elements = scan["elements"]
        text = frame.evaluate("() => document.body ? document.body.innerText : ''").strip()
        if not elements and not text and frame not in self._waited_frames:
            # A blank frame is usually a payment form still rendering (the page settled
            # before the frame did). Give it a couple of seconds, once, then trust what we see.
            self._waited_frames.add(frame)
            for _ in range(2):
                self.page.wait_for_timeout(1000)
                scan = frame.evaluate(INDEX_JS, [start_id, budget])
                elements = scan["elements"]
                text = frame.evaluate("() => document.body ? document.body.innerText : ''").strip()
                if elements or text:
                    break
        text = " ".join(text.split())
        return elements, (scan["omitted"], scan["omittedOnScreen"]), text[:FRAME_TEXT_CHARS] + ("…" if len(text) > FRAME_TEXT_CHARS else "")

    def screenshot(self, filename: str) -> tuple[Path, str]:
        """Save a viewport screenshot and also return it base64-encoded for the model.

        The file type follows the name: .jpg at quality 70 for the many step
        screenshots (several times smaller, text still readable), .png for
        bug evidence where every pixel may matter.
        """
        path = self.artifacts_dir / filename
        if path.suffix.lower() in (".jpg", ".jpeg"):
            data = self.page.screenshot(path=str(path), full_page=False, type="jpeg", quality=70)
        else:
            data = self.page.screenshot(path=str(path), full_page=False)
        return path, base64.b64encode(data).decode()


def record_session(url: str, path: Path, timeout_s: int = 300) -> bool:
    """Open a visible browser at a login page and let a human log in (CAPTCHA included).

    As soon as the browser leaves the login page, the cookies and local storage are
    saved to `path`. Later runs load that file and start already logged in, so the
    agent never sees the password and never has to deal with the CAPTCHA.
    Returns False if the window was closed or the time ran out.
    """
    login_path = urlparse(url).path
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            deadline = time.time() + timeout_s
            while time.time() < deadline:
                page.wait_for_timeout(1000)
                current = urlparse(page.url).path
                if current != login_path and "login" not in current.lower():
                    page.wait_for_timeout(2000)  # let the app finish storing its tokens
                    path.parent.mkdir(parents=True, exist_ok=True)
                    context.storage_state(path=str(path))
                    os.chmod(path, 0o600)  # only your user account can read it: it works like a password
                    return True
            return False
        except PlaywrightError:
            return False  # window closed
        finally:
            browser.close()
