# qa-agent

**A manual QA engineer, powered by an LLM.** You describe what to test in plain English; the agent drives a real Chromium browser step by step, checks what it actually sees against what should happen, and reports bugs with evidence and screenshots — either from the terminal or a web UI with chat history and a live bug log.

<p>
<img alt="Python" src="https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white">
<img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-React%2019-3178C6?logo=typescript&logoColor=white">
<img alt="Playwright" src="https://img.shields.io/badge/Playwright-Chromium-2EAD33?logo=playwright&logoColor=white">
<img alt="Tests" src="https://img.shields.io/badge/tests-55%20passing-1f7a4a">
</p>

![The qa-agent web UI: a chat drives the run in the centre, each step streams in with a screenshot, and verified bugs collect in a filterable, exportable log on the right.](docs/images/web-ui.png)

> **Status:** working MVP. It finds real bugs on real staging sites. It is not a replacement for a human tester — every finding is a candidate backed by evidence you can check.

---

## What it does

- **Tests any web app** — a staging site, an admin panel, a SaaS dashboard — by operating the browser the way a person would: clicking, typing, reading the screen.
- **Two ways to work:** run a **written test case** (steps + expected results) or turn it loose in **explore mode** ("find bugs on the invoices page") with no script.
- **It learns what is intended.** Tick "It's intended, not a bug" on a bug card (with an optional reason) and the agent is told about it on every later run on that site, in new chats too. Repeats are filed away, not deleted, and you can forget an item any time.
- **Evidence, not vibes.** Every verdict quotes the exact on-page text, element state, URL, or network event. Screenshots are attached. Totals are recomputed.
- **Catches what humans skim past:** console errors, failed/4xx/5xx requests, totals that don't add up, silent value changes, broken validation.
- **Model-agnostic brain:** works with Google Gemini or any model on OpenRouter, selected by a flag. No vendor SDK — just plain HTTP.
- **Safe on shared staging:** it never solves CAPTCHAs (you log in once by hand and it reuses the session), it's told to stay in scope, and the web server only answers on your own machine.

---

## How it works

The core is a loop: **observe → think → act → observe**. The model never touches the site directly — it only reads a text description of the page and replies with a tool call, which the program carries out in the browser.

```text
1. Open the target URL                         ──► observation #0
2. Model reads the task + observation, calls a tool, e.g. click(element_id=4)
3. Browser runs the action, waits for the page to settle, takes a fresh observation
4. Observation goes back to the model as the tool result            ──► back to step 2
5. Model calls finish(verdict, checks, bugs)   (or report_bug as it goes)  ──► report
```

An **observation** is compact text, not an image — it's cheaper and more precise for reading prices and labels, and it works with models that can't see images:

```text
URL: https://shop.example.com/invoices/42
Title: Invoices
--- Interactive elements ---
[1] a "Invoices" href=/invoices
[4] button "Convert to order"
[7] input[number] value="2" placeholder="Qty"
[12] tr "INV-1  $50.17  Partially Paid" (clickable)
--- Visible text ---
Sub-Total $50.00   Discount -$5.00   Tax $5.18   Total $50.17
--- New console / network / dialog events ---
[network] PATCH /api/v2/invoices/42 -> HTTP 422
```

The model acts by element **id**; ids are reassigned on every observation so they always match the latest page. When a check needs visual judgement (layout, overlap, colour) the model calls `screenshot`, or you pass `--vision` to send an image every step.

### Architecture

```text
            ┌─────────────────────────── Your machine ───────────────────────────┐
  Browser   │   React UI (web/)                                                    │
   tab  ───►│        │  JSON + Server-Sent Events                                  │
            │        ▼                                                             │
            │   FastAPI server (server.py)  ──►  RunManager worker thread (jobs.py)│
            │        │  localhost only                     │  one run at a time    │
            │        │                                     ▼                       │
            │        │                            agent loop (agent.py) ───────────┼──► Chromium ──► site under test
            │        │                                     │                       │   (Playwright)
            │        ▼                                     ▼                       │
            │   SQLite (store.py)  ◄───── steps/bugs ──────┘        llm.py ────────┼──► Gemini / OpenRouter
            │   data/qa.db + screenshots                                           │     (chat-completions over HTTP)
            └─────────────────────────────────────────────────────────────────────┘
```

