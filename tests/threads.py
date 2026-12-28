"""The thread kinds' comments as shipmill writes them, for tests (spec 160 part 3d): status,
handoff, verified, still-waits, close-confirmed, check (failed, waiting, after), veto-handled,
waits-on and reverted. A text a command composes comes from that command's composer
(`status_comment.status_text` for `shipmill progress` and `--status`, `ops.link.hold_text` for `shipmill wait`,
`command_marks.reverted_pair` for `shipmill revert open`); every other text follows the skills' templates
(comments.md, needs-decision.md), which a session posts through `shipmill gh`, opening with the
pair `shipmill marker render` prints (`thread_marks`), the text under it.

Each text is marked as it is posted, so a reader counts it (D-62); `signed=False` leaves the agent
marker off, for a fixture whose author the fake sets or a person's hand-typed text. A test whose
subject is the wording itself (a reader's edge cases, a malformed or hand-edited line) keeps its
own text"""

import datetime as dt
import re
from collections.abc import Container, Mapping, Sequence
from typing import Any

from shipmill.domain.author import Author
from shipmill.domain.items import command_marks, item_marks, item_rules, item_text, readings
from shipmill.domain.items.command_marks import RevertMark
from shipmill.domain.items.item import Remark, TextFacts
from shipmill.domain.items.status_comment import status_text
from shipmill.domain.marks import thread_marks
from shipmill.domain.marks.agent_marker import PAIR, carries, marked
from shipmill.domain.marks.codec import READ_KIND, READ_VERSION, CommentRef, Marker
from shipmill.domain.marks.thread_marks import CheckKind, CheckMark, HandOffMark
from shipmill.domain.measures import thread_answers
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.ops.link import hold_text

from . import pairs

WHEN = "2026-11-24 10:15"  # a status comment's `Updated` time, UTC
REPO = "acme/web"  # the item's repo a hand-off's waits are read against, unless a test names its own
BODY_CREATED = "2026-01-01T00:00:00Z"  # a body read_body reads, when its node gives no createdAt
REPLY = "Reply `done` here when it's finished, or close the issue."


def _thread(head: str, text: str | None, signed: bool) -> str:
    body = head if text is None else f"{head}\n{text}"
    return marked(body) if signed else body


def _signed(body: str, signed: bool) -> str:
    """A composer's marked body, or the text it marks when not signed"""
    suffix = f"\n\n{PAIR}"
    assert body.endswith(suffix), body
    return body if signed else body.removesuffix(suffix)


def status(text: str, when: str = WHEN) -> str:
    """The status comment as `shipmill progress` and `shipmill gh ... --status` write it
    (`status_comment.status_text`): the status marker, `Updated <when> UTC`, a blank line, the text, marked"""
    now = dt.datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=dt.UTC)
    return marked(status_text(text, now))


def quote(*lines: str) -> str:
    """Lines quoted as a hand-off quotes the issue's steps: `> line` each, ending with a newline"""
    return "".join(f"> {line}\n" for line in lines)


def handoff(
    text: str | None = None,
    *,
    step: str | None = None,
    waits: Sequence[str] = (),
    check: bool = False,
    repo: str = REPO,
    signed: bool = True,
) -> str:
    """A hand-off (comments.md, A person's item): its pair, naming the step it hands over, the
    items the step waits on (each `#N` of repo or `owner/name#N`) and whether it carries a check,
    then text"""
    mark = HandOffMark(step, tuple(ItemRef.parse(w, home=repo) for w in waits), check)
    return _thread(pairs.handoff_pair(mark, repo), text, signed)


def your_turn(
    who: str,
    opening: str,
    steps: Sequence[str],
    *,
    check: str | None = None,
    reply: str = REPLY,
    waits: Sequence[str] = (),
    repo: str = REPO,
    signed: bool = True,
) -> str:
    """comments.md's HANDOFF_DUE hand-off: its pair naming the steps joined by `; ` as its step,
    the items the step waits on, and check=yes with a check; then `<who>, it's your turn:
    <opening>.`, the steps quoted under `What to do, from this issue:`, the check quoted under
    `When it's done, this must hold:` when given, then the reply line"""
    text = f"{who}, it's your turn: {opening}.\n\nWhat to do, from this issue:\n\n{quote(*steps)}"
    if check is not None:
        text += f"\nWhen it's done, this must hold:\n\n{quote(check)}"
    step = "; ".join(steps)
    return handoff(f"{text}\n{reply}\n", step=step, waits=waits, check=check is not None, repo=repo, signed=signed)


