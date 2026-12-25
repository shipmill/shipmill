"""Spec 156: `shipmill pr open`, an agent's pull request opened as an operation of spec 143's
shape, as spec 150's operations are. It takes the title, the body file's text, and the plan's
lines as typed inputs, reads the default branch as `default_ref` resolves it and
docs/product.md on it (no GitHub read), checks every rule before any write and reports every
failure in one `Refused` (S-143-4), composes the body (the body file's text, the `## Plan`
section, then the origin lines as its last paragraph), and opens the pull request on `shipmill
gh`'s composed route, so the identity, the agent marker, the origin-lines check, and the leak
check are the ones `shipmill gh pr create` applies (D-54, D-62, D-65, D-94).

The plan is judged by pr_gate.py's own `plan_problems` and `direction_ids`, so this check and the
merge gate never drift. The body leaves out the agent marker: `shipmill gh` appends it."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol

from shipmill import cli_command, item_marks, marker_text
from shipmill.agent_marker import BODY_LIMIT, marked
from shipmill.asking import path_problem
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.grammar import SESSION_ID
from shipmill.domain.items.origin import (
    GATE_ENV,
    NO_SESSION,
    ORIGIN_KEY,
    SESSION_ENV,
    Origin,
    OriginLines,
    SessionId,
    carries_origin,
    with_origin,
)
from shipmill.domain.items.plan_section import plans
from shipmill.domain.items.pull_plan import plan_problems
from shipmill.domain.marks.mention import bare_mention
from shipmill.errors import ReleaseError
from shipmill.operations import Code, Done, Refusal, collect
from shipmill.store.merge_base import DIRECTION, direction_ids

WHAT = "shipmill pr open"
OPERATION = "pr open"
SESSION_FLAG = "--session"
_SPACE = re.compile(r"\s")
# every character str.splitlines breaks at, as pr_gate.py reads the body's lines by it
_BREAK = re.compile("[\n\r\x0b\x0c\x1c\x1d\x1e\x85  ]")


class PlanKind(StrEnum):
    """The plan's `Kind:` line (spec 076): a fix proven by its test, or a refactor"""

    FIX = "fix"
    REFACTOR = "refactor"


@dataclass(frozen=True, slots=True)
class OpenRequest:
    """`pr open`'s typed inputs; a plan flag not given is None (`files` empty)"""

    title: str
    body: str  # the body file's text
    serves: str | None = None
    files: tuple[str, ...] = ()
    order: str | None = None
    proof: str | None = None
    kind: PlanKind | None = None
    tests_changed: str | None = None
    head: str | None = None
    base: str | None = None
    labels: tuple[str, ...] = ()
    draft: bool = False
    session: str | None = None
    as_host: bool = False
    dry_run: bool = False
    part_of: int | None = None  # E1 (spec 160): the issue it builds part of, the `item part_of=` pair

    def plan_given(self) -> dict[str, bool]:
        """Each of the four plan flags, by its name, and whether it was given"""
        return {
            "--serves": self.serves is not None,
            "--files": bool(self.files),
            "--order": self.order is not None,
            "--proof": self.proof is not None,
        }


@dataclass(frozen=True, slots=True)
class DefaultBranch:
    """The default branch as `default_ref` resolves it: its name, and a reader of a file on it
    (None when the branch has no such file)"""

    name: str
    read: Callable[[str], str | None]


@dataclass(frozen=True, slots=True)
class Leak:
    """A leak the check found: the field it is in, and its kind (never the term or the value)"""

    where: str
    kind: str


class Hub(Protocol):
    """What `pr open` reads and writes: the checkout through git, the leak check, and the write
    through `shipmill gh`'s composed route"""

    def default_branch(self) -> DefaultBranch:
        """The default branch; raises ReleaseError when it can't be resolved or fetched"""
        ...

    def current_branch(self) -> str:
        """The checkout's current branch; raises ReleaseError on a detached head"""
        ...

    def app(self) -> bool:
        """Whether the checkout's config sets [agents] app_id"""
        ...

    def leaks(self, texts: Sequence[tuple[str, str]]) -> list[Leak]:
        """The leak check of spec 081 over each (field, text), as `shipmill gh` would run it on the
        write; every leak it finds, none when the texts may go"""
        ...

    def open_pull(
        self, title: str, body: str, head: str, base: str, labels: Sequence[str], draft: bool, as_host: bool
    ) -> str:
        """Open the pull request on the composed route; its URL"""
        ...


