"""`pr open`: an agent's pull request with its plan and its origin (specs 156 and 119). The body it writes
is what the merge gate reads: the plan by `domain.items.pull_plan`, the pair by `item_marks`"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.grammar import SESSION_ID, TYPED_PART_OF, TYPED_SPEC_FOR
from shipmill.domain.items import item_marks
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
from shipmill.domain.items.plan_path import path_problem
from shipmill.domain.items.plan_section import PlanField, plans
from shipmill.domain.items.pull_hub import PullDraft, PullWrites
from shipmill.domain.items.pull_plan import DIRECTION, plan_problems
from shipmill.domain.marks.agent_marker import BODY_LIMIT, marked
from shipmill.domain.marks.codec import marker_like
from shipmill.domain.marks.mention import bare_mention
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Writes
from shipmill.ops.pull_open import open_pull
from shipmill.ops.refusal import Code, Refusal, collect
from shipmill.ops.result import Result

NAME = "pr open"


class PlanKind(StrEnum):
    """The plan's `Kind:` line (spec 076): a fix proven by its test, or a refactor"""

    FIX = "fix"
    REFACTOR = "refactor"


@dataclass(frozen=True, slots=True, kw_only=True)
class PrOpen:
    """The pull request as its caller gives it. A plan flag not given is None, `files` empty; `part_of`
    is the issue it builds part of, and `repairs` the failed run it repairs"""

    title: str
    body: str
    serves: str | None = None
    files: tuple[str, ...] = ()
    order: str | None = None
    proof: str | None = None
    kind: PlanKind | None = None
    tests_changed: str | None = None
    part_of: int | None = None
    repairs: str | None = None
    head: str | None = None
    base: str | None = None
    labels: tuple[str, ...] = ()
    draft: bool = False
    session: str | None = None
    as_host: bool = False
    dry_run: bool = False

    @property
    def missing(self) -> tuple[str, ...]:
        """The flags of the plan's four lines that were not given"""
        given = {"--serves": self.serves, "--files": self.files or None, "--order": self.order, "--proof": self.proof}
        return tuple(flag for flag, value in given.items() if value is None)

    @property
    def unplanned(self) -> bool:
        return len(self.missing) == 4

    def texts(self) -> list[tuple[str, str]]:
        """Each text the caller wrote, with the field a refusal names it by"""
        files = ", ".join(f"`{path}`" for path in self.files)
        given = (
            ("the title", self.title),
            ("the body file", self.body),
            ("--serves", self.serves),
            ("--order", self.order),
            ("--proof", self.proof),
            ("--tests-changed", self.tests_changed),
            ("--files", files),
            ("--repairs", self.repairs),
        )
        return [(where, text) for where, text in given if text]


@dataclass(frozen=True, slots=True, kw_only=True)
class PullOpened(Result):
    """The pull request as opened: `comment` is its URL, None on a dry run, whose `lines` are the body it
    would send; `plan` says whether the body holds one, and `already` that an earlier run had opened it"""

    item: str
    comment: str | None
    dry_run: bool = False
    label_removed: bool = False
    plan: bool
    already: bool = False
    lines: tuple[str, ...] = ()