def verified(text: str | None = None, *, signed: bool = True) -> str:
    """The verified comment (comments.md, VERIFY_DUE and VERIFY_CLOSED): its pair, then text"""
    return _thread(thread_marks.pair(thread_marks.VERIFIED), text, signed)


def still_waits(text: str | None = None, *, signed: bool = True) -> str:
    """The still-waits comment (comments.md, STALE_HANDOFF): its pair, then text"""
    return _thread(thread_marks.pair(thread_marks.STILL_WAITS), text, signed)


def close_confirmed(text: str | None = None, *, signed: bool = True) -> str:
    """The close-confirmed comment (comments.md, Follow-ups): its pair, then text"""
    return _thread(thread_marks.pair(thread_marks.CLOSE_CONFIRMED), text, signed)


def check_failed(text: str | None = None, *, signed: bool = True) -> str:
    """The check-failed comment (comments.md, A parent's check): its `check state=failed` pair,
    then text"""
    return _thread(pairs.check_pair(CheckMark(CheckKind.FAILED)), text, signed)


def check_waiting(text: str | None = None, *, who: str | None = None, signed: bool = True) -> str:
    """The check-waiting comment (comments.md, A parent's check): its `check state=waiting` pair
    naming who answered when given (else its author waits), then text"""
    return _thread(pairs.check_pair(CheckMark(CheckKind.WAITING, who=who)), text, signed)


def check_after(at: str, text: str | None = None, *, signed: bool = True) -> str:
    """The check-after comment (comments.md, A parent's check, spec 133): its `check state=after`
    pair naming the UTC time at (`YYYY-MM-DDTHH:MM:SSZ`), then text"""
    when = dt.datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
    return _thread(pairs.check_pair(CheckMark(CheckKind.AFTER, when)), text, signed)


def veto_handled(zone: str = "triage-verdict", text: str | None = None, *, signed: bool = True) -> str:
    """The veto-handled comment (needs-decision.md, Taking up a veto): its pair naming the zone of
    the decision the veto reverses, then text"""
    return _thread(pairs.veto_handled_pair(zone), text, signed)


def waits_on(item: str, why: str | None = None, *, turn: bool = False, repo: str = REPO, signed: bool = True) -> str:
    """The hold comment `shipmill wait N --on <item>` posts on an item of repo (`ops.link.hold_text`): the
    waits-on pair naming item (`owner/repo#M`), with turn=yes for a turn, then `Waits for:
    <why>.` for a hold"""
    text = hold_text(ItemRef.parse(item), repo, None if turn else why or "")
    return _signed(marked(text), signed)


def reverted(pull: int, revert_pull: int, text: str | None = None, *, signed: bool = True) -> str:
    """The comment `shipmill revert open` posts on an issue pull closed: the reverted pair naming
    pull and the revert pull request (`command_marks.reverted_pair`), then text"""
    return _thread(command_marks.reverted_pair(RevertMark(pull, revert_pull)), text, signed)


