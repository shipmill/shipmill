"""What the triage read says of one issue from its node: its gate, question, decision notes, upgrade,
verdict and the spec files it names, by its text where the model refuses its facts (#2915, #3092).

Lifted from `state/triage.py` (spec 169, slice 7).
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SPEC_FILE, SPEC_STATUS, SPEC_TITLE
from shipmill.domain.items import issue_origin, item_marks, readings
from shipmill.domain.items import label as labels_of
from shipmill.domain.items.answers import Maintainers, Turn, open_question, standing
from shipmill.domain.items.issue_origin import Opened, Wrote
from shipmill.domain.items.item import Remark
from shipmill.domain.items.item_rules import (
    DECIDED_LABEL,
    DECISION_LABEL,
    GITHUB_TIME,
    OPPORTUNITY_LABEL,
    QUESTION_WAITS,
    UNOWNED_NOTE,
    UPSTREAM_LABEL,
    Comment,
    assignees,
    check_seen,
    comment_tuples,
    hold_refs,
    native_holds,
    node_body_turn,
    person_item,
    proposal,
    question_open,
    settled,
    timestamp,
    turns,
    unread_owed,
    upstream_note,
    vetoed,
    waiting_rule,
    waits,
)
from shipmill.domain.items.item_text import (
    Ref,
    author_of,
    by_trusted,
    fold,
    issue_labels,
    item_depends,
    login,
    loose_labels,
    refused_id,
    triage_comments,
    trusted,
)
from shipmill.domain.items.label import Labels
from shipmill.domain.items.pool_item import PoolComment
from shipmill.domain.marks import codec, config_marks, question_family
from shipmill.domain.marks import verdicts as verdict_marks
from shipmill.domain.reference import ItemRef

# shipmill's question for a repo's missing direction (spec 034), by its label; github-ship-watch
# asks it, so triage posts no verdict on it
DIRECTION_LABEL = "shipmill-direction"


# Spec 088: the bold words a triage comment the skills write starts with, past the marker
# (references/comments.md), as a TRIAGED line's verdict; a word outside them names none, so no
# comment text reaches a line (D-16). shipmill's status.TRIAGE_VERDICTS keeps the same set
TRIAGE_VERDICTS = (
    "opportunity",
    "feature",
    "clarify",
    "needs a decision",
    "plan",
    "postponed",
    "won't fix",
    "duplicate",
    "upstream",
)


def build_spec(issue: dict[str, Any]) -> str | None:
    """The spec file a build issue builds part of: the `item builds=` pair that opens its body as
    specs.py split writes it (spec 160); None for any other issue, one whose prose merely says
    "Builds part of spec" included"""
    found = item_marks.read(issue.get("body") or "", item_marks.HOME)
    return None if found is None else found.builds


def upstream_refs(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[tuple[str, str, int]]:
    """Issues and pull requests the issue's comments hold it on (hold_refs)"""
    return sorted(hold_refs(issue, repo, bot_login))


def moment_or_none(text: Any) -> dt.datetime | None:
    """``timestamp`` that never fails: None for a time it would refuse"""
    if not isinstance(text, str):
        return None
    try:
        moment = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def cycle_links(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref] | None:
    """An issue's links as cycles reads them from its node: its body's reading's depends
    (item_depends) and the forge's relations; None for one neither triaged nor a person's item,
    which has none"""
    triaged = bool(triage_comments(issue["comments"]["nodes"], bot_login))
    if not (triaged or person_item(issue_labels(issue))):
        return None
    return [*item_depends(issue, repo, bot_login), *native_holds(issue)]


def open_parent(issue: dict[str, Any]) -> str | None:
    """Spec 094: the open issue this one is a sub-issue of, as owner/repo#N; None without one"""
    parent = issue.get("parent")
    if not parent or parent.get("state") != "OPEN":
        return None
    return f"{parent['repository']['nameWithOwner']}#{parent['number']}"


def triage_verdict(issue: dict[str, Any], bot_login: str | None = None) -> str | None:
    """Spec 088: the verdict of the issue's newest triage comment by a trusted author (D-16), its
    verdict marker's word (spec 160) when it is one of TRIAGE_VERDICTS; None otherwise, implement included"""
    triage = triage_comments(issue["comments"]["nodes"], bot_login)
    found = verdict_marks.word(triage[-1][1]["body"]) if triage else None
    return found if found in TRIAGE_VERDICTS else None


