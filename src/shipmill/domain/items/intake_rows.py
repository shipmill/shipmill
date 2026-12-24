"""The feedback and opportunity rows of product intake (specs 011, 074, 101, 106 and 111): which issues
are requests, where each opportunity stands, and the goal an accepted one goes into.

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from shipmill.domain.grammar import REASON_NON_GOAL
from shipmill.domain.items import item_marks, item_text, label_registry, plan_rule
from shipmill.domain.items.goal_state_rows import GOAL_PROPOSAL_LABEL
from shipmill.domain.items.intake_answers import NEW_GOAL, accept_goal, accept_named, decline_reason, served_goals
from shipmill.domain.items.intake_text import (
    filed_item,
    labels,
    reading_of,
    readings_of,
    timestamp,
    trusted_author,
    trusted_triage,
    trusted_verdict,
)
from shipmill.domain.items.item_rules import is_check
from shipmill.domain.items.item_text import AGENT_MARKER, HUMAN_LABEL, ROLE_PREFIX, UTC
from shipmill.domain.items.label import Labels
from shipmill.domain.items.plan_rows import Goal
from shipmill.domain.items.triage_text import decided_note, decided_text
from shipmill.domain.marks import intake_marks, question_family
from shipmill.domain.marks import verdicts as verdict_marks

# Labels whose issues are never feedback: bugs, tracking issues, and shipmill's own. Extend
# the list here for every repo, or per run with --skip-label
SKIP_LABELS = (
    "bug",
    "roadmap",
    "shipmill-proposal",
    "shipmill-hold",
    "incident",
    "release-blocker",
    "milestone-proposal",
    "goal-plan",  # a goal's plan, or the maintainer's request for one (spec 028): never a request for a feature
    "project",  # a project head or a filed plan item: the maintainer's accepted work (spec 106, #1774)
    "goal-proposal",  # a proposed goal waits on the maintainer (spec 106, #2047): never a request
)
# Triage's own (#1628), as triage_state.py reads them: an issue labelled postponed (its
# --postponed-label default) with a trusted triage comment reads POSTPONED (#1766), and one labelled human
# or role:<name>, compared case-insensitively, is a person's item (spec 017, spec 036)
POSTPONED_LABEL = label_registry.POSTPONED
SKIP_CATEGORIES = ("Announcements",)
# A postponed issue is triage's too (spec 074): an unattended pass must not group it
CLOSING_VERDICTS = ("implement", "feature", "duplicate", "won't fix", "postponed")  # verdicts.Verdict's words
OWN_VERDICT = "opportunity"  # intake's triage comment on an opportunity it opens
ACTION = {"NEW_FEEDBACK", "ACCEPTED", "NO_REASON", "OVERLAP"}  # HELD is no action (spec 101)
# spec 106: an accepted opportunity's goal; GOAL_PROPOSAL_DUE is an action, ACCEPTED_INTO (its
# goal's plan takes it), GOAL_PROPOSED, and NEEDS_GOAL (the maintainer's answer) are none
ACTION |= {"GOAL_PROPOSAL_DUE"}
# spec 111: an opportunity naming an id the direction no longer lists, read only when the current
# directory has docs/product.md; both are actions until the --bot-login's recheck marker settles them
GOAL_GONE = "GOAL_GONE"
DECLINE_RECHECK = "DECLINE_RECHECK"
ACTION |= {GOAL_GONE, DECLINE_RECHECK}
GOAL_GONE_FROM = ("OPPORTUNITY_OPEN", "ACCEPTED", "ACCEPTED_INTO")  # a HANDED_OFF one is triage's
# a non-goal id a decline reason names; one after a product home, `<owner/home> N-n`, is the home's (spec 071)
ORDER = (
    "OVERLAP",
    "NO_REASON",
    "ACCEPTED",
    "NEW_FEEDBACK",
    "HELD",
    "OPPORTUNITY_OPEN",
    "HANDED_OFF",
    "DECLINED",
    "DONE",
    "MERGED",
)
LIVE = {"OPPORTUNITY_OPEN", "ACCEPTED", "HANDED_OFF", "DECLINED", "NO_REASON"}  # an OVERLAP counts these


def handed_at(issue: dict[str, Any], bot_login: str | None = None) -> str | None:
    """The createdAt of the issue's newest trusted triage comment when its verdict is triage's
    opportunity hand-off (spec 074), None otherwise"""
    comment = trusted_triage(issue, bot_login)
    if comment is None or verdict_marks.word(comment["body"]) != OWN_VERDICT:
        return None
    return str(comment["createdAt"])


def evidence(body: str, owner: str, name: str) -> set[int]:
    """The issue and discussion numbers of this repo the `item evidence=` pair that opens an
    opportunity's body names, as product intake writes it (spec 160); its `## Evidence` section
    is for people and counts for nothing"""
    repo = f"{owner}/{name}"
    found = item_marks.read(body or "", repo)
    return set() if found is None else {r.number for r in found.evidence if r.repo.lower() == repo.lower()}


def opportunity_state(issue: dict[str, Any], accepted: str, bot_login: str | None = None) -> tuple[str, str]:
    if issue["state"] == "CLOSED":
        if issue["stateReason"] == "NOT_PLANNED":
            reason = decline_reason(issue, bot_login)
            return ("DECLINED", reason) if reason else ("NO_REASON", "closed as not planned with no comment")
        if issue["stateReason"] == "DUPLICATE":
            return "MERGED", "closed as a duplicate"
        return "DONE", ""
    if accepted not in labels(issue):
        return "OPPORTUNITY_OPEN", ""
    found = trusted_verdict(issue, bot_login)
    if found is None or found == OWN_VERDICT:
        return "ACCEPTED", "hand it to triage's spec gate"
    return "HANDED_OFF", f"triage: {found}"


def skip_labels(extra: list[str]) -> set[str]:
    """SKIP_LABELS and the run's --skip-label additions"""
    return {*SKIP_LABELS, *extra}


