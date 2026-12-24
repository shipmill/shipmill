"""The weekly measures of a repo's issue-to-release line: the four DORA measures and the factory's
own, each worked out from what `forge.measure_reads.fetch` read (`domain.measures.measured.Data`). A measure
with nothing to measure has no value and reads "no data", never 0. The CLI's page for each is
github-ship-watch's Metrics section"""

import datetime as dt
import math
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain import grammar
from shipmill.domain.items.plan_section import PlanField, plan
from shipmill.domain.marks import codec, question_family
from shipmill.domain.measures.deciders import credited, deciders, written_as_decider
from shipmill.domain.measures.measured import (
    Closed,
    Data,
    Node,
    Window,
    agent_made,
    agent_wrote,
    approved_by_person,
    bot_author,
    closed_issues,
    hours,
    in_window_releases,
    lead_times,
    measured,
    merged_in,
    person,
    span,
    succeeded,
    timestamp,
    trusted_by,
)

NO_DATA = "no data"
SHOWN = 5
"""The release tags a detail names before "..." """


class Unit(StrEnum):
    """What a measure's value counts"""

    PER_WEEK = "per week"
    HOURS = "hours"
    RATIO = "ratio"
    COUNT = "count"


@dataclass(frozen=True, slots=True)
class Measure:
    """One measure: its value, null for no data, the value as a person reads it, and what it counts.
    A type below adds the counts behind the value, which only the JSON shows"""

    measure: str
    value: float | None
    unit: Unit
    text: str
    detail: str


@dataclass(frozen=True, slots=True)
class Durations(Measure):
    """A measure whose value is a median; `p90` is null for no data"""

    p90: float | None
    count: int


@dataclass(frozen=True, slots=True)
class DeployFrequency(Measure):
    """`source`: `deployments`, or `releases` for a repo with none; `environments` counts the
    deployments of each"""

    source: str
    count: int
    environments: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class FailureRate(Measure):
    source: str
    failures: int
    total: int


@dataclass(frozen=True, slots=True)
class Restored(Measure):
    count: int
    open: int


@dataclass(frozen=True, slots=True)
class HumanTouch(Measure):
    merges: int
    merged_by_person: int
    approved_by_person: int


@dataclass(frozen=True, slots=True)
class AgentShare(Measure):
    merges: int
    agent_made: int
    approved_by_person: int


@dataclass(frozen=True, slots=True)
class DecidedBy:
    """The merges one person decided"""

    login: str
    decided: int
    credited: int
    written_as_decider: int


@dataclass(frozen=True, slots=True)
class DecidedMerge:
    number: int
    sha: str | None
    credited: bool
    written_as_decider: bool


@dataclass(frozen=True, slots=True)
class DecidedWork(Measure):
    """`people` by login and `pulls` by number"""

    merges: int
    decided: int
    credited: int
    written_as_decider: int
    people: tuple[DecidedBy, ...]
    pulls: tuple[DecidedMerge, ...]


class Origin(StrEnum):
    """What a merge's `Shipmill-Origin` trailer says made it (spec 119); anything else is unknown"""

    GATE = "gate"
    STEERED = "steered"
    HAND = "hand"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class OriginMerge:
    """A PR merged in the window, read from its merge commit's message alone"""

    number: int
    sha: str | None
    origin: Origin
    session: str | None


@dataclass(frozen=True, slots=True)
class MergesByOrigin(Measure):
    merges: int
    gate: int
    steered: int
    hand: int
    unknown: int
    pulls: tuple[OriginMerge, ...]


@dataclass(frozen=True, slots=True)
class ReworkCycles(Measure):
    """`review_rounds` and `fix_commits` are means, null for no data"""

    count: int
    review_rounds: float | None
    fix_commits: float | None


@dataclass(frozen=True, slots=True)
class FirstPass(Measure):
    first_pass: int
    agent_merges: int


@dataclass(frozen=True, slots=True)
class PlanMatch(Measure):
    matched: int
    planned: int
    no_plan: int


