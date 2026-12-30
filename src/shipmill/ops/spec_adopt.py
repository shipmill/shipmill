"""`spec adopt` (#3441): name the feature issue of a spec pull request the App opened before `spec open` wrote
the `item spec_for=` pair. It writes the pair into the body and nothing else, so an answer, which covers the
head its question names, and a review, made on a commit, stay valid.

What the spec names that the base lacks is said and refuses nothing: clearing it edits the spec, which moves
the head and voids the answer this keeps"""

from collections.abc import Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_file import SpecPath
from shipmill.domain.grammar import TYPED_SPEC_FOR
from shipmill.domain.items import item_marks
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.plan_section import unfenced
from shipmill.domain.items.spec_hub import SpecPull, SpecPulls
from shipmill.domain.reference import ItemRef
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Writes
from shipmill.ops.gate_specs import FIX_PAIR
from shipmill.ops.refusal import Code, Refusal, Refused, collect, refuse
from shipmill.ops.result import Result
from shipmill.ops.spec_open import SpecFiles, contradicted, issue_problem, readable, unread_issue

NAME = "spec adopt"
AGAIN = "run it again"


@dataclass(frozen=True, slots=True, kw_only=True)
class SpecAdopted(Result):
    """The pull request and the feature issue its body names. `already` is true when it named one before;
    `warnings` say what the spec names that the base lacks, and `lines` are the body a dry run would write"""

    item: ItemRef
    issue: ItemRef
    dry_run: bool = False
    already: bool = False
    warnings: tuple[str, ...] = ()
    lines: tuple[str, ...] = ()


class SpecHeads(Protocol):
    def at_pull(
        self, number: int, head: str, base: str
    ) -> AbstractContextManager[tuple[SpecFiles, Sequence[SpecPath]]]:
        """A checkout of the pull request's head, and the specs it adds to origin's base"""
        ...


def spec_adopt(hub: SpecPulls, tree: SpecHeads, number: int, *, dry_run: bool = False) -> Effect[SpecAdopted]:
    """The pair written, once every rule holds"""
    ref = ItemRef(hub.repo, number)
    found = hub.pull(number)
    collect(*_not_ours(ref, found, hub.bot()))
    named = item_marks.spec_for(found.body)
    if named is not None:
        held = ItemRef(named[0] or ref.repo, named[1])
        if held.repo.casefold() != ref.repo.casefold():
            raise _no_issue(f"{ref}'s body names {held} by its `item spec_for=` pair already")
        return Effect(SpecAdopted(NAME, item=ref, issue=held, dry_run=dry_run, already=True), NOTHING)
    issue = _named_by_line(ref, found.body)
    body = item_marks.with_spec_for(found.body, ref.repo, issue.number)
    broken: list[Refusal | None] = []
    if body is None:
        said = f"{ref}'s body opens with a marker pair that is malformed or no `item` pair"
        broken.append(Refusal(Code.MARKER_MALFORMED, f"{said}, and spec_for counts only in the first pair", FIX_PAIR))
    try:
        broken.append(issue_problem(hub.thread(issue.number)))
    except ShipmillError as error:
        broken.append(unread_issue(issue.number, error))
    warnings: list[str] = []
    with tree.at_pull(number, found.head, found.base) as (files, specs):
        if not specs:
            broken.append(Refusal(Code.NOT_THIS_KIND, f"{ref} adds no docs/specs/NNN-<slug>.md", rule="S-053-9"))
        for spec in specs:
            broken.append(_unready(ref, files, spec))
            if broken[-1] is None:
                lacks = contradicted(spec, found.base, files.contradictions(found.base, spec.path))
                warnings += [] if lacks is None else [lacks.message]
    collect(*broken)
    if body is None:
        raise ValueError(f"{ref}'s body took no pair, and no rule said why")
    lines = (body,) if dry_run else ()
    result = SpecAdopted(NAME, item=ref, issue=issue, dry_run=dry_run, warnings=tuple(warnings), lines=lines)
    if dry_run:
        return Effect(result, NOTHING)
    if hub.pull(number) != found:  # the checks take a while, and the write replaces the whole body
        raise refuse(Code.FAILED, f"{ref} changed while it was checked, so nothing was written", AGAIN)
    with Writes() as writes:
        writes.made(hub.rewrite_pull(ref, body))
    return Effect(result, writes.done)


def _not_ours(ref: ItemRef, found: SpecPull, bot: str | None) -> list[Refusal]:
    """Why shipmill may not write into the body: it is open, the App's, and shipmill's own text (D-62)"""
    broken = []
    if not found.open:
        broken.append(Refusal(Code.ITEM_CLOSED, f"{ref} is not open, so it needs no feature issue to land"))
    if not item_marks.signed(found.body):
        fix = f"{cli_command()} readings record {ref.number} --of body --edited <time> spec_for=#<issue>"
        said = f"{ref}'s body carries no agent marker, so it is a person's prose"
        broken.append(Refusal(Code.BAD_ARGUMENTS, said, fix, rule="D-62"))
    elif bot is None or not same_login(found.author, bot):
        said = f"{ref} was opened by {found.author}, not by shipmill's App, and it writes into the App's alone"
        broken.append(Refusal(Code.BAD_ARGUMENTS, said, "open the spec's pull request with `spec open`", rule="D-62"))
    return broken


def _named_by_line(ref: ItemRef, body: str) -> ItemRef:
    """The issue the body's `Spec for` lines name, none quoted in a fence; refused unless they name one of
    the repo alone, so the pair says what the maintainer read there"""
    lines = (TYPED_SPEC_FOR.match(line) for line in unfenced(body))
    names = {(m[1] or ref.repo, int(m[2])) for m in lines if m is not None}
    if not names:
        raise _no_issue(
            f"{ref}'s body has no `Spec for #N` line, so nothing says which issue it is for",
            f"add the line for its open feature issue with `{cli_command()} gh pr edit {ref.number} --body-file "
            f"<file>`, then {AGAIN}",
        )
    if len(names) > 1 or next(iter(names))[0].casefold() != ref.repo.casefold():
        listed = ", ".join(sorted(f"{where}#{n}" for where, n in names))
        raise _no_issue(f"{ref}'s `Spec for` lines name {listed}, not one issue of {ref.repo} alone")
    return ItemRef(ref.repo, next(iter(names))[1])


def _no_issue(why: str, fix: str | None = None) -> Refused:
    return refuse(Code.SPEC_NO_ISSUE, why, fix)


def _unready(ref: ItemRef, files: SpecFiles, spec: SpecPath) -> Refusal | None:
    if not files.plain(spec.path):
        return Refusal(Code.SPEC_UNREADY, f"{ref}'s {spec.path} is no regular file (a symlink doesn't count)")
    ready = readable(files, spec)
    return ready if isinstance(ready, Refusal) else None
