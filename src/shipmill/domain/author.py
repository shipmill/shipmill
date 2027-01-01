"""Spec 166 section 4: who wrote an item or a marker, lifted from `model.py` with the codec,
since a parsed marker's spot names its text's author. `model.py` imports both back. Build 3
(S-3): `app_of`, the login rule that tells the App's login from a person's.
"""

import contextlib
import contextvars
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN


class Association(StrEnum):
    """An author's association with the repo, as GitHub's `authorAssociation` gives it"""

    OWNER = "OWNER"
    MEMBER = "MEMBER"
    COLLABORATOR = "COLLABORATOR"
    CONTRIBUTOR = "CONTRIBUTOR"
    FIRST_TIME_CONTRIBUTOR = "FIRST_TIME_CONTRIBUTOR"
    FIRST_TIMER = "FIRST_TIMER"
    MANNEQUIN = "MANNEQUIN"
    NONE = "NONE"


@dataclass(frozen=True, slots=True)
class Author:
    """Who wrote an item or a marker: a login as GitHub spells it (`ghost` for a deleted
    account, a Bot's with `[bot]`), its association, and whether GitHub gave it as a Bot (its
    `__typename`: a User named like a Bot is none, D-267). Whether it is trusted is the reader's
    rule (D-16), never a fact"""

    login: str
    association: Association
    bot: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.login, str) or LOGIN.fullmatch(self.login) is None:
            raise ShipmillError(f"{self.login!r} is no GitHub login")
        if not isinstance(self.association, Association):
            raise ShipmillError(f"{self.association!r} is no author association")
        if not isinstance(self.bot, bool):
            raise ShipmillError(f"whether {self.login} is a Bot is true or false, got {self.bot!r}")


TRUSTED = frozenset({Association.OWNER, Association.MEMBER, Association.COLLABORATOR})  # D-16
"""The associations D-16 trusts as they read, whichever token reads them"""

ASKED = frozenset({Association.NONE, Association.CONTRIBUTOR})  # D-223
"""The associations a token may read for a person with write access whose organization
membership is private (#3299): only these are asked of the repo's permission read"""

WRITE = frozenset({"admin", "maintain", "write"})  # D-223
"""The repo permissions that trust an author whose association reads as an outsider"""

Permission = Callable[[str], str | None]
"""A login's permission on the run's repo (`admin`, `maintain`, `write`, `triage`, `read` or
`none`), or None when it couldn't be read: the read fails closed"""


def unread(login: str) -> None:
    """No permission read: where a reader runs with no repo to ask (a test, a read from a cache
    alone), an association that reads as an outsider stays untrusted, as before D-223"""
    return None


class _Run:
    """The permission reads of the runs in progress, process-wide as `gh_call`'s place is, so a
    reader's pool threads read them too: the newest entered answers, `unread` outside any run.
    Each run leaves by its own entry, so runs nested or on other threads (a moved script's main
    called in the watch's process) leave in any order and none is left behind"""

    lock = threading.Lock()
    entered: list[tuple[object, Permission]] = []

    @classmethod
    def current(cls) -> Permission:
        with cls.lock:
            return cls.entered[-1][1] if cls.entered else unread


def current() -> Permission:
    """The permission read the newest run entered, `unread` outside any run"""
    return _Run.current()


@contextlib.contextmanager
def permissions(permission: Permission) -> Iterator[None]:
    """While the block runs, every trust read given no permission of its own asks permission:
    a run that reads one repo enters it once with that repo's read (`forge.permission`), so the
    read is made once per author per run (G-15)"""
    mine = (object(), permission)
    with _Run.lock:
        _Run.entered.append(mine)
    try:
        yield
    finally:
        with _Run.lock:
            _Run.entered.remove(mine)


_JUDGED: contextvars.ContextVar[str | None] = contextvars.ContextVar("judged", default=None)
"""The repo whose items this thread's reader judges, where it names one (`judging`)"""


@contextlib.contextmanager
def judging(repo: str) -> Iterator[None]:
    """D-223: while the block runs, this thread's trust reads judge repo's items: the run's read
    answers only when it reads repo, and any other repo's read is `unread`, so an author is never
    trusted by another repo's permission and the association alone decides (upstream.py reading
    a listed repo inside the home repo's run). A context variable, so the triage and intake reads
    on other threads go on reading the run's own repo; a pool started inside the block starts
    without it and must not judge another repo's items"""
    token = _JUDGED.set(repo)
    try:
        yield
    finally:
        _JUDGED.reset(token)


def run_read() -> Permission:
    """The read a trust read given no permission asks: the run's, unless this thread judges
    another repo's items (`judging`) than the run's read reads, or a read that names no repo"""
    read = _Run.current()
    judged = _JUDGED.get()
    if judged is None:
        return read
    reads = getattr(read, "repo", None)
    return read if isinstance(reads, str) and reads.casefold() == judged.casefold() else unread


def trusted(association: str, login: str | None, bot: bool = False, permission: Permission | None = None) -> bool:
    """D-16 as D-223 refines it: an OWNER, MEMBER or COLLABORATOR, or, only where the association
    reads NONE or CONTRIBUTOR, a person the repo gives write, maintain or admin, so one author
    reads alike whichever token asks (#3299). A bot, a deleted account (`ghost`) and a login that
    is none are never asked; permission is the read, the run's (`permissions`) when None. Whether
    the App or a bot is trusted beside this stays the caller's rule (D-267, D-62)"""
    if association in TRUSTED:
        return True
    if association not in ASKED or bot or not isinstance(login, str) or LOGIN.fullmatch(login) is None:
        return False
    if login.casefold() == "ghost" or login.casefold().endswith("[bot]"):
        return False
    read = run_read() if permission is None else permission
    return read(login) in WRITE


def app_of(bot_login: str | None) -> str | None:
    """The App's login where the --bot-login names one (`<slug>[bot]`, D-62); None where shipmill
    writes as a person, the maintainer's own account. S-3: lifted from `readings.py`, which imports
    it back"""
    return bot_login if bot_login is not None and bot_login.lower().endswith("[bot]") else None
