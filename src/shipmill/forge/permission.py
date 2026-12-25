"""D-223 (#3299): an author's permission on a repo, read once per author per run, for the trust
read `domain.author.trusted` makes where an association reads NONE or CONTRIBUTOR.

GitHub computes `authorAssociation` for the token that asks: an organization member whose
membership is private reads MEMBER to an owner's token and NONE to an App installation's. The
repo's permission read (`GET repos/{owner}/{repo}/collaborators/{login}/permission`) answers
alike for both, so a run enters `domain.author.permissions(RepoPermission(repo))` once and every
reader under it asks here. The read fails closed: an error, a refusal, or a value GitHub doesn't
document is None, never a permission, and none is kept anywhere but this run's memory (D-210:
the item cache records no trust verdict).
"""

import contextlib
import json
import subprocess
import threading
from collections.abc import Callable, Iterator

from shipmill.domain import author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN
from shipmill.forge import gh_call

Read = Callable[[list[str]], subprocess.CompletedProcess[str]]

KNOWN = frozenset({"admin", "maintain", "write", "triage", "read", "none"})
"""The permissions GitHub's read documents; any other answer is no permission"""


class RepoPermission:
    """One repo's permission reads for one run: each login asked at most once (G-15), a bot's or
    a login that is none never. `refused` names each login whose read GitHub refused, with its
    HTTP status (403 or 404 when the token may not read collaborators), for `doctor`'s line"""

    def __init__(self, repo: str, read: Read = gh_call.run) -> None:
        """read runs one gh read, as every shipmill read runs (forge.call's budget, the place's
        token and its execute), unless a caller passes its own runner"""
        self.repo = repo
        self.read = read
        self._lock = threading.Lock()
        self._seen: dict[str, str | None] = {}
        self.refused: dict[str, int | None] = {}

    def __call__(self, login: str) -> str | None:
        key = login.casefold()
        with self._lock:
            if key not in self._seen:
                self._seen[key] = self._ask(login)
            return self._seen[key]

    def asked(self) -> int:
        """How many logins this run asked GitHub about"""
        return len(self._seen)

    def _ask(self, login: str) -> str | None:
        """D-223 fails closed: a read that fails is no permission. A defect of shipmill's own is no
        failed read, and is raised"""
        if LOGIN.fullmatch(login) is None or login.casefold().endswith("[bot]") or login.casefold() == "ghost":
            return None
        cmd = ["gh", "api", f"repos/{self.repo}/collaborators/{login}/permission"]
        try:
            proc = self.read(cmd)
        except OSError, subprocess.SubprocessError, ValueError, ShipmillError:
            self.refused[login] = None
            return None
        if proc.returncode != 0:
            status = getattr(proc, "status", None)
            self.refused[login] = status if isinstance(status, int) else None
            return None
        try:
            answer = json.loads(proc.stdout)
        except ValueError:
            return None
        value = answer.get("permission") if isinstance(answer, dict) else None
        return value if isinstance(value, str) and value in KNOWN else None


@contextlib.contextmanager
def reading(repo: str, read: Read = gh_call.run) -> Iterator[RepoPermission]:
    """A run reading repo: while the block runs, every trust read asks repo's permission read,
    once per author (D-223); the block gets the read, whose `refused` it may name. A run entered
    inside a run of the same repo and runner (the triage and intake reads in the watch's process)
    takes that run's read, so no author is asked twice (G-15)"""
    running = author.current()
    if isinstance(running, RepoPermission) and running.repo.casefold() == repo.casefold() and running.read is read:
        yield running
        return
    lookup = RepoPermission(repo, read)
    with author.permissions(lookup):
        yield lookup
