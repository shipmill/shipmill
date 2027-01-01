"""`pr open`: an agent's pull request with its plan and its origin (specs 156 and 119). The body it writes
is what the merge gate reads: the plan by `domain.items.pull_plan`, the pair by `item_marks`"""

import shlex
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.red_base import OpenItem
from shipmill.domain.grammar import CHECK_RUN_URL, TYPED_PART_OF, TYPED_SPEC_FOR, WORKFLOW_RUN_URL
from shipmill.domain.items import item_marks
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.origin import Origin, OriginLines, with_origin
from shipmill.domain.items.plan_path import path_problem
from shipmill.domain.items.plan_section import PlanField, plans
from shipmill.domain.items.pull_hub import PullDraft, PullWrites
from shipmill.domain.items.pull_plan import DIRECTION, plan_problems
from shipmill.domain.items.review_hub import PushedCommit
from shipmill.domain.marks.mention import bare_mention
from shipmill.ops import pull_rules
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Writes
from shipmill.ops.pull_open import open_pull
from shipmill.ops.pull_rules import leaked, origin_lines, too_long, typed_marker, typed_origin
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


@dataclass(frozen=True, slots=True)
class BranchCommit:
    """A commit the pull request carries: its SHA, how many parents it has, and its whole message"""

    sha: str
    parents: int
    message: str

    @property
    def subject(self) -> str:
        return self.message.strip().partition("\n")[0].strip()

    @property
    def named(self) -> bool:
        """Whether it names a session on a `Shipmill-Session:` line of its own, as the merge gate reads it"""
        return bool(PushedCommit(self.sha, self.message).sessions())


@dataclass(frozen=True, slots=True)
class Carried:
    """The commits a head carries over its base, and the commit origin's head was last fetched at, None
    where it was never pushed, which the fix's push pins its lease to (D-36)"""

    commits: Sequence[BranchCommit]
    pushed: str | None


type Commits = Callable[[str, str], Carried]
"""The commits head carries over base, the default branch's name or --base; each read may raise a
`ShipmillError`"""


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


def pr_open(
    hub: PrHub,
    tree: Branches,
    given: PrOpen,
    environ: Mapping[str, str],
    open_items: Callable[[], Iterable[OpenItem]],
    commits: Commits | None,
) -> Effect[PullOpened]:
    """The pull request opened, once every rule holds. open_items reads the repo's open issues and pull
    requests, asked only with --repairs; commits reads the branch's commits where D-132's session-trailer
    rule is on, and is None where it is off"""
    found: list[Refusal | None] = [*_arguments(given, hub.app)]
    origin = origin_lines(NAME, given.session, environ)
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
    if given.repairs is not None and _repaired(given.repairs) is None and head:
        found.append(_already(hub, open_items, given.repairs, head, base))
    hand = isinstance(origin, OriginLines) and origin.origin is Origin.HAND  # a person's, which names no session
    if commits is not None and head and not hand:
        found.append(_unnamed(commits, head, base, None if isinstance(origin, Refusal) else origin))
    body = compose(given, None if isinstance(origin, Refusal) else origin)
    if ids is not None and not typed:
        found.append(_unlisted(given, ids))
    found += [too_long(NAME, body), leaked(NAME, hub.leaks(given.texts()))]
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


# -- its rules -----------------------------------------------------------------------------------


def _refused(code: Code, why: str, fix: str | None = None, rule: str | None = None) -> Refusal:
    return pull_rules.refused(NAME, code, why, fix, rule)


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


def _already(hub: PrHub, read: Callable[[], Iterable[OpenItem]], run: str, head: str, base: str) -> Refusal | None:
    """#3961: one open pull request repairs a failed run, as `revert open` holds (S-079-8). The one of this
    head and base is an earlier run's of this command, which `open_pull` takes up, so it is no other"""
    try:
        pulls = [item for item in read() if item.kind is Kind.PULL]
        named = [item.number for item in pulls if any(same_run(run, url) for url in item.repairs)]
        ours = hub.open_pull_of(head, base) if named else None
    except ShipmillError as error:
        return Refusal(Code.FAILED, f"the open pull requests can't be read: {error}", error.fix)
    other = next((number for number in sorted(named) if ours is None or number != ours.ref.number), None)
    if other is None:
        return None
    said = f"#{other} already repairs {run} by its `item repairs=` pair, so no second pull request repairs that run"
    return _refused(Code.ALREADY_REPAIRED, said, f"take up #{other}, or close it and run this again")


