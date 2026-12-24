"""Spec 169 slice 19 (S-169-30): the watch's rows of the questions shipmill asks a repo's maintainer on
an issue of its own: a config upgrade (spec 014) and a missing or refused direction (spec 034). Lifted
from `state/watch.py`, which imports each name back. The rules `state/triage.py` still holds, whether a
question waits and whether an issue is the direction's, come in from the caller.
"""

import datetime as dt
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill.domain.gate.watch_facts import Issue, parse_time
from shipmill.domain.gate.watch_landing import Comments, Waits
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import skill_fix
from shipmill.domain.items import item_rules, triage_text
from shipmill.domain.items.label import HOLD

DIRECTION = Path("docs/product.md")  # the product's direction (spec 024), whose goals a plan serves
# a config upgrade's issue (spec 014): triage_state.py's label and upgrade pair, one definition
# for the watch and for the trust filter that lets the release workflow's in (D-30)
UPGRADE_LABEL: str = item_rules.UPGRADE_LABEL
UPGRADE_LATER_LABEL = "shipmill-upgrade-later"  # shipmill's github.UPGRADE_LATER_LABEL: answered "not now"
UPGRADE_BRANCH = "shipmill/upgrade-"  # an upgrade pull request's head: this and the upgrade's id
DIRECTION_BRANCH = "shipmill/direction"  # the head of the pull request adding docs/product.md
# a refused direction is the maintainer's to repair (D-34): the fix names the check, nothing else
DIRECTION_REPAIR = f"fix {DIRECTION.as_posix()}, then run shipmill product check"
type IsQuestion = Callable[[dict[str, Any], str | None], bool]
"""Whether an issue, as GraphQL gives it, is shipmill's direction question, the --bot-login given:
triage's `direction_issue`"""


@dataclass(frozen=True)
class Upgrades:
    """What the open shipmill-upgrade issues add to the report (spec 014)"""

    rows: list[WatchRow]  # UPGRADE_PENDING, one per issue an agent session takes up now
    waiting: list[int]  # labelled needs-decision, the question with no trusted reply yet
    owned: frozenset[int]  # every upgrade issue: the watch reads it here, never as triage's work


def upgrade_id(issue: Issue) -> str | None:
    """The upgrade an issue proposes, from the upgrade pair that opens its body; None without one"""
    return triage_text.upgrade_id(issue.body)


def unread_upgrade(issue: Issue) -> bool:
    """Spec 160 D3: an upgrade issue of shipmill's with no upgrade pair, such as one in the legacy
    spelling: it exists, and nothing reads which upgrade it proposes"""
    return triage_text.unread_upgrade(issue.body)


ANSWERED = "answered; take up the answer"  # an upgrade or direction issue's answer, a reply or a relay


def relay_pending(comments: Comments, bot_login: str | None) -> str | None:
    """What an upgrade or direction issue with the needs-decision label off owes a relay by the
    App after its question (triage_state.py's relayed): ANSWERED, or for one out of the relay
    grammar (D-93, triage_state.py's relay_refused) "relay not counted: <reason>; ask again"
    (#1302); None without such a relay"""
    relay = item_rules.relayed(comments, bot_login)
    if relay is None:
        return None
    refused: str | None = item_rules.relay_refused(comments, bot_login, relay[0])
    return ANSWERED if refused is None else f"{item_rules.RELAY_NOT_COUNTED.format(reason=refused)}; ask again"


def upgrade_open(issue: Issue, level: str) -> bool:
    """Whether an upgrade issue is taken up, or waits on its question, under [autonomy] upgrade
    level: not under observe, nor once answered "not now" or closed by an open pull request"""
    return level != "observe" and UPGRADE_LATER_LABEL not in issue.labels and not issue.closing_prs


