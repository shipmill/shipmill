"""The needs-decision family's comments as shipmill writes them, for tests: each body comes from the
writer that posts it (`asking.ask_body`, `asking.decided_body`, `answer.compose`,
`decision_note.compose`), marked as `shipmill gh` marks it, so a test's fixture follows when a
writer's format changes (spec 160, #2960). A test that checks a format itself keeps its own text"""

import datetime as dt
from collections.abc import Sequence

from shipmill import answer, asking, decision_note
from shipmill.agent_marker import marked
from shipmill.decision_label import WITHDRAWN_MARKER
from shipmill.model import Kind, LabelName, Labels

BOT = "shipmill-demo[bot]"
MAINTAINER = "romamo"
OPTIONS = ("Land it: the change is reviewed", "Hold it until the release")
ASKED_AT = "2026-11-01T11:00:00Z"
NUMBER = 7


def question(
    text: str = "src/land.py pushes tags.",
    options: Sequence[str] = OPTIONS,
    *,
    to: str = MAINTAINER,
    recommended: int = 1,
    zone: str | None = None,
    recheck: str | None = None,
    head: str | None = None,
    green: int = 1,
    asked_for: Sequence[str] = (),
    details: str = "",
    refused: asking.RelayRefused | None = None,
) -> str:
    """A needs-decision question as `shipmill decision ask` writes it: on a pull request at head
    (with its `CI on` line and head marker) when head is given, else on an issue"""
    request = asking.AskRequest(
        NUMBER,
        to,
        text,
        tuple(options),
        recommended,
        zone,
        tuple(asked_for),
        details,
        recheck=recheck,
        relay_refused=refused,
    )
    facts = None
    if head is not None:
        facts = asking.Facts(NUMBER, Kind.PULL, True, "", head, asking.Checks(green, 0, 0))
    return marked(asking.ask_body(request, facts, agents=zone is not None))


def decided(
    zone: str,
    until: dt.datetime,
    text: str = "landed it",
    *,
    to: str | None = MAINTAINER,
    why: str = "the change is reviewed",
    not_taken: str = "holding it",
    head: str | None = None,
) -> str:
    """A decided comment as `shipmill decision decide` writes it (spec 030's notify level)"""
    return marked(asking.decided_body(zone, until, to, text, why, not_taken, head))


def withdrawn(text: str = "The ask moved to another pull request") -> str:
    """A comment taking a question back, its first line the withdrawn marker"""
    return marked(f"{WITHDRAWN_MARKER}\n{text}")


def item(*comments: answer.Comment, labels: Sequence[str] = ("needs-decision",)) -> answer.Item:
    """An open issue holding comments, as `decision answer` and `decision note` read one"""
    return answer.Item(
        NUMBER,
        Kind.ISSUE,
        True,
        Labels.of(LabelName(name) for name in labels),
        "",
        "2026-11-01T10:00:00Z",
        tuple(comments),
    )


def asked(body: str | None = None, *, at: str = ASKED_AT, database_id: str = "") -> answer.Comment:
    """The App's question comment"""
    return answer.Comment(BOT, "NONE", question() if body is None else body, at, database_id)


def relay(
    option: int | None = 1,
    *,
    own: str | None = None,
    by: str = MAINTAINER,
    basis: answer.Basis | None = None,
    note: str | None = None,
    asked_body: str | None = None,
    question_id: str = "",
) -> str:
    """A relay of the maintainer's answer to a question, as `shipmill decision answer` writes it:
    an option's number, or own; it names the question when question_id is given (#2625)"""
    request = answer.Request(
        answer.Kind.QUESTION,
        NUMBER,
        None if own is not None else str(option),
        by,
        own=own,
        note=note,
        basis=basis,
    )
    on = item(asked(asked_body, database_id=question_id))
    return marked(answer.compose(on, request, BOT, frozenset({by}), frozenset).body)


def note(choice: str = "ship it", *, by: str = MAINTAINER, until: str | None = None) -> str:
    """A decision note as `shipmill decision note` writes it (S-144-3)"""
    request = decision_note.NoteRequest(NUMBER, by, choice, until)
    return marked(decision_note.compose(item(labels=()), request, BOT, frozenset({by})))
