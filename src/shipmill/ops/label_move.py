"""When the `needs-decision` label goes on an item and comes off it, for a write that moves labels: on
only under a question that waits, which on a pull request names its head, and off only once something
answers that question or takes it back (#1312, #1331, #1484)"""

from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.answers import Turn, open_question
from shipmill.domain.items.item_rules import RELAY_NOT_COUNTED, remark_turns
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import NEEDS_DECISION, LabelName
from shipmill.domain.items.text_write import TextWrite
from shipmill.domain.items.thread import Thread
from shipmill.domain.marks import question_family
from shipmill.domain.marks.codec import Token
from shipmill.domain.reference import ItemRef

WITHDRAWN = question_family.pair(question_family.WITHDRAWN_KIND)
ASKERS = "the App or an OWNER, MEMBER, or COLLABORATOR"


class LabelHub(Protocol):
    @property
    def app(self) -> bool:
        """Whether the App writes here"""
        ...

    def login(self) -> str:
        """The login the write goes out as"""
        ...

    def thread(self, ref: ItemRef) -> Thread: ...

    def head(self, ref: ItemRef) -> str:
        """A pull request's head commit in full"""
        ...


def held(hub: LabelHub, write: TextWrite, hand: bool) -> None:
    """Refuse a write that moves the label against its item's thread. An operation's own `gh api` write
    is its to check"""
    label, moved = LabelName(NEEDS_DECISION), write.labels
    if moved is None or (not hand and write.what.startswith("gh api")):
        return
    if moved.unread:
        raise ShipmillError(
            f"{write.what} with --input is refused: shipmill gh reads the item's question before {NEEDS_DECISION} "
            "moves (#1312), and can't tell the labels from --input; pass them with -f 'labels[]=<name>' instead"
        )
    if not moved.whole and label not in (*moved.adds, *moved.removes):
        return
    ref = write.one(f"the item's {NEEDS_DECISION} question")
    thread = hub.thread(ref)
    carries = label in thread.labels
    adds = label in moved.adds and not (moved.whole and carries)
    removes = label in moved.removes or (moved.whole and carries and label not in moved.adds)
    turns = remark_turns(thread.remarks(), hub.login())
    asked = open_question(turns, hub.login())
    asked = open_question(turns, None) if asked is None else asked
    found = []
    if adds:
        why = _adding(turns, asked, ref)
        if why is None and asked is not None and thread.kind is Kind.PULL:
            why = _head(turns[asked], hub.head(ref), ref)
        found += [] if why is None else [f"{write.what} {ref.number} --add-label {label} is refused: {why}"]
    if removes:
        why = _removing(turns, asked, ref)
        found += [] if why is None else [f"{write.what} {ref.number} --remove-label {label} is refused: {why}"]
    if found:
        raise ShipmillError("\n".join(found))


def _adding(turns: list[Turn], asked: int | None, ref: ItemRef) -> str | None:
    ask = (
        f"with `{cli_command()} decision ask {ref.number} --to <login> --question ... --option ... --zone <id>`, "
        "which posts it and adds the label (spec 150)"
    )
    if asked is None:
        return (
            f"{ref} carries no needs-decision question by {ASKERS}, so the label would park it with nothing to answer "
            f"(D-21). Post the question first, {ask}"
        )
    after = turns[asked + 1 :]
    if any(turn.reading for turn in after):
        found = "a person's reply"
    elif any(turn.relay for turn in after):
        found = "a relay"
    elif any(turn.withdraws for turn in after):
        found = "a withdrawn marker"
    else:
        return None
    return (
        f"after {ref}'s newest needs-decision question, {found} came, so the label would park it on a question already "
        "answered or taken back (D-21). Post a new question first, after a relay that isn't counted with "
        "`--relay-refused <reason>`, which writes its relay-refused marker and `Relay not counted` line "
        f"(needs-decision.md, The relay marker, D-93), {ask}"
    )


def _removing(turns: list[Turn], asked: int | None, ref: ItemRef) -> str | None:
    if asked is None:
        return (
            f"{ref} carries no needs-decision question by {ASKERS}, so a person labelled it by hand to park it, and "
            "only that person takes the label off, by hand (github-issue-triage's needs-decision.md, While it waits)"
        )
    after = turns[asked + 1 :]
    relay = next((turn.relay for turn in reversed(after) if turn.relay is not None), None)
    if any(turn.reading or turn.withdraws for turn in after) or (relay is not None and relay.refused is None):
        return None
    reason = None if relay is None else RELAY_NOT_COUNTED.format(reason=relay.refused)
    found = "nothing answers it" if reason is None else f"its relay isn't counted ({reason}, D-93)"
    return (
        f"after {ref}'s newest needs-decision question, "
        f"{found}. The label comes "
        "off after one of: a reply by an OWNER, MEMBER, or COLLABORATOR without the agent marker; the relay of an "
        f"answer given in the session, recorded with `{cli_command()} decision answer <n> <option> --by <login>` (or "
        "`--own <text>`), which writes its relay marker (spec 143), never by hand; or, to take the question back, a "
        f"comment by the App that opens with the withdrawn pair, `{WITHDRAWN.replace(chr(10), ' / ')}`, saying why"
    )


def _head(question: Turn, head: str, ref: ItemRef) -> str | None:
    named = None if question.question is None else question.question.values.get("head")
    text = named.text if isinstance(named, Token) else None
    if text == head:
        return None
    found = "names no head" if text is None else f"names {text}, not its head"
    return (
        f"{ref} is a pull request, and its newest needs-decision question {found}, so pr_gate.py would discard the "
        f"answer (S-055-5). Ask again with `{cli_command()} decision ask {ref.number} ...`, which names {head} in its "
        "needs-decision marker's `head` key and adds the label (spec 150)"
    )
