"""The HTTP API behind the web UI.

    python -m qa_agent serve          → http://localhost:8000  (API docs at /docs)

Routes only translate HTTP to calls on the store and the run manager; the
logic lives in store.py (history), jobs.py (runs) and agent.py (testing).

The server answers on this computer only. A page on any other website you
visit could otherwise send requests to localhost:8000 and spend your API
credit, so `local_only` refuses requests whose Host or Origin isn't local.
"""

from __future__ import annotations

import csv
import io
import json
import os
import threading
from pathlib import Path
from typing import Callable, Literal, Optional
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from .claude_runner import CLAUDE_PREFIX, MODELS, ClaudeRunner
from .jobs import RunManager, public_bug, public_step
from .llm import PROVIDERS
from .media import LocalMedia
from .splitter import TooManyCases
from .store import Store

LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}
CSV_COLUMNS = ["id", "severity", "source", "title", "run_id", "url", "steps_to_reproduce",
               "expected", "actual", "evidence", "screenshot_url", "created_at"]


# ---------- request bodies (validated by FastAPI before a route runs) ----------

def _check_url(value: str) -> str:
    scheme = urlparse(value).scheme.lower()
    if scheme not in ("http", "https", "file"):
        raise ValueError("must start with http://, https:// or file://")
    return value


class TargetIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=2000)
    rules: str = Field("", max_length=20000)

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        return _check_url(v.strip())


class TargetPatch(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    base_url: Optional[str] = Field(None, min_length=1, max_length=2000)
    rules: Optional[str] = Field(None, max_length=20000)

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: Optional[str]) -> Optional[str]:
        return v if v is None else _check_url(v.strip())


class ConversationIn(BaseModel):
    target_id: int
    title: str = Field("New chat", min_length=1, max_length=200)


class ConversationPatch(BaseModel):
    target_id: int


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    mode: Literal["explore", "run"] = "explore"   # explore: find bugs; run: the text is a test case
    show_browser: Optional[bool] = None            # None: the server's default (--headed)
    # None: the server's default budget. Clamped here so the browser can't ask for a huge,
    # expensive run — each step is one paid model call.
    max_steps: Optional[int] = Field(default=None, ge=1, le=200)
    # Who does the thinking: our model (the server's key) or the tester's own Claude Code on this computer.
    engine: Literal["openrouter", "claude_code"] = "openrouter"
    claude_model: Optional[str] = Field(default=None, max_length=64)   # for claude_code: sonnet, opus, haiku (checked again later)


class RerunIn(BaseModel):
    mode: Literal["explore", "run"]          # the tester chooses: the same text as an exploration or as a test case
    show_browser: Optional[bool] = None       # None: as the original run
    max_steps: Optional[int] = Field(default=None, ge=1, le=200)   # None: as the original run
    engine: Optional[Literal["openrouter", "claude_code"]] = None     # None: as the original run
    claude_model: Optional[str] = Field(default=None, max_length=64)  # None: the original run's Claude model, or sonnet
    text: Optional[str] = Field(default=None, min_length=1, max_length=20000)   # None: the run's own text; else the tester's edit


class IntendedIn(BaseModel):
    note: str = Field("", max_length=1000)   # the tester's "why this is intended", shown to the agent next time


class PlayIn(BaseModel):
    note: str = Field("", max_length=2000)   # what you did while paused and what the agent should do next


class LoginIn(BaseModel):
    login_url: Optional[str] = Field(None, max_length=2000)

    @field_validator("login_url")
    @classmethod
    def _url(cls, v: Optional[str]) -> Optional[str]:
        return v if v is None else _check_url(v.strip())