def share(part: int, whole: int) -> tuple[float | None, str]:
    """A ratio and its percent, no data over nothing"""
    return (part / whole, f"{part / whole:.0%}") if whole else (None, NO_DATA)


def p90(values: Sequence[float]) -> float:
    """The nearest-rank 90th percentile"""
    ordered = sorted(values)
    return ordered[math.ceil(0.9 * len(ordered)) - 1]


def durations(name: str, values: Sequence[float], detail: str, empty: str) -> Durations:
    if not values:
        return Durations(name, None, Unit.HOURS, NO_DATA, empty, None, 0)
    median, late = statistics.median(values), p90(values)
    text = f"median {span(median)}, p90 {span(late)}"
    return Durations(name, median, Unit.HOURS, text, detail, late, len(values))


def deploy_frequency(data: Data, window: Window) -> DeployFrequency:
    """Deployments that reached success; for a repo with none by the window's end, stable releases"""
    counts: dict[str, int] = {}
    if data.deployed:
        for d in data.deployments:
            if succeeded(d):
                counts[d["environment"]] = counts.get(d["environment"], 0) + 1
        source, kind, count = "deployments", "deploys", sum(counts.values())
        detail = ", ".join(f"{env} {n}" for env, n in sorted(counts.items()))
        empty = "no deployment reached success in the window"
    else:
        releases = in_window_releases(data, window)
        source, kind, count = "releases", "releases", len(releases)
        tags = " ".join(r.tag for r in releases[:SHOWN]) + (" ..." if len(releases) > SHOWN else "")
        detail = f"stable releases, no deployments: {tags}"
        empty = "no deployments, and no stable release in the window"
    rate = count / window.weeks if count else None
    text = NO_DATA if rate is None else f"{rate:.1f}/week ({count} {kind})"
    detail = detail if count else empty
    return DeployFrequency("Deploy frequency", rate, Unit.PER_WEEK, text, detail, source, count, counts)


def lead_time(data: Data, window: Window) -> Durations:
    """A merged PR's first commit to the stable release that first shipped it"""
    values = [h for _, h in lead_times(data, window)]
    shipped = sum(1 for r in in_window_releases(data, window) if r.tag in data.shipped)
    detail = f"{len(values)} PRs in {shipped} releases"
    return durations("Lead time for changes", values, detail, "no merged PR shipped by a stable release in the window")


def change_failure_rate(data: Data, window: Window) -> FailureRate:
    """Incidents over deployments; without deployments, blocker issues and hotfixes over releases"""
    opened = [i for i in (data.incidents if data.deployed else data.blockers) if timestamp(i["createdAt"]) in window]
    named = [f"#{i['number']}" for i in sorted(opened, key=lambda i: i["number"])]
    if data.deployed:
        total, source = sum(1 for d in data.deployments if succeeded(d)), "deployments"
        detail = f"{len(opened)} incidents / {total} deploys"
    else:
        releases = in_window_releases(data, window)
        hot = [r.tag for r in releases if r.tag in data.hotfixes]
        named += hot
        total, source = len(releases), "releases"
        detail = f"{len(opened)} blocker issues + {len(hot)} hotfixes / {total} releases"
    detail += f": {' '.join(named)}" if named else ""
    rate, text = share(len(named), total)
    detail = detail if total else f"no {source} in the window"
    return FailureRate("Change failure rate", rate, Unit.RATIO, text, detail, source, len(named), total)


def restored_at(issue: Node) -> dt.datetime | None:
    """An incident's first "healthy again" comment or its close, whichever is first"""
    moments = [timestamp(c["createdAt"]) for c in issue["comments"]["nodes"] if grammar.HEALTHY_AGAIN.match(c["body"])]
    if issue["closedAt"]:
        moments.append(timestamp(issue["closedAt"]))
    return min(moments) if moments else None


