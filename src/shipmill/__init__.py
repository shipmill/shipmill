"""Release lanes driven by a hand-written CHANGELOG"""

import os
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # The CLI from PyPI with nothing installed, pinned to the running release (spec 031): what a
    # hint names when no `shipmill` on PATH is the running one (#223), and what a file init writes
    # names, since anyone may read it
    UVX: str
else:
    # out of the type checker's sight, which would type any name of the package as a str and so
    # pass `from shipmill import <a module that is gone>`
    def __getattr__(name: str) -> str:
        """UVX, read when asked: importing the package reads no metadata, so a skill script's guard
        imports it cheaply, and from a plugin folder that installed no metadata (spec 148)"""
        if name == "UVX":
            return _uvx()
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _uvx() -> str:
    import importlib.metadata

    return f"uvx shipmill=={importlib.metadata.version('shipmill')}"


def cli_command(path: str | None = None, prefix: str = sys.prefix) -> str:
    """How a hint tells a person to run the CLI (#236).

    A bare `shipmill` when a folder on PATH (`path`, by default $PATH) outside the running
    interpreter's environment holds a `shipmill` that resolves into it: a `uv tool install
    shipmill` links one into uv's tool folder. The uvx form otherwise. A folder inside the
    environment is skipped, since uvx and `uv run` put the environment's own bin there for the
    run only: the person reading the hint has no such folder on their PATH.
    """
    own = Path(prefix).resolve()
    searched = path if path is not None else os.environ.get("PATH", "")
    outside = [d for d in searched.split(os.pathsep) if d and not Path(d).resolve().is_relative_to(own)]
    found = shutil.which("shipmill", path=os.pathsep.join(outside))
    if found is not None and Path(found).resolve().is_relative_to(own):
        return "shipmill"
    return _uvx()
