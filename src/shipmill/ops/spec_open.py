"""`spec open`: an approved spec's pull request, which names its feature issue (spec 053). It pushes one
commit on `spec/NNN-<slug>`, opens the pull request, posts the feature verdict on the issue, and holds the
issue until the pull request merges. It never files the issue, and asks no question"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_file import SpecHead, SpecPath
from shipmill.domain.items import item_marks
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.origin import OriginLines, read_origin, with_origin
from shipmill.domain.items.pull_hub import PullDraft
from shipmill.domain.items.spec_hub import SpecWrites
from shipmill.domain.items.thread import Thread
from shipmill.domain.marks import verdicts
from shipmill.domain.marks.agent_marker import unmarked
from shipmill.domain.reference import ItemRef
from shipmill.ops import pull_rules
from shipmill.ops.effect import RETRY, Effect, Partial, Writes
from shipmill.ops.link import hold_text
from shipmill.ops.pull_open import open_pull
from shipmill.ops.refusal import Code, Refusal, collect, refuse
from shipmill.ops.result import Result

NAME = "spec open"
APPROVED = "approved"
PUSH_FIX = (
    "Rewrite the spec and its --with files in general terms: describe the case by its traits, never by the "
    "project, customer, or host it came from, and take the secret out; spec open commits them anew"
)


@dataclass(frozen=True, slots=True, kw_only=True)
class SpecOpen:
    """The spec's path as typed, its feature issue, each --with path, and the text for the pull request's body"""

    path: str
    issue: int | None
    session: str | None = None
    with_paths: tuple[str, ...] = ()
    body: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class SpecOpened(Result):
    """The pull request that is open for the spec, and the feature issue it holds. `already` is true when an
    earlier run had done all of it"""

    item: ItemRef
    pull: ItemRef
    url: str
    already: bool = False


class SpecFiles(Protocol):
    """A checkout's specs. A read may raise a `ShipmillError`"""

    def plain(self, path: PurePosixPath) -> bool:
        """Whether a regular file is there, reached through no symlink"""
        ...

    def problems(self) -> str | None:
        """What the specs' format check says; None when they pass"""
        ...

    def head(self, path: PurePosixPath) -> SpecHead: ...

    def contradictions(self, base: str, spec: PurePosixPath) -> Sequence[str]:
        """What the spec names that origin's base or the decisions log lacks, a line each"""
        ...


class SpecBranch(SpecFiles, Protocol):
    """The checkout the commit is made in, and its origin"""

    def default_branch(self) -> str: ...

    def stale(self, base: str, paths: Sequence[PurePosixPath]) -> Sequence[PurePosixPath]:
        """The paths that changed on origin's base since the working tree left it (#1623)"""
        ...

    def commit(self, base: str, paths: Sequence[PurePosixPath], message: str) -> str:
        """One commit on origin's base that holds the working tree's paths, pushed nowhere; its SHA"""
        ...

    def pushed(self, branch: str, commit: str, base: str, paths: Sequence[PurePosixPath]) -> bool | None:
        """Whether origin's branch is what an earlier run pushed for this commit; None without the branch"""
        ...

    def push(self, refspec: str) -> None: ...


def spec_open(hub: SpecWrites, tree: SpecBranch, given: SpecOpen, environ: Mapping[str, str]) -> Effect[SpecOpened]:
    """The pull request open and its issue held, once every rule holds"""
    text = given.body.strip("\n")
    origin = pull_rules.origin_lines(NAME, given.session, environ)
    found: list[Refusal | None] = [origin if isinstance(origin, Refusal) else None]
    found += [pull_rules.typed_marker(NAME, text), pull_rules.typed_origin(NAME, text)]
    thread = None
    if given.issue is None:
        found.append(_no_issue())
    else:
        try:
            thread = hub.thread(given.issue)
            found.append(issue_problem(thread))
        except ShipmillError as error:
            found.append(unread_issue(given.issue, error))
    found.append(pull_rules.leaked(NAME, hub.leaks([("the body file", text)] if text else [])))
    spec = _path(given.path, found)
    head = None if spec is None else _checked(tree, spec, given.with_paths, found)
    if spec is None or head is None:
        collect(*found)
        raise ValueError(f"{given.path!r} gave no spec to open, and no rule said why")
    try:
        ready = _ready(hub, tree, spec, head, given.with_paths, found)
    except ShipmillError as error:  # git or specs.py, which hides no rule found broken before it
        collect(*found, Refusal(Code.FAILED, str(error), error.fix))
        raise
    body = _body(hub.repo, given.issue or 0, text, None if isinstance(origin, Refusal) else origin)
    found.append(pull_rules.too_long(NAME, body))
    collect(*found)
    if thread is None:
        raise ValueError("the issue was not read, and no rule said why")
    draft = PullDraft(title=f"Spec {spec.number}: {head.title}", body=body, head=spec.branch, base=ready.base)
    if ready.pushed:
        draft = _first_origin(hub, draft, thread.ref.number, text)
    hub.vet_pull(draft)
    hub.vet(verdict(head, spec, hub.repo, thread.ref.number))  # the pull request has no number yet
    with Writes() as writes:
        if not ready.pushed:
            tree.push(ready.refspec)
        try:
            pull = open_pull(hub, draft, writes)
        except ShipmillError as error:
            said = f"{error}; the branch {spec.branch} is pushed"
            if not ready.pushed:  # an earlier run that pushed it may have posted the verdict too
                said += f", and #{thread.ref.number} carries no verdict"
            raise Partial(refuse(Code.FAILED, said, error.fix or RETRY), writes.done) from error
        for comment in (verdict(head, spec, hub.repo, pull.ref.number), hold(hub.repo, pull.ref)):
            if not _posted(thread, comment):
                writes.made(hub.comment(thread.ref, comment))
    already = ready.pushed and not writes.done.touched
    return Effect(SpecOpened(NAME, item=thread.ref, pull=pull.ref, url=pull.url, already=already), writes.done)


