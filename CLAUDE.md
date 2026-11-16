# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

A manual QA AI agent: an LLM drives Playwright from markdown test cases or free exploration. Two engines can do the thinking: our own loop with Gemini/OpenRouter (`agent.py` + `llm.py`), or the tester's Claude Code attached over MCP. See README.md for usage. A parent `../CLAUDE.md` (the student's working rules: explain first, wait for OK, log decisions) is also loaded and applies here.

## Commands
- Tests (no API key needed, about 65 s): `.venv/bin/python -m unittest discover -s tests`
- One test file / one test: `.venv/bin/python -m unittest tests.test_session` / `... tests.test_session.ActTest.test_name`
- Run from the repo root so `qa_agent` imports. There is no linter or formatter configured.
- Two Python environments: `.venv` (Python 3.9, the main code and tests) and `.venv-mcp` (3.11, only because the `mcp` package needs 3.10+). Keep main code 3.9-compatible (`from __future__ import annotations`).
- CLI: `python -m qa_agent run cases/ [--headed] [--provider openrouter]`, `explore <url>`, `login <url>`, `serve` (web UI on :8000), `mcp` (stdio).
- Web UI: `cd web && npm run build` (runs `tsc --noEmit` then Vite; rebuild AND restart `serve` after UI changes), `npm run typecheck`, `npm run dev` (hot reload on :5173, proxies `/api` to a running `serve`).
- Keys live in the git-ignored `.env` (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`); `.env.example` lists the optional `QA_AGENT_*` settings, including `QA_AGENT_CLAUDE_BUDGET_USD` (per-run cap for the Claude Code engine, default $1).

## Two engines, one browser and one store
Our loop (`jobs.RunManager` -> `agent.run_case` -> `llm.py`) owns the conversation: it trims old observations (`_compact`), batches quick `type` actions and sends images only on request. The Claude Code engine (`jobs` -> `claude_runner` -> `claude -p` -> `mcp_server` -> `session`) hands the conversation to Claude Code, so none of that trimming applies and every tool result stays in its context for the whole run. Both end in the same `Browser`, the same `store`/`media`, and the same web UI. Snapshot size is ONE shared setting for both engines: `browser.MAX_ELEMENTS` / `MAX_TEXT_CHARS` (80 and 1500), used by `Browser.observe()`; neither `agent.py` nor `session.py` overrides it. Claude Code runs store `cost_usd`, `num_turns`, `cache_read`, `cache_created` on the run; our loop does not.

Loop guard: `agent.RepeatGuard` (both engines) counts a repeat when the same action meets an identical page BEFORE it, or the same action on the same control (by label) ends on an identical page AFTER it; warning from the 3rd, firm "STOP repeating" from the 5th. It never blocks the action. Each step stores `repeat_warning` (0/1/2). Keep it keyed on page state, not on element labels, or legitimate repeats (adding many products) get warned. `Browser.label_of(id)` must be read BEFORE acting, because the next observation renumbers ids.

Memory: the agent only knows (a) the site's `rules` text, (b) the same chat's earlier run summaries and bug titles (our loop only, via `jobs.build_brief`), and (c) the site's *intended* items (`store.intended`, marked on a bug card, per site, given to BOTH engines in `build_brief(intended=...)`). New memory belongs per site, not per chat. A bug that exactly matches an intended item is saved but tagged (`bugs.intended_id`), never dropped; text from earlier reports is clipped and de-tagged in `jobs._clip` because it originally came from web pages.

## Architecture
- `qa_agent/browser.py`: the only module that touches Playwright. `Browser.execute(name, args)` never raises; it returns "ERROR: …" text so the agent can recover. `observe()` returns a text snapshot and tags elements with `data-qa-id`.
- `qa_agent/agent.py`: `run_case()` holds the tool-use loop. New browser actions need: a schema in `TOOLS`, a branch in `Browser._execute`, and nothing else.
- `qa_agent/llm.py`: the only module that talks to a model provider. Plain `urllib` HTTP to the chat-completions endpoint; no vendor SDKs (the user's choice). Providers live in `PROVIDERS`.
- `qa_agent/report.py`: report rendering only, no logic.
- `qa_agent/store.py`: SQLite history for the web UI (targets, conversations, messages, runs, steps, bugs). Parameterized queries only; schema changes are appended to `MIGRATIONS`.
- `qa_agent/jobs.py`: `RunManager` runs `run_case()` on one worker thread and publishes step/bug/message/done events.
- `qa_agent/session.py`: one QA session driven by ANOTHER program's model (the MCP path): site scope, action budget, repeat-page warning, hidden card fields, honest verdicts, recording into the store. Pure Python, no `mcp` import. Browser calls run on its own thread.
- `qa_agent/mcp_server.py`: the MCP protocol layer (stdio) over `session.py`. Optional: needs the `mcp` package (Python 3.10+, `requirements-mcp.txt`). Never print to stdout there: stdout is the protocol.
- `qa_agent/claude_runner.py`: starts the tester's own Claude Code headless (`claude -p`) against our MCP server (the "Claude Code" engine). Keep its safety flags (`--tools ""`, `--strict-mcp-config`, spend cap, scratch cwd, no model keys in the env, model name pattern); they matter because the model reads untrusted pages. A run's `model` label starts with `claude-code:` for this engine.
- `qa_agent/server.py`: FastAPI routes only (`python -m qa_agent serve`). Listens on 127.0.0.1; the `local_only` middleware must stay.
- `qa_agent/media.py`: screenshot storage behind references like `local:12/step_04.jpg`; the DB never stores paths or URLs.
- `CaseResult` and `Step` dataclasses are the contract between agent and report; `report.json` is `asdict(CaseResult)`.

## Conventions
- **Which engine a change applies to:** if the user names Claude Code, do it for Claude Code only; if they name DeepSeek (our own loop), do it for DeepSeek only; if they name neither (a fix or improvement), apply it to BOTH, unless that is impossible, and then say so in the reply and in `docs/DECISIONS.md`. Never extend a change to the other engine, or add parity work nobody asked for, on your own. Put shared logic in one place both import (`browser.py`, `jobs.build_brief`, `agent.RepeatGuard`), not a copy per engine. Known gaps, by design of the engines: `_compact` history trimming and quick-type batching exist only in our loop (Claude Code owns its conversation); earlier-run context in `build_brief` and per-run token/cost detail exist only for our loop / Claude Code respectively.
- Keep the observation text compact. Token cost per step is the main operating cost.
- The demo shop's two bugs are intentional (they're commented in `demo/shop.html`). Don't fix them.
- Run the unit tests after changes (install requirements-dev.txt first).
- Run the demo suite after changes: `python -m qa_agent run cases/` should give PASS, FAIL, FAIL. Unlike the unit tests this calls a real model, so it needs a key in `.env`.
- Test fakes for the browser (`FakeBrowser` in `tests/test_session.py`) must accept the same `observe(...)` signature as the real one; a signature change in `browser.py` breaks them all at once.

## Keep the Field Guide artifact up to date
- The "QA Agent Field Guide" artifact (https://claude.ai/artifact/3SQpKpMpDJiQAFD4aiPcZ8) describes how this project works. After you finish a feature or fix and commit it, update the artifact in the same turn. The user should not have to ask.
- How: `Artifact` with `action: "read"` on that URL first and build on the live version (the user or an earlier session may have edited it), change only the parts the commit affects, then publish with `url` set so the link stays the same. Never publish without `url`: that creates a second artifact.
- Skip it for commits that change nothing a reader of the guide would notice (typo, rename, test-only, formatting) and say so in one line.
- Say in the reply that the artifact was updated and what changed. If it could not be updated (read-only, conflict), say that instead of staying silent.
- This does not replace `docs/DECISIONS.md` or `docs/GLOSSARY.md`; those are still written for every meaningful change.

## Roadmap
- V2: SQLite run history, HTML report, retry-on-fail to flag flaky verdicts.
- V3: exploratory mode ("find bugs on this page", no script); test-case generation from a spec.
- V4: parallel runs in Docker, GitHub Actions workflow on pull requests.
- V5: file bugs to ClickUp/Jira/GitHub; export stable runs as deterministic Playwright scripts.