def time_to_restore(data: Data, window: Window) -> Restored:
    values, still = [], 0
    for issue in data.incidents:
        if timestamp(issue["createdAt"]) > window.end:
            continue
        done = restored_at(issue)
        if done is None or done > window.end:
            still += 1
        elif done in window:
            values.append(hours(timestamp(issue["createdAt"]), done))
    median = statistics.median(values) if values else None
    text = NO_DATA if median is None else f"median {span(median)}"
    detail = f"{len(values)} incidents restored" if values else "no incident restored in the window"
    return Restored("Time to restore", median, Unit.HOURS, text, f"{detail}, {still} open", len(values), still)


EMPTY_CLOSED = "no issue closed by a PR a stable release shipped in the window"


def issue_to_release(data: Data, window: Window) -> Durations:
    """Each counted issue, from its opening to the release that first shipped its PR"""
    values = [hours(c.opened, c.release.published) for c in closed_issues(data, window)]
    detail = f"{len(values)} issues closed by a PR a stable release shipped"
    return durations("Issue to release", values, detail, EMPTY_CLOSED)


def first_agent_comment(closed: Closed, bots: frozenset[str]) -> dt.datetime | None:
    """The first comment, oldest first, at or before the release that an agent wrote"""
    for comment in closed.issue["comments"]["nodes"]:
        at = timestamp(comment["createdAt"])
        if at > closed.release.published:
            return None
        if agent_wrote(comment, bots):
            return at
    return None


def issue_to_agent_comment(data: Data, window: Window) -> Durations:
    closed = closed_issues(data, window)
    found = [(c, first_agent_comment(c, data.bots)) for c in closed]
    values = [hours(c.opened, at) for c, at in found if at is not None]
    left = len(closed) - len(values)
    detail = f"{len(values)} issues; {left} with no agent comment by their release left out"
    empty = f"no agent comment by its release on any of {left} issues, all left out" if closed else EMPTY_CLOSED
    return durations("Issue to first agent comment", values, detail, empty)


def issue_to_pr(data: Data, window: Window) -> Durations:
    """A PR created before its issue counts negative, so the three stages sum to Issue to release"""
    values = [hours(c.opened, c.created) for c in closed_issues(data, window)]
    detail = f"{len(values)} issues, to the PR that closed them being opened"
    return durations("Issue to PR opened", values, detail, EMPTY_CLOSED)


def issue_to_pr_filed(data: Data, window: Window, by_agent: bool) -> Durations:
    who = "agent" if by_agent else "person"
    closed = [c for c in closed_issues(data, window) if agent_wrote(c.issue, data.bots) is by_agent]
    values = [hours(c.opened, c.created) for c in closed]
    detail = f"{len(values)} {who}-filed issues"
    empty = f"no {who}-filed issue closed by a PR a stable release shipped in the window"
    return durations(f"Issue to PR opened, {who}-filed", values, detail, empty)


def issue_to_pr_person(data: Data, window: Window) -> Durations:
    return issue_to_pr_filed(data, window, by_agent=False)


def issue_to_pr_agent(data: Data, window: Window) -> Durations:
    return issue_to_pr_filed(data, window, by_agent=True)


def pr_to_merge(data: Data, window: Window) -> Durations:
    values = [hours(c.created, c.merged) for c in closed_issues(data, window)]
    detail = f"{len(values)} issues, their PR's opening to its merge"
    return durations("PR opened to merged", values, detail, EMPTY_CLOSED)


def merge_to_release(data: Data, window: Window) -> Durations:
    values = [hours(c.merged, c.release.published) for c in closed_issues(data, window)]
    detail = f"{len(values)} issues, their PR's merge to its release"
    return durations("Merged to release", values, detail, EMPTY_CLOSED)


NO_MERGE = "no PR merged in the window"


def human_touch(data: Data, window: Window) -> HumanTouch:
    """The merges a person made or approved; an agent merging with a person's token counts as them"""
    pulls = merged_in(data, window)
    by_person = approved = touched = 0
    for pr in pulls:
        merger = person(pr["mergedBy"], data.bots)
        approver = approved_by_person(pr, data.bots)
        by_person += merger
        approved += approver
        touched += merger or approver
    rate, text = share(touched, len(pulls))
    detail = (
        f"{touched} of {len(pulls)} merges: {by_person} merged by a person, {approved} approved by one"
        " (an agent merging with a person's token counts as the person)"
    )
    detail = detail if pulls else NO_MERGE
    return HumanTouch("Human touch", rate, Unit.RATIO, text, detail, len(pulls), by_person, approved)


