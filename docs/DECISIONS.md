# Decision log

Newest entries at the top.

---

## [2026-11-16] A stronger repeat guard, and a record of when it fires

**What we built:** The repeat guard (both engines) now has two checks, and either one counts: the same action on an identical-looking page (as before), or the same action on the same control (by its label) that ended on exactly the same page as last time. It warns from the 3rd repeat and, from the 5th, sends a firmer "STOP repeating" message that names the controls it keeps cycling through and tells it to move to the next test step or finish. Each step now records `repeat_warning` (0, 1 or 2; migration 11), and the run card shows a small badge.

**Why:** Run 134 spent about 40 of its 98 steps cycling five menus (Tax breakdown 10 times, More actions 7, Finance 7, Escape 12) and the guard apparently never caught it: other menus were opened in between, so the page before an action was rarely byte-identical. The outcome check catches that, because opening the same menu shows the same popup each time. We also could not tell whether the guard had fired at all, because the warning was never stored.

**Alternatives considered:**
- Refusing the action after many repeats: stops loops for sure, but could block a menu the agent genuinely needs to open again later. The user chose warnings only.
- Counting by control label on the same URL regardless of the result: flags legitimate repeats such as adding many products with one "Add" button.

**Trade-offs / limitations:** Still a nudge; the model may ignore it, and now we can measure that. A control whose popup shows something that changes (a clock, a counter) is not caught. Quick typing steps have no page after them, so only the "before" check applies to them. The firm message lists controls repeated in the last 15 actions, which can include a harmless one.

**Key terms:** *Outcome check*: comparing the page an action ended on with the page the same action ended on last time.

**Files touched:** `qa_agent/agent.py`, `qa_agent/session.py`, `qa_agent/jobs.py`, `qa_agent/store.py` (migration 11), `web/src/api.ts`, `web/src/components/RunCard.tsx`, `web/src/styles.css`, `tests/test_agent.py`, `tests/test_session.py`, `tests/test_store.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`, `CLAUDE.md`

**Interview line:** My first loop check missed a run that cycled through several menus, so I added a second check on the outcome (same action, same result) and started recording every firing, so its effect can be measured instead of assumed.

---

## [2026-11-16] One snapshot size for both engines (80 elements, 1,500 characters)

**What we built:** The smaller page snapshot (at most 80 interactive elements and 1,500 characters of page text) now applies to our own loop (DeepSeek and the other OpenRouter models) as well as to Claude Code. It is one setting, `browser.MAX_ELEMENTS` / `MAX_TEXT_CHARS`; the separate Claude-only constants in `session.py` are gone. The standing rule, now in `CLAUDE.md`: every behaviour change applies to both engines unless it is impossible.

**Why:** The first version (2026-11-14) limited only Claude Code, so a DeepSeek run such as 133 got no benefit and the two engines behaved differently for no good reason. Our loop already trims old snapshots, but each new one was still about 4k tokens, and a full snapshot is sent on every step. One shared number also cannot drift apart again.

**Alternatives considered:**
- Keep two numbers (smaller for Claude Code, larger for our loop): more code, and a difference nobody asked for.
- Add the same limits to `agent.py` separately: two places to change next time.

**Trade-offs / limitations:** A long page is cut sooner for DeepSeek too, so it may need an extra scroll or miss an element on a very dense page (the snapshot says when it is cut). DeepSeek was tuned with the old limits, so its pass/fail results may move; the saving is not measured yet and should be compared on a rerun of a long case (for example the invoice test). Remaining differences, by design of the engines: history trimming and quick-type batching exist only in our loop; our loop has no per-run cost figure (token counts only); Claude Code runs get no earlier-chat summaries.

**Key terms:** *Shared constant*: one value that two code paths both read, so they cannot disagree.

**Files touched:** `qa_agent/browser.py`, `qa_agent/session.py`, `tests/test_agent.py`, `tests/test_session.py`, `tests/test_element_cap.py`, `CLAUDE.md`, `docs/DECISIONS.md`

**Interview line:** A limit I had applied to one engine only belonged in the shared browser layer, so I moved it there and made "both engines" a standing rule instead of fixing it case by case.

---

## [2026-11-16] A repeat guard: tell the agent when it does the same thing on the same page again

**What we built:** A `RepeatGuard` (in `agent.py`, used by both our own loop and the Claude Code session) that remembers, for each action, what the page looked like just before it. From the 3rd identical action on an identical-looking page, the tool result adds: "You have now done this exact action (click button "More actions") 3 times on a page that looked exactly the same each time... try a different way, or finish and say what blocked you." Each step also saves a `label` (`button "More actions"`), shown in the run card.

**Why:** Run 130 (DeepSeek) spent about 50 of its 86 steps reopening the same menus and pressing Escape 10 times. The existing guard (`REPEAT_VISITS`) only noticed arriving at the same page URL, and these repeats happen inside one page, so it never fired. The step log held only an element id, which is renumbered on every page, so the repeats could not even be read back afterwards.

**Alternatives considered:**
- Count repeats by (page path, action, element label), as first planned: it would falsely warn on legitimate repeats, for example clicking the same "Add" button to put 11 products on a quote (run 126). The page differs each time there (the quote changes), the label does not.
- A hard stop after N repeats: a stuck model would end, but a legitimate repetition would be cut off too. A nudge costs little and can be ignored when it is wrong.
- Capping Escape presses separately: not needed; Escape is just another action on the same page state.

**Trade-offs / limitations:** It is a nudge, not a stop; a model can still ignore it (we have not yet measured how often DeepSeek or Claude obey). A loop that never returns to a byte-identical page (a clock or counter on screen, a random banner) is not caught. Several visits to the same state can be legitimate (re-checking a total after each change), in which case the message is a mild false alarm. The guard counts only what the model saw as its page, so a long `quick` batch of typing counts against the page shown before the batch. We have not replayed run 130 against it: its observations were not stored, which is the reason for the label column.

**Key terms:** *Page state key*: a short fingerprint (hash) of the page text the model last saw, minus the one-off events section. *Hash*: a fixed-size fingerprint of some text; same text, same fingerprint.

**Files touched:** `qa_agent/agent.py`, `qa_agent/browser.py`, `qa_agent/session.py`, `qa_agent/jobs.py`, `qa_agent/store.py` (migration 10), `web/src/api.ts`, `web/src/components/RunCard.tsx`, `tests/test_agent.py`, `tests/test_session.py`, `tests/test_store.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`, `CLAUDE.md`

**Interview line:** A URL-based loop check missed a run that wandered inside one page, so I keyed the check on "same action on an identical-looking page", which catches real loops without flagging legitimate repeats like adding eleven products.

---

## [2026-11-16] "It's intended": the agent remembers what you marked, per site

**What we built:** Each agent-reported bug card has an "It's intended, not a bug" checkbox with an optional "why". Ticking it saves an item for the bug's whole site (a new `intended` table, migration 9). From then on every run on that site (our own loop and the Claude Code engine) is told the list in a `<known_intended_behaviour>` block (newest first, at most 30 items), and a bug the agent still reports with the same title on the same page is saved but tagged and filed away instead of listed. Unticking forgets the item. A "Intended on this site" list under the bug log shows and removes items, even after the chat's bug log was cleared.

**Why:** Some reported bugs are really intended behaviour, and the agent had no way to learn that. Its only memory was the earlier bugs of the same chat (and nothing at all on the Claude Code path), so a new chat a year later would report the same thing again. The memory belongs to the site, not the chat, because the site is what stays the same.

**Alternatives considered:**
- Per chat only: simplest, but a new chat starts from zero, which is the problem we were solving.
- Silently dropping matching bugs: a wrong "intended" mark could then hide a real regression forever. We keep the bug, tag it, and hide it only from the main list.
- Fuzzy or AI matching of "same bug": more catches, but a wrong match hides a real bug. The backstop is exact (title ignoring case and punctuation, page ignoring ids and query), and the agent reading the list is the main mechanism.
- A vector database or embeddings for memory: a new dependency for a list of 30 lines. Not needed yet.

**Trade-offs / limitations:** The agent reads the list, so it is a strong hint, not a guarantee. The exact-match backstop catches only repeats with the same title, and models word titles differently, so it will often not fire. A wrong mark still hides future bugs from the main list (they stay behind the "include intended" toggle). Memory is shared by everyone who tests that site. Items are never expired: a behaviour can change when the app changes, so old items should be reviewed. Past the 30-item cap the oldest unused items are not sent. Text from earlier bug reports came partly from web pages, so it is cut to 200 characters per field and stripped of angle brackets before it goes into the prompt, but this lowers the prompt-injection risk, it does not remove it. The UI was type-checked and built but not clicked through in a browser.

**Key terms:** *Per-site (target) memory*: kept against the site, so it outlives any chat. *Backstop*: the cheap exact check on save that tags repeats even if the agent ignored the list. *Prompt injection*: text on a page trying to give the model instructions.

**Files touched:** `qa_agent/store.py`, `qa_agent/jobs.py`, `qa_agent/session.py`, `qa_agent/server.py`, `web/src/api.ts`, `web/src/App.tsx`, `web/src/components/BugPanel.tsx`, `web/src/styles.css`, `tests/test_store.py`, `tests/test_server.py`, `tests/test_session.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`, `README.md`, `CLAUDE.md`

**Interview line:** The agent's only memory was one chat's history, so I added a per-site "intended" list that is fed to every run on the site, with a cautious exact-match backstop that tags repeats instead of deleting them, so a wrong mark can't hide a real regression for good.

---

## [2026-11-14] Smaller page snapshots for Claude Code runs, and the real cost of each run saved

**What we built:** (1) Two limits for the Claude Code engine only: the page snapshot returned after each action now holds at most 80 interactive elements and 1,500 characters of page text (our own loop keeps 150 and 4,000). (2) Each Claude Code run now stores `cost_usd`, `num_turns`, `cache_read` and `cache_created` next to the existing token counts (migration 8).

**Why:** DeepSeek runs were made cheaper by trimming old page snapshots out of the conversation before every model call. With Claude Code we do not own the conversation, so we cannot trim: every snapshot we return stays in its context for the rest of the run and is paid for again on each later turn (cheaply, because of prompt caching, but it still counts toward usage). The only lever on our side is to return less in the first place. The new columns are there because the old `input_tokens` figure adds cache reads to fresh input, which overstates the bill, and there was no way to prove a saving.

**Alternatives considered:**
- Lower the limits for every engine: our own loop already trims history, and DeepSeek works well with the larger snapshot; changing it would risk the results we already tuned.
- Send only what changed since the last snapshot: bigger saving, but more code and more ways to hide something the tester needs. Kept as a later step, to be decided from the measured numbers.
- Lower the model's effort, or use Haiku: may cost accuracy, so it should be an option the user chooses, not a silent default.

**Trade-offs / limitations:** A long page is cut sooner, so the tester may need an extra scroll to reach an element (the snapshot says when it is cut). We have not yet run the same case before and after through the real Claude Code engine, so the size of the saving is not measured yet; the new columns are how we will measure it. Older runs show zeros in the new columns.

**Key terms:** *Prompt cache*: the model provider remembers the start of a conversation, so re-reading it costs less than reading it fresh. *Context*: everything the model re-reads on each turn.

