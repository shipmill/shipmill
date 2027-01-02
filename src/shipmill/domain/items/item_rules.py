"""The item rules (#3114): the triage read's state rule over an open issue, by its facts or its
node's text (classify_open, read_state), the context one read gives it (facts_context), a pull
request's waiting row (pull_row), an item's holder (held_by), the state table (STATES) and
`domain.items.state.Rules` of this version (TriageRules), with the `*_rule` helpers they read through.

Spec 169 slice 4 lifted it into `domain/` as it was. It runs no process, reads no GitHub, no clock
and parses no command line: a rule that needs the time takes ``now`` from its caller. What the rules
read of a repo beyond an item's facts comes through a reader its caller passes in (D-208):
RuleAnswers, and RevisitReads, DirectionIdReads and DirectionHistoryReads for the Revisit on reader,
the direction's ids and its history. RuleReads derives them from `domain.RepoReads`, whose answers
`forge` reads and `store` keeps (S-169-15). Input a rule refuses raises RulesFailed, which the
triage read's main writes as `error: <message>` and exits 2 on, as it did when the rules lived
there.
"""

import datetime as dt
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, NamedTuple, NoReturn, Protocol

from shipmill.domain import author as authors
from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import GOAL_ID, NON_GOAL_ID, SEGMENT, glob_regex
from shipmill.domain.items import (
    answers,
    command_marks,
    issue_origin,
    item_marks,
    item_text,
    label_registry,
    plan_rule,
    readings,
)
from shipmill.domain.items import label as labels_of
from shipmill.domain.items.clause import UNHELD, HoldState
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Closed, ItemFacts, PullLink, PullState, Remark, TextFacts, opening
from shipmill.domain.items.item_text import (
    GHOST,
    MAINTAINER,
    ROLE_PREFIX,
    UTC,
    Parent,
    Person,
    Ref,
    author_of,
    by_agent,
    by_trusted,
    covers_part,
    depends_facts,
    fold,
    issue_labels,
    item_depends,
    label_roles,
    labels_assignee_note,
    login,
    maintainers_item,
    opening_kind,
    opens_as,
    own_body,
    person_facts,
    ref_of,
    said,
    said_trusted,
    same_login,
    spec_for,
    timeline_pulls,
    triage_comments,
    triage_remarks,
    trusted,
    without_refused_ids,
)
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.repo_reads import DECIDED_WINDOW, Answer, RepoReads, TagDiff, no_checkout
from shipmill.domain.items.source import ItemSource, Known, Unread
from shipmill.domain.items.stacked import OpenHeads, stacked_on
from shipmill.domain.items.state import PLAN_ROW, UNREAD, Derivation, PullRow, StackedRow, Triaged, relays_done
from shipmill.domain.marks import codec, plan_marks, question_family, thread_marks
from shipmill.domain.marks import verdicts as verdict_marks
from shipmill.domain.marks.codec import FILED_KIND, READINGS_KIND, CommentRef, Marker, Token
from shipmill.domain.marks.question_family import is_decided, is_question, is_relay
from shipmill.domain.reference import ItemRef


class RulesFailed(ShipmillError):
    """Input a rule refuses, such as a time with no timezone: every command refuses with its message
    and exits 2 (#3114)"""


def fail(message: str) -> NoReturn:
    """A rule's refusal: RulesFailed with ``message``, which the caller's command line reports"""
    raise RulesFailed(message)


class DirectionHistoryReads(Protocol):
    """#3114: the default branch's newest commit changing the direction (spec 111), as the
    triage read's DirectionHistory reads it: its time and oid, or None when none did"""

    def newest(self) -> tuple[dt.datetime, str] | None: ...


class RevisitReads(Protocol):
    """#3114: what a postponed issue's ``Revisit on:`` line is read against (spec 061), as the
    triage read's Revisits reads it: the direction's history when the checkout holds the
    direction, the paths read against the tags, the newest stable tag before a moment, and the
    files changed between two tags (None when neither the checkout nor the compare can list them all)"""

    @property
    def direction(self) -> DirectionHistoryReads | None: ...

    def tagged(self, paths: list[str]) -> list[str]: ...

    def base(self, moment: dt.datetime) -> str | None: ...

    def changed(self, base: str, newest: str) -> list[str] | None: ...


class DirectionIdReads(Protocol):
    """#3114: the direction's goal and non-goal ids (spec 111), as the triage read's
    DirectionIds reads them: why a verdict serving a goal no longer stands, and whether a
    non-goal is no longer listed"""

    def goal_gone(self, goal: str) -> str | None: ...

    def non_goal_gone(self, non_goal: str) -> bool: ...


# A decision taken at notify carries this label (spec 030); a veto comment updates the item, so
# a closed one is read back over VETO_WINDOW, in the first query, never with a call per issue
DECIDED_LABEL = label_registry.DECIDED


RELAY_NOT_COUNTED = "relay not counted: {reason}"  # as pr_gate.py words a relay out of its grammar


DECISION_LABEL = labels_of.NEEDS_DECISION  # references/needs-decision.md
# A report of a fault another repo owns, or a stand-in for another repo's work (spec 038): it
# waits outside, for the product's coordinator or, without one, the maintainer
UPSTREAM_LABEL = label_registry.UPSTREAM
UPGRADE_LABEL = label_registry.UPGRADE  # a config upgrade's issue (spec 014), a kind of issue_origin.KINDS


LONGEST_WINDOW = dt.timedelta(hours=168)  # veto_hours' ceiling (spec 030)
# A goal's plan (spec 028): product-intake's intake_state.py PLAN_LABEL, and the verdict its
# triage comment on a plan starts with, "Triage: **plan**. ..."
PLAN_LABEL = label_registry.GOAL_PLAN
# Spec 097: a plan whose holds have all closed reads TRIAGED with this note, never UNBLOCKED
PLAN_WORK_CLOSED = "work closed; product intake reports the outcome"
# Spec 106 (#2047): the App's proposed goal, product-intake's intake_state.py GOAL_PROPOSAL_LABEL;
# one a trusted author opened waits on the maintainer, read TRIAGED from the start with this note
GOAL_PROPOSAL_LABEL = label_registry.GOAL_PROPOSAL
GOAL_PROPOSAL_NOTE = "goal proposal: waits on the maintainer"
# Spec 145: the pool review's record issue, its proposals the maintainer's to take or decline;
# one a trusted author opened is never work to triage (S-145-16)
POOL_REVIEW_LABEL = label_registry.POOL_REVIEW
POOL_REVIEW_NOTE = "pool review record: its proposals wait on the maintainer"
# #2073: the note of one the --bot-login opened, the App's (intake_state.py's rule: its author is
# the --bot-login), whose sub-issue opportunity is accepted for a new goal; the note above its prefix
APP_GOAL_PROPOSAL_NOTE = f"{GOAL_PROPOSAL_NOTE}; opened by the App"
# #1766: the note of a NEW issue labelled postponed that no trusted triage comment gave a reason
POSTPONED_UNTRIAGED = "postponed label without a triage comment"
LABELLED_BLOCKED = "labelled blocked"  # a blocked label that names no item


# The thread kinds a session writes (a hand-off, still-waits, verified, close-confirmed, a
# parent's check and a veto's take-up) are read from their pairs alone (thread_marks, spec 160
# part 3d): a trusted author's or the --bot-login's comment carrying the agent marker (D-16,
# D-62), never a person's hand-typed line (D18). A check comment's time, as notes show it
CHECK_AFTER_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


RELAYED = "relayed"  # the end of a DECIDED note read from a relay, which tier 6 of the watch keeps


CLOSED_STATES = ("CLOSED", "NOT_PLANNED", "MERGED")  # a hold in one of these holds nothing
# Spec 130 (S-130-11): a hold's state as its start record names it; one read in no such state (unread)
# holds, so reads open
HOLD_STATES = {
    "OPEN": HoldState.OPEN.value,
    "MERGED": HoldState.MERGED.value,
    "CLOSED": HoldState.CLOSED.value,
    "NOT_PLANNED": HoldState.CLOSED.value,
    "CLOSED_UNMERGED": HoldState.CLOSED.value,
}


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time, as item_text.timestamp reads it; one it refuses fails the read
    (exit 2) with its line"""
    try:
        return item_text.timestamp(text)
    except ShipmillError as error:
        fail(str(error))


# Each role's fillers, from the --role flags: (user logins, @org/team entries)
Roles = dict[str, tuple[tuple[str, ...], tuple[str, ...]]]


def item_roles(issue: dict[str, Any]) -> list[str]:
    """The roles of a person's item, label names compared case-insensitively (spec 036): its
    role:<name> labels' names, with human counting as role:maintainer, in label order; empty
    for an issue that is no person's item"""
    return label_roles(issue_labels(issue))


def person_item(labels: Labels) -> bool:
    """A person's item, by its labels: labelled human or role:<name> (spec 017, spec 036). #3430:
    it reads the labels its caller read from the node (issue_labels) or the facts"""
    return bool(label_roles(labels))


def unique(names: list[str]) -> tuple[str, ...]:
    """The names in order, each once; GitHub logins and team slugs ignore case"""
    seen: dict[str, str] = {}
    for name in names:
        seen.setdefault(name.lower(), name)
    return tuple(seen.values())


def resolve_roles(own: Sequence[str], roles: Roles) -> tuple[tuple[str, ...], tuple[str, ...], list[str]]:
    """resolve over a person's item's roles, as item_roles reads them (#2922)"""
    users: list[str] = []
    teams: list[str] = []
    undefined: list[str] = []
    for role in own:
        if role not in roles:
            undefined.append(role)
        given_users, given_teams = roles.get(role, roles[MAINTAINER])
        users += given_users
        teams += given_teams
    return unique(users), unique(teams), undefined


def has_check(node: Mapping[str, Any], bot_login: str | None) -> bool:
    """Whether an item's body says how its result is checked (spec 042, spec 160): shipmill's own
    body (own_body) by its `item check=yes` pair alone; a person's by the `read check=yes`
    reading bound to it (readings.node_reading), never its `## Check` section. A body read
    without its createdAt or its comments binds no reading, so a person's has none there"""
    if own_body(node, bot_login):
        found = item_marks.read(str(node.get("body") or ""), item_marks.HOME)
        return found is not None and found.check
    reading = readings.node_reading(node, item_marks.HOME, bot_login)  # a yes key names no item
    return reading is not None and reading.values.get("check") is True


def accepted_spec_marks(pull: dict[str, Any], bot_login: str | None) -> list[tuple[dict[str, Any], dt.datetime]]:
    """A pull request's decided comments for the zone accepted-spec (spec 067), oldest first,
    each with its until=: it carries the decided marker (question_family.decided), by the
    --bot-login or an OWNER, MEMBER, or COLLABORATOR (D-16); anyone else's never counts"""
    marks = []
    for comment in pull["comments"]["nodes"]:
        # spec 067: a spec approved at notify carries this decided marker on its merged pull request
        decided = question_family.decided(comment["body"])
        until = None if decided is None or decided.zone != "accepted-spec" else decided.until
        author, association = login(comment.get("author")), str(comment.get("authorAssociation") or "NONE")
        if until is not None and trusted(author, association, bot_login):
            marks.append((comment, until))
    return marks


@dataclass(frozen=True, slots=True)
class BadUntil:
    """An accepted-spec decided comment's until= that isn't within LONGEST_WINDOW after the comment"""

    until: dt.datetime


# Spec 067's hold of a build issue, as spec 130's start record names it (S-130-11): the spec
# pull request, its window's end as a UTC time (None once vetoed), the vetoing login (None
# while its window runs), and the login of a trusted person's comment after the decided marker
# that waits unread (spec 160 section 1), None for none: it may be a veto, so the window holds
# while it waits, re-read each run, UNREAD_RECHECK ahead. In that login's place, BadUntil: an
# until= that gives no window to wait for, held the same way (#3839)
Veto = tuple[int, str | None, str | None, str | BadUntil | None]
UNREAD_RECHECK = dt.timedelta(hours=1)


def veto_hold(
    pull: dict[str, Any], bot_login: str | None, now: dt.datetime, maintainers: Container[str] = frozenset()
) -> Veto | None:
    """What a merged spec pull request approved at notify (an accepted-spec decided comment,
    spec 067) holds its build issues on, or None once nothing does. An unanswered trusted veto
    (a maintainer's relayed one too, D-103) holds them whenever it came: a veto never releases
    them, its take-up closes them. Else its veto window holds them, veto_hours from its merge:
    the newest such comment's until= less its post time is veto_hours, run from the merge, and
    never ending before until= itself. An until= out of LONGEST_WINDOW after its comment gives no
    window, so it holds them until the comment is right, never releasing them (#3839)"""
    marks = accepted_spec_marks(pull, bot_login)
    if not marks:
        return None  # approved at ask or by a person's merge: nothing to wait for
    number = pull["number"]
    who = vetoed(comment_tuples(pull, bot_login), bot_login, maintainers)
    if who is not None:
        return number, None, who, None
    comment, until = marks[-1]
    span = until - timestamp(comment["createdAt"])
    if not dt.timedelta(0) < span <= LONGEST_WINDOW:
        return number, f"{(now + UNREAD_RECHECK).astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}", None, BadUntil(until)
    end = max(until, timestamp(pull["mergedAt"]) + span)
    waiting = unread_after_decided(pull, bot_login)
    if waiting is not None:  # spec 160 section 1: it may be a veto, so the window doesn't release
        return number, f"{max(end, now + UNREAD_RECHECK).astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}", None, waiting
    if now >= end:
        return None
    return number, f"{end.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}", None, None


def veto_note(hold: Veto) -> str:
    """A veto_hold as the BLOCKED note names it"""
    number, until, who, waiting = hold
    if who is not None:
        return f"#{number} vetoed by @{who}"
    if isinstance(waiting, BadUntil):
        return (
            f"veto window of #{number} can't be read: its decided comment's until={waiting.until:%Y-%m-%dT%H:%M:%SZ} "
            "is not within 168 hours after the comment"
        )
    if waiting is not None:
        return f"veto window of #{number} holds @{waiting}'s unread comment, until it is read"
    return f"veto window of #{number} until {until}"


def window_notes(holds: Mapping[int, list[Veto]]) -> dict[int, str]:
    """veto_holds as each issue's BLOCKED note"""
    return {n: " | ".join(veto_note(h) for h in found) for n, found in holds.items()}


def linked_prs(issue: dict[str, Any], bot_login: str | None) -> list[tuple[int, str, bool]]:
    """Same-repo PRs that will close the issue (GitHub's closing reference, willCloseTarget, never
    a keyword's text), cover part of it (covers_part), or were linked to it by hand, each with
    whether it closes the whole issue"""
    found: dict[int, tuple[str, bool]] = {}
    for node in issue["timelineItems"]["nodes"]:
        if "subject" in node:
            pr = node["subject"] or {}
            whole = True
        elif node.get("isCrossRepository"):
            continue
        else:
            pr = node.get("source") or {}
            whole = bool(node.get("willCloseTarget"))
            if not (whole or covers_part(pr, issue["number"], bot_login)):
                continue
        if "number" in pr:
            _, before = found.get(pr["number"], ("", False))
            found[pr["number"]] = (pr["state"], whole or before)
    return sorted((n, s, w) for n, (s, w) in found.items())


