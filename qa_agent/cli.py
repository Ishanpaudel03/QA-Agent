"""Command line entry point.

    python -m qa_agent run cases/                 # every .md in the folder
    python -m qa_agent run cases/login.md --headed
    python -m qa_agent run cases/ --provider openrouter --model google/gemini-3.8-flash

    python -m qa_agent login https://staging.example.com/login     # log in by hand once
    python -m qa_agent explore https://staging.example.com --goal "checkout"
    python -m qa_agent serve                      # web UI on http://localhost:8000
    python -m qa_agent mcp --data /abs/path/data   # let Claude Code / Cursor drive the browser (needs requirements-mcp.txt)
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from .agent import run_case
from .cases import TestCase, collect_cases
from .env import load_dotenv
from .llm import PROVIDERS, LLMClient, LLMError
from .report import ICON, write_bug_log, write_case_report, write_run_summary

DEFAULT_SESSION = Path(".auth/session.json")


def _env_int(name: str, fallback: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return fallback
    try:
        return int(raw)
    except ValueError:
        return fallback


def _add_agent_options(p: argparse.ArgumentParser, default_steps: int) -> None:
    steps = _env_int("QA_AGENT_MAX_STEPS", default_steps)
    p.add_argument("--provider", choices=list(PROVIDERS),
                   default=os.environ.get("QA_AGENT_PROVIDER", "gemini"),
                   help="where the model runs (default: gemini, or $QA_AGENT_PROVIDER)")
    p.add_argument("--model", default=os.environ.get("QA_AGENT_MODEL"),
                   help="model id; defaults: " + ", ".join(f"{k}={v.default_model}" for k, v in PROVIDERS.items()))
    p.add_argument("--max-steps", type=int, default=steps,
                   help=f"browser actions allowed (default: {steps}, or $QA_AGENT_MAX_STEPS)")
    p.add_argument("--headed", action="store_true", help="show the browser window while testing")
    p.add_argument("--vision", action="store_true",
                   help="send a screenshot with every step (better visual checks, more tokens)")
    p.add_argument("--session", type=Path, default=DEFAULT_SESSION,
                   help=f"saved login from `qa_agent login`, used if the file exists (default: {DEFAULT_SESSION})")
    p.add_argument("--no-session", action="store_true", help="start logged out even if a session file exists")
    p.add_argument("--out", type=Path, default=Path("runs"), help="where reports go (default: runs/)")


def _parse(argv):
    p = argparse.ArgumentParser(prog="qa_agent", description="Manual QA AI agent")
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run scripted test case(s)")
    run.add_argument("target", type=Path, nargs="+", help=".md test case(s) and/or folder(s) of them")
    _add_agent_options(run, default_steps=30)

    explore = sub.add_parser("explore", help="explore a site with no script and log the bugs found")
    explore.add_argument("url", help="where to start, e.g. https://staging.example.com/dashboard")
    explore.add_argument("--goal", default="",
                         help='what to focus on and any business rules, e.g. "the orders page; '
                              'creating test orders is allowed"')
    _add_agent_options(explore, default_steps=40)

    login = sub.add_parser("login", help="log in by hand (CAPTCHA included) and save the session")
    login.add_argument("url", help="the login page URL")
    login.add_argument("--session", type=Path, default=DEFAULT_SESSION, help=f"where to save it (default: {DEFAULT_SESSION})")
    login.add_argument("--timeout", type=int, default=300, help="seconds to wait for you to log in (default: 300)")

    serve = sub.add_parser("serve", help="start the web UI and API on http://localhost:8000")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--data", type=Path, default=Path("data"),
                       help="where chats, runs and screenshots are kept (default: data/)")
    _add_agent_options(serve, default_steps=40)

    mcp = sub.add_parser("mcp", help="MCP server over stdio: another AI program (Claude, Cursor) drives the browser")
    mcp.add_argument("--data", type=Path, default=Path("data"),
                     help="the same folder `serve` uses, so runs show in the web UI. Give an ABSOLUTE path: "
                          "the program that starts this server decides the working directory")
    mcp.add_argument("--headed", action="store_true", help="show the browser window during sessions")
    return p.parse_args(argv)


def _login(args) -> int:
    from .browser import record_session  # imported here so `run` doesn't need a display

    print(f"A browser window is opening at {args.url}\n"
          f"Log in by hand (solve the CAPTCHA too). The session is saved as soon as you're past the login page.")
    if not record_session(args.url, args.session, timeout_s=args.timeout):
        print("error: no login detected (window closed or timed out). Nothing saved.", file=sys.stderr)
        return 2
    print(f"Saved session to {args.session}. Keep it private: it works like your password.\n"
          f"`run` and `explore` will now start logged in. Run `login` again when the session expires.")
    return 0


def main(argv=None) -> int:
    load_dotenv()  # before _parse: the --provider/--model defaults read the environment
    args = _parse(argv)

    if args.command == "login":
        return _login(args)
    if args.command == "serve":
        from .server import serve  # imported here so `run` doesn't need FastAPI installed

        serve(args.data, args.provider, args.model, args.max_steps, headed=args.headed, port=args.port)
        return 0

    if args.command == "mcp":
        try:
            from .mcp_server import serve_stdio  # needs the optional `mcp` package (Python 3.10+)
        except ImportError as e:
            print(f"error: the mcp package is missing or too old for this Python ({sys.version.split()[0]}): {e}\n"
                  "Use Python 3.10+ and `pip install -r requirements-mcp.txt`.", file=sys.stderr)
            return 2
        serve_stdio(args.data, headed=args.headed)
        return 0

    try:
        client = LLMClient.from_env(args.provider, args.model)
    except LLMError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    if args.command == "explore":
        parsed = urlparse(args.url)
        host = parsed.hostname or Path(parsed.path).stem or "site"  # file:// URLs have no host
        cases = [TestCase(path=Path(f"explore-{host.replace('.', '-')}"), title=f"Explore {host}",
                          url=args.url, body=args.goal or "No specific focus: explore the main areas of the site.")]
    else:
        try:
            cases = [c for t in args.target for c in collect_cases(t)]
        except (ValueError, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 2

    session = None if args.no_session or not args.session.is_file() else args.session
    run_dir = args.out / datetime.now().strftime("%Y%m%d-%H%M%S")
    what = "exploration" if args.command == "explore" else f"{len(cases)} test case(s)"
    print(f"Running {what} with {client.provider}:{client.model} → {run_dir}")
    print(f"Session: {session or 'none (logged out)'}\n")

    results = []
    for case in cases:
        print(f"▶ {case.title}")
        case_dir = run_dir / case.slug

        def on_step(step):
            arg_str = ", ".join(f"{k}={v!r}" for k, v in step.args.items())
            print(f"   {step.n:>2}. {step.action}({arg_str}) → {step.result[:100]}")

        def on_bug(bug):
            print(f"   🐞 [{bug.get('severity', '?')}] {bug.get('title', '')}")

        r = run_case(case, case_dir, client, max_steps=args.max_steps,
                     headless=not args.headed, always_vision=args.vision, on_step=on_step,
                     explore=args.command == "explore", session=session, on_bug=on_bug)
        report = write_case_report(r, case_dir)
        results.append(r)
        print(f"   {ICON.get(r.verdict, r.verdict)} · {r.summary[:200]}")
        if r.bugs and args.command == "run":  # explore mode already printed them live
            for b in r.bugs:
                print(f"   🐞 [{b.get('severity', '?')}] {b.get('title', '')}")
        print(f"   report: {report}\n")

    summary = write_run_summary(results, run_dir)
    bugs_md, bugs_csv = write_bug_log(results, run_dir)
    print(f"Summary: {summary}\nBug log: {bugs_md}  ·  {bugs_csv}")
    return 0 if all(r.verdict == "PASS" for r in results) else 1
