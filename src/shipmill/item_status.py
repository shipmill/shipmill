"""Spec 088: why one open issue or pull request is not closed. `shipmill status --item REF`
reads the item's own state first (item_state), then the picture's readings an explanation uses
(status.Facts, without the host's checks, #1469), plus one `gh pr view` for a pull request and
the land window at now, and names the item's bucket and every condition that keeps it open,
each with who clears it and how. A closed item names its merged fix and the first release
that carries it, or that it closed without one (#2001). It only reads (S-088-12)."""

import datetime as dt
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from shipmill import doctor, label_registry, model
from shipmill import start as predicate
from shipmill.agents import Filler, Login
from shipmill.autonomy import HOLD_LABEL, Autonomy, Source, StageKind, StageLevel
from shipmill.classify import DEFAULT_REF, Detected
from shipmill.config import CONFIG_PATH
from shipmill.decide import Level
from shipmill.errors import ReleaseError
from shipmill.gate import StateRunner, check_checkout
from shipmill.gitrepo import Git
from shipmill.item_links import (
    FAILED,
    PENDING,
    Holds,
    Links,
    OpenPull,
    Reach,
    check_of,
    local_holds,
    loops,
    merged,
    product_holds,
    waiters,
)
from shipmill.land_window import LandWindow
from shipmill.model import GOAL_HOLDER, HEAD_HOLDER, Condition, Holder, ItemRef, Kind, Step, Who
from shipmill.policy import Policy
from shipmill.pr_plan import _gate as _pr_gate
from shipmill.status import (
    CLOSED_STATES,
    READY_LABEL,
    Facts,
    Issue,
    Pull,
    Row,
    _row_numbers,
    gh_read,
    github,
    parked,
    stage_levels,
    to_land,
    to_merge,
    waiting,
)
from shipmill.triage_states import issue_bucket, stage_of
from shipmill.version import PATTERN, TAG_PREFIX, Version

NUMBER = re.compile(r"[1-9]\d*")
URL = re.compile(
    r"https://github\.com/(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/(?P<kind>issues|pull)/(?P<number>[1-9]\d*)"
    r"/?(?:[?#].*)?"
)
# a #N of this repo in a row's subject or detail, never one of owner/repo#N
OWN_NUMBER = re.compile(r"(?<![\w/#])#(\d+)\b")
GATE_IDLE = "GATE_IDLE"  # watch_state.py's row for an item handed to a session that wrote nothing on it
# S-092-14: a GATE_IDLE row's end for a hand the gate hands again after [agents] idle_days
HANDED_AGAIN = re.compile(
    r"; waits for a change, or is handed again (?P<at>\d{4}-\d\d-\d\d \d\d:\d\d) UTC to name what it waits on$"
)
GATE_RETRY = "GATE_RETRY"  # spec 089: its row for an item whose session ended error, held by the backoff
GATE_NO_GITHUB = "GATE_NO_GITHUB"  # S-095-9: its row for an item whose session never reached GitHub
GATE_PAUSED = "GATE_PAUSED"  # spec 089: its row for the credential's pause, which holds every launch
# what pauses the gate, by a GATE_PAUSED row's subject (spec 089, spec 095)
PAUSE_CAUSES = {
    "limit": "a usage limit",
    "auth": "a refused credential",
    "github_limit": "GitHub's rate limit",
    "disk": "a full disk",
}


SAID = {Kind.ISSUE: "an issue", Kind.PULL: "a pull request"}


# S-117-2: the kind of the step a gate session takes on an item of each stage it works
STAGE_STEP = {StageKind.TRIAGE: Step.TRIAGE, StageKind.FIX: Step.BUILD, StageKind.LAND: Step.LAND}


@dataclass(frozen=True, slots=True)
class Ref:
    """The item --item names: its number, and its kind when a URL gave one"""

    given: str
    number: int
    kind: Kind | None


@dataclass(frozen=True, slots=True)
class GoalRef:
    """S-106-25: the goal --item names, by its id in the direction"""

    given: str
    goal: str


GOAL = re.compile(r"G-[1-9]\d*")


def parse_item(text: str, repo: str) -> Ref | GoalRef:
    """S-106-25: a goal id, G-3, or what parse_ref reads"""
    given = text.strip()
    return GoalRef(given, given) if GOAL.fullmatch(given) else parse_ref(text, repo)


def parse_ref(text: str, repo: str) -> Ref:
    """S-088-2: a number, or a GitHub issue or pull request URL of repo (case-blind)"""
    given = text.strip()
    if NUMBER.fullmatch(given):
        return Ref(given, int(given), None)
    found = URL.fullmatch(given)
    if found is None:
        raise ReleaseError(
            f"--item {text!r} is neither a number, a goal id, nor a GitHub issue or pull request URL,"
            f" such as 12, G-3, or {github(repo)}/issues/12"
        )
    if found["repo"].casefold() != repo.casefold():
        raise ReleaseError(f"--item {text!r} is an item of {found['repo']}, not of {repo}; name {repo}'s own item")
    return Ref(given, int(found["number"]), Kind.ISSUE if found["kind"] == "issues" else Kind.PULL)


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    state: str  # a check run's conclusion or status, or a status context's state


@dataclass(frozen=True, slots=True)
class PullDetail:
    """One pull request's checks, review decision, and labels, from `gh pr view`"""

    checks: tuple[Check, ...]
    review: str
    labels: model.Labels
    # #2271: a spec pull request whose answer doesn't take every recommendation (D-49), read
    # only for the item `status --item` explains (read_spec_answer)
    revise: bool = False
    # #2625: the url of the answer the merge gate counts on its newest question, read only for
    # the item `status --item` explains (read_pull_answer)
    answer: str | None = None


def parse_pull_detail(text: str) -> PullDetail:
    return pull_detail(json.loads(text))


def pull_detail(raw: dict[str, Any]) -> PullDetail:
    checks = [Check(*check_of(c)) for c in raw.get("statusCheckRollup") or ()]
    labels = model.Labels.of(str(label["name"]) for label in raw.get("labels") or ())
    return PullDetail(tuple(checks), str(raw.get("reviewDecision") or ""), labels)


def read_pull_details(repo: str, run: StateRunner) -> dict[int, PullDetail]:
    """S-094-10: every open pull request's checks, review decision, and labels in one read"""
    fields = "number,statusCheckRollup,reviewDecision,labels"
    cmd = ["gh", "pr", "list", "-R", repo, "--json", fields, "-L", "1000"]
    return {int(p["number"]): pull_detail(p) for p in json.loads(gh_read(cmd, run, "gh pr list (checks and reviews)"))}


def read_pull_detail(repo: str, number: int, run: StateRunner) -> PullDetail:
    fields = "statusCheckRollup,reviewDecision,labels"
    cmd = ["gh", "pr", "view", str(number), "-R", repo, "--json", fields]
    return parse_pull_detail(gh_read(cmd, run, f"gh pr view {number}"))


