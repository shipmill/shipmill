"""A plain text write a session asks for by `gh`'s own words, `issue`, `pr` and `api` spellings alike
(spec 171 section 3): what its text and its labels may say, what an edit keeps, and what a close may
leave behind. An edit is held to the text it replaces, read first"""

from dataclasses import dataclass
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_marks
from shipmill.domain.items.allowed_files import ALLOWING, allowing_line
from shipmill.domain.items.change import Change, ItemClosed, Labelled, Reopened, changed
from shipmill.domain.items.item import Closed
from shipmill.domain.items.item_text import label_roles, opens_as, same_login, triage_remarks
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import HUMAN, ROLE, LabelName, Labels
from shipmill.domain.items.origin import Origin, edited_origin, with_origin
from shipmill.domain.items.text_write import Act, TextRecord, TextWrite, Went
from shipmill.domain.items.thread import Thread
from shipmill.domain.marks import codec, question_family, thread_marks, verdicts
from shipmill.domain.marks.agent_marker import BODY_LIMIT, carries, closed_with, decided_by, marked, stripped
from shipmill.domain.marks.codec import FILED_KIND, Marker
from shipmill.domain.marks.hand import ANY, OPERATION_WRITES, added, dropped, held
from shipmill.domain.reference import ItemRef
from shipmill.ops import label_move
from shipmill.ops.done import Done
from shipmill.ops.effect import Effect
from shipmill.ops.refusal import Code, Refused, refuse
from shipmill.ops.result import Result

NAME = "gh"
POSTPONED = "postponed"
NOT_DONE = frozenset({"won't fix", POSTPONED})
"""The verdicts under which an issue closes as not planned; a postponed one the App verified after
closes as completed (#3751)"""


class TextHub(label_move.LabelHub, Protocol):
    """What a text write is read and sent through"""

    def record(self, path: str) -> TextRecord:
        """The text an edit replaces"""
        ...

    def steps(self, ref: ItemRef) -> list[tuple[ItemRef, Labels]]:
        """An issue's open sub-issues, each with its labels"""
        ...

    def author(self, decided: int | None) -> str | None:
        """The login a new issue goes out as, who decided it; None for the identity's own"""
        ...

    def write(self, body: str | None) -> Went:
        """gh run with this body, its output passed on"""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class Sent(Result):
    """gh's exit code; the repos whose kept listing the write moved in a way no change says, and the
    items a comment went on"""

    code: int
    unlisted: tuple[str, ...] = ()
    texts: tuple[ItemRef, ...] = ()


def text_write(hub: TextHub, write: TextWrite, origin: Origin) -> Effect[Sent]:
    """The write as gh made it, once every rule passed. origin is where a new issue is filed from"""
    body = vetted(write, origin)
    _done_by_hand(hub, write)
    record = None
    if body is not None and write.record is not None:
        record = hub.record(write.record)
        body = replaced(write, record, body, keep_origin=hub.app)
    if write.closes is not None and write.kind is Kind.ISSUE:
        _closing(hub, write)
    if hub.app and write.labels is not None:
        label_move.held(hub, write)
    if body is not None and write.act is Act.CREATE:
        login = hub.author(write.decided)
        body = body if login is None else _sized(write, closed_with(body, decided_by(login)))
    return _followed(write, record, hub.write(body))


# -- the text --------------------------------------------------------------------------------------


def vetted(write: TextWrite, origin: Origin) -> str | None:
    """The body to send, marked, or an edit's as given until its record is read; None for a write that
    sends none. Every refusal its text alone can meet comes here, before any token or read, and so does a
    pull request's opening, whatever its text (S-156-8)"""
    if write.opens_pull:
        raise _opening(write)
    if write.body is None:
        return None
    files = write.act is Act.CREATE and write.kind is Kind.ISSUE
    body = write.body
    if files:  # its `filed` pair comes from the session's environment, never the body
        _by_hand(write, [pair for pair in added(body, "") if pair[1] == FILED_KIND], "holds")
        if write.what.startswith("gh issue"):
            body = filed(body, origin)
        body = item_marks.check_first(body)  # #3262: marked below, so the item pair is the one read
    if write.act not in (Act.EDIT, Act.OTHER) and write.record is None:
        body = _sized(write, marked(body))
    _operations(write, body)
    if write.record is None:
        _by_hand(write, held(body, {FILED_KIND} if files else ())[0], "holds")
    if broken := held(body)[1]:
        lines = body.splitlines()
        said = "; ".join(f"line {line} {lines[line - 1].strip()!r}: {why}" for line, why in broken)
        raise refuse(
            Code.MARKER_MALFORMED,
            f"{write.what} is refused: {said}. A marker is written as the pair `{cli_command()} marker render "
            "<kind> key=value...` prints, its visible line right above its marker line, so every reader reads it "
            "(spec 160)",
            f"{cli_command()} marker render <kind> key=value...",
            rule="S-160-7",
        )
    return body


