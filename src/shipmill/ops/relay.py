"""What every operation that records a maintainer's words as one comment shares: whose words, which
item, the rules on both, and the write that a second run never repeats"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.items.change import Change
from shipmill.domain.items.hub import Comments, ItemLabels, Threads
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import agent_marker, question_family
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Recorded, Writes
from shipmill.ops.refusal import Code, Next, Refusal

AGENT = "Claude Code"
OWN = "Their own answer: "


class RelayHub(Threads, Comments, ItemLabels, Protocol):
    """What a relay reaches GitHub through"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Relay:
    """Whose words a command records, by which agent and on which item"""

    command: str
    number: int
    by: str
    relayed_by: str = AGENT
    dry_run: bool = False


def one_line(command: str, flag: str, value: str | None, rule: str) -> Refusal | None:
    """The refusal of a flag that is empty or on several lines; None for a good one or one not given"""
    if value is None:
        return None
    if not value.strip():
        return Refusal(Code.BAD_ARGUMENTS, f"{command}'s --{flag} is empty; give the text on one line", rule=rule)
    if "\n" in value.strip() or "\r" in value.strip():
        said = f"{command}'s --{flag} holds several lines; its reader reads one, so give it on one"
        return Refusal(Code.BAD_ARGUMENTS, said, rule=rule)
    return None


def not_maintainer(by: str, maintainers: frozenset[str], why: str) -> Refusal | None:
    """The refusal of a `--by` the maintainer role, whose logins are in lower case, doesn't name"""
    if by.lower() in maintainers:
        return None
    names = ", ".join(sorted(maintainers)) or "nobody"
    said = f"--by {by} is not the maintainer (`{cli_command()} roles` gives {names}), and {why} (D-68)"
    return Refusal(Code.NOT_MAINTAINER, said, None, Next.MAINTAINER)


def relay_body(repo: str, keys: Mapping[str, object], prose: list[str], relayed_by: str) -> str:
    """A relay's comment: its marker, then the prose no reader reads, the agent that relayed it first"""
    return "\n".join([question_family.relay_pair(repo, **keys), "", f"Relayed by {relayed_by.strip()}.", *prose])


def recorded_words(body: str, repo: str) -> tuple[str, str, str | None, bool] | None:
    """Who decided, in what words, until what, and whether it accepts a self-found issue, as a relay
    or a decision note records it; None for neither"""
    note = question_family.note(body)
    if note is not None:
        return note.by, note.choice, note.until, note.accept
    relay = question_family.relay(body, repo)
    if relay is None:
        return None
    said = OWN if relay.own else f"Option {relay.option}. "
    prose = (line.removeprefix(said) for line in body.splitlines() if line.startswith(said))
    return relay.by, next(prose, relay.line or ""), None, False


def noted_already(
    texts: Sequence[tuple[str, str]],
    viewer: str,
    repo: str,
    by: str,
    words: str,
    until: str | None = None,
    accept: bool = False,
) -> int | None:
    """Which of an item's comments, each its author and body, already records these words by this
    person: shipmill's newest relay or note, when it stands after the last question; None when it
    says something else, since a decision taken again after another is a new one"""
    for index in range(len(texts) - 1, -1, -1):
        author, body = texts[index]
        if same_login(author, by) and not agent_marker.carries(body):
            return None  # they wrote since, and may have chosen otherwise
        if not same_login(author, viewer):
            continue
        if question_family.question(body) is not None:
            return None
        found = recorded_words(body, repo)
        if found is not None:
            who, said, wake, accepts = found
            same = (who.lower(), said.casefold(), wake, accepts) == (by.lower(), words.casefold(), until, accept)
            return index if same else None
    return None


@dataclass(frozen=True, slots=True)
class Step:
    """A write that follows the comment, and what a dry run says of it"""

    said: str
    make: Callable[[], Change]


def record(
    hub: RelayHub,
    relay: Relay,
    thread: Thread,
    body: str,
    posted: Post | None,
    label: str | None,
    steps: Sequence[Step] = (),
) -> Effect[Recorded]:
    """The writes of a relay: body posted on the thread, unless an earlier run left it as posted,
    label, None for none, taken off, and the steps in order. A dry run vets the text and names each"""
    drops = label is not None and label in thread.labels
    url = None if posted is None else posted.url
    if relay.dry_run:
        if posted is None:
            hub.vet(body)
        lines = [body if posted is None else f"already posted: {url}"]
        if label is not None:
            lines.append(f"{label}: {'comes off' if drops else 'not on the item'}")
        lines += [step.said for step in steps]
        result = Recorded(
            relay.command,
            item=thread.ref,
            comment=None,
            dry_run=True,
            label_removed=drops,
            already=posted is not None,
            lines=tuple(lines),
        )
        return Effect(result, NOTHING)
    with Writes() as writes:
        if posted is None:
            url = writes.made(hub.comment(thread.ref, body)).url
        if label is not None and drops:
            writes.made(hub.remove_label(thread, label))
        for step in steps:
            writes.made(step.make())
    result = Recorded(relay.command, item=thread.ref, comment=url, label_removed=drops, already=posted is not None)
    return Effect(result, writes.done)
