"""What the weekly measures read of a repo (spec 078, spec 109), and the plain reads of it that
`domain.measures.weekly`, `domain.measures.deciders` and `domain.measures.drift` share: a window, its releases, the pull
requests with their commits and reviews, the issues they close, and who wrote each. The nodes are
GitHub's GraphQL objects as `forge.measure_reads` asks for them."""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from shipmill.domain import author, grammar
from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks import agent_marker

type Node = dict[str, Any]
"""A GraphQL object as GitHub answered it"""


@dataclass(frozen=True, slots=True)
class Release:
    tag: str
    published: dt.datetime
    version: tuple[int, int, int] | None  # X.Y.Z for a plain version tag


@dataclass(frozen=True, slots=True)
class Window:
    start: dt.datetime
    end: dt.datetime

    def __contains__(self, moment: dt.datetime) -> bool:
        return self.start <= moment <= self.end

    @property
    def weeks(self) -> float:
        return (self.end - self.start) / dt.timedelta(weeks=1)


@dataclass(frozen=True, slots=True)
class Thread:
    """An issue a PR merged in the window closes, or that issue's parent, with what spec 049
    reads of it: its labels lowercased, its comments oldest first, and the actors of its
    `labeled` events adding planned, oldest first (None for a deleted account), read only for
    an opportunity labelled planned"""

    number: int
    author: Node | None
    association: str
    body: str
    labels: frozenset[str]
    comments: list[Node]
    labelers: list[Node | None]


@dataclass(frozen=True, slots=True)
class Decision:
    """What spec 109 reads of a PR merged in the window: its author, its reviews and comments
    oldest first, the issues of the repo it closes and their parents (each once), its merge
    commit (message, git author, and the accounts GitHub credits it to), and the permission on
    the repo of each person who accepted one of those issues, by lowercase login"""

    author: Node | None
    reviews: list[Node]
    comments: list[Node]
    issues: list[Thread]
    merge: Node | None
    permissions: dict[str, str]


@dataclass
class Data:
    """Everything the measures read, fetched once"""

    releases: list[Release]  # stable releases, newest first
    shipped: dict[str, set[str]]  # an in-window release's tag: the commits it first shipped
    hotfixes: set[str]  # in-window release tags on a release/X.Y branch
    pulls: list[Node]
    deployed: bool  # the repo has any deployment (in the chosen environments)
    deployments: list[Node]  # created in the window, in the chosen environments
    incidents: list[Node]
    blockers: list[Node]
    bots: frozenset[str] = field(default_factory=frozenset)
    # spec 109: what names a decider, by PR number, for each PR merged in the window; a PR
    # with no entry names none
    decisions: dict[int, Decision] = field(default_factory=dict)


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time"""
    try:
        moment = dt.datetime.fromisoformat(text)
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise ShipmillError(f"gh returned a time without a timezone or not ISO 8601: {text!r}")
    return moment


def moment_of(text: str, flag: str) -> dt.datetime:
    """A flag's time: a date (its 00:00 UTC) or a time with its offset, in UTC"""
    try:
        moment = dt.datetime.fromisoformat(text)
    except ValueError:
        raise ShipmillError(f"{flag} must be a date or a time with its offset, got {text!r}") from None
    if len(text) == len("YYYY-MM-DD"):
        moment = moment.replace(tzinfo=dt.UTC)
    if moment.tzinfo is None:
        raise ShipmillError(f"{flag} needs a time's offset, such as Z or +00:00, got {text!r}")
    return moment.astimezone(dt.UTC)


def until(text: str, now: dt.datetime) -> dt.datetime:
    """--until: a date (its 00:00 UTC) or a time with its offset, no later than now"""
    moment = moment_of(text, "--until")
    if moment > now:
        raise ShipmillError(f"--until is in the future: {text}")
    return moment


def ending(text: str | None, now: dt.datetime) -> dt.datetime:
    """--until as a report reads it: now, to the second, when it isn't given"""
    moment = now.replace(microsecond=0)
    return moment if text is None else until(text, moment)


def hours(start: dt.datetime, end: dt.datetime) -> float:
    return (end - start) / dt.timedelta(hours=1)


def span(hours: float) -> str:
    """A length of time as a report shows it: hours, days from 48 h"""
    return f"{hours:.1f} h" if hours < 48 else f"{hours / 24:.1f} d"


def stable_releases(nodes: Sequence[Node]) -> list[Release]:
    found = []
    for n in nodes:
        if n["isDraft"] or n["isPrerelease"] or not n["publishedAt"]:
            continue
        m = grammar.STABLE_TAG.match(n["tagName"])
        version = (int(m[1]), int(m[2]), int(m[3])) if m else None
        found.append(Release(n["tagName"], timestamp(n["publishedAt"]), version))
    return sorted(found, key=lambda r: r.published, reverse=True)


def previous(release: Release, releases: list[Release]) -> Release | None:
    """The highest stable version below the release's, published before it"""
    if release.version is None:
        return None
    lower = [
        r for r in releases if r.version is not None and r.version < release.version and r.published < release.published
    ]
    return max(lower, key=lambda r: r.version or (0, 0, 0)) if lower else None


def in_window_releases(data: Data, window: Window) -> list[Release]:
    return [r for r in data.releases if r.published in window]


def first_shipped(data: Data, window: Window) -> dict[str, Release]:
    """Each commit an in-window stable release first shipped, to that release"""
    found: dict[str, Release] = {}
    for release in sorted(in_window_releases(data, window), key=lambda r: r.published, reverse=True):
        for oid in data.shipped.get(release.tag, ()):
            found[oid] = release  # oldest release wins: the loop runs newest first
    return found


