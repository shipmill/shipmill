"""Whether a change lands a spec on the maintainer's approval (specs 030, 067, 122): scope, or, when the
work the spec is for is accepted, accepted-spec.

A spec waits when its header's status line reads approved at the head and not at the merge base, or when a
`NNN-<slug>.md` reads draft or no status at the head, or built or stopped while the base never had it
approved (#2479). Its work is accepted when the issue the `item spec_for=` pair opening the body names is
an open issue of the repo, and an accepted opportunity (labelled opportunity and planned), or filed by an
OWNER, MEMBER or COLLABORATOR with no agent marker in its body (D-62), or an agent's under an accepted
opportunity or an accepted goal plan (spec 122). What can't be read is not accepted"""

import fnmatch
from dataclasses import dataclass
from pathlib import PurePosixPath

from shipmill.domain.author import trusted
from shipmill.domain.gate.pull_change import FileChange, PullChange, SpecIssue
from shipmill.domain.grammar import SPEC_NAME
from shipmill.domain.items import item_marks, label_registry
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.triage_text import spec_status_of
from shipmill.domain.marks import agent_marker
from shipmill.domain.release.workflow_run import Missing
from shipmill.ops.change_zones import Found, Pulls
from shipmill.policy.change_base import ChangeBase
from shipmill.policy.decide import Zone

SPECS = "docs/specs/*.md"
APPROVED = "approved"
SETTLED = ("built", "stopped")  # with approved: a spec past its approval
OPEN = "open"
OPPORTUNITY = (label_registry.OPPORTUNITY, label_registry.PLANNED)  # an accepted opportunity carries both (spec 067)
GOAL_PLAN = label_registry.GOAL_PLAN  # a plan issue's label (spec 028)
PLAN_ACCEPTED = ("PLAN_ACCEPTED", "PLAN_FILED")  # an accepted plan's states, as intake reads them


def is_spec(path: str) -> bool:
    return fnmatch.fnmatchcase(path, SPECS) and "/" not in path[len("docs/specs/") :]


def becomes_approved(path: str) -> str:
    """The ask for a spec whose status line becomes approved (spec 067)"""
    return f"{path}'s status line becomes approved"


# what an ask says after its spec of the work the spec is for, before why
WORK_ACCEPTED = ", and its work is accepted: "
WORK_NOT_ACCEPTED = "; its work is not accepted: "


def asks_approval(reason: str, path: str) -> bool:
    """Whether a zone's reason asks for the spec's approval and for nothing else, so an answer lifts it
    (S-122-10), whatever it says of the spec's work (#3152). A zone's reasons are joined by "; ", so one
    left after the work's holds another ask"""
    asked = becomes_approved(path)
    if reason == asked:
        return True
    works = [reason.removeprefix(asked + work) for work in (WORK_ACCEPTED, WORK_NOT_ACCEPTED)]
    return any(why != reason and ";" not in why for why in works)


def spec_hold(pulls: Pulls, change: PullChange, file: FileChange) -> str | None:
    """Why the spec waits for the maintainer's approval, or None: its header status line reads
    approved at the head and not at the merge base; or, for a spec named NNN-<slug>.md, it reads
    draft or no status at the head, or built or stopped while the merge base had it neither
    approved, built, nor stopped, so a draft spec pull request asks (#2479), as does a new spec
    written straight as built or stopped, while a build, a split, or a stop of a spec already
    approved doesn't. Both sides are read whole, since a diff's hunks needn't show the header"""
    status = spec_status_of(pulls.text_at(change.head, file.path))
    if status == APPROVED:
        return becomes_approved(file.path) if _base_status(pulls, change, file) != APPROVED else None
    if SPEC_NAME.fullmatch(PurePosixPath(file.path).name) is None:
        return None
    if status in SETTLED:  # built or stopped: none only for a spec already past its approval at the base
        if _base_status(pulls, change, file) in (APPROVED, *SETTLED):
            return None
        spec = f"a {status} spec never approved at the merge base"
    else:
        spec = "a spec with no status line" if status is None else f"a {status} spec"
    return f"{file.path} is {spec}, which lands on the maintainer's approval (D-49)"