**Files touched:** `qa_agent/browser.py`, `qa_agent/session.py`, `qa_agent/jobs.py`, `qa_agent/store.py`, `tests/test_session.py`, `tests/test_claude_engine.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** When I could not trim the model's history on one engine, I cut the size of each tool result at the source and added per-run cost columns so the saving can be measured, not assumed.

---

## [2026-11-14] The MCP server can list chats and a whole chat's bugs

**What we built:** Three small read-only additions to the MCP server: `qa_list_chats` (chat id, title, site, how many bugs the agent logged), `qa_list_bugs` now takes either `run_id` or `chat_id` (exactly one), and `qa_list_runs` shows each run's `chat_id` and can be limited to one chat with `chat_id`. Bug rows already carried `source` (`agent` or `auto`), so a client can tell the model's own reports from console errors the browser noticed.

**Why:** In the web UI bugs are grouped by chat, but the MCP tools only knew runs. Asked "what are the bugs in my Customer archive chat?", a connected Claude could not see chats at all, could not tell which runs belonged to one, and could not reach runs older than the newest 50. It would have guessed from run summaries.

**Alternatives considered:**
- One big `qa_get_chat` tool returning runs and bugs together: large answers cost the client's tokens even when it only wants the bug list.
- Matching chats by title inside `qa_list_bugs`: titles are not unique, and a wrong match would silently show another chat's bugs. The id from `qa_list_chats` is exact.

**Trade-offs / limitations:** Text only, no screenshots (links never leave the server). A chat with many bugs is a long answer the client has to summarise. The database already had the queries (`Store.list_conversations`, `Store.list_bugs(conversation_id=...)`); only `recent_runs` gained a filter. No migration.

**Key terms:** *Read-only tool*: it only reads the database, so a model that was tricked by a web page cannot change or delete anything through it.

**Files touched:** `qa_agent/mcp_server.py`, `qa_agent/store.py`, `tests/test_mcp_server.py`, `README.md`, `docs/DECISIONS.md`

**Interview line:** The model could only see runs while the UI organises work by chat, so I exposed chats as ids and made the bug tool take exactly one of run or chat, so a question about "this chat" is answered from exact data, not guessed.

---

## [2026-11-13] "Run again" can choose the engine: our model or Claude Code (with a model)

**What we built:** The "Run again" form now has the same "Our model | Claude Code" choice and Claude model dropdown as the chat box. It starts from the engine and Claude model the repeated run used (read from the run's `model` label), warns and disables Start when that engine is not usable here, and sends the choice explicitly to the rerun route. The picker, the "not available" warning and the fallback rule moved into shared code (`engines.ts`, `EnginePicker.tsx`) that the chat box now uses too.

**Why:** After the Claude Code engine arrived, repeating a case on a different engine (our model after a Claude run, Haiku after a Sonnet run) meant retyping it in the chat box. The server already accepted `engine` and `claude_model` on rerun; only the form lacked the control.

**Alternatives considered:**
- Copy the controls into the rerun form: two copies of the fallback rule and warning text would drift apart.
- Default the form to the chat box's remembered engine: a rerun should repeat how the run was made unless the tester changes it, which is also what the server does when the fields are omitted.

**Trade-offs / limitations:** No frontend test framework exists (adding one is a new dependency), so the form is checked by the typecheck and by hand; the server side has tests for switching either way and for a refusal when Claude Code is unavailable. For Claude Code the form says a text with several cases is not split.

**Key terms:** *Engine*: who does the thinking in a run (our model or Claude Code).

**Files touched:** `web/src/engines.ts`, `web/src/components/EnginePicker.tsx`, `web/src/components/ChatView.tsx`, `web/src/components/RunCard.tsx`, `web/src/api.ts`, `tests/test_claude_engine.py`, `docs/DECISIONS.md`

**Interview line:** I extracted the engine choice into one shared component so the chat box and "Run again" cannot disagree about which engines are usable, and the form defaults to how the original run was made.

---

## [2026-11-12] Fix: a Claude Code run opened the browser logged out because the saved login path was relative

**What we built:** `Store.login_file(target)` finds a site's saved login (the "Log in now" file) even when the stored path is relative to a folder other than the current one, by also trying `<data folder>/sessions/<file name>`. The session, the run manager and the MCP site list all use it. New logins are now stored as absolute paths (`serve` makes the sessions folder absolute).

**Why:** Run 116 (a rerun of 115 with Claude Code Haiku) opened a visible browser at the login page and ended BLOCKED with 0 steps ("needs a logged-in reseller session") although the login had been saved. The target stored `data/sessions/target-1.json`, relative to where the web server was started. The MCP server started by Claude Code runs in `data/claude-cwd`, where that path does not exist, so no login was loaded. It is the same kind of bug as run 115's config path, and it was invisible on the demo shop because that site needs no login.

**Alternatives considered:**
- Migrate every stored path to absolute in the database: rewrites user data for a problem the resolver already covers; the resolver also protects databases copied to another machine.
- Start Claude Code in the server's folder so relative paths keep working: it would load project files and `CLAUDE.md`, which the scratch folder exists to prevent.
- Only fix the MCP side: the run manager had the same assumption, so one shared method is simpler and cannot drift.

**Trade-offs / limitations:** The fallback assumes login files live in `<data>/sessions`, which is true for every login the app has saved. A login file moved elsewhere by hand and stored with a relative path would not be found from another folder.

**Key terms:** *Working directory*: the folder a relative path is resolved from; a child process may start with a different one.

**Files touched:** `qa_agent/store.py`, `qa_agent/session.py`, `qa_agent/jobs.py`, `qa_agent/mcp_server.py`, `qa_agent/server.py`, `tests/test_store.py`, `tests/test_session.py`, `docs/DECISIONS.md`

**Interview line:** A relative path saved by one process meant nothing to a child started in another folder, and the demo site hid it because it needs no login; I centralised path resolution in the store and tested it from a different working directory.

---

## [2026-11-12] Fix: a Claude Code run failed with "MCP config file not found" when the server used a relative data folder

**What we built:** `ClaudeRunner` now makes its data folder absolute when it is created. Run 115 (the first Claude Code run from the UI on a real site) failed at once with `.../data/claude-cwd/data/claude-cwd/run-115-mcp.json` not found.

**Why:** The server's default is `--data data` (relative). The runner wrote the MCP config under `data/claude-cwd/` and passed Claude Code that relative path, but started Claude Code with that same folder as its working directory, so the path was resolved a second time from there. My tests and my first end-to-end run all used absolute folders, so none of them could see it.

**Alternatives considered:**
- Resolve only the config path: fixes this one file, but the same trap would return for any other path handed to the child. Making the whole data folder absolute once removes the class of bug.
- Start Claude Code in the server's own working folder: it would then pick up project files and `CLAUDE.md`, which the scratch folder exists to prevent.

**Trade-offs / limitations:** None noticed; the folder is resolved once, when the runner is created, so it does not follow a later `chdir` (nothing in the server does one).

**Key terms:** *Working directory (cwd)*: the folder a relative path is resolved from. A child process can have a different one from its parent.

**Files touched:** `qa_agent/claude_runner.py`, `tests/test_claude_runner.py`, `docs/DECISIONS.md`

**Interview line:** A relative path handed to a child process that runs in a different folder gets resolved twice; I now make paths absolute before crossing a process boundary, and the regression test runs the fake Claude from a different folder than the server.

---

## [2026-11-12] Start Claude Code from the web UI, so a tester can run with their own Claude login instead of a model key

**What we built:** An *engine* choice per message in the chat box: our model (the server's key, as before) or the tester's own Claude Code with a model picker. For Claude Code the server creates the run, starts `claude -p ... --mcp-config <qa-agent> --strict-mcp-config --tools ""` as a child process, and Claude Code starts our MCP server, which records into that same run (`QA_AGENT_RUN_ID`). The run manager copies new steps and bugs to the live feed, so the existing UI streaming works unchanged. New: `qa_agent/claude_runner.py`; changes in `jobs.py`, `session.py`, `mcp_server.py`, `server.py`, and the chat box.

**Why:** The OpenRouter key costs money, and a tester often has a Claude login through their company or plan. A real unattended run (spike, 2026-11-12) showed `claude -p` works headless, that `--tools ""` really leaves only our browser tools (a request to run `echo` was answered with "I have no tool that can"), and what its output looks like.

**Alternatives considered:**
- "Log in with Claude" inside our app and call the API with that login: Anthropic does not allow third-party apps, including Agent SDK apps, to use a Claude.ai plan login. Claude Code itself may, so we start Claude Code instead of borrowing its token.
- Our own loop calling the Anthropic API with a pasted API key: the full harness (Pause, Play with a note) would work, but it needs a new provider adapter (Anthropic's OpenAI-compatible endpoint is documented as not for production), and the tester pays per token. A good later step for a product.
- A new `engine` column on `runs`: not needed. The existing `model` label (`claude-code:sonnet`) says which engine ran it, so there is no migration.
- Split pasted lists of cases for Claude Code too: splitting is a call to our model, which this engine exists to avoid. One case per message for now.

**Trade-offs / limitations:** Local only: it needs Claude Code installed and logged in on that machine. No Pause or Play (Claude Code holds the loop). The model is only as careful as the model; the session still enforces site scope, budget and honest verdicts. Usage counts against the tester's plan; the budget flag is a ceiling, and the real cost on a subscription is its limits. The run is marked done by the session while Claude Code may still be writing its last answer, so the token counts arrive a moment after the status. The headless Claude Code reads untrusted web pages, so the safety flags matter: no built-in tools, only our MCP server, no permission prompts to approve, our model keys removed from its environment, a scratch working folder, a model name checked against a strict pattern and passed as one argument.

**Key terms:** *Headless*: Claude Code run without its interactive screen (`-p`), for another program to drive. *Stream-json*: its output as one JSON event per line. *Process group*: the process plus everything it started; Cancel stops the whole group so no Chrome is left behind.

**Files touched:** `qa_agent/claude_runner.py`, `qa_agent/jobs.py`, `qa_agent/session.py`, `qa_agent/mcp_server.py`, `qa_agent/server.py`, `web/src/api.ts`, `web/src/App.tsx`, `web/src/components/ChatView.tsx`, `web/src/components/RunCard.tsx`, `tests/test_claude_runner.py`, `tests/test_claude_engine.py`, `tests/test_session.py`, `tests/test_mcp_server.py`, `README.md`, `CLAUDE.md`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** Anthropic does not let third-party apps use a user's Claude login, so instead of borrowing it my UI starts the user's own Claude Code as a locked-down child process (no shell, only my tools, a spend cap) and watches the run through the database it writes to.

---

## [2026-11-12] A local MCP server, so Claude or Cursor can drive the browser with their own model

**What we built:** `python -m qa_agent mcp` starts an MCP server over stdio. The connected AI program (Claude Code, Claude Desktop, Cursor) does the thinking and calls our browser tools; `qa_agent/session.py` keeps the guards and records the run, so it shows in the web UI. `qa_agent/mcp_server.py` is a thin protocol layer on top.

**Why:** The brain was always the OpenRouter model, paid by whoever runs the project. Many testers already have a Claude or Cursor subscription. Exposing the hands (`Browser`) and the rules as MCP tools lets them use that model, and makes qa-agent a tool other agents can drive, not only a standalone program.

**Alternatives considered:**
- Expose only `run_test_case` / `explore` as tools (keep our own loop): easy and keeps all our prompt work, but it still calls our own OpenRouter key, so it does not use their model. Using theirs would need MCP *sampling*, which few clients support (VS Code Copilot yes; Claude Desktop and Cursor still tracking it).
- A remote HTTPS server so ChatGPT can connect: ChatGPT only accepts remote servers with OAuth. That means hosting, and a browser logged in to staging reachable from outside, which clashes with the `local_only` guard. Left for later.
- Write the MCP protocol by hand to stay on Python 3.9: more code to keep correct while the spec changes; rejected.
- Move the whole project to Python 3.10+: raises the minimum version for every user; rejected.

**Trade-offs / limitations:** The client owns the loop, so everything `run_case()` does for us (site scope, budget, repeat-page warning, card privacy, PASS checking) had to be repeated in `session.py`; the two now partly duplicate each other (shared helpers and constants keep them close, unifying them is later work). Result quality depends on the client's model. No live stream, Pause or Cancel for these runs. One session at a time. The `mcp` package needs Python 3.10+, so it is an optional extra (`requirements-mcp.txt`, a second venv) and the core stays on 3.9; it is pinned to the 1.x line this code was written for. Page text flows into the client's model, so a hostile page could try prompt injection, as it already could with our own loop.

**Key terms:** *MCP (Model Context Protocol)*: a standard for an AI program to call tools in another program. *Stdio transport*: the client starts the server as a child process and talks over stdin/stdout, so no network port is opened. *Harness*: the code around a model that makes it an agent (loop, tools, context trimming, budget, checks). Here the client brings its harness and we guard the edges.

**Files touched:** `qa_agent/session.py`, `qa_agent/mcp_server.py`, `qa_agent/cli.py`, `qa_agent/store.py` (`recent_runs`), `web/src/components/ChatView.tsx` (the no-key warning now points to Claude/Cursor), `requirements-mcp.txt`, `tests/test_session.py`, `tests/test_mcp_server.py`, `README.md`, `CLAUDE.md`, `.gitignore`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** I turned my agent into an MCP server: the user's own Claude or Cursor supplies the model, and my server keeps the guardrails (site scope, budget, honest verdicts) that matter more when you no longer control the loop.
## [2026-11-04] Edit the text of a run before running it again

**What we built:** The "Run again" panel now shows the run's text in an editable box. Pressing Start runs the edited text as a new run linked to the original (`rerun_of`); the original keeps its own text, and the chat line says "(text edited)". "Undo my changes" restores the stored text. The server takes an optional `text` in `POST /api/runs/{id}/rerun` (same 12-case limit, same splitting, at most 20000 characters; empty or unchanged means the stored text).

**Why:** After a run went wrong because the case lacked a detail (where the payment is made, which card to use), the only way to fix it was to paste the whole case again. Editing in place keeps the link between the runs and avoids copy mistakes.

**Alternatives considered:**
- A separate "Edit and run" button with a full-size editor: more room for long cases but one more control to learn; the existing panel already has mode, browser and steps.
- Overwrite the original run's text: loses what the first run actually tested.

**Trade-offs / limitations:** The box shows the stored text including the `Case N of M:` header and the shared intro that the splitter added; keep the header line so the text is not split again. Long cases are edited in a small box (it can be resized).

**Key terms:** *Re-run link (`rerun_of`)*: the new run points to the run it repeats.

**Files touched:** `qa_agent/server.py`, `web/src/api.ts`, `web/src/components/RunCard.tsx`, `web/src/styles.css`, `tests/test_server.py`, `docs/DECISIONS.md`

**Interview line:** Re-running a test with a small fix no longer means pasting it again: the run's text is editable in place, and the new run stays linked to the one it came from.

---

## [2026-11-04] A note when pressing Play, so the agent knows what you did while it was paused

**What we built:** While a run is paused, a note box appears under the run. Whatever you type is sent with Play (at most 2000 characters), added to the message the agent gets when it resumes ("The tester says: ... Follow this first."), and recorded in the chat ("▶ Resumed run #N with your note: ..."). Play with no note works as before.

**Why:** In run 106 the tester paused, opened the quote's share page and resumed. The agent saw the new page but had no idea why it was there, hit a disabled payment tile and walked back to the reseller portal. A resume message that only says "the page may have changed" leaves the agent to guess.

**Alternatives considered:**
- A tool the agent calls to pause itself and ask for help: also useful, but a bigger change with more prompt rules; deferred.
- Put the instruction in the test case: right for known needs, but the tester often learns what is missing only while watching.

**Trade-offs / limitations:** The note is read once, so it only affects the next model call's context window until older messages are trimmed. The agent can still ignore it. Only a visible (headed) run has a window to do things in, but the note works for any paused run.

**Key terms:** *Resume note*: the message the agent gets when a paused run continues, now with the tester's own words.

**Files touched:** `qa_agent/agent.py`, `qa_agent/jobs.py`, `qa_agent/server.py`, `web/src/api.ts`, `web/src/components/RunCard.tsx`, `web/src/styles.css`, `tests/test_agent.py`, `tests/test_server.py`, `docs/DECISIONS.md`

**Interview line:** When a human takes over a run for a moment, the agent now gets the human's own explanation on resume instead of having to guess what changed.

---

## [2026-11-04] Say why a click is blocked: switched-off elements and open menus

**What we built:** When a click or hover fails because something "covers" the element, the browser layer now checks whether the element itself has `pointer-events: none`. If so, the error says the element is switched off and that the page probably needs something else first ("look for a message such as 'complete ... before ...'"). When the blocker is the page itself (`<html>` or `<body>`), the error says a menu or dialog is open and to choose an item or press Escape. Other blockers (a real overlay) keep the old message.

**Why:** In run 106 the payment tile was greyed out because the page said "Please complete the shipping information before paying". Because the tile ignores clicks, the click lands on the parent behind it, so Playwright named an unrelated `<div class="space-y-4">` as the "cover". The agent tried scrolling and clicking again for 10 steps, then left the page. Across today's runs, 10 of 29 errors named `<html>`, which means an open menu or dialog.

**Alternatives considered:**
- Scroll the element to the middle of the window and retry (for sticky headers): I first planned this, then tested simple sticky and fixed headers and Playwright's own click already handled them, so there was no failure to fix and I did not add it.
- Force the click (`force=True`): would click the wrong thing and report success.

**Trade-offs / limitations:** The diagnosis is a hint to the model, not a fix: it still has to do the missing step. A page that greys out a section in another way (a covering `div`, a `disabled` attribute) keeps its old message. Sticky bars that really hide a target are not handled yet; if they show up in the run data they need a real example to test with.

**Key terms:** *`pointer-events: none`*: a style that makes an element ignore the mouse, so clicks pass through to whatever is behind it.

**Files touched:** `qa_agent/browser.py`, `tests/test_browser_errors.py`, `docs/DECISIONS.md`

**Interview line:** The agent kept being told an unrelated div "covered" a greyed-out button, so the error now says the button is switched off and that something else must be done first.

---

## [2026-11-03] Stop the agent touring admin pages: resume note, repeated-page warning, scope rule

**What we built:** Three small guards against a run going round in circles. (1) After a pause, the agent is now told that a person may have changed the page or the logged-in user, to continue from the page as it is, and not to look into who is logged in. (2) From the 3rd arrival at the same page (ignoring the part after `?`), the tool result says "you have now arrived at this page N times, try a different way or finish". (3) Both prompts say: the account you are in is the account the test means; do not open Users, Roles, Settings or billing to find out who you are, and if the test needs a different account, finish BLOCKED and say which.

**Why:** Run 91 was the case "as a user without contact update rights". The agent can't log in or out, so it went looking for a restricted user in the Users and Roles pages (one click from "Invite" as Owner). The tester paused it and logged in as the restricted user, but the resume message only said "the page may have changed", so it kept touring Users, Roles and Settings for 27 more steps and never opened a customer.

**Alternatives considered:**
- Only write the case differently (a saved login for the restricted user): the right way to test permissions, and we recommend it, but it does not stop other cases from looping.
- A hard stop after N repeated pages: safer for cost, but a legitimate test can return to the same list many times, so a wrong stop would be worse than a nudge.
- Block admin URLs in code: too rigid; some tests are about those pages.

**Trade-offs / limitations:** The warning and the rules are only text for the model: it can ignore them. The warning can appear on a legitimate test that returns to the same list three times; it costs one sentence. "Same page" ignores query strings, so paging through a list counts as one page.

**Key terms:** *Arrival*: an action after which the browser is on a different page than before it. *Resume note*: the message the agent gets when a paused run continues.

**Files touched:** `qa_agent/agent.py`, `tests/test_agent.py`, `docs/DECISIONS.md`

**Interview line:** A run looped through admin pages because it did not know a person had switched its account, so I told it what a pause means, added a repeated-page warning, and set a scope rule for admin pages.

---

## [2026-11-03] A Create dialog counts as creating; leftover state is not a bug; remind about cleanup at 12 actions left

**What we built:** Both prompts now say that a button which creates a record (Create, Add, Save, Submit, Place order) is the "final create button" even inside a small dialog that only asks for a title; leftover state goes in the summary under "Left behind", not in the bug list; and before reporting that a record "appeared by itself", check your own last click. At 12 actions left, one reminder tells the agent to restore anything the test says to put back. Case QA-ARC-04 no longer has the quote picker or the extra archive/restore step 10.

**Why:** In run 81 the agent confirmed "Create New Quote" in a title dialog, creating draft quote #3942, then reported that the app "silently persisted" it. It also spent its last steps re-archiving a customer, ran out of actions, and reported the customer left archived as a major bug.

**Alternatives considered:**
- A code-level ban on clicking buttons named Create: it would also block legitimate steps (case 04 itself presses Create Customer to trigger the restore box).
- Only change the test case: fixes one case; the same mistake would return elsewhere.

**Trade-offs / limitations:** Prompt rules, not locks. The model can still press a Create button. Nothing in the code knows which records a test created, so the cleanup reminder is general.

**Key terms:** *Left behind*: state the test changed and did not put back (an archived customer, a created record).

**Files touched:** `qa_agent/agent.py`, `tests/test_agent.py`, `cases/staging/customer-archive/04-*.md` (untracked), `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** The agent created a record through a small dialog and blamed the app, so the prompt now treats any create button as creating, and its own leftovers are reported as notes, not bugs.

