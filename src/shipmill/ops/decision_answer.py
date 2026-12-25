"""`decision answer`: the maintainer's answer to an item's open question, recorded as the relay its
readers count, and `needs-decision` taken off"""

from dataclasses import dataclass
from enum import StrEnum

from shipmill import cli_command
from shipmill.domain.author import Association, Author
from shipmill.domain.grammar import OPTION, RECOMMENDED
from shipmill.domain.items import item_rules, readings
from shipmill.domain.items.item_text import opens_as, same_login, trusted
from shipmill.domain.items.label import NEEDS_DECISION
from shipmill.domain.items.label_registry import GOAL_PLAN
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.refusal import Code, Refusal, collect, refuse
from shipmill.ops.relay import OWN, Relay, RelayHub, not_maintainer, one_line, record, relay_body

RULE = "S-107-3"


class Basis(StrEnum):
    """Whether the user answered this item, a round of several, or by a standing approval (D-93)"""

    ITEM = "item"
    ROUND = "round"
    STANDING = "standing"


@dataclass(frozen=True, slots=True, kw_only=True)
class Answer:
    """The option taken, by its number as given, or the person's own words"""

    relay: Relay
    option: str | None = None
    own: str | None = None
    basis: Basis | None = None
    note: str | None = None

    @property
    def text(self) -> str:
        return f"{OWN}{(self.own or '').strip()}"


@dataclass(frozen=True, slots=True)
class Asked:
    """An item's newest standing question: its comment, what came after it, and whether anything
    there answers it or takes it back"""

    post: Post
    after: tuple[Post, ...]
    settled: bool

    def options(self) -> dict[int, str]:
        """The options the question lists, each name as listed"""
        found = {}
        for line in self.post.body.splitlines():
            listed = OPTION.match(line)
            if listed is not None:
                text = listed[2]
                found[int(listed[1])] = text.split(RECOMMENDED if RECOMMENDED in text else ": ", 1)[0].strip()
        return found


def asked(thread: Thread) -> Asked | None:
    """The newest question the App or a trusted person asked, each one taken back left out; None
    without one. The label is no part of it"""
    remarks, viewer = thread.remarks(), thread.viewer
    kept = item_rules.live_at(remarks, viewer)
    live = [remarks[i] for i in kept]
    at = item_rules.asked_at(live, viewer)
    at = item_rules.asked_at(live, None) if at is None else at
    if at is None:
        return None
    read = readings.remark_readings(remarks, viewer)
    settled = item_rules.remark_relay(live, viewer, at) is not None or any(
        item_rules.remark_replies(r, viewer, read)
        or (opens_as(r, question_family.WITHDRAWN_KIND) and trusted(r.author.login, r.author.association.value, viewer))
        for r in live[at + 1 :]
    )
    posts = [thread.posts[i] for i in kept[at:]]
    return Asked(posts[0], tuple(posts[1:]), settled)


def recorded(given: Answer, found: Asked, thread: Thread) -> Post | None:
    """The relay of this very answer, by the same person to the same question, that an earlier run or
    another session posted; None without one"""
    for post in reversed(found.after):
        ours = same_login(post.author.login, thread.viewer)
        said = question_family.relay(post.body, thread.ref.repo) if ours else None
        if said is None or said.refused is not None or said.by.lower() != given.relay.by.lower():
            continue
        if said.question not in (None, found.post.id):
            continue
        if given.own is None:
            same = str(said.option) == given.option
        else:
            same = said.own and given.text in post.body.splitlines()
        if same:
            return post
    return None


