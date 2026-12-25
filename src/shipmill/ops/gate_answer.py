"""Whether the maintainer's answer on GitHub covers the head the merge gate judges (spec 055), and which
asks it lifts there. Whether a question is answered at all is `answers.answer`'s rule (S-171-46); this
adds the head: an answer is to the change the question named"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol

from shipmill.domain.gate.merge_verdict import Gate, GateError, moment
from shipmill.domain.items import answers, item_rules
from shipmill.domain.items.answers import Maintainers, Reply, Turn
from shipmill.domain.items.label import Labels
from shipmill.domain.marks import question_family
from shipmill.domain.measures import thread_answers
from shipmill.ops.gate_reason import Reason
from shipmill.ops.gate_thread import Issues, comments_of
from shipmill.ops.refusal import Code
from shipmill.ops.spec_approval import asks_approval

DIFFERS = "answered at {sha7}, and the change differs since"
NOT_RECOMMENDED = "the answer doesn't take the recommended option"
RELAY_NOT_COUNTED = "relay not counted: {reason}"  # a relay out of its grammar (D-93)
NO_HEAD = (
    "the question names no head: ask again with the `decision ask` command, which names it in the needs-decision "
    "marker's head key"
)
WAITS_ON_QUESTION = "#{issue} waits on its question"  # #1942
CARRIED = "answer carried over from {sha7}: only main's changes since"  # S-055-20, D-108
# S-122-1, D-136: an answer carried over main's change and pins moved to the base's plugin version
CARRIED_PINS = "answer carried over from {sha7}: only main's changes and pins moved to {version} since"
# S-122-10, D-140: an answer that doesn't cover the judged head still lifts a spec's asks there
SAME_ASKED = "answer carried over from {sha7}: the asked files' own change is the same"
# S-167-1, D-221: a scope answer lifts the files: line of a file its head touched once the judged
# head's independent review passes
REVIEWED_SCOPE = "answer carried over from {sha7}: no file beyond the answered ones, and the review of {head7} passed"
SCOPE = "scope"
ACCEPTED_SPEC = "accepted-spec"  # the spec of accepted work (spec 067)
APPROVAL_ZONES = (SCOPE, ACCEPTED_SPEC)

NO_BOT = "no --bot-login names who posts the decided comment, so none counts"
NOT_DECIDED = (
    "no decided comment of {bot} on record; post one with the `decision decide` command, which names the head in "
    "its decided marker's head key"
)
OTHER_ZONE = "the newest decided comment of {bot} is for the zone {zone}; post one for accepted-spec naming the head"
DECIDED_NO_HEAD = (
    "the decided comment names no head: post it again with the `decision decide` command, which names it in the "
    "decided marker's head key"
)
DECIDED_DIFFERS = "decided at {sha7}, and the change differs since; post a new decided comment naming the head"


class Coverage(Protocol):
    """What the judged head's change is against the change at an answered head"""

    @property
    def head(self) -> str:
        """The judged head, in full"""

    def same(self, answered: str) -> bool:
        """The pull request's own change is the same at both heads"""

    def carried(self, answered: str) -> str | None:
        """What changed between the heads is main's change alone (S-055-20), "", or main's and pins moved
        to the plugin version this gives (S-122-1); None for anything else"""

    def readable(self, answered: str) -> bool:
        """The checkout holds both heads"""

    def approved(self, answered: str, spec: str) -> bool:
        """The spec read approved at the answered head"""

    def same_spec(self, answered: str, spec: str) -> bool:
        """The spec's change is the same at both heads (D-81)"""


@dataclass(frozen=True)
class Answer:
    """What the maintainer's answer does at the judged head"""

    covered: bool  # it covers the judged head: the asks lift
    why: str | None = None  # the line saying why it doesn't, or that it was carried over (S-055-20)
    at_head: bool = False  # it covers the head by the head its question names or its same change
    named: str | None = None  # the head the question of an answer that counts names (S-085-14, D-131)
    pins: bool = False  # carried over pins moved to the plugin version: files compare pins aside (S-122-3)
    question: str = ""  # the answered question's body, whose zone line says what it asked (S-122-10)


@dataclass(frozen=True)
class Asked:
    """A thread's comments still standing (D-182), what each says, and its open question's place"""

    comments: Sequence[dict[str, Any]]
    said: Sequence[Turn]
    at: int | None
    whole: bool

    def created(self, at: int, what: str) -> Any:
        return moment(self.comments[at]["createdAt"], f"{what}'s createdAt")