# #2271: what a spec pull request's answer is read from, the shapes pr_gate.py's comments_of reads
SPEC_ANSWER_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      files(first: 100) { nodes { path changeType } }
      comments(last: 100) {
        nodes { body createdAt url authorAssociation author { __typename login } }
        pageInfo { hasPreviousPage }
      }
    }
  }
}
"""


def spec_answer_departs(text: str, number: int, bot_login: str | None, maintainers: Sequence[Filler]) -> bool:
    """#2271, D-49: whether pull request #number is a spec pull request whose newest
    needs-decision question on it has a counted answer that doesn't take every recommendation,
    as pr_gate.py's acceptance reads it NOT_RECOMMENDED: the spec is revised in the pull request
    and asked again. Read by pr_gate.py's own readers, never a second parse: a spec pull request
    is one that adds a spec file (added_specs, from the files GraphQL lists, its first 100), and
    the answer is retro.py's newest_answer_at after its newest_question, a relay of the bot's it
    refuses (relay_refusal) not counted, its whole_reply against takes_recommended. False for any
    other pull request, and while its question has no counted answer"""
    gate = _pr_gate()
    node = _answer_node(text, number)
    try:
        files = {str(f["path"]): str(f["changeType"]).lower() for f in node["files"]["nodes"]}
    except (KeyError, TypeError) as exc:
        raise ReleaseError(f"gh api graphql gave no files and comments of pull request #{number}: {exc!r}") from None
    if not gate.added_specs({"statuses": files}, number, None):
        return False
    found = _gate_answer(node, number, bot_login, maintainers)
    if found is None:
        return False
    reply, question = found
    said = gate.whole_reply(reply, frozenset({bot_login}) if bot_login else frozenset())
    return said is None or not gate.retro().takes_recommended(question, said)


def _answer_node(text: str, number: int) -> dict[str, Any]:
    """The pull request's node in SPEC_ANSWER_QUERY's answer"""
    try:
        node = json.loads(text)["data"]["repository"]["pullRequest"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ReleaseError(f"gh api graphql gave no files and comments of pull request #{number}: {exc!r}") from None
    if not isinstance(node, dict):
        raise ReleaseError(f"gh api graphql gave no files and comments of pull request #{number}: {node!r}")
    return node


def _gate_answer(
    node: dict[str, Any], number: int, bot_login: str | None, maintainers: Sequence[Filler]
) -> tuple[dict[str, Any], str] | None:
    """The answer pr_gate.py's acceptance counts on the pull request's newest needs-decision
    question, and that question's body: retro.py's newest_answer_at after its newest_question, a
    relay naming another comment than the question skipped (#2625), a relay of the bot's it
    refuses (relay_refusal) not counted, a withdrawn question skipped and a repeat read by the
    answer to the question it repeats (retro.py's live and answered_before, D-182); None while
    the question has no counted answer"""
    gate = _pr_gate()
    rt = gate.retro()
    try:
        comments, _ = gate.comments_of(node, f"#{number}")
    except gate.GateError as exc:
        raise ReleaseError(str(exc)) from None
    bots = frozenset({bot_login}) if bot_login else frozenset()
    comments = rt.live(comments, bots)  # D-182: a withdrawn question is skipped
    asked = gate.newest_question(comments, bots)
    if asked is None:
        return None
    mine = frozenset(f.key for f in maintainers if isinstance(f, Login))
    # D-182, #2737: a repeat of an answered question at the same head is read by that question's
    # answer; at another head the gate judges coverage, which this read can't, so it names none
    before = rt.answered_before(comments, asked, bots, mine)
    if before is not None and rt.head_of(str(comments[before]["body"])) == rt.head_of(str(comments[asked]["body"])):
        asked = before  # at the same head the gate's coverage of the answer is the repeat's own
    later = comments[asked + 1 :]
    answer = rt.newest_answer_at(later, bots, mine, rt.comment_id(comments[asked]))
    if answer is None:
        return None
    reply, question = later[answer[0]], str(comments[asked]["body"])
    if gate.by_bots(reply, bots) and rt.relay_refusal(question, rt.parse_relay(str(reply["body"]))) is not None:
        return None  # pr_gate.py counts no answer: the question stays open
    return reply, question


def counted_answer(text: str, number: int, bot_login: str | None, maintainers: Sequence[Filler]) -> str | None:
    """#2625: the url of the answer pr_gate.py's acceptance counts on pull request #number's
    newest needs-decision question (_gate_answer), from SPEC_ANSWER_QUERY's answer; None while
    there is none, or for one read without its url"""
    found = _gate_answer(_answer_node(text, number), number, bot_login, maintainers)
    url = None if found is None else found[0].get("url")
    return url if isinstance(url, str) and url else None


def read_spec_answer(
    repo: str, number: int, bot_login: str | None, maintainers: Sequence[Filler], run: StateRunner
) -> bool:
    """#2271: spec_answer_departs from one GraphQL read of the pull request's files and comments"""
    return read_pull_answer(repo, number, bot_login, maintainers, run)[0]


def read_pull_answer(
    repo: str, number: int, bot_login: str | None, maintainers: Sequence[Filler], run: StateRunner
) -> tuple[bool, str | None]:
    """spec_answer_departs (#2271) and counted_answer (#2625) from one GraphQL read of the pull
    request's files and comments"""
    owner, name = repo.split("/")
    cmd = ["gh", "api", "graphql", "-f", f"query={SPEC_ANSWER_QUERY}"]
    cmd += ["-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}"]
    said = gh_read(cmd, run, f"gh api graphql for #{number}'s answer")
    departs = spec_answer_departs(said, number, bot_login, maintainers)
    return departs, counted_answer(said, number, bot_login, maintainers)


@dataclass(frozen=True, slots=True)
class Explanation:
    repo: str
    number: int
    kind: Kind
    bucket: str
    conditions: tuple[Condition, ...]
    links: Links | None = None  # #1473: step, blocks, and closes, when read
    merge: Merger | None = None  # S-104-6: a pull request item's own merge: line, when read
    own: OpenPull | None = None  # S-104-10: a pull request item's own state, its one entry in --json's pulls
    answer: str | None = None  # #2625: the url of the answer the merge gate counts, when read
    start: StartRead | None = None  # S-130-15: the start predicate's answer, None for an explanation built without it

    @property
    def url(self) -> str:
        return f"{github(self.repo)}/{'pull' if self.kind is Kind.PULL else 'issues'}/{self.number}"

    def text(self) -> str:
        lines = [f"{self.repo}#{self.number} ({self.url}): {self.bucket}"]
        for c in self.conditions:
            lines += [f"  why:  {c.reason}", f"        clears: {c.who.text} ({c.clears})"]
        if self.merge is not None:
            lines.append(f"  merge:   {self.merge.reads}")
        if self.answer is not None:
            lines.append(f"  answer:  the merge gate counts {self.answer}")
        if self.links is not None:
            lines += self.links.lines()
        return "\n".join(lines) + "\n"

    def record(self) -> dict[str, object]:
        links = {} if self.links is None else self.links.record()
        if links and self.own is not None:  # S-104-10: a pull request item has one entry for itself
            links["pulls"] = [self.own.record(self.merge)]
        return {
            "repo": self.repo,
            "number": self.number,
            "kind": self.kind.value,
            "url": self.url,
            "bucket": self.bucket,
            "conditions": [c.record() for c in self.conditions],
            **links,
        }


# S-088-8: what a triaged issue's verdict waits on, and who clears it; an opportunity here is an
# opportunity issue itself (Issue.proposal), and a request handed to intake waits as below (#1643)
# S-117-2: each with the kind of the step that clears it
VERDICT_WAITS: dict[str, tuple[str, Who, str, Step | None]] = {
    "opportunity": (
        "waits on the maintainer to accept or decline it",
        Who.MAINTAINER,
        "accept or decline the opportunity",
        Step.ACCEPT,
    ),
    "feature": (
        "waits on its spec",
        Who.AGENT,
        "the spec gate opens its spec, which the maintainer approves",
        Step.TRIAGE,
    ),
    "clarify": ("waits on the reporter's answer", Who.PERSON, "the reporter answers on the issue", Step.PERSON),
    "needs a decision": ("waits on the maintainer's decision", Who.MAINTAINER, "decide on the issue", Step.DECIDE),
    "plan": (
        "waits on the maintainer's answer to the plan",
        Who.MAINTAINER,
        "accept or change the plan",
        Step.ACCEPT,
    ),
    "postponed": ("waits for a later release", Who.EVENT, "a stable release that makes triage revisit it", None),
    "won't fix": ("was declined and waits to be closed", Who.MAINTAINER, "close it", Step.DECIDE),
    "duplicate": ("is a duplicate and waits to be closed", Who.MAINTAINER, "close it", Step.DECIDE),
    "upstream": ("waits on the repo that owns the fault", Who.EVENT, "the upstream report closing", None),
}
# S-094-4: the verdicts whose holder is not their who's
VERDICT_HOLDER = {"postponed": Holder.POSTPONED, "upstream": Holder.ELSEWHERE}
CHILDREN = "children "  # triage_state.py's note of a parent starts with its children's progress
# #1611: an opportunity the maintainer accepted (labelled planned) is the spec gate's, not the maintainer's
ACCEPTED_WAITS = Condition(
    "triaged as opportunity and accepted: waits on triage's spec gate to give it a feature verdict",
    Who.AGENT,
    "triage's spec gate gives it a feature verdict and opens its spec",
    step=Step.TRIAGE,
)
# #1707: a goal plan the maintainer accepted, with items still to file, is product intake's
PLAN_ACCEPTED_WAITS = Condition(
    "triaged as plan and accepted: waits on product intake to file its items",
    Who.AGENT,
    "a product intake pass files its items",
    step=Step.INTAKE,
)
PLANS = "PLANS"  # watch_state.py's row `PLAN_DUE G-1; PLAN_ACCEPTED #N ...`, from intake_state.py --plans
PLAN_ACCEPTED = "PLAN_ACCEPTED "
PLAN_ANSWERED = "PLAN_ANSWERED "  # #2101: its part naming the plans with an answer intake takes up
# S-098-13: a held plan whose condition was met is product intake's to re-check, and the
# watch's PLAN_HELD row, `#N until <condition>; ...`, names each plan still held
PLAN_HOLD_MET = "PLAN_HOLD_MET "
PLAN_HOLD_MET_WAITS = Condition(
    "triaged as plan and held, and its hold was met: waits on product intake to re-check it",
    Who.AGENT,
    "a product intake pass posts the plan's re-check, then the plan waits on your answer again",
    step=Step.INTAKE,
)
PLAN_HELD = "PLAN_HELD"
HELD_PART = re.compile(r"#([1-9]\d*) until (\S+)")
# #1724: an accepted plan whose kept items have another parent (D-114) has no children, and
# the watch's PLAN_FILED row, `#N(another parent: #a, #b); ...`, names those items
PLAN_FILED = "PLAN_FILED"
FILED_PART = re.compile(r"#(?P<number>[1-9]\d*)\(another parent: (?P<items>#[1-9]\d*(?:, #[1-9]\d*)*)\)")
# spec 097: an accepted plan whose work closed is product intake's, to post its outcome
PLAN_DONE = "PLAN_DONE "
PLAN_DONE_WAITS = Condition(
    "triaged as plan and its work closed: waits on product intake to post its outcome",
    Who.AGENT,
    "a product intake pass posts the plan's outcome and closes it",
    step=Step.INTAKE,
)
SPEC_DUE = "SPEC_DUE"  # watch_state.py's row `ACCEPTED #N ...`: intake_state.py's ACCEPTED opportunities (spec 074)
# #1643: a request triaged as an opportunity that no open opportunity issue names yet is product
# intake's to group, not the maintainer's to accept
INTAKE_WAITS = Condition(
    "triaged as opportunity: waits for product intake to group it",
    Who.AGENT,
    "a product intake pass groups it",
    step=Step.INTAKE,
)


# #2054: triage_state.py's OPPORTUNITY_CLOSED, a request grouped into an opportunity that closed,
# is triage's to close; its note names the opportunity and how it closed
OPPORTUNITY_CLOSED = "OPPORTUNITY_CLOSED"
OPPORTUNITY_CLOSED_NOTE = re.compile(r"opportunity #(?P<number>[1-9]\d*) closed (?:planned|declined)")


def closed_opportunity_waits(note: str) -> Condition:
    """#2054: a request whose opportunity closed waits on a triage pass to close it, an agent's
    work the gate launches, never on product intake to group it"""
    closed = OPPORTUNITY_CLOSED_NOTE.fullmatch(note)
    if closed is None:
        raise ReleaseError(f"triage_state.py's {OPPORTUNITY_CLOSED} note is unreadable: {note!r}")
    return Condition(
        f"triaged as opportunity: grouped into #{closed['number']}, which closed: waits on triage to close it",
        Who.AGENT,
        "a triage pass closes it",
        step=Step.TRIAGE,
    )


def kept_waits(condition: str) -> Condition:
    """#2266: an opportunity issue the maintainer answered "keep it open until <condition>" waits
    on that condition, an event, never on the maintainer's accept or decline, until a request
    product intake groups into it edits its body (triage_state.py then drops the note)"""
    return Condition(
        f"triaged as opportunity: waits until {condition}",
        Who.EVENT,
        "the condition being met: product intake grouping a request into it brings it back to you to accept or decline",
    )


def accepts(facts: Rowed, issue: Issue) -> str | None:
    """S-094-6: the verdict the maintainer accepts or declines on the issue: a plan, or an
    opportunity issue itself (labelled opportunity or goal-plan, #1643); None for any other,
    and for an opportunity accepted by the goal its accept names (#2009, #2068): its goal, or
    its goal proposal, holds it, as explain reads it; #2266: and for one kept open on a
    condition, which holds it"""
    if issue.state != "TRIAGED" or issue.verdict not in ("opportunity", "plan") or issue.kept is not None:
        return None
    if issue.verdict == "opportunity" and issue.number in opportunity_states(facts):
        return None
    return issue.verdict if issue.verdict == "plan" or issue.proposal else None


def grouped_waits(facts: Facts, issue: Issue) -> list[Condition]:
    """#1643: a request an open opportunity issue names waits on that opportunity, an event, so
    it counts once, through the opportunity, and never as the maintainer's itself; #2101: as
    the opportunity's own state reads (grouped_state)"""
    found = []
    for n in issue.grouped:
        which, moves = grouped_state(facts, n)
        found.append(
            Condition(
                f"triaged as opportunity: grouped into #{n}, which {which}",
                Who.EVENT,
                f"#{n} {moves}; {facts.command} status --item {n} says what holds it",
            )
        )
    return found


OPPORTUNITY_PREFIX = "triaged as opportunity and "
BUILDING = ("IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD")  # triage's states of an issue its pull request builds


def grouped_state(facts: Facts, number: int) -> tuple[str, str]:
    """#2101: an opportunity's state, as a request grouped into it reads it, and what moves it,
    from the facts already read: a project head's state, accepted (the spec gate's, or its
    goal's), declined, or the maintainer's answer still to come; no read of its own"""
    product = projects(facts)
    head = product.heads.get(number)
    built = None if head is None else head_condition(facts, head, product)
    if built is not None:
        return f"is a project: {built.reason}", "moving on"
    if number in accepted(facts):
        return f"was {ACCEPTED_WAITS.reason.removeprefix(OPPORTUNITY_PREFIX)}", "moving on"
    goal_state = opportunity_states(facts).get(number)
    if goal_state is not None:
        return f"was {opportunity_condition(facts, goal_state).reason.removeprefix(OPPORTUNITY_PREFIX)}", "moving on"
    own = next((i for i in facts.issues if i.number == number), None)
    if own is not None and own.kept is not None:  # #2266: kept open on a condition
        return f"waits until {own.kept}", "meeting its condition"
    if own is None or (own.state == "TRIAGED" and own.verdict == "opportunity"):
        return "waits on the maintainer's answer", "accepted or declined"
    if own.state == "TRIAGED" and own.verdict == "won't fix":
        return "was declined and waits to be closed", "closed"
    if own.state in ("TRIAGED", *BUILDING):  # past its answer: triage reads it as any issue
        return "moves on as its own item", "moving on"
    return f"triage reads {own.state}", "moving on"  # a question waiting, or not yet triaged


def accepted(facts: Facts) -> frozenset[int]:
    """#1611: the opportunities intake_state.py reads ACCEPTED (open, labelled its --accepted-label,
    planned, and not yet handed off), as the watch's SPEC_DUE row names them; no read of its own"""
    return frozenset(int(n) for r in facts.rows if r.state == SPEC_DUE for n in OWN_NUMBER.findall(r.detail))


def plans_accepted(facts: Facts) -> frozenset[int]:
    """#1707: the plans intake_state.py reads PLAN_ACCEPTED (accepted, items still to file), as
    the watch's PLANS row names them in its PLAN_ACCEPTED part; no read of its own"""
    return frozenset(
        int(n)
        for r in facts.rows
        if r.state == PLANS
        for part in r.detail.split("; ")
        if part.startswith(PLAN_ACCEPTED)
        for n in OWN_NUMBER.findall(part)
    )


def plans_hold_met(facts: Facts) -> frozenset[int]:
    """S-098-13: the plans intake_state.py reads PLAN_HOLD_MET (held, the hold met, the
    re-check due), as the watch's PLANS row names them in its PLAN_HOLD_MET part"""
    return frozenset(
        int(n)
        for r in facts.rows
        if r.state == PLANS
        for part in r.detail.split("; ")
        if part.startswith(PLAN_HOLD_MET)
        for n in OWN_NUMBER.findall(part)
    )


def plans_done(facts: Facts) -> frozenset[int]:
    """Spec 097: the plans intake_state.py reads PLAN_DONE (accepted, every issue of its work
    closed), as the watch's PLANS row names them in its PLAN_DONE part"""
    return frozenset(
        int(n)
        for r in facts.rows
        if r.state == PLANS
        for part in r.detail.split("; ")
        if part.startswith(PLAN_DONE)
        for n in OWN_NUMBER.findall(part)
    )


def plans_answered(facts: Facts) -> frozenset[int]:
    """#2101: the plans intake_state.py reads PLAN_ANSWERED (an answer newer than the plan's
    revision: a decline, an edit, or an unclear accept, D-68's relay among them), as the watch's
    PLANS row names them in its PLAN_ANSWERED part"""
    return frozenset(
        int(n)
        for r in facts.rows
        if r.state == PLANS
        for part in r.detail.split("; ")
        if part.startswith(PLAN_ANSWERED)
        for n in OWN_NUMBER.findall(part)
    )


def answered_waits(facts: Facts) -> Condition:
    """#2101: an answered plan is product intake's to take up, on the gate's next PLANS hand,
    whose time a GATE_RETRY row of that hand gives when its backoff holds it"""
    hand = f"{PLANS} {facts.repo}".casefold()  # the hand's subject: its kind and this repo (Finding.brief)
    retry = next((r for r in facts.rows if r.state == GATE_RETRY and r.subject.casefold() == hand), None)
    when = "" if retry is None else f", on the gate's next PLANS hand {retry.detail.partition(': ')[0]}"
    return Condition(
        "triaged as plan and answered: waits on product intake to take up the answer",
        Who.AGENT,
        f"a product intake pass does what the answer says: closes, revises, or asks about the plan{when}",
        step=Step.INTAKE,
    )


def plans_filed(facts: Facts) -> dict[int, tuple[int, ...]]:
    """#1724: the accepted plans intake_state.py reads PLAN_FILED, each with its kept items
    that have another parent, from the watch's PLAN_FILED row; no read of its own"""
    found: dict[int, tuple[int, ...]] = {}
    for part in parts_of(facts, PLAN_FILED):
        filed = FILED_PART.fullmatch(part)
        if filed is None:
            raise unreadable(PLAN_FILED, part)
        found[int(filed["number"])] = tuple(int(n) for n in OWN_NUMBER.findall(filed["items"]))
    return found


def filed_waits(facts: Facts, items: tuple[int, ...]) -> list[Condition]:
    """#1724: an accepted plan with no children waits on its open items with another parent,
    each an event, as a plan moving through its children does (S-094-4); the open ones are
    those triage_state.py reads a line for, and all of them when it reads none"""
    opened = {i.number for i in facts.issues if i.state not in CLOSED_STATES and not i.closed}
    return [
        Condition(
            f"triaged as plan and accepted: waits on #{n}, an item with another parent, closing",
            Who.EVENT,
            f"#{n} closing; {facts.command} status --item {n} says what holds it",
            where=Holder.POSTPONED,
        )
        for n in ([n for n in items if n in opened] or items)
    ]


def plans_held(facts: Facts) -> dict[int, str]:
    """S-098-13: the plans intake_state.py reads PLAN_HELD, each with its condition as the
    hold names it, from the watch's PLAN_HELD row; no read of its own"""
    found: dict[int, str] = {}
    for r in facts.rows:
        if r.state != PLAN_HELD:
            continue
        for part in r.detail.split("; "):
            held = HELD_PART.fullmatch(part)
            if held is None:
                raise ReleaseError(f"watch_state.py's {PLAN_HELD} row is unreadable: {r.detail!r}")
            found[int(held[1])] = held[2]
    return found


def held_waits(until: str) -> Condition:
    """S-098-13: a held plan is postponed until its condition, an event, is met"""
    return Condition(
        f"held until {until}",
        Who.EVENT,
        f"the hold's condition met ({until}), then product intake re-checks the plan",
        where=Holder.POSTPONED,
    )


# S-106-25: the watch's --item rows of spec 106's states, each part a fixed form (watch_state.py's
# item_states): a goal's, a plan's, and a project head's, and the product's active projects
GOAL_STATE = "GOAL_STATE"
PLAN_STATE = "PLAN_STATE"
PROJECT_STATE = "PROJECT_STATE"
GOAL_PART = re.compile(
    r"(?P<goal>G-[1-9]\d*) (?P<state>GOAL_[A-Z]+) holder=(?P<holder>[a-z]+)"
    r"(?: by=(?P<by>[\w.+-]+))?(?: on=#(?P<on>[1-9]\d*))?"
)
PROPOSAL_PART = re.compile(r"#(?P<number>[1-9]\d*) GOAL_PROPOSED holder=(?P<holder>[a-z]+)")
PLAN_PART = re.compile(
    r"#(?P<number>[1-9]\d*) (?:(?P<state>PLAN_OPEN|PLAN_OVERDUE) answer_by=(?P<date>\d{4}-\d{2}-\d{2})"
    r"(?P<edited> edited)?"  # #2100: its body edited after its accept, which reads unread
    r"|PLAN_REPLACED replaced_by=#(?P<by>[1-9]\d*)|PLAN_ANSWERED answer=(?P<answer>edit))"
)
HEAD_PART = re.compile(
    r"#(?P<number>[1-9]\d*) (?P<state>PROJECT_[A-Z_]+) holder=(?P<holder>[a-z]+)"
    r"(?: check=#(?P<check>[1-9]\d*))?(?: held=(?P<held>label|check))?(?P<checked> checked)?"
)
# #2009: an accepted opportunity's state by the goal its accept names (watch_state.py's item_states)
OPPORTUNITY_STATE = "OPPORTUNITY_STATE"
OPPORTUNITY_PART = re.compile(
    r"#(?P<number>[1-9]\d*) (?:ACCEPTED_INTO goal=(?P<goal>G-[1-9]\d*)"
    r"|GOAL_PROPOSED proposal=#(?P<proposal>[1-9]\d*)|(?P<state>GOAL_PROPOSAL_DUE|NEEDS_GOAL))"
)
# #2068: the PLANS row's parts naming an accepted opportunity (watch_state.py's OPPORTUNITY_ACTION
# that OPPORTUNITY_PART reads)
OPPORTUNITY_ACTIONS = ("GOAL_PROPOSAL_DUE", "NEEDS_GOAL")
ACTIVE_PART = re.compile(r"active (?P<active>\d+) of (?P<limit>[1-9]\d*)")
OVERDUE_PART = re.compile(r"overdue (?P<ref>[\w.-]+/[\w.-]+#[1-9]\d*)")


@dataclass(frozen=True, slots=True)
class GoalState:
    """S-106-25: one goal's state as intake_state.py --goals reads it, or a goal proposal's"""

    state: str
    holder: Holder  # S-152-3: the row's word through model.GOAL_HOLDER
    goal: str | None = None
    number: int | None = None  # a goal proposal's issue
    by: str | None = None  # its horizon
    on: int | None = None  # the plan or project its state names


@dataclass(frozen=True, slots=True)
class HeadState:
    """S-106-25: one project head's state as intake_state.py --projects reads it"""

    number: int
    state: str
    check: int | None
    held: str | None  # a held head's reason: "label" (labelled held) or "check" (no check issue)
    holder: Holder  # S-152-5: the row's word through model.HEAD_HOLDER
    checked: bool = False  # a closing head whose check issue is closed: the check ran


@dataclass(frozen=True, slots=True)
class Projects:
    """S-106-25: the project heads, the product's active count under [agents] projects, and
    the product's overdue plans, as owner/repo#P"""

    heads: dict[int, HeadState]
    active: tuple[int, int] | None  # (K, N): K of N active; None without the limit
    overdue: tuple[str, ...]


class ReadRow(Protocol):
    """A watch_state.py row as the row readers read it: a status Row or a gate Finding"""

    @property
    def state(self) -> str: ...
    @property
    def detail(self) -> str: ...


class Rowed(Protocol):
    """What the row readers read: the rows of a read, a status read's facts or the listing's
    walk rows (S-141-1)"""

    @property
    def rows(self) -> Sequence[ReadRow]: ...


def parts_of(facts: Rowed, state: str) -> list[str]:
    return [part for r in facts.rows if r.state == state for part in r.detail.split("; ") if part]


def unreadable(state: str, part: str) -> ReleaseError:
    return ReleaseError(f"watch_state.py's {state} row is unreadable: {part!r}")


def holder_of(table: Mapping[str, Holder], state: str, part: str, word: str) -> Holder:
    """S-152-6: a row's holder word as the Holder its table maps it to; a word the table lacks
    is the row's unreadable part"""
    if word not in table:
        raise unreadable(state, part)
    return table[word]


def goal_states(facts: Facts) -> tuple[dict[str, GoalState], dict[int, GoalState]]:
    """S-106-25: each goal's state by its id and each goal proposal's by its number, from the
    watch's GOAL_STATE row; no read of its own"""
    goals: dict[str, GoalState] = {}
    proposals: dict[int, GoalState] = {}
    for part in parts_of(facts, GOAL_STATE):
        if (found := GOAL_PART.fullmatch(part)) is not None:
            on = int(found["on"]) if found["on"] else None
            holder = holder_of(GOAL_HOLDER, GOAL_STATE, part, found["holder"])
            goals[found["goal"]] = GoalState(found["state"], holder, found["goal"], None, found["by"], on)
        elif (proposal := PROPOSAL_PART.fullmatch(part)) is not None:
            number = int(proposal["number"])
            holder = holder_of(GOAL_HOLDER, GOAL_STATE, part, proposal["holder"])
            proposals[number] = GoalState("GOAL_PROPOSED", holder, number=number)
        else:
            raise unreadable(GOAL_STATE, part)
    return goals, proposals


def plan_states(facts: Rowed) -> dict[int, re.Match[str]]:
    """S-106-25: each open plan's answer date, or the plan that replaced it, from the watch's
    PLAN_STATE row"""
    found: dict[int, re.Match[str]] = {}
    for part in parts_of(facts, PLAN_STATE):
        plan = PLAN_PART.fullmatch(part)
        if plan is None:
            raise unreadable(PLAN_STATE, part)
        found[int(plan["number"])] = plan
    return found


def answer_dates(facts: Rowed) -> dict[int, str]:
    """S-094-17: each goal plan's answer date, "YYYY-MM-DD", from its own PLAN_STATE part when
    that is PLAN_OPEN or PLAN_OVERDUE, edited after its accept or not; a plan replaced or sent
    back has none, nor has one the row doesn't name (held, hold met, accepted, or left out of an
    --open-items read for an unreadable date); no read of its own"""
    return {n: plan["date"] for n, plan in plan_states(facts).items() if plan["state"] is not None}


def held_opportunities(facts: Rowed) -> list[str]:
    """#2068: the OPPORTUNITY_STATE parts a read holds without that row: the PLANS row's
    GOAL_PROPOSAL_DUE and NEEDS_GOAL parts. GOAL_PROPOSED comes from the row alone, which the
    --open-items read carries too (#2098): intake_state.py reads it only for an opportunity
    accepted with `accept new goal` whose parent is the App's open goal proposal (S-106-24),
    so `queue` and `status --item` read it alike (S-094-8); no read of its own"""
    return [
        f"#{n} {state}"
        for part in parts_of(facts, PLANS)
        for state in OPPORTUNITY_ACTIONS
        if part.startswith(f"{state} ")
        for n in OWN_NUMBER.findall(part)
    ]


def opportunity_states(facts: Rowed) -> dict[int, re.Match[str]]:
    """#2009: each accepted opportunity's state by the goal its accept names, from the watch's
    OPPORTUNITY_STATE row (an --item or --open-items read's, #2098), or, for one that row
    doesn't name, from the PLANS row (#2068, held_opportunities); no read of its own"""
    found: dict[int, re.Match[str]] = {}
    for part in [*held_opportunities(facts), *parts_of(facts, OPPORTUNITY_STATE)]:  # the row's last: it wins
        state = OPPORTUNITY_PART.fullmatch(part)
        if state is None:
            raise unreadable(OPPORTUNITY_STATE, part)
        found[int(state["number"])] = state
    return found


def opportunity_condition(facts: Facts, state: re.Match[str]) -> Condition:
    """#2009: an accepted opportunity's goal state (spec 106), who holds it, and what moves it"""
    accepted = "triaged as opportunity and accepted"
    if state["goal"] is not None:
        goal = state["goal"]
        return Condition(
            f"{accepted} into {goal}: waits on {goal}'s next plan to take it",
            Who.AGENT,
            f"a product intake pass proposes {goal}'s plan with it",
            step=Step.INTAKE,
        )
    if state["proposal"] is not None:
        proposal = state["proposal"]
        return Condition(
            f"{accepted} for a new goal: its goal proposal #{proposal} waits on your answer",
            Who.MAINTAINER,
            f"answer goal proposal #{proposal}; {facts.command} status --item {proposal} says what holds it",
            step=Step.ACCEPT,
        )
    if state["state"] == "GOAL_PROPOSAL_DUE":
        return Condition(
            f"{accepted} for a new goal: waits on a session to open its goal proposal",
            Who.AGENT,
            "a gate session opens a goal-proposal issue with it as its sub-issue",
            step=Step.INTAKE,
        )
    return Condition(
        f"{accepted} into no open goal: waits on a session to ask which goal it serves",
        Who.AGENT,
        "a gate session asks you once; you answer `accept G-<n>` or `accept new goal`",
        step=Step.INTAKE,
    )


def projects(facts: Facts) -> Projects:
    """S-106-25: the project heads, their product's active count, and its overdue plans, from
    the watch's PROJECT_STATE row"""
    heads: dict[int, HeadState] = {}
    active: tuple[int, int] | None = None
    overdue: list[str] = []
    for part in parts_of(facts, PROJECT_STATE):
        if (head := HEAD_PART.fullmatch(part)) is not None:
            check = int(head["check"]) if head["check"] else None
            holder = holder_of(HEAD_HOLDER, PROJECT_STATE, part, head["holder"])
            heads[int(head["number"])] = HeadState(
                int(head["number"]), head["state"], check, head["held"], holder, head["checked"] is not None
            )
        elif (count := ACTIVE_PART.fullmatch(part)) is not None:
            active = (int(count["active"]), int(count["limit"]))
        elif (late := OVERDUE_PART.fullmatch(part)) is not None:
            overdue.append(late["ref"])
        else:
            raise unreadable(PROJECT_STATE, part)
    return Projects(heads, active, tuple(overdue))


GOAL_BUCKETS = {
    "GOAL_PROPOSED": "proposed",
    "GOAL_WRITTEN": "written",
    "GOAL_PLANNED": "planned",
    "GOAL_MET": "met",
    "GOAL_DROPPED": "dropped",
    "GOAL_OVERDUE": "overdue",
}


def goal_condition(facts: Facts, goal: GoalState) -> Condition:
    """S-106-25: a goal's state, who holds it, and what moves it, as one condition"""
    status = f"{facts.command} status --item"
    if goal.state == "GOAL_PROPOSED":
        return Condition(
            "a goal proposal: waits on your answer",
            Who.MAINTAINER,
            "write the goal into the direction and close the proposal, or close it as not planned",
            step=Step.ACCEPT,
        )
    if goal.state == "GOAL_OVERDUE":
        return Condition(
            f"past its horizon {goal.by}: waits on a session to ask you to extend, rewrite, or drop it",
            Who.AGENT,
            "a gate session opens its goal-review question, then you extend, rewrite, or drop the goal",
            step=Step.INTAKE,
        )
    if goal.state in ("GOAL_MET", "GOAL_DROPPED"):
        said = GOAL_BUCKETS[goal.state]
        return Condition(f"{said}: the direction records it {said}", Who.EVENT, "nothing", where=Holder.NOBODY)
    if goal.state == "GOAL_WRITTEN" and goal.holder is Holder.MAINTAINER and goal.on is not None:
        return Condition(
            f"written: its plan #{goal.on} waits on your answer",
            Who.MAINTAINER,
            f"answer plan #{goal.on}; {status} {goal.on} says what holds it",
            step=Step.ACCEPT,
        )
    if goal.state == "GOAL_WRITTEN" and goal.holder is Holder.NOBODY:  # #1905: no plan is due
        return Condition(
            "written: no plan is due",
            Who.EVENT,
            "a plan falls due: a request, an accepted opportunity, or no open work serving it",
            where=Holder.NOBODY,
        )
    if goal.state == "GOAL_WRITTEN":
        return Condition(
            "written: a plan is due", Who.AGENT, "a product intake pass proposes its plan", step=Step.INTAKE
        )
    if goal.holder is Holder.MAINTAINER:  # planned, its check holds: the Met edit is the maintainer's to merge
        return Condition(
            "planned: its check holds, and the goal met waits on your merge",
            Who.MAINTAINER,
            "merge the pull request that adds `. Met: <date>` to the goal",
            step=Step.LAND,
        )
    through = "" if goal.on is None else f" (#{goal.on})"
    return Condition(
        f"planned: its projects run{through}",
        Who.AGENT,
        "its last project closing, when its check is read again",
        step=Step.BUILD,
    )


def plan_condition(plan: re.Match[str]) -> Condition:
    """S-106-25: an open plan's answer date, overdue past it, the plan that replaced it, or its
    send-back (#1925): an edit newer than its revision, product intake's to revise; a plan whose
    body was edited after its accept says so (#2100)"""
    if plan["answer"] is not None:
        return Condition(
            "triaged as plan and sent back with an edit: waits on product intake to revise it",
            Who.AGENT,
            "a product intake pass revises the plan, then the plan waits on your answer again",
            step=Step.INTAKE,
        )
    if plan["by"] is not None:
        return Condition(
            f"triaged as plan: replaced by #{plan['by']}, waits on product intake to close it",
            Who.AGENT,
            f"a product intake pass closes it as not planned for #{plan['by']}",
            step=Step.INTAKE,
        )
    overdue = "while it is overdue no held project of the product starts"
    if plan["edited"] is not None:  # #2100: an edit after the accept made the accept unread
        if plan["state"] == "PLAN_OVERDUE":
            return Condition(
                f"triaged as plan, edited after accept: answer due {plan['date']}, overdue",
                Who.MAINTAINER,
                f"accept the plan again, or change, decline, or hold it; {overdue}",
                step=Step.ACCEPT,
            )
        return Condition(
            "triaged as plan, edited after accept: waits on the maintainer's answer to the plan again,"
            f" answer by {plan['date']}",
            Who.MAINTAINER,
            "accept the plan again, or change it",
            step=Step.ACCEPT,
        )
    if plan["state"] == "PLAN_OVERDUE":
        return Condition(
            f"triaged as plan: answer due {plan['date']}, overdue",
            Who.MAINTAINER,
            f"accept, change, decline, or hold the plan; {overdue}",
            step=Step.ACCEPT,
        )
    return Condition(
        f"triaged as plan: waits on the maintainer's answer to the plan, answer by {plan['date']}",
        Who.MAINTAINER,
        "accept or change the plan",
        step=Step.ACCEPT,
    )


def held_for(facts: Facts, head: HeadState, product: Projects) -> Condition:
    """S-106-25: what a held project waits for: no overdue plan of the product, a free slot
    under [agents] projects, the maintainer's held label, or its turn after older held heads"""
    if product.overdue:
        ref = product.overdue[0]
        own = ref.rpartition("#")[0].casefold() == facts.repo.casefold()
        shown = f"#{ref.rpartition('#')[2]}" if own else ref
        return Condition(
            f"held: plan {shown} overdue",
            Who.MAINTAINER,
            f"answer plan {shown}, then its turn to start",
            step=Step.ACCEPT,
        )
    if product.active is not None and product.active[0] >= product.active[1]:
        active, limit = product.active
        return Condition(
            f"held: a free slot: {active} of {limit} active",
            Who.EVENT,
            "an active project of the product closing, then its turn to start",
            where=Holder.POSTPONED,
        )
    if head.held == "label":
        return Condition(
            "held: held by the maintainer",
            Who.MAINTAINER,
            f"remove the held label from #{head.number}, or its session does when its turn comes",
            step=Step.DECIDE,
        )
    return Condition(
        "held: its turn comes after the older held projects of the product",
        Who.EVENT,
        "the held projects ahead of it starting",
        where=Holder.POSTPONED,
    )


NO_WORK = "no part filed, 0 PR merged"  # triage_state.py's progress of a started project with no work


def unbuilt(facts: Facts, head: HeadState) -> bool:
    """#2101: a started head with no part filed and no pull request linked, as triage_state.py
    notes its check issue (`project #<head>: check waits on its work (no part filed, 0 PR
    merged)`); False when that note isn't read, as for a check issue of another repo"""
    check = next((i for i in facts.issues if i.number == head.check), None)
    work = None if check is None else CHECK_WAITS.fullmatch(check.note)
    return work is not None and int(work["head"]) == head.number and work["progress"] == NO_WORK


def head_condition(facts: Facts, head: HeadState, product: Projects) -> Condition | None:
    """S-106-25: an open project head's state, who holds it, and what moves it; None for a
    closed or stopped one"""
    check = "its check" if head.check is None else f"check #{head.check}"
    if head.state == "PROJECT_HELD":
        return held_for(facts, head, product)
    if head.state == "PROJECT_START_DUE":
        return Condition(
            "held, and its turn to start: waits on a session to file its check issue",
            Who.AGENT,
            "a gate session files its `Check:` issue as its sub-issue, or removes the held label",
            step=Step.INTAKE,
        )
    if head.state == "PROJECT_ACTIVE" and unbuilt(facts, head):
        return Condition(
            "an active project with no part filed and no pull request linked: nothing is being built yet",
            Who.AGENT,
            "triage takes it up as any issue (the spec gate first, for a feature), then its parts, or pull requests"
            f" saying `Part of #{head.number}`, build it",
            step=Step.TRIAGE,
        )
    if head.state == "PROJECT_ACTIVE":
        return Condition(
            "an active project: its parts are being built",
            Who.AGENT,
            f"its parts closing, then someone other than the builder runs {check}",
            step=Step.BUILD,
        )
    if head.state == "PROJECT_FOCUS":
        return Condition(
            "a project in focus: your steps on it come first",
            Who.MAINTAINER,
            f"your steps on its parts, then someone other than the builder runs {check}",
            step=Step.PERSON,
        )
    if head.state == "PROJECT_CLOSING" and head.checked:
        return Condition(
            f"closing: {check} ran and is closed, and the head waits on a session to close it",
            Who.AGENT,
            f"triage reads the head UNBLOCKED and a gate session closes it with a comment listing its"
            f" children, {check} among them, or you close it",
            step=Step.TRIAGE,
        )
    holds = check_holds(facts, head) if head.state == "PROJECT_CLOSING" else []
    if holds:  # #2188: the check can't be run while an item it waits on is open
        return Condition(
            f"closing: its work is done, and {check} {holds[0].reason}"
            + "".join(f", {c.reason.removeprefix('waits on ')}" for c in holds[1:]),
            Who.EVENT,
            f"{' and '.join(c.clears for c in holds)}, then someone other than the builder runs {check} and closes it",
            # held as the check is by these holds: elsewhere before postponed before nobody, as queue places them
            where=min((c.holder for c in holds), key=(Holder.ELSEWHERE, Holder.POSTPONED, Holder.NOBODY).index),
        )
    if head.state == "PROJECT_CLOSING":
        return Condition(
            f"closing: its work is done, and {check} waits to be run",
            Who.PERSON,
            f"someone other than the builder runs {check} and closes it",
            step=Step.PERSON,
        )
    if head.state == "PROJECT_IDLE":
        return Condition(
            "no change for 14 days: waits on a session to ask you to continue, hold, or stop it",
            Who.AGENT,
            "a gate session asks on it, then you answer continue, hold, or stop",
            step=Step.INTAKE,
        )
    if head.state == "PROJECT_STOP_DUE":
        return Condition(
            "a stop was asked: waits on a session to stop the project",
            Who.AGENT,
            "a gate session closes its parts and check issue and records the stop",
            step=Step.INTAKE,
        )
    return None


@dataclass(frozen=True, slots=True)
class GoalExplanation:
    """S-106-25: one goal's state, its holder, and what moves it, as a spec 094 condition"""

    repo: str
    goal: str
    bucket: str
    conditions: tuple[Condition, ...]

    @property
    def url(self) -> str:
        return f"{github(self.repo)}/blob/HEAD/docs/product.md"

    def text(self) -> str:
        lines = [f"{self.repo} {self.goal} ({self.url}): {self.bucket}"]
        for c in self.conditions:
            lines += [f"  why:  {c.reason}", f"        clears: {c.who.text} ({c.clears})"]
        return "\n".join(lines) + "\n"

    def record(self) -> dict[str, object]:
        return {
            "repo": self.repo,
            "goal": self.goal,
            "kind": "goal",
            "url": self.url,
            "bucket": self.bucket,
            "conditions": [c.record() for c in self.conditions],
        }


def explain_goal(facts: Facts, ref: GoalRef) -> GoalExplanation:
    """S-106-25: the goal's condition, then a hold's and the gate's when the PLANS row names it"""
    goal = goal_states(facts)[0].get(ref.goal)
    if goal is None:
        raise ReleaseError(
            f"--item {ref.given!r}: {ref.goal} is no goal of kind goal in {facts.repo}'s direction"
            f" (a standing measure and a goal of kind none have no state); {facts.command} product show lists them"
        )
    conditions = [goal_condition(facts, goal), *repo_conditions(facts, None)]
    if goal.state == "GOAL_OVERDUE":
        work = [r for r in facts.rows if r.state == PLANS and ref.goal in GOAL.findall(r.detail)]
        if work and facts.gate.agents is not None and not any(r.state == "HOLD" for r in facts.rows):
            conditions.append(
                Condition(
                    "the gate takes it up on a coming tick, in its tier order",
                    Who.AGENT,
                    "the next gate tick",
                    step=Step.INTAKE,
                )
            )
    return GoalExplanation(facts.repo, ref.goal, GOAL_BUCKETS[goal.state], tuple(dict.fromkeys(conditions)))


def not_open(ref: Ref, repo: str) -> ReleaseError:
    return ReleaseError(f"--item {ref.given!r}: #{ref.number} is no open issue or pull request of {repo}")


GONE = re.compile(r"\(HTTP 404\)|\(HTTP 410\)")  # gh api's error for a number with no item, or a deleted one


def item_state(repo: str, number: int, run: StateRunner) -> str | None:
    """#1469: the state of GitHub's issue or pull request numbered number, "open" or "closed",
    from its own state (the issues endpoint answers for both), read before anything else so a
    closed or missing item is answered at once; None for none, refused for any other answer"""
    cmd = ["gh", "api", f"repos/{repo}/issues/{number}", "--jq", ".state"]
    first = run(cmd)
    if first.returncode != 0 and GONE.search(first.stderr):
        return None
    state = (first.stdout if first.returncode == 0 else gh_read(cmd, run, f"gh api {cmd[2]}")).strip()
    if state not in ("open", "closed"):
        raise ReleaseError(f"gh api {cmd[2]} printed the state {state!r}, neither open nor closed")
    return state


# #2001: a closed item's closer, in one read: an issue's close reason and the closer of its
# last close (a pull request, or a commit with the pull requests it belongs to), or a pull
# request's own merge
_PULL_FIELDS = "number merged mergeCommit { oid } repository { nameWithOwner }"
CLOSED_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) {"
    " repository(owner: $owner, name: $name) { issueOrPullRequest(number: $number) { __typename"
    " ... on Issue { stateReason timelineItems(itemTypes: [CLOSED_EVENT], last: 1) { nodes {"
    " ... on ClosedEvent { closer { __typename"
    f" ... on PullRequest {{ {_PULL_FIELDS} }}"
    f" ... on Commit {{ associatedPullRequests(first: 5) {{ nodes {{ {_PULL_FIELDS} }} }} }}"
    " } } } } }"
    f" ... on PullRequest {{ {_PULL_FIELDS} }}"
    " } } }"
)
SHA = re.compile(r"[0-9a-f]{40}")
NO_FIX_REASONS = {"NOT_PLANNED": "closed as not planned", "DUPLICATE": "closed as a duplicate"}


@dataclass(frozen=True, slots=True)
class Fix:
    """The merged pull request that closed an item, and its merge commit"""

    pull: int
    commit: str


@dataclass(frozen=True, slots=True)
class Closure:
    """How a closed item closed: GitHub's close reason for an issue, and its merged fix"""

    kind: Kind
    reason: str | None  # an issue's stateReason, such as COMPLETED or NOT_PLANNED; None for a pull request
    fix: Fix | None


def _malformed(what: str, raw: object) -> ReleaseError:
    return ReleaseError(f"gh api graphql (closed item) answered a malformed {what}: {raw!r}")


def _fix_of(raw: object, repo: str) -> Fix | None:
    """A pull request node's merge, when it merged in repo; None for any other"""
    if not isinstance(raw, dict):
        raise _malformed("pull request", raw)
    number, merged, commit, where = raw.get("number"), raw.get("merged"), raw.get("mergeCommit"), raw.get("repository")
    if not isinstance(number, int) or not isinstance(merged, bool) or not isinstance(where, dict):
        raise _malformed("pull request", raw)
    if not merged or str(where.get("nameWithOwner", "")).casefold() != repo.casefold():
        return None
    oid = commit.get("oid") if isinstance(commit, dict) else None
    if not isinstance(oid, str) or SHA.fullmatch(oid) is None:
        raise _malformed("merge commit", commit)
    return Fix(number, oid)


def _closer_fix(closer: object, repo: str) -> Fix | None:
    """The merged pull request of repo a ClosedEvent's closer names: the pull request itself,
    or the first merged one a closing commit belongs to; None for no closer or another kind"""
    if closer is None:
        return None
    if not isinstance(closer, dict):
        raise _malformed("closer", closer)
    if closer.get("__typename") == "PullRequest":
        return _fix_of(closer, repo)
    if closer.get("__typename") == "Commit":
        pulls = closer.get("associatedPullRequests")
        nodes = pulls.get("nodes") if isinstance(pulls, dict) else None
        if not isinstance(nodes, list):
            raise _malformed("closing commit", closer)
        return next((f for f in (_fix_of(n, repo) for n in nodes) if f is not None), None)
    return None  # a project or another closer is no merged fix


def parse_closure(text: str, repo: str) -> Closure | None:
    """The closed item's Closure from CLOSED_QUERY's answer; None when no item has the number"""
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        raise _malformed("answer", text) from None
    data = out.get("data") if isinstance(out, dict) else None
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict) or "issueOrPullRequest" not in repository:
        raise _malformed("answer", out)
    item = repository["issueOrPullRequest"]
    if item is None:
        return None
    if not isinstance(item, dict):
        raise _malformed("item", item)
    if item.get("__typename") == "PullRequest":
        return Closure(Kind.PULL, None, _fix_of(item, repo))
    if item.get("__typename") != "Issue":
        raise _malformed("item", item)
    reason, events = item.get("stateReason"), item.get("timelineItems")
    nodes = events.get("nodes") if isinstance(events, dict) else None
    if (reason is not None and not isinstance(reason, str)) or not isinstance(nodes, list):
        raise _malformed("issue", item)
    if reason in NO_FIX_REASONS or not nodes:
        return Closure(Kind.ISSUE, reason, None)
    last = nodes[-1]
    if not isinstance(last, dict):
        raise _malformed("closed event", last)
    return Closure(Kind.ISSUE, reason, _closer_fix(last.get("closer"), repo))