def agent_share(data: Data, window: Window) -> AgentShare:
    """The merges whose own work says an agent made them, and how many of those a person approved"""
    pulls = merged_in(data, window)
    made = [pr for pr in pulls if agent_made(pr)]
    gated = sum(approved_by_person(pr, data.bots) for pr in made)
    rate, text = share(len(made), len(pulls))
    detail = f"{len(made)} of {len(pulls)} merges agent-made; a person approved {gated} of them in a review"
    detail = detail if pulls else NO_MERGE
    return AgentShare("Agent share", rate, Unit.RATIO, text, detail, len(pulls), len(made), gated)


# -- the agent quality measures (spec 078) -------------------------------------------------------

NO_AGENT_PR = "no agent PR merged in the window"


def recorded(body: str) -> bool:
    """A review record (spec 055): a `review` pair opens the body (spec 160 part 3d)"""
    first = next(iter(codec.opening(body, question_family.REPO)), None)
    return isinstance(first, codec.Marker) and first.kind == "review"


def verdict(review: Node, bots: frozenset[str]) -> bool:
    """A review record by a bot, or an APPROVED or CHANGES_REQUESTED review by a trusted person; a
    pending review isn't submitted yet"""
    if review["state"] == "PENDING" or not review["submittedAt"]:
        return False
    if recorded(review["body"] or "") and bot_author(review["author"], bots):
        return True
    return (
        review["state"] in ("APPROVED", "CHANGES_REQUESTED")
        and person(review["author"], bots)
        and trusted_by(review["authorAssociation"], review["author"])
    )


def fix_commit(commit: Node, created: dt.datetime) -> bool:
    """One parent (a merge of the base has two), authored after the PR's creation: a rebase
    keeps author dates, so a commit written before the PR opened is none"""
    c = commit["commit"]
    return c["parents"]["totalCount"] == 1 and timestamp(c["authoredDate"]) > created


@dataclass(frozen=True, slots=True)
class Rework:
    """One agent PR's review rounds, fix commits, and first verdict"""

    number: int
    rounds: int  # distinct commits its verdicts were given at
    fixes: int
    created: dt.datetime
    first_verdict: dt.datetime | None

    @property
    def cycles(self) -> int:
        return max(self.rounds - 1, 0) + self.fixes


def rework(pr: Node, bots: frozenset[str]) -> Rework:
    verdicts = [r for r in pr["verdicts"]["nodes"] if verdict(r, bots)]
    rounds = len({(r.get("commit") or {}).get("oid") for r in verdicts})
    created = timestamp(pr["createdAt"])
    fixes = sum(fix_commit(c, created) for c in pr["commits"]["nodes"])
    first = min((timestamp(r["submittedAt"]) for r in verdicts), default=None)
    return Rework(pr["number"], rounds, fixes, created, first)


def reworks(data: Data, window: Window) -> list[Rework]:
    """The agent PRs merged in the window, the ones Agent share counts"""
    return [rework(pr, data.bots) for pr in data.pulls if measured(pr, window)]


def rework_cycles(data: Data, window: Window) -> ReworkCycles:
    name = "Rework cycles"
    found = reworks(data, window)
    if not found:
        return ReworkCycles(name, None, Unit.COUNT, NO_DATA, NO_AGENT_PR, 0, None, None)
    mean = statistics.mean(r.cycles for r in found)
    rounds = statistics.mean(r.rounds for r in found)
    fixes = statistics.mean(r.fixes for r in found)
    detail = f"{len(found)} agent PRs: mean {rounds:.1f} review rounds, {fixes:.1f} fix commits"
    return ReworkCycles(name, mean, Unit.COUNT, f"mean {mean:.1f}", detail, len(found), rounds, fixes)


