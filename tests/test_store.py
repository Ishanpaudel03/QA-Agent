import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from qa_agent.store import MIGRATIONS, Store, title_key, url_path_key


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "data" / "qa.db"
        self.store = Store(self.path)
        self.target = self.store.create_target("Staging", "https://staging.example.com", rules="Test cards only")
        self.chat = self.store.create_conversation(self.target["id"], "Invoices")

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self):
        return self.store.create_run(self.chat["id"], "explore", "test invoices", "openrouter:x")

    def test_migrations_apply_once_and_reopen_keeps_data(self):
        again = Store(self.path)  # opening an existing file must not re-run migrations
        self.assertEqual(again.get_target(self.target["id"])["rules"], "Test cards only")
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(MIGRATIONS))

    def test_an_old_database_is_upgraded_in_place(self):
        old = Path(self.tmp.name) / "old.db"
        with sqlite3.connect(old) as db:  # a file made before migration 2 existed
            db.executescript(MIGRATIONS[0])
            db.execute("PRAGMA user_version = 1")
            db.execute("INSERT INTO targets (name, base_url, created_at) VALUES ('Old', 'https://x', 'now')")
        store = Store(old)
        self.assertEqual(store.list_targets()[0]["name"], "Old")
        chat = store.create_conversation(1, "c")
        self.assertEqual(store.create_run(chat["id"], "explore", "g", "m", headed=True)["headed"], 1)

    def test_steps_made_before_timing_existed_read_back_as_zero(self):
        old = Path(self.tmp.name) / "before-timing.db"
        with sqlite3.connect(old) as db:  # a database from before migration 4
            for script in MIGRATIONS[:3]:
                db.executescript(script)
            db.execute("PRAGMA user_version = 3")
            db.execute("INSERT INTO targets (name, base_url, created_at) VALUES ('Old', 'https://x', 'now')")
            db.execute("INSERT INTO conversations (target_id, title, created_at, updated_at) VALUES (1, 'c', 'now', 'now')")
            db.execute("INSERT INTO runs (conversation_id, mode, goal, model, created_at) VALUES (1, 'explore', 'g', 'm', 'now')")
            db.execute("INSERT INTO steps (run_id, n, action, created_at) VALUES (1, 1, 'click', 'now')")
        step = Store(old).list_steps(1)[0]
        self.assertEqual((step["model_ms"], step["act_ms"], step["prompt_tokens"], step["retries"], step["retry_s"]),
                         (0, 0, 0, 0, 0))

    def test_runs_made_before_run_timing_existed_read_back_as_zero(self):
        old = Path(self.tmp.name) / "before-run-timing.db"
        with sqlite3.connect(old) as db:  # a database from before migration 5
            for script in MIGRATIONS[:4]:
                db.executescript(script)
            db.execute("PRAGMA user_version = 4")
            db.execute("INSERT INTO targets (name, base_url, created_at) VALUES ('Old', 'https://x', 'now')")
            db.execute("INSERT INTO conversations (target_id, title, created_at, updated_at) VALUES (1, 'c', 'now', 'now')")
            db.execute("INSERT INTO runs (conversation_id, mode, goal, model, created_at) VALUES (1, 'explore', 'g', 'm', 'now')")
        store = Store(old)
        run = store.get_run(1)
        self.assertEqual((run["startup_ms"], run["finish_ms"], run["closing_ms"]), (0, 0, 0))
        updated = store.update_run(1, startup_ms=15000, finish_ms=6000, closing_ms=12000)
        self.assertEqual((updated["startup_ms"], updated["finish_ms"], updated["closing_ms"]), (15000, 6000, 12000))

    def test_runs_made_before_the_startup_split_have_zero_parts(self):
        old = Path(self.tmp.name) / "before-split.db"
        with sqlite3.connect(old) as db:  # a database from before migration 7
            for script in MIGRATIONS[:6]:
                db.executescript(script)
            db.execute("PRAGMA user_version = 6")
            db.execute("INSERT INTO targets (name, base_url, created_at) VALUES ('Old', 'https://x', 'now')")
            db.execute("INSERT INTO conversations (target_id, title, created_at, updated_at) VALUES (1, 'c', 'now', 'now')")
            db.execute("INSERT INTO runs (conversation_id, mode, goal, model, created_at) VALUES (1, 'explore', 'g', 'm', 'now')")
        store = Store(old)
        self.assertEqual((store.get_run(1)["launch_ms"], store.get_run(1)["first_page_ms"]), (0, 0))
        updated = store.update_run(1, startup_ms=14000, launch_ms=1200, first_page_ms=11000)
        self.assertEqual((updated["launch_ms"], updated["first_page_ms"]), (1200, 11000))

    def test_runs_made_before_run_again_existed_have_no_original(self):
        old = Path(self.tmp.name) / "before-rerun.db"
        with sqlite3.connect(old) as db:  # a database from before migration 6
            for script in MIGRATIONS[:5]:
                db.executescript(script)
            db.execute("PRAGMA user_version = 5")
            db.execute("INSERT INTO targets (name, base_url, created_at) VALUES ('Old', 'https://x', 'now')")
            db.execute("INSERT INTO conversations (target_id, title, created_at, updated_at) VALUES (1, 'c', 'now', 'now')")
            db.execute("INSERT INTO runs (conversation_id, mode, goal, model, created_at) VALUES (1, 'explore', 'g', 'm', 'now')")
        store = Store(old)
        self.assertIsNone(store.get_run(1)["rerun_of"])
        again = store.create_run(1, "run", "g", "m", rerun_of=1)
        self.assertEqual(again["rerun_of"], 1)
        self.assertIsNone(store.create_run(1, "run", "g", "m")["rerun_of"])  # an ordinary run stays NULL

    def test_step_timing_round_trips(self):
        run = self._run()
        self.store.add_step(run["id"], 1, "click", {"element_id": 4}, "Clicked [4]", model_ms=3200, act_ms=1900,
                            prompt_tokens=12400, retries=2, retry_s=7.5)
        step = self.store.list_steps(run["id"])[0]
        self.assertEqual((step["model_ms"], step["act_ms"], step["prompt_tokens"], step["retries"], step["retry_s"]),
                         (3200, 1900, 12400, 2, 7.5))

    def test_messages_keep_order_and_bump_the_chat(self):
        first = self.store.add_message(self.chat["id"], "user", "test the invoices page")
        self.store.add_message(self.chat["id"], "agent", "Found 2 bugs.")
        msgs = self.store.list_messages(self.chat["id"])
        self.assertEqual([m["role"] for m in msgs], ["user", "agent"])
        self.assertEqual(self.store.get_conversation(self.chat["id"])["updated_at"] >= first["created_at"], True)

    def test_set_conversation_target_switches_site(self):
        other = self.store.create_target("Prod", "https://prod.example.com")
        updated = self.store.set_conversation_target(self.chat["id"], other["id"])
        self.assertEqual(updated["target_id"], other["id"])
        chats = {c["title"]: c for c in self.store.list_conversations()}
        self.assertEqual(chats["Invoices"]["target_name"], "Prod")

    def test_foreign_keys_are_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.add_message(9999, "user", "orphan")

    def test_check_constraints_reject_bad_values(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.add_message(self.chat["id"], "robot", "bad role")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.create_run(self.chat["id"], "fly", "goal", "m")

    def test_update_run_allows_only_known_fields(self):
        run = self._run()
        updated = self.store.update_run(run["id"], status="done", verdict="FAIL", input_tokens=1200)
        self.assertEqual((updated["status"], updated["verdict"], updated["input_tokens"]), ("done", "FAIL", 1200))
        with self.assertRaises(ValueError):
            self.store.update_run(run["id"], **{"goal = 'x'; --": 1})  # a column name is never taken from input

    def test_values_with_sql_are_stored_as_plain_text(self):
        title = "Robert'); DROP TABLE bugs;--"
        self.store.update_target(self.target["id"], name=title)
        self.assertEqual(self.store.get_target(self.target["id"])["name"], title)
        self.assertEqual(self.store.list_bugs(), [])  # the table still exists

    def test_steps_round_trip_json_args(self):
        run = self._run()
        self.store.add_step(run["id"], 2, "type", {"element_id": 7, "text": "−25"}, "Typed into [7]")
        self.store.add_step(run["id"], 1, "click", {"element_id": 4}, "Clicked [4]", thought="open invoice")
        steps = self.store.list_steps(run["id"])
        self.assertEqual([s["n"] for s in steps], [1, 2])
        self.assertEqual(steps[1]["args"], {"element_id": 7, "text": "−25"})

    def test_bugs_sorted_by_severity_and_filtered(self):
        run = self._run()
        self.store.add_bug(run["id"], {"title": "Tax label", "severity": "minor"})
        self.store.add_bug(run["id"], {"title": "Credit applied twice", "severity": "critical",
                                       "steps_to_reproduce": ["Open invoice", "Double-click Apply"]})
        self.store.add_bug(run["id"], {"title": "HTTP 500", "severity": "major"}, source="auto")
        bugs = self.store.list_bugs(conversation_id=self.chat["id"])
        self.assertEqual([b["title"] for b in bugs], ["Credit applied twice", "HTTP 500", "Tax label"])
        self.assertEqual(bugs[0]["steps_to_reproduce"], ["Open invoice", "Double-click Apply"])
        self.assertEqual([b["title"] for b in self.store.list_bugs(severity="major")], ["HTTP 500"])

    def test_a_step_remembers_what_it_acted_on(self):
        run = self._run()
        self.store.add_step(run["id"], 1, "click", {"element_id": 4}, "Clicked [4]", label='button "More actions"')
        self.store.add_step(run["id"], 2, "scroll", {}, "Scrolled")
        labels = [s["label"] for s in self.store.list_steps(run["id"])]
        self.assertEqual(labels, ['button "More actions"', ""])      # page-wide actions have no label

    def test_a_step_records_whether_the_repeat_guard_spoke_up(self):
        run = self._run()
        self.store.add_step(run["id"], 1, "click", {"element_id": 4}, "Clicked [4]", repeat_warning=2)
        self.store.add_step(run["id"], 2, "scroll", {}, "Scrolled")
        self.assertEqual([s["repeat_warning"] for s in self.store.list_steps(run["id"])], [2, 0])
        with self.assertRaises(Exception):   # only 0, 1 or 2 are allowed
            self.store.add_step(run["id"], 3, "click", {}, "x", repeat_warning=7)

    def test_clear_bugs_removes_chat_bugs_only(self):
        other = self.store.create_conversation(self.target["id"], "Orders")
        run = self._run()
        other_run = self.store.create_run(other["id"], "explore", "go", "fake")
        self.store.add_bug(run["id"], {"title": "A", "severity": "minor"})
        self.store.add_bug(run["id"], {"title": "HTTP 500"}, source="auto")
        self.store.add_bug(other_run["id"], {"title": "Keep me", "severity": "major"})
        self.assertEqual(self.store.clear_bugs(self.chat["id"]), 2)
        self.assertEqual(self.store.list_bugs(conversation_id=self.chat["id"]), [])
        self.assertEqual([b["title"] for b in self.store.list_bugs(conversation_id=other["id"])], ["Keep me"])
        chats = {c["title"]: c for c in self.store.list_conversations()}
        self.assertEqual((chats["Invoices"]["bug_count"], chats["Orders"]["bug_count"]), (0, 1))

    def test_bug_counts_per_chat_in_sidebar_list(self):
        other = self.store.create_conversation(self.target["id"], "Orders")
        run = self._run()
        self.store.add_bug(run["id"], {"title": "A", "severity": "minor"})
        self.store.add_bug(run["id"], {"title": "HTTP 500"}, source="auto")  # not counted: matches the bug log
        chats = {c["title"]: c for c in self.store.list_conversations()}
        self.assertEqual((chats["Invoices"]["bug_count"], chats["Orders"]["bug_count"]), (1, 0))
        self.assertEqual(chats["Orders"]["target_name"], "Staging")
        self.assertEqual(other["target_id"], self.target["id"])

    def test_server_restart_marks_unfinished_runs_as_stopped(self):
        queued, finished = self._run(), self._run()
        self.store.update_run(finished["id"], status="done")
        self.assertEqual(self.store.mark_interrupted_runs(), 1)
        self.assertEqual(self.store.get_run(queued["id"])["status"], "error")
        self.assertEqual(self.store.get_run(finished["id"])["status"], "done")

    def test_deleting_a_chat_removes_its_runs_steps_and_bugs(self):
        run = self._run()
        self.store.add_step(run["id"], 1, "click", {}, "ok")
        self.store.add_bug(run["id"], {"title": "A"})
        with sqlite3.connect(self.path) as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("DELETE FROM conversations WHERE id = ?", (self.chat["id"],))
        self.assertIsNone(self.store.get_run(run["id"]))
        self.assertEqual(self.store.list_bugs(), [])



class LoginFileTest(unittest.TestCase):
    """Run 116: the target's saved login was stored as "data/sessions/target-1.json", relative to the server's folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.data = self.root / "data"
        (self.data / "sessions").mkdir(parents=True)
        (self.data / "sessions" / "target-1.json").write_text("{}")
        self.store = Store(self.data / "qa.db")
        self.addCleanup(self.tmp.cleanup)

    def target(self, session_path):
        return {"id": 1, "session_path": session_path}

    def test_a_target_without_a_saved_login_has_none(self):
        self.assertIsNone(self.store.login_file(self.target(None)))
        self.assertIsNone(self.store.login_file(self.target("")))

    def test_an_absolute_path_is_used_as_it_is(self):
        path = self.data / "sessions" / "target-1.json"
        self.assertEqual(self.store.login_file(self.target(str(path))), path)

    def test_a_relative_path_is_found_even_from_another_working_folder(self):
        elsewhere = self.data / "claude-cwd"   # where the MCP server started by Claude Code runs
        elsewhere.mkdir()
        here = os.getcwd()
        os.chdir(elsewhere)
        self.addCleanup(os.chdir, here)
        self.assertFalse(Path("data/sessions/target-1.json").is_file(), "the stored path means nothing from here")
        found = self.store.login_file(self.target("data/sessions/target-1.json"))
        self.assertEqual(found, self.data / "sessions" / "target-1.json")

    def test_a_missing_file_is_none_not_a_path_to_nowhere(self):
        self.assertIsNone(self.store.login_file(self.target("data/sessions/target-9.json")))


class IntendedTest(unittest.TestCase):
    """"This is intended": remembered per site, so a brand-new chat on the same site still knows."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "data" / "qa.db")
        self.target = self.store.create_target("Staging", "https://staging.example.com")
        self.chat = self.store.create_conversation(self.target["id"], "Invoices")

    def tearDown(self):
        self.tmp.cleanup()

    def _bug(self, chat=None, **fields):
        chat = chat or self.chat
        run = self.store.create_run(chat["id"], "explore", "go", "fake")
        bug = {"title": "Minus sign dropped", "severity": "minor", "url": "https://staging.example.com/invoices/42?x=1",
               "expected": "reject", "actual": "shows $50.00", **fields}
        return self.store.add_bug(run["id"], bug)

    def test_page_and_title_keys_ignore_ids_query_case_and_punctuation(self):
        self.assertEqual(url_path_key("https://a.com/Invoices/42/?tab=2#top"), "/invoices/{id}")
        self.assertEqual(url_path_key("https://a.com/invoices/fd553d22-b974-4974-8c81-6426f55a75ce"), "/invoices/{id}")
        self.assertEqual(title_key("Minus  sign: dropped!"), title_key("minus sign dropped"))

    def test_marking_remembers_the_bug_for_the_whole_site_and_survives_clearing_the_chat(self):
        bug = self._bug()
        marked = self.store.mark_bug_intended(bug["id"], "validation is planned for v2")
        self.assertIsNotNone(marked["intended_id"])
        (item,) = self.store.list_intended(self.target["id"])
        self.assertEqual((item["title"], item["url_path"], item["note"], item["source_bug_id"]),
                         ("Minus sign dropped", "/invoices/{id}", "validation is planned for v2", bug["id"]))
        self.store.clear_bugs(self.chat["id"])               # clearing a chat's bug log must not wipe the memory
        self.assertEqual(len(self.store.list_intended(self.target["id"])), 1)

    def test_marking_twice_only_updates_the_note(self):
        bug = self._bug()
        self.store.mark_bug_intended(bug["id"], "first")
        self.store.mark_bug_intended(bug["id"], "second")
        (item,) = self.store.list_intended(self.target["id"])
        self.assertEqual(item["note"], "second")

    def test_a_matching_bug_in_a_new_chat_is_saved_but_tagged(self):
        self.store.mark_bug_intended(self._bug()["id"])
        other_chat = self.store.create_conversation(self.target["id"], "Months later")
        again = self._bug(chat=other_chat, title="MINUS sign dropped.",            # same thing, new words and case
                          url="https://staging.example.com/invoices/99")           # same page, another invoice
        self.assertIsNotNone(again["intended_id"])
        self.assertEqual(len(self.store.list_bugs(conversation_id=other_chat["id"])), 1)   # kept, never dropped
        self.assertIsNotNone(self.store.list_intended(self.target["id"])[0]["last_matched_at"])

    def test_a_different_title_or_page_is_not_tagged(self):
        self.store.mark_bug_intended(self._bug()["id"])
        self.assertIsNone(self._bug(title="Total is wrong")["intended_id"])
        self.assertIsNone(self._bug(url="https://staging.example.com/orders/42")["intended_id"])

    def test_another_site_does_not_inherit_the_mark(self):
        self.store.mark_bug_intended(self._bug()["id"])
        other_site = self.store.create_target("Other", "https://other.example.com")
        other_chat = self.store.create_conversation(other_site["id"], "Other chat")
        self.assertIsNone(self._bug(chat=other_chat)["intended_id"])
        self.assertEqual(self.store.list_intended(other_site["id"]), [])

    def test_auto_detected_errors_are_never_tagged(self):
        self.store.mark_bug_intended(self._bug()["id"])
        run = self.store.create_run(self.chat["id"], "explore", "go", "fake")
        auto = self.store.add_bug(run["id"], {"title": "Minus sign dropped", "url": "https://staging.example.com/invoices/1"},
                                  source="auto")
        self.assertIsNone(auto["intended_id"])

    def test_unmarking_releases_every_tagged_bug(self):
        first = self._bug()
        self.store.mark_bug_intended(first["id"])
        second = self._bug()
        self.assertIsNotNone(second["intended_id"])
        released = self.store.unmark_bug_intended(first["id"])
        self.assertIsNone(released["intended_id"])
        self.assertIsNone(self.store.get_bug(second["id"])["intended_id"])
        self.assertEqual(self.store.list_intended(self.target["id"]), [])

    def test_tagged_bugs_leave_the_sidebar_count_and_deleting_the_site_deletes_its_memory(self):
        self.store.mark_bug_intended(self._bug()["id"])
        self.assertEqual({c["title"]: c["bug_count"] for c in self.store.list_conversations()}["Invoices"], 0)
        with self.store._conn() as db:
            db.execute("DELETE FROM targets WHERE id = ?", (self.target["id"],))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM intended").fetchone()[0], 0)

    def test_unknown_bug_ids_are_not_found(self):
        self.assertIsNone(self.store.mark_bug_intended(9999))
        self.assertIsNone(self.store.unmark_bug_intended(9999))
        self.assertFalse(self.store.delete_intended(9999))


if __name__ == "__main__":
    unittest.main()
