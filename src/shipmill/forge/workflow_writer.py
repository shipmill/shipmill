"""The writer of a release workflow's own job (spec 174 section 6). It calls gh with the token its
workflow passes in GH_TOKEN, as it is, where `forge.writer` asks for the App and refuses without one.

**Who may use it:** the commands spec 174 moves, and no other. `tests/test_workflow_writer.py` lists
the modules that import it. A command a session runs writes by `forge.writer.Writer`.

It adds no right. It holds no key, mints nothing and never falls back to the host's gh login: the
token can do what its workflow's `permissions` give it. Outside a workflow's job, and in an agent's
session even inside one, it is refused before any call. It marks no text and checks none for leaks,
so what a command sends by it is shipmill's own wording or text the repository has published"""

import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.origin import GATE_ENV, SESSION_ENV
from shipmill.forge.gh_kind import is_read, unsure
from shipmill.forge.repo_gh import INSTALL
from shipmill.forge.writer import Gh, said, through_forge

TOKEN = "GH_TOKEN"
IN_JOB = "GITHUB_ACTIONS"  # `true` in every job GitHub Actions runs
REPOSITORY = "GITHUB_REPOSITORY"  # the repo whose workflow runs, which its token is for
SESSIONS = (GATE_ENV, SESSION_ENV, "CLAUDECODE")
"""What an agent's session has set: the gate's two, and Claude Code's own in each command it runs"""


def job_repo(command: str, environ: Mapping[str, str]) -> str:
    """The repo whose workflow's job this is; refused anywhere else, in an agent's session, and in a job
    that passes no token"""
    session = next((name for name in SESSIONS if environ.get(name)), None)
    if session is not None:
        raise ShipmillError(
            f"shipmill {command} writes with a workflow's own token, and this is an agent's session ({session} is set)",
            "start the workflow that runs it",
        )
    if environ.get(IN_JOB) != "true" or not environ.get(REPOSITORY):
        raise ShipmillError(
            f"shipmill {command} writes with a workflow's own token, so it runs only in a GitHub Actions job",
            "start the workflow that runs it",
        )
    if not environ.get(TOKEN):
        raise ShipmillError(
            f"shipmill {command} writes with the workflow's own token, and {TOKEN} is not set",
            f"set `{TOKEN}: ${{{{ github.token }}}}` in the step's env",
        )
    return str(RepoName(environ[REPOSITORY]))


class WorkflowWriter:
    """gh for one release command in its workflow's job, on the workflow's own repo. `gh` stands in for
    the call"""

    def __init__(
        self,
        top: Path,
        command: str,
        *,
        environ: Mapping[str, str] = os.environ,
        home: Path | None = None,
        gh: Gh | None = None,
    ) -> None:
        self.repo = job_repo(command, environ)
        self.top = top
        self._command = command
        self._environ = environ
        self._home = home or Path.home()
        self._stands_in = gh
        self._call = gh or self._through_forge

    def ready(self) -> None:
        """Refused when gh isn't on PATH, for a command that pushes before its first call of it"""
        if self._stands_in is None and shutil.which("gh", path=self._environ.get("PATH", "")) is None:
            raise ShipmillError("gh is not on PATH", INSTALL)

    def read(self, *args: str) -> str:
        """gh's output for a read"""
        if not is_read(args):
            raise ValueError(f"gh {' '.join(args[:2])} is a write")
        done = self._call(list(args), self._environ, None)
        if done.returncode != 0:
            raise ShipmillError(f"gh {' '.join(args[:4])} failed: {said(done)}")
        return done.stdout

    def write(self, args: Sequence[str], stdin: str | None = None) -> str:
        """gh's output for one write. A failure is refused, and one after which the write may have landed is
        `Unsettled`"""
        done = self._call(list(args), self._environ, stdin)
        if done.returncode == 0:
            return done.stdout
        what = f"gh {' '.join(args[:4])}"
        if done.returncode < 0 or unsure(["gh", *args], done.returncode, done.stderr):
            raise Unsettled(None, f"{what} failed and may have gone through: {said(done)}", landed=False)
        raise ShipmillError(f"{what} failed: {said(done)}")

    def _through_forge(
        self, args: list[str], env: Mapping[str, str], stdin: str | None
    ) -> subprocess.CompletedProcess[str]:
        return through_forge(args, env, stdin, top=self.top, caller=f"shipmill {self._command}", home=self._home)
