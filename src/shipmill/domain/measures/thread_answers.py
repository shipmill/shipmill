"""Who said what on an item's thread, as the retro, the merge gate and the CLI read it: whether a
comment's author is trusted (D-16, D-29, D-223), a needs-decision question's answers, a person's by
its reading (spec 160 section 3) or a maintainer's by the App's relay (D-68), and the questions that
still stand once a withdrawn one is left out (D-182). The nodes are GitHub's GraphQL comments,
oldest first"""

from collections.abc import Container, Iterator, Mapping, Sequence

from shipmill.domain import grammar
from shipmill.domain.items import answers, item_marks, readings
from shipmill.domain.items.answers import takes as takes
from shipmill.domain.marks import agent_marker, question_family, thread_marks
from shipmill.domain.marks.codec import Marker
from shipmill.domain.marks.question_family import is_question
from shipmill.domain.measures.measured import Node, trusted_by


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


def turns(
    comments: Sequence[Node], bots: frozenset[str], read: Mapping[int, Marker] | None = None
) -> list[answers.Turn]:
    """GitHub's comment nodes as the one rule for an answer reads them (`answers.Turn`), ``read`` the
    reading bound to each (readings_of)"""
    return [_turn(comment, bots, read or {}) for comment in comments]


def _turn(comment: Node, bots: frozenset[str], read: Mapping[int, Marker]) -> answers.Turn:
    body, found = str(comment.get("body") or ""), comment_id(comment)
    who, id_ = str((comment.get("author") or {}).get("login") or ""), None if found is None else int(found)
    app, mark = from_bot(comment, bots), question_family.opening(body)
    kind = None if mark is None else mark.kind
    if kind in (question_family.QUESTION_KIND, question_family.WITHDRAWN_KIND):
        if not trusted(comment, bots):
            return answers.Turn(who, id_)
        if kind == question_family.WITHDRAWN_KIND:
            return answers.Turn(who, id_, withdraws=True)
        asks = question_family.asked_for(body)
        return answers.Turn(who, id_, mark, own=own_question(comment, bots), app=app, asks=asks)
    if app:
        return answers.Turn(who, id_, relay=relay_of(comment, bots))
    of = comment.get("databaseId")
    reading = read.get(of) if type(of) is int else None
    # an agent's text by a person's login is no person's answer (D-62)
    person = readings.answers(reading) and bool(who) and not agent_marker.carries(body)
    says = person and trusted_by(comment.get("authorAssociation"), comment.get("author"))
    return answers.Turn(who, id_, reading=reading if says else None)


def readings_of(comments: Sequence[Node], bots: frozenset[str]) -> dict[int, Marker]:
    """Spec 160 section 3: the reading bound to each comment of a thread, by its databaseId, from
    the thread's readings comment by a --bot login (or, where shipmill writes as a person, a
    trusted author); a comment read without its databaseId has none. Read over the whole thread,
    before live drops a withdrawn question and what follows it"""
    named = sorted(bots, key=lambda b: (not b.endswith("[bot]"), b))
    nodes = [c for c in comments if type(c.get("databaseId")) is int]
    read = readings.node_each(nodes, item_marks.HOME, named[0] if named else None)
    return {int(node["databaseId"]): reading for node, reading in zip(nodes, read, strict=True) if reading}


def answers_at(
    later: Sequence[Node],
    bots: frozenset[str],
    maintainers: Container[str],
    question: str | None = None,
    *,
    read: Mapping[int, Marker],
) -> Iterator[tuple[int, str]]:
    """The answers to a question from the comments after it (`answers.replies`), each with its index
    in later and its option; question is the question comment's id (comment_id)"""
    asked = None if question is None else int(question)
    for reply in answers.replies(turns(later, bots, read), 0, asked, maintainers):
        yield reply.at, reply.option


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
    """The comments with each withdrawn question left out (D-182, #2737, `answers.standing`)"""
    return [comments[i] for i in answers.standing(turns(comments, bots))]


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


def answered_before(
    comments: Sequence[Node],
    asked: int,
    bots: frozenset[str],
    maintainers: Container[str],
    *,
    read: Mapping[int, Marker],
) -> int | None:
    """`answers.before` for the question at asked in comments (live's), while no answer follows it: the
    index of the earlier question whose answer the maintainer already gave to the same ask (D-182,
    #2737), or None"""
    said = turns(comments, bots, read)
    if answers.newest(said, asked, maintainers) is not None:
        return None
    found = answers.before(said, asked, maintainers)
    return None if found is None else found[0]