def answered(
    comments: Sequence[Comment], bot_login: str | None, maintainers: Maintainers = None, *, body: Turn | None = None
) -> str | None:
    """Who answered an item's open question, or None while it waits (settled); comments are oldest
    first, after its body's question when ``body`` gives it (node_body_turn, #3612)"""
    return settled(_with_body(body, turns(comments, bot_login)), bot_login, maintainers)


def _with_body(body: Turn | None, said: list[Turn]) -> list[Turn]:
    return said if body is None else [body, *said]


def waits_on_decision(
    comments: Sequence[Comment], bot_login: str | None, maintainers: Maintainers = None, *, body: Turn | None = None
) -> bool:
    """Whether a needs-decision item still waits; comments are oldest first. It waits until its
    open question, a withdrawn one left out, is settled (`answers.settled`): an earlier repeat's
    answer counts only at the same head, or where both name none, as the merge gate reads it
    (D-182, #3959); with no question at all, a person parked it, so it waits too"""
    return waits(_with_body(body, turns(comments, bot_login)), bot_login, maintainers)


def closed_vetoed(
    comments: Sequence[Comment], owing: Sequence[bool | None], bot_login: str | None, maintainers: Maintainers = None
) -> tuple[str, str] | None:
    """VETOED for a closed issue labelled decided (the query picks those updated in the veto
    window) that holds an unanswered trusted veto, a maintainer's relayed one too (D-103); None
    otherwise, which reports nothing. #3430: it reads the issue's comments (comment_tuples) and
    whether each is owed a reading (readings.node_unread), as its caller read them"""
    who = vetoed(comments, bot_login, maintainers)
    if who is not None:
        return "VETOED", f"closed, vetoed by @{who}"
    waiting = unread_owed(comments, owing, bot_login)
    return None if waiting is None else ("VETOED", f"closed, @{waiting}'s comment unread, maybe a veto")


def upgrade_id(body: str) -> str | None:
    """The config upgrade an issue proposes, from the upgrade pair that opens its body (spec
    160); None without one"""
    found = config_marks.upgrade(body)
    return None if found is None else found.id


def unread_upgrade(body: str) -> bool:
    """Spec 160 D3: shipmill's own upgrade issue whose body no upgrade pair opens"""
    return config_marks.unread(body, config_marks.UPGRADE)


def opened(labels: Labels, body: str) -> Opened:
    """What an issue's text says of its kind, for issue_origin.origin: its labels and its body's opening pairs"""
    return Opened(labels, issue_origin.whole_pairs(codec.opening(body, issue_origin.REPO)))


def direction_issue(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Spec 034: shipmill's question for the product's direction, which github-ship-watch
    asks and takes up: labelled shipmill-direction, shipmill's own text (the agent marker,
    D-62: the session opens it through shipmill gh, its direction pair first), and opened by
    an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16). One with no direction pair,
    such as one in the legacy spelling, counts all the same, unread (spec 160 D3): it is the
    question, so no second one is asked, and its decline is kept. A direction line a person
    typed counts for nothing (D18): an issue missing any of the three is any issue to triage"""
    labels = issue_labels(issue)
    if DIRECTION_LABEL not in labels:
        return False
    body = issue["body"] or ""
    if not config_marks.direction(body) and not config_marks.unread(body, config_marks.DIRECTION):
        return False
    return trusted(login(issue.get("author")), str(issue.get("authorAssociation") or "NONE"), bot_login)


def spec_files(body: str) -> list[str]:
    """The spec files an issue's body names, each once, in its order (spec 053)"""
    return list(dict.fromkeys(SPEC_FILE.findall(body)))


def decision_note(body: str) -> dict[str, Any] | None:
    """S-144-3, S-160-32: a decision note's `by`, `choice`, and `until` (None without one), its
    decision-note marker's keys as the command was given them: the pair that opens body; None for
    anything else, so a note out of its form counts for nothing"""
    found = question_family.note(body)
    return None if found is None else {"by": found.by, "choice": found.choice, "until": found.until}