def newest_question(comments: Sequence[dict[str, Any]], bots: frozenset[str]) -> int | None:
    """The place of the newest needs-decision question by a trusted author or a --bot login, or None"""
    return answers.open_question(thread_answers.turns(comments, bots), None)


def asked_in(node: dict[str, Any], where: str, bots: frozenset[str]) -> Asked:
    """The thread's newest question by a trusted author, a person's too"""
    comments, whole = comments_of(node, where)
    said = thread_answers.turns(comments, bots, thread_answers.readings_of(comments, bots))
    kept = answers.standing(said)
    turns = [said[i] for i in kept]
    return Asked([comments[i] for i in kept], turns, answers.open_question(turns, None), whole)


def bots_of(bot_login: str | None) -> frozenset[str]:
    return frozenset({bot_login}) if bot_login else frozenset()


def label_names(node: dict[str, Any], where: str) -> Labels:
    """An issue's labels, compared as GitHub compares them (spec 151): none for a node read without the
    field; any other shape stops the gate"""
    if "labels" not in node:
        return Labels()
    labels = node["labels"]
    nodes = labels.get("nodes") if isinstance(labels, dict) else None
    if not isinstance(nodes, list) or not all(
        isinstance(n, dict) and isinstance(n.get("name"), str) and n["name"] for n in nodes
    ):
        raise GateError(f"the labels of {where} are not {{nodes: [{{name}}]}}: {labels!r}")
    return Labels.of(n["name"] for n in nodes)


def named_threads(issues: Issues) -> list[tuple[int, dict[str, Any]]]:
    """The threads that are an issue's, by number"""
    return [(n, node) for n, node in sorted(issues.items()) if node is not None and node.get("__typename") == "Issue"]


def open_questions(issues: Issues, bot_login: str | None, maintainers: Maintainers) -> tuple[str, ...]:
    """A line for each issue the pull request names that carries the needs-decision label while its question
    has no answer (#1942): only the answer there, or the label coming off, lifts it. A thread cut off at 100
    comments with no question among them holds it too, since its question may be older"""
    found = []
    for n, node in named_threads(issues):
        if item_rules.DECISION_LABEL not in label_names(node, f"#{n}"):
            continue
        asked = asked_in(node, f"#{n}", bots_of(bot_login))
        if (not asked.whole) if asked.at is None else answers.answer(asked.said, asked.at, maintainers) is None:
            found.append(WAITS_ON_QUESTION.format(issue=n))
    return tuple(found)


def issue_question(issues: Issues, bots: frozenset[str]) -> Asked | None:
    """The newest question on an issue the pull request names; None without one"""
    newest: Asked | None = None
    for n, node in named_threads(issues):
        asked = asked_in(node, f"#{n}", bots)
        if asked.at is None:
            continue
        at = asked.created(asked.at, f"a comment of #{n}")
        if newest is None or newest.at is None or at > newest.created(newest.at, "a question"):
            newest = asked
    return newest


def acceptance(
    number: int,
    thread: dict[str, Any],
    issues: Issues,
    bot_login: str | None,
    maintainers: Maintainers,
    change: Coverage,
) -> Answer:
    """What the maintainer's answer does at the judged head: the answer to the newest question on the pull
    request, else, for a pull request a trusted author opened, on an issue it names. A question that repeats
    one answered before is judged by that answer when it covers the head, else stays open (D-182, #2737)"""
    bots = bots_of(bot_login)
    asked: Asked | None = asked_in(thread, f"#{number}", bots)
    opened = None
    if asked is None or asked.at is None:
        # its own question may be older than the comments read; and anyone may write `Fixes #N` in a body,
        # so an outsider's pull request asks its own
        if (asked is not None and not asked.whole) or not thread_answers.trusted(thread, bots):
            return Answer(False)
        asked = issue_question(issues, bots)
        if asked is None or asked.at is None:
            return Answer(False)
        opened = moment(thread.get("createdAt"), f"#{number}'s createdAt")
    given = answers.newest(asked.said, asked.at, maintainers)
    if given is not None:
        return answer_to(number, asked, asked.at, given, opened, change)
    before = answers.before(asked.said, asked.at, maintainers)
    if before is None:
        return Answer(False)
    earlier = answer_to(number, asked, *before, opened, change)
    return earlier if earlier.covered else Answer(False)


