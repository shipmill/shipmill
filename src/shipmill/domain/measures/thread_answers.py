"""Who said what on an item's thread, as the retro, the merge gate and the CLI read it: whether a
comment's author is trusted (D-16, D-29, D-223), a needs-decision question's answers, a person's by
its reading (spec 160 section 3) or a maintainer's by the App's relay (D-68), and the questions that
still stand once a withdrawn one is left out (D-182). The nodes are GitHub's GraphQL comments,
oldest first"""

from collections.abc import Container, Iterator, Mapping, Sequence

from shipmill.domain import grammar
from shipmill.domain.items import item_marks, readings
from shipmill.domain.marks import agent_marker, question_family, thread_marks
from shipmill.domain.marks.codec import CommentRef, Marker
from shipmill.domain.marks.question_family import is_question
from shipmill.domain.measures.measured import Node, trusted_by

ASKED_FOR = "Asked for:"
"""A question's line naming an ask the gate holds the pull request on"""


def login_names(author: Node | None) -> set[str]:
    """An author's login as GraphQL and REST spell it, a Bot's with and without "[bot]", lowercase"""
    if not author or not author.get("login"):
        return set()
    name = str(author["login"]).lower()
    return {name, name + "[bot]"} if author.get("__typename") == "Bot" else {name}


def trusted(comment: Node, bots: frozenset[str]) -> bool:
    """D-29's rule: an OWNER, MEMBER, or COLLABORATOR, or a --bot login; D-223: or a person with
    write access whose association reads NONE or CONTRIBUTOR"""
    if from_bot(comment, bots):
        return True
    return trusted_by(comment.get("authorAssociation"), comment.get("author"))


def from_bot(node: Node, bots: frozenset[str]) -> bool:
    """Whether a --bot login wrote the comment or the review"""
    return bool(login_names(node.get("author")) & {b.lower() for b in bots})


def marker(body: str) -> tuple[str, str, bool] | None:
    """The kind of decision marker a comment carries (decided, vetoes, or asks), its zone, and
    whether its needs-decision marker states answer=recommended; None for any other comment"""
    decided = question_family.decided(body)
    if decided is not None:
        return "decided", decided.zone, False
    handled = thread_marks.veto_handled(body)
    if handled is not None:
        return "vetoes", handled, False
    zone = question_family.zone(body)
    if zone is not None:
        return "asks", zone, question_family.stated_answer(body) == "recommended"
    return None


def comment_id(comment: Node) -> str | None:
    """The id of a comment as the end of its url names it (`#issuecomment-<id>`, #2625); None
    for a comment read without its url"""
    url = comment.get("url")
    found = grammar.COMMENT_URL.search(url) if isinstance(url, str) else None
    return None if found is None else found.group(1)


def relay_of(comment: Node, bots: frozenset[str]) -> question_family.Relay | None:
    """The relay marker a comment by a --bot login opens with (spec 160 section 2), None for any
    other comment; a question's relay names no item, so the family's repo reads it"""
    if not from_bot(comment, bots):
        return None
    return question_family.relay(str(comment.get("body") or ""), question_family.REPO)


def relay_refused(comment: Node, bots: frozenset[str]) -> str | None:
    """S-160-24: why a --bot login's relay isn't counted (D-93), its marker's refused=, or None
    when it counts or the comment is no relay"""
    found = relay_of(comment, bots)
    return None if found is None else found.refused


def relayed_answer(
    comment: Node, bots: frozenset[str], maintainers: Container[str], question: str | None = None
) -> str | None:
    """D-68, D-70, spec 160 section 2: from a comment by a --bot login that opens with a relay
    marker whose by= is a maintainer (the lowercased login in maintainers, asked only for a
    relay: pr_gate.py's reads GitHub then, spec 055), the option it takes, its number (option=),
    or "" for none: the person's own answer (own=yes), a relay not counted (refused=, D-93), or
    one with no option; None for any other comment, and, with question the id of the question
    comment, for a relay whose question= names another comment (#2625): a relay without it, or a
    question whose id wasn't read, reads as before"""
    relay = relay_of(comment, bots)
    if relay is None or relay.by.lower() not in maintainers:
        return None
    if question is not None and relay.question is not None and str(relay.question) != question:
        return None
    return "" if relay.refused is not None or relay.option is None else str(relay.option)