def read_closure(repo: str, number: int, run: StateRunner) -> Closure | None:
    owner, _, name = repo.partition("/")
    cmd = ["gh", "api", "graphql", "-f", f"query={CLOSED_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"]
    cmd += ["-F", f"number={number}"]
    return parse_closure(gh_read(cmd, run, f"gh api graphql (closed #{number})"), repo)


@dataclass(frozen=True, slots=True)
class Released:
    """The first release tag that carries a commit, and the first stable one"""

    first: Version | None
    stable: Version | None


def fetch_tags(top: Path, run: StateRunner) -> None:
    """origin's tags, forced as shipped.py fetches them, since a bot moves major tags such as v0"""
    cmd = ["git", "-C", str(top), "fetch", "-q", "--force", "--tags", "origin"]
    proc = run(cmd)
    if proc.returncode != 0:
        raise ReleaseError(f"git fetch --tags origin failed (exit {proc.returncode}): {proc.stderr.strip()}")


def released(git: Git, commit: str) -> Released:
    """#2001: the release tags (v + a version, as shipped.py and the release read them) that
    contain commit, the lowest by version first, and the lowest stable one; after fetch_tags,
    a commit the checkout lacks is in no tag"""
    if SHA.fullmatch(commit) is None:
        raise ReleaseError(f"{commit!r} is no commit id")
    if not git.ok("cat-file", "-e", f"{commit}^{{commit}}"):
        return Released(None, None)
    names = git.run("tag", "--list", f"{TAG_PREFIX}*", "--contains", commit).split()
    tags = sorted(Version.of_tag(n) for n in names if PATTERN.fullmatch(n.removeprefix(TAG_PREFIX)))
    return Released(tags[0] if tags else None, next((v for v in tags if v.is_stable), None))