def reading(of: int | None, edited: str, *, holds: Sequence[str] = (), repo: str = REPO, **keys: object) -> str:
    """The item's readings comment as `shipmill readings record` writes it, holding one reading of
    the comment of databaseId of (None: the item's body), last edited (or created) at edited
    (`YYYY-MM-DDTHH:MM:SSZ`), with holds (each `#N` of repo or `owner/name#N`) and any other key"""
    when = dt.datetime.strptime(edited, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
    values: dict[str, object] = {"of": CommentRef(of), "edited": when, "v": READ_VERSION, **keys}
    if holds:
        values["holds"] = tuple(ItemRef.parse(h, home=repo) for h in holds)
    return readings.bodies([Marker.of(READ_KIND, repo, **values)], repo)[0]


def read_of(of: int = 1, **keys: object) -> Marker:
    """A reading as a comment the decision rules read carries it (`item_rules.Comment`'s read), of the
    comment of databaseId of: `veto=True`, `done=True`, `question=CommentRef(n)` with `option=1`,
    or `own=True`"""
    edited = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    return Marker.of(READ_KIND, REPO, of=CommentRef(of), edited=edited, v=READ_VERSION, **keys)


def read_body(
    node: dict[str, Any], by: str, *, created: str = BODY_CREATED, repo: str = REPO, **keys: Any
) -> dict[str, Any]:
    """A GraphQL item node whose body a session read (spec 160 section 3), as `shipmill readings
    record N --of body` leaves it: the body's createdAt set to created and its author to a
    member, @maria, where the node has none, and
    the readings comment, by by (an App's `<slug>[bot]`, else a maintainer's own account, an
    OWNER, as D-16 trusts it), first among its comments, its reading of the body holding keys
    (`check="yes"`, `serves=["G-1"]`, `spec_for="#3"`, `repairs=<run URL>`)"""
    at = str(node.get("createdAt") or created)
    bot = by.endswith("[bot]")
    readings_comment = {
        "author": {"__typename": "Bot" if bot else "User", "login": by.removesuffix("[bot]")},
        "authorAssociation": "NONE" if bot else "OWNER",
        "body": reading(None, str(node.get("lastEditedAt") or at), repo=repo, **keys),
        "createdAt": at,
        "lastEditedAt": None,
        "databaseId": 9_999_000 + int(node.get("number") or 0),
    }
    comments = dict(node.get("comments") or {"nodes": []})
    comments["nodes"] = [readings_comment, *comments.get("nodes", [])]
    person = {"author": {"__typename": "User", "login": "maria"}, "authorAssociation": "MEMBER"}
    return {**person, **node, "createdAt": at, "comments": comments}


def read_comments(
    node: dict[str, Any], by: str, read: Mapping[int, Mapping[str, object]], *, repo: str = REPO
) -> dict[str, Any]:
    """A GraphQL item node whose comments a session read (spec 160 section 3), as `shipmill readings
    record N --of <id>` leaves it: each comment at index i of read given a databaseId where it has
    none, and one readings comment by by (an App's `<slug>[bot]`, else a maintainer's own account,
    an OWNER), first among its comments and created with the node, holding a reading of each with
    the keys read[i] (`answer="accept"`, `works=["W-1"]`, `veto="yes"`, `done="yes"`, `question=`,
    `option=`, `why=`)"""
    nodes = [dict(c) for c in (node.get("comments") or {}).get("nodes", [])]
    marks = []
    for index, keys in read.items():
        comment = nodes[index]
        comment.setdefault("databaseId", 8_000_000 + 100 * int(node.get("number") or 0) + index)
        edited = str(comment.get("lastEditedAt") or comment["createdAt"])
        when = dt.datetime.strptime(edited, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
        values = {"of": CommentRef(comment["databaseId"]), "edited": when, "v": READ_VERSION, **keys}
        marks.append(Marker.of(READ_KIND, repo, **values))
    bot = by.endswith("[bot]")
    created = str(node.get("createdAt") or BODY_CREATED)
    readings_comment = {
        "author": {"__typename": "Bot" if bot else "User", "login": by.removesuffix("[bot]")},
        "authorAssociation": "NONE" if bot else "OWNER",
        "body": readings.bodies(marks, repo)[0],
        "createdAt": created,
        "lastEditedAt": None,
        "databaseId": 9_999_000 + int(node.get("number") or 0),
    }
    comments = {**(node.get("comments") or {}), "nodes": [readings_comment, *nodes]}
    return {**node, "comments": comments}


READ = "read"  # a fixture comment's key holding the keys a session's reading of it records (with_readings)


def with_readings(node: dict[str, Any], by: str, *, repo: str = REPO) -> dict[str, Any]:
    """read_comments over the comments of node that carry the READ key, the keys of their
    reading, the key itself dropped from each; node as it is when none carries it"""
    nodes = [dict(c) for c in (node.get("comments") or {}).get("nodes", [])]
    read = {i: c.pop(READ) for i, c in enumerate(nodes) if READ in c}
    plain = {**node, "comments": {**(node.get("comments") or {}), "nodes": nodes}}
    return read_comments(plain, by, read, repo=repo) if read else plain


def typed(body: str, question: int | None = None) -> dict[str, object]:
    """The keys a session records reading a person's typed comment on a decision (spec 160 section
    3): a first word `veto` (any case) `veto=yes`, a first line starting `done` `done=yes`, else a
    direct answer to the question of databaseId question (None: 1): a bare number `option=` that
    number, any other text `own=yes`. The test's stand-in for the session: the readers read only
    these keys, never the text"""
    first = next((line.strip() for line in body.splitlines() if line.strip()), "")
    if re.match(r"veto\b", first, re.IGNORECASE):
        return {"veto": True}
    if first.lower().startswith("done"):
        return {"done": True}
    asked = CommentRef(1 if question is None else question)
    if re.fullmatch(r"[0-9]+", body.strip()):
        return {"question": asked, "option": int(body.strip())}
    return {"question": asked, "own": True}


def row(login: str, association: str, body: str) -> Any:
    """A comment as the decision rules read it (triage.Comment), a person's (one carrying no agent
    marker) read as `typed` reads its text"""

    return item_rules.Comment(login, association, body, None if carries(body) else read_of(1, **typed(body)))


def rows(*found: tuple[str, str, str]) -> list[Any]:
    """Each (login, association, body) as row reads it"""
    return [row(*one) for one in found]


def read_typed(node: dict[str, Any], *by: str, repo: str = REPO) -> dict[str, Any]:
    """node with each comment carrying no agent marker and no READ key read as `typed` reads its
    text (one naming its databaseId is left as it is: a test of its own reading), in one readings
    comment by each of by (the App's where a reader runs with it as the
    --bot-login, a maintainer's where it runs with none, D-16), each first among the comments"""
    from shipmill.domain.marks import question_family

    nodes = [dict(c) for c in (node.get("comments") or {}).get("nodes", [])]
    question = None
    for c in nodes:
        body = str(c.get("body") or "")
        if carries(body) and question_family.is_question(body):
            question = c.get("databaseId")
        elif READ not in c and "databaseId" not in c and c.get("authorAssociation") and not carries(body):
            c[READ] = typed(body, question)
    return with_readings_by({**node, "comments": {**(node.get("comments") or {}), "nodes": nodes}}, *by, repo=repo)


def with_readings_by(node: dict[str, Any], *by: str, repo: str = REPO) -> dict[str, Any]:
    """with_readings by each of by: one readings comment each, the first by by[-1], each with
    the same readings and a databaseId of its own"""
    nodes = [dict(c) for c in (node.get("comments") or {}).get("nodes", [])]
    read = {i: c.pop(READ) for i, c in enumerate(nodes) if READ in c}
    found = {**node, "comments": {**(node.get("comments") or {}), "nodes": nodes}}
    for k, who in enumerate(by if read else ()):
        found = read_comments(found, who, {i + k: keys for i, keys in read.items()}, repo=repo)
        found["comments"]["nodes"][0]["databaseId"] += k
    return found


def rest_item(number: int, *labels: str, pull: bool = False, body: str = "") -> str:
    """An open item as `gh api repos/<repo>/issues/<number>` prints it"""
    import json

    held = {"number": number, "state": "open", "title": "t", "body": body, "labels": [{"name": n} for n in labels]}
    held |= {"user": {"login": "amy"}, "author_association": "OWNER", "created_at": "2026-11-01T09:00:00Z"}
    return json.dumps(held | ({"pull_request": {}} if pull else {}))


def rest_thread(thread: Sequence[tuple[str, str, str]], *by: str, repo: str = REPO) -> str:
    """thread, each (login as REST spells it, association, body), as `gh api --paginate` prints it
    through item_hub.COMMENTS, a JSON line each with its times and id, each
    person's comment read as `typed` reads it in a readings comment by each of by (read_typed)"""
    import json

    nodes = []
    for i, (login, association, body) in enumerate(thread):
        bot = login.endswith("[bot]")
        nodes.append(
            {
                "author": {"__typename": "Bot" if bot else "User", "login": login.removesuffix("[bot]")},
                "authorAssociation": association,
                "body": body,
                "createdAt": f"2026-11-01T10:{i:02d}:00Z",
            }
        )
    node = read_typed({"number": 41, "comments": {"nodes": nodes}}, *by, repo=repo)
    lines = []
    for i, c in enumerate(node["comments"]["nodes"]):
        c.setdefault("databaseId", 7_000_000 + i)
        bot = c["author"]["__typename"] == "Bot"
        login = c["author"]["login"] + ("[bot]" if bot else "")
        at = c["createdAt"]
        row = [login, c["authorAssociation"], c["body"], at, str(c["databaseId"]), at]
        lines.append(json.dumps(row) + "\n")
    return "".join(lines)


def reopened(pull: int, revert_pull: int, check: str, failed_on: str, run: str, *, signed: bool = True) -> str:
    """The reverted comment whole, as `shipmill revert open` writes it: the issue reopened because
    pull is being reverted in revert_pull, `check` having failed on failed_on (`<base>@<sha7>`)
    after it merged, the run's URL last"""
    text = (
        f"Reopened: #{pull}, which closed this, is being reverted in #{revert_pull}. `{check}` failed on "
        f"{failed_on} after it merged: {run}"
    )
    return reverted(pull, revert_pull, text, signed=signed)


def kind(body: str, repo: str = REPO) -> str | None:
    """The kind of the marker whose pair opens a comment, as a facts reader reads it from the
    comment's remark (`model.Remark.opening`, S-160-18); None for a person's text or a plain one"""
    node = {"body": body, "createdAt": "2026-12-01T00:00:00Z", "author": {"login": "roman"}}
    return item_text.opening_kind(item_text.remark(node, (repo.split("/")[0], repo.split("/")[1])))


def remark(
    body: str, author: Author, at: dt.datetime, *, repo: str = REPO, id: int | None = None, app: str | None = None
) -> Remark:
    """One comment of an item's facts as the triage read gives it from its text (`item_text.remark`):
    its native facts and the markers the codec parses, which a facts reader reads (S-160-18)"""
    node = {
        "body": body,
        "createdAt": at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": {"__typename": "Bot" if author.bot else "User", "login": author.login.removesuffix("[bot]")},
        "authorAssociation": author.association.value,
        "databaseId": id,
    }
    owner, name = repo.split("/")
    return item_text.remark(node, (owner, name), app)


def body(text: str, author: Author, at: dt.datetime, *, repo: str = REPO, app: str | None = None) -> TextFacts:
    """An item's body as the triage read gives its facts (`item_facts.body_facts`): its native facts
    and the markers the codec parses, never its text"""
    node = {
        "body": text,
        "createdAt": at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": {"__typename": "Bot" if author.bot else "User", "login": author.login.removesuffix("[bot]")},
        "authorAssociation": author.association.value,
    }
    owner, name = repo.split("/")
    found = item_facts.body_facts(node, (owner, name), app)
    assert found is not None
    return found


def item_body(author: Author, at: dt.datetime, *, repo: str = REPO, **keys: object) -> TextFacts:
    """shipmill's own body opening with the `item` pair of keys (`item_marks.pair`), marked"""
    return body(marked(item_marks.pair(repo, **keys)), author, at, repo=repo)


def answer_to(
    comment: dict[str, Any], bots: frozenset[str], maintainers: Container[str], question: str | None = None, **read: Any
) -> str | None:
    """The option a comment answers a question with, as the merge gate and the retro read it
    (`thread_answers.answers_at`), or None for no answer"""
    found = next(thread_answers.answers_at([comment], bots, maintainers, question, read=read.get("read", {})), None)
    return None if found is None else found[1]
