"""A fork's approved pull request lands before any other into its base (D-218, #3166): when it holds the
base, and which steps its own judgment takes (D-219)"""

from dataclasses import dataclass, replace

from shipmill.domain.gate.merge_verdict import GREEN, PENDING, READY, Check, Gate
from shipmill.domain.items.label import Labels

FORK_FIRST = "fork #{fork} lands first: its approved run at {sha7} holds every other landing and branch update (D-218)"
DECISION_LABEL = "needs-decision"
PERSON_LABELS = (DECISION_LABEL, "role:maintainer", "human")
"""The labels of a pull request that waits on its question or a hand merge, `human` the one before roles"""


@dataclass(frozen=True, slots=True)
class Fork:
    """A fork's pull request as one read gives it: its head, its labels, the URLs of the issues it closes and
    its head's checks"""

    head: str
    state: str
    draft: bool
    mergeable: str
    labels: Labels
    closes: tuple[str, ...]
    checks: tuple[Check, ...]

    @property
    def may_hold(self) -> bool:
        """Whether it may hold its base, as far as this read tells: open, no draft, not conflicting, waiting
        on no person, its checks all green or pending with at least one"""
        if self.state != "OPEN" or self.draft or self.mergeable == "CONFLICTING":
            return False
        if any(name in self.labels for name in PERSON_LABELS):
            return False
        return bool(self.checks) and all(not c.done or c.conclusion in GREEN for c in self.checks)


@dataclass(frozen=True, slots=True)
class First:
    """The forks of a base, read once: whether one is open there (then the read is an input no verdict key
    names, S-159-3), and the one that lands first with its head, if one holds the base"""

    forks: bool
    holder: tuple[int, str] | None = None


def running_only(g: Gate) -> bool:
    """Whether g reads PENDING only for checks still running: with them green it reads READY"""
    if not g.checks or all(c.done for c in g.checks):
        return False
    green = tuple(c if c.done else replace(c, done=True, conclusion="SUCCESS") for c in g.checks)
    return replace(g, checks=green).verdict == READY


def lands_itself(g: Gate) -> bool:
    """Whether a fork's own judgment, without the fork-first step, lets it land (D-219): READY, or PENDING
    only on checks still running. A fork refused, held, asked about or waiting on its review can't land
    itself, so it holds no other pull request"""
    return g.verdict == READY or (g.verdict == PENDING and running_only(g))


def ready(g: Gate, fork_step: bool) -> bool:
    """Whether the READY-only steps (the review, behind, the revert, an incident) judge g: READY, or, in a
    fork's own judgment (fork_step False, D-219), PENDING only on checks still running"""
    return g.verdict == READY or (not fork_step and running_only(g))