def _base_status(pulls: Pulls, change: PullChange, file: FileChange) -> str | None:
    """The spec's header status at the merge base, read whole; None for a file the base lacks"""
    if file.status in ("added", "copied"):  # no such file at the base
        return None
    before = file.previous if file.status == "renamed" and file.previous is not None else file.path
    return spec_status_of(pulls.text_at(change.base, before))


@dataclass(frozen=True, slots=True)
class SpecWork:
    """Whether a spec pull request's work is accepted (spec 067), and why: the issues, or the
    first one that isn't; why is None when the body names no issue"""

    accepted: bool
    why: str | None


def approval(found: Found, reason: str, work: SpecWork) -> None:
    """accepted-spec for a spec of accepted work, scope for any other (spec 067)"""
    if work.accepted:
        found.add(Zone.ACCEPTED_SPEC, f"{reason}{WORK_ACCEPTED}{work.why}")
    else:
        found.add(Zone.SCOPE, reason if work.why is None else f"{reason}{WORK_NOT_ACCEPTED}{work.why}")


def spec_refs(body: str) -> list[tuple[str | None, int]]:
    """the merge gate's: the issue a spec pull request is for, its owner/repo (None for a plain #N)
    and number: shipmill's own body (D-62) by the `item spec_for=` pair that opens it (spec 160).
    A person's `Spec for` line counts for nothing; their reading (`read spec_for=`) lives in the
    pull request's comments, which classify's read doesn't take, so a person's spec pull request
    names none here and its spec asks as scope"""
    own = item_marks.spec_for(body) if item_marks.signed(body) else None
    return [] if own is None else [own]


def maintainers_of(base: ChangeBase) -> frozenset[str]:
    """The logins the base's [agents.roles] maintainer lists, lowercased, whose relayed answer on a
    plan counts, as the gate passes them to intake_state.py with --role; none without the table"""
    agents = base.settings.agents
    role = agents.roles.get("maintainer") if agents is not None else None
    return frozenset(login.value.lower() for login in role.users) if role is not None else frozenset()


def spec_work(pulls: Pulls, change: PullChange, maintainers: frozenset[str] = frozenset()) -> SpecWork:
    """The pull request's spec work is accepted when the issue its body is the spec for (spec_refs)
    is an issue of its repository and accepted; the issues are read in order, up to the
    first that isn't, so a failure to read one stops it rather than deciding; a number GitHub
    has no issue for (HTTP 404 or 410) is not accepted"""
    numbers: list[int] = []
    for repo, number in spec_refs(change.body):
        if repo is not None and (change.repo is None or repo.lower() != change.repo.lower()):
            return SpecWork(False, f"{repo}#{number} is not an issue of {change.repo or 'its repository'}")
        if number not in numbers:
            numbers.append(number)
    if not numbers:
        return SpecWork(False, None)
    notes: list[str] = []
    for number in numbers:
        try:
            issue = pulls.spec_issue(number)
        except Missing:  # a body anyone writes names it: not accepted, so it asks (S-067-5)
            return SpecWork(False, f"#{number} is no issue GitHub has")
        accepted, note = accepted_issue(issue)
        if not accepted:
            accepted, note = planned_work(pulls, change.repo, issue, note, maintainers)
        if not accepted:
            return SpecWork(False, f"#{number} {note}")
        notes.append(f"#{number} {note}")
    return SpecWork(True, ", ".join(notes))