---

## [2026-11-03] Refuse a message with more than 12 test cases instead of running it as one

**What we built:** If a pasted list in test-case mode holds more than 12 test cases, the server now answers with a clear message ("Found 20 test cases, but at most 12 can be sent at once. Paste them in batches of 12 or fewer.") and starts nothing. The message shows in the chat's input area, the chat keeps its name and stays empty, and the same check covers "Run again as a test case". The input hint now says that a list is split into one run per case, up to 12, and more is rejected. The splitter raises `TooManyCases` (`qa_agent/splitter.py`); the two endpoints turn it into HTTP 422.

**Why:** In run 83 the tester pasted 20 cases. The splitter found all 20, then rejected the answer because the cap is 12, and the caller quietly ran the whole text as one case. One run, one step budget and one verdict for 20 cases, with no sign of what happened.

**Alternatives considered:**
- Raise the cap to about 25: it splits correctly, but one message could queue about 15 million tokens (each case costs 600k to 860k input tokens).
- Split the first 12 and ask about the rest: more code, and the tester then has to track what is left.
- Count cases in the browser before sending: the browser can't count cases in free text, only the model can, so the server has to decide.

**Trade-offs / limitations:** The check happens after a model call, so a rejected message still costs one small splitting call. A text whose split the model gets wrong (overlapping lines, stray text) is still run as one case, as before; only a clean answer with more than 12 cases is refused. The limit (12) is written in two places, `MAX_CASES` in the splitter and `MAX_CASES_PER_MESSAGE` in `ChatView.tsx`, and must be changed together.

**Key terms:** *HTTP 422*: "the request was understood but its content is not acceptable"; the browser shows the message in the reply. *Cap*: a fixed upper limit that protects cost.

**Files touched:** `qa_agent/splitter.py`, `qa_agent/jobs.py`, `qa_agent/server.py`, `web/src/components/ChatView.tsx`, `tests/test_splitter.py`, `tests/test_server.py`, `docs/DECISIONS.md`

**Interview line:** A silent fallback turned 20 test cases into one run, so I made the limit explicit: the server refuses over-the-cap input with a clear message and starts nothing.

---

## [2026-11-03] A pasted `url:` line can no longer send a run to a different site than the one chosen

**What we built:** In the web app, a test case's `url:` line is now used as the start page only when it is on the same host as the chosen site. A `url:` line for any other host is ignored and the chosen site's own URL is used. The function is `start_url()` in `qa_agent/jobs.py`.

**Why:** Runs 73 to 77 were meant for the "Customer archive" feature branch, but the pasted cases carried `url: https://shop-a5it.sta5sync.com/reseller` (my mistake in the case files). The old code let that line override the chosen site, so the agent opened the main staging site, where the saved login does not apply, and every run ended BLOCKED with "Not logged in".

**Alternatives considered:**
- Ignore the `url:` line in the web app completely: simplest, but a test could no longer say "start on /reseller/orders" on the chosen site.
- Keep the override and only show a warning: the run would still go to the wrong environment unless the tester notices.
- Compare the whole origin instead of the host: stricter, but a http/https or port difference on the same site would then block a legitimate start page.

**Trade-offs / limitations:** The override is silent: if a case names another site, the agent goes to the chosen site and the run gives no message about it. The command line is unchanged (it still uses the `url:` line of each file). Sub-domains count as different hosts, so feature-branch sites and the main site never mix.

**Key terms:** *Host*: the site's name part of a URL (`shop.example.com`), without the path. *Environment*: one deployed copy of the app (main staging, a feature branch); logins are saved per host.

**Files touched:** `qa_agent/jobs.py`, `tests/test_server.py`, `tests/test_pause_flow.py`, `cases/staging/customer-archive/01..05-*.md` (untracked), `docs/DECISIONS.md`

**Interview line:** A pasted test case silently sent the agent to the wrong environment, so the start page is now accepted only on the site the tester selected.

---

## [2026-11-03] Tell the agent to look in nearby dropdowns before it calls something missing

**What we built:** Both prompts now say: before reporting that something expected is missing (a name, a column, a button, a value), open the dropdowns, filters, tabs, "more" menus and expandable rows next to it, and say in the report which ones were opened. Step 8 of QA-ARC-01 now names the Activities dropdown explicitly.

**Why:** In run 72 the agent reported "Customer archived entries do not show the staff member" after reading only the list under the "Reseller (8)" dropdown on the Activities card. It never opened the dropdown, so "not shown anywhere" was not proven, and a tester reading the bug could not tell that.

**Alternatives considered:**
- Only fix the test case wording: fixes this case, but the same mistake would repeat on any other page and any other tester's cases.
- Put the sentence in the site's Rules box: no code change, but it only helps that one site.
- Make the agent open every dropdown it sees: costs many actions on pages with many controls; the rule applies only when something is about to be reported missing.

**Trade-offs / limitations:** It is an instruction, not a guarantee: the model may still skip it. It can cost a few extra actions when something really is missing. Pages that hide information behind hover or a different screen are still beyond it.

**Key terms:** *Oracle*: the expected result the agent judges against; a wrong or incomplete oracle produces a "bug" that is not one.

**Files touched:** `qa_agent/agent.py`, `tests/test_agent.py`, `cases/staging/customer-archive/01-archive-and-restore-basics.md` (untracked), `docs/DECISIONS.md`

