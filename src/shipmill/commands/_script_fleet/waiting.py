"""What waits on the maintainer in one repo (spec 069): the items its state scripts name, each with the row
it is, and the row of each as GitHub has it now"""

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from shipmill.commands._script_fleet.rows import Row
from shipmill.commands._script_fleet.steps import GRAPHQL, INTAKE, ROLES, TRIAGE, StepFailed, decoded
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import DATE
from shipmill.domain.items import issue_origin, item_rules, item_text, label_registry, triage_text
from shipmill.domain.items.answers import Maintainers
from shipmill.domain.items.label import INCIDENT
from shipmill.domain.marks import plan_marks, question_family


class Kind(StrEnum):
    """What a row of the queue is"""

    QUESTION = "QUESTION"
    SPEC_TO_MERGE = "SPEC_TO_MERGE"
    TO_MERGE = "TO_MERGE"
    PROMOTION = "PROMOTION"
    YOUR_ITEM = "YOUR_ITEM"
    OPPORTUNITY = "OPPORTUNITY"
    PLAN = "PLAN"
    NO_REASON = "NO_REASON"
    UPSTREAM = "UPSTREAM"  # #1487: an upstream report nobody linked or took


ASKED: Mapping[Kind, str] = {
    Kind.QUESTION: "answer the needs-decision question",
    Kind.SPEC_TO_MERGE: "merge the spec pull request",
    Kind.TO_MERGE: "merge the pull request",
    Kind.PROMOTION: "approve the promotion",
    Kind.YOUR_ITEM: "do your item",
    Kind.OPPORTUNITY: "accept or decline the opportunity",
    Kind.PLAN: "answer the goal plan",
    Kind.NO_REASON: "record why the opportunity was declined",
    Kind.UPSTREAM: "report it where it belongs",
}
"""What each kind asks of the maintainer: the fixed phrase the row's title follows"""

INTAKE_KINDS: Mapping[tuple[str, str], Kind] = {
    ("opportunity", "OPPORTUNITY_OPEN"): Kind.OPPORTUNITY,
    ("opportunity", "NO_REASON"): Kind.NO_REASON,
    ("plan", "PLAN_OPEN"): Kind.PLAN,
    ("plan", "PLAN_OVERDUE"): Kind.PLAN,  # spec 106: past its answer date, it still waits on your answer
    ("opportunity", "NEEDS_GOAL"): Kind.OPPORTUNITY,  # spec 106: accepted, it waits on you to name its goal
}
"""The intake states the queue lists, by the row's kind there, each with the row it is here"""

NEEDS_GOAL_NOTE = "name the goal it serves: accept G-<n> or accept new goal"  # S-106-26

# what shipmill's own scripts print: the triage note of a person's item, "... since <time> ...", and the
# watch's NEEDS_DECISION "#N ...", PRS_PARKED's "TO_MERGE #N ..." part, and PROMOTION_DUE's proposal, whose
# detail starts "#N " (a deployment's never does)
WITH_PERSON_SINCE = re.compile(r"\bsince (\S+)")
NUMBERS = re.compile(r"#(\d+)")
TO_MERGE_PART = re.compile(r"(?:^|; )TO_MERGE ((?:#\d+ ?)+)")
PROPOSAL_DETAIL = re.compile(r"^#(\d+) ")

ITEM_KEYS = ("number", "title", "url", "state", "createdAt", "body", "authorAssociation", "author", "labels")