Each module has one job, so any layer can be swapped without touching the others:

| Module | Responsibility |
|---|---|
| `qa_agent/browser.py` | The only code that touches Playwright. Indexes page elements, runs actions, waits for slow pages, captures console/network/dialog events, takes screenshots. |
| `qa_agent/agent.py` | The observe→act loop, the prompts and tool definitions, context trimming. |
| `qa_agent/llm.py` | The only code that talks to a model provider. Plain `urllib` to the chat-completions endpoint; retries with backoff. |
| `qa_agent/store.py` | SQLite history (targets, chats, runs, steps, bugs). Migrations; parameterized queries only. |
| `qa_agent/jobs.py` | Runs the agent on a background worker thread and streams each step/bug to the UI. |
| `qa_agent/server.py` | FastAPI routes; the localhost-only security guard; serves the built UI. |
| `qa_agent/session.py` | One QA session driven by another program's model: site scope, action budget, repeat-page warning, hidden card fields, honest verdicts, recording into the store. |
| `qa_agent/mcp_server.py` | The MCP server (stdio) that exposes the browser tools and `session.py` to Claude Code, Claude Desktop and Cursor. Optional: needs Python 3.10+. |
| `qa_agent/claude_runner.py` | Starts the tester's own Claude Code headless (`claude -p`) against our MCP server, so the web UI can use a Claude login instead of a model key. No built-in tools, only our server, a spend cap. |
| `qa_agent/media.py` | Screenshot storage behind references, so cloud storage can be dropped in later. |
| `qa_agent/report.py` | Renders `report.md`, `report.json`, `bugs.md`, `bugs.csv`. |
| `web/src/` | The React UI: a typed API client, five components, one stylesheet. |

Design decisions and the reasoning behind them live in [`docs/DECISIONS.md`](docs/DECISIONS.md); plain-language definitions of every technical term are in [`docs/GLOSSARY.md`](docs/GLOSSARY.md).

---

## Quickstart

You need **Python 3.9+**, **Node.js 20+** (only for the web UI), and one API key:

- **Gemini** — has a free tier: <https://aistudio.google.com/apikey>
- **OpenRouter** — pay per token, many models: <https://openrouter.ai/keys>

```bash
# 1. Python environment
python3 -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium

# 2. API key(s) — copy the template and fill in what you use
cp .env.example .env
#   GEMINI_API_KEY=AIza...
#   OPENROUTER_API_KEY=sk-or-...
```

`.env` is git-ignored, so keys are never committed. A shell `export` overrides the file.

---

## Using the web UI

```bash
cd web && npm install && npm run build && cd ..     # once, and after any UI change
python -m qa_agent serve --provider openrouter      # then open http://localhost:8000
```

1. **Add a site** — its start URL and the rules the agent must follow (what it may create, what it must never touch).
2. **Log in once** if the site needs it. A browser window opens on your computer; you solve the CAPTCHA, and the session is saved for that site. *The agent never sees your password.*
3. **Start a chat** — **Explore** an area, or paste a **Test case**.
4. **Watch it work** — each step streams in live with a screenshot; bugs collect in a filterable log you can export to CSV.

A follow-up message in the same chat carries what earlier runs found, so the agent continues instead of re-reporting the same bugs.