def first_pass_merge_rate(data: Data, window: Window) -> FirstPass:
    found = reworks(data, window)
    first = sum(r.cycles == 0 for r in found)
    rate, text = share(first, len(found))
    detail = f"{first} of {len(found)} agent PRs merged with 0 rework cycles" if found else NO_AGENT_PR
    return FirstPass("First-pass merge rate", rate, Unit.RATIO, text, detail, first, len(found))


def review_times(data: Data, window: Window) -> list[tuple[int, float]]:
    """Each agent PR merged in the window with a verdict: its number and the hours from its
    creation to its first verdict"""
    return [(r.number, hours(r.created, r.first_verdict)) for r in reworks(data, window) if r.first_verdict]


def review_time(data: Data, window: Window) -> Durations:
    found = reworks(data, window)
    values = [h for _, h in review_times(data, window)]
    left = len(found) - len(values)
    detail = f"{len(values)} agent PRs; {left} with no verdict left out"
    empty = f"no verdict on any of {left} agent PRs, all left out" if found else NO_AGENT_PR
    return durations("Review time", values, detail, empty)


def plan_paths(body: str) -> tuple[str, ...]:
    """The backticked paths on the `Files:` lines of the body's one `## Plan`; none when it has no
    such plan or the lines name no path"""
    found = plan(body)
    lines = () if found is None else found.values(PlanField.FILES)
    return tuple(path for line in lines for path in grammar.BACKTICKED.findall(line))


def covered(changed: str, paths: Sequence[str]) -> bool:
    """The changed file equals a path, is under one ending in "/", or matches one as a glob"""
    return any(
        changed == p or (p.endswith("/") and changed.startswith(p)) or grammar.path_glob(p).fullmatch(changed)
        for p in paths
    )


def plan_match(data: Data, window: Window) -> PlanMatch:
    pulls = [pr for pr in data.pulls if measured(pr, window)]
    planned = [(pr, paths) for pr in pulls if (paths := plan_paths(pr["body"] or ""))]
    left = len(pulls) - len(planned)
    matched = sum(all(covered(f["path"], paths) for f in pr["files"]["nodes"]) for pr, paths in planned)
    rate, text = share(matched, len(planned))
    if planned:
        detail = (
            f"{matched} of {len(planned)} planned agent PRs changed only files their plan names;"
            f" {left} with no plan left out"
        )
    else:
        detail = f"no plan naming its files on any of {left} agent PRs, all left out" if pulls else NO_AGENT_PR
    return PlanMatch("Plan match", rate, Unit.RATIO, text, detail, matched, len(planned), left)


# -- spec 109: how much of the work a person decided GitHub credits to them ---------------------


@dataclass(frozen=True, slots=True)
class Decided:
    """A decided PR merged in the window: its deciders, and how its merge commit credits them"""

    people: tuple[str, ...]
    merge: DecidedMerge


def decided_merges(data: Data, window: Window) -> tuple[int, list[Decided]]:
    """How many PRs were merged in the window, and the decided ones among them, by number"""
    pulls = merged_in(data, window)
    found = []
    for pr in sorted(pulls, key=lambda pr: pr["number"]):
        decision = data.decisions.get(pr["number"])
        people = () if decision is None else tuple(deciders(decision, data.bots))
        if decision is not None and people:
            sha = (pr.get("mergeCommit") or {}).get("oid")
            both = credited(decision, people), written_as_decider(decision, people)
            found.append(Decided(people, DecidedMerge(pr["number"], sha, *both)))
    return len(pulls), found


def by_person(found: Sequence[Decided]) -> tuple[DecidedBy, ...]:
    """Each decider's counts, by login without case, the login as its first merge names it"""
    named: dict[str, str] = {}
    merges: dict[str, list[DecidedMerge]] = {}
    for one in found:
        for login in one.people:
            named.setdefault(login.lower(), login)
            merges.setdefault(login.lower(), []).append(one.merge)
    return tuple(
        DecidedBy(
            named[key],
            len(merges[key]),
            sum(m.credited for m in merges[key]),
            sum(m.written_as_decider for m in merges[key]),
        )
        for key in sorted(named)
    )


