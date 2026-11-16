"""Saved history for the web UI: targets, chats, runs, steps and bugs.

Everything lives in one SQLite file (SQLite ships with Python, so no new
dependency). The web server reads from it while the agent writes to it from a
background thread, so each operation opens its own short-lived connection and
the database runs in WAL mode, where readers don't wait for the writer.

Rules kept throughout:
- Values always go in as `?` parameters, never pasted into the SQL text.
- Column names for updates come from fixed allow-lists, never from the caller.
- Schema changes are added to MIGRATIONS, never edited in place.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from .report import SEVERITY_ORDER

# Each entry upgrades the schema by one version. SQLite remembers the last
# applied version in `PRAGMA user_version`, so an old database file is upgraded
# on open instead of being deleted. Append new entries; never edit old ones.
MIGRATIONS = [
    """
    CREATE TABLE targets (
        id           INTEGER PRIMARY KEY,
        name         TEXT NOT NULL,
        base_url     TEXT NOT NULL,
        rules        TEXT NOT NULL DEFAULT '',   -- business rules and limits, given to the agent
        session_path TEXT,                        -- saved login from the "Log in" button
        created_at   TEXT NOT NULL
    );
    CREATE TABLE conversations (
        id         INTEGER PRIMARY KEY,
        target_id  INTEGER NOT NULL REFERENCES targets(id) ON DELETE CASCADE,
        title      TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE runs (
        id              INTEGER PRIMARY KEY,
        conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        mode            TEXT NOT NULL CHECK (mode IN ('explore', 'run')),
        goal            TEXT NOT NULL,
        model           TEXT NOT NULL,
        status          TEXT NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'running', 'done', 'error', 'cancelled')),
        verdict         TEXT,
        summary         TEXT NOT NULL DEFAULT '',
        error           TEXT,
        input_tokens    INTEGER NOT NULL DEFAULT 0,
        output_tokens   INTEGER NOT NULL DEFAULT 0,
        run_dir         TEXT,                     -- where screenshots and reports were written
        created_at      TEXT NOT NULL,
        finished_at     TEXT
    );
    CREATE TABLE messages (
        id              INTEGER PRIMARY KEY,
        conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        role            TEXT NOT NULL CHECK (role IN ('user', 'agent')),
        content         TEXT NOT NULL,
        run_id          INTEGER REFERENCES runs(id) ON DELETE SET NULL,
        created_at      TEXT NOT NULL
    );
    CREATE TABLE steps (
        id         INTEGER PRIMARY KEY,
        run_id     INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        n          INTEGER NOT NULL,
        action     TEXT NOT NULL,
        args       TEXT NOT NULL DEFAULT '{}',    -- JSON
        result     TEXT NOT NULL DEFAULT '',
        thought    TEXT NOT NULL DEFAULT '',
        screenshot TEXT,
        created_at TEXT NOT NULL
    );
    CREATE TABLE bugs (
        id                 INTEGER PRIMARY KEY,
        run_id             INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        source             TEXT NOT NULL DEFAULT 'agent' CHECK (source IN ('agent', 'auto')),
        severity           TEXT NOT NULL DEFAULT 'unrated',
        title              TEXT NOT NULL,
        steps_to_reproduce TEXT NOT NULL DEFAULT '[]',   -- JSON list of strings
        expected           TEXT NOT NULL DEFAULT '',
        actual             TEXT NOT NULL DEFAULT '',
        evidence           TEXT NOT NULL DEFAULT '',
        url                TEXT NOT NULL DEFAULT '',
        screenshot         TEXT,
        created_at         TEXT NOT NULL
    );
    -- The UI's main lookups: a chat's messages and runs, a run's steps and bugs.
    CREATE INDEX idx_messages_conversation ON messages(conversation_id, id);
    CREATE INDEX idx_runs_conversation     ON runs(conversation_id, id);
    CREATE INDEX idx_steps_run             ON steps(run_id, n);
    CREATE INDEX idx_bugs_run              ON bugs(run_id);
    """,
    # 2: each run remembers whether its browser window is visible ("Show browser" in the UI).
    """
    ALTER TABLE runs ADD COLUMN headed INTEGER NOT NULL DEFAULT 0 CHECK (headed IN (0, 1));
    """,
    # 3: each run remembers its step budget (the "Max steps" box in the UI; blank = the server default).
    #    The wide CHECK is just a sanity floor/ceiling; the real user-facing cap is enforced in the API.
    """
    ALTER TABLE runs ADD COLUMN max_steps INTEGER NOT NULL DEFAULT 40 CHECK (max_steps BETWEEN 1 AND 1000);
    """,
    # 4: where each step's time went, so "why was this run slow?" has an answer. Real columns, not JSON,
    #    so a plain SQL query can add them up. Steps recorded before this keep zeros ("not measured").
    """
    ALTER TABLE steps ADD COLUMN model_ms      INTEGER NOT NULL DEFAULT 0;  -- the model call that chose the step
    ALTER TABLE steps ADD COLUMN act_ms        INTEGER NOT NULL DEFAULT 0;  -- browser: action + settle + screenshot + observe
    ALTER TABLE steps ADD COLUMN prompt_tokens INTEGER NOT NULL DEFAULT 0;  -- request size; growth = growing prompt
    ALTER TABLE steps ADD COLUMN retries       INTEGER NOT NULL DEFAULT 0;  -- extra model attempts
    ALTER TABLE steps ADD COLUMN retry_s       REAL    NOT NULL DEFAULT 0;  -- seconds waited between attempts
    """,
    # 5: the time that is not in any step, so a run's parts add up to its whole: browser start, the model's
    #    final answer, and shutting down plus saving. Zero = not measured (older runs).
    """
    ALTER TABLE runs ADD COLUMN startup_ms INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE runs ADD COLUMN finish_ms  INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE runs ADD COLUMN closing_ms INTEGER NOT NULL DEFAULT 0;
    """,
    # 6: the run this one repeats ("Run again"). NULL for an ordinary run. Deliberately not a foreign key:
    #    the old run can disappear with its chat, and the number is still worth showing.
    """
    ALTER TABLE runs ADD COLUMN rerun_of INTEGER;
    """,
    # 7: where the startup time goes (it was 11-24 s per run): starting Chrome vs loading the start page.
    #    startup_ms minus these two is reading the page. Zero = not measured (older runs).
    """
    ALTER TABLE runs ADD COLUMN launch_ms     INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE runs ADD COLUMN first_page_ms INTEGER NOT NULL DEFAULT 0;
    """,
    # 8: what a Claude Code run really cost. input_tokens adds cache reads to fresh input, which overstates
    #    the bill, so the parts are kept apart. Zero = not measured (older runs, and runs on our own loop).
    """
    ALTER TABLE runs ADD COLUMN cost_usd      REAL    NOT NULL DEFAULT 0;
    ALTER TABLE runs ADD COLUMN num_turns     INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE runs ADD COLUMN cache_read    INTEGER NOT NULL DEFAULT 0;  -- input re-read from the prompt cache
    ALTER TABLE runs ADD COLUMN cache_created INTEGER NOT NULL DEFAULT 0;  -- input written to the prompt cache
    """,
    # 9: "this is intended behaviour". One row per thing the tester marked on a bug card, kept per SITE (target),
    #    not per chat, so a new chat months later still knows. bugs.intended_id points at the row for the bug
    #    that was marked and for later bugs the backstop matched; deleting the row clears those links.
    """
    CREATE TABLE intended (
        id              INTEGER PRIMARY KEY,
        target_id       INTEGER NOT NULL REFERENCES targets(id) ON DELETE CASCADE,
        title           TEXT NOT NULL,
        expected        TEXT NOT NULL DEFAULT '',
        actual          TEXT NOT NULL DEFAULT '',
        url_path        TEXT NOT NULL DEFAULT '',   -- the page, as url_path_key() writes it
        note            TEXT NOT NULL DEFAULT '',   -- the tester's "why this is intended"
        source_bug_id   INTEGER,                    -- the bug that was marked (it may be deleted later)
        created_at      TEXT NOT NULL,
        last_matched_at TEXT                        -- the last time a new bug matched this row
    );
    CREATE INDEX idx_intended_target ON intended(target_id, id);
    ALTER TABLE bugs ADD COLUMN intended_id INTEGER REFERENCES intended(id) ON DELETE SET NULL;
    """,
    # 10: what each step acted on (`button "More actions"`), so a run's repeated clicks can be read afterwards;
    #     the step's element id alone says nothing because ids are renumbered on every page.
    """
    ALTER TABLE steps ADD COLUMN label TEXT NOT NULL DEFAULT '';
    """,
    # 11: whether the repeat guard spoke up on a step (0 no, 1 warning, 2 firm), so "did it fire, and did the agent
    #     move on?" can be answered from the database instead of guessed.
    """
    ALTER TABLE steps ADD COLUMN repeat_warning INTEGER NOT NULL DEFAULT 0 CHECK (repeat_warning IN (0, 1, 2));
    """,
]

# The only columns callers may change after creation.
_TARGET_FIELDS = {"name", "base_url", "rules", "session_path"}
_RUN_FIELDS = {"status", "verdict", "summary", "error", "input_tokens", "output_tokens",
               "run_dir", "finished_at", "startup_ms", "finish_ms", "closing_ms", "launch_ms", "first_page_ms",
               "cost_usd", "num_turns", "cache_read", "cache_created"}


_ID_SEGMENT = re.compile(r"^(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$", re.I)


def url_path_key(url: str) -> str:
    """The page a bug was seen on, in a form that is the same across records: no host, query or fragment,
    and numbers or UUIDs in the path become {id}, so /invoices/42 and /invoices/43 are the same page."""
    path = urlparse(url or "").path.rstrip("/").lower()
    return "/".join("{id}" if _ID_SEGMENT.match(part) else part for part in path.split("/"))


def title_key(title: str) -> str:
    """A bug title with case, punctuation and spacing removed, for an exact-but-forgiving comparison."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).split())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _set_clause(fields: dict, allowed: set[str]) -> str:
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"cannot update field(s): {', '.join(sorted(unknown))}")
    return ", ".join(f"{name} = ?" for name in fields)  # names checked above; values stay parameters


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as db:
            db.execute("PRAGMA journal_mode = WAL")  # stored in the file, so set once is enough
            version = db.execute("PRAGMA user_version").fetchone()[0]
            for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
                db.executescript(script)
                db.execute(f"PRAGMA user_version = {number}")  # PRAGMA can't take parameters; number is ours

    @contextmanager
    def _conn(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")  # off by default in SQLite, per connection
        try:
            with db:  # commits on success, rolls back on an exception
                yield db
        finally:
            db.close()

    def _insert(self, table: str, row: dict) -> dict:
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        with self._conn() as db:
            cur = db.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values()))
            return dict(db.execute(f"SELECT * FROM {table} WHERE id = ?", (cur.lastrowid,)).fetchone())

    def _one(self, sql: str, params=()) -> dict | None:
        with self._conn() as db:
            row = db.execute(sql, params).fetchone()
            return dict(row) if row else None

    def _all(self, sql: str, params=()) -> list[dict]:
        with self._conn() as db:
            return [dict(r) for r in db.execute(sql, params)]

    # ---------- targets ----------

    def create_target(self, name: str, base_url: str, rules: str = "", session_path: str | None = None) -> dict:
        return self._insert("targets", {"name": name, "base_url": base_url, "rules": rules,
                                        "session_path": session_path, "created_at": _now()})

    def get_target(self, target_id: int) -> dict | None:
        return self._one("SELECT * FROM targets WHERE id = ?", (target_id,))

    def list_targets(self) -> list[dict]:
        return self._all("SELECT * FROM targets ORDER BY name COLLATE NOCASE")

    def login_file(self, target: dict) -> Path | None:
        """The target's saved login (cookies and storage from "Log in now"), if the file exists.

        Older targets stored it as a RELATIVE path ("data/sessions/target-1.json"), which only means something from
        the folder the server was started in. The MCP server that Claude Code starts runs somewhere else
        (data/claude-cwd), so it looked in the wrong place and opened the browser logged out (run 116).
        Login files always live in <data folder>/sessions, so that folder is tried as well.
        """
        stored = target.get("session_path")
        if not stored:
            return None
        stored = Path(stored)
        for candidate in (stored, self.path.parent / "sessions" / stored.name):
            if candidate.is_file():
                return candidate
        return None

    def update_target(self, target_id: int, **fields) -> dict | None:
        if fields:
            with self._conn() as db:
                db.execute(f"UPDATE targets SET {_set_clause(fields, _TARGET_FIELDS)} WHERE id = ?",
                           [*fields.values(), target_id])
        return self.get_target(target_id)

    # ---------- conversations and messages ----------

    def create_conversation(self, target_id: int, title: str) -> dict:
        now = _now()
        return self._insert("conversations", {"target_id": target_id, "title": title,
                                              "created_at": now, "updated_at": now})

    def get_conversation(self, conversation_id: int) -> dict | None:
        return self._one("SELECT * FROM conversations WHERE id = ?", (conversation_id,))

    def list_conversations(self) -> list[dict]:
        """Newest activity first, with the target's name and the bug count for the sidebar."""
        return self._all("""
            SELECT c.*, t.name AS target_name,
                   (SELECT COUNT(*) FROM bugs b JOIN runs r ON r.id = b.run_id
                     WHERE r.conversation_id = c.id AND b.source = 'agent' AND b.intended_id IS NULL) AS bug_count
              FROM conversations c JOIN targets t ON t.id = c.target_id
             ORDER BY c.updated_at DESC, c.id DESC""")

    def rename_conversation(self, conversation_id: int, title: str) -> dict | None:
        with self._conn() as db:
            db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title, conversation_id))
        return self.get_conversation(conversation_id)

    def set_conversation_target(self, conversation_id: int, target_id: int) -> dict | None:
        """Point this chat at a different target; the next send uses that site's URL/rules/login."""
        with self._conn() as db:
            db.execute("UPDATE conversations SET target_id = ? WHERE id = ?", (target_id, conversation_id))
        return self.get_conversation(conversation_id)

    def delete_conversation(self, conversation_id: int) -> list[int]:
        """Delete a chat with its messages, runs, steps and bugs (cascade).

        Returns the deleted run ids so the caller can remove their screenshot folders.
        """
        with self._conn() as db:
            run_ids = [r[0] for r in db.execute("SELECT id FROM runs WHERE conversation_id = ?",
                                                (conversation_id,))]
            db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        return run_ids

    def add_message(self, conversation_id: int, role: str, content: str, run_id: int | None = None) -> dict:
        msg = self._insert("messages", {"conversation_id": conversation_id, "role": role,
                                        "content": content, "run_id": run_id, "created_at": _now()})
        with self._conn() as db:
            db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (msg["created_at"], conversation_id))
        return msg

    def list_messages(self, conversation_id: int) -> list[dict]:
        return self._all("SELECT * FROM messages WHERE conversation_id = ? ORDER BY id", (conversation_id,))

    # ---------- runs and steps ----------

    def create_run(self, conversation_id: int, mode: str, goal: str, model: str,
                   headed: bool = False, max_steps: int = 40, rerun_of: int | None = None) -> dict:
        return self._insert("runs", {"conversation_id": conversation_id, "mode": mode, "goal": goal,
                                     "model": model, "headed": int(headed), "max_steps": max_steps,
                                     "rerun_of": rerun_of, "created_at": _now()})

    def get_run(self, run_id: int) -> dict | None:
        return self._one("SELECT * FROM runs WHERE id = ?", (run_id,))

    def list_runs(self, conversation_id: int) -> list[dict]:
        return self._all("SELECT * FROM runs WHERE conversation_id = ? ORDER BY id", (conversation_id,))

    def recent_runs(self, limit: int = 10, conversation_id: int | None = None) -> list[dict]:
        """The newest runs (for the MCP server's run list): across all chats, or only one chat's."""
        limit = max(1, min(int(limit), 50))
        if conversation_id is None:
            return self._all("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))
        return self._all("SELECT * FROM runs WHERE conversation_id = ? ORDER BY id DESC LIMIT ?",
                         (int(conversation_id), limit))

    def update_run(self, run_id: int, **fields) -> dict | None:
        if fields:
            with self._conn() as db:
                db.execute(f"UPDATE runs SET {_set_clause(fields, _RUN_FIELDS)} WHERE id = ?",
                           [*fields.values(), run_id])
        return self.get_run(run_id)

    def mark_interrupted_runs(self) -> int:
        """Runs left queued or running by a server that stopped can never finish; say so."""
        with self._conn() as db:
            cur = db.execute(
                "UPDATE runs SET status = 'error', error = 'The server stopped before this run finished.', "
                "finished_at = ? WHERE status IN ('queued', 'running')", (_now(),))
            return cur.rowcount

    def add_step(self, run_id: int, n: int, action: str, args: dict, result: str,
                 thought: str = "", screenshot: str | None = None, model_ms: int = 0, act_ms: int = 0,
                 prompt_tokens: int = 0, retries: int = 0, retry_s: float = 0.0, label: str = "",
                 repeat_warning: int = 0) -> dict:
        step = self._insert("steps", {"run_id": run_id, "n": n, "action": action, "args": json.dumps(args),
                                      "result": result, "thought": thought, "screenshot": screenshot,
                                      "model_ms": model_ms, "act_ms": act_ms, "prompt_tokens": prompt_tokens,
                                      "retries": retries, "retry_s": retry_s, "label": label, "repeat_warning": repeat_warning,
                                      "created_at": _now()})
        step["args"] = args
        return step

    def list_steps(self, run_id: int) -> list[dict]:
        steps = self._all("SELECT * FROM steps WHERE run_id = ? ORDER BY n", (run_id,))
        for s in steps:
            s["args"] = json.loads(s["args"])
        return steps

    # ---------- bugs ----------

    def add_bug(self, run_id: int, bug: dict, source: str = "agent") -> dict:
        """Save one bug as the agent reported it (the shape of report_bug / finish.bugs).

        A bug the agent reports that exactly matches something the tester marked intended on this site is still
        saved, but tagged (`intended_id`), so the UI can file it away quietly and a real regression is never lost.
        """
        intended_id = self._match_intended(run_id, bug.get("title"), bug.get("url")) if source == "agent" else None
        row = self._insert("bugs", {
            "run_id": run_id, "source": source, "intended_id": intended_id,
            "severity": bug.get("severity") or "unrated",
            "title": bug.get("title") or "(untitled)",
            "steps_to_reproduce": json.dumps(bug.get("steps_to_reproduce") or []),
            "expected": bug.get("expected", ""), "actual": bug.get("actual", ""),
            "evidence": bug.get("evidence", ""), "url": bug.get("url", ""),
            "screenshot": bug.get("screenshot"), "created_at": _now(),
        })
        row["steps_to_reproduce"] = bug.get("steps_to_reproduce") or []
        return row

    def list_bugs(self, conversation_id: int | None = None, run_id: int | None = None,
                  severity: str | None = None) -> list[dict]:
        """Bugs for one chat or one run, most severe first, oldest first within a severity."""
        where, params = [], []
        if conversation_id is not None:
            where.append("r.conversation_id = ?")
            params.append(conversation_id)
        if run_id is not None:
            where.append("b.run_id = ?")
            params.append(run_id)
        if severity is not None:
            where.append("b.severity = ?")
            params.append(severity)
        sql = ("SELECT b.*, r.conversation_id FROM bugs b JOIN runs r ON r.id = b.run_id"
               + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY b.id")
        bugs = self._all(sql, params)
        for b in bugs:
            b["steps_to_reproduce"] = json.loads(b["steps_to_reproduce"])
        rank = {s: i for i, s in enumerate(SEVERITY_ORDER)}
        bugs.sort(key=lambda b: rank.get(b["severity"], len(rank)))  # stable: keeps id order within a severity
        return bugs

    # ---------- intended behaviour (per site) ----------

    def get_bug(self, bug_id: int) -> dict | None:
        bug = self._one("SELECT b.*, r.conversation_id FROM bugs b JOIN runs r ON r.id = b.run_id WHERE b.id = ?",
                        (bug_id,))
        if bug:
            bug["steps_to_reproduce"] = json.loads(bug["steps_to_reproduce"])
        return bug

    def _match_intended(self, run_id: int, title: str | None, url: str | None) -> int | None:
        """The intended row this site already has for the same page and the same title, if any."""
        key = (title_key(title or ""), url_path_key(url or ""))
        with self._conn() as db:
            rows = db.execute(
                "SELECT i.id, i.title, i.url_path FROM intended i "
                "JOIN conversations c ON c.target_id = i.target_id JOIN runs r ON r.conversation_id = c.id "
                "WHERE r.id = ?", (run_id,)).fetchall()
            for row in rows:
                if (title_key(row["title"]), row["url_path"]) == key:
                    db.execute("UPDATE intended SET last_matched_at = ? WHERE id = ?", (_now(), row["id"]))
                    return row["id"]
        return None

    def mark_bug_intended(self, bug_id: int, note: str = "") -> dict | None:
        """The tester says this bug is intended behaviour: remember it for the bug's whole site.

        Marking again only updates the note. Returns the bug, or None if it does not exist.
        """
        with self._conn() as db:
            bug = db.execute(
                "SELECT b.*, c.target_id FROM bugs b JOIN runs r ON r.id = b.run_id "
                "JOIN conversations c ON c.id = r.conversation_id WHERE b.id = ?", (bug_id,)).fetchone()
            if bug is None:
                return None
            if bug["intended_id"] is not None:
                db.execute("UPDATE intended SET note = ? WHERE id = ?", (note, bug["intended_id"]))
            else:
                cur = db.execute(
                    "INSERT INTO intended (target_id, title, expected, actual, url_path, note, source_bug_id, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (bug["target_id"], bug["title"], bug["expected"], bug["actual"], url_path_key(bug["url"]),
                     note, bug_id, _now()))
                db.execute("UPDATE bugs SET intended_id = ? WHERE id = ?", (cur.lastrowid, bug_id))
        return self.get_bug(bug_id)

    def unmark_bug_intended(self, bug_id: int) -> dict | None:
        """Take the mark back. The whole memory item goes, so bugs it had tagged show in the main list again."""
        bug = self.get_bug(bug_id)
        if bug and bug["intended_id"] is not None:
            self.delete_intended(bug["intended_id"])
            bug = self.get_bug(bug_id)
        return bug

    def list_intended(self, target_id: int) -> list[dict]:
        """A site's intended items, the most recently useful first (what the agent is told, capped later)."""
        return self._all("SELECT * FROM intended WHERE target_id = ? "
                         "ORDER BY COALESCE(last_matched_at, created_at) DESC, id DESC", (target_id,))

    def get_intended(self, intended_id: int) -> dict | None:
        return self._one("SELECT * FROM intended WHERE id = ?", (intended_id,))

    def delete_intended(self, intended_id: int) -> bool:
        with self._conn() as db:   # bugs.intended_id is ON DELETE SET NULL, so tagged bugs are released
            return db.execute("DELETE FROM intended WHERE id = ?", (intended_id,)).rowcount > 0

    def clear_bugs(self, conversation_id: int) -> int:
        """Delete every bug logged for this chat so the next run starts a clean report."""
        with self._conn() as db:
            cur = db.execute(
                "DELETE FROM bugs WHERE run_id IN (SELECT id FROM runs WHERE conversation_id = ?)",
                (conversation_id,))
            return cur.rowcount
