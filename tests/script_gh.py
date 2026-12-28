"""v2's readers of GitHub against a gh that answers from a script: the program is the test's, the call path the
real one, with its ledger in the test's folder"""

import os
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.forge.repo_gh import Read, RepoGh


def script_read(root: Path, script: Path) -> Read:
    environ = {**os.environ, "XDG_STATE_HOME": str(script.parent / "host-state")}
    return RepoGh(root, environ=environ, gh=str(script)).read


@dataclass(frozen=True, slots=True)
class ScriptCalls:
    """`release_writes.Calls` over the script, as a workflow's writer makes them"""

    script: Path

    def read(self, *args: str) -> str:
        return self.write(args)

    def write(self, args: Sequence[str], stdin: str | None = None) -> str:
        done = subprocess.run([str(self.script), *args], input=stdin, capture_output=True, text=True, encoding="utf-8")
        if done.returncode != 0:
            raise ShipmillError(f"gh {' '.join(args[:3])} failed: {done.stderr.strip()}")
        return done.stdout
