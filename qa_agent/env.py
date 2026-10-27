"""Loads API keys and settings from a .env file into environment variables.

The rest of the code only reads os.environ, so it doesn't know or care whether
a value came from .env or from `export` in the shell. Values already set in
the real environment win, so a CI job (or a one-off `export`) can override
the file without editing it.

Supports the simple format only: KEY=value lines, # comments, optional
quotes, optional leading `export `.
"""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(path: Path = Path(".env")) -> list[str]:
    """Set variables from `path` that aren't already set. Returns the names it set."""
    if not path.is_file():
        return []  # no .env is fine: keys may come from the shell instead

    loaded = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not key:
            continue  # not a KEY=value line
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key in os.environ:
            continue  # the real environment wins
        os.environ[key] = value
        loaded.append(key)
    return loaded
