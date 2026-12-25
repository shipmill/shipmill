"""What the maintainer's answers and moves on a plan, a project and an opportunity share: one relay,
which a second run finds and never posts again, then the label it moves or the issue it closes"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.author import trusted
from shipmill.domain.items.hub import Issues
from shipmill.domain.items.item import Closed
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.label import NEEDS_DECISION
from shipmill.domain.items.move_hub import MoveReads
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import plan_marks, question_family
from shipmill.domain.marks.agent_marker import carries, marked
from shipmill.ops.decision_answer import asked
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.refusal import Code, Refusal, refuse
from shipmill.ops.relay import Relay, RelayHub, Step, record, relay_body

MOVE = "Move: "
REOPENS = frozenset({question_family.QUESTION_KIND, plan_marks.REVISED, plan_marks.RECHECK})
"""The comments of shipmill's own after which the same words are a new answer"""


class MoveHub(RelayHub, Issues, Protocol):
    """What a move writes through"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Move:
    """A relay and what follows it. `keys` are its marker's beside `by`; `word` is the line of a
    project move, whose marker has none; `answers` says it may answer the item's open question"""

    relay: Relay
    keys: Mapping[str, object]
    word: str | None = None
    note: str | None = None
    answers: bool = False
    add: str | None = None
    remove: str | None = None
    close: bool = False

    def body(self, repo: str) -> str:
        prose = [] if self.word is None else [f"{MOVE}{self.word}"]
        if self.note is not None:
            prose.append(f"Note: {self.note.strip()}")
        return relay_body(repo, {"by": self.relay.by, **self.keys}, prose, self.relay.relayed_by)


def _said(body: str, repo: str) -> tuple[question_family.Relay, list[str]] | None:
    """What a relay says, its login in lower case; None for a text that is none"""
    relay = question_family.relay(body, repo)
    if relay is None:
        return None
    return replace(relay, by=relay.by.lower()), [line for line in body.splitlines() if line.startswith(MOVE)]


def standing(thread: Thread, body: str) -> Post | None:
    """The relay an earlier run posted with these words, while they stand: None once another record of
    shipmill's or a trusted person's comment came after it, since either may say otherwise"""
    remarks = thread.remarks(thread.viewer)
    for post, remark in zip(reversed(thread.posts), reversed(remarks), strict=True):
        if not same_login(post.author.login, thread.viewer) or not carries(post.body):
            if trusted(post.author.association, post.author.login, post.author.bot):
                return None
            continue
        kind = None if remark.opening is None else remark.opening.kind
        if kind in REOPENS or kind == question_family.NOTE_KIND:
            return None
        if kind == question_family.RELAY_KIND:
            return post if _said(post.body, thread.ref.repo) == _said(marked(body), thread.ref.repo) else None
    return None


def open_question(thread: Thread, relay: Relay, maintainers: frozenset[str], rule: str) -> Refusal | None:
    """The refusal of a move whose relay would answer the item's open question"""
    found = asked(thread, maintainers)
    if found is None or found.settled:
        return None
    number = thread.ref.number
    said = f"#{number} has an open needs-decision question, which a relay here would answer; answer it first"
    fix = f"{cli_command()} decision answer {number} <option> --by {relay.by}"
    return Refusal(Code.OPEN_QUESTION, said, fix, rule=rule)


def make(
    hub: MoveHub, reads: MoveReads, maintainers: frozenset[str], thread: Thread, move: Move, posted: Post | None
) -> Effect[Recorded]:
    """Post the relay, unless an earlier run did, and make the steps after it that are left. A label the
    repo lacks is made before the relay, so one that can't be made leaves nothing written"""
    relay, body = move.relay, move.body(thread.ref.repo)
    if posted is None:
        _read_back(thread, move, body)
    steps = []
    if move.add is not None and move.add not in thread.labels:
        add = move.add
        lacks = not reads.has_label(add)
        if lacks and not relay.dry_run:
            hub.vet(body)
            reads.ensure_label(add)
        made = ", made first, since the repo has no such label" if lacks else ""
        steps.append(Step(f"label: add `{add}`{made}", lambda: hub.add_label(thread, add)))
    if move.remove is not None and move.remove in thread.labels:
        remove = move.remove
        steps.append(Step(f"label: remove `{remove}`", lambda: hub.remove_label(thread, remove)))
    if move.close and thread.open:
        steps.append(Step("close: as not planned", lambda: hub.close_issue(thread.ref, Closed.NOT_PLANNED)))
    label = NEEDS_DECISION if move.answers and _answered(thread, maintainers, posted) else None
    return record(hub, relay, thread, body, posted, label, steps)


def _answered(thread: Thread, maintainers: frozenset[str], posted: Post | None) -> bool:
    """Whether the relay answers the item's question, still open or answered by posted"""
    found = asked(thread, maintainers)
    return found is not None and (not found.settled or posted in found.after)


def _read_back(thread: Thread, move: Move, body: str) -> None:
    """Refuse a relay whose marker its readers wouldn't read as composed"""
    after = thread.as_posted(body)
    head = after.remarks(thread.viewer)[-1].opening
    read = None if head is None or head.kind != question_family.RELAY_KIND else question_family.of_relay(head)
    if (
        read is None
        or (read.by, read.refused, read.answer) != (move.relay.by, None, move.keys.get("answer"))
        or standing(after, body) is None
    ):
        said = f"#{thread.ref.number}'s readers wouldn't read the relay as this move; nothing was written"
        raise refuse(Code.NOT_READ_BACK, said)