def lead_times(data: Data, window: Window) -> list[tuple[int, float]]:
    """Each merged PR a stable release published in the window first shipped: its number and
    the hours from its first commit's author date to that release"""
    first_shipped_by = first_shipped(data, window)
    found = []
    for pr in data.pulls:
        merge = (pr.get("mergeCommit") or {}).get("oid")
        commits = pr["commits"]["nodes"]
        if merge in first_shipped_by and commits:
            at = timestamp(commits[0]["commit"]["authoredDate"])
            found.append((pr["number"], hours(at, first_shipped_by[merge].published)))
    return found


@dataclass(frozen=True, slots=True)
class Closed:
    """An issue Issue to release counts, the PR that closed it, and the release that shipped it"""

    issue: Node
    pr: Node
    release: Release

    @property
    def opened(self) -> dt.datetime:
        return timestamp(self.issue["createdAt"])

    @property
    def created(self) -> dt.datetime:
        return timestamp(self.pr["createdAt"])

    @property
    def merged(self) -> dt.datetime:
        return timestamp(self.pr["mergedAt"])


def closed_issues(data: Data, window: Window) -> list[Closed]:
    """Each issue a merged PR closes whose merge commit an in-window stable release first
    shipped, with the PR whose release is earliest, the earliest merged on a tie (D-69: read
    from the release and the close, never from a notice)"""
    first_shipped_by = first_shipped(data, window)
    found: dict[str, Closed] = {}  # by the issue's url
    for pr in data.pulls:
        release = first_shipped_by.get((pr.get("mergeCommit") or {}).get("oid") or "")
        if release is None:
            continue
        for issue in (pr.get("closingIssuesReferences") or {}).get("nodes") or []:
            closed = Closed(issue, pr, release)
            held = found.get(issue["url"])
            if held is None or (release.published, closed.merged) < (held.release.published, held.merged):
                found[issue["url"]] = closed
    return list(found.values())


def landed(pr: Node) -> bool:
    """The PR's base is the repo's default branch: a stacked PR merged into another PR's branch
    lands with that one, so counting both would count its work twice (#2750)"""
    branch = (pr["baseRepository"] or {}).get("defaultBranchRef")
    if branch is None:
        raise ShipmillError(f"GitHub returned no default branch for PR #{pr['number']}'s repo")
    return bool(pr["baseRefName"] == branch["name"])


def merged(pr: Node, window: Window) -> bool:
    """The PR was merged into the default branch in the window"""
    return bool(pr["mergedAt"]) and timestamp(pr["mergedAt"]) in window and landed(pr)


# What the work itself says about who made it: a PR is agent-made when its body ("body") or any of
# its commit messages ("commit") matches one of these, ignoring case. Add another agent's footer or
# trailer here
AGENT_MARKS = (
    ("body", grammar.CLAUDE_FOOTER),
    ("commit", grammar.CLAUDE_CO_AUTHOR),
    ("commit", grammar.CLAUDE_SESSION),
)


def agent_made(pr: Node) -> bool:
    """The PR's body or one of its commits carries one of AGENT_MARKS"""
    texts = {"body": [pr["body"] or ""], "commit": [c["commit"]["message"] for c in pr["commits"]["nodes"]]}
    return any(pattern.search(text) for where, pattern in AGENT_MARKS for text in texts[where])


def measured(pr: Node, window: Window) -> bool:
    """An agent's PR merged in the window: the ones the agent quality measures read"""
    return merged(pr, window) and agent_made(pr)


def merged_in(data: Data, window: Window) -> list[Node]:
    return [p for p in data.pulls if merged(p, window)]


def succeeded(deployment: Node) -> bool:
    return any(s["state"] == "SUCCESS" for s in deployment["statuses"]["nodes"])


def bot_author(actor: Node | None, bots: frozenset[str]) -> bool:
    """A Bot, a login ending "[bot]", or a --bot login; a deleted (null) author is none"""
    if actor is None:
        return False
    login: str = actor["login"]
    return actor["__typename"] == "Bot" or login.endswith("[bot]") or login in bots


def agent_wrote(record: Node, bots: frozenset[str]) -> bool:
    """A comment or an issue an agent wrote: the marker, or a bot author"""
    return agent_marker.carries(record["body"] or "") or bot_author(record["author"], bots)


def person(actor: Node | None, bots: frozenset[str]) -> bool:
    if actor is None or actor["__typename"] != "User":
        return False
    login: str = actor["login"]
    return not login.endswith("[bot]") and login not in bots


def approved_by_person(pr: Node, bots: frozenset[str]) -> bool:
    """A person approved the PR in a GitHub review"""
    reviews = pr["reviews"]
    approver = any(person(r["author"], bots) for r in reviews["nodes"])
    if reviews["pageInfo"]["hasNextPage"] and not approver:
        raise ShipmillError(f"PR #{pr['number']} has over 50 approvals, none by a person")
    return approver


def trusted_by(association: object, who: Node | None) -> bool:
    """D-16 as D-223 refines it, for a GraphQL author node and its association: an OWNER,
    MEMBER or COLLABORATOR, or a person with write access where it reads NONE or CONTRIBUTOR"""
    login = who.get("login") if isinstance(who, dict) else None
    bot = isinstance(who, dict) and who.get("__typename") == "Bot"
    return author.trusted(str(association or "NONE"), login if isinstance(login, str) else None, bot)
