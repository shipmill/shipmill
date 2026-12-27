"""What `doctor` reads of a library's downstream tests through the maintainer's own gh (spec 032, S-032-15):
the names of its secrets, and each downstream's workflow file"""

import json
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.forge.call_path import call
from shipmill.forge.downstream_app import default_branch
from shipmill.forge.gh_output import status_named
from shipmill.forge.gh_run import budget_folder
from shipmill.policy.downstream import Downstream

SECRET = "SHIPMILL_DOWNSTREAM_KEY"  # the library's repository secret holding the App's private key
RAW = ("api", "-H", "Accept: application/vnd.github.raw")


class GhFailed(ShipmillError):
    """A gh call that exited non-zero; status is the HTTP status gh named, None when it named none"""

    def __init__(self, message: str, status: int | None) -> None:
        super().__init__(message)
        self.status = status


class Unreadable(ShipmillError):
    """The maintainer's login can't read a downstream repository"""


@dataclass(frozen=True, slots=True)
class Found:
    """A downstream's workflow file as doctor read it: the ref read, and its text, None when
    the file isn't on that ref"""

    ref: str
    text: str | None


class Reader(Protocol):
    """What doctor reads through the maintainer's own gh"""

    def secrets(self) -> frozenset[str]:
        """The names of the library's repository secrets; never their values"""
        ...

    def workflow(self, downstream: Downstream) -> Found:
        """The downstream's workflow file on its ref, or its default branch; Unreadable when
        the login can't read the repository"""
        ...


class GhReader:
    """Reader through the maintainer's gh; {owner}/{repo} is the checkout's origin"""

    def __init__(self, root: Path, gh: str = "gh", ledger: Path | None = None) -> None:
        self.root = root
        self.gh = gh
        self.ledger = ledger  # the host's budget folder each call records in (spec 155), None the real one

    def _gh(self, *args: str) -> str:
        """gh's stdout; a failure is a GhFailed quoting its first arguments and stderr"""
        folder = self.ledger
        done = call([self.gh, *args], self.root, folder=budget_folder if folder is None else lambda _: folder)
        if done.returncode != 0:
            raise GhFailed(f"gh {' '.join(args[:4])} failed: {done.stderr.strip()[:500]}", status_named(done.stderr))
        return done.stdout

    def secrets(self) -> frozenset[str]:
        out = self._gh("secret", "list", "--app", "actions", "--json", "name")
        try:
            found = json.loads(out)
        except json.JSONDecodeError:
            raise ShipmillError("gh secret list printed no JSON") from None
        if not isinstance(found, list) or not all(
            isinstance(s, dict) and isinstance(s.get("name"), str) for s in found
        ):
            raise ShipmillError("gh secret list printed something other than a list of names")
        return frozenset(str(s["name"]) for s in found)

    def workflow(self, downstream: Downstream) -> Found:
        d = downstream
        try:
            meta = self._gh("api", f"repos/{d.repo}")
        except GhFailed as exc:
            if exc.status in {403, 404}:
                raise Unreadable(f"your gh login can't read {d.repo}") from None
            raise
        ref = d.ref if d.ref is not None else default_branch(200, meta, f"/repos/{d.repo}")
        path = f"repos/{d.repo}/contents/.github/workflows/{urllib.parse.quote(d.workflow)}"
        query = urllib.parse.urlencode({"ref": ref})
        try:
            text = self._gh(*RAW, f"{path}?{query}")
        except GhFailed as exc:
            if exc.status == 404:
                return Found(ref, None)
            raise
        return Found(ref, text)

    def file(self, repo: str, path: str) -> str | None:
        """One file's text on repo's default branch, and nothing else of repo (a component's
        doctor reads its home's config so, D-53); None on a 404, which GitHub answers both for
        no such file and for a private repo the login can't read"""
        api = f"repos/{repo}/contents/{urllib.parse.quote(path)}"
        try:
            return self._gh(*RAW, api)
        except GhFailed as exc:
            if exc.status == 404:
                return None
            raise
