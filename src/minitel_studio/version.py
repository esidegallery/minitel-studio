"""The full version string, ``<pyproject version>+<short commit>``, for ``mts --version`` and the UI.

The commit comes from, in order:

1. a git checkout: ``.git/HEAD`` is read directly. ``git`` itself is never run, because on a Mac
   without Apple's developer tools, running ``git`` opens an "install the tools?" dialog;
2. a ``VERSION`` file in the project folder, holding the commit SHA. The Mac launcher writes it
   after downloading the app as a zip, which has no ``.git`` (``install/mac/run.sh``).

Without either, the version is the bare package version.
"""

import re
from functools import cache
from pathlib import Path

from minitel_studio import __version__

SHORT_SHA = 7
PROJECT_ROOT = Path(__file__).resolve().parents[2]  # src/minitel_studio/version.py -> root
_SHA = re.compile(r"^[0-9a-f]{7,40}$")


def _git_sha(root: Path) -> str | None:
    git = root / ".git"
    if git.is_file():  # a worktree: "gitdir: <path>"
        text = git.read_text(encoding="utf-8").strip()
        if not text.startswith("gitdir:"):
            return None
        git = (root / text.removeprefix("gitdir:").strip()).resolve()
    head_file = git / "HEAD"
    if not head_file.is_file():
        return None
    head = head_file.read_text(encoding="utf-8").strip()
    if not head.startswith("ref:"):
        return head if _SHA.match(head) else None  # detached HEAD
    ref = head.removeprefix("ref:").strip()
    # A worktree keeps its refs in the main repository ("commondir").
    common = git
    if (git / "commondir").is_file():
        common = (git / (git / "commondir").read_text(encoding="utf-8").strip()).resolve()
    for base in (git, common):
        ref_file = base / ref
        if ref_file.is_file():
            sha = ref_file.read_text(encoding="utf-8").strip()
            return sha if _SHA.match(sha) else None
    packed = common / "packed-refs"
    if packed.is_file():
        for line in packed.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1] == ref and _SHA.match(parts[0]):
                return parts[0]
    return None


def _file_sha(root: Path) -> str | None:
    path = root / "VERSION"
    if not path.is_file():
        return None
    sha = path.read_text(encoding="utf-8").strip().lower()
    return sha if _SHA.match(sha) else None


def version_for(root: Path, base: str = __version__) -> str:
    try:
        sha = _git_sha(root) or _file_sha(root)
    except OSError:
        sha = None
    return f"{base}+{sha[:SHORT_SHA]}" if sha else base


@cache
def full_version() -> str:
    return version_for(PROJECT_ROOT)
