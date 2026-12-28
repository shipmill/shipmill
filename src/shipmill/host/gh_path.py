"""The gh on this host: the one on PATH, and the one behind the session's own helper (spec 004)"""

import os
import shutil
from collections.abc import Mapping
from pathlib import Path

from shipmill.domain.errors import ShipmillError

_INSTALL_GH = "install GitHub's CLI, https://cli.github.com"
GH_MISSING = f"gh not found on PATH; {_INSTALL_GH}"


def find_gh(environ: Mapping[str, str], gh: str = "gh") -> Path:
    """gh's path: a bare name looked up on environ's PATH (none without PATH), a path checked
    as given; a refusal naming the fix when there is none (#1000)"""
    found = shutil.which(gh, path=environ.get("PATH", ""))
    if found is not None:
        return Path(found)
    where = f"gh not found at {gh}" if os.path.dirname(gh) else f"{gh} not found on PATH"
    raise ShipmillError(f"{where}; {_INSTALL_GH}")  # GH_MISSING for the default gh


def resolve_gh(folder: Path, path: str) -> Path:
    """The gh on path, skipping the helpers' folder, so the gh helper never runs itself. It
    keeps the path as PATH names it, made absolute, not its symlink's target: Homebrew's gh
    links into a versioned folder that `brew upgrade` deletes mid-session (#1015)"""
    mine = folder.resolve()
    rest = [entry for entry in path.split(os.pathsep) if entry and Path(entry).resolve() != mine]
    found = shutil.which("gh", path=os.pathsep.join(rest))
    if found is None:
        raise ShipmillError("gh not found on PATH; the session's gh helper runs it with the App's token")
    return Path(found).absolute()