def filed(body: str, origin: Origin) -> str:
    """body with the `filed` pair under the pairs it opens with, so an `item` pair stays first; above
    the body when no pair opens it. Each line it adds ends as the line above it"""
    if origin not in (Origin.GATE, Origin.STEERED):
        raise ShipmillError(f"an issue is filed from a gate session or a steered one, not {origin}")
    visible, line = codec.render(Marker.of(FILED_KIND, ANY, origin=origin.value))
    lines = body.splitlines(keepends=True)
    opening = codec.opening_lines(body)
    if not opening:
        end = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
        return f"{visible}{end}{line}{end}{end}{body}" if body.strip() else f"{visible}{end}{line}"
    under = max(opening)  # the last opening pair's marker line, counted from 1
    last = lines[under - 1]
    text = last.rstrip("\r\n")
    end = last[len(text) :] or "\n"
    after = end if under < len(lines) or last != text else ""
    return "".join([*lines[: under - 1], text + end, visible + end, line + after, *lines[under:]])


def _sized(write: TextWrite, body: str) -> str:
    if len(body) > BODY_LIMIT:
        raise ShipmillError(
            f"{write.what}'s body, marked as an agent's (spec 050), is {len(body):,} characters, over GitHub's limit "
            f"of {BODY_LIMIT:,}, which would cut the marker off; shorten it"
        )
    return body


def _by_hand(write: TextWrite, pairs: list[tuple[int, str]], how: str) -> None:
    if not pairs:
        return
    cli = cli_command()
    named = "; ".join(
        f"line {line}, a `{kind}` pair, which `{cli} {OPERATION_WRITES[kind]}` writes" for line, kind in pairs
    )
    raise refuse(
        Code.WRITER_BY_OPERATION,
        f"{write.what} is refused: it {how} a pair no session writes ({named}). Such a pair is written by its "
        "operation, which checks what it records first, never by hand (spec 160 section 2); run the operation, "
        "and quote a marker in prose without its `<!--` line",
        f"{cli} {OPERATION_WRITES[pairs[0][1]].split(' <', 1)[0]}",
    )


def _operations(write: TextWrite, text: str) -> None:
    """A record an operation writes, by its marker, or by the words that stood for it: a relay and a
    wait in a comment, and a question, a decision, a verdict that allows work and an item's `spec_for`
    in any new text. What an edit may keep of those is told once its record is read"""
    body, n = marked(text), "<n>"
    edit = write.record is not None
    comment = write.edits_comment or (not edit and write.act in (Act.COMMENT, Act.CLOSE, Act.REOPEN))
    if comment and not edit and len(write.on) == 1:
        n = str(write.on[0].number)
    if comment:
        header = question_family.DECISION_BY_NAMED.match(question_family.first_line(text))
        if question_family.is_relay(body) or header is not None:
            raise _relay(write, n)
    if comment and any(k == "waits-on" for _, k, _ in codec.written(text, ANY)):
        raise _wait(write, n)
    if write.act is Act.OTHER:
        return
    if question_family.is_question(body) and (write.edits_comment or not edit):
        raise _question(write)
    if question_family.is_decided(body) and (write.edits_comment or not edit):
        raise _decided(write)
    if edit:
        return
    if allowing_line(text).startswith(ALLOWING) or verdicts.word(body) == "implement":
        raise _verdict(
            write,
            "a `Triage: **implement**` or `Proposed plan:` verdict, or a `verdict word=implement` pair, is written by",
        )
    if item_marks.spec_for(body) is not None:
        raise _spec_for(
            write,
            f"an `item spec_for=` pair names the issue a spec pull request is for, and `{cli_command()} spec open` "
            "writes it, after checking the spec and the issue (spec 053), never by hand",
        )


