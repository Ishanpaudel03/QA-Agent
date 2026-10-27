"""Tests for the .env loader."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


if __name__ == "__main__":
    unittest.main()