def same_run(one: str, other: str) -> bool:
    """Whether two `repairs=` URLs name one failed run: the same URL, or the same workflow run given as its
    run's, a job's or a check run's URL in one repo, as `CheckEntry.repaired_by` reads them"""
    return bool(_runs(one) & _runs(other))


def _runs(url: str) -> set[tuple[str, ...]]:
    """What a `repairs=` URL names: itself, and an Actions run's id and a job's in its repo. A check run's id
    is its job's; the run a check run belongs to is left unread, so it matches a job's URL, not a run's"""
    found: set[tuple[str, ...]] = {("url", url.rstrip("/"))}
    repo = "/".join(url.lower().split("/", 5)[:5])
    if (run := WORKFLOW_RUN_URL.fullmatch(url)) is not None:
        found.add((repo, "run", run["run"]))
        if run["job"]:
            found.add((repo, "job", run["job"]))
    elif (check := CHECK_RUN_URL.fullmatch(url)) is not None:
        found.add((repo, "job", check[1]))
    return found


def _unnamed(commits: Commits, head: str, base: str, origin: OriginLines | None) -> Refusal | None:
    """#3964, D-132: a commit of fewer than two parents names its session, or the merge gate holds the pull
    request for a person (S-118-12); read before the push, so the branch is mended first"""
    try:
        carried = commits(head, base)
    except ShipmillError as error:
        return Refusal(Code.FAILED, f"the commits of {head} over {base} can't be read: {error}", error.fix)
    bare = [commit for commit in carried.commits if commit.parents < 2 and not commit.named]
    if not bare:
        return None
    named = "\n".join(f"  {commit.sha[:7]} {commit.subject}" for commit in bare)
    said = (
        f"{'a commit' if len(bare) == 1 else f'{len(bare)} commits'} of {head} over {base} "
        f"{'names' if len(bare) == 1 else 'name'} no session on a `Shipmill-Session:` line, so the merge gate "
        f"would hold the pull request for a person (D-132):\n{named}"
    )
    session = "<session id>" if origin is None or origin.session.value is None else origin.session.value
    trailer = f'--trailer "Shipmill-Session: {session}"'
    onto, branch = shlex.quote(f"origin/{base}"), shlex.quote(head)  # head, not the branch checked out
    rebase = f"git rebase {onto} {branch} --exec 'git commit --amend --no-edit {trailer}'"
    # the pull request lists the pushed commits; the delivery hook takes a force push only with a lease
    # pinned to a commit (D-36)
    lease = "" if carried.pushed is None else f"{shlex.quote(f'--force-with-lease={head}:{carried.pushed}')} "
    fix = f"{rebase} && git push {lease}origin {branch}"
    return _refused(Code.COMMIT_WITHOUT_SESSION, said, fix)


def _typed(body: str) -> list[Refusal]:
    """A line of the body file that this operation, or another command, writes itself (S-150-11), each
    kind once"""
    lines = body.splitlines()
    spec = f"{cli_command()} spec open docs/specs/NNN-<slug>.md --issue N"
    said = (
        (
            bool(plans(body)),
            "the body file holds a `## Plan` heading, and the operation writes the plan from --serves, --files, "
            "--order, and --proof (S-055-17); take the section out and pass its lines as those flags",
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
    found = [typed_marker(NAME, body), typed_origin(NAME, body)]
    found += [_refused(Code.RECORD_MARKER, why, fix) for holds, why, fix in said if holds]
    return [refusal for refusal in found if refusal is not None]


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