**Interview line:** The agent reported a missing field without opening the dropdown next to it, so I added a general rule to look nearby first and to name what it opened, which makes a "not found" claim checkable.

---

## [2026-11-03] Give the agent one last turn when its actions run out, and stop rerun false alarms

**What we built:** When a test case or exploration uses up all its actions without calling `finish`, the agent now gets one extra model call that can only call `finish`, so its summary, bugs and "not checked" list are saved. In the last 3 actions every tool result also says "call `finish` now". Both prompts got two rules: a record that already existed before this run is not compared with the test data unless the test asks, and the agent's own action budget is never reported as a bug. The QA-ARC test data no longer includes a phone number.

**Why:** In run 70 the agent used all 40 actions, so only the canned "Step limit reached" text was saved. Real findings it had noticed (Edit still shown on an archived customer) were lost, and nothing recorded that the form had rejected the phone number. In run 71 (a rerun) the customer already existed without a phone, and the agent reported "Phone: Not provided" as a bug against the test data. It also reported its own budget as a major bug. The first cause was my test data (`+1 555 010 0101` is not accepted by the form); the other two were gaps in the agent.

**Alternatives considered:**
- A "setup notes" field the next run is told about: handles the rerun case best, but needs a database change and a UI line; the wrap-up already puts the same facts in the summary that the next run in the chat is shown.
- A "Not a bug" button that hides a bug and teaches the agent: useful later, but the biggest change (database, API, UI) for a problem the two cheaper fixes may already remove.
- A `report_bug` tool in test-case mode: saves bugs the moment they are found, but changes how test cases report; the wrap-up turn covers the lost-at-the-limit case.

**Trade-offs / limitations:** The wrap-up costs one more model call, and it can only report what the agent remembers from its conversation; a long run's old page text is already trimmed. The prompt rules are instructions, not guarantees: the model can still report a difference on an old record. A wrap-up never gives PASS for a test case, because the budget ran out.

**Key terms:** *Wrap-up turn*: one last model call, offered only the `finish` tool, after the action budget is spent. *Precondition drift*: a record left by an earlier run differs from the test data, so a rerun sees a "difference" that is not a bug.

**Files touched:** `qa_agent/agent.py`, `tests/test_agent.py`, `cases/staging/customer-archive/01..05-*.md` (untracked), `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** A rerun reported a bug that my own test data caused, and a run that hit its step limit lost its findings, so I added a last "report what you found" turn and told the agent not to judge records it did not create.

---

## [2026-11-03] Choose the listed elements by what is on screen, and say when the list is cut

**What we built:** The agent is still shown at most 150 controls, but when a page has more, the 150 are chosen on-screen first, then below or beside the visible area, in page order within that set. The observation now says when controls were left out ("+13 more elements ... not listed ... Do not guess ids").

**Why:** In runs 26 to 68 the agent clicked "element 151" right after opening the Procurement menu, and it never existed. The listings page has 163 controls with that menu open. The old list kept the first 150 in page order, and the submenu sits at the end of the markup, so Sales Orders had no id although it was on screen; the agent saw the words in the page text and guessed the next number. On the real page 151 would have been a page-number link, so a "helpful" automatic expansion would have clicked the wrong thing and reported success. Now Sales Orders gets id 141 and the click works (checked on the staging site).

**Alternatives considered:**
- Raise the limit (say 250): fixes this page today but adds tokens to every step, and bigger pages hit it again.
- Expand automatically when the agent uses an unknown id: dangerous, see above (a blind guess would click whatever has that number).
- A `find "text"` action for pages where more than 150 controls are on screen: safe and cheap, but a new tool for the agent to learn; only worth adding if misses still show up in run data.

**Trade-offs / limitations:** Controls below the fold (pagination, for example) are not listed until the agent scrolls, as for a human. "On screen" is measured against the window, so an element scrolled out of view inside a scrolling panel can count as visible; this only affects ordering. The note adds about 30 tokens to a step, only when something is cut.

**Key terms:** *Viewport*: the part of the page currently visible in the window.

**Files touched:** `qa_agent/browser.py`, `tests/test_element_cap.py`, `docs/DECISIONS.md`

**Interview line:** The agent kept guessing an id that did not exist, so I traced it to how we cut the element list, changed what gets cut, and told the model when something was left out instead of letting it guess.

---

## [2026-11-03] Measure before speeding up: shorter action timeout and a split of the startup time

**What we built:** Clicks, typing and hovers now give up on a blocked element after 2 s instead of 5 s. Each run now records how its startup splits into starting Chrome and loading the first page (migration 7), and the run card shows it.

**Why:** "Model calls take 10 s" was not what the data said. Over 733 steps the median model call was 1.5 s; the 10 s+ calls (29 of 733) came in bad periods of the provider. A probe of 15 calls per variant also showed that OpenRouter's `provider.sort = latency` and `reasoning.enabled = false` gave no speed-up (the second even switched provider once), so neither was added. The real costs were elsewhere: 16 clicks waited the full 5 s on a disabled or covered element (81 s in total), and every run spends 11-24 s on startup. Measured on the staging site: starting Chrome takes 0.3 s, loading the first page 14-17 s (about 10 s of it waiting for the network to go quiet, with 187 requests including analytics).

**Alternatives considered:**
- Provider sort / turning reasoning off: tested, no gain, so not added.
- A 30 s model timeout with retry: could double the cost of calls that time out and may land on the same slow provider; left out until the provider is recorded per step.
- Skipping the settle wait after typing: the typed text often triggers search results the agent must read, so the full wait stays.

**Trade-offs / limitations:** An element that really needs 3 s to become enabled is now reported as blocked after 2 s; the agent can wait and retry. The saving is small (about 3 % of page-action time). The first-page wait is mostly the site itself loading; whether a warm browser cache or a shared browser across queued cases would cut it is untested (my one cache test was invalid) and needs its own discussion because it touches isolation.

**Key terms:** *Startup split*, *Network idle* (see glossary).

**Files touched:** `qa_agent/browser.py`, `qa_agent/agent.py`, `qa_agent/store.py`, `qa_agent/jobs.py`, `web/src/api.ts`, `web/src/components/RunCard.tsx`, `tests/test_agent.py`, `tests/test_store.py`, `tests/test_browser_errors.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** I measured first: the model was fast and the time was in page waits and startup, so I added timing that shows where each run's time goes instead of tuning the model blindly.

---

## [2026-11-02] Replies sit under their run card, and a new message no longer forces the chat to the bottom

**What we built:** In the chat page, an agent reply is shown directly under the card of the run it belongs to. A new message scrolls the chat down only if you were already at the bottom, or the message is yours.

**Why:** With a pasted list, all case messages are saved at once and each reply is saved when its run ends, so replies landed at the very bottom, far from their cards. Separately, the "Cancelled" reply added a message, and the page always jumped to the bottom on a new message, pulling you away from the steps you were reading.

**Alternatives considered:**
- Reorder messages on the server: the stored order is the real timeline, so the page should decide how to show it.
- Put the reply inside the run card: a bigger change to the card, not needed to fix the placement.

**Trade-offs / limitations:** A reply can now appear mid-chat while you are at the bottom watching a later run, so you won't see it until you scroll up.

**Key terms:** none new.

**Files touched:** `web/src/components/ChatView.tsx`, `docs/DECISIONS.md`

**Interview line:** The data already linked each reply to its run, so I fixed the display order in the UI instead of changing what the server stores.

---

## [2026-11-02] Run again as a test case splits a list that was explored whole

**What we built:** "Run again" as a test case now goes through the same splitter as a normal send. A pasted list that was first run whole in explore mode becomes one queued run per case. A text that already starts with "Case n of N:" is not split again.

**Why:** Run 54 re-ran run 43 (a 10-case list explored whole) as a test case. The re-run skipped the splitter, so all ten cases shared one run and one 80-step budget, and it ended cancelled with no verdict. Choosing Test case means "check each case with its own verdict", so the split belongs there.

**Alternatives considered:**
- Split on every re-run: an already-split case could be cut into nonsense.
- Show the detected cases and ask for confirmation first: safer, but a normal send doesn't ask either, and it needs a new screen.

**Trade-offs / limitations:** Re-running as a test case costs one extra model call for the split. The "already split" check is a text convention (the header the splitter writes); if someone edits the header out, the text is sent to the splitter again, which sees one case and falls back to one run. Splitting does not stop cases from creating real orders on staging.

**Key terms:** *Already split*: text that starts with the "Case n of N:" header the splitter writes.

**Files touched:** `qa_agent/splitter.py`, `qa_agent/jobs.py`, `qa_agent/server.py`, `web/src/api.ts`, `web/src/components/RunCard.tsx`, `tests/test_server.py`, `docs/DECISIONS.md`

**Interview line:** A re-run must follow the same rules as a fresh run, so I fixed the one path that skipped the splitter and marked already-split text so it is never split twice.

---

## [2026-11-02] Run again: repeat an earlier run's text as an exploration or as a test case

**What we built:** Every finished run (done, error or cancelled) has a "↻ Run again" button. It opens a small form under the run with the mode (Explore or Test case, the original pre-marked), a Show browser tick and a Max steps box, both pre-filled from the original run. Start creates a new run of the same text in the same chat, with a message above it ("↻ Run #44 again as a test case") and a "↻ re-run of #44" note on its card.

**Why:** A chat piles up runs, and repeating one (after a fix, or to compare) meant copying its text from the message above, pasting it into the box and choosing the mode again. This is the same job in one click, and it keeps the link between a run and its repeat.

**How it works:** `POST /api/runs/{id}/rerun` in `server.py` copies the run's saved goal text, takes the mode from the request, and defaults the browser and step budget to the original's. It refuses a run that is still queued or running (409). It calls `RunManager.submit` directly, so the text is not sent through the case splitter again: a pasted list was already split when it was first sent. A new nullable column `runs.rerun_of` (migration 6) records which run it repeats. It is not a foreign key, because the old run can disappear with its chat.

**Alternatives considered:**
- A button that only fills the message box and waits for Send: simpler, and the tester could edit the text, but it needs a second action. Possible later as "Edit and run".
- Re-sending the old text through the normal send route: it would run the splitter again, costing a model call for nothing.
- Saving a full snapshot of the original request (site, rules, login): more faithful, but a tester expects the chat's current site after fixing something, and the form says which site that is.

**Trade-offs / limitations:** It repeats the text, not the state of the app: orders and customers made by the first run still exist, so a re-run can behave differently. It starts from scratch; it does not continue a cancelled run where it stopped. An exploration's text re-run as a test case is usually BLOCKED, because it is a focus and not steps and expected results; the form says so. Each re-run is a full run (about 800k input tokens for a long case). Re-running a whole pasted list takes one click per case.

**Key terms:** *Re-run*: a new run made from an old run's text. *Nullable column*: a database column that may be empty, here for runs that repeat nothing.

**Files touched:** `qa_agent/server.py`, `qa_agent/store.py`, `qa_agent/jobs.py`, `web/src/api.ts`, `web/src/components/RunCard.tsx`, `web/src/components/ChatView.tsx`, `web/src/styles.css`, `tests/test_server.py`, `tests/test_store.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** "Testers repeated runs by copy-pasting, so I added a one-click re-run that reuses the stored text, lets them pick explore or test-case mode, links the new run to the old one in the database, and skips the case splitter because the text was already split."

---

## [2026-11-02] Only the running run holds a live connection, and cancelling a queued run is instant

**What we built:** A run card now opens its live event stream only while its run is executing. While any run is queued, the chat page checks back every 3 seconds, which is how a queued card learns that it started or was cancelled. On the server, cancelling a queued run finishes it immediately instead of waiting for its turn in the queue.

**Why:** After splitting a pasted list into 10 runs, the page held 9 open streams at once (one per queued run). Browsers allow only 6 connections per host over plain HTTP, so every other request waited behind them: the Cancel button never reached the server (run 46 kept running), screenshots stayed blank, a finished run showed no verdict or tokens, and expanding it showed no steps. A real browser check showed 9 streams open and 44 other requests stuck.

**How it works:** In `RunCard.tsx` the stream is opened when the run's status is running or paused, not queued, and a small effect copies the status from the chat reload for cards that hold no stream. `ChatView.tsx` polls while any run is queued. In `jobs.py`, `cancel()` and the worker's start of a run take the same lock, so a run is either cancelled in the queue or started, never both; the worker skips a run that is no longer queued. The cancel route now says whether the run is already cancelled (`cancelling: false`) or will stop after its current step.

**Alternatives considered:**
- One stream per chat instead of per run: the cleanest long-term design, but it changes the server's event model and every card; not needed to fix this.
- Cap how many cards may stream: hides the problem for small queues and still breaks at 6.
- HTTP/2, which lifts the 6-connection limit: our server (uvicorn) does not offer it without extra software.
- Only fix the server side: the Cancel request would still never get through.

**Trade-offs / limitations:** A queued card reacts to a start or a cancel from another tab within about 3 seconds, not instantly. Cancelling a running run still waits for its current step to end, and one step can take 20 seconds when the model or the site is slow. With a very long queue the page makes one extra reload every 3 seconds.

**Key terms:** *Connection limit*: a browser opens at most 6 simultaneous connections to one host over HTTP/1.1. *Polling*: asking the server again every few seconds instead of waiting to be told.

**Files touched:** `web/src/components/RunCard.tsx`, `web/src/components/ChatView.tsx`, `qa_agent/jobs.py`, `qa_agent/server.py`, `tests/test_server.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** "A feature that created ten runs froze the UI because each queued run held a streaming connection and the browser caps connections at six, so I made only the running run stream, polled for the rest, and verified it in a real browser, not just in unit tests."