def decision_notes(issue: dict[str, Any], bot_login: str | None) -> list[dict[str, Any]]:
    """S-144-3: the item's decision notes, oldest first, each with its `at` (createdAt), from
    the comments read: only a trusted author's (D-16), so an outsider's marker counts for nothing"""
    found: list[dict[str, Any]] = []
    for comment in issue["comments"]["nodes"]:
        note = decision_note(comment["body"] or "")
        if note is not None and by_trusted(comment, bot_login):
            found.append({**note, "at": comment.get("createdAt")})
    return found


def comment_notes(comments: Sequence[PoolComment], bot_login: str | None) -> list[question_family.Note]:
    """decision_notes over an item's comments as read (#3430), oldest first: the decision note that
    opens each one a trusted author wrote (D-16, D-223), so an outsider's marker counts for nothing"""
    return [
        note
        for c in comments
        if (note := question_family.note(c.body)) is not None and trusted(c.login, c.association, bot_login)
    ]


def decided_note(issue: dict[str, Any], bot_login: str | None) -> dict[str, Any] | None:
    """S-144-4: the newest of decision_notes, a row's `decided`; None without one"""
    notes = decision_notes(issue, bot_login)
    return notes[-1] if notes else None


def refused_author(node: Mapping[str, Any]) -> bool:
    """#3092: whether the model refuses a node's author (author_of): a login model.LOGIN doesn't
    take, or an association GitHub doesn't give"""
    try:
        author_of(node)
    except ShipmillError:
        return True
    return False


def drop_refused(issue: dict[str, Any]) -> None:
    """#3092: drop from an open issue's comments, in place, each one whose author or databaseId (#3108)
    the model refuses, so the text readers an issue whose facts are refused falls back on
    (hold_refs, trusted_holds, checks_text, gated and the rest) read on. Such a comment already
    refuses the issue's facts (readable_facts), so prose_held holds the issue UNREAD
    (REFUSED_UNREAD); dropped, it holds nothing, lifts no hold, and gives no verdict, answer, veto
    or check (D-62: a failure is a missed decision, never an invented one)"""
    comments = issue.get("comments")
    if not isinstance(comments, dict) or not isinstance(comments.get("nodes"), list):
        return
    kept = [c for c in comments["nodes"] if not refused_author(c) and not refused_id(c)]
    if len(kept) != len(comments["nodes"]):
        issue["comments"] = {**comments, "nodes": kept}


def drop_refused_author(issue: dict[str, Any]) -> None:
    """#3092: drop, in place, an open issue's own author when the model refuses it, once its gate
    has read it (gated names the login as GitHub gave it): the issue keeps its body and its
    author's association, so its body reads as a deleted account's (never the App's, whose login
    the model takes) and the body's readers (own_body, has_check, node_reading) read on. Its facts
    are refused too (readable_facts), so prose_held holds it UNREAD (REFUSED_UNREAD) all the same.
    An association GitHub doesn't give, which no gate stops without --trusted-only, reads as NONE,
    trusting nothing (never dropped: a node with neither reads by the agent marker alone)"""
    if refused_author(issue):
        issue["author"] = None
    if refused_author(issue):
        issue["authorAssociation"] = "NONE"


def evidence_refs(body: str, ref: ItemRef) -> tuple[ItemRef, ...]:
    """#2923: the items the `item evidence=` pair that opens an opportunity's body names, as
    product intake writes it (spec 160), a plain #N one of the item's own repo; the item itself
    is none. An `## Evidence` section under it is for people and counts for nothing"""
    found = item_marks.read(body, ref.repo)
    return () if found is None else tuple(r for r in found.evidence if r != ref)


def remark_notes(remarks: Sequence[Remark], bot_login: str | None) -> list[dict[str, Any]]:
    """#2922: decision_notes over remarks, each a trusted author's (D-16), with its `at`"""
    return [
        {"by": note.by, "choice": note.choice, "until": note.until, "at": r.at.strftime(GITHUB_TIME)}
        for r in remarks
        if (note := question_family.note_of(r.opening)) is not None
        and trusted(r.author.login, r.author.association.value, bot_login)
    ]


def node_labels(node: dict[str, Any]) -> Labels:
    return Labels.of(str(n["name"]) for n in ((node.get("labels") or {}).get("nodes") or []))