def _csv_safe(value) -> str:
    """Stop spreadsheet formula injection: a cell starting with = + - @ runs as a formula in Excel.

    Bug titles and evidence quote text from the site under test, which we don't control.
    """
    text = str(value if value is not None else "")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def create_app(store: Store, media: LocalMedia, runs: RunManager, sessions_dir: Path,
               login_fn: Optional[Callable[..., bool]] = None, key_env: Optional[str] = None,
               web_dist: Optional[Path] = None) -> FastAPI:
    app = FastAPI(title="qa-agent", version="0.2")
    login_lock = threading.Lock()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = urlparse("//" + request.headers.get("host", "")).hostname or ""
        if host not in LOCAL_NAMES:  # blocks DNS rebinding: evil.com resolving to 127.0.0.1
            return JSONResponse({"detail": "This server only answers on localhost."}, status_code=403)
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and urlparse(origin).hostname not in LOCAL_NAMES:
            # A form on another website can POST here; browsers always send its Origin.
            return JSONResponse({"detail": "Cross-site requests are not allowed."}, status_code=403)
        return await call_next(request)

    def _get(kind: str, value):
        if value is None:
            raise HTTPException(404, f"{kind} not found")
        return value

    # ---------- status ----------

    def _claude_choice(engine: Optional[str], model: Optional[str]) -> Optional[str]:
        """The Claude model to run with, or None for our own model. Refuses a Claude run that cannot start."""
        if engine != "claude_code":
            return None
        usable, why = runs.claude_status()
        if not usable:
            raise HTTPException(409, why)
        return model or "sonnet"

    @app.get("/api/status")
    def status():
        key_set = bool(key_env and os.environ.get(key_env, "").strip())
        claude_ok, claude_why = runs.claude_status()
        return {"model": runs.model_label, "api_key_set": key_set,
                "engines": {"openrouter": {"available": key_set, "reason": "" if key_set else "No model key is set in .env."},
                            "claude_code": {"available": claude_ok, "reason": claude_why, "models": list(MODELS)}},
                "active_run": runs.active_run, "queued": runs.pending()}

    # ---------- targets ----------

    @app.get("/api/targets")
    def list_targets():
        return [_public_target(t) for t in store.list_targets()]

    @app.post("/api/targets", status_code=201)
    def create_target(body: TargetIn):
        return _public_target(store.create_target(body.name.strip(), body.base_url.strip(), body.rules))

    @app.patch("/api/targets/{target_id}")
    def update_target(target_id: int, body: TargetPatch):
        _get("Target", store.get_target(target_id))
        fields = {k: v.strip() if k != "rules" else v for k, v in body.model_dump(exclude_none=True).items()}
        return _public_target(store.update_target(target_id, **fields))

    @app.post("/api/targets/{target_id}/login")
    def login(target_id: int, body: LoginIn):
        """Opens a visible browser on this computer; you log in (CAPTCHA included) within 5 minutes."""
        target = _get("Target", store.get_target(target_id))
        if login_fn is None:
            raise HTTPException(501, "Login is not available in this server")
        if not login_lock.acquire(blocking=False):
            raise HTTPException(409, "A login window is already open")
        try:
            path = sessions_dir / f"target-{target_id}.json"
            if not login_fn(body.login_url or target["base_url"], path, timeout_s=300):
                raise HTTPException(408, "No login detected: the window was closed or 5 minutes passed")
            return _public_target(store.update_target(target_id, session_path=str(path)))
        finally:
            login_lock.release()

    # ---------- conversations ----------

    @app.get("/api/conversations")
    def list_conversations():
        return store.list_conversations()

    @app.post("/api/conversations", status_code=201)
    def create_conversation(body: ConversationIn):
        _get("Target", store.get_target(body.target_id))
        return store.create_conversation(body.target_id, body.title.strip())

    @app.get("/api/conversations/{conversation_id}")
    def get_conversation(conversation_id: int):
        conv = _get("Conversation", store.get_conversation(conversation_id))
        return {"conversation": conv,
                "target": _public_target(store.get_target(conv["target_id"])),
                "messages": store.list_messages(conversation_id),
                "runs": store.list_runs(conversation_id)}

    @app.patch("/api/conversations/{conversation_id}")
    def patch_conversation(conversation_id: int, body: ConversationPatch):
        """Switch which target the next message in this chat will run against."""
        _get("Conversation", store.get_conversation(conversation_id))
        _get("Target", store.get_target(body.target_id))
        return store.set_conversation_target(conversation_id, body.target_id)

    @app.delete("/api/conversations/{conversation_id}", status_code=204)
    def delete_conversation(conversation_id: int):
        _get("Conversation", store.get_conversation(conversation_id))
        if any(r["status"] in ("queued", "running") for r in store.list_runs(conversation_id)):
            raise HTTPException(409, "A run in this chat is still going. Cancel it first.")
        for run_id in store.delete_conversation(conversation_id):
            media.delete_run(run_id)
        return Response(status_code=204)

    @app.post("/api/conversations/{conversation_id}/messages", status_code=201)
    def send_message(conversation_id: int, body: MessageIn):
        """Save your message and start a run for it (one run per test case if it holds several).
        Watch a run at /api/runs/{id}/events."""
        conv = _get("Conversation", store.get_conversation(conversation_id))
        claude_model = _claude_choice(body.engine, body.claude_model)
        try:
            placed = runs.submit_cases(conversation_id, body.mode, body.text, headed=body.show_browser,
                                       max_steps=body.max_steps, claude_model=claude_model)
        except (TooManyCases, ValueError) as e:
            raise HTTPException(422, str(e))  # before anything is saved: the chat keeps its title and stays empty
        if conv["title"] == "New chat":
            # The first line becomes the title; a test case starts with a Markdown "# Title".
            title = body.text.strip().splitlines()[0].lstrip("# ").strip() or "Untitled chat"
            store.rename_conversation(conversation_id, title[:60])
        if len(placed) > 1:
            store.add_message(conversation_id, "agent",
                              f"Found {len(placed)} test cases. Running them one after another, each with its "
                              f"own verdict and up to {placed[0][0]['max_steps']} steps.")
        messages = [store.add_message(conversation_id, "user", text, run_id=run["id"]) for run, text in placed]
        runs_started = [run for run, _ in placed]
        # `message` and `run` are the first case, as when a send always made exactly one run.
        return {"message": messages[0], "run": runs_started[0], "messages": messages, "runs": runs_started}

    @app.post("/api/runs/{run_id}/rerun", status_code=201)
    def rerun(run_id: int, body: RerunIn):
        """Run an earlier run's text again, in the mode the tester picks, in the same chat.

        It repeats the text, not the page: whatever the first run created still exists. As a test case,
        a text that was never split (it was explored as a whole pasted list) is split into one run per
        case, like a normal send; a text that already is one case ("Case 2 of 5: ...") is not split again.
        """
        old = _get("Run", store.get_run(run_id))
        if old["status"] in ("queued", "running"):
            raise HTTPException(409, "This run hasn't finished yet")
        was_claude = old["model"].startswith(CLAUDE_PREFIX)
        engine = body.engine or ("claude_code" if was_claude else "openrouter")
        claude_model = _claude_choice(engine, body.claude_model or (old["model"][len(CLAUDE_PREFIX):] if was_claude else None))
        goal = body.text if body.text and body.text.strip() else old["goal"]  # the tester may have edited it first
        edited = goal != old["goal"]
        try:
            placed = runs.submit_cases(old["conversation_id"], body.mode, goal,
                                       headed=bool(old["headed"]) if body.show_browser is None else body.show_browser,
                                       max_steps=min(old["max_steps"], 200) if body.max_steps is None else body.max_steps,
                                       rerun_of=run_id, claude_model=claude_model)
        except (TooManyCases, ValueError) as e:
            raise HTTPException(422, str(e))
        kind = "a test case" if body.mode == "run" else "an exploration"
        if len(placed) > 1:
            store.add_message(old["conversation_id"], "agent",
                              f"Found {len(placed)} test cases in run #{run_id}. Running them one after another, "
                              f"each with its own verdict and up to {placed[0][0]['max_steps']} steps.")
        edit_note = " (text edited)" if edited else ""
        messages = [store.add_message(old["conversation_id"], "user", f"↻ Run #{run_id} again as {kind}{edit_note}\n\n{text}",
                                      run_id=run["id"]) for run, text in placed]
        runs_started = [run for run, _ in placed]
        # `message` and `run` are the first one, as when a re-run always made exactly one run.
        return {"message": messages[0], "run": runs_started[0], "messages": messages, "runs": runs_started}

    @app.get("/api/conversations/{conversation_id}/bugs")
    def conversation_bugs(conversation_id: int, severity: Optional[str] = None):
        _get("Conversation", store.get_conversation(conversation_id))
        return [public_bug(b, media) for b in store.list_bugs(conversation_id=conversation_id, severity=severity)]

    @app.delete("/api/conversations/{conversation_id}/bugs", status_code=204)
    def clear_conversation_bugs(conversation_id: int):
        """Wipe the chat's bug log so a new run can produce a clean report."""
        _get("Conversation", store.get_conversation(conversation_id))
        store.clear_bugs(conversation_id)
        return Response(status_code=204)

    @app.get("/api/conversations/{conversation_id}/bugs.csv")
    def conversation_bugs_csv(conversation_id: int):
        _get("Conversation", store.get_conversation(conversation_id))
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for b in store.list_bugs(conversation_id=conversation_id):
            if b["intended_id"] is not None:
                continue   # the tester marked these as intended behaviour: they are not for the bug tracker
            row = public_bug(b, media)
            row["steps_to_reproduce"] = "\n".join(f"{i}. {s}" for i, s in enumerate(row["steps_to_reproduce"], 1))
            writer.writerow({k: _csv_safe(row.get(k)) for k in CSV_COLUMNS})
        return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="chat-{conversation_id}-bugs.csv"'})

    # ---------- intended behaviour (remembered per site) ----------

    @app.post("/api/bugs/{bug_id}/intended")
    def mark_bug_intended(bug_id: int, body: IntendedIn = IntendedIn()):
        """"This is intended": remember it for the bug's whole site. Marking again only changes the note."""
        return public_bug(_get("Bug", store.mark_bug_intended(bug_id, body.note.strip())), media)

    @app.delete("/api/bugs/{bug_id}/intended")
    def unmark_bug_intended(bug_id: int):
        """Take the mark back; bugs the memory had tagged return to the main list."""
        return public_bug(_get("Bug", store.unmark_bug_intended(bug_id)), media)

    @app.get("/api/targets/{target_id}/intended")
    def target_intended(target_id: int):
        _get("Target", store.get_target(target_id))
        return store.list_intended(target_id)

    @app.delete("/api/intended/{intended_id}", status_code=204)
    def delete_intended(intended_id: int):
        _get("Intended item", store.get_intended(intended_id))
        store.delete_intended(intended_id)
        return Response(status_code=204)

    # ---------- runs ----------

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: int):
        run = _get("Run", store.get_run(run_id))
        return {"run": {**run, "paused": runs.is_paused(run_id)},
                "steps": [public_step(s, media) for s in store.list_steps(run_id)],
                "bugs": [public_bug(b, media) for b in store.list_bugs(run_id=run_id)]}

    @app.post("/api/runs/{run_id}/cancel")
    def cancel_run(run_id: int):
        _get("Run", store.get_run(run_id))
        if not runs.cancel(run_id):
            raise HTTPException(409, "This run has already finished")
        if store.get_run(run_id)["status"] == "cancelled":  # it was still queued: done already
            return {"cancelling": False, "note": "Cancelled."}
        return {"cancelling": True, "note": "Stops after the current step."}

    @app.post("/api/runs/{run_id}/pause")
    def pause_run(run_id: int):
        _get("Run", store.get_run(run_id))
        if not runs.pause(run_id):
            raise HTTPException(409, "Only a running run can be paused")
        return {"pausing": True, "note": "Holds after the current step."}

    @app.post("/api/runs/{run_id}/play")
    def play_run(run_id: int, body: Optional[PlayIn] = None):
        _get("Run", store.get_run(run_id))
        if not runs.play(run_id, body.note if body else ""):
            raise HTTPException(409, "This run is not paused")
        return {"playing": True}

    @app.get("/api/runs/{run_id}/events")
    def run_events(run_id: int, request: Request):
        """Server-Sent Events: step, bug, status, message, then done.

        The browser's EventSource reconnects by itself and sends Last-Event-ID,
        so a dropped connection resumes where it left off instead of replaying.
        """
        _get("Run", store.get_run(run_id))
        try:
            after = int(request.headers.get("last-event-id", "-1")) + 1
        except ValueError:
            after = 0

        def stream():
            for i, ev in runs.follow(run_id, after=max(after, 0)):
                if ev is None:
                    yield ": keep-alive\n\n"
                    continue
                yield f"id: {i}\nevent: {ev['type']}\ndata: {json.dumps(ev['data'], ensure_ascii=False)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---------- screenshots ----------

    @app.get("/api/media/{run_id}/{name}")
    def get_media(run_id: int, name: str):
        path = media.resolve(run_id, name)
        if path is None:
            raise HTTPException(404, "File not found")
        return FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})

    # ---------- the built web UI (step 3) ----------

    if web_dist and (web_dist / "index.html").is_file():
        from fastapi.staticfiles import StaticFiles
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")

    return app


