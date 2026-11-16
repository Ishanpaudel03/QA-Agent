# Glossary

| Term | Simple definition | Where it's used here |
|---|---|---|
| **API key** | A secret string that proves who you are to a service, like a password for programs. Whoever has it can spend your credit. | `GEMINI_API_KEY` / `OPENROUTER_API_KEY`, read in `llm.py` |
| **Environment variable** | A named setting your shell passes to every program it starts. Keeps secrets out of the code. | API keys, `QA_AGENT_PROVIDER`, `QA_AGENT_MODEL` |
| **.env file** | A plain text file of `KEY=value` lines holding secrets and settings for one project. Loaded into environment variables at startup. | `.env` in the project root, loaded by `qa_agent/env.py` |
| **.gitignore** | A list of files Git must never track or commit. | Contains `.env`, `.venv/`, `runs/` |
| **Precedence** | Which source wins when the same setting comes from two places. | A shell `export` beats the `.env` file |
| **Chat completions** | The common request format for LLM APIs: you POST a list of messages (and tools), and get back the next message. Started at OpenAI; Gemini and OpenRouter both accept it. | `LLMClient.chat()` in `llm.py` |
| **Tool call** (function calling) | Instead of plain text, the model replies "call `click` with `{element_id: 4}`". Our code runs it and sends the result back. | Every browser action; `TOOLS` in `agent.py` |
| **SDK** | A ready-made library from a vendor that wraps their HTTP API in functions. Convenient, but adds a dependency and hides the details. | We chose not to use one; see DECISIONS.md |
| **OAuth** | A "Sign in with Google" style login that lets an app act as you, limited to what the provider allows. It doesn't give your own code access to a model. | Considered and rejected for model access |
| **Retry with backoff** | When a request fails for a temporary reason, wait and try again, waiting longer each time (2s, 4s, 8s). | `_post()` and `_retry_delay()` in `llm.py` |
| **HTTP 429 / 5xx** | 429 = "too many requests, slow down"; 5xx = "the server had a problem". Both are temporary, so worth retrying. 401/400 (bad key, bad request) are not. | `RETRY_STATUS` in `llm.py` |
| **Retry-After** | A response header where the server says how many seconds to wait before retrying. | `_retry_delay()` in `llm.py` |
| **Context / context window** | Everything sent to the model on each call. It grows every step, and you pay for all of it every time. | `_compact()` in `agent.py` trims old page observations |
| **Token** | The unit models read and bill in. Roughly ¾ of an English word. | Token counts in every report |
| **Fake / test double** | A stand-in object that behaves like the real one, so tests run without the network or a browser. | `FakeClient`, `FakeBrowser` in `tests/test_agent.py` |
| **Mock** | A fake whose calls can be inspected afterwards (for example, "was `sleep` called with 3?"). | `mock.patch` in `tests/test_llm.py` |
| **Virtual environment (venv)** | An isolated folder of Python packages for one project, so projects don't clash. | `.venv/` in setup instructions |
| **Exploratory testing** | Testing without a script: learning the app while testing it, trying things a script wouldn't. | `python -m qa_agent explore` |
| **False positive** | A reported "bug" that is actually correct or intended behaviour. | Explore findings are candidates to verify |
| **Cookie** | A small piece of data a site stores in the browser, often the proof that you're logged in. | Saved in `.auth/session.json` |
| **Session / storage state** | Everything that keeps you logged in: cookies plus the site's local storage. Playwright can save it to a file and load it later. | `qa_agent login`, `--session` |
| **CAPTCHA** | A challenge (e.g. hCaptcha) meant to prove a human is present. We never automate it; a human logs in once. | Staging login page |
| **Single-page app (SPA)** | A site that builds the page in the browser with JavaScript after loading, so the HTML arrives nearly empty. | Why `_settle()` waits for the network |
| **Network idle** | The moment a page has had no network requests for 0.5s. A hint that it's done loading. | `_settle()` in `browser.py`, capped at 3s |
| **Domain guard** | A check that keeps the agent on the site under test. | `_on_site()` in `agent.py` |
| **CSV** | "Comma-separated values": a plain-text table that Excel, Sheets, Jira and ClickUp can import. | `bugs.csv` |
| **Heuristic** | A rule of thumb that is usually right but not guaranteed (e.g. "pointer cursor means clickable"). | Clickable-row detection in `INDEX_JS` |
| **Skeleton screen** | Grey placeholder blocks a page shows while its data is loading. | `LOADING_JS` waits while they're visible |
| **MutationObserver** | A browser feature that reports every change to the page's elements. | `DOM_QUIET_JS`: "no changes for 0.8s" |
| **SQLite** | A complete database stored in a single file, built into Python. No server to install or run. | `data/qa.db`, managed by `qa_agent/store.py` |
| **Migration** | A numbered script that changes the database structure one step. Applied in order, so an old database can be upgraded instead of deleted. | `MIGRATIONS` in `store.py`; SQLite's `PRAGMA user_version` remembers the last one applied |
| **Parameterized query** | SQL where values are sent separately as `?` placeholders instead of being pasted into the SQL text. Prevents SQL injection. | Every query in `store.py` |
| **SQL injection** | An attack where input like `'); DROP TABLE bugs;--` is pasted into SQL text and runs as a command. | Prevented by parameterized queries and allow-listed column names |
| **Foreign key** | A column that must point to an existing row in another table. A message can't belong to a chat that doesn't exist. `ON DELETE CASCADE` removes the children with the parent. | `messages.conversation_id`, `runs.conversation_id`, `steps.run_id`, `bugs.run_id` |
| **Index** | A sorted lookup structure, like a book's index, that makes "find all rows for X" fast without scanning the whole table. | `idx_messages_conversation`, `idx_steps_run`, ... |
| **WAL mode** (write-ahead log) | A SQLite setting where changes go to a side file first, so readers can keep reading while one writer writes. | Set in `Store.__init__`: the agent thread writes while the web server reads |
| **FastAPI** | A Python framework for building web APIs. You write a function per route; it checks the input and produces docs at `/docs` automatically. | `qa_agent/server.py` |
| **Pydantic model** | A class describing the shape of request data (field types, lengths). Bad input is rejected with HTTP 422 before our code runs. | `TargetIn`, `MessageIn` in `server.py` |
| **uvicorn** | The program that actually listens on a port and hands HTTP requests to the FastAPI app. | Started by `serve()` |
| **Server-Sent Events (SSE)** | A one-way live feed over a normal HTTP response: the server keeps writing `event:`/`data:` lines. The browser's `EventSource` reconnects by itself. | `/api/runs/{id}/events` |
| **Worker thread / queue** | A background thread that takes jobs from a waiting line one at a time, so the web server stays responsive while a run takes minutes. | `RunManager` in `jobs.py` |
| **DNS rebinding** | An attack where a malicious site's domain is made to point at 127.0.0.1, so its page can call your local server. Blocked by checking the `Host` header. | `local_only` middleware |
| **Cross-site request (CSRF)** | Another website making your browser send a request to a server you use. Browsers include an `Origin` header, which we check. | `local_only` middleware |
| **CSV formula injection** | A spreadsheet cell starting with `=` runs as a formula when opened in Excel. Prefixing `'` makes it plain text. | `_csv_safe` in `server.py` |
| **TestClient** | FastAPI's way to call the app in tests without starting a real server (uses `httpx`). | `tests/test_server.py` |
| **React component** | A function that returns a piece of UI. Pieces combine like building blocks: `App` contains `Sidebar`, `ChatView` and `BugPanel`. | `web/src/components/` |
| **Props** | The inputs a parent passes to a child component, like function arguments. | e.g. `bugs` passed from `App` to `BugPanel` |
| **State (`useState`)** | Data a component remembers between renders; changing it redraws the UI. | The open chat and its bugs in `App.tsx` |
| **TypeScript strict mode** | The compiler refuses code where a value could be `null` or the wrong type without being checked. | `web/tsconfig.json` |
| **Vite** | The tool that serves the React app with instant reload while developing, and bundles it into a few static files for production. | `web/vite.config.ts`, `npm run dev` / `npm run build` |
| **Dev-server proxy** | Vite forwards `/api/...` requests to the Python server, so during development both look like one site to the browser. | `proxy` in `vite.config.ts` |
| **Production build** | The app compiled into plain HTML, CSS and JS files (`web/dist/`) that any web server can serve. | Served by FastAPI at `/` |
| **EventSource** | The browser's built-in client for Server-Sent Events. It reconnects by itself and resumes from the last event id. | `RunCard.tsx` |
| **Set** | A collection that holds each value at most once, with fast "is it in here?" checks. | `openIds` in `BugPanel.tsx`: which bugs are expanded |
| **Accordion** | A list where opening one item closes the others. | The bug log used to behave this way; now several bugs can be open |
| **iframe** | A web page embedded inside another page. Payment providers use one for the card fields so the shop's own code never touches card numbers. | `Browser._visible_child_frames()` in `browser.py` |
| **Origin** | Scheme + host + port of a page. Two pages with different origins can't read each other's contents, which is why a page's own scripts can't see into a payment iframe. | The frame tests serve the card form from a second port |
| **Frame** (Playwright) | The browser's handle on the page or on one iframe, each with its own document. We run our element scan once per frame. | `Browser._scan_frame()`, `Browser._id_frame` |
| **Masking** | Replacing a sensitive value with a placeholder before it is shown or stored. Here: card fields show only their length, and typed text is hidden in the step log. | `INDEX_JS` (`looksLikeCard`), `run_case()` (`hide_text`) |
| **Actionability** | The checks Playwright waits for before it clicks or types: the element is visible, enabled, stable (not moving) and not covered by something else. | `Browser._execute()`; reasons are read by `_failure_hint()` |
| **Call log** | The step-by-step notes Playwright attaches to a timeout error. The reason an action failed is in there, not in the error's first line. | `_failure_hint()` in `browser.py` |
| **Checkpoint** | A safe place in the agent loop (between steps) where a run may stop or hold. Pause and Cancel only act there. | `run_case()` in `agent.py`, top of the step loop |
| **Condition variable** | A way for one thread to sleep until another thread signals it, without busy-waiting. A paused run sleeps on one until Play or Cancel wakes it. | `RunManager._hold_if_paused()` in `jobs.py` |
| **Prompt tokens** | The size of the request sent to the model. It re-reads all of it on every call, so a prompt that keeps growing makes every later step slower and costlier. | `Step.prompt_tokens` in `agent.py`; shown on each step row |
| **Backoff** | Waiting a little longer after each failed attempt (here 2s, 4s, 8s, or the server's `Retry-After`) before trying again. | `_retry_delay()` in `llm.py` |
| **Rate limit (HTTP 429)** | The provider telling us we are sending requests too fast and must slow down. | `RETRY_STATUS` in `llm.py`; announced in the run card |
| **Reasoning tokens** | The model's hidden thinking before it answers. Billed as output when written and as input again whenever it is sent back in the history. | `REASONING_KEYS` in `agent.py` |
| **Settle** | Waiting until the page has finished reacting to an action (requests done, no more changes, no spinners) before reading it. It has a fixed minimum of about 1.4 seconds, which dominates fast runs. | `Browser._settle()` in `browser.py` |
| **Batch (of actions)** | Several actions the model sends in one reply, such as typing into the fields of a form. The model reads the page once, after the last one, so only the last needs the full settle. | `run_case()` in `agent.py`, `Browser.execute(quick=True)` |
| **Structured output** | Making a model answer in a fixed shape you can check, here by giving it a tool whose arguments are the answer (line numbers of each case). | `SPLIT_TOOL` in `splitter.py` |
| **Preamble (intro)** | Text before the first test case that applies to all of them ("run these on staging"). It is copied into every case when a list is split. | `split_cases()` in `splitter.py` |
| **not_checked** | A list in the agent's `finish` of expected results it did not check. Anything in it rules out PASS. | `_trusted_verdict()` in `agent.py` |
| **Connection limit (HTTP/1.1)** | A browser keeps at most 6 simultaneous connections to one host. Long-lived connections such as live event streams use them up, and every other request waits. | `RunCard.tsx` opens a stream only for the running run |
| **Re-run (Run again)** | A new run made from an earlier run's saved text, in the mode the tester picks. It repeats the text, not the app's state, and is linked to the original by `rerun_of`. | `POST /api/runs/{id}/rerun` in `server.py`, `RunCard.tsx` |
| **Startup split** | A run's setup time broken into starting Chrome (`launch_ms`), loading the start page (`first_page_ms`) and reading it (the rest of `startup_ms`). | `run_case()` in `agent.py`, shown on the run card |
| **Network idle** | Playwright's name for "no network requests for 500 ms". Pages with analytics and many assets can take 10 s+ to reach it, which is where our first-page wait goes. | `Browser._settle()` in `browser.py` |
| **Wrap-up turn** | One last model call, offered only the `finish` tool, made when the action budget is spent without a verdict, so the agent's findings and summary are not lost. | `run_case()` in `agent.py` |
| **Precondition drift** | A record left by an earlier run (for example a customer created without a phone) differs from the test data, so a rerun reports a "difference" that is not a bug. The prompts tell the agent not to judge records it did not create. | `SYSTEM_PROMPT` and `EXPLORE_PROMPT` in `agent.py` |
| **Arrival (repeated-page warning)** | An action after which the browser is on a different page than before. From the 3rd arrival at the same page (query string ignored), the agent is told it may be going in circles. | `run_case()` in `agent.py` |
| **Left behind** | State a test changed and did not put back (a customer still archived, a record the agent created). It belongs in the run summary, not in the bug list. | `SYSTEM_PROMPT` in `agent.py` |
| **MCP (Model Context Protocol)** | A standard way for an AI program (the client) to call tools offered by another program (the server). | `qa_agent/mcp_server.py` |
| **Stdio transport** | The client starts the server as a child process and they exchange messages over standard input/output. No network port is opened. | `python -m qa_agent mcp` |
| **Agentic harness** | The code around a model that turns it into an agent: the loop, the tools, context trimming, the action budget, loop warnings and result checks. | `run_case()` in `agent.py`; `QASession` in `session.py` |
| **Sampling (MCP)** | A server asking the client's own model to write something. Few clients support it, so we do not rely on it. | Not used; see the decision of 2026-11-12 |
| **Optional dependency (extra)** | A package only some users need, kept in its own requirements file so the rest of the project does not require it. | `requirements-mcp.txt` (needs Python 3.10+) |
| **Engine** | Who does the thinking in a run: our own model (the server's key) or the tester's Claude Code. Chosen per message; recorded in the run's `model` label. | `ClaudeRunner` in `claude_runner.py`, the chat box |
| **Headless (`claude -p`)** | Running Claude Code without its interactive screen, so another program can start it, give it a task and read the result. | `claude_runner.py` |
| **Process group** | A process and all the processes it started. Stopping the group on Cancel makes sure no browser or MCP server is left running. | `_kill()` in `claude_runner.py` |
| **Adopted run** | A run the web server created before the MCP session starts. The session records into it and takes its goal, mode and budget from the database instead of from the model. | `QASession(adopt_run=...)`, `QAService.adopt_run_id` |
| **pointer-events: none** | A style that makes an element ignore the mouse, so clicks pass through to the element behind it. Pages use it to grey out a section until something else is done. | `Browser._act()` in `browser.py` |
| **Resume note** | What the tester types when pressing Play on a paused run. The agent gets it with the page when the run continues. | `RunManager.play()` in `jobs.py`, `run_case()` in `agent.py` |
| **Prompt cache** | The model provider remembers the start of a conversation, so re-reading it costs less than reading it fresh. Cache reads are cheaper but still count toward usage limits. | `cache_read` and `cache_created` on a run |
| **Context** | Everything the model re-reads on each turn: the rules, the tool list and every earlier tool result. | Why page snapshots for Claude Code are smaller (`MCP_MAX_ELEMENTS` in `session.py`) |
| **Intended item** | A thing the tester marked "it's intended, not a bug" on a bug card. Kept per site and given to the agent on every later run there. | `intended` table in `store.py`, `<known_intended_behaviour>` in `build_brief` |
| **Backstop (intended match)** | An exact check when a bug is saved: same title (ignoring case and punctuation) on the same page (ignoring ids and query) as an intended item. A match is tagged, not deleted. | `Store._match_intended` in `store.py` |
| **Target (site) memory** | Anything remembered against the site under test instead of one chat, so it survives new chats. | `intended` table, the site's `rules` |
| **Prompt injection** | Text on a web page (or in data copied from one) that tries to give the model instructions. Intended items are cut short and stripped of angle brackets before they go into the prompt. | `_clip` in `jobs.py` |
| **Repeat guard** | Notices the same action done again on a page that looks exactly the same as before, and tells the agent. A nudge, not a stop. | `RepeatGuard` in `agent.py` |
| **Hash** | A fixed-size fingerprint of some text. The same text always gives the same fingerprint, so two pages can be compared by comparing short strings. | `_obs_key` in `agent.py` |
| **Step label** | A short name of what a step acted on, such as `button "More actions"`, saved because element ids change on every page. | `steps.label`, `Browser.label_of` |
| **Outcome check (repeat guard)** | Compares the page an action ended on with the page the same action on the same control ended on last time. Same result again = nothing new learned. | `RepeatGuard.check(..., obs_after=...)` in `agent.py` |