def check_waiting(
    comments: list[dict[str, Any]], bot_login: str | None, newest: dt.datetime | None
) -> tuple[str, str] | None:
    """Whom a parent's ## Check waits on and since when (#740): the newest check-waiting
    comment after ``newest`` (the newest close among its holds; None reads them all) with no
    check-failed or verified comment after it, each by a trusted author (D-16), as (login,
    createdAt); None when there is none. Its login is the first @login past the comment's
    first line, or its author's when it names none"""
    return waiting_rule(check_seen(comments, bot_login), newest)


def unowned(issue: dict[str, Any], repo: tuple[str, str], home: str | None, bot_login: str | None) -> bool:
    """Whether an upstream report waits on nobody (#1487): no coordinator (no --home), no
    assignee, and no link to an issue in another repo, by an `item depends=` pair, a blocked-by
    relation, or a sub-issue. A link in its own repo routes it nowhere"""
    if home is not None or assignees(issue):
        return False
    here = fold((*repo, 0))[:2]
    return all(fold(ref)[:2] == here for ref in [*item_depends(issue, repo, bot_login), *native_holds(issue)])


def owned_upstream(
    verdict: tuple[str, str] | None,
    issue: dict[str, Any],
    repo: tuple[str, str],
    home: str | None,
    bot_login: str | None,
) -> tuple[str, str] | None:
    """gated's verdict, with an UPSTREAM report nobody linked or took read as UPSTREAM_UNOWNED
    (#1487), its note keeping whether it asks the maintainer"""
    if verdict is None or verdict[0] != "UPSTREAM" or not unowned(issue, repo, home, bot_login):
        return verdict
    asks = verdict[1].endswith(", asks the maintainer")
    return "UPSTREAM_UNOWNED", f"{UNOWNED_NOTE}, asks the maintainer" if asks else UNOWNED_NOTE


def gated(
    issue: dict[str, Any],
    bot_login: str | None,
    trusted_only: bool,
    home: str | None = None,
    maintainers: Maintainers = None,
    incident: str = labels_of.INCIDENT,
    app_unread: bool = False,
) -> tuple[str, str] | None:
    """gate_rule's reading of an issue's node, from its text: the triage read itself reads
    gate_rule over the node's facts (#2915), and this stays for a caller holding a node with no
    facts read from it, such as one read without its comments' times. Each state as gate_rule
    says; tests/test_s158_triage_facts.py holds the two equal"""
    author = issue.get("author")
    bot = (author or {}).get("__typename") == "Bot"
    wrote = Wrote(login(author), str(issue.get("authorAssociation") or "NONE"), bot)
    # the labels and the body are read for the App's and the workflows' Bot's issue alone (#3430)
    written = issue_origin.origin(
        wrote, lambda: opened(issue_labels(issue), issue.get("body") or ""), bot_login, incident, app_unread
    )
    found = written.verdict(wrote, trusted_only)
    if found is not None and found[0] not in issue_origin.STATES:
        return found
    labels = issue_labels(issue)
    if found is not None and DECISION_LABEL not in labels:
        return found
    if UPSTREAM_LABEL in labels or DECISION_LABEL in labels or DECIDED_LABEL in labels:
        comments = comment_tuples(issue, bot_login)
        own = readings.own_body(issue, bot_login)
        body = node_body_turn(issue.get("body"), wrote.login, wrote.association, own, bot_login)
        if found is not None:
            said = decision(comments, bot_login, maintainers, body=body)
            return said if question_open(said, app_unread) else found
        if UPSTREAM_LABEL in labels:
            asks = DECISION_LABEL in labels and waits_on_decision(comments, bot_login, maintainers, body=body)
            return "UPSTREAM", upstream_note(home, asks)
        if DECISION_LABEL in labels:
            return decision(comments, bot_login, maintainers, body=body)
        who = vetoed(comments, bot_login, maintainers)
        if who is not None:
            return "VETOED", f"vetoed by @{who}"
    return None


def decision(
    comments: Sequence[Comment], bot_login: str | None, maintainers: Maintainers = None, *, body: Turn | None = None
) -> tuple[str, str]:
    """An item labelled needs-decision, open or closed (#2455): NEEDS_DECISION while its
    question waits on a reply (or it has no question), else DECIDED, by who answered it. Its body's
    question, when ``body`` gives it (node_body_turn), is asked before its comments (#3612)"""
    by = answered(comments, bot_login, maintainers, body=body)
    if by is not None:
        return "DECIDED", f"answered by @{by}"
    said = _with_body(body, turns(comments, bot_login))
    asked = open_question([said[i] for i in standing(said)], bot_login)
    return QUESTION_WAITS if asked is not None else ("NEEDS_DECISION", "labelled, no question")


