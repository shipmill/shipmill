"""Spec 169 slice 18 (S-169-29): what the watch's tiers 1 to 3 are read from: a workflow's run, a
version tag, an issue, and `Known`, what the gate's change check read already. Lifted from
`state/watch.py`. `WatchRefused` is their refusal of an answer of
another shape, which the watch reports as `error: <message>` and exits 2 on.
"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from shipmill.domain import author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import REF


class WatchRefused(ShipmillError):
    """An answer of GitHub, git, PyPI or a script that a tier can't be read from"""


@dataclass(frozen=True)
class Run:
    status: str
    conclusion: str
    created: dt.datetime
    url: str


@dataclass(frozen=True)
class Tag:
    """A version tag; parent, the first parent of the commit it tags, which for a release commit is the
    commit land made it on (#2393), empty when unread"""

    name: str
    created: dt.datetime
    parent: str = ""


@dataclass(frozen=True)
class Job:
    """A job of a run: an active run's, as its RUNS_ACTIVE row names it (#1014), or a failed release
    run's, whose conclusions say whether land itself failed and whose head_sha is the run's head commit
    (#2393), empty when unread"""

    name: str
    status: str
    started: dt.datetime | None
    conclusion: str = ""
    head_sha: str = ""


@dataclass(frozen=True)
class Issue:
    """An issue as a label's list gives it. node, of an incident: its GraphQL node as the change check or the watch
    read it, with its author's type and association, its body, its labels and its whole thread, which the triage
    rules read who holds it from (#4033); None from a read that gives none"""

    number: int
    title: str
    body: str
    created: dt.datetime
    author: str
    labels: tuple[str, ...]
    closing_prs: tuple[int, ...]  # pull requests linked to close it
    closed: dt.datetime | None = None
    state_reason: str | None = None  # a closed issue's: COMPLETED, NOT_PLANNED, or DUPLICATE
    node: Mapping[str, Any] | None = field(default=None, compare=False, repr=False)


def trusted_row(association: object, login: object) -> bool:
    """D-16 as D-223 refines it, for a row's or an issue's association and its author's login:
    an OWNER, MEMBER or COLLABORATOR, or a person with write access where it reads NONE or
    CONTRIBUTOR to the token that read it (the --bot-login is each caller's own rule)"""
    if not isinstance(association, str):
        return False
    return author.trusted(association, login if isinstance(login, str) else None)


def by_bot(login: str | None, bot_login: str | None) -> bool:
    """Whether the --bot-login wrote it; logins compare in any case"""
    return bot_login is not None and login is not None and login.lower() == bot_login.lower()


