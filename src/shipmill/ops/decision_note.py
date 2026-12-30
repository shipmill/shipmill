"""`decision note`: the maintainer's choice on an item with no open question, recorded as the one
`decision-note` comment triage and intake read"""

from collections.abc import Mapping
from dataclasses import dataclass

from shipmill import cli_command
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.origin import GATE_ENV
from shipmill.domain.items.thread import Thread
from shipmill.domain.marks import question_family
from shipmill.ops.decision_answer import asked
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.refusal import Code, Next, Refusal, collect, refuse
from shipmill.ops.relay import Relay, RelayHub, not_maintainer, noted_already, one_line, record

RULE = "S-144-2"
ACCEPT_RULE = "S-144-8"
ACCEPTED = "build it"
"""The choice of a note given `--accept` and no text of its own"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Choice:
    """What the maintainer chose, the condition under which it may be looked at again, and whether it
    accepts a self-found issue (spec 165)"""

    relay: Relay
    text: str
    until: str | None = None
    accept: bool = False

    @property
    def said(self) -> question_family.Note:
        return question_family.Note(
            self.relay.by, self.text.strip(), None if self.until is None else self.until.strip(), self.accept
        )


def note(hub: RelayHub, maintainers: frozenset[str], given: Choice, environ: Mapping[str, str]) -> Effect[Recorded]:
    """Record the choice, unless the item's newest record already says it. environ is the session's, which
    tells one the gate started"""
    relay = given.relay
    thread = hub.thread(relay.number)
    collect(
        not_maintainer(relay.by, maintainers, "a decision note never records a choice anyone else made"),
        _open_question(thread, relay, maintainers),
        *(_unacceptable(thread, given, environ) if given.accept else ()),
        *(
            one_line(relay.command, flag, value, RULE)
            for flag, value in (("text", given.text), ("until", given.until), ("relayed-by", relay.relayed_by))
        ),
    )
    said = given.said
    body = note_body(said, relay.relayed_by)
    texts = [(post.author.login, post.body) for post in thread.posts]
    at = noted_already(texts, thread.viewer, thread.ref.repo, said.by, said.choice, said.until, said.accept)
    if at is None:
        _read_back(said, body, thread)
    return record(hub, relay, thread, body, None if at is None else thread.posts[at], None)


def note_body(said: question_family.Note, relayed_by: str) -> str:
    """A note's comment: its marker, then the agent that recorded it, which no reader reads"""
    keys: dict[str, object] = {"by": said.by, "choice": said.choice}
    if said.until is not None:
        keys["until"] = said.until
    if said.accept:
        keys["accept"] = True
    pair = question_family.pair(question_family.NOTE_KIND, **keys)
    return f"{pair}\n\nRecorded by {relayed_by.strip()}."


def _open_question(thread: Thread, relay: Relay, maintainers: frozenset[str]) -> Refusal | None:
    """The refusal of an item whose open question the choice answers"""
    found = asked(thread, maintainers)
    if found is None or found.settled:
        return None
    number = thread.ref.number
    said = f"#{number} carries an open needs-decision question, so the maintainer's choice answers it"
    fix = f"{cli_command()} decision answer {number} <option> --by {relay.by} (or --own <text>)"
    return Refusal(Code.OPEN_QUESTION, said, fix, rule=RULE)


def _unacceptable(thread: Thread, given: Choice, environ: Mapping[str, str]) -> list[Refusal | None]:
    """The refusals of a note that would free a self-found issue (S-144-8): one from a session the gate
    started, one on a pull request, which nothing of spec 165 holds, and one with a condition"""
    command, number = given.relay.command, thread.ref.number
    return [
        Refusal(
            Code.ACCEPT_IN_GATE,
            f"{command} --accept records the maintainer's own acceptance, and nobody gives one in a session the "
            f"gate started ({GATE_ENV}=1)",
            f"leave #{number} held; the maintainer accepts it in a session of their own",
            Next.MAINTAINER,
        )
        if environ.get(GATE_ENV) == "1"
        else None,
        Refusal(
            Code.NOT_THIS_KIND,
            f"#{number} is a pull request, and {command} --accept accepts a self-found issue",
            rule=ACCEPT_RULE,
        )
        if thread.kind is Kind.PULL
        else None,
        Refusal(
            Code.BAD_ARGUMENTS,
            f"{command} --accept takes no --until: an acceptance holds until a later note without --accept",
            rule=ACCEPT_RULE,
        )
        if given.until is not None
        else None,
    ]


def _read_back(said: question_family.Note, body: str, thread: Thread) -> None:
    """Refuse a comment its readers wouldn't read as this choice"""
    after = thread.as_posted(body)
    if question_family.note_of(after.remarks(thread.viewer)[-1].opening) != said:
        why = f"#{thread.ref.number}'s readers wouldn't read the note as this choice; nothing was written"
        raise refuse(Code.NOT_READ_BACK, why, rule="D-181")
