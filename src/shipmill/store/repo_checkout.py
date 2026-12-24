"""The checkout a command runs in and the GitHub repo its origin names, each refused with its fix"""

import re
from collections.abc import Mapping
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.gitrepo import Git
from shipmill.store import checkout


def top_of(root: Path, env: Mapping[str, str], command: str) -> tuple[Path, Git]:
    """S-008-9: the checkout's top folder, before any other read; command is the one a refusal names"""
    git = Git(root)
    git.env.update(env)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ShipmillError(
            f"{root} is not a git checkout; run {command} in a checkout of the repo, or pass --repo PATH"
        )
    top = Path(git.run("rev-parse", "--show-toplevel").strip())
    found = Git(top)
    found.env.update(env)
    return top, found


def repo_of(top: Path, git: Git, given: str | None, command: str) -> str:
    """The repo the checkout's origin names, or given, checked against it"""
    if given is None:
        found = checkout.origin(top)
        if found is None:
            raise ShipmillError(f"{top}'s origin isn't a GitHub repo; name the repo, such as owner/name")
        return found
    repo = str(RepoName(given))
    origin = git.run("remote", "get-url", "origin").strip()
    if not re.search(rf"[:/]{re.escape(repo)}(\.git)?/?$", origin, re.IGNORECASE):
        raise ShipmillError(f"{git.root}'s origin is {origin}, not {repo}", f"run {command} in a checkout of {repo}")
    return repo
