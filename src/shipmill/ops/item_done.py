"""`item done` (#3876): a person's done report on their item, said in a session, recorded as the `done` pair
every reader of a done report counts from the App alone (D-62), so the item reads VERIFY_DUE"""

from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.items.item_text import label_roles, opens_as, same_login, trusted
from shipmill.domain.items.texts import TextReads
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import thread_marks
from shipmill.domain.marks.agent_marker import carries
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.refusal import Code, Next, Refusal, collect
from shipmill.ops.relay import Relay, RelayHub, one_line, record

RULE = "D-62"


class DoneHub(RelayHub, TextReads, Protocol):
    """What `item done` reaches GitHub through: a relay's hub, and the item's assignees"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Done:
    """Whose done report, on which item, and a note no reader reads"""

    relay: Relay
    note: str | None = None


def done(hub: DoneHub, maintainers: frozenset[str], given: Done) -> Effect[Recorded]:
    """Post the done report on the person's item. Run again, it finds the report it posted after the newest
    hand-off and posts nothing"""
    relay = given.relay
    thread = hub.thread(relay.number)
    handed = newest_handoff(thread)
    person = bool(label_roles(thread.labels))
    people = hub.texts(relay.number).assignees if person else ()
    collect(
        None if thread.open else Refusal(Code.ITEM_CLOSED, f"#{relay.number} is closed, so no step on it waits"),
        None if person else not_persons(thread),
        None if not person or handed is not None else no_handoff(thread),
        not_reporter(relay.by, people, maintainers, thread.viewer) if person else None,
        *(
            one_line(relay.command, flag, value, RULE)
            for flag, value in (("note", given.note), ("relayed-by", relay.relayed_by))
        ),
    )
    assert handed is not None  # no_handoff refused an item without one
    posted = reported(thread, relay.by, handed)
    return record(hub, relay, thread, body(given), posted, None)


def body(given: Done) -> str:
    """The comment: the pair, then the prose no reader reads, the agent that relayed it first"""
    prose = [f"Relayed by {given.relay.relayed_by.strip()}."]
    if given.note is not None:
        prose.append(f"Note: {given.note.strip()}")
    return "\n".join([thread_marks.done_pair(given.relay.by), "", *prose])


def newest_handoff(thread: Thread) -> int | None:
    """The place among the thread's comments of its newest hand-off by a trusted author (D-16), as the
    person's item reads it; None without one"""
    remarks = thread.remarks()
    found = [
        i
        for i, r in enumerate(remarks)
        if opens_as(r, thread_marks.HANDOFF) and trusted(r.author.login, r.author.association.value, thread.viewer)
    ]
    return found[-1] if found else None


def reported(thread: Thread, by: str, handed: int) -> Post | None:
    """The done report by the same person that an earlier run posted after the newest hand-off; None
    without one"""
    for post in thread.posts[handed + 1 :]:
        ours = same_login(post.author.login, thread.viewer) and carries(post.body)
        relayed = thread_marks.done_by(post.body) if ours else None
        if relayed is not None and same_login(relayed, by):
            return post
    return None


def not_persons(thread: Thread) -> Refusal:
    said = (
        f"#{thread.ref.number} is no person's item (no `human` or `role:<name>` label), so no reader reads a done "
        "report on it; an agent's item is done when its pull request merges"
    )
    return Refusal(Code.NOT_THIS_KIND, said, rule="S-017-12")


def no_handoff(thread: Thread) -> Refusal:
    said = (
        f"#{thread.ref.number} has no hand-off to answer, so a done report on it reads as nothing (it reads "
        "HANDOFF_DUE); post the hand-off first"
    )
    return Refusal(Code.NOT_THIS_KIND, said, rule="S-017-12")


def not_reporter(by: str, people: tuple[str, ...], maintainers: frozenset[str], viewer: str) -> Refusal | None:
    """The refusal of a `--by` that is none of the item's assignees, the maintainer, or the App itself (for
    the steps merged pull requests did); None for one that is"""
    if any(same_login(by, p) for p in (*people, *maintainers, viewer)):
        return None
    named = ", ".join([*people, *sorted(maintainers)]) or "nobody"
    said = (
        f"--by {by} is neither an assignee of the item nor the maintainer ({named}), and a done report counts "
        "from them alone (spec 017, D-16)"
    )
    return Refusal(Code.NOT_MAINTAINER, said, None, Next.MAINTAINER)
