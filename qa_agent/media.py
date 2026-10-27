"""Where screenshots live, behind one small interface.

The database never stores a file path or a URL, only a reference like
"local:12/step_04.jpg". This class turns references into files and links.
Today that's a folder on this machine. A cloud version (S3, R2, ImageKit)
would implement the same four methods, upload in `put`, and return a
short-lived signed link from `url`, without the rest of the app changing.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Optional

PREFIX = "local:"
# A run folder holds flat files with simple names; anything else is refused.
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")


class LocalMedia:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def run_dir(self, run_id: int) -> Path:
        """The folder the browser writes this run's screenshots and reports into."""
        return self.root / str(int(run_id))

    def put(self, run_id: int, path: Path) -> str:
        """Register a file the run wrote and return its reference.

        Locally the file is already in place; a cloud version would upload it here.
        """
        path = Path(path)
        if path.resolve().parent != self.run_dir(run_id).resolve():
            raise ValueError(f"{path} is not in run {run_id}'s folder")
        return f"{PREFIX}{int(run_id)}/{path.name}"

    def resolve(self, run_id: int, name: str) -> Optional[Path]:
        """The file for a name requested over HTTP, or None if it is unsafe or missing.

        The name check blocks "../../.env"-style requests; the resolve check is a
        second guard in case a symlink points outside the folder.
        """
        if not _SAFE_NAME.match(name) or ".." in name:
            return None
        path = (self.run_dir(run_id) / name).resolve()
        if path.parent != self.run_dir(run_id).resolve() or not path.is_file():
            return None
        return path

    def url(self, ref: Optional[str]) -> Optional[str]:
        """The link the UI uses to show a screenshot."""
        if not ref or not ref.startswith(PREFIX):
            return None
        run_id, _, name = ref[len(PREFIX):].partition("/")
        return f"/api/media/{run_id}/{name}"

    def delete_run(self, run_id: int) -> None:
        shutil.rmtree(self.run_dir(run_id), ignore_errors=True)