@dataclass(frozen=True, slots=True)
class _Ready:
    """The commit made and checked: the branch it goes onto, its push, and whether an earlier run made it"""

    base: str
    refspec: str
    pushed: bool


def _ready(
    hub: SpecWrites,
    tree: SpecBranch,
    spec: SpecPath,
    head: SpecHead,
    more: Sequence[str],
    found: list[Refusal | None],
) -> _Ready:
    """What git says of the spec and its commit; each rule broken goes into found"""
    paths = (spec.path, *map(PurePosixPath, more))
    base = tree.default_branch()
    found.append(_stale(base, tree.stale(base, paths)))
    found.append(contradicted(spec, base, tree.contradictions(base, spec.path)))
    commit = tree.commit(base, paths, f"Spec {spec.number}: {lowered(head.title)}")
    refspec = f"{commit}:refs/heads/{spec.branch}"
    ours = tree.pushed(spec.branch, commit, base, paths)
    found.append(_taken(spec.branch) if ours is False else None)
    found.append(pull_rules.leaked(NAME, hub.push_leaks(refspec), PUSH_FIX))
    return _Ready(base, refspec, ours is True)


def _first_origin(hub: SpecWrites, draft: PullDraft, issue: int, text: str) -> PullDraft:
    """The draft with the origin lines of the pull request an earlier run opened: the gate's next session runs
    the same command under another id, and the lines name the session that opened it (spec 119)"""
    found = hub.open_pull_of(draft.head, draft.base)
    origin = None if found is None else read_origin(found.body)[0]
    return draft if origin is None else replace(draft, body=_body(hub.repo, issue, text, origin))


# -- what it writes ------------------------------------------------------------------------------


def _body(repo: str, issue: int, text: str, origin: OriginLines | None) -> str:
    lead = f"{item_marks.pair(repo, spec_for=f'#{issue}')}\nSpec for #{issue}" if issue else ""
    body = f"{lead}\n\n{text}" if text else lead
    return body if origin is None else with_origin(body, origin)


def verdict(head: SpecHead, spec: SpecPath, repo: str, pull: int) -> str:
    """The feature verdict of comments.md's Feature template: the pair, then prose for people. The hold
    sentence names the pull request alone, as owner/repo#N (#772)"""
    serves = f" Serves: {', '.join(head.goals)}." if head.goals else ""
    goals = {"serves": head.goals} if head.goals else {}
    return (
        f"{verdicts.pair(repo, 'feature', **goals)}\n"
        f"Triage: **feature**.{serves} The behaviour is new, so spec {spec.number} sets it, with its acceptance "
        "criteria, before anything is built.\n\n"
        f"The spec is in #{pull} (`{spec.path}`), with its acceptance criteria. Merging it is the approval, as "
        "is an answer on it that takes every recommendation, after which shipmill merges it once it is green; the "
        "build starts once it merges.\n\n"
        f"On hold: the build waits on {repo}#{pull}, the spec PR."
    )


def hold(repo: str, pull: ItemRef) -> str:
    """The comment that holds the issue, as `shipmill wait` posts it (S-160-23); the verdict's prose holds
    nothing"""
    return hold_text(pull, repo, "the spec pull request merging")


def lowered(title: str) -> str:
    """The title with its first letter in lower case, for the commit's subject; a first word with another
    capital, an acronym or a name such as GitHub, keeps its case"""
    first = title.split(" ", 1)[0]
    return title if any(letter.isupper() for letter in first[1:]) else title[:1].lower() + title[1:]