def takes(said: str) -> bool:
    """Spec 160 section 4: whether an answer, as answers_at gives it, takes the question's
    recommended option: `shipmill decision ask` writes the recommended option first (S-055-19), so
    option 1, a relay's option=1 or a reading's `question= option=1`, is the recommended one, any
    other is `other`, and own=yes or a relay not counted ("") takes none. No question's text is
    read"""
    return said == "1"


def readings_of(comments: Sequence[Node], bots: frozenset[str]) -> dict[int, Marker]:
    """Spec 160 section 3: the reading bound to each comment of a thread, by its databaseId, from
    the thread's readings comment by a --bot login (or, where shipmill writes as a person, a
    trusted author); a comment read without its databaseId has none. Read over the whole thread,
    before live drops a withdrawn question and what follows it"""
    named = sorted(bots, key=lambda b: (not b.endswith("[bot]"), b))
    nodes = [c for c in comments if type(c.get("databaseId")) is int]
    read = readings.node_each(nodes, item_marks.HOME, named[0] if named else None)
    return {int(node["databaseId"]): reading for node, reading in zip(nodes, read, strict=True) if reading}


def person_answer(comment: Node, read: Mapping[int, Marker], question: str | None) -> str | None:
    """A person's direct answer to a question (S-055-8) as its reading records it (spec 160 section
    3): its `option=`, "" for its own answer (`own=yes`), None with no reading of an answer, or,
    with question the id of the question comment, one whose `question=` names another comment
    (#2625). A typed reply no reading covers answers nothing"""
    found = comment.get("databaseId")
    reading = read.get(found) if type(found) is int else None
    named = None if reading is None else reading.values.get("question")
    if question is not None and isinstance(named, CommentRef) and str(named.id) != question:
        return None
    return readings.option(reading)


def answers_at(
    later: Sequence[Node],
    bots: frozenset[str],
    maintainers: Container[str],
    question: str | None = None,
    *,
    read: Mapping[int, Marker],
) -> Iterator[tuple[int, str]]:
    """The answers to a question from the comments after it, oldest first, up to a newer trusted
    question, each with its index in later and its option as relayed_answer gives one: a person's
    reply (an OWNER, MEMBER, or COLLABORATOR, readable, without the needs-decision marker or the
    agent marker, D-62) by the reading bound to it in read (readings_of, person_answer); or a
    maintainer's relay, as relayed_answer reads it. One naming another comment than question (the
    question comment's id, comment_id) is skipped (#2625)"""
    for i, comment in enumerate(later):
        body = comment.get("body") or ""
        if is_question(body) and trusted(comment, bots):
            return
        relayed = relayed_answer(comment, bots, maintainers, question)
        if relayed is not None:
            yield i, relayed
            continue
        logins = login_names(comment.get("author"))
        person = bool(logins) and not logins & {b.lower() for b in bots}
        if (
            person
            and not agent_marker.carries(body)
            and trusted_by(comment.get("authorAssociation"), comment.get("author"))
        ):
            said = person_answer(comment, read, question)
            if said is not None:
                yield i, said


def answer_at(
    later: Sequence[Node],
    bots: frozenset[str],
    maintainers: Container[str],
    question: str | None = None,
    *,
    read: Mapping[int, Marker],
) -> tuple[int, str] | None:
    """The first of answers_at, the answer the retro counts (S-030-18); None while there is none"""
    return next(answers_at(later, bots, maintainers, question, read=read), None)


def newest_answer_at(
    later: Sequence[Node],
    bots: frozenset[str],
    maintainers: Container[str],
    question: str | None = None,
    *,
    read: Mapping[int, Marker],
) -> tuple[int, str] | None:
    """The newest of answers_at, the answer pr_gate.py's acceptance judges (D-89, S-055-5): a
    later trusted reply replaces an earlier one, a relay naming another comment than question
    replacing nothing (#2625); None while there is none"""
    found = None
    for answer in answers_at(later, bots, maintainers, question, read=read):
        found = answer
    return found