def answer_to(number: int, asked: Asked, at: int, given: Reply, opened: Any, change: Coverage) -> Answer:
    """What an answer to the question at ``at`` does at the judged head. ``opened`` is when the pull request
    opened, for a question on an issue: an answer given there before covers every head"""
    if given.refused is not None:  # S-160-24
        return Answer(False, Reason(Code.RELAY_UNCOUNTED, RELAY_NOT_COUNTED.format(reason=given.refused)))
    if not answers.takes(given.option):
        return Answer(False, Reason(Code.ANSWER_NOT_RECOMMENDED, NOT_RECOMMENDED))
    question = str(asked.comments[at]["body"])
    # S-055-5: only the marker's full head names what was answered: a commit's date is its author's to
    # set, and a commit sharing a 7-hex prefix can be made to order
    answered = question_family.head(question)
    if opened is not None and asked.created(given.at, f"the answer on #{number}") < opened:
        # every head for the other asks, and a files: line by the head the question names (S-085-14, D-131)
        return Answer(True, None, answered is not None and covers(answered, change), answered)
    if answered is None:
        return Answer(False, Reason(Code.QUESTION_NO_HEAD, NO_HEAD))
    if covers(answered, change):
        return Answer(True, None, True, answered)
    pins = change.carried(answered)
    if pins == "":
        return Answer(True, CARRIED.format(sha7=answered[:7]), False, answered)
    if pins is not None:
        return Answer(True, CARRIED_PINS.format(sha7=answered[:7], version=pins), False, answered, True)
    differs = Reason(Code.ANSWER_DIFFERS, DIFFERS.format(sha7=answered[:7]))
    return Answer(False, differs, False, answered, question=question)


def covers(answered: str, change: Coverage) -> bool:
    return answered == change.head or change.same(answered)


def spec_asks_lifted(
    judged: Gate, specs: Iterable[str], answered: str, question: str, change: Coverage, edit_ask: Callable[[str], str]
) -> Gate:
    """The judged head's asks less each one about a spec whose change is the same at the answered head
    (S-122-10, D-140): a scope or accepted-spec ask for a spec that becomes approved, when it read approved
    there too and the question asked in one of those zones, and an approved spec's edit (``edit_ask`` words it)"""
    if not change.readable(answered):
        return judged
    changed = tuple(specs)
    zoned = question_family.zone(question) in APPROVAL_ZONES

    def lifted(ask: str) -> bool:
        zone, _, reason = ask.partition(": ")
        spec = next((path for path in changed if asks_approval(reason, path)), None)
        if spec is None or zone not in APPROVAL_ZONES or not zoned:
            return False
        return change.approved(answered, spec) and change.same_spec(answered, spec)

    def edit_lifted(ask: str) -> bool:
        spec = next((path for path in changed if ask == edit_ask(path)), None)
        return spec is not None and change.same_spec(answered, spec)

    return replace(
        judged,
        asks=tuple(ask for ask in judged.asks if not lifted(ask)),
        spec_asks=tuple(ask for ask in judged.spec_asks if not edit_lifted(ask)),
    )


def decided(number: int, thread: dict[str, Any], bot_login: str | None, change: Coverage) -> str | None:
    """Why the spec of accepted work at notify isn't decided at the judged head (spec 067), or None when it
    is: the App's newest decided comment is for that zone and names a head whose change is the judged one's.
    Anyone else's counts for nothing, the maintainer's too, who approves by an answer (D-49)"""
    if not bot_login:
        return NO_BOT
    comments, _ = comments_of(thread, f"#{number}")
    mine = [c["body"] for c in comments if bot_login.lower() in thread_answers.login_names(c.get("author"))]
    marked = [found for body in mine if (found := question_family.decided(body)) is not None]
    if not marked:
        return NOT_DECIDED.format(bot=bot_login)
    newest = marked[-1]
    if newest.zone != ACCEPTED_SPEC:
        return OTHER_ZONE.format(bot=bot_login, zone=newest.zone)
    if newest.head is None:
        return DECIDED_NO_HEAD
    return None if covers(newest.head, change) else DECIDED_DIFFERS.format(sha7=newest.head[:7])


def undecided(why: str) -> Reason:
    """The ask of a spec `decided` finds not decided"""
    return Reason(Code.ACCEPTED_SPEC_UNDECIDED, f"{ACCEPTED_SPEC}: {why}")
