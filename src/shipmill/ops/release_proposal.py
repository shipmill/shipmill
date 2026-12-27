"""Release autonomy propose: one issue per lane saying what shipmill would release, opened once and then kept up
to date, so a person can release it by starting the lane; and its close once the lane released"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.check_entries import RELEASE_CALLER as CALLER
from shipmill.domain.items.label_registry import PROPOSAL
from shipmill.domain.marks.agent_marker import BODY_LIMIT, unmarked
from shipmill.domain.marks.agent_marker import ROOM as MARKER_ROOM
from shipmill.domain.release import release_marks
from shipmill.domain.release.changelog import Changelog, Entry
from shipmill.domain.release.cut_text import cut_from
from shipmill.domain.release.fragments import Fragment, where
from shipmill.domain.release.fragments import entries as entries_of
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.plan import BREAKING, Proposal
from shipmill.domain.release.version import Version
from shipmill.policy.autonomy import HOLD_LABEL, Autonomy
from shipmill.policy.settings import Settings

OPEN_LIMIT = 100
"""The open proposals read at once; as many are refused, since one past them would be opened twice"""

WORKFLOW_APP = "github-actions"
"""The App a workflow's own token writes as"""


class Filed(Protocol):
    """An open issue that may be a proposal. `author` is its author's login as gh lists it: an App's is
    `app/<slug>`, which no person's can be; None unread"""

    @property
    def number(self) -> int: ...

    @property
    def title(self) -> str: ...

    @property
    def body(self) -> str: ...

    @property
    def author(self) -> str | None: ...


class ProposalHub(Protocol):
    """The issues a proposal is kept in"""

    def open_labelled_issues(self, label: str) -> Sequence[Filed]:
        """The open issues with the label, at most OPEN_LIMIT"""
        ...

    def newest_issues(self) -> Sequence[Filed]:
        """The newest open issues, whatever their labels"""
        ...

    def app_id(self, slug: str) -> int: ...

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int: ...

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None: ...

    def close_issue(self, number: int, comment: str) -> None: ...


class ProposalFiles(Protocol):
    """The files of a proposal's base"""

    def text_at(self, rev: str, path: str) -> str: ...

    def fragments_at(self, rev: str) -> list[Fragment]: ...


class Outcome(StrEnum):
    OPENED = "opened"
    UPDATED = "updated"
    UNCHANGED = "unchanged"


@dataclass(frozen=True, slots=True)
class Proposed:
    proposal: Proposal
    issue: int
    outcome: Outcome


def marker(lane: Lane) -> str:
    """The marker line that finds a lane's proposal issue again, whatever its title says: its
    `propose` pair's, byte for byte the line it was before spec 160 (`release_marks.lane_mark`)"""
    return release_marks.lane_mark(str(lane))


def title(proposal: Proposal) -> str:
    return f"Ready to release {proposal.version.tag} on {proposal.lane}"


def body(policy: Settings, proposal: Proposal, entries: list[Entry]) -> str:
    start = f"gh workflow run {PurePosixPath(CALLER).name} -f lane={proposal.lane} -f dry-run=false"
    if proposal.cause.startswith(f"held by {HOLD_LABEL}"):
        how = f"Close the open `{HOLD_LABEL}` issues first; then start the lane by hand:"
    elif proposal.cause == BREAKING:
        how = "To release it, start the lane by hand as a person; a run a bot or an App starts doesn't release it:"
    else:
        how = "To release it, start the lane by hand:"
    lines = [
        release_marks.lane_pairs(str(proposal.lane), proposal.version),
        f"shipmill would release **{proposal.version.tag}** on the {proposal.lane} lane now, but {proposal.cause}.",
        "",
    ]
    if proposal.cause == BREAKING:
        lines += [
            "This release holds a breaking change, listed first below: it waits for the maintainer's decision,"
            " and no trigger releases it.",
            "",
        ]
    lines += [
        f"Base: `{proposal.base}`",
        "",
        "### Entries",
        "",
    ]
    # the entries under a `major` heading first, so the breaking change is what is read first
    major = policy.major_headings
    heading: str | None = None
    for entry in sorted(entries, key=lambda e: e.heading not in major):
        if entry.heading is not None and entry.heading != heading:
            heading = entry.heading
            lines += [f"#### {heading}", ""]
        lines.append(entry.text)
    if not entries:
        lines.append(f"Nothing pending under {where(policy.fragments)}.")
    lines += [
        "",
        how,
        "",
        "```",
        start,
        "```",
        "",
        f"Each {policy.name} release run updates this issue while the release waits. Close it once released.",
    ]
    return "\n".join(lines) + "\n"


def propose(
    files: ProposalFiles, policy: Settings, github: ProposalHub, proposals: tuple[Proposal, ...]
) -> list[Proposed]:
    done = []
    for proposal in proposals:
        changelog = Changelog(files.text_at(proposal.base, policy.changelog), policy.style)
        # the fragments at the base are pending too (spec 013); a stable release holds its rc sections (D-25)
        found = entries_of(files.fragments_at(proposal.base))
        entries = (
            changelog.promoted(proposal.version, found) if proposal.version.is_stable else changelog.pending(found)
        )
        wanted = body(policy, proposal, entries)
        fix = f"change `issues: read` to `issues: write` on the prepare job in {CALLER}"
        number, outcome = upsert(github, app_ids(policy), marker(proposal.lane), title(proposal), wanted, fix)
        done.append(Proposed(proposal, number, outcome))
    return done