@dataclass(frozen=True, slots=True)
class ClosedExplanation:
    """#2001: a closed item's merged fix and the first release that carries it, or that it
    closed without one; read only, nothing is posted (D-69)"""

    repo: str
    number: int
    closure: Closure
    release: Released | None  # None without a fix

    @property
    def url(self) -> str:
        return f"{github(self.repo)}/{'pull' if self.closure.kind is Kind.PULL else 'issues'}/{self.number}"

    def said(self) -> str:
        fix, release = self.closure.fix, self.release
        if fix is None or release is None:
            if self.closure.kind is Kind.PULL:
                return "closed without merging"
            how = NO_FIX_REASONS.get(self.closure.reason or "")
            return "closed without a merged fix" if how is None else f"{how}, without a merged fix"
        done = "merged" if self.closure.kind is Kind.PULL else f"fixed by #{fix.pull}"
        if release.first is None:
            return f"{done}; no release carries it yet"
        if release.first.is_stable:
            return f"{done}; first released in {release.first.tag}"
        stable = "no stable release carries it yet" if release.stable is None else f"first stable {release.stable.tag}"
        return f"{done}; first released in {release.first.tag} (pre-release), {stable}"

    def text(self) -> str:
        return f"{self.repo}#{self.number} ({self.url}): closed\n  {self.said()}\n"

    def record(self) -> dict[str, object]:
        fix, release = self.closure.fix, self.release
        first = None if release is None else release.first
        stable = None if release is None else release.stable
        return {
            "repo": self.repo,
            "number": self.number,
            "kind": self.closure.kind.value,
            "url": self.url,
            "bucket": "closed",
            "state_reason": self.closure.reason,
            "fixed_by": None if fix is None else fix.pull,
            "merge_commit": None if fix is None else fix.commit,
            "release": None if first is None else first.tag,
            "release_stage": None if first is None else "stable" if first.is_stable else "pre-release",
            "stable_release": None if stable is None else stable.tag,
            "said": self.said(),
        }