@dataclass(frozen=True, slots=True)
class Item:
    """One item that waits on the maintainer, and since when; note is what its row adds to the phrase
    (S-106-26), and holds how many open issues wait on it, None without --order impact (spec 086)"""

    repo: str
    kind: Kind
    number: int
    url: str
    title: str
    since: dt.datetime
    holds: int | None = None
    note: str | None = None

    @property
    def asked(self) -> str:
        return ASKED[self.kind] if self.note is None else f"{ASKED[self.kind]}, {self.note}"

    def waited(self, now: dt.datetime) -> int:
        """The whole minutes it has waited"""
        return max(0, int((now - self.since).total_seconds() // 60))


type Printed = Sequence[Mapping[str, Any]]
"""A state read's rows, a field that doesn't apply null or absent"""


# -- what the state scripts name ---------------------------------------------------------------------


def role_values(text: str, repo: str) -> list[str]:
    """The NAME=FILLER[,FILLER...] values of `shipmill roles --flags`' one line; anything else is
    unreadable, so a queue is never read without its roles"""
    words = text.split()
    words = words if len(words) % 2 == 0 else []  # an odd count is malformed, refused below
    pairs = list(zip(words[::2], words[1::2], strict=True))
    if not pairs or any(flag != "--role" or value.startswith("-") for flag, value in pairs):
        raise StepFailed(ROLES, f"error: {ROLES} for {repo} printed {text[:200]!r}, not --role NAME=FILLER flags")
    return [value for _, value in pairs]


def number_of(line: Mapping[str, Any], repo: str, name: str) -> int:
    number = line.get("number")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise StepFailed(name, f"error: {name} for {repo} printed {line!r} without an item's number")
    return number


def printed_time(text: str, repo: str, name: str) -> dt.datetime:
    """A time a script printed"""
    try:
        return item_text.timestamp(text)
    except ShipmillError:
        said = f"error: {name} for {repo} printed a time that isn't ISO 8601: {text[:200]!r}"
        raise StepFailed(name, said) from None


def person_items(printed: Printed, repo: str, login: str) -> dict[int, dt.datetime]:
    """The triage read's WITH_PERSON items whose assignees include the reader, each with the time its note
    gives (S-069-2); one assigned only to others or to a team is none"""
    what = f"{TRIAGE} for {repo}"
    found: dict[int, dt.datetime] = {}
    for line in printed:
        if line.get("state") != "WITH_PERSON":
            continue
        people = line.get("assignees")
        if not isinstance(people, list) or not all(isinstance(p, str) for p in people):
            raise StepFailed(TRIAGE, f"error: {what} printed a WITH_PERSON line without its assignees: {line!r}")
        if not any(item_text.same_login(p, login) for p in people):
            continue
        since = WITH_PERSON_SINCE.search(str(line.get("note") or ""))
        if since is None:
            raise StepFailed(TRIAGE, f"error: {what} printed a WITH_PERSON line without its since: {line!r}")
        found[number_of(line, repo, TRIAGE)] = printed_time(since.group(1), repo, TRIAGE)
    return found


def upstream_items(printed: Printed, repo: str) -> list[int]:
    """The triage read's UPSTREAM_UNOWNED reports: nobody linked or took them (#1487)"""
    return [number_of(line, repo, TRIAGE) for line in printed if line.get("state") == "UPSTREAM_UNOWNED"]


def intake_kind(line: Mapping[str, Any]) -> Kind | None:
    return INTAKE_KINDS.get((str(line.get("kind")), str(line.get("state"))))


def intake_items(printed: Printed, repo: str) -> dict[int, Kind]:
    """The intake read's opportunities and plan issues the queue lists (S-069-3); any other state is none"""
    return {number_of(line, repo, INTAKE): kind for line in printed if (kind := intake_kind(line)) is not None}


def intake_notes(printed: Printed, repo: str) -> dict[int, str]:
    """S-106-26: what an intake row adds to its phrase: an overdue plan's `answer due <date>, overdue`, and
    the goal an accepted opportunity waits on; an overdue plan without its date is unreadable"""
    found: dict[int, str] = {}
    for line in printed:
        match str(line.get("kind")), str(line.get("state")):
            case "plan", "PLAN_OVERDUE":
                due = line.get("answer_by")
                if not isinstance(due, str) or DATE.fullmatch(due) is None:
                    said = f"error: {INTAKE} for {repo} printed an overdue plan without its answer_by: {line!r}"
                    raise StepFailed(INTAKE, said)
                found[number_of(line, repo, INTAKE)] = f"answer due {due}, overdue"
            case "opportunity", "NEEDS_GOAL":
                found[number_of(line, repo, INTAKE)] = NEEDS_GOAL_NOTE
    return found


def plan_holds_met(printed: Printed, repo: str) -> dict[int, dt.datetime]:
    """The plans re-checked after their hold was met, each with the hold's met_at (spec 098): the row waits
    since the later of its newest revision and that; a plan with no hold, or one not met, is none"""
    what = f"{INTAKE} for {repo}"
    found: dict[int, dt.datetime] = {}
    for line in printed:
        if intake_kind(line) is not Kind.PLAN or line.get("hold") is None:
            continue
        hold = line["hold"]
        if not isinstance(hold, dict) or not isinstance(hold.get("until"), str) or "met_at" not in hold:
            raise StepFailed(INTAKE, f"error: {what} printed a plan whose hold has no until and met_at: {line!r}")
        met_at = hold["met_at"]
        if met_at is None:
            continue
        if not isinstance(met_at, str):
            raise StepFailed(INTAKE, f"error: {what} printed a plan whose hold's met_at is no time: {line!r}")
        found[number_of(line, repo, INTAKE)] = printed_time(met_at, repo, INTAKE)
    return found


def wanted(rows: Sequence[Row]) -> dict[int, Kind]:
    """The watch rows' items the queue lists; one in QUESTION is in no other kind (S-069-6)"""
    kinds: dict[int, Kind] = {}
    for row in rows:
        if row.state == "PROMOTION_DUE" and (found := PROPOSAL_DETAIL.match(row.detail)) is not None:
            kinds.setdefault(int(found.group(1)), Kind.PROMOTION)
        elif row.state == "PRS_PARKED" and (part := TO_MERGE_PART.search(row.detail)) is not None:
            for n in NUMBERS.findall(part.group(1)):
                kinds.setdefault(int(n), Kind.TO_MERGE)
    for row in rows:
        if row.state == "NEEDS_DECISION":
            for n in NUMBERS.findall(row.detail):
                kinds[int(n)] = Kind.QUESTION
    return kinds


# -- the items as GitHub has them now ----------------------------------------------------------------


def repository(text: str, what: str) -> dict[str, Any]:
    """The repository of a GraphQL answer"""
    data = decoded(text, what, GRAPHQL)
    inner = data.get("data") if isinstance(data, dict) else None
    found = inner.get("repository") if isinstance(inner, dict) else None
    if not isinstance(found, dict):
        raise StepFailed(GRAPHQL, f"error: {what} printed no repository")
    return found


def nodes(found: Mapping[str, Any], key: str, where: str) -> list[dict[str, Any]]:
    """A connection's nodes"""
    if not isinstance(found.get(key), dict):
        raise StepFailed(GRAPHQL, f"error: {where}: no {key}")
    listed = found[key].get("nodes")
    if not isinstance(listed, list) or not all(isinstance(n, dict) for n in listed):
        raise StepFailed(GRAPHQL, f"error: {where}: {key} has no nodes")
    return listed


def trusted_item(node: Mapping[str, Any], bot_login: str | None, incident: str = INCIDENT) -> bool:
    """Whether an item is no outsider's (issue_origin.origin, D-267): only such a one is on the queue, which lists
    what waits on the maintainer. The workflows' Bot's issue of a kind of KINDS is one; its pull request, of no
    kind, is not. incident: the repository's [operate] incident_label"""
    author = node["author"]
    bot = (author or {}).get("__typename") == "Bot"
    wrote = issue_origin.Wrote(item_text.login(author), str(node["authorAssociation"]), bot)

    def said() -> issue_origin.Opened:
        if node["__typename"] != "Issue":
            return issue_origin.Opened((), ())
        return triage_text.opened(item_text.issue_labels(node), node["body"] or "")

    return issue_origin.origin(wrote, said, bot_login, incident).origin is not issue_origin.WrittenBy.OUTSIDER


def labelled_since(node: Mapping[str, Any], label: str, where: str) -> dt.datetime | None:
    """The newest event adding label, or None"""
    times = [
        item_text.timestamp(str(event["createdAt"]))
        for event in nodes(node, "timelineItems", where)
        if isinstance(event.get("label"), dict) and event["label"].get("name") == label
    ]
    return max(times, default=None)


def asked_since(comments: Sequence[Mapping[str, Any]], bot_login: str | None) -> dt.datetime | None:
    """The newest needs-decision question by a trusted author (an outsider's never counts)"""
    times = [
        item_text.timestamp(str(c["createdAt"]))
        for c in comments
        if question_family.is_question(str(c["body"] or ""))
        and item_text.trusted(item_text.login(c.get("author")), str(c.get("authorAssociation") or "NONE"), bot_login)
    ]
    return max(times, default=None)


def revised_since(comments: Sequence[Mapping[str, Any]], bot_login: str | None, opened: dt.datetime) -> dt.datetime:
    """A plan's newest revision: the newest comment the --bot-login opened with a plan-revised pair (spec
    160) whose rev is higher than the one before it, else its opening; anyone else's revises nothing"""
    since, rev = opened, 0
    for c in sorted(comments, key=lambda c: item_text.timestamp(str(c["createdAt"]))):
        by_bot = bot_login is not None and item_text.same_login(item_text.login(c.get("author")), bot_login)
        revised = plan_marks.revised(str(c["body"] or "")) if by_bot else None
        at = item_text.timestamp(str(c["createdAt"]))
        if revised is not None and revised > rev and at >= since:
            since, rev = at, revised
    return since


def queue_item(
    repo: str,
    kind: Kind,
    node: Mapping[str, Any],
    bot_login: str | None,
    given: dt.datetime | None = None,
    maintainers: Maintainers = None,
    incident: str = INCIDENT,
) -> Item | None:
    """The row for one item as GitHub has it now, or None: closed (open, for NO_REASON), untrusted
    (S-069-9), its label gone, or its question answered since the watch read it (S-069-1). given is the time
    a state script already gave it: YOUR_ITEM's hand-off, or a PLAN's met hold (spec 098), which it waits
    since when later than its newest revision"""
    where = f"{GRAPHQL} for {repo}#{node.get('number')}"
    missing = [k for k in ITEM_KEYS if k not in node]
    if missing or node.get("__typename") not in ("Issue", "PullRequest"):
        raise StepFailed(GRAPHQL, f"error: {where}: not an issue or pull request with {missing or ITEM_KEYS}")
    labels = {str(label["name"]) for label in nodes(node, "labels", where)}
    if node["state"] != ("CLOSED" if kind is Kind.NO_REASON else "OPEN"):
        return None
    if not trusted_item(node, bot_login, incident):
        return None
    since = item_text.timestamp(str(node["createdAt"]))
    match kind:
        case Kind.NO_REASON:
            if not node.get("closedAt"):
                raise StepFailed(GRAPHQL, f"error: {where}: closed with no closedAt")
            since = item_text.timestamp(str(node["closedAt"]))
        case Kind.PLAN:
            revised = revised_since(nodes(node, "comments", where), bot_login, since)
            since = revised if given is None else max(revised, given)
        case Kind.YOUR_ITEM:
            since = given or since
        case Kind.QUESTION:
            comments = nodes(node, "comments", where)
            thread = item_rules.comment_tuples({"comments": {"nodes": comments}}, bot_login)
            label = item_rules.DECISION_LABEL
            if label not in labels or not triage_text.waits_on_decision(thread, bot_login, maintainers):
                return None
            since = asked_since(comments, bot_login) or labelled_since(node, label, where) or since
        case Kind.TO_MERGE | Kind.UPSTREAM:
            label = label_registry.READY if kind is Kind.TO_MERGE else item_rules.UPSTREAM_LABEL
            if label not in labels:
                return None
            since = labelled_since(node, label, where) or since
    return Item(repo, kind, int(node["number"]), str(node["url"]), str(node["title"]), since)
