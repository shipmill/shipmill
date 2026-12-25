"""A red default branch, and the merges that may have turned it red (spec 079): the states `script base-red`
reads, a commit that may be the cause, and which open item repairs the branch or asks about it"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from shipmill.domain.gate.check_entries import CheckEntry, newest_entries
from shipmill.domain.gate.merge_verdict import GREEN, NOT_RED
from shipmill.domain.items.kind import Kind


class BaseState(StrEnum):
    GREEN = "GREEN"
    """No completed check on the head failed"""
    PENDING = "PENDING"
    """None failed, and a check reruns after a failed attempt (#1310), which the merge gate waits on"""
    RERUN_DUE = "RERUN_DUE"
    """A failed check is an Actions job on its run's first attempt: it is re-run before a merge is blamed"""
    CULPRIT = "CULPRIT"
    """One commit may be the cause"""
    CANDIDATES = "CANDIDATES"
    NO_GREEN = "NO_GREEN"
    """A failed check was green on none of the commits read"""


@dataclass(frozen=True, slots=True)
class Ran:
    """A check's newest run on a commit: whether it passed, None when it never completed there, and the URL
    of a cancelled run of its workflow to re-run"""

    passed: bool | None
    rerun: str | None = None


@dataclass(frozen=True, slots=True)
class Suspect:
    """A commit that may have turned a check red: its place on the first-parent path, 0 the head, and its
    commit. unjudged: a failed check never completed there, with the cancelled runs to re-run"""

    index: int
    sha: str
    unjudged: bool = False
    rerun: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BlamedMerge:
    """A suspect with the merged pull request it is the merge commit of, who merged it, and why it can't be
    reverted, None when it can"""

    sha: str
    pull: int | None
    merged_by: str | None
    revertable: bool
    reason: str | None
    unjudged: bool = False
    rerun: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OpenItem:
    """An open issue or pull request as the repo's list gives it, without its comments: the failed runs its
    `item repairs=` pair names, and the branch its body's opening base-red pair asks about"""

    number: int
    author: str | None
    kind: Kind
    repairs: tuple[str, ...] = ()
    asks_about: str | None = None


def passed(entries: Iterable[CheckEntry]) -> bool | None:
    """Whether the newest of one check's runs passed; None when there is none, or it didn't complete, a
    cancelled or stale one included. The runs of several suites count as one check's"""
    newest = newest_entries(replace(entry, group="") for entry in entries)
    if not newest or not newest[0].done or newest[0].conclusion in NOT_RED - GREEN:
        return None
    return newest[0].conclusion in GREEN


def suspects(path: Sequence[str], ran: Sequence[Ran]) -> list[Suspect]:
    """The commits after a check's last green up to and including its first red, oldest first, given its runs
    from the head, a red, back to the commit before that green"""
    first_red = max(i for i, one in enumerate(ran) if one.passed is False)
    return [
        Suspect(i, path[i], ran[i].passed is None, () if (url := ran[i].rerun) is None else (url,))
        for i in range(len(ran) - 1, first_red - 1, -1)
    ]


def joined(found: Iterable[Suspect]) -> list[Suspect]:
    """The suspects of every failed check, each commit once, oldest first"""
    by_index: dict[int, Suspect] = {}
    for one in found:
        kept = by_index.get(one.index)
        if kept is None:
            by_index[one.index] = one
        else:
            rerun = tuple(dict.fromkeys((*kept.rerun, *one.rerun)))
            by_index[one.index] = Suspect(one.index, one.sha, kept.unjudged or one.unjudged, rerun)
    return [by_index[index] for index in sorted(by_index, reverse=True)]


def repairing(items: Iterable[OpenItem], failed: Sequence[CheckEntry]) -> tuple[int, ...]:
    """The open pull requests whose `item repairs=` pair names a failed check of the head (D-75): the list
    gives no comments, so a person's `read repairs=` reading counts at the merge gate alone"""
    pulls = [item for item in items if item.kind is Kind.PULL]
    return tuple(sorted(item.number for item in pulls if any(entry.repaired_by(item.repairs) for entry in failed)))


def asked(items: Iterable[OpenItem], bot: str | None, branch: str) -> tuple[int, ...]:
    """The open issues bot opened whose body opens with the branch's base-red pair"""
    if bot is None:
        return ()
    own = [item for item in items if item.kind is Kind.ISSUE and (item.author or "").lower() == bot.lower()]
    return tuple(sorted(item.number for item in own if item.asks_about == branch))
