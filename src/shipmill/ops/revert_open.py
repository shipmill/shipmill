"""`revert open` (spec 079): back out the merges that turned the default branch red. Every rule is checked
before the first write. Then the branch is pushed, its pull request opens labelled `revert`, and each issue a
reverted pull request closed is reopened with one comment. Run again, it makes only the steps that are left"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.check_entries import CheckEntry
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.revert_hub import CompletedIssue, MergedPull, RevertHub
from shipmill.domain.grammar import GOAL_NAMED, QUALITY_ID
from shipmill.domain.items import item_marks
from shipmill.domain.items.command_marks import RevertMark, reverted, reverted_pair
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.label_registry import REVERT
from shipmill.domain.items.origin import OriginLines, read_origin, with_origin
from shipmill.domain.items.plan_section import PlanField, plans
from shipmill.domain.items.pull_hub import PullDraft
from shipmill.domain.items.pull_plan import QUALITY_BAR, plan_problems
from shipmill.domain.reference import ItemRef
from shipmill.ops import pull_rules
from shipmill.ops.effect import RETRY, Effect, Partial, Writes
from shipmill.ops.pull_open import open_pull
from shipmill.ops.refusal import Code, Refusal, Refused, collect, refuse
from shipmill.ops.result import Result
from shipmill.policy.autonomy import Autonomy

NAME = "revert open"
PUSH_FIX = "take the private term or the secret out of the commits the reverts undo, then revert by hand"


@dataclass(frozen=True, slots=True, kw_only=True)
class RevertOpen:
    """The pull requests to revert, in the order given, the URL of the failed run it repairs, and --session"""

    pulls: tuple[int, ...]
    run: str
    session: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RevertOpened(Result):
    """The revert's pull request and the issues this run reopened; `already` is true when an earlier run had
    opened it"""

    item: ItemRef
    url: str
    reopened: tuple[int, ...] = ()
    already: bool = False


class Built(Protocol):
    """The revert commits: the last one, the files they change, and the first merge commit whose revert
    conflicts, with the files it conflicts in"""

    @property
    def commit(self) -> str: ...

    @property
    def files(self) -> tuple[str, ...]: ...

    @property
    def conflict(self) -> tuple[str, tuple[str, ...]] | None: ...


class Tree(Protocol):
    """The checkout the reverts are built in"""

    def fetched(self) -> tuple[str, str]:
        """origin's default branch and its tip, fetched now"""
        ...

    def direction_ids(self) -> frozenset[str] | None: ...

    def reverts(self, head: str, merges: Sequence[str]) -> Built: ...

    def pushed(self, branch: str, head: str, commit: str) -> bool | None:
        """Whether origin's branch holds these reverts already; None without the branch"""
        ...

    def push(self, refspec: str) -> None: ...


@dataclass(frozen=True, slots=True)
class _Red:
    """The red head to repair and the check that failed on it"""

    base: str
    head: str
    check: str


def revert_open(
    hub: RevertHub, tree: Tree, level: Callable[[], Autonomy], given: RevertOpen, environ: Mapping[str, str]
) -> Effect[RevertOpened]:
    """The revert opened. level reads `[autonomy] revert` of the default branch, once it is fetched"""
    base, tip = tree.fetched()
    origin = pull_rules.origin_lines(NAME, given.session, environ)
    found = [_app(hub), _off(level(), base), *_arguments(given)]
    collect(*found, origin if isinstance(origin, Refusal) else None)
    assert isinstance(origin, OriginLines)
    red, named, merges = _judged(hub, given, base, tip)
    built = tree.reverts(red.head, [merge.commit for merge in merges if merge.commit])
    if built.conflict is not None:
        raise _conflict(merges, *built.conflict)
    if not built.files:
        raise refuse(Code.NOT_REVERTABLE, "the reverts change nothing on the head: its changes are already undone")
    branch = f"revert/{merges[-1].number}-{red.head[:7]}"
    there = tree.pushed(branch, red.head, built.commit)
    ours = hub.open_pull_of(branch, base) if there else None
    first = None if ours is None else read_origin(ours.body)[0]  # names the session that opened it (spec 119)
    ids = _direction(tree)
    ordered = sorted(merges, key=lambda merge: given.pulls.index(merge.number))
    draft = PullDraft(
        title=_title(ordered),
        body=_body(ordered, given.run, red, built.files, _serves(ordered, ids), first or origin),
        head=branch,
        base=base,
        labels=(REVERT,),
    )
    refspec = f"{built.commit}:refs/heads/{branch}"
    collect(
        _repaired(hub.repairing(named), None if ours is None else ours.ref.number, given.run, base),
        _taken(branch, there, hub.closed_pull_of(branch) if there and ours is None else None),
        _planned(draft.body, ids),
        pull_rules.too_long(NAME, draft.body),
        pull_rules.leaked(NAME, hub.leaks([("the title", draft.title), ("the body", draft.body)])),
        None if there else pull_rules.leaked(NAME, hub.push_leaks(refspec), PUSH_FIX),
    )
    closed = _closed(hub, merges)
    if not there:
        tree.push(refspec)
    with Writes() as writes:
        try:
            hub.ensure_label(REVERT)
            pull = open_pull(hub, draft, writes)
        except ShipmillError as error:  # the push is no item's write, so `writes` doesn't know of it
            said = error.refusals[0].message if isinstance(error, Refused) else str(error)
            fix = RETRY if error.fix is None or isinstance(error, Unsettled) else error.fix
            why = refuse(Code.FAILED, f"{said}; the branch {branch} is pushed", fix)
            raise Partial(why, error.done if isinstance(error, Partial) else writes.done) from error
        did = [issue.number for by, issue in closed if _reopened(hub, issue, by, pull.ref, given.run, red, writes)]
    return Effect(
        RevertOpened(NAME, item=pull.ref, url=pull.url, reopened=tuple(did), already=pull.already), writes.done
    )