def _bad(why: str, rule: str | None = None) -> Refusal:
    return Refusal(Code.BAD_ARGUMENTS, f"{WHAT} is refused: {why}", rule=rule)


def _one_line(name: str, text: str | None) -> Refusal | None:
    if text is None:
        return None
    if not text.strip():
        return _bad(f"{name} is empty")
    if _BREAK.search(text.strip()):
        return _bad(f"{name} is more than one line")
    return None


def origin_lines(given: str | None, environ: Mapping[str, str]) -> OriginLines | Refusal:
    """S-119-4, S-119-5: the origin lines the body ends with: in a session `shipmill gate`
    started (GATE_ENV is `1`) the gate's session from SESSION_ENV with gate; elsewhere --session's
    UUID with steered, or none with hand. ORIGIN_SESSION for --session given in a gate session,
    missing outside one, or neither a UUID nor none, and for a gate's SESSION_ENV that is no UUID"""
    if environ.get(GATE_ENV) == "1":
        if given is not None:
            return Refusal(
                Code.ORIGIN_SESSION,
                f"{WHAT} is refused: {SESSION_FLAG} is given in a session shipmill gate started ({GATE_ENV}=1), "
                f"whose origin is the gate's, read from {SESSION_ENV} (spec 119); drop {SESSION_FLAG}",
            )
        try:
            return OriginLines(SessionId.of_env(environ), Origin.GATE)
        except ReleaseError as exc:
            return Refusal(Code.ORIGIN_SESSION, f"{WHAT} is refused: {exc}")
    if given is None:
        return Refusal(
            Code.ORIGIN_SESSION,
            f"{WHAT} is refused: it needs {SESSION_FLAG} outside a session shipmill gate started, to write the "
            f"pull request's origin lines (spec 119): {SESSION_FLAG} <your Claude Code session's id> writes "
            f"`{ORIGIN_KEY}: steered`, {SESSION_FLAG} {NO_SESSION} writes `{ORIGIN_KEY}: hand` for a person with no "
            "session",
        )
    if given == NO_SESSION:
        return OriginLines(SessionId(None), Origin.HAND)
    if SESSION_ID.fullmatch(given.lower()) is None:
        return Refusal(
            Code.ORIGIN_SESSION,
            f"{WHAT} is refused: {SESSION_FLAG} {given!r} is no session id: a UUID (8-4-4-4-12 hex) or "
            f"{NO_SESSION} (spec 119)",
        )
    return OriginLines(SessionId(given.lower()), Origin.STEERED)


def _arguments(request: OpenRequest, app: bool) -> list[Refusal]:
    """BAD_ARGUMENTS: an empty title or body, a title or plan text over one line, a --files path
    that is empty, absolute, or holds `..`, --kind or --tests-changed with no plan, and
    --as-host where [agents] app_id is set (S-037-10)"""
    found: list[Refusal | None] = [
        _one_line("--title", request.title),
        _bad("the body file is empty") if not request.body.strip() else None,
        _one_line("--serves", request.serves),
        _one_line("--order", request.order),
        _one_line("--proof", request.proof),
        _one_line("--tests-changed", request.tests_changed),
    ]
    problems = [p for p in map(path_problem, request.files) if p is not None]
    # a path is plan text too: a line break would write lines of its own into the body
    problems += [f"{path!r} is more than one line" for path in request.files if path.strip() and _BREAK.search(path)]
    if problems:
        found.append(_bad(f"--files gives {'; '.join(problems)}; give each path relative to the repo's root"))
    if not any(request.plan_given().values()):
        named = (("--kind", request.kind), ("--tests-changed", request.tests_changed))
        extra = [flag for flag, value in named if value is not None]
        if extra:
            found.append(_bad(f"{' and '.join(extra)} go with a plan, and none of its four lines is given"))
    for name, value in (("--head", request.head), ("--base", request.base)):
        if value is not None and (not value.strip() or _SPACE.search(value)):
            found.append(_bad(f"{name} {value!r} is no branch name"))
    if any(not label.strip() for label in request.labels):
        found.append(_bad("a --label is empty"))
    if request.as_host and app:
        found.append(
            _bad(
                "--as-host is given, and the config sets [agents] app_id, so a write here goes as the App or not at "
                "all (D-14); drop --as-host",
                rule="S-037-10",
            )
        )
    return [r for r in found if r is not None]


