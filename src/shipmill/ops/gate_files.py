"""The merge gate's hold on the files an agent's pull request changes (spec 085): what its issues' verdicts
allow, the changed files outside that, and those an approved spec allows its build (S-122-7, S-122-8)"""

import shlex
from collections.abc import Callable, Container, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from shipmill.domain.gate.merge_verdict import moment
from shipmill.domain.gate.spec_text import (
    APPROVED_STATUSES,
    SPEC_PATH,
    is_test_file,
    proven_ids,
    spec_criteria,
    spec_paths,
    spec_status,
)
from shipmill.domain.items import item_marks, readings
from shipmill.domain.items.allowed_files import ALLOWING, allowing_line, bare_folder, covered, files_lines
from shipmill.domain.marks.codec import Token
from shipmill.domain.measures.thread_answers import trusted
from shipmill.ops.gate_reason import Reason
from shipmill.ops.gate_thread import comments_of
from shipmill.ops.refusal import Code

FILES_SHOWN = 20  # the outside paths printed one a line; the rest are counted
OUTSIDE = "{path} is outside what {issues} {verb}"
OUTSIDE_MORE = "and {more} more outside the allowed files"
BARE_FOLDER = "; `{folder}` is a folder, which allows its files only as `{folder}/`"
CHANGED_SINCE = ", and changed since the answer at {sha7}"  # S-085-14, D-131: why it asks again
FILES_UNREAD = "#{issue}'s allowed files can't be read: {why}"
FILES_CUT_OFF = "the thread of #{issue} is cut off at 100 comments: its allowed files can't be read, so a person looks"
FILES_EDITED = "the allowance on #{issue} changed after this pull request opened"  # S-085-13, D-106


@dataclass(frozen=True, slots=True)
class Allowance:
    """What an issue lets an agent's pull request change: the paths of its counting comment, None when it
    declares none, or why they can't be read, which holds the pull request (fail closed)"""

    issue: int
    paths: tuple[str, ...] | None = None
    unread: Reason | None = None


def allowance(node: Mapping[str, Any] | None, issue: int, opened: datetime, bot_login: str | None) -> Allowance:
    """The issue's allowed files, from its thread: those of the newest comment that gives them, by the App or
    a trusted author, created before the pull request opened. A thread cut off at its newest 100 comments
    with no such comment can't be read, nor one whose counting comment was edited since (S-085-13, D-106)"""
    if node is None or node.get("__typename") != "Issue":
        return Allowance(issue)
    comments, whole = comments_of(node, f"#{issue}")
    bots = frozenset({bot_login} if bot_login else ())
    counting = [
        c
        for c in comments
        if allowing_line(c["body"]).startswith(ALLOWING)
        and trusted(c, bots)
        and moment(c["createdAt"], f"a comment of #{issue}'s createdAt") < opened
    ]
    if not counting:
        cut = None if whole else Reason(Code.ALLOWANCE_CUT_OFF, FILES_CUT_OFF.format(issue=issue))
        return Allowance(issue, unread=cut)
    edits = (c.get("lastEditedAt") for c in counting)  # null for a comment never edited
    if any(at is not None and moment(at, f"a comment of #{issue}'s lastEditedAt") >= opened for at in edits):
        return Allowance(issue, unread=Reason(Code.ALLOWANCE_EDITED, FILES_EDITED.format(issue=issue)))
    paths, why = files_lines(counting[-1]["body"])
    if why:
        return Allowance(issue, unread=Reason(Code.ALLOWANCE_UNREADABLE, FILES_UNREAD.format(issue=issue, why=why)))
    return Allowance(issue, paths)