# -- its rules -----------------------------------------------------------------------------------


def _app(hub: RevertHub) -> Refusal | None:
    if hub.app:
        return None
    why = "the App isn't available: the config sets no [agents] app_id, and a revert is written by the App alone"
    return Refusal(Code.APP_ALONE, f"{why} and reverts only the App's merges (D-54)", rule="S-079-8")


def _off(level: Autonomy, base: str) -> Refusal | None:
    if level is not Autonomy.OBSERVE:
        return None
    why = f"[autonomy] revert is observe on {base}, so shipmill only reports a red {base}"
    return Refusal(Code.REVERT_OFF, why, f"set it to propose or act on {base} to open reverts")


def _arguments(given: RevertOpen) -> list[Refusal | None]:
    twice = len(set(given.pulls)) != len(given.pulls)
    spaced = given.run.split() != [given.run]
    return [
        Refusal(Code.BAD_ARGUMENTS, "each pull request is named once", rule="S-079-8") if twice else None,
        Refusal(
            Code.BAD_ARGUMENTS,
            f"--run is the URL of the failed run on the default branch's head; got {given.run!r}",
            rule="S-079-8",
        )
        if spaced
        else None,
    ]


def _judged(
    hub: RevertHub, given: RevertOpen, base: str, tip: str
) -> tuple[_Red, tuple[CheckEntry, ...], list[MergedPull]]:
    """The red head, its failed checks that --run names, and the pull requests, the newest merge first"""
    bot = hub.bot()
    red = hub.red_head(base)
    named = tuple(e for e in red.failed if e.repaired_by([given.run]) and _same_repo(given.run, e))
    found: list[Refusal | None] = []
    if not named:
        listed = ", ".join(f"{e.name} ({next(filter(None, e.urls), 'no URL')})" for e in red.failed) or "none"
        said = f"--run {given.run} names no failed completed check on {base}@{red.sha[:7]}; failed there: {listed}"
        found.append(Refusal(Code.RUN_NOT_FAILED, said))
    if tip != red.sha:
        said = f"origin/{base} is at {tip[:7]} and GitHub reads {base}'s head as {red.sha[:7]}: the branch moved"
        found.append(Refusal(Code.HEAD_MOVED, said, "run it again on the new head", rule="S-079-9"))
    merges: list[tuple[int, MergedPull]] = []
    for number in given.pulls:
        judged = _merge(hub, number, base, red.sha, bot)
        if isinstance(judged, Refusal):
            found.append(judged)
        else:
            merges.append(judged)
    collect(*found)
    newest = [merge for _, merge in sorted(merges, key=lambda placed: placed[0])]
    return _Red(base, red.sha, named[0].name), named, newest


def _merge(hub: RevertHub, number: int, base: str, head: str, bot: str | None) -> tuple[int, MergedPull] | Refusal:
    """The pull request with its merge commit's place on the head's history, or why it isn't reverted"""

    def no(why: str) -> Refusal:
        return Refusal(Code.NOT_REVERTABLE, f"#{number} {why}")

    merge = hub.merged_pull(number)
    if not merge.merged:
        return no("isn't merged, so there is nothing of it to revert")
    if merge.base != base:
        return no(f"merged into {merge.base}, not the default branch {base}")
    if merge.commit is None:
        return no("names no merge commit")
    placed = hub.placed(head, merge.commit)
    if placed is None:
        return no(f"merged as {merge.commit[:7]}, which isn't among the newest on {base}'s first-parent history")
    if placed.blamed.reason is not None:
        return no(f"is not revertable: {placed.blamed.reason}")
    if placed.blamed.pull != number:
        return no(f"names {merge.commit[:7]}, the merge commit of #{placed.blamed.pull}")
    return placed.index, merge


def _same_repo(run: str, entry: CheckEntry) -> bool:
    """`repaired_by` matches an Actions run by its id alone, whatever host and repo the URL names, and the URL
    is written into the pull request and each reopened issue"""

    def repo(url: str) -> list[str]:
        return url.lower().split("/", 5)[:5]

    return repo(run) in [repo(url) for url in entry.urls if url]