# A line a person types for a spec pull request: refused so the author learns `spec open` writes the
# pair, not read as one (a typed `Spec for` counts for nothing, spec 160)
_SPEC_FOR_LINE = re.compile(r"^\s*(?:[-*]\s+)?Spec for\s+(?:[\w.-]+/[\w.-]+)?#[0-9]+\b")
# A `Part of #N` line typed in the body: refused so the author passes --part-of, which writes the
# `item part_of=` pair; the line counts for nothing (E1, spec 160)
_PART_OF_LINE = re.compile(r"^\s*(?:[-*]\s+)?Part of:?\s+(?:[\w.-]+/[\w.-]+)?#[0-9]+\b", re.IGNORECASE)


def _recorded(body: str) -> list[Refusal]:
    """RECORD_MARKER (S-150-11): a line of the body file that the operation, or another command,
    writes itself, each kind reported once naming its first case"""
    found: list[Refusal] = []
    marker = next((line for line in body.splitlines() if marker_text.marker_like(line)), None)
    if marker is not None:
        found.append(
            Refusal(
                Code.RECORD_MARKER,
                f"{WHAT} is refused: a line of the body file is a shipmill marker ({marker.strip()[:60]!r}), which "
                "shipmill writes itself (S-150-11); take it out",
            )
        )
    if plans(body):
        found.append(
            Refusal(
                Code.RECORD_MARKER,
                f"{WHAT} is refused: the body file holds a `## Plan` heading, and the operation writes the plan "
                "from --serves, --files, --order, and --proof (S-055-17); take the section out and pass its lines "
                "as those flags",
            )
        )
    if carries_origin(body):
        found.append(
            Refusal(
                Code.RECORD_MARKER,
                f"{WHAT} is refused: the body file carries a `Shipmill-Session:` or `Shipmill-Origin:` line, which "
                f"the operation writes itself (spec 119); take it out, and name the session with {SESSION_FLAG} "
                "outside a gate session",
            )
        )
    if any(_SPEC_FOR_LINE.match(line) for line in body.splitlines()):
        found.append(
            Refusal(
                Code.RECORD_MARKER,
                f"{WHAT} is refused: the body file holds a `Spec for #N` line, which counts for nothing since spec "
                "160 (a spec pull request is opened by `spec open`, which writes its `item spec_for=` pair; spec 053)",
                f"{cli_command()} spec open docs/specs/NNN-<slug>.md --issue N",
            )
        )
    if any(_PART_OF_LINE.match(line) for line in body.splitlines()):
        found.append(
            Refusal(
                Code.RECORD_MARKER,
                f"{WHAT} is refused: the body file holds a `Part of #N` line, which counts for nothing since spec "
                "160; take it out and pass --part-of N, which writes the `item part_of=#N` pair opening the body",
            )
        )
    return found


def _mention(texts: Sequence[tuple[str, str]]) -> Refusal | None:
    """MENTION (D-61): the first bare mention in any field, naming the field"""
    for where, text in texts:
        login = bare_mention(text)
        if login is not None:
            return Refusal(
                Code.MENTION,
                f"{WHAT} is refused: {where} mentions `@{login}` bare, which GitHub notifies (D-61); write it in a "
                "code span, `` `@login` ``",
            )
    return None


def plan_section(request: OpenRequest) -> str:
    """The `## Plan` section as github-issue-resolve's Phase 4 shows it, each line once; `Kind:`
    and `Tests changed:` only when given"""
    lines = [
        "## Plan",
        "",
        f"- Serves: {(request.serves or '').strip()}",
        f"- Files: {', '.join(f'`{path}`' for path in request.files)}",
        f"- Order: {(request.order or '').strip()}",
        f"- Proof: {(request.proof or '').strip()}",
    ]
    if request.kind is not None:
        lines.append(f"- Kind: {request.kind}")
    if request.tests_changed is not None:
        lines.append(f"- Tests changed: {request.tests_changed.strip()}")
    return "\n".join(lines)


def compose(request: OpenRequest, plan: bool, origin: OriginLines | None) -> str:
    """The body: the `item part_of=#N` pair opening it for --part-of (E1, spec 160), the body
    file's text, a blank line, the plan when there is one, and the origin lines as its last
    paragraph"""
    text = request.body.strip("\n").rstrip()
    if request.part_of is not None:
        text = f"{item_marks.pair(item_marks.HOME, part_of=f'#{request.part_of}')}\n\n{text}"
    if plan:
        text = f"{text}\n\n{plan_section(request)}"
    return with_origin(text, origin) if origin is not None else text