def explain_closed(top: Path, repo: str, ref: Ref, run: StateRunner) -> ClosedExplanation:
    """#2001: the closed item's closer, in one GitHub read, and with a merged fix the release
    tags that carry its merge commit, after one fetch of origin's tags; a URL of the other kind
    is refused as an open item's is"""
    closure = read_closure(repo, ref.number, run)
    if closure is None:
        raise not_open(ref, repo)
    if ref.kind is not None and ref.kind is not closure.kind:
        raise ReleaseError(
            f"--item {ref.given!r}: #{ref.number} of {repo} is {SAID[closure.kind]} that closed, not {SAID[ref.kind]}"
        )
    if closure.fix is None:
        return ClosedExplanation(repo, ref.number, closure, None)
    fetch_tags(top, run)
    return ClosedExplanation(repo, ref.number, closure, released(Git(top), closure.fix.commit))


def _find(facts: Facts, ref: Ref) -> tuple[Kind, Issue | None, Pull | None]:
    issue = next(
        (i for i in facts.issues if i.number == ref.number and i.state not in CLOSED_STATES and not i.closed), None
    )
    pull = next((p for p in facts.pulls if p.number == ref.number), None)
    kind = Kind.ISSUE if issue is not None else Kind.PULL if pull is not None else None
    if kind is None:
        raise not_open(ref, facts.repo)
    if ref.kind is not None and ref.kind is not kind:
        raise ReleaseError(
            f"--item {ref.given!r}: #{ref.number} of {facts.repo} is an open {SAID[kind]}, not {SAID[ref.kind]}"
        )
    return kind, issue, pull


def bucket(facts: Facts, number: int, kind: Kind) -> str:
    """S-088-3: the label of the picture's line the item is on (item_lines' order), else open"""
    wait = waiting(facts)
    if number in (wait.issues if kind is Kind.ISSUE else wait.pulls):
        return "needs decision"
    if kind is Kind.ISSUE:
        if any(o.issue == number for o in facts.upgrades):
            return "upgrade"
        return issue_bucket(next(i.state for i in facts.issues if i.number == number))  # S-127-7
    merge = to_merge(facts)
    if number in to_land(facts.rows) and number not in merge:
        return "to land"
    if number in merge:
        return "to merge"
    held = parked(facts.rows)
    if any(n == number for n, _ in (*held.people, *held.waits)):
        return "parked"
    if any(p.number == number and p.draft for p in facts.pulls):
        return "drafts"
    return "open"


def names(r: Row, number: int) -> bool:
    return any(int(n) == number for n in OWN_NUMBER.findall(f"{r.subject} {r.detail}"))


def _level(facts: Facts, stage: str) -> StageLevel:
    return next(level for level in stage_levels(facts.autonomy, facts.environments, facts.rows) if level.stage == stage)


def repo_conditions(facts: Facts, stage: str | None) -> list[Condition]:
    """S-088-5: a hold, no gate, and the item's stage below act, each the maintainer's"""
    found = []
    holds = [n for r in facts.rows if r.state == "HOLD" for n in OWN_NUMBER.findall(r.subject)[:1]]
    for n in holds:
        found.append(
            Condition(
                f"the {HOLD_LABEL} issue #{n} holds what the gate does",
                Who.MAINTAINER,
                f"close #{n} once it can go on",
                step=Step.DECIDE,
            )
        )
    if stage is None:  # what no gate or a level holds back is the gate's work only
        return found
    if facts.gate.agents is None:
        found.append(
            Condition(
                f"no gate works on it: no [agents] in {CONFIG_PATH}",
                Who.MAINTAINER,
                f"add [agents] to {CONFIG_PATH}, or do the step by hand",
                step=Step.DECIDE,
            )
        )
        return found
    level = _level(facts, stage)
    if level.source is Source.HOLD:
        return found  # the hold's condition says it
    if level.effective is Autonomy.OBSERVE:
        found.append(
            Condition(
                f"[autonomy] {stage} is observe: no session acts on it",
                Who.MAINTAINER,
                f'set {stage} = "propose" or "act" in [autonomy], or do it by hand',
                step=Step.DECIDE,
            )
        )
    elif level.effective is Autonomy.PROPOSE and stage != StageKind.LAND:
        found.append(
            Condition(
                f"[autonomy] {stage} is propose: a session proposes and waits for your answer",
                Who.MAINTAINER,
                f'answer the proposal on it, or set {stage} = "act" in [autonomy]',
                step=Step.DECIDE,
            )
        )
    return found


# #1981: a GATE_IDLE row's detail ends with the item its hand waits on (handed.json's waits,
# D-111), `waits on <owner/repo>#<N>` (S-092-14), a hand with wake's `, handed it after <n> d idle,` too
IDLE_WAITS = re.compile(
    r": session [^\s,]+(?:, handed it after \d+ d idle,)? wrote nothing on it; waits on"
    r" (?P<ref>[\w.-]+/[\w.-]+#[1-9]\d*)$"
)


# D-168: a GATE_IDLE row's start, the hand's at in UTC to the minute (watch_state.py's idle_rows)
IDLE_SINCE = re.compile(r"idle since (?P<at>\d{4}-\d\d-\d\d \d\d:\d\d) UTC \(")


def conflicting(facts: Facts, number: int) -> str | None:
    """D-168: the base branch of the open pull request number when GitHub reads it conflicting
    with it (DIRTY); None for an issue, or a pull request that doesn't, or whose state GitHub
    hasn't computed yet (UNKNOWN)"""
    return next((p.base for p in facts.pulls if p.number == number and p.merge == "DIRTY"), None)


def rehanded(facts: Facts, row: Row, base: str) -> Condition:
    """D-168: what a pull request that conflicts with base says when the watch reads its hand
    idle: the walk never does, so the gate hands it to a session again once [agents]
    retry_hours pass after its hand, at the time the row's hand gives, or on a coming tick once
    that time is past"""
    found = IDLE_SINCE.match(row.detail)
    if found is None or facts.gate.agents is None:
        raise ReleaseError(f"a GATE_IDLE row without its hand's time: {row.text()[:200]}")
    at = dt.datetime.strptime(found["at"], "%Y-%m-%d %H:%M").replace(tzinfo=dt.UTC)
    again = at + dt.timedelta(hours=facts.gate.agents.retry_hours)
    if again > facts.now:
        when = f"after {again:%Y-%m-%d %H:%M} UTC, [agents] retry_hours after its last hand"
    else:
        when = "on a coming tick, its last hand past [agents] retry_hours"
    return Condition(
        f"the gate hands it to a session again {when}: a pull request that conflicts with {base} is never read idle"
        " (D-168)",
        Who.AGENT,
        "that session rebases it, or writes on it why it can't",
        step=Step.LAND,
    )


def idle_waits(facts: Facts, number: int) -> ItemRef | None:
    """#1981: the item, owner/name#N, the gate's idle hand on the item waits on: the one its
    subject's newest waits-on marker by the bot named when the gate marked it idle (D-111), as
    its GATE_IDLE row names it; None without one, with no gate or under a hold (as
    gate_conditions), or when it names an item of this repo no longer open, which holds nothing;
    and for a pull request parked for the maintainer's merge, which waits on that alone (#2313),
    or one that conflicts with its base, which is never read idle (D-168)"""
    if facts.gate.agents is None or any(r.state == "HOLD" for r in facts.rows):
        return None
    if parked_for_maintainer(facts, number) is not None or conflicting(facts, number) is not None:
        return None
    for r in facts.rows:
        found = IDLE_WAITS.search(r.detail) if r.state == GATE_IDLE and names(r, number) else None
        if found is not None:
            ref = ItemRef.parse(found["ref"])  # S-153-4: parsed once, where the row is read
            mine = ref.repo.casefold() == facts.repo.casefold()
            opened = {i.number for i in facts.issues if i.state not in CLOSED_STATES and not i.closed}
            if not mine or (ref.number != number and ref.number in opened | {p.number for p in facts.pulls}):
                return ref
    return None


def idle_wait(facts: Facts, on: ItemRef) -> Condition:
    """#1981: what an idle item whose hand waits on another item says: it waits on that item,
    held where that item is, and the gate hands it again once that item changes (D-111)"""
    mine = on.repo.casefold() == facts.repo.casefold()
    clears = f"{on} changing, which hands it again"
    return Condition(
        f"waits on {on}, as the agent's hold on it says",
        Who.EVENT,
        f"{clears}; {facts.command} status --item {on.number} says what holds it" if mine else clears,
        where=None if mine else Holder.ELSEWHERE,
    )