def _conflict(merges: Sequence[MergedPull], commit: str, files: tuple[str, ...]) -> ShipmillError:
    number = next(merge.number for merge in merges if merge.commit == commit)
    said = f"the revert of #{number} conflicts in {', '.join(files)}"
    return refuse(Code.REVERT_CONFLICTS, said, "revert it by hand, or ask")


def _repaired(repairs: Sequence[int], ours: int | None, run: str, base: str) -> Refusal | None:
    other = next((number for number in repairs if number != ours), None)
    if other is None:
        return None
    said = f"#{other} already repairs {run} by its `item repairs=` pair: it repairs {base}, so no second revert opens"
    return Refusal(Code.ALREADY_REPAIRED, said)


def _taken(branch: str, same: bool | None, closed: str | None) -> Refusal | None:
    """An earlier run's branch is taken up, unless its pull request was closed: that was a decision"""
    if same is False:
        said = f"origin already has the branch {branch} with other commits"
    elif closed is not None:
        said = f"origin already has the branch {branch}, whose pull request is closed: {closed}"
    else:
        return None
    return Refusal(Code.BRANCH_TAKEN, said, "reopen its pull request, or delete the branch", rule="S-079-9")


def _direction(tree: Tree) -> frozenset[str] | None:
    try:
        return tree.direction_ids()
    except GateError as error:
        raise refuse(Code.DIRECTION_UNREADABLE, f"the revert's plan can't be checked: {error}") from None


def _planned(body: str, ids: frozenset[str] | None) -> Refusal | None:
    problems = [] if ids is None else plan_problems(body, ids)
    if not problems:
        return None
    return Refusal(Code.PLAN_REFUSED, "\n".join(["the revert's plan doesn't hold:", *(f"  {p}" for p in problems)]))


# -- what it writes ------------------------------------------------------------------------------


def _title(merges: Sequence[MergedPull]) -> str:
    """GitHub's own for one pull request"""
    if len(merges) == 1:
        return f'Revert "{merges[0].title}"'
    return "Revert " + ", ".join(f"#{merge.number}" for merge in merges)


def _serves(merges: Sequence[MergedPull], ids: frozenset[str] | None) -> str:
    """The ids the reverted pull requests' own plans serve, each once, those the direction still lists"""
    lines = [line for merge in merges for plan in plans(merge.body)[:1] for line in plan.values(PlanField.SERVES)]
    every = [name for line in lines for name in (*GOAL_NAMED.findall(line), *QUALITY_ID.findall(line))]
    named = dict.fromkeys(name for name in every if ids is None or name in ids)
    return ", ".join(named) or QUALITY_BAR


def _body(
    merges: Sequence[MergedPull], run: str, red: _Red, files: Sequence[str], serves: str, origin: OriginLines
) -> str:
    """S-079-10: the pair the merge gate reads, with its line under it for people, a line per pull request, and
    the plan"""
    merged, them = ("it merged", "it") if len(merges) == 1 else ("they merged", "them, newest first")
    text = "\n".join(
        [
            item_marks.pair(item_marks.HOME, repairs=run),
            f"Repairs: {run}",
            *(f"Reverts #{merge.number}" for merge in merges),
            "",
            f"`{red.check}` failed on {red.base}@{red.head[:7]} after {merged}; this backs {them} out so {red.base} "
            "can go green again (spec 079). It adds no changelog entry: a reverted change's entry goes with it.",
            "",
            "## Plan",
            "",
            f"- Serves: {serves}",
            f"- Files: {', '.join(f'`{name}`' for name in files)}",
            "- Order: this pull request first, then each reopened issue's change again",
            f"- Proof: `{red.check}` green on this pull request's head",
        ]
    )
    return with_origin(text, origin)


def _closed(hub: RevertHub, merges: Sequence[MergedPull]) -> list[tuple[int, CompletedIssue]]:
    """Each issue the pull requests closed, once, with the newest merge that closed it"""
    found: dict[int, tuple[int, CompletedIssue]] = {}
    for merge in merges:
        for issue in sorted(hub.completed_issues(merge.number), key=lambda issue: issue.number):
            found.setdefault(issue.number, (merge.number, issue))
    return list(found.values())


def _reopened(
    hub: RevertHub, issue: CompletedIssue, by: int, pull: ItemRef, run: str, red: _Red, writes: Writes
) -> bool:
    """Whether this run reopened the issue. One that carries the App's comment of this revert gets no second;
    it is reopened only when it was closed before that comment, which an earlier run then left half done"""
    thread, mark, bot = hub.thread(issue.number), RevertMark(by, pull.number), hub.bot()
    said = [post for post in thread.posts if post.author.login == bot and reverted(post.body) == mark]
    if said and issue.at > said[-1].at:
        return False
    if not said:
        text = (
            f"{reverted_pair(mark)}\nReopened: #{by}, which closed this, is being reverted in #{pull.number}. "
            f"`{red.check}` failed on {red.base}@{red.head[:7]} after it merged: {run}"
        )
        writes.made(hub.comment(thread.ref, text))
    writes.made(hub.reopen(thread.ref))
    return True
