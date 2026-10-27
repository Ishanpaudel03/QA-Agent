"""Test cases are plain markdown files a human could also follow.

    # Title of the test
    url: https://example.com/login      (or a path relative to this file)

    ## Steps
    1. ...
    ## Expected
    - ...

Only the title and `url:` line are parsed. The whole file is given to the
agent verbatim, so you can add credentials, notes or extra sections freely.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

URL_RE = re.compile(r"^\s*url:\s*(\S+)\s*$", re.IGNORECASE | re.MULTILINE)
TITLE_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)


@dataclass
class TestCase:
    path: Path
    title: str
    url: str
    body: str

    @property
    def slug(self) -> str:
        return self.path.stem


def _resolve_url(raw: str, base: Path) -> str:
    if re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.IGNORECASE):
        return raw
    # A local file, relative to the test case (handy for demo apps and static builds).
    return (base / raw).resolve().as_uri()


def load_case(path: Path) -> TestCase:
    text = path.read_text(encoding="utf-8")
    url_match = URL_RE.search(text)
    if not url_match:
        raise ValueError(f"{path}: missing a 'url: ...' line")
    title_match = TITLE_RE.search(text)
    return TestCase(
        path=path,
        title=title_match.group(1).strip() if title_match else path.stem,
        url=_resolve_url(url_match.group(1), path.parent),
        body=text.strip(),
    )


def collect_cases(target: Path) -> list[TestCase]:
    files = sorted(target.glob("*.md")) if target.is_dir() else [target]
    files = [f for f in files if f.name.lower() != "readme.md"]
    if not files:
        raise ValueError(f"no .md test cases found in {target}")
    return [load_case(f) for f in files]