def spec_status_of(text: str) -> str | None:
    """A spec's status line as specs.py reads it: the first `status:` line under its title and
    before its first section; None for none"""
    titled = False
    for line in text.splitlines():
        if line.startswith("## "):
            return None
        if not titled:
            titled = SPEC_TITLE.match(line) is not None
            continue
        found = SPEC_STATUS.match(line)
        if found is not None:
            return found.group(1)
    return None


KEPT_NOTE = "kept open until: "


def kept_open_until(issue: dict[str, Any], marker: str, bot_login: str | None) -> str | None:
    """#2266: the condition an opportunity issue (labelled opportunity, goal-plan, or
    goal-proposal) is kept open on: the `kept` of its newest triage comment's verdict marker
    (spec 160) by a trusted author (D-16), when that verdict is opportunity and the issue's
    body was not edited since (lastEditedAt), as product intake's Evidence update edits it for a
    request grouped in; any other body edit ends it too, early, never late. None otherwise, so a
    later verdict without it ends it and an outsider's counts for nothing"""
    if not proposal(issue):
        return None
    found = triage_comments(issue["comments"]["nodes"], bot_login)
    newest = found[-1][1] if found else None
    verdict = None if newest is None else verdict_marks.read(newest["body"], verdict_marks.REPO)
    if newest is None or verdict is None or verdict.word != "opportunity" or verdict.kept is None:
        return None
    edited = issue.get("lastEditedAt")
    if edited and timestamp(edited) >= timestamp(newest["createdAt"]):
        return None
    return verdict.kept


def grouped_text(issue: dict[str, Any], repo: tuple[str, str]) -> list[int]:
    """The numbers of the repo an open opportunity's Evidence section names, from its text, as
    grouped_in reads them; none for an issue that is no opportunity"""
    if OPPORTUNITY_LABEL not in issue_labels(issue):
        return []
    ref = ItemRef("/".join(repo), int(issue["number"]))
    return [r.number for r in evidence_refs(issue.get("body") or "", ref) if r.repo.lower() == ref.repo.lower()]


def grouped_opportunity(issue: dict[str, Any], marker: str, bot_login: str | None, repo: tuple[str, str]) -> Ref | None:
    """#2054: the opportunity of this repo a request handed to product intake was grouped into:
    its newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16) has
    the verdict opportunity and its marker's `grouped` names an item of the repo (a verdict holds
    nothing, S-160-23). None for an opportunity issue
    itself (proposal), a newest trusted verdict of another kind, or one naming no such issue;
    an outsider's triage comment names nothing"""
    if proposal(issue):
        return None
    found = triage_comments(issue["comments"]["nodes"], bot_login)
    verdict = verdict_marks.read(found[-1][1]["body"], "/".join(repo)) if found else None
    if verdict is None or verdict.word != "opportunity":
        return None
    own = (repo[0].lower(), repo[1].lower())
    for grouped in verdict.grouped:
        if grouped.repo.lower() == "/".join(own):
            return None if grouped.number == issue["number"] else (*repo, grouped.number)
    return None


def added_by_person(events: list[Any], label: str, bot_login: str | None) -> bool:
    """Whether the newest labeled event adding label names a person as its actor: a User, never
    a Bot (the App) or the --bot-login; an event whose actor can't be read, or no such event in
    those read, counts as no label, so choosing a class stays the maintainer's (N-3, D-10;
    github-ship-watch's watch_state.py reads the class by this rule too)"""
    adding = [e for e in events if isinstance(e, dict) and label in loose_labels([e.get("label")])]
    if not adding:
        return False
    actor = adding[-1].get("actor")
    if not isinstance(actor, dict) or actor.get("__typename") != "User":
        return False
    name = actor.get("login")
    if not isinstance(name, str) or not name or name.endswith("[bot]"):
        return False
    bot = (bot_login or "").removesuffix("[bot]")
    return name.lower() != bot.lower()