@dataclass(frozen=True, slots=True)
class StartRead:
    """S-130-15: whether an issue is a candidate for build work (it carries a start record,
    S-130-11), and every clause of the start predicate that holds it, in their order"""

    candidate: bool
    holds: tuple[predicate.Held, ...] = ()

    def __post_init__(self) -> None:
        if self.holds and not self.candidate:
            raise ValueError("only a candidate for build work is held by the start predicate")

    def record(self) -> dict[str, object]:
        if not self.candidate:
            return {"candidate": False}
        return {
            "candidate": True,
            "holds": [
                {"clause": h.clause.value, "reason": h.reason, "clears": h.clears, "holder": h.holder}
                for h in self.holds
            ],
        }


NO_CANDIDATE = StartRead(False)
# S-130-15: a held clause's holder as a condition's who, where, and step kind; an item's own ref
# (the blocker, spec, and revert clauses on this repo's item) is an event's, as a waits-on condition
HELD_AS: dict[str, tuple[Who, Holder | None, Step | None]] = {
    predicate.MAINTAINER: (Who.MAINTAINER, None, Step.DECIDE),
    predicate.AGENT: (Who.AGENT, None, Step.LAND),
    predicate.ELSEWHERE: (Who.EVENT, Holder.ELSEWHERE, None),
    predicate.NOBODY: (Who.EVENT, None, None),
}
# S-130-16: the holders queue places a held candidate on itself, each a line of its own
HELD_ON = {
    predicate.MAINTAINER: Holder.MAINTAINER,
    predicate.AGENT: Holder.AGENT,
    predicate.ELSEWHERE: Holder.ELSEWHERE,
    predicate.NOBODY: Holder.NOBODY,
}


def start_facts(facts: Facts) -> predicate.Facts:
    """S-130-15, S-130-16: what the start predicate's clauses read, from status's own reads and
    built by the code the walk builds its with (start.gather): the open pull requests with their
    heads and needs-decision labels, the items waiting on the maintainer's answer counted as the
    walk counts them (the numbers of watch_state.py's NEEDS_DECISION rows, as questions_room
    does, so an answered question no longer counts) against [agents] questions, and [agents]
    wip against the agents' issues triage_state.py --wip counts in progress. Neither status nor
    queue reads claims, so the claim clause holds nothing here;
    nor the list read, whose blocked-by relations and Depends on lines the start record's
    blocker holds carry (S-130-11)"""
    asked = waiting(facts)
    named = frozenset([*asked.issues, *asked.pulls])
    pulls = tuple(predicate.OpenPull(p.number, p.branch, p.fork, p.asked) for p in facts.pulls)
    waits = sorted(set(_row_numbers(facts.rows, "NEEDS_DECISION")))
    agents = facts.gate.agents
    room = None
    if agents is not None and agents.wip is not None:
        opened = (i for i in facts.issues if i.state not in CLOSED_STATES and not i.closed)
        room = predicate.Room(agents.wip, tuple(sorted(i.number for i in opened if i.flight)))
    questions = None if agents is None else agents.questions
    return predicate.gather(facts.repo, pulls, named, questions=questions, waiting=waits, wip=room)


def start_read(facts: Facts, issue: Issue, found: predicate.Facts | None = None) -> StartRead:
    """S-130-15: the start predicate's answer for the issue, from found (start_facts' when None)"""
    if issue.start is None:
        return NO_CANDIDATE
    read = start_facts(facts) if found is None else found
    return StartRead(True, predicate.holds(predicate.Candidate(issue.number, issue.start), read, facts.now))


def held_condition(held: predicate.Held) -> Condition:
    """S-130-15: a clause that holds a candidate as its condition, with its holder and clears"""
    if held.holder in HELD_AS:
        who, where, step = HELD_AS[held.holder]
    elif predicate.ITEM.fullmatch(held.holder) is not None:
        who, where, step = Who.EVENT, None, None  # this repo's item: placed as the item it waits on
    else:
        raise ReleaseError(f"the start predicate's {held.clause} clause names {held.holder!r}, which holds nothing")
    return Condition(held.reason, who, held.clears, where=where, step=step)


def gate_conditions(facts: Facts, number: int, kind: Kind, stage: str | None) -> list[Condition]:
    """S-088-9: the gate's work is the rows it starts a session on (their agent mark), and the
    open pull requests unless land is observe (gate.decide); an item it handed to a session that
    wrote nothing on it waits for a change (GATE_IDLE), or on the open item its hand waits on
    (#1981); one whose session never reached GitHub waits on the maintainer's fix of the gate's
    grants or token (GATE_NO_GITHUB, S-095-9); one whose session ended error waits for
    its backoff (GATE_RETRY), and while the sessions' credential is paused the gate takes up
    nothing (GATE_PAUSED), each said instead of "the gate takes it up on a coming tick" (S-089-13).
    A pull request parked for the maintainer's merge reads no GATE_IDLE: the maintainer's merge,
    its own condition, is what clears it, and the gate hands it to no session (#2313). One that
    conflicts with its base reads no GATE_IDLE either: the gate hands it again after retry_hours
    (D-168, rehanded)"""
    if facts.gate.agents is None or any(r.state == "HOLD" for r in facts.rows):
        return []
    never = next((r for r in facts.rows if r.state == GATE_NO_GITHUB and names(r, number)), None)
    if never is not None:  # S-095-9: a dead end the maintainer clears, its fix the gate's grants or token
        return [Condition(f"the gate's {never.detail}", Who.MAINTAINER, never.fix or "the gate's grants", held=True)]
    retry = [r for r in facts.rows if r.state == GATE_RETRY and names(r, number)]
    if retry:
        return [Condition(f"the gate hands it again {retry[0].detail}", Who.AGENT, "the backoff's end", held=True)]
    parked_merge = kind is Kind.PULL and parked_for_maintainer(facts, number) is not None
    idle = [] if parked_merge else [r for r in facts.rows if r.state == GATE_IDLE and names(r, number)]
    base = conflicting(facts, number)
    if idle and base is not None:  # D-168: a conflicting pull request is never read idle
        return [rehanded(facts, idle[0], base)]
    on = idle_waits(facts, number)
    if on is not None:
        return [idle_wait(facts, on)]
    if idle:
        again = HANDED_AGAIN.search(idle[0].detail)  # S-092-15: when the gate hands it again, if it will
        if again is not None:
            return [
                Condition(
                    "the gate handed it to a session that wrote nothing on it; it waits for a change, or the gate"
                    f" hands it again {again['at']} UTC to name what it waits on",
                    Who.EVENT,
                    f"a new comment, push, or label on it, or {again['at']} UTC",
                    held=True,
                )
            ]
        return [
            Condition(
                "the gate handed it to a session that wrote nothing on it; it waits for a change",
                Who.EVENT,
                "a new comment, push, or label on it",
                held=True,
            )
        ]
    land = _level(facts, StageKind.LAND).effective
    work = [
        r
        for r in facts.rows
        if names(r, number)
        and (r.agent or (r.state == "PRS_OPEN" and kind is Kind.PULL and land is not Autonomy.OBSERVE))
    ]
    level = None if stage is None else _level(facts, stage).effective
    # S-127-8: an issue in the land stage (AGENT_DRAFT) is handed whenever land isn't observe, as the walk hands it
    handed = level is Autonomy.ACT or (
        kind is Kind.ISSUE and stage == StageKind.LAND and level is not None and level is not Autonomy.OBSERVE
    )
    if not work or stage is None or not handed:
        return []
    paused = next((r for r in facts.rows if r.state == GATE_PAUSED), None)
    if paused is not None:  # spec 089: the credential's pause holds every launch, spec 095: the host's
        cause = PAUSE_CAUSES.get(paused.subject, "a refused credential")
        until = paused.detail.partition(": ")[0]  # `until <when>`, its time holding no ": "
        if paused.subject in ("limit", "github_limit"):
            who, clears = Who.EVENT, "the limit's reset"
        elif paused.subject == "disk":
            who, clears = Who.MAINTAINER, paused.fix or "free disk space"
        else:
            who, clears = Who.MAINTAINER, paused.fix or "a new token"
        return [Condition(f"the gate starts no session {until}, paused by {cause}", who, clears, held=True)]
    return [
        Condition(
            "the gate takes it up on a coming tick, in its tier order",
            Who.AGENT,
            "the next gate tick",
            step=STAGE_STEP[StageKind(stage)],
        )
    ]


WAIT = re.compile(r"(?P<ref>[\w.-]+/[\w.-]+#\d+):(?P<state>\w+)")
WINDOW = re.compile(r"veto window of (?P<pr>#\d+) until (?P<until>\S+)")


HELD_PROJECT = re.compile(r"project #(?P<head>[1-9]\d*) held")
# S-106-29: triage_state.py's notes on a started project's check issue and head
CHECK_WAITS = re.compile(r"project #(?P<head>[1-9]\d*): check waits on its work(?: \((?P<progress>[^)]*)\))?")
CHECK_DUE = re.compile(r"project #(?P<head>[1-9]\d*): check #(?P<check>[1-9]\d*) due\b.*")


def landing_conditions(facts: Facts, ready: Sequence[OpenPull], window: LandWindow | None) -> list[Condition]:
    """#2309: the open, non-draft pull requests that close the item, as its own read gives them,
    each read as an issue's open pull request is, then, for one of this repo, what holds its
    merge (pull_conditions), from the state that read gave: no read of its own"""
    home = facts.repo
    found = []
    for p in ready:
        shown = p.ref.shown(home)
        own = p.ref.repo.casefold() == facts.repo.casefold()
        more = f"; {facts.command} status --item {p.ref.number} says what holds it" if own else ""
        where = None if own else Holder.ELSEWHERE  # S-094-4: a wait on another repo's item
        found.append(Condition(f"its pull request {shown} is open", Who.EVENT, f"{shown} merging{more}", where=where))
        if own:
            pull = Pull(p.ref.number, p.draft, p.merge_state, p.base)
            detail = PullDetail(tuple(Check(name, state) for name, state in p.checks), "", p.labels)
            found += [replace(c, reason=f"{shown}: {c.reason}") for c in pull_conditions(facts, pull, detail, window)]
    return found


def issue_conditions(
    facts: Facts,
    issue: Issue,
    ready: Sequence[OpenPull] = (),
    window: LandWindow | None = None,
    start: StartRead = NO_CANDIDATE,
) -> list[Condition]:
    """S-088-6, S-088-8: the issue's triage_state.py state and its note; S-106-25: a project
    head's state first, a goal proposal's, and an open plan's answer date (#2100); #2309: a held
    head with a ready pull request that closes it (ready, from the item's own read) reads that
    pull request in place of its hold. S-130-15: a candidate the start predicate holds reads
    one condition per clause that holds it, in place of its state's"""
    product = projects(facts)
    head = product.heads.get(issue.number)
    found = None if head is None else head_condition(facts, head, product)
    if found is not None:
        # a held head's note, and a done project's (its closing state says so), add nothing
        held = issue.state == "BLOCKED" and any(r.fullmatch(issue.note) for r in (HELD_PROJECT, CHECK_DUE))
        landing = landing_conditions(facts, ready, window) if head is not None and head.state == "PROJECT_HELD" else []
        return [*(landing or [found]), *([] if held else state_conditions(facts, issue))]
    proposal = goal_states(facts)[1].get(issue.number)
    if proposal is not None:
        return [goal_condition(facts, proposal)]
    if start.holds:
        return [held_condition(h) for h in start.holds]
    dated = plan_states(facts).get(issue.number) if issue.state not in ("TRIAGED", "NEEDS_DECISION") else None
    if dated is not None and dated["state"] is not None:
        # #2100: a plan open for an answer that triage reads otherwise (BLOCKED on its children,
        # say) names its own intake state first, beside triage's; TRIAGED reads it as its verdict,
        # and NEEDS_DECISION's question is the answer it waits on
        return [plan_condition(dated), *state_conditions(facts, issue)]
    return state_conditions(facts, issue)


# Spec 111 (#1889): a postpone's paths triage_state.py reads by time against the default
# branch, in a checkout with docs/product.md, as its DIRECTION_PATHS
DIRECTION_PATHS = ("docs/product.md", "docs/product/**")
# triage_state.py's POSTPONED note follows the paths with the issue's linked pull requests
LINKED_PULLS = re.compile(r"(?: #\d+:[a-z]+(?:\(part\))?)+$")


def postponed_until(facts: Facts, paths: str | None) -> str:
    """#1895: what moves a POSTPONED issue whose note waits on ``paths``: a commit to the
    direction for its direction paths, in a checkout with docs/product.md, and a stable
    release that changes the others"""
    if not paths:
        return "the next stable release, when triage revisits it"
    tagged = "a stable release that changes "
    if not (facts.checkout / "docs" / "product.md").is_file():
        return tagged + paths
    named = LINKED_PULLS.sub("", paths).split(", ")
    direction = [p for p in named if p in DIRECTION_PATHS]
    if not direction:
        return tagged + paths
    others = [p for p in named if p not in DIRECTION_PATHS]
    moved = "a commit to the direction on the default branch that changes " + ", ".join(direction)
    return f"{moved}, or {tagged}{', '.join(others)}" if others else moved


def open_waits(note: str) -> list[re.Match[str]]:
    """A BLOCKED note's items not closed or merged"""
    return [w for w in WAIT.finditer(note) if w["state"].lower() not in ("closed", "merged", "not_planned")]


def hold_conditions(facts: Facts, note: str, own: Holder | None = None) -> list[Condition]:
    """A BLOCKED note's items not closed or merged, each an event's to clear, held where own
    says, else elsewhere for another repo's item"""
    return [
        Condition(
            f"waits on {w['ref']} ({w['state'].lower()})",
            Who.EVENT,
            f"{w['ref']} closing or merging",
            where=own
            or (None if w["ref"].rpartition("#")[0].casefold() == facts.repo.casefold() else Holder.ELSEWHERE),
        )
        for w in open_waits(note)
    ]