def _public_target(t: Optional[dict]) -> Optional[dict]:
    """Targets as the UI sees them: whether a login is saved, never the session file's path."""
    if t is None:
        return None
    path = t.get("session_path")
    return {k: v for k, v in t.items() if k != "session_path"} | {
        "logged_in": bool(path and Path(path).is_file())}


def serve(data_dir: Path, provider: str, model: Optional[str], max_steps: int, headed: bool,
          port: int = 8000) -> None:
    import uvicorn

    from .browser import record_session
    from .llm import LLMClient

    store = Store(data_dir / "qa.db")
    interrupted = store.mark_interrupted_runs()
    if interrupted:
        print(f"Marked {interrupted} unfinished run(s) from the last session as stopped.")
    media = LocalMedia(data_dir / "runs")
    label = f"{provider}:{model or PROVIDERS[provider].default_model}"
    runs = RunManager(store, media, lambda: LLMClient.from_env(provider, model), label,
                      max_steps=max_steps, headed_default=headed, claude_runner=ClaudeRunner(data_dir))
    # Absolute, so a login saved now means the same thing to a program started from another folder.
    app = create_app(store, media, runs, sessions_dir=data_dir.resolve() / "sessions", login_fn=record_session,
                     key_env=PROVIDERS[provider].key_env,
                     web_dist=Path(__file__).resolve().parent.parent / "web" / "dist")
    print(f"qa-agent UI on http://localhost:{port}  ·  model {label}  ·  API docs http://localhost:{port}/docs")
    try:
        # 127.0.0.1 only: the server is unreachable from other computers on your network.
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    finally:
        runs.shutdown()