def app_ids(policy: Settings) -> frozenset[int]:
    """The Apps whose issue may be a proposal beside the workflow's own: [agents] app_id's and [release]
    app_id's"""
    agents = None if policy.agents is None else policy.agents.app_id
    return frozenset(found for found in (agents, policy.release_app_id) if found is not None)


def _own(issue: Filed, github: ProposalHub, apps: frozenset[int]) -> bool:
    """Whether shipmill opened the issue: github-actions[bot], or an App of apps. A person's issue that holds
    a proposal's marker is no proposal (#3008)"""
    author = issue.author or ""
    slug = author.removeprefix("app/").removesuffix("[bot]")
    if slug == author:
        return False  # a person's login, or none read
    return slug == WORKFLOW_APP or (bool(apps) and github.app_id(slug) in apps)


def _find(github: ProposalHub, apps: frozenset[int], mark: str) -> tuple[Filed, bool] | None:
    """The open proposal shipmill opened whose body holds the marker, and whether it has PROPOSAL: by
    the label, whatever the repository's size; else by scanning the newest open issues, for
    a proposal opened before the label, which its next update labels"""
    proposals = github.open_labelled_issues(PROPOSAL)
    if len(proposals) >= OPEN_LIMIT:  # more may be cut off: refuse rather than open a duplicate
        raise ShipmillError(
            f"{len(proposals)} open issues carry the {PROPOSAL} label, as many as shipmill reads; close the stale ones"
        )
    labelled = [i for i in proposals if mark in i.body and _own(i, github, apps)]
    if labelled:
        return min(labelled, key=lambda i: i.number), True
    # scan on every miss, not once: a repo that upgraded mid-proposal still has unlabelled ones (#65)
    found = [i for i in github.newest_issues() if mark in i.body and _own(i, github, apps)]
    return (min(found, key=lambda i: i.number), False) if found else None


def find_proposal(github: ProposalHub, apps: frozenset[int], mark: str) -> Filed | None:
    """The open proposal shipmill opened whose body holds the marker"""
    found = _find(github, apps, mark)
    return None if found is None else found[0]


def upsert(
    github: ProposalHub, apps: frozenset[int], mark: str, title: str, body: str, fix: str
) -> tuple[int, Outcome]:
    """Open the issue whose body holds the marker, or bring it up to date; fix says how to
    grant `issues: write` when GitHub refuses"""
    try:
        found = _find(github, apps, mark)
        if found is None:
            return github.create_issue(title, body, (PROPOSAL,)), Outcome.OPENED
        issue, labelled = found
        # less the agent marker its writer ends it with (spec 050); one written before has none
        stored = unmarked(issue.body.replace("\r\n", "\n")).strip()
        # a body over GitHub's limit is stored cut (#499), leaving room for the marker since
        # spec 050: unchanged while what it shows is
        same = (
            stored == body.strip()
            or cut_from(stored, body, BODY_LIMIT, MARKER_ROOM)
            or cut_from(stored, body, BODY_LIMIT)
        )
        if labelled and issue.title == title and same:
            return issue.number, Outcome.UNCHANGED
        github.update_issue(issue.number, title, body, () if labelled else (PROPOSAL,))
        return issue.number, Outcome.UPDATED
    except ShipmillError as exc:
        raise ShipmillError(f"{exc}; if GitHub refused it (403): {fix}") from exc


def run_url(env: Mapping[str, str]) -> str | None:
    """The Actions run's URL, from the variables GitHub sets in every job"""
    parts = [env.get(name, "") for name in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")]
    return "{}/{}/actions/runs/{}".format(*parts) if all(parts) else None


def close_released(policy: Settings, github: ProposalHub, lane: Lane, version: Version, run: str | None) -> str:
    """Close the lane's open proposal issue once land tagged its release, saying so; only
    under release = "propose", or on a stable lane that can hold a breaking candidate (spec
    029), the setups whose callers grant the land job `issues: write`. A proposal for a later
    version than the one released stays open, as operate leaves one"""
    breakable = lane is Lane.STABLE and policy.can_break
    if policy.autonomy.release is not Autonomy.PROPOSE and not breakable:
        return f"release autonomy is {policy.autonomy.release}: no proposal to close"
    fix = f"grant `issues: write` to the land job in {CALLER}"
    try:
        found = find_proposal(github, app_ids(policy), marker(lane))
        if found is None:
            return f"no open proposal for the {lane} lane"
        named = release_marks.proposed_tag(found.body)  # D12: its `tag` pair, never its prose
        if named is not None and named > version:
            return f"proposal #{found.number} names {named.tag}, later than {version.tag}: left open"
        text = f"Released {version.tag} on the {lane} lane" + (f" in {run}" if run else "") + "."
        if named != version:
            proposed = named.tag if named is not None else "another version"
            text += f" This issue proposed {proposed}; the lane released {version.tag}, so it is closed too."
        github.close_issue(found.number, text)
    except ShipmillError as exc:
        raise ShipmillError(f"{exc}; if GitHub refused it (403): {fix}") from exc
    return f"closed proposal #{found.number}: {version.tag} released"