@dataclass(frozen=True, slots=True)
class Outside:
    """The changed paths no declared allowance covers, the issues declaring one, and what they allow"""

    paths: tuple[str, ...]
    issues: tuple[int, ...]
    allowed: tuple[str, ...] = ()
    ask: str = ""
    """The command that asks about a pull request's files, up to its question"""

    def lines(self, lifted: Container[str] = (), answered: str | None = None) -> tuple[Reason, ...]:
        """A line for each path not lifted, FILES_SHOWN of them, then how many more; past an answer at the
        head answered, that the path changed since (S-085-14, D-131)"""
        kept = [path for path in self.paths if path not in lifted]
        names = ", ".join(f"#{issue}" for issue in self.issues)
        verb = "allows" if len(self.issues) == 1 else "allow"
        tail = CHANGED_SINCE.format(sha7=answered[:7]) if answered else ""
        said = []
        for path in kept[:FILES_SHOWN]:
            folder = bare_folder(path, self.allowed)
            hint = "" if folder is None else BARE_FOLDER.format(folder=folder)
            said.append(OUTSIDE.format(path=path, issues=names, verb=verb) + tail + hint)
        if len(kept) > FILES_SHOWN:
            said.append(OUTSIDE_MORE.format(more=len(kept) - FILES_SHOWN))
        fix = self._fix(kept)
        return tuple(Reason(Code.FILE_OUTSIDE, line, fix) for line in said)

    def _fix(self, kept: list[str]) -> str:
        """The maintainer's question naming the files, the hold's one way through (#3317)"""
        more = f" and {len(kept) - FILES_SHOWN} more" if len(kept) > FILES_SHOWN else ""
        question = f"May this pull request change {', '.join(f'`{p}`' for p in kept[:FILES_SHOWN])}{more} too?"
        options = ("Yes: merge it with these files", "No: take them out of it")
        return " ".join(
            [self.ask, "--question", shlex.quote(question), *(f"--option {shlex.quote(o)}" for o in options)]
        )


def files_hold(
    nodes: Mapping[int, Mapping[str, Any] | None],
    opened: datetime,
    changed: Callable[[], Iterable[str]],
    fragments: str | None,
    bot_login: str | None,
    ask: str = "",
) -> tuple[tuple[Reason, ...], Outside | None]:
    """The files: lines of an agent's pull request whose issues' threads are nodes: each allowance that can't
    be read, else the changed paths outside them, with those paths, which an answer may lift one by one
    (S-085-14, D-131). None when no issue declares one, and then changed isn't read"""
    found = [allowance(node, n, opened, bot_login) for n, node in nodes.items()]
    unread = tuple(a.unread for a in found if a.unread is not None)
    if unread or all(a.paths is None for a in found):
        return unread, None
    outside = replace(outside_of(found, changed(), fragments), ask=ask)
    return outside.lines(), outside


def outside_of(allowances: Iterable[Allowance], changed: Iterable[str], fragments: str | None) -> Outside:
    """Each changed path no declared allowance covers, a file directly inside the fragments folder always
    covered, with every issue that declares one"""
    declared = [a for a in allowances if a.paths is not None]
    allowed = tuple(p for a in declared for p in a.paths or ())
    paths = tuple(
        path
        for path in dict.fromkeys(changed)
        if not covered(path, allowed) and (fragments is None or PurePosixPath(path).parent.as_posix() != fragments)
    )
    return Outside(paths, tuple(sorted(a.issue for a in declared)), allowed)


def issue_builds(node: Mapping[str, Any], bot_login: str | None) -> str | None:
    """The spec file an issue builds part of (S-122-7, #3039): the `item builds=` pair opening shipmill's own
    body, or the `read builds=` reading bound to a person's, so an edit after the reading binds none; never
    a path its prose names"""
    texts = readings.node_texts(node, item_marks.HOME, bot_login)
    body = next((text for text in texts if text.of.id is None), None)
    if body is None:
        return None
    if body.own:
        found = item_marks.of_text(body)
        path = None if found is None else found.builds
    else:
        reading = readings.body_reading(texts)
        named = None if reading is None else reading.values.get("builds")
        path = named.text if isinstance(named, Token) else None
    return path if path is not None and SPEC_PATH.fullmatch(path) else None


def spec_allowed(
    outside: Outside,
    nodes: Iterable[Mapping[str, Any] | None],
    bot_login: str | None,
    text: Callable[[str], str | None],
    added: Callable[[str], str],
) -> Outside:
    """outside without the paths an approved spec allows its build (D-139): for each issue that builds a spec
    approved on the base (text gives a file there), the paths its Behaviour or Acceptance criteria name, and
    a test file whose own change adds (added) a test named for one of its criteria. An outsider's issue
    widens nothing (S-085-13's reading, D-106)"""
    named: list[str] = []
    criteria: set[str] = set()
    bots = frozenset({bot_login} if bot_login else ())
    for node in nodes:
        if node is None or node.get("__typename") != "Issue" or not trusted(dict(node), bots):
            continue
        path = issue_builds(node, bot_login)
        spec = None if path is None else text(path)
        if path is not None and spec is not None and spec_status(spec) in APPROVED_STATUSES:
            named += spec_paths(spec)
            criteria |= spec_criteria(spec, path)

    def allowed(path: str) -> bool:
        return covered(path, named) or bool(criteria and is_test_file(path) and proven_ids(added(path)) & criteria)

    return replace(outside, paths=tuple(path for path in outside.paths if not allowed(path)))