def parse_time(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


# the open pull requests' fields gh pr list reads; assignees: whom a person's one waits on (#853); author:
# whether a draft is the App's own (D-67, #914); baseRefName and headRefName: whether one is stacked on
# another open one (#4035)
PR_FIELDS = "number,isDraft,isCrossRepository,labels,headRefOid,assignees,author,baseRefName,headRefName"
# and what --known holds of each: those, and what it depends on (S-160-23: listed_prs, triage's pull_depends)
KNOWN_PR_FIELDS = frozenset({*PR_FIELDS.split(","), "depends"})
# #4035: the branches, which a --known pull request may lack: a missing base reads as the default branch
BRANCH_FIELDS = frozenset({"baseRefName", "headRefName"})


@dataclass(frozen=True)
class Known:
    """What shipmill gate's change check read already (--known FILE), so a tier reads none of
    it again (spec 046): GitHub's default branch, whether a shipmill-hold is open (the gate
    walks only without one, D-15), the open pull requests as `gh pr list --json` PR_FIELDS prints them
    (their branches where the change check read them, #4035) with what each
    depends on (listed_prs' `depends`, S-160-23), the open incidents, each with its node (#4033), and
    the newest workflow runs, each with its workflow's file name. base_read (spec 079): whether
    tier 2 runs base_red.py, which the gate says from the default head's check rollup and its
    last reading; a file without the key, as a gate before it writes, reads it"""

    default_branch: str
    held: bool
    prs: list[dict[str, Any]]
    incidents: list[Issue]
    runs: list[tuple[str, Run]]
    base_read: bool = True


KNOWN_KEYS = frozenset({"default_branch", "held", "prs", "incidents", "runs"})
BASE_READ = "base_read"  # spec 079: known.json's one optional key


def known_of(data: object, where: str) -> Known:
    """What the change check read, as --known's file holds it (S-148-10: the gate passes it as a
    value), refused unless it holds exactly what Known names, base_read or not; where names it in
    the refusal"""
    try:
        if not isinstance(data, dict) or set(data) - {BASE_READ} != KNOWN_KEYS:
            raise ValueError("expected exactly default_branch, held, prs, incidents, and runs, and base_read or not")
        if not isinstance(data["default_branch"], str) or not data["default_branch"]:
            raise ValueError("default_branch must be a branch name")
        if not isinstance(data["held"], bool):
            raise ValueError("held must be true or false")
        if not isinstance(data.get(BASE_READ, True), bool):
            raise ValueError("base_read must be true or false")
        for key in ("prs", "incidents", "runs"):
            if not isinstance(data[key], list) or not all(isinstance(item, dict) for item in data[key]):
                raise ValueError(f"{key} must be a list of objects")
        for pr in data["prs"]:
            if not KNOWN_PR_FIELDS - BRANCH_FIELDS <= set(pr) <= KNOWN_PR_FIELDS:
                raise ValueError(f"a pull request needs exactly gh pr list's fields and depends, got {sorted(pr)}")
            if not known_pr(pr):
                raise ValueError(f"pull request {pr['number']!r} is not as gh pr list prints it")
        for i in data["incidents"]:
            if not isinstance(i.get("labels"), list) or not isinstance(i.get("closing_prs"), list):
                raise ValueError(f"incident {i.get('number')!r}: labels and closing_prs must be lists")
            if not isinstance(i.get("node"), dict):  # #4033: who wrote it, which the triage rules read
                raise ValueError(f"incident {i.get('number')!r}: node must be the issue's node as the query read it")
        incidents = [
            Issue(
                int(i["number"]),
                str(i["title"]),
                "",
                parse_time(i["createdAt"]),
                str(i["author"]),
                tuple(str(label) for label in i["labels"]),
                tuple(int(n) for n in i["closing_prs"]),
                node=i["node"],
            )
            for i in data["incidents"]
        ]
        runs = [
            (
                str(r["workflow"]),
                Run(str(r["status"]), str(r["conclusion"] or ""), parse_time(r["createdAt"]), r["url"]),
            )
            for r in data["runs"]
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise WatchRefused(f"{where}: {exc}") from None
    return Known(data["default_branch"], data["held"], list(data["prs"]), incidents, runs, data.get(BASE_READ, True))


def known_pr(pr: dict[str, Any]) -> bool:
    """Whether a --known pull request's values are gh pr list's: a number, two flags, its
    labels as objects with a name, its assignees as objects with a login, its author as
    one too (null for a deleted account), and its branches, where it has them, names"""
    number = pr["number"]
    author = pr["author"]
    return (
        isinstance(number, int)
        and not isinstance(number, bool)
        and (author is None or (isinstance(author, dict) and isinstance(author.get("login"), str)))
        and isinstance(pr["isDraft"], bool)
        and isinstance(pr["isCrossRepository"], bool)
        and isinstance(pr["depends"], list)
        and all(isinstance(r, str) and REF.fullmatch(r) is not None for r in pr["depends"])
        and isinstance(pr["labels"], list)
        and all(isinstance(label, dict) and isinstance(label.get("name"), str) for label in pr["labels"])
        and isinstance(pr["assignees"], list)
        and all(isinstance(a, dict) and isinstance(a.get("login"), str) for a in pr["assignees"])
        and all(isinstance(pr[key], str) for key in BRANCH_FIELDS if key in pr)
    )