def spec_prs(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> dict[int, tuple[str, str | None]]:
    """#2248: the same-repo linked PRs that are the issue's spec, not its fix: the `item
    spec_for=` pair that opens its body names the issue (spec_for), as a plain #N or the repo's
    own owner/repo#N; one naming another issue makes none. Each with its state as
    ref_state reads a PR's (OPEN, MERGED, CLOSED_UNMERGED) and when it closed (None while open
    or unread): spec 126 holds the issue on it by that line, whatever a comment says.
    Only a trusted author's PR (D-16: an OWNER, MEMBER, COLLABORATOR, or the --bot-login) is
    one: an outsider's `Spec for #N` neither holds the issue nor refuses its spec (#2478)"""
    found: dict[int, tuple[str, str | None]] = {}
    for node in issue["timelineItems"]["nodes"]:
        if "source" not in node or node.get("isCrossRepository"):
            continue
        pr = node["source"] or {}
        if not trusted(login(pr.get("author")), str(pr.get("authorAssociation") or "NONE"), bot_login):
            continue
        named = spec_for(str(pr.get("body") or ""))
        if named is None or named[1] != issue["number"] or "number" not in pr:
            continue
        if named[0] is None or named[0].lower() == "/".join(repo).lower():
            state = ref_state({**pr, "__typename": "PullRequest"})
            found[int(pr["number"])] = (state, pr.get("closedAt"))
    return found


def own_drafts(issue: dict[str, Any], bot_login: str | None) -> dict[int, bool]:
    """D-67 (#914): the linked open PRs that are drafts the --bot-login authored, each with
    whether it is labelled needs-decision (its question may still wait); none without
    --bot-login. A PR read without isDraft is no draft"""
    if bot_login is None:
        return {}
    found: dict[int, bool] = {}
    for node in issue["timelineItems"]["nodes"]:
        pr = (node.get("subject") if "subject" in node else node.get("source")) or {}
        if node.get("isCrossRepository") or pr.get("state") != "OPEN" or pr.get("isDraft") is not True:
            continue
        if not same_login(login(pr["author"]), bot_login):
            continue
        found[int(pr["number"])] = DECISION_LABEL in issue_labels(pr)
    return found


def stack_base(pulls: Pulls) -> int | None:
    """Spec 130 (S-130-11): the one open pull request of the repo that is no draft and closes the
    whole issue, as linked_prs reads a closer, neither its spec pull request nor a revert; None
    with none or several. Read for an issue reading IN_PROGRESS, so a start record names it on a
    blocker of that issue (its `pr`)"""
    skip = set(pulls.specs) | set(pulls.reverts.values())
    found = [n for n, s, whole in pulls.linked if s == "OPEN" and whole and n not in skip | pulls.drafts]
    return found[0] if len(found) == 1 else None


@dataclass(frozen=True)
class Pulls:
    """#2920: what the triage read's state rule reads of an issue's pull requests: the linked
    ones (linked_prs), the reverts the --bot-login recorded (reverts), its spec pull requests
    (spec_prs), every draft of the repo its timeline links, the --bot-login's open drafts
    (own_drafts), and when each linked pull request merged (merge_times). pulls_read reads them
    from an issue's text, pulls_rule from its facts; tests/test_s158_pull_facts.py holds the two
    equal"""

    linked: tuple[tuple[int, str, bool], ...]
    reverts: Mapping[int, int]
    specs: Mapping[int, tuple[str, str | None]]
    drafts: frozenset[int]
    own_drafts: Mapping[int, bool]
    merged: Mapping[int, str]

    def merge_times(self, numbers: Sequence[int]) -> list[str]:
        """merge_times over the pull requests among ``numbers`` that merged, one time each"""
        return sorted(self.merged[n] for n in set(numbers) if n in self.merged)


def pulls_read(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Pulls:
    """Pulls from an issue's text, as the helpers each read it; for a caller holding a node whose
    facts the model refuses (readable_facts)"""
    merged: dict[int, str] = {}
    for pr, _, _ in timeline_pulls(issue):
        if pr.get("mergedAt"):
            merged[int(pr["number"])] = str(pr["mergedAt"])
    return Pulls(
        tuple(linked_prs(issue, bot_login)),
        reverts(issue, bot_login),
        spec_prs(issue, repo, bot_login),
        frozenset(int(pr["number"]) for pr, _, _ in timeline_pulls(issue) if pr.get("isDraft") is True),
        own_drafts(issue, bot_login),
        merged,
    )


def pulls_rule(facts: ItemFacts, bot_login: str | None) -> Pulls:
    """#2920, S-158-6: Pulls over an issue's facts, reading no GitHub and no text: each helper's
    rule over its linked pull requests and its comments' revert marks"""
    ghost = Author(GHOST, Association.NONE)
    found: dict[int, int] = {}
    for r in facts.comments:
        revert = command_marks.reverted_of(r.opening, facts.ref.repo)
        if revert is not None and bot_login is not None and same_login(r.author.login, bot_login):
            found[revert.pr] = revert.revert
    specs: dict[int, tuple[str, str | None]] = {}
    drafts: dict[int, bool] = {}
    for p in facts.pulls:
        author = p.author or ghost
        if p.spec and trusted(author.login, author.association.value, bot_login):
            state = "CLOSED_UNMERGED" if p.state is PullState.CLOSED else p.state.value
            specs[p.number] = (state, p.closed_at)
        own = bot_login is not None and same_login(author.login, bot_login)
        if own and p.state is PullState.OPEN and p.draft:
            drafts[p.number] = DECISION_LABEL in p.labels
    return Pulls(
        tuple((p.number, p.state.value, p.link is PullLink.WHOLE) for p in facts.pulls if p.link is not None),
        found,
        specs,
        frozenset(p.number for p in facts.pulls if p.draft),
        drafts,
        {p.number: p.merged_at for p in facts.pulls if p.merged_at is not None},
    )


def start_hold(
    kind: str, ref: tuple[str, str, int], state: str | None, until: str | None = None, vetoed: str | None = None
) -> dict[str, Any]:
    """One hold of a start record (spec 130, S-130-11): its kind (blocker, spec, revert, veto),
    the item it is on as owner/repo#N, that item's state as HOLD_STATES names it, the veto
    window's end, the vetoing login, and pr, which stacked fills in"""
    return {
        "kind": kind,
        "on": f"{ref[0]}/{ref[1]}#{ref[2]}",
        "state": HOLD_STATES.get(state or "", HoldState.OPEN.value),
        "until": until,
        "vetoed": vetoed,
        "pr": None,
    }


def start_record(state: str, unheld: str, holds: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Spec 130 (S-130-11): a candidate's start record, None for an issue that is none. A
    candidate reads NEEDS_PR or UNBLOCKED, or reads BLOCKED where its read without its holds
    (unheld) reads one of them; the record names that state and every hold. Data for the gate:
    the issue's state and note stay as read"""
    if state in UNHELD:
        return {"unheld": state, "holds": holds}
    if state == "BLOCKED" and unheld in UNHELD:
        return {"unheld": unheld, "holds": holds}
    return None


def stacked(
    row: dict[str, Any], bases: Mapping[int, int], repo: tuple[str, str], children: Container[int] = frozenset()
) -> dict[str, Any]:
    """A row whose start record holds on a blocker of the repo that reads IN_PROGRESS through its
    one open non-draft closer (bases, by number, stack_base) with that pull request as the hold's
    pr, `#P`; any other row as it is. A hold on one of the row's own sub-issues of the repo
    (children, by number) is never a stack base: a sub-issue is its parent's member, not a
    dependency to build on (spec 162 section 1, #3176), so it holds by the blocker clause"""
    start = row.get("start")
    if start is None:
        return row
    own = "/".join(repo).lower()
    holds = []
    for hold in start["holds"]:
        where, _, number = str(hold["on"]).rpartition("#")
        stackable = hold["kind"] == "blocker" and where.lower() == own and int(number) not in children
        base = bases.get(int(number)) if stackable else None
        holds.append({**hold, "pr": None if base is None else f"#{base}"})
    return {**row, "start": {**start, "holds": holds}}


def reverts(issue: dict[str, Any], bot_login: str | None) -> dict[int, int]:
    """Spec 079: each merged pull request #N that `shipmill revert open` reopened the issue
    over, with its revert #R, read from the --bot-login's comments the `reverted pull=#N by=#R`
    pair opens (spec 160; a legacy one is unread, D-199), the newest per #N. None without
    --bot-login: the same pair by anyone else counts for nothing"""
    if bot_login is None:
        return {}
    found: dict[int, int] = {}
    for c in issue["comments"]["nodes"]:
        mark = command_marks.reverted(str(c["body"] or ""))
        if mark is not None and same_login(login(c.get("author")), bot_login):
            found[mark.pr] = mark.revert
    return found


def hold_refs(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> dict[tuple[str, str, int], int]:
    """S-160-23: each issue or pull request the issue's comments hold it on, with the index of the
    newest comment naming it: a `waits-on` pair without `turn` opening a comment of shipmill's own
    (`shipmill wait`), and the `holds` of the reading bound to a person's comment
    (`read holds=`, from the item's readings comment), never prose: a person's "waits on #12" holds
    once a reading says so, and a status comment's or a relay's prose holds nothing (spec 090,
    #1976). The issue itself is never one, in any spelling (#1005). D-62: where the --bot-login
    names the App, a pair or a readings comment by anyone else holds nothing"""
    said_by = [said(c) for c in issue["comments"]["nodes"]]
    return said_hold_refs(int(issue["number"]), said_by, repo, bot_login)


def said_hold_refs(
    number: int, comments: Sequence[command_marks.Said], repo: tuple[str, str], bot_login: str | None
) -> dict[Ref, int]:
    """hold_refs over an issue's comments as Said, the issue ``number``"""
    refs: dict[tuple[str, str, int], int] = {}
    for i, held in sorted(command_marks.holds(comments, "/".join(repo), bot_login).items()):
        refs.update((ref_of(r), i) for r in held)
    own = fold((*repo, number))
    return {r: i for r, i in refs.items() if fold(r) != own}


def trusted_holds(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> dict[Ref, int]:
    """trusted_said_holds over an issue's node: an outsider's comment is read without its
    databaseId, which trusted_said_holds drops unread, so a refused one there fails nothing"""
    nodes = issue["comments"]["nodes"]
    said_by = [said(c if by_trusted(c, bot_login) else {**c, "databaseId": None}) for c in nodes]
    return trusted_said_holds(int(issue["number"]), said_by, repo, bot_login)


def trusted_said_holds(
    number: int, comments: Sequence[command_marks.Said], repo: tuple[str, str], bot_login: str | None
) -> dict[Ref, int]:
    """said_hold_refs over the comments a trusted author wrote (D-16: an OWNER, MEMBER, COLLABORATOR,
    or the --bot-login; said_trusted), each index still the comment's own: an outsider's waits-on
    pair, or a reading of an outsider's text, holds nothing (#2478), and an outsider's readings
    comment reads nobody's (#3015)"""
    kept = [c if said_trusted(c, bot_login) else replace(c, body="", id=None) for c in comments]
    return said_hold_refs(number, kept, repo, bot_login)


def is_readings(body: str) -> bool:
    """Whether a comment is an item's readings comment: shipmill's own, the `readings` pair
    opening it (spec 160 part 2)"""
    found = codec.opening(body, "shipmill/shipmill")
    return bool(found) and isinstance(found[0], Marker) and found[0].kind == READINGS_KIND


def agent_holds(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """unlinked_holds' agent's newest word (spec 041, #1645): the holds (hold_refs) its newest
    trusted comment with the agent marker, or by the --bot-login, names, save a status comment,
    a needs-decision question, a relay and the readings comment; none without such a comment"""
    agents = [
        c
        for c in issue["comments"]["nodes"]
        if (by_agent(c["body"]) or (bot_login is not None and same_login(login(c.get("author")), bot_login)))
        and by_trusted(c, bot_login)
        and not command_marks.is_status(c["body"])
        and not is_question(c["body"])
        and not is_relay(c["body"])
        and not is_readings(c["body"])  # the readings comment records a person's words, never the agent's
    ]
    return list(hold_refs({"number": issue["number"], "comments": {"nodes": agents[-1:]}}, repo, bot_login))


def unlinked_of(
    named: Sequence[Ref],
    repo: tuple[str, str],
    body: Sequence[Ref],
    native: Mapping[Ref, Any],
    states: Mapping[Ref, str],
    issues: Container[Ref],
    home: str | None = None,
) -> list[Ref]:
    """unlinked_holds over the holds the agent's newest word names (agent_holds, remark_holds)"""
    recorded = {fold(r) for r in (*body, *native)}
    component = home is not None and home.lower() != "/".join(repo).lower()
    own = (repo[0].lower(), repo[1].lower())
    return sorted(
        r
        for r in named
        if r in issues
        and fold(r) not in recorded
        and states.get(r) not in (*CLOSED_STATES, "CLOSED_UNMERGED")
        and not (component and fold(r)[:2] != own)
    )


def ref_state(node: dict[str, Any]) -> str:
    """An upstream issue's state (OPEN, CLOSED, and NOT_PLANNED for one closed as not
    planned: it holds nothing, but its work never landed), or a pull request's (OPEN,
    MERGED, and CLOSED_UNMERGED for one closed without merging, such as a refused spec PR:
    the issue reads SPEC_REFUSED until a newer triage comment decides again). GitHub
    numbers issues and PRs in one sequence, so owner/repo#N may be either"""
    state: str = node.get("state", "UNKNOWN")
    if node.get("__typename") == "Issue" and state == "CLOSED" and node.get("stateReason") == "NOT_PLANNED":
        return "NOT_PLANNED"
    if node.get("__typename") == "PullRequest" and state == "CLOSED":
        return "CLOSED_UNMERGED"
    return state


# An issue's loop on a cycle (cycles), with the issue on it that breaks it, or None (spec 041)
Cycle = tuple[list[Ref], Ref | None]


def native_holds(issue: dict[str, Any]) -> dict[Ref, tuple[str, str, str | None]]:
    """The issues the forge says hold this one, each with its kind ("native" for one it
    is blocked by, "child" for a sub-issue, which wins when it is both), its state as
    ref_state reads it, and when it closed (None while open). An issue fetched without
    them (the forge refused them) has none"""
    holds: dict[Ref, tuple[str, str, str | None]] = {}
    for field, kind in (("blockedBy", "native"), ("subIssues", "child")):
        for node in (issue.get(field) or {}).get("nodes", []):
            owner, _, name = node["repository"]["nameWithOwner"].partition("/")
            ref = (owner, name, int(node["number"]))
            if kind == "child" or ref not in holds:
                holds[ref] = (kind, ref_state({**node, "__typename": "Issue"}), node.get("closedAt"))
    return holds


HOLD_AGE = dt.timedelta(minutes=10)  # #2921: how old a hold's facts may be when the triage read reads its state
UNREAD_STATE = ("UNKNOWN", None)  # a hold whose facts couldn't be read, as ref_state reads a node with no state


def hold_state(facts: ItemFacts) -> tuple[str, str | None]:
    """#2921: a hold's state as ref_state reads its node (OPEN, CLOSED, NOT_PLANNED; a pull
    request's MERGED or CLOSED_UNMERGED), and when it closed, from its own facts. A closed pull
    request whose facts don't say whether it merged is refused"""
    if facts.open:
        return "OPEN", None
    if facts.kind is Kind.PULL:
        if facts.closed_as is None:
            raise ShipmillError(f"{facts.ref}: a closed pull request's facts don't say whether it merged")
        return ("MERGED" if facts.closed_as is Closed.MERGED else "CLOSED_UNMERGED"), facts.closed_at
    return ("NOT_PLANNED" if facts.closed_as is Closed.NOT_PLANNED else "CLOSED"), facts.closed_at


def relation_reads(
    facts: ItemFacts, source: ItemSource, max_age: dt.timedelta
) -> dict[ItemRef, tuple[str, str | None]]:
    """#2921, S-158-6: each item the forge relates to the issue (its blocked-by relations and
    sub-issues) with its state and close time, read from that item's own facts through the
    source; one the source couldn't read reads UNKNOWN, as ref_state reads a node without a
    state. holds_facts' ``relations``"""
    refs = list(dict.fromkeys((*facts.blocked_by, *facts.children)))
    found = source.read(refs, max_age=max_age)
    states: dict[ItemRef, tuple[str, str | None]] = {}
    for ref in refs:
        read = found.get(ref)
        if read is None:
            raise ShipmillError(f"{facts.ref}: the item source answered nothing for its relation {ref}")
        states[ref] = UNREAD_STATE if isinstance(read, Unread) else hold_state(read.facts)
    return states


@dataclass(frozen=True)
class Holds:
    """#2921: an issue's holds as classify_open reads them: the items its body's `item depends=` pair
    or reading names and its own waits-on comments hold it on (body, item_depends), those a trusted
    comment's waits-on pair or reading holds names with its index (named), the forge's relations
    with each one's kind, state and close time (native), and the holds the agent's newest word
    names (spoken), which HOLD_UNLINKED reads"""

    body: list[Ref]
    named: dict[Ref, int]
    native: dict[Ref, tuple[str, str, str | None]]
    spoken: list[Ref]


def holds_text(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Holds:
    """Holds from an issue's node, its body's and comments' text: holds_facts' reading of the
    issue's facts gives the same (tests/test_s158_triage_holds.py)"""
    return Holds(
        item_depends(issue, repo, bot_login),
        trusted_holds(issue, repo, bot_login),
        native_holds(issue),
        agent_holds(issue, repo, bot_login),
    )


def holds_facts(facts: ItemFacts, bot_login: str | None, relations: Mapping[ItemRef, tuple[str, str | None]]) -> Holds:
    """#2921, S-158-6: Holds from an issue's facts, reading no text: its recorded depends'
    references, each trusted remark's holds (D-16, #2478), the
    agent's newest word's (remark_holds), and its blocked-by relations and sub-issues, a
    sub-issue winning when both, each with its state and close time from ``relations``"""
    named: dict[Ref, int] = {}
    held = facts_holds(facts, bot_login)
    for i, said_by in enumerate(facts.comments):
        if trusted(said_by.author.login, said_by.author.association.value, bot_login):
            named.update((ref_of(r), i) for r in held.get(i, ()))
    native: dict[Ref, tuple[str, str, str | None]] = {}
    for kind, refs in (("native", facts.blocked_by), ("child", facts.children)):
        for ref in refs:
            if ref not in relations:
                raise ShipmillError(f"{facts.ref}: no state was read for its relation {ref}")
            if kind == "child" or ref_of(ref) not in native:
                native[ref_of(ref)] = (kind, *relations[ref])
    return Holds(
        [ref_of(r) for r in recorded_facts(facts, bot_login)],
        named,
        native,
        remark_holds(facts, bot_login),
    )


def remark_holds(facts: ItemFacts, bot_login: str | None) -> list[Ref]:
    """agent_holds over an issue's facts: the holds of the newest trusted remark with the agent
    marker, or by the --bot-login, that is no status comment, question, relay or readings comment"""
    held = facts_holds(facts, bot_login)
    agents = [
        i
        for i, r in enumerate(facts.comments)
        if (r.agent or (bot_login is not None and same_login(r.author.login, bot_login)))
        and trusted(r.author.login, r.author.association.value, bot_login)
        and opening_kind(r) not in (command_marks.STATUS, question_family.QUESTION_KIND, question_family.RELAY_KIND)
        and not any(m.kind == READINGS_KIND for m in r.marks)
    ]
    return [ref_of(r) for r in held.get(agents[-1], ())] if agents else []


def shortest_loop(graph: dict[Ref, list[Ref]], node: Ref) -> list[Ref] | None:
    """The shortest loop through node in graph (each issue's open holds, as folded refs, spec
    041), rotated to start at its least ref, ties broken by the least sequence: the loop's
    refs without the first repeated, or None when node is on no loop. A ref is on a shortest
    loop through node exactly when it is i steps from node and the loop's length less i steps
    back to it. The least loop starts at the least such ref, and is the least shortest path
    from it to node, then the least from node back to it: each walked by taking the least
    next ref one step nearer the end. That is linear per step, where enumerating every
    shortest loop grows exponentially on a dense backlog"""
    back = reverse(graph)
    ahead, behind = distances(graph, node), distances(back, node)
    lengths = [ahead[ref] + 1 for ref in back.get(node, []) if ref in ahead]
    if not lengths:
        return None
    size = min(lengths)
    first = min([node, *(ref for ref, step in ahead.items() if step + behind.get(ref, size) == size and step)])

    def walk(start: Ref, near: dict[Ref, int], steps: int) -> list[Ref]:
        path = [start]
        for left in range(steps - 1, 0, -1):
            path.append(min(ref for ref in graph.get(path[-1], []) if near.get(ref) == left))
        return path

    if first == node:
        return walk(node, behind, size)
    return walk(first, behind, behind[first]) + walk(node, distances(back, first), ahead[first])


def reverse(graph: dict[Ref, list[Ref]]) -> dict[Ref, list[Ref]]:
    """graph with every edge turned round"""
    back: dict[Ref, list[Ref]] = {}
    for ref, holds in graph.items():
        for hold in holds:
            back.setdefault(hold, []).append(ref)
    return back


def distances(graph: dict[Ref, list[Ref]], start: Ref) -> dict[Ref, int]:
    """Each ref graph reaches from start, with the fewest steps it takes"""
    found = {start: 0}
    queue = [start]
    for ref in queue:
        for hold in graph.get(ref, []):
            if hold not in found:
                found[hold] = found[ref] + 1
                queue.append(hold)
    return found


def cycle_facts(facts: ItemFacts, bot_login: str | None) -> list[Ref] | None:
    """#2923, S-158-6: cycle_links from an issue's facts, reading no text: triaged is a triage
    remark, a person's item its labels' roles"""
    triaged = bool(triage_remarks(facts.comments, bot_login))
    if not (triaged or label_roles(facts.labels)):
        return None
    return [ref_of(r) for r in (*depends_facts(facts, bot_login), *facts.blocked_by, *facts.children)]


def loops_of(links: Mapping[int, list[Ref] | None], repo: tuple[str, str], skipped: set[int]) -> dict[int, list[Ref]]:
    """cycles over each open issue's links (None for one with none), kept to the repo's open
    issues; a ``skipped`` issue has none"""
    home = fold((*repo, 0))[:2]
    numbers = set(links)
    graph: dict[Ref, list[Ref]] = {}
    for number, linked in links.items():
        if number in skipped or linked is None:
            continue
        holds = {fold(ref) for ref in linked}
        graph[(*home, number)] = sorted(r for r in holds if r[:2] == home and r[2] in numbers and r[2] != number)
    found: dict[int, list[Ref]] = {}
    for key in graph:
        loop = shortest_loop(graph, key)
        if loop is not None:
            found[key[2]] = [(*repo, ref[2]) for ref in [*loop, loop[0]]]
    return found


def glob_match(path: str, filename: str) -> bool:
    return glob_regex(path).fullmatch(filename) is not None


# Spec 111: the direction's paths a postpone names, read by time against the default branch
DIRECTION_PATHS = ("docs/product.md", "docs/product/**")


def direction_rule(verdicts: Sequence[VerdictSeen], direction: DirectionHistoryReads) -> str | None:
    """direction_changed over the triage comments as VerdictSeen reads them"""
    if not verdicts:
        return None
    if not any(p in DIRECTION_PATHS for p in verdicts[-1].verdict.revisit):
        return None
    commit = direction.newest()
    if commit is None or not commit[0] > verdicts[-1].at:
        return None
    return commit[1][:7]


@dataclass(frozen=True)
class VerdictSeen:
    """#2921: one triage comment by a trusted author (D-16) as the postponed, REVISIT and verdict
    rules read it, from its text (verdicts_seen) or its remark (remark_verdicts) alike: its time,
    and what its verdict marker says (verdicts.Verdict: implement, plan, revisit)"""

    at: dt.datetime
    verdict: verdict_marks.Verdict


def verdicts_seen(comments: list[dict[str, Any]], bot_login: str | None) -> list[VerdictSeen]:
    """The triage comments (triage_comments), oldest first, as VerdictSeen reads their verdict markers (spec 160);
    their `grouped` items, which these rules don't read, are read against a placeholder repo"""
    return [
        VerdictSeen(timestamp(c["createdAt"]), marker_verdict(c["body"], verdict_marks.REPO))
        for _, c in triage_comments(comments, bot_login)
    ]


def marker_verdict(body: str, repo: str) -> verdict_marks.Verdict:
    """A triage comment's verdict marker (spec 160 part 3c), read through `verdicts`; a comment no
    verdict pair opens is refused, so a caller asks is_verdict first"""
    found = verdict_marks.read(body, repo)
    if found is None:
        raise ShipmillError("a triage comment's verdict is read from the verdict pair that opens it, and none does")
    return found


def remark_verdicts(remarks: Sequence[Remark], bot_login: str | None) -> list[VerdictSeen]:
    """verdicts_seen over remarks, reading no text: each one's opening verdict marker"""
    return [VerdictSeen(r.at, verdict) for _, r, verdict in triage_remarks(remarks, bot_login)]


@dataclass(frozen=True)
class Checks:
    """#2921: what classify_open reads of an issue's ## Check, check markers and triage verdicts:
    whether its body has a ## Check section (spec 042), each comment as the ## Check rules read
    it (CheckSeen), and each triage comment as the postponed, REVISIT and verdict rules read it
    (VerdictSeen), oldest first"""

    checked: bool
    seen: tuple[CheckSeen, ...]
    verdicts: tuple[VerdictSeen, ...]


def checks_text(issue: dict[str, Any], bot_login: str | None) -> Checks:
    """Checks from an issue's node, its body's and comments' text: checks_facts' reading of the
    issue's facts gives the same (tests/test_s158_triage_checks.py)"""
    comments = issue["comments"]["nodes"]
    return Checks(
        has_check(issue, bot_login),
        tuple(check_seen(comments, bot_login)),
        tuple(verdicts_seen(comments, bot_login)),
    )


def checks_facts(facts: ItemFacts, bot_login: str | None) -> Checks:
    """#2921, S-158-6: Checks from an issue's facts, reading no text"""
    return Checks(
        item_marks.check_of(facts, bot_login),
        tuple(remark_checks(facts.comments, bot_login)),
        tuple(remark_verdicts(facts.comments, bot_login)),
    )


# The states a verdict naming an id the direction no longer lists reads REVISIT over; every
# other stands (S-111-6), as does product intake's own verdict on its proposal
DIRECTION_REVISITED = frozenset({"NEEDS_PR", "UNBLOCKED", "TRIAGED", "POSTPONED"})
INTAKE_VERDICTS = ("opportunity", "plan")


DECLINE_RECHECK = "DECLINE_RECHECK"


def trusted_verdict(comments: list[dict[str, Any]], bot_login: str | None) -> str | None:
    """The newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the --bot-login
    (D-16), its body; None without one"""
    found = triage_comments(comments, bot_login)
    return found[-1][1]["body"] if found else None


def direction_gone(comments: list[dict[str, Any]], bot_login: str | None, direction: DirectionIdReads) -> str | None:
    """Spec 111: why an open issue's newest trusted verdict names an id the direction no longer
    lists, the first goal of its `Serves:` no longer listed or dropped, or the non-goal its
    Won't fix hits no longer listed; None otherwise, and for product intake's own verdict, a
    `plan` or an `opportunity`. The direction is read only when the verdict names an id"""
    body = trusted_verdict(comments, bot_login)
    verdict = None if body is None else verdict_marks.read(body, verdict_marks.REPO)
    if verdict is None or verdict.word in INTAKE_VERDICTS:
        return None
    if verdict.lead:
        for goal in verdict.lead:
            gone = direction.goal_gone(goal.goal)
            if gone is not None:
                return gone
        return None
    hit = verdict.hits
    if hit is not None and direction.non_goal_gone(hit):
        return f"hits {hit}, which the direction no longer lists"
    return None


def direction_revisit(
    issue: dict[str, Any],
    state: tuple[str, str],
    marker: str,
    bot_login: str | None,
    direction: DirectionIdReads | None,
) -> tuple[str, str]:
    """An open issue's state with spec 111's reading of its verdict's ids: REVISIT, noted
    direction_gone's way, over NEEDS_PR, UNBLOCKED, TRIAGED, or POSTPONED; every other state, and
    every state without ``direction``, as given"""
    if direction is None or state[0] not in DIRECTION_REVISITED:
        return state
    gone = direction_gone(issue["comments"]["nodes"], bot_login, direction)
    return state if gone is None else ("REVISIT", gone)


def postponed_rule(
    verdicts: Sequence[VerdictSeen],
    stable: tuple[dt.datetime, str] | None,
    note: str,
    revisits: RevisitReads | None,
) -> tuple[str, str]:
    """postponed_state over the triage comments as VerdictSeen reads them: a verdict marker's
    revisit paths are always readable (spec 160)"""
    recorded = (verdicts[-1].verdict.revisit or None) if verdicts else None
    direction = revisits.direction if revisits is not None else None
    if direction is not None:
        changed = direction_rule(verdicts, direction)
        if changed is not None:
            return "REVISIT", f"direction changed in {changed} after the postpone"
    # Comments come oldest first: a re-decision after the tag clears REVISIT
    when = verdicts[-1].at if verdicts else None
    # None: read without the line; empty: only direction paths, which no tag reads
    paths = None if recorded is None or revisits is None else revisits.tagged(list(recorded))
    if stable is not None and when is not None and when < stable[0] and paths != []:
        said = f"postponed before {stable[1]}"
        if paths is None or revisits is None:  # paths is None whenever revisits is
            return "REVISIT", said
        base = revisits.base(when)
        files = None if base is None else revisits.changed(base, stable[1])
        if files is None:
            return "REVISIT", said
        hit = next((f for f in files if any(glob_match(p, f) for p in paths)), None)
        if hit is not None:
            return "REVISIT", f"{said}; {hit} changed"
    if recorded is not None:
        waits = f"waits on {', '.join(recorded)}"
        return "POSTPONED", f"{waits} {note}" if note else waits
    if when is None:  # #4015: a person's item, which no tag sends back to triage
        return "POSTPONED", f"{POSTPONED_UNTRIAGED} {note}" if note else POSTPONED_UNTRIAGED
    return "POSTPONED", note


def off_milestone(issue: dict[str, Any], repo: tuple[str, str]) -> str | None:
    """The note of OFF_MILESTONE (spec 022): a build issue whose feature issue, its sub-issue
    parent in this repository, is in a milestone the build issue isn't in; None when it is
    in that milestone, the parent has none, or it has no parent here (another repo's
    milestones aren't this one's, and an issue fetched without native fields has none)"""
    parent = issue.get("parent")
    if not parent:
        return None
    if parent["repository"]["nameWithOwner"].lower() != "/".join(repo).lower():
        return None
    goal = (parent.get("milestone") or {}).get("title")
    own = (issue.get("milestone") or {}).get("title")
    if goal is None or own == goal:
        return None
    where = f"milestone {own}" if own is not None else "no milestone"
    return f"parent #{parent['number']} is in milestone {goal}, this is in {where}"


def classify_open(
    issue: dict[str, Any] | None,
    postponed: str,
    states: dict[tuple[str, str, int], str],
    stable: tuple[dt.datetime, str] | None,
    repo: tuple[str, str],
    bot_login: str | None = None,
    closes: dict[tuple[str, str, int], str] | None = None,
    milestone: bool = True,
    roles: Roles | None = None,
    cycle: Cycle | None = None,
    home: str | None = None,
    revisits: RevisitReads | None = None,
    window: str | None = None,
    issues: Container[Ref] = frozenset(),
    project: str | None = None,
    started: Started | None = None,
    holds: list[dict[str, Any]] | None = None,
    held_by: Holds | None = None,
    pulls: Pulls | None = None,
    person: Person | None = None,
    decisions: Decisions | None = None,
    checks_by: Checks | None = None,
    facts: ItemFacts | None = None,
    *,
    now: dt.datetime,
) -> tuple[str, str]:
    """An open issue's state once gated found none; ``issues`` are the holds read as issues,
    the only ones HOLD_UNLINKED names (#1645); ``closes`` says when each closed hold
    closed, which a person's item (labelled human or role:<name>) reads its hand-off against,
    and before which any other issue's newest triage comment takes a hold up (#1493).
    Without ``milestone``, the state OFF_MILESTONE hides (--wip counts one hiding IN_PROGRESS).
    ``roles``, the --role flags (None without them), turns NO_ASSIGNEE into ASSIGN_DUE.
    ``cycle`` is the issue's loop when it is on a cycle (cycles), with the issue on it that
    breaks the loop, if any: it reads CYCLE, or BLOCKED waiting on that issue (spec 041).
    ``home``, the --home, adds the coordinator's note to a BLOCKED one held on an item of the
    home this session can't read (home_hold_note, D-60). ``revisits`` reads a postponed
    issue's ``Revisit on:`` line against the tags' changes (spec 061); without it, such an
    issue reads REVISIT on every stable tag, as one without the line does. ``window``, a build
    issue's hold by its spec's approval at notify (veto_windows, spec 067), reads BLOCKED, its
    note first, whether triaged or not; without it the issue reads as before. A person's item
    whose sub-issue parent closed reads STALE_HANDOFF before any of these (stale_handoff, #1313).
    ``project``, the issue's note in held_projects, reads BLOCKED with it after that (spec 106).
    ``started``, the started project the issue heads or checks (started_projects, #1802): its
    check issue never reads NEW, but BLOCKED until the project's work is done and then by its
    ## Check; its head is never held on its check issue, and reads BLOCKED on it once done.
    ``now``, the time a check-after comment's is read against (spec 133), is the clock's when None.
    ``holds``, a list, makes the read the issue's without its holds (spec 130, S-130-11): a
    standing revert holds nothing and every open blocker or spec pull request reads as cleared
    (closed, or merged), as once it clears, so a feature issue held by its open spec pull request
    reads UNBLOCKED; each is appended to ``holds`` as start_hold gives it (a closed one too), and
    the caller passes no ``window``. ``pulls``, what it reads of the issue's pull requests, is
    pulls_rule's over its facts (#2920); pulls_read's from its text when None. ``held_by``, the
    issue's holds as holds_facts reads its facts (#2921), is read in place of holds_text's
    reading of its text, and ``checks_by``, its ## Check, check markers and triage verdicts as
    checks_facts reads its facts, in place of checks_text's. ``person`` and ``decisions``, a
    person's item and its milestone, and the issue's decisions, are person_facts' and
    decisions_facts' over its facts (#2922); person_text's and decisions_text's from its text
    when None. #2924: with no ``issue``, it reads ``facts`` alone, which then needs every reading
    above (``pulls``, ``held_by``, ``person``, ``decisions``, ``checks_by``): its number,
    labels and newest triage comment's time from the facts, a project's check by
    project_check_rule, and no text"""
    if issue is None:
        if facts is None:
            raise ValueError("classify_open reads an issue's node or its facts")
        if pulls is None or held_by is None or person is None or decisions is None or checks_by is None:
            raise ValueError(f"{facts.ref}: a read of facts alone takes every reading of them")

    def node() -> dict[str, Any]:
        """The issue's node, which a reading not given reads; a read of facts alone has all of them"""
        if issue is None:
            raise ValueError("classify_open read no node")
        return issue

    if pulls is None:
        pulls = pulls_read(node(), repo, bot_login)
    if person is None:
        person = person_text(node(), repo, bot_login)
    if decisions is None:
        decisions = decisions_text(node(), bot_login)
    if person.stale is not None:
        return "STALE_HANDOFF", person.stale
    if project is not None:  # S-106-16: a held project is not split into issues
        return "BLOCKED", project
    number = int(issue["number"]) if issue is not None else facts.number if facts is not None else 0
    if started is not None and number == started.check:
        if issue is None and held_by is not None and facts is not None:
            return project_check_rule(facts, started, states, held_by, bot_login, now)
        if issue is None:
            raise ValueError("a project's check issue reads its node or its facts and holds")
        return project_check(issue, started, states, repo, bot_login, now)
    if started is not None and started.done:  # #1802: the head waits on its check
        return "BLOCKED", started.head_note()
    missed = person.missed if milestone else None
    if missed is not None:
        return "OFF_MILESTONE", missed
    labels = issue_labels(issue) if issue is not None else facts.labels if facts is not None else Labels()
    # A person's item (labelled human or role:<name>): its assignees do it, never an
    # implementer, so no PR state applies, and it counts as triaged from the start (spec 017)
    own_roles = list(person.roles)
    human = bool(own_roles)
    read = checks_by if checks_by is not None else checks_text(node(), bot_login)
    verdicts = read.verdicts
    triage = bool(verdicts)
    # #1766: the postponed label holds the issue only once a trusted triage comment gives its
    # reason (D-16), a person's item from the start; labelled without one, it reads NEW below
    labelled = postponed in labels
    reasoned = labelled and (human or triage)

    def postponing() -> tuple[str, str]:
        """Spec 061: a postponed issue's REVISIT or POSTPONED from its verdicts; a verdict
        marker's revisit paths are always readable (spec 160), so no note quotes a text"""
        return postponed_rule(verdicts, stable, note, revisits)

    # Spec 079: a merged #N whose revert #R the --bot-login reopened the issue over closes it
    # no more while #R stands (open or merged); once #R closed unmerged, #N counts again
    standing = {
        n: (r, states.get((*repo, r), "UNKNOWN"))
        for n, r in pulls.reverts.items()
        if states.get((*repo, r)) != "CLOSED_UNMERGED"
    }
    # #R, titled Revert "<#N's title>", carries any closing keyword #N's title had: it is no
    # work on the issue, open or merged
    undoing = {r for r, _ in standing.values()}
    prs = [p for p in pulls.linked if p[0] not in undoing]
    # Spec 126: a triaged issue's spec PR (`Spec for #N` first) holds it below, and is no work
    # on it even when it also says "Part of #N", so an open one reads BLOCKED, not IN_PROGRESS
    specs = pulls.specs
    spec_held = specs if triage or human else {}
    open_prs = [n for n, s, _ in prs if s == "OPEN" and n not in spec_held]
    merged = [n for n, s, whole in prs if s == "MERGED" and whole and n not in standing]
    note = " ".join(
        f"#{n}:{'reverted' if s == 'MERGED' and n in standing else s.lower()}" + ("" if whole else "(part)")
        for n, s, whole in prs
    )
    people = list(person.people) if human else []
    teams: tuple[str, ...] = ()
    if human and roles is None and not people:
        return "NO_ASSIGNEE", person.unassigned
    if human and roles is not None:
        # Spec 036: its roles' teams are mentioned at the hand-off; with no assignee, its
        # roles' users are assigned, while it is still held, so the step is theirs at once
        users, teams, undefined = resolve_roles(own_roles, roles)
        if users and not people:
            return "ASSIGN_DUE", assign_note(users, own_roles, undefined)
    drafts = pulls.own_drafts if open_prs and not human else {}
    if open_prs and not human and set(open_prs) <= set(drafts):
        # D-67 (#914): only the App's own drafts are open, and no session owns them any more
        shown = " ".join(f"#{n}:draft" + ("(needs-decision)" if drafts[n] else "") for n in sorted(open_prs))
        return ("AGENT_DRAFT_HELD" if any(drafts[n] for n in open_prs) else "AGENT_DRAFT"), shown
    if open_prs and not human:
        return "IN_PROGRESS", note
    pending = [f"revert #{r} of #{n} {s.lower()}" for n, (r, s) in sorted(standing.items()) if s != "MERGED"]
    if holds is not None:  # S-130-11: the read without its holds records each instead
        holds += [start_hold("revert", (*repo, r), s) for _, (r, s) in sorted(standing.items())]
    elif pending and not human:
        # Spec 079: nothing builds the fix again until the revert lands
        return "BLOCKED", " | ".join(pending)
    # The body's dependencies are older than every comment; a comment naming one too is newer.
    # They hold a triaged issue only, as the forge's own relations do (spec 017): an
    # untriaged one with "Depends on #48", a blockedBy issue, or a sub-issue still reads NEW
    held = bool(triage) or human
    seen = held_by if held_by is not None else holds_text(node(), repo, bot_login)
    body = seen.body if held else []
    named = {**dict.fromkeys(body, -1), **seen.named}
    native = seen.native if held else {}
    own_check = fold((*repo, started.check)) if started is not None else None
    if own_check is not None:
        # #1802, #2162: a head is never held on its own check issue, whether linked as a child,
        # named in an `item depends=` pair (`project check` writes both), or in a waits-on pair or reading
        named = {r: i for r, i in named.items() if fold(r) != own_check}
        native = {r: v for r, v in native.items() if fold(r) != own_check}
    # The forge's relations join the text holds as one set: an issue named both ways counts
    # once, under the text's spelling. The note marks one only the forge records (native)
    # and a sub-issue (child), and a parent's starts with how many of its children closed
    texts = {fold(r): r for r in named}
    states = {**states}
    closes = {**(closes or {})}
    marks: dict[Ref, str] = {}
    children: list[str] = []
    for ref, (kind, state, closed) in native.items():
        key = texts.get(fold(ref), ref)
        named.setdefault(key, -1)
        states[key] = state
        if closed is not None:
            closes[key] = closed
        if kind == "child":
            marks[key] = "(child)"
            children.append(state)
        elif fold(ref) not in texts:
            marks[key] = "(native)"
    # Spec 126 (S-126-13): the spec PR's `Spec for #N` line is the spec gate hold's source; a
    # waits-on pair or reading naming the PR spells the same hold
    spec_refs: set[Ref] = set()
    for number, (state, closed) in spec_held.items():
        key = texts.get(fold((*repo, number)), (*repo, number))
        named.setdefault(key, -1)
        states.setdefault(key, state)
        if closed is not None:
            closes.setdefault(key, closed)
        spec_refs.add(key)
    if issue is not None:
        comments = issue["comments"]["nodes"]
        verdict = max((i for i, _ in triage_comments(comments, bot_login)), default=-1)
        verdict_at = timestamp(comments[verdict]["createdAt"]) if verdict >= 0 else None
    else:
        remarks = facts.comments if facts is not None else ()
        verdict = max((i for i, _, _ in triage_remarks(remarks, bot_login)), default=-1)
        verdict_at = remarks[verdict].at if verdict >= 0 else None
    # A refused PR named before the newest triage comment was decided again: it holds nothing.
    # So does a hold that closed before that comment (#1493), save a sub-issue, which always
    # counts, a person's item's, whose hand-off starts at its newest hold's close, and one that
    # comment or a later one names, which put the hold on rather than took it up
    decided = verdict_at if not human else None
    taken = {
        r
        for r, i in named.items()
        if decided is not None
        and i < verdict
        and marks.get(r) != "(child)"
        and states.get(r) in CLOSED_STATES
        and r in closes
        and timestamp(closes[r]) < decided
    }

    def refused_holds(ref: Ref, i: int) -> bool:
        """S-126-14: a refused spec PR holds (SPEC_REFUSED) until a triage comment after its
        close decides again; any other refused PR, or one whose close wasn't read, holds while
        the newest triage comment or a later one names it"""
        if ref in spec_refs and ref in closes and verdict_at is not None:
            return timestamp(closes[ref]) > verdict_at
        return i >= verdict

    waits = sorted(
        r for r, i in named.items() if (states.get(r) != "CLOSED_UNMERGED" or refused_holds(r, i)) and r not in taken
    )
    if holds is not None:
        # S-130-11: an open blocker or spec pull request reads as cleared, closed or merged, so the
        # read is the one once it clears (a feature issue's spec PR merging reads it UNBLOCKED)
        holds += [start_hold("spec" if r in spec_refs else "blocker", r, states.get(r)) for r in waits]
        for r in waits:
            if states.get(r) not in (*CLOSED_STATES, "CLOSED_UNMERGED"):
                states[r] = "MERGED" if r in spec_refs else "CLOSED"
    shown = " ".join(f"{o}/{n}#{k}:{states.get((o, n, k), '?').lower()}{marks.get((o, n, k), '')}" for o, n, k in waits)
    if children:
        ended = sum(1 for s in children if s in ("CLOSED", "NOT_PLANNED"))
        shown = f"children {ended}/{len(children)} closed {shown}"
    checked = read.checked
    # #1671: an issue with a ## Check and no sub-issue reads by it only once its own work merged:
    # a linked PR of its own (a closer or "Part of #N", not reverted). A merged hold is no such
    # PR: a feature issue's spec PR merging starts its split. Held only by closed holds, it is
    # work to build (#1027). Its comments are dated against its closed holds' closes and those
    # PRs' merges. Its spec PR (`Spec for #N` first, #2248) is no such PR either, though it
    # says "Part of #N": until a build merges, it reads by its newest triage verdict
    built = [n for n, s, _ in prs if s == "MERGED" and n not in standing and n not in specs]
    own_work = checked and not human and not children and bool(built)
    own_ends = [
        *(closes[r] for r in waits if r in closes and states.get(r) in CLOSED_STATES),
        *pulls.merge_times(built),
    ]
    told = " ".join(t for t in (shown, note) if t)
    if merged and not human and all(states.get(r) in (*CLOSED_STATES, "CLOSED_UNMERGED") for r in waits):
        # #1492: a merged closer finishes the issue only once no hold is still open; a parent
        # with a ## Check runs it first (spec 042), with a hold open it reads as its holds say
        if children and checked:
            return check_rule(read.seen, [closes[r] for r in waits if r in closes], shown, now)
        if own_work:
            if reasoned:
                return postponing()
            return check_rule(read.seen, own_ends, told, now)
        return "DONE_NOT_CLOSED", note
    # #2100: a goal plan's holds are its items, its sub-issues already: a sentence about an item
    # asks for no link, which would edit the plan's accepted body (spec 028)
    linkable = held and not decisions.plan
    unlinked = unlinked_of(seen.spoken, repo, body, native, states, issues, home) if linkable else []
    unlinked = [r for r in unlinked if fold(r) != own_check]  # #2162: the check asks for no link
    if unlinked:
        # A hold is recorded only as a link (#1645): an agent wrote one as prose, so a session
        # runs `shipmill link` for it. It still holds meanwhile, so nothing starts early
        said = " ".join(f"unlinked {o}/{n}#{k}" for o, n, k in unlinked)
        return "HOLD_UNLINKED", " | ".join([said, shown] if shown else [said])
    if cycle is not None:
        # Nothing on the loop can start, so a session asks which link is wrong; when another
        # item on it already waits on a question or a line fix, that one breaks the loop (spec 041)
        loop, breaker = cycle
        said = f"cycle {' -> '.join(f'{o}/{n}#{k}' for o, n, k in loop)}"
        if breaker is not None:
            said += f" waits on {breaker[0]}/{breaker[1]}#{breaker[2]}"
        return ("CYCLE" if breaker is None else "BLOCKED"), " | ".join([said, shown] if shown else [said])
    if window is not None:
        # Spec 067: no implementer starts while a veto of its spec's approval can still stop it
        return "BLOCKED", " | ".join([window, shown] if shown else [window])
    if waits or "blocked" in labels:
        if any(states.get(r) == "CLOSED_UNMERGED" for r in waits):
            return "SPEC_REFUSED", shown
        still = [r for r in waits if states.get(r) not in CLOSED_STATES]
        if still or not waits:
            coordinator = home_hold_note(still, states, repo, home)
            return "BLOCKED", " | ".join([shown, coordinator]) if coordinator else (shown or LABELLED_BLOCKED)
        if not human and decisions.plan:
            # S-097-5: a plan's work closed is product intake's to close with its outcome, never
            # triage's with the parent's close comment, nor run as a ## Check
            return "TRIAGED", PLAN_WORK_CLOSED
        if not human and children and checked:
            return check_rule(read.seen, [closes[r] for r in waits if r in closes], shown, now)
        if own_work:
            if reasoned:
                return postponing()
            return check_rule(read.seen, own_ends, told, now)
        if not human:
            return "UNBLOCKED", shown
    if reasoned:
        return postponing()
    if human:
        # Every hold has closed: the person's turn starts at the newest close
        ends = [timestamp(closes[r]) for r in waits if r in closes and states.get(r) in CLOSED_STATES]
        since = max(ends, default=None)
        # #1871: its own merged PRs (a closer or "Part of #N", not reverted), each with its merge
        merges = [(n, at) for n in built for at in pulls.merge_times([n])]
        return person_state(person, since, shown, teams, merges)
    # An answer relayed from a session after the label came off, no triage comment after it: it
    # still waits to be taken up, as a reply does while the label is on; one out of the relay
    # grammar is not counted (D-93), and with the label off nobody else asks again (#1302)
    relay = decisions.relay
    if relay is not None and relay[0] > verdict:
        refused = relay[2]
        if refused is not None:
            return "RELAY_REFUSED", RELAY_NOT_COUNTED.format(reason=refused)
        return "DECIDED", f"answered by @{relay[1]}, {RELAYED}"
    if own_work:
        # #1671: nothing holds it and no PR is open, and a "Part of #N" PR merged: its ## Check
        # is due, its comments dated against those merges
        return check_rule(read.seen, own_ends, told, now)
    if labelled:
        # #1766: nobody trusted said why it waits, so a session triages it
        return "NEW", f"{POSTPONED_UNTRIAGED} {note}" if note else POSTPONED_UNTRIAGED
    if not triage and decisions.proposal:
        # Spec 106 (#2047): the maintainer accepts or declines it, triage has nothing to decide;
        # the App's says so, for shipmill queue's read of its opportunity (#2073)
        noted = APP_GOAL_PROPOSAL_NOTE if decisions.app else GOAL_PROPOSAL_NOTE
        return "TRIAGED", f"{noted} {note}" if note else noted
    if not triage and decisions.pool:
        # S-145-16: the record holds proposals the maintainer takes or declines, never work
        return "TRIAGED", f"{POOL_REVIEW_NOTE} {note}" if note else POOL_REVIEW_NOTE
    if not triage:
        return "NEW", note
    if PLAN_LABEL in labels and verdicts[-1].verdict.plan:
        return "TRIAGED", note  # product intake's comment on a goal's plan (S-028-14), never an implement
    if verdicts[-1].verdict.implement:
        return "NEEDS_PR", note
    return "TRIAGED", note


class Comment(NamedTuple):
    """A comment as the decision rules read it: its author's login (a Bot's with "[bot]", as
    --bot-login spells it) and association, its text, which only the marker checks read, the
    reading bound to it (spec 160 section 3, None for none: a person's prose no reading covers
    counts for nothing), when it was posted, and its databaseId, None where the read gave none"""

    login: str
    association: str
    body: str
    read: Marker | None = None
    at: dt.datetime | None = None
    id: int | None = None


def turns(comments: Sequence[Comment], bot_login: str | None) -> list[answers.Turn]:
    """Comments as the one rule for an answer reads them (`answers.Turn`), from their text"""
    return [comment_turn(comment, bot_login) for comment in comments]


def comment_turn(comment: Comment, bot_login: str | None) -> answers.Turn:
    """One comment as `answers.Turn`; its author's trust, which may read a permission, is asked only
    for a question, a withdrawn marker or a reading that answers"""
    who, mark = comment.login, answers.opening(comment.body)
    kind = None if mark is None else mark.kind
    app = bot_login is not None and same_login(who, bot_login)
    if kind in (question_family.QUESTION_KIND, question_family.WITHDRAWN_KIND):
        if not trusted(who, comment.association, bot_login):
            return answers.Turn(who, comment.id)
        if kind == question_family.WITHDRAWN_KIND:
            return answers.Turn(who, comment.id, withdraws=True)
        asks = answers.ask_hashes(comment.body)
        return answers.Turn(who, comment.id, mark, own=app or bot_login is None, app=app, asks=asks)
    if app:
        relay = question_family.of_relay(mark) if mark is not None and kind == question_family.RELAY_KIND else None
        return answers.Turn(who, comment.id, relay=relay)
    says = readings.answers(comment.read) and by_person(who, comment.association, comment.body, bot_login)
    return answers.Turn(who, comment.id, reading=comment.read if says else None)


def question(comments: Sequence[Comment], bot_login: str | None) -> int | None:
    """The index of an item's question, or None (`answers.open_question`); comments are oldest
    first. A marker comment by an outsider never counts, so none can re-park an answered item (#184)"""
    return answers.open_question(turns(comments, bot_login), bot_login)


def live(comments: Sequence[Comment], bot_login: str | None) -> list[Comment]:
    """The comments every reader of an item's open question reads (D-182, `answers.standing`). The
    label's rule (`ops.label_move`) reads them all, so a withdrawn marker still lets the label come off"""
    return [comments[i] for i in answers.standing(turns(comments, bot_login))]


def settled(said: Sequence[answers.Turn], bot_login: str | None, maintainers: answers.Maintainers) -> str | None:
    """S-171-46: who answered an item's open question, a withdrawn one left out, or None while it
    waits, with no question at all too"""
    kept = [said[i] for i in answers.standing(said)]
    asked = answers.open_question(kept, bot_login)
    found = None if asked is None else answers.answer(kept, asked, maintainers)
    return None if found is None else found.who


def waits(said: Sequence[answers.Turn], bot_login: str | None, maintainers: answers.Maintainers) -> bool:
    """Whether a needs-decision item still waits, which the text and the facts readers both ask
    (waits_on_decision, facts_wait): its open question, a withdrawn one left out, is not yet settled
    (`answers.settled`: an earlier repeat's answer counts only at the same head, or where both name
    none, as the merge gate reads it, D-182, #3959), and with no question at all it waits too"""
    kept = [said[i] for i in answers.standing(said)]
    asked = answers.open_question(kept, bot_login)
    return asked is None or not answers.settled(kept, asked, maintainers)


def relay_left(
    said: Sequence[answers.Turn], bot_login: str | None, maintainers: answers.Maintainers
) -> tuple[int, str, str | None] | None:
    """`answers.left_relay` for an item whose needs-decision label is off, its place among ``said``"""
    kept = answers.standing(said)
    still = [said[i] for i in kept]
    asked = answers.open_question(still, bot_login)
    found = None if asked is None else answers.left_relay(still, asked, maintainers)
    return None if found is None else (kept[found[0]], found[1], found[2])


def comment_relay(
    said: Sequence[answers.Turn], comments: int, bot_login: str | None, maintainers: answers.Maintainers
) -> tuple[int, str, str | None] | None:
    """relay_left over an item's turns, its body's question among them (item_turns, text_turns), the
    relay's place among its ``comments`` comments: a relay is a comment, never the body (#3612)"""
    found = relay_left(said, bot_login, maintainers)
    return None if found is None else (found[0] - (len(said) - comments), found[1], found[2])


def by_person(author: str, association: str, body: str, bot_login: str | None) -> bool:
    """Whether a comment can be a person's decision (D-62): by an OWNER, MEMBER, or
    COLLABORATOR other than the --bot-login, with a readable author (a deleted account's
    counts as an agent's) and no agent marker"""
    if same_login(author, GHOST) or (bot_login is not None and same_login(author, bot_login)):
        return False
    return not by_agent(body) and authors.trusted(association, author)


def may_veto(comment: Comment, bot_login: str | None) -> bool:
    """Whether a comment can be a person's veto: by_person, and where the --bot-login names the App
    one that quotes an agent's line too, since a text the App didn't write is its author's (S-160-6,
    S-171-47) and a missed veto is the worse mistake"""
    body = "" if authors.app_of(bot_login) is not None else comment.body
    return by_person(comment.login, comment.association, body, bot_login)


def goal_plan(issue: dict[str, Any], bot_login: str | None) -> bool:
    """S-097-5: whether the issue is a goal's plan (spec 028): labelled goal-plan, and its
    newest triage comment by a trusted author (D-16) is product intake's plan verdict, its
    verdict marker's word plan (spec 160). An outsider's triage comment neither makes a plan nor
    takes one away"""
    if PLAN_LABEL not in issue_labels(issue):
        return False
    body = trusted_verdict(issue["comments"]["nodes"], bot_login)
    verdict = None if body is None else verdict_marks.read(body, verdict_marks.REPO)
    return verdict is not None and verdict.plan


def goal_proposal(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Spec 106 (#2047): whether the issue is a proposed goal waiting on the maintainer:
    labelled goal-proposal and opened by an OWNER, MEMBER, or COLLABORATOR or the --bot-login
    (D-16). An outsider's issue with the label is any issue to triage"""
    if GOAL_PROPOSAL_LABEL not in issue_labels(issue):
        return False
    return trusted(login(issue.get("author")), str(issue.get("authorAssociation") or "NONE"), bot_login)


def pool_record(issue: dict[str, Any], bot_login: str | None) -> bool:
    """S-145-16: whether the issue is the pool review's record: labelled shipmill-pool-review and
    opened by the --bot-login or an OWNER, MEMBER, or COLLABORATOR (D-16). An outsider's issue
    with the label is any issue to triage"""
    if POOL_REVIEW_LABEL not in issue_labels(issue):
        return False
    return trusted(login(issue.get("author")), str(issue.get("authorAssociation") or "NONE"), bot_login)


def apps(issue: dict[str, Any], bot_login: str | None) -> bool:
    """#2073: whether the --bot-login opened the issue, the App's, as intake_state.py reads its
    goal proposal (S-106-24); without --bot-login no issue is"""
    return bot_login is not None and same_login(login(issue.get("author")), bot_login)


def vetoes(comment: Comment, bot_login: str | None) -> bool:
    """A veto (spec 030): a comment by an OWNER, MEMBER, or COLLABORATOR other than the
    --bot-login whose reading records `veto=yes` (spec 160 section 3); an outsider's never
    counts (D-16), nor does a deleted account's or, where no App is set, one carrying the agent
    marker (spec 050, may_veto), or a typed "veto" no reading covers"""
    return may_veto(comment, bot_login) and readings.says(comment.read, "veto")


def relayed_veto(comment: Comment, bot_login: str | None, maintainers: answers.Maintainers) -> str | None:
    """D-103 (#1482): the maintainer a relayed veto names, or None. A relayed veto is a comment by
    the --bot-login that opens with a relay marker (spec 160 section 2) whose by= is a login in
    maintainers (lowercased), with veto=yes and no refused=; a relay refused, naming anyone else,
    or without --bot-login is none"""
    if bot_login is None or not same_login(comment.login, bot_login):
        return None
    relay = question_family.relay(comment.body, question_family.REPO)
    if relay is None or relay.refused is not None or not relay.veto:
        return None
    named = relay.by
    # asked last: pr_gate.py's maintainers may read a permission from GitHub (spec 055)
    return named if maintainers is not None and named.lower() in maintainers else None


def maintainers_of(roles: Roles | None) -> frozenset[str]:
    """The maintainer's users the --role flags give, lowercased, as relayed_veto reads them; none
    without the flags, so no relay is a veto then"""
    return frozenset() if roles is None else frozenset(u.lower() for u in roles[MAINTAINER][0])


def vetoed(comments: Sequence[Comment], bot_login: str | None, maintainers: answers.Maintainers) -> str | None:
    """Who vetoed a decided item and is still unanswered, or None; comments are oldest first, as
    unhandled_veto reads them. A relayed veto's is the
    maintainer it names, not the bot (D-103)"""
    veto = unhandled_veto(comments, bot_login, maintainers)
    if veto is None:
        return None
    return relayed_veto(comments[veto], bot_login, maintainers) or comments[veto].login


def vetoes_or_relays(comment: Comment, bot_login: str | None, maintainers: answers.Maintainers) -> bool:
    """A veto (vetoes) or a maintainer's relayed veto (relayed_veto, D-103)"""
    return vetoes(comment, bot_login) or relayed_veto(comment, bot_login, maintainers) is not None


def unhandled_veto(comments: Sequence[Comment], bot_login: str | None, maintainers: answers.Maintainers) -> int | None:
    """The index of the newest veto of a decided item still unanswered, or None; comments are
    oldest first. A veto counts after the first decided marker
    (its first line, by the --bot-login or an OWNER, MEMBER, or COLLABORATOR, as D-29's markers),
    until a newer veto-handled marker by such an author answers it; a relay of a maintainer's veto
    counts as theirs (relayed_veto, D-103). pr_gate.py reads it too (#1309)"""
    marks = (i for i, c in enumerate(comments) if is_decided(c.body) and trusted(c.login, c.association, bot_login))
    decided = next(marks, None)
    if decided is None:
        return None
    veto, handled = None, -1
    for i in range(decided + 1, len(comments)):
        comment = comments[i]
        handles = thread_marks.opens(comment.body, thread_marks.VETO_HANDLED)
        if handles and trusted(comment.login, comment.association, bot_login):
            handled = i
        elif vetoes_or_relays(comments[i], bot_login, maintainers):
            veto = i
    if veto is None or handled > veto:
        return None
    return veto


def comment_tuples(issue: Mapping[str, Any], bot_login: str | None) -> list[Comment]:
    """An issue's comments as the decision rules read them, each with the reading bound to it
    from the item's readings comment (readings.node_each, D-16's trust for the --bot-login);
    a comment read without its databaseId has none"""
    nodes = issue["comments"]["nodes"]
    read = readings.node_each(nodes, item_marks.HOME, bot_login)
    return [
        Comment(
            login(c.get("author")),
            str(c.get("authorAssociation") or "NONE"),
            c["body"],
            reading,
            timestamp(str(c["createdAt"])).astimezone(UTC) if c.get("createdAt") else None,
            item_text.comment_id(c),
        )
        for c, reading in zip(nodes, read, strict=True)
    ]


def unread_after_decided(issue: Mapping[str, Any], bot_login: str | None) -> str | None:
    """unread_decided over an issue's or pull request's node, each comment owed a reading as
    readings.node_unread reads it. One read without its databaseId can bind no reading, so a
    person's (may_veto) is owed one"""
    comments = comment_tuples(issue, bot_login)
    owing = readings.node_unread(issue["comments"]["nodes"], item_marks.HOME, bot_login)
    return unread_owed(comments, owing, bot_login)


def unread_owed(comments: Sequence[Comment], owing: Sequence[bool | None], bot_login: str | None) -> str | None:
    """unread_decided over an item's comments and whether each is owed a reading
    (readings.node_unread, by its place): one read without its databaseId (None) can bind no
    reading, so a person's (may_veto) is owed one (#3430: the typed half of unread_after_decided)"""
    return unread_decided(
        comments,
        bot_login,
        [may_veto(c, bot_login) if owed is None else owed for c, owed in zip(comments, owing, strict=True)],
    )


def reading_owed(comment: Comment, bot_login: str | None) -> bool:
    """readings.unread_each over one comment as the decision rules read it: whether it is owed a
    reading none binds (S-160-11, D-16's owed rule: a trusted person's, never an outsider's or
    shipmill's own)"""
    if comment.read is not None:
        return False
    who = Author(comment.login, Association(comment.association), comment.login.endswith("[bot]"))
    # the comment alone, whatever its id and time: its reading, had one bound, is comment.read
    text = readings.Text(CommentRef(1), who, comment.at or dt.datetime.min.replace(tzinfo=UTC), None, comment.body)
    owed = readings.unread_each([text], item_marks.HOME, authors.app_of(bot_login), readings.person_of(bot_login))
    return owed[0] is True


def unread_decided(comments: Sequence[Comment], bot_login: str | None, owing: Sequence[bool]) -> str | None:
    """Spec 160 section 1: the author of the newest comment after a decided item's first decided
    marker, and after its newest trusted veto-handled marker, that is owed a reading none binds
    (owing, one for each comment), or None. Such a comment may be a veto that no session has read yet, so a
    merged or closed item, which no UNREAD reads, holds on it: it fails closed"""
    marks = (i for i, c in enumerate(comments) if is_decided(c.body) and trusted(c.login, c.association, bot_login))
    decided = next(marks, None)
    if decided is None:
        return None
    who = None
    for comment, owed in zip(comments[decided + 1 :], owing[decided + 1 :], strict=True):
        if thread_marks.opens(comment.body, thread_marks.VETO_HANDLED) and trusted(
            comment.login, comment.association, bot_login
        ):
            who = None
        elif owed:
            who = comment.login
    return who


def unread_reply(comments: Sequence[Comment], bot_login: str | None) -> bool:
    """answer_unread over a pull request's comments (S-160-13, S-160-21, #3384): whether a comment
    after its question is owed a reading none binds, so it may be the answer and a session reads
    it before the maintainer is waited on"""
    comments = live(comments, bot_login)  # D-182: a withdrawn question is no question
    asked = question(comments, bot_login)
    return asked is not None and any(reading_owed(c, bot_login) for c in comments[asked + 1 :])


def assignees(issue: dict[str, Any]) -> list[str]:
    """The logins a person's item is assigned to"""
    return [str(n["login"]) for n in issue["assignees"]["nodes"]]


def facts_holds(facts: ItemFacts, bot_login: str | None) -> dict[int, tuple[ItemRef, ...]]:
    """item_holds over an issue's facts: the items each comment holds the item on, by its index
    (command_marks.remark_holds), the item itself none"""
    found = command_marks.remark_holds(facts.comments, bot_login)
    kept = {i: tuple(r for r in refs if r != facts.ref) for i, refs in found.items()}
    return {i: refs for i, refs in kept.items() if refs}


def recorded_facts(facts: ItemFacts, bot_login: str | None) -> list[ItemRef]:
    """What records an issue's wait beyond its relations, for HOLD_UNLINKED (S-041-23): all it
    depends on (depends_facts), since a waits-on comment is itself the record"""
    return depends_facts(facts, bot_login)


def done_report(
    comment: dict[str, Any], people: Sequence[str], bot_login: str | None, read: Marker | None
) -> str | None:
    """Who reported the step done in a comment, None for no done report: its author, when its reading,
    ``read``, records `done=yes` (spec 017, spec 160 section 3) and it is one of the item's assignees or
    a trusted author, the person saying their part is finished; or the person a relayed `done` pair
    names (#3876), when `item_text.relays_done` counts its author, the App alone (D-62). A typed "done"
    no reading covers reports nothing"""
    relayed = thread_marks.done_by(comment["body"])
    if relayed is not None:
        return relayed if relays_done(author_of(comment), bot_login) else None
    author = login(comment.get("author"))
    if not readings.says(read, "done"):
        return None
    return author if any(same_login(author, p) for p in people) or by_trusted(comment, bot_login) else None


def no_assignee_note(issue: dict[str, Any]) -> str:
    """NO_ASSIGNEE's note: the label that makes it a person's item"""
    return labels_assignee_note(issue_labels(issue))


def assign_note(users: tuple[str, ...], roles: list[str], undefined: list[str]) -> str:
    """ASSIGN_DUE's note (spec 036): whom to assign, for which roles, and each role no
    --role flag gives, which fell back to the maintainer"""
    note = " ".join(f"@{u}" for u in users) + " (" + " ".join(f"{ROLE_PREFIX}{r}" for r in roles) + ")"
    return "; ".join([f"assign {note}", *(f"{ROLE_PREFIX}{r} undefined" for r in undefined)])


def person_state(
    person: Person,
    since: dt.datetime | None,
    shown: str,
    teams: tuple[str, ...] = (),
    merges: Sequence[tuple[int, str]] = (),
) -> tuple[str, str]:
    """A person's item with nothing holding it: HANDOFF_DUE until a trusted hand-off comes
    after its newest hold closed (``since``, None when it never had one), then WITH_PERSON
    until a done report follows the newest such hand-off, then VERIFY_DUE. ``teams``, its
    roles' teams (spec 036), are named with its assignees. ``merges``, each merged pull
    request linking it (not reverted) with its mergedAt: one merged after the newest hand-off
    reads STALE_HANDOFF where it would read WITH_PERSON (#1871), until a still-waits comment
    after the newest such merge. ``person`` holds the comments' hand-offs, done reports and
    still-waits comments, as person_text or person_facts read them (#2922)"""
    who = " ".join([*(f"@{p}" for p in person.people), *teams])
    handoffs = [(i, at) for i, at in person.handoffs if since is None or at > since]
    if not handoffs:
        return "HANDOFF_DUE", " ".join(part for part in (f"for {who}", shown) if part)
    newest, handed = handoffs[-1]
    for i, author in reversed(person.done):
        if i > newest:
            return "VERIFY_DUE", f"done reported by @{author}"
    after = {n: timestamp(at) for n, at in merges if timestamp(at) > handed}
    if after and not person.waits_after(max(after.values())):
        # #1871: the handed work may be done on main: a session reads those PRs against its steps
        return "STALE_HANDOFF", " ".join(f"#{n}" for n in sorted(after)) + " merged after the hand-off"
    return "WITH_PERSON", f"with {who} since {handed.strftime(GITHUB_TIME)}"


GITHUB_TIME = "%Y-%m-%dT%H:%M:%SZ"  # a comment's createdAt, as GitHub gives it


def parent_read(issue: Mapping[str, Any]) -> Parent | None:
    """#2922: an issue's parent as the read gave it; None without one"""
    parent = issue.get("parent")
    if not parent:
        return None
    return Parent(parent.get("state"), parent.get("closedAt"), (parent.get("milestone") or {}).get("title"))


def person_text(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Person:
    """Person from an issue's node, its labels', assignees' and comments' text"""
    comments = issue["comments"]["nodes"]
    read = readings.node_each(comments, "/".join(repo), bot_login)
    roles = item_roles(issue)
    people = assignees(issue) if roles else []  # a person's item's alone, as classify_open reads them
    stale = stale_handoff(issue, bot_login)
    return Person(
        tuple(roles),
        tuple(people),
        no_assignee_note(issue) if roles else "",
        off_milestone(issue, repo),
        None if stale is None else stale[1],
        tuple(
            (i, timestamp(c["createdAt"]).astimezone(UTC))
            for i, c in enumerate(comments)
            if thread_marks.opens(c["body"], thread_marks.HANDOFF) and by_trusted(c, bot_login)
        ),
        tuple(
            (i, by)
            for i, (c, r) in enumerate(zip(comments, read, strict=True))
            if (by := done_report(c, people, bot_login, r)) is not None
        ),
        tuple(
            timestamp(c["createdAt"]).astimezone(UTC)
            for c in comments
            if still_waits([c], bot_login, dt.datetime.min.replace(tzinfo=UTC))
        ),
    )


@dataclass(frozen=True)
class Decisions:
    """#2922: what classify_open reads of an issue's decisions: whether it is a goal's plan
    (goal_plan), a proposed goal (goal_proposal), the pool review's record (pool_record), opened
    by the App (apps), and the relay after its question with who answered and why it is not
    counted, or None when it is (relay_left). decisions_text reads them from an issue's text,
    decisions_facts from its facts"""

    plan: bool
    proposal: bool
    pool: bool
    app: bool
    relay: tuple[int, str, str | None] | None


def decisions_text(issue: dict[str, Any], bot_login: str | None, maintainers: answers.Maintainers = None) -> Decisions:
    """Decisions from an issue's node, its comments' text"""
    return Decisions(
        goal_plan(issue, bot_login),
        goal_proposal(issue, bot_login),
        pool_record(issue, bot_login),
        apps(issue, bot_login),
        comment_relay(
            text_turns(
                node_body_turn(
                    issue.get("body"),
                    login(issue.get("author")),
                    str(issue.get("authorAssociation") or "NONE"),
                    readings.own_body(issue, bot_login),
                    bot_login,
                ),
                comment_tuples(issue, bot_login),
                bot_login,
            ),
            len(issue["comments"]["nodes"]),
            bot_login,
            maintainers,
        ),
    )


def decisions_facts(facts: ItemFacts, bot_login: str | None, maintainers: answers.Maintainers = None) -> Decisions:
    """#2922, S-158-6: Decisions from an issue's facts, reading no text"""
    author = facts.author or Author(GHOST, Association.NONE)
    opened_by = trusted(author.login, author.association.value, bot_login)
    verdicts = [verdict for _, _, verdict in triage_remarks(facts.comments, bot_login)]
    return Decisions(
        PLAN_LABEL in facts.labels and bool(verdicts) and verdicts[-1].plan,
        GOAL_PROPOSAL_LABEL in facts.labels and opened_by,
        POOL_REVIEW_LABEL in facts.labels and opened_by,
        bot_login is not None and same_login(author.login, bot_login),
        comment_relay(item_turns(facts, bot_login), len(facts.comments), bot_login, maintainers),
    )


PROJECT_LABEL = label_registry.PROJECT
PROJECT_HELD_LABEL = label_registry.HELD
CHECK_TITLE = "Check: "


def is_check(node: dict[str, Any]) -> bool:
    """spec 042's check issue, as intake_state.py reads a project's: a title starting `Check: `
    and the `item check=yes` pair that opens shipmill's body (spec 160); its `## Check` section
    is for people"""
    if not str(node.get("title") or "").startswith(CHECK_TITLE):
        return False
    found = item_marks.read(node.get("body") or "", item_marks.HOME)
    return found is not None and found.check


class Started:
    """#1802: a started project, its head open, not held, with an open check issue of this
    repo among its sub-issues. ``done`` once its work is: every part closed (the head's other
    sub-issues and the check issue's), no pull request linked to the head open, and, with no
    part filed, one of them merged (the head built like any issue, its PRs saying
    `Part of #<head>`). ``ends`` are the parts' closes and those PRs' merges"""

    def __init__(self, head: int, check: int, done: bool, ends: list[str], progress: str) -> None:
        self.head, self.check, self.done, self.ends, self.progress = head, check, done, ends, progress

    def head_note(self) -> str:
        return f"project #{self.head}: check #{self.check} due {self.progress}"

    def waits_note(self) -> str:
        return f"project #{self.head}: check waits on its work {self.progress}"


class Work:
    """#1802: a started project's work as project_work reads it: whether it is done, the head's
    merged pull requests that count, whether one linked to it is open, and the note on its progress"""

    def __init__(self, done: bool, merged: list[int], opened: bool, progress: str) -> None:
        self.done, self.merged, self.opened, self.progress = done, merged, opened, progress


def work_rule(
    linked: Sequence[tuple[int, str, bool]],
    standing: Mapping[int, int],
    opens: Sequence[bool],
    unmerged: Callable[[int], bool],
) -> Work:
    """project_work over the head's linked pull requests (linked_prs), the reverts recorded on
    it (reverts) and whether each part is open"""
    standing = {n: r for n, r in standing.items() if not unmerged(r)}
    prs = [p for p in linked if p[0] not in standing.values()]
    merged = [n for n, s, _ in prs if s == "MERGED" and n not in standing]
    open_parts = sum(1 for o in opens if o)
    parts = opens
    opened = any(s == "OPEN" for _, s, _ in prs)
    done = open_parts == 0 and not opened and bool(parts or merged)
    progress = f"{open_parts} of {len(parts)} parts open"
    if not parts:
        progress = "no part filed, a PR open" if opened else f"no part filed, {len(merged)} PR merged"
    return Work(done, merged, opened, progress)


CONTEXT_AGE = HOLD_AGE  # #2923: how old an item's facts may be when the triage read reads its context


@dataclass(frozen=True)
class Part:
    """#2923: a project's sub-issue as held_projects and started_projects read it: its number,
    whether it is of the repo and open, whether it is spec 042's check issue (titled `Check: `
    with a ## Check section), and when it closed"""

    number: int
    own: bool
    open: bool
    check: bool
    closed_at: str | None


@dataclass(frozen=True)
class Project:
    """#2923: an open issue as a project's head or check issue reads: its number, labels, its
    sub-issues (None when read without them: a forge that refused them) and its pull requests
    (Pulls). project_text reads it from an issue's text, project_facts from its facts and its
    sub-issues' own facts; held_rule and started_rule read it"""

    number: int
    labels: Labels
    parts: tuple[Part, ...] | None
    pulls: Pulls


def part_text(node: Mapping[str, Any], repo: tuple[str, str]) -> Part:
    """A sub-issue node as held_projects and started_projects read it"""
    here = "/".join(repo).lower()
    where = str((node.get("repository") or {}).get("nameWithOwner") or here).lower()
    closed = node.get("closedAt")
    return Part(int(node["number"]), where == here, node.get("state") == "OPEN", is_check(dict(node)), closed or None)


def project_facts(facts: ItemFacts, issue: Mapping[str, Any], bot_login: str | None, source: ItemSource) -> Project:
    """#2923, S-158-6: Project from an issue's facts, each sub-issue's from its own facts read
    through the source; a sub-issue the source couldn't read (an open one whose facts are
    refused) reads by the node the issue's read gave of it, and one with no node either is open
    (#3387), as a parent's unread child is, so it never drops out nor reads as done. Its
    sub-issues are None when the read gave none (child_count None: a forge that refused them)"""
    repo = tuple(facts.ref.repo.split("/"))
    here = facts.ref.repo.lower()
    parts: tuple[Part, ...] | None = None
    if facts.child_count is not None:
        found = source.read(list(facts.children), max_age=CONTEXT_AGE)
        nodes = {
            ItemRef(n["repository"]["nameWithOwner"], int(n["number"])): n
            for n in (issue.get("subIssues") or {}).get("nodes") or []
        }
        read: list[Part] = []
        for ref in facts.children:
            answer = found.get(ref)
            if answer is None:
                raise ShipmillError(f"{facts.ref}: the item source answered nothing for its sub-issue {ref}")
            if isinstance(answer, Known):
                sub = answer.facts
                check = (sub.title or "").startswith(CHECK_TITLE) and item_marks.check_of(sub, bot_login)
                read.append(Part(ref.number, ref.repo.lower() == here, sub.open, check, sub.closed_at))
            elif ref in nodes:
                read.append(part_text(nodes[ref], (repo[0], repo[1])))
            else:
                read.append(Part(ref.number, ref.repo.lower() == here, True, False, None))
        parts = tuple(read)
    return Project(facts.number, facts.labels, parts, pulls_rule(facts, bot_login))


def held_project(project: Project) -> bool:
    """held_head over a Project"""
    if PROJECT_LABEL not in project.labels:
        return False
    if PROJECT_HELD_LABEL in project.labels:
        return True
    return project.parts is not None and not any(p.check for p in project.parts)


def held_rule(projects: Mapping[int, Project]) -> dict[int, str]:
    """held_projects over each open issue's Project (S-106-16)"""
    found: dict[int, str] = {}
    for head in projects.values():
        if not held_project(head):
            continue
        note = f"project #{head.number} held"
        found[head.number] = note
        labelled = PROJECT_HELD_LABEL in head.labels
        for part in head.parts or ():
            if not (part.own and part.open):
                continue
            found.setdefault(part.number, note)
            check = projects.get(part.number)
            if labelled and check is not None and part.check:
                for inner in check.parts or ():
                    if inner.own and inner.open:
                        found.setdefault(inner.number, note)
    return found


def started_rule(
    projects: Mapping[int, Project], repo: tuple[str, str], states: Mapping[Ref, str] | None = None
) -> dict[int, Started]:
    """started_projects over each open issue's Project (#1802)"""
    found: dict[int, Started] = {}
    for head in projects.values():
        if PROJECT_LABEL not in head.labels or held_project(head) or head.parts is None:
            continue
        check = next((p for p in head.parts if p.check and p.open and p.own), None)
        if check is None:
            continue
        inner = projects[check.number].parts or () if check.number in projects else ()
        parts = [p for p in head.parts if not p.check] + list(inner)
        unmerged = lambda r: (states or {}).get((*repo, r)) == "CLOSED_UNMERGED"  # noqa: E731
        work = work_rule(head.pulls.linked, head.pulls.reverts, [p.open for p in parts], unmerged)
        ends = [p.closed_at for p in parts if p.closed_at] + head.pulls.merge_times(work.merged)
        started = Started(head.number, check.number, work.done, ends, f"({work.progress})")
        found[started.head] = started
        found.setdefault(check.number, started)
    return found


def parent_facts(facts: ItemFacts, source: ItemSource, issue: Mapping[str, Any]) -> Parent | None:
    """#2923, S-158-6: an issue's parent from the parent's own facts read through the source (its
    state, close time and milestone), not beside the issue's facts; None without one. A parent
    the source couldn't read (an open issue whose facts are refused) reads as the issue's read
    gave it (parent_read)"""
    if facts.parent is None:
        return None
    answer = source.read([facts.parent], max_age=CONTEXT_AGE).get(facts.parent)
    if answer is None:
        raise ShipmillError(f"{facts.ref}: the item source answered nothing for its parent {facts.parent}")
    if isinstance(answer, Unread):
        read = parent_read(issue)
        if read is None:  # #3062: no node gives it either, so say why rather than a disagreement
            raise ShipmillError(f"{facts.ref}: its parent {facts.parent} can't be read: {answer.why}")
        return read
    parent = answer.facts
    return Parent("OPEN" if parent.open else "CLOSED", parent.closed_at, parent.milestone)


def stale_handoff(issue: dict[str, Any], bot_login: str | None) -> tuple[str, str] | None:
    """STALE_HANDOFF (#1313): an open person's item (labelled human or role:<name>) whose
    sub-issue parent, in any repo, is closed, its note "parent owner/repo#N closed": the work
    it was handed for is done or dropped, so a session closes it or says why it still waits.
    None when it has no parent (or the forge reads none), the parent is open, or a still-waits
    comment (still_waits) came after the parent's close; with no close time, no comment can be
    dated after it"""
    parent = issue.get("parent")
    if not parent or parent.get("state") != "CLOSED" or not person_item(issue_labels(issue)):
        return None
    closed = parent.get("closedAt")
    if closed and still_waits(issue["comments"]["nodes"], bot_login, timestamp(closed)):
        return None
    return "STALE_HANDOFF", f"parent {parent['repository']['nameWithOwner']}#{parent['number']} closed"


def still_waits(comments: list[dict[str, Any]], bot_login: str | None, since: dt.datetime) -> bool:
    """Whether a comment created after ``since`` opens with the still-waits pair, by the
    --bot-login or an OWNER, MEMBER, or COLLABORATOR, carrying the agent marker (D-16, D-62; a
    person's hand-typed line counts for nothing, D18): it ends STALE_HANDOFF (#1313, #1871)"""
    return any(
        timestamp(c["createdAt"]) > since
        and thread_marks.opens(c["body"], thread_marks.STILL_WAITS)
        and by_trusted(c, bot_login)
        for c in comments
    )


def parent_check(
    comments: list[dict[str, Any]],
    bot_login: str | None,
    ends: list[str],
    shown: str,
    now: dt.datetime | None = None,
) -> tuple[str, str]:
    """A parent with a ## Check whose holds all closed (spec 042), or an issue with one and no
    sub-issue whose own work merged (#1671): WITH_PERSON while a check waits on a person
    (check_waiting, #740), else BLOCKED `check waits until <time>` while a counting
    check-after comment's time is later than ``now`` (check_after, spec 133), else
    CHECK_FAILED when a trusted check-failed comment came after the newest close among its
    holds or merge among those PRs (``ends``), else VERIFY_DUE. A check pair whose time doesn't
    parse, or state=after with none, is no check and MARKER_MALFORMED (spec 160, D7).
    ``shown`` is its holds' note, starting with the children's progress, or its PRs'.
    Without ``now`` no check-after comment is read: upstream_state.py's report reads its
    check as before (spec 133, Out of scope)"""
    return check_rule(check_seen(comments, bot_login), ends, shown, now)


@dataclass(frozen=True)
class CheckSeen:
    """#2921: one comment as the ## Check rules read it, from its text (check_seen) or its remark
    (remark_checks) alike: its time, that time as a note shows it, whether its author is
    trusted (D-16), its check marker, whether it is a verified one, and its author's login"""

    at: dt.datetime
    stamp: str
    trusted: bool
    check: thread_marks.CheckMark | None
    verified: bool
    author: str


def check_seen(comments: list[dict[str, Any]], bot_login: str | None) -> list[CheckSeen]:
    """The ## Check rules' reading of comments by their text, oldest first"""
    return [
        CheckSeen(
            timestamp(c["createdAt"]),
            str(c["createdAt"]),
            by_trusted(c, bot_login),
            thread_marks.check(c["body"]),
            thread_marks.opens(c["body"], thread_marks.VERIFIED),
            login(c.get("author")),
        )
        for c in comments
    ]


def remark_checks(remarks: Sequence[Remark], bot_login: str | None) -> list[CheckSeen]:
    """check_seen over remarks, reading no text"""
    return [
        CheckSeen(
            r.at,
            r.at.strftime(CHECK_AFTER_FORMAT),
            trusted(r.author.login, r.author.association.value, bot_login),
            thread_marks.check_of(r.opening),
            opens_as(r, thread_marks.VERIFIED),
            r.author.login,
        )
        for r in remarks
    ]


def check_is(seen: CheckSeen, kind: thread_marks.CheckKind) -> bool:
    return seen.check is not None and seen.check.kind is kind


CHECK_WAITS = "check waiting on @"  # how WITH_PERSON's note starts on a waiting check (check_rule)


def check_rule(seen: Sequence[CheckSeen], ends: list[str], shown: str, now: dt.datetime | None) -> tuple[str, str]:
    """parent_check over the comments as CheckSeen reads them"""
    newest = max((timestamp(e) for e in ends), default=None)
    waits = waiting_rule(seen, newest)
    if waits is not None:
        return "WITH_PERSON", f"{CHECK_WAITS}{waits[0]} since {waits[1]} {shown}"
    after = None if now is None else after_rule(seen, newest)
    due = f"{shown}: run its ## Check"
    if now is not None and after is not None:
        # S-133-2: a trusted check-failed comment after it would have ended it, so once its time
        # passed the check is due again whatever failed before it
        if after > now:
            return "BLOCKED", f"check waits until {after.strftime(CHECK_AFTER_FORMAT)} {shown}"
        return "VERIFY_DUE", due
    failed = [
        c
        for c in seen
        if check_is(c, thread_marks.CheckKind.FAILED) and c.trusted and (newest is None or c.at > newest)
    ]
    if failed:
        return "CHECK_FAILED", f"check failed {failed[-1].stamp} {shown}"
    return "VERIFY_DUE", due


def after_rule(seen: Sequence[CheckSeen], newest: dt.datetime | None) -> dt.datetime | None:
    """check_after over the comments as CheckSeen reads them"""
    at: dt.datetime | None = None
    for c in seen:  # oldest first
        if not c.trusted or (newest is not None and c.at <= newest):
            continue
        if c.check is not None and c.check.kind is thread_marks.CheckKind.AFTER:
            at = c.check.after
        elif c.check is not None or c.verified:
            at = None
    return at


def project_check(
    issue: dict[str, Any],
    started: Started,
    states: dict[Ref, str],
    repo: tuple[str, str],
    bot_login: str | None,
    now: dt.datetime,
) -> tuple[str, str]:
    """#1802: a started project's check issue is no work to triage. BLOCKED `project #<head>:
    check waits on its work` until the project's work is done (Started), then BLOCKED on any
    of its own holds still open (its `item depends=` pair and the issues it is blocked by; its
    sub-issues are the project's parts), else by its ## Check as a parent's (parent_check)"""
    if not started.done:
        return "BLOCKED", started.waits_note()
    native = {r: s for r, (kind, s, _) in native_holds(issue).items() if kind == "native"}
    named = {fold(r) for r in item_depends(issue, repo, bot_login)} | {fold(r) for r in native}
    read = {**{fold(r): s for r, s in states.items()}, **{fold(r): s for r, s in native.items()}}
    still = sorted(r for r in named if read.get(r) not in CLOSED_STATES)
    if still:
        shown = " ".join(f"{r[0]}/{r[1]}#{r[2]}:{read.get(r, '?').lower()}" for r in still)
        return "BLOCKED", f"{shown} project #{started.head}"
    return parent_check(issue["comments"]["nodes"], bot_login, started.ends, f"project #{started.head}", now)


def waiting_rule(seen: Sequence[CheckSeen], newest: dt.datetime | None) -> tuple[str, str] | None:
    """check_waiting over the comments as CheckSeen reads them"""
    at = waiting_at(seen, newest)
    if at is None:
        return None
    check = seen[at].check
    return (check.who if check is not None and check.who else seen[at].author), seen[at].stamp


def waiting_at(seen: Sequence[CheckSeen], newest: dt.datetime | None) -> int | None:
    """The index of the check-waiting comment that counts, or None"""
    found: int | None = None
    for i, c in enumerate(seen):  # oldest first
        if not c.trusted or (newest is not None and c.at <= newest):
            continue
        if check_is(c, thread_marks.CheckKind.WAITING):
            found = i
        elif check_is(c, thread_marks.CheckKind.FAILED) or c.verified:
            found = None
    return found


def upstream_note(home: str | None, asks: bool) -> str:
    """UPSTREAM's note (spec 038): who routes the report, and whether its question to the
    maintainer still waits for a reply"""
    note = f"routed by {home}" if home is not None else "no coordinator: waits for the maintainer"
    return f"{note}, asks the maintainer" if asks else note


UNOWNED_NOTE = "no coordinator: waits for the maintainer to report it where it belongs"


def home_hold_note(still: list[Ref], states: dict[Ref, str], repo: tuple[str, str], home: str | None) -> str | None:
    """BLOCKED's added note in a component (D-60, #773): a hold still open on an item of the
    product's home that this session can't read (no state came back, even through the read
    token, spec 065) is the coordinator's, so the session asks nobody about it and leaves the
    item. None without --home, in the home repo itself, or when every such hold was read"""
    if home is None or home.lower() == "/".join(repo).lower():
        return None
    owner, _, name = home.lower().partition("/")
    unread = [r for r in still if fold(r)[:2] == (owner, name) and states.get(r, "UNKNOWN") == "UNKNOWN"]
    return f"the coordinator's hold on the home {home}: waits for the coordinator, ask nobody" if unread else None


def home_repo(text: str) -> bool:
    """Whether text is owner/name, each side of letters, digits, '.', '-', or '_' and neither
    "." nor "..", as shipmill reads a repo (app.repo_name and its cache segment rule)"""
    parts = text.split("/")
    return len(parts) == 2 and all(p not in {".", ".."} and SEGMENT.fullmatch(p) for p in parts)


def gate_rule(
    facts: ItemFacts,
    bot_login: str | None,
    trusted_only: bool,
    home: str | None = None,
    maintainers: answers.Maintainers = None,
    incident: str = labels_of.INCIDENT,
    app_unread: bool = False,
) -> tuple[str, str] | None:
    """#2915, S-158-6: the triage read's gate over an issue's facts, reading no GitHub and no
    text. UNTRUSTED (with trusted_only) or the state of a kind shipmill opened (#4027,
    issue_origin.KINDS), save that an open question on it is the maintainer's
    first, which the needs-decision label alone is not; then UPSTREAM, then NEEDS_DECISION or DECIDED, then
    VETOED, each read before any other state; None when none holds, and the issue reads as
    classify_open says. DECIDED comes first so the reply is acted on, whatever its text links
    (#309). An upstream report waits outside whatever its labels and holds (spec 038); ``home``
    words its note. VETOED is an item labelled decided with an unanswered veto (spec 030), a
    relayed one naming one of ``maintainers`` too (D-103), which with None, no roles given, is nobody's"""
    author = facts.author if facts.author is not None else Author(GHOST, Association.NONE)
    wrote = issue_origin.Wrote(author.login, author.association.value, author.bot)
    opened = written_rule(facts, bot_login, incident, app_unread).verdict(wrote, trusted_only)
    labels = facts.labels
    if opened is not None:
        if opened[0] not in issue_origin.STATES or DECISION_LABEL not in labels:
            return opened
        asked = facts_decision(facts, bot_login, maintainers)
        return asked if question_open(asked, app_unread) else opened
    if UPSTREAM_LABEL in labels or DECISION_LABEL in labels or DECIDED_LABEL in labels:
        remarks = facts.comments
        if UPSTREAM_LABEL in labels:
            asks = DECISION_LABEL in labels and facts_wait(facts, bot_login, maintainers)
            return "UPSTREAM", upstream_note(home, asks)
        if DECISION_LABEL in labels:
            return facts_decision(facts, bot_login, maintainers)
        who = remarks_vetoed(remarks, bot_login, maintainers)
        if who is not None:
            return "VETOED", f"vetoed by @{who}"
    return None


QUESTION_WAITS = ("NEEDS_DECISION", "waits on a reply")
"""The reading of an item with an open question; one only labelled needs-decision has another note"""


def question_open(asked: tuple[str, str], app_unread: bool) -> bool:
    """Whether an item labelled needs-decision, read as asked, has an open question: one of the App's reads as none
    where its login isn't known, so there the label stands for it (#311)"""
    return asked == QUESTION_WAITS or (app_unread and asked[0] == QUESTION_WAITS[0])


def facts_decision(facts: ItemFacts, bot_login: str | None, maintainers: answers.Maintainers) -> tuple[str, str]:
    """triage_text.decision over an item's facts: DECIDED by who answered its question, else NEEDS_DECISION"""
    answered = facts_answered(facts, bot_login, maintainers)
    if answered is not None:
        return "DECIDED", f"answered by @{answered}"
    asked = facts_asked_at(facts, bot_login)
    return QUESTION_WAITS if asked is not None else ("NEEDS_DECISION", "labelled, no question")


def written_rule(
    facts: ItemFacts, bot_login: str | None, incident: str = labels_of.INCIDENT, app_unread: bool = False
) -> issue_origin.Written:
    """issue_origin.origin over an issue's facts: who wrote it, and its kind's row where shipmill did"""
    author = facts.author if facts.author is not None else Author(GHOST, Association.NONE)
    wrote = issue_origin.Wrote(author.login, author.association.value, author.bot)
    marks = () if facts.body is None else facts.body.marks
    opened = issue_origin.Opened(facts.labels, issue_origin.fact_pairs(marks))
    return issue_origin.origin(wrote, lambda: opened, bot_login, incident, app_unread)


def kind_state(facts: ItemFacts, setup: Setup) -> tuple[str, str] | None:
    """The state and step the row of an issue's kind gives it, None where its row gives none"""
    author = facts.author if facts.author is not None else Author(GHOST, Association.NONE)
    wrote = issue_origin.Wrote(author.login, author.association.value, author.bot)
    written = written_rule(facts, setup.bot_login, setup.incident, setup.app_unread)
    found = written.verdict(wrote, setup.trusted_only)
    return found if found is not None and found[0] in issue_origin.STATES else None


def remark_person(remark: Remark, bot_login: str | None) -> bool:
    """by_person over a remark (D-62): an OWNER, MEMBER, or COLLABORATOR other than the
    --bot-login, with a readable author and no agent marker"""
    who = remark.author.login
    if same_login(who, GHOST) or (bot_login is not None and same_login(who, bot_login)):
        return False
    return not remark.agent and authors.trusted(remark.author.association, who, remark.author.bot)


def remark_reading(remark: Remark, read: Mapping[int, Marker]) -> Marker | None:
    """The reading bound to a remark among an item's (readings.remark_readings), None for none"""
    return None if remark.id is None else read.get(remark.id)


def remark_turns(remarks: Sequence[Remark], bot_login: str | None) -> list[answers.Turn]:
    """Remarks as the one rule for an answer reads them (`answers.Turn`), as `turns` reads a text"""
    read = readings.remark_readings(remarks, bot_login)
    return [remark_turn(remark, bot_login, read) for remark in remarks]


def remark_turn(remark: Remark, bot_login: str | None, read: Mapping[int, Marker]) -> answers.Turn:
    """comment_turn over a remark"""
    who, mark = remark.author.login, remark.opening
    kind = None if mark is None else mark.kind
    app = bot_login is not None and same_login(who, bot_login)
    if kind in (question_family.QUESTION_KIND, question_family.WITHDRAWN_KIND):
        if not trusted(who, remark.author.association.value, bot_login):
            return answers.Turn(who, remark.id)
        if kind == question_family.WITHDRAWN_KIND:
            return answers.Turn(who, remark.id, withdraws=True)
        return answers.Turn(who, remark.id, mark, own=app or bot_login is None, app=app, asks=remark.asks)
    if app:
        relay = question_family.of_relay(mark) if mark is not None and kind == question_family.RELAY_KIND else None
        return answers.Turn(who, remark.id, relay=relay)
    reading = remark_reading(remark, read)
    says = readings.answers(reading) and remark_person(remark, bot_login)
    return answers.Turn(who, remark.id, reading=reading if says else None)


def body_turn(facts: ItemFacts, bot_login: str | None) -> answers.Turn | None:
    """S-150-4 (#3612): an issue's body as its first question turn, where `decision ask --new` put
    the question: the needs-decision pair opens a body that is shipmill's own, D-62's App check
    applied as the readings read the body (`readings.checked`), by a trusted author, as remark_turn
    reads a question comment. Its id is None, as a reading of a reply to it names it
    (`question=body`). None for a pull request, a body the read didn't give, and any other body"""
    if facts.kind is not Kind.ISSUE or facts.body is None:
        return None
    body = readings.checked(facts.body, authors.app_of(bot_login), readings.person_of(bot_login))
    return body_question(body.author.login, body.author.association.value, opening(body.marks), bot_login)


def node_body_turn(
    body: str | None, who: str, association: str, own: bool, bot_login: str | None
) -> answers.Turn | None:
    """body_turn over an issue's text, for the readers that hold no facts: its ``body``, its
    author's login and association, and whether the body is shipmill's own (``own``,
    `readings.own_body`, D-62's App check applied), each read by the caller that holds the node
    (#3430). The body goes to the codec alone (question_family.question, S-160-21)"""
    if body is None or not own:
        return None
    return body_question(who, association, question_family.question(body), bot_login)


def body_question(who: str, association: str, mark: Marker | None, bot_login: str | None) -> answers.Turn | None:
    """The one rule of body_turn and node_body_turn over a body that is shipmill's own, its author
    and its opening pair: a question turn when the needs-decision pair opens it and a trusted author
    wrote it, as remark_turn and comment_turn read a question comment; None otherwise"""
    if mark is None or mark.kind != question_family.QUESTION_KIND:
        return None
    if not trusted(who, association, bot_login):
        return None
    app = bot_login is not None and same_login(who, bot_login)
    return answers.Turn(who, None, mark, own=app or bot_login is None, app=app, asks=None)


def text_turns(asked: answers.Turn | None, comments: Sequence[Comment], bot_login: str | None) -> list[answers.Turn]:
    """item_turns over an issue's text: its body's question first (``asked``, node_body_turn), then
    its comments' (turns over comment_tuples)"""
    return [*(() if asked is None else (asked,)), *turns(comments, bot_login)]


def item_turns(facts: ItemFacts, bot_login: str | None) -> list[answers.Turn]:
    """An item's turns as the one rule for an answer reads them: its body's question first
    (body_turn), where it opens with one, then its comments' (remark_turns), oldest first. Every
    reader of an item's open question takes its turns from here, so they agree"""
    asked = body_turn(facts, bot_login)
    return [*(() if asked is None else (asked,)), *remark_turns(facts.comments, bot_login)]


BODY_AT = -1  # facts_asked_at's place of a question the item's body asks, before its first comment


def facts_asked_at(facts: ItemFacts, bot_login: str | None) -> int | None:
    """The index among the item's comments of its open question, a withdrawn one left out, or None;
    BODY_AT where its body asks it (body_turn), so the comments after it are `comments[at + 1 :]`"""
    said = item_turns(facts, bot_login)
    shift = len(said) - len(facts.comments)
    kept = answers.standing(said)
    asked = answers.open_question([said[i] for i in kept], bot_login)
    return None if asked is None else kept[asked] - shift


def facts_answered(facts: ItemFacts, bot_login: str | None, maintainers: answers.Maintainers = None) -> str | None:
    """settled over an item's turns (item_turns): who answered its open question, or None while it waits"""
    return settled(item_turns(facts, bot_login), bot_login, maintainers)


def answer_unread(found: tuple[str, str], facts: ItemFacts, bot_login: str | None) -> bool:
    """S-160-21: whether an item waiting on a person has a trusted person's comment that no
    reading covers yet where it may end the wait, so the comment is read before the item waits on
    anyone (spec 160 section 3's Unread): after the question of one waiting on a reply
    (NEEDS_DECISION), after the newest trusted hand-off of a person's item (WITH_PERSON), where
    it may be the done report (spec 017), or after the check-waiting comment a check waits on a
    person by (WITH_PERSON too, spec 042), where it may be the check's result (#3812). Owed as
    readings.unread_after reads it: a trusted person's text, one carrying a pasted agent
    line too (D-62), and an issue's assignee's after its newest hand-off, trusted or not (spec
    160 section 1), never another outsider's"""
    remarks = facts.comments
    if found[0] == "NEEDS_DECISION":
        at = facts_asked_at(facts, bot_login)
    elif found[0] == "WITH_PERSON" and found[1].startswith(CHECK_WAITS):
        at = waiting_at(remark_checks(remarks, bot_login), None)
    elif found[0] == "WITH_PERSON":
        handoffs = [
            i
            for i, r in enumerate(remarks)
            if opens_as(r, thread_marks.HANDOFF) and trusted(r.author.login, r.author.association.value, bot_login)
        ]
        at = handoffs[-1] if handoffs else None
    else:
        return False
    return at is not None and readings.unread_after(facts, at, bot_login)


def facts_wait(facts: ItemFacts, bot_login: str | None, maintainers: answers.Maintainers = None) -> bool:
    """waits_on_decision over an item's facts (waits): it waits until its open question is settled,
    and with no question at all"""
    return waits(item_turns(facts, bot_login), bot_login, maintainers)


def remark_relayed_veto(remark: Remark, bot_login: str | None, maintainers: answers.Maintainers) -> str | None:
    """relayed_veto over a remark (D-103): the maintainer a counted relayed veto by the
    --bot-login names, or None"""
    found = remark.opening
    relay = question_family.of_relay(found) if found is not None and found.kind == question_family.RELAY_KIND else None
    # a counted relay's veto (D-103): one its refused= takes out of the count vetoes nothing
    if bot_login is None or not same_login(remark.author.login, bot_login) or relay is None:
        return None
    if not relay.veto or relay.refused is not None:
        return None
    # asked last: pr_gate.py's maintainers may read a permission from GitHub (spec 055)
    return relay.by if maintainers is not None and relay.by.lower() in maintainers else None


def remarks_vetoed(remarks: Sequence[Remark], bot_login: str | None, maintainers: answers.Maintainers) -> str | None:
    """vetoed over remarks: who vetoed a decided item and is still unanswered, or None. A veto
    counts after the first trusted decided marker until a newer trusted veto-handled marker"""
    decided = next(
        (
            i
            for i, r in enumerate(remarks)
            if opens_as(r, question_family.DECIDED_KIND)
            and trusted(r.author.login, r.author.association.value, bot_login)
        ),
        None,
    )
    if decided is None:
        return None
    veto, handled = None, -1
    read = readings.remark_readings(remarks, bot_login)
    for i in range(decided + 1, len(remarks)):
        remark = remarks[i]
        if opens_as(remark, thread_marks.VETO_HANDLED) and trusted(
            remark.author.login, remark.author.association.value, bot_login
        ):
            handled = i
        elif (
            readings.says(remark_reading(remark, read), "veto") and remark_person(remark, bot_login)
        ) or remark_relayed_veto(remark, bot_login, maintainers) is not None:
            veto = i
    if veto is None or handled > veto:
        return None
    return remark_relayed_veto(remarks[veto], bot_login, maintainers) or remarks[veto].author.login


# Spec 070: an accepted opportunity (D-10) has a class of service, a label a person adds to it
OPPORTUNITY_LABEL = label_registry.OPPORTUNITY
PLANNED_LABEL = label_registry.PLANNED


# #1643: product intake's opportunity issue, a goal's plan issue, a proposed goal (spec 106,
# #2047), and the pool review's record (spec 145), which the maintainer accepts or declines
PROPOSAL_LABELS = frozenset({OPPORTUNITY_LABEL, PLAN_LABEL, GOAL_PROPOSAL_LABEL, POOL_REVIEW_LABEL})


def proposal(issue: dict[str, Any]) -> bool:
    """#1643: whether the issue is itself one the maintainer accepts or declines: labelled
    opportunity, goal-plan, goal-proposal, or shipmill-pool-review (spec 145)"""
    labels = issue_labels(issue)
    return any(name in labels for name in PROPOSAL_LABELS)


# Spec 092: a TRIAGED issue with nothing new on it for --parked-days goes back to triage
PARKED_DUE = "PARKED_DUE"
PARKED_FIX = "plan, postpone, or close"
MAX_PARKED_DAYS = 90  # shipmill's [agents] parked_days ceiling


def handed_to_intake(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Spec 092 (S-092-12): whether the issue is a request triage handed to product intake: the
    verdict of its newest triage comment by a trusted author (D-16), its verdict marker's word,
    is opportunity. An outsider's triage comment neither hands a request over nor takes it back"""
    body = trusted_verdict(issue["comments"]["nodes"], bot_login)
    return body is not None and verdict_marks.word(body) == "opportunity"


def parked_due(
    issue: dict[str, Any],
    found: tuple[str, str],
    marker: str,
    days: int,
    now: dt.datetime,
    bot_login: str | None = None,
) -> tuple[str, str]:
    """Spec 092 (S-092-11, S-092-12): the issue's state ``found`` as PARKED_DUE when it reads
    TRIAGED, ``days`` is not 0, and its updatedAt is ``days`` days or more before ``now``, its
    note naming the date of its newest triage comment and how long nothing happened on it;
    any other reading as it is. A goal's plan, an opportunity, and a proposed goal (labelled
    goal-plan, opportunity, or goal-proposal), and a request handed to product intake (its
    newest trusted triage verdict opportunity), wait on the maintainer's answer and keep
    reading TRIAGED"""
    returns = parked_returns(issue, found, days, bot_login)
    if returns is None or now < returns:
        return found
    span = now - timestamp(issue["updatedAt"])
    triaged = triage_comments(issue["comments"]["nodes"], bot_login)
    on = timestamp(triaged[-1][1]["createdAt"]).astimezone(UTC).date().isoformat()
    return PARKED_DUE, f"triaged {on}, nothing since ({span.days} d): {PARKED_FIX}"


def parked_returns(
    issue: dict[str, Any],
    found: tuple[str, str],
    days: int,
    bot_login: str | None = None,
) -> dt.datetime | None:
    """Spec 092 (S-092-15): when an issue that reads ``found`` goes back to triage as
    PARKED_DUE, ``days`` after its updatedAt, should nothing happen on it: None unless it
    reads TRIAGED with a triage comment, ``days`` is not 0, and it is no proposal or request
    handed to product intake, which parked_due keeps TRIAGED"""
    if found[0] != "TRIAGED" or days == 0 or proposal(issue) or handed_to_intake(issue, bot_login):
        return None
    if not triage_comments(issue["comments"]["nodes"], bot_login):
        return None
    return timestamp(issue["updatedAt"]) + dt.timedelta(days=days)


OPPORTUNITY_CLOSED = "OPPORTUNITY_CLOSED"


# what a request whose opportunity closed would read otherwise: TRIAGED, or UNBLOCKED by a hold on it
CLOSABLE = ("TRIAGED", "UNBLOCKED")


def opportunity_closed(
    found: tuple[str, str], opportunity: Ref | None, states: Mapping[Ref, str], planned: Container[Ref]
) -> tuple[str, str]:
    """#2054: the issue's state ``found`` as OPPORTUNITY_CLOSED when it reads TRIAGED or
    UNBLOCKED and the opportunity it was grouped into (grouped_opportunity) closed, its note
    "opportunity #N closed planned" when the opportunity closed as completed carrying the
    planned label, "closed declined" otherwise (one closed as not planned shipped nothing, its
    label left on or not); any other reading (POSTPONED, a question, a pull request in flight,
    a hold still open), an open opportunity, or one whose state wasn't read, as it is"""
    state = states.get(opportunity) if opportunity is not None else None
    if found[0] not in CLOSABLE or opportunity is None or state not in ("CLOSED", "NOT_PLANNED"):
        return found
    outcome = "planned" if state == "CLOSED" and opportunity in planned else "declined"
    return OPPORTUNITY_CLOSED, f"opportunity #{opportunity[2]} closed {outcome}"


@dataclass(frozen=True)
class StateRow:
    """Spec 127: one state this script reads, open or closed, and what reads from it. tier is
    the walk tier that hands it and place its place among that tier's triage states, the hand
    order (None for a state the gate never hands); row the watch row that hands it; holder a
    Holder value of shipmill's domain/gate/item_status.py, who takes its next step when nothing else holds
    the item, and step a Step value, the kind of that step; refined whether its note or verdict
    may change the holder; fact the fact on GitHub that produces it and writer who writes that
    fact (session, person, event, or clock). A state is read from facts, never stored and moved:
    fact and writer are its transitions"""

    name: str
    tier: int | None
    place: int | None
    row: str | None
    holder: str
    step: str | None
    refined: bool
    fact: str
    writer: str


ISSUES_ROW = "ISSUES"  # watch_state.py's row of the issue states it hands


def _row(
    name: str,
    tier: int | None,
    place: int | None,
    row: str | None,
    holder: str,
    step: str | None,
    fact: str,
    writer: str,
    refined: bool = False,
) -> StateRow:
    return StateRow(name, tier, place, row, holder, step, refined, fact, writer)


# Spec 127: every state, in the order its lines print (ORDER reads it from here)
STATES = (
    _row(
        "MARKER_MALFORMED",
        6,
        1,
        ISSUES_ROW,
        "agent",
        "triage",
        "a marker line of shipmill's own that breaks the grammar",
        "session",
    ),
    _row(
        "UNREAD",
        6,
        2,
        ISSUES_ROW,
        "agent",
        "triage",
        "a trusted person's text with no reading bound to it",
        "person",
    ),
    _row(
        "LEGACY",
        6,
        3,
        ISSUES_ROW,
        "agent",
        "triage",
        "a text of shipmill's own written before spec 160's markers (D-199), no verdict after it",
        "session",
    ),
    _row(
        "SUSPECT_CLOSE",
        6,
        7,
        ISSUES_ROW,
        "agent",
        "triage",
        "closed as completed with no merged closer, or a closer naming it only mid-line",
        "person",
    ),
    _row(
        "VERIFY_CLOSED", 6, 8, ISSUES_ROW, "agent", "triage", "a person's item closed, its `## Check` not run", "person"
    ),
    _row(
        "DONE_NOT_CLOSED",
        6,
        10,
        ISSUES_ROW,
        "agent",
        "triage",
        "a merged pull request that fixes it, the issue still open",
        "event",
    ),
    _row(
        "DECIDED",
        4,
        1,
        ISSUES_ROW,
        "agent",
        "triage",
        "a trusted answer, or a relay, to its needs-decision question",
        "person",
    ),
    _row(
        "RELAY_REFUSED",
        6,
        24,
        ISSUES_ROW,
        "agent",
        "triage",
        "a relay out of its grammar with the label off",
        "session",
    ),
    _row("VETOED", 4, None, "VETOED", "agent", "triage", "a trusted veto of a decision taken at notify", "person"),
    _row(
        "OFF_MILESTONE", 6, 12, ISSUES_ROW, "agent", "triage", "a build issue outside its feature's milestone", "person"
    ),
    _row(
        "VERIFY_DUE",
        6,
        13,
        ISSUES_ROW,
        "agent",
        "triage",
        "done reported on a person's item, or a parent with a `## Check` whose children closed",
        "person",
    ),
    _row("CHECK_FAILED", 6, 14, ISSUES_ROW, "agent", "triage", "a failed `## Check` on a parent", "person"),
    _row(
        "ASSIGN_DUE", 6, 16, ISSUES_ROW, "agent", "triage", "a `role:` item not assigned to its role's users", "session"
    ),
    _row(
        "HANDOFF_DUE",
        6,
        17,
        ISSUES_ROW,
        "agent",
        "triage",
        "a person's item whose waits closed, with no hand-off yet",
        "event",
    ),
    _row(
        "STALE_HANDOFF",
        6,
        15,
        ISSUES_ROW,
        "agent",
        "triage",
        "a person's item whose parent closed or whose pull requests merged after the hand-off",
        "event",
    ),
    _row("NO_ASSIGNEE", 6, 18, ISSUES_ROW, "agent", "triage", "a person's item with no assignee and no role", "person"),
    _row("UNBLOCKED", 6, 5, ISSUES_ROW, "agent", "build", "an implement verdict whose every wait closed", "event"),
    _row(
        "HOLD_UNLINKED", 6, 21, ISSUES_ROW, "agent", "triage", "an agent's hold comment that no link records", "session"
    ),
    _row("CYCLE", 6, 22, ISSUES_ROW, "agent", "triage", "a cycle of the repo's open waits with no breaker", "person"),
    _row(
        "SPEC_REFUSED",
        6,
        23,
        ISSUES_ROW,
        "agent",
        "triage",
        "a feature verdict whose spec pull request closed unmerged",
        "person",
    ),
    _row(
        "REVISIT",
        6,
        25,
        ISSUES_ROW,
        "agent",
        "triage",
        "a postponed issue whose revisit paths, direction or release changed",
        "event",
    ),
    _row(
        PARKED_DUE, 6, 26, ISSUES_ROW, "agent", "triage", "triaged with nothing new for `[agents] parked_days`", "clock"
    ),
    _row(
        DECLINE_RECHECK,
        6,
        9,
        ISSUES_ROW,
        "agent",
        "triage",
        "a closed won't fix whose non-goal the direction no longer lists",
        "person",
    ),
    _row(
        OPPORTUNITY_CLOSED,
        6,
        11,
        ISSUES_ROW,
        "agent",
        "triage",
        "a request grouped into an opportunity that closed",
        "person",
    ),
    _row("NEW", 6, 4, ISSUES_ROW, "agent", "triage", "an open issue with no triage verdict", "person"),
    _row("NEEDS_PR", 6, 6, ISSUES_ROW, "agent", "build", "an implement verdict with no linked pull request", "session"),
    _row(
        "AGENT_DRAFT",
        3,
        None,
        "AGENT_DRAFT",
        "agent",
        "land",
        "the App's own draft that closes it, nothing it waits on open",
        "session",
    ),
    _row("IN_PROGRESS", None, None, None, "nobody", "build", "an open pull request that closes it", "session"),
    _row(
        "AGENT_DRAFT_HELD",
        None,
        None,
        None,
        "nobody",
        "build",
        "the App's own draft that closes it, with a wait still open",
        "session",
    ),
    _row(
        "WITH_PERSON",
        None,
        None,
        None,
        "people",
        "person",
        "a person's item handed off, or its check waiting on a person",
        "session",
        refined=True,
    ),
    _row(
        "BLOCKED",
        None,
        None,
        None,
        "nobody",
        None,
        "an open wait: a `Depends on`, a hold, sub-issues, a veto window, a held project",
        "session",
        refined=True,
    ),
    _row("TRIAGED", None, None, None, "nobody", None, "a triage verdict with nothing pending", "session", refined=True),
    _row("POSTPONED", None, None, None, "postponed", None, "a postponed verdict or label", "session"),
    _row(
        "UPSTREAM_UNOWNED",
        None,
        None,
        None,
        "maintainer",
        "decide",
        "an upstream report nobody linked or took",
        "person",
    ),
    _row("UPSTREAM", None, None, None, "elsewhere", None, "an upstream report linked to the owning repo", "session"),
    _row("NEEDS_DECISION", None, None, None, "maintainer", "decide", "the needs-decision label", "session"),
    _row(
        issue_origin.PROPOSED,
        None,
        None,
        None,
        "maintainer",
        "decide",
        "a release or a deploy shipmill proposes, by its author, label and opening pair",
        "event",
    ),
    _row(
        issue_origin.INCIDENT,
        None,
        None,
        None,
        "agent",
        "triage",
        "with --trusted-only, an incident shipmill opened, by its author, label and opening pair",
        "event",
    ),
    _row(
        issue_origin.AUTHOR_UNKNOWN,
        None,
        None,
        None,
        "nobody",
        None,
        "a Bot's issue read where the App's login isn't known, whose reading turns on who wrote it",
        "session",
    ),
    _row(
        "UNTRUSTED",
        None,
        None,
        None,
        "maintainer",
        "triage",
        "an issue opened by an author D-16 doesn't trust",
        "person",
    ),
)
STATE_ROWS = {r.name: r for r in STATES}
NO_LINKS = issue_origin.STATES | {issue_origin.AUTHOR_UNKNOWN, "UNTRUSTED"}
"""The states of an issue no session acts on by its text, so no loop is read from its links"""


def held_by(row: Mapping[str, Any], roles: Roles | None) -> str:
    """#2485, S-094-4, computed here alone: an issue line's holder is its state's, save a line
    held by people (WITH_PERSON) whose assignees or teams include one of the --role maintainer=
    fillers, a login or a team compared case-blind, which is held by the maintainer. Without
    --role flags no maintainer is resolved, so it stays people. S-173-32: a self-found issue that
    nothing else blocks is held by the maintainer, whose acceptance it waits for"""
    if row["state"] == "BLOCKED" and row.get("note") == SELF_FOUND_NOTE:
        return MAINTAINER
    found = str(STATE_ROWS[row["state"]].holder)
    if found != "people" or roles is None:
        return found
    users, teams = roles[MAINTAINER]
    mine = {name.lower() for name in (*users, *teams)}
    waits = [*row.get("assignees", []), *row.get("teams", [])]
    return MAINTAINER if any(str(name).lower() in mine for name in waits) else found


def project_check_rule(
    facts: ItemFacts,
    started: Started,
    states: Mapping[Ref, str],
    seen: Holds,
    bot_login: str | None,
    now: dt.datetime,
) -> tuple[str, str]:
    """project_check over a check issue's facts and its holds as holds_facts reads them: its
    `item depends=` pair, its waits-on comments (depends_facts) and the issues it is blocked by
    (not its sub-issues, the project's parts)"""
    if not started.done:
        return "BLOCKED", started.waits_note()
    native = {r: s for r, (kind, s, _) in seen.native.items() if kind == "native"}
    named = {fold(ref_of(r)) for r in depends_facts(facts, bot_login)} | {fold(r) for r in native}
    read = {**{fold(r): s for r, s in states.items()}, **{fold(r): s for r, s in native.items()}}
    still = sorted(r for r in named if read.get(r) not in CLOSED_STATES)
    if still:
        shown = " ".join(f"{r[0]}/{r[1]}#{r[2]}:{read.get(r, '?').lower()}" for r in still)
        return "BLOCKED", f"{shown} project #{started.head}"
    return check_rule(remark_checks(facts.comments, bot_login), started.ends, f"project #{started.head}", now)


def unowned_facts(facts: ItemFacts, home: str | None, bot_login: str | None) -> bool:
    """unowned over an issue's facts: no --home, no assignee, and no `item depends=` pair, waits-on
    comment (depends_facts), blocked-by relation or sub-issue naming an item of another repo"""
    if home is not None or facts.assignees:
        return False
    here = facts.ref.repo.casefold()
    depends = depends_facts(facts, bot_login)
    return all(r.repo.casefold() == here for r in (*depends, *facts.blocked_by, *facts.children))


def owned_rule(
    verdict: tuple[str, str] | None, facts: ItemFacts, home: str | None, bot_login: str | None
) -> tuple[str, str] | None:
    """owned_upstream over an issue's facts"""
    if verdict is None or verdict[0] != "UPSTREAM" or not unowned_facts(facts, home, bot_login):
        return verdict
    asks = verdict[1].endswith(", asks the maintainer")
    return "UPSTREAM_UNOWNED", f"{UNOWNED_NOTE}, asks the maintainer" if asks else UNOWNED_NOTE


def newest_trusted(facts: ItemFacts, bot_login: str | None) -> verdict_marks.Verdict | None:
    """The verdict of an issue's newest triage comment by a trusted author (D-16); None without one"""
    found = triage_remarks(facts.comments, bot_login)
    return found[-1][2] if found else None


def opportunity_rule(facts: ItemFacts, bot_login: str | None) -> Ref | None:
    """grouped_opportunity over an issue's facts: the item of its repo its newest trusted verdict,
    an opportunity, says it was grouped into (a verdict holds nothing, S-160-23)"""
    if any(name in facts.labels for name in PROPOSAL_LABELS):
        return None
    verdict = newest_trusted(facts, bot_login)
    if verdict is None or verdict.word != "opportunity":
        return None
    own = next((g for g in verdict.grouped if g.repo.lower() == facts.ref.repo.lower()), None)
    return None if own is None or own.number == facts.number else ref_of(own)


def direction_rule_facts(
    facts: ItemFacts, state: tuple[str, str], bot_login: str | None, direction: DirectionIdReads | None
) -> tuple[str, str]:
    """direction_revisit over an issue's facts: its newest trusted verdict's first line's goals,
    or the non-goal its Won't fix hits"""
    if direction is None or state[0] not in DIRECTION_REVISITED:
        return state
    verdict = newest_trusted(facts, bot_login)
    if verdict is None or verdict.word in INTAKE_VERDICTS:
        return state
    for goal in verdict.lead:
        gone = direction.goal_gone(goal.goal)
        if gone is not None:
            return "REVISIT", gone
    if verdict.lead:
        return state
    if verdict.hits is not None and direction.non_goal_gone(verdict.hits):
        return "REVISIT", f"hits {verdict.hits}, which the direction no longer lists"
    return state


def parked_back(facts: ItemFacts, found: tuple[str, str], days: int, bot_login: str | None) -> dt.datetime | None:
    """parked_returns over an issue's facts"""
    if found[0] != "TRIAGED" or days == 0 or any(name in facts.labels for name in PROPOSAL_LABELS):
        return None
    verdict = newest_trusted(facts, bot_login)
    if verdict is not None and verdict.word == "opportunity":
        return None
    if not triage_remarks(facts.comments, bot_login):
        return None
    if facts.updated_at is None:
        raise ShipmillError(f"{facts.ref}: its facts carry no updatedAt to park it by")
    return timestamp(facts.updated_at) + dt.timedelta(days=days)


def parked_rule(
    facts: ItemFacts, found: tuple[str, str], days: int, now: dt.datetime, bot_login: str | None
) -> tuple[str, str]:
    """parked_due over an issue's facts"""
    returns = parked_back(facts, found, days, bot_login)
    if returns is None or now < returns or facts.updated_at is None:
        return found
    span = now - timestamp(facts.updated_at)
    triaged = triage_remarks(facts.comments, bot_login)
    on = triaged[-1][1].at.astimezone(UTC).date().isoformat()
    return PARKED_DUE, f"triaged {on}, nothing since ({span.days} d): {PARKED_FIX}"


@dataclass(frozen=True)
class Setup:
    """#2924: the triage read's flags its state rule reads: --marker, --postponed-label,
    --bot-login, --trusted-only, --home, the --role flags and --parked-days. #3114: built from
    typed values (the triage read's parsed argv, or a caller's policy), it refuses an empty bot
    login, a home that isn't owner/name, and parked days outside 0..MAX_PARKED_DAYS, as the flags
    were refused; roles come from parse_roles or roles_table, which check them"""

    marker: str = "Triage:"
    postponed: str = "postponed"
    bot_login: str | None = None
    trusted_only: bool = False
    home: str | None = None
    roles: Roles | None = None
    parked_days: int = 0
    # Spec 165: --self-found-since, the config's [agents] self_found_held_since; None, no hold
    self_found_since: dt.date | None = None
    incident: str = labels_of.INCIDENT  # --incident-label, the config's [operate] incident_label
    app_unread: bool = False  # the config names an App, and bot_login is None for want of its login

    def __post_init__(self) -> None:
        if self.bot_login is not None and not self.bot_login.strip():
            raise ShipmillError("the triage rules' bot login must not be empty")
        if self.self_found_since is not None and (
            not isinstance(self.self_found_since, dt.date) or isinstance(self.self_found_since, dt.datetime)
        ):
            raise ShipmillError(f"the triage rules' self-found date is a date, got {self.self_found_since!r}")
        if self.home is not None and not home_repo(self.home):
            raise ShipmillError(f"the triage rules' home must be owner/name, got {self.home!r}")
        if not 0 <= self.parked_days <= MAX_PARKED_DAYS:
            raise ShipmillError(
                f"the triage rules' parked days must be from 0 to {MAX_PARKED_DAYS}, got {self.parked_days!r}"
            )

    def maintainers(self) -> frozenset[str]:
        return maintainers_of(self.roles)

    def answerers(self) -> answers.Maintainers:
        """Whose relayed answer counts; None where no login is known (`answers.answerers`)"""
        return answers.answerers(self.maintainers())


@dataclass(frozen=True)
class ReadContext:
    """#2924: what one read gives the state rule beside an issue's own facts: each open issue's
    gate, the loops it is on, the states and close times of the items its holds name, which of
    them are issues and which opportunities closed planned, build issues' veto windows, held and
    started projects, each request's opportunity, the newest stable tag, the Revisit on reader,
    the direction's ids, and the source a parent's facts are read through"""

    repo: tuple[str, str]
    gates: Mapping[int, tuple[str, str] | None]
    loops: Mapping[int, list[Ref]]
    states: dict[Ref, str]
    closes: dict[Ref, str]
    issues: Container[Ref]
    planned: Container[Ref]
    windows: Mapping[int, str]
    held: Mapping[int, str]
    started: Mapping[int, Started]
    opportunities: Mapping[int, Ref | None]
    stable: tuple[dt.datetime, str] | None
    revisits: RevisitReads | None
    ids: DirectionIdReads | None
    items: ItemSource
    work: WorkReads | None = None  # spec 165: what accepted work reads past an item's facts


class WorkReads(Protocol):
    """Spec 165 (S-165-4): what tells accepted work past an item's facts, each read only for a
    self-found candidate: the status line of a spec file on the repo's default branch (None for
    none, or no such file), and the state product intake reads a goal plan in (None for no plan)"""

    def spec_status(self, repo: str, path: str) -> str | None: ...

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None: ...


# Spec 165: the self-found hold (S-165-3): the note, the states it holds, and the labels of
# shipmill's own machinery or a person's step that exempt an issue (S-165-4)
SELF_FOUND_NOTE = "self-found, held until the maintainer accepts it"
SELF_FOUND_HELD = frozenset({"NEW", "NEEDS_PR", "UNBLOCKED", "PARKED_DUE", "REVISIT"})
SELF_FOUND_EXEMPT = tuple(
    LabelName(name)
    for name in (
        label_registry.OPPORTUNITY,
        label_registry.GOAL_PLAN,
        label_registry.GOAL_PROPOSAL,
        label_registry.PROJECT,
        label_registry.UPGRADE,
        label_registry.DIRECTION,
        label_registry.POOL_REVIEW,
        "shipmill-hold",
        labels_of.INCIDENT,
        label_registry.UPSTREAM,
        labels_of.HUMAN,
    )
)
ACCEPTED_SPECS = frozenset({"approved", "built"})  # a spec status whose build issues are accepted work
ACCEPTED_PLANS = frozenset({"PLAN_ACCEPTED", "PLAN_FILED"})  # spec 028: an accepted plan's states
GATE_ORIGIN = "gate"  # the `filed origin=` a gate session's `shipmill gh issue create` writes (S-165-2)


def filed_origin(body: TextFacts) -> str | None:
    """S-165-2: the origin a body's `filed` pair names, `gate` or `steered`; None for a body no
    well-formed `filed` pair opens (filed past `shipmill gh issue create`, or before it wrote one)"""
    for mark in body.marks:
        if mark.kind == FILED_KIND:
            origin = mark.values.get("origin")
            return origin.text if isinstance(origin, Token) else None
    return None


def accepted(facts: ItemFacts, setup: Setup) -> bool:
    """S-165-5: the newest decision note the --bot-login wrote on the issue accepts it, in the name of
    a login the maintainer role resolves (its users, --role maintainer=), never the --bot-login's. A
    later note without `accept` takes it back; a reaction or any other comment counts for nothing"""
    bot = setup.bot_login
    if bot is None:
        return False
    written = (question_family.note_of(r.opening) for r in facts.comments if same_login(r.author.login, bot))
    newest = next(reversed([note for note in written if note is not None]), None)
    return (
        newest is not None
        and newest.accept
        and newest.by.casefold() in setup.maintainers()
        and not same_login(newest.by, bot)
    )


def accepted_work(facts: ItemFacts, setup: Setup, context: ReadContext) -> bool:
    """S-165-4: whether an issue is part of accepted work: an exempt label (or a role's), an
    open issue of another repository it blocks, a parent that is a project head labelled project
    and focus, an `item builds=` pair naming a spec approved or built on the default branch, or a
    `plan-item` pair naming a plan intake reads PLAN_ACCEPTED or PLAN_FILED. The last two read
    past the facts (context.work), only when the others don't hold; without those reads neither
    counts, so the issue stays held"""
    if any(name in facts.labels for name in SELF_FOUND_EXEMPT) or label_roles(facts.labels):
        return True
    here = facts.ref.repo.casefold()
    if any(r.repo.casefold() != here for r in facts.blocking):
        return True
    if facts.parent is not None:
        answer = context.items.read([facts.parent], max_age=CONTEXT_AGE).get(facts.parent)
        if isinstance(answer, Known) and all(
            LabelName(n) in answer.facts.labels for n in (label_registry.PROJECT, label_registry.FOCUS)
        ):
            return True
    work = context.work
    if work is None:
        return False
    builds = item_marks.builds_of(facts)
    if builds is not None and work.spec_status(facts.ref.repo, builds) in ACCEPTED_SPECS:
        return True
    body = facts.body
    for mark in () if body is None else body.marks:
        plan = mark.values.get("plan") if mark.kind == plan_marks.ITEM else None
        if isinstance(plan, ItemRef) and work.plan_state(plan.repo, plan.number, setup.maintainers()) in (
            ACCEPTED_PLANS
        ):
            return True
    return False


def self_found(facts: ItemFacts, setup: Setup, context: ReadContext) -> bool:
    """S-165-3: an open issue is self-found, with --self-found-since D and --bot-login given,
    when the --bot-login authored it with the agent marker (D-62: its body shipmill's own), it was
    created on or after D (UTC), its `filed` pair says origin=gate or it has none, it is no part
    of accepted work (S-165-4), and the maintainer hasn't accepted it (S-165-5)"""
    since, bot, body = setup.self_found_since, setup.bot_login, facts.body
    if since is None or bot is None or body is None or facts.kind is not Kind.ISSUE or not facts.open:
        return False
    if not body.own or not same_login(body.author.login, bot) or body.at.astimezone(UTC).date() < since:
        return False
    if filed_origin(body) not in (None, GATE_ORIGIN):
        return False
    return not accepted(facts, setup) and not accepted_work(facts, setup, context)


def self_found_rule(
    found: tuple[str, str], facts: ItemFacts | None, setup: Setup, context: ReadContext
) -> tuple[str, str]:
    """S-165-3: a self-found issue reads BLOCKED noted SELF_FOUND_NOTE where it would read NEW,
    NEEDS_PR, UNBLOCKED, PARKED_DUE or REVISIT; one BLOCKED already keeps its note and adds this
    one; every other state, and every issue without --self-found-since, reads as found"""
    state, note = found
    if setup.self_found_since is None or facts is None or (state not in SELF_FOUND_HELD and state != "BLOCKED"):
        return found
    if not self_found(facts, setup, context):
        return found
    if state == "BLOCKED":
        return state, f"{note}; {SELF_FOUND_NOTE}" if note else SELF_FOUND_NOTE
    return "BLOCKED", SELF_FOUND_NOTE


def found_hold(facts: ItemFacts) -> dict[str, Any]:
    """S-165-6: a self-found candidate's start record hold on itself, the `found` kind"""
    owner, _, name = facts.ref.repo.partition("/")
    return start_hold("found", (owner, name, facts.number), "OPEN")


def read_state(
    setup: Setup,
    context: ReadContext,
    number: int,
    facts: ItemFacts | None,
    issue: dict[str, Any] | None,
    relations: ItemSource,
    now: dt.datetime,
    cycle: Cycle | None = None,
) -> tuple[str, str]:
    """#2924, S-158-6: an open issue's state and note: its gate, else classify_open, then spec 111's
    direction, its opportunity's close (#2054) and parking (spec 092). With facts, each reading
    comes from them, the items its holds and relations name through ``relations``, and its
    parent's through the context's source; with no node (``issue`` None) it reads no text at all.
    An issue whose facts are refused (facts None) reads its node's text, as before spec 158, and
    prose_held then holds it UNREAD (#3045)"""
    gate = context.gates[number]
    if gate is not None:
        if gate[0] in issue_origin.STATES or gate[0] == issue_origin.AUTHOR_UNKNOWN:
            return gate
        held = prose_held(gate, facts, setup.bot_login, None)
        # #4027: no text on an issue hands it to a session its kind's row keeps from it
        own = None if facts is None else kind_state(facts, setup)
        return held if own is None or held == gate else own
    bot = setup.bot_login
    if facts is None and issue is None:
        raise ValueError(f"#{number}: the state rule reads an issue's facts or its node")
    held_by = None if facts is None else holds_facts(facts, bot, relation_reads(facts, relations, HOLD_AGE))
    parent = None if facts is None else parent_facts(facts, context.items, issue or {})
    found = classify_open(
        issue,
        setup.postponed,
        context.states,
        context.stable,
        context.repo,
        bot,
        context.closes,
        roles=setup.roles,
        cycle=cycle,
        home=setup.home,
        revisits=context.revisits,
        window=context.windows.get(number),
        issues=context.issues,
        project=context.held.get(number),
        started=context.started.get(number),
        now=now,
        held_by=held_by,
        pulls=None if facts is None else pulls_rule(facts, bot),
        person=None if facts is None else person_facts(facts, bot, parent),
        decisions=None if facts is None else decisions_facts(facts, bot, setup.answerers()),
        checks_by=None if facts is None else checks_facts(facts, bot),
        facts=facts,
    )
    read = prose_held(settle(setup, context, number, facts, issue, found, now), facts, bot, context.windows.get(number))
    return self_found_rule(read, facts, setup, context)  # spec 165: the self-found hold, last


# S-160-13: the holders whose hold a text owed a reading waits behind: the maintainer's, a
# person's, and one outside the repo's (spec 141's waiting holders a person or the world holds)
PERSON_HOLDERS = frozenset({"maintainer", "people", "elsewhere"})

# #3045: the note of an issue held UNREAD because its facts are refused (readable_facts)
REFUSED_UNREAD = "its facts are refused (a login or value the model doesn't take), so its texts can't be read"


def prose_held(
    found: tuple[str, str], facts: ItemFacts | None, bot_login: str | None, window: str | None
) -> tuple[str, str]:
    """S-160-13, S-160-14 (spec 160 section 3): an open issue's reading with its texts read once:
    MARKER_MALFORMED or UNREAD, held by the agent (readings.item_rule), in place of every state
    the agent or nobody would otherwise hold, so no lifecycle move closes, files, builds or lands
    it while a trusted person's text waits unread; a person's hold (a state the maintainer, a
    person or the world holds) and a build issue's veto window stay, as they rank above it, save a
    question a trusted person's unread comment follows: it may be the answer, so it is read first
    (S-160-21). #3045: an issue whose facts are refused fails closed: its texts can't be read, so
    it reads UNREAD (REFUSED_UNREAD) in place of those states, and a person's hold stays as found,
    as no answer under it can be read either"""
    if STATE_ROWS[found[0]].holder in PERSON_HOLDERS and (facts is None or not answer_unread(found, facts, bot_login)):
        return found
    if window is not None and found[0] == "BLOCKED" and found[1].startswith(window):
        return found
    if facts is None:
        return UNREAD, REFUSED_UNREAD
    prose = readings.item_rule(facts, bot_login)
    return found if prose is None else (prose.state, prose.note or "")


def settle(
    setup: Setup,
    context: ReadContext,
    number: int,
    facts: ItemFacts | None,
    issue: dict[str, Any] | None,
    found: tuple[str, str],
    now: dt.datetime,
) -> tuple[str, str]:
    """classify_open's reading of an open issue with spec 111's direction, its opportunity's
    close (#2054) and parking (spec 092), from its facts, or its node's text when they are refused"""
    bot = setup.bot_login
    opportunity = context.opportunities.get(number)
    if facts is None:
        if issue is None:
            raise ValueError(f"#{number}: the state rule reads an issue's facts or its node")
        revisited = direction_revisit(issue, found, setup.marker, bot, context.ids)
        ended = opportunity_closed(revisited, opportunity, context.states, context.planned)
        return parked_due(issue, ended, setup.marker, setup.parked_days, now, bot)
    revisited = direction_rule_facts(facts, found, bot, context.ids)
    ended = opportunity_closed(revisited, opportunity, context.states, context.planned)
    return parked_rule(facts, ended, setup.parked_days, now, bot)


def breaking(loops: Mapping[int, list[Ref]], labels: Mapping[int, Labels]) -> set[int]:
    """Spec 041: the issues on a loop that break it, each one waiting on a question (labelled
    needs-decision)"""
    return {n for n in loops if DECISION_LABEL in labels[n]}


def cycle_of(number: int, loops: Mapping[int, list[Ref]], breakers: set[int]) -> Cycle | None:
    """An issue's loop and the issue on it that breaks it, if any (spec 041); None off any loop"""
    loop = loops.get(number)
    if loop is None:
        return None
    return loop, next((r for r in loop if r[2] in breakers - {number}), None)


class KnownItems:
    """#2924: ItemSource over the facts a reader holds, all read at ``read_at``: an item it
    holds no facts for is Unread; it lists no repo and reads no GitHub"""

    def __init__(self, known: Mapping[ItemRef, ItemFacts], read_at: dt.datetime) -> None:
        self._known = known
        self._read_at = read_at

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        return {
            ref: Known(self._known[ref], self._read_at)
            if ref in self._known
            else Unread(ref, "not among the facts held")
            for ref in refs
        }

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[ItemRef]) -> None:
        return None


class RuleAnswers(WorkReads, Protocol):
    """#2924: what the triage state rule reads of a repo that is no item's facts, each read only
    when an issue needs it: its newest stable tag (a postponed issue), the Revisit on reader
    over its tags, the merged decided pull requests (a build issue's veto window, spec 067) and
    the direction's ids (spec 111, None in a repo with no direction); spec 165: and what tells a
    self-found candidate's accepted work (WorkReads)"""

    def stable(self, repo: str) -> tuple[dt.datetime, str] | None: ...

    def revisits(self, repo: str) -> RevisitReads | None: ...

    def decided(self, repo: str, now: dt.datetime) -> Sequence[dict[str, Any]]: ...

    def direction(self, repo: str) -> DirectionIdReads | None: ...


GOAL_STATES = ("met", "dropped")
DROPPED = "dropped"

type DirectionRecord = tuple[dict[str, str | None], frozenset[str]]
"""The direction's goals, each id with its state (spec 106), and its non-goal ids"""


def direction_record(record: Mapping[str, object]) -> DirectionRecord:
    """`shipmill product show --json`'s goals, each id with its state (spec 106: met, dropped,
    or null, absent read as null), and its non-goal ids, strictly"""
    listed: dict[str, list[object]] = {}
    for key in ("goals", "non_goals"):
        entries = record.get(key)
        if not isinstance(entries, list):
            fail(f"shipmill product show --json printed no `{key}` list")
        listed[key] = entries
    goals: dict[str, str | None] = {}
    for entry in listed["goals"]:
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(entry, dict) or not isinstance(ident, str) or GOAL_ID.fullmatch(ident) is None:
            fail(f"shipmill product show --json listed a goal without a G-n id: {entry!r}")
        state = entry.get("state")
        if state is not None and state not in GOAL_STATES:
            fail(f"shipmill product show --json listed a goal whose state isn't met, dropped, or null: {entry!r}")
        goals[ident] = state
    non_goals: set[str] = set()
    for entry in listed["non_goals"]:
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(ident, str) or NON_GOAL_ID.fullmatch(ident) is None:
            fail(f"shipmill product show --json listed a non-goal without an N-n id: {entry!r}")
        non_goals.add(ident)
    return goals, frozenset(non_goals)


class DirectionIds:
    """DirectionIdReads: the direction's goal and non-goal ids (spec 111), read with ``read`` the
    first time a verdict names one and never again"""

    def __init__(self, read: Callable[[], DirectionRecord]) -> None:
        self.read = read
        self.found: DirectionRecord | None = None

    def ids(self) -> DirectionRecord:
        if self.found is None:
            self.found = self.read()
        return self.found

    def goal_gone(self, goal: str) -> str | None:
        """The note of a verdict serving ``goal`` when the direction no longer lists it or
        records it as dropped; None while it is listed, met included"""
        goals = self.ids()[0]
        if goal not in goals:
            return f"serves {goal}, which the direction no longer lists"
        if goals[goal] == DROPPED:
            return f"serves {goal}, which the direction records as dropped"
        return None

    def non_goal_gone(self, non_goal: str) -> bool:
        return non_goal not in self.ids()[1]


def answered[Found](read: Callable[[], Found]) -> Found:
    """A repo read's answer; one GitHub refused is a rule's refusal (RulesFailed), reported and
    exited on as the triage read's fail is"""
    try:
        return read()
    except ShipmillError as error:
        fail(str(error))


class RepoRevisits:
    """RevisitReads of one repo over `domain.RepoReads` (spec 061): its tags, paged back only until
    the stable tag asked for is in hand, and one compare per base tag, whatever the number of
    issues that share it, made only when the checkout can't list the files itself (``local``, #3167);
    `newest` is the direction's history (DirectionHistoryReads)"""

    def __init__(
        self,
        repo: str,
        reads: RepoReads,
        stable_tag: Callable[[str], bool],
        steered: bool,
        max_age: dt.timedelta,
        local: TagDiff = no_checkout,
    ) -> None:
        self._repo, self._reads, self._stable_tag, self._steered = repo, reads, stable_tag, steered
        self._max_age, self._local = max_age, local
        self._stable: list[tuple[dt.datetime, str]] = []
        self._older: str | None = None
        self._begun = False
        self._seen: set[str] = set()
        self._compares: dict[tuple[str, str], list[str] | None] = {}
        self._history: tuple[tuple[dt.datetime, str] | None] | None = None

    @property
    def direction(self) -> DirectionHistoryReads | None:
        return self if self._steered else None

    def newest(self) -> tuple[dt.datetime, str] | None:
        """The newest direction commit's time and oid, or None when no commit changed either path"""
        if self._history is None:
            self._history = (answered(lambda: self._reads.direction_history(self._repo, max_age=self._max_age)),)
        return self._history[0]

    def tagged(self, paths: list[str]) -> list[str]:
        """The paths read against the tags: all of them, or in a checkout holding the direction
        those other than the direction's (spec 111)"""
        return [p for p in paths if p not in DIRECTION_PATHS] if self._steered else paths

    def _page(self) -> None:
        """Take in the newest tags, or the ones older than those in hand"""
        found = answered(lambda: self._reads.tags(self._repo, self._older, max_age=self._max_age))
        nodes, info = found.get("nodes"), found.get("pageInfo")
        if not isinstance(nodes, list) or not isinstance(info, dict):
            fail(f"{self._repo}: the tags answered no page")
        for tag in nodes:
            target = tag["target"] or {}
            date = (target.get("tagger") or {}).get("date") or target.get("committedDate")
            if date and self._stable_tag(tag["name"]):
                self._stable.append((timestamp(date), tag["name"]))
        self._begun, self._older = True, None
        if info["hasPreviousPage"]:
            cursor = info["startCursor"]
            if not cursor or cursor in self._seen:
                fail(f"GitHub reported more tags, but the page cursor did not advance ({cursor!r})")
            self._seen.add(cursor)
            self._older = cursor

    def stable(self, before: dt.datetime | None = None) -> tuple[dt.datetime, str] | None:
        """The newest stable tag, or with ``before`` the newest created before it; None for none"""
        while True:
            found = [t for t in self._stable if before is None or t[0] < before]
            if found or (self._begun and self._older is None):
                return max(found) if found else None
            self._page()

    def base(self, moment: dt.datetime) -> str | None:
        """The newest stable tag created before ``moment``, or None when there is none"""
        found = self.stable(moment)
        return None if found is None else found[1]

    def changed(self, base: str, newest: str) -> list[str] | None:
        key = (base, newest)
        if key not in self._compares:
            files = answered(lambda: self._local(self._repo, base, newest))
            if files is None:
                files = answered(lambda: self._reads.compare(self._repo, base, newest, max_age=self._max_age))
            self._compares[key] = None if files is None else list(files)
        return self._compares[key]


class RuleReads:
    """S-169-15: RuleAnswers derived from `domain.RepoReads`, each read once per repo and only when
    an issue needs it, its answers no older than ``max_age``: which tag is stable (``stable_tag``)
    and which decided pull requests are recent enough at ``now`` are the rules' to say, so a kept
    answer reads as a live one. ``steered`` is whether the checkout holds the direction; ``work``
    answers what tells accepted work; ``local`` lists the files changed between two tags from the
    checkout, asked before GitHub's compare (#3167)"""

    def __init__(
        self,
        reads: RepoReads,
        work: WorkReads,
        stable_tag: Callable[[str], bool],
        steered: bool = False,
        max_age: dt.timedelta = dt.timedelta(0),
        local: TagDiff = no_checkout,
    ) -> None:
        self.local = local
        self.reads, self.work, self.stable_tag, self.steered, self.max_age = reads, work, stable_tag, steered, max_age
        self._revisits: dict[str, RepoRevisits] = {}
        self._decided: dict[str, list[dict[str, Any]]] = {}
        self._ids: dict[str, DirectionIds] = {}

    def spec_status(self, repo: str, path: str) -> str | None:
        return self.work.spec_status(repo, path)

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        return self.work.plan_state(repo, number, maintainers)

    def stable(self, repo: str) -> tuple[dt.datetime, str] | None:
        return self.revisits(repo).stable()

    def revisits(self, repo: str) -> RepoRevisits:
        if repo not in self._revisits:
            self._revisits[repo] = RepoRevisits(
                repo, self.reads, self.stable_tag, self.steered, self.max_age, self.local
            )
        return self._revisits[repo]

    def decided(self, repo: str, now: dt.datetime) -> Sequence[dict[str, Any]]:
        if repo not in self._decided:
            pulls = answered(lambda: self.reads.decided(repo, now, max_age=self.max_age))
            # a kept answer may hold one whose last update has left the window since it was read
            recent = [p for p in pulls if timestamp(str(p["updatedAt"])) >= now - DECIDED_WINDOW]
            self._decided[repo] = [dict(p) for p in recent]
        return self._decided[repo]

    def direction(self, repo: str) -> DirectionIds | None:
        if not self.steered:
            return None
        if repo not in self._ids:
            self._ids[repo] = DirectionIds(lambda: self._record(repo))
        return self._ids[repo]

    def _record(self, repo: str) -> DirectionRecord:
        found: Answer | None = self.reads.direction(repo, max_age=self.max_age)
        if found is None:
            fail(f"{repo}: the checkout holds docs/product.md, but its direction wasn't read")
        return direction_record(found)


def decided_holds(
    pulls: Sequence[dict[str, Any]],
    builds: Mapping[int, str | None],
    bot_login: str | None,
    now: dt.datetime,
    maintainers: Container[str] = frozenset(),
) -> dict[int, list[Veto]]:
    """spec_holds over the merged decided pull requests already read"""
    holds: dict[str, list[Veto]] = {}
    for pull in sorted(pulls, key=lambda p: (p["mergedAt"], p["number"])):
        hold = veto_hold(without_refused_ids(pull), bot_login, now, maintainers)
        if hold is None:
            continue
        for path in dict.fromkeys(str(f["path"]) for f in pull["files"]["nodes"]):
            holds.setdefault(path, []).append(hold)
    return {n: holds[path] for n, path in builds.items() if path is not None and path in holds}


def named_refs(facts: ItemFacts, bot_login: str | None) -> set[Ref]:
    """The items an open issue's holds name whose state the run reads (upstream_refs,
    its `item depends=` pair or reading and the reverts the --bot-login recorded), as Refs"""
    found = {ref_of(r) for refs in facts_holds(facts, bot_login).values() for r in refs}
    found |= {ref_of(r) for r in depends_facts(facts, bot_login)}
    found |= {(*ref_of(facts.ref)[:2], r) for r in pulls_rule(facts, bot_login).reverts.values()}
    return found


def facts_context(
    known: Mapping[ItemRef, ItemFacts], repo: str, setup: Setup, reads: RuleAnswers, now: dt.datetime
) -> tuple[ReadContext, dict[int, ItemFacts]]:
    """#2924: the context the triage read's run gives its open issues, from the facts a reader
    holds instead of its reads: the open issues of ``repo`` among them, and every other item's
    state and close time from its own facts (UNKNOWN for one it holds none of, as a read GitHub
    gave no state for). Also those open issues' facts, by number"""
    owner, _, name = repo.partition("/")
    here = (owner, name)
    source = KnownItems(known, now)
    opens = {
        f.number: f
        for f in known.values()
        if f.kind is Kind.ISSUE and f.open and f.ref.repo.casefold() == repo.casefold()
    }
    bot = setup.bot_login
    gates = {
        n: owned_rule(
            gate_rule(f, bot, setup.trusted_only, setup.home, setup.answerers(), setup.incident, setup.app_unread),
            f,
            setup.home,
            bot,
        )
        for n, f in opens.items()
    }
    untrusted = {n for n, g in gates.items() if g is not None and g[0] in NO_LINKS}
    loops = loops_of({n: cycle_facts(f, bot) for n, f in opens.items()}, here, untrusted)
    builds = {n: item_marks.builds_of(f) for n, f in opens.items()}
    decided = reads.decided(repo, now) if any(builds.values()) else ()
    windows = window_notes(decided_holds(decided, builds, bot, now, setup.maintainers()))
    projects = {n: project_facts(f, {}, bot, source) for n, f in opens.items()}
    opportunities = {n: opportunity_rule(f, bot) for n, f in opens.items()}
    named = {r for f in opens.values() for r in named_refs(f, bot)}
    named |= {r for r in opportunities.values() if r is not None}
    # the forge's relations are issues, as the run reads their nodes, whether held or not
    issues = {ref_of(r) for f in opens.values() for r in (*f.blocked_by, *f.children)}
    states: dict[Ref, str] = {}
    closes: dict[Ref, str] = {}
    planned: set[Ref] = set()
    for key in named:
        facts = known.get(ItemRef(f"{key[0]}/{key[1]}", key[2]))
        if facts is None:
            states[key] = UNREAD_STATE[0]  # as a read GitHub gave no state for
            continue
        states[key] = hold_state(facts)[0]
        if facts.closed_at is not None:
            closes[key] = facts.closed_at
        if facts.kind is Kind.ISSUE:
            issues.add(key)
            if LabelName(PLANNED_LABEL) in facts.labels:
                planned.add(key)
    postponed = any(setup.postponed in f.labels for f in opens.values())
    context = ReadContext(
        here,
        gates,
        loops,
        states,
        closes,
        frozenset(issues),
        frozenset(planned),
        windows,
        held_rule(projects),
        started_rule(projects, here, states),
        opportunities,
        reads.stable(repo) if postponed else None,
        reads.revisits(repo) if postponed else None,
        reads.direction(repo),
        source,
        reads,
    )
    return context, opens


READY_LABEL = label_registry.READY  # watch_state.py's: a pull request a person may merge (S-061-11)
LANDS = ("observe", "propose", "act")  # the [autonomy] land levels
HOLD_CLOSED = frozenset({*CLOSED_STATES, "CLOSED_UNMERGED"})  # a hold on one of these holds nothing


def still_open(refs: Iterable[ItemRef], known: Mapping[ItemRef, ItemFacts]) -> list[ItemRef]:
    """#2939: the items among refs still open, by their own facts, sorted; one whose facts the
    reader doesn't hold holds, as a state watch_state.py couldn't read does"""
    return sorted(r for r in set(refs) if r not in known or hold_state(known[r])[0] not in HOLD_CLOSED)


type HeadsOf = Callable[[str], OpenHeads]
"""#4035: a repo's open pull requests by their head branch, with its default branch, as the reader's listing has
them (`stacked.listing_heads`), which a pull request's facts don't hold"""

type Unreviewed = Callable[[ItemRef], bool]
"""#2857, D-239: whether the merge gate reads an open pull request UNREVIEWED (an agent's code pull request no
review record naming a writer covers at its head), as the caller reads it with the gate's own check; None
reads none UNREVIEWED, so a caller that asks nothing places as before"""


def pull_row(
    facts: ItemFacts,
    known: Mapping[ItemRef, ItemFacts],
    setup: Setup,
    land: str | None = None,
    unreviewed: Unreviewed | None = None,
    heads: HeadsOf | None = None,
) -> PullRow:
    """#2939, S-141-4: an open pull request's waiting row from its facts, as watch_state.py's
    intake rows place it and `status --item` reads the row that names it (walk's pull_row):
    UNTRUSTED (with --trusted-only, a fork's), NEEDS_DECISION (labelled, its question
    unanswered and no trusted comment after it unread, S-160-21), none when vetoed, a maintainer's
    relayed veto too (D-103; VETOED is no waiting row), an agent's draft AGENT_DRAFT_HELD
    while a trusted hold or an `item depends=` pair names an item still open (else AGENT_DRAFT, no
    waiting row), none for a person's draft, PRS_PARKED WAITS_ON while its `item depends=` pair names
    an item still open, PRS_PARKED WITH_PERSON when a person's item with an assignee, PRS_PARKED
    TO_MERGE under land propose when labelled shipmill-ready and the merge gate wouldn't read it
    UNREVIEWED (``unreviewed``, asked only then, None reading none UNREVIEWED; #2857, D-239: a
    session reviews it first), save PRS_PARKED WAITS_ON on the open pull request of its repo it is stacked
    on (`stacked.stacked_on` over ``heads``, asked only then, None reading none stacked; #4035, D-96), else
    none. The land window's queue (LAND_QUEUED) is the gate's and waits on nobody, as no row does.
    ``known`` gives the states of the items it waits on; one read without its head reads as no
    draft and no fork"""
    if facts.kind is not Kind.PULL or not facts.open:
        raise ValueError(f"{facts.ref}: a waiting row is an open pull request's")
    if land is not None and land not in LANDS:
        raise ValueError(f"land must be None or one of {list(LANDS)}, got {land!r}")
    bot = setup.bot_login
    labels = facts.labels
    author = facts.author or Author(GHOST, Association.NONE)
    here = facts.ref.repo.casefold()
    lines = still_open((r for r in facts.waits_on if r != facts.ref), known)
    draft = facts.pull is not None and facts.pull.draft

    def parked(row: str, held: Sequence[ItemRef] = ()) -> PullRow:
        return PullRow(row, elsewhere=any(r.repo.casefold() != here for r in held))

    if setup.trusted_only and facts.pull is not None and facts.pull.fork:
        return PullRow("UNTRUSTED")
    waiting = ("NEEDS_DECISION", "")
    asks = DECISION_LABEL in labels and facts_wait(facts, bot, setup.answerers())
    if asks and not answer_unread(waiting, facts, bot):
        return PullRow("NEEDS_DECISION")
    if DECIDED_LABEL in labels and remarks_vetoed(facts.comments, bot, setup.maintainers()) is not None:
        return PullRow(None)
    if bot is not None and draft and same_login(author.login, bot):  # D-67: the App's own draft
        holds = facts_holds(facts, bot)
        named = (
            r
            for i, c in enumerate(facts.comments)
            if trusted(c.author.login, c.author.association.value, bot)
            for r in holds.get(i, ())
        )
        held = lines or still_open(named, known)
        return PullRow("AGENT_DRAFT_HELD") if held else PullRow(None, draft=True)
    if draft:
        return PullRow(None, draft=True)  # a person's draft is theirs until marked ready (D-67)
    if lines:
        return parked("PRS_PARKED WAITS_ON", lines)
    if label_roles(labels) and facts.assignees:
        mine = {name.casefold() for name in maintainer_fillers(setup.roles)}
        assigned = {a.casefold() for a in facts.assignees}
        return PullRow("PRS_PARKED WITH_PERSON", maintainers=maintainers_item(labels) and bool(assigned & mine))
    if land == "propose" and READY_LABEL in labels and not (unreviewed is not None and unreviewed(facts.ref)):
        base = None if facts.pull is None else facts.pull.base
        on = None if heads is None else stacked_on(facts.number, base, heads(facts.ref.repo))
        if on is not None:  # its merge would land it in that pull request's branch, as the watch places it
            return StackedRow("PRS_PARKED WAITS_ON", on=(ItemRef(facts.ref.repo, on),))
        return PullRow("PRS_PARKED TO_MERGE")
    return PullRow(None)


def maintainer_fillers(roles: Roles | None) -> tuple[str, ...]:
    """The --role maintainer= fillers, its users then its teams; none without --role flags"""
    return () if roles is None else (*roles[MAINTAINER][0], *roles[MAINTAINER][1])


type StateRead = Callable[[int], tuple[str, str]]
"""The triage state rule's read of one open issue of a repo, by number: its state and note"""

type Reader = Callable[[str], tuple[ReadContext, StateRead]]
"""Each repo's context among one derivation's facts and the read of its open issues, by repo"""


class TriageRules:
    """#2924, S-158-6, S-158-21: domain.items.state.Rules of this version: an open issue's reading by the
    triage read's state rule (read_state) over the facts a reader holds, each repo's context
    from those facts (facts_context, once per derivation), its holder as the triage read's
    --json line gives it (held_by) and its state's watch row and tier (spec 127); a pull
    request's waiting row from its facts (pull_row, #2939), under the [autonomy] land level
    ``land``, and the merge gate's review read ``unreviewed`` (#2857, D-239; None, the default:
    none read UNREVIEWED); and the gate's retry_hours. S-160-25: an open goal plan that waits on the
    maintainer's answer reads its plan row instead (plan_rule.open_plan, intake's rule).
    #3430: it keeps nothing between calls: a derivation's readings are its caller's
    (`domain.items.state.Derivation`), handed back to `start`"""

    def __init__(
        self,
        setup: Setup,
        reads: RuleAnswers,
        retry: dt.timedelta,
        land: str | None = None,
        unreviewed: Unreviewed | None = None,
        heads: HeadsOf | None = None,
    ) -> None:
        if land is not None and land not in LANDS:
            raise ValueError(f"land must be None or one of {list(LANDS)}, got {land!r}")
        self.setup = setup
        self.reads = reads
        self._retry = retry
        self.land = land
        self.unreviewed = unreviewed
        self.heads = heads

    def reviewed_by(self, unreviewed: Unreviewed) -> TriageRules:
        """These rules, a pull request's waiting row reading the merge gate's review through
        ``unreviewed`` (#2857, D-239), as the watch's intake rows read it"""
        return TriageRules(self.setup, self.reads, self._retry, self.land, unreviewed, self.heads)

    def stacked_by(self, heads: HeadsOf) -> TriageRules:
        """These rules, a pull request's waiting row reading whether it is stacked on another open one through
        ``heads`` (#4035), as the watch's placing reads the open pull requests' branches"""
        return TriageRules(self.setup, self.reads, self._retry, self.land, self.unreviewed, heads)

    @property
    def retry(self) -> dt.timedelta:
        return self._retry

    def repo_reader(
        self, known: Mapping[ItemRef, ItemFacts], repo: str, now: dt.datetime
    ) -> tuple[ReadContext, StateRead]:
        """The context of ``repo``'s open issues among ``known`` and the read of each, by number,
        each read once for as long as the caller keeps the read"""
        context, opens = facts_context(known, repo, self.setup, self.reads, now)
        source = context.items
        breakers = breaking(context.loops, {n: f.labels for n, f in opens.items()})
        read_of: dict[int, tuple[str, str]] = {}

        def read(n: int) -> tuple[str, str]:
            if n not in read_of:
                cycle = cycle_of(n, context.loops, breakers)
                read_of[n] = read_state(self.setup, context, n, opens[n], None, source, now, cycle)
            return read_of[n]

        return context, read

    def reader(self, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> Reader:
        """Each repo's `repo_reader` over known, made the first time the repo is asked for and
        kept for as long as the caller keeps this reader: one derivation reads a repo's context
        once (#3192)"""
        readers: dict[str, tuple[ReadContext, StateRead]] = {}

        def reader(repo: str) -> tuple[ReadContext, StateRead]:
            here = repo.casefold()
            if here not in readers:
                readers[here] = self.repo_reader(known, repo, now)
            return readers[here]

        return reader

    def triaged(self, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> dict[ItemRef, Triaged]:
        """Each open issue's reading among known, by ref, ascending: one derivation, which reads
        each repo's context once, the first time one of its issues needs it"""
        reader = self.reader(known, now)
        return {
            ref: self.read_issue(facts, known, now, reader)
            for ref, facts in sorted(known.items())
            if facts.kind is Kind.ISSUE and facts.open
        }

    def read_issue(
        self,
        facts: ItemFacts,
        known: Mapping[ItemRef, ItemFacts],
        now: dt.datetime,
        reader: Reader,
    ) -> Triaged:
        """An open issue's reading by the triage state rule over known, which holds it, through
        ``reader``, a repo's context and read, which an open goal plan doesn't ask for"""
        plan = plan_rule.open_plan(
            facts,
            known,
            bot_login=self.setup.bot_login,
            maintainers=self.setup.maintainers(),
            trusted_only=self.setup.trusted_only,
            now=now,
        )
        if plan is not None:
            # S-160-25, S-149-8: PLAN_OPEN or PLAN_OVERDUE, on the watch's PLAN_OPEN row, which no
            # tier hands and only the maintainer answers, as the walk reads a plan intake reads so
            return Triaged(plan.state, plan.note, Holder.MAINTAINER, PLAN_ROW, None, plan.day.isoformat())
        _, read = reader(facts.ref.repo)
        state, note = read(facts.number)
        row: dict[str, Any] = {"number": facts.number, "state": state, "note": note}
        bot = self.setup.bot_login
        roles = self.setup.roles
        human = bool(label_roles(facts.labels))
        if state == "WITH_PERSON":
            waits = None if human else waiting_rule(remark_checks(facts.comments, bot), None)
            row["assignees"] = list(facts.assignees) if waits is None else [waits[0]]
        if roles is not None and state in ("HANDOFF_DUE", "WITH_PERSON") and human:
            row["assignees"] = list(facts.assignees)
            row["teams"] = list(resolve_roles(label_roles(facts.labels), roles)[1])
        found = STATE_ROWS[state]
        return Triaged(state, note, Holder(held_by(row, roles)), found.row, found.tier)

    def pull(self, facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> PullRow:
        return pull_row(facts, known, self.setup, self.land, self.unreviewed, self.heads)

    def start(self, facts: ItemFacts, derivation: Derivation, reader: Reader | None = None) -> dict[str, Any] | None:
        """Spec 161 section 1, S-130-11: an open issue's start record from the facts a reader
        holds, as the triage read's own start record is built (its `start_of`): None for an issue
        that is no candidate; else the state it reads without its holds and every hold, the veto
        windows of its spec's decided pull requests among them, and a blocker of this repo that
        reads IN_PROGRESS through its one open non-draft closer named with that pull request as
        its stack base (`stacked`). #3192, #3430: an issue's state, and its blockers', is the
        reading of the caller's derivation, read here only for one it doesn't hold, and its
        repo's context is ``reader``'s, the derivation's own, when given"""
        if facts.kind is not Kind.ISSUE or not facts.open:
            raise ValueError(f"{facts.ref}: a start record is an open issue's")
        known, now = derivation.known, derivation.now
        derived = derivation.triaged
        if known.get(facts.ref) is not facts:
            # other facts than the derivation's: neither its readings nor its contexts hold
            known, derived, reader = {**known, facts.ref: facts}, {}, None
        repos = self.reader(known, now) if reader is None else reader

        def state_of(found: ItemFacts) -> str:
            reading = derived.get(found.ref)
            return (reading if reading is not None else self.read_issue(found, known, now, repos)).state

        state = state_of(facts)
        context, _ = repos(facts.ref.repo)
        number = facts.number
        if state not in (*UNHELD, "BLOCKED") or context.gates[number] is not None:
            return None
        setup, bot = self.setup, self.setup.bot_login
        opens = {
            f.number: f
            for f in known.values()
            if f.kind is Kind.ISSUE and f.open and f.ref.repo.casefold() == facts.ref.repo.casefold()
        }
        cycle = cycle_of(number, context.loops, breaking(context.loops, {n: f.labels for n, f in opens.items()}))
        parent = parent_facts(facts, context.items, {})
        holds: list[dict[str, Any]] = []
        unheld = classify_open(
            None,
            setup.postponed,
            context.states,
            context.stable,
            context.repo,
            bot,
            context.closes,
            roles=setup.roles,
            cycle=cycle,
            home=setup.home,
            issues=context.issues,
            project=context.held.get(number),
            started=context.started.get(number),
            now=now,
            holds=holds,
            held_by=holds_facts(facts, bot, relation_reads(facts, context.items, HOLD_AGE)),
            pulls=pulls_rule(facts, bot),
            person=person_facts(facts, bot, parent),
            decisions=decisions_facts(facts, bot, setup.answerers()),
            checks_by=checks_facts(facts, bot),
            facts=facts,
        )
        builds = {number: item_marks.builds_of(facts)}
        if builds[number] is not None:
            decided = decided_holds(self.reads.decided(facts.ref.repo, now), builds, bot, now, setup.maintainers())
            owner, name = context.repo
            holds += [
                start_hold("veto", (owner, name, pull), "MERGED", until, who)
                for pull, until, who, _ in decided.get(number, [])
            ]
        if state == "BLOCKED" and self_found(facts, setup, context):  # S-165-6: held on itself
            holds.append(found_hold(facts))
        record = start_record(state, settle(setup, context, number, facts, None, unheld, now)[0], holds)
        if record is None:
            return None
        bases: dict[int, int] = {}
        for hold in holds:
            where, _, on = str(hold["on"]).rpartition("#")
            blocker = known.get(ItemRef(where, int(on))) if hold["kind"] == "blocker" else None
            if blocker is None or blocker.kind is not Kind.ISSUE or not blocker.open:
                continue
            if where.casefold() == facts.ref.repo.casefold() and state_of(blocker) == "IN_PROGRESS":
                base = stack_base(pulls_rule(blocker, bot))
                if base is not None:
                    bases[blocker.number] = base
        own = frozenset(c.number for c in facts.children if c.repo.casefold() == facts.ref.repo.casefold())
        return dict(stacked({"start": record}, bases, context.repo, own)["start"])