def accepted_issue(issue: SpecIssue) -> tuple[bool, str]:
    """Whether the issue is accepted work (spec 067), and why or why not: open, and an accepted
    opportunity or the maintainer's. Labels or an author that can't be read is not accepted, and
    a body that can't be read is an agent's (D-62)"""
    if issue.kind is Kind.PULL:
        return False, "is a pull request, not an issue"
    if issue.state != OPEN:
        return False, "is not open" if issue.state is not None else "has a state that can't be read"
    if issue.labels is None:
        return False, "has labels that can't be read"
    if issue.login is None or issue.bot is None or issue.association is None:
        return False, "has an author that can't be read"
    labels = issue.labels
    if all(label in labels for label in OPPORTUNITY):
        return True, "is an accepted opportunity"
    author = f"{issue.login} ({issue.association})"
    if issue.bot:
        why = f"was filed by {issue.login}, a bot"
    elif not trusted(issue.association, issue.login):
        why = f"was filed by {author}, not an OWNER, MEMBER, or COLLABORATOR"
    elif issue.body is None:
        why = "has a body that can't be read"
    elif agent_marker.carries(issue.body):
        why = "carries the agent marker"
    else:
        return True, f"was filed by {author}"
    opportunity = "is an opportunity without planned, and " if label_registry.OPPORTUNITY in labels else ""
    return False, opportunity + why


def agents_issue(issue: SpecIssue) -> bool:
    """Whether the issue is an open one carrying the agent marker (D-62), as every issue the App
    files does, by a bot or by an OWNER, MEMBER, or COLLABORATOR, every field read: an outside
    contributor's is not, nor a bot's without the marker, such as a workflow's or Dependabot's"""
    if issue.kind is Kind.PULL or issue.state != OPEN or issue.labels is None or issue.login is None:
        return False
    if issue.bot is None or issue.association is None:
        return False
    if not issue.bot and not trusted(issue.association, issue.login):
        return False
    return issue.body is not None and agent_marker.carries(issue.body)


def planned_work(
    pulls: Pulls, repo: str | None, issue: SpecIssue, why: str, maintainers: frozenset[str] = frozenset()
) -> tuple[bool, str]:
    """Spec 122 (c): an issue of the App's or with the agent marker is accepted work when its
    parent is an issue of the same repository that is an open accepted opportunity, or a plan
    intake_state.py reads PLAN_ACCEPTED or PLAN_FILED. Any other issue keeps why; one with no
    parent keeps it as it is, and a parent or plan GitHub has none of is not accepted"""
    if not agents_issue(issue):
        return False, why
    try:
        parent = pulls.issue_parent(issue.number)
    except Missing:
        return False, f"{why}, and its parent can't be read"
    if parent is None:
        return False, why
    by = f"was filed by {issue.login}" + ("" if issue.bot else " with the agent marker")
    if parent.repo is None or parent.state is None or parent.labels is None:
        return False, f"{why}, and its parent #{parent.number} can't be read"
    if repo is None or parent.repo.lower() != repo.lower():
        here = repo or "its repository"
        return False, f"{why}, and its parent {parent.repo}#{parent.number} is not an issue of {here}"
    labels = parent.labels
    if all(label in labels for label in OPPORTUNITY):
        if parent.state != OPEN:
            return False, f"{why}, and its parent #{parent.number} is an accepted opportunity that is not open"
        return True, f"{by} under the accepted opportunity #{parent.number}"
    if GOAL_PLAN in labels:
        try:
            state = pulls.plan_state(repo, parent.number, maintainers)
        except Missing:
            return False, f"{why}, and its parent plan #{parent.number} can't be read"
        if state in PLAN_ACCEPTED:
            return True, f"{by} under the accepted plan #{parent.number} ({state})"
        read = "as no plan" if state is None else state
        return False, f"{why}, and its parent #{parent.number} is a goal-plan intake_state.py reads {read}"
    if label_registry.OPPORTUNITY in labels:
        return False, f"{why}, and its parent #{parent.number} is an opportunity without planned"
    return False, f"{why}, and its parent #{parent.number} is no accepted opportunity or plan"