def answer(hub: RelayHub, maintainers: frozenset[str], given: Answer) -> Effect[Recorded]:
    """Record the answer and take `needs-decision` off. Run again, it finds the relay it posted and
    makes the step that is left, or none"""
    relay = given.relay
    thread = hub.thread(relay.number)
    found = asked(thread)
    posted = None if found is None else recorded(given, found, thread)
    options = {} if found is None else found.options()
    is_open = found is not None and (posted is not None or not found.settled)
    collect(
        not_maintainer(relay.by, maintainers, "no reader counts a relay naming anyone else"),
        None if is_open else no_question(thread, relay),
        _choice(given, options if is_open else None),
        *(
            one_line(relay.command, flag, value, RULE)
            for flag, value in (("own", given.own), ("note", given.note), ("relayed-by", relay.relayed_by))
        ),
    )
    assert found is not None  # no_question refused an item without one
    body = _body(given, found, options, thread)
    if posted is None:
        _read_back(given, body, thread)
    return record(hub, relay, thread, body, posted, NEEDS_DECISION)


def _choice(given: Answer, options: dict[int, str] | None) -> Refusal | None:
    """The refusal of an answer that is no one option or text; options is None where no question is
    open to list them"""
    if given.own is not None and given.option is not None:
        return Refusal(Code.BAD_ARGUMENTS, "decision answer takes an option's number or --own, not both")
    if given.own is not None:
        return None
    if given.option is None:
        return Refusal(Code.BAD_ARGUMENTS, "decision answer needs an option's number or --own")
    if options is None or given.option in map(str, options):
        return None
    listed = ", ".join(map(str, sorted(options))) or "none"
    said = f"the question lists no option {given.option} (its options: {listed}); give one it lists or --own"
    return Refusal(Code.NO_SUCH_OPTION, said)


def no_question(thread: Thread, relay: Relay) -> Refusal:
    """The refusal of an item with no open question, naming the command that does fit it"""
    number, command = thread.ref.number, cli_command()
    said = f"#{number} carries no open needs-decision question, so `decision answer` answers nothing"
    remarks = thread.remarks(thread.viewer)
    old = [str(r.id or r.at) for r in remarks if r.legacy and same_login(r.author.login, thread.viewer)]
    if old:
        said += (
            f" shipmill reads: comment {', '.join(old)} of shipmill's own is a legacy text, written by a shipmill"
            " older than its marker grammar (0.337.0), which every reader reads as nothing (D-199), so a"
            " question there isn't read; ask it again through this release"
        )
        fix = f'{command} decision ask {number} --to {relay.by} --question "<the question>"'
    elif GOAL_PLAN in thread.labels:
        fix = f"{command} goal-plan answer {number} accept|decline|hold|send-back --by {relay.by}"
        said += f"; it is labelled `{GOAL_PLAN}`, so answer its plan with `{fix}`"
    else:
        fix = f'{command} decision note {number} --by {relay.by} --text "<choice>"'
    return Refusal(Code.NO_OPEN_QUESTION, said, fix, rule=RULE)


def _body(given: Answer, found: Asked, options: dict[int, str], thread: Thread) -> str:
    keys: dict[str, object] = {"by": given.relay.by}
    if found.post.id is not None:
        keys["question"] = str(found.post.id)
    if given.option is None:
        keys["own"] = True
        prose = [given.text]
    else:
        option = int(given.option)
        keys["option"] = option
        prose = [f"Option {option}. {options[option]}"]
    if given.basis is not None:
        keys["basis"] = given.basis.value
    if given.note is not None:
        prose.append(f"Note: {given.note.strip()}")
    return relay_body(thread.ref.repo, keys, prose, given.relay.relayed_by)


def _read_back(given: Answer, body: str, thread: Thread) -> None:
    """Refuse a comment its own readers wouldn't count as this answer"""
    viewer = Author(thread.viewer, Association.NONE, thread.viewer.endswith("[bot]"))
    after = thread.with_post(Post(viewer, thread.after(), marked(body)))
    found = asked(after)
    if found is None or not found.settled or recorded(given, found, after) != after.posts[-1]:
        said = f"#{thread.ref.number}'s readers wouldn't count the relay as this answer; nothing was written"
        raise refuse(Code.NOT_READ_BACK, said)