def blocked_check(facts: Facts, head: HeadState) -> Issue | None:
    """A head's check issue when the facts hold it BLOCKED; None for one they don't hold, as
    one of another repo"""
    check = next((i for i in facts.issues if i.number == head.check), None)
    return check if check is not None and check.state == "BLOCKED" else None


def check_holds(facts: Facts, head: HeadState) -> list[Condition]:
    """#2188: the open items a head's check issue waits on, as the check's own BLOCKED note
    reads them; none for a check the facts don't hold, as one of another repo"""
    check = blocked_check(facts, head)
    if check is None:
        return []
    return hold_conditions(facts, check.note, Holder.POSTPONED if check.note.startswith(CHILDREN) else None)


def check_waits(facts: Facts, head: HeadState) -> tuple[ItemRef, ...]:
    """#2188: the references of the open items a closing head's check waits on, the ones its
    head_condition names; none for another head, a check that ran, or one the facts don't hold"""
    check = None if head.state != "PROJECT_CLOSING" or head.checked else blocked_check(facts, head)
    return () if check is None else tuple(ItemRef.parse(w["ref"]) for w in open_waits(check.note))


def state_conditions(facts: Facts, issue: Issue) -> list[Condition]:
    """S-088-6, S-088-8: the issue's triage_state.py state and its note; S-092-15: a TRIAGED
    issue under a non-zero [agents] parked_days says the day it goes back to triage"""
    found = read_state(facts, issue)
    if issue.parked is None or not found:
        return found
    first = found[0]
    return [replace(first, reason=f"{first.reason}; it goes back to triage on {issue.parked.isoformat()}"), *found[1:]]


def read_state(facts: Facts, issue: Issue) -> list[Condition]:
    """S-088-6, S-088-8: the issue's triage_state.py state and its note"""
    state, note = issue.state, issue.note
    if state == "NEEDS_DECISION":
        return [
            Condition(
                "waits on the answer to its needs-decision question",
                Who.MAINTAINER,
                "answer the question on it",
                step=Step.DECIDE,
            )
        ]
    if state == "BLOCKED":
        own = Holder.POSTPONED if note.startswith(CHILDREN) else None  # S-094-4: a plan moving through its children
        found = hold_conditions(facts, note, own)
        window = WINDOW.search(note)
        if window is not None:
            found.append(
                Condition(
                    f"the veto window of {window['pr']}'s approval is open",
                    Who.EVENT,
                    f"the window passing at {window['until']}",
                    where=own,
                )
            )
        part_of = HELD_PROJECT.fullmatch(note)
        if part_of is not None:  # S-106-16: a part of a held project waits for its project's start
            head = part_of["head"]
            found.append(
                Condition(
                    f"its project #{head} is held",
                    Who.EVENT,
                    f"project #{head} starting; {facts.command} status --item {head} says what it waits for",
                    where=Holder.POSTPONED,
                )
            )
        work = CHECK_WAITS.fullmatch(note)
        if work is not None:  # S-106-29: a started project's check issue waits on the project's work
            head, progress = work["head"], work["progress"]
            found.append(
                Condition(
                    f"project #{head}'s check: waits on its work" + (f" ({progress})" if progress else ""),
                    Who.AGENT,
                    f"#{head}'s parts closing and its pull requests merging; "
                    f"{facts.command} status --item {head} says what holds it",
                    where=Holder.POSTPONED,
                    step=Step.BUILD,
                )
            )
        due = CHECK_DUE.fullmatch(note)
        if due is not None:  # S-106-29: a done project's head waits on its check
            found.append(
                Condition(
                    f"its project's work is done: waits on check #{due['check']}",
                    Who.PERSON,
                    f"someone other than the builder runs check #{due['check']} and closes it",
                    step=Step.PERSON,
                )
            )
        if note == "labelled blocked":
            found.append(
                Condition(
                    "labelled blocked",
                    Who.MAINTAINER,
                    f"gh issue edit {issue.number} -R {facts.repo} --remove-label blocked once it can go on",
                    where=Holder.ELSEWHERE,
                    step=Step.DECIDE,  # S-094-4: it waits on an outside event, which the label marks
                )
            )
        return found or [Condition("blocked", Who.EVENT, "the items it waits on closing or merging", where=own)]
    if state == "POSTPONED":
        paths = note.removeprefix("waits on ") if note.startswith("waits on ") else None
        return [Condition("postponed", Who.EVENT, postponed_until(facts, paths), where=Holder.POSTPONED)]
    if state == "WITH_PERSON":
        people = " ".join([*(f"@{p}" for p in issue.assignees), *issue.teams])
        if issue.holder is Holder.MAINTAINER:  # S-094-4, as triage_state.py read it (#2485): it waits on them
            return [
                Condition(
                    f"assigned to you: a person's item: waits on {people}",
                    Who.MAINTAINER,
                    "do the step and close it, with its other assignees",
                    step=Step.PERSON,
                )
            ]
        return [
            Condition(
                f"a person's item: waits on {people}",
                Who.PERSON,
                "its assignees do the step and close it",
                step=Step.PERSON,
            )
        ]
    if state in ("IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"):
        opened = [int(n) for n in re.findall(r"(?<![\w/])#(\d+):(?:open|draft)\b", note)]
        return [
            Condition(
                f"its pull request #{n} is open",
                Who.EVENT,
                f"#{n} merging; {facts.command} status --item {n} says what holds it",
            )
            for n in opened
        ]
    if state == "UPSTREAM":
        return [
            Condition(
                "an upstream report: waits on the repo that owns the fault",
                Who.EVENT,
                "that repo's fix",
                where=Holder.ELSEWHERE,
            )
        ]
    if state == OPPORTUNITY_CLOSED:
        return [closed_opportunity_waits(note)]
    if state == "UPSTREAM_UNOWNED":  # #1487: nobody linked it to an issue in another repo or took it
        return [
            Condition(
                "an upstream report nobody linked or took: waits for you to report it where it belongs",
                Who.MAINTAINER,
                "a Depends on line naming the issue in the owning repo, or an assignee",
                step=Step.DECIDE,
            )
        ]
    if state == "UNTRUSTED":  # S-127-10, D-16: only an interactive session takes it, so it waits on you
        return [
            Condition(
                "opened by an author shipmill doesn't trust: no unattended session takes it (D-16)",
                Who.MAINTAINER,
                "triage it in an interactive session with github-issue-triage, or close it",
                step=Step.TRIAGE,
            )
        ]
    if state == "TRIAGED":
        if issue.verdict is None:
            return [
                Condition(
                    "triaged with nothing pending", Who.EVENT, "a new comment or label that moves it back to triage"
                )
            ]
        if issue.verdict == "opportunity" and issue.number in accepted(facts):
            return [ACCEPTED_WAITS]
        goal_state = opportunity_states(facts).get(issue.number) if issue.verdict == "opportunity" else None
        if goal_state is not None:  # #2009: accepted, by the goal its accept names
            return [opportunity_condition(facts, goal_state)]
        if issue.verdict == "plan" and issue.number in plans_accepted(facts):
            return [PLAN_ACCEPTED_WAITS]
        if issue.verdict == "plan" and issue.number in plans_hold_met(facts):
            return [PLAN_HOLD_MET_WAITS]
        if issue.verdict == "plan" and issue.number in plans_done(facts):
            return [PLAN_DONE_WAITS]
        filed = plans_filed(facts).get(issue.number) if issue.verdict == "plan" else None
        if filed is not None:  # #1724: accepted, its items another parent's: never the maintainer's
            return filed_waits(facts, filed)
        held = plans_held(facts).get(issue.number) if issue.verdict == "plan" else None
        if held is not None:
            return [held_waits(held)]
        dated = plan_states(facts).get(issue.number) if issue.verdict == "plan" else None
        if dated is not None:  # S-106-25: its answer date, overdue past it, or the plan replacing it
            return [plan_condition(dated)]
        if issue.verdict == "plan" and issue.number in plans_answered(facts):  # #2101: a decline or an unclear accept
            return [answered_waits(facts)]
        if issue.verdict == "opportunity" and not issue.proposal:  # #1643: a request handed to intake
            return grouped_waits(facts, issue) or [INTAKE_WAITS]
        if issue.kept is not None:  # #2266: the maintainer answered "keep it open until ..."
            return [kept_waits(issue.kept)]
        reason, who, clears, step = VERDICT_WAITS[issue.verdict]
        return [
            Condition(
                f"triaged as {issue.verdict}: {reason}",
                who,
                clears,
                where=VERDICT_HOLDER.get(issue.verdict),
                step=step,
            )
        ]
    return []


def pull_waits(facts: Facts, number: int) -> tuple[ItemRef, ...]:
    """S-041-22: the items still open that the pull request's Depends on lines name, as
    watch_state.py's PRS_PARKED row lists them (WAITS_ON); S-153-4: parsed where the row is read"""
    on = next((on for n, on in parked(facts.rows).waits if n == number), ())
    return tuple(ItemRef.parse(r) for r in on)


def parked_for_maintainer(facts: Facts, number: int) -> str | None:
    """#2313: whom a pull request parked as a person's item waits on (watch_state.py's PRS_PARKED
    WITH_PERSON, #853), as `@login ...`, when one of them fills spec 036's maintainer role
    (S-094-4): a pull request labelled role:maintainer and assigned the maintainer, as
    github-pr-triage's `pr_gate.py --park` leaves one only the maintainer merges (#2341); None for
    any other, a pull request of another role among them, which the row lists alike: read from the
    rows and the open pull requests' labels the facts carry (D-153)"""
    if not any(p.number == number and p.maintainer for p in facts.pulls):
        return None
    mine = {f.key for f in facts.maintainer}
    for n, people in parked(facts.rows).people:
        if n == number and any(p.lower() in mine or p.lower().removeprefix("@") in mine for p in people.split(" ")):
            return people
    return None


def pull_holds(facts: Facts) -> Holds:
    """S-041-22: the repo's pull requests held by their Depends on lines, each with the items
    it waits on, as the BLOCKED issues' holds are read (local_holds), so what waits on an item
    names them too"""
    found: Holds = {}
    for p in facts.pulls:
        on = pull_waits(facts, p.number)
        if on:
            ref = ItemRef(facts.repo, p.number)
            found[ref.key] = (ref, "BLOCKED", on, None)  # no title read
    return found


# #2271: a spec pull request to land whose answer doesn't take every recommendation (D-49) is
# the agent's to revise, as pr_gate.py reads it NOT_RECOMMENDED; an issue's bucket for that step
REVISE_BUCKET = "to build"
REVISE = Condition(
    "its answer doesn't take every recommendation, so the spec is revised in the pull request and asked again (D-49)",
    Who.AGENT,
    "a session revises the spec in the pull request and asks its question again",
    step=Step.BUILD,
)


def revising(facts: Facts, number: int, detail: PullDetail) -> bool:
    """#2271: the pull request is one the picture lists to land whose spec answer departs from
    the recommendations; a question or another line it is on reads as before"""
    return detail.revise and bucket(facts, number, Kind.PULL) == "to land"


def no_pr_ci(facts: Facts, number: int, method: str) -> Condition:
    """#2712: a parked pull request that ran no checks, in a checkout whose workflows run none on
    a pull-request event: doctor's ci row's cause, and the two steps that clear it"""
    return Condition(
        f"{doctor.NO_PR_CI}, so it gets no checks and the merge gate holds it PENDING (#1776)",
        Who.MAINTAINER,
        f"{doctor.ADD_PR_CI} (doctor's ci row), or merge it by hand once you have read it:"
        f" gh pr merge {number} -R {facts.repo} --{method}",
        step=Step.LAND,
    )