def _relay(write: TextWrite, n: str) -> Refused:
    cli = cli_command()
    return refuse(
        Code.RELAY_BY_OPERATION,
        f"{write.what} is refused: a relay is written by its operation, which renders its relay marker and "
        f"reads its item first (specs 143, 150), never by hand. Record the maintainer's answer with `{cli} decision "
        f"answer {n} <option> --by <login>` (or `--own <text>`) on an open question, `{cli} decision note {n} --by "
        f'<login> --text "<choice>"` on an item with none, `{cli} decision veto {n} --by <login>` for a veto, and '
        f"`{cli} goal-plan answer {n} accept|decline|hold|send-back --by <login>`, `{cli} project`, or "
        f"`{cli} opportunity` for a plan, a project, or an opportunity",
        f"{cli} decision answer {n} <option> --by <login>",
    )


def opens_with_done(text: str) -> bool:
    """Whether a text's first line starts with the word `done`, in any case, as a person's done report on
    their item does (spec 017): `Done: ran it`, never `doneness`"""
    line = question_family.first_line(text)
    word = line[:4]
    return word.casefold() == "done" and not (line[4:5].isalnum() or line[4:5] == "_")


def _done_by_hand(hub: TextHub, write: TextWrite) -> None:
    """#3876: a new comment whose first line starts with the word `done`, on a person's item (a `human` or
    `role:` label, read from the item), is a done report by hand, which no reader counts from shipmill's
    own text (D-62, D-198): refused, naming `item done`, which relays it as the pair its readers count"""
    if write.act is not Act.COMMENT or write.record is not None or write.body is None or len(write.on) != 1:
        return
    if not opens_with_done(write.body):
        return
    ref = write.on[0]
    if not label_roles(hub.thread(ref).labels):
        return
    cli = cli_command()
    command = f'{cli} item done {ref.number} --by <login> --note "<what they said>"'
    raise refuse(
        Code.RELAY_BY_OPERATION,
        f"{write.what} is refused: #{ref.number} is a person's item, and a done report written as shipmill's own "
        f"text is read by no reader, so the item would stay with its person. Relay the person's done report with "
        f"`{command}` (the person who said it, an assignee or the maintainer), which writes the pair its readers "
        "count (#3876)",
        command,
    )


def _wait(write: TextWrite, n: str) -> Refused:
    command = f'{cli_command()} wait {n} --on <owner/repo#M> --why "<what it waits for>"'
    return refuse(
        Code.WAIT_BY_OPERATION,
        f"{write.what} is refused: a waits-on marker is written by `{cli_command()} wait`, which links the item "
        "first and names the waited item as GitHub spells it (spec 147), never by hand. Record the wait with "
        f"`{command}`, or `{cli_command()} wait {n} --on <owner/repo#M> --turn` for a pull request waiting its turn",
        command,
    )


def _question(write: TextWrite) -> Refused:
    cli = cli_command()
    return refuse(
        Code.QUESTION_BY_OPERATION,
        f"{write.what} is refused: a needs-decision question is written by `{cli} decision ask`, which names its "
        "zone, a pull request's head and CI, and its options, and checks that it asks nothing already answered "
        f"(spec 150, D-130, D-182), never by hand. A proposed plan is `{cli} triage verdict <n> plan`",
        f'{cli} decision ask <n> --to <login> --zone <id> --question "<one sentence>" --option "<recommended>" '
        '--option "<other>"',
    )


def _decided(write: TextWrite) -> Refused:
    cli = cli_command()
    how = "it writes a decided marker into a comment, and " if write.record else ""
    return refuse(
        Code.DECIDED_BY_OPERATION,
        f"{write.what} is refused: {how}a decided comment is written by `{cli} decision decide`, which checks the "
        "zone's level and the item for a known vulnerability first (spec 150, D-104), never by hand",
        f'{cli} decision decide <n> --to <login> --zone <id> --text "<decision>" --why "<why>" --not-taken "<x>"',
    )