def upgrade_rows(
    issues: list[Issue],
    level: str,
    held: bool,
    comments_of: Callable[[int], Comments],
    declined_of: Callable[[str], list[int]],
    repo: str,
    bot_login: str | None,
    waits: Waits,
) -> Upgrades:
    """The open shipmill-upgrade issues (S-014-10): level is [autonomy] upgrade, held whether
    a shipmill-hold issue is open (act then reads as propose, D-8). Under observe none is
    taken up. One answered "not now" (shipmill-upgrade-later) or with an open pull request
    closing it waits; one labelled needs-decision waits too until a trusted reply (by
    triage_state.py's rule); any other is UPGRADE_PENDING. Its detail says what the session
    does: close it as not planned when a pull request on its branch closed unmerged
    (declined_of, read only then; a merged one closed the issue already), take up the answer
    (a reply, or with the label off an answer relayed from a session after the question,
    triage_state.py's relayed), ask again when that relay is out of its grammar (D-93, #1302:
    "relay not counted: <reason>; ask again"), open the pull request (act), or ask. The id comes from the
    pair only; the fix never holds issue text (D-16). An unread one (unread_upgrade) is owned and
    has no row, since nothing says which upgrade it proposes"""
    rows: list[WatchRow] = []
    waiting: list[int] = []
    owned: set[int] = set()
    fix = skill_fix("github-ship-watch", repo)
    for issue in sorted(issues, key=lambda i: i.number):
        name = upgrade_id(issue) if UPGRADE_LABEL in issue.labels else None
        if name is None:
            if UPGRADE_LABEL in issue.labels and unread_upgrade(issue):  # spec 160 D3
                owned.add(issue.number)
            continue  # not shipmill's proposal: triage reads it as any issue
        owned.add(issue.number)
        if not upgrade_open(issue, level):
            continue
        asked = item_rules.DECISION_LABEL in issue.labels
        if asked and waits(comments_of(issue.number), bot_login):
            waiting.append(issue.number)
            continue
        declined = declined_of(name)
        if declined:
            pr = f"#{max(declined)}"
            detail = f"{name}: pull request {pr} closed unmerged, a decline: close #{issue.number} as not planned"
        elif asked:
            detail = f"{name}: {ANSWERED}"
        elif (taken := relay_pending(comments_of(issue.number), bot_login)) is not None:
            detail = f"{name}: {taken}"
        elif level == "act" and not held:
            detail = f"{name}: open the pull request (upgrade = act)"
        else:
            under = f"act, held by {HOLD}" if level == "act" else level
            detail = f"{name}: ask the maintainer (upgrade = {under})"
        rows.append(made("UPGRADE_PENDING", f"#{issue.number}", detail, fix))
    return Upgrades(rows, waiting, frozenset(owned))


def is_direction(issue: dict[str, Any], bot_login: str | None, question: IsQuestion) -> bool:
    """Whether one of the REST API's issues is a direction issue (spec 034): triage_state.py's
    direction_issue, labelled, marked, and opened by an OWNER, MEMBER, or COLLABORATOR or the
    --bot-login (D-16); a pull request is none"""
    if "pull_request" in issue:
        return False
    user = issue.get("user")
    node = {
        "body": issue.get("body") or "",
        "author": {"login": user["login"], "__typename": user.get("type")} if user else None,
        "authorAssociation": issue.get("author_association"),
        "labels": {"nodes": [{"name": label["name"]} for label in issue["labels"]]},
    }
    return question(node, bot_login)


def direction_numbers(found: list[dict[str, Any]], bot_login: str | None, question: IsQuestion) -> frozenset[int]:
    """The direction issues among the REST API's issues, by number"""
    return frozenset(int(issue["number"]) for issue in found if is_direction(issue, bot_login, question))


def triage_directions(triage: str) -> frozenset[int]:
    """The open direction issues triage_state.py marks on its --json lines ("direction": true),
    read from the one triage run, so keeping them out of the issue rows costs no gh call"""
    found = set()
    for line in triage.splitlines():
        row = json.loads(line)
        if row.get("direction") is True:
            found.add(int(row["number"]))
    return frozenset(found)


@dataclass(frozen=True)
class Direction:
    """What a repo's direction adds to the report (spec 034)"""

    rows: list[WatchRow]  # DIRECTION_MISSING and DIRECTION_PENDING
    declined: int | None = None  # the newest closed direction issue, a decline, when none is open


def declined_while_open(
    question: dict[str, Any], own: list[dict[str, Any]], reopened: Callable[[], dt.datetime | None]
) -> list[int]:
    """The repo's own shipmill/direction pull requests that closed unmerged while the question
    was open (spec 034): after it was opened and after its last reopen, so a reopened issue,
    or a new one, asks again (S-034-7). reopened, the issue's events, is read only when such a
    pull request closed after the issue was opened"""
    opened = parse_time(question["created_at"])
    closed = [p for p in own if p["state"] == "CLOSED" and parse_time(p["closedAt"]) > opened]
    if not closed:
        return []
    last = reopened()
    return sorted(int(p["number"]) for p in closed if last is None or parse_time(p["closedAt"]) > last)