> **Working on the UI?** Run `npm run dev` in `web/` (hot reload on <http://localhost:5173>, proxies `/api` to the Python server) and keep `python -m qa_agent serve` running alongside. After editing UI code for production, rebuild **and restart the server** so both run the same version.

---

## Use it from Claude Code, Claude Desktop or Cursor (MCP)

Instead of paying for the model behind `serve`, you can let the AI program you already use do the thinking. qa-agent runs as an **MCP server**: Claude or Cursor calls its tools (`navigate`, `click`, `type`, `qa_start`, `qa_finish`, ...) and qa-agent supplies the browser, the rules and the guards. Runs are saved to the same database, so they also show up in the web UI.

```bash
# once: a second environment, because the mcp package needs Python 3.10+ (the rest of the project still runs on 3.9)
python3.11 -m venv .venv-mcp
.venv-mcp/bin/pip install -r requirements-mcp.txt
.venv-mcp/bin/playwright install chromium   # skip if Playwright's browsers are already installed
```

Connect it (use **absolute paths**: the program that starts the server decides the working directory, and `PYTHONPATH` is what lets Python find `qa_agent`):

```bash
# Claude Code
claude mcp add qa-agent -e PYTHONPATH=/abs/path/to/qa-agent -- /abs/path/to/qa-agent/.venv-mcp/bin/python -m qa_agent mcp --data /abs/path/to/qa-agent/data
```

```jsonc
// Cursor (.cursor/mcp.json) or Claude Desktop (claude_desktop_config.json)
{ "mcpServers": { "qa-agent": {
    "command": "/abs/path/to/qa-agent/.venv-mcp/bin/python",
    "args": ["-m", "qa_agent", "mcp", "--data", "/abs/path/to/qa-agent/data"],
    "env": { "PYTHONPATH": "/abs/path/to/qa-agent" } } } }
```

Then ask it, for example: *"Use qa-agent to run this test case on the Staging site: ..."*. It lists the sites you added in the web UI, starts a session with `qa_start`, and finishes with `qa_finish`.

You can also ask about what is already saved: *"What are the bugs in my Customer archive chat?"* The read-only tools are `qa_list_chats` (chats with their ids), `qa_list_runs` (optionally one chat's runs), `qa_get_run` (one run's steps) and `qa_list_bugs` (the bugs of one run or of a whole chat). Text only, no screenshots.

### Or start it from the web UI (Claude Code engine)

If Claude Code is installed and logged in on this computer, the chat box gets a choice of **who does the thinking**: *Our model* (the key in `.env`) or *Claude Code* with a model picker (Sonnet, Opus, Haiku). Pick Claude Code, send, and the server starts `claude -p` for you with qa-agent attached. Steps stream in live as usual, **Cancel** works, and **no OpenRouter key is needed**. You can keep both set up and choose per message, and **Run again** offers the same choice (it starts from the engine the run used).

- **Login:** Claude Code uses the login you already have (for example your company's). qa-agent never sees a token. Anthropic does not allow third-party apps to use a Claude.ai plan login, which is why the UI starts Claude Code itself instead of calling the API with your login.
- **What it needs:** the `claude` command on your PATH, and the MCP environment above (`.venv-mcp`, found next to the repo; set `QA_AGENT_MCP_PYTHON` to use another). If either is missing, the choice is greyed out with the reason.
- **Safety:** the headless Claude Code runs with all built-in tools off (no shell, no file edits), loads only qa-agent (not your other connectors), runs in a scratch folder, has a spend cap (`QA_AGENT_CLAUDE_BUDGET_USD`, default $1 per run) and a 30-minute limit, and does not get our model keys. The test case, mode and step budget come from the saved run, not from the model.
- **Limits:** local only. No Pause or Play for these runs (Claude Code holds the loop). A pasted list of cases is not split: send one case per message. Usage counts against your Claude plan's limits.

**What the server enforces itself** (a borrowed model can't be trusted to follow a prompt): it keeps the browser on the chosen site, counts actions and refuses more after the budget, warns when the model goes round in circles, never stores text typed into card fields, never shows the saved login, and turns a PASS into FAIL or BLOCKED when the model's own checks failed or were skipped.

**Limits:** result quality depends on the model you connect. One session at a time (one browser). No live stream, Pause or Cancel in the web UI for these runs: stop it from the client, and a session left idle for 15 minutes is closed. It runs locally over stdio only; ChatGPT needs a remote HTTPS server and is not supported. Page text is untrusted: a malicious page could try to instruct the connected model.

---

## Using the command line

```bash
# Run scripted test cases
python -m qa_agent run cases/                                   # all demo cases
python -m qa_agent run cases/02-cart-total-quantity.md --headed # watch the browser
python -m qa_agent run cases/ --provider openrouter

# Explore with no script
python -m qa_agent explore https://staging.example.com/orders \
    --goal "the orders page; creating test orders is allowed" --max-steps 40

# Log in by hand once (CAPTCHA included); later runs reuse the session
python -m qa_agent login "https://staging.example.com/auth/login"
```

On the bundled demo shop the result should be **PASS, FAIL, FAIL** (two bugs are planted on purpose). The process exit code is `0` only if every case passed, so it can gate a CI job.

| Option | Default | Meaning |
|---|---|---|
| `--provider` | `gemini` | `gemini` or `openrouter` |
| `--model` | provider default | e.g. `google/gemini-3.8-flash` on OpenRouter |
| `--max-steps` | 30 (run) / 40 (explore), or `$QA_AGENT_MAX_STEPS` | action budget per run |
| `--headed` | off | show the browser window |
| `--vision` | off | send a screenshot with every step |

Every run writes `runs/<timestamp>/`: a per-case `report.md` + `report.json`, a run `summary.md`, and a combined `bugs.md` + `bugs.csv` (sorted by severity, ready to import into Jira/ClickUp).

---

## Writing a test case

A test case is a plain Markdown file a human could also follow:

```markdown
# Cart total accounts for quantity
url: https://shop.example.com         # or a path relative to this file

Any context: test credentials, data to use, things to avoid.

## Steps
1. Add the T-Shirt to the cart twice.
2. Open the cart.

## Expected
- The cart shows the T-Shirt with quantity 2.      ← each bullet becomes one checked result
- The total is $40.00.
```

Write expected results that can be **observed**: "the total shows $40.00" works; "checkout works well" does not. The agent is only as precise as the oracle you give it.

---

## Security & safety

- **CAPTCHAs are never automated.** A human logs in once; the agent reuses the saved session. It never handles your password or bypasses a security control.
- **Secrets stay local.** API keys live in a git-ignored `.env`; the session file is git-ignored and readable only by your user. Neither is ever sent to the model or the browser page.
- **The web server is localhost-only** and rejects requests with a foreign `Host` or `Origin` (defends against DNS-rebinding and cross-site requests that could spend your API credit).
- **Untrusted input stays data.** Text from the tested site is never rendered as HTML, never built into SQL, and CSV cells can't become spreadsheet formulas.
- **In-scope by instruction.** The agent is told not to log out, delete, pay, or change settings. That's a prompt, not a sandbox — **point it at staging with a test account.**

---

## Testing

```bash
python -m unittest discover -s tests -v
```

55 tests, no API key or network needed — the model and (for most tests) the browser are faked, so they're fast and free. One test drives real Chromium through the demo shop and is skipped if Playwright isn't installed.

---

## Limitations (it's an MVP)

- **Non-deterministic** — rerun a failure before filing it; every verdict cites evidence so you can verify it.
- **Cost & speed** — each step is one model call, and on JavaScript-heavy sites each action waits for the page to settle, so a staging run is minutes, not seconds.
- **Not covered** — iframes (including CAPTCHAs), shadow DOM, file uploads, drag-and-drop, native mobile apps.
- **One run at a time** in the web UI; others queue. Cancel takes effect after the current step.
- **Pause / Play** holds a live run between steps (the browser stays open; a paused run blocks the queue and stops by itself after 30 minutes). A stopped run cannot be resumed yet.
- **Model quality varies** — cheaper models occasionally send malformed tool calls (handled and retried) or stop early.

---

## Tech stack

**Agent:** Python 3.9+, Playwright (Chromium). **Model:** Gemini or OpenRouter over the chat-completions HTTP API — no vendor SDK. **Backend:** FastAPI + Uvicorn, SQLite. **Frontend:** React 19 + TypeScript (strict), built with Vite. **Dependencies kept deliberately few** — no ORM, no state-management library, no UI kit.

## Roadmap

- Report bugs straight to ClickUp / Jira / GitHub Issues.
- Retry-on-fail to flag flaky verdicts; cost-per-run in dollars.
- Parallel runs in Docker; a GitHub Actions workflow on pull requests.
- Export a stable run as a deterministic Playwright script.
- **Expose the agent as an MCP server** (Model Context Protocol: a standard way to hand tools to an AI host such as Claude Code or Claude Desktop). Idea: a start-run / get-run / list-bugs tool set that reuses `RunManager` and the SQLite history. Open decisions: the official `mcp` SDK vs a hand-written stdio server (a new dependency, so ask first), and start-and-poll vs one blocking call (runs take minutes and clients time out).
- **Claude support:** works today through OpenRouter (set `QA_AGENT_MODEL`). A native Anthropic adapter in `llm.py` only makes sense if customers should bring Anthropic keys.
- **Bring-your-own-key in the UI** vs a hosted key with prepaid credits. Depends on user accounts and on how keys are stored; token counts already exist on every model reply (`input_tokens` / `output_tokens`).