def _verdict(write: TextWrite, why: str) -> Refused:
    cli = cli_command()
    return refuse(
        Code.VERDICT_BY_OPERATION,
        f"{write.what} is refused: {why} `{cli} triage verdict`, which writes its `Files:` line so pr_gate.py reads "
        "the allowed files (spec 150, D-177), never by hand",
        f"{cli} triage verdict <n> implement --plan-file <file> --files <path>...",
    )


def _opening(write: TextWrite) -> Refused:
    cli = cli_command()
    return refuse(
        Code.PULL_REQUEST_BY_OPERATION,
        f"{write.what} is refused: a pull request is opened by `{cli} pr open`, which checks its plan and writes its "
        f"origin lines (spec 156), never by hand. A spec pull request opens with `{cli} spec open`, and a revert with "
        f"`{cli} revert open`",
        f"{cli} pr open --title <title> --body-file <file> --serves <ids> --files <path>... --order <steps> "
        "--proof <tests> --session <id>",
    )


def _spec_for(write: TextWrite, why: str) -> Refused:
    return refuse(
        Code.SPEC_FOR_BY_OPERATION,
        f"{write.what} is refused: {why}",
        f"{cli_command()} spec open docs/specs/NNN-<slug>.md --issue <n>",
    )


# -- an edit ---------------------------------------------------------------------------------------


def replaced(write: TextWrite, record: TextRecord, body: str, *, keep_origin: bool) -> str:
    """The body an edit sends in the record's place: marked exactly when the record is, and with a pull
    request's origin lines kept. An edit that writes, drops or changes a pair an operation owns is
    refused, and so is any edit of a question. An edit of shipmill's own issue body with a `## Check`
    section opens with an `item check=yes` pair (#3262), put there before the checks, so a pair it
    moves is held to them as one the session wrote"""
    was = record.body
    if write.kind is Kind.ISSUE and not write.edits_comment and record.kind is not Kind.PULL and carries(was):
        body = item_marks.check_first(body)
    _by_hand(write, added(body, was), "adds or changes")
    _over(write, was, marked(body))
    if write.edits_comment and question_family.is_question(was):
        raise _question(write)
    lost = dropped(body, was)
    if lost:
        kind, pair = lost[0]
        said = (
            f"it drops or changes a pair the text opens with, which readers act on, and an edit keeps it as it "
            f"stands (spec 171). Keep these two lines first in the new text: {pair.replace(chr(10), ' / ')}"
        )
        if kind == "verdict":
            code, fix = Code.VERDICT_BY_OPERATION, f"{cli_command()} marker render verdict word=<word>"
        elif kind == "item":
            code, fix = Code.SPEC_FOR_BY_OPERATION, f"{cli_command()} spec adopt <PR>"
        else:
            code, fix = Code.WRITER_BY_OPERATION, f"{cli_command()} {OPERATION_WRITES[kind].split(' <', 1)[0]}"
        raise refuse(code, f"{write.what} is refused: {said}", fix)
    lines = edited_origin(write.what, was, body) if keep_origin and record.kind is Kind.PULL else None
    text = stripped(body)
    text = text if lines is None else with_origin(text, lines)
    return _sized(write, marked(text)) if carries(was) else text


def _over(write: TextWrite, was: str, edited: str) -> None:
    cli, spec_for = cli_command(), item_marks.spec_for(edited)
    if spec_for is not None and spec_for != item_marks.spec_for(was):
        raise _spec_for(
            write,
            "it writes an `item spec_for=` pair the body doesn't open with, which names the "
            f"issue a spec pull request is for, and `{cli} spec open` writes it, after checking the spec and the "
            "issue (spec 053), never by hand; into a pull request the App opened before the pair, "
            f"`{cli} spec adopt <PR>` writes it",
        )
    if write.edits_comment and verdicts.word(edited) == "implement" and verdicts.word(was) != "implement":
        raise _verdict(
            write, "it writes a `verdict word=implement` pair into a comment, and an implement verdict is written by"
        )


# -- a close ---------------------------------------------------------------------------------------


