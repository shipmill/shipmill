"""What a person wrote on a pull request or its issues that holds it at the merge gate: an unhandled veto
(D-48), and a text no reading covers (spec 160)"""

from collections.abc import Callable, Container, Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from shipmill.domain.gate.merge_verdict import moment
from shipmill.domain.items import item_rules, readings, state
from shipmill.domain.items.item_text import trusted
from shipmill.domain.marks import thread_marks
from shipmill.ops.gate_reason import Reason
from shipmill.ops.gate_thread import Issues, comments_of, dig_repo
from shipmill.ops.refusal import Code

# a trusted veto of a decision taken at notify, not handled (D-48, #1309)
VETOED = "vetoed by @{login} at {at}, not handled"
# a thread cut off at the newest 100 comments, holding a veto its read can't place (#1330)
VETO_CUT_OFF = (
    "the thread of {where} is cut off at 100 comments: a veto in it can't be ruled out handled or not, "
    "so a person looks"
)
# A thread past the newest 100 comments the gate reads: an older comment no reading covers can't be
# ruled out, so it holds the pull request until a person looks (S-160-13, fail closed)
UNREAD_CUT_OFF = "{where} has more than 100 comments; only the newest 100 were read"
# The gate's code for each state the prose rule holds a pull request or its issue with (spec 160)
PROSE_CODES = {
    state.MARKER_MALFORMED: Code.MARKER_MALFORMED,
    state.UNREAD: Code.UNREAD_TEXT,
    state.LEGACY: Code.LEGACY_TEXT,
}


def open_veto_in(read: Sequence[item_rules.Comment], bot_login: str | None, maintainers: Container[str]) -> bool:
    """Whether a cut-off window of a thread's comments holds a veto no newer trusted veto-handled marker in
    it answers: the decided marker may be older than the window, so such a veto may count (#1330)"""
    veto, handled = -1, -1
    for i, comment in enumerate(read):
        handles = thread_marks.opens(comment.body, thread_marks.VETO_HANDLED)
        if handles and trusted(comment.login, comment.association, bot_login):
            handled = i
        elif item_rules.vetoes_or_relays(comment, bot_login, maintainers):
            veto = i
    return veto > handled


def vetoes_of(
    number: int,
    thread: dict[str, Any],
    issues: Issues,
    closes: Iterable[int],
    bot_login: str | None,
    maintainers: Container[str],
) -> tuple[str, ...]:
    """Each unhandled veto of a decision taken at notify, on the pull request or on an issue it closes, by
    the rule the triage read has (`item_rules.unhandled_veto`), the maintainer a relayed one names in its
    line (D-103, #1482). A thread cut off at 100 comments whose window holds a veto that rule can't place
    fails closed (#1330)"""
    nodes = [(f"#{number}", thread)]
    for n in sorted(closes):
        issue = issues.get(n)
        if isinstance(issue, dict) and issue.get("__typename") == "Issue":
            nodes.append((f"#{n}", issue))
    found: list[str] = []
    for where, node in nodes:
        comments, whole = comments_of(node, where)
        read = item_rules.comment_tuples(node, bot_login)
        at = item_rules.unhandled_veto(read, bot_login, maintainers)
        if at is not None:
            when = moment(comments[at]["createdAt"], f"a comment of {where}'s createdAt")
            stamp = when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            who = item_rules.relayed_veto(read[at], bot_login, maintainers) or read[at].login
            found.append(Reason(Code.VETO_OPEN, VETOED.format(login=who, at=stamp)))
        elif not whole and open_veto_in(read, bot_login, maintainers):
            found.append(Reason(Code.VETO_CUT_OFF, VETO_CUT_OFF.format(where=where)))
    return tuple(found)


def unread_of(
    number: int,
    thread: dict[str, Any],
    issues: Issues,
    bot_login: str | None,
    recorded: Callable[[], Sequence[datetime]] = tuple,
) -> tuple[str, ...]:
    """S-160-13, S-160-14: the pull request, and each issue it names, held by a malformed marker line of
    shipmill's own or by a trusted person's text with no reading bound to it, so no answer, veto or hold a
    person wrote is merged past before triage reads it. A thread cut off at 100 comments holds it too.
    S-160-33, S-160-34 (D-199): so does a legacy text of shipmill's own, on an issue until a newer verdict
    pair there, on the pull request until a newer review record (``recorded``, read only then)"""
    repo = dig_repo(thread, number)
    nodes = [(number, thread)]
    for n in sorted(issues):
        issue = issues[n]
        if isinstance(issue, dict) and issue.get("__typename") == "Issue":
            nodes.append((n, issue))
    found: list[str] = []
    for n, node in nodes:
        _, whole = comments_of(node, f"#{n}")
        texts = readings.node_texts(node, repo, bot_login)
        lift = None if n == number else readings.ISSUE_LIFT
        held = readings.item_rule_of(texts, bot_login, lift=lift)
        if held is not None and held.state == state.LEGACY and n == number:
            held = readings.item_rule_of(texts, bot_login, lift=lift, lifted=recorded())
        if held is not None:
            found.append(Reason(PROSE_CODES[held.state], f"#{n}: {held.note}"))
        if not whole:
            found.append(Reason(Code.UNREAD_TEXT, UNREAD_CUT_OFF.format(where=f"#{n}")))
    return tuple(found)
