"""Spec 147: `shipmill wait` records that an issue or a pull request waits on another item, in
one call: it checks every rule before any write, links an issue waiting on an issue as `shipmill
link` does (chains.py link, read through its `--json` object), and posts the one hold comment the
`waits-on` pair opens (spec 160, `command_marks`), naming the waited item as GitHub spells its
`nameWithOwner`, so the gate's wait read (`walk.waits_on`), the triage read's holds and what an
item depends on (S-160-23: `triage.pull_depends`, `triage.item_depends`) read it. A pull request that waits takes no
link: GitHub's blocked-by relation holds issues alone, and the pair is its dependency. `--turn` is
a pull request left behind the one ahead of it in the merge order: no link, and a pair with
`turn=yes`, which holds nothing (D9)."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from shipmill import cli_command, command_marks, model
from shipmill.agent_marker import marked
from shipmill.domain.marks.mention import bare_mention
from shipmill.errors import ReleaseError
from shipmill.model import ItemRef, Kind
from shipmill.operations import Code, Done, Refusal, collect

REF = re.compile(r"(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(?P<number>[1-9]\d*)")

LINKED = "linked"
NONE = "none"


@dataclass(frozen=True, slots=True)
class WaitRequest:
    number: int  # the subject, an issue or a pull request of the hub's repo
    on: str  # owner/repo#M as typed
    why: str | None = None
    turn: bool = False
    dry_run: bool = False
    linked: bool = False  # chains.py link's own call: its link ran, so the hold comment alone (#3037)


@dataclass(frozen=True, slots=True)
class Facts:
    """An item as GitHub answers it: its repo as GitHub spells it, its number, whether it is
    open, and whether it is a pull request"""

    repo: str
    number: int
    open: bool
    kind: Kind  # S-153-2

    def __str__(self) -> str:
        return f"{self.repo}#{self.number}"


class WaitHub(Protocol):
    @property
    def repo(self) -> str:
        """The subject's repo, owner/name"""
        ...

    def home(self) -> str | None:
        """The product's home repo when this checkout is a component ([product] home); else None"""
        ...

    def facts(self, repo: str, number: int) -> Facts: ...

    def vet(self, subject: Facts, body: str) -> list[Refusal]:
        """The checks `shipmill gh` would run on the hold before it posts, run before any write:
        LEAK (D-94) when the leak check refuses it"""
        ...

    def link(self, subject: str, on: str) -> str:
        """chains.py link `subject --blocked-by on`: the link's state, "linked", "already
        linked", or "text only"; a refusal raises `Refused` with its code before any write"""
        ...

    def comment(self, subject: Facts, body: str) -> model.Commented:
        """Post body on the subject through shipmill gh's own route for a wait: the comment as
        GitHub's answer gives it, its URL among it (spec 158 section 11)"""
        ...


def _bad(message: str) -> Refusal:
    return Refusal(Code.BAD_ARGUMENTS, f"shipmill wait is refused: {message}", rule="S-147-13")


def _argument_refusals(request: WaitRequest) -> list[Refusal]:
    """The rules the arguments alone break, each independent of the others"""
    found: list[Refusal] = []
    if REF.fullmatch(request.on.strip()) is None:
        found.append(_bad(f"--on {request.on!r} is no owner/repo#M reference"))
    if request.turn and request.why is not None:
        found.append(_bad("--turn posts no reason: give --turn or --why, not both"))
    elif not request.turn and (request.why is None or not request.why.strip()):
        found.append(_bad('--why is empty: say what it waits for, as --why "<what it waits for>"'))
    elif request.why is not None and ("\n" in request.why.strip() or "\r" in request.why):
        found.append(_bad("--why holds several lines; the hold line reads one"))
    login = None if request.why is None else bare_mention(request.why)
    if login is not None:
        found.append(
            Refusal(
                Code.MENTION,
                f"shipmill wait is refused: --why mentions @{login} bare, which emails them for a hold that doesn't "
                f"wait on them (D-61); write the login in a code span: `@{login}`",
            )
        )
    return found