def _closing(hub: TextHub, write: TextWrite) -> None:
    """An issue whose newest verdict says it won't be done doesn't close as completed, and as the App
    none closes over a person's step still open under it (#1313)"""
    if not (hub.app or write.closes is Closed.COMPLETED):
        return
    ref = write.one("the issue's verdict and open sub-issues")
    if write.closes is Closed.COMPLETED:
        word = _not_done(hub.thread(ref), hub.login())
        if word is not None:
            cli = cli_command()
            again = f'{cli} gh issue close {ref.number} -R {ref.repo} --reason "not planned"'
            way = (
                f". Close it as not planned, or, when it was built after all, post the verified comment `{cli} marker "
                "render verified` prints first, then close it as completed (#3751)"
                if word == POSTPONED
                else ". Close it as not planned"
            )
            raise refuse(
                Code.VERDICT_BY_OPERATION,
                f"{write.what} is refused: {ref}'s newest verdict is {verdicts.written(word)}, and GitHub would record "
                f"it as closed completed, which reads as fixed (#3229){way}",
                again,
                rule="S-171-39",
            )
    if not hub.app:
        return
    human = LabelName(HUMAN)
    found = [
        (step, names)
        for step, labels in hub.steps(ref)
        if (names := [str(name) for name in labels if name == human or name.starts(ROLE)])
    ]
    if found:
        listed = ", ".join(f"{step} ({' '.join(names)})" for step, names in found)
        first = found[0][0]
        raise ShipmillError(
            f"{write.what} is refused: {ref} has an open sub-issue that is a person's item, so closing it would leave "
            f"that step handed off under a closed parent (#1313): {listed}. Close each first once its step is done or "
            f"no longer needed (`{cli_command()} gh issue close {first.number} -R {first.repo}`), or relink it under "
            f"an open issue, then close #{ref.number}"
        )


def _not_done(thread: Thread, login: str) -> str | None:
    """The newest verdict's word when it says the issue won't be done; None otherwise, and for a
    postponed issue the App's own verified comment follows, which says it was built after all
    (#3751, D-258). A won't fix stays refused, verified or not"""
    if thread.kind is not Kind.ISSUE:
        return None
    remarks = thread.remarks()
    found = triage_remarks(remarks, login)
    if not found:
        return None
    at, _, verdict = found[-1]
    if verdict.word not in NOT_DONE:
        return None
    verified = any(opens_as(r, thread_marks.VERIFIED) and same_login(r.author.login, login) for r in remarks[at + 1 :])
    return None if verdict.word == POSTPONED and verified else verdict.word


# -- what the cache follows ------------------------------------------------------------------------


def _followed(write: TextWrite, record: TextRecord | None, went: Went) -> Effect[Sent]:
    """What the write changed. One gh reported failed may still have gone through, so it names no change
    and drops what it touched, the kept listing too where it would have moved it"""
    on = write.on or ((record.on,) if record is not None and record.on is not None else ())
    wrote: tuple[Change, ...] = ()
    repos = tuple(dict.fromkeys(ref.repo for ref in on)) or ((write.repo,) if write.repo else ())
    unlisted: tuple[str, ...] = ()
    if write.act is Act.CREATE:
        wrote = () if went.made is None else (went.made,)
        unlisted = () if wrote else repos
    elif write.record is None and len(on) < max(len(write.targets), 1):  # a branch, or none: gh picks the item
        unlisted = repos
    elif write.closes is not None:
        wrote = tuple(ItemClosed(ref, None, None) for ref in on)
    elif write.act is Act.REOPEN:
        wrote = tuple(Reopened(ref) for ref in on)
    elif write.labels is not None:
        moved = write.labels
        plain = moved.alone and write.kind is Kind.ISSUE and not set(moved.adds) & set(moved.removes)
        wrote = tuple(Labelled(ref, moved.adds, moved.removes) for ref in on) if plain else ()
        unlisted = () if plain else repos
    texts = on if write.act is Act.COMMENT or write.edits_comment else ()
    if went.code != 0:
        unlisted = tuple(dict.fromkeys((*unlisted, *(ref.repo for one in wrote for ref in changed(one)))))
        wrote = ()
    touched = tuple(dict.fromkeys((*on, *(ref for one in wrote for ref in changed(one)))))
    return Effect(Sent(NAME, code=went.code, unlisted=unlisted, texts=texts), Done(touched=touched, wrote=wrote))
