"""Spec 166 section 4 (S-5): the rules' reads of a repo that are no item's facts, as a protocol of
their own beside `ItemSource`: the tags, a compare's files, the direction's history, the decided
pull requests, the direction, and the two logins shipmill writes as. Each read takes its
freshness, `max_age`: an answer read longer ago than that is read again, and `AS_IS` serves one
of any age (D-211).

Nothing implements or reads it yet: phase 4.1 implements it in `store`, over the item cache's
answers table (D-196), and moves `triage.rules_of`'s callers onto it (#3289). Until then the triage
rules read through `item_rules.RepoReads`, another protocol of the same name in the old tree.
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from typing import Protocol

type Answer = Mapping[str, object]
"""One of GitHub's answers, as its JSON gives it"""


class RepoReads(Protocol):
    """S-5: the triage rules' repo reads, each no older than `max_age`"""

    def tags(self, repo: str, *, max_age: dt.timedelta) -> Answer:
        """The repo's tags, newest first, paged back to its newest stable tag"""
        ...

    def compare(self, repo: str, base: str, head: str, *, max_age: dt.timedelta) -> tuple[str, ...] | None:
        """The files changed from base to head, a renamed file under both names; None when
        GitHub's compare can't list every one"""
        ...

    def direction_history(self, repo: str, *, max_age: dt.timedelta) -> tuple[dt.datetime, str] | None:
        """The default branch's newest commit changing the direction (spec 111), its time and
        oid; None when no commit changed it"""
        ...

    def decided(self, repo: str, now: dt.datetime, *, max_age: dt.timedelta) -> Sequence[Answer]:
        """The merged decided pull requests whose veto window holds at now (spec 067)"""
        ...

    def direction(self, repo: str, *, max_age: dt.timedelta) -> Answer | None:
        """The direction's record, as `product show --json` gives it; None in a repo with no
        direction"""
        ...

    def viewer(self, *, max_age: dt.timedelta) -> str:
        """The host's login, as `gh api user` gives it"""
        ...

    def app(self, *, max_age: dt.timedelta) -> str | None:
        """The App's bot login, `<slug>[bot]`; None where no App is set"""
        ...