def _posted(thread: Thread, comment: str) -> bool:
    """Whether an earlier run posted the comment, which names the pull request"""
    wanted = comment.strip()
    return any(
        same_login(post.author.login, thread.viewer) and unmarked(post.body).replace("\r\n", "\n").strip() == wanted
        for post in thread.posts
    )


# -- its rules, some of them `spec adopt`'s too --------------------------------------------------


def _bad(why: str, rule: str) -> Refusal:
    return pull_rules.refused(NAME, Code.BAD_ARGUMENTS, why, rule=rule)


def _no_issue() -> Refusal:
    said = (
        "a spec pull request needs its feature issue: pass --issue N, the issue the maintainer filed or the "
        "accepted opportunity the spec is for; spec open never files it (spec 053)"
    )
    return Refusal(Code.SPEC_NO_ISSUE, said, rule="S-053-3")


def unread_issue(number: int, error: ShipmillError) -> Refusal:
    return Refusal(Code.FAILED, f"#{number}, the spec's feature issue, can't be read: {error}", error.fix)


def issue_problem(thread: Thread) -> Refusal | None:
    """S-053-4: the spec's feature issue is an open issue of the repo"""
    if thread.kind is Kind.PULL:
        return Refusal(
            Code.NOT_THIS_KIND, f"{thread.ref} is a pull request, not the spec's feature issue", rule="S-053-4"
        )
    if not thread.open:
        said = f"{thread.ref} is closed; a spec's feature issue is open"
        return Refusal(Code.ITEM_CLOSED, said, rule="S-053-4")
    return None


def _path(text: str, found: list[Refusal | None]) -> SpecPath | None:
    try:
        return SpecPath.parse(text)
    except ShipmillError as error:
        found.append(_bad(str(error), "S-053-5"))
        return None


def _checked(tree: SpecFiles, spec: SpecPath, more: Sequence[str], found: list[Refusal | None]) -> SpecHead | None:
    """The spec's first lines, None where a file or the spec itself is not fit to commit, which found says"""
    broken = [_unfit(tree, spec, text, more[:at]) for at, text in enumerate(more)]
    if not tree.plain(spec.path):
        broken.append(_bad(f"no spec file at {spec.path}; write it with specs.py new first", "S-053-5"))
    else:
        ready = readable(tree, spec)
        if isinstance(ready, SpecHead):
            if not any(broken):
                return ready
        else:
            broken.append(ready)
    found += broken
    return None


def readable(tree: SpecFiles, spec: SpecPath) -> SpecHead | Refusal:
    """S-053-5: the specs pass their format check, and this one is approved"""
    problems = tree.problems()
    if problems is not None:
        said = f"the specs don't pass specs.py check:\n{problems}"
        return Refusal(Code.SPEC_UNREADY, said, f"{cli_command()} script specs check")
    try:
        head = tree.head(spec.path)
    except ShipmillError as error:
        return Refusal(Code.SPEC_UNREADY, str(error), error.fix)
    if head.status == APPROVED:
        return head
    said = (
        f"{spec.path} is {head.status}, and a spec pull request opens for an approved spec: set `status: {APPROVED}` "
        "once it holds what the maintainer approves by merging it"
    )
    return Refusal(Code.SPEC_UNREADY, said)


def _unfit(tree: SpecFiles, spec: SpecPath, text: str, before: Sequence[str]) -> Refusal | None:
    """Why a --with path can't share the commit"""
    path = PurePosixPath(text)
    if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] == ".git":
        why = "name a file inside the repo, relative to its root"
    elif path == spec.path or path in map(PurePosixPath, before):
        why = "it is in the commit already; name each file once"
    elif not tree.plain(path):
        why = "there is no such file in the checkout (a symlink or folder doesn't count)"
    else:
        return None
    return _bad(f"--with {text}: {why}", "S-053-2")


def _stale(base: str, paths: Sequence[PurePosixPath]) -> Refusal | None:
    if not paths:
        return None
    said = (
        f"{', '.join(map(str, paths))} changed on {base} since the working tree's base, and the pull request would "
        "commit the working tree's copy over that change"
    )
    return Refusal(Code.SPEC_UNREADY, said, f"rebase onto {base} first", rule="S-053-2")


def contradicted(spec: SpecPath, base: str, findings: Sequence[str]) -> Refusal | None:
    if not findings:
        return None
    listed = "\n".join(findings)
    said = f"{spec.path} names what origin/{base} or the decisions log lacks:\n{listed}"
    fix = "fix each in the spec, or name what it adds on an `Adds:` line of its Behaviour"
    return Refusal(Code.SPEC_UNREADY, said, fix, rule="S-099-9")


def _taken(branch: str) -> Refusal:
    said = f"origin already has the branch {branch} with another change, whose pull request may be open"
    return Refusal(Code.BRANCH_TAKEN, said, "update that branch, or delete it once nothing needs it")