def direction_rows(
    repo: str,
    branch: str,
    present: bool,
    problems: Callable[[], list[str]],
    found: Callable[[], list[dict[str, Any]]],
    prs: Callable[[], list[dict[str, Any]]],
    comments_of: Callable[[int], Comments],
    bot_login: str | None,
    reopened_of: Callable[[int], dt.datetime | None],
    waits: Waits,
    is_question: IsQuestion,
) -> Direction:
    """DIRECTION_MISSING and DIRECTION_PENDING for a repo with [agents] (spec 034). present is
    whether origin/<branch> holds docs/product.md; problems, what `shipmill product check`
    names there, is read only then. Otherwise found, the direction issues, is read: none at
    all asks for the question; a closed one with none open is a decline, no row; an open one
    (the oldest) reads prs, from the repo's own shipmill/direction only (never a fork's, D-16):
    an open one waits on the maintainer's merge, no DIRECTION_PENDING. comments_of is read for
    an issue labelled needs-decision: with no trusted reply after its question it waits, in
    NEEDS_DECISION, no DIRECTION_PENDING. With the label off it is read unless a pull request
    declined the direction: an answer relayed from a session after the question
    (triage_state.py's relayed) is the maintainer's answer too, unless it is out of its grammar
    (D-93, #1302): then DIRECTION_PENDING says "relay not counted: <reason>; ask again". Each fix
    is built from the repo, the numbers, and
    the path, never from an issue's text (D-16)"""
    subject = DIRECTION.as_posix()
    absent = f"no {subject} on origin/{branch}"
    session = skill_fix("github-ship-watch", repo)
    if present:
        named = problems()
        if not named:
            return Direction([])
        more = f" (and {len(named) - 1} more)" if len(named) > 1 else ""
        detail = f"shipmill product check refuses {subject} on origin/{branch}: {named[0]}{more}"
        return Direction([made("DIRECTION_MISSING", subject, detail, DIRECTION_REPAIR)])
    issues = [issue for issue in found() if is_direction(issue, bot_login, is_question)]
    opened = sorted(int(issue["number"]) for issue in issues if issue["state"] == "open")
    closed = [int(issue["number"]) for issue in issues if issue["state"] == "closed"]
    if not opened and closed:
        return Direction([], max(closed))
    if not opened:
        missing = made("DIRECTION_MISSING", subject, f"{absent}; no direction question asked yet", session)
        return Direction([missing, made("DIRECTION_PENDING", subject, "open the direction question", session)])
    number = opened[0]  # with several open, the oldest is the question
    question = next(issue for issue in issues if int(issue["number"]) == number)
    own = [p for p in prs() if p["isCrossRepository"] is False]
    waiting = sorted(int(p["number"]) for p in own if p["state"] == "OPEN")
    if waiting:
        pr = waiting[-1]
        detail = f"{absent}; pull request #{pr} adds it, for the maintainer to merge"
        return Direction(
            [made("DIRECTION_MISSING", subject, detail, f"review and merge https://github.com/{repo}/pull/{pr}")]
        )
    answer = f"answer the direction question: https://github.com/{repo}/issues/{number}"
    asked = item_rules.DECISION_LABEL in {label["name"] for label in question["labels"]}
    if asked and waits(comments_of(number), bot_login):
        detail = f"{absent}; the direction question #{number} waits on the maintainer"
        return Direction([made("DIRECTION_MISSING", subject, detail, answer)])
    declined_own = declined_while_open(question, own, lambda: reopened_of(number))
    if declined_own:
        pr = declined_own[-1]
        stands = f"pull request #{pr} for #{number} closed unmerged"
        pending = f"pull request #{pr} closed unmerged, a decline: close #{number} as not planned"
    elif asked:
        stands, pending = f"#{number} has the maintainer's answer", ANSWERED
    elif (taken := relay_pending(comments_of(number), bot_login)) is not None:
        answered = taken == ANSWERED
        stands = f"#{number} has the maintainer's answer" if answered else f"#{number}'s relay was not counted"
        pending = taken
    else:
        stands, pending = f"#{number} is open, its question not asked", "ask the maintainer"
    return Direction(
        [
            made("DIRECTION_MISSING", subject, f"{absent}; {stands}", answer),
            made("DIRECTION_PENDING", f"#{number}", pending, session),
        ]
    )


def declined(found: list[dict[str, Any]]) -> list[int]:
    """gh pr list's closed pull requests that closed unmerged, from the repo itself"""
    return sorted(int(p["number"]) for p in found if p["state"] == "CLOSED" and p["isCrossRepository"] is False)