def body(waited: Facts, request: WaitRequest, repo: str) -> str:
    """The hold comment on an item of repo: the waits-on pair naming waited as GitHub spells it,
    with `turn=yes` for --turn (its visible line "Waits its turn on #N.", D9), the reason under it
    for a hold, carried and never read, and the agent marker"""
    pair = command_marks.wait_pair(command_marks.WaitMark(ItemRef(waited.repo, waited.number), request.turn), repo)
    if request.turn:
        return marked(pair)
    why = (request.why or "").strip().rstrip(".")
    return marked(f"{pair}\nWaits for: {why}.")


def run(request: WaitRequest, hub: WaitHub, say: Callable[[str], None]) -> Done:
    """Check every rule, link, and post the hold; print its URL, or with --dry-run the link it
    would write and the comment. Every independent refusal comes in one `Refused`; a cycle,
    which chains.py's walk finds, comes from the link, still before any write"""
    found = _argument_refusals(request)
    parsed = REF.fullmatch(request.on.strip())
    try:
        subject = hub.facts(hub.repo, request.number)
    except ReleaseError:
        collect(*found)  # the arguments' refusals first, when a read of a bad subject fails too
        raise
    if not subject.open:
        found.append(
            Refusal(
                Code.ITEM_CLOSED,
                f"shipmill wait is refused: {subject} is closed, so nothing waits",
                rule="S-108-3",
            )
        )
    if request.turn and subject.kind is not Kind.PULL:
        found.append(_bad(f"--turn is a pull request's merge-order wait, and {subject} is an issue"))
    waited: Facts | None = None
    if parsed is not None:
        repo, number = parsed["repo"], int(parsed["number"])
        home = hub.home()
        if repo.lower() == hub.repo.lower() and number == request.number:
            found.append(
                Refusal(
                    Code.WAITS_ON_ITSELF, f"shipmill wait is refused: {subject} can't wait on itself", rule="S-041-11"
                )
            )
        elif home is not None and repo.lower() != hub.repo.lower():
            report = f'{cli_command()} wait {request.number} --on {hub.repo}#<report> --why "<what it waits for>"'
            found.append(
                Refusal(
                    Code.CROSS_REPO,
                    f"shipmill wait is refused: {repo}#{number} is in another repo than this one ({hub.repo}), a "
                    f"component of {home} ([product] home): an item here waits only on items in the same repo (D-47); "
                    "report the work in this repo as an issue labelled upstream (comments.md, Upstream report), and "
                    "wait on that report",
                    report,
                )
            )
        else:
            waited = hub.facts(repo, number)
            if not waited.open:
                found.append(
                    Refusal(
                        Code.WAITED_CLOSED,
                        f"shipmill wait is refused: {waited} is closed, so its closing would never wake {subject}",
                    )
                )
    comment = None if waited is None else body(waited, request, subject.repo)
    if waited is not None and comment is not None:  # the hold's leak check, before the link writes anything
        found.extend(hub.vet(subject, comment))
    collect(*found)
    if waited is None or comment is None:  # collect raised for every --on that names no item to read
        raise ReleaseError(f"shipmill wait read no item for --on {request.on!r}")
    # S-017-9: an issue on a pull request takes no link; S-160-23: a pull request's link is the
    # waits-on pair this posts, which GitHub's blocked-by relation (issues alone) can't hold
    linking = not request.turn and not request.linked and subject.kind is Kind.ISSUE and waited.kind is Kind.ISSUE
    if request.dry_run:
        lines = (f"link: {subject} --blocked-by {waited}" if linking else "link: none", comment)
        for line in lines:
            say(line)
        return Done(None, True, False, lines, (("link", LINKED if linking else NONE),), touched=())
    state = hub.link(str(subject), str(waited)) if linking else NONE
    subject_ref, waited_ref = ItemRef(subject.repo, subject.number), ItemRef(waited.repo, waited.number)
    # spec 158 section 11: a relation the link made is the waiting item's; text only names none
    wrote: tuple[model.Change, ...] = (model.Linked(subject_ref, waited_ref),) if state == LINKED else ()
    posted = hub.comment(subject, comment)
    say(posted.url)
    # the hold is on the subject; a link it wrote changes the waited item's relations too
    touched = (subject_ref,) + ((waited_ref,) if state == LINKED else ())
    return Done(posted.url, False, False, extra=(("link", state),), touched=touched, wrote=(*wrote, posted))