def pull_conditions(
    facts: Facts, pull: Pull, detail: PullDetail, window: LandWindow | None, workflows: bool = False
) -> list[Condition]:
    """S-088-10: what holds the pull request's merge; first, a spec it revises (#2271). With
    workflows, status --item's own read, a parked pull request without checks names the missing
    pull-request CI from the checkout's workflows (#2712); queue and the summary read none (S-094-10)"""
    revise = revising(facts, pull.number, detail)
    found = [REVISE] if revise else []
    found += [
        Condition(  # S-041-22: as a BLOCKED issue's hold, held elsewhere for another repo's item
            f"waits on {ref} (open)",
            Who.EVENT,
            f"{ref} closing or merging",
            where=None if ref.repo.casefold() == facts.repo.casefold() else Holder.ELSEWHERE,
        )
        for ref in pull_waits(facts, pull.number)
    ]
    if pull.draft:
        if any(r.state == "AGENT_DRAFT" and names(r, pull.number) for r in facts.rows):
            found.append(
                Condition(
                    "the App's own draft: no session owns it any more (D-67)",
                    Who.AGENT,
                    "a gate session marks it ready once nothing it waits on is open",
                    step=Step.BUILD,
                )
            )
        else:
            found.append(
                Condition(
                    "a draft: it belongs to its author (D-67)",
                    Who.PERSON,
                    "its author marks it ready",
                    step=Step.PERSON,
                )
            )
    people = parked_for_maintainer(facts, pull.number)
    if people is not None:  # #2313: the maintainer's own merge, which wins over GATE_IDLE (gate_conditions)
        method = "squash" if facts.gate.agents is None else facts.gate.agents.merge_method.value
        found.append(
            Condition(
                f"assigned to you: a person's pull request, parked for its merge: waits on {people}",
                Who.MAINTAINER,
                f"merge it by hand once you have read it: gh pr merge {pull.number} -R {facts.repo} --{method}",
                step=Step.LAND,
            )
        )
        if workflows and not detail.checks and doctor.runs_no_pr_ci(facts.checkout):
            found.append(no_pr_ci(facts, pull.number, method))
    if pull.number in waiting(facts).pulls:
        found.append(
            Condition(
                "waits on the answer to its needs-decision question",
                Who.MAINTAINER,
                "answer the question on it",
                step=Step.DECIDE,
            )
        )
    if pull.merge == "BEHIND":
        found.append(
            Condition(
                f"behind {pull.base}",
                Who.AGENT,
                f"gh pr update-branch {pull.number} -R {facts.repo}, by a session",
                step=Step.LAND,
            )
        )
    elif pull.merge == "DIRTY":
        found.append(Condition(f"conflicts with {pull.base}", Who.AGENT, "a session rebases it", step=Step.LAND))
    elif pull.merge == "BLOCKED":
        found.append(
            Condition("branch protection blocks the merge", Who.EVENT, "what the rules require: checks, a review")
        )
    for c in detail.checks:
        if c.state in FAILED:
            found.append(
                Condition(
                    f"check {c.name} failed", Who.AGENT, "a session fixes the cause or reruns a flake", step=Step.LAND
                )
            )
        elif c.state in PENDING:
            found.append(Condition(f"check {c.name} is pending", Who.EVENT, "its run finishing"))
    if detail.review == "CHANGES_REQUESTED":
        found.append(
            Condition("a review requested changes", Who.AGENT, "a session addresses the review", step=Step.LAND)
        )
    elif detail.review == "REVIEW_REQUIRED":
        found.append(Condition("a review is required", Who.MAINTAINER, "a review of its head", step=Step.LAND))
    land = _level(facts, StageKind.LAND)
    proposes = facts.gate.agents is not None and land.effective is Autonomy.PROPOSE and land.source is not Source.HOLD
    if proposes and not revise and pull.number in to_land(facts.rows) and pull.number not in to_merge(facts):
        found.append(  # S-088-5: land at propose, land's default (D-51), merges only by the maintainer
            Condition(
                "[autonomy] land is propose: a session reviews it and labels it shipmill-ready, then you merge it",
                Who.MAINTAINER,
                'merge it once it is labelled shipmill-ready, or set land = "act" in [autonomy]',
                step=Step.LAND,
            )
        )
    if pull.number in to_merge(facts):
        found.append(
            Condition(
                f'labelled {READY_LABEL} under [autonomy] land = "propose"',
                Who.MAINTAINER,
                "merge it once you have read it",
                step=Step.LAND,
            )
        )
    if window is not None and window.held(detail.labels):
        state = window.state(facts.now)
        if not state.open:
            opens = "" if state.opens is None else f" at {state.opens.isoformat(timespec='minutes')}"
            held = ", ".join(window.held(detail.labels))
            found.append(Condition(f"the land window is closed for {held}", Who.EVENT, f"the window opening{opens}"))
    return found


DECISION_LABEL = label_registry.NEEDS_DECISION  # github-issue-triage's needs-decision.md, as the merge hold reads it


@dataclass(frozen=True, slots=True)
class MergeBase:
    """What `decide classify --pr P` reads of one pull request at origin/HEAD, never from the
    pull request (D-48): the base's config, and the zones at their landing levels (D-101)"""

    policy: Policy
    zones: tuple[Detected, ...]


# the classify read of a pull request by its number; a ReleaseError when it can't be read
MergeRead = Callable[[int], MergeBase]


@dataclass(frozen=True, slots=True)
class Merger:
    """S-104-4: who may merge a pull request, by the first row of spec 104's table that
    applies, with the maintainer's own merge command where the row names one; who is None
    when the line says why it is unread (S-104-6), error then saying why"""

    who: Who | None
    reads: str
    zones: tuple[str, ...] = ()
    command: str | None = None
    error: str | None = None

    def merger(self) -> dict[str, object] | None:
        """S-104-10: who may merge it as JSON, None when unread; command None when the
        maintainer runs none"""
        if self.who is None:
            return None
        return {"who": self.who.value, "reads": self.reads, "zones": list(self.zones), "command": self.command}

    def merger_error(self) -> str | None:
        return self.error


VERDICT_ASKS = "needs-decision:"  # S-141-12: a pr_gate.py verdict line that asks the maintainer


def verdict_of(verdicts: Mapping[int, Sequence[str]] | None, number: int) -> Sequence[str] | None:
    """S-141-12: pr_gate.py's lines for a pull request of the listing, None when unread"""
    return None if verdicts is None else verdicts.get(number)


def unread_merge(why: str) -> Merger:
    return Merger(None, f"unread: {why}", error=why)


def base_unread(facts: Facts, number: int) -> str | None:
    """S-104-6: why the levels that decide who merges #number can't be read in the checkout,
    each naming its fix as the merge's own hold does; None when they can"""
    git = Git(facts.checkout)
    try:
        check_checkout(git, facts.repo)
    except ReleaseError as exc:
        return f"{exc}: run status from a checkout of {facts.repo}"
    if not git.ok("rev-parse", "--verify", "--quiet", f"{DEFAULT_REF}^{{commit}}"):
        return (
            f"{DEFAULT_REF} is not set in {facts.checkout}, so the levels that decide who merges #{number} can't be"
            f" read: run `git -C {facts.checkout} remote set-head origin --auto`"
        )
    if git.show(DEFAULT_REF, CONFIG_PATH.as_posix()) is None:
        return (
            f"{DEFAULT_REF} has no {CONFIG_PATH}, so the levels that decide who merges #{number} can't be read:"
            f" land the config on the default branch, then run `git -C {facts.checkout} fetch origin`"
        )
    return None


def _maintainer(facts: Facts) -> str:
    """the maintainer, followed by the users spec 036's resolved maintainer role names"""
    users = [f"@{f}" for f in facts.maintainer if isinstance(f, Login)]
    return "the maintainer" + (f" ({', '.join(users)})" if users else "")


def _zones(detected: Sequence[Detected]) -> tuple[str, ...]:
    return tuple(f"{z.zone.value}: {z.reason}" for z in detected)


def who_merges(
    facts: Facts,
    number: int,
    draft: bool,
    labels: model.Labels,
    read: MergeRead,
    verdict: Sequence[str] | None = None,
) -> Merger:
    """S-104-4: the first row of spec 104's table that applies, by the rules the merge itself is
    held by (S-030-13, S-030-23, D-54): the zones read at origin/HEAD (S-104-5), and the land
    level as `shipmill autonomy` reads it there, under the hold the rows show (D-51). A draft
    needs no read; a checkout that can't read the levels, or a classify read that fails, says
    why (S-104-6). S-141-12: verdict, pr_gate.py's lines for it when read (None: unread), decides
    the ask row: it applies while the item is labelled needs-decision or the verdict prints a
    `needs-decision:` line, and a zone at ask alone then reads the row after it"""
    if draft:
        return Merger(Who.PERSON, "its author, once they mark it ready (D-67)")
    unread = base_unread(facts, number)
    if unread is not None:
        return unread_merge(unread)
    try:
        base = read(number)
    except ReleaseError as exc:
        first = (str(exc).strip().splitlines() or ["no reason given"])[0]
        return unread_merge(f"decide classify --pr {number} failed: {first}")
    agents = base.policy.agents
    method = "squash" if agents is None else agents.merge_method.value
    command = f"gh pr merge {number} -R {facts.repo} --{method}"
    maintainer = _maintainer(facts)
    if agents is None:
        return Merger(Who.MAINTAINER, f"{maintainer} (no gate): {command}", command=command)
    never = _zones([z for z in base.zones if z.level is Level.NEVER])
    if never:
        reads = f"{maintainer} only, by hand ({'; '.join(never)}): {command}"
        return Merger(Who.MAINTAINER, reads, never, command)
    asks = _zones([z for z in base.zones if z.level is Level.ASK])
    labelled = DECISION_LABEL in labels
    asking = labelled or any(line.strip().startswith(VERDICT_ASKS) for line in verdict or ())
    if (asks or labelled) if verdict is None else asking:
        why = "; ".join(asks) if asks else f"labelled {DECISION_LABEL}" if labelled else "pr_gate.py asks"
        return Merger(Who.MAINTAINER, f"a gate session, once you answer its question ({why})", asks)
    levels = stage_levels(base.policy.autonomy, facts.environments, facts.rows)
    land = next(level for level in levels if level.stage == StageKind.LAND)
    if land.effective is Autonomy.OBSERVE:  # #2548: no session reviews or labels it, so no label step
        return Merger(Who.MAINTAINER, f"{maintainer} (land is {land.effective}): {command}", command=command)
    if land.effective is not Autonomy.ACT or land.source is Source.HOLD:
        reads = f"{maintainer} once it is labelled {READY_LABEL} (land is {land.effective}): {command}"
        return Merger(Who.MAINTAINER, reads, command=command)
    return Merger(Who.AGENT, "a gate session, through shipmill gh pr merge (land is act)")


def explain(
    facts: Facts,
    ref: Ref,
    read_detail: Callable[[int], PullDetail],
    window: LandWindow | None,
    reach: Reach | None = None,
    merge_read: MergeRead | None = None,
    verdicts: Mapping[int, Sequence[str]] | None = None,
) -> Explanation:
    """S-088-1 to S-088-11: the item's bucket and conditions; every open item names one (S-088-4);
    with reach, S-088-13 to S-088-16: its step, what waits on it, and what its pull requests close"""
    kind, issue, pull = _find(facts, ref)
    detail = None if pull is None else read_detail(pull.number)
    shown = bucket(facts, ref.number, kind)
    if detail is not None and revising(facts, ref.number, detail):
        shown = REVISE_BUCKET  # #2271: the agent revises the spec, a land session's hand (stage below)
    if kind is Kind.PULL:
        stage: str | None = StageKind.LAND
    elif issue is None or shown in ("needs decision", "upgrade"):  # its question or its upgrade holds it first
        stage = None
    else:
        stage = stage_of(issue.state)  # S-127-8: from its state's step, not from its bucket
    conditions = repo_conditions(facts, stage if shown in ("to triage", "to build", "to land") else None)
    start = NO_CANDIDATE if issue is None else start_read(facts, issue)
    if issue is not None:  # #2309: the ready pull requests that close it, from the item's own read
        ready = () if reach is None else tuple(p for p in reach.read.pulls if not p.draft)
        conditions += issue_conditions(facts, issue, ready, window, start)
    merge = None
    own = None
    if pull is not None and detail is not None:
        conditions += pull_conditions(facts, pull, detail, window, workflows=reach is not None)  # #2712
        if merge_read is not None:  # S-104-6: a pull request item's own merge: line
            merge = who_merges(
                facts, pull.number, pull.draft, detail.labels, merge_read, verdict_of(verdicts, pull.number)
            )
        if reach is not None and reach.read.title is not None:  # S-104-10: its own entry in --json's pulls
            checks = tuple((c.name, c.state) for c in detail.checks)
            own = OpenPull(
                ItemRef(facts.repo, pull.number),
                reach.read.title,
                pull.draft,
                pull.merge,
                pull.base,
                detail.labels,
                (),
                checks,
            )
    if not start.holds:  # S-130-12: the gate hands no held candidate, so it neither takes it up nor reads it idle
        conditions += gate_conditions(facts, ref.number, kind, stage)
    if not conditions:
        conditions.append(
            Condition(
                "no reason read: the gate's next tick reads it again", Who.AGENT, "the next gate tick", step=Step.TRIAGE
            )
        )
    links = None if reach is None else _links(facts, ItemRef(facts.repo, ref.number), reach, merge_read, verdicts)
    answer = None if detail is None else detail.answer
    found = tuple(dict.fromkeys(conditions))
    return Explanation(facts.repo, ref.number, kind, shown, found, links, merge, own, answer, start)


def _links(
    facts: Facts,
    item: ItemRef,
    reach: Reach,
    merge_read: MergeRead | None = None,
    verdicts: Mapping[int, Sequence[str]] | None = None,
) -> Links:
    """S-088-14: the walk's waiters and this repo's BLOCKED notes together, each of this repo
    with the picture's bucket; S-104-8: and the waiters the product's search finds in its other
    repos; S-104-1, S-104-2: each of them the item's step, trusted body, or own hold names, a
    loop"""
    opened = {i.number for i in facts.issues if i.state not in CLOSED_STATES and not i.closed}
    notes = [(i.number, i.state, i.note, i.title) for i in facts.issues if i.number in opened]
    pulls = pull_holds(facts)
    holds = merged(reach.chain or {}, local_holds(facts.repo, notes), pulls)

    def local(number: int) -> str | None:
        if number in opened:
            return bucket(facts, number, Kind.ISSUE)
        return bucket(facts, number, Kind.PULL) if (facts.repo.casefold(), number) in pulls else None

    unread = None  # S-104-8, S-104-9: the product's other repos, searched only once blocks: reads
    if reach.chain_error is None and reach.product is not None:
        found_holds, unread = product_holds(item, holds, reach.product)
        holds = merged(holds, found_holds)
    elif reach.chain_error is None:
        unread = reach.product_error
    blocks = () if reach.chain_error is not None else waiters(item, holds, local)
    own = holds[item.key][2] if item.key in holds else ()  # the item's own open holds (S-104-2)
    found = loops(item, blocks, reach.read.step, reach.read.body, own)
    merges: dict[tuple[str, int], Merger] = {}
    if merge_read is not None:  # S-104-4: under each pr: line; a pull request of another repo has no levels here
        merges = {
            p.ref.key: who_merges(
                facts, p.ref.number, p.draft, p.labels, merge_read, verdict_of(verdicts, p.ref.number)
            )
            if p.ref.repo.casefold() == facts.repo.casefold()
            else unread_merge(f"{p.ref} is a pull request of {p.ref.repo}: run status from a checkout of {p.ref.repo}")
            for p in reach.read.pulls
        }
    read = reach.read
    return Links(item, read.step, blocks, reach.chain_error, read.closes, read.pulls, merges, found, unread)