def live(comments: Sequence[Node], bots: frozenset[str]) -> list[Node]:
    """The comments with each withdrawn question left out (D-182, #2737): a trusted comment
    carrying the withdrawn marker (question_family.withdrawn) takes back the newest trusted
    question before it that no other withdrawn marker took back, and that question, what came
    after it, and the marker go, so every reader of the open question skips it alike. A marker
    with no question before it takes back nothing and stays"""
    kept: list[Node] = []
    asked: list[int] = []  # the indexes in kept of the trusted questions still standing
    for comment in comments:
        body = str(comment.get("body") or "")
        if question_family.withdrawn(body) and trusted(comment, bots) and asked:
            del kept[asked.pop() :]
            continue
        if is_question(body) and trusted(comment, bots):
            asked.append(len(kept))
        kept.append(comment)
    return kept


def asked_for(question: str) -> frozenset[str]:
    """The asks a question names on its `Asked for: <ask>` lines (needs-decision.md, Asking)"""
    return frozenset(
        line.strip()[len(ASKED_FOR) :].strip() for line in question.splitlines() if line.strip().startswith(ASKED_FOR)
    )


def own_question(comment: Node, bots: frozenset[str]) -> bool:
    """D-62: a needs-decision question shipmill wrote, whose `Asked for:` lines repeats reads: the
    needs-decision pair opens it on a signed text (the codec's check), and where a --bot-login
    names the App, the App wrote it; without one, a trusted author (D-29), since the marker is a
    public line anyone can paste and shipmill writing as the person posts as one"""
    if not is_question(str(comment.get("body") or "")):
        return False
    if not bots:
        return trusted(comment, bots)
    return from_bot(comment, bots)


def repeats(newer: str, older: str) -> bool:
    """Whether the question newer asks again what older asked (D-182, #2737): both name the same
    zone in their needs-decision marker, and either newer names its asks on `Asked for:` lines and
    older names each of them too, or newer names none and both name the same head in it (the
    gate's asks at one head are one set). A question naming no ask on an issue, which names no
    head, is never a repeat, since a zone holds many asks"""
    zone = question_family.zone(newer)
    if zone is None or zone != question_family.zone(older):
        return False
    asks = asked_for(newer)
    if asks:
        return asks <= asked_for(older)
    head = question_family.head(newer)
    return head is not None and head == question_family.head(older)


def answered_before(
    comments: Sequence[Node],
    asked: int,
    bots: frozenset[str],
    maintainers: Container[str],
    *,
    read: Mapping[int, Marker],
) -> int | None:
    """For the question at asked in comments (live's), while no answer follows it, the index of the
    newest trusted question before it that it repeats and whose newest answer (newest_answer_at, a
    relay naming another comment skipped) takes that question's recommended option: the answer the
    maintainer already gave to the same ask (D-182, #2737). The look stops at the first question
    it doesn't repeat, so an answer to another ask never stands for it, and at the first repeat
    with an answer, so the maintainer's newest answer to the ask decides. None when an answer follows
    asked, or no such question stands before it; a relay not counted (relay_refused) counts as
    none"""
    if newest_answer_at(comments[asked + 1 :], bots, maintainers, comment_id(comments[asked]), read=read) is not None:
        return None
    if not own_question(comments[asked], bots):
        return None  # its `Asked for:` lines are shipmill's own words only on shipmill's own question
    newer = str(comments[asked]["body"])
    for i in range(asked - 1, -1, -1):
        older = str(comments[i]["body"])
        if not own_question(comments[i], bots):
            continue
        if not repeats(newer, older):
            return None  # another ask stands between: its answer is that question's, not this one's
        later = comments[i + 1 : asked]
        found = newest_answer_at(later, bots, maintainers, comment_id(comments[i]), read=read)
        if found is None:
            continue
        reply = later[found[0]]
        if relay_refused(reply, bots) is not None:
            return None  # its newest answer isn't counted: the ask stands open, not an older answer
        return i if takes(found[1]) else None  # the newest answer to the ask decides
    return None
