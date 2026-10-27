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
from playwright.sync_api import Page, sync_playwright

MAX_ELEMENTS = 150
MAX_TEXT_CHARS = 4000

# Runs inside the page. Finds visible interactive elements, tags them with
# data-qa-id, and returns a compact description of each.
INDEX_JS = r"""
() => {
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
  // the one control inside them.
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

  const out = [];
  let n = 0;
  for (const el of ordered) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden' || st.display === 'none') continue;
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
    let value;
    if (isField) value = el.getAttribute('type') === 'password' && el.value ? '••••' : el.value;
    out.push({
      id, tag, text: clean(text), ctx,
      type: el.getAttribute('type'),
      value: value === undefined ? undefined : String(value).slice(0, 80),
      checked: el.checked === true,
      disabled: el.disabled === true || el.getAttribute('aria-disabled') === 'true',
      href: el.getAttribute('href'),
      clickable: !el.matches(SEL),
      inViewport: r.top < innerHeight && r.bottom > 0,
    });
    if (n >= %d) break;
  }
  return out;
}
""" % MAX_ELEMENTS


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


def _short_error(exc: Exception) -> str:
    return str(exc).strip().splitlines()[0][:300]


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
        loc = self.page.locator(f'[data-qa-id="{int(element_id)}"]')
        if loc.count() == 0:
            raise ValueError(f"element [{element_id}] is not on the page; use ids from the latest observation")
        return loc

    # ---------- actions ----------

    def execute(self, name: str, args: dict) -> str:
        """Run one action. Never raises: failures come back as text so the agent can adapt."""
        try:
            return self._execute(name, args)
        except PlaywrightError as e:
            msg = _short_error(e)
            if "element_id" in args and ("Timeout" in msg or "strict mode" in msg):
                msg += (f" (element [{args['element_id']}] may no longer exist; ids change after each"
                        " observation, so use the ids from the latest observation)")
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
            self._loc(a["element_id"]).click(timeout=5000)
            self._settle()
            return f"Clicked [{a['element_id']}]"
        if name == "type":
            loc = self._loc(a["element_id"])
            loc.fill(a["text"], timeout=5000)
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
            self._loc(a["element_id"]).hover(timeout=5000)
            p.wait_for_timeout(300)
            return f"Hovered [{a['element_id']}]"
        if name == "press_key":
            p.keyboard.press(a["key"])
            self._settle()
            return f"Pressed {a['key']}"
        if name == "scroll":
            dy = 600 if a.get("direction", "down") == "down" else -600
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

    def observe(self) -> str:
        """Text snapshot of the current page plus any new console/network/dialog events."""
        for attempt in range(4):
            try:
                elements = self.page.evaluate(INDEX_JS)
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
        if len(text) > MAX_TEXT_CHARS:
            text = text[:MAX_TEXT_CHARS] + "\n…(truncated, scroll or act to see more)"

        label_counts = Counter((e["tag"], e["text"]) for e in elements)
        new_events = self.events[self._cursor:]
        self._cursor = len(self.events)

        parts = [
            f"URL: {self.page.url}",
            f"Title: {title}",
            "",
            "--- Interactive elements ---",
            "\n".join(_fmt_element(e, label_counts[(e["tag"], e["text"])] > 1) for e in elements) or "(none)",
            "",
            "--- Visible text ---",
            text or "(empty)",
        ]
        if new_events:
            parts += ["", "--- New console / network / dialog events ---"]
            parts += [f"[{e['kind']}] {e['text']}" for e in new_events]
        return "\n".join(parts)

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