def _texts(request: OpenRequest) -> list[tuple[str, str]]:
    """Each free text the caller gave, with the field a refusal names it by"""
    found = [("the title", request.title), ("the body file", request.body)]
    for name, value in (
        ("--serves", request.serves),
        ("--order", request.order),
        ("--proof", request.proof),
        ("--tests-changed", request.tests_changed),
    ):
        if value:
            found.append((name, value))
    if request.files:  # as the `Files:` line writes them, each in a code span
        found.append(("--files", ", ".join(f"`{path}`" for path in request.files)))
    return found


def run(request: OpenRequest, hub: Hub, environ: Mapping[str, str], say: Callable[[str], None]) -> Done:
    """Open the pull request; with --dry-run, print the body it would send. Every rule is checked
    before the write, and a refusal raises `Refused` naming each that failed (S-143-4)"""
    given = request.plan_given()
    arguments = _arguments(request, hub.app())
    found: list[Refusal | None] = [*arguments]
    lines = origin_lines(request.session, environ)
    origin = lines if isinstance(lines, OriginLines) else None
    if isinstance(lines, Refusal):
        found.append(lines)
    recorded = _recorded(request.body)
    found.extend(recorded)
    texts = _texts(request)
    found.append(_mention(texts))
    branch: DefaultBranch | None = None
    head = request.head
    try:
        branch = hub.default_branch()
        if head is None:
            head = hub.current_branch()
    except ReleaseError as exc:
        found.append(Refusal(Code.FAILED, str(exc)))
    ids: frozenset[str] | None = None  # the direction's ids; None where the default branch has no direction
    direction = False
    if branch is not None:
        try:
            direction = branch.read(DIRECTION) is not None
            if direction:
                ids = direction_ids(branch.read)
        except GateError as exc:
            found.append(
                Refusal(
                    Code.DIRECTION_UNREADABLE,
                    f"{WHAT} is refused: the plan can't be checked: {exc}",
                    f"{cli_command()} product check",
                )
            )
        except ReleaseError as exc:
            found.append(Refusal(Code.FAILED, str(exc)))
    missing = [flag for flag, value in given.items() if not value]
    if branch is not None and missing and (direction or len(missing) < len(given)):
        why = (
            f"the default branch has {DIRECTION}, so an agent's pull request carries its plan (D-34)"
            if direction
            else "a plan gives all four of its lines, or none of them"
        )
        found.append(
            Refusal(
                Code.PLAN_INCOMPLETE,
                f"{WHAT} is refused: {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} missing, and {why}",
            )
        )
    plan = not missing
    body = compose(request, plan, origin)
    if request.serves is not None and ids is not None and not recorded:  # a body file's `## Plan`: RECORD_MARKER's
        # a missing line stands in as given, so its absence stays PLAN_INCOMPLETE's alone and the
        # given `Serves:` is judged in the same call (S-156-2)
        probe = replace(
            request,
            files=request.files or ("-",),
            order=request.order if request.order is not None else "-",
            proof=request.proof if request.proof is not None else "-",
        )
        problems = plan_problems(compose(probe, True, origin), ids)
        if problems:
            listed = "\n".join(f"  {problem}" for problem in problems)
            found.append(
                Refusal(
                    Code.SERVES_UNLISTED,
                    f"{WHAT} is refused: the plan doesn't hold, and the merge gate would refuse it "
                    f"(S-055-17):\n{listed}",
                )
            )
    if len(marked(body)) > BODY_LIMIT:
        found.append(
            Refusal(
                Code.TOO_LONG,
                f"{WHAT} is refused: the body it would write is {len(marked(body)):,} characters with its marker, "
                f"over GitHub's {BODY_LIMIT:,} (S-050-5); shorten the body file",
            )
        )
    leaks = hub.leaks(texts)
    if leaks:
        named = "; ".join(f"{leak.kind} in {leak.where}" for leak in leaks)
        found.append(
            Refusal(
                Code.LEAK,
                f"{WHAT} is refused: the leak check found {named} (D-94); nothing was written. Run "
                f"`{cli_command()} leaks check` on the text to see where",
            )
        )
    collect(*found)  # every independent rule in one call (S-143-4)
    assert branch is not None and head is not None
    base = request.base if request.base is not None else branch.name
    extra: tuple[tuple[str, object], ...] = (("plan", plan),)
    if request.dry_run:
        say(body)
        return Done(None, True, False, (body,), extra, touched=())
    url = hub.open_pull(request.title.strip(), body, head, base, request.labels, request.draft, request.as_host)
    say(url)  # a new pull request: no reader can hold a row of it yet, so it touches no row
    return Done(url, False, False, extra=extra, touched=())