---

## [2026-11-02] A pasted list of test cases becomes one run per case, and PASS means everything was checked

**What we built:** In test-case mode in the web chat, a message that holds several test cases, in any format, is split into one run per case. Each case gets its own chat message, its own step budget and its own verdict, and they run one after another. Separately, the agent's `finish` now has a `not_checked` list, and a PASS that lists unchecked work becomes BLOCKED.

**Why:** In run 42 you pasted ten cases. The whole text was handed to the agent as one test case, so it tested the first, used 79 of its 80 steps on it and reported PASS. Nine cases never ran and nothing said so.

**How it works:** `split_cases()` in `splitter.py` sends the text with line numbers to the model and asks only for where each case starts and ends. The code then cuts the original text at those lines, so the model cannot reword or drop anything. Lines before the first case are shared context and are copied into every case. If the answer is doubtful (ranges overlap or fall outside the text, text is left over between cases, fewer than 2 or more than 12 cases, no answer, provider error), nothing is split and the message runs as one case, as before. `not_checked` is the second net, for texts the splitter could not split: the model says what it skipped, and `_trusted_verdict()` in `agent.py` refuses PASS in that case. It also turns a PASS with a failed check into FAIL.

**Alternatives considered:**
- A hand-written splitter with patterns: free and fast, but it only knows the formats we thought of, and your cases come in any format.
- Let the model rewrite each case as text: it could paraphrase or drop a line. Line numbers can be checked.
- One run with a verdict per case: one case already needs about 80 steps, and a dead end in case 2 would cost the other eight.
- Reject a message with several cases: pushes the splitting onto you.

**Trade-offs / limitations:** The split costs one short model call, about 3.6 seconds on your 10-case paste (short texts skip it). A model can still draw a boundary in the wrong place inside a valid range; the case title on each run makes that visible. Ten cases mean ten full runs (run 42 used about 820k input tokens), so there is a cap of 12 per message. `not_checked` relies on the model being honest. Cases that need an inbox or an activity log cannot be proven in a browser, and end BLOCKED with the reason.

**Key terms:** *Structured output*: making a model answer in a fixed shape, here by giving it a tool whose arguments are the answer. *Intro (preamble)*: text before the first case that applies to all of them.

**Files touched:** `qa_agent/splitter.py`, `qa_agent/jobs.py`, `qa_agent/server.py`, `qa_agent/agent.py`, `tests/test_splitter.py`, `tests/test_server.py`, `tests/test_agent.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** "A pasted list of ten cases ran as one test and came back PASS after the first, so I had a model locate the cases by line number and cut the original text itself, so it can't rewrite a test, and I made PASS impossible when the agent admits it skipped something."

---

## [2026-11-01] In a batch of actions, only the last one waits for the page and reads it

**What we built:** When the model sends several actions in one reply, typically typing into the fields of a form, the plain `type` actions before the last one wait only 0.25 seconds and send no page snapshot. Only the last action of the reply waits for the page to settle and reports the page. The prompts now tell the model it may batch field-filling this way, and never across a click or navigation.

**Why:** Run 39 spent 66 of its 149 seconds on page work, and 25 steps sat at the same ~1.4 second floor, the fixed minimum of the settle wait. The model had already batched 8 typing actions, but each still paid the full wait and put a full page snapshot (about 4,000 tokens) into the conversation, although the model reads the page once, after the batch. A demo form with 3 fields went from 4.1 s to 2.0 s of page time, and from two kept snapshots to one.

**How it works:** `Browser.execute(..., quick=True)` makes the settle wait 250 ms. `run_case` marks an action quick only if it is a `type` without Enter and not the last browser action of its reply. Skipping the snapshot also means ids are not renumbered mid-batch, so every id in the reply still matches the one observation the model chose them from, which makes batching safer than before.

**Alternatives considered:**
- Shorten the wait after *every* `type`: tempting, but typing can trigger inline validation after about 300 to 500 ms. A shorter wait could miss the message and make the agent report a false bug. This variant only skips a wait nobody would read anyway.
- Quick mode for clicks and selections too: a click can navigate and a country selection can load a state list the next action depends on, so those keep the full wait.
- One shared wait for the whole batch: more complicated, and the last action's wait already covers it.

**Trade-offs / limitations:** If an early action in a batch errors, the later ones still run (as before). In run 40 only 5 actions were batched and the saving (about 5 seconds) was invisible next to a 25-second swing in model speed, so one pair of runs cannot show this effect. A form that depends on typing revealing a new field needs a reply per step, and the prompt says so.

**Key terms:** *Settle*: waiting until the page has finished reacting to an action. *Batch*: several actions sent by the model in one reply.

**Files touched:** `qa_agent/browser.py`, `qa_agent/agent.py`, `tests/test_agent.py`, `tests/test_batching.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** "The agent waited for the page after every keystroke-level action even when the model only reads the page once per batch, so I made only the last action of a reply pay for the wait, which halved page time on forms."

---

## [2026-11-01] An explicit "create X" in an exploration is allowed to complete

**What we built:** The explore prompt's safety rules now say that if the focus explicitly tells the agent to do one of the normally forbidden things (for example "create a manual order"), it does exactly that and nothing beyond it. Creating an order does not mean paying for it or sending it.

**Why:** In run 39 the goal said "create manual order", but the prompt listed "place orders" as forbidden and only allowed pressing create when the focus "explicitly allows creating test data". The agent stopped at 39 of 40 steps and called the final Create button "out of scope", so it never reached the payment step.

**Alternatives considered:** Remove the safety list (too risky on a shared staging site); require users to write a magic sentence (easy to forget, which is what happened); leave it and rely on better goal wording (fragile).

**Trade-offs / limitations:** This loosens a safety rule, so it only applies when the focus explicitly asks, and only for that one action. A prompt change cannot be unit-tested for behavior; it has to be judged on real runs. In run 40 the agent again did not press Create, but that run used up its 40-step budget inside the payment dialog, so it does not show whether this change helped. Please watch a run that has enough steps to reach the end.

**Key terms:** none new.

**Files touched:** `qa_agent/agent.py`, `docs/DECISIONS.md`

**Interview line:** "A safety rule was stricter than the user's explicit instruction, so I made explicit, scoped requests override it instead of weakening the rule for everything."

---

## [2026-11-01] Old model reasoning is no longer re-sent on every call

**What we built:** When the history is compacted, replies older than the last two lose their hidden reasoning fields (`reasoning`, `reasoning_content`, `reasoning_details`). They keep what they said and did. The last two replies stay whole so the model keeps its immediate train of thought.

**Why:** The input tokens of your 19 long runs fit `7,162 + 0.80 × (output tokens per step × steps ÷ 2)` per step with R² 0.77, which says output is being re-sent. A probe against the real model confirmed the mechanism: the reply carries reasoning (78 of 91 completion tokens), the provider counts re-sent reasoning as input (518 prompt tokens with it, 481 without), and the model answers fine without it.

**How it works:** `_compact` in `agent.py`, which already trims old page observations and screenshots the same way, now also drops those keys from old assistant messages. No per-provider setting, because the rule is "recent turns whole, older turns trimmed".

**Alternatives considered:**
- Strip reasoning from every reply, including the newest: simpler, but some providers expect the latest reasoning back during a tool-calling loop.
- A per-provider switch: more code, and the same rule is fine everywhere we know of.
- Do nothing: in runs 36 and 37 about 70 to 75 percent of input tokens were re-sent reasoning.

**Trade-offs / limitations:** The saving depends on how much the model thinks per step. In a tiny real A/B (8 steps, about 80 tokens per step) the growth was +79 vs +101 tokens per call, so it barely shows there. The estimate for a run like 39 was about 35 percent fewer input tokens, and much more for runs like 36. That was a prediction from the regression.

**Checked on a real run (run 41, 78 steps, 2026-11-02): the saving did not show up.** At step 39 the prompt was 11,460 / 11,706 / 11,841 tokens in runs 39 / 40 / 41, and it grew about 100 tokens per step in all three, with and without the trim. The model writes 240 to 330 tokens per step, so most of its output was not being re-sent even before the change. The regression fitted because longer runs cost more for other reasons (more steps, more screenshots kept), not because reasoning was re-billed. So treat this change as harmless and tested, but not as a proven token saving, and the 70 to 75 percent figure for runs 36 and 37 as unverified. A model that returns more reasoning might still benefit.

**Key terms:** *Reasoning tokens*: the model's hidden thinking, billed as output when written and as input whenever it is sent back.

**Files touched:** `qa_agent/agent.py`, `tests/test_agent.py`, `docs/DECISIONS.md`

**Interview line:** "I suspected hidden reasoning was being re-billed as input, trimmed it from old turns, then measured a real 78-step run and found it made no visible difference for this model, so I record it as a safe no-regret change, not an optimisation."

---

## [2026-11-01] Runs also time browser start-up, the final answer and wrap-up