def decided_work(name: str, data: Data, window: Window, written: bool) -> DecidedWork:
    merges, found = decided_merges(data, window)
    pulls = tuple(one.merge for one in found)
    credits, writes = sum(m.credited for m in pulls), sum(m.written_as_decider for m in pulls)
    rate, text = share(writes if written else credits, len(found))
    if not found:
        detail = "no decided PR merged in the window"
    elif written:
        detail = f"{writes} of {len(found)} decided merges written as the decider with the agent as co-author"
    else:
        detail = (
            f"{credits} of {len(found)} decided merges credited to every decider;"
            f" {merges} merged, {merges - len(found)} with no decider"
        )
    people = by_person(found)
    return DecidedWork(name, rate, Unit.RATIO, text, detail, merges, len(found), credits, writes, people, pulls)


def decided_credited(data: Data, window: Window) -> DecidedWork:
    return decided_work("Decided work credited", data, window, written=False)


def decided_written(data: Data, window: Window) -> DecidedWork:
    return decided_work("Decided work written as the decider", data, window, written=True)


# -- spec 119: merges by origin --------------------------------------------------------------------


def trailers(message: str) -> list[tuple[str, str]]:
    """The trailer block of a commit message as git reads it: its last paragraph, when that
    isn't the first (git's title) and every line of it is `Token: value`; keys lowercased"""
    paragraphs = [p for p in grammar.PARAGRAPH_BREAK.split(message.replace("\r\n", "\n").strip()) if p.strip()]
    if len(paragraphs) < 2:
        return []
    found = []
    for line in paragraphs[-1].split("\n"):
        matched = grammar.TRAILER_LINE.match(line)
        if matched is None:
            return []
        found.append((matched[1].lower(), matched[2]))
    return found


def single(block: Sequence[tuple[str, str]], key: str) -> str | None:
    """The value of the one trailer named key (lowercase); None for none or several"""
    values = [value for name, value in block if name == key]
    return values[0] if len(values) == 1 else None


def origin_of(data: Data, pr: Node) -> OriginMerge:
    """The PR's merge origin: its merge commit's message, read only for the PRs merged in the
    window; no merge commit, or no message read, is unknown"""
    sha = (pr.get("mergeCommit") or {}).get("oid")
    decision = data.decisions.get(pr["number"])
    merge = None if decision is None else decision.merge
    block = trailers(merge["message"] or "") if sha is not None and merge is not None else []
    said = single(block, "shipmill-origin")
    origin = Origin(said) if said in set(Origin) else Origin.UNKNOWN
    return OriginMerge(pr["number"], sha, origin, single(block, "shipmill-session"))


def merges_by_origin(data: Data, window: Window) -> MergesByOrigin:
    found = tuple(sorted((origin_of(data, pr) for pr in merged_in(data, window)), key=lambda o: o.number))
    gate, steered, hand, unknown = (sum(o.origin is one for o in found) for one in Origin)
    rate, text = share(gate, len(found))
    detail = f"{gate} gate, {steered} steered, {hand} by hand, {unknown} unknown of {len(found)} merges"
    return MergesByOrigin(
        "Merges by origin",
        rate,
        Unit.RATIO,
        f"{text} gate" if found else text,
        detail if found else NO_MERGE,
        len(found),
        gate,
        steered,
        hand,
        unknown,
        found,
    )


MEASURES: tuple[Callable[[Data, Window], Measure], ...] = (
    deploy_frequency,
    lead_time,
    change_failure_rate,
    time_to_restore,
    issue_to_release,
    issue_to_agent_comment,
    issue_to_pr,
    issue_to_pr_person,
    issue_to_pr_agent,
    pr_to_merge,
    merge_to_release,
    human_touch,
    agent_share,
    decided_credited,
    decided_written,
    merges_by_origin,
    rework_cycles,
    first_pass_merge_rate,
    review_time,
    plan_match,
)
"""Each measure, in the order the report lists them"""


def measures(data: Data, window: Window) -> tuple[Measure, ...]:
    return tuple(measure(data, window) for measure in MEASURES)
