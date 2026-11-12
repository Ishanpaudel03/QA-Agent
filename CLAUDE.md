# qa-agent: notes for Claude Code

A manual QA AI agent: an LLM (Gemini or OpenRouter) drives Playwright from markdown test cases. See README.md for usage.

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
- Keep the observation text compact. Token cost per step is the main operating cost.
- The demo shop's two bugs are intentional (they're commented in `demo/shop.html`). Don't fix them.
- Run `.venv/bin/python -m unittest discover -s tests` after changes (no API key needed; install requirements-dev.txt).
- Run the demo suite after changes: `python -m qa_agent run cases/` should give PASS, FAIL, FAIL.

## Roadmap
- V2: SQLite run history, HTML report, retry-on-fail to flag flaky verdicts.
- V3: exploratory mode ("find bugs on this page", no script); test-case generation from a spec.
- V4: parallel runs in Docker, GitHub Actions workflow on pull requests.
- V5: file bugs to ClickUp/Jira/GitHub; export stable runs as deterministic Playwright scripts.
