"""Tests for the .env loader."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qa_agent.cli import _env_int, _parse
from qa_agent.env import load_dotenv

SAMPLE = """\
# a comment
GEMINI_API_KEY=abc123
export OPENROUTER_API_KEY="sk-or-quoted"
QA_AGENT_MODEL='single quoted'
EMPTY=
not a key value line
"""


class LoadDotenvTest(unittest.TestCase):
    def write(self, text):
        path = Path(tempfile.mkdtemp()) / ".env"
        path.write_text(text, encoding="utf-8")
        return path

    def test_parses_values_comments_quotes_and_export(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            loaded = load_dotenv(self.write(SAMPLE))
            self.assertEqual(os.environ["GEMINI_API_KEY"], "abc123")
            self.assertEqual(os.environ["OPENROUTER_API_KEY"], "sk-or-quoted")
            self.assertEqual(os.environ["QA_AGENT_MODEL"], "single quoted")
            self.assertEqual(os.environ["EMPTY"], "")
            self.assertEqual(loaded, ["GEMINI_API_KEY", "OPENROUTER_API_KEY", "QA_AGENT_MODEL", "EMPTY"])

    def test_real_environment_wins(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "from-shell"}, clear=True):
            load_dotenv(self.write("GEMINI_API_KEY=from-file\n"))
            self.assertEqual(os.environ["GEMINI_API_KEY"], "from-shell")

    def test_missing_file_is_fine(self):
        self.assertEqual(load_dotenv(Path(tempfile.mkdtemp()) / ".env"), [])


class MaxStepsEnvTest(unittest.TestCase):
    def test_env_int_reads_number_or_falls_back(self):
        with mock.patch.dict(os.environ, {"QA_AGENT_MAX_STEPS": "80"}, clear=True):
            self.assertEqual(_env_int("QA_AGENT_MAX_STEPS", 40), 80)
        with mock.patch.dict(os.environ, {"QA_AGENT_MAX_STEPS": "nope"}, clear=True):
            self.assertEqual(_env_int("QA_AGENT_MAX_STEPS", 40), 40)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(_env_int("QA_AGENT_MAX_STEPS", 40), 40)

    def test_serve_default_max_steps_comes_from_env(self):
        with mock.patch.dict(os.environ, {"QA_AGENT_MAX_STEPS": "80"}, clear=True):
            self.assertEqual(_parse(["serve"]).max_steps, 80)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(_parse(["serve"]).max_steps, 40)
        with mock.patch.dict(os.environ, {"QA_AGENT_MAX_STEPS": "80"}, clear=True):
            self.assertEqual(_parse(["serve", "--max-steps", "20"]).max_steps, 20)


if __name__ == "__main__":
    unittest.main()