def triage_owns(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Labelled postponed with a trusted triage comment (#1766: without one, triage reads it
    NEW), or a person's item (human or role:<name>) (#1628); each label in any case, by
    `Labels`, as triage reads them (spec 151)"""
    carried = Labels.of(labels(issue))
    if HUMAN_LABEL in carried or carried.prefixed(ROLE_PREFIX):
        return True
    return POSTPONED_LABEL in carried and trusted_triage(issue, bot_login) is not None


def plan_item(issue: dict[str, Any], bot_login: str | None) -> bool:
    """An accepted plan's filed item (#1774): its body opens with the plan-item pair, by the
    --bot-login or an OWNER, MEMBER, or COLLABORATOR (D-16); an outsider's copy is none"""
    return filed_item(issue) is not None and item_text.by_trusted(issue, bot_login)


def is_feedback(issue: dict[str, Any], skip: set[str], bot_login: str | None = None) -> bool:
    names = labels(issue)
    if names & skip or triage_owns(issue, bot_login) or plan_item(issue, bot_login):
        return False
    if is_check(issue) and issue.get("parent"):  # #1802: a check issue is its parent's closing check
        return False
    found = trusted_verdict(issue, bot_login)
    return found is None or found not in CLOSING_VERDICTS


@dataclass
class Item:
    """An issue or a discussion, as intake counts it"""

    number: int
    kind: str  # issue, discussion, or opportunity
    title: str
    thumbs: int
    feedback: bool = False
    state: str = ""
    note: str = ""
    members: list[int] = field(default_factory=list)
    # spec 074: the opener, their author association (None for a discussion), and when
    # triage handed the issue over (its opportunity verdict's createdAt), None otherwise
    author: str | None = None
    association: str | None = None
    handed: str | None = None
    # spec 101: the createdAt of the request's newest held comment newer than its newest
    # trusted triage comment, None without one; and whether a trusted `propose` reply is newer
    held: str | None = None
    asked: bool = False
    # spec 144: the newest decision note on the issue, as triage_state.py's decided_note reads it
    decided: dict[str, Any] | None = None


def held_comment(issue: dict[str, Any], bot_login: str | None) -> dict[str, Any] | None:
    """The request's newest held comment (spec 101): it opens with the `intake-held` pair and
    carries the agent marker (D-62, spec 160), by the --bot-login or an OWNER, MEMBER, or
    COLLABORATOR (D-16), and newer than the newest trusted triage comment; None without one. A
    held comment in the spelling before spec 160 holds no pair, so it holds nothing (D-199)"""
    triage = trusted_triage(issue, bot_login)
    since = None if triage is None else timestamp(triage["createdAt"])
    for comment in reversed(issue["comments"]["nodes"]):
        body = comment.get("body")
        if not isinstance(body, str) or not intake_marks.held(body):
            continue
        if not item_text.by_trusted(comment, bot_login):
            continue
        if since is not None and timestamp(comment["createdAt"]) <= since:
            return None
        found: dict[str, Any] = comment
        return found
    return None


def asked_by_name(issue: dict[str, Any], held: dict[str, Any], bot_login: str | None) -> bool:
    """A reply newer than the held comment whose reading says `answer=propose` (spec 101, spec 160
    section 3), from an OWNER, MEMBER, or COLLABORATOR other than the --bot-login, with no agent
    marker; a typed `propose` no reading covers asks nothing. A reply whose author or body can't
    be read is an agent's (D-62)"""
    since = timestamp(held["createdAt"])
    bound = readings_of(issue, bot_login)
    for comment in issue["comments"]["nodes"]:
        body, author = comment.get("body"), comment.get("author")
        if not isinstance(body, str) or not author or timestamp(comment["createdAt"]) <= since:
            continue
        if AGENT_MARKER.search(body) or not trusted_author(comment):
            continue
        if bot_login is not None and item_text.login(author).lower() == bot_login.lower():
            continue
        reading = reading_of(comment, bound)
        if reading is not None and plan_rule.word(reading, "answer") == "propose":
            return True
    return False


def held_date(created: str) -> str:
    """A held comment's date, YYYY-MM-DD in UTC"""
    return timestamp(created).astimezone(UTC).date().isoformat()


@dataclass
class Intake:
    autonomy: str
    opportunities: list[Item]
    feedback: list[Item]
    thumbs: dict[int, int]  # every issue and discussion number with a known thumbs-up count
    # as GitHub returned them, comments paged back to the newest triage comment: the open
    # issues but opportunities, and every opportunity; --plans reads them again
    open_issues: list[dict[str, Any]] = field(default_factory=list)
    opportunity_issues: list[dict[str, Any]] = field(default_factory=list)


def feedback_state(item: Item, room: int | None) -> tuple[str, str]:
    """A request no opportunity lists (spec 101): with a limit, a held request reads HELD at
    room 0 and NEW_FEEDBACK above it, noted `held since <date>`, or NEW_FEEDBACK noted `asked
    by name` whatever the room; without a limit (room None) every one reads NEW_FEEDBACK as before"""
    if room is None or item.held is None:
        return "NEW_FEEDBACK", item.kind
    if item.asked:
        return "NEW_FEEDBACK", "asked by name"
    return ("HELD" if room == 0 else "NEW_FEEDBACK"), f"held since {held_date(item.held)}"


EARLIEST = dt.datetime.min.replace(tzinfo=UTC)


def row_order(row: Item, room: int | None) -> tuple[int, int, dt.datetime, int]:
    """The rows' order: by state, then, with a limit, held requests first, oldest held comment
    first (spec 101), then newest number first as before"""
    if room is None or row.held is None or row.state not in ("NEW_FEEDBACK", "HELD"):
        return ORDER.index(row.state), 1, EARLIEST, -row.number
    return ORDER.index(row.state), 0, timestamp(row.held), -row.number


def rows(intake: Intake, room: int | None = None) -> list[Item]:
    """The opportunities with their evidence, then NEW_FEEDBACK, HELD (with a limit's room,
    spec 101), and OVERLAP"""
    listed: dict[int, list[int]] = {}
    found = [
        replace(o, thumbs=o.thumbs + sum(intake.thumbs.get(m, 0) for m in o.members)) for o in intake.opportunities
    ]
    for o in intake.opportunities:
        if o.state != "MERGED":
            for m in o.members:
                listed.setdefault(m, []).append(o.number)
    for item in intake.feedback:
        if item.number not in listed:
            item.state, item.note = feedback_state(item, room)
            found.append(item)
    states = {o.number: o.state for o in intake.opportunities}
    titles = {i.number: (i.kind, i.title) for i in intake.feedback}
    for number, owners in sorted(listed.items()):
        live = [o for o in owners if states[o] in LIVE]
        if len(live) > 1:
            kind, title = titles.get(number, ("member", ""))
            shown = ", ".join(f"#{o}:{states[o].lower()}" for o in live)
            found.append(Item(number, kind, title, intake.thumbs.get(number, 0), state="OVERLAP", note=shown))
    found.sort(key=lambda r: row_order(r, room))
    return found


# Opportunities accepted (labelled) from this time on name their goal; one accepted before
# spec 106's build keeps its path to the spec gate (S-106-24)
GOAL_ACCEPTS_FROM = dt.datetime(2026, 11, 27, tzinfo=UTC)


@dataclass(frozen=True)
class Accepted:
    """When an open opportunity was labelled accepted, and its sub-issue parent (spec 106)"""

    at: dt.datetime | None
    parent: int | None


STARTED_NOTE = "project started: hand it to triage's spec gate"


def opportunity_goals(
    found: list[Item],
    intake: Intake,
    goals: list[Goal],
    reads: dict[int, Accepted],
    bot_login: str | None,
    maintainers: frozenset[str],
    heads: Callable[[], frozenset[int]] | None = None,
) -> list[Item]:
    """S-106-22, S-106-24: an ACCEPTED opportunity accepted from GOAL_ACCEPTS_FROM on reads by
    the goal it names: ACCEPTED_INTO `G-<n>` for a goal of kind goal still open (written or
    planned), or for a standing measure a trusted `accept G-<n>` names, which counts as that
    measure's plan request (#2324, D-152); for `accept new goal`, GOAL_PROPOSAL_DUE until the
    App's open `goal-proposal` issue is its sub-issue parent, then GOAL_PROPOSED; NEEDS_GOAL for
    no goal, a measure only its `Serves:` line names, or a goal of no kind, met, dropped, or not
    listed. Any other opportunity reads as before.
    S-106-32: one that would read ACCEPTED_INTO but is a started head (heads, the started heads'
    numbers, called at most once and only for such an opportunity) reads ACCEPTED, noted
    STARTED_NOTE, until triage's newer verdict reads it HANDED_OFF"""
    issues = {int(i["number"]): i for i in intake.opportunity_issues}
    proposals = {
        int(i["number"])
        for i in intake.open_issues
        if GOAL_PROPOSAL_LABEL in labels(i)
        and bot_login is not None
        and item_text.login(i.get("author")).lower() == bot_login.lower()
    }
    open_goals = {g.id for g in goals if g.kind == "goal" and g.state is None}
    measures = {g.id for g in goals if g.kind == "measure" and g.state is None}
    started: frozenset[int] | None = None  # read once, and only when an opportunity is into a goal
    rows = []
    for item in found:
        read = reads.get(item.number)
        issue = issues.get(item.number)
        if item.state != "ACCEPTED" or read is None or issue is None or read.at is None or read.at < GOAL_ACCEPTS_FROM:
            rows.append(item)
            continue
        named = accept_named(issue, bot_login, maintainers)
        goal = named if named is not None else accept_goal(issue, bot_login, maintainers)
        if goal == NEW_GOAL:
            if read.parent in proposals:
                item = replace(item, state="GOAL_PROPOSED", note=f"goal proposal #{read.parent} waits on your answer")
            else:
                item = replace(item, state="GOAL_PROPOSAL_DUE", note="open its goal proposal")
        elif goal in open_goals or (goal in measures and goal == named):  # #2324: the accept requests its plan
            if started is None:
                started = frozenset() if heads is None else heads()
            if item.number in started:  # S-106-32: its check issue filed, triage takes it up
                item = replace(item, note=STARTED_NOTE)
            else:
                item = replace(item, state="ACCEPTED_INTO", note=goal)
        else:
            if goal is None:
                why = "names no goal"
            elif goal in measures:
                why = f"{goal} is a measure no accept names"
            else:
                why = f"{goal} is no goal still open"
            item = replace(item, state="NEEDS_GOAL", note=f"{why}: answer `accept G-<n>` or `accept new goal`")
        rows.append(item)
    return rows


def accepted_into(found: list[Item], accepted: dict[int, Accepted]) -> dict[str, tuple[int, dt.datetime]]:
    """S-106-22: each goal's lowest-numbered opportunity reading ACCEPTED_INTO, and when it was
    accepted, its goal's `opportunity #<n> accepted` trigger; a started head reads ACCEPTED
    (S-106-32), so the plan that filed it is never asked again"""
    into: dict[str, tuple[int, dt.datetime]] = {}
    for item in sorted(found, key=lambda i: i.number):
        accepted_at = accepted[item.number].at if item.number in accepted else None
        if item.state == "ACCEPTED_INTO" and accepted_at is not None and item.note not in into:
            into[item.note] = (item.number, accepted_at)
    return into


class DirectionIds:
    """The direction's goals, each with its state, and its non-goal ids (spec 111), read by
    ``read`` the first time an opportunity names an id, and never again"""

    def __init__(self, read: Callable[[], tuple[dict[str, str | None], frozenset[str]]]) -> None:
        self.read = read
        self.found: tuple[dict[str, str | None], frozenset[str]] | None = None

    def ids(self) -> tuple[dict[str, str | None], frozenset[str]]:
        if self.found is None:
            self.found = self.read()
        return self.found

    def goal_gone(self, goal: str) -> str | None:
        """Why an opportunity serving ``goal`` reads GOAL_GONE; None while it is listed, met included"""
        goals = self.ids()[0]
        if goal not in goals:
            return f"serves {goal}, which the direction no longer lists"
        if goals[goal] == "dropped":
            return f"serves {goal}, which the direction records as dropped"
        return None

    def non_goal_gone(self, non_goal: str) -> bool:
        return non_goal not in self.ids()[1]


def reason_non_goals(reason: str) -> list[str]:
    """The non-goal ids a decline reason names, in order, each once; a product home's
    `<owner/home> N-n` is none"""
    found: list[str] = []
    for m in REASON_NON_GOAL.finditer(reason):
        if m.group(1) is None and m.group(2) not in found:
            found.append(m.group(2))
    return found


def direction_asked(issue: dict[str, Any], bot_login: str | None, after: dt.datetime | None = None) -> set[str]:
    """The ids the --bot-login's questions (newer than ``after``, when given) recheck, each its
    needs-decision marker's recheck key (spec 111, spec 160); anyone else's marker is none
    (S-111-10)"""
    if bot_login is None:
        return set()
    found: set[str] = set()
    for comment in (issue.get("comments") or {}).get("nodes") or []:
        if item_text.login(comment.get("author")).lower() != bot_login.lower():
            continue
        if after is not None and timestamp(comment["createdAt"]) <= after:
            continue
        rechecked = question_family.recheck(comment.get("body") or "")
        if rechecked is not None:
            found.add(rechecked)
    return found


def direction_recheck(found: list[Item], intake: Intake, direction: DirectionIds, bot_login: str | None) -> list[Item]:
    """Spec 111 over the opportunity rows: GOAL_GONE for an OPPORTUNITY_OPEN, ACCEPTED, or
    ACCEPTED_INTO opportunity whose body's `Serves:` names a goal the direction no longer lists or
    records as dropped, until the --bot-login asked about it (its own state then, noted `asked
    about G-n`); DECLINE_RECHECK for a DECLINED one whose reason names a non-goal the direction no
    longer lists, until a --bot-login comment after the close asked about it (DECLINED then, as
    before). Every other row as given; the direction is read only when a row names an id"""
    issues = {int(i["number"]): i for i in intake.opportunity_issues}
    rows: list[Item] = []
    for item in found:
        issue = issues.get(item.number) if item.kind == "opportunity" else None
        if issue is not None and item.state in GOAL_GONE_FROM:
            gone = [(g, n) for g in served_goals(issue, bot_login) for n in [direction.goal_gone(g)] if n]
            asked = direction_asked(issue, bot_login) if gone else set()
            due_gone = [(g, n) for g, n in gone if g not in asked]
            if due_gone:
                item = replace(item, state=GOAL_GONE, note=due_gone[0][1])
            elif gone:
                item = replace(item, note=f"asked about {gone[0][0]}")
        elif issue is not None and item.state == "DECLINED":
            ids = [n for n in reason_non_goals(item.note) if direction.non_goal_gone(n)]
            asked = direction_asked(issue, bot_login, timestamp(issue["closedAt"])) if ids else set()
            due = [n for n in ids if n not in asked]
            if due:
                note = f"declined on {due[0]}, which the direction no longer lists"
                item = replace(item, state=DECLINE_RECHECK, note=note)
        rows.append(item)
    return rows


def show(row: Item) -> str:
    detail = []
    if row.kind == "opportunity":
        detail.append(f"{len(row.members)} requests, +1 {row.thumbs}")
    else:
        detail.append(f"+1 {row.thumbs}")
    if row.note:
        detail.append(row.note)
    if row.decided is not None:  # S-144-4
        detail.append(decided_text(row.decided))
    return f"#{row.number:<5} {row.state:<16} {row.title[:70]}  [{'; '.join(detail)}]"


# the lines the watch places (spec 074), and the accepted opportunities that name their goal,
# whose opener the watch's trust reads before a session starts for one (spec 106, D-16)
PLACED = {"NEW_FEEDBACK", "ACCEPTED", "ACCEPTED_INTO", "GOAL_PROPOSAL_DUE", "GOAL_PROPOSED", "NEEDS_GOAL"}
PLACED |= {GOAL_GONE, DECLINE_RECHECK}  # spec 111: the watch's trust reads their opener too (D-16)


def json_row(row: Item) -> dict[str, Any]:
    """A row's --json line; a NEW_FEEDBACK or ACCEPTED line also has author, association, and handed"""
    line: dict[str, Any] = {
        "number": row.number,
        "kind": row.kind,
        "state": row.state,
        "title": row.title,
        "thumbs": row.thumbs,
        "members": row.members,
        "note": row.note,
    }
    if row.state in PLACED:
        line.update(author=row.author, association=row.association, handed=row.handed)
    if row.decided is not None:  # S-144-4: the maintainer's choice with no question, not proposed again
        line["decided"] = row.decided
    return line


def with_decided(found: list[Item], issues: list[dict[str, Any]], bot_login: str | None) -> list[Item]:
    """S-144-4: each issue row with the newest decision note its issue carries, read by
    triage_state.py's decided_note, the one reader of a note; a discussion's row as it is"""
    nodes = {int(issue["number"]): issue for issue in issues}
    out: list[Item] = []
    for row in found:
        issue = nodes.get(row.number) if row.kind != "discussion" else None
        decided = None if issue is None else decided_note(issue, bot_login)
        out.append(row if decided is None else replace(row, decided=decided))
    return out
