"""The answers a maintainer's comments give intake: an opportunity's accept with the goal it names, the
reason of a decline and of a project's stop (specs 106 and 160).

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import datetime as dt
from collections.abc import Mapping
from typing import Any

from shipmill.domain.grammar import ACCEPT_GOAL, ACCEPT_NEW_GOAL, OPTION_LINE
from shipmill.domain.items import item_marks, item_rules, item_text, plan_rule, readings
from shipmill.domain.items.intake_text import (
    answerer,
    is_question,
    issue_repo,
    maintainer_relay,
    own_text,
    reading_of,
    readings_of,
    relay_of,
    timestamp,
)
from shipmill.domain.marks import verdicts as verdict_marks
from shipmill.domain.marks.codec import Marker
from shipmill.domain.reference import GoalRef

REASON_WINDOW = dt.timedelta(hours=1)  # "close with comment" posts the comment just before the close


def decline_reason(issue: dict[str, Any], bot_login: str | None = None) -> str | None:
    """The reason of the oldest comment that gives one, from an hour before the close on: the
    maintainer's reason, not a later reply on the closed issue; None when there is none. A
    --bot-login relay (spec 108, D-115, spec 160 section 2) gives its marker's `reason` when it
    relays a decline, else the answer its keys give, never a line of its text: the close is the
    decision, and the relay only carries its reason. A person's comment gives the reason its
    reading's `answer=decline` carries, its `why` as written, else the non-goal its `reason`
    names (spec 160 section 3); its prose with no such reading gives none"""
    closed = timestamp(issue["closedAt"]) - REASON_WINDOW
    bound = readings_of(issue, bot_login)
    for comment in issue["comments"]["nodes"]:
        triage = verdict_marks.is_verdict(comment["body"]) and item_text.by_trusted(comment, bot_login)
        if triage or timestamp(comment["createdAt"]) < closed:
            continue
        relay = relay_of(comment, bot_login, issue_repo(issue))
        if relay is not None:
            shown = relay.reason if relay.answer == "decline" and relay.reason else relay.line
            if shown:
                return shown
            continue
        said = declined_why(reading_of(comment, bound))
        if said:
            return said
    return None


def declined_why(reading: Marker | None) -> str | None:
    """The reason a person's reading of a decline carries (spec 160 section 3,
    plan_rule.reading_reason); None for a reading of anything but a decline, or for none"""
    if reading is None or plan_rule.word(reading, "answer") != "decline":
        return None
    return plan_rule.reading_reason(reading)


def relayed_answer(
    comment: dict[str, Any], bot_login: str | None, maintainers: frozenset[str], repo: str | None = None
) -> str | None:
    """D-68, spec 160 section 2: the answer line a relaying command reads back from the relay it
    composed (answer.py, moves.py), its `answer` and the keys beside it as
    question_family.Relay.line spells them; no state reader calls it (S-160-31), each reads the
    relay's keys (maintainer_relay). None for any other comment, for a relay naming anyone else,
    and for one with no answer"""
    found = relay_of(comment, bot_login, repo)
    if found is None or found.by.lower() not in maintainers:
        return None
    answer = found.line
    return answer if answer and own_text(answer) else None


def stop_reason(head: dict[str, Any], bot_login: str | None, maintainers: frozenset[str]) -> str | None:
    """S-106-18: the reason of a stop, when the newest trusted reply on the head is one: the
    --bot-login's relay of a maintainer's answer=stop by its `reason` (D-68, S-160-31), or an
    OWNER's, MEMBER's, or COLLABORATOR's reply (D-16) whose reading says `answer=stop` by its
    `why` (spec 160 section 3). A newer read reply that is no stop lifts it; an untrusted one,
    and a person's reply no reading covers yet, change nothing: a typed `stop: <reason>` stops
    nothing until it is read"""
    comments = sorted((head.get("comments") or {}).get("nodes") or [], key=lambda c: timestamp(c["createdAt"]))
    bound = readings_of(head, bot_login)
    newest: str | None = None  # the newest reply's stop reason, None for a reply that is no stop
    for comment in comments:
        if is_question(comment, bot_login):
            continue
        relay = maintainer_relay(comment, bot_login, maintainers, issue_repo(head))
        if relay is not None:
            newest = relay.reason if relay.answer == "stop" else None
            continue
        reading = reading_of(comment, bound) if answerer(comment, bot_login) else None
        if reading is not None:
            newest = plan_rule.word(reading, "why") if plan_rule.word(reading, "answer") == "stop" else None
    return newest


NEW_GOAL = "new goal"
# #2620: the option an answer's `option=` takes, as the question lists it (D-85)
RECOMMENDED = " (recommended)"


def accept_goal(issue: dict[str, Any], bot_login: str | None, maintainers: frozenset[str]) -> str | None:
    """S-106-22: the goal an accepted opportunity serves: the newest trusted reply whose first
    line is `accept G-<n>` or `accept new goal` (the App's relay naming a maintainer too, D-68),
    else the one goal it serves (served_goals); None with neither"""
    named = accept_named(issue, bot_login, maintainers)
    if named is not None:
        return named
    goals = served_goals(issue, bot_login)
    return goals[0] if len(goals) == 1 else None


def accept_named(issue: dict[str, Any], bot_login: str | None, maintainers: frozenset[str]) -> str | None:
    """The goal the newest trusted accept names (NEW_GOAL for a new goal), None without one: the
    App's relay of a maintainer's or a person's reading with `answer=accept` and `goal=G-<n>` or
    `new_goal=yes` (S-160-31, spec 160 section 3); a typed `accept G-<n>` no reading covers names
    none, and a goal its `Serves:` line names alone is none (#2324). An answer taking an option
    of the newest needs-decision question before it, by its `option`, reads as that option's text
    (option_texts, #2620)"""
    named: str | None = None
    question = ""
    bound = readings_of(issue, bot_login)
    for comment in (issue.get("comments") or {}).get("nodes") or []:
        if is_question(comment, bot_login):
            question = comment.get("body") or ""
            continue
        relay = maintainer_relay(comment, bot_login, maintainers, issue_repo(issue))
        if relay is not None and relay.answer == "accept" and (relay.goal is not None or relay.new_goal):
            named = NEW_GOAL if relay.new_goal or relay.goal is None else relay.goal.upper()  # S-160-31: its keys
            continue
        if relay is not None:  # an option of the question by its option= key, as the question lists it (#2620)
            answer = "" if relay.option is None else str(relay.option)
        else:
            reading = reading_of(comment, bound) if answerer(comment, bot_login) else None
            if reading is not None and plan_rule.word(reading, "answer") == "accept":
                served = reading.values.get("goal")
                if isinstance(served, GoalRef) or reading.values.get("new_goal") is True:
                    named = str(served).upper() if isinstance(served, GoalRef) else NEW_GOAL
                    continue
            option = None if reading is None else reading.values.get("option")
            answer = "" if option is None else str(option)
        first = option_texts(question).get(answer, "") if answer else ""
        goal = ACCEPT_GOAL.match(first)
        if goal is not None:
            named = goal.group(1).upper()
        elif ACCEPT_NEW_GOAL.match(first):
            named = NEW_GOAL
    return named


GOAL_ASKED = "asked which goal it serves"  # #3170: how the note of a NEEDS_GOAL opportunity that waits opens


def goal_asked(issue: dict[str, Any], bot_login: str | None, accepted: dt.datetime) -> bool:
    """#3170: whether an accepted opportunity that names no open goal waits on the maintainer's
    answer, by the rules triage reads a needs-decision item by: its question (item_rules.question,
    a withdrawn one left out) is not answered yet, and it is newer than the accept or the issue is
    labelled needs-decision; with no question the label alone waits, as a person parked it. A
    relay answers, and so does a person's reading that takes an option or gives an accept or a
    decline; a reply no reading covers doesn't"""
    labelled = item_rules.DECISION_LABEL in item_text.issue_labels(issue)
    comments = item_rules.live(item_rules.comment_tuples(issue, bot_login), bot_login)
    asked = item_rules.question(comments, bot_login)
    if asked is None:
        return labelled
    for comment in comments[asked + 1 :]:
        if not item_rules.by_person(comment.login, comment.association, comment.body, bot_login):
            continue
        if readings.answers(comment.read) or (comment.read is not None and "answer" in comment.read.values):
            return False
    relay = None if bot_login is None else item_rules.relayed_after(comments, bot_login, asked)
    if relay is not None and item_rules.relay_refused_to(comments, asked, relay[0]) is None:
        return False
    at = comments[asked].at
    return labelled or (at is not None and at > accepted)


def plain(text: str) -> str:
    """Text as an answer is compared (retro.py's): no emphasis or code marks, one space, any
    case, no end stop"""
    return " ".join(text.replace("`", "").replace("*", "").split()).casefold().rstrip(".!").strip()


def option_texts(question: str) -> dict[str, str]:
    """Each option of a question by its number: its text before ` (recommended)`, or before its
    first `: ` when it has no mark, as plain() reads it (retro.py's option_names)"""
    found: dict[str, str] = {}
    for line in question.splitlines():
        option = OPTION_LINE.match(line)
        if option is None:
            continue
        text = option.group(2)
        name = text.split(RECOMMENDED, 1)[0] if RECOMMENDED in text else text.split(": ", 1)[0]
        found.setdefault(option.group(1), plain(name))
    return found


def served_goals(issue: Mapping[str, Any], bot_login: str | None) -> list[str]:
    """The goal ids an opportunity serves, in order, each once: shipmill's own body
    (readings.own_body) by the `item serves=` pair that opens it, as product intake writes it
    (spec 160); a person's by the `read serves=` reading bound to it (readings.node_reading). A
    `Serves:` line counts for nothing"""
    if readings.own_body(issue, bot_login):
        found = item_marks.read(str(issue.get("body") or ""), item_marks.HOME)
        goals = () if found is None else found.serves
    else:
        goals = readings.serves(readings.node_reading(issue, item_marks.HOME, bot_login))
    return list(dict.fromkeys(goal.goal for goal in goals))