class PrHub(PullWrites, Protocol):
    @property
    def app(self) -> bool:
        """Whether the App writes here"""
        ...

    def leaks(self, texts: Sequence[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
        """Each leak in the texts, given as (field, text), as its field and its kind"""
        ...


class Branches(Protocol):
    """The checkout the pull request is opened from. Each read may raise a `ShipmillError`"""

    def default_branch(self) -> str: ...

    def current_branch(self) -> str: ...

    def direction_ids(self) -> frozenset[str] | None:
        """The ids of the default branch's direction, None without one; `GateError` when it can't be read"""
        ...

    def specs_added(self, head: str, base: str | None) -> tuple[str, ...]: ...


def pr_open(hub: PrHub, tree: Branches, given: PrOpen, environ: Mapping[str, str]) -> Effect[PullOpened]:
    """The pull request opened, once every rule holds"""
    found: list[Refusal | None] = [*_arguments(given, hub.app)]
    origin = origin_lines(given.session, environ)
    typed = _typed(given.body)
    found += [origin if isinstance(origin, Refusal) else None, *typed, _mention(given.texts())]
    base = head = ""
    ids: frozenset[str] | None = None
    try:
        base = given.base or tree.default_branch()
        head = given.head or tree.current_branch()
        found.append(_spec(tree.specs_added(head, given.base)))
        ids = tree.direction_ids()
        found.append(_whole(given, direction=ids is not None))
    except GateError as error:
        why = f"the plan can't be checked: {error}"
        found += [_refused(Code.DIRECTION_UNREADABLE, why, f"{cli_command()} product check")]
        found.append(_whole(given, direction=True))
    except ShipmillError as error:
        found.append(Refusal(Code.FAILED, str(error), error.fix))
    body = compose(given, None if isinstance(origin, Refusal) else origin)
    if ids is not None and not typed:
        found.append(_unlisted(given, ids))
    found += [_too_long(body), _leaked(hub.leaks(given.texts()))]
    collect(*found)
    item, plan = f"{hub.repo}#new", not given.missing
    if given.dry_run:
        return Effect(PullOpened(NAME, item=item, comment=None, dry_run=True, plan=plan, lines=(body,)), NOTHING)
    draft = PullDraft(
        title=given.title.strip(), body=body, head=head, base=base, labels=given.labels, draft=given.draft
    )
    with Writes() as writes:
        pull = open_pull(hub, draft, writes)
    return Effect(PullOpened(NAME, item=item, comment=pull.url, plan=plan, already=pull.already), writes.done)


# -- what it writes ------------------------------------------------------------------------------


def compose(given: PrOpen, origin: OriginLines | None) -> str:
    """The body without the agent marker: the `item` pair, the caller's text, the plan when all four of
    its lines are given, and the origin lines last"""
    keys = {
        "repairs": given.repairs,
        "part_of": None if given.part_of is None else f"#{given.part_of}",
    }
    keys = {name: value for name, value in keys.items() if value is not None}
    parts = [item_marks.pair(item_marks.HOME, **keys)] if keys and _repaired(given.repairs) is None else []
    parts.append(given.body.strip("\n").rstrip())
    if not given.missing:
        parts.append(plan_text(given))
    text = "\n\n".join(parts)
    return text if origin is None else with_origin(text, origin)


def plan_text(given: PrOpen) -> str:
    """The `## Plan` section, `Kind:` and `Tests changed:` in it only when given"""
    values = {
        PlanField.SERVES: given.serves,
        PlanField.FILES: ", ".join(f"`{path}`" for path in given.files),
        PlanField.ORDER: given.order,
        PlanField.PROOF: given.proof,
        PlanField.KIND: given.kind,
        PlanField.TESTS_CHANGED: given.tests_changed,
    }
    lines = [f"- {field}: {value.strip()}" for field, value in values.items() if value is not None]
    return "\n".join(["## Plan", "", *lines])


def origin_lines(given: str | None, environ: Mapping[str, str]) -> OriginLines | Refusal:
    """Who makes the change (S-119-4, S-119-5): the gate's session where the gate started this one, and
    elsewhere what --session names"""
    if environ.get(GATE_ENV) == "1":
        if given is not None:
            return _refused(
                Code.ORIGIN_SESSION,
                f"--session is given in a session shipmill gate started ({GATE_ENV}=1), whose origin is the "
                f"gate's, read from {SESSION_ENV} (spec 119); drop --session",
            )
        try:
            return OriginLines(SessionId.of_env(environ), Origin.GATE)
        except ShipmillError as error:
            return _refused(Code.ORIGIN_SESSION, str(error))
    if given is None:
        return _refused(
            Code.ORIGIN_SESSION,
            "it needs --session outside a session shipmill gate started, to write the pull request's origin lines "
            f"(spec 119): --session <your Claude Code session's id> writes `{ORIGIN_KEY}: steered`, --session "
            f"{NO_SESSION} writes `{ORIGIN_KEY}: hand` for a person with no session",
        )
    if given == NO_SESSION:
        return OriginLines(SessionId(None), Origin.HAND)
    if SESSION_ID.fullmatch(given.lower()) is None:
        said = f"--session {given!r} is no session id: a UUID (8-4-4-4-12 hex) or {NO_SESSION} (spec 119)"
        return _refused(Code.ORIGIN_SESSION, said)
    return OriginLines(SessionId(given.lower()), Origin.STEERED)


# -- its rules -----------------------------------------------------------------------------------


def _refused(code: Code, why: str, fix: str | None = None, rule: str | None = None) -> Refusal:
    return Refusal(code, f"shipmill {NAME} is refused: {why}", fix, rule=rule)


def _bad(why: str, rule: str | None = None) -> Refusal:
    return _refused(Code.BAD_ARGUMENTS, why, rule=rule)


def _one_line(name: str, text: str | None) -> Refusal | None:
    """A line break of any kind would write lines of its own into the body, which its readers split so"""
    if text is None:
        return None
    if not text.strip():
        return _bad(f"{name} is empty")
    return _bad(f"{name} is more than one line") if len(text.strip().splitlines()) > 1 else None


def _arguments(given: PrOpen, app: bool) -> list[Refusal | None]:
    found = [
        _one_line("--title", given.title),
        None if given.body.strip() else _bad("the body file is empty"),
        _one_line("--serves", given.serves),
        _one_line("--order", given.order),
        _one_line("--proof", given.proof),
        _one_line("--tests-changed", given.tests_changed),
        _repaired(given.repairs),
    ]
    paths = [why for path in given.files if (why := path_problem(path)) is not None]
    paths += [f"{path!r} is more than one line" for path in given.files if path.strip() and path.splitlines() != [path]]
    if paths:
        found.append(_bad(f"--files gives {'; '.join(paths)}; give each path relative to the repo's root"))
    extra = [flag for flag, v in (("--kind", given.kind), ("--tests-changed", given.tests_changed)) if v is not None]
    if extra and given.unplanned:
        found.append(_bad(f"{' and '.join(extra)} go with a plan, and none of its four lines is given"))
    for name, value in (("--head", given.head), ("--base", given.base)):
        if value is not None and value.split() != [value]:
            found.append(_bad(f"{name} {value!r} is no branch name"))
    if any(not label.strip() for label in given.labels):
        found.append(_bad("a --label is empty"))
    if given.as_host and app:
        why = "--as-host is given, and the config sets [agents] app_id, so a write here goes as the App or not at all"
        found.append(_bad(f"{why} (D-14); drop --as-host", rule="S-037-10"))
    return found


def _repaired(url: str | None) -> Refusal | None:
    """A commit status links to any site, so any https URL may name a failed run"""
    if url is None or (url.startswith("https://") and url.split() == [url] and url.isprintable() and "<" not in url):
        return None
    return _bad(f"--repairs {url!r} is no https URL of the failed run")


def _typed(body: str) -> list[Refusal]:
    """A line of the body file that this operation, or another command, writes itself (S-150-11), each
    kind once"""
    lines = body.splitlines()
    marker = next((line.strip()[:60] for line in lines if marker_like(line)), None)
    spec = f"{cli_command()} spec open docs/specs/NNN-<slug>.md --issue N"
    said = (
        (
            marker is not None,
            f"a line of the body file is a shipmill marker ({marker!r}), which shipmill writes itself (S-150-11); "
            "take it out",
            None,
        ),
        (
            bool(plans(body)),
            "the body file holds a `## Plan` heading, and the operation writes the plan from --serves, --files, "
            "--order, and --proof (S-055-17); take the section out and pass its lines as those flags",
            None,
        ),
        (
            carries_origin(body),
            "the body file carries a `Shipmill-Session:` or `Shipmill-Origin:` line, which the operation writes "
            "itself (spec 119); take it out, and name the session with --session outside a gate session",
            None,
        ),
        (
            any(TYPED_SPEC_FOR.match(line) for line in lines),
            "the body file holds a `Spec for #N` line, which counts for nothing since spec 160 (a spec pull request "
            "is opened by `spec open`, which writes its `item spec_for=` pair; spec 053)",
            spec,
        ),
        (
            any(TYPED_PART_OF.match(line) for line in lines),
            "the body file holds a `Part of #N` line, which counts for nothing since spec 160; take it out and pass "
            "--part-of N, which writes the `item part_of=#N` pair opening the body",
            None,
        ),
    )
    return [_refused(Code.RECORD_MARKER, why, fix) for holds, why, fix in said if holds]


def _mention(texts: Sequence[tuple[str, str]]) -> Refusal | None:
    named = next(((where, login) for where, text in texts if (login := bare_mention(text)) is not None), None)
    if named is None:
        return None
    where, login = named
    said = f"{where} mentions `@{login}` bare, which GitHub notifies (D-61); write it in a code span, `` `@login` ``"
    return _refused(Code.MENTION, said)


def _spec(added: tuple[str, ...]) -> Refusal | None:
    """#3124: a new spec's pull request names its issue in a pair that `spec open` alone writes, so the
    merge gate would hold this one"""
    if not added:
        return None
    said = f"the branch adds {', '.join(added)}, and a spec's pull request names the issue the spec is for (spec 053)"
    return _refused(Code.SPEC_NO_ISSUE, said, f"{cli_command()} spec open {added[0]} --issue N")


def _whole(given: PrOpen, *, direction: bool) -> Refusal | None:
    """A plan gives all four of its lines, and a repo with a direction asks for one (D-34)"""
    missing = given.missing
    if not missing or (given.unplanned and not direction):
        return None
    why = (
        f"the default branch has {DIRECTION}, so an agent's pull request carries its plan (D-34)"
        if direction
        else "a plan gives all four of its lines, or none of them"
    )
    return _refused(
        Code.PLAN_INCOMPLETE, f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} missing, and {why}"
    )


def _unlisted(given: PrOpen, ids: frozenset[str]) -> Refusal | None:
    """What the merge gate would say of the plan. A missing line stands in as given, so a wrong `Serves:`
    is named in the same call as the line that is missing (S-156-2)"""
    if given.serves is None:
        return None
    whole = replace(given, files=given.files or ("-",), order=given.order or "-", proof=given.proof or "-")
    problems = plan_problems(compose(whole, None), ids)
    if not problems:
        return None
    listed = "\n".join(f"  {problem}" for problem in problems)
    said = f"the plan doesn't hold, and the merge gate would refuse it (S-055-17):\n{listed}"
    return _refused(Code.SERVES_UNLISTED, said)


def _too_long(body: str) -> Refusal | None:
    size = len(marked(body))
    if size <= BODY_LIMIT:
        return None
    said = f"the body it would write is {size:,} characters with its marker, over GitHub's {BODY_LIMIT:,} (S-050-5)"
    return _refused(Code.TOO_LONG, f"{said}; shorten the body file")


def _leaked(leaks: Sequence[tuple[str, str]]) -> Refusal | None:
    if not leaks:
        return None
    named = "; ".join(f"{kind} in {where}" for where, kind in leaks)
    said = f"the leak check found {named} (D-94); nothing was written. Run `{cli_command()} leaks check` on the text"
    return _refused(Code.LEAK, f"{said} to see where")