**What we built:** Each run now records `startup_ms` (launching the browser and opening the first page), `finish_ms` (the model's last turn, which writes the verdict) and `closing_ms` (closing the browser plus the server saving bugs and the report). The run card header shows `setup` and `wrap-up`.

**Why:** In run 39 the per-step timing explained 116 of 149 seconds. About 33 seconds were outside any step (about 15 s of start-up and about 18 s at the end), and there was no way to see what they consisted of.

**How it works:** `run_case` times the opening, the final turn (the model time no step claimed) and the browser close. `RunManager` adds its own saving time to `closing_ms`. A test checks that start-up + steps + finish + closing add up to the run's duration within 0.15 s. Older runs read as zero and show nothing.

**Alternatives considered:** Infer it from timestamps (that is how we found the gap, but not what is in it); log to a file (invisible to the user).

**Trade-offs / limitations:** `closing_ms` still lumps the browser close and the server's saving together, and `startup_ms` lumps the browser launch with the first page load. Splitting them is easy later if one of them turns out to be big.

**Key terms:** none new.

**Files touched:** `qa_agent/agent.py`, `qa_agent/store.py` (migration 5), `qa_agent/jobs.py`, `web/src/api.ts`, `web/src/components/RunCard.tsx`, `tests/test_agent.py`, `tests/test_store.py`, `tests/test_server.py`, `docs/DECISIONS.md`

**Interview line:** "Instrumentation explained most of a run's time but left a third unaccounted, so I timed start-up, the final answer and shutdown too, and added a test that all the parts sum to the whole."

---

## [2026-11-01] Runs show where their time goes, and a slow model is announced

**What we built:** Every step now records how long the model call took, how long the browser took (action, waiting for the page to settle, screenshot, reading the page), the size of the request in tokens, and any retries. The run card shows this per step (`model 3.2s · page 1.9s · 12.4k tokens`) and as a total in the header. When the provider is slow or rate-limiting, the page says "The model is slow or rate-limited (HTTP 429). Retrying in 8s" instead of looking stuck. The per-request timeout can be set with `QA_AGENT_TIMEOUT_S`.

**Why:** Runs 36 and 37 took 22 and 31 seconds per step, while runs 33 and 35 on the same model took 4 and 7. From the timestamps alone we could tell the *model* steps (screenshot, wait) were the slow ones, but not why. Without a breakdown every speed-up would be a guess.

**How it works:** `run_case` times `client.chat` and the browser work around each action. A turn that produces no browser step (a bug report) is folded into the next step, so the per-step numbers add up to the real time. `LLMClient` now returns `attempts` and `retry_s` on every reply and calls an optional `on_retry` callback before each wait; `RunManager` wires that to the live event stream. Five new columns on `steps` (migration 4) hold the numbers as real columns, so one SQL query can add them up. Older steps read back as zero and the UI shows nothing for them.

**Alternatives considered:**
- Store the timing as one JSON column: more flexible, but you can't sum it with a plain query.
- Log timings to a file: invisible to the person watching the run.
- Lower the 120-second timeout right away: it might cut off a call that is merely slow and make things worse. The default stays until the new numbers say otherwise.

**Trade-offs / limitations:** The model time of the *last* turn (the one that calls `finish`) is not attached to any step. `act_ms` lumps the action, the settle wait, the screenshot and the page read together; splitting them is possible later. The timing says where the time went, not why: a slow provider and a growing prompt both look like a slow `model` figure, which is what the token count helps tell apart.

**How to read it (the next experiment):** Watch `tokens` on the first step and on step 30. If it climbs by roughly the model's output tokens per step (about 1.3k in run 36), then the model's hidden reasoning is being sent back on every call. That would explain the 29k-token average and the slowdown late in a run. It is a hypothesis from arithmetic on four runs, and this feature is how we confirm it before changing anything.

**Key terms:** *Prompt tokens*: the size of the request we send to the model; the model re-reads all of it on every call. *Backoff*: waiting a little longer after each failed attempt. *Rate limit (HTTP 429)*: the provider telling us to slow down.

**Files touched:** `qa_agent/llm.py`, `qa_agent/agent.py`, `qa_agent/store.py`, `qa_agent/jobs.py`, `web/src/api.ts`, `web/src/components/RunCard.tsx`, `web/src/styles.css`, `.env.example`, `tests/test_llm.py`, `tests/test_agent.py`, `tests/test_store.py`, `tests/test_server.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** "Our runs were slow and I couldn't say why, so I instrumented every step to split model time from browser time and prompt size, and the data showed the model calls and a growing prompt were the problem, not the browser."

---

## [2026-10-31] Pause / Play for a live run

**What we built:** A Pause button on a running run and a Play button once it is held. Pause takes effect after the current step (same as Cancel), the run then waits with its browser still open, and Play continues it. A paused run that is forgotten is stopped after 30 minutes. Cancel still works while paused.

**Why:** Stopping a run (as with run #36) throws it away: the browser closes and nothing can continue. Pause keeps everything alive, so a tester can stop the spending, think, or (with Show browser on) fix something by hand, such as closing a popup or logging in, and then let the agent carry on.

**How it works:** The agent loop calls `hold()` before every step. `RunManager._hold_if_paused()` blocks there on the same condition variable the live event feed uses, and wakes on Play, Cancel or the time limit. The UI learns the state from the existing event stream (`status: paused` / `running`), so a page refresh while paused shows the right buttons. After Play the model is sent a *fresh* observation of the page, because the last one it saw may be stale. Time spent paused is not counted in the run's duration. No model calls are made while paused, so it costs nothing.

**Alternatives considered:**
- Store `paused` as a run status in the database: SQLite cannot change a CHECK constraint in place, so it needs a table rebuild, and a pause is meaningless after a server restart anyway. Like Cancel, it lives in memory.
- Pause instantly, mid-model-call: a request already sent to the provider cannot be recalled, so the in-flight step finishes first.
- No time limit: a forgotten pause would hold the only worker and a browser forever.
- Resume a stopped run from a new browser (summarising the old steps): useful and still planned, but it is approximate, because the page state is lost. Pause is exact.

**Trade-offs / limitations:** Pause is not instant. One worker means a paused run blocks every queued run behind it. The site's login can expire while paused. A hidden (headless) run has no window to touch, so Pause only holds it. A server restart ends a paused run, like any other. A paused run still occupies a browser.

**Key terms:** *Condition variable*: a way for one thread to sleep until another thread signals it. *Server-Sent Events (SSE)*: the one-way live feed from server to page. *Checkpoint*: a safe place in the loop (between steps) where the run may stop or hold.

**Files touched:** `qa_agent/agent.py`, `qa_agent/jobs.py`, `qa_agent/server.py`, `web/src/api.ts`, `web/src/components/RunCard.tsx`, `web/src/styles.css`, `tests/test_agent.py`, `tests/test_server.py`, `tests/test_pause_flow.py`, `README.md`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** "Pause is a checkpoint in the agent loop that blocks on a condition variable, so a run can be held with its browser alive and resumed with a fresh view of the page, without touching the database."

---

## [2026-10-31] Action errors now say WHY they failed (disabled, covered, hidden)

**What we built:** When a click or type times out, the error the agent receives now includes the real reason from Playwright's call log, for example "it is disabled ... a required field before it is still empty or invalid" or "something is covering it: `<div class="modal-backdrop">`". The old "the element may no longer exist; ids change" hint now appears only when the element was never found. Both prompts also tell the model to read an error's reason and never repeat the same failing action more than twice.

**Why:** In run #36 the agent clicked a disabled "Add Card Details" button four times. Playwright had said `element is not enabled`, but we kept only its first line (`Timeout 5000ms exceeded`) and added the stale-id hint. The agent believed its ids were stale, re-read the page, and spent roughly 14 of 37 steps (including a phone-number detour) on a problem that was really "fill the card fields first".

**How it works:** Playwright retries an action until it is *actionable* (visible, enabled, stable, not covered) and writes what it saw each time into a call log. `_failure_hint()` reads that log from the end, because the newest line is the state the element was still in when we gave up, and maps known phrases to plain advice. The covering element is quoted (cut to 160 characters) so the agent can see what to close.

**Alternatives considered:**
- Pass Playwright's whole call log to the model: accurate, but long and repetitive, and it costs tokens on every failed step.
- Check "is it disabled?" before clicking and fail instantly: saves the 5-second wait, but wrongly fails buttons that enable a moment after typing (async validation), which Playwright's wait handles correctly.
- Only add a prompt rule: the model cannot follow advice about a reason it was never shown.

**Trade-offs / limitations:** The mapping depends on Playwright's wording, so a future version could rename a phrase. Unknown reasons fall back to a generic "exists but was not ready" message, and the tests pin the wording from Playwright 1.60. We still wait the full 5 seconds before reporting. A button made to *look* disabled with CSS only (no `disabled` attribute) is not flagged as disabled in the observation, and the click would succeed or fail for other reasons.

**Key terms:** *Actionability*: the checks Playwright waits for before it clicks or types (visible, enabled, stable, not covered). *Call log*: the step-by-step notes Playwright attaches to a timeout error.

**Files touched:** `qa_agent/browser.py`, `qa_agent/agent.py`, `tests/test_browser_errors.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** "Our error handler kept only the first line of Playwright's timeout, which hid that a button was disabled and sent the agent chasing stale ids, so I parse the call log and give the model the actual reason."

---

## [2026-10-31] The agent can see and fill fields inside iframes (payment forms)

**What we built:** The page scan now covers every visible iframe, nested ones included, with one shared list of element ids. Frame elements appear under an `--- in iframe host "title" ---` header, with up to 500 characters of that frame's text (so card validation messages are readable). `scroll` aims first (at a chosen element, else mid-screen). Card-like fields are masked, and what the agent types into them is hidden in the saved step.

**Why:** On a payment page the card fields live in a cross-origin iframe. The scan ran only in the main frame, so the model had no ids for them. It could only scroll, and the scroll hit the page behind the popup because Playwright's pointer starts at the top-left corner.

**How it works:** `INDEX_JS` now takes `[startId, budget]` and runs once per frame, so ids stay unique. `Browser._id_frame` remembers which frame owns each id, and `_loc()` searches that frame. Each frame is guaranteed 30 element slots, so a long page can't crowd the iframe out of the 150-element cap. Hidden or tiny frames (under 20px, such as trackers) are skipped. A blank frame gets two extra seconds once, because payment forms often render after the page has settled. A frame that disappears mid-scan is skipped without losing the page.

**Card privacy:** Fields whose name, id, label, placeholder or `autocomplete` look like card data show `value="(16 characters)"` (length only, so the agent can still check its input). `run_case` asks `browser.is_sensitive()` *before* acting (ids are rebuilt by the next observation) and stores `"(hidden: card field)"` instead of the typed text, so the number never reaches the database or `report.json`. The prompt also says payment values come only from the test case, and that a missing one means BLOCKED.

**Alternatives considered:**
- A `switch_frame` tool: extra model calls, and the model must know to use it.
- Clicking screen coordinates from screenshots: needs vision, costs more tokens, less reliable. Possible later as a fallback.
- Provider-specific selectors (for example Stripe's): break on any other provider.
- Playwright's built-in AI snapshot: likely needs a newer Playwright than our pin, and we'd lose our compact format and the "pointer cursor means clickable" rule.

**Trade-offs / limitations:**
- Tested against a *local simulation* (two servers on different ports = different origins), not a live Stripe or PayPal page. Please try a real test-mode checkout.
- The mask errs on the side of hiding, so a field like "Card holder name" is also masked. That is harmless but can surprise.
- A card number the tester writes in the chat or test case is stored as written. Use public test cards only, on a site in the provider's test mode (the agent cannot check this).
- Not built yet: reading a field back and retyping slowly when a formatted card input rejects an instant fill, shadow DOM, and popup or 3-D Secure windows outside the page.
- Observations are longer when frames are present, and the new tests take about 30 seconds (each one settles a real page).

**Key terms:** *iframe*: a web page embedded inside another. *Origin*: scheme + host + port; a different port is a different origin, which is why the page's own scripts cannot reach into a payment iframe. *Frame* (Playwright): the browser's view of the page or one iframe, each with its own document.

**Files touched:** `qa_agent/browser.py`, `qa_agent/agent.py`, `tests/test_frames.py`, `tests/test_agent.py`, `docs/DECISIONS.md`, `docs/GLOSSARY.md`

**Interview line:** "The agent's page scan stopped at iframe borders, so I made it scan each frame with one shared id space and an id-to-frame map, and masked card fields so test numbers never reach the database."

---

## [2026-10-31] Several bugs can be expanded at once in the bug log

**What we built:** Clicking a bug in the bug log now toggles only that bug open or closed. Opening a second bug no longer closes the first. "Expand all" and "Collapse all" buttons sit above the list: expand opens the bugs currently shown (so it follows the severity filter), collapse closes everything.

**Why:** The panel remembered "which bug is open" as a single id, so opening one replaced the other (an *accordion*). Comparing two related bugs, such as two findings on the same page, meant opening and closing them back and forth.

**Alternatives considered:**
- Keep the accordion: simplest, but it's what made comparing bugs awkward.
- Only the per-bug toggle, no bulk buttons: we first left the buttons out as extra UI, then added them on request. With many bugs, opening them one by one is slow.
- Open every bug by default: long bugs with screenshots would make the list huge.

**Trade-offs / limitations:** The list can get long with many bugs open. Open bugs stay open when the severity filter changes (ids are stable), and only the "clear bug log" button collapses everything.

**Key terms:** *Set*: a collection that holds each value at most once. We store the open bug ids in one. *Accordion*: a list where opening one item closes the others.

**Files touched:** `web/src/components/BugPanel.tsx`, `web/src/styles.css`, `docs/DECISIONS.md`

**Interview line:** "I replaced a single `openId` with a `Set` of open ids, and copy the set on each toggle because React only re-renders when it gets a new object."

---

## [2026-10-31] Per-run step budget from the UI ("Max steps")

**What we built:** A "Max steps" number box in the composer, next to "Show browser". Blank uses the server's default (40); a number sets the budget for that one run. Each run now carries its own budget.

**Why:** The step budget was a global, set only by the CLI `--max-steps` flag, so changing it meant restarting the server and it applied to every run. In practice depth is per-task: a quick look wants ~20, a deep pass wants ~80.

**How it works:** The budget follows the exact pattern already used for "Show browser": the UI sends an optional `max_steps`; the run row stores it (new column, migration 3); and the worker reads `run["max_steps"]` instead of the manager's global default. Because runs queue and execute later, the value has to live on the row, not in memory.

**Guardrails:** The number from the browser is a *spend suggestion*, not a command — each step is one paid model call. The API clamps it to **1–200** (`Field(ge=1, le=200)`); a request outside that is rejected (HTTP 422) before any model call happens. The database has a wider sanity CHECK (1–1000) as a floor/ceiling only.

**Alternatives considered:**
- Keep it CLI-only: forces a server restart and can't vary per run.
- Trust the client's number directly: lets the browser start a huge, expensive run — rejected; the server is the gate.
- Preset buttons (Quick/Normal/Deep): nicer, but a plain number box is the smallest thing that does what was asked. Left for V2.

**Trade-offs / limitations:** A bigger budget raises the *ceiling*, it doesn't force more work — the agent still calls `finish` when it judges it's done, so "100" won't make a 20-step job run 100 steps. The number is remembered per browser (localStorage), not per chat.

**Key terms:**
- *Step budget / `max_steps`:* the most observe→act steps a run may take. `max_calls = max_steps + 10` inside the loop scales with it automatically.
- *Migration:* a numbered, append-only schema change; SQLite upgrades an old database file on open (here, adding the `max_steps` column).

**Files touched:** `qa_agent/store.py` (migration 3, `create_run`), `qa_agent/jobs.py` (`submit`, worker), `qa_agent/server.py` (`MessageIn`, route), `web/src/api.ts`, `web/src/components/ChatView.tsx`, `web/src/styles.css`, `tests/test_server.py`

**Interview line:** "Run depth is a per-run number in the UI, but the server clamps it to a safe range before anything runs — the browser suggests the budget, the server decides, because every step is a paid model call."

---

## [2026-10-29] Resizable bug log panel

**What we built:** A drag handle (a *resize handle*, also called a splitter) on the left edge of the bug log. Dragging it changes the panel's width, which is remembered in the browser between sessions.

**Why:** The bug log was a fixed 360px column. Opening a bug with long steps/expected/actual text meant reading in a narrow strip with no way to widen it.

**How it works:** The three-column app grid now sizes the bug log from a CSS variable (`--bugs-w`, default 360px) instead of a hard-coded width. A thin absolutely-positioned strip over the panel's left border listens for pointer drags and updates that variable; the final width is saved to `localStorage`. The width is clamped (min 280px; and at least 520px is always kept for the sidebar + chat) so nothing can be dragged away to nothing. On narrow screens the panel is a slide-in overlay, so the handle is hidden there.

**Alternatives considered:**
- CSS `resize: horizontal`: the browser's native resizer only grips the bottom-right corner and doesn't drive a grid column, so it can't widen a right-hand panel properly.
- A state/layout library (e.g. react-resizable-panels): overkill for one divider, and adds a dependency we don't need.

**Trade-offs / limitations:** The saved width lives only in this browser (not synced across devices). Pointer events cover mouse and touch; very old browsers without pointer events aren't handled.

**Key terms:**
- *Resize handle / splitter:* the draggable strip between two panels that changes their relative size.
- *CSS variable:* a named value (here `--bugs-w`) that CSS reads, so JavaScript can change the layout by setting one number.

**Files touched:** `web/src/components/BugPanel.tsx`, `web/src/styles.css`

**Interview line:** "The bug log is resizable by dragging its edge — the grid column reads a CSS variable that a pointer-drag handler updates and persists, so there's no layout library involved."

---

## [2026-10-29] Dropped the `trivial` severity level

**What we built:** Removed `trivial` from the bug severity scale. The agent can now rate a bug `critical`, `major`, or `minor`. Kept `unrated` — it is not a rating the agent chooses but the default bucket for auto-detected console/network errors and for any bug saved without a severity.

**Why:** A senior QA engineer reviewed the scale and said `trivial` adds no useful signal — in practice those bugs are just `minor`. Three rated levels (critical/major/minor) is the standard practical triage scale (like P1/P2/P3), so dropping `trivial` makes the agent's choice simpler without losing anything.

**Alternatives considered:**
- Keep `trivial`: it was rarely distinguishable from `minor`, so it only added noise to the scale.
- Also remove `unrated`: rejected. `unrated` is a *default*, not a choice — auto-detected errors (a 500 response, a JS console error) have no severity anyone assigned, and the DB needs a fallback value. Removing it would force auto-detected noise to masquerade as a rated finding.

**Trade-offs / limitations:** Old bugs already saved as `trivial` are not rewritten. Nothing breaks — the severity sort uses `rank.get(severity, last)`, so any leftover `trivial` bug simply sorts to the bottom (where it was anyway).

**Key terms:**
- *Severity:* how bad a bug is. Now `critical` > `major` > `minor`, with `unrated` for machine-detected errors.
- *Enum:* a fixed list of allowed values. The agent's tool schema uses one so the model can only return a severity from the list.

**Files touched:** `qa_agent/agent.py` (tool schemas), `qa_agent/report.py` (`SEVERITY_ORDER`), `web/src/api.ts`, `web/src/styles.css`, `tests/test_report.py`

**Interview line:** "We cut the severity scale to critical/major/minor on a senior QA's advice, but kept a separate `unrated` bucket so machine-detected errors are never dressed up as a rating a person made."

---

## [2026-10-18] Visible browser per run, a login bar, and stopping at login pages

**What we built:**
- A **Show browser** switch next to Send. It's on by default and remembered in the browser, and each run saves the choice (`runs.headed`, migration 2).
- A **Log in now** bar that appears while a site has no saved login.
- A firmer prompt rule: on a login page or CAPTCHA, stop and report "Not logged in" instead of testing the form.
- After a blocked run, the reply says how to log in.
- The sidebar's bug count now matches the bug log: it no longer counts auto-detected errors.

**Why:** In the first real use of the UI:
- The server ran headless, so no window appeared.
- The site had no saved login, so every run was BLOCKED at the login page.
- Finding the login button meant opening the site's settings.
- The user then pasted the staging password into the chat. The agent typed it into the login form, so the password was sent to the model provider.

The UI has to make the safe path the obvious one.

**Alternatives considered:**
- Only document `--headed`: easy to miss, and you can't switch per run.
- Let the agent log in with credentials from the chat: it sends the password to the model, and the CAPTCHA blocks it anyway.

**Trade-offs / limitations:**
- A visible window is slower and takes over the screen. Switch it off for long runs.
- The "stop at login" rule is a prompt instruction; the model can still ignore it.
- Nothing yet stops someone pasting a secret into the chat (a warning is proposed).

**Files touched:** `qa_agent/store.py` (migration 2, bug count), `qa_agent/jobs.py`, `qa_agent/server.py`, `qa_agent/cli.py`, `qa_agent/agent.py` (prompts), `web/src/api.ts`, `web/src/components/ChatView.tsx`, `web/src/components/RunCard.tsx`, `web/src/styles.css`, `tests/test_server.py`, `tests/test_store.py`

**Interview line:** "Real use showed people will paste passwords into a chat box, so the UI puts a one-click human login in front of them and the agent is told to stop at login pages rather than fill them."

---

## [2026-10-18] Web UI, step 3: the React interface

**What we built:** A browser interface in `web/` (React + TypeScript, built with Vite). It has three columns:
- chats and sites on the left;
- the conversation in the middle, with each run's steps streaming in live, each with a screenshot thumbnail;
- the chat's bug log on the right, with severity filters, expandable details and CSV export.

`python -m qa_agent serve` serves the built UI, so normal use is one command and one URL: http://localhost:8000.

**Why these choices:**
- **TypeScript in strict mode, and one typed API module (`src/api.ts`).** The server's JSON shapes are written down once as types. If a field is renamed on the server, the build fails instead of the page showing blanks.
- **React's own `useState`, no state library.** There are only three pieces of state: the lists, the open chat, and its bugs. They live in `App.tsx` and flow down as props. Redux or React Query would add concepts without solving a problem we have yet.
- **The browser's built-in `EventSource` for live runs.** It reconnects by itself and resumes from the last event, which pairs with the server's SSE feed. Each run card closes its feed on `done`; otherwise EventSource would reconnect forever.
- **No UI kit, plain CSS with color tokens.** Light and dark mode follow the operating system. Below 1100px the bug log becomes a slide-over panel, and below 720px everything stacks.
- **No HTML from the server is ever rendered.** Agent replies support `**bold**` and line breaks through a tiny formatter. Text quoted from a tested site (which could contain `<script>`) stays text.
- **The open chat is in the URL (`#chat-12`),** so a refresh or a bookmark keeps it.

**Alternatives considered:**
- Next.js: server rendering and routing we don't need. We already have a Python server.
- A UI kit (MUI, shadcn): faster to start, but large and harder to explain line by line.
- A Markdown library for agent replies: more formatting, but a common source of HTML injection. Bold and line breaks are all we produce.

**Trade-offs / limitations:**
- During development there are two processes: Vite on :5173 forwards `/api` to Python on :8000. For normal use, `npm run build` once.
- The sidebar's "Running #N" refreshes when something happens in the open chat, not on a timer.
- No automated UI tests yet. It was checked by driving the real page with Playwright: light and dark mode, a live run streaming to the end, the bug panel, no console errors, and no sideways scrolling at 390px wide.

**Verified with a real model (OpenRouter, DeepSeek) on the demo shop:**
- A test case found the planted quantity bug.
- A follow-up explore message in the same chat said it had "confirmed the previously reported" bug instead of re-reporting it, and found a new minor issue (checkout shows no order total).

**Key terms:** React component, props, state, TypeScript strict mode, Vite, dev-server proxy, production build, EventSource. See `docs/GLOSSARY.md`.

**Files touched:** `web/` (new: `package.json`, `vite.config.ts`, `tsconfig.json`, `index.html`, `src/api.ts`, `src/App.tsx`, `src/main.tsx`, `src/styles.css`, `src/components/{Sidebar,ChatView,RunCard,BugPanel,TargetDialog}.tsx`), `qa_agent/server.py` (clean chat titles), `tests/test_server.py`, `.gitignore`, `README.md`

**Interview line:** "The React front end is typed end to end against the API, keeps state in plain React because there are only three pieces of it, and streams each agent step over Server-Sent Events, rendering text quoted from the tested site as text and never as HTML."

---

## [2026-10-18] Web UI, step 2: API server, background runs, live events, JPEG screenshots

**What we built:** `python -m qa_agent serve` starts a local API, ready for the React UI in step 3.
- You create a target (a site plus its business rules) and open a chat.
- Each message starts an agent run in the background. **Explore** means "find bugs here"; **run** means the message is a written test case.
- Every step and bug is saved to SQLite and streamed live to the page.
- The bug log for a chat can be read as JSON or downloaded as CSV.

**How it fits together:**
- `server.py` (FastAPI routes) translates HTTP calls into calls on `store.py` and `jobs.py`.
- `jobs.py` runs `run_case()` in one worker thread. It uses the `on_step`/`on_bug` hooks the agent already had, so the agent loop only gained one thing: an optional `should_stop` check for the Cancel button.
- A follow-up message gets the target's rules, the earlier run summaries and the bug titles already found, so it continues the work instead of re-reporting.
- `media.py` hides where screenshots live. The database stores `local:12/step_04.jpg`, never a path or URL, so a cloud store (S3, R2, ImageKit) can replace it later without touching the rest of the app.

**Security choices:**
- The server listens on 127.0.0.1 only.
- A middleware refuses requests whose `Host` isn't localhost (DNS rebinding) and refuses POSTs with a foreign `Origin` (cross-site requests). Without it, any website you visit could start runs and spend your API credit.
- The API key never leaves the server. `/api/status` only says whether one is set, and targets never expose their session-file path.
- Screenshot names are allow-listed and resolved inside the run folder, so `../../qa.db` returns 404.
- CSV cells starting with `= + - @` get a leading `'`, so text quoted from a site can't run as an Excel formula.

**Alternatives considered:**
- WebSockets for live updates: two-way, but we only need server → page. SSE is plain HTTP, reconnects by itself and resumes with `Last-Event-ID`.
- Polling every second: simpler, but laggy and wasteful.
- A job queue such as Celery or RQ with Redis: needed for many users or workers, overkill for one local user.
- Running several agents in parallel: they would share one staging login and trip over each other's data. One worker thread, with a queue.
- Images in SQLite, or in ImageKit now: see the discussion. Files + JPEG locally behind an interface, cloud later after checking company policy on staging screenshots.

**Trade-offs / limitations:**
- One run at a time. Cancel takes effect after the current step (up to ~15s on staging).
- Live event logs are kept in memory for the last 50 runs; older runs are read from the database instead.
- The login button opens a browser on the machine running the server, so it only works locally.
- No user accounts: anyone who can reach the port can use it. That's why it only listens locally.
- Scripted (`run`) bugs come from `finish`, so they have no URL or screenshot of their own yet; the step screenshots are still saved.
- JPEG at quality 70: 20 KB vs 23 KB per screenshot on the plain demo page. Busy pages should save much more, but that isn't measured yet.

**Verified:**
- 50 unit tests pass.
- A real smoke run on OpenRouter (DeepSeek) against the demo shop streamed 4 steps, found the planted quantity bug, and used 11,453 input tokens.
- Foreign Host → 403, cross-site POST → 403, path traversal → 404.

**Key terms:** FastAPI, Pydantic, uvicorn, Server-Sent Events, worker thread, queue, DNS rebinding, cross-site request, CSV formula injection, TestClient. See `docs/GLOSSARY.md`.

**Files touched:** `qa_agent/server.py`, `qa_agent/jobs.py`, `qa_agent/media.py` (new); `qa_agent/store.py`, `qa_agent/agent.py` (`should_stop`, `.jpg` step screenshots), `qa_agent/browser.py` (JPEG), `qa_agent/cli.py` (`serve`); `tests/test_server.py` (new), `tests/test_store.py`, `tests/test_agent.py`; `requirements.txt`, `requirements-dev.txt` (new)

**Interview line:** "The UI talks to a local FastAPI server; runs execute on a single worker thread and stream each step over Server-Sent Events while being persisted to SQLite, and the server defends against DNS rebinding and cross-site requests because a localhost API is reachable from any page the user visits."

---

## [2026-10-18] Web UI, step 1: a SQLite store for chats, runs and bugs

**What we built:** `qa_agent/store.py`, the saved history the coming web UI will read. It has six tables: targets (sites to test), conversations, messages, runs, steps and bugs. It's stored in one file, `data/qa.db`.

**Why:** The UI needs a chat history and a bug log per chat. Today each run only leaves loose files in `runs/`, and nothing ties a run to the chat that started it. A database answers questions like "all bugs in this chat, most severe first" with one query. SQLite is built into Python, so it adds no dependency and needs no server.

**How it's designed:**
- The agent writes steps from a background thread while the web server reads. Each operation opens its own short connection, and WAL mode lets readers keep reading during a write.
- Values always go in as `?` parameters. Column names for updates come from fixed allow-lists, so neither can be used for SQL injection.
- The schema is a list of numbered migrations, and `PRAGMA user_version` records which ones have been applied.
- Foreign keys with `ON DELETE CASCADE` mean that deleting a chat removes its runs, steps and bugs.
- CHECK constraints reject impossible values, such as a message role other than user/agent, or an unknown run status.

**Alternatives considered:**
- Postgres: the stack used for the main project, but it needs a server running for a single-user local tool. It stays an option for the hosted version later.
- JSON files per chat: no schema, and "all critical bugs across chats" means reading every file. Concurrent writes from two threads could corrupt a file.
- An ORM (SQLAlchemy): less SQL to write, but a dependency that hides the queries we want to understand.

**Trade-offs / limitations:**
- SQLite allows one writer at a time. That's fine for one user running one test at a time, not for a hosted multi-user service.
- Opening a connection per operation costs about a millisecond each time. That's negligible here, but a hosted version would use a connection pool.
- Screenshots stay as files in `runs/`; the database stores only their names.

**Key terms:** SQLite, migration, parameterized query, SQL injection, foreign key, index, WAL mode. See `docs/GLOSSARY.md`.

**Files touched:** `qa_agent/store.py` (new), `tests/test_store.py` (new), `.gitignore` (added `data/`), `docs/GLOSSARY.md`

**Interview line:** "Run history lives in SQLite with versioned migrations, parameterized queries and allow-listed update columns; WAL mode lets the agent thread write steps while the API serves them live."

---

## [2026-10-18] Seeing clickable rows, waiting for slow pages, and no URL guessing

**What we built:** Three fixes, all from watching the agent fail on the real staging site:
1. The element scanner now also lists rows, cards and tiles that are clickable only through JavaScript. It finds them by their pointer cursor and marks them `(clickable)`.
2. After every action, the browser waits until the page has really finished loading, not just until the first sign of quiet.
3. Both prompts now forbid guessing URLs or record IDs and opening API endpoints, and scripted cases see their remaining step budget too.

**Why:**
- On the Contacts and Quotes lists, every record opens by clicking a table row. Those rows aren't links or buttons, so the agent couldn't see them. It got stuck and then started guessing URLs (`/customers/1`, `/customers/3874`, API URLs). That's both useless and inappropriate on a company system.
- Staging pages load in phases: about 8–10s for the Quotes list, about 6s for a quote. There are pauses of over a second where nothing downloads and nothing changes on the page, while grey placeholder blocks ("skeletons") are shown. Every simple timing rule we tried read the half-loaded page:
  - A fixed 0.4s wait: blank page.
  - "Network idle" with a 3s cap: too short.
  - Network idle with a 10s cap: still caught the gap.
  - DOM-quiet for 0.8s: still caught the gap.

**How the wait works now (`Browser._settle`):**
- Pause 0.5s so requests can start.
- Then repeat {network idle, no DOM changes for 0.8s} until a round finds nothing new **and** no loading indicators are visible (skeletons, spinners, `aria-busy`, progress bars). Capped at 15s.
- We measured 3 out of 3 correct loads on staging, and the demo shop still takes about 1.3s per action.

**Alternatives considered:**
- Hard-coded long sleep (e.g. 10s): slow everywhere, and still wrong on slower pages.
- Site-specific "wait for this selector": reliable, but every site would need custom code. We want a general agent.
- Clicking table cells by coordinates or relying on screenshots: more tokens, and less reliable than one tagged element per row.
- Letting the agent handle slowness itself with the `wait` tool: it doesn't know the page is half-loaded, and every extra step costs money.

**Trade-offs / limitations:**
- The pointer-cursor heuristic can list a few things that aren't really controls, and adds about 20 tokens per row.
- The loading-indicator check relies on common class names (`skeleton`, `spinner`, `animate-pulse`, ...). A site with a spinner that never disappears costs up to 15s per action.
- Slow pages make runs slow: about 7–10s per action on staging, before the model even thinks.
- "Don't guess URLs" is a prompt rule. It isn't enforced except for other domains in explore mode.

**Key terms:** heuristic, skeleton screen, MutationObserver, network idle. See `docs/GLOSSARY.md`.

**Files touched:** `qa_agent/browser.py`, `qa_agent/agent.py`, `cases/staging/01-create-customer.md`, `cases/staging/02-quote-to-delivery.md`

**Interview line:** "I found that single-signal page-load detection fails on real apps that load in phases, so the agent waits for network quiet, DOM stability and the absence of skeleton or spinner indicators together, the way a human decides a page is ready."

---

## [2026-10-18] Exploratory mode, CAPTCHA-safe login, and a bug log

**What we built:**
- `explore`: the agent explores a site with no script and records bugs as it finds them.
- `login`: you log in by hand once and the browser session is saved for later runs.
- Every run now writes `bugs.md` and `bugs.csv`.
- The browser waits properly for JavaScript-heavy pages.

**Why:** The goal is to point the agent at the company staging site and get a list of bugs. Staging has an email/password login with hCaptcha.
- Exploration finds problems nobody wrote a test for.
- A CAPTCHA is designed to stop bots. Solving it automatically would mean bypassing a security control, so a human logs in once and we reuse the cookies (Playwright's "storage state").
- When we first looked at staging, the login form only appeared 1–3s after page load, so the agent would have seen a blank page.

**How explore mode works:**
- It reuses `run_case()`, with a different system prompt and tools, not a second loop. Less code to keep in sync.
- `report_bug` saves each bug immediately, with the current URL and a screenshot, so findings survive if the step budget runs out.
- A domain guard refuses `navigate` to other sites and warns when a click leaves.
- Each tool result says how many actions are left, so the model can plan.
- Verdict: FAIL if bugs were found, PASS if none, BLOCKED if the model couldn't explore (e.g. landed on a login page).

**Alternatives considered:**
- Separate explore loop: duplicate code for the same observe-act cycle.
- Bugs only in the final `finish` call (like test mode): all of them are lost if the budget runs out.
- Storing the password in `.env` and letting the agent log in: blocked by the CAPTCHA anyway, and it sends the password to the model.
- CAPTCHA-solving services: they bypass a security control on purpose. Not acceptable, and fragile.
- Asking developers to disable the CAPTCHA on staging (or use hCaptcha test keys): the cleanest long-term option, but it's not in our control. Recommended later.
- A fixed long wait after every action: simple, but slows every step on every site.

**Trade-offs / limitations:**
- Explore findings include false positives, because the model doesn't know business rules. The log says so, and `--goal` is where rules go.
- The safety rules (no logout, delete, pay, send) are prompt instructions, not enforced. Use a test account.
- Sessions expire, so `login` has to be rerun. Login is detected by "the URL no longer contains `login`", which fits most sites but not all.
- Waiting for network quiet adds up to 3s per action on pages that poll constantly.
- Auto-detected console/network errors include noise (e.g. a 401 from a background call before login).

**Key terms:** exploratory testing, session / storage state, cookie, CAPTCHA, single-page app (SPA), network idle, false positive, CSV. See `docs/GLOSSARY.md`.

**Files touched:** `qa_agent/agent.py`, `qa_agent/browser.py`, `qa_agent/cli.py`, `qa_agent/report.py`, `tests/test_agent.py`, `tests/test_report.py` (new), `.gitignore`, `README.md`

**Interview line:** "The same agent loop runs scripted tests or free exploration; bugs are persisted the moment they're found with a screenshot, the agent is fenced to the target domain, and for CAPTCHA-protected sites a human logs in once and the agent reuses the session, so it never handles credentials."

---

## [2026-10-18] API keys live in a git-ignored .env file

**What we built:** A `.env` file in the project folder for API keys, plus a 30-line loader (`qa_agent/env.py`) that copies its values into environment variables when the CLI starts. A committed `.env.example` shows which variables exist, with no real values.

**Why:** Exporting keys in every new terminal is tedious. Putting them in `~/.zshrc` exposes them to every program you run. A per-project `.env` file is the common convention: keys stay next to the project and out of Git (`.gitignore` already lists `.env`). The rest of the code still only reads `os.environ`, so nothing else had to change.

**Alternatives considered:**
- `python-dotenv` package: handles every edge case, but it's a dependency for a small job, and we keep dependencies at zero.
- Shell `export` or `~/.zshrc`: works with no code, but keys are retyped or leak to every program.
- Hard-coding keys in Python: never. They'd end up on GitHub, where bots scrape keys within minutes.

**Trade-offs / limitations:**
- Only the simple format is supported: `KEY=value`, `#` comments, quotes, `export`. No multi-line values or `${VAR}` expansion.
- `.env` is read from the folder you run the command in, so run from the project root.
- The keys are still plain text on disk. Git-ignored isn't the same as encrypted.
- Real environment variables override the file. That's intended, so CI can inject its own keys.

**Key terms:** `.env` file, `.gitignore`, precedence. See `docs/GLOSSARY.md`.

**Files touched:** `qa_agent/env.py` (new), `.env` (new, git-ignored), `.env.example` (new), `tests/test_env.py` (new), `qa_agent/cli.py`, `qa_agent/llm.py`, `README.md`

**Interview line:** "Secrets live in a git-ignored .env file loaded into the environment at startup; the code only reads environment variables, so the same build runs locally and in CI, where real env vars take precedence."

---

## [2026-10-18] Swappable model provider: Gemini or OpenRouter over plain HTTP

**What we built:** A small module, `qa_agent/llm.py`, that sends the conversation to a model and returns its reply. It works with Gemini's API and with OpenRouter. The agent loop no longer depends on any one vendor.

**Why:** The agent was hard-wired to Anthropic's SDK. We want to use the accounts we already have: a free Gemini API key and $8 of OpenRouter credit. Both accept the same request format, called "chat completions". So one client covers both, and only the URL, key and model name change. We call the endpoint with Python's built-in `urllib` instead of a vendor library. That adds no dependency, and every request is visible in our own code.

**Alternatives considered:**
- `openai` Python package pointed at OpenRouter/Gemini: less code, but a dependency we chose not to add.
- Google's `google-genai` SDK: Gemini only. We'd have to maintain a second message format for OpenRouter.
- LiteLLM (a library that translates between all providers): a large dependency that hides exactly the part worth understanding.
- Using the Cursor or Gemini subscriptions through OAuth: not possible. Subscriptions give no API access for your own code. Copying their login tokens breaks their terms of service.

**Trade-offs / limitations:**
- We wrote our own retry and timeout handling, about 20 lines. An SDK would handle more edge cases, such as streaming and detailed error types.
- Screenshots can't go inside a tool result in this format. They're sent as a separate user message right after it.
- Models differ in how well they call tools. Cheap models can send broken JSON or stop early. The loop sends broken calls back as errors and caps model calls at `max_steps + 10` per case.
- Default model names (`gemini-3.8-flash`, `deepseek/deepseek-v4.1-flash`) will go out of date. They're checked against the provider docs as of 2026-10-18 and can be overridden with `--model`.
- Not yet tested against a real model with a real key; only with a scripted fake model and real Chromium.

**Key terms:** API key, chat completions, tool call, SDK, retry with backoff, environment variable. See `docs/GLOSSARY.md`.

**Files touched:** `qa_agent/llm.py` (new), `qa_agent/agent.py`, `qa_agent/cli.py`, `requirements.txt`, `tests/test_llm.py` (new), `tests/test_agent.py` (new), `README.md`, `CLAUDE.md`

**Interview line:** "My agent talks to the model over plain HTTP using the chat-completions format, so swapping Gemini for any OpenRouter model is a command-line flag, and the agent loop doesn't know or care which vendor is behind it."
