"""Spec 166 section 4 (S-5): the rules' reads of a repo that are no item's facts, as a protocol of
their own beside `ItemSource`: the tags, a compare's files, the direction's history, the decided
pull requests, the direction, and the two logins shipmill writes as. Each read takes its
freshness, `max_age`: an answer read longer ago than that is read again, and `AS_IS` serves one
of any age (D-211).

`forge.repo_reads.GitHubRepoReads` reads each of GitHub's answers live, and
`store.answers.KeptRepoReads` keeps it in the item cache's answers table (D-196). What the triage
rules derive from the answers is `item_rules.RuleReads`' (spec 169, S-169-15). An answer is what
GitHub said and names no rule: which tag is stable, whose comment is trusted and which window holds
are the caller's to read from it.
"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

type Answer = Mapping[str, object]
"""One of GitHub's answers, as its JSON gives it"""

DECIDED_WINDOW = dt.timedelta(days=14)
"""How far back a merged decided pull request's last update is read: one whose veto window is still
open was updated in its last 168 hours (spec 067)"""

type TagDiff = Callable[[str, str, str], Sequence[str] | None]
"""#3167: the files changed in a repo from one tag to another as the checkout has them, a renamed file under
both names; None when the checkout can't say. A read of the checkout, so it is never kept (D-196)"""


def no_checkout(repo: str, base: str, head: str) -> None:
    """The TagDiff of a reader with no checkout to ask"""
    return None


class RepoReads(Protocol):
    """S-5: the triage rules' repo reads, each no older than `max_age`"""

    def tags(self, repo: str, before: str | None = None, *, max_age: dt.timedelta) -> Answer:
        """One page of the repo's tags as GitHub's connection gives it (`nodes`, `pageInfo`): the
        newest, or with before, an earlier page's `startCursor`, the ones older than that page"""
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
        """The merged pull requests labelled decided and updated in the DECIDED_WINDOW before now, each
        with every comment, and with every file when a comment opens a veto window (spec 067). A kept
        answer may hold ones that have left those days since"""
        ...

    def direction(self, repo: str, *, max_age: dt.timedelta) -> Answer | None:
        """The direction's record, as `product show --json` gives it; None in a repo with no
        direction. A read of the checkout, so it is read each time whatever max_age says (D-196)"""
        ...

    def viewer(self, *, max_age: dt.timedelta) -> str:
        """The host's login, as `gh api user` gives it"""
        ...

    def app(self, *, max_age: dt.timedelta) -> str | None:
        """The App's bot login, `<slug>[bot]`; None where no App is set"""
        ...
