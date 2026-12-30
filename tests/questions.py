"""The needs-decision family's comments as shipmill writes them, for tests: each body comes from the
writer that posts it (`ops.decision_ask`, `ops.decision_decide`, `ops.decision_answer`,
`ops.decision_note`), marked as `shipmill gh` marks it, so a test's fixture follows when a
writer's format changes (spec 160, #2960). A test that checks a format itself keeps its own text"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.author import Association, Author
from shipmill.domain.items import item_text
from shipmill.domain.items.change import Commented, CommentEdited, Labelled
from shipmill.domain.items.head_hub import HeadChecks, PullHead
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.ops.decision_answer import Answer, Basis
from shipmill.ops.decision_answer import answer as answer_question
from shipmill.ops.decision_ask import Ask, RelayRefused, ask_body
from shipmill.ops.decision_decide import decided_body
from shipmill.ops.decision_note import note_body
from shipmill.ops.label_move import WITHDRAWN
from shipmill.ops.relay import AGENT, Relay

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
    refused: RelayRefused | None = None,
) -> str:
    """A needs-decision question as `shipmill decision ask` writes it: on a pull request at head
    (with its `CI on` line, its marker naming the head) when head is given, else on an issue"""
    given = Ask(
        to=to,
        number=NUMBER,
        question=text,
        options=tuple(options),
        recommended=recommended,
        zone=zone,
        asked_for=tuple(asked_for),
        details=details,
        recheck=recheck,
        relay_refused=refused,
    )
    pull = None if head is None else PullHead(head, HeadChecks(passed=green))
    return marked(ask_body(given, pull, zoned=zone is not None))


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
    return marked(decided_body(zone, until, to, text, why, not_taken, head))


def withdrawn(text: str = "The ask moved to another pull request") -> str:
    """A comment taking a question back, opening with the withdrawn pair"""
    return marked(f"{WITHDRAWN}\n{text}")


@dataclass(frozen=True)
class Shown:
    """The hub of a dry run on one item: it reads the item and writes nothing"""

    on: Thread
    repo: str = question_family.REPO

    def thread(self, number: int) -> Thread:
        return self.on

    def vet(self, body: str) -> None: ...

    def comment(self, ref: ItemRef, body: str) -> Commented:
        raise AssertionError("a dry run posts nothing")

    def edit_comment(self, ref: ItemRef, comment: int, body: str) -> CommentEdited:
        raise AssertionError("a dry run edits nothing")

    def add_label(self, thread: Thread, label: str) -> Labelled:
        raise AssertionError("a dry run labels nothing")

    def remove_label(self, thread: Thread, label: str) -> Labelled:
        raise AssertionError("a dry run labels nothing")


def relay(
    option: int | None = 1,
    *,
    own: str | None = None,
    by: str = MAINTAINER,
    basis: Basis | None = None,
    note: str | None = None,
    asked_body: str | None = None,
    question_id: str = "",
) -> str:
    """A relay of the maintainer's answer to a question, as `shipmill decision answer` writes it:
    an option's number, or own; it names the question when question_id is given (#2625)"""
    app, at = Author(BOT, Association.NONE, True), item_text.timestamp(ASKED_AT)
    asked_ = Post(app, at, question() if asked_body is None else asked_body, int(question_id) if question_id else None)
    ref = ItemRef(question_family.REPO, NUMBER)
    on = Thread(ref, Kind.ISSUE, True, "", Labels(), Post(app, at, ""), (asked_,), BOT)
    said = Relay(command="decision answer", number=NUMBER, by=by, dry_run=True)
    taken = Answer(relay=said, option=None if own is not None else str(option), own=own, basis=basis, note=note)
    return marked(answer_question(Shown(on), frozenset({by.lower()}), taken).result.lines[0])


def note(choice: str = "ship it", *, by: str = MAINTAINER, until: str | None = None, accept: bool = False) -> str:
    """A decision note as `shipmill decision note` writes it (S-144-3)"""
    return marked(note_body(question_family.Note(by, choice, until, accept), AGENT))
